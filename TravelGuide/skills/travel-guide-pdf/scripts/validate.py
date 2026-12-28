"""Content validation for the travel guide (content.json).

Responsible for: structure, counts, length limits, placeholder detection, budget sanity,
and the evidence rule. Not responsible for factual truth (that is the model's research job)
or for layout overflow (render stage).
Key export: validate_content(content, tool_summary) -> list[str] of readable errors.
Why length limits: they keep the 3-page layout feasible, so the model trims text itself
instead of the renderer silently shrinking fonts below a readable size.
"""
import re

PERIODS = ("上午", "下午", "晚上")
FLAGS = (None, "confirm", "verify")
TIME_RE = re.compile(r"^\d{2}:\d{2}-\d{2}:\d{2}$")
PLACEHOLDER_RE = re.compile(r"(?i)(x{2,}|tbd|todo|lorem|某某|待定)")
MIN_TEXT_CHARS = 4  # shorter than this cannot be a concrete statement


def _text(errs, path, v, max_len, min_len=MIN_TEXT_CHARS):
    if not isinstance(v, str) or not v.strip():
        errs.append("%s: must be a non-empty string" % path)
        return
    if len(v) > max_len:
        errs.append("%s: %d chars, limit %d, shorten it" % (path, len(v), max_len))
    if len(v.strip()) < min_len:
        errs.append("%s: too short to be a concrete statement" % path)
    if PLACEHOLDER_RE.search(v):
        errs.append("%s: contains a placeholder word" % path)


def _list(errs, path, v, lo, hi):
    if not isinstance(v, list) or not (lo <= len(v) <= hi):
        errs.append("%s: need a list of %d-%d items" % (path, lo, hi))
        return []
    return v


def _obj(errs, path, v):
    if not isinstance(v, dict):
        errs.append("%s: must be an object" % path)
        return {}
    return v


def _check_days(errs, days):
    days = _list(errs, "days", days, 3, 3)
    for i, d in enumerate(days):
        d = _obj(errs, "days[%d]" % i, d)
        if d.get("day") != i + 1:
            errs.append("days[%d].day: must be %d" % (i, i + 1))
        _text(errs, "days[%d].theme" % i, d.get("theme"), 16)
        _text(errs, "days[%d].day_transport" % i, d.get("day_transport"), 60)
        slots = _list(errs, "days[%d].slots" % i, d.get("slots"), 3, 3)
        for j, s in enumerate(slots):
            p = "days[%d].slots[%d]" % (i, j)
            s = _obj(errs, p, s)
            if s.get("period") != PERIODS[j]:
                errs.append("%s.period: must be %s" % (p, PERIODS[j]))
            if not TIME_RE.match(str(s.get("time", ""))):
                errs.append("%s.time: use HH:MM-HH:MM" % p)
            _text(errs, p + ".title", s.get("title"), 22)
            _text(errs, p + ".detail", s.get("detail"), 64)
            if s.get("transport") is not None:
                _text(errs, p + ".transport", s.get("transport"), 30)
            if s.get("flag") not in FLAGS:
                errs.append("%s.flag: must be null, confirm or verify" % p)


def _check_budget(errs, b):
    b = _obj(errs, "budget", b)
    _text(errs, "budget.basis", b.get("basis"), 40)
    for i, it in enumerate(_list(errs, "budget.items", b.get("items"), 4, 7)):
        p = "budget.items[%d]" % i
        it = _obj(errs, p, it)
        _text(errs, p + ".name", it.get("name"), 12, 2)
        _text(errs, p + ".note", it.get("note"), 30)
        lo, hi = it.get("low"), it.get("high")
        ok = all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in (lo, hi))
        if not ok:
            errs.append("%s: low/high must be non-negative integers" % p)
        elif lo > hi:
            errs.append("%s: low (%d) is greater than high (%d)" % (p, lo, hi))


def _check_tables(errs, c):
    for i, it in enumerate(_list(errs, "confirm_items", c.get("confirm_items"), 3, 6)):
        it = _obj(errs, "confirm_items[%d]" % i, it)
        _text(errs, "confirm_items[%d].item" % i, it.get("item"), 16, 2)
        _text(errs, "confirm_items[%d].assumption" % i, it.get("assumption"), 40)
    for i, it in enumerate(_list(errs, "verify_items", c.get("verify_items"), 3, 7)):
        p = "verify_items[%d]" % i
        it = _obj(errs, p, it)
        _text(errs, p + ".item", it.get("item"), 24)
        _text(errs, p + ".why", it.get("why"), 40)
        _text(errs, p + ".source", it.get("source"), 30, 2)
    for i, it in enumerate(_list(errs, "lodging", c.get("lodging"), 2, 3)):
        p = "lodging[%d]" % i
        it = _obj(errs, p, it)
        for key, lim in (("area", 12), ("fit", 30), ("price_range", 20), ("pros", 30), ("cons", 30)):
            _text(errs, "%s.%s" % (p, key), it.get(key), lim, 2)
    sources = c.get("sources", [])
    for i, s in enumerate(_list(errs, "sources", sources, 0, 5)):
        s = _obj(errs, "sources[%d]" % i, s)
        _text(errs, "sources[%d].name" % i, s.get("name"), 20, 2)
        if not str(s.get("url", "")).startswith(("http://", "https://")):
            errs.append("sources[%d].url: must start with http(s)://" % i)


def validate_content(c, tool_summary):
    """Return a list of error strings; empty means valid."""
    errs = []
    if not isinstance(c, dict):
        return ["content: top level must be an object"]
    _text(errs, "city", c.get("city"), 12, 2)
    _text(errs, "title", c.get("title"), 20)
    _text(errs, "subtitle", c.get("subtitle"), 40)
    _text(errs, "overview", c.get("overview"), 100)
    meta = _obj(errs, "meta", c.get("meta"))
    for key in ("season", "travelers", "origin", "budget_level"):
        _text(errs, "meta." + key, meta.get(key), 16, 2)
    for i, h in enumerate(_list(errs, "highlights", c.get("highlights"), 3, 4)):
        _text(errs, "highlights[%d]" % i, h, 24, 2)
    t = _obj(errs, "transport", c.get("transport"))
    _text(errs, "transport.arrival", t.get("arrival"), 90)
    _text(errs, "transport.local", t.get("local"), 90)
    for i, tip in enumerate(_list(errs, "transport.tips", t.get("tips"), 2, 4)):
        _text(errs, "transport.tips[%d]" % i, tip, 40)
    _check_days(errs, c.get("days"))
    _check_budget(errs, c.get("budget"))
    _check_tables(errs, c)
    if not any(s.get("flag") for d in c.get("days", []) if isinstance(d, dict)
               for s in d.get("slots", []) if isinstance(s, dict)):
        errs.append("days: at least one slot must carry a confirm/verify flag")
    # Evidence rule: with no successful web_search/web_fetch, the PDF must say so.
    from toollog import evidence_calls_ok
    if evidence_calls_ok(tool_summary) == 0:
        _text(errs, "offline_notice", c.get("offline_notice"), 60)
    return errs
