#!/usr/bin/env python3
"""GitHub issue operations for agents, aimed only at the user's own repo.

    tracker.py read <issue> [--tree]
    tracker.py start <ticket or map>

The repo is the one `origin` names. Exit codes: 0 done, 1 refused or failed,
2 bad usage, 3 the ticket is already assigned, 4 the map has no ticket to claim.
"""

import argparse
import json
import re
import subprocess
import sys

ASSIGNED = 3  # start: someone already holds the ticket
NO_FRONTIER = 4  # start: the map has no ticket to claim


class Refused(Exception):
    pass


def run(command):
    try:
        done = subprocess.run(command, capture_output=True, text=True)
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
        frontier = [c for c in children(repo, number)
                    if c["state"] == "OPEN" and not c["assignees"] and not c["open_blockers"]]
        if not frontier:
            print(f"tracker: map #{number} has no open, unassigned, unblocked ticket. "
                  "Nothing was written.", file=sys.stderr)
            emit({"map": issue})
            return NO_FRONTIER
        ticket = claim(repo, frontier[0]["number"])
        emit(dict(ticket, map=issue))
        return
    if issue["assignees"]:
        print(f"tracker: #{number} is already assigned to {', '.join(issue['assignees'])}. "
              "Nothing was written. Ask the user: a resume, or a duplicate session?",
              file=sys.stderr)
        return ASSIGNED
    emit(claim(repo, number))


def claim(repo, number):
    run(["gh", "issue", "edit", str(number), "-R", repo, "--add-assignee", "@me"])
    return view(repo, number)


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
    args = parser.parse_args()
    try:
        return args.run(args) or 0
    except Refused as refusal:
        print(f"tracker: {refusal}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
