#!/usr/bin/env python3
"""Report the AI tells a pattern can find: line, tell and quote.

This file is the shared part, identical in `ghost` and `ghost-pl`; a test fails
when the copies differ. The tells of one language are in `patterns.py` beside it,
as a list named TELLS of dicts:

    name      the tell's name as TELLS.md spells it
    strength  "S1", "S2" or "S3"; an S1 hit needs a second one in its passage
    match     regexes, or "@detector" for a check written here
    raw       match the whole line, list and heading markers included
    case      match case-sensitively
    urls      look inside bare URLs too
    plain     only when the destination does not render Markdown (--plain)

`^` in a regex is the start of a paragraph, list item or heading.

Exit status: 0 nothing found, 1 tells found, 2 the input could not be read.
"""

import argparse
import re
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True

from patterns import TELLS  # noqa: E402

HIDDEN = "\x00"
FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?=\n|\Z)", re.S)
FENCE = re.compile(r"^[ \t]*(?:>[ \t]?)*[ \t]*(`{3,}|~{3,})")
LIST_ITEM = re.compile(r"^[ \t]*(?:>[ \t]*)*(?:[-*+]|\d+[.)])[ \t]+")
HEADING = re.compile(r"^[ \t]*(?:>[ \t]*)*#{1,6}[ \t]+")
TABLE_ROW = re.compile(r"^[ \t]*\|")
MARKER = re.compile(
    r"^[ \t]*(?:>[ \t]*)*(?:#{1,6}[ \t]+|(?:[-*+]|\d+[.)])[ \t]+)?(?:\*\*|__)?"
)
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`)(?:[^\x01])+?(?<!`)\1(?!`)")
TARGETS = [
    re.compile(r"<!--.*?-->", re.S),
    re.compile(r"(?<=\])\((?:[^()\n]|\([^()\n]*\))*\)"),
    re.compile(r"^[ \t]*\[[^\]\n]+\]:[ \t]*\S.*$", re.M),
    re.compile(r"<(?:[a-z][a-z0-9+.-]*:|/?[a-zA-Z][\w-]*(?=[\s/>]))[^<>]*>"),
]
BARE_URL = re.compile(r"(?:\b[a-z][a-z0-9+.-]*://|\bwww\.)[^\s<>\x00]*[^\s<>\x00.,;:!?)\"'\]]")
EMOJI = "[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff]"
SENTENCE_END = re.compile(r"[.!?\u2026]+(?=[\s\"\u201d\u2019)]|$)")


def blank(match):
    """The same length and line breaks, with nothing left to match."""
    return re.sub(r"[^\n]", HIDDEN, match.group(0))


def hide_code_blocks(text):
    """Blank fenced and indented code blocks, line for line."""
    out, fence, previous, in_list = [], None, "blank", False
    for line in text.split("\n"):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not line[marker.end() :].strip():
                fence = None
            out.append("")
            previous = "code"
        # Inline code such as ```x``` opens nothing: a backtick fence has no backtick after it.
        elif marker and not (marker[1][0] == "`" and "`" in line[marker.end() :]):
            fence = marker[1]
            out.append("")
            previous = "code"
        elif not line.strip():
            out.append("")
            previous = "code" if previous == "code" else "blank"
        elif re.match(r"(?: {4}|\t)", line) and previous != "text" and not in_list:
            out.append("")
            previous = "code"
        else:
            out.append(line)
            previous = "text"
            if LIST_ITEM.match(line):
                in_list = True
            elif not line[0].isspace():
                in_list = False
    return "\n".join(out)


def hide_yaml_syntax(match):
    """Blank the delimiters and the quotes around values; the values are prose."""
    inner = re.sub(
        r"""(?m)(?<=: )(["'])(.*)\1[ \t]*$""",
        lambda value: HIDDEN + value[2] + HIDDEN,
        match[1],
    )
    return "\n" + inner + "\n"


def split_blocks(lines):
    """Yield (first line index, line count, passage number) for each paragraph,
    list item, heading and table row. A passage runs from blank line to blank line."""
    start, passage = None, 0
    for index, line in enumerate(lines + [""]):
        alone = HEADING.match(line) or TABLE_ROW.match(line) or re.match(r"^[ \t]*-{3,}[ \t]*$", line)
        if start is not None and (not line.strip() or alone or LIST_ITEM.match(line)):
            yield start, index - start, passage
            start = None
        if not line.strip():
            passage += 1
        elif alone:
            yield index, 1, passage
        elif start is None:
            start = index


class Block:
    def __init__(self, lines, start, count, passage):
        self.start, self.passage = start, passage
        self.raw = " ".join(lines[start : start + count])
        self.skip = MARKER.match(self.raw).end()
        self.body = self.raw[self.skip :]
        self.heading = bool(HEADING.match(self.raw))
        self.item = bool(LIST_ITEM.match(self.raw))
        self.table = bool(TABLE_ROW.match(self.raw))
        self.ends = []
        total = 0
        for line in lines[start : start + count]:
            total += len(line) + 1
            self.ends.append(total)

    def line_of(self, offset):
        return self.start + next((i for i, end in enumerate(self.ends) if offset < end), 0) + 1

    @property
    def prose(self):
        return not (self.heading or self.item or self.table)


def sentences(text):
    return [part for part in SENTENCE_END.split(text) if re.search(r"\w", part)]


# Detectors take the blocks and yield (block, start, end) offsets into block.raw.


def monotony(blocks):
    """Six sentences or more with no mark but commas and periods."""
    prose = [b for b in blocks if b.prose]
    text = " ".join(b.body for b in prose)
    if len(sentences(text)) >= 6 and not re.search(r"[;:()?!\u2013\u2014\u2026]| - ", text):
        first = prose[0]
        end = SENTENCE_END.search(first.body)
        yield first, first.skip, first.skip + (end.end() if end else len(first.body))


def title_case(blocks):
    for block in (b for b in blocks if b.heading):
        words = [w for w in re.findall(r"[^\W\d_]+", block.body)[1:] if len(w) >= 4 and not w.isupper()]
        if len(words) >= 2 and all(w[0].isupper() for w in words):
            yield block, block.skip, len(block.raw)


def over_structuring(blocks):
    """A heading over a section of one or two sentences and nothing else."""
    heads = [i for i, block in enumerate(blocks) if block.heading]
    if len(heads) < 2:
        return
    for here, after in zip(heads, heads[1:] + [len(blocks)]):
        section = blocks[here + 1 : after]
        if any(b.item or b.table for b in section):
            continue
        # Code is part of a section's content, though it is hidden from the patterns.
        following = blocks[after].start if after < len(blocks) else None
        if blocks[here].has_code_before(following):
            continue
        if 1 <= len(sentences(" ".join(b.body for b in section))) <= 2:
            yield blocks[here], blocks[here].skip, len(blocks[here].raw)


def emoji_decoration(blocks):
    for block in blocks:
        if block.heading:
            found = re.search(EMOJI, block.raw)
        elif block.item:
            found = re.compile(EMOJI).match(block.raw, block.skip)
        else:
            found = re.match(rf"\s*{EMOJI}", block.raw)
        if found:
            yield block, found.start(), found.end()


def mixed_quotes(blocks):
    """Curly and straight quotation marks, or apostrophes, in one piece."""
    for curly, straight in (("[\u201c\u201d\u201e]", '"'), ("\u2019", r"(?<=[^\W\d])'(?=[^\W\d])")):
        found = [
            [(b, m.start(), m.end()) for b in blocks for m in re.finditer(mark, b.raw)]
            for mark in (curly, straight)
        ]
        # Polish quotes close with U+201D and may legitimately sit beside an inch sign.
        if all(found):
            yield min(found, key=len)[0]


def many_dashes(blocks):
    """Three or more spaced dashes in one paragraph."""
    for block in blocks:
        found = list(re.finditer(r"(?<=\S) [\u2013\u2014] (?=\S)", block.body))
        if len(found) >= 3:
            yield block, block.skip + found[0].start(), block.skip + found[-1].end()


DETECTORS = {
    "@monotony": monotony,
    "@title-case": title_case,
    "@over-structuring": over_structuring,
    "@emoji": emoji_decoration,
    "@mixed-quotes": mixed_quotes,
    "@many-dashes": many_dashes,
}


def quote(raw, start, end):
    """The matched text, widened to the neighbouring words when it says too little."""
    if end - start < 4:
        start = re.compile(r"(?:[^\s\x00]+[ \t]*)?[^\s\x00]*$").search(raw, 0, start).start()
        end = re.compile(r"[^\s\x00]*(?:[ \t]*[^\s\x00]+)?").match(raw, end).end()
    return raw[start:end].strip()


def find(text, plain=False):
    """Return (line, strength, tell, quote), in reading order."""
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n"))
    original = text.split("\n")
    visible = hide_code_blocks(text)
    code_lines = [a.strip() != "" and b == "" for a, b in zip(original, visible.split("\n"))]
    visible = FRONT_MATTER.sub(hide_yaml_syntax, visible)
    for pattern in TARGETS:
        visible = pattern.sub(blank, visible)
    lines = visible.split("\n")

    blocks = [Block(lines, *span) for span in split_blocks(lines)]
    for block in blocks:
        block.raw = INLINE_CODE.sub(blank, block.raw)
        block.has_code_before = lambda following, at=block.start: any(code_lines[at:following])
        block.shown = block.raw  # what the patterns see, bare URLs included
        block.raw = BARE_URL.sub(blank, block.raw)
        block.body = block.raw[block.skip :]

    hits = {}
    for tell in TELLS:
        if tell.get("plain") and not plain:
            continue
        flags = 0 if tell.get("case") else re.I
        found = []
        for matcher in tell["match"]:
            if matcher in DETECTORS:
                found.extend(DETECTORS[matcher](blocks))
                continue
            regex = re.compile(matcher, flags)
            for block in blocks:
                whole = block.shown if tell.get("urls") else block.raw
                at = 0 if tell.get("raw") else block.skip
                found.extend((block, at + m.start(), at + m.end()) for m in regex.finditer(whole[at:]))
        for block, start, end in found:
            line = block.line_of(start)
            column = start - ([0] + block.ends)[line - 1 - block.start]
            source = original[block.start : block.start + len(block.ends)]
            hits[(line, column, tell["name"])] = (
                line,
                tell["strength"],
                tell["name"],
                quote(" ".join(source), start, end),
                block.passage,
            )

    weak = [hit[4] for hit in hits.values() if hit[1] == "S1"]
    return [
        hit[:4]
        for _, hit in sorted(hits.items())
        if hit[1] != "S1" or weak.count(hit[4]) > 1
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("files", nargs="*", help="drafts to read; - for standard input")
    parser.add_argument(
        "--plain",
        action="store_true",
        help="the destination does not render Markdown (an email, a form field)",
    )
    parser.add_argument("--list", action="store_true", help="print the tells this script looks for")
    args = parser.parse_args()

    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    if args.list:
        print("\n".join(dict.fromkeys(tell["name"] for tell in TELLS)))
        return 0
    if not args.files:
        parser.error("name a draft, or - for standard input")

    drafts = []
    for name in args.files:
        try:
            text = sys.stdin.read() if name == "-" else Path(name).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as error:
            print(f"cannot read {name}: {error}", file=sys.stderr)
            return 2
        drafts.append(("<stdin>" if name == "-" else name, text))

    total = 0
    for label, text in drafts:
        for line, strength, tell, said in find(text, args.plain):
            print(f'{label}:{line}: {tell} ({strength}): "{said}"')
            total += 1
    if not total:
        print("no pattern tells found")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
