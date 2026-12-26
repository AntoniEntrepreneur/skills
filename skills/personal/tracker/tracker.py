#!/usr/bin/env python3
"""GitHub issue operations for agents, aimed only at the user's own repo.

    tracker.py read <issue> [--tree]
    tracker.py start <ticket or map>
    tracker.py publish <manifest.json> [--apply]

The repo is the one `origin` names. Exit codes: 0 done, 1 refused or failed,
2 bad usage, 3 the ticket is already assigned, 4 the map has no ticket to claim.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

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
        shown = " ".join(command)
        if len(shown) > 200:  # an issue body in the arguments would bury the error
            shown = shown[:200] + "..."
        raise Refused(f"`{shown}` failed: {error}{hint}")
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


# publish

# {{key}} stands for that issue's reference; \{{key}} and ${{...}} are left as text.
MARKED = re.compile(r"(?<!\$)(\\?)\{\{([A-Za-z][\w-]*)\}\}")
KEY = re.compile(r"[A-Za-z][\w-]*")


def render(text, numbers):
    def replace(match):
        escape, key = match.groups()
        if not escape and key in numbers:
            return f"#{numbers[key]}"
        return "{{%s}}" % key
    return MARKED.sub(replace, text)


def references(entry):
    return [key for text in (entry["title"], entry["body"])
            for escape, key in MARKED.findall(text) if not escape]


def entry_of(raw, where, allowed):
    """One manifest issue with its defaults filled in."""
    if not isinstance(raw, dict):
        raise Refused(f"{where} must be an object.")
    unknown = sorted(set(raw) - set(allowed))
    if unknown:
        raise Refused(f"{where} has unknown fields: {', '.join(unknown)}.")
    entry = {"key": raw.get("key"), "title": raw.get("title"), "body": raw.get("body", ""),
             "labels": raw.get("labels", []), "blocked_by": raw.get("blocked_by", [])}
    if not isinstance(entry["key"], str) or not KEY.fullmatch(entry["key"]):
        raise Refused(f"{where} needs a `key`: a letter, then letters, digits, `_` or `-`.")
    if not isinstance(entry["title"], str) or not entry["title"].strip():
        raise Refused(f"{where} needs a `title`.")
    if not isinstance(entry["body"], str):
        raise Refused(f"{where}: `body` must be a string.")
    for field in ("labels", "blocked_by"):
        if not isinstance(entry[field], list) or not all(isinstance(x, str) for x in entry[field]):
            raise Refused(f"{where}: `{field}` must be a list of strings.")
    return entry


def in_dependency_order(issues):
    ordered, placed, waiting = [], set(), list(issues)
    while waiting:
        ready = next((i for i in waiting if set(i["blocked_by"]) <= placed), None)
        if not ready:
            raise Refused("Dependency cycle: no order creates the blockers of "
                          f"{', '.join(i['key'] for i in waiting)} first.")
        waiting.remove(ready)
        ordered.append(ready)
        placed.add(ready["key"])
    return ordered


def load_manifest(path):
    """(parent, issues in creation order). The parent is new (dict), existing (str) or None."""
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise Refused(f"Cannot read the manifest {path}: {error}")
    if not isinstance(raw, dict) or set(raw) - {"parent", "labels", "issues"} \
            or not isinstance(raw.get("issues"), list) or not raw["issues"]:
        raise Refused("The manifest is an object with `issues` (a non-empty list) and, "
                      "optionally, `parent` and `labels`. Nothing else.")
    shared = raw.get("labels", [])
    if not isinstance(shared, list) or not all(isinstance(x, str) for x in shared):
        raise Refused("`labels` must be a list of strings.")
    issues = [entry_of(r, f"issues[{n}]", ("key", "title", "body", "labels", "blocked_by"))
              for n, r in enumerate(raw["issues"])]
    for position, issue in enumerate(issues):
        issue["labels"] = shared + issue["labels"]
        issue["position"] = position
    parent = raw.get("parent")
    if isinstance(parent, dict):
        parent = entry_of({"key": "parent", **parent}, "parent", ("key", "title", "body", "labels"))
    elif parent is not None:
        parent = str(parent)
    everything = ([parent] if isinstance(parent, dict) else []) + issues
    keys = [e["key"] for e in everything]
    twice = sorted({k for k in keys if keys.count(k) > 1})
    if twice:
        raise Refused(f"duplicate keys: {', '.join(twice)}.")
    for entry in everything:
        unknown = sorted(set(references(entry) + entry["blocked_by"]) - set(keys))
        if unknown:
            raise Refused(f"`{entry['key']}` refers to unknown keys: {', '.join(unknown)}. "
                          "Write \\{{key}} to publish the braces as text.")
    return parent, in_dependency_order(issues)


def load_progress(path, repo, entries):
    """What an earlier --apply of this manifest created."""
    if not path.exists():
        return None
    progress = json.loads(path.read_text())
    titles = {e["key"]: e["title"] for e in entries}
    stale = sorted(k for k, made in progress["created"].items() if titles.get(k) != made["title"])
    if stale or progress["repo"] != repo:
        raise Refused(f"The progress file {path} is from another publish (repo {progress['repo']}; "
                      f"keys that no longer match: {', '.join(stale) or 'none'}). Restore the "
                      "manifest to resume, or delete the progress file to publish everything anew.")
    return progress


def save_progress(path, progress):
    scratch = path.with_name(path.name + ".tmp")
    scratch.write_text(json.dumps(progress, indent=2))
    scratch.replace(path)


def rest(repo, path, *args):
    return json.loads(run(["gh", "api", *args, f"repos/{repo}/{path}"]))


def newest_issues(repo, count):
    return rest(repo, f"issues?state=all&sort=created&direction=desc&per_page={count}")


def lost_create(repo, progress, title, body):
    """The issue an interrupted run created without hearing back, if there is one."""
    taken = {made["number"] for made in progress["created"].values()}
    for raw in newest_issues(repo, 100):
        if raw["number"] > progress["after"] and raw["number"] not in taken \
                and raw["title"].strip() == title.strip() \
                and (raw["body"] or "").replace("\r\n", "\n").rstrip() == body.rstrip():
            return raw


def create(repo, path, progress, entry):
    numbers = {k: made["number"] for k, made in progress["created"].items()}
    title, body = render(entry["title"], numbers), render(entry["body"], numbers)
    key = entry["key"]
    made = lost_create(repo, progress, title, body) if progress["pending"] == key else None
    if not made:
        progress["pending"] = key
        save_progress(path, progress)
        fields = ["-f", f"title={title}", "-f", f"body={body}"]
        for label in entry["labels"]:
            fields += ["-f", f"labels[]={label}"]
        made = rest(repo, "issues", "--method", "POST", *fields)
    progress["created"][key] = {
        "number": made["number"], "id": made["id"], "title": entry["title"],
        "url": made["html_url"],
        # A reference to a later issue has no number yet: the text is rewritten at the end.
        "rewrite": any(k not in numbers for k in references(entry)),
    }
    progress["pending"] = None
    save_progress(path, progress)


def write_all(repo, path, progress, parent, issues, missing):
    for label in missing:
        run(["gh", "label", "create", label, "-R", repo])
    created = progress["created"]
    everything = ([parent] if isinstance(parent, dict) else []) + issues
    for entry in everything:
        if entry["key"] not in created:
            create(repo, path, progress, entry)
    numbers = {k: made["number"] for k, made in created.items()}
    for entry in everything:
        made = created[entry["key"]]
        if made["rewrite"]:
            rest(repo, f"issues/{made['number']}", "--method", "PATCH",
                 "-f", f"title={render(entry['title'], numbers)}",
                 "-f", f"body={render(entry['body'], numbers)}")
            made["rewrite"] = False
            save_progress(path, progress)
    # Blockers first: a ticket linked to its parent before them would look ready to start.
    for issue in issues:
        number = numbers[issue["key"]]
        have = blockers_of(repo, number)
        for key in issue["blocked_by"]:
            if numbers[key] not in have:
                rest(repo, f"issues/{number}/dependencies/blocked_by", "--method", "POST",
                     "-F", f"issue_id={created[key]['id']}")


def link(repo, progress, number, issues):
    """Sub-issues in manifest order, which is the order `start` takes them in."""
    have = children_of(repo, number)
    for issue in sorted(issues, key=lambda i: i["position"]):
        made = progress["created"][issue["key"]]
        if made["number"] not in have:
            rest(repo, f"issues/{number}/sub_issues", "--method", "POST",
                 "-F", f"sub_issue_id={made['id']}")


def blockers_of(repo, number):
    return {b["number"] for b in api_list(repo, f"{number}/dependencies/blocked_by")}


def children_of(repo, number):
    return {c["number"] for c in api_list(repo, f"{number}/sub_issues")}


def existing_labels(repo):
    raw = run(["gh", "label", "list", "-R", repo, "--limit", "1000", "--json", "name"])
    return {label["name"].lower(): label["name"] for label in json.loads(raw)}


def verify(repo, progress, parent, number, issues):
    """Where GitHub differs from the manifest in parent, labels or blocking edges."""
    numbers = {k: made["number"] for k, made in progress["created"].items()}
    found, children = [], children_of(repo, number) if number else set()
    for entry in ([parent] if isinstance(parent, dict) else []) + issues:
        key, own = entry["key"], numbers[entry["key"]]
        name = f"`{key}` (#{own})"
        labels = {label["name"].lower() for label in rest(repo, f"issues/{own}")["labels"]}
        wanted = {label.lower() for label in entry["labels"]}
        if labels != wanted:
            found.append(f"{name} has labels {sorted(labels)}, the manifest says {sorted(wanted)}")
        if entry is parent:
            continue
        if number and own not in children:
            found.append(f"{name} is not a sub-issue of its parent #{number}")
        have, want = blockers_of(repo, own), {numbers[k] for k in entry["blocked_by"]}
        if have != want:
            found.append(f"{name} is blocked by {sorted(have)}, the manifest says {sorted(want)}")
    return found


def publish(args):
    parent, issues = load_manifest(Path(args.manifest))
    repo = target(write=True)
    new_parent = parent if isinstance(parent, dict) else None
    everything = ([new_parent] if new_parent else []) + issues

    plan_parent, number = None, None
    if new_parent:
        plan_parent = {k: new_parent[k] for k in ("key", "title", "labels")}
    elif parent:
        number = number_of(parent, repo)
        old = view(repo, number)
        if "/pull/" in old["url"]:
            raise Refused(f"The parent #{number} is a pull request. Nothing was written.")
        plan_parent = {"number": number, "title": old["title"]}

    path = Path(args.manifest + ".progress.json")
    progress = load_progress(path, repo, everything)
    have = existing_labels(repo)
    missing, reused = {}, set()
    for entry in everything:
        for label in entry["labels"]:
            if label.lower() in have:
                reused.add(have[label.lower()])
            else:
                missing.setdefault(label.lower(), label)
        spelled = {have.get(l.lower(), missing.get(l.lower())) for l in entry["labels"]}
        entry["labels"] = sorted(spelled, key=str.lower)
    missing = list(missing.values())

    if not args.apply:
        made = progress["created"] if progress else {}
        under = new_parent["key"] if new_parent else f"#{number}" if number else None
        if new_parent:
            plan_parent["labels"] = new_parent["labels"]
        rows = [{"key": i["key"], "title": i["title"], "labels": i["labels"], "parent": under,
                 "blocked_by": i["blocked_by"]} for i in issues]
        for row in rows + ([plan_parent] if new_parent else []):
            if row["key"] in made:
                row["number"] = made[row["key"]]["number"]
        emit({"repo": repo, "applied": False, "missing_labels": missing,
              "reused_labels": sorted(reused, key=str.lower),
              "parent": plan_parent, "issues": rows})
        return

    try:
        if not progress:
            newest = newest_issues(repo, 1)
            progress = {"repo": repo, "after": newest[0]["number"] if newest else 0,
                        "pending": None, "created": {}}
            save_progress(path, progress)
        write_all(repo, path, progress, parent, issues, missing)
        if new_parent:
            number = progress["created"][new_parent["key"]]["number"]
        if number:
            link(repo, progress, number, issues)
        mismatches = verify(repo, progress, parent, number, issues)
    except Refused as error:
        raise Refused(f"{error}\nThe publish stopped partway. Progress is in {path}: rerun the "
                      "same command to resume.")

    def done(key):
        made = progress["created"][key]
        return {"key": key, "number": made["number"], "url": made["url"]}

    emit({"repo": repo, "applied": True,
          "parent": done(new_parent["key"]) if new_parent else plan_parent,
          "issues": [done(i["key"]) for i in issues], "mismatches": mismatches})
    if mismatches:
        print("tracker: published, but GitHub differs from the manifest:\n  "
              + "\n  ".join(mismatches), file=sys.stderr)
        return 1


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
    command = commands.add_parser("publish", help="create a set of issues from a manifest")
    command.add_argument("manifest")
    command.add_argument("--apply", action="store_true", help="write; without it, print the plan")
    command.set_defaults(run=publish)
    args = parser.parse_args()
    try:
        return args.run(args) or 0
    except Refused as refusal:
        print(f"tracker: {refusal}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
