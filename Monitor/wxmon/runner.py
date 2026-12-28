"""负责：一次完整运行的编排——发现 → 去重 → 抓取 → 写文件 → 更新状态 → 运行记录与日报。
不负责：命令行解析（monitor.py）、HTTP 细节。
关键导出：run_once、set_summary。
失败语义：单篇/单源失败只记录，不中断其他；配置或 state 损坏由调用方捕获并中止。
状态规则：成功/确认删除/不完整已用尽重试 → 终态，之后不再处理；
验证页和网络失败 → 不计次、保持待重试；解析失败/正文过短 → 计次，达到 max_attempts 后保存已有内容并终止重试。
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import article as A
from . import discover as D
from .config import Config
from .http import http_get
from .render import (article_filename, extractive_summary, render_article,
                     render_digest, replace_summary)
from .state import DONE, GAVE_UP, GONE, PARTIAL_FINAL, PENDING, REJECTED, State


def _rel(cfg: Config, p: Path) -> str:
    return str(p.relative_to(cfg.output_dir))


def _write_article(cfg: Config, state: State, key: str, art: A.Article, complete: bool,
                   note: str, now: datetime, src_id: str, attempts: int) -> str:
    summary = extractive_summary(art.body_md)
    path = cfg.output_dir / "articles" / (src_id or "inbox") / article_filename(art)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_article(art, now.isoformat(timespec="seconds"), summary, complete, note), encoding="utf-8")
    state.record(
        key, status=DONE if complete else PARTIAL_FINAL, attempts=attempts, title=art.title,
        account=art.account_name, published=art.published, url=art.url, file=_rel(cfg, path),
        summary=summary, summary_source="extractive", complete=complete,
        run_date=now.date().isoformat(), processed_at=now.isoformat(timespec="seconds"),
    )
    return _rel(cfg, path)


def _handle(cfg: Config, state: State, cand: D.Candidate, now: datetime, get, run: dict,
            source_by_id: dict) -> None:
    key = cand.key
    out = A.fetch_article(cand.url, cfg.tz, cfg.min_body_chars, cfg.request_timeout_s, get)
    tries = state.attempts(key)
    label = cand.title_hint or cand.url
    if out.kind in (A.CAPTCHA, A.NETWORK):
        state.record(key, status=PENDING, url=cand.url, last_error=out.kind, last_detail=out.detail)
        run["stats"]["pending"] += 1
        run["notes"].append(f"待重试（{out.kind}）：{label}。{out.detail}")
        return
    if out.kind == A.GONE:
        state.record(key, status=GONE, url=cand.url, last_detail=out.detail)
        run["stats"]["failed"] += 1
        run["notes"].append(f"文章已删除或无法查看，不再重试：{label}")
        return
    if out.kind == A.PARSE:
        tries += 1
        status = GAVE_UP if tries >= cfg.max_attempts else PENDING
        state.record(key, status=status, attempts=tries, url=cand.url, last_error=out.kind, last_detail=out.detail)
        run["stats"]["failed" if status == GAVE_UP else "pending"] += 1
        run["notes"].append(f"解析失败（第 {tries}/{cfg.max_attempts} 次）：{label}。{out.detail}")
        return

    art = out.article
    src = source_by_id.get(cand.source_id)
    if src and src.user_name and art.account_id and art.account_id != src.user_name:
        state.record(key, status=REJECTED, url=cand.url, last_detail=f"账号 {art.account_id} 不是 {src.user_name}")
        run["notes"].append(f"已丢弃，账号不匹配（{art.account_name}）：{art.title}")
        return
    if out.kind == A.PARTIAL:
        tries += 1
        if tries < cfg.max_attempts:
            state.record(key, status=PENDING, attempts=tries, url=cand.url, last_error=A.PARTIAL, last_detail=out.detail)
            run["stats"]["pending"] += 1
            run["notes"].append(f"正文可能不完整，明天重试（{tries}/{cfg.max_attempts}）：{art.title}。{out.detail}")
            return
        f = _write_article(cfg, state, key, art, False, out.detail, now, cand.source_id or "", tries)
        run["new"].append(key)
        run["notes"].append(f"重试用尽，已按不完整保存：{art.title} → {f}")
        return
    _write_article(cfg, state, key, art, True, "", now, cand.source_id or "", tries + 1)
    run["new"].append(key)


def run_once(cfg: Config, now: datetime, get=http_get, sleep: Callable[[float], None] = time.sleep,
             use_sogou: bool = True) -> dict:
    state = State(cfg.state_path)
    started = now
    run: dict = {"started_at": started.isoformat(timespec="seconds"), "discover": [], "new": [],
                 "notes": [], "stats": {"sources_checked": 0, "candidates": 0, "skipped_known": 0,
                                        "pending": 0, "failed": 0}}
    source_by_id = {s.id: s for s in cfg.sources}
    cands: dict[str, D.Candidate] = {}
    blocked_all = True
    sources = [s for s in cfg.sources if s.enabled]
    if use_sogou:
        for s in sources:
            run["stats"]["sources_checked"] += 1
            found, reports = D.discover_sogou(s, cfg.request_timeout_s, cfg.request_interval_s, get)
            run["discover"] += [r.__dict__ for r in reports]
            if any(r.status in (D.OK, D.EMPTY) for r in reports):
                blocked_all = False
            for r in reports:
                if r.status in (D.BLOCKED, D.NETWORK):
                    run["notes"].append(f"搜狗发现失败（{s.name}，查询「{r.query}」）：{r.detail}")
            for c in found:
                cands.setdefault(c.key, c)
    inbox, bad = D.read_inbox(cfg.inbox_path, cfg.sources)
    for line in bad:
        run["notes"].append(f"inbox.txt 中无法识别的链接，已忽略：{line}")
    for c in inbox:
        cands.setdefault(c.key, c)
    if use_sogou and sources and blocked_all and not inbox:
        run["notes"].append("本次所有搜狗查询都被拦截或失败，无法确认今天是否有新文章（不等于没有新文章）。")

    todo = []
    for c in cands.values():
        if state.is_final(c.key):
            run["stats"]["skipped_known"] += 1
        else:
            todo.append(c)
    run["stats"]["candidates"] = len(cands)
    if len(todo) > cfg.max_fetch_per_run:
        run["notes"].append(f"候选 {len(todo)} 篇，超过单次上限 {cfg.max_fetch_per_run}，其余留到下次。")
        todo = todo[: cfg.max_fetch_per_run]
    for i, c in enumerate(todo):
        if i:
            sleep(cfg.request_interval_s)
        _handle(cfg, state, c, now, get, run, source_by_id)
        state.save()  # 每篇保存一次，中途崩溃也不会重复整理已完成的文章

    run["finished_at"] = datetime.now(cfg.tz).isoformat(timespec="seconds")
    day = now.date().isoformat()
    run["date"] = day
    items = [{**v, "key": k} for k, v in state.articles.items()
             if v.get("run_date") == day and v.get("status") in (DONE, PARTIAL_FINAL)]
    items.sort(key=lambda x: x.get("published") or "", reverse=True)
    for it in items:
        it["file"] = it.get("file", "")
    runs_dir = cfg.output_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    (runs_dir / f"{now.strftime('%Y-%m-%dT%H%M%S')}.json").write_text(
        json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    digest = cfg.output_dir / "digest" / f"{day}.md"
    digest.parent.mkdir(parents=True, exist_ok=True)
    digest.write_text(render_digest(day, items, run), encoding="utf-8")
    state.save()
    run["digest"] = _rel(cfg, digest)
    return run


def set_summary(cfg: Config, key: str, text: str, now: datetime) -> str:
    """用模型写的摘要替换文章里的抽取式摘要，并重建当天 digest。返回文章相对路径。"""
    state = State(cfg.state_path)
    rec = state.articles.get(key)
    if not rec or not rec.get("file"):
        raise KeyError(f"state 中没有已保存的文章: {key}")
    path = cfg.output_dir / rec["file"]
    path.write_text(replace_summary(path.read_text(encoding="utf-8"), text, "llm"), encoding="utf-8")
    state.record(key, summary=text.strip(), summary_source="llm")
    state.save()
    day = rec.get("run_date")
    rp = sorted((cfg.output_dir / "runs").glob(f"{day}T*.json"))
    if rp:
        run = json.loads(rp[-1].read_text(encoding="utf-8"))
        items = [{**v, "key": k} for k, v in state.articles.items()
                 if v.get("run_date") == day and v.get("status") in (DONE, PARTIAL_FINAL)]
        items.sort(key=lambda x: x.get("published") or "", reverse=True)
        (cfg.output_dir / "digest" / f"{day}.md").write_text(render_digest(day, items, run), encoding="utf-8")
    return rec["file"]
