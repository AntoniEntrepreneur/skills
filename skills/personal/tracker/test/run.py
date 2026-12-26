"""Tests for tracker.py: run the CLI in a throwaway git repo against a fake gh.

    python3 skills/personal/tracker/test/run.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "tracker.py"

# A fork clone as gh sees it: a call that names no repo would go to the parent.
FAKE_GH = """#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
with open(os.environ["GH_STATE"]) as f:
    state = json.load(f)
with open(os.environ["GH_LOG"], "a") as f:
    f.write(json.dumps(args) + "\\n")

def die(message):
    sys.stderr.write(message + "\\n")
    sys.exit(1)

def repo_of(name):
    repo = state["repos"].get(name)
    if repo is None:
        die("GraphQL: Could not resolve to a Repository with the name '%s'." % name)
    return repo

def target():
    if "-R" not in args:
        die("fake gh: no -R, this call would hit the parent")
    name = args[args.index("-R") + 1]
    return name, repo_of(name)

if args[:2] == ["repo", "view"]:
    name = args[2]
    repo = repo_of(name)
    parent = repo.get("parent")
    print(json.dumps({
        "nameWithOwner": name,
        "hasIssuesEnabled": repo.get("issues_enabled", True),
        "viewerPermission": repo.get("permission", "ADMIN"),
        "parent": None if not parent else {
            "name": parent.split("/")[1], "owner": {"login": parent.split("/")[0]}},
    }))
elif args[:2] == ["issue", "view"]:
    name, repo = target()
    issue = repo["issues"].get(args[2])
    if issue is None:
        die("GraphQL: Could not resolve to an issue or pull request with the number of %s." % args[2])
    print(json.dumps({
        "number": int(args[2]),
        "title": issue["title"],
        "state": issue.get("state", "OPEN"),
        "url": "https://github.com/%s/%s/%s" % (name, issue.get("kind", "issues"), args[2]),
        "body": issue.get("body", ""),
        "labels": [{"name": n} for n in issue.get("labels", [])],
        "assignees": [{"login": n} for n in issue.get("assignees", [])],
        "comments": [{"author": {"login": a}, "body": b} for a, b in issue.get("comments", [])],
    }))
elif args[:2] == ["issue", "edit"]:
    name, repo = target()
    if state.get("edit_error"):
        die(state["edit_error"])
    repo["issues"][args[2]].setdefault("assignees", []).append("me")
    with open(os.environ["GH_STATE"], "w") as f:
        json.dump(state, f)
elif args[:1] == ["api"]:
    path = [a for a in args[1:] if a.startswith("repos/")][0]
    _, owner, repo_name, _, number, *rest = path.split("/")
    name = owner + "/" + repo_name
    issues = repo_of(name)["issues"]

    def as_rest(n):
        issue = issues[str(n)]
        blockers = issue.get("blocked_by", [])
        return {
            "number": n,
            "title": issue["title"],
            "state": issue.get("state", "OPEN").lower(),
            "repository_url": "https://api.github.com/repos/" + name,
            "labels": [{"name": l} for l in issue.get("labels", [])],
            "assignees": [{"login": a} for a in issue.get("assignees", [])],
            "sub_issues_summary": {"total": len(issue.get("children", []))},
            "issue_dependencies_summary": {"blocked_by": sum(
                1 for b in blockers if issues[str(b)].get("state", "OPEN") == "OPEN")},
        }

    if rest == ["sub_issues"]:
        found = [as_rest(n) for n in issues[number].get("children", [])]
    else:
        found = [as_rest(n) for n in issues[number].get("blocked_by", [])]
    # Two pages, as --paginate --slurp returns them.
    print(json.dumps([found[:1], found[1:]]))
else:
    die("fake gh: unexpected call " + " ".join(args))
"""

failures = []


def check(name, condition, detail=""):
    print(("ok   " if condition else "FAIL ") + name)
    if not condition:
        failures.append(name)
        if detail:
            print("     " + str(detail).replace("\n", "\n     "))


FORK = "me/proj"
PARENT = "them/proj"


def world(issues=None, **fork):
    issues = issues if issues is not None else {
        "7": {"title": "Fix the thing", "body": "Do it.", "labels": ["bug"],
              "comments": [["them", "A note."]]},
    }
    return {"repos": {
        FORK: {"parent": PARENT, "issues": issues, **fork},
        PARENT: {"permission": "READ", "issues": {"7": {"title": "Upstream issue"}}},
    }}


class Run:
    def __init__(self, args, state=None, remotes=None):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo, bin_dir = tmp / "repo", tmp / "bin"
            repo.mkdir()
            bin_dir.mkdir()
            (bin_dir / "gh").write_text(FAKE_GH)
            (bin_dir / "gh").chmod(0o755)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            if remotes is None:
                remotes = {"origin": f"https://github.com/{FORK}.git",
                           "upstream": f"https://github.com/{PARENT}.git"}
            for name, url in remotes.items():
                subprocess.run(["git", "-C", str(repo), "remote", "add", name, url], check=True)
            (tmp / "state.json").write_text(json.dumps(state or world()))
            env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                       GH_STATE=str(tmp / "state.json"), GH_LOG=str(tmp / "log"),
                       GIT_CONFIG_GLOBAL=os.devnull, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=repo, env=env,
                                  capture_output=True, text=True)
            self.code, self.out, self.err = done.returncode, done.stdout, done.stderr
            log = tmp / "log"
            self.calls = [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []

    @property
    def writes(self):
        return [c for c in self.calls
                if c[:1] == ["issue"] and c[1] != "view" or "--method" in c or "-X" in c]

    @property
    def data(self):
        try:
            return json.loads(self.out)
        except ValueError:
            return {}

    @property
    def log(self):
        return f"exit {self.code}\n{self.out}{self.err}{self.calls}"


def names_parent(run):
    return any(PARENT in a for c in run.calls for a in c)


# read

r = Run(["read", "7"])
check("read returns title, state, labels, body and comments together",
      r.code == 0 and r.data == {
          "number": 7, "title": "Fix the thing", "state": "OPEN",
          "url": f"https://github.com/{FORK}/issues/7", "labels": ["bug"], "assignees": [],
          "body": "Do it.", "comments": [{"author": "them", "body": "A note."}]}, r.log)
check("read targets the fork, not gh's default parent",
      r.code == 0 and not names_parent(r) and not r.writes, r.log)

tree = {
    "1": {"title": "The map", "labels": ["wayfinder:map"], "children": [2, 3]},
    "2": {"title": "Done one", "state": "CLOSED", "assignees": ["me"], "children": [4]},
    "3": {"title": "Waiting", "blocked_by": [2, 5]},
    "4": {"title": "Grandchild", "assignees": ["them"]},
    "5": {"title": "Open blocker"},
}
r = Run(["read", "1", "--tree"], world(tree))
check("--tree returns every child with state, assignee and open blockers, nested",
      r.code == 0 and r.data.get("children") == [
          {"number": 2, "title": "Done one", "state": "CLOSED", "labels": [], "assignees": ["me"],
           "open_blockers": [], "children": [
               {"number": 4, "title": "Grandchild", "state": "OPEN", "labels": [],
                "assignees": ["them"], "open_blockers": [], "children": []}]},
          {"number": 3, "title": "Waiting", "state": "OPEN", "labels": [], "assignees": [],
           "open_blockers": ["#5"], "children": []}], r.log)
check("--tree stays on the fork and writes nothing",
      r.code == 0 and not names_parent(r) and not r.writes, r.log)

# start

r = Run(["start", "7"])
check("start claims an unassigned ticket and prints its content",
      r.code == 0 and r.data.get("assignees") == ["me"] and r.data.get("body") == "Do it."
      and r.data.get("comments") == [{"author": "them", "body": "A note."}], r.log)
check("start's only write is the claim, on the fork",
      r.writes == [["issue", "edit", "7", "-R", FORK, "--add-assignee", "@me"]]
      and not names_parent(r), r.log)

r = Run(["start", "7"], world({"7": {"title": "Taken", "assignees": ["me"]}}))
check("start on an assigned ticket exits 3 and writes nothing, even when it is our own account",
      r.code == 3 and not r.writes and "assigned to me" in r.err, r.log)

r = Run(["start", "7"], world({"7": {"title": "Old", "state": "CLOSED"}}))
check("start on a closed ticket writes nothing",
      r.code == 1 and not r.writes and "closed" in r.err, r.log)

r = Run(["start", "7"], world({"7": {"title": "A PR", "kind": "pull"}}))
check("start on a pull request writes nothing",
      r.code == 1 and not r.writes and "pull request" in r.err, r.log)

charted = {
    "1": {"title": "The map", "body": "## Destination", "labels": ["wayfinder:map"],
          "children": [2, 3, 4, 5]},
    "2": {"title": "Closed", "state": "CLOSED"},
    "3": {"title": "Taken", "assignees": ["me"]},
    "4": {"title": "Blocked", "blocked_by": [3]},
    "5": {"title": "Next up", "body": "## Question"},
}
r = Run(["start", "1"], world(charted))
check("start on a map claims its first frontier ticket and prints both",
      r.code == 0 and r.data.get("number") == 5 and r.data.get("assignees") == ["me"]
      and r.data.get("map", {}).get("body") == "## Destination"
      and r.writes == [["issue", "edit", "5", "-R", FORK, "--add-assignee", "@me"]], r.log)

r = Run(["start", "1"], world(dict(charted, **{"1": dict(charted["1"], children=[2, 3, 4])})))
check("start on a map with no frontier ticket exits 4, prints the map and writes nothing",
      r.code == 4 and not r.writes and r.data.get("map", {}).get("number") == 1, r.log)

# the target repo

URL = "https://github.com/{}/issues/7"

r = Run(["start", URL.format(PARENT)])
check("an issue URL on the parent is refused with no call to it",
      r.code == 1 and not r.writes and not names_parent(r) and PARENT in r.err, r.log)

r = Run(["start", URL.format(FORK)])
check("an issue URL on the user's own repo works, and gh only gets the number",
      r.code == 0 and r.writes == [["issue", "edit", "7", "-R", FORK, "--add-assignee", "@me"]],
      r.log)

r = Run(["start", "7"], remotes={"origin": f"git@github.com:{PARENT}.git",
                                 "mine": f"git@github.com:{FORK}.git"})
check("origin being the parent of the user's fork refuses the write",
      r.code == 1 and not r.writes and "parent" in r.err, r.log)

r = Run(["start", "7"], remotes={"origin": f"https://github.com/{FORK}",
                                 "upstream": f"https://github.com/{FORK}.git"})
check("an origin that is also the `upstream` remote refuses the write",
      r.code == 1 and not r.writes and "upstream" in r.err, r.log)

theirs = world()
theirs["repos"]["friend/proj"] = {"parent": FORK, "permission": "READ", "issues": {}}
r = Run(["start", "7"], theirs, remotes={"origin": f"ssh://git@github.com/{FORK}.git",
                                         "friend": "git@github.com:friend/proj.git"})
check("a contributor's fork among the remotes does not block writing to our own repo",
      r.code == 0 and len(r.writes) == 1, r.log)

r = Run(["start", "7"], world(permission="READ"))
check("read-only access is reported before any write",
      r.code == 1 and not r.writes and "write access" in r.err and FORK in r.err, r.log)

r = Run(["read", "7"], world(permission="READ"))
check("read-only access can still read", r.code == 0, r.log)

for command in (["start", "7"], ["read", "7"]):
    r = Run(command, world(issues_enabled=False))
    check(f"{command[0]}: disabled issues are reported before any write",
          r.code == 1 and not r.writes and "Issues are disabled on me/proj" in r.err, r.log)

    r = Run(command, {"repos": {}})
    check(f"{command[0]}: missing repo access is reported before any write",
          r.code == 1 and not r.writes and "Cannot access me/proj" in r.err, r.log)

r = Run(["read", "7"], remotes={"origin": "https://gitlab.com/me/proj.git"})
check("an origin that is not GitHub is refused without asking GitHub about that name",
      r.code == 1 and not r.calls and "GitHub" in r.err, r.log)

r = Run(["read", "7"], remotes={})
check("no origin remote is reported", r.code == 1 and not r.calls and "origin" in r.err, r.log)

r = Run(["start", "7"], dict(world(), edit_error="Post https://api.github.com/graphql: "
                                                "tls: failed to verify certificate"))
check("a TLS failure says to rerun outside the sandbox",
      r.code == 1 and "outside the sandbox" in r.err, r.log)

# publish has its own fake gh, which keeps the issues it is given.
check("the publish suite passes",
      subprocess.run([sys.executable, str(Path(__file__).with_name("publish.py"))]).returncode == 0)

# resolve has its own suite and fake gh

check("resolve.py passes", subprocess.run(
    [sys.executable, str(Path(__file__).with_name("resolve.py"))]).returncode == 0)

print()
if failures:
    print(f"{len(failures)} failed")
    sys.exit(1)
print("all passed")
