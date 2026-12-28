"""负责：发现候选文章链接（搜狗微信搜索 + inbox.txt 兜底），并按公众号 biz 过滤。
不负责：抓取正文、去重状态。
关键导出：Candidate、DiscoverReport、discover_sogou、read_inbox。
失败语义：搜狗被拦/无结果只体现在 DiscoverReport.status，不抛异常，也不当作“成功”。
设计原因：搜狗按关键词搜文章，混有大量第三方转载；唯一可靠的过滤依据是链接里的 __biz。
"""
from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from .config import Source
from .http import HttpResult, http_get
from .urls import article_key, biz_of, canonical_url

GetFn = Callable[[str, float], HttpResult]

_SOGOU = "https://www.sogou.com/iweixin?tab=weixin_vertical&query={q}"
_HREF = re.compile(r'<a href="(https?://mp\.weixin\.qq\.com/s\?[^"]+)"([^>]*)>(.*?)</a>', re.S)
_TAG = re.compile(r"<[^>]+>")

OK, EMPTY, BLOCKED, NETWORK = "ok", "empty", "blocked", "network_error"


@dataclass(frozen=True)
class Candidate:
    url: str
    key: str
    title_hint: str
    source_id: str | None
    origin: str  # "sogou" | "inbox"


@dataclass
class DiscoverReport:
    source_id: str
    query: str
    status: str
    links_total: int = 0
    links_matched: int = 0
    detail: str = ""


def _classify(page: str) -> str | None:
    if "请登录后继续查看内容" in page:
        return BLOCKED
    if "没有找到相关网页" in page:
        return EMPTY
    return None


def _parse_hits(page: str) -> list[tuple[str, str]]:
    """返回 [(url, title_hint)]，同一链接只留一条，优先取标题锚点的文字。"""
    best: dict[str, str] = {}
    for href, attrs, inner in _HREF.findall(page):
        url = html.unescape(href)
        text = html.unescape(_TAG.sub("", inner)).strip()
        is_title = "title" in attrs
        if url not in best or (is_title and text):
            best[url] = text if (is_title or url not in best) else best[url]
    return list(best.items())


def discover_sogou(
    source: Source, timeout_s: float, interval_s: float, get: GetFn = http_get
) -> tuple[list[Candidate], list[DiscoverReport]]:
    found: dict[str, Candidate] = {}
    reports: list[DiscoverReport] = []
    for i, query in enumerate(source.queries):
        if i:
            time.sleep(interval_s)
        res = get(_SOGOU.format(q=quote(query)), timeout_s)
        if res.error and not res.text:
            reports.append(DiscoverReport(source.id, query, NETWORK, detail=res.error))
            continue
        verdict = _classify(res.text)
        hits = _parse_hits(res.text)
        matched = [(u, t) for u, t in hits if biz_of(u) == source.biz]
        if verdict and not hits:
            reports.append(DiscoverReport(source.id, query, verdict, detail=f"搜狗返回「{verdict}」"))
            continue
        status = OK if matched else EMPTY
        detail = "" if matched else "有结果但没有属于该公众号的文章（均为第三方转载）"
        reports.append(DiscoverReport(source.id, query, status, len(hits), len(matched), detail))
        for url, title in matched:
            key = article_key(url)
            if not key or key in found:
                continue
            if source.title_keywords and title and not any(k in title for k in source.title_keywords):
                continue
            found[key] = Candidate(canonical_url(url), key, title, source.id, "sogou")
    return list(found.values()), reports


def read_inbox(path: Path, sources: tuple[Source, ...]) -> tuple[list[Candidate], list[str]]:
    """每行一个链接，# 开头为注释。返回 (候选, 无法识别的行)。"""
    if not path.exists():
        return [], []
    by_biz = {s.biz: s.id for s in sources}
    cands: list[Candidate] = []
    bad: list[str] = []
    seen: set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key = article_key(line)
        if not key:
            bad.append(line)
            continue
        if key in seen:
            continue
        seen.add(key)
        cands.append(Candidate(canonical_url(line), key, "", by_biz.get(biz_of(line)), "inbox"))
    return cands, bad
