"""负责：抓取单篇文章并判定结果类型（成功/不完整/验证页/已删除/网络失败）。
不负责：写文件、去重状态、重试调度（见 runner.py）。
关键导出：Article、Outcome、fetch_article、parse_article。
失败语义：fetch_article 不抛异常，结果统一用 Outcome.kind 表达，调用方按 kind 分支。
设计原因：验证页、删除页的 HTTP 状态都是 200，只能靠页面内容区分。
"""
from __future__ import annotations

import html as htmllib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from .http import HttpResult, http_get
from .markdown import html_to_markdown, visible_chars
from .urls import article_key, biz_of, canonical_url

GetFn = Callable[[str, float], HttpResult]

OK, PARTIAL, CAPTCHA, GONE, NETWORK, PARSE = "ok", "partial", "captcha", "gone", "network", "parse_error"

_GONE_PHRASES = ("已被发布者删除", "内容无法查看", "已停止访问该网页", "涉嫌违反", "被多人投诉", "已被屏蔽", "无法查看")


@dataclass
class Article:
    key: str
    url: str
    title: str
    account_name: str
    account_id: str
    biz: str
    published: str | None
    body_md: str
    body_chars: int
    images: int


@dataclass
class Outcome:
    kind: str
    article: Article | None = None
    detail: str = ""


def _js_unescape(s: str) -> str:
    s = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)
    return htmllib.unescape(s.replace("\\'", "'").replace('\\"', '"'))


def _find(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text, re.S)
    return m.group(1) if m else None


def _published(page: str, tz: timezone) -> str | None:
    ct = _find(r'var ct = "(\d{9,11})"', page)
    if not ct:
        return None
    return datetime.fromtimestamp(int(ct), tz).isoformat(timespec="minutes")


def parse_article(page: str, url: str, tz: timezone, min_chars: int) -> Outcome:
    start = page.find('id="js_content"')
    title = _find(r'property="og:title" content="([^"]*)"', page) or _find(r"var msg_title = '(.*?)'\.html\(false\)", page)
    if start < 0 or not title:
        return Outcome(PARSE, detail="页面缺少正文节点或标题")
    tag_start = page.rfind("<div", 0, start)
    body_md, images = html_to_markdown(page[tag_start:])
    chars = visible_chars(body_md)
    nick = _find(r'var nickname = htmlDecode\("(.*?)"\)', page) or ""
    key = article_key(url) or ""
    art = Article(
        key=key,
        url=canonical_url(url),
        title=_js_unescape(title).strip(),
        account_name=_js_unescape(nick).strip(),
        account_id=_find(r'var user_name = "([^"]*)"', page) or "",
        biz=biz_of(url) or (_find(r'var biz = "" \|\| "([^"]+)"', page) or ""),
        published=_published(page, tz),
        body_md=body_md,
        body_chars=chars,
        images=images,
    )
    if chars < min_chars:
        return Outcome(PARTIAL, art, f"正文仅 {chars} 字（阈值 {min_chars}）")
    return Outcome(OK, art)


def fetch_article(url: str, tz: timezone, min_chars: int, timeout_s: float, get: GetFn = http_get) -> Outcome:
    res = get(canonical_url(url), timeout_s)
    if res.error and not res.text:
        return Outcome(NETWORK, detail=res.error)
    page = res.text
    has_body = 'id="js_content"' in page
    if "wappoc_appmsgcaptcha" in res.final_url or (not has_body and ("<title>验证</title>" in page or "完成验证" in page)):
        return Outcome(CAPTCHA, detail="命中微信验证页")
    if not has_body:
        if any(p in page for p in _GONE_PHRASES):
            return Outcome(GONE, detail="文章已删除或无法查看")
        return Outcome(PARSE, detail=f"HTTP {res.status}，页面无正文节点")
    return parse_article(page, url, tz, min_chars)
