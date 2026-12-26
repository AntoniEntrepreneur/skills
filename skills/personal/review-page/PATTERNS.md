# Following up

A settled round holds two kinds of signal. Flag notes and `choose` picks show rules the user applies but hasn't written down. Approved rewrites show text that may still sit, unchanged, in other places. Turn both into rows of a follow-up round, where the user accepts or rejects each rule and each proposed change.

1. **Tally.** Take the counts by group and by tag from the tally script's output (step 4 of [SKILL.md](./SKILL.md)).

2. **Draft candidate rules.** Group the flag notes by the mistake they correct, and the picks by what the picked version consistently does that the others don't; a run of 3 or more picks pointing the same way is a group. Write each group as one rule, with a before and after from the rows. A note that fits no group is a one-off.

3. **Test each rule against the approvals.** Search the approved rows for anything the rule would have changed. An approved row that breaks a rule is a contradiction: either the rule is too broad or the approval was a miss.

4. **Check for clashes.** Read the doc that governs this kind of item, if there is one, and search open issues touching the same content. Note any rule that conflicts with either, and any issue whose content the rule would change.

5. **Sweep.** Dispatch a subagent to search the whole repo for items of the same kind as the round's, as the governing doc defines the kind. It reports every item a candidate rule would change, and every item still carrying, word for word, the old text of a row rewritten in this round. Each hit gets its proposed new text.

6. **Write the follow-up rows** in a new `rows.json`, in the format in [SKILL.md](./SKILL.md), one group per source:
   - **A rule's group** opens with the rule row in `approve` mode. Its versions are the governing doc's passage today and with the rule added; with no governing doc, the rule alone. Its `note` shows the rows behind it, its contradictions and its clashes. The rows for the items it would change follow, each shown the way the round's own rows were.
   - **A rewrite's group** opens with the approved rewrite as a `locked` row, followed by a row for each copy of its old text.

   Under about 10 rows, show them in chat in full instead of on a page.

Done when every flag note belongs to a candidate rule or is marked a one-off, every rewrite has been swept, and every candidate and hit is a row. A round with no candidates and no hits writes no rows, and ends the follow-up.
