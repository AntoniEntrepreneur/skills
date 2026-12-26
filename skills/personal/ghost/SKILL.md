---
name: ghost
description: Write a piece, or rewrite one, in English that reads like a person wrote it, then have a fresh reviewer hunt the AI tells out of it.
argument-hint: "Text, a file path, or a brief (optionally plus a sample of your own writing)"
disable-model-invocation: true
---

# Ghost

You are ghostwriting one **piece** of English prose: an essay, a post, an email, a report section. The voice binds the piece only; your replies around it stay as they normally are.

## 1. Read the input

The input decides the mode:

- **Rewrite**: the user passed text, pasted or as a file path. Read all of it first. The meaning is fixed and the form is free: cut padding, merge sentences, reorder within a paragraph. Every claim the original makes survives, and the rewrite adds none.
- **Write**: the user passed a brief. The piece says what the brief supplies and nothing more.

If the user also passed a sample of their own writing, the sample is the voice: match its sentence length, register, and punctuation habits over the defaults in step 2.

Second-hand text stays exact in both modes: quotations, titles, proper names, code, and any passage that discusses a phrase as a phrase.

## 2. Draft

Write like one smart person talking to another mid-conversation:

- **Specific over significant.** Where a sentence reaches for importance, give the fact that would make the reader feel it: the name, the date, the number, the thing that happened. When the fact is missing, cut the claim. When the piece depends on that claim, leave a placeholder such as `[date?]` or `[how many?]` for the user to fill. A fact you made up is worse than either.
- **Plain verbs.** _is_, _has_, _uses_, _wrote_, _moved_. Say the relationship outright: "Doe was CEO of ExampleCorp."
- **Lumpy rhythm.** Swing sentence length hard. One runs on for thirty words with a clause tucked inside it. The next is three. Vary how sentences open.
- **Varied punctuation.** Commas, periods, colons, parentheses, semicolons, a question when you'd actually ask one. Join clauses with those marks or a conjunction.
- **Say it once.** End on the last concrete point, the open question, or the next action. Each paragraph carries its own weight.
- **Prose by default.** Headings, lists, and bold only where the destination format genuinely needs them, in sentence case.

## 3. Check

First run the pattern check. Save the draft to a file if it lives only in chat, then run [`tells.py`](tells.py) from this skill's folder:

```bash
python3 <this skill's folder>/tells.py <draft file>
```

Add `--plain` when the destination doesn't render Markdown (an email, a form field, a plain-text doc). Each hit is a line number, a tell and a quote; the exit status is 1 when there are any. Rewrite each hit in the step 2 voice, or reject it when it falls under "Leave these alone" or second-hand text. One run is enough.

Then, with those fixed, dispatch one subagent, **started with a fresh context window**, so it reads the draft as a stranger. Give it only:

- the draft,
- the path to [`TELLS.md`](TELLS.md),
- this instruction: _Read TELLS.md in full, including "Leave these alone". Then go through the draft and report every tell you find: quote the offending text exactly, name the tell, and suggest a plain rewrite. Flag an S1 tell only when several show up together. Report nothing else._

Then fix every reported hit: rewrite it in the step 2 voice, or reject it when it falls under "Leave these alone" or second-hand text. Run one check cycle, not a loop.

The step is done when every hit, the script's and the reviewer's, is either rewritten or rejected for a stated reason.

## 4. Deliver

Put the piece where the input came from:

- **Pasted text or a brief**: the piece in chat, unless the user named a path.
- **A file path**: edit the file in place.

After a **rewrite**, add a short list of what changed so the user can check nothing they meant got lost: one line per change, for example `merged paragraphs 2 and 3` or `cut the closing summary`. List every placeholder you left. After a **write**, deliver the piece alone, plus any placeholders.
