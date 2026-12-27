# AI tells in English prose

A checklist for reviewing a finished draft. Each tell has a strength:

- **S3**: strong. Flag every instance.
- **S2**: moderate. Flag every instance.
- **S1**: weak alone. Flag only when several S1 tells cluster in the same passage.

Tells marked `script` are also caught by `tells.py`, which finds the listed wordings and shapes before the review. Other forms of the same tell, and every unmarked tell, take a reader.

The root of almost every tell is **genericness**: a specific, unusual fact traded for a vague, positive, inflated one ("inventor of the first train-coupling device" becomes "a revolutionary titan of industry"). The fix is rarely a synonym. It is the fact, or a smaller claim, or nothing.

Distilled from [Wikipedia: Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing) (December 2026 revision) and word-frequency studies (Kobak et al. 2025, Liang et al. 2024, Reinhart et al. 2025 in PNAS, Juzek and Ward 2025, Geng and Trotta 2024). Refresh by hand when the page changes substantially.

## Vocabulary

- **AI vocabulary cluster** (S3, script). _delve, underscore, showcase, highlight_ (verb)_, intricate, interplay, pivotal, crucial, key_ (adjective)_, robust, meticulous, vibrant, tapestry, testament, landscape_ (abstract)_, enhance, foster, garner, bolster, enduring, valuable, align with, boasts_ (meaning "has")_, additionally_ (sentence-initial)_, comprehensive, notably, insights_. Newer models add _leverage, multifaceted, prioritize, quietly, steady, dependable_. One instance is coincidence; flag each, but say when several cluster. Fix: the plain word, or the fact the word was gesturing at.
  - "This study delves into the intricate interplay of factors, underscoring the pivotal role of community."
- **Narrative AI words** (S3, script, fiction and personal essays). _camaraderie, palpable, amidst, solace, fleeting, unspoken, unravel, grapple, pang, waft, cacophony, ignite_.
- **Significance and legacy** (S3, script). _stands/serves as, is a testament/reminder, a pivotal/key/vital role/moment, reflects broader trends, setting the stage for, marks a shift, evolving landscape, indelible mark, deeply rooted, enduring legacy, contributing to the wider_.
  - "Established in 1989, marking a pivotal moment in the evolution of regional statistics."
- **Promotional puffery** (S2, script). _nestled, in the heart of, boasts a, rich, vibrant, renowned, groundbreaking, diverse array, commitment to, natural beauty_.
- **Stiff synonyms** (S2, script). _utilized, authored, relocated, attempted, passed away, commenced_ where _used, wrote, moved, tried, died, started_ would do.
- **Vague connection words** (S3, script). _associated with, in connection with, connected to_ used in place of the actual relationship.
  - "Doe was associated with leadership of ExampleCorp." Human: "Doe was CEO of ExampleCorp."
- **Abstract generic nouns** (S2, script). _solutions, stakeholders, challenges, aspects, processes, areas_ standing in for named things.

## Sentence structures

- **Negative parallelism** (S3, script). "not just X, but Y", "it's not X, it's Y", "no X, no Y, just Z", and the newer reversed "Y rather than X". Keep it only when the contrast carries a real distinction someone holds.
  - "It's not just a meme, it's a celebration of car culture."
- **Stacked negations** (S2, script). "Not a report. Not a dashboard. A decision system."
- **Rule of three** (S3). Three adjectives or three parallel phrases making thin analysis look complete.
  - "raising questions about identity, authenticity, and what it means to live on."
- **Trailing -ing commentary** (S3, script). A participle clause bolted onto a fact to editorialize: _highlighting, underscoring, reflecting, symbolizing, ensuring, contributing to, fostering_. Models use these about five times as often as people.
  - "The bridge opened in 1932, symbolizing the city's enduring resilience."
- **Copula avoidance** (S3, script). _serves as, stands as, functions as, represents, features, offers_ in place of _is_ and _has_.
  - "The gallery serves as the exhibition space. The gallery features four rooms." Human: "The gallery is the exhibition space. It has four rooms."
- **Nominalizations** (S2, script). Verbs turned into nouns and stacked: "the implementation of the optimization of the process". Fix: a finite verb with a subject.
- **Colon reveal** (S2, script). A short label, a colon, a drumroll: "The biggest change: the system learns on its own."
- **Faux insight** (S2, script). "Here's what nobody tells you", "The real problem is", "Most people miss this".
- **Interpretive metadiscourse** (S2, script). Telling the reader how much weight to give a point instead of the reason: "This matters more than it seems", "It's important to note", "It's worth mentioning".
- **"Shaped the conversation"** (S2, script). _sparked debate about, prompted broader reflection, contributed to discussions of, raises questions about_.
- **Vague attribution** (S3, script). _experts argue, observers note, critics say, industry reports, several sources_ when one or none is named.
- **Corrective hedging** (S3, script). "should be treated as X rather than Y", "does not by itself establish", "should not be confused with", "while specific details are limited", "based on available information".
- **Synonym cycling** (S2). Rotating three names for one thing to avoid repetition. Fix: repeat the clearest term.
- **Uniform rhythm** (S2). Sentence after sentence of 8 to 20 words, the same openers, paragraphs of the same shape.
- **Transition openers** (S1, script). _Additionally, Furthermore, Moreover, Consequently, Notably_ at sentence start.

## Endings and content

- **Recap closer** (S3, script). A final paragraph or sentence restating what was said: _In summary, In conclusion, Overall, Ultimately_, or the same move without the signpost.
- **Challenges and outlook formula** (S3, script). "Despite its success, X faces several challenges..." followed by a vaguely upbeat future.
- **Fake-profound kicker** (S2). A closing aphorism or mic-drop line: "Data is the currency of the future."
- **Undue significance** (S3). A mundane fact followed by a sentence about what it reflects, symbolizes, or contributes to.
- **Generic over specific** (S3). A paragraph that could describe any company, city, or product: no dates, numbers, names, or consequences.
- **Positive skew** (S2). Everything is praised; no edge, no tradeoff, no opinion.
- **Chat residue** (S3, script). _I hope this helps, Certainly!, Great question, Here is a..., Let me know if, Would you like..._, explaining the task instead of doing it.
- **Knowledge-cutoff and refusal boilerplate** (S3, script). "As of my last update", "As an AI language model".
- **Procedural self-report** (S2, script). "Revised to ensure clarity while preserving tone", "streamlined", "enhanced flow".

## Punctuation and formatting

- **Em dash** (S3, script). Any em dash (`U+2014`), spaced or not. Fix: a comma, colon, parentheses, period, or a rewrite.
- **Comma-and-period monotony** (S2, script). Whole passages using nothing but commas and periods. Newer models do this after em dashes were trained out.
- **Bold-label lists** (S3, script). Bullets that open with a bold label and a colon, for content that should be prose.
  - "- **Timeline and Impact:** Phase 3 is 40% complete."
- **Markdown where it does not render** (S3, script). `**bold**`, `#` headings, `---` dividers in an email, a form field, a plain-text doc.
- **Excess bold** (S2, script). Key terms bolded mid-sentence, takeaway style.
- **Over-structuring** (S2, script). Headings over one- or two-sentence sections; a table that should be a sentence.
- **Title Case Headings** (S2, script). Where sentence case is the convention.
- **Emoji decoration** (S2, script). Emoji as bullets or on headings.
- **Leftover scaffolding** (S3, script). `[Your Name]`, `2025-xx-xx`, `example.com`, `utm_source=chatgpt.com`, citation artifacts like `oaicite`. (The skill's own placeholders such as `[date?]` are deliberate: leave them.)
- **Curly quotes mixed with straight** (S1, script).

## Leave these alone

Flagging these pushes the prose toward forced sloppiness. They are not signs of AI:

- Perfect grammar and spelling.
- A mixed register, casual next to formal.
- Formal or academic prose in general. Only the specific words above correlate.
- A single transition word, or a single word from the vocabulary list in an otherwise specific passage.
- Ordinary human wordiness: _in order to, the fact that, very, perhaps, tends to_.
- A contrast, a list of three, or a colon that does real work: the items are genuinely three, the contrast is a real disagreement, the colon introduces a definition or a list.
- Terms of art, legal labels, product names, and anything inside quotations or code.
