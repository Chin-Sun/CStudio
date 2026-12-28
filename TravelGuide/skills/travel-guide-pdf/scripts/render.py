"""Build the 3-page guide HTML from validated content.

Responsible for: HTML-escaping every value, computing budget totals, filling the template
in a single pass, building the appendix from the real tool log. Not responsible for
running Chrome (chrome.py) or validating content (validate.py).
Key exports: build_html(content, tool_summary, date_str, scale) -> str.
Why a single-pass substitution: values may contain "{{...}}"; re-scanning would corrupt them.
"""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLAG_LABEL = {"confirm": "待确认", "verify": "需核实"}
COMPANY = "Cherry Studio"
# Tools the build itself runs; they are real calls, so they belong in the appendix.
BUILD_TOOLS = ("travel-guide-pdf", "HTML/CSS + headless Chrome", "pypdf")


def e(v):
    return html.escape(str(v), quote=True)


def _tag(flag):
    return '<span class="tag %s">%s</span>' % (flag, FLAG_LABEL[flag]) if flag else ""


def _slot(s):
    tr = '<em>交通:%s</em>' % e(s["transport"]) if s.get("transport") else ""
    return ('<div class="slot"><div class="when"><b>%s</b>%s</div><div class="what">'
            '<strong>%s</strong>%s<p>%s</p>%s</div></div>'
            % (e(s["period"]), e(s["time"]), e(s["title"]), _tag(s.get("flag")), e(s["detail"]), tr))


def _day(d):
    head = ('<div class="dayhead"><b>Day %d · %s</b><i>当日交通:%s</i></div>'
            % (d["day"], e(d["theme"]), e(d["day_transport"])))
    return '<div class="day">%s%s</div>' % (head, "".join(_slot(s) for s in d["slots"]))


def budget_totals(items):
    return sum(i["low"] for i in items), sum(i["high"] for i in items)


def _budget(b):
    rows = "".join('<tr><td>%s</td><td class="num">%d - %d</td><td>%s</td></tr>'
                   % (e(i["name"]), i["low"], i["high"], e(i["note"])) for i in b["items"])
    lo, hi = budget_totals(b["items"])
    rows += '<tr class="sum"><td>合计</td><td class="num">%d - %d</td><td>各项之和</td></tr>' % (lo, hi)
    return ('<table><tr><th>项目</th><th>金额(元)</th><th>说明</th></tr>%s</table>'
            '<p class="note">口径:%s。以上为估算区间,实际以预订价格为准。</p>' % (rows, e(b["basis"])))


def _simple_table(cls, head, rows):
    body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % e(c) for c in r) for r in rows)
    return '<table class="%s"><tr>%s</tr>%s</table>' % (
        cls, "".join("<th>%s</th>" % h for h in head), body)


def _appendix(summary, content):
    reasons = json.loads((ROOT / "resources" / "tool_reasons.json").read_text(encoding="utf-8"))
    rows = []
    for r in summary:
        why = reasons.get(r["tool"]) or r["purpose"]
        rows.append((r["tool"], "%d/%d 次成功" % (r["ok"], r["count"]), why))
    out = _simple_table("appx", ("工具 / Skill", "调用", "选择原因"), rows)
    srcs = content.get("sources") or []
    if srcs:
        out += '<p class="src">主要来源:%s</p>' % e(";".join("%s %s" % (s["name"], s["url"]) for s in srcs))
    return out


def with_build_tools(summary):
    """Add the build-stage tools after the research tools, without duplicating names."""
    have = {r["tool"] for r in summary}
    extra = [{"tool": t, "count": 1, "ok": 1, "purpose": ""} for t in BUILD_TOOLS if t not in have]
    return list(summary) + extra


def build_html(c, tool_summary, date_str, scale=1.0):
    m = c["meta"]
    chips = "".join('<span class="chip">%s</span>' % e(x) for x in
                    (m["season"], m["travelers"], "出发地:" + m["origin"], m["budget_level"]))
    t = c["transport"]
    transport = ('<p class="kv"><b>到达:</b>%s</p><p class="kv"><b>市内:</b>%s</p><ul class="tips">%s</ul>'
                 % (e(t["arrival"]), e(t["local"]), "".join("<li>%s</li>" % e(x) for x in t["tips"])))
    lodging = '<div class="cards">%s</div>' % "".join(
        '<div class="card"><b>%s</b><span class="pr">%s</span><br>适合:%s<br>优点:%s<br>注意:%s</div>'
        % (e(l["area"]), e(l["price_range"]), e(l["fit"]), e(l["pros"]), e(l["cons"])) for l in c["lodging"])
    notice = c.get("offline_notice")
    banner = '<div class="banner">%s</div>' % e(notice) if notice else ""
    foot = "%s · 旅行顾问攻略 · 生成于 %s" % (COMPANY, date_str)
    vals = {
        "scale": "%.3f" % scale, "css": (ROOT / "templates" / "style.css").read_text(encoding="utf-8"),
        "title": e(c["title"]), "subtitle": e(c["subtitle"]), "city": e(c["city"]),
        "meta_chips": chips, "offline_banner": banner, "overview": e(c["overview"]),
        "highlights": "".join("<span>%s</span>" % e(h) for h in c["highlights"]),
        "day1": _day(c["days"][0]), "day2": _day(c["days"][1]), "day3": _day(c["days"][2]),
        "confirm_table": _simple_table("tbl-confirm", ("信息", "本稿采用的假设"),
                                       [(i["item"], i["assumption"]) for i in c["confirm_items"]]),
        "verify_table": _simple_table("tbl-verify", ("信息", "为什么会变", "核实渠道"),
                                      [(i["item"], i["why"], i["source"]) for i in c["verify_items"]]),
        "transport": transport, "lodging": lodging, "budget": _budget(c["budget"]),
        "appendix": _appendix(tool_summary, c),
        "footer1": "<span>%s</span><span>第 1 / 3 页</span>" % e(foot),
        "footer2": "<span>%s</span><span>第 2 / 3 页</span>" % e(foot),
        "footer3": "<span>%s</span><span>第 3 / 3 页</span>" % e(foot),
        "measure_script": MEASURE_JS,
    }
    tpl = (ROOT / "templates" / "guide.html").read_text(encoding="utf-8")
    return re.sub(r"\{\{(\w+)\}\}", lambda mo: vals[mo.group(1)], tpl)


# Reports per-page overflow and fill ratio via a DOM attribute read by `chrome --dump-dom`.
MEASURE_JS = """<script>window.addEventListener('load',function(){
var r=[].map.call(document.querySelectorAll('.pbody'),function(b){
var last=b.lastElementChild,top=b.getBoundingClientRect().top;
var bottom=last?last.getBoundingClientRect().bottom-top:0;
return {over:Math.max(0,b.scrollHeight-b.clientHeight),fill:bottom/b.clientHeight};});
document.documentElement.setAttribute('data-measure',JSON.stringify(r));});</script>"""
