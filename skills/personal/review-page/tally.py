#!/usr/bin/env python3
"""Count a review page's saved verdicts against its rows. See SKILL.md.

Usage: tally.py (--rows <page.html.rows.json> | --page <page.html>)
                --flags <file>... --approvals <file>...

Each verdict file holds documents of one collection, as {"id": ..., "data": {...}}:
a JSON list, an object with a "docs" list, or one document per line. An empty file
or [] means the collection has no documents.
"""

import argparse
import json
import re
import sys
from pathlib import Path

STATES = ("approved", "picked", "flagged", "untouched", "conflicting")


def fail(message):
    sys.exit(f"tally.py: {message}")


def read(path):
    try:
        return Path(path).read_text(encoding="utf8")
    except OSError as error:
        fail(f"can't read {path}: {error.strerror}")


def load_rows(args):
    """The builder's row index, from its own file or from the page that embeds it."""
    if args.rows:
        text = read(args.rows)
    else:
        found = re.search(
            r'<script type="application/json" id="rows-data">(.*?)</script>',
            read(args.page),
            re.S,
        )
        if not found:
            fail(f"{args.page} holds no review rows")
        text = found[1]
    try:
        return json.loads(text)
    except ValueError:
        fail(f"{args.rows or args.page}: the rows are not valid JSON")


def load_docs(path):
    text = read(path).strip()
    if not text:
        return []
    try:
        docs = json.loads(text)
    except ValueError:
        try:
            docs = [json.loads(line) for line in text.splitlines() if line.strip()]
        except ValueError:
            fail(f"{path}: not JSON or one JSON document per line")
    if isinstance(docs, dict):
        docs = docs["docs"] if "docs" in docs else [docs]
    if not isinstance(docs, list) or not all(
        isinstance(d, dict) and "id" in d and isinstance(d.get("data"), dict)
        for d in docs
    ):
        fail(f"{path}: every document needs an id and data")
    return docs


def quoted(text):
    return json.dumps(text, ensure_ascii=False)


def load_verdicts(flag_files, approval_files, rows):
    """Each row id's distinct verdicts, as (kind, value) -> when it was saved."""
    verdicts = {}

    def add(rid, kind, value, at):
        seen = verdicts.setdefault(rid, {})
        seen[kind, value] = seen.get((kind, value)) or at

    for path in flag_files:
        for doc in load_docs(path):
            add(doc["id"], "flagged", doc["data"].get("note") or "", doc["data"].get("at"))
    for path in approval_files:
        for doc in load_docs(path):
            version = doc["data"].get("version")
            if not version:
                fail(f"{path}: approval {doc['id']} names no version")
            choose = rows.get(doc["id"], {}).get("mode") == "choose"
            add(doc["id"], "picked" if choose else "approved", version, doc["data"].get("at"))
    return verdicts


def describe_verdict(key, at):
    kind, value = key
    if kind == "flagged":
        text = f"flagged {quoted(value)}" if value else "flagged (no note)"
    else:
        text = f"{kind} {quoted(value)}"
    return f"{text} at {at}" if at else text


def describe_row(rid, row, number):
    parts = [f"  {rid} #{row.get('order', number)}"]
    if row["group"]:
        parts.append(f"[{row['group']}]")
    if row["judged"] is not None:
        parts.append(quoted(row["judged"]))
    else:
        parts.append(" / ".join(f"{v['label']}: {quoted(v['text'])}" for v in row["versions"]))
    for item in row.get("context") or []:
        parts.append(f"({item['label']}: {quoted(item['text'])})")
    return " ".join(parts)


def counts(states):
    return ", ".join(f"{states.count(state)} {state}" for state in STATES)


def report(rows, verdicts):
    listed = {state: [] for state in STATES}
    groups, tags = {}, {}
    for number, (rid, row) in enumerate(rows.items(), 1):
        found = verdicts.get(rid, {})
        if not found:
            state, detail = "untouched", ""
        elif len(found) > 1:
            state = "conflicting"
            detail = " and ".join(describe_verdict(k, at) for k, at in found.items())
        else:
            (key, at), = found.items()
            state, detail = key[0], describe_verdict(key, at)
        line = describe_row(rid, row, number)
        listed[state].append(f"{line}: {detail}" if detail else line)
        groups.setdefault(row["group"] or "(no group)", []).append(state)
        for tag in row.get("tags") or []:
            tags.setdefault(tag, []).append(state)

    blocks = [f"{len(rows)} rows: {counts([s for s in STATES for _ in listed[s]])}"]
    for state in STATES:
        if listed[state]:
            blocks.append("\n".join([f"{state.capitalize()}:", *listed[state]]))
    unknown = [
        f"  {rid}: {' and '.join(describe_verdict(k, at) for k, at in found.items())}"
        for rid, found in verdicts.items()
        if rid not in rows
    ]
    if unknown:
        blocks.append("\n".join(["Verdicts for rows that don't exist:", *unknown]))
    for title, table in (("By group:", groups), ("By tag:", tags)):
        if table:
            blocks.append("\n".join([title, *(f"  {k}: {counts(v)}" for k, v in table.items())]))
    return "\n\n".join(blocks)


def main():
    parser = argparse.ArgumentParser(prog="tally.py", description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--rows", help="the <page.html>.rows.json the build wrote")
    source.add_argument("--page", help="the built or published page")
    parser.add_argument("--flags", nargs="+", required=True, help="the flags collection")
    parser.add_argument("--approvals", nargs="+", required=True, help="the approvals collection")
    args = parser.parse_args()
    rows = load_rows(args)
    print(report(rows, load_verdicts(args.flags, args.approvals, rows)))


if __name__ == "__main__":
    main()
