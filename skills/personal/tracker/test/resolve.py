"""Tests for `tracker.py resolve`: run the CLI against a fake gh that keeps state.

    python3 skills/personal/tracker/test/resolve.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "tracker.py"
REPO = "me/proj"

# Each call is atomic, as on GitHub: two processes can still overwrite each other's map.
FAKE_GH = """#!/usr/bin/env python3
import fcntl, json, os, sys, time

args = sys.argv[1:]
body_in = sys.stdin.read() if "--body-file" in args else None
lock = open(os.environ["GH_STATE"] + ".lock", "w")
fcntl.flock(lock, fcntl.LOCK_EX)
with open(os.environ["GH_STATE"]) as f:
    state = json.load(f)
with open(os.environ["GH_LOG"], "a") as f:
    f.write(json.dumps(args) + "\\n")
issues = state["issues"]
pause = 0

def die(message):
    sys.stderr.write(message + "\\n")
    sys.exit(1)

def save():
    with open(os.environ["GH_STATE"], "w") as f:
        json.dump(state, f)

def url(n):
    return "https://github.com/me/proj/issues/%s" % n

def as_rest(n):
    issue = issues[str(n)]
    return {
        "number": int(n),
        "title": issue["title"],
        "state": issue.get("state", "OPEN").lower(),
        "html_url": url(n),
        "repository_url": "https://api.github.com/repos/me/proj",
        "labels": [{"name": l} for l in issue.get("labels", [])],
        "assignees": [{"login": a} for a in issue.get("assignees", [])],
        "sub_issues_summary": {"total": len(issue.get("children", []))},
        "issue_dependencies_summary": {"blocked_by": sum(
            1 for b in issue.get("blocked_by", [])
            if issues[str(b)].get("state", "OPEN") == "OPEN")},
    }

if args[:1] != ["api"] and args[:2] != ["repo", "view"] and args[-2:] != ["-R", "me/proj"] \\
        and args[args.index("-R") + 1:][:1] != ["me/proj"]:
    die("fake gh: a write or read without -R me/proj")

if state.get("fail") == args[1]:
    state["fail"] = None
    save()
    die("HTTP 502: interrupted")

if args[:2] == ["repo", "view"]:
    print(json.dumps({"nameWithOwner": args[2], "hasIssuesEnabled": True,
                      "viewerPermission": "ADMIN", "parent": None}))
elif args[:2] == ["issue", "view"]:
    issue = issues.get(args[2])
    if issue is None:
        die("GraphQL: Could not resolve to an issue with the number of %s." % args[2])
    print(json.dumps({
        "number": int(args[2]), "title": issue["title"], "state": issue.get("state", "OPEN"),
        "url": url(args[2]), "body": issue.get("body", ""),
        "labels": [{"name": n} for n in issue.get("labels", [])],
        "assignees": [{"login": n} for n in issue.get("assignees", [])],
        "comments": [{"author": {"login": "me"}, "body": b} for b in issue.get("comments", [])],
    }))
    if "wayfinder:map" in issue.get("labels", []):
        pause = state.get("slow_map", 0)
elif args[:2] == ["issue", "comment"]:
    issues[args[2]].setdefault("comments", []).append(body_in)
    save()
elif args[:2] == ["issue", "close"]:
    issues[args[2]]["state"] = "CLOSED"
    if "--reason" in args:
        issues[args[2]]["reason"] = args[args.index("--reason") + 1]
    save()
elif args[:2] == ["issue", "edit"] and "--add-assignee" in args:
    issues[args[2]].setdefault("assignees", []).append("me")
    save()
elif args[:2] == ["issue", "edit"]:
    issue = issues[args[2]]
    before = issue.get("body", "")
    issue["body"] = body_in
    if state.get("clobber", 0) > 0:
        state["clobber"] -= 1
        # Someone else saved their own copy of the older body over ours.
        issue["body"] = before.replace(
            "## Not yet specified", state.get("outside", "") + "## Not yet specified")
    save()
elif args[:1] == ["api"]:
    path = [a for a in args[1:] if a.startswith("repos/me/proj/issues/")][0]
    number, *rest = path.split("/")[4:]
    if rest == ["parent"]:
        parents = [n for n, i in issues.items() if int(number) in i.get("children", [])]
        if not parents:
            die("gh: No parent issue found (HTTP 404)")
        print(json.dumps(as_rest(parents[0])))
    else:
        key = "children" if rest == ["sub_issues"] else "blocked_by"
        found = [as_rest(n) for n in issues[number].get(key, [])]
        if key == "children":
            pause = state.get("slow_list", 0)
            for child in found:
                if child["number"] in state.get("stale", []):
                    child["assignees"] = []
        print(json.dumps([found]))
else:
    die("fake gh: unexpected call " + " ".join(args))

fcntl.flock(lock, fcntl.LOCK_UN)
sys.stdout.flush()
time.sleep(pause)
"""

failures = []


def check(name, condition, detail=""):
    print(("ok   " if condition else "FAIL ") + name)
    if not condition:
        failures.append(name)
        if detail:
            print("     " + str(detail).replace("\n", "\n     "))


MAP = """## Destination

A spec for the thing.

## Notes

Keep `#9` as it is.

## Decisions so far

<!-- the index: one line per closed ticket -->

- [Pick a language](https://github.com/me/proj/issues/2): Python, stdlib only

## Not yet specified

- How releases work once
  there is something to release.
- Whether to support Windows.

## Out of scope

- A web UI
"""


def url(n):
    return f"https://github.com/{REPO}/issues/{n}"


def line(n, title, gist):
    return f"- [{title}]({url(n)}): {gist}\n"


LINE_3 = line(3, "Pick a database", "SQLite, one file")
LINE_4 = line(4, "Pick a license", "MIT")
AFTER_2 = "Python, stdlib only\n"


def tickets(body=MAP, **extra):
    issues = {
        "1": {"title": "The map", "body": body, "labels": ["wayfinder:map"],
              "children": [2, 3, 4, 5, 6]},
        "2": {"title": "Pick a language", "state": "CLOSED"},
        "3": {"title": "Pick a database", "assignees": ["me"]},
        "4": {"title": "Pick a license", "assignees": ["me"]},
        "5": {"title": "Design the schema", "blocked_by": [3]},
        "6": {"title": "Name it"},
    }
    return {"issues": issues, **extra}


class World:
    """One repo and one GitHub state, kept across several runs."""

    def __init__(self, state=None):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo, self.state_file, self.log_file = root / "repo", root / "state", root / "log"
        bin_dir = root / "bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text(FAKE_GH)
        (bin_dir / "gh").chmod(0o755)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin",
                        f"https://github.com/{REPO}.git"], check=True)
        self.state_file.write_text(json.dumps(state or tickets()))
        self.env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                        GH_STATE=str(self.state_file), GH_LOG=str(self.log_file),
                        GIT_CONFIG_GLOBAL=os.devnull, PYTHONDONTWRITEBYTECODE="1")

    def start(self, *args):
        return subprocess.Popen([sys.executable, str(SCRIPT), "resolve", *args], cwd=self.repo,
                                env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)

    def run(self, *args, answer=None):
        process = self.start(*args)
        out, err = process.communicate(answer)
        return Done(process.returncode, out, err, self)

    @property
    def issues(self):
        return json.loads(self.state_file.read_text())["issues"]

    @property
    def body(self):
        return self.issues["1"]["body"]

    def set(self, **changes):
        state = json.loads(self.state_file.read_text())
        self.state_file.write_text(json.dumps(dict(state, **changes)))

    @property
    def calls(self):
        if not self.log_file.exists():
            return []
        return [json.loads(l) for l in self.log_file.read_text().splitlines()]

    @property
    def writes(self):
        return [c[1:3] for c in self.calls
                if c[0] == "issue" and c[1] != "view"]


class Done:
    def __init__(self, code, out, err, world):
        self.code, self.out, self.err, self.world = code, out, err, world

    @property
    def data(self):
        try:
            return json.loads(self.out)
        except ValueError:
            return {}

    @property
    def log(self):
        body = self.world.body
        return f"exit {self.code}\n{self.out}{self.err}{self.world.calls}\n{body}"


def resolve_3(world, *more, gist="SQLite, one file", answer="Use SQLite.\n"):
    return world.run("3", "--answer-file", "-", "--gist", gist, *more, answer=answer)


# one call

w = World()
r = resolve_3(w)
check("resolve posts the answer and closes the ticket",
      r.code == 0 and w.issues["3"]["state"] == "CLOSED"
      and len(w.issues["3"]["comments"]) == 1 and "Use SQLite." in w.issues["3"]["comments"][0],
      r.log)
check("resolve adds one line under Decisions so far and changes nothing else",
      w.body == MAP.replace(AFTER_2, AFTER_2 + LINE_3), r.log)
check("resolve prints the new frontier",
      r.data.get("frontier") == [{"number": 5, "title": "Design the schema", "url": url(5)},
                                 {"number": 6, "title": "Name it", "url": url(6)}], r.log)

# two sessions at once

w = World(tickets(slow_map=0.4))
first = w.start("3", "--answer-file", "-", "--gist", "SQLite, one file")
second = w.start("4", "--answer-file", "-", "--gist", "MIT")
for process in (first, second):
    process.stdin.write("Decided.\n")
    process.stdin.close()
codes = [(p.wait(), p.stderr.read()) for p in (first, second)]
check("two concurrent resolves leave both decisions on the map",
      [c for c, _ in codes] == [0, 0] and LINE_3 in w.body and LINE_4 in w.body,
      f"{codes}\n{w.body}")
check("the local lock keeps them from overwriting each other at all",
      w.writes.count(["edit", "1"]) == 2, w.writes)

# overwritten from outside

OUTSIDE = line(7, "Pick a host", "a VPS")
w = World(tickets(clobber=1, outside=OUTSIDE + "\n"))
r = resolve_3(w)
check("a map overwritten from outside is detected and retried",
      r.code == 0 and w.writes.count(["edit", "1"]) == 2 and LINE_3 in w.body, r.log)
check("the retry keeps what the other writer added", OUTSIDE in w.body, r.log)

w = World(tickets(clobber=99))
r = resolve_3(w)
check("an overwrite that outlasts the retries exits 1 and says what is missing",
      r.code == 1 and w.writes.count(["edit", "1"]) == 4 and LINE_3.strip() in r.err
      and "Decisions so far" in r.err, r.log)

# rerunning after an interruption

for step in ("close", "edit"):
    w = World(tickets(fail=step))
    broken = resolve_3(w)
    r = resolve_3(w)
    check(f"rerun after a failed `issue {step}`: one answer, one line, closed",
          broken.code == 1 and r.code == 0 and len(w.issues["3"]["comments"]) == 1
          and w.body.count(LINE_3) == 1 and w.issues["3"]["state"] == "CLOSED", r.log)

w = World()
resolve_3(w)
before = w.body
r = resolve_3(w, gist="SQLite in a single file")
check("rerunning a finished resolve writes nothing, even with a reworded gist",
      r.code == 0 and w.body == before and len(w.writes) == 3 and r.data.get("frontier"), r.log)

r = resolve_3(w, answer="Use Postgres.\n")
check("a different answer is refused rather than posted twice",
      r.code == 1 and len(w.writes) == 3 and "already" in r.err, r.log)

w = World(tickets(fail="close"))
resolve_3(w)
r = w.run("3", "--gist", "SQLite, one file")
check("after the answer is posted, a rerun works without it",
      r.code == 0 and len(w.issues["3"]["comments"]) == 1 and w.body.count(LINE_3) == 1, r.log)

# nothing is written when the call cannot finish

for name, args, message in [
    ("without an answer", ["3", "--gist", "x"], "--answer-file"),
    ("without a gist", ["3", "--answer-file", "-"], "--gist"),
    ("with a gist of two lines", ["3", "--answer-file", "-", "--gist", "a\nb"], "one line"),
    ("with no parent map", ["1000", "--answer-file", "-", "--gist", "x"], "--map"),
]:
    state = tickets()
    state["issues"]["1000"] = {"title": "Loose"}
    w = World(state)
    r = w.run(*args, answer="Yes.")
    check(f"{name}: refused before any write",
          r.code == 1 and not w.writes and message in r.err, r.log)

state = tickets()
state["issues"]["1000"] = {"title": "Loose"}
w = World(state)
r = w.run("1000", "--map", "1", "--answer-file", "-", "--gist", "x", answer="Yes.")
check("--map names the map of a ticket that is not a sub-issue",
      r.code == 0 and line(1000, "Loose", "x") in w.body, r.log)

w = World()
r = w.run("3", "--map", "6", "--answer-file", "-", "--gist", "x", answer="Yes.")
check("--map refuses an issue that is not a map",
      r.code == 1 and not w.writes and "wayfinder:map" in r.err, r.log)

w = World(tickets(body="## Destination\n\nx\n"))
r = resolve_3(w)
check("a map without the heading is refused before any write",
      r.code == 1 and not w.writes and "Decisions so far" in r.err, r.log)

EMPTY = ("## Destination\r\n\r\nx\r\n\r\n## Decisions so far\r\n\r\n"
         "<!-- index -->\r\n\r\n## Not yet specified\r\n\r\n## Out of scope")
w = World(tickets(body=EMPTY))
r = resolve_3(w)
check("the first decision goes after the comment, keeping the body's line endings",
      r.code == 0 and w.body == EMPTY.replace(
          "<!-- index -->\r\n", "<!-- index -->\r\n\r\n" + LINE_3.strip() + "\r\n"), r.log)

# correcting a line

w = World()
r = w.run("1", "--correct", "Python, stdlib only", "Python 3.9, stdlib only")
check("--correct on a map replaces that text and nothing else",
      r.code == 0 and w.body == MAP.replace("Python, stdlib only", "Python 3.9, stdlib only")
      and w.writes == [["edit", "1"]] and r.data.get("frontier"), r.log)

for name, old in [("absent", "Rust"), ("there twice", "the")]:
    w = World()
    r = resolve_3(w, "--correct", old, "x")
    check(f"--correct with old text {name} fails and writes nothing",
          r.code == 1 and not w.writes and repr(old) in r.err and "Nothing was written" in r.err,
          r.log)

for name, old, new in [("replaced", "Python, stdlib only", "Go"),
                       ("extended", "A web UI", "A web UI or a TUI")]:
    w = World(tickets(fail="edit"))
    resolve_3(w, "--correct", old, new)
    r = resolve_3(w, "--correct", old, new)
    check(f"rerun after a failed map write applies the {name} text once",
          r.code == 0 and w.body == MAP.replace(old, new).replace(
              (new if name == "replaced" else "stdlib only") + "\n",
              (new if name == "replaced" else "stdlib only") + "\n" + LINE_3, 1), r.log)
    r = resolve_3(w, "--correct", old, new)
    check(f"rerun after it landed leaves the {name} text alone",
          r.code == 0 and w.writes.count(["edit", "1"]) == 2, r.log)

# fog and scope

w = World()
r = w.run("1", "--clear-fog", "releases work")
check("--clear-fog removes the whole item and leaves every other line",
      r.code == 0 and w.body == MAP.replace(
          "- How releases work once\n  there is something to release.\n", ""), r.log)
check("--clear-fog prints what it removed",
      r.data.get("cleared_fog") == ["- How releases work once",
                                    "  there is something to release."], r.log)

for name, text in [("absent", "Linux"), ("in two items", "e")]:
    w = World()
    r = w.run("1", "--clear-fog", text)
    check(f"--clear-fog with text {name} fails and writes nothing",
          r.code == 1 and not w.writes, r.log)

w = World()
r = w.run("1", "--rule-out", "Windows: nobody asked", "--clear-fog", "Windows")
check("fog moves to Out of scope with every other line unchanged",
      r.code == 0 and w.body == MAP.replace("- Whether to support Windows.\n", "").replace(
          "- A web UI\n", "- A web UI\n- Windows: nobody asked\n"), r.log)

w = World()
r = w.run("3", "--out-of-scope", "--gist", "no data to keep")
check("--out-of-scope closes the ticket as not planned, under Out of scope only",
      r.code == 0 and w.issues["3"].get("reason") == "not planned"
      and w.body == MAP + line(3, "Pick a database", "no data to keep")
      and not w.issues["3"].get("comments"), r.log)

w = World()
r = w.run("2", "--out-of-scope", "--gist", "not needed")
check("--out-of-scope moves a decided ticket's line out of Decisions so far",
      r.code == 0 and w.body == MAP.replace(
          line(2, "Pick a language", "Python, stdlib only"), "")
      + line(2, "Pick a language", "not needed"), r.log)

w = World()
r = w.run("1", "--gist", "x")
check("a map takes no gist", r.code == 1 and not w.writes, r.log)


# the call's own lines are not corrected

both = ["--correct", "stdlib only", "3.9 and up", ]
w = World()
r = resolve_3(w, *both, gist="stdlib only, no ORM")
again = resolve_3(w, *both, gist="stdlib only, no ORM")
check("--correct leaves the line this call adds alone, on the first run and a rerun",
      r.code == 0 and again.code == 0 and line(3, "Pick a database", "stdlib only, no ORM") in w.body
      and "Python, 3.9 and up" in w.body, r.log + again.log)

w = World()
r = w.run("1", "--correct", "web UI", "GUI", "--rule-out", "A web UI for admins")
check("--correct leaves the --rule-out line of the same call alone",
      r.code == 0 and "- A GUI\n- A web UI for admins\n" in w.body, r.log)

# a gist that links another ticket is not that ticket's line

LINKING = MAP.replace("Python, stdlib only", f"superseded by [Pick a database]({url(3)})")
w = World(tickets(body=LINKING))
r = resolve_3(w)
check("a link to the ticket inside another line's gist does not count as its line",
      r.code == 0 and LINE_3 in w.body, r.log)
w = World(tickets(body=LINKING))
r = w.run("3", "--out-of-scope", "--gist", "no data")
check("--out-of-scope keeps another ticket's line that links to it",
      r.code == 0 and "superseded by" in w.body, r.log)

w = World()
r = w.run("1", "--rule-out", "Mobile app ")
check("--rule-out with trailing space adds one line and succeeds",
      r.code == 0 and w.body.count("- Mobile app") == 1, r.log)

# claiming

state = tickets(slow_list=0.5)
state["issues"]["3"]["state"] = "CLOSED"
w = World(state)
claims = [subprocess.Popen([sys.executable, str(SCRIPT), "start", "1"], cwd=w.repo, env=w.env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
          for _ in range(2)]
got = []
for process in claims:
    out, err = process.communicate()
    got.append((process.returncode, json.loads(out).get("number") if out else err))
check("two sessions starting on one map claim different tickets",
      [c for c, _ in got] == [0, 0] and sorted(n for _, n in got) == [5, 6], got)

state = tickets(stale=[5])
state["issues"]["5"]["assignees"] = ["me"]
state["issues"]["3"]["state"] = "CLOSED"
w = World(state)
process = subprocess.run([sys.executable, str(SCRIPT), "start", "1"], cwd=w.repo, env=w.env,
                         capture_output=True, text=True)
check("start skips a ticket the sub-issue list still shows as free",
      process.returncode == 0 and json.loads(process.stdout)["number"] == 6
      and w.issues["5"]["assignees"] == ["me"], process.stdout + process.stderr)


print()
if failures:
    print(f"{len(failures)} failed")
    sys.exit(1)
print("all passed")
