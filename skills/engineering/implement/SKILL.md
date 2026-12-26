---
name: implement
description: "Implement a piece of work based on a spec or set of tickets."
disable-model-invocation: true
---

Implement the work described by the user in the spec or tickets.

If the user passes a ticket reference, open and claim it before anything else is written. If the reference is ambiguous, ask first.

- **On GitHub**, call the Skill tool with "tracker" and `start` the ticket, then `read` its spec, if any.
- **With no `tracker` skill, or another tracker**, fetch the ticket (and its spec, if any) and claim it as the repo's tracker doc says.

If it is already assigned, ask the user whether this is a resume or a duplicate, and carry on only on a resume. State the ticket's title before starting.

Unless you are already in a worktree, call `EnterWorktree`, on a new branch named for the ticket or the work. The main checkout stays on `main`.

Call the Skill tool with "tdd" where possible, at pre-agreed seams.

Run typechecking regularly, single test files regularly, and the full test suite once at the end.

Once done, commit your work to the worktree's branch.

Then call the Skill tool with "code-review" to review all commits made in this session. Commit any fixes on top.

Finally, offer to push the branch and open a PR, and do neither without a yes. On a yes, push the branch to `origin`, then call the Skill tool with "pr" and open the PR in the repo `origin` names, never a fork's parent.
