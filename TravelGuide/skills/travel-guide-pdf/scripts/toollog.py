"""Tool-call log used to generate the PDF appendix.

Responsible for: appending one JSON line per real tool/skill call, reading the log back,
and summarising it per tool. Not responsible for deciding which tools are acceptable.
Key exports: append(), read(), summarize(), main() (CLI: `toollog.py add ...`).
Why: the appendix must reflect calls that really happened, so it is built from this log
and never from text written by the model.
"""
import argparse
import json
import sys
import time
from pathlib import Path

VALID_STATUS = ("ok", "failed")


def append(path, tool, purpose, status="ok"):
    """Append one entry. Raises ValueError on empty tool/purpose or bad status."""
    if not tool.strip() or not purpose.strip():
        raise ValueError("tool and purpose must be non-empty")
    if status not in VALID_STATUS:
        raise ValueError("status must be one of %s" % (VALID_STATUS,))
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": tool.strip(),
             "purpose": purpose.strip(), "status": status}
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read(path):
    """Return the entries. Raises FileNotFoundError if absent, ValueError on bad lines."""
    entries = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError("tool log line %d is not JSON: %s" % (n, exc))
        if not isinstance(e, dict) or not e.get("tool") or e.get("status") not in VALID_STATUS:
            raise ValueError("tool log line %d lacks tool/status" % n)
        entries.append(e)
    return entries


def summarize(entries):
    """Group by tool, keeping first-seen order: [{tool,count,ok,purpose}]."""
    out = {}
    for e in entries:
        row = out.setdefault(e["tool"], {"tool": e["tool"], "count": 0, "ok": 0,
                                         "purpose": e.get("purpose", "")})
        row["count"] += 1
        row["ok"] += 1 if e["status"] == "ok" else 0
    return list(out.values())


def evidence_calls_ok(summary):
    """Number of successful web_search / web_fetch calls (the evidence behind facts)."""
    return sum(r["ok"] for r in summary if r["tool"] in ("web_search", "web_fetch"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Record a real tool/skill call for the appendix")
    sub = ap.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add")
    add.add_argument("--log", required=True)
    add.add_argument("--tool", required=True)
    add.add_argument("--purpose", required=True)
    add.add_argument("--status", default="ok", choices=VALID_STATUS)
    a = ap.parse_args(argv)
    try:
        append(a.log, a.tool, a.purpose, a.status)
    except ValueError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
