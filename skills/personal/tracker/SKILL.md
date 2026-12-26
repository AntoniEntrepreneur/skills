---
name: tracker
description: GitHub issue operations on the user's own repo. Use when reading an issue with its comments or its tree of sub-issues, when claiming a ticket or a wayfinder map's next ticket before working on it, or when resolving a decision ticket or editing a map (correcting a line, clearing fog, ruling work out of scope).
---

[tracker.py](./tracker.py) does the issue operations. Run it from the project's root as `python3 <this skill's folder>/tracker.py <command>`. An issue is its number or its URL. It prints JSON.

The repo it works on is the one `origin` names, so in a fork every call goes to the fork and never to the parent. A refusal says what to fix and that nothing was written: pass it to the user.

## Read

`read <issue>` returns title, state, labels, assignees, body and comments in one call. `read <issue> --tree` adds every child, and theirs, each with its state, assignees and open blockers. Children are GitHub sub-issues: one listed only in a parent's body is not in the tree.

## Start

`start <issue>` claims, so run it before any other write in the session. It prints what it claimed.

- Given a ticket, it claims that ticket.
- Given a map (label `wayfinder:map`), it claims the first open, unassigned, unblocked sub-issue and prints it, with the map under `map`. The map itself stays unclaimed, so parallel sessions can open it.

| Exit | Meaning | Do |
| --- | --- | --- |
| 0 | Claimed | Work on it |
| 1 | Refused or failed | Pass the message to the user |
| 3 | Already assigned, nothing written | Ask the user whether this is a resume or a duplicate. Parallel sessions share one account, so your own name as assignee settles nothing. On a resume, `read` it and carry on |
| 4 | The map has no ticket to claim, nothing written | Tell the user; `read <map> --tree` shows what holds the children |

## Resolve

`resolve <ticket> --answer-file <file> --gist "<one line>"` posts the answer as a comment, closes the ticket, adds `- [title](url): gist` under the map's Decisions so far and prints the new frontier. `--answer-file -` reads stdin. The map is the ticket's parent; `--map <n>` names it when the ticket is not a sub-issue.

The same call changes the map, and `resolve <map>` with only these does so without a ticket. Never save the whole map body yourself: parallel sessions overwrite each other that way.

- `--correct "<old>" "<new>"` replaces text that appears exactly once on the map.
- `--clear-fog "<text>"` removes the whole Not yet specified item or paragraph holding the text, and prints it under `cleared_fog`.
- `--rule-out "<line>"` adds a line under Out of scope. To move fog there, pair it with `--clear-fog`.
- `--out-of-scope` puts the ticket's line under Out of scope (`--gist` says why) and takes it off Decisions so far. The answer is optional here.

`--correct`, `--clear-fog` and `--rule-out` repeat.

Exit 0 means the map was read back and holds every change. Exit 1 says what failed or is still missing: rerun the same command, which posts no second answer and adds no second line. A refusal that says nothing was written needs the command fixed first.

## Sandbox

Run it inside the sandbox: reads and writes to GitHub work there. If a command fails on TLS or the network, rerun that one command outside the sandbox.

Every other issue operation (create, label, other comments and closes) follows the project's tracker doc.

After changing `tracker.py`, run `python3 test/run.py` from this folder. It runs `test/resolve.py` too.
