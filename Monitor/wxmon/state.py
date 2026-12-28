"""负责：去重状态 state.json 的读写（原子写入）与“是否需要处理”的判定。
不负责：抓取与渲染。
关键导出：State、StateError、Status。
失败语义：state.json 损坏时抛 StateError 并中止运行，绝不自动覆盖，
否则会把全部历史文章当作新文章重复整理。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DONE, PARTIAL_FINAL, GONE, PENDING, GAVE_UP, REJECTED = (
    "done", "partial_final", "gone", "pending", "gave_up", "rejected")
_FINAL = {DONE, PARTIAL_FINAL, GONE, GAVE_UP, REJECTED}


class StateError(Exception):
    pass


class State:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.articles: dict[str, dict] = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                self.articles = dict(raw["articles"])
            except (json.JSONDecodeError, KeyError, TypeError) as exc:
                raise StateError(f"state.json 损坏，已中止（未覆盖）: {path}: {exc}") from exc

    def is_final(self, key: str) -> bool:
        return self.articles.get(key, {}).get("status") in _FINAL

    def attempts(self, key: str) -> int:
        return int(self.articles.get(key, {}).get("attempts", 0))

    def record(self, key: str, **fields) -> None:
        cur = self.articles.setdefault(key, {})
        cur.update(fields)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"version": 1, "articles": self.articles}, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)
