#!/usr/bin/env python3
"""Screenshot every variant of a prototype in headless Chrome."""

import argparse
import base64
import html
import json
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

PROBLEMS = 1
USAGE = 2
NO_CHROME = 3

PATH_NAMES = ("google-chrome", "google-chrome-stable", "chrome", "chromium", "chromium-browser")
MAC_APPS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)
# name: (width, height, emulate a touch device)
VIEWPORTS = {"phone": (390, 844, True), "desktop": (1440, 900, False)}
THEMES = ("light", "dark")
TIMEOUT = float(os.environ.get("SCREENSHOT_TIMEOUT") or 30)
MAX_HEIGHT = 10000


class Failure(Exception):
    """A reason to stop, with the exit code that goes with it."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def headless_shells():
    """Return Playwright's headless shells, newest build first."""
    cache = Path.home() / "Library/Caches/ms-playwright"
    found = cache.glob("chromium_headless_shell-*/*/chrome-headless-shell")
    return sorted(found, key=lambda p: int(p.parts[-3].rsplit("-", 1)[1]), reverse=True)


def find_chrome():
    """Return a Chrome: $CHROME, then a headless shell, then PATH, then the usual macOS places."""
    named = os.environ.get("CHROME")
    if named:
        found = shutil.which(named)
    else:
        # The headless shell comes first: full Chrome cannot start in the macOS sandbox.
        candidates = [shutil.which(p) for p in headless_shells()]
        candidates += [shutil.which(n) for n in PATH_NAMES]
        candidates += [shutil.which(os.path.expanduser(p)) for p in MAC_APPS]
        found = next((c for c in candidates if c), None)
    if not found:
        raise Failure(NO_CHROME, "Chrome not found" + (f" at {named}" if named else "") +
                      ". Install Google Chrome, or set CHROME to the path of its executable.")
    return found


class Chrome:
    """A headless Chrome driven over its DevTools pipe."""

    def __init__(self, executable, profile):
        self.log = Path(profile) / "chrome-stderr.log"
        # The macOS sandbox refuses the Mach port that Chrome's child processes connect through.
        single = sys.platform == "darwin" and Path(executable).name == "chrome-headless-shell"
        # The pipe flag reads fd 3 and writes fd 4; the shell moves our two pipes there.
        with self.log.open("wb") as log:
            self.process = subprocess.Popen(
                ["/bin/sh", "-c", 'exec "$0" "$@" 3<&0 4>&1 </dev/null 1>&2', executable,
                 "--headless=new", "--remote-debugging-pipe", f"--user-data-dir={profile}/profile",
                 "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                 "--hide-scrollbars", *(["--single-process"] if single else [])],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, bufsize=0,
            )
        self.buffer = b""
        self.last_id = 0
        self.events = []

    def receive(self, deadline):
        """Return the next message from Chrome."""
        while b"\0" not in self.buffer:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.process.stdout], [], [], left)[0]:
                raise Failure(NO_CHROME, f"Chrome did not answer within {TIMEOUT} seconds.")
            chunk = os.read(self.process.stdout.fileno(), 1 << 20)
            if not chunk:
                raise self.died()
            self.buffer += chunk
        raw, self.buffer = self.buffer.split(b"\0", 1)
        return json.loads(raw)

    def died(self):
        """Describe a Chrome that stopped talking."""
        tail = "\n".join(self.log.read_text(errors="replace").splitlines()[-5:])
        return Failure(NO_CHROME, "Chrome could not start, or quit while running. Full Chrome cannot "
                       "start inside an agent's sandbox: run `npx playwright install "
                       "chromium-headless-shell`, or run the same command outside the sandbox.\n" + tail)

    def call(self, method, params=None, session=None):
        """Send one command and return its result, keeping the events that arrive meanwhile."""
        self.last_id += 1
        message = {"id": self.last_id, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        try:
            self.process.stdin.write(json.dumps(message).encode() + b"\0")
        except BrokenPipeError:
            raise self.died()
        deadline = time.monotonic() + TIMEOUT
        while True:
            reply = self.receive(deadline)
            if reply.get("id") == self.last_id:
                if "error" in reply:
                    raise Failure(PROBLEMS, f"Chrome refused {method}: {reply['error'].get('message')}")
                return reply.get("result", {})
            self.events.append(reply)

    def wait_for(self, method, session):
        """Block until one page sends an event."""
        deadline = time.monotonic() + TIMEOUT
        while not any(e.get("method") == method and e.get("sessionId") == session for e in self.events):
            self.events.append(self.receive(deadline))

    def close(self):
        """Stop Chrome."""
        self.process.kill()
        self.process.wait()


def console_error(event):
    """Return the text of an event that is a console error, else None."""
    method, params = event.get("method"), event.get("params", {})
    if method == "Runtime.consoleAPICalled" and params["type"] in ("error", "assert"):
        return " ".join(str(a.get("value", a.get("description", ""))) for a in params["args"])
    if method == "Runtime.exceptionThrown":
        details = params["exceptionDetails"]
        return details.get("exception", {}).get("description") or details["text"]
    if method == "Log.entryAdded" and params["entry"]["level"] == "error":
        entry = params["entry"]
        url = entry.get("url", "")
        # Every server without an icon logs this one, and it says nothing about the prototype.
        if not url.endswith("/favicon.ico"):
            return f"{entry['text']} {url}".strip()


def capture(chrome, url, viewport, theme, path, wait):
    """Screenshot a URL full-page in a fresh tab and return what is wrong with it."""
    width, height, mobile = viewport
    target = chrome.call("Target.createTarget", {"url": "about:blank"})["targetId"]
    session = chrome.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]

    def call(method, params=None):
        return chrome.call(method, params, session)

    for domain in ("Page", "Runtime", "Log"):
        call(f"{domain}.enable")
    call("Emulation.setDeviceMetricsOverride",
         {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": mobile})
    call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": theme}]})
    chrome.events.clear()
    error = call("Page.navigate", {"url": url}).get("errorText")
    if error:
        raise Failure(USAGE, f"Could not load {url}: {error}. Is the prototype running?")
    try:
        chrome.wait_for("Page.loadEventFired", session)
    except Failure as failure:
        if chrome.process.poll() is not None:
            raise
        raise Failure(USAGE, f"{url} did not finish loading within {TIMEOUT:g} seconds: a request "
                      "is probably hanging. Check the prototype's server.") from failure
    # Frameworks render after load. The switcher and tuner are not part of the design.
    call("Runtime.evaluate", {"awaitPromise": True, "expression":
         "document.fonts.ready.then(() => new Promise(done => setTimeout(() => {"
         "document.querySelectorAll('[data-prototype-chrome]').forEach(e => e.style.display = 'none');"
         f"done();}}, {int(wait * 1000)})))"})
    size = call("Page.getLayoutMetrics")["cssContentSize"]
    clip = {"x": 0, "y": 0, "scale": 1, "width": max(width, size["width"]),
            "height": min(max(height, size["height"]), MAX_HEIGHT)}
    shot = call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True, "clip": clip})
    path.write_bytes(base64.b64decode(shot["data"]))
    errors = [console_error(e) for e in chrome.events if e.get("sessionId") == session]
    # A stack trace's first line names the error; the rest drowns the report.
    problems = [f"console error: {text.splitlines()[0]}" for text in errors if text]
    if size["width"] > width:
        problems.append(f"overflows sideways by {round(size['width'] - width)}px")
    chrome.call("Target.closeTarget", {"targetId": target})
    return list(dict.fromkeys(problems))


def contact_sheet(chrome, shots, viewports, themes, out):
    """Lay every shot out on one page, one row per variant, and photograph it."""
    widths = {name: 260 if size[2] else 520 for name, size in viewports.items()}
    total = sum(widths.values()) * len(themes) + 24 * (len(viewports) * len(themes) + 1)
    rows = {}
    for variant, viewport, theme, path in shots:
        rows.setdefault(variant, []).append(
            f'<figure style="width:{widths[viewport]}px"><figcaption>{viewport}, {theme}</figcaption>'
            f'<img src="{html.escape(path.name)}"></figure>')
    sheet = out / "contact-sheet.html"
    sheet.write_text(
        '<!doctype html><meta charset="utf-8"><style>'
        "body{margin:0;padding:12px;background:#777;font:14px system-ui,sans-serif}"
        "h2{margin:12px}div{display:flex;gap:24px;align-items:flex-start;padding:0 12px}"
        "figure{margin:0;flex:none}img{width:100%;display:block}</style>" +
        "".join(f"<h2>{html.escape(v)}</h2><div>{''.join(cells)}</div>" for v, cells in rows.items()))
    png = out / "contact-sheet.png"
    capture(chrome, sheet.as_uri(), (total, 600, False), "light", png, 0)
    return png


def resolve_target(target):
    """Turn a URL or an HTML file into a URL."""
    if re.match(r"(https?|file|data):", target):
        return target
    path = Path(target)
    if not path.is_file():
        raise Failure(USAGE, f"No such file: {target}. Pass a URL with its http:// or an HTML file.")
    return path.resolve().as_uri()


def with_variant(url, variant):
    """Return the URL with ?variant= set."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "variant"]
    return urlunsplit(parts._replace(query=urlencode(query + [("variant", variant)])))


def comma_list(text):
    """Split a comma-separated argument."""
    return [item.strip() for item in text.split(",") if item.strip()]


def viewport_of(name):
    """Return the size behind a preset name or a WIDTHxHEIGHT."""
    if name in VIEWPORTS:
        return VIEWPORTS[name]
    size = re.fullmatch(r"(\d+)x(\d+)", name)
    if not size:
        raise Failure(USAGE, f"Unknown viewport {name!r}. Use phone, desktop or WIDTHxHEIGHT.")
    width, height = int(size[1]), int(size[2])
    return (width, height, width < 600)


def main(argv=None):
    """Parse the command line, shoot every combination and report."""
    parser = argparse.ArgumentParser(prog="screenshot.py", description=__doc__)
    parser.add_argument("target", help="URL of the running prototype, or an HTML file")
    parser.add_argument("--variants", type=comma_list, default=[], help="?variant= keys, e.g. A,B,C")
    parser.add_argument("--viewports", type=comma_list, default=list(VIEWPORTS),
                        help="phone, desktop or WIDTHxHEIGHT (default: phone,desktop)")
    parser.add_argument("--themes", type=comma_list, default=list(THEMES),
                        help="prefers-color-scheme values (default: light,dark)")
    parser.add_argument("--out", help="folder for the images (default: a new temporary folder)")
    parser.add_argument("--wait", type=float, default=1.0, help="seconds to wait after load (default: 1)")
    args = parser.parse_args(argv)

    viewports = {name: viewport_of(name) for name in args.viewports}
    for theme in args.themes:
        if theme not in THEMES:
            raise Failure(USAGE, f"Unknown theme {theme!r}. Use light or dark.")
    url = resolve_target(args.target)
    executable = find_chrome()
    out = Path(args.out or tempfile.mkdtemp(prefix="prototype-shots-")).resolve()
    out.mkdir(parents=True, exist_ok=True)

    shots, report = [], {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        chrome = Chrome(executable, profile)
        try:
            for variant in args.variants or [None]:
                label = variant or "page"
                page_url = with_variant(url, variant) if variant else url
                for viewport, size in viewports.items():
                    for theme in args.themes:
                        name = re.sub(r"[^\w.-]+", "-", f"{label}-{viewport}-{theme}")
                        path = out / f"{name}.png"
                        for problem in capture(chrome, page_url, size, theme, path, args.wait):
                            report.setdefault(label, {}).setdefault(problem, []).append(f"{viewport} {theme}")
                        shots.append((label, viewport, theme, path))
                        print(path)
            print(f"Contact sheet: {contact_sheet(chrome, shots, viewports, args.themes, out)}")
        finally:
            chrome.close()

    print()
    for label in dict.fromkeys(shot[0] for shot in shots):
        if label not in report:
            print(f"{label}: no console errors or overflow")
            continue
        print(f"{label}:")
        for problem, where in report[label].items():
            print(f"  {problem} ({', '.join(where)})")
    return PROBLEMS if report else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Failure as failure:
        print(failure, file=sys.stderr)
        sys.exit(failure.code)
