#!/usr/bin/env python3
"""GitHub issue operations for agents, aimed only at the user's own repo.

    tracker.py read <issue> [--tree]
    tracker.py start <ticket or map>
    tracker.py resolve <ticket> --answer-file F --gist LINE [map changes]
    tracker.py resolve <map> <map changes>

The repo is the one `origin` names. Exit codes: 0 done, 1 refused or failed,
2 bad usage, 3 the ticket is already assigned, 4 the map has no ticket to claim.
"""

import argparse
import contextlib
import fcntl
import json
import os
import random
import re
import subprocess
import sys
import time

ASSIGNED = 3  # start: someone already holds the ticket
NO_FRONTIER = 4  # start: the map has no ticket to claim


class Refused(Exception):
    pass


def run(command, input=None):
    try:
        done = subprocess.run(command, input=input, capture_output=True, text=True,
                              encoding="utf-8")
    except FileNotFoundError:
        raise Refused(f"`{command[0]}` is not installed or not on PATH.")
    if done.returncode:
        error = done.stderr.strip()
        hint = ""
        if re.search(r"tls:|x509|certificate|dial tcp|error connecting", error, re.I):
            hint = " This looks like the sandbox's network: rerun the command outside the sandbox."
        raise Refused(f"`{' '.join(command)}` failed: {error}{hint}")
    return done.stdout


def slug_of(url):
    """owner/name for a GitHub remote URL, else None."""
    match = re.match(r"(?:[a-z+]+://)?(?:[^@/]+@)?([^/:]+)(?::\d+)?[/:]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    if not match:
        return None
    host, path = match.groups()
    # A host with no dot, or github.com-<something>, is an ssh alias.
    if host in ("github.com", "ssh.github.com") or host.startswith("github.com-") or "." not in host:
        return path
    return None


def remotes():
    names = run(["git", "remote"]).split()
    return {name: slug_of(run(["git", "remote", "get-url", name]).strip()) for name in names}


def same(a, b):
    return bool(a and b) and a.lower() == b.lower()


def repo_view(repo):
    try:
        return json.loads(run(["gh", "repo", "view", repo, "--json",
                               "nameWithOwner,hasIssuesEnabled,viewerPermission,parent"]))
    except Refused as error:
        raise Refused(f"Cannot access {repo}. Nothing was written. Check `gh auth status` "
                      f"and that this account can see the repo.\n{error}")


def target(write=False):
    """The user's own repo, checked before anything is read or written."""
    found = remotes()
    if "origin" not in found:
        raise Refused("No `origin` remote: it names the repo to work on.")
    repo = found.pop("origin")
    if not repo:
        raise Refused("`origin` is not a GitHub repository; this tool only works with GitHub.")
    info = repo_view(repo)
    if not info["hasIssuesEnabled"]:
        raise Refused(f"Issues are disabled on {repo}. Nothing was written. A fork starts that "
                      "way: enable Issues in the repo's settings.")
    if write:
        refuse_parent(repo, found)
        if info["viewerPermission"] not in ("ADMIN", "MAINTAIN", "WRITE", "TRIAGE"):
            raise Refused(f"No write access to {repo}. Nothing was written. `origin` must be "
                          "your own repo or fork.")
    return repo


def refuse_parent(repo, others):
    if same(others.get("upstream"), repo):
        raise Refused(f"{repo} is also the `upstream` remote. Nothing was written: point "
                      "`origin` at your own fork.")
    for name, other in others.items():
        if name == "upstream" or not other or same(other, repo):
            continue
        try:
            info = repo_view(other)
        except Refused:
            continue
        parent = info.get("parent")
        # ADMIN marks the fork as the user's own, not a contributor's.
        if parent and info["viewerPermission"] == "ADMIN" \
                and same(f"{parent['owner']['login']}/{parent['name']}", repo):
            raise Refused(f"`origin` ({repo}) is the parent of your fork {other}. Nothing was "
                          "written: point `origin` at the fork.")


def number_of(issue, repo):
    """An issue number from `7`, `#7` or a URL on the target repo."""
    match = re.fullmatch(r"#?(\d+)", issue)
    if match:
        return int(match.group(1))
    match = re.fullmatch(r"https://github\.com/([^/]+/[^/]+)/(?:issues|pull)/(\d+)/?(?:#.*)?", issue)
    if not match:
        raise Refused(f"`{issue}` is not an issue number or URL.")
    if not same(match.group(1), repo):
        raise Refused(f"{issue} is on {match.group(1)}; this tool only touches {repo}.")
    return int(match.group(2))


def view(repo, number):
    raw = json.loads(run(["gh", "issue", "view", str(number), "-R", repo, "--json",
                          "number,title,state,url,labels,assignees,body,comments"]))
    return {
        "number": raw["number"],
        "title": raw["title"],
        "state": raw["state"],
        "url": raw["url"],
        "labels": [label["name"] for label in raw["labels"]],
        "assignees": [user["login"] for user in raw["assignees"]],
        "body": raw["body"],
        "comments": [{"author": (c["author"] or {}).get("login"), "body": c["body"]}
                     for c in raw["comments"]],
    }


def emit(result):
    print(json.dumps(result, indent=2, ensure_ascii=False))


def api_list(repo, path):
    pages = run(["gh", "api", "--paginate", "--slurp", f"repos/{repo}/issues/{path}"])
    return [item for page in json.loads(pages) for item in page]


def reference(repo, issue):
    home = issue["repository_url"].split("/repos/")[1]
    return ("" if home.lower() == repo.lower() else home) + f"#{issue['number']}"


def children(repo, number):
    found = []
    for raw in api_list(repo, f"{number}/sub_issues"):
        blockers = []
        if (raw.get("issue_dependencies_summary") or {}).get("blocked_by"):
            blockers = [reference(repo, b)
                        for b in api_list(repo, f"{raw['number']}/dependencies/blocked_by")
                        if b["state"] == "open"]
        nested = (raw.get("sub_issues_summary") or {}).get("total")
        found.append({
            "number": raw["number"],
            "title": raw["title"],
            "state": raw["state"].upper(),
            "labels": [label["name"] for label in raw["labels"]],
            "assignees": [user["login"] for user in raw["assignees"]],
            "open_blockers": blockers,
            "children": children(repo, raw["number"]) if nested else [],
        })
    return found


def read(args):
    repo = target()
    issue = view(repo, number_of(args.issue, repo))
    if args.tree:
        issue["children"] = children(repo, issue["number"])
    emit(issue)


def start(args):
    repo = target(write=True)
    issue = view(repo, number_of(args.issue, repo))
    number = issue["number"]
    if "/pull/" in issue["url"]:
        raise Refused(f"#{number} is a pull request, not a ticket. Nothing was written.")
    if issue["state"] != "OPEN":
        raise Refused(f"#{number} is closed. Nothing was written; use `read` to see it.")
    if "wayfinder:map" in issue["labels"]:
        # A claimed map would turn every parallel session away: claim a ticket of it.
        ready = frontier(repo, number)
        if not ready:
            print(f"tracker: map #{number} has no open, unassigned, unblocked ticket. "
                  "Nothing was written.", file=sys.stderr)
            emit({"map": issue})
            return NO_FRONTIER
        ticket = claim(repo, ready[0]["number"])
        emit(dict(ticket, map=issue))
        return
    if issue["assignees"]:
        print(f"tracker: #{number} is already assigned to {', '.join(issue['assignees'])}. "
              "Nothing was written. Ask the user: a resume, or a duplicate session?",
              file=sys.stderr)
        return ASSIGNED
    emit(claim(repo, number))


def frontier(repo, number):
    """A map's open, unassigned, unblocked tickets, in map order."""
    return [c for c in children(repo, number)
            if c["state"] == "OPEN" and not c["assignees"] and not c["open_blockers"]]


def claim(repo, number):
    run(["gh", "issue", "edit", str(number), "-R", repo, "--add-assignee", "@me"])
    return view(repo, number)


# resolve

DECISIONS, FOG, SCOPE = "Decisions so far", "Not yet specified", "Out of scope"
ANSWER = "<!-- tracker:answer -->"  # ends the answer comment, so a rerun can find it
RETRIES = 3
ITEM = re.compile(r"\s{0,3}([-*+]|\d+\.) ")


def newline_of(body):
    return "\r\n" if "\r\n" in body else "\n"


def section(lines, heading):
    """(start, end) line numbers of the text under `## heading`."""
    start, fenced = None, False
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif fenced:
            continue
        elif start is None:
            if line.strip().lower() == f"## {heading}".lower():
                start = i + 1
        elif re.match(r"##? ", line):
            return start, i
    if start is None:
        raise Refused(f"The map has no `## {heading}` heading.")
    return start, len(lines)


def linked(lines, heading, url):
    """Numbers of the list items under `heading` that are the line of the ticket at `url`."""
    start, end = section(lines, heading)
    pattern = re.compile(rf"\s*[-*+] \[.*?\]\({re.escape(url)}\)")
    return [i for i in range(start, end) if pattern.match(lines[i])]


def add_line(body, heading, line):
    """Put `line` after the last text under `heading`."""
    lines = body.splitlines(keepends=True)
    start, end = section(lines, heading)
    last = max(i for i in range(start - 1, end) if lines[i].strip())
    newline = newline_of(body)
    if not lines[last].endswith("\n"):
        lines[last] += newline
    added = [line + newline]
    if not ITEM.match(lines[last]) and not lines[last][:1].isspace():
        added.insert(0, newline)
    if last + 1 < len(lines) and lines[last + 1].startswith("#"):
        added.append(newline)
    lines[last + 1:last + 1] = added
    return "".join(lines)


class TicketLine:
    """The ticket's one line, under Decisions so far or Out of scope."""

    def __init__(self, heading, title, url, gist):
        self.heading, self.url = heading, url
        title = title.replace("[", "\\[").replace("]", "\\]")
        self.line = f"- [{title}]({url}): {gist}"
        self.missing = f"under {heading}: {self.line}"

    def done(self, body):
        lines = body.splitlines(keepends=True)
        moved = self.heading == SCOPE and linked(lines, DECISIONS, self.url)
        return bool(linked(lines, self.heading, self.url)) and not moved

    def apply(self, body):
        lines = body.splitlines(keepends=True)
        if self.heading == SCOPE:
            # A ticket ruled out is no step on the route: its decision line goes.
            for i in reversed(linked(lines, DECISIONS, self.url)):
                del lines[i]
            body = "".join(lines)
        if linked(body.splitlines(keepends=True), self.heading, self.url):
            return body
        return add_line(body, self.heading, self.line)


class RuledOut:
    """A line under Out of scope for work that never had a ticket."""

    def __init__(self, text):
        self.line = f"- {text}"
        self.missing = f"under {SCOPE}: {self.line}"

    def done(self, body):
        lines = body.splitlines()
        start, end = section(lines, SCOPE)
        return self.line in (line.rstrip() for line in lines[start:end])

    def apply(self, body):
        return body if self.done(body) else add_line(body, SCOPE, self.line)


class Correction:
    def __init__(self, old, new, landed):
        self.old, self.new, self.landed = old, new, landed
        self.left = 0  # occurrences of `old` in the body as written
        self.missing = f"the correction of {old!r} to {new!r}"

    def done(self, body):
        old, new = self.fitted(body)
        return body.count(old) <= self.left and new in body

    def fitted(self, body):
        newline = newline_of(body)
        return tuple(t.replace("\r\n", "\n").replace("\n", newline) for t in (self.old, self.new))

    def apply(self, body):
        old, new = self.fitted(body)
        found = body.count(old)
        # Rerun: `new` holds `old`, or the ticket's own line shows the update landed.
        grown = old in new and new in body and found == body.count(new) * new.count(old)
        if grown or (self.landed and not found and new in body):
            self.left = found
            return body
        if found != 1:
            hint = " The new text is there: was it corrected already?" if new and new in body else ""
            raise Refused(f"{old!r} appears {found} times on the map, not once.{hint}")
        body = body.replace(old, new)
        self.left = body.count(old)
        return body


def patches(lines):
    """(start, end) of each list item or paragraph under Not yet specified."""
    start, end = section(lines, FOG)
    found, open_, comment = [], None, False
    for i in range(start, end):
        text = lines[i].strip()
        if comment or text.startswith("<!--"):
            comment, open_ = "-->" not in text, None
        elif not text:
            open_ = None
        elif open_ is None or ITEM.match(lines[i]) and not lines[i][:1].isspace():
            open_ = [i, i + 1]
            found.append(open_)
        else:
            open_[1] = i + 1
    return found


class ClearFog:
    def __init__(self, text, landed):
        self.text, self.landed = text, landed
        self.removed = []
        self.missing = f"the removal of the fog holding {text!r}"

    def holding(self, lines):
        return [(a, b) for a, b in patches(lines) if self.text in "".join(lines[a:b])]

    def done(self, body):
        return not self.holding(body.splitlines(keepends=True))

    def apply(self, body):
        lines = body.splitlines(keepends=True)
        found = self.holding(lines)
        if not found and self.landed:
            return body
        if len(found) != 1:
            raise Refused(f"{self.text!r} is in {len(found)} patches under {FOG}, not one.")
        a, b = found[0]
        self.removed = [line.rstrip("\r\n") for line in lines[a:b]]
        del lines[a:b]
        # Do not leave two blank lines where the patch stood.
        if 0 < a < len(lines) and not lines[a - 1].strip() and not lines[a].strip():
            del lines[a]
        return "".join(lines)


def edited(body, edits):
    for edit in edits:
        body = edit.apply(body)
    return body


@contextlib.contextmanager
def map_lock(repo, number):
    """One writer per map on this machine."""
    name = f"tracker-{os.getuid()}-{repo.replace('/', '-').lower()}-{number}.lock"
    try:
        # A fixed folder, writable in and outside the sandbox, shared by every clone.
        os.makedirs("/tmp/claude", exist_ok=True)
        handle = open(os.path.join("/tmp/claude", name), "a")
    except OSError:
        folder = run(["git", "rev-parse", "--git-common-dir"]).strip()
        handle = open(os.path.join(folder, name), "a")
    with handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def update_map(repo, number, edits):
    """Re-read, edit, write and read back, until the map holds every edit."""
    with map_lock(repo, number):
        missing = []
        for attempt in range(RETRIES + 1):
            if attempt:
                time.sleep(random.uniform(0.2, 0.6) * attempt)
            body = view(repo, number)["body"]
            todo = edits if not attempt else [e for e in edits if not e.done(body)]
            try:
                new = edited(body, todo)
            except Refused as refusal:
                raise Refused(f"Map #{number} was not updated. {refusal}")
            if new == body:
                return
            run(["gh", "issue", "edit", str(number), "-R", repo, "--body-file", "-"], input=new)
            written = view(repo, number)["body"]
            missing = [e.missing for e in edits if not e.done(written)]
            if not missing:
                return
        raise Refused(f"Map #{number} was overwritten {RETRIES + 1} times. It still lacks:\n  "
                      + "\n  ".join(missing) + "\nRerun the same command.")


def parent_of(repo, number):
    try:
        found = json.loads(run(["gh", "api", f"repos/{repo}/issues/{number}/parent"]))
    except Refused as error:
        if "404" not in str(error):
            raise
        raise Refused(f"#{number} is not a sub-issue of a map: name it with --map. "
                      "Nothing was written.")
    home = found["repository_url"].split("/repos/")[1]
    if not same(home, repo):
        raise Refused(f"The map of #{number} is on {home}; this tool only touches {repo}. "
                      "Nothing was written.")
    return found["number"]


def answer_to_post(args, issue):
    """The comment to post, or None when the ticket already has its answer."""
    posted = [c["body"].replace("\r\n", "\n").strip() for c in issue["comments"]
              if ANSWER in c["body"]]
    if not args.answer_file:
        if posted or args.out_of_scope:
            return None
        raise Refused("A ticket needs its answer: give --answer-file (`-` for stdin). "
                      "Nothing was written.")
    try:
        if args.answer_file == "-":
            text = sys.stdin.read()
        else:
            with open(args.answer_file, encoding="utf-8") as file:
                text = file.read()
    except OSError as error:
        raise Refused(f"Cannot read the answer: {error}. Nothing was written.")
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise Refused("The answer is empty. Nothing was written.")
    comment = f"{text}\n\n{ANSWER}"
    if comment in posted:
        return None
    if posted:
        raise Refused(f"#{issue['number']} already has a different answer. Nothing was written. "
                      "Rerun without --answer-file to keep it, or edit the comment on GitHub.")
    return comment


def resolve(args):
    repo = target(write=True)
    issue = view(repo, number_of(args.issue, repo))
    number = issue["number"]
    on_map = "wayfinder:map" in issue["labels"]
    if "/pull/" in issue["url"]:
        raise Refused(f"#{number} is a pull request. Nothing was written.")

    comment = None
    if on_map:
        if args.answer_file or args.gist or args.out_of_scope:
            raise Refused(f"#{number} is a map. --answer-file, --gist and --out-of-scope belong "
                          "to a ticket. Nothing was written.")
        if not (args.correct or args.clear_fog or args.rule_out):
            raise Refused("Nothing to change: give --correct, --clear-fog or --rule-out.")
        the_map = issue
    else:
        if not args.gist:
            raise Refused("A ticket needs its line on the map: give --gist. Nothing was written.")
        map_number = number_of(args.map, repo) if args.map else parent_of(repo, number)
        the_map = view(repo, map_number)
        if "wayfinder:map" not in the_map["labels"]:
            raise Refused(f"#{map_number} is not labelled wayfinder:map. Nothing was written.")
        comment = answer_to_post(args, issue)
    for text in [args.gist or "", *(args.rule_out or [])]:
        if "\n" in text:
            raise Refused("--gist and --rule-out take one line each. Nothing was written.")

    edits, landed = [], False
    if not on_map:
        heading = SCOPE if args.out_of_scope else DECISIONS
        ticket = TicketLine(heading, issue["title"], issue["url"], args.gist)
    try:
        if not on_map:
            landed = ticket.done(the_map["body"])
        # Corrections and fog first, so they never match a line this call adds.
        edits += [Correction(old, new, landed) for old, new in args.correct or []]
        edits += [ClearFog(text, landed) for text in args.clear_fog or []]
        edits += [RuledOut(text) for text in args.rule_out or []]
        edits += [] if on_map else [ticket]
        # A trial run: whatever cannot be applied is refused before the first write.
        edited(the_map["body"], edits)
    except Refused as refusal:
        raise Refused(f"{refusal} Nothing was written.")

    if not on_map:
        if comment:
            run(["gh", "issue", "comment", str(number), "-R", repo, "--body-file", "-"],
                input=comment)
        if issue["state"] == "OPEN":
            reason = ["--reason", "not planned"] if args.out_of_scope else []
            run(["gh", "issue", "close", str(number), "-R", repo, *reason])
    update_map(repo, the_map["number"], edits)

    emit({
        "ticket": None if on_map else number,
        "map": the_map["number"],
        "cleared_fog": [line for e in edits if isinstance(e, ClearFog) for line in e.removed],
        "frontier": [{"number": c["number"], "title": c["title"],
                      "url": f"https://github.com/{repo}/issues/{c['number']}"}
                     for c in frontier(repo, the_map["number"])],
    })


def main():
    parser = argparse.ArgumentParser(prog="tracker.py", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("read", help="print one issue with its comments")
    command.add_argument("issue")
    command.add_argument("--tree", action="store_true", help="add every child, and theirs")
    command.set_defaults(run=read)
    command = commands.add_parser("start", help="claim a ticket and print it")
    command.add_argument("issue")
    command.set_defaults(run=start)
    command = commands.add_parser("resolve", help="answer and close a ticket, update its map")
    command.add_argument("issue")
    command.add_argument("--answer-file", help="the answer, `-` for stdin")
    command.add_argument("--gist", help="the ticket's one line on the map")
    command.add_argument("--map", help="the map, when the ticket is not its sub-issue")
    command.add_argument("--out-of-scope", action="store_true",
                         help="put the ticket's line under Out of scope")
    command.add_argument("--correct", nargs=2, action="append", metavar=("OLD", "NEW"),
                         help="replace text that appears once on the map")
    command.add_argument("--clear-fog", action="append", metavar="TEXT",
                         help="remove the Not yet specified item holding TEXT")
    command.add_argument("--rule-out", action="append", metavar="LINE",
                         help="add a line under Out of scope")
    command.set_defaults(run=resolve)
    args = parser.parse_args()
    try:
        return args.run(args) or 0
    except Refused as refusal:
        print(f"tracker: {refusal}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
