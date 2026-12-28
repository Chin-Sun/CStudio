#!/usr/bin/env python3
"""Single entry point: content.json + tool log -> checked 3-page PDF.

Responsible for: fixed stage order (load, validate, layout fit, print, check), exit codes,
and never leaving a half-valid PDF behind. Not responsible for researching or writing
content; the model does that and re-runs this script with a corrected content.json.
Usage: build_guide.py --content content.json --log toollog.jsonl --out artifacts/<city>
Exit codes: 0 ok | 2 bad input/validation | 3 does not fit 3 pages | 4 environment/Chrome | 5 PDF check failed
Why scale steps: the largest font that fits is used (no empty pages); the floor keeps text readable, beyond it the model must trim.
"""
import argparse
import datetime
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chrome  # noqa: E402
import render  # noqa: E402
import toollog  # noqa: E402
from check_pdf import check_pdf  # noqa: E402
from validate import validate_content  # noqa: E402

SCALES = (1.5, 1.45, 1.4, 1.35, 1.3, 1.24, 1.18, 1.12, 1.06, 1.0, 0.96, 0.92)  # largest that fits wins; 0.92 is the readable floor
MIN_FILL = 0.35             # a page body filled less than this reads as unfinished


def _fail(code, title, lines):
    print("FAIL[%d] %s" % (code, title), file=sys.stderr)
    for ln in lines:
        print("  - " + ln, file=sys.stderr)
    return code


def _fit(content, summary, date_str, html_path):
    """Return (scale, measure) for the largest scale that fits, else (None, last measure)."""
    last = None
    for s in SCALES:
        html_path.write_text(render.build_html(content, summary, date_str, s), encoding="utf-8")
        last = chrome.measure(html_path)
        if all(p["over"] <= 1 for p in last):
            return s, last
    return None, last


def run(args):
    try:
        content = json.loads(Path(args.content).read_text(encoding="utf-8"))
        entries = toollog.read(args.log)
    except (OSError, ValueError) as exc:
        return _fail(2, "cannot read input", [str(exc)])
    summary = toollog.summarize(entries)
    errs = validate_content(content, summary)
    if errs:
        return _fail(2, "content validation failed (fix content.json and re-run)", errs)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    date_str = args.date or datetime.date.today().isoformat()
    full_summary = render.with_build_tools(summary)
    html_path, pdf_path = out / "guide.html", out / "guide.pdf"
    tmp_pdf = out / "guide.tmp.pdf"
    try:
        scale, meas = _fit(content, full_summary, date_str, html_path)
        if scale is None:
            over = ["page %d overflows by %d px" % (i, p["over"]) for i, p in enumerate(meas, 1) if p["over"] > 1]
            return _fail(3, "content does not fit 3 pages at the minimum font scale; shorten these pages", over)
        thin = ["page %d is only %.0f%% full" % (i, p["fill"] * 100) for i, p in enumerate(meas, 1) if p["fill"] < MIN_FILL]
        if thin:
            return _fail(3, "pages are too empty; add concrete content", thin)
        chrome.print_pdf(html_path, tmp_pdf)
    except chrome.ChromeError as exc:
        tmp_pdf.unlink(missing_ok=True)
        return _fail(4, "Chrome/environment problem", [str(exc)])
    problems = check_pdf(tmp_pdf, content["city"])
    if problems:
        tmp_pdf.unlink(missing_ok=True)
        pdf_path.unlink(missing_ok=True)
        return _fail(5, "PDF check failed, no PDF delivered", problems)
    shutil.move(str(tmp_pdf), str(pdf_path))
    print(json.dumps({"pdf": str(pdf_path), "pages": 3, "font_scale": scale,
                      "page_fill": [round(p["fill"], 2) for p in meas]}, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--content", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--date", help="override generated-on date (YYYY-MM-DD), for tests")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
