"""Tests for `tracker.py publish`, against a fake gh that keeps the issues it is given.

    python3 skills/personal/tracker/test/publish.py

run.py runs this file too.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "tracker.py"

FAKE_GH = """#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
with open(os.environ["GH_STATE"]) as f:
    state = json.load(f)
with open(os.environ["GH_LOG"], "a") as f:
    f.write(json.dumps(args) + "\\n")
issues, labels = state["issues"], state["labels"]

def die(message):
    sys.stderr.write(message + "\\n")
    sys.exit(1)

def save():
    with open(os.environ["GH_STATE"], "w") as f:
        json.dump(state, f)

def option(name):
    return [args[i + 1] for i, a in enumerate(args) if a == name]

def on_fork(name):
    if name != "me/proj":
        die("fake gh: this call would leave the fork: " + name)

def as_rest(n):
    issue = issues[str(n)]
    return {
        "id": 1000 + int(n), "number": int(n), "title": issue["title"], "body": issue["body"],
        "state": "open", "labels": [{"name": l} for l in issue["labels"]],
        "repository_url": "https://api.github.com/repos/me/proj",
        "html_url": "https://github.com/me/proj/issues/%s" % n,
        **({"pull_request": {}} if issue.get("pull") else {}),
    }

def failing(kind):
    # state["fail"]: the nth call of one kind fails, before or after it takes effect.
    fail = state.get("fail")
    if not fail or fail["kind"] != kind:
        return None
    fail["nth"] -= 1
    save()
    return fail["when"] if fail["nth"] == 0 else None

if args[:2] == ["repo", "view"]:
    on_fork(args[2])
    print(json.dumps({"nameWithOwner": args[2], "hasIssuesEnabled": True,
                      "viewerPermission": "ADMIN", "parent": None}))
elif args[:2] == ["label", "list"]:
    on_fork(option("-R")[0])
    print(json.dumps([{"name": l} for l in labels]))
elif args[:2] == ["label", "create"]:
    on_fork(option("-R")[0])
    if args[2].lower() in [l.lower() for l in labels]:
        die("label with name \\"%s\\" already exists" % args[2])
    labels.append(args[2])
    save()
elif args[:2] == ["issue", "view"]:
    on_fork(option("-R")[0])
    if args[2] not in issues:
        die("GraphQL: Could not resolve to an issue with the number of %s." % args[2])
    found = as_rest(args[2])
    print(json.dumps({"number": found["number"], "title": found["title"], "state": "OPEN",
                      "url": found["html_url"], "body": found["body"], "labels": found["labels"],
                      "assignees": [], "comments": []}))
elif args[:1] == ["api"]:
    path = [a for a in args[1:] if a.startswith("repos/")][0].split("?")[0]
    method = (option("--method") or ["GET"])[0]
    _, owner, repo, _, *rest = path.split("/")
    on_fork(owner + "/" + repo)
    fields = {}
    for pair in option("-f") + option("-F"):
        key, value = pair.split("=", 1)
        if key.endswith("[]"):
            fields.setdefault(key[:-2], []).append(value)
        else:
            fields[key] = value

    if rest == [] and method == "GET":
        # state["unlisted"]: GitHub's list trails a create; reading by number does not.
        newest = [as_rest(n) for n in sorted(issues, key=int, reverse=True)
                  if n not in state.get("unlisted", [])]
        print(json.dumps(newest if "--slurp" not in args else [newest]))
    elif rest == []:
        when = failing("create")
        if when == "before":
            die("HTTP 502: Bad Gateway")
        # state["gap"]: numbers a discussion took.
        number = max([int(n) for n in issues] + [0]) + 1 + state.pop("gap", 0)
        if state.get("lag"):
            state.setdefault("unlisted", []).append(str(number))
        issues[str(number)] = {"title": fields["title"], "body": fields.get("body", ""),
                               "labels": fields.get("labels", []) + state.get("auto_labels", []),
                               "children": [], "blocked_by": []}
        save()
        if when == "after":
            die("HTTP 502: Bad Gateway")
        print(json.dumps(as_rest(number)))
    elif len(rest) == 1:
        if rest[0] not in issues:
            die("HTTP 404: Not Found")
        if method == "PATCH":
            issues[rest[0]].update(fields)
            save()
        print(json.dumps(as_rest(rest[0])))
    else:
        number, edge = rest[0], {"sub_issues": "children", "blocked_by": "blocked_by"}[rest[-1]]
        if method == "POST":
            if failing(edge):
                die("HTTP 502: Bad Gateway")
            other = int(fields["sub_issue_id" if edge == "children" else "issue_id"]) - 1000
            if other in issues[number][edge]:
                die("HTTP 422: already exists")
            if edge not in state.get("ignore", []):
                issues[number][edge].append(other)
                save()
            print("{}")
        else:
            found = [as_rest(n) for n in issues[number][edge]]
            print(json.dumps([found[:1], found[1:]] if "--slurp" in args else found))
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


def issue(title, body="", labels=(), **more):
    return {"title": title, "body": body, "labels": list(labels), "children": [],
            "blocked_by": [], **more}


class World:
    """A clone of me/proj and the GitHub behind it, kept between runs."""

    def __init__(self, manifest, issues=None, labels=("bug", "Ready-For-Agent"), **state):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo, self.bin = root / "repo", root / "bin"
        self.state_file, self.log_file = root / "state.json", root / "log"
        self.manifest = root / "manifest.json"
        self.repo.mkdir()
        self.bin.mkdir()
        (self.bin / "gh").write_text(FAKE_GH)
        (self.bin / "gh").chmod(0o755)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin",
                        "https://github.com/me/proj.git"], check=True)
        self.write_state({"issues": issues or {}, "labels": list(labels), **state})
        self.write(manifest)
        self.log_file.write_text("")

    def write(self, manifest):
        self.manifest.write_text(json.dumps(manifest))

    def write_state(self, state):
        self.state_file.write_text(json.dumps(state))

    @property
    def state(self):
        return json.loads(self.state_file.read_text())

    def heal(self):
        self.write_state({k: v for k, v in self.state.items() if k != "fail"})

    def publish(self, *flags):
        self.log_file.write_text("")
        env = dict(os.environ, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                   GH_STATE=str(self.state_file), GH_LOG=str(self.log_file),
                   GIT_CONFIG_GLOBAL=os.devnull, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, str(SCRIPT), "publish", str(self.manifest), *flags],
                              cwd=self.repo, env=env, capture_output=True, text=True)
        calls = [json.loads(line) for line in self.log_file.read_text().splitlines()]
        return Result(done, calls)

    def files(self):
        return sorted(p.name for p in Path(self.tmp.name).iterdir())


class Result:
    def __init__(self, done, calls):
        self.code, self.out, self.err, self.calls = done.returncode, done.stdout, done.stderr, calls

    @property
    def writes(self):
        return [c for c in self.calls if "--method" in c or c[:2] == ["label", "create"]]

    @property
    def data(self):
        try:
            return json.loads(self.out)
        except ValueError:
            return {}

    @property
    def log(self):
        return f"exit {self.code}\n{self.out}{self.err}{self.calls}"


PROSE = "Rules 1, 2 and 6 still apply. See #1 and step 2."
BREAKDOWN = {
    "parent": {"key": "spec", "title": "The spec", "body": "Starts with {{api}}.",
               "labels": ["epic"]},
    "labels": ["ready-for-agent"],
    "issues": [
        {"key": "ui", "title": "Screen", "body": "Needs {{api}}. " + PROSE,
         "blocked_by": ["api"]},
        {"key": "api", "title": "Endpoint", "labels": ["bug"],
         "body": PROSE + " The screen is {{ui}}; ${{ secrets.TOKEN }} and \\{{ui}} stay."},
    ],
}

# The plan

w = World(BREAKDOWN)
before, files = w.state, w.files()
r = w.publish()
check("without --apply nothing is written, on GitHub or on disk",
      r.code == 0 and not r.writes and w.state == before and w.files() == files, r.log)
check("the plan shows every title, label, parent and edge, in creation order",
      r.data.get("applied") is False
      and r.data.get("parent") == {"key": "spec", "title": "The spec", "labels": ["epic"]}
      and r.data.get("issues") == [
          {"key": "api", "title": "Endpoint", "labels": ["bug", "Ready-For-Agent"],
           "parent": "spec", "blocked_by": []},
          {"key": "ui", "title": "Screen", "labels": ["Ready-For-Agent"],
           "parent": "spec", "blocked_by": ["api"]}], r.log)
check("the plan reports missing labels apart from the ones it reuses",
      r.data.get("missing_labels") == ["epic"]
      and r.data.get("reused_labels") == ["bug", "Ready-For-Agent"], r.log)

# Publishing

r = w.publish("--apply")
made = {i["title"]: (int(n), i) for n, i in w.state["issues"].items()}
spec, api, ui = (made.get(t, (0, issue(t))) for t in ("The spec", "Endpoint", "Screen"))
check("--apply creates the parent, then each issue after its blockers",
      r.code == 0 and (spec[0], api[0], ui[0]) == (1, 2, 3) and len(made) == 3, r.log)
check("marked keys become issue numbers, including ones created later",
      spec[1]["body"] == "Starts with #2." and ui[1]["body"] == "Needs #2. " + PROSE, r.log)
check("prose numbers, spaced braces and escaped keys are published unchanged",
      api[1]["body"] == PROSE + " The screen is #3; ${{ secrets.TOKEN }} and {{ui}} stay.", r.log)
check("labels, sub-issues in manifest order and blocking edges are set",
      api[1]["labels"] == ["bug", "Ready-For-Agent"] and ui[1]["labels"] == ["Ready-For-Agent"]
      and spec[1]["labels"] == ["epic"] and spec[1]["children"] == [3, 2]
      and ui[1]["blocked_by"] == [2] and api[1]["blocked_by"] == [], w.state)
check("a label that exists is reused and only the missing one is created",
      w.state["labels"] == ["bug", "Ready-For-Agent", "epic"], w.state)
check("the result maps every key to its issue",
      r.data.get("applied") is True and r.data.get("mismatches") == []
      and {i["key"]: i["number"] for i in r.data.get("issues", [])} == {"api": 2, "ui": 3}
      and r.data.get("parent", {}).get("number") == 1, r.log)

before = w.state
r = w.publish("--apply")
check("a second --apply of a finished publish writes nothing",
      r.code == 0 and not r.writes and w.state == before, r.log)

existing = {"40": issue("Old spec", "Keep me.")}
SMALL = {"parent": 40, "issues": [{"key": "a", "title": "A", "body": "one"},
                                  {"key": "b", "title": "B", "body": "two",
                                   "blocked_by": ["a"]}]}
w = World(SMALL, existing)
r = w.publish("--apply")
check("an existing issue can be the parent, and its title and body are left alone",
      r.code == 0 and w.state["issues"]["40"]["children"] == [41, 42]
      and w.state["issues"]["40"]["body"] == "Keep me.", r.log)

# Rejected before any write

a, b = {"key": "a", "title": "A"}, {"key": "b", "title": "B"}
for name, manifest, message in (
    ("an unknown key in a body", {"issues": [dict(a, body="See {{nope}}.")]}, "nope"),
    ("an unknown blocker key", {"issues": [dict(a, blocked_by=["nope"])]}, "nope"),
    ("a duplicate key", {"issues": [a, dict(b, key="a")]}, "duplicate"),
    ("a key shared with the parent", {"parent": dict(a), "issues": [a]}, "duplicate"),
    ("a dependency cycle", {"issues": [dict(a, blocked_by=["b"]), dict(b, blocked_by=["a"])]},
     "cycle"),
    ("a misspelled field", {"issues": [dict(a, blockers=["b"])]}, "blockers"),
    ("a missing title", {"issues": [{"key": "a"}]}, "title"),
    ("a parent that does not exist", {"parent": 9, "issues": [a]}, "9"),
):
    for flags in ([], ["--apply"]):
        w = World(manifest)
        before, files = w.state, w.files()
        r = w.publish(*flags)
        check(f"{name} is rejected {' '.join(flags) or 'in the plan'} with nothing written",
              r.code == 1 and message in r.err and not r.writes and w.state == before
              and w.files() == files, r.log)

# Resuming

THREE = {"labels": ["new"], "issues": [
    {"key": "a", "title": "A", "body": "Then {{c}}."},
    {"key": "b", "title": "B", "blocked_by": ["a"]},
    {"key": "c", "title": "C", "blocked_by": ["b"]},
]}


def finished(world):
    state = world.state["issues"]
    return [(n, i["title"], i["body"], i["blocked_by"]) for n, i in sorted(state.items())] == [
        ("1", "A", "Then #3.", []), ("2", "B", "", [1]), ("3", "C", "", [2])]


for name, fail in (
    ("a create that failed", {"kind": "create", "nth": 2, "when": "before"}),
    ("a create whose answer was lost", {"kind": "create", "nth": 2, "when": "after"}),
    ("a blocking edge that failed", {"kind": "blocked_by", "nth": 2, "when": "before"}),
):
    w = World(THREE, fail=fail)
    first = w.publish("--apply")
    w.heal()
    r = w.publish("--apply")
    check(f"a rerun after {name} resumes without duplicates",
          first.code == 1 and "rerun" in first.err and r.code == 0 and finished(w),
          first.log + "\n" + r.log + str(w.state))

for name, gap in (("", 0), (" past numbers that hold no issue", 2)):
    w = World({"issues": [{"key": "a", "title": "A"}]}, {"5": issue("Old")}, lag=True, gap=gap,
              fail={"kind": "create", "nth": 1, "when": "after"})
    first = w.publish("--apply")
    w.heal()
    r = w.publish("--apply")
    check(f"a resume finds a lost issue the list does not show yet{name}",
          first.code == 1 and r.code == 0 and sorted(w.state["issues"]) == ["5", str(6 + gap)],
          r.log + str(w.state))

# An older issue with the same text must not be taken for the one that was lost.
w = World({"issues": [{"key": "a", "title": "A"}]}, {"5": issue("A")},
          fail={"kind": "create", "nth": 1, "when": "before"})
w.publish("--apply")
w.heal()
r = w.publish("--apply")
check("a resume never adopts an issue that was there before the publish",
      r.code == 0 and sorted(w.state["issues"]) == ["5", "6"], r.log + str(w.state))

w = World(THREE)
w.publish("--apply")
for name, manifest in (("renamed key", dict(THREE, issues=[dict(THREE["issues"][0], key="z")])),
                       ("changed title", dict(THREE, issues=[
                           dict(THREE["issues"][0], title="Other"), *THREE["issues"][1:]]))):
    w.write(manifest if name == "changed title" else
            {"issues": [{"key": "z", "title": "A"}]})
    r = w.publish("--apply")
    check(f"progress from another manifest ({name}) is refused, not reused",
          r.code == 1 and not r.writes and "progress" in r.err, r.log)

# The final check

for name, world, message in (
    ("parent", World(SMALL, {"40": issue("Old spec")}, ignore=["children"]), "parent"),
    ("edge", World(SMALL, {"40": issue("Old spec")}, ignore=["blocked_by"]), "blocked"),
    ("label", World(SMALL, {"40": issue("Old spec")}, auto_labels=["triage"]), "triage"),
):
    r = world.publish("--apply")
    check(f"a {name} that differs from the manifest is reported and exits non-zero",
          r.code == 1 and any(message in m for m in r.data.get("mismatches", [])), r.log)


print()
if failures:
    print(f"{len(failures)} failed")
    sys.exit(1)
print("all passed")
