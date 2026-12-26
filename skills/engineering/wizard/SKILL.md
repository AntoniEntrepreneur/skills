---
name: wizard
description: Generate an interactive bash wizard that walks a human through steps only they can perform. Use when provisioning infrastructure, setting up credentials or CI secrets, walking an unfamiliar third-party dashboard, or running a one-off migration or cutover. Don't invoke this for steps the agent can perform itself.
---

# Wizard

A **wizard** is a bash script that walks a human, step by step, through a manual procedure that's tedious to do by hand and tedious to re-explain to an AI every time. It opens each URL, says exactly what to click and copy, captures the values, writes them where they belong (`.env`, GitHub secrets), confirms at every stage, and shows how many stages are left. It might configure third-party services, run a one-off migration, or move the project from one state to another.

The delightful UX is already solved by [template.sh](template.sh): stage-by-stage progress, confirmation gates, cross-platform URL opening (including WSL), hidden secret entry, idempotent `.env` upserts, stages that skip when their result already exists, `gh secret`/`gh variable` writes, and a closing summary. **Your job is only to scope the procedure and author its stages.** The library above the `STAGES` marker is identical in every wizard; that consistency is the point: never hand-edit it. [wizard.py](wizard.py) copies that library into a new wizard and checks the finished one.

A wizard is ephemeral by default: built for one run, saved to a scratch or `scripts/` path, deleted when the job's done. Commit it only when the user wants a repeatable setup path that should live in the repo.

## Process

### 1. Scope the procedure

Work out every manual step the human must take and every value that gets captured along the way. Read the repo first, don't ask cold:

- For setup: `.env`, `.env.example`, `.env.*`, `README`, `docker-compose*`, framework config, and `.github/workflows/*` (every `secrets.*` / `vars.*` reference is a value the wizard must produce).
- For a migration or transition: the current state, the target state, and the irreversible actions between them.

Then show the user the ordered list of stages and the values each produces, and confirm: they may add, drop, or reorder.

**Done when:** every stage is named in order, and for each captured value you know (a) where the human gets it, (b) where it's written (`.env`, a GitHub secret, both, or nowhere; some stages are pure actions), (c) whether it's secret (hidden entry) or public, and (d) for each stage that produces a file or remote state, the **probe**: the command that sees that result already exists (the file at its destination or still in `~/Downloads`, the resource via a CLI or API, the saved token).

### 2. Map each stage's journey

For each stage, write the precise path a human follows: which URL to open, what to do there, where a value is shown, which variable it fills: e.g. "Dashboard → Developers → API keys → Reveal test key → copy". Where you don't actually know the current UI or the exact command, say so and ask the user or check the docs: never invent steps that may not exist.

**Done when:** every stage traces to concrete instructions a stranger could follow.

### 3. Author the wizard

Run `python3 <this skill's folder>/wizard.py new <target path>`. It writes an executable wizard with the library and an empty stage block, and refuses to overwrite a file. In that block, set the `banner` title and write one `stage` per step, in dependency order; the example stage in `template.sh` shows the shape. Use the library helpers: `stage`, `already_done`, `say`/`step`, `open_url`, `ask`/`ask_secret`, `write_env`, `set_secret`/`set_var`, `pause`/`confirm`. Set `TOTAL_STAGES` to the number of stages you wrote.

Make every stage resumable: a human stops midway and reruns, and the rerun picks up where they left off. Each stage that produces a file or remote state begins with its probe, `if ! already_done "what" PROBE...; then ... fi`, so a passing probe skips the stage with a short "already done" note. Where no command can see the result (a setting in a web console), the stage's last line appends a marker to a git-ignored progress file, and the probe greps for it.

Hold the bar the template sets: open the URL before asking for its value, use `ask_secret` for anything secret, `write_env` every persisted value, `set_secret` only the values CI actually needs, and `confirm` before any irreversible action. Each `stage` clears the screen so only the current step is visible: keep a stage to one focused task so nothing the human needs scrolls away. Don't touch the library above the marker.

### 4. Verify and hand off

- Run `python3 <this skill's folder>/wizard.py check <script>`. It fails on a changed library, a `TOTAL_STAGES` that doesn't match the stages, a syntax error, syntax that needs bash 4 (macOS ships 3.2) and, when `shellcheck` is installed, its warnings. Fix what it reports and rerun it. If it says `shellcheck` was skipped, tell the user.
- Don't run it end-to-end yourself: it opens browsers and blocks on human input. Trace it statically instead: every value from step 1 is captured and lands where step 1 said, every stage that produces a file or remote state opens with its probe, and every `set_secret` name exactly matches a `secrets.*` reference in CI.
- Tell the user how to run it. If it's a repeatable setup path, commit it and link it from the README so the next person runs the script instead of asking an AI.

**Done when:** `check` exits 0 and the static trace holds.
