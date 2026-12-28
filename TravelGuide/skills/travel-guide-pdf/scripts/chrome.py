"""Headless Chrome wrapper: measure page overflow and print HTML to PDF.

Responsible for: locating Chrome, running it with a timeout and a throw-away profile.
Not responsible for deciding what to do on overflow (build_guide.py).
Key exports: find_chrome(), measure(), print_pdf(), ChromeError.
Failure semantics: every failure raises ChromeError with a fix hint; nothing is guessed.
"""
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

CHROME_TIMEOUT_S = 60
CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)
COMMON = ("--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars")


class ChromeError(RuntimeError):
    pass


def find_chrome():
    env = os.environ.get("CHROME_PATH")
    if env:
        if Path(env).is_file():
            return env
        raise ChromeError("CHROME_PATH=%s does not exist; fix it or unset it" % env)
    for c in CANDIDATES:
        if Path(c).is_file():
            return c
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    raise ChromeError("Chrome not found. Install Google Chrome or set CHROME_PATH to its binary")


def _run(args):
    prof = tempfile.mkdtemp(prefix="tg-chrome-")
    try:
        cmd = [find_chrome(), *COMMON, "--user-data-dir=" + prof, *args]
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=CHROME_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            raise ChromeError("Chrome timed out after %d s" % CHROME_TIMEOUT_S)
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def measure(html_path):
    """Return [{over, fill}] per page body. over = overflowing px, fill = used ratio 0-1+."""
    r = _run(["--dump-dom", Path(html_path).resolve().as_uri()])
    m = re.search(r'data-measure="([^"]*)"', r.stdout)
    if r.returncode != 0 or not m:
        raise ChromeError("could not measure layout (exit %d): %s" % (r.returncode, r.stderr[-300:]))
    return json.loads(html.unescape(m.group(1)))


def print_pdf(html_path, pdf_path):
    """Print to pdf_path. Raises ChromeError if no PDF is produced."""
    out = Path(pdf_path)
    out.unlink(missing_ok=True)
    r = _run(["--no-pdf-header-footer", "--print-to-pdf=" + str(out), Path(html_path).resolve().as_uri()])
    if r.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
        raise ChromeError("PDF was not produced (exit %d): %s" % (r.returncode, r.stderr[-300:]))
