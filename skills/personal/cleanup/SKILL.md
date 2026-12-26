---
name: cleanup
description: Delete branches, worktrees and stashes whose work is on main, and Sandcastle labels whose work is closed; report work that never landed.
disable-model-invocation: true
---

PRs here merge as **squash** commits, so `git branch --merged` and `git cherry` miss almost every landed branch. Judge each branch by the evidence below, always against `origin/main`.

## 1. Sync

Start from the main checkout, the first entry of `git worktree list`: a linked worktree you are working in reads as in use and cannot be removed. If the session can't move there, ask the user to rerun from there.

```bash
git fetch --prune
git merge-base --is-ancestor main origin/main && git branch -f main origin/main
```

With `main` checked out there, `git branch -f` refuses: run `git merge --ff-only origin/main` instead.

A `main` that has diverged from `origin/main` stays as it is; note it for the report. `main`, `production` and the checked-out branch, local or on `origin`, are never candidates. `production` is the branch Railway deploys, and its diff is always on `origin/main`, so every check below would call it landed.

## 2. Give every branch a verdict

Cover every local branch, plus every `origin` branch with no local copy. Done when each has exactly one verdict.

A branch's **linked issue** comes from its name (`sandcastle/issue-526`, `prototype/444-intro-page`, `research-581`), falling back to `#NNN` in its commit messages.

Take the first row that fits:

| Branch | Verdict | Evidence |
|---|---|---|
| Checked out in a locked or dirty worktree | **in use** | `git worktree list`, `git -C <path> status --porcelain` |
| `sandcastle/*` with a session in `.sandcastle/cache/run-state.json`, or an open batch PR | **in use** | Sandcastle resumes it on its next run |
| `prototype/*` | **prototype** | step 5 |
| `sandcastle/*` listed by `SANDCASTLE_DRY_RUN=1 npm run sandcastle -- prune` | **landed** | its commits are on `origin/main` or in a merged batch PR |
| Its PR is merged, with no commits after the merge | **landed** | `gh pr list --head <branch> --state merged` |
| `sandcastle/issue-*` whose issue was closed by a merged PR | **landed** | `gh issue view <n> --json closedByPullRequestsReferences` |
| No PR, and its diff is already on `origin/main` | **landed** | diff check below |
| Anything else | **unlanded** | |

**Diff check:** the branch's diff is on `origin/main` when it reverse-applies cleanly to `origin/main`'s tree. Work in a scratch directory:

```bash
git diff $(git merge-base origin/main <branch>) <branch> > <scratch>/p.diff
git archive origin/main | tar -x -C <scratch>/tree
git -C <scratch>/tree apply -R --check <scratch>/p.diff
```

Once `main` moves past a branch, this check reports **unlanded** for work that did land. That is why Sandcastle issue branches are judged by their issue instead.

## 3. Give every Sandcastle label a verdict

Cover every `sandcastle:<id>` group label (`gh label list --limit 200 --search "sandcastle:"`). The bare `sandcastle` label admits solo issues and is never a candidate. Done when each group label has exactly one verdict.

Take the first row that fits:

| Label | Verdict | Evidence |
|---|---|---|
| An open issue carries it | **in use** | `gh issue list --label <label> --state open` |
| Group `<id>` has a session in `.sandcastle/cache/run-state.json`, or a `sandcastle/batch-<id>-*` branch exists | **in use** | Sandcastle resumes the group on its next run |
| Numeric `<id>` whose spec issue `#<id>` is open | **in use** | the spec may still gain tickets |
| Anything else | **stale** | its issues and spec are closed |

## 4. Show the plan, wait for "go"

One table for branches and one for labels: name, verdict, evidence, action.

- **landed**: delete the local branch, its `origin` branch, and its worktree.
- **in use**: skip.
- **unlanded**, linked issue open or none: keep.
- **unlanded**, linked issue closed: ask in step 6.
- **prototype**: keep, or ask in step 6 (step 5 decides).
- each `git stash list` entry: ask in step 6.
- **stale** label: delete it.
- the worktree of a branch asked about in step 6: remove it and keep the branch, whatever the answer, when the worktree is clean, unlocked, outside `.sandcastle/worktrees/`, and every ignored file in it is rebuildable. The branch's commits hold the work. Otherwise keep the worktree, and list any other ignored files it holds.

**Rebuildable** ignored files, from `git -C <path> status --porcelain --ignored`: `node_modules`, `.env*`, `.venv`, `__pycache__`, `.next`, `.pytest_cache`, `.ruff_cache`, `*.tsbuildinfo`, `frontend/next-env.d.ts`, `frontend/openapi-schema.json`. `make worktree-setup` and the dev servers recreate them.

Sandcastle worktrees leave only with their branch: a running Sandcastle agent works inside its folder and can look clean between commits.

The user's "go" is the only trigger for any deletion.

## 5. Prototypes

Prototype branches are kept as references and are never merged. A prototype is a candidate only when its linked issue is closed and nothing still links to the branch:

- no open issue mentions it: `gh search issues --state open '"<branch>"'`, then confirm each hit's body or comments contain the exact branch name (search splits it into words)
- no file on `origin/main` mentions it: `git grep <branch> origin/main`
- no comment on its linked issue says it is kept

Every other prototype is kept without asking.

## 6. Ask about each remaining item

The items are the **unlanded** branches whose linked issue is closed, the prototype candidates, and the stashes. Gather for each:

- **On main:** split its diff by file and run the diff check on each file (`git -C <scratch>/tree apply -R --check --include=<file> <scratch>/p.diff`; a stash's diff is `git stash show -p stash@{<n>}`). List the files found on `origin/main` and the files not found, with `+/−` counts for those. A prototype shows "Prototype: never merged, by design" instead.
- **Linked issue:** its state, the PR that closed it (`gh issue view <n> --json closedByPullRequestsReferences`), whether that PR merged, and which of the branch's files it also touched (`gh pr view <pr> --json files`).
- its commit subjects, oldest first, its age, and whatever still links to it.

With 10 or more items, call the Skill tool with `review-page` and follow it: one `choose` row per item, grouped as Unlanded, Prototypes and Stashes, with the evidence above as context and **Delete** and **Keep** as the versions, each written as the action below. A flag means something else: act on its note. With fewer items, ask in chat one item at a time, showing the same evidence.

Done when every item has an answer, or sits untouched on the page.

- **delete**: delete the local and `origin` branch and its worktree.
- **keep**: comment on the linked issue so later runs skip it: ``Keeping `<branch>` as a reference.``
- **drop** a stash: `git stash drop`, working from the highest index down so the indexes you showed stay valid.
- **untouched** row: no action. It goes under Undecided in the report, and the next run asks again.

## 7. Delete, hand over, and report

Run everything except the branch deletes, local and on `origin`, yourself:

```bash
git worktree remove <path>
git stash drop stash@{<n>}          # highest index first
git worktree prune
gh issue list --label <label> --state all --limit 1000 --json number -q '.[].number'
gh label delete <label> --yes
```

Deleting a label also strips it from the closed issues that carried it, so list those issues before each `gh label delete`.


Use plain `git worktree remove`. If it refuses, the worktree is dirty: reclassify the branch as **in use** and leave it.

Branch deletes are the user's to run: the git guard refuses forced branch deletions, which squash-merged branches need, and remote deletions. End the report with one line the user pastes into the prompt, naming every branch approved for deletion:

```
! git branch -D <branch> <branch> … ; git push origin --delete <branch> <branch> …
```

`git branch -D` names the local branches and `git push` those that exist on `origin`. Drop a half that has none.

When the user approved every branch the prune dry-run listed, those branches go in the paste line's `git branch -D` half as one `npm run sandcastle -- prune`, which deletes exactly that list.

Report:

- **Deleted:** each branch with its tip SHA (`git branch <name> <sha>` restores it), marking the branches the paste line still has to delete; each label with its color, description, and the issues that carried it.
- **Worktrees removed:** each path with its branch, which still exists.
- **Kept:** each branch with its reason, and each worktree kept for ignored files that are not rebuildable, with those files.
- **Undecided:** each item left untouched on the review page.
- **In use:** each branch and label with what is using it.
- **Unlanded:** each branch with its linked issue.
- **`main`:** fast-forwarded, already current, or diverged.
