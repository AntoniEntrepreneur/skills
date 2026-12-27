#!/usr/bin/env python3
"""Run check.py against throwaway git repos. Exits non-zero on a failure.

Run it after changing check.py.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

CHECK = Path(__file__).resolve().parent.parent / "check.py"

# The developer's own git config (signing, hooks, default branch) stays out of the throwaway repos.
ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)

failures = []


def check(name, condition, detail=""):
    """Record one assertion, printing it as it runs."""
    print(("ok   " if condition else "FAIL ") + name + (f": {detail}" if detail and not condition else ""))
    if not condition:
        failures.append(name)


class Fixture:
    """A throwaway git repo on branch `main` with `files` committed."""

    def __init__(self, tmp, files=None):
        """Create the repo and commit `files`."""
        self.tmp = Path(tmp).resolve()
        self.root = self.tmp / "repo"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.write(files or {})
        self.commit()

    def write(self, files, root=None):
        """Write `files` (path to text) under the repo, or under another worktree."""
        for path, text in files.items():
            target = (root or self.root) / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)

    def git(self, *args, cwd=None):
        """Run git in the repo."""
        identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(["git", *identity, *args], cwd=cwd or self.root, env=ENV, check=True, capture_output=True)

    def commit(self):
        """Commit everything in the working tree."""
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "c")

    def run(self, *args, cwd=None):
        """Run check.py in the repo and return the completed process."""
        return subprocess.run([sys.executable, str(CHECK), *args], cwd=cwd or self.root, env=ENV, capture_output=True, text=True)


def next_number(name, f, expected, *args, cwd=None):
    """Assert what `--next-adr` prints."""
    out = f.run("--next-adr", *args, cwd=cwd)
    check(name, out.returncode == 0 and out.stdout.strip() == expected, f"{out.returncode} {out.stdout!r} {out.stderr}")


def test_next_adr_current_branch():
    """The next number follows the highest one in the checkout."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, {"docs/adr/0001-a.md": "# A\n", "docs/adr/0002-b.md": "# B\n"})
        next_number("next: after the highest", f, "0003")


def test_next_adr_other_local_branch():
    """A number used only on another local branch is taken."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, {"docs/adr/0001-a.md": "# A\n"})
        f.git("switch", "-q", "-c", "other")
        f.write({"docs/adr/0002-b.md": "# B\n"})
        f.commit()
        f.git("switch", "-q", "main")
        next_number("next: other local branch", f, "0003")


def test_next_adr_remote_branch():
    """A number used only on a remote branch is taken."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, {"docs/adr/0001-a.md": "# A\n"})
        f.git("switch", "-q", "-c", "other")
        f.write({"docs/adr/0007-b.md": "# B\n"})
        f.commit()
        f.git("update-ref", "refs/remotes/origin/theirs", "HEAD")
        f.git("switch", "-q", "main")
        f.git("branch", "-q", "-D", "other")
        next_number("next: remote branch", f, "0008")


def test_next_adr_uncommitted_in_other_worktree():
    """A number used only by an uncommitted file in another worktree is taken, asked from either side."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, {"docs/adr/0001-a.md": "# A\n"})
        other = f.tmp / "other"
        f.git("worktree", "add", "-q", "-b", "other", str(other))
        f.write({"docs/adr/0004-draft.md": "# Draft\n"}, root=other)
        next_number("next: uncommitted in another worktree", f, "0005")
        next_number("next: asked from the linked worktree", f, "0005", cwd=other)


def test_next_adr_from_a_subdirectory():
    """With no directory named, the repo's docs/adr is numbered from anywhere in it."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, {"docs/adr/0007-a.md": "# A\n", "src/a.txt": "x\n"})
        next_number("next: run from a subdirectory", f, "0008", cwd=f.root / "src")


def test_next_adr_context_directory():
    """A context's ADR directory has its own sequence, named from the root or from inside the context."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, {"docs/adr/0009-a.md": "# A\n", "src/billing/docs/adr/0001-b.md": "# B\n"})
        next_number("next: context directory", f, "0002", "src/billing/docs/adr")
        next_number("next: run inside the context", f, "0002", "docs/adr", cwd=f.root / "src" / "billing")


def test_no_adrs_and_no_glossary():
    """A repo with neither passes and starts numbering at 0001."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, {"README.md": "# Widget\n"})
        next_number("empty repo: next", f, "0001")
        out = f.run()
        check("empty repo: check passes", out.returncode == 0 and ": error: " not in out.stdout, out.stdout + out.stderr)


def test_outside_git():
    """A folder that is not a git repo is still checked and numbered."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "docs" / "adr").mkdir(parents=True)
        (root / "docs" / "adr" / "0003-a.md").write_text("# A\n")
        run = lambda *args: subprocess.run([sys.executable, str(CHECK), *args], cwd=root, env=ENV, capture_output=True, text=True)
        out = run("--next-adr")
        check("no git: next", out.stdout.strip() == "0004", out.stdout + out.stderr)
        check("no git: check passes", run().returncode == 0)


def errors(name, f, *expected):
    """Assert that the check fails and prints each `expected` line start."""
    out = f.run()
    check(f"{name}: exit 1", out.returncode == 1, f"{out.returncode} {out.stdout!r} {out.stderr}")
    lines = out.stdout.splitlines()
    for start in expected:
        check(f"{name}: {start}", any(line.startswith(start) for line in lines), out.stdout)
    found = [line for line in lines if ": error: " in line]
    check(f"{name}: nothing else", len(found) == len(expected), out.stdout)


def passes(name, f):
    """Assert that the check passes without warnings."""
    out = f.run()
    check(name, out.returncode == 0 and ": error: " not in out.stdout and ": warning: " not in out.stdout, out.stdout + out.stderr)


def test_duplicate_adr_number():
    """Two files with one number in one directory fail; two directories each have their own numbers."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, {"docs/adr/0001-a.md": "# A\n", "src/billing/docs/adr/0001-b.md": "# B\n"})
        passes("duplicate number: separate directories", f)
        f.write({"docs/adr/0001-c.md": "# C\n"})
        errors("duplicate number", f, "docs/adr/0001-c.md:1: error: ADR number 0001 is also used by docs/adr/0001-a.md")


def test_broken_adr_link():
    """A link to a missing ADR is reported with its line, wherever it is written."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(
            tmp,
            {
                "docs/adr/0001-a.md": "# A\n\nReplaces [the old one](./0000-old.md).\n",
                "README.md": "# W\n\n[why](docs/adr/0002-gone.md#context)\n\n[ref]: /docs/adr/0003-gone.md\n",
            },
        )
        errors(
            "broken link",
            f,
            "docs/adr/0001-a.md:3: error: broken ADR link: ./0000-old.md",
            "README.md:3: error: broken ADR link: docs/adr/0002-gone.md#context",
            "README.md:5: error: broken ADR link: /docs/adr/0003-gone.md",
        )


def test_links_that_are_not_broken():
    """Working links, the directory itself, web URLs, examples in code and other links are left alone."""
    with tempfile.TemporaryDirectory() as tmp:
        text = (
            "[a](docs/adr/0001-a.md) [dir](docs/adr/) [web](https://x.test/adr/0009-x.md) [other](gone.md)\n"
            "`[x](docs/adr/0009-x.md)`\n\n```md\n[x](docs/adr/0009-x.md)\n```\n"
        )
        f = Fixture(tmp, {"docs/adr/0001-a.md": "# A\n", "README.md": text})
        passes("links: none broken", f)


GLOSSARY = """# Shop

## Language

**Order**:
A request to buy, sent by a **Customer**.

**Customer**:
A person who places **Orders**.
_Avoid_: Client

## Relationships

- A **Customer** has many **Orders**
"""


def test_good_glossary():
    """Plural bold terms resolve, and a term without `_Avoid_` is fine."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, {"GLOSSARY.md": GLOSSARY})
        passes("glossary: clean", f)


def test_duplicate_term():
    """One term defined twice in one glossary fails; two contexts may each define it."""
    with tempfile.TemporaryDirectory() as tmp:
        entry = "**Order**:\nA request.\n"
        f = Fixture(tmp, {"src/a/GLOSSARY.md": entry, "src/b/GLOSSARY.md": entry})
        passes("duplicate term: separate contexts", f)
        f.write({"GLOSSARY.md": entry + "\n**order**:\nAnother.\n"})
        errors("duplicate term", f, "GLOSSARY.md:4: error: duplicate term 'order', first defined on line 1")


def test_bold_term_without_entry():
    """A bold term that no glossary defines fails, once per line it is on."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, {"GLOSSARY.md": GLOSSARY + "- An **Invoice** covers one **Order**\n"})
        errors("no entry", f, "GLOSSARY.md:15: error: bold term 'Invoice' has no entry")
        f.write({"src/billing/GLOSSARY.md": "**Invoice**:\nA bill for an **Order**.\n"})
        passes("no entry: defined in another context", f)


def test_long_definition():
    """A definition over two sentences warns and still passes."""
    with tempfile.TemporaryDirectory() as tmp:
        text = "**Order**:\nA request to buy, e.g. a cart. It has lines.\n\n**Cart**:\nOne. Two.\nThree.\n_Avoid_: Basket. Bag. Box.\n"
        f = Fixture(tmp, {"GLOSSARY.md": text})
        out = f.run()
        warnings = [line for line in out.stdout.splitlines() if ": warning: " in line]
        check("long definition: exit 0", out.returncode == 0, out.stdout + out.stderr)
        check(
            "long definition: one warning, on the term's line",
            len(warnings) == 1 and warnings[0].startswith("GLOSSARY.md:4: warning: long definition of 'Cart'"),
            out.stdout,
        )


def test_installed_skills_and_ignored_files():
    """Installed skill copies and ignored folders are not the project's own documents."""
    with tempfile.TemporaryDirectory() as tmp:
        bad = "See **Nothing** and [x](docs/adr/0009-x.md).\n"
        f = Fixture(
            tmp,
            {".gitignore": "vendor/\n", ".claude/skills/s/GLOSSARY.md": bad, ".agents/skills/s/GLOSSARY.md": bad},
        )
        f.write({"vendor/GLOSSARY.md": bad, "node_modules/p/GLOSSARY.md": bad})
        passes("skipped folders", f)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    sys.exit(1 if failures else 0)
