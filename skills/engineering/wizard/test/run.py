#!/usr/bin/env python3
"""Run wizard.py against wizards in a throwaway folder, with a fake `shellcheck`.

Exits non-zero on a failure. Run it after changing wizard.py or template.sh.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WIZARD = HERE.parent / "wizard.py"
BASH = "/bin/bash"  # 3.2 on macOS, which is what a wizard has to run on

STAGE = 'stage "Keys"\nask KEY "Paste the key:"\nwrite_env KEY "$KEY"\n'

failures = []


def check(name, condition, detail=""):
    """Record one assertion, printing it as it runs."""
    print(("ok   " if condition else "FAIL ") + name + (f": {detail}" if detail and not condition else ""))
    if not condition:
        failures.append(name)


def run(root, *args, path=""):
    """Run wizard.py from `root`, with only `path` on PATH."""
    proc = subprocess.run(
        [sys.executable, str(WIZARD), *args],
        cwd=root,
        env={"PATH": path, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
    )
    return proc.returncode, proc.stdout + proc.stderr


def author(root, stages=STAGE, total=1, name="w.sh"):
    """Make a wizard with `new`, then fill in its stage block the way an agent does."""
    target = root / name
    target.unlink(missing_ok=True)
    code, out = run(root, "new", name)
    assert code == 0, out
    text = target.read_text()
    assert "TOTAL_STAGES=0\n" in text and "\nfinish\n" in text, text
    head, tail = text.rsplit("\nfinish\n", 1)
    stages_head = head.rsplit("run_wizard() {", 1)
    body = stages_head[1].replace("TOTAL_STAGES=0", f"TOTAL_STAGES={total}")
    target.write_text(f"{stages_head[0]}run_wizard() {{{body}\n{stages}\nfinish\n{tail}")
    return target


def line_of(path, needle):
    """The number of the last line holding `needle`."""
    return max(n for n, line in enumerate(path.read_text().split("\n"), 1) if needle in line)


def fails_at(root, name, target, needle, says):
    """`check` must fail, saying `says` on the line that holds `needle`."""
    code, out = run(root, "check", target.name)
    where = f"{target.name}:{line_of(target, needle)}:"
    found = any(line.startswith(where) and says in line for line in out.split("\n"))
    check(name, code == 1 and found, f"exit {code}, wanted {where} {says!r}, got\n{out}")


def test_new(root):
    code, out = run(root, "new", "scripts/setup.sh")
    target = root / "scripts" / "setup.sh"
    check("new writes a wizard, making its folder", code == 0 and target.is_file(), out)
    check("new makes it executable", os.access(target, os.X_OK))
    text = target.read_text()
    check("new leaves the example stage out", "Stripe" not in text and "TOTAL_STAGES=0\n" in text)
    check("new carries the library", "\nask_secret() {" in text and "\nfinish() {" in text)

    target.write_text("mine\n")
    code, out = run(root, "new", "scripts/setup.sh")
    check("new refuses to overwrite a file", code == 1 and "exists" in out and target.read_text() == "mine\n", out)


def test_passes(root):
    target = author(root)
    code, out = run(root, "check", target.name)
    check("a wizard from new passes once stages are added", code == 0, out)
    check("check says shellcheck was skipped when it isn't installed", "shellcheck: skipped" in out, out)

    # No write_env here: its mktemp ignores TMPDIR on macOS, which a sandbox refuses.
    author(root, 'stage "Keys"\nask KEY "Paste the key:"\nsay "got $KEY"\n')
    proc = subprocess.run(
        [BASH, str(target)], cwd=root, env={"PATH": "/usr/bin:/bin"}, input="\nvalue\n", capture_output=True, text=True
    )
    done = proc.returncode == 0 and "got value" in proc.stdout and "Setup complete" in proc.stdout
    check("that wizard runs under /bin/bash", done, proc.stdout + proc.stderr)

    words = (
        'stage "Keys"\n'
        "# mapfile and read -i are bash 4\n"
        'say "Never mapfile here; declare -A is out |& so is read -i"\n'
        "note 'the ${x,,} form'  # ${x^^}\n"
        "IFS=',' read -r -a parts <<< 'a,b'\n"
        'say "${KEY:-none} ${KEY: -1} ${KEY:1:2} ${parts[@]}"\n'
        "cat <<'EOF'\n"
        "mapfile -t lines\n"
        "EOF\n"
    )
    code, out = run(root, "check", author(root, words).name)
    check("words about bash 4 in comments, strings and heredocs pass", code == 0, out)


def test_library(root):
    target = author(root)
    target.write_text(target.read_text().replace('say()  { printf', 'say()  { echo; printf'))
    fails_at(root, "a changed library fails at the changed line", target, "say()  {", "library")

    target = author(root)
    target.write_text(target.read_text().replace("set -euo pipefail\n", ""))
    code, out = run(root, "check", target.name)
    check("a deleted library line fails", code == 1 and f"{target.name}:9:" in out, out)


def test_stage_count(root):
    target = author(root, total=2)
    fails_at(root, "a wrong stage count fails", target, "TOTAL_STAGES=2", "1 stage")

    target = author(root, stages="")
    target.write_text(target.read_text().replace("TOTAL_STAGES=1", "TOTAL_STAGES=0"))
    code, out = run(root, "check", target.name)
    check("a wizard with no stage fails", code == 1 and "no stage" in out, out)

    target = author(root)
    target.write_text(target.read_text().replace("TOTAL_STAGES=1\n", ""))
    code, out = run(root, "check", target.name)
    check("a missing TOTAL_STAGES fails", code == 1 and "TOTAL_STAGES" in out, out)


def test_syntax(root):
    target = author(root, STAGE + "if true; then\n  say hi\nfi fi\n")
    fails_at(root, "a syntax error fails at its line", target, "fi fi", "syntax")


BASH4 = [
    'read -r -e -i "default" KEY',
    "read -ei x KEY",
    "read -N 1 KEY",
    "read -t 0.5 KEY",
    "declare -A map",
    "local -n ref=KEY",
    "IFS= mapfile -t lines < .env",
    "true && readarray lines < .env",
    "coproc cat",
    'say "${KEY,,}"',
    "KEY=${KEY^^}",
    'say "${KEY@Q}"',
    'say "${parts[-1]}"',
    'say "${KEY:1:-1}"',
    "make |& tee log",
    "make &>> log",
    "case x in x) say a ;& esac",
    "shopt -s globstar",
    "wait -n",
    "[[ -v KEY ]] || say unset",
    "printf '%(%Y)T\\n' -1",
    'say "$EPOCHSECONDS"',
    "exec {fd}>log",
    "for i in {01..10}; do :; done",
    'say "$(mapfile -t l; echo)"',
]


def test_bash4(root):
    for construct in BASH4:
        target = author(root, f'stage "Keys"\n{construct}\n')
        fails_at(root, f"bash 4 fails at its line: {construct}", target, construct, "bash")


def test_shellcheck(root):
    bin_dir = root / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "shellcheck"
    fake.write_text(f"#!{sys.executable}\nimport sys\nprint('clean' if 'w.sh' in sys.argv[-1] else 'SC2086 here')\nsys.exit('w.sh' not in sys.argv[-1])\n")
    fake.chmod(0o755)
    author(root)
    code, out = run(root, "check", "w.sh", path=str(bin_dir))
    check("check runs shellcheck when installed", code == 0 and "shellcheck: skipped" not in out, out)

    author(root, name="bad.sh")
    code, out = run(root, "check", "bad.sh", path=str(bin_dir))
    check("shellcheck findings fail the check", code == 1 and "SC2086 here" in out, out)


def test_real_shellcheck(root):
    found = shutil.which("shellcheck")
    if not found:
        print("skip real shellcheck: not installed")
        return
    author(root)
    code, out = run(root, "check", "w.sh", path=os.path.dirname(found))
    check("the library passes the real shellcheck", code == 0, out)


def test_missing(root):
    code, out = run(root, "check", "nope.sh")
    check("check on a missing file says so", code == 2 and "nope.sh" in out and "Traceback" not in out, out)


def main():
    for test in [test_new, test_passes, test_library, test_stage_count, test_syntax, test_bash4, test_shellcheck, test_real_shellcheck, test_missing]:
        root = Path(tempfile.mkdtemp())
        try:
            test(root)
        except Exception as error:  # a broken case must not hide the rest
            check(test.__name__, False, repr(error))
        finally:
            shutil.rmtree(root)
    if failures:
        sys.exit(f"{len(failures)} failed")


if __name__ == "__main__":
    main()
