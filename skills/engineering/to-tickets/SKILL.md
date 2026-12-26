---
name: to-tickets
description: Break a plan, spec, or the current conversation into a set of tracer-bullet tickets, each declaring its blocking edges, published to the configured tracker (edges as text in one file per ticket locally, or native blocking links on a real tracker).
disable-model-invocation: true
---

# To Tickets

Break a plan, spec, or conversation into a set of **tickets**: tracer-bullet vertical slices, each declaring the tickets that **block** it.

The issue tracker and triage label vocabulary should have been provided to you. If not, tell the user to run `/setup-antoni-skills`.

## Process

### 1. Gather context

Work from whatever is already in the conversation context. If the user passes a reference (a spec path, an issue number or URL) as an argument, fetch it and read its full body and comments.

### 2. Explore the codebase (optional)

If you have not already explored the codebase, do so to understand the current state of the code. Ticket titles and descriptions should use the project's domain glossary vocabulary, and respect ADRs in the area you're touching.

Look for opportunities to prefactor the code to make the implementation easier. "Make the change easy, then make the easy change."

### 3. Draft vertical slices

Break the work into **tracer bullet** tickets.

<vertical-slice-rules>

- Each slice cuts a narrow but COMPLETE path through every layer (schema, API, UI, tests): vertical, NOT a horizontal slice of one layer
- A completed slice is demoable or verifiable on its own
- Each slice is sized to fit in a single fresh context window
- Any prefactoring should be done first
- Every acceptance criterion is **agent-checkable**: the agent building the slice can tell it is met without the user. A criterion that waits on the user's approval or judgement (new wording, a choice between options, a check on a real device) is settled in step 4 when it can be decided up front; otherwise it becomes its own human ticket, blocked by the slice it reviews

</vertical-slice-rules>

Give each ticket its **blocking edges**: the other tickets that must complete before it can start. A ticket with no blockers can start immediately.

**Wide refactors are the exception to vertical slicing.** A **wide refactor** is one mechanical change (rename a column, retype a shared symbol) whose **blast radius** fans across the whole codebase, so a single edit breaks thousands of call sites at once and no vertical slice can land green. Don't force it into a tracer bullet; sequence it as **expand–contract**. First expand: add the new form beside the old so nothing breaks. Then migrate the call sites over in batches sized by blast radius (per package, per directory), each batch its own ticket blocked by the expand, keeping CI green batch to batch because the old form still exists. Finally contract: delete the old form once no caller remains, in a ticket blocked by every migrate batch. When even the batches can't stay green alone, keep the sequence but let them share an integration branch that all block a final integrate-and-verify ticket; green is promised only there.

### 4. Quiz the user

On GitHub, check whether Sandcastle is installed: it is when the repo root has a `.sandcastle/` directory. If it is, the tickets go to Sandcastle by default, under a group label you propose:

- `sandcastle:<parent spec issue number>` when the work has a spec issue, `sandcastle:<short-slug>` when it has none. Sandcastle runs one group per PR, so tickets sharing a group share one PR. Never put tickets from two different specs in one group.
- bare `sandcastle` for a ticket that should get its own PR.
- no Sandcastle label on a human ticket.

Without that directory, leave Sandcastle out of the breakdown and the questions.

Present the proposed breakdown as a numbered list. For each ticket, show:

- **Title**: short descriptive name
- **Blocked by**: which other tickets (if any) must complete first
- **What it delivers**: the end-to-end behaviour this ticket makes work
- **Labels**: what will be applied, including the Sandcastle label where Sandcastle is installed

Ask the user:

- Does the granularity feel right? (too coarse / too fine)
- Are the blocking edges correct: does each ticket only depend on tickets that genuinely gate it?
- Should any tickets be merged or split further?
- Any decision a criterion would otherwise wait on: settle it now, or confirm the human ticket that carries it
- (Sandcastle installed) Keep the proposed group label, change it, or decline Sandcastle?

Iterate until the user approves the breakdown, labels included.

### 5. Publish the tickets to the configured tracker

Publish the approved tickets. **How** depends on the tracker `/setup-antoni-skills` configured; the tickets are the same either way, only the shape of the blocking edges changes.

On a real issue tracker, each ticket gets the `ready-for-agent` triage label unless instructed otherwise (`ready-for-human` for a human ticket), plus the Sandcastle label approved in step 4. If the source was an existing issue, each ticket is its sub-issue.

- **Local files** → write one file per ticket under `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01` in dependency order (blockers first). Each file's "Blocked by" lists the numbers/titles it depends on. Use the per-ticket file template below: one ticket per file, never a single combined file.
- **GitHub** → call the Skill tool with "tracker" and `publish` the whole breakdown from one manifest, kept in a temporary folder outside the repo: the source issue as `parent`, the tickets listed blockers first, their edges in `blocked_by`. Run the dry run, show its plan, and `--apply` only once the user approves it. Report any mismatches. A blocker that already exists on the tracker has no manifest key: add that edge afterwards, as the tracker doc says. `--apply` gives a new label a random colour, so where the repo's label doc sets one for the Sandcastle label, create the label that way before applying.
- **Another tracker, or no `tracker` skill** → follow the repo's tracker doc. Create any missing label, then publish one issue per ticket, blockers first, so each reference and edge uses a real identifier. Set the parent link and labels, and use the tracker's native blocking relationship where it has one; otherwise list the blocking issues under "Blocked by". If a run stops partway, check which tickets exist before creating more.

Work the **frontier**: any ticket whose blockers are all done. For a purely linear chain that means top to bottom.

Do NOT close or modify any parent issue.

<local-ticket-template>

# <NN>: <Ticket title>

**What to build:** the end-to-end behaviour this ticket makes work, from the user's perspective, not a layer-by-layer implementation list.

**Blocked by:** the numbers/titles of the tickets that gate this one, or "None (can start immediately)".

**Status:** ready-for-agent

- [ ] Acceptance criterion 1
- [ ] Acceptance criterion 2

</local-ticket-template>

<issue-template>

## Parent (optional)

The parent issue's title followed by its reference on the tracker.

## What to build

The end-to-end behaviour this ticket makes work, from the user's perspective, not layer-by-layer implementation.

## Acceptance criteria

- [ ] Criterion 1
- [ ] Criterion 2

## Blocked by

- A reference to each blocking ticket, or "None (can start immediately)". Omit this section when blockers were set as native edges.

</issue-template>

In either form, avoid specific file paths or code snippets: they go stale fast. Exception: if a prototype produced a snippet that encodes a decision more precisely than prose can (state machine, reducer, schema, type shape), inline it and note briefly that it came from a prototype. Trim to the decision-rich parts, not a working demo, just the important bits.
