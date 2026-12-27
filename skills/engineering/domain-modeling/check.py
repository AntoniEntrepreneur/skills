#!/usr/bin/env python3
"""Check a project's ADRs and glossaries, or pick the next ADR number.

Run it from anywhere in the project.

check.py                  report problems as `file:line: error|warning: message`; exit 1 on an error
check.py --next-adr [DIR] print the next free number for the ADR directory DIR (default docs/adr)
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

ADR_NAME = re.compile(r"^(\d+)-.*\.md$")
# `**Term**:`, `**Term:**` or `**Term** _(source)_:` at the start of a line.
ENTRY = re.compile(r"^\*\*([^*]+?)(?::\*\*|\*\*[^:*]{0,60}:)(.*)$")
BOLD = re.compile(r"\*\*([^*]+?)\*\*")
CODE = re.compile(r"(`+).*?\1")
FENCE = re.compile(r"^\s*(```|~~~)")
# The target of `[text](target)` and of a `[label]: target` reference.
LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?[^)]*\)|^\s*\[[^\]]+\]:\s*<?([^\s>]+)")
SENTENCE_END = re.compile(r"[.!?][\"')*_]*(?=\s+[\"'(*_]*[A-Z]|\s*$)")
# Installed skills and tool folders hold other people's documents.
SKIPPED = (".claude/", ".agents/skills/")


def git(cwd, *args):
    """Run git and return its output lines, or nothing when it fails."""
    done = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=cwd, capture_output=True, text=True)
    return done.stdout.splitlines() if done.returncode == 0 else []


def project_root():
    """Return the repo's top level, or the current folder outside git."""
    top = git(Path.cwd(), "rev-parse", "--show-toplevel")
    return Path(top[0] if top else Path.cwd()).resolve()


def markdown_files(root):
    """Return the project's markdown files as sorted root-relative paths, ignored ones left out."""
    files = git(root, "ls-files", "--cached", "--others", "--exclude-standard")
    if not files:
        files = [path.relative_to(root).as_posix() for path in root.rglob("*.md")]
    return sorted(
        {
            f
            for f in files
            if f.endswith(".md")
            and not f.startswith(SKIPPED)
            and "node_modules" not in f.split("/")
            and (root / f).is_file()
        }
    )


def adr_numbers(root, directory):
    """Return every number used in `directory` by any local or remote branch or any worktree."""
    names = []
    for ref in git(root, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes"):
        names += git(root, "ls-tree", "-r", "--name-only", ref, "--", directory + "/")
    worktrees = [line[len("worktree ") :] for line in git(root, "worktree", "list", "--porcelain") if line.startswith("worktree ")]
    # Reading the disk picks up files that are not committed yet.
    for tree in [root, *map(Path, worktrees)]:
        folder = tree / directory
        if folder.is_dir():
            names += [path.name for path in folder.iterdir()]
    matches = (ADR_NAME.match(os.path.basename(name)) for name in names)
    return [int(match.group(1)) for match in matches if match]


def prose_lines(text):
    """Return (number, line) for each line, with code blocks and code spans blanked."""
    fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            fenced = not fenced
            line = ""
        yield number, "" if fenced else CODE.sub("`code`", line)


def read(root, path):
    """Return the prose lines of a project file."""
    return list(prose_lines((root / path).read_text(encoding="utf-8", errors="replace")))


def duplicate_numbers(files):
    """Yield an error for each ADR whose number an earlier file in the same directory has."""
    first = {}
    for path in files:
        folder, _, name = path.rpartition("/")
        match = ADR_NAME.match(name)
        if match and os.path.basename(folder) == "adr":
            key = (folder, int(match.group(1)))
            if key in first:
                yield path, 1, "error", f"ADR number {match.group(1)} is also used by {first[key]}"
            else:
                first[key] = path


def broken_links(root, files):
    """Yield an error for each link to an ADR file that is not there."""
    for path in files:
        source = root / path
        for number, line in read(root, path):
            for match in LINK.finditer(line):
                link = match.group(1) or match.group(2)
                target = unquote(link.split("#")[0].split("?")[0])
                if not target.endswith(".md") or re.match(r"[a-z][a-z0-9+.-]*:", target):
                    continue
                base = root if target.startswith("/") else source.parent
                resolved = Path(os.path.normpath(base / target.lstrip("/")))
                beside = source.parent.name == "adr" and ADR_NAME.match(resolved.name)
                if (resolved.parent.name == "adr" or beside) and not resolved.exists():
                    yield path, number, "error", f"broken ADR link: {link}"


def entries(lines):
    """Return (term, line number, definition) for each glossary entry."""
    found = []
    definition = None
    for number, line in lines:
        match = ENTRY.match(line)
        if match:
            definition = [match.group(2)]
            found.append((match.group(1).strip(), number, definition))
        elif not line.strip() or line.startswith(("#", "_Avoid_", "- ")):
            definition = None
        elif definition is not None:
            definition.append(line)
    return [(term, number, " ".join(part.strip() for part in text).strip()) for term, number, text in found]


def defines(terms, word):
    """Tell whether the bold `word`, possibly a plural, names one of `terms`."""
    word = word.strip().rstrip(":").lower()
    singulars = [word, word[:-1] if word.endswith("s") else word, word[:-2] if word.endswith("es") else word]
    if word.endswith("ies"):
        singulars.append(word[:-3] + "y")
    return any(candidate in terms for candidate in singulars)


def glossary_problems(root, files):
    """Yield duplicate terms, bold terms with no entry and long definitions."""
    glossaries = {path: read(root, path) for path in files if os.path.basename(path) == "GLOSSARY.md"}
    parsed = {path: entries(lines) for path, lines in glossaries.items()}
    # One context may bold a term that another context defines.
    known = {term.lower() for found in parsed.values() for term, _, _ in found}
    for path, lines in glossaries.items():
        first = {}
        for term, number, definition in parsed[path]:
            if term.lower() in first:
                yield path, number, "error", f"duplicate term '{term}', first defined on line {first[term.lower()]}"
            else:
                first[term.lower()] = number
            sentences = len(SENTENCE_END.findall(definition))
            if sentences > 2:
                yield path, number, "warning", f"long definition of '{term}': {sentences} sentences, keep it to two"
        for number, line in lines:
            entry = ENTRY.match(line)
            rest = entry.group(2) if entry else line
            for word in BOLD.findall(rest):
                if not defines(known, word):
                    yield path, number, "error", f"bold term '{word.rstrip(':')}' has no entry"


def main():
    """Parse the command line and run one of the two jobs."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--next-adr", nargs="?", const="", metavar="DIR", help="print the next free ADR number for DIR")
    args = parser.parse_args()
    root = project_root()

    if args.next_adr is not None:
        named = Path(args.next_adr).resolve() if args.next_adr else root / "docs" / "adr"
        directory = os.path.relpath(named, root)
        print(f"{max(adr_numbers(root, Path(directory).as_posix()), default=0) + 1:04d}")
        return 0

    files = markdown_files(root)
    problems = [*duplicate_numbers(files), *broken_links(root, files), *glossary_problems(root, files)]
    for path, number, level, message in sorted(problems, key=lambda p: (p[0], p[1])):
        print(f"{path}:{number}: {level}: {message}")
    errors = sum(level == "error" for _, _, level, _ in problems)
    print(f"{errors} error(s), {len(problems) - errors} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
