---
name: setup-sandcastle
description: Install the Sandcastle loop from AntoniEntrepreneur/sandcastle-loop into this project, or update it to a newer version.
disable-model-invocation: true
---

The pack, [AntoniEntrepreneur/sandcastle-loop](https://github.com/AntoniEntrepreneur/sandcastle-loop), has two kinds of file:

- **Pack-owned files.** `manifest.json` lists them, and the git guard at `.agents/hooks/git_guard.py` is one too. This skill copies them in, and an update overwrites them.
- **Project-owned files.** `manifest.json`'s `projectFiles`, drafted from `examples/iletobedzie/`. A pack update never overwrites them, so a new version's requirements reach them only through step 6.

`.sandcastle/pack.json` in the project records which version is installed and the hash of every pack-owned file. Its presence is what makes a run an **update** rather than an **install**.

[setup.py](./setup.py) does the mechanical steps. Run it from the project's root as `python3 <this skill's folder>/setup.py <command>`; its `--help` lists the commands. Every command that changes the project prints its plan and writes nothing until you rerun it with `--apply`: read the plan, show the user what it will change, then apply.

Work on a branch, and finish with a PR.

## 1. Fetch the version

Pick a staging folder outside the project, such as `$TMPDIR/sandcastle`, and run `fetch <dir>`, adding `--version <tag>` if the user named one. It clones the newest tag otherwise, and says whether this is an install or an update.

`fetch` exits 2 in the loop's **source** repo (Iletobędzie: a `.sandcastle/lib/exportPlan.mts` with no `pack.json`), which exports to the pack and never installs from it. Stop there. It also stops when the pack has no tags yet; tell the user no export has been merged.

If it notes that the manifest has no `agents` key, the agent table in step 6 comes from `setup.py` itself. Say so to the user.

**Done when** `fetch` succeeded and you know whether this is an install or an update.

## 2. Guard the project's edits

Run `guard <dir>`. Exit 3 means someone edited a pack-owned file in this project, and copying would erase that edit; it prints each diff. Show the user each one and ask how to proceed:

- move the edit into the source repo, so it comes back through an export;
- move it into a project-owned file;
- drop it.

**Done when** `guard` exits 0, or every file it lists has the user's decision.

## 3. Copy the pack-owned files

Run `copy <dir>`, then `copy <dir> --apply`. It copies every pack-owned file and, on an update, deletes the ones the new version dropped (an engine patch for an older engine, say). It refuses while a file from step 2 is still edited: once the user has decided, pass `--overwrite <path>` for each file whose edit has moved or been dropped.

**Done when** `copy --apply` succeeded.

## 4. Draft the project-owned files (install, or a file that's missing)

`probe` lists which of them exist. Each has a worked example in `<dir>/pack/examples/iletobedzie/`. Draft this project's version by reading the project itself, never by copying Iletobędzie's values:

| File | Read the project for |
|---|---|
| `sandcastle.config.mts` | The setup command (dependency installs that leave the worktree clean), the full check (Makefile, `package.json` scripts, CI workflow), the formatter, lockfiles, the files the image bakes in, the download caches, a glossary with `_Avoid_:` lines |
| `Dockerfile` | The toolchains the check needs. Keep the example's agent user, Claude Code, `gh` and Chromium; swap in this project's languages and dependency layers |
| `project-notes.md` | How to run one test file, which CLIs the agent may `--help`, how to start the app for a screenshot, and the glossary section if there is a glossary |
| `CODING_STANDARDS.md` | Pointers into the project's own standards docs, each with the trigger for reading it |
| `sandcastle.config.test.mts` | Tests that pin this project's own config values |

Show the user each draft before writing it.

**Done when** every one of them exists and the user has seen each draft.

## 5. Wire up `package.json`

Run `wire <dir>`, then with `--apply`. It pins `@ai-hero/sandcastle` to exactly the pack's engine version (the patch fits one version only), adds `tsx` and `patch-package`, adds the `sandcastle` and `postinstall` scripts, adds `node_modules/`, `.claude/worktrees/` and `.DS_Store` to `.gitignore`, and runs `npm install`.

The `sandcastle` script is `node --import tsx .sandcastle/main.mts`, which needs no local socket, so it runs in a sandboxed shell. `wire` migrates the older `npx tsx` form. When the project already has a different script under one of those names, `wire` leaves it alone and says so: edit it by hand so it also runs the pack's command.

**Done when** `npm install` reports `patch-package` applying the Sandcastle patch.

## 6. Give every agent what it needs (install and update)

The loop can run each role on any agent the pack supports, chosen per run, so set up all of them, whichever the project uses today. An update brings pack code that expects things in project-owned files, and this step is how they get there.

Run `agents <dir>`. It checks each agent the pack's table names (Claude, `agy` and Codex today):

- **Dockerfile.** The patterns every agent shares (the `agent` user with its UID and GID build args, `/home/agent/.local/bin` on `PATH`, `git`, `gh`, `python3`, the `sleep infinity` entrypoint) and each agent's installer. It also gives the Codex version to pin: the host's `codex --version`, because the host computes the hash that trusts the sandbox's hooks, else the example's pin. It only reports; fix every `missing` or `differs` line in the Dockerfile yourself.
- **Config fields** in `sandcastle.config.mts`. It reports each required field missing and each optional one unset. Add the required ones; set an optional one when the project has its subject (`codexRulesDir` when the project has Codex `.rules` files).
- **Git guard hooks.** It merges the pack's guard into each agent's hooks file that doesn't call it yet. A project's own guard stays and runs alongside, as long as it lives somewhere other than `.agents/hooks/git_guard.py`, which belongs to the pack. If step 2 flags that path, an earlier version of this skill copied the guard in without recording it: overwrite it, unless the project changed it on purpose, in which case move the project's version to another path first.
- **Skills** the pack's prompts call by name. It adds each one missing from an agent's skills folder with `npx skills add`.
- **Makefile.** When the pack has `.sandcastle/sandcastle.mk`, it appends `include .sandcastle/sandcastle.mk`, so the project's default target stays first.

Compare `sandcastle.config.mts` with `lib/projectConfig.mts` too, for anything the table doesn't know about yet.

Show the user the plan and your Dockerfile and config drafts, then run `agents <dir> --apply` and write the drafts.

Exit 4 means a write was blocked, usually a sandbox protecting the agent's own settings file. Everything else is written, and the output names what was blocked and ends with a command that finishes the job. Give the user that command exactly as printed, to run in their own terminal, and wait until they have. Then commit everything, hooks, guard and skills included, because the sandbox works on a checkout of the branch.

**Done when** a rerun of `agents <dir>` reports nothing left to fix, or the user declined a line; report each declined one with the agent that will fail without it.

## 7. Record the version

Run `record <dir>`, then with `--apply`. It writes `.sandcastle/pack.json` and refuses while a pack-owned file still differs from the pack.

## 8. Things only the user can do

Run `chores`, then `chores --apply`, which creates the `sandcastle` label (it admits an issue) when the repo lacks it.

When a token is missing, on an update too, `chores` prints a command that runs [wizard.sh](./wizard.sh). Hand that command to the user exactly as printed, to run in their own terminal, and wait until they have. Never run it yourself, take a token in the chat or read `.sandcastle/.env`: no token passes through an agent.

The wizard saves `CLAUDE_CODE_OAUTH_TOKEN` and `GH_TOKEN` to `.sandcastle/.env`, offers the `agy` and `codex login` sign-ins (each optional) and checks that Docker is running. It skips what is already done, so the same command is the way back after a stop, or to sign in to `agy` or Codex later.

Its checks are partial, so pass that on: the Claude token is saved unchecked, and only the GitHub token's read access is tested.

**Done when** `chores` reports no missing key and the label exists.

## 9. Verify

1. Run `verify <dir>`. It runs `node --test .sandcastle/lib/` and `SANDCASTLE_DRY_RUN=1 npm run sandcastle` once per agent, with `-- --implementer <agent>` for each agent other than Claude. It prints each exit code and the end of each failing run's output. The dry run reports the sandbox image as missing until the first real run builds it.
2. Read each failure. An agent the user hasn't signed in to fails its startup checks (sign-in, and for Codex that every hook in `codexHooksFile` can be trusted); name those as skipped. Anything else is a real break: fix it.
3. Commit on the branch and open a PR named after the version.

**Done when** the checks pass, or each skipped one is named in the PR, and the PR is open.

After changing `setup.py`, `git_guard.py` or `wizard.sh`, run `python3 test/run.py` from this folder. The part of `wizard.sh` above its `STAGES` marker is the `wizard` skill's library: when a test says it differs, copy the library over again and leave the stages.
