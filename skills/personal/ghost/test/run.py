#!/usr/bin/env python3
"""Tests for ghost's tells.py, driven through its command line."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / "tells.py"
SIBLING = SKILL.parent / "ghost-pl"

failures = []


def check(name, condition, detail=""):
    if condition:
        print(f"ok   {name}")
    else:
        failures.append(name)
        print(f"FAIL {name}\n     {detail}")


def run(*args, stdin=None, env=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})},
    )


def scan(text, *args):
    return run(*args, "-", stdin=text)


def names(result):
    """The tell names in the report."""
    return set(re.findall(r"^[^\n]*?:\d+: (.+?) \(S[123]\): ", result.stdout, re.M))


def behaviour():
    with tempfile.TemporaryDirectory() as tmp:
        draft = Path(tmp) / "draft.md"
        draft.write_text("A plain line.\n\nWe delve into it.\n", encoding="utf-8")
        result = run(str(draft))
        check(
            "a match reports file, line, tell and quote",
            f'{draft}:3: AI vocabulary cluster (S3): "delve"' in result.stdout,
            result.stdout + result.stderr,
        )
        check("a match exits 1", result.returncode == 1, result.returncode)

        draft.write_text("We moved the server on Tuesday.\n", encoding="utf-8")
        result = run(str(draft))
        check("a clean draft exits 0", result.returncode == 0, result.stdout + result.stderr)

        result = run(str(Path(tmp) / "missing.md"))
        check("a missing file exits 2", result.returncode == 2, result.returncode)

    result = scan("One.\nTwo lines wrap: the report was associated\nwith the fire.\n")
    check(
        "a phrase wrapped over two lines is found, on its first line",
        '<stdin>:2: Vague connection words (S3): "associated with"' in result.stdout,
        result.stdout,
    )

    result = scan("First \u2014 second.\n")
    check(
        "a one-character match is quoted with its neighbours",
        '"First \u2014 second.' in result.stdout,
        result.stdout,
    )

    skipped = {
        "a fenced code block": "Text.\n\n```\ndelve \u2014 tapestry\n```\n",
        "a tilde fence with backticks inside": "~~~~\n```\ndelve\n~~~~\n",
        "a fence in a list item": "- item\n\n  ```sh\n  delve\n  ```\n",
        "a fence in a block quote": "> ```\n> delve\n> ```\n",
        "an indented code block": "Text.\n\n    delve --all\n",
        "inline code": "Run `delve` now.\n",
        "double-backtick inline code": "Run ``a ` delve`` now.\n",
        "inline code wrapped over two lines": "Run `the\ndelve` now.\n",
        "a link target": "See [the page](https://x.io/delve-tapestry_(pivotal)).\n",
        "a reference definition": "See [it][a].\n\n[a]: https://x.io/delve 'tapestry'\n",
        "an autolink": "See <https://x.io/delve>.\n",
        "a bare URL": "See https://x.io/delve-tapestry today.\n",
        "an HTML tag and comment": '<a href="/delve">here</a> <!-- tapestry -->\n',
    }
    for label, text in skipped.items():
        result = scan(text)
        check(f"{label} is not reported", result.returncode == 0, result.stdout + result.stderr)

    result = scan('---\ntitle: "We left"\n---\n\nWe left.\n', "--plain")
    check("front matter syntax is not reported", result.returncode == 0, result.stdout)
    result = scan('---\ntitle: "We delve"\n---\n')
    check("front matter values are still read", result.returncode == 1, result.stdout)

    check("link text is still read", scan("See [we delve](u).\n").returncode == 1)
    check("text after a code block is still read", scan("```\nx\n```\nWe delve.\n").returncode == 1)
    check("an indented list continuation is still read", scan("- item\n\n    We delve.\n").returncode == 1)

    one = scan("Moreover, we left.\n")
    two = scan("Moreover, we left. Furthermore, it rained.\n")
    apart = scan("Moreover, we left.\n\nFurthermore, it rained.\n")
    check("a lone S1 tell is not reported", one.returncode == 0, one.stdout)
    check("two S1 tells in one passage are reported", two.stdout.count("(S1)") == 2, two.stdout)
    check("S1 tells in separate passages are not", apart.returncode == 0, apart.stdout)

    bold = "An email with **bold** text.\n"
    check("Markdown passes where it renders", "does not render" not in scan(bold).stdout)
    check(
        "--plain reports Markdown",
        "Markdown where it does not render" in names(scan(bold, "--plain")),
        scan(bold, "--plain").stdout,
    )


# tell -> (texts that match, near misses)
CASES = {
    "AI vocabulary cluster": (
        ["We delve in.", "This highlights a gap.", "It played a key role.", "The digital landscape.",
         "Additionally, it rained.", "They align with us.", "A pivotal year."],
        ["I lost my key.", "The highlight of the trip was Rome.", "A landscape painting.",
         "She grew up in foster care.", "We additionally sent a copy."],
    ),
    "Narrative AI words": (["The tension was palpable."], ["We could palpate the lump."]),
    "Significance and legacy": (
        ["It stands as a testament to them.", "The vote marked a shift.", "A custom deeply rooted here.", "It is a reminder.", "She had a vital role."],
        ["He stands as a candidate.", "The shift starts at nine."],
    ),
    "Promotional puffery": (["A village nestled in hills."], ["The bird built a nest."]),
    "Stiff synonyms": (["We utilized a crane.", "He passed away."], ["We used a crane.", "He passed the salt."]),
    "Vague connection words": (["Doe was associated with ExampleCorp."], ["My associate left."]),
    "Abstract generic nouns": (["We met the stakeholders."], ["The area of a circle."]),
    "Negative parallelism": (
        ["It's not just a meme, it's a party.", "Not only fast but cheap.", "It isn't a bug, it's a feature.",
         "No fees, no forms, just cash.", "Use tabs rather than spaces.", "This is not a report; it is a plan."],
        ["It's not ready yet.", "I would rather wait.", "Not only that. We left."],
    ),
    "Stacked negations": (
        ["Not a report. Not a dashboard. A system."],
        ["Not a report. We wrote a memo.", "I did not go. I did not stay."],
    ),
    "Trailing -ing commentary": (
        ["It opened in 1932, symbolizing resilience."],
        ["She was highlighting the text.", "It opened in 1932, during a strike."],
    ),
    "Copula avoidance": (
        ["The gallery serves as the hall.", "The gallery features four rooms.", "It represents a loss."],
        ["She serves coffee.", "The app has new features.", "He made two offers."],
    ),
    "Nominalizations": (
        ["The implementation of the optimization of it."],
        ["The implementation of the plan."],
    ),
    "Colon reveal": (["The biggest change: it learns."], ["The list: eggs.", "We saw the change: none."]),
    "Faux insight": (["The real problem is cost."], ["The problem is real."]),
    "Interpretive metadiscourse": (["It's worth noting that we left."], ["It's worth ten dollars."]),
    '"Shaped the conversation"': (["It sparked debate about tax."], ["The spark started a fire."]),
    "Vague attribution": (["Experts argue it will fail."], ["Two experts from MIT argue otherwise."]),
    "Corrective hedging": (
        ["It should not be confused with flu.", "It should be treated as a hint rather than proof."],
        ["He should be treated at once."],
    ),
    "Transition openers": (
        ["Moreover, we left. Furthermore, it rained."],
        ["We wanted more, and moreover we left. It was, furthermore, wet."],
    ),
    "Recap closer": (["It ended. In conclusion, we won."], ["The overall cost fell."]),
    "Challenges and outlook formula": (
        ["Despite its success, the firm faces several challenges."],
        ["Despite the rain, we went."],
    ),
    "Chat residue": (
        ["I hope this helps!", "Certainly! Done.", "Here is a revised draft: text", "Let me know if it works."],
        ["I hope it rains.", "Here is where we met.", "It will certainly rain."],
    ),
    "Knowledge-cutoff and refusal boilerplate": (["As of my last update, no."], ["As of May, no."]),
    "Procedural self-report": (["We streamlined it."], ["The plane is streamline-shaped."]),
    "Em dash": (["One \u2014 two.", "One\u2014two."], ["One - two.", "Pages 3\u20135."]),
    "Comma-and-period monotony": (
        ["We went. We sat. We ate. We paid. We left. We slept."],
        ["We went. We sat. We ate: eggs. We paid. We left. We slept.", "We went. We sat."],
    ),
    "Bold-label lists": (
        ["- **Timeline:** late.", "1. **Cost**: high."],
        ["- **Never** do that.", "Note: **this**."],
    ),
    "Markdown where it does not render": (
        ["An **important** point.", "## Plan", "Above.\n\n---\n\nBelow."],
        ["2 ** 8 is 256.", "Issue #4 is open."],
    ),
    "Excess bold": (["The plan is **very bold** today."], ["**Warning.** Hot surface.", "- **Cost** rose."]),
    "Over-structuring": (
        ["## One\n\nShort.\n\n## Two\n\nAlso short."],
        ["## One\n\nShort.", "## One\n\n- a\n- b\n\n## Two\n\n```\nx\n```",
         "## One\n\nA. B. C.\n\n## Two\n\nD. E. F."],
    ),
    "Title Case Headings": (["## How We Moved Every Server"], ["## How we moved to Postgres", "## Using the HTTP API"]),
    "Emoji decoration": (
        ["- \U0001F680 Launch", "## Plan \U0001F4C8", "\u2705 Done"],
        ["I liked it \U0001F642", "- Launch"],
    ),
    "Leftover scaffolding": (
        ["Dear [Your Name],", "Due 2025-xx-xx.", "Write to a@example.com today.",
         "See https://x.io/?utm_source=chatgpt.com now.", "Born [citation oaicite:0]."],
        ["It was on [date?].", "See [our page](https://example.com/a).", "Visit myexample.com today."],
    ),
    "Curly quotes mixed with straight": (
        # An S1 tell needs company: quotation marks and apostrophes both mixed.
        ["He said \u201cyes\u201d and \"no\". It\u2019s what isn't."],
        ["He said \u201cyes\u201d and \u201cno\u201d.", "He said \"yes\" and \"no\"."],
    ),
}


def patterns():
    listed = run("--list").stdout.splitlines()
    text = (SKILL / "TELLS.md").read_text(encoding="utf-8")
    marked = re.findall(r"^- \*\*(.+?)\*\* \(S[123], script[,)]", text, re.M)
    check(
        "TELLS.md marks exactly the tells the script looks for",
        sorted(listed) == sorted(marked) and listed,
        f"only in script: {set(listed) - set(marked)}; only in TELLS.md: {set(marked) - set(listed)}",
    )
    check(
        "every tell has a case",
        set(listed) == set(CASES),
        f"no case: {set(listed) - set(CASES)}; no tell: {set(CASES) - set(listed)}",
    )
    for tell, (hits, misses) in CASES.items():
        flags = ["--plain"] if tell == "Markdown where it does not render" else []
        for text in hits:
            result = scan(text + "\n", *flags)
            check(f"{tell}: matches {text!r}", tell in names(result), result.stdout + result.stderr)
        for text in misses:
            result = scan(text + "\n", *flags)
            check(f"{tell}: passes {text!r}", tell not in names(result), result.stdout + result.stderr)


def inline_backticks():
    out = scan("```npm test``` runs the suite.\n\nWe delve into it.\n").stdout
    check("inline triple backticks hide nothing after them", "delve" in out, out)


def shared():
    check(
        "the shared part is identical in both skills",
        (SIBLING / "tells.py").is_file() and SCRIPT.read_bytes() == (SIBLING / "tells.py").read_bytes(),
        f"{SCRIPT} and {SIBLING / 'tells.py'} differ: edit one, then copy it over the other",
    )


behaviour()
patterns()
inline_backticks()
shared()
if failures:
    print(f"\n{len(failures)} failed")
    sys.exit(1)
print("\nall passed")
