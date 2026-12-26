#!/usr/bin/env python3
"""Run the page against a fake store with slow echoes, in headless Chrome. Exits non-zero on a failure.

Run it after changing page.js, template.html or build.py. Set CHROME if Chrome isn't in a usual place.

In a macOS command sandbox, full Chrome can't start. Playwright's headless shell can, so it is tried first:
`npx playwright install chromium-headless-shell` installs it.
"""

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import build  # noqa: E402

HEADLESS_SHELLS = sorted(
    (Path.home() / "Library/Caches/ms-playwright").glob("chromium_headless_shell-*/*/chrome-headless-shell"),
    key=lambda path: int(path.parts[-3].rsplit("-", 1)[1]),
    reverse=True,
)

CHROME_PATHS = [
    *HEADLESS_SHELLS,
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
]


def launch_command():
    chrome = find_chrome()
    # The macOS sandbox refuses the Mach port that Chrome's child processes connect through.
    single = sys.platform == "darwin" and Path(chrome).name == "chrome-headless-shell"
    return [chrome, *(["--single-process"] if single else [])]


def find_chrome():
    for path in [os.environ.get("CHROME"), *CHROME_PATHS]:
        if path and Path(path).exists():
            return path
    sys.exit("run.py: Chrome not found. Set CHROME to its path.")


def run_page(page, scenario="scenario.js", setup=""):
    wrapped = (
        '<!doctype html><html><head><meta charset="utf-8"></head><body><script>'
        + setup
        + (HERE / "stub.js").read_text(encoding="utf8")
        + "</script>"
        + page
        + "<script>"
        + (HERE / scenario).read_text(encoding="utf8")
        + "</script></body></html>"
    )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.html"
        path.write_text(wrapped, encoding="utf8")
        dom = subprocess.run(
            [
                *launch_command(),
                "--headless=new",
                "--disable-gpu",
                f"--user-data-dir={tmp}/profile",
                "--virtual-time-budget=13000",
                "--dump-dom",
                path.as_uri(),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        ).stdout
    found = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
    if not found:
        sys.exit("run.py: the scenario produced no result; the page likely threw an error.")
    return json.loads(html.unescape(found[1]))


def cli(script, *args, env=None):
    return subprocess.run(
        [sys.executable, str(ROOT / script), *map(str, args)],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})},
    )


def script_checks():
    """build.py and tally.py, driven through their command lines."""
    checks = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        page, rows = tmp / "page.html", tmp / "page.html.rows.json"
        built = cli("build.py", HERE / "rows.json", page)
        index = json.loads(rows.read_text(encoding="utf8"))
        ids = list(index)
        first = index[ids[0]]
        checks["index: context, tags and order"] = (
            (first.get("context"), first.get("tags"), [r.get("order") for r in index.values()]),
            (
                [{"label": "Problem", "text": "Oblicz: 4 : ⅗"}, {"label": "Student", "text": "2⅖"}],
                ["Same message as 2 other sentences"],
                [1, 2, 3, 4, 5, 6, 7, 8],
            ),
        )
        checks["build: warns about a temporary directory"] = ("temporary directory" in built.stderr, True)
        with tempfile.TemporaryDirectory(dir=HERE) as kept, tempfile.TemporaryDirectory() as other:
            quiet = cli("build.py", HERE / "rows.json", Path(kept) / "page.html", env={"TMPDIR": other})
        checks["build: no warning elsewhere"] = ((quiet.returncode, quiet.stderr), (0, ""))
        checks["build: page is a whole HTML document"] = (page.read_text(encoding="utf8")[:15], "<!DOCTYPE html>")

        def save(name, content):
            path = tmp / name
            path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf8")
            return path

        def tally(flags, approvals, source=("--rows", rows)):
            return cli("tally.py", *source, "--flags", *flags, "--approvals", *approvals)

        none = save("none.json", [])
        empty = tally([none], [save("nothing.json", "")])
        checks["tally: empty verdicts leave every row untouched"] = (
            (empty.returncode, empty.stdout.split("\n")[0]),
            (0, "8 rows: 0 approved, 0 picked, 0 flagged, 8 untouched, 0 conflicting"),
        )

        flags = save("flags.json", [
            {"id": ids[1], "data": {"note": "old flag, no timestamp"}, "version": 1},
            {"id": ids[2], "data": {"note": "", "at": "2026-01-02T03:04:05.000Z"}},
            {"id": ids[3], "data": {"note": "still wrong", "at": "2026-01-02T00:00:00.000Z"}},
            {"id": "gone000000", "data": {"note": "stale"}},
        ])
        # Two pages of one collection, one as a list and one as JSON lines.
        approvals = save("approvals-1.json", {"docs": [
            {"id": ids[0], "data": {"version": "New", "at": "2026-01-01T00:00:00.000Z"}},
            {"id": ids[3], "data": {"version": "New"}},
            {"id": ids[4], "data": {"version": "B"}},
        ]})
        more = save("approvals-2.jsonl", "".join(json.dumps(d) + "\n" for d in [
            {"id": ids[5], "data": {"version": "A"}},
            {"id": ids[5], "data": {"version": "C"}},
            {"id": ids[0], "data": {"version": "New"}},
        ]))
        from_rows = tally([flags], [approvals, more])
        from_page = tally([flags], [approvals, more], ("--page", page))
        out = from_rows.stdout
        sections = {block.split("\n")[0]: block for block in out.split("\n\n")}
        has = lambda section, *parts: all(p in sections.get(section, "") for p in parts)
        checks["tally: page and rows file give the same result"] = (
            (from_page.returncode, from_page.stdout), (0, out))
        checks["tally: counts"] = (
            out.split("\n")[0], "8 rows: 1 approved, 1 picked, 2 flagged, 2 untouched, 2 conflicting")
        checks["tally: a flag without a timestamp loads"] = (has("Flagged:", ids[1], "old flag, no timestamp"), True)
        checks["tally: a flag with no note says so"] = (has("Flagged:", ids[2], "no note", "2026-01-02T03:04:05.000Z"), True)
        checks["tally: approved and flagged is a conflict, both shown"] = (
            has("Conflicting:", ids[3], 'approved "New"', 'flagged "still wrong"'), True)
        checks["tally: two picks are a conflict, both shown"] = (
            has("Conflicting:", ids[5], 'picked "A"', 'picked "C"'), True)
        checks["tally: unknown rows are reported"] = (has("Verdicts for rows that don't exist:", "gone000000", "stale"), True)
        checks["tally: untouched rows are named"] = (has("Untouched:", ids[6], ids[7], "Placeholder row J"), True)
        checks["tally: counts by group and tag"] = (
            (has("By group:", "Sample review / Approve rows: 1 approved, 0 picked, 2 flagged, 0 untouched, 0 conflicting"),
             has("By tag:", "Same message as 2 other sentences: 1 approved")),
            (True, True))
        bad = tally([save("bad.json", "Saved 3 documents")], [none])
        checks["tally: an unreadable verdict file fails"] = ((bad.returncode != 0, bad.stdout), (True, ""))
        missing = cli("tally.py", "--rows", rows, "--flags", none)
        checks["tally: both collections are required"] = (missing.returncode != 0, True)
    return checks


def approve_all_checks(page, index):
    legacy = list(index)[1]
    setup = (
        f"window.__seed = {{flags: {{'{legacy}': {{note: 'old note'}}}}}};"
        "window.__cached = ['flags', 'approvals'];"
    )
    log = run_page(page, "approve_all.js", setup)
    return {
        "approve all: off until the saved answers have loaded": (log["disabledOnCache"], True),
        "a flag saved without a timestamp still loads": (log["legacy"], {"button": "Flagged", "note": "old note"}),
        "approve all: the first press asks": ((log["armed"], log["approvedWhileArmed"]), ("Approve 3 rows?", 0)),
        "approve all: flagged and choose rows are left alone": ((log["approved"], log["flagged"]), ([3], [1, 2, 7])),
        "approve all: approves the judged version": (log["versions"], ["New"]),
        "approve all: counts": (log["counts"], ["1", "3", "4"]),
        "approve all: a row unpicked during the run stays unpicked": (log["unpickedLeft"], True),
        "approve all: off when nothing is left": (log["after"], {"label": "Approve all remaining", "disabled": True}),
        "approve all: one write at a time per doc": (log["overlaps"], 0),
        "a flag carries a timestamp": (bool(re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:.]+Z", log["flagAt"] or "")), True),
    }


def main():
    data = json.loads((HERE / "rows.json").read_text(encoding="utf8"))
    page, index = build.build(data)
    log = run_page(page)
    expected = {
        "A: note typed then clicked away is stored": (log["A"].get("stored"), "note A"),
        "A: note stays on screen": (log["A"].get("shown"), "note A"),
        "A: flag doc carries the row's text": (log["flagDoc"]["text"], "Tu trzeba pomnożyć, a nie dodać."),
        "B: Flagged asks before dropping a note": (log["B_armed"], "Remove flag and note?"),
        "B: note survives": ((log["B"].get("stored"), log["B"].get("shown"), log["B"].get("hidden")), ("note B", "note B", False)),
        "C: approve shows Approved": (log["C_label"], "Approved"),
        "C: flag replaces approval": ((log["C"].get("approved"), log["C"].get("flagged")), (False, True)),
        "D: Approve asks before dropping a note": (log["D_armed"], "Approve and drop note?"),
        "D: second press approves": ((log["D"].get("approved"), log["D"].get("flagged")), (True, False)),
        "E: latest pick wins": ((log["E"].get("version"), log["E"].get("cls")), ("B", "B")),
        "E: stored text is the picked version": (log["E"].get("text"), "Najpierw sprowadź ułamki do wspólnego mianownika."),
        "E: button shows the pick": (log["E_label"], "Picked B"),
        "F: Pick asks before dropping a note": (log["F_armed"], "Pick B and drop note?"),
        "F: second press picks": ((log["F"].get("version"), log["F"].get("flagged")), ("B", False)),
        "H: pressing the pick again clears it": ((log["H"].get("approved"), log["H"].get("label")), (False, "Pick A")),
        "hide: flagged row stays right after Flag": (log["J_afterFlag"], True),
        "hide: flagged row stays while typing": (log["J_typing"], True),
        "hide: flagged row goes once focus leaves and the note saves": (log["hide"]["J"], False),
        "hide: flagged row with a note goes": (log["hide"]["A_note"], False),
        "hide: flagged row with no note goes": (log["hide"]["C_noNote"], False),
        "hide: approved and picked rows go": ((log["hide"]["D_approved"], log["hide"]["E_picked"]), (False, False)),
        "hide: untouched row stays": (log["hide"]["H_untouched"], True),
        "hide: a section with only finished rows goes": ((log["hide"]["firstSection"], log["hide"]["secondSection"]), (False, True)),
        "locked row has no buttons": (log["lockedButtons"], 0),
        "counts: done, flagged, left": (log["counts"], ["3", "4", "1"]),
        "one write at a time per doc": (log["overlaps"], 0),
        "index skips the locked row": (len(index), 8),
    }
    expected.update(approve_all_checks(page, index))
    expected.update(script_checks())
    failures = 0
    for name, (actual, want) in expected.items():
        if actual != want:
            failures += 1
            print(f"FAIL {name}: got {actual!r}, want {want!r}")
    print(f"{len(expected) - failures} of {len(expected)} checks passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
