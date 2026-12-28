"""负责：把 Article 渲染成文章 Markdown，把当天结果渲染成 digest；抽取式摘要兜底。
不负责：写文件、网络。
关键导出：render_article、render_digest、extractive_summary、replace_summary、article_filename。
设计原因：摘要区用注释标记包起来，LLM 之后只替换这一段，不会碰正文。
"""
from __future__ import annotations

import hashlib
import json
import re

from .article import Article

S_START, S_END = "<!-- summary:start -->", "<!-- summary:end -->"
_BAD_FS = re.compile(r'[\\/:*?"<>|\x00-\x1f#%&{}$!\'`@+=\s]+')


def article_filename(a: Article) -> str:
    day = (a.published or "unknown")[:10]
    slug = _BAD_FS.sub("-", a.title).strip("-")[:40] or "untitled"
    return f"{day}-{slug}-{hashlib.sha1(a.key.encode()).hexdigest()[:6]}.md"


def extractive_summary(body_md: str, limit: int = 160) -> str:
    """取正文前几句纯文本。仅作兜底，会在 frontmatter 标注 summary_source: extractive。"""
    paras = []
    for ln in body_md.split("\n"):
        ln = ln.strip()
        if not ln or ln.startswith(("#", "!", "|", ">", "```", "---")):
            continue
        ln = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", ln)
        ln = re.sub(r"[*`]", "", ln).strip()
        if len(ln) >= 12:
            paras.append(ln)
        if sum(map(len, paras)) >= limit:
            break
    text = "".join(paras)
    return text[:limit].rstrip("，、；： ") + ("…" if len(text) > limit else "") if text else "（正文中没有可抽取的文字）"


def _fm(**kv) -> str:
    lines = [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in kv.items()]
    return "---\n" + "\n".join(lines) + "\n---\n"


def render_article(a: Article, fetched_at: str, summary: str, complete: bool, note: str = "") -> str:
    head = _fm(
        title=a.title, account=a.account_name, account_id=a.account_id,
        published=a.published, source_url=a.url, fetched_at=fetched_at,
        body_chars=a.body_chars, images=a.images,
        complete=complete, summary_source="extractive",
    )
    warn = f"\n> ⚠️ 正文可能不完整：{note}\n" if not complete else ""
    return (
        f"{head}\n# {a.title}\n{warn}\n"
        f"> 来源：[{a.account_name or '微信公众号'}]({a.url}) · 发布时间：{a.published or '未知'} · 抓取时间：{fetched_at}\n\n"
        f"## 摘要\n\n{S_START}\n{summary}\n{S_END}\n\n## 正文\n\n{a.body_md}"
    )


def replace_summary(md: str, new_summary: str, source: str) -> str:
    if S_START not in md or S_END not in md:
        raise ValueError("文章文件缺少摘要标记，拒绝改写")
    pre, rest = md.split(S_START, 1)
    _, post = rest.split(S_END, 1)
    out = f"{pre}{S_START}\n{new_summary.strip()}\n{S_END}{post}"
    return re.sub(r'^summary_source: .*$', f'summary_source: "{source}"', out, count=1, flags=re.M)


def render_digest(day: str, items: list[dict], run: dict) -> str:
    out = [f"# 竞品公众号日报 {day}\n"]
    s = run["stats"]
    out.append(f"> 检查 {s['sources_checked']} 个公众号，当日累计整理 {len(items)} 篇（本次新增 {len(run["new"])} 篇），"
               f"待重试 {s['pending']} 篇，失败 {s['failed']} 篇。运行时间 {run['finished_at']}。\n")
    if items:
        out.append("## 文章\n")
        for it in items:
            flag = "" if it.get("complete", True) else "（⚠️ 正文可能不完整）"
            out.append(f"### [{it['title']}]({it['url']}){flag}\n")
            out.append(f"- 公众号：{it['account']}　发布：{it['published'] or '未知'}\n- 文件：`{it['file']}`\n")
            out.append(f"{it['summary']}\n")
    else:
        out.append("## 新文章\n\n今天没有发现新文章。\n")
    notes = run.get("notes", [])
    if notes:
        out.append("## 需要关注\n")
        out += [f"- {n}" for n in notes]
        out.append("")
    return "\n".join(out)
