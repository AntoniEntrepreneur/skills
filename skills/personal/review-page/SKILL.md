---
name: review-page
description: Put a list of drafted items on a private page where the user approves, flags or chooses between them row by row, then read back the results and carry the decisions into docs and matching code. Use when the user must judge about 10 or more items.
---

A **review page** is a private artifact with one row per item. The user judges every row on its own, and their answers persist in the page's database, where you read them back. It needs the artifact tools `publish_files`, `declare_capabilities` and `db_list`: load them if they are deferred, and without them tell the user and stop.

`<skill>` below is this skill's folder.

## Steps

1. **Write the rows.** Write `rows.json` in the format below, in your scratchpad. Each row shows everything needed to judge it without opening another file: real examples, and every version written out in full. Write the page in the language you and the user are working in; only text quoted from the product stays in the product's language, verbatim. Done when every item is a row, and no text is shortened with `…`.

2. **Build.** Run `python3 <skill>/build.py rows.json page.html`. It writes the page and `page.html.rows.json`, the index of what each row asks. Done when it exits 0 and the row count it prints matches your items.

3. **Publish.** A scratchpad or other temporary directory can be cleared before the user finishes, and the build warns about it, so the published page is the copy that lasts.
   - Call `publish_files` with `page.html` served as `index.html` (the file's absolute path in `path`), the rows' title, and `icon: "checklist"`. Keep the `slug` and `version` it returns.
   - Call `read_declaration` with the slug, then `declare_capabilities` with that slug, `base_version` and `capabilities: {"db": {}}`. Until then the page can't save an answer.
   - To publish a rebuilt page, call `get_artifact`, then `publish_files` with the same `slug` and its version as `base_version` (and its `read` value as `shared_live` unless that is `owner`).

   Done when the page declares `db` and you have given the user the link. Then wait until they say they have finished.

4. **Read back.** Call `db_list` with the slug for the `flags` collection and again for `approvals`, each with `limit: 1000` and `as_file: true`, following `nextCursor` to the end. Write `[]` to a file for a collection only when the call itself reports no documents. Then run the tally, with every saved file:

   `python3 <skill>/tally.py --rows page.html.rows.json --flags <file>... --approvals <file>...`

   If the rows file is gone, pass `--page page.html` in its place. If the page is gone too, call `read_file` with the slug and `paths: ["index.html"]` and pass the file it saves. Report the tally's numbers as printed: a row is approved only when the tally says so, and an empty or failed read approves nothing. Verdicts for rows that don't exist are left over from earlier wording. Done when you have told the user the counts, named the untouched rows, and put each conflicting row to them with both values.

5. **Ask about flags with no note.** Call the Skill tool with `grilling`, and put each one to the user. Done when every flag has a stated reason.

6. **Rework.** Redraft every flagged row from its note. Up to about 15 changed rows, show them in chat in full; beyond that, update `rows.json`, rebuild and publish to the same page. Unchanged rows keep their answers, and a changed row returns as new. Done when the tally shows every row approved or picked.

7. **Follow up.** Read [PATTERNS.md](./PATTERNS.md) and follow it on the settled round. It turns the round's decisions into a **follow-up round**: candidate rules, and the same change proposed wherever else it applies. Take its rows through steps 2–7 like the first round's, so each follow-up round can spawn the next, until one yields no candidates. Done when the last round's analysis finds none.

8. **Apply.** Leave out every row grouped under a rule the user rejected. Write each accepted rule into the doc that governs this kind of item, or onto the issue (in chat with no issue) when no doc governs it. Make every approved change in the code, on the branch and PR of the first round's work. Done when every approved follow-up row is in the doc or the code.

9. **Record the result.** Write the final list in full, followed by the accepted rules and the changes made from them. If the work has an issue, post it there after the user's OK; otherwise leave it in chat. Done when the user has the final list where they can find it.

## Rows format

```json
{
  "title": "Feedback Wording",
  "intro": "One or two sentences on what's being judged. `Backticks` become code.",
  "lang": "pl",
  "rows": [
    {
      "group": ["Fractions", "Multiplying"],
      "context": [
        { "label": "Problem", "text": "4 : ⅗" },
        { "label": "Student", "text": "2⅖" }
      ],
      "figure": null,
      "versions": [
        { "label": "Today", "text": "The sentence as it stands." },
        { "label": "New", "text": "The sentence to judge." }
      ],
      "mode": "approve",
      "note": "Why it changed, if that isn't obvious.",
      "tags": ["Same message as 2 others"],
      "locked": false
    }
  ]
}
```

- `title` is the page's name, two to four words. `lang` is the language of the quoted `context` and `versions` text.
- For maths, set top-level `"math": true` and delimit expressions in context/version text with `$...$`. This loads KaTeX 0.16.47 from jsDelivr, so the review page needs internet. Newlines in versions are preserved.
- `mode` is `approve` or `choose`. `approve` judges the last version, and earlier ones are shown for comparison. `choose` shows 2 to 4 versions, and the user picks one.
- Flag covers everything else, including "none of these" and "B, but change a word".
- The page's **Approve all remaining** button approves every unflagged, unanswered `approve` row after a second press. Flagged rows stay flagged, and `choose` rows are left for the user to pick.
- `group` takes one or two levels, and becomes headings and jump links. A row can leave it out.
- `figure` is an inline SVG string.
- `locked` shows a row already approved elsewhere, with no buttons.
- `context`, `figure`, `note` and `tags` are optional.
- An item that appears in two groups gets one row, and a tag names the other place. The build refuses duplicates.

## What the database holds

- `flags/<id>`: `group`, `text` (the version judged; null on a `choose` row), `versions`, `note`, `at` (when last saved; older flags have none).
- `approvals/<id>`: `group`, `version` (the label picked), `text`, `at`.

## Changing the page

After editing `page.js`, `template.html`, `build.py` or `tally.py`, run `python3 <skill>/test/run.py`, which needs Chrome (outside the sandbox, if Chrome can't start inside it). It drives the page against a fake store whose updates arrive late, which is the condition that once wiped typed notes, and runs both scripts from the command line. Done when it exits 0.
