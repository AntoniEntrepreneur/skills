---
name: tracker
description: GitHub issue operations on the user's own repo. Use when reading an issue with its comments or its tree of sub-issues, or when claiming a ticket or a wayfinder map's next ticket before working on it.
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

## Sandbox

Run it inside the sandbox: reads and writes to GitHub work there. If a command fails on TLS or the network, rerun that one command outside the sandbox.

Every other issue operation (create, comment, label, close) follows the project's tracker doc.

After changing `tracker.py`, run `python3 test/run.py` from this folder.
