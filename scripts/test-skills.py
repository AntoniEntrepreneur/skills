#!/usr/bin/env python3
"""Find and run every skill's tests. Exits non-zero if any fail."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    """Run every suite, even after one fails, and name the failed ones last.

    A test folder without a run.py counts as failed, and so does finding no suite at all.
    """
    folders = sorted([*ROOT.glob("skills/*/*/test"), *ROOT.glob("scripts/test")])
    failed = []
    for folder in folders:
        suite = folder / "run.py"
        name = suite.relative_to(ROOT).as_posix()
        print(f"== {name}", flush=True)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        if not suite.is_file():
            print(f"missing: {name}")
            failed.append(name)
        elif subprocess.run([sys.executable, str(suite)], cwd=ROOT, env=env).returncode:
            failed.append(name)
    if not folders:
        sys.exit("no test suites found")
    if failed:
        print("failed: " + ", ".join(failed))
        sys.exit(1)
    print("all suites passed")


if __name__ == "__main__":
    main()
