---
name: setup-sandcastle
description: Install the Sandcastle loop from AntoniEntrepreneur/sandcastle-loop into this project, or update it to a newer version.
disable-model-invocation: true
---

The pack, [AntoniEntrepreneur/sandcastle-loop](https://github.com/AntoniEntrepreneur/sandcastle-loop), has two kinds of file:

- **Pack-owned files.** `manifest.json` lists them. This skill copies them in, and an update overwrites them.
- **Project-owned files.** `manifest.json`'s `projectFiles`, drafted from `examples/iletobedzie/`. A pack update never overwrites them, so a new version's requirements reach them only through step 6.

`.sandcastle/pack.json` in the project records which version is installed and the hash of every pack-owned file. Its presence is what makes a run an **update** rather than an **install**.

Work on a branch, and finish with a PR.

## 1. Fetch the version

The version is the one the user named, otherwise the newest tag: `gh api repos/AntoniEntrepreneur/sandcastle-loop/tags --jq '.[0].name'`. No tags means no export has been merged yet; say so and stop.

Clone it into a scratch directory: `git clone --quiet --depth 1 --branch <tag> https://github.com/AntoniEntrepreneur/sandcastle-loop <scratch>/pack`.

A project with a `.sandcastle/lib/exportPlan.mts` but no `.sandcastle/pack.json` is the loop's **source** (Iletobędzie). It exports to the pack and never installs from it: stop.

**Done when** `<scratch>/pack/manifest.json` exists and you know whether this is an install or an update.

## 2. Guard the project's edits (update only)

For each path in `pack.json`'s `files`, compare `shasum -a 256 <path>` with the recorded hash. A mismatch means someone edited a pack-owned file in this project, and an update would erase that edit. Show the diff between the project's file and `<scratch>/pack/<path>`, and ask how to proceed:

- move the edit into the source repo, so it comes back through an export;
- move it into a project-owned file;
- drop it.

**Done when** every recorded file either matches its hash or has the user's decision.

## 3. Copy the pack-owned files

Copy every path in the new `manifest.json`'s `files` from `<scratch>/pack/` to the same path in the project. On an update, delete the paths that the old `pack.json` lists and the new manifest doesn't, so a file removed upstream goes away here too. This includes an engine patch for an older engine version.

**Done when** the project's pack-owned files are byte-identical to the pack's.

## 4. Draft the project-owned files (install, or a file that's missing)

Each file in the manifest's `projectFiles` has a worked example in `<scratch>/pack/examples/iletobedzie/`. Draft this project's version by reading the project itself, never by copying Iletobędzie's values:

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

- `dependencies`: `@ai-hero/sandcastle` at exactly the manifest's `engineVersion`, with no caret, because the patch fits one version only.
- `devDependencies`: `tsx`, `patch-package`.
- `scripts`: `"sandcastle": "npx tsx .sandcastle/main.mts"`, `"postinstall": "patch-package"`.

Then run `npm install`; `patch-package` reports applying the Sandcastle patch.

## 6. Give every agent what it needs (install and update)

The loop can run each role on any agent the pack supports, chosen per run, so set up all of them, whichever the project uses today. An update brings pack code that expects things in project-owned files, and this step is how they get there.

Derive the requirements from the version being installed: `.sandcastle/main.mts` (its header and startup checks), `.sandcastle/lib/` (each agent's module, and `projectConfig.mts`), the prompts, and `examples/iletobedzie/`. The table below is the starting point. Where the pack disagrees, or supports an agent the table lacks, the pack wins.

| Need | Claude | `agy` | Codex |
|---|---|---|---|
| `Dockerfile` | Claude Code installer, run as the agent user | Antigravity installer, run as the agent user | `npm install -g --prefix /home/agent/.local @openai/codex@<version>` and `mkdir -p /home/agent/.codex/sessions`, both as the agent user |
| `sandcastle.config.mts` | none | none | `codexHooksFile: ".codex/hooks.json"`, plus `codexRulesDir` if the project has Codex `.rules` files |
| Hooks file with a git guard | `.claude/settings.json` | `.agents/hooks.json` | `.codex/hooks.json` |
| Skills | `.claude/skills/<name>` | `.agents/skills/<name>` | `.agents/skills/<name>` |
| Host sign-in (step 8) | `CLAUDE_CODE_OAUTH_TOKEN` | `agy` | `codex login` |

Every agent also needs what the example `Dockerfile` shares between them: the `agent` user at `/home/agent` with the UID and GID build args, `/home/agent/.local/bin` on `PATH`, `git`, `gh`, `python3` for the guard, and the `sleep infinity` entrypoint.

For the Codex `<version>`, take the host's `codex --version`, because the host computes the hash that trusts the sandbox's hooks. With no Codex on the host, take the example's pin.

Compare `sandcastle.config.mts` with `lib/projectConfig.mts` too: every required field is set, and every optional field whose subject the project has.

### Git guard

A project's existing guard stays. It counts for an agent only when that agent's hooks file calls it on shell commands. Where there is none, copy [git_guard.py](git_guard.py), from this skill's folder, to `.agents/hooks/git_guard.py` and call it from each hooks file that lacks a guard, merging into what the file already holds.

`.codex/hooks.json`. Codex refuses to start in the loop without it. The sandbox installs it at user level, so find the script from the repo root, never by a relative path:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "^Bash$",
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"$(git rev-parse --show-toplevel)/.agents/hooks/git_guard.py\" codex",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
```

`.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [{ "type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR\"/.agents/hooks/git_guard.py claude" }]
      }
    ]
  }
}
```

`.agents/hooks.json`, where `agy` runs the command from `.agents/`:

```json
{
  "git-guard": {
    "PreToolUse": [
      {
        "matcher": "run_command",
        "hooks": [{ "type": "command", "command": "python3 hooks/git_guard.py agy" }]
      }
    ]
  }
}
```

### Skills

The pack's prompts call these skills by name:

| Skill | Used by |
|---|---|
| `pr` | `pr-prompt.md`, the PR writer |
| `tdd` | `implement-prompt.md`, the implementer |

For each one missing from `.claude/skills/<name>/SKILL.md` or `.agents/skills/<name>/SKILL.md`, run `npx skills add AntoniEntrepreneur/skills -a claude-code antigravity-cli -s <name>`. It puts the skill in `.agents/skills/<name>/`, where `agy` and Codex read it, and symlinks `.claude/skills/<name>` to it for Claude.

When a pack prompt starts naming a new skill, add it to this table.

### Write it

Draft every missing piece and show the user the drafts and diffs before writing. Add to existing files and leave the rest of their content as it is.

Commit everything, hooks, guard and skills included, because the sandbox works on a checkout of the branch.

**Done when** each cell of the requirements table, the shared image needs and both skills are either already there or added with the user's approval. Report any the user declined, with the agent that will fail without it.

### Makefile

If the version has `.sandcastle/sandcastle.mk`, make sure the project's Makefile has the line `include .sandcastle/sandcastle.mk`. Append it at the end, so the project's default target stays first. With no Makefile, create one holding that line.

## 7. Record the version

Write `.sandcastle/pack.json`:

```json
{ "version": "<tag>", "engineVersion": "<manifest engineVersion>", "files": { "<path>": "<sha256>" } }
```

Include every path in the manifest's `files`.

## 8. Things only the user can do

Ask on an update too, for any that is missing.

- `.sandcastle/.env` (gitignored by the pack's `.sandcastle/.gitignore`) needs `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) and `GH_TOKEN`. The user pastes them in; never read the file back.
- To run a role on `agy`, run `agy` once on the host and sign in. To run one on Codex, run `codex login` on the host.
- The `sandcastle` label admits an issue: `gh label create sandcastle` if `gh label list --search sandcastle` shows none.

## 9. Verify

1. `node --test .sandcastle/lib/` passes.
2. `SANDCASTLE_DRY_RUN=1 npm run sandcastle` plans without error. It reports the sandbox image as missing until the first real run builds it.
3. For each other agent, the same dry run with `-- --implementer <agent>`. This runs its startup checks: sign-in, and for Codex that every hook in `codexHooksFile` can be trusted. An agent the user hasn't signed in to stops here; say which checks were skipped.
4. Commit on the branch and open a PR named after the version.

**Done when** the checks pass, or each skipped one is named in the PR, and the PR is open.
