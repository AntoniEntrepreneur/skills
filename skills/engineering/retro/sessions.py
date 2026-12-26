#!/usr/bin/env python3
"""List and digest Claude Code session logs for a retrospective. It only reads."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# A successful result this long is worth a line in a digest: it is where tokens went.
LARGE_RESULT = 20_000
# How many characters of each kind of thing a digest keeps.
LIMITS = {"USER": 500, "ERROR": 400}


def one_line(text, limit):
    """Collapse whitespace and cut `text` to `limit` characters."""
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def read_log(path):
    """Return [(line number, record)] and the count of lines that are not a JSON object."""
    records, bad = [], 0
    with open(path, encoding="utf-8", errors="replace") as log:
        for number, line in enumerate(log, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                record = None
            if isinstance(record, dict):
                records.append((number, record))
            else:
                bad += 1
    return records, bad


def blocks(record):
    """The content blocks of a user or assistant record; a plain string counts as one text block."""
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def typed_text(record):
    """What a person (or the caller of an automated run) asked in this record, or an empty string."""
    if record.get("type") != "user" or record.get("isMeta") or record.get("isCompactSummary"):
        return ""
    origin = record.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return ""
    text = " ".join(str(b.get("text", "")) for b in blocks(record) if b.get("type") == "text")
    command = re.search(r"<command-name>(.*?)</command-name>", text, re.S)
    if command:
        args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
        return f"{command[1]} {args[1] if args else ''}".strip()
    return re.sub(r"<(system-reminder|local-command-[a-z]+)\b.*?</\1[^>]*>", "", text, flags=re.S).strip()


def result_text(block):
    """The text of a tool result."""
    content = block.get("content")
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return str(content or "")


def call_summary(tool_input):
    """The argument that says most about a tool call."""
    if isinstance(tool_input, dict):
        for key in ("command", "file_path", "pattern", "url", "query", "skill", "description", "prompt"):
            if tool_input.get(key):
                return tool_input[key]
    return json.dumps(tool_input)


class Events:
    """What happened in a log, one (line number, kind, tool, text) per thing, repeats dropped.

    A resumed session copies earlier records into a new file, so pass the same `seen` to read several logs
    and count each thing once.
    """

    def __init__(self, records, seen=None):
        """Walk the records in order."""
        self.seen = set() if seen is None else seen
        self.duplicates = 0
        self.items = []
        tools = {}
        for number, record in records:
            kind = record.get("type")
            if kind == "system" and record.get("subtype") == "compact_boundary":
                self.items.append((number, "COMPACTED", "", ""))
            if kind not in ("user", "assistant"):
                continue
            if record.get("uuid"):
                if self.repeated(("record", record["uuid"])):
                    continue
            origin = record.get("origin")
            origin = origin.get("kind") if isinstance(origin, dict) else None
            if origin not in (None, "human"):
                self.items.append((number, "NOTICE", "", " ".join(str(b.get("text", "")) for b in blocks(record))))
                continue
            asked = typed_text(record)
            if asked:
                self.items.append((number, "USER", "", asked))
            for block in blocks(record):
                if block.get("type") == "tool_use":
                    tools[block.get("id")] = block.get("name", "?")
                    if not self.repeated(("call", block.get("id"))):
                        self.items.append((number, "CALL", tools[block.get("id")], call_summary(block.get("input"))))
                elif block.get("type") == "tool_result":
                    tool = tools.get(block.get("tool_use_id"), "?")
                    if self.repeated(("result", block.get("tool_use_id"))):
                        continue
                    text = result_text(block)
                    if block.get("is_error"):
                        self.items.append((number, "ERROR", tool, text))
                    elif len(text) >= LARGE_RESULT:
                        self.items.append((number, "LARGE", tool, f"{len(text) // 1000}k characters returned"))
                elif block.get("type") == "text" and kind == "assistant" and str(block.get("text", "")).strip():
                    self.items.append((number, "AGENT", "", block["text"]))

    def repeated(self, key):
        """True, and counted, when `key` was met before."""
        if key in self.seen:
            self.duplicates += 1
            return True
        self.seen.add(key)
        return False

    @property
    def errors(self):
        """The failed tool calls."""
        return [item for item in self.items if item[1] == "ERROR"]


def subagent_logs(path):
    """The logs of the subagents a session started."""
    return sorted((path.parent / path.stem).glob("**/*.jsonl"))


class Session:
    """One top-level session log and what a listing needs from it."""

    def __init__(self, path):
        """Read the log."""
        self.path = path
        self.id = path.stem
        self.records, self.bad = read_log(path)

    def field(self, name):
        """The first value of `name` in any record."""
        return next((r[name] for _, r in self.records if r.get(name)), "")

    @property
    def automated(self):
        """True for a run started by a script or the SDK (`claude -p`), with nobody at the keyboard."""
        return str(self.field("entrypoint")).startswith("sdk")

    @property
    def empty(self):
        """True when the log holds no conversation."""
        return not any(r.get("type") in ("user", "assistant") for _, r in self.records)

    @property
    def first_ask(self):
        """The first thing asked."""
        return next(filter(None, (typed_text(r) for _, r in self.records)), "")


def config_dir():
    """Claude Code's config folder."""
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def project_roots():
    """This project's main checkout and every worktree, or the working folder outside git."""
    listing = subprocess.run(["git", "worktree", "list", "--porcelain"], capture_output=True, text=True)
    roots = [line[len("worktree ") :] for line in listing.stdout.splitlines() if line.startswith("worktree ")]
    return roots or [os.getcwd()]


def within(path, roots):
    """True when `path` is one of `roots` or lies under one."""
    return any(path == root or path.startswith(root.rstrip(os.sep) + os.sep) for root in roots)


def log_paths():
    """Every top-level session log, newest first."""
    return sorted((config_dir() / "projects").glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)


def select(args):
    """The last `args.count` sessions that match the scope."""
    roots = project_roots()
    # Claude Code names a project folder after its path, with every other character turned into a dash.
    folders = [re.sub(r"[^A-Za-z0-9]", "-", root) for root in roots]
    current = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if args.exclude_current and not current:
        print("warning: CLAUDE_CODE_SESSION_ID is not set, so no session was excluded as current", file=sys.stderr)
    chosen = []
    for path in log_paths():
        if len(chosen) >= args.count:
            break
        name = path.parent.name
        if not args.all_projects and not any(name == f or name.startswith(f + "-") for f in folders):
            continue
        if args.exclude_current and path.stem == current:
            continue
        session = Session(path)
        if session.empty or (args.exclude_automated and session.automated):
            continue
        # The folder name is ambiguous ("repo-two" looks like a child of "repo"), so check the recorded path.
        if not args.all_projects and not within(session.field("cwd"), roots):
            continue
        chosen.append(session)
    return chosen


def find_log(name):
    """The log that `name` means: a path, a session id or the start of one, or "current"."""
    if name.endswith(".jsonl"):
        if not Path(name).is_file():
            sys.exit(f"no log at {name}")
        return Path(name).resolve()
    if name == "current":
        name = os.environ.get("CLAUDE_CODE_SESSION_ID") or sys.exit("CLAUDE_CODE_SESSION_ID is not set: pass a session id")
    matches = [p for p in log_paths() if p.stem.startswith(name)]
    exact = [p for p in matches if p.stem == name]
    matches = exact[:1] or matches
    if len(matches) != 1:
        found = ", ".join(p.stem for p in matches)
        sys.exit(f"{name} matches several sessions: {found}" if matches else f"no session {name}")
    return matches[0]


def cmd_digest(args):
    """Print one session as numbered lines."""
    session = Session(find_log(args.session))
    events = Events(session.records)
    print(f"log: {session.path}")
    print(f"cwd: {session.field('cwd')}  branch: {session.field('gitBranch')}" + ("  [automated]" if session.automated else ""))
    print(f"{session.bad} malformed line(s) skipped, {events.duplicates} duplicate(s) dropped. L<n> is the line in the log.")
    print()
    for number, kind, tool, text in events.items:
        label = f"L{number} {kind}" + (f" {tool}" if tool else "")
        print(f"{label}: {one_line(text, LIMITS.get(kind, 200))}" if text else label)
    subagents = subagent_logs(session.path)
    if subagents:
        print("\nSubagent logs:")
        for path in subagents:
            print(f"{path} ({len(Events(read_log(path)[0]).errors)} error(s))")


def signature(text):
    """What two occurrences of the same error share: the telling line, with paths, ids and numbers blanked."""
    lines = [l.strip() for l in re.sub(r"</?tool_use_error>", "", text).splitlines() if l.strip()]
    status = lines.pop(0) if lines and re.fullmatch(r"Exit code \d+", lines[0]) else ""
    if not lines:
        line = ""
    elif any(l.startswith("Traceback") for l in lines):
        line = lines[-1]
    else:
        line = lines[0]
    sample = " ".join(filter(None, (status, line)))
    key = re.sub(r"(?:~|\.{1,2})?(?:/[\w.@+-]+){2,}/?", "<path>", line)
    key = re.sub(r"\b[0-9a-f]{7,}\b|\b[0-9a-f]{8}-[0-9a-f-]{27}\b", "<id>", key)
    return f"{status} {re.sub(r'[0-9]+', 'N', key)}", sample


def cmd_errors(args):
    """Print the errors of several sessions, grouped."""
    if args.sessions:
        chosen = [Session(find_log(name)) for name in args.sessions]
    else:
        chosen = select(args)
    seen, groups, bad = set(), {}, 0
    # Oldest first, so that a record copied into a resumed session is credited to the session it happened in.
    for session in sorted(chosen, key=lambda s: s.path.stat().st_mtime):
        logs = [(session.id[:8], session.records, session.bad)]
        logs += [(f"{session.id[:8]}/{path.stem}", *read_log(path)) for path in subagent_logs(session.path)]
        for name, records, skipped in logs:
            bad += skipped
            for number, _, tool, text in Events(records, seen).errors:
                key, sample = signature(text)
                group = groups.setdefault((tool, key), {"tool": tool, "sample": sample, "count": 0, "sessions": set(), "at": {}})
                group["count"] += 1
                group["sessions"].add(session.id)
                group["at"].setdefault(name, []).append(f"L{number}")
    ranked = sorted(groups.values(), key=lambda g: (-len(g["sessions"]), -g["count"]))
    print(f"{len(chosen)} session(s), {sum(g['count'] for g in ranked)} error(s), {bad} malformed line(s) skipped")
    for group in ranked[: args.top]:
        print(f"\n{group['count']}x in {len(group['sessions'])} session(s)  {group['tool']}: {one_line(group['sample'], 200)}")
        print("    " + "; ".join(f"{name} {', '.join(lines[:5])}" for name, lines in group["at"].items()))
    if len(ranked) > args.top:
        print(f"\n{len(ranked) - args.top} more group(s): raise --top to see them")


def cmd_list(args):
    """Print one line or two per session."""
    chosen = select(args)
    for s in chosen:
        print(f"{s.id}  {s.field('timestamp')[:16]}  {s.field('cwd')}" + ("  [automated]" if s.automated else ""))
        print(f"    {one_line(s.first_ask, 160)}")
    print(f"{len(chosen)} session(s)")


def main():
    """Parse the command line and run one command."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    selection = argparse.ArgumentParser(add_help=False)
    selection.add_argument("-n", "--count", type=int, default=10, help="how many of the last sessions (default 10)")
    selection.add_argument("--all-projects", action="store_true", help="every project, not only this one")
    selection.add_argument("--exclude-current", action="store_true", help="leave out the session running this command")
    selection.add_argument("--exclude-automated", action="store_true", help="leave out scripted and SDK runs")
    commands.add_parser("list", parents=[selection], help="list the last sessions").set_defaults(run=cmd_list)
    digest = commands.add_parser("digest", help="digest one session")
    digest.add_argument("session", help='a session id or the start of one, "current", or the path of a log')
    digest.set_defaults(run=cmd_digest)
    errors = commands.add_parser("errors", parents=[selection], help="group the errors of several sessions")
    errors.add_argument("sessions", nargs="*", help="sessions to read, instead of the last ones")
    errors.add_argument("--top", type=int, default=20, help="how many groups to print (default 20)")
    errors.set_defaults(run=cmd_errors)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
