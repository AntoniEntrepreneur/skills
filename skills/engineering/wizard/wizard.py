#!/usr/bin/env python3
"""Make a wizard from template.sh, and check a finished one.

    wizard.py new PATH     write a wizard with the library and an empty stage block
    wizard.py check PATH   verify the library, the stage count, the syntax and bash 3.2 support

`check` exits 0 when the wizard passes, 1 when it doesn't and 2 when it can't be read.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent / "template.sh"
BASH = "/bin/bash" if os.path.exists("/bin/bash") else "bash"  # macOS's own is 3.2

STAGE_BLOCK = """\
run_wizard() {

TOTAL_STAGES=0

banner "TITLE"

# One `stage "Name"` per step, each followed by its work.

finish
}

run_wizard "$@"; exit
"""

# Where a command name can start: the line, a separator or a keyword, past any `VAR=x` prefix.
COMMAND = r"(?:^|[;&|(){}!`]|\b(?:then|do|else|elif|if|while|until|time)\s)\s*(?:(?:[A-Za-z_]\w*=\S*|builtin|command)\s+)*"

# bash 4 syntax that shows in code, outside any quotes.
IN_CODE = [
    (COMMAND + r"(mapfile|readarray|coproc)(?![\w=(-])", "{0}"),
    (COMMAND + r"(?:declare|local|typeset|readonly)\s+(?:-[a-zA-Z]+\s+)*(-[a-zA-Z]*[Angul][a-zA-Z]*)", "declare/local {0}"),
    (COMMAND + r"wait\s+(?:\S+\s+)*?(-n)\b", "wait {0}"),
    (COMMAND + r"shopt\s+[^;|&]*\b(globstar|lastpipe|autocd|dirspell|checkjobs)\b", "shopt {0}"),
    (r"(?:\[\[?|\btest)\s+(?:!\s+)?(-v)\s", "test {0}"),
    (r"(?:&&|\|\|)\s*(-v)\s+\w", "test {0}"),
    (r"(\|&|&>>|;;&|;&)", "{0}"),
    (r"(?<!\$)(\{[A-Za-z_]\w*\})[<>]", "{0} redirection"),
    (r"(\{-?\d+\.\.-?\d+\.\.-?\d+\}|\{-?0\d+\.\.-?\d+\})", "brace range {0}"),
]

# bash 4 expansions, which also happen inside double quotes.
EXPANDED = [
    (r"(\$\{!?[\w@*]+(?:\[[^\]]*\])?(?:,,?|\^\^?)[^}]*\})", "case change {0}"),
    (r"(\$\{!?\w+(?:\[[^\]]*\])?@[QEPAaKkUuL]\})", "transformation {0}"),
    (r"(\$\{#?\w+\[\s*-\s*\d+\s*\])", "negative array index {0}"),
    (r"(\$\{\w+(?:\[[^\]]*\])?:(?![-+=?])[^:{}]*:\s*-[^}]*\})", "negative length {0}"),
    (r"(\$\{?(?:BASHPID|EPOCHSECONDS|EPOCHREALTIME))\b", "{0}"),
]


def views(text):
    """Split a script into two line lists, for finding commands and expansions without prose.

    Both keep the line numbers and drop comments. `code` also blanks everything quoted, and
    `expand` blanks only what bash takes literally. A blanked character becomes `_`.
    """
    code, expand = [], []
    stack = []  # open contexts: '"', "(" for $( ) and ( ), "{" for ${ }, "`"
    quote = None  # "'" or "$'" while inside one, which may span lines
    heredocs = []  # (delimiter, literal, strip tabs) still to be read
    body = False
    for line in text.split("\n"):
        if body:
            delimiter, literal, strip = heredocs[0]
            if (line.lstrip("\t") if strip else line) == delimiter:
                heredocs.pop(0)
                body = bool(heredocs)
                literal = True
            code.append("")
            expand.append("" if literal else line)
            continue
        c, e = [], []
        i = 0

        def take(count, in_code, in_expand):
            nonlocal i
            piece = line[i : i + count]
            c.append(piece if in_code else "_" * len(piece))
            e.append(piece if in_expand else "_" * len(piece))
            i += count

        while i < len(line):
            char, pair = line[i], line[i : i + 2]
            quoted = '"' in stack and stack[-1] not in ("(", "`")
            if quote:
                if quote == "$'" and char == "\\":
                    take(2, False, False)
                    continue
                if char == "'":
                    quote = None
                take(1, False, False)
            elif char == "\\":
                take(2, False, False)
            elif pair == "$(":
                stack.append("(")
                take(2, True, True)
            elif pair == "${":
                stack.append("{")
                take(2, not quoted, True)
            elif char == "`":
                stack.pop() if stack[-1:] == ["`"] else stack.append("`")
                take(1, True, True)
            elif char == '"':
                stack.pop() if stack[-1:] == ['"'] else stack.append('"')
                take(1, False, True)
            elif char == "}" and stack[-1:] == ["{"]:
                stack.pop()
                take(1, not ('"' in stack), True)
            elif quoted:
                take(1, False, True)
            elif pair == "$'" or char == "'":
                quote = "$'" if char == "$" else "'"
                take(len(quote), False, False)
            elif char == "#" and stack[-1:] != ["{"] and (i == 0 or line[i - 1] in " \t;|&()"):
                break
            elif char == "(":
                stack.append("(")
                take(1, True, True)
            elif char == ")" and stack[-1:] == ["("]:
                stack.pop()
                take(1, True, True)
            elif pair == "<<" and line[i : i + 3] != "<<<" and "((" not in line[:i]:
                found = re.match(r"<<(-?)\s*(\\|['\"])?([A-Za-z_][\w.-]*)['\"]?", line[i:])
                if found:
                    heredocs.append((found[3], bool(found[2]), bool(found[1])))
                    take(found.end(), True, True)
                else:
                    take(2, True, True)
            elif line[i : i + 3] == "<<<":
                take(3, True, True)
            else:
                take(1, True, True)
        code.append("".join(c))
        expand.append("".join(e))
        body = bool(heredocs)
    return code, expand


def read_options(line):
    """Yield the bash 4 options of each `read` on a line of code."""
    for command in re.finditer(COMMAND + r"read(?![\w=-])", line):
        words = re.split(r"[;&|<>)]", line[command.end() :])[0].split()
        while words and words[0].startswith("-") and words[0] != "--":
            flags = words.pop(0)[1:]
            for at, flag in enumerate(flags):
                if flag in "iN":
                    yield f"read -{flag}"
                if flag in "adinNptu":  # these take a value: the rest of the word, or the next one
                    value = flags[at + 1 :] or (words.pop(0) if words else "")
                    if flag == "t" and "." in value:
                        yield "a fractional read -t"
                    break


def bash4(text):
    """Return (line number, problem) for each construct bash 3.2 lacks."""
    code, expand = views(text)
    raw = text.split("\n")
    problems = []
    for number, (in_code, expanded) in enumerate(zip(code, expand), 1):
        found = [
            label.format(match[1])
            for patterns, line in ((IN_CODE, in_code), (EXPANDED, expanded))
            for pattern, label in patterns
            for match in re.finditer(pattern, line)
        ]
        found += read_options(in_code)
        # The format is normally single-quoted, so it is read from the raw line.
        if re.search(COMMAND + r"printf\s", in_code) and re.search(r"%\([^)]*\)T", raw[number - 1]):
            found.append("printf %()T")
        problems += [(number, f"{what} needs bash 4, and macOS ships 3.2") for what in found]
    return problems


def marker(lines):
    """Where the stage section starts."""
    return next((n for n, line in enumerate(lines) if line.startswith("# STAGES:")), None)


def library(lines):
    """Return (line number, problem) when the library differs from the template's."""
    template = TEMPLATE.read_text().split("\n")
    for number, expected in enumerate(template[: marker(template) + 1], 1):
        if number > len(lines) or lines[number - 1] != expected:
            return [(number, f"the library is changed: expected {expected!r}")]
    return []


def stage_count(text):
    """Return (line number, problem) when TOTAL_STAGES doesn't match the stages."""
    lines = text.split("\n")
    start = marker(lines)
    if start is None:
        return []  # library() has already failed
    stages, total = 0, None
    for number, line in list(enumerate(views(text)[0], 1))[start:]:
        stages += len(re.findall(COMMAND + r"stage(?=\s|$)(?!\s*\()", line))
        if re.search(r"\bTOTAL_STAGES=", line):
            total = (number, lines[number - 1].split("TOTAL_STAGES=", 1)[1].split("#")[0].strip(" ;\"'"))
    if total is None:
        return [(None, "the stage section never sets TOTAL_STAGES")]
    if not stages:
        return [(total[0], "there is no stage yet")]
    if total[1] != str(stages):
        return [(total[0], f"TOTAL_STAGES is {total[1]}, but the script has {stages} stage(s)")]
    return []


def syntax(path):
    """Return (line number, problem) for what `bash -n` rejects."""
    proc = subprocess.run([BASH, "-n", str(path)], capture_output=True, text=True)
    if proc.returncode == 0:
        return []
    found = re.search(r"line (\d+): (.*)", proc.stderr)
    if found:
        return [(int(found[1]), found[2])]
    return [(None, proc.stderr.strip())]


def new(path):
    """Write the library and an empty stage block to `path`."""
    template = TEMPLATE.read_text()
    head = template.split("\nrun_wizard() {\n", 1)[0]
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x") as out:
            out.write(f"{head}\n{STAGE_BLOCK}")
    except FileExistsError:
        print(f"{path} already exists, so nothing was written", file=sys.stderr)
        return 1
    path.chmod(path.stat().st_mode | 0o111)
    print(f"wrote {path}: add its stages, then run check")
    return 0


def check(path):
    """Report every problem in the wizard at `path`."""
    try:
        text = path.read_text()
    except (OSError, UnicodeDecodeError) as error:
        print(f"can't read {path}: {error}", file=sys.stderr)
        return 2
    broken = syntax(path)
    problems = library(text.split("\n")) + stage_count(text) + bash4(text) + broken
    for number, problem in problems:
        print(f"{path}:{number}: {problem}" if number else f"{path}: {problem}")

    failed = bool(problems)
    if shutil.which("shellcheck"):
        # Warnings and errors only: the library is fixed, so a style note on it could never be cleared.
        proc = subprocess.run(["shellcheck", "--severity=warning", str(path)], capture_output=True, text=True)
        if proc.returncode:
            print((proc.stdout + proc.stderr).strip())
            failed = True
    else:
        print("shellcheck: skipped, not installed")

    if failed:
        return 1
    print(f"{path}: passes")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["new", "check"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    sys.exit(new(args.path) if args.command == "new" else check(args.path))


if __name__ == "__main__":
    main()
