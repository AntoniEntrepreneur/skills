#!/usr/bin/env python3
"""Run a copy of test-skills.py over throwaway trees of fake suites. Exits non-zero on a failure."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RUNNER = Path(__file__).resolve().parent.parent / "test-skills.py"

PASSES = "print('ran')\n"
FAILS = "import sys\nsys.exit(1)\n"

failures = []


def check(name, condition, detail=""):
    """Record one assertion, printing it as it runs."""
    print(("ok   " if condition else "FAIL ") + name + (f": {detail}" if detail and not condition else ""))
    if not condition:
        failures.append(name)


def run(files):
    """Run the runner in a new tree holding `files`, from outside that tree."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        (root / "scripts").mkdir(parents=True)
        shutil.copy(RUNNER, root / "scripts" / RUNNER.name)
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text)
        return subprocess.run([sys.executable, str(root / "scripts" / RUNNER.name)], cwd=tmp, capture_output=True, text=True)


def main():
    """Run every case."""
    done = run({"skills/a/one/test/run.py": PASSES, "skills/b/two/test/run.py": PASSES})
    check("all suites passing exits 0", done.returncode == 0, done.stdout + done.stderr)
    check("every suite is found", "skills/a/one/test/run.py" in done.stdout and "skills/b/two/test/run.py" in done.stdout, done.stdout)

    done = run({"skills/a/one/test/run.py": FAILS, "skills/b/two/test/run.py": PASSES})
    check("one failing suite exits non-zero", done.returncode != 0, done.stdout)
    check("the suites after a failing one still run", "ran" in done.stdout, done.stdout)
    check("the failing suite is named at the end", done.stdout.rstrip().endswith("failed: skills/a/one/test/run.py"), done.stdout)

    done = run({"skills/a/one/test/run.py": PASSES, "skills/b/two/test/check_it.py": PASSES})
    check("a test folder without run.py exits non-zero", done.returncode != 0, done.stdout)
    check("the folder without run.py is named", "skills/b/two/test" in done.stdout, done.stdout)

    done = run({})
    check("finding no suites exits non-zero", done.returncode != 0, done.stdout)

    done = run({"skills/a/one/test/run.py": PASSES, "scripts/test/run.py": FAILS})
    check("the runner's own tests are run too", done.returncode != 0 and "scripts/test/run.py" in done.stdout, done.stdout)

    print(f"{len(failures)} failed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
