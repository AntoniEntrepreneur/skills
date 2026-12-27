---
name: to-spec
description: "Turn the current conversation into a spec and publish it to the project issue tracker, synthesising what was already decided without a new interview. Use when the user wants the decided plan written up as a spec, the work spans several agent sessions, or another skill needs the conversation recorded as a spec."
---

This skill takes the current conversation context and codebase understanding and produces a spec. Do NOT interview the user; just synthesize what you already know.

The issue tracker and triage label vocabulary should have been provided to you. If not, tell the user to run `/setup-antoni-skills`.

## Process

1. Explore the repo to understand the current state of the codebase, if you haven't already. Use the project's domain glossary vocabulary throughout the spec, and respect any ADRs in the area you're touching.

2. Sketch out the seams at which you're going to test the feature. Existing seams should be preferred to new ones. Use the highest seam possible. If new seams are needed, propose them at the highest point you can. The fewer seams across the codebase, the better - the ideal number is one.

Check with the user that these seams match their expectations.

3. Write the spec using the template below, then publish it to the project issue tracker. Apply the `spec` label, and only that label unless the user names another. The spec is the parent `/to-tickets` slices into agent work, so its tickets carry the triage labels.

Publish the spec as a new ticket:

- **GitHub** → call the Skill tool with "tracker" and `publish` a manifest holding the spec as its one issue, kept in a temporary folder outside the repo. Run the dry run, show its plan, and `--apply` once the user approves it. Write any literal `{{name}}` in the spec as `\{{name}}` (in JSON, two backslashes).
- **Another tracker, or no `tracker` skill** → follow the repo's tracker doc: create the issue (or local file) with the title, the body and the label, creating the label if it is missing.

4. If the conversation began from a grilling ticket, close that ticket, linking the spec in the closing comment.

5. If the spec came from a `wayfinder` map, close the map only when it is finished, meaning both:

- it has no open tickets, and
- nothing is listed under its "Not yet specified" (the template's HTML comment is not an entry).

Read both from the tracker as it is now: with the `tracker` skill, `read <map> --tree`; otherwise, or if the map lists its tickets in its body, as the repo's tracker doc says. Close a finished map with a comment that links the spec. Otherwise leave it open and tell the user which condition holds it open.

<spec-template>

## Problem Statement

The problem that the user is facing, from the user's perspective.

## Solution

The solution to the problem, from the user's perspective.

## User Stories

A LONG, numbered list of user stories. Each user story should be in the format of:

1. As an <actor>, I want a <feature>, so that <benefit>

<user-story-example>
1. As a mobile bank customer, I want to see balance on my accounts, so that I can make better informed decisions about my spending
</user-story-example>

This list of user stories should be extremely extensive and cover all aspects of the feature.

## Implementation Decisions

A list of implementation decisions that were made. This can include:

- The modules that will be built/modified
- The interfaces of those modules that will be modified
- Technical clarifications from the developer
- Architectural decisions
- Schema changes
- API contracts
- Specific interactions

Do NOT include specific file paths or code snippets. They may end up being outdated very quickly.

Exception: if a prototype produced a snippet that encodes a decision more precisely than prose can (state machine, reducer, schema, type shape), inline it within the relevant decision and note briefly that it came from a prototype. Trim to the decision-rich parts, not a working demo, just the important bits.

## Testing Decisions

A list of testing decisions that were made. Include:

- A description of what makes a good test (only test external behavior, not implementation details)
- Which modules will be tested
- Prior art for the tests (i.e. similar types of tests in the codebase)

## Out of Scope

A description of the things that are out of scope for this spec.

## Further Notes

Any further notes about the feature.

</spec-template>
