#!/usr/bin/env python3
"""Run sessions.py against invented session logs in a throwaway folder. Exits non-zero on a failure.

Run it after changing sessions.py. No real session log is ever read.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "sessions.py"

failures = []


def check(name, condition, detail=""):
    """Record one assertion, printing it as it runs."""
    print(("ok   " if condition else "FAIL ") + name + (f": {detail}" if detail and not condition else ""))
    if not condition:
        failures.append(name)


def user(content, **extra):
    """An invented user record."""
    return {"type": "user", "message": {"role": "user", "content": content}, **extra}


def said(text, **extra):
    """An invented assistant text record."""
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}, **extra}


def call(tool_id, name, tool_input, **extra):
    """An invented assistant tool call record."""
    block = {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}
    return {"type": "assistant", "message": {"role": "assistant", "content": [block]}, **extra}


def result(tool_id, content, error=False, **extra):
    """An invented tool result record."""
    return user([{"type": "tool_result", "tool_use_id": tool_id, "content": content, "is_error": error}], **extra)


class Fixture:
    """A throwaway git repo and a throwaway Claude config folder holding invented logs."""

    def __init__(self, tmp):
        """Create the repo and the empty config folder."""
        self.tmp = Path(tmp).resolve()
        self.root = self.tmp / "work" / "repo"
        self.root.mkdir(parents=True)
        self.config = self.tmp / "config"
        (self.config / "projects").mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True, capture_output=True)
        self.clock = 1_000_000

    def session(self, session_id, records, cwd=None, entrypoint="cli", subagent=None):
        """Write one log the way Claude Code lays it out, newer than every log written before it."""
        cwd = str(cwd or self.root)
        folder = self.config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", cwd)
        if subagent:
            folder = folder / session_id / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{subagent or session_id}.jsonl"
        lines = []
        for number, record in enumerate(records):
            if not isinstance(record, str):
                base = {"cwd": cwd, "entrypoint": entrypoint, "sessionId": session_id}
                base["uuid"] = f"{subagent or session_id}-{number}"
                base["timestamp"] = f"2030-01-02T03:04:{number % 60:02d}.000Z"
                record = json.dumps({**base, **record})
            lines.append(record)
        path.write_text("\n".join(lines) + "\n")
        self.clock += 100
        os.utime(path, (self.clock, self.clock))
        return path

    def run(self, *args, current=None, cwd=None):
        """Run sessions.py and return the completed process."""
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        env["CLAUDE_CONFIG_DIR"] = str(self.config)
        if current:
            env["CLAUDE_CODE_SESSION_ID"] = current
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.root, env=env, capture_output=True, text=True)


def listed(out):
    """The session ids a listing names, in the order it names them."""
    return re.findall(r"^(sess-[a-z]+)\b", out.stdout, re.M)


def test_list_count_and_scope():
    """A listing takes a count and covers this project, its worktrees included, or every project."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        f.session("sess-old", [user("first invented ask")])
        f.session("sess-tree", [user("ask in a worktree")], cwd=f.root / ".claude" / "worktrees" / "wt")
        f.session("sess-other", [user("ask elsewhere")], cwd=f.tmp / "work" / "elsewhere")
        f.session("sess-sibling", [user("ask next door")], cwd=f.tmp / "work" / "repo-two")
        f.session("sess-new", [user("latest invented ask"), said("done")])
        out = f.run("list")
        check("list: exit 0", out.returncode == 0, out.stderr)
        check("list: this project, newest first", listed(out) == ["sess-new", "sess-tree", "sess-old"], out.stdout)
        check("list: shows the first ask", "latest invented ask" in out.stdout, out.stdout)
        check("list: count", listed(f.run("list", "-n", "2")) == ["sess-new", "sess-tree"])
        everywhere = listed(f.run("list", "--all-projects"))
        check("list: all projects", everywhere == ["sess-new", "sess-sibling", "sess-other", "sess-tree", "sess-old"], str(everywhere))


def test_list_exclusions():
    """The current session and automated runs can be left out, and do not use up the count."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        f.session("sess-mine", [user("an ask")])
        f.session("sess-auto", [user("a scripted prompt")], entrypoint="sdk-cli")
        f.session("sess-here", [user("this very session")])
        f.session("sess-empty", [{"type": "ai-title", "aiTitle": "nothing"}])
        out = f.run("list", current="sess-here")
        check("exclude: all shown by default", listed(out) == ["sess-here", "sess-auto", "sess-mine"], out.stdout)
        check("exclude: automated runs are marked", re.search(r"^sess-auto .*automated", out.stdout, re.M), out.stdout)
        out = f.run("list", "--exclude-current", current="sess-here")
        check("exclude: current", listed(out) == ["sess-auto", "sess-mine"], out.stdout)
        out = f.run("list", "--exclude-automated", "--exclude-current", "-n", "1", current="sess-here")
        check("exclude: both, count still filled", listed(out) == ["sess-mine"], out.stdout)
        out = f.run("list", "--exclude-current")
        check("exclude: unknown current session is said", "CLAUDE_CODE_SESSION_ID" in out.stderr, out.stderr)


def invented_session():
    """A short session: an ask, a failed command, a large result, and records repeated in the log."""
    failed = result("t1", "Exit code 1\nzork: command not found", error=True)
    failed["uuid"] = "dup-result"
    return [
        user("please frobnicate the widget"),  # line 1
        said("Looking at it."),  # line 2
        call("t1", "Bash", {"command": "zork --all"}),  # line 3
        failed,  # line 4
        failed,  # line 5, the same record again
        "{not json",  # line 6
        "[1, 2]",  # line 7
        user("<skill body, injected>", isMeta=True),  # line 8
        call("t2", "Read", {"file_path": "/invented/big.txt"}),  # line 9
        result("t2", "z" * 30_000),  # line 10
        {**call("t2", "Read", {"file_path": "/invented/big.txt"}), "uuid": "other"},  # line 11, the same call again
        user("<command-name>/wrap</command-name><command-args>now</command-args>"),  # line 12
        {"type": "api-request-blob", "message": {"content": [{"type": "text", "text": "a copy of the request"}]}},
        {"type": "user", "message": "not an object"},
    ]


def test_digest():
    """A digest drops repeated records, numbers lines as the log does, and survives bad lines."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        path = f.session("sess-run", invented_session())
        check("digest: the folder name starts with a dash", path.parent.name.startswith("-"), path.parent.name)
        out = f.run("digest", "sess-run")
        text = out.stdout
        check("digest: exit 0", out.returncode == 0, out.stderr)
        check("digest: names the log", str(path) in text, text)
        for line in ("L1 USER: please frobnicate the widget", "L2 AGENT: Looking at it.", "L3 CALL Bash: zork --all"):
            check(f"digest: {line.split(':')[0]}", line in text, text)
        check("digest: error at its line", re.search(r"^L4 ERROR Bash: Exit code 1 zork: command not found$", text, re.M), text)
        check("digest: repeated record dropped", "L5 " not in text and text.count("zork: command not found") == 1, text)
        check("digest: repeated call dropped", "L11 " not in text, text)
        check("digest: injected text left out", "injected" not in text and "a copy of the request" not in text, text)
        check("digest: successful output left out, its size kept", "zzzz" not in text and re.search(r"^L10 LARGE Read: 30k characters", text, re.M), text)
        check("digest: slash command", "L12 USER: /wrap now" in text, text)
        check("digest: malformed lines counted", "2 malformed line(s) skipped" in text, text)
        check("digest: duplicates counted", "2 duplicate(s) dropped" in text, text)
        check("digest: by path", f.run("digest", str(path)).stdout == text)
        relative = f.run("digest", "--", f"{path.parent.name}/{path.name}", cwd=path.parent.parent)
        check("digest: a relative path starting with a dash", "L1 USER:" in relative.stdout, relative.stderr)
        check("digest: by id prefix", "L1 USER:" in f.run("digest", "sess-r").stdout)
        check("digest: current", "L1 USER:" in f.run("digest", "current", current="sess-run").stdout)
        check("digest: current when unknown", f.run("digest", "current").returncode != 0)
        f.session("sess-rum", [user("another")])
        out = f.run("digest", "sess-ru")
        check("digest: ambiguous prefix", out.returncode != 0 and "sess-rum" in out.stderr, out.stderr)
        out = f.run("digest", "sess-none")
        check("digest: unknown id", out.returncode != 0 and "sess-none" in out.stderr, out.stderr)


def test_digest_subagents():
    """A digest points at the logs of the session's subagents, which can be digested by path."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        f.session("sess-top", [user("delegate this")])
        sub = f.session("sess-top", [call("s1", "Bash", {"command": "quux"}), result("s1", "boom", error=True)], subagent="agent-abc")
        out = f.run("digest", "sess-top")
        check("subagents: listed with their error count", f"{sub} (1 error(s))" in out.stdout, out.stdout)
        check("subagents: digest by path", "L2 ERROR Bash: boom" in f.run("digest", str(sub)).stdout)
        check("subagents: not listed as sessions", listed(f.run("list")) == ["sess-top"])


def failing(tool_id, message, tool="Bash"):
    """A tool call and its failure."""
    return [call(tool_id, tool, {"command": "invented"}), result(tool_id, message, error=True)]


def test_errors():
    """Errors that differ only in paths and numbers are one group, counted with the sessions they came from."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        one = failing("a1", "Exit code 1\nzork: cannot open /invented/one.txt at line 12")
        f.session("sess-aaa", one)
        trace = 'Exit code 1\nTraceback (most recent call last):\n  File "x.py", line 3\nKeyError: \'widget\''
        f.session(
            "sess-bbb",
            failing("b1", "Exit code 1\nzork: cannot open /invented/two.txt at line 7")
            + failing("b2", trace)
            + failing("b3", "<tool_use_error>File has not been read yet.</tool_use_error>", tool="Edit"),
        )
        f.session("sess-bbb", failing("b4", trace.replace("x.py", "y.py")), subagent="agent-x")
        # A resumed session starts with a copy of the earlier one's records.
        copied = [{**record, "uuid": f"sess-aaa-{n}"} for n, record in enumerate(one)]
        f.session("sess-ccc", copied + [user("carry on")])
        f.session("sess-auto", failing("z1", "scripted failure"), entrypoint="sdk-cli")
        out = f.run("errors", "--exclude-automated")
        text = out.stdout
        check("errors: exit 0", out.returncode == 0, out.stderr)
        groups = re.findall(r"^(\d+)x in (\d+) session\(s\)  (\S+): (.*)$", text, re.M)
        found = [(int(n), int(s), tool, sample.split(":")[0]) for n, s, tool, sample in groups]
        expected = [(2, 2, "Bash", "Exit code 1 zork"), (2, 1, "Bash", "Exit code 1 KeyError"), (1, 1, "Edit", "File has not been read yet.")]
        check("errors: grouped, counted, most widespread first", found == expected, text)
        check("errors: names sessions and lines", re.search(r"sess-aaa L2\b", text) and re.search(r"sess-bbb L2\b", text), text)
        check("errors: subagent log counted under its session", "sess-bbb/agent-x L2" in text, text)
        check("errors: excluded run left out", "scripted" not in text, text)
        out = f.run("errors", "-n", "1").stdout
        check("errors: count applies", "scripted failure" in out and "zork" not in out, out)
        out = f.run("errors", "sess-aaa").stdout
        check("errors: of one session", "1x in 1 session(s)" in out and "sess-bbb" not in out, out)
        out = f.run("errors", "--top", "1").stdout
        check("errors: top limits the groups", len(re.findall(r"^\d+x in", out, re.M)) == 1 and "more group(s)" in out, out)
        f.session("sess-bad", ["{oops", user("hi")])
        out = f.run("errors")
        check("errors: malformed lines counted, run goes on", "1 malformed line(s) skipped" in out.stdout and "zork" in out.stdout, out.stdout)


def main():
    """Run every test and report."""
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
    if failures:
        sys.exit(f"\n{len(failures)} failed")
    print("\nall passed")


if __name__ == "__main__":
    main()
