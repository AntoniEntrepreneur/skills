#!/usr/bin/env python3
"""Run setup.py and wizard.sh against throwaway git repos, a local pack repo and fake tools.

Exits non-zero on a failure. Run it after changing setup.py, git_guard.py or wizard.sh.
"""

import hashlib
import json
import os
import pty
import re
import select
import shlex
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETUP = HERE.parent / "setup.py"
GUARD = HERE.parent / "git_guard.py"
WIZARD = HERE.parent / "wizard.sh"

# Every fake logs its argv to FAKE_LOG. `gh` serves FAKE_TAGS and FAKE_LABELS, `codex` prints FAKE_CODEX,
# and a tool named in FAKE_FAIL exits 1.
FAKE = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import json, os, sys
    tool = os.path.basename(sys.argv[0])
    with open(os.environ["FAKE_LOG"], "a") as log:
        log.write(json.dumps([tool, *sys.argv[1:]]) + "\\n")
    if tool in os.environ.get("FAKE_FAIL", "").split(","):
        print(f"{tool} broke", file=sys.stderr)
        sys.exit(1)
    if tool == "gh" and sys.argv[1:2] == ["api"]:
        print(os.environ.get("FAKE_TAGS", ""))
    if tool == "gh" and sys.argv[1:3] == ["label", "list"]:
        print(os.environ.get("FAKE_LABELS", "[]"))
    if tool == "codex":
        if not os.environ.get("FAKE_CODEX"):
            sys.exit(127)
        print(os.environ["FAKE_CODEX"])
    """
)

PACK_FILES = {
    ".sandcastle/main.mts": "main\n",
    ".sandcastle/run.sh": "#!/bin/sh\n",
    ".sandcastle/lib/projectConfig.mts": "config\n",
    ".sandcastle/pr-prompt.md": "use the pr skill\n",
    ".sandcastle/implement-prompt.md": "use the tdd skill\n",
    ".sandcastle/sandcastle.mk": "sandcastle:\n\tnpm run sandcastle\n",
    "patches/@ai-hero+sandcastle+0.12.0.patch": "patch\n",
}

GOOD_DOCKERFILE = textwrap.dedent(
    """\
    FROM node:22
    ARG AGENT_UID=1000
    ARG AGENT_GID=1000
    RUN apt-get install -y git gh python3
    USER ${AGENT_UID}:${AGENT_GID}
    RUN curl -fsSL https://claude.ai/install.sh | bash
    RUN curl -fsSL https://antigravity.google/cli/install.sh | bash
    RUN npm install -g --prefix /home/agent/.local @openai/codex@0.169.0 \\
      && mkdir -p /home/agent/.codex/sessions
    ENV PATH="/home/agent/.local/bin:$PATH"
    ENTRYPOINT ["sleep", "infinity"]
    """
)

failures = []


def check(name, condition, detail=""):
    """Record one assertion, printing it as it runs."""
    print(("ok   " if condition else "FAIL ") + name + (f": {detail}" if detail and not condition else ""))
    if not condition:
        failures.append(name)


def git(cwd, *args):
    """Run git in a folder."""
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)


def write_tree(root, files):
    """Write {path: text} under root."""
    for path, text in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)


def make_pack(where, tag, files, manifest_extra=None, example_dockerfile=GOOD_DOCKERFILE):
    """Create a local pack repo whose `tag` holds `files` and a manifest listing them."""
    where.mkdir(parents=True)
    write_tree(where, files)
    write_tree(where, {"examples/iletobedzie/Dockerfile": example_dockerfile})
    manifest = {"engineVersion": "0.12.0", "sourceCommit": "abc", "files": sorted(files), "projectFiles": [".sandcastle/Dockerfile"]}
    manifest.update(manifest_extra or {})
    (where / "manifest.json").write_text(json.dumps(manifest))
    if (where / ".sandcastle/run.sh").is_file():
        (where / ".sandcastle/run.sh").chmod(0o755)
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", tag)
    git(where, "tag", tag)


class Fixture:
    """A throwaway project repo, a local pack repo, a staging folder and the fake tools on PATH."""

    def __init__(self, tmp, files=None, pack_files=None, manifest_extra=None, tag="v1"):
        """Create the project with `files`, and a pack tagged `tag`."""
        self.tmp = Path(tmp)
        self.root = self.tmp / "repo"
        self.root.mkdir()
        self.packs = self.tmp / "packs"
        self.pack_repo = self.packs / tag
        make_pack(self.pack_repo, tag, pack_files or PACK_FILES, manifest_extra)
        self.staging = self.tmp / "staging"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for tool in ("gh", "npm", "npx", "node", "codex"):
            path = self.bin / tool
            path.write_text(FAKE)
            path.chmod(0o755)
        self.log = self.tmp / "calls.log"
        self.log.touch()
        self.env = {"FAKE_TAGS": tag, "FAKE_LOG": str(self.log), "SANDCASTLE_PACK_URL": str(self.pack_repo)}
        write_tree(self.root, files or {})
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "init")

    def setup(self, *args, **env):
        """Run setup.py in the repo and return the completed process."""
        full = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", **self.env, **env}
        return subprocess.run([sys.executable, str(SETUP), *args], cwd=self.root, env=full, capture_output=True, text=True)

    def calls(self, tool):
        """Return the argv of every call a fake tool received."""
        return [c[1:] for c in map(json.loads, self.log.read_text().splitlines()) if c[0] == tool]

    def read(self, path):
        """Return a project file's text."""
        return (self.root / path).read_text()

    def install(self):
        """Fetch, copy and record: the state a finished install leaves behind."""
        for args in (("fetch", str(self.staging)), ("copy", str(self.staging), "--apply"), ("record", str(self.staging), "--apply")):
            out = self.setup(*args)
            assert out.returncode == 0, (args, out.stderr)


def sha(text):
    """Return the hex SHA-256 of a string."""
    return hashlib.sha256(text.encode()).hexdigest()


def test_probe_install():
    """A fresh repo probes as an install."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Fixture(tmp).setup("probe")
        check("probe install: exit 0", out.returncode == 0, out.stderr)
        facts = json.loads(out.stdout)
        check("probe install: mode", facts["mode"] == "install" and facts["version"] is None, facts)


def test_source_repo_stops():
    """The loop's source repo stops probe and fetch with exit 2, before any clone."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files={".sandcastle/lib/exportPlan.mts": "x\n"})
        check("source: probe exit 2", f.setup("probe").returncode == 2)
        out = f.setup("fetch", str(f.staging))
        check("source: fetch exit 2", out.returncode == 2 and "source" in out.stderr, out.stderr)
        check("source: no clone", not f.staging.exists())


def test_fetch():
    """Fetch takes the newest tag from gh, clones it and records the version."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        out = f.setup("fetch", str(f.staging))
        check("fetch: exit 0", out.returncode == 0, out.stderr)
        check("fetch: asked gh for tags", f.calls("gh") and f.calls("gh")[0][:2] == ["api", "repos/AntoniEntrepreneur/sandcastle-loop/tags"], f.calls("gh"))
        check("fetch: cloned", (f.staging / "pack/manifest.json").is_file())
        check("fetch: version", (f.staging / "version").read_text().strip() == "v1")
        check("fetch: install", "install" in out.stdout, out.stdout)
        check("fetch: notes fallback", "built-in table" in out.stdout, out.stdout)
        again = f.setup("fetch", str(f.staging))
        check("fetch: refuses a used staging folder", again.returncode != 0)


def test_fetch_named_version_and_no_tags():
    """A named version skips gh; no tags at all stops."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        out = f.setup("fetch", str(f.staging), "--version", "v1")
        check("fetch named: exit 0", out.returncode == 0, out.stderr)
        check("fetch named: no gh", f.calls("gh") == [])
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        out = f.setup("fetch", str(f.staging), FAKE_TAGS="")
        check("fetch no tags: stops", out.returncode != 0 and "no tags" in out.stderr, out.stderr)
        inside = f.setup("fetch", str(f.root / "stage"))
        check("fetch: refuses a repo path", inside.returncode != 0 and not (f.root / "stage").exists())


def test_copy_and_record_install():
    """Copy plans, then writes every pack file and the guard; record hashes them all."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        f.setup("fetch", str(f.staging))
        dry = f.setup("copy", str(f.staging))
        check("copy dry: plans guard", "create .agents/hooks/git_guard.py" in dry.stdout, dry.stdout)
        check("copy dry: wrote nothing", not (f.root / ".sandcastle/main.mts").exists())
        early = f.setup("record", str(f.staging), "--apply")
        check("record: refuses before copy", early.returncode != 0 and "copy" in early.stderr, early.stderr)
        out = f.setup("copy", str(f.staging), "--apply")
        check("copy: exit 0", out.returncode == 0, out.stderr)
        check("copy: pack file", f.read(".sandcastle/main.mts") == "main\n")
        check("copy: guard from the skill", f.read(".agents/hooks/git_guard.py") == GUARD.read_text())
        check("copy: mode kept", os.access(f.root / ".sandcastle/run.sh", os.X_OK) and not os.access(f.root / ".sandcastle/main.mts", os.X_OK))
        out = f.setup("record", str(f.staging), "--apply")
        check("record: exit 0", out.returncode == 0, out.stderr)
        record = json.loads(f.read(".sandcastle/pack.json"))
        check("record: version", record["version"] == "v1" and record["engineVersion"] == "0.12.0", record)
        check("record: hashes", record["files"][".sandcastle/main.mts"] == sha("main\n") and ".agents/hooks/git_guard.py" in record["files"])
        facts = json.loads(f.setup("probe").stdout)
        check("probe after: update", facts["mode"] == "update" and facts["version"] == "v1", facts)


def test_guard_and_overwrite():
    """An edited pack file shows in guard, blocks copy, and goes through only with --overwrite."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        f.install()
        check("guard clean: exit 0", f.setup("guard", str(f.staging)).returncode == 0)
        (f.root / ".sandcastle/main.mts").write_text("main\nlocal edit\n")
        out = f.setup("guard", str(f.staging))
        check("guard edited: exit 3", out.returncode == 3, out.returncode)
        check("guard edited: diff", "-local edit" in out.stdout and "edited .sandcastle/main.mts" in out.stdout, out.stdout)
        blocked = f.setup("copy", str(f.staging), "--apply")
        check("copy edited: blocked", blocked.returncode != 0 and ".sandcastle/main.mts" in blocked.stderr, blocked.stderr)
        check("copy edited: kept edit", "local edit" in f.read(".sandcastle/main.mts"))
        out = f.setup("copy", str(f.staging), "--apply", "--overwrite", ".sandcastle/main.mts")
        check("copy overwrite: exit 0", out.returncode == 0, out.stderr)
        check("copy overwrite: restored", f.read(".sandcastle/main.mts") == "main\n")


def test_untracked_existing_file_blocks():
    """A file the pack would overwrite, unrecorded and different, counts as edited."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files={".agents/hooks/git_guard.py": "# the project's own guard\n"})
        f.setup("fetch", str(f.staging))
        out = f.setup("copy", str(f.staging), "--apply")
        check("untracked: blocked", out.returncode != 0 and "git_guard.py" in out.stderr, out.stderr)


def test_update_deletes_dropped_files():
    """An update deletes a file the old pack.json lists and the new manifest drops, and guards that delete."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        f.install()
        newer = dict(PACK_FILES)
        del newer["patches/@ai-hero+sandcastle+0.12.0.patch"]
        newer["patches/@ai-hero+sandcastle+0.13.0.patch"] = "new patch\n"
        newer[".sandcastle/main.mts"] = "main v2\n"
        make_pack(f.packs / "v2", "v2", newer, {"engineVersion": "0.13.0"})
        staging2 = f.tmp / "staging2"
        f.env.update(FAKE_TAGS="v2", SANDCASTLE_PACK_URL=str(f.packs / "v2"))
        out = f.setup("fetch", str(staging2))
        check("update fetch: says update", "update from v1" in out.stdout, out.stdout)
        dry = f.setup("copy", str(staging2))
        check("update dry: delete", "delete patches/@ai-hero+sandcastle+0.12.0.patch" in dry.stdout, dry.stdout)
        f.setup("copy", str(staging2), "--apply")
        rerun = f.setup("guard", str(staging2))
        check("update interrupted: rerun guard clean", rerun.returncode == 0, rerun.stdout)
        check("update: old patch gone", not (f.root / "patches/@ai-hero+sandcastle+0.12.0.patch").exists())
        check("update: new patch", (f.root / "patches/@ai-hero+sandcastle+0.13.0.patch").is_file())


def test_wire():
    """Wire pins the engine, adds scripts, installs missing dev tools, and leaves a foreign postinstall alone."""
    with tempfile.TemporaryDirectory() as tmp:
        package = {"name": "w", "scripts": {"test": "x", "postinstall": "husky"}, "devDependencies": {"tsx": "^4"}, "dependencies": {"@ai-hero/sandcastle": "^0.11.0"}}
        f = Fixture(tmp, files={"package.json": json.dumps(package)})
        f.setup("fetch", str(f.staging))
        dry = f.setup("wire", str(f.staging))
        check("wire dry: plans pin", "^0.11.0 -> 0.12.0" in dry.stdout, dry.stdout)
        check("wire dry: postinstall conflict", "scripts.postinstall is 'husky'" in dry.stdout, dry.stdout)
        check("wire dry: no npm", f.calls("npm") == [])
        out = f.setup("wire", str(f.staging), "--apply")
        check("wire: exit 0", out.returncode == 0, out.stderr)
        data = json.loads(f.read("package.json"))
        check("wire: exact pin", data["dependencies"]["@ai-hero/sandcastle"] == "0.12.0")
        check("wire: script", data["scripts"]["sandcastle"] == "node --import tsx .sandcastle/main.mts" and data["scripts"]["test"] == "x")
        check("wire: postinstall kept", data["scripts"]["postinstall"] == "husky")
        check("wire: npm installs patch-package", f.calls("npm") == [["install", "--save-dev", "patch-package"]], f.calls("npm"))


def test_wire_creates_package_json():
    """With no package.json, wire creates one and runs npm install for both dev tools."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        f.setup("fetch", str(f.staging))
        f.setup("wire", str(f.staging), "--apply")
        data = json.loads(f.read("package.json"))
        check("wire new: postinstall", data["scripts"]["postinstall"] == "patch-package")
        check("wire new: npm", f.calls("npm") == [["install", "--save-dev", "tsx", "patch-package"]], f.calls("npm"))


def test_wire_start_command():
    """Wire migrates the old start command, and reports a customised one without touching it."""
    new = "node --import tsx .sandcastle/main.mts"
    for name, have, want in (
        ("old", "npx tsx .sandcastle/main.mts", new),
        ("customised", "npx tsx .sandcastle/main.mts --max 2", "npx tsx .sandcastle/main.mts --max 2"),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            f = Fixture(tmp, files={"package.json": json.dumps({"scripts": {"sandcastle": have}})})
            f.setup("fetch", str(f.staging))
            out = f.setup("wire", str(f.staging), "--apply").stdout
            got = json.loads(f.read("package.json"))["scripts"]["sandcastle"]
            check(f"wire {name} command: result", got == want, got)
            reported = f"keep   scripts.sandcastle is {have!r}" in out
            check(f"wire {name} command: reported", reported == (name == "customised"), out)


def test_wire_gitignore():
    """Wire ignores dependency folders, agent worktrees and .DS_Store, each once."""
    wanted = ["node_modules/", ".claude/worktrees/", ".DS_Store"]
    for name, before, after in (
        ("new", None, "node_modules/\n.claude/worktrees/\n.DS_Store\n"),
        ("partial", "dist\n/node_modules", "dist\n/node_modules\n.claude/worktrees/\n.DS_Store\n"),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            f = Fixture(tmp, files={} if before is None else {".gitignore": before})
            f.setup("fetch", str(f.staging))
            dry = f.setup("wire", str(f.staging)).stdout
            check(f"gitignore {name}: planned", ".gitignore" in dry and ".DS_Store" in dry, dry)
            check(f"gitignore {name}: dry writes nothing", (f.read(".gitignore") if before is not None else None) == before)
            f.setup("wire", str(f.staging), "--apply")
            check(f"gitignore {name}: written", f.read(".gitignore") == after, repr(f.read(".gitignore")))
            again = f.setup("wire", str(f.staging), "--apply").stdout
            check(f"gitignore {name}: rerun adds nothing", f.read(".gitignore") == after and ".gitignore" not in again, again)
            (f.root / "node_modules").mkdir()
            write_tree(f.root, {"node_modules/x": "x", ".claude/worktrees/a/x": "x", "sub/.DS_Store": "x"})
            status = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=f.root, capture_output=True, text=True).stdout
            check(f"gitignore {name}: git ignores them", not any(e.rstrip("/") in status for e in wanted), status)


def test_agents_merges_and_reports():
    """Agents reports Dockerfile and config gaps, merges each missing guard, adds skills and the Makefile include."""
    files = {
        ".sandcastle/Dockerfile": "FROM node:22\nRUN curl -fsSL https://claude.ai/install.sh | bash\n",
        ".sandcastle/sandcastle.config.mts": "export default { codexRulesDir: '.codex/rules' }\n",
        ".claude/settings.json": json.dumps({"permissions": {"allow": ["x"]}, "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "my_guard.sh"}]}]}}),
        ".agents/hooks.json": json.dumps({"git-guard": {"PreToolUse": [{"matcher": "run_command", "hooks": [{"type": "command", "command": "python3 hooks/git_guard.py agy"}]}]}}),
        ".claude/skills/tdd/SKILL.md": "x\n",
        ".agents/skills/tdd/SKILL.md": "x\n",
        ".agents/skills/pr/SKILL.md": "x\n",
        "Makefile": "all:\n\ttrue",
    }
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files=files)
        f.setup("fetch", str(f.staging))
        dry = f.setup("agents", str(f.staging))
        out = dry.stdout
        check("agents dry: exit 0", dry.returncode == 0, dry.stderr)
        check("agents dry: claude installer ok", "ok      claude: /claude" in out, out)
        check("agents dry: agy installer missing", "missing agy:" in out, out)
        check("agents dry: shared missing", "missing shared: /^ARG AGENT_UID/" in out, out)
        check("agents dry: codex pin from example", "codex pin: Dockerfile has None, want 0.169.0 from the example's pin" in out, out)
        check("agents dry: required field", "missing codex: codexHooksFile (required)" in out, out)
        check("agents dry: optional set", "ok      codex: codexRulesDir" in out, out)
        check("agents dry: claude merge keeps own", "merge   claude: .claude/settings.json (its own guard stays: my_guard.sh)" in out, out)
        check("agents dry: agy present", "ok      agy: .agents/hooks.json" in out, out)
        check("agents dry: codex merge", "merge   codex: .codex/hooks.json" in out, out)
        check("agents dry: pr missing for claude", "add     pr" in out and "missing from .claude/skills" in out, out)
        check("agents dry: tdd ok", "ok      tdd" in out, out)
        check("agents dry: makefile append", "append  include .sandcastle/sandcastle.mk" in out, out)
        check("agents dry: wrote nothing", not (f.root / ".codex/hooks.json").exists() and f.calls("npx") == [])

        out = f.setup("agents", str(f.staging), "--apply")
        check("agents apply: exit 0", out.returncode == 0, out.stderr)
        claude = json.loads(f.read(".claude/settings.json"))
        cmds = [h["command"] for e in claude["hooks"]["PreToolUse"] for h in e["hooks"]]
        check("agents apply: claude both guards", cmds == ["my_guard.sh", 'python3 "$CLAUDE_PROJECT_DIR"/.agents/hooks/git_guard.py claude'], cmds)
        check("agents apply: claude rest kept", claude["permissions"] == {"allow": ["x"]})
        codex = json.loads(f.read(".codex/hooks.json"))
        check("agents apply: codex hook", codex["hooks"]["PreToolUse"][0]["matcher"] == "^Bash$" and codex["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] == 10, codex)
        check("agents apply: skills add", f.calls("npx") == [["--yes", "skills", "add", "AntoniEntrepreneur/skills", "-a", "claude-code", "antigravity-cli", "-s", "pr"]], f.calls("npx"))
        check("agents apply: makefile", f.read("Makefile") == "all:\n\ttrue\ninclude .sandcastle/sandcastle.mk\n", f.read("Makefile"))

        again = f.setup("agents", str(f.staging), "--apply")
        check("agents again: hooks idempotent", "merge" not in again.stdout.split("Skills")[0].split("Git guard hooks")[1], again.stdout)
        check("agents again: makefile once", f.read("Makefile").count("include") == 1)


def test_agents_write_protected_hooks_file():
    """A blocked hooks file leaves every other write done, and the printed command finishes the job."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files={".claude/settings.json": "{}\n"})
        f.setup("fetch", str(f.staging))
        settings = f.root / ".claude/settings.json"
        settings.chmod(0o444)
        # A relative staging path, as an agent might pass it.
        out = f.setup("agents", "../staging", "--apply")
        check("blocked: exit 4", out.returncode == 4, f"{out.returncode} {out.stderr}")
        check("blocked: file untouched", f.read(".claude/settings.json") == "{}\n")
        check("blocked: names the file", f"blocked {settings.resolve()}" in out.stdout, out.stdout)
        check("blocked: other hooks written", (f.root / ".codex/hooks.json").is_file() and (f.root / ".agents/hooks.json").is_file())
        check("blocked: skills added", len(f.calls("npx")) == 2, f.calls("npx"))
        check("blocked: makefile written", "include" in f.read("Makefile"))
        command = out.stdout.strip().splitlines()[-1].strip()
        parts = shlex.split(command)
        check("blocked: absolute paths", parts[:2] == ["cd", str(f.root.resolve())] and str(SETUP.resolve()) in parts and str(f.staging.resolve()) in parts, command)

        settings.chmod(0o644)
        # As the user would: another folder and another TMPDIR.
        env = {**os.environ, "PATH": f"{f.bin}:{os.environ['PATH']}", **f.env, "TMPDIR": str(f.tmp)}
        done = subprocess.run(["sh", "-c", command], cwd="/", env=env, capture_output=True, text=True)
        check("rerun: exit 0", done.returncode == 0, done.stdout + done.stderr)
        check("rerun: guard merged", "git_guard.py claude" in f.read(".claude/settings.json"), done.stdout)
        check("rerun: nothing left", "blocked" not in done.stdout and "merge   " not in f.setup("agents", str(f.staging)).stdout.split("Git guard hooks")[1])


def test_agents_blocked_skill_add():
    """A skill that can't be added doesn't stop the other writes."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        f.setup("fetch", str(f.staging))
        out = f.setup("agents", str(f.staging), "--apply", FAKE_FAIL="npx")
        check("blocked skill: exit 4", out.returncode == 4, f"{out.returncode} {out.stderr}")
        check("blocked skill: both tried", len(f.calls("npx")) == 2 and "blocked skill pr" in out.stdout and "blocked skill tdd" in out.stdout, out.stdout)
        check("blocked skill: hooks and makefile written", (f.root / ".claude/settings.json").is_file() and (f.root / "Makefile").is_file())
        check("blocked skill: command", f"agents {f.staging.resolve()} --apply" in out.stdout, out.stdout)


def test_agents_good_dockerfile_and_host_codex():
    """A complete Dockerfile passes, and the host's Codex version wins over the example's pin."""
    files = {".sandcastle/Dockerfile": GOOD_DOCKERFILE, ".sandcastle/sandcastle.config.mts": "codexHooksFile: '.codex/hooks.json'\n"}
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files=files)
        f.setup("fetch", str(f.staging))
        out = f.setup("agents", str(f.staging), FAKE_CODEX="codex-cli 0.170.0").stdout
        check("agents good: no shared gap", "missing" not in out.split("Config fields")[0].replace("codex pin", ""), out)
        check("agents good: host pin", "differs codex pin: Dockerfile has 0.169.0, want 0.170.0 from the host's `codex --version`" in out, out)
        out = f.setup("agents", str(f.staging), FAKE_CODEX="codex-cli 0.169.0").stdout
        check("agents good: pin ok", "ok      codex pin" in out and "need(s) to fix" not in out, out)


def test_agents_reads_manifest_table():
    """A manifest with an `agents` key replaces the built-in table."""
    extra = {
        "agents": {"solo": {"hooksFile": ".solo/hooks.json", "guardHook": {"hooks": {"Pre": [{"command": "guard solo"}]}}, "skillsDir": ".solo/skills", "configFields": {"required": [], "optional": []}, "dockerfile": ["solo-install"], "signIn": "solo login"}},
        "dockerfileShared": [],
        "skills": {},
    }
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, manifest_extra=extra)
        f.setup("fetch", str(f.staging))
        out = f.setup("agents", str(f.staging), "--apply")
        check("manifest table: no fallback note", "built-in table" not in out.stdout, out.stdout)
        check("manifest table: only solo", "solo" in out.stdout and "codex" not in out.stdout, out.stdout)
        check("manifest table: merged", json.loads(f.read(".solo/hooks.json")) == extra["agents"]["solo"]["guardHook"])


def test_chores():
    """Chores names missing .env keys without printing values, and creates the label only with --apply."""
    secret = "sk-very-secret-value"
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files={".sandcastle/.env": f"CLAUDE_CODE_OAUTH_TOKEN={secret}\nGH_TOKEN=\n# GH_TOKEN=commented\n"})
        dry = f.setup("chores")
        check("chores: no value printed", secret not in dry.stdout + dry.stderr)
        check("chores: token ok", "ok      .sandcastle/.env: CLAUDE_CODE_OAUTH_TOKEN" in dry.stdout, dry.stdout)
        check("chores: empty gh token missing", "missing .sandcastle/.env: GH_TOKEN" in dry.stdout, dry.stdout)
        check("chores dry: no create", not any(c[:2] == ["label", "create"] for c in f.calls("gh")))
        f.setup("chores", "--apply")
        check("chores apply: create", any(c[:3] == ["label", "create", "sandcastle"] for c in f.calls("gh")), f.calls("gh"))
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        out = f.setup("chores", "--apply", FAKE_LABELS=json.dumps([{"name": "sandcastle"}]))
        check("chores label exists: ok", "ok      label sandcastle" in out.stdout and not any(c[:2] == ["label", "create"] for c in f.calls("gh")), out.stdout)


def test_chores_wizard_command():
    """A missing token makes chores print the wizard command; with both saved it prints none."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files={".sandcastle/.env": "CLAUDE_CODE_OAUTH_TOKEN=x\n"})
        out = f.setup("chores").stdout
        command = f"cd {shlex.quote(str(f.root.resolve()))} && bash {shlex.quote(str(WIZARD.resolve()))}"
        check("chores wizard: exact command", command in [line.strip() for line in out.splitlines()], out)
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files={".sandcastle/.env": "CLAUDE_CODE_OAUTH_TOKEN='x'\nGH_TOKEN=\"y\"\n"})
        out = f.setup("chores").stdout
        check("chores wizard: none when saved", "wizard.sh" not in out and "missing" not in out, out)


def test_chores_reads_env_like_sandcastle():
    """A key Sandcastle's parser would not read, or reads as empty, counts as missing."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files={".sandcastle/.env": "export CLAUDE_CODE_OAUTH_TOKEN=x\nGH_TOKEN=\"\"\n"})
        out = f.setup("chores").stdout
        check("chores parser: export line", "missing .sandcastle/.env: CLAUDE_CODE_OAUTH_TOKEN" in out, out)
        check("chores parser: empty quotes", "missing .sandcastle/.env: GH_TOKEN" in out, out)


# Made-up values in the tokens' shapes. None of them signs in to anything.
CLAUDE_TOKEN = "sk-ant-oat01-FAKE_claude-token_000"
GH_TOKEN = "github_pat_FAKE_github_token_000"
BAD_GH_TOKEN = "github_pat_FAKE_refused_token_111"
TOKENS = (CLAUDE_TOKEN, GH_TOKEN, BAD_GH_TOKEN)

# The wizard's fake tools. `gh` refuses the reads named in FAKE_GH_DENY (repo, commits, issues, pulls) and
# every read made with BAD_GH_TOKEN, and logs the token it was handed apart from the calls. `agy` and
# `codex login` leave the sign-in files the real ones leave, unless FAKE_NO_SIGN_IN is set. FAKE_DOCKER is
# "down", or "starting" for a daemon that answers from the second call on.
WIZARD_FAKE = textwrap.dedent(
    """\
    import json, os, sys, tempfile
    from pathlib import Path
    tool = os.path.basename(sys.argv[0])
    args = sys.argv[1:]
    log = Path(os.environ["FAKE_LOG"])
    with log.open("a") as out:
        out.write(json.dumps([tool, *args]) + "\\n")
    home = Path(os.environ["HOME"])
    signs_in = not os.environ.get("FAKE_NO_SIGN_IN")
    def leave(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
    if tool == "gh":
        token = os.environ.get("GH_TOKEN", "")
        with log.with_name("gh-tokens.log").open("a") as out:
            out.write(token + "\\n")
        parts = args[1].split("?")[0].split("/")
        what = parts[3] if len(parts) > 3 else "repo"
        if what in os.environ.get("FAKE_GH_DENY", "").split(",") or token.endswith("111"):
            print(f"gh: Resource not accessible by personal access token {token} (HTTP 403)", file=sys.stderr)
            sys.exit(1)
        if what == "commits" and os.environ.get("FAKE_GH_EMPTY"):
            print("gh: Git Repository is empty. (HTTP 409)", file=sys.stderr)
            sys.exit(1)
        if what == "repo":
            print(os.environ.get("FAKE_PRIVATE", "true"))
    if tool == "agy" and signs_in:
        leave(home / ".gemini/oauth_creds.json")
        leave(home / ".gemini/antigravity-cli/antigravity-oauth-token")
    if tool == "codex" and signs_in:
        leave(Path(os.environ.get("CODEX_HOME") or home / ".codex") / "auth.json")
    # macOS's mktemp ignores TMPDIR for a folder an agent's sandbox refuses to write.
    if tool == "mktemp":
        handle, path = tempfile.mkstemp(dir=log.parent)
        print(path)
    if tool == "security":
        sys.exit(0 if os.environ.get("FAKE_KEYCHAIN") else 44)
    if tool == "docker":
        state = os.environ.get("FAKE_DOCKER", "")
        seen = log.read_text().count('["docker"')
        sys.exit(1 if state == "down" or (state == "starting" and seen < 2) else 0)
    """
)


def sandcastle_env(text):
    """Parse a .env file as @ai-hero/sandcastle 0.12.0 does (`parseEnvFile` in its dist/index.js)."""
    found = {}
    for line in text.split("\n"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        quote = value[0] if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"" else None
        if quote:
            value = value[1:-1]
        if quote == '"':
            value = re.sub(r"\\([nrt\\])", lambda m: {"n": "\n", "r": "\r", "t": "\t", "\\": "\\"}[m[1]], value)
        found[key.strip()] = value
    return found


class Wizard:
    """A throwaway project with an origin remote, a home folder of its own and the wizard's fake tools on PATH."""

    def __init__(self, tmp, env_file=None, origin="https://github.com/acme/widgets.git", ignore=".env\n", without=()):
        """Create the project, leaving out the fake tools named in `without`."""
        self.tmp = Path(tmp)
        self.root = self.tmp / "repo"
        self.home = self.tmp / "home"
        self.bin = self.tmp / "bin"
        for folder in (self.root / ".sandcastle", self.home, self.bin):
            folder.mkdir(parents=True)
        (self.root / ".sandcastle/.gitignore").write_text(ignore)
        if env_file is not None:
            (self.root / ".sandcastle/.env").write_text(env_file)
            (self.root / ".sandcastle/.env").chmod(0o644)
        git(self.root, "init", "-q")
        if origin:
            git(self.root, "remote", "add", "origin", origin)
        for tool in ("gh", "claude", "agy", "codex", "docker", "security", "open", "xdg-open", "mktemp"):
            if tool not in without:
                (self.bin / tool).write_text(f"#!{sys.executable}\n{WIZARD_FAKE}")
                (self.bin / tool).chmod(0o755)
        self.log = self.tmp / "calls.log"
        self.log.touch()

    def env(self, **extra):
        """Return an environment that reaches no real tool, sign-in or token."""
        return {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.home), "FAKE_LOG": str(self.log), **extra}

    def run(self, *lines, **env):
        """Run the wizard with `lines` typed at its prompts, then end of input; return the completed process."""
        out = subprocess.run(["/bin/bash", str(WIZARD)], cwd=self.root, env=self.env(**env), input="".join(f"{line}\n" for line in lines), capture_output=True, text=True, timeout=60)
        out.all = out.stdout + out.stderr
        return out

    def calls(self, tool):
        """Return the argv of every call a fake tool received."""
        return [c[1:] for c in map(json.loads, self.log.read_text().splitlines()) if c[0] == tool]

    def saved(self):
        """Return the tokens file as Sandcastle reads it."""
        path = self.root / ".sandcastle/.env"
        return sandcastle_env(path.read_text()) if path.is_file() else {}

    def mode(self):
        """Return the tokens file's permission bits."""
        return (self.root / ".sandcastle/.env").stat().st_mode & 0o777


def silent(out, f):
    """Say whether no token shows in the wizard's output or in any fake tool's arguments."""
    return not any(token in out.all + f.log.read_text() for token in TOKENS)


def test_wizard_full_run():
    """One run saves both tokens, private and readable by Sandcastle, with agy and Codex declined."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp)
        out = f.run("", CLAUDE_TOKEN, GH_TOKEN, "n", "n")
        check("wizard full: exit 0", out.returncode == 0, out.all)
        check("wizard full: saved", f.saved() == {"CLAUDE_CODE_OAUTH_TOKEN": CLAUDE_TOKEN, "GH_TOKEN": GH_TOKEN}, f.saved())
        check("wizard full: owner only", f.mode() == 0o600, oct(f.mode()))
        check("wizard full: no token echoed", silent(out, f), out.all)
        check("wizard full: ran the token command", f.calls("claude") == [["setup-token"]], f.calls("claude"))
        check("wizard full: says Claude unchecked", "Saved unchecked" in out.all, out.all)
        check("wizard full: says write unchecked", "Write access can't be checked" in out.all, out.all)
        url = "https://github.com/settings/personal-access-tokens/new?name=sandcastle-widgets&description=Sandcastle+loop+for+acme%2Fwidgets&target_name=acme&expires_in=none&contents=write&issues=write&pull_requests=write"
        check("wizard full: prefilled page", (f.calls("open") or f.calls("xdg-open")) == [[url]], (f.calls("open"), f.calls("xdg-open")))
        check("wizard full: one repo, no expiry", "pick acme/widgets" in out.all and "No expiration" in out.all and "longest" in out.all, out.all)
        endpoints = [c[1] for c in f.calls("gh")]
        check("wizard full: read checks", endpoints == ["repos/acme/widgets", "repos/acme/widgets/commits?per_page=1", "repos/acme/widgets/issues?per_page=1", "repos/acme/widgets/pulls?per_page=1"], endpoints)
        check("wizard full: checked with the pasted token", set((f.tmp / "gh-tokens.log").read_text().split()) == {GH_TOKEN})
        check("wizard full: declined sign-ins not run", f.calls("agy") == [] and f.calls("codex") == [])


def test_wizard_keeps_other_entries():
    """Entries that aren't the wizard's survive, and a loose tokens file is closed to others."""
    before = "# mine\nOTHER='a b'\nQUOTED=\"x\\ny\"\nGH_TOKEN=\nLAST=no-newline"
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp, env_file=before)
        out = f.run("", CLAUDE_TOKEN, GH_TOKEN, "n", "n")
        check("wizard keeps: exit 0", out.returncode == 0, out.all)
        text = (f.root / ".sandcastle/.env").read_text()
        check("wizard keeps: lines", all(line in text.split("\n") for line in ("# mine", "OTHER='a b'", 'QUOTED="x\\ny"', "LAST=no-newline")), text)
        check("wizard keeps: token set", f.saved().get("GH_TOKEN") == GH_TOKEN and text.count("GH_TOKEN=") == 1, text)
        check("wizard keeps: mode tightened", f.mode() == 0o600, oct(f.mode()))


def test_wizard_refuses_a_bad_paste():
    """A paste with quotes or a space, which the two file readers would take differently, is asked for again."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp)
        out = f.run("", f"'{CLAUDE_TOKEN}'", f"{CLAUDE_TOKEN} x", CLAUDE_TOKEN, f'"{GH_TOKEN}"', GH_TOKEN, "n", "n")
        check("wizard bad paste: exit 0", out.returncode == 0, out.all)
        check("wizard bad paste: clean values", f.saved() == {"CLAUDE_CODE_OAUTH_TOKEN": CLAUDE_TOKEN, "GH_TOKEN": GH_TOKEN}, f.saved())
        check("wizard bad paste: not echoed", silent(out, f), out.all)


def test_wizard_failed_read_check():
    """A token that can't read is not saved and the failed access is named; the rerun asks for it alone."""
    for deny, name in (("repo", "acme/widgets"), ("commits", "Contents"), ("issues", "Issues"), ("pulls", "Pull requests")):
        with tempfile.TemporaryDirectory() as tmp:
            f = Wizard(tmp)
            out = f.run("", CLAUDE_TOKEN, GH_TOKEN, "", "n", "n", FAKE_GH_DENY=deny)
            check(f"wizard {deny} denied: exit 1", out.returncode == 1, out.all)
            check(f"wizard {deny} denied: not saved", f.saved() == {"CLAUDE_CODE_OAUTH_TOKEN": CLAUDE_TOKEN}, f.saved())
            failed = [line for line in out.all.split("\n") if "read failed" in line]
            check(f"wizard {deny} denied: names it", len(failed) == 1 and name in failed[0], out.all)
            check(f"wizard {deny} denied: scrubbed", silent(out, f), out.all)
            check(f"wizard {deny} denied: not called complete", "Setup complete" not in out.all and "GH_TOKEN" in out.all.split("Not finished")[-1], out.all)
            f.log.write_text("")
            again = f.run("", GH_TOKEN, "n", "n")
            check(f"wizard {deny} rerun: exit 0", again.returncode == 0, again.all)
            check(f"wizard {deny} rerun: Claude skipped", "already done:" in again.all and f.calls("claude") == [], again.all)
            check(f"wizard {deny} rerun: saved", f.saved().get("GH_TOKEN") == GH_TOKEN, f.saved())


def test_wizard_second_paste():
    """A refused token can be replaced in the same run."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp)
        out = f.run("", CLAUDE_TOKEN, BAD_GH_TOKEN, GH_TOKEN, "n", "n")
        check("wizard second paste: saved", out.returncode == 0 and f.saved().get("GH_TOKEN") == GH_TOKEN, out.all)
        check("wizard second paste: not echoed", silent(out, f), out.all)


def test_wizard_public_and_empty_repo():
    """A public repo's reads prove little, which is said; an empty repo's missing commits are no failure."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Wizard(tmp).run("", CLAUDE_TOKEN, GH_TOKEN, "n", "n", FAKE_PRIVATE="false")
        check("wizard public: warns", out.returncode == 0 and "is public" in out.all, out.all)
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp)
        out = f.run("", CLAUDE_TOKEN, GH_TOKEN, "n", "n", FAKE_GH_EMPTY="1")
        check("wizard empty repo: saved", out.returncode == 0 and f.saved().get("GH_TOKEN") == GH_TOKEN and "is public" not in out.all, out.all)


def test_wizard_repo_name():
    """The repo comes from origin in its SSH form too, and is asked for when origin doesn't name one."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp, origin="git@github.com:acme/widgets.git")
        f.run("", CLAUDE_TOKEN, GH_TOKEN, "n", "n")
        check("wizard ssh origin", f.calls("gh")[0][1] == "repos/acme/widgets", f.calls("gh"))
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp, origin=None)
        out = f.run("", CLAUDE_TOKEN, "nonsense", "other/thing", GH_TOKEN, "n", "n")
        check("wizard no origin: asked", out.returncode == 0 and f.calls("gh")[0][1] == "repos/other/thing", out.all)


def test_wizard_stopped_midway():
    """Input that ends at the GitHub prompt leaves the Claude token saved, and the rerun resumes there."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp)
        out = f.run("", CLAUDE_TOKEN)
        check("wizard stopped: kept", out.returncode != 0 and f.saved() == {"CLAUDE_CODE_OAUTH_TOKEN": CLAUDE_TOKEN}, out.all)
        again = f.run("", GH_TOKEN, "n", "n")
        check("wizard stopped: resumed", again.returncode == 0 and len(f.saved()) == 2, again.all)


def test_wizard_sign_ins():
    """Accepted sign-ins run `agy` and `codex login`; a rerun skips every stage and asks nothing."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp)
        out = f.run("", CLAUDE_TOKEN, GH_TOKEN, "y", "y")
        check("wizard sign-ins: exit 0", out.returncode == 0, out.all)
        check("wizard sign-ins: ran", f.calls("agy") == [[]] and f.calls("codex") == [["login"]], (f.calls("agy"), f.calls("codex")))
        f.log.write_text("")
        again = f.run("")
        check("wizard sign-ins rerun: exit 0", again.returncode == 0, again.all)
        check("wizard sign-ins rerun: all skipped", again.all.count("already done:") == 5, again.all)
        check("wizard sign-ins rerun: nothing run", f.calls("claude") + f.calls("agy") + f.calls("codex") + f.calls("gh") == [])


def test_wizard_agy_keychain():
    """On macOS agy's token sits in the Keychain: that and the credentials file count as signed in."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp)
        write_tree(f.home, {".gemini/oauth_creds.json": "{}"})
        out = f.run("", CLAUDE_TOKEN, GH_TOKEN, "n", FAKE_KEYCHAIN="1")
        check("wizard keychain: skipped", out.returncode == 0 and "agy is signed in" in out.all, out.all)
        check("wizard keychain: never reads the secret", not any("-w" in call for call in f.calls("security")), f.calls("security"))


def test_wizard_sign_in_fails():
    """A chosen sign-in that leaves nothing, or whose tool is missing, is listed and doesn't fail the run."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp, without=("agy",))
        out = f.run("", CLAUDE_TOKEN, GH_TOKEN, "y", "y", FAKE_NO_SIGN_IN="1")
        check("wizard sign-in fails: exit 0", out.returncode == 0, out.all)
        left = out.all.split("still to do by hand:")[-1]
        check("wizard sign-in fails: listed", "agy" in left and "codex login" in left, out.all)


def test_wizard_docker():
    """A stopped Docker is waited for; giving up ends the run as not finished, with the tokens kept."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp)
        out = f.run("", CLAUDE_TOKEN, GH_TOKEN, "n", "n", "y", FAKE_DOCKER="starting")
        check("wizard docker starting: exit 0", out.returncode == 0, out.all)
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp)
        out = f.run("", CLAUDE_TOKEN, GH_TOKEN, "n", "n", "n", FAKE_DOCKER="down")
        check("wizard docker down: exit 1", out.returncode == 1 and "Docker" in out.all.split("Not finished")[-1], out.all)
        check("wizard docker down: tokens kept", len(f.saved()) == 2, f.saved())


def test_wizard_needs_an_ignored_env_file():
    """A tokens file git would commit is refused before any prompt."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp, ignore="")
        out = f.run("", CLAUDE_TOKEN, GH_TOKEN, "n", "n")
        check("wizard unignored: refused", out.returncode != 0 and ".gitignore" in out.all and f.saved() == {}, out.all)


def run_in_terminal(f, terminal, answers):
    """Run the wizard on a real terminal, typing each answer when its prompt shows; return the screen and exit code."""
    main, side = terminal
    process = subprocess.Popen(["/bin/bash", str(WIZARD)], cwd=f.root, env=f.env(TERM="dumb"), stdin=side, stdout=side, stderr=side, start_new_session=True)
    os.close(side)
    screen, at, deadline = b"", 0, time.monotonic() + 60
    answers = list(answers)
    while time.monotonic() < deadline:
        if not select.select([main], [], [], 0.05)[0]:
            if process.poll() is not None:
                break
            continue
        try:
            chunk = os.read(main, 4096)
        except OSError:
            break
        if not chunk:
            break
        screen += chunk
        if answers and answers[0][0].encode() in screen[at:]:
            prompt, typed = answers.pop(0)
            at = len(screen)
            time.sleep(0.3)  # the prompt prints just before `read` turns echo off
            os.write(main, typed.encode())
    if process.poll() is None:
        process.kill()
    process.wait()
    os.close(main)
    return screen.decode(errors="replace"), process.returncode


def test_wizard_in_a_terminal():
    """Typed at a terminal, no token shows on screen, and a token pasted over two lines is not saved cut short."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Wizard(tmp)
        try:
            terminal = pty.openpty()
        except OSError as error:
            # An agent's sandbox on macOS hands out no terminal; CI and a plain shell do.
            print(f"skip wizard terminal: no pseudo-terminal here ({error})")
            return
        screen, code = run_in_terminal(f, terminal, [
            ("Ready to start?", "\n"),
            ("Paste the Claude token", f"{CLAUDE_TOKEN[:12]}\n{CLAUDE_TOKEN[12:]}\n"),
            # The same with no newline after the second line, as a copied value arrives.
            ("Paste the Claude token", f"{CLAUDE_TOKEN[:12]}\n{CLAUDE_TOKEN[12:]}"),
            ("Paste the Claude token", f"{CLAUDE_TOKEN}\n"),
            ("Paste the GitHub token", f"{GH_TOKEN}\n"),
            ("agy", "n\n"),
            ("Codex", "n\n"),
        ])
        check("wizard terminal: exit 0", code == 0, screen)
        check("wizard terminal: whole token saved", f.saved().get("CLAUDE_CODE_OAUTH_TOKEN") == CLAUDE_TOKEN, f.saved())
        check("wizard terminal: no token on screen", not any(part in screen for part in (GH_TOKEN, CLAUDE_TOKEN[:12], CLAUDE_TOKEN[12:])), screen)


def test_wizard_library_is_unchanged():
    """The bundled wizard library matches the `wizard` skill's, and the wizard passes that skill's check."""
    original = HERE.parents[2] / "engineering/wizard/wizard.py"
    if not original.parents[1].is_dir():
        print("skip wizard library: installed without the pack's other skills")
        return
    out = subprocess.run([sys.executable, str(original), "check", str(WIZARD)], capture_output=True, text=True)
    check("wizard library: check passes", out.returncode == 0, out.stdout + out.stderr)


def test_git_guard():
    """The guard skips text that no shell runs, and still refuses what one does."""
    reset = "git reset --hard"
    allow = {
        "quoted heredoc": "gh issue comment 1 --body-file - <<'EOF'\nthe tutor's note\nEOF",
        "heredoc only quoting git": f"cat <<'EOF'\n{reset}\nit's\nEOF",
        "tab-stripped heredoc": f"cat <<-EOF\n\tit's {reset}\n\tEOF",
        "heredoc in a substitution": "git commit -m \"$(cat <<'EOF'\nthe tutor's \"note\"\nEOF\n)\"",
        "two heredocs": f"cat <<A <<B\nit's\nA\n{reset}\nB",
        "comment naming git": f"ls # don't {reset}",
    }
    refuse = {
        "after a comment line": f"# tidy up\n{reset}",
        "after a mid-word hash": f"echo a#b; {reset}",
        "after a heredoc": f"cat <<'EOF'\nit's\nEOF\n{reset}",
        "heredoc into bash": f"bash <<'EOF'\n{reset}\nEOF",
        "heredoc piped to sh": f"cat <<'EOF' | sh\n{reset}\nEOF",
        "substitution in a heredoc": f"cat <<EOF\n$({reset})\nEOF",
        "quoted heredoc marker": f'echo "<<EOF"\n{reset}\nEOF',
        "commented heredoc marker": f"# <<EOF\n{reset}\nEOF",
        "here-string": f"cat <<< EOF\n{reset}\nEOF",
        "shift in arithmetic": f"echo $((1<<2))\n{reset}",
        "unterminated heredoc": f"cat <<EOF\n{reset}",
    }
    for want, cases in ((0, allow), (2, refuse)):
        for name, command in cases.items():
            payload = json.dumps({"tool_input": {"command": command}})
            out = subprocess.run([sys.executable, str(GUARD), "claude"], input=payload, capture_output=True, text=True)
            check(f"git guard {name}: exit {want}", out.returncode == want, out.stderr)


def test_verify():
    """Verify runs the unit tests and a dry run per agent, and fails when one fails."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        out = f.setup("verify")
        check("verify: exit 0", out.returncode == 0, out.stdout + out.stderr)
        check("verify: node test", f.calls("node") == [["--test", ".sandcastle/lib/"]], f.calls("node"))
        runs = f.calls("npm")
        check("verify: dry runs", runs == [["run", "sandcastle"], ["run", "sandcastle", "--", "--implementer", "agy"], ["run", "sandcastle", "--", "--implementer", "codex"]], runs)
        out = f.setup("verify", FAKE_FAIL="npm")
        check("verify fail: exit 1", out.returncode == 1)
        check("verify fail: shows output", "FAIL dry run (codex)" in out.stdout and "npm broke" in out.stdout, out.stdout)


for test in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    test()

print(f"\n{len(failures)} failure(s)" if failures else "\nall passed")
sys.exit(1 if failures else 0)
