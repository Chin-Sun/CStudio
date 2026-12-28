"""负责：微信文章链接的归一化与去重键。
不负责：网络请求。
关键导出：article_key、canonical_url、biz_of。
设计原因：搜狗给出的长链接必须保留 chksm 才能被直接抓取（实测去掉后会跳验证页），
但去重不能依赖 chksm/scene 等会变的参数，所以“抓取用原链接、去重用键”分开处理。
"""
from __future__ import annotations

import html
from urllib.parse import parse_qs, urlparse

_HOST = "mp.weixin.qq.com"


def canonical_url(url: str) -> str:
    """反转义、升级 https、去掉 #fragment；保留 query（含 chksm）。"""
    p = urlparse(html.unescape(url.strip()))
    query = f"?{p.query}" if p.query else ""
    return f"https://{p.netloc}{p.path}{query}"


def article_key(url: str) -> str | None:
    """返回去重键：长链接 `biz:mid:idx`，短链接 `s:<code>`；无法识别返回 None。"""
    p = urlparse(html.unescape(url.strip()))
    if p.netloc != _HOST:
        return None
    if p.path.startswith("/s/"):
        code = p.path[3:].strip("/")
        return f"s:{code}" if code else None
    if p.path == "/s":
        q = parse_qs(p.query)
        biz, mid, idx = (q.get(k, [""])[0] for k in ("__biz", "mid", "idx"))
        if biz and mid and idx:
            return f"{biz}:{mid}:{idx}"
    return None


def biz_of(url: str) -> str:
    q = parse_qs(urlparse(html.unescape(url)).query)
    return q.get("__biz", [""])[0]
