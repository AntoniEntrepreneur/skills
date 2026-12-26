#!/usr/bin/env python3
"""Run setup.py against throwaway git repos, a local pack repo and fake `gh`, `npm`, `npx`, `node` and `codex`.

Exits non-zero on a failure. Run it after changing setup.py or git_guard.py.
"""

import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETUP = HERE.parent / "setup.py"
GUARD = HERE.parent / "git_guard.py"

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
