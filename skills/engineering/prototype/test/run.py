#!/usr/bin/env python3
"""Drive screenshot.py through its command line against a fake Chrome."""

import base64
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "screenshot.py"
failures = []

# Speaks the DevTools pipe: commands on fd 3, replies and events on fd 4.
FAKE_CHROME = """
import base64, json, os, sys

scenario = json.loads(os.environ.get("FAKE_SCENARIO", "{}"))
log = open(os.environ["FAKE_LOG"], "a")
log.write(json.dumps({"argv": sys.argv}) + "\\n")
log.flush()
if scenario.get("crash"):
    sys.exit(scenario["crash"])
tabs, buffer = {}, b""


def send(message):
    os.write(4, json.dumps(message).encode() + b"\\0")


while True:
    chunk = os.read(3, 65536)
    if not chunk:
        break
    buffer += chunk
    while b"\\0" in buffer:
        raw, buffer = buffer.split(b"\\0", 1)
        message = json.loads(raw)
        method, params = message["method"], message.get("params", {})
        session = message.get("sessionId")
        log.write(json.dumps(message) + "\\n")
        log.flush()
        result, events = {}, []
        tab = tabs.setdefault(session, {})
        page = next((v for k, v in scenario.get("pages", {}).items() if k in tab.get("url", "")), {})
        if method == "Target.createTarget":
            result = {"targetId": "t%d" % message["id"]}
        elif method == "Target.attachToTarget":
            result = {"sessionId": "s-" + params["targetId"]}
        elif method == "Emulation.setDeviceMetricsOverride":
            tab["width"] = params["width"]
        elif method == "Emulation.setEmulatedMedia":
            tab["theme"] = params["features"][0]["value"]
        elif method == "Page.navigate":
            tab["url"] = params["url"]
            page = next((v for k, v in scenario.get("pages", {}).items() if k in params["url"]), {})
            result = {"frameId": "f"}
            if "fail" in page:
                result["errorText"] = page["fail"]
            loaded = [] if page.get("hang") else [{"method": "Page.loadEventFired", "params": {}}]
            events = page.get("events", []) + loaded
        elif method == "Page.getLayoutMetrics":
            result = {"cssContentSize": {"width": page.get("width", tab.get("width")), "height": 1000}}
        elif method == "Page.captureScreenshot":
            shot = "PNG %s %s %s" % (tab.get("url"), tab.get("width"), tab.get("theme"))
            result = {"data": base64.b64encode(shot.encode()).decode()}
        for event in events:
            send(dict(event, sessionId=session))
        send({"id": message["id"], "result": result, **({"sessionId": session} if session else {})})
"""


def fake_executable(path):
    """Write the fake Chrome at a path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n{FAKE_CHROME}")
    path.chmod(0o755)


def fake_chrome(root, scenario=None):
    """Put a fake google-chrome on PATH and return the environment that uses it."""
    bin_dir = root / "bin"
    fake_executable(bin_dir / "google-chrome")
    return {
        # Keeps a headless shell installed on this machine out of the tests.
        "HOME": str(root / "home"),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "CHROME": "",
        "FAKE_LOG": str(root / "chrome.log"),
        "FAKE_SCENARIO": json.dumps(scenario or {}),
    }


def commands(root, method):
    """Return the params of every command of one method the fake received."""
    lines = (root / "chrome.log").read_text().splitlines()
    return [c.get("params", {}) for c in map(json.loads, lines) if c.get("method") == method]


def check(name, condition, detail=""):
    """Record and print one assertion."""
    print(("ok   " if condition else "FAIL ") + name)
    if not condition:
        failures.append(name)
        print("     " + str(detail).replace("\n", "\n     "))


def shoot(cwd, args, env=None):
    """Run the screenshot tool as an agent would."""
    full = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd, env=full, capture_output=True, text=True, timeout=60,
    )


def test_missing_chrome(root):
    """A machine without Chrome is told what to install or set."""
    run = shoot(root, ["http://localhost:3000"], {"CHROME": str(root / "nowhere")})
    check("missing Chrome exits 3", run.returncode == 3, run)
    check("missing Chrome is named clearly",
          "Chrome not found" in run.stderr and "CHROME" in run.stderr, run.stderr)
    check("missing Chrome prints no traceback", "Traceback" not in run.stderr, run.stderr)


def test_captures_every_combination(root):
    """One command shoots each variant at each viewport and theme, then a contact sheet."""
    env = fake_chrome(root)
    run = shoot(root, ["http://localhost:3000/settings?tab=2", "--variants", "A,B", "--out", "shots"], env)
    check("a clean prototype exits 0", run.returncode == 0, run.stdout + run.stderr)
    for variant in "AB":
        for viewport, width in (("phone", 390), ("desktop", 1440)):
            for theme in ("light", "dark"):
                path = root / "shots" / f"{variant}-{viewport}-{theme}.png"
                shot = path.read_bytes().decode() if path.exists() else "missing"
                check(f"{path.name} shows that variant, width and theme",
                      shot == f"PNG http://localhost:3000/settings?tab=2&variant={variant} {width} {theme}", shot)
    sheet = root / "shots" / "contact-sheet.png"
    check("a contact sheet is written and printed",
          sheet.exists() and str(sheet) in run.stdout, run.stdout)
    html = (root / "shots" / "contact-sheet.html")
    text = html.read_text() if html.exists() else ""
    check("the contact sheet lays out all eight shots", text.count("<img ") == 8, text)
    navigated = [c["url"] for c in commands(root, "Page.navigate")]
    check("the sheet itself is what Chrome photographed last",
          bool(navigated) and navigated[-1] == html.as_uri(), navigated)


def test_chosen_viewports_themes_and_a_file(root):
    """Without variants an HTML file is shot as it is, at the sizes asked for."""
    env = fake_chrome(root)
    (root / "demo.html").write_text("<p>demo</p>")
    run = shoot(root, ["demo.html", "--viewports", "800x600", "--themes", "light", "--out", "shots"], env)
    shot = root / "shots" / "page-800x600-light.png"
    content = shot.read_bytes().decode() if shot.exists() else run.stderr
    check("a file is shot as page-<viewport>-<theme>",
          content == f"PNG {(root / 'demo.html').as_uri()} 800 light", content)
    check("only what was asked for is shot",
          len(list((root / "shots").glob("*.png"))) == 2, run.stdout)


def test_default_output_is_outside_the_project(root):
    """Without --out the shots go to a new temporary folder, not into the repo."""
    env = fake_chrome(root)
    env["TMPDIR"] = str(root / "tmp")
    (root / "tmp").mkdir()
    (root / "project").mkdir()
    run = shoot(root / "project", ["http://localhost:3000"], env)
    check("nothing is written into the project", not list((root / "project").iterdir()), run.stdout)
    check("the shots land under the temporary folder",
          len(list((root / "tmp").glob("*/page-phone-light.png"))) == 1, run.stdout + run.stderr)


def test_reports_errors_and_overflow_per_variant(root):
    """Each variant gets its own list of console errors and sideways overflow."""
    events = [
        {"method": "Runtime.consoleAPICalled",
         "params": {"type": "error", "args": [{"type": "string", "value": "boom"}]}},
        {"method": "Runtime.consoleAPICalled",
         "params": {"type": "log", "args": [{"type": "string", "value": "just chatter"}]}},
        {"method": "Runtime.exceptionThrown",
         "params": {"exceptionDetails": {"text": "Uncaught",
                                         "exception": {"description": "TypeError: x is null"}}}},
        {"method": "Log.entryAdded",
         "params": {"entry": {"level": "error", "text": "404 (Not Found)", "url": "http://x/hero.png"}}},
        {"method": "Log.entryAdded",
         "params": {"entry": {"level": "error", "text": "404", "url": "http://x/favicon.ico"}}},
    ]
    env = fake_chrome(root, {"pages": {"variant=B": {"events": events, "width": 450}}})
    run = shoot(root, ["http://x", "--variants", "A,B", "--themes", "light", "--out", "shots"], env)
    check("problems exit 1", run.returncode == 1, run.stdout + run.stderr)
    out = run.stdout
    a, b = out.partition("\nA: ")[2].partition("\nB:")[0], out.partition("\nB:")[2]
    check("the clean variant is reported as clean", a.startswith("no console errors or overflow"), out)
    for line in ("console error: boom (phone light, desktop light)",
                 "console error: TypeError: x is null",
                 "console error: 404 (Not Found) http://x/hero.png",
                 "overflows sideways by 60px (phone light)"):
        check(f"B reports '{line}'", line in b, out)
    check("ordinary logs and the favicon are ignored",
          "chatter" not in out and "favicon" not in out, out)
    check("shots are still written", (root / "shots" / "contact-sheet.png").exists(), out)


def test_chrome_that_cannot_start(root):
    """A Chrome that quits at launch points at the sandbox."""
    env = fake_chrome(root, {"crash": 21})
    run = shoot(root, ["http://x", "--out", "shots"], env)
    check("a crash at launch exits 3", run.returncode == 3, run)
    check("the message says to run outside the sandbox",
          "outside" in run.stderr and "Traceback" not in run.stderr, run.stderr)


def test_page_that_never_loads(root):
    """A hanging request is reported as the page's problem, not as a missing Chrome."""
    env = fake_chrome(root, {"pages": {"x": {"hang": True}}})
    env["SCREENSHOT_TIMEOUT"] = "2"
    run = shoot(root, ["http://x", "--out", "shots"], env)
    check("a page that never loads exits 2 and says so",
          run.returncode == 2 and "did not finish loading" in run.stderr, run)


def test_server_not_running(root):
    """An unreachable prototype is not photographed as if it were the design."""
    env = fake_chrome(root, {"pages": {"x": {"fail": "net::ERR_CONNECTION_REFUSED"}}})
    run = shoot(root, ["http://x", "--out", "shots"], env)
    check("an unreachable page exits 2 with the reason",
          run.returncode == 2 and "ERR_CONNECTION_REFUSED" in run.stderr, run)
    check("no screenshot of the error page is left", not list((root / "shots").glob("*.png")), run.stdout)


def launched(root):
    """Return the command line the fake Chrome was started with."""
    return json.loads((root / "chrome.log").read_text().splitlines()[0])["argv"]


def test_headless_shell_is_preferred(root):
    """Playwright's headless shell, which starts in the macOS sandbox, wins over full Chrome."""
    env = fake_chrome(root)
    cache = root / "home" / "Library" / "Caches" / "ms-playwright"
    shells = [cache / f"chromium_headless_shell-{build}" / "mac" / "chrome-headless-shell"
              for build in (999, 1200)]
    for shell in shells:
        fake_executable(shell)
    run = shoot(root, ["http://x", "--out", "shots"], env)
    argv = launched(root)
    check("the newest headless shell is used", argv[0] == str(shells[1]), [argv, run.stderr])
    check("it gets --single-process on macOS only",
          ("--single-process" in argv) == (sys.platform == "darwin"), argv)


def test_full_chrome_is_the_fallback(root):
    """Without a headless shell the installed Chrome is used, with all its processes."""
    env = fake_chrome(root)
    run = shoot(root, ["http://x", "--out", "shots"], env)
    argv = launched(root)
    check("full Chrome is used", argv[0] == str(root / "bin" / "google-chrome"), [argv, run.stderr])
    check("full Chrome is not single-process", "--single-process" not in argv, argv)


def test_bad_input(root):
    """A missing file or an unknown viewport or theme is a usage error."""
    env = fake_chrome(root)
    for name, args, word in (
        ("missing file", ["nope.html"], "nope.html"),
        ("unknown viewport", ["http://x", "--viewports", "watch"], "watch"),
        ("unknown theme", ["http://x", "--themes", "sepia"], "sepia"),
    ):
        run = shoot(root, args, env)
        check(f"{name} exits 2 and names it",
              run.returncode == 2 and word in run.stderr and "Traceback" not in run.stderr, run)


def main():
    """Run every test in its own temporary folder."""
    for test in [v for k, v in globals().items() if k.startswith("test_")]:
        with tempfile.TemporaryDirectory() as tmp:
            test(Path(tmp).resolve())
    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
