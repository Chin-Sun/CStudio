"""负责：读取并校验 sources.json，产出不可变的 Config。
不负责：网络、文件写入、业务流程。
关键导出：Config、Source、ConfigError、load_config。
设计原因：配置错误要在运行最开始失败（fail-closed），不能带着猜测的默认值去抓取。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import timedelta, timezone
from pathlib import Path

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


class ConfigError(Exception):
    """配置文件缺失或字段非法。"""


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    biz: str
    user_name: str
    queries: tuple[str, ...]
    title_keywords: tuple[str, ...]
    enabled: bool


@dataclass(frozen=True)
class Config:
    root: Path
    output_dir: Path
    inbox_path: Path
    tz: timezone
    min_body_chars: int
    max_attempts: int
    request_timeout_s: float
    request_interval_s: float
    max_fetch_per_run: int
    sources: tuple[Source, ...]

    @property
    def state_path(self) -> Path:
        return self.output_dir / "state.json"


def _parse_source(raw: dict, index: int) -> Source:
    where = f"sources[{index}]"
    sid = str(raw.get("id", ""))
    if not _ID_RE.match(sid):
        raise ConfigError(f"{where}.id 必须是小写字母/数字/-/_，当前: {sid!r}")
    biz = str(raw.get("biz", "")).strip()
    if not biz:
        raise ConfigError(f"{where}.biz 不能为空（用文章页 var biz 的值）")
    queries = tuple(str(q).strip() for q in raw.get("queries", []) if str(q).strip())
    if not queries:
        raise ConfigError(f"{where}.queries 至少需要一个搜索词")
    return Source(
        id=sid,
        name=str(raw.get("name") or sid),
        biz=biz,
        user_name=str(raw.get("user_name", "")).strip(),
        queries=queries,
        title_keywords=tuple(str(k) for k in raw.get("title_keywords", []) if str(k)),
        enabled=bool(raw.get("enabled", True)),
    )


def load_config(path: Path, output_dir_override: Path | None = None) -> Config:
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"找不到配置文件: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 JSON: {path}: {exc}") from exc

    root = path.resolve().parent
    sources = tuple(_parse_source(s, i) for i, s in enumerate(raw.get("sources", [])))
    ids = [s.id for s in sources]
    if len(ids) != len(set(ids)):
        raise ConfigError("sources 中存在重复的 id")
    if not any(s.enabled for s in sources) and not raw.get("inbox"):
        raise ConfigError("没有启用的公众号，也没有配置 inbox")

    out = output_dir_override or (root / raw.get("output_dir", "output"))
    return Config(
        root=root,
        output_dir=Path(out).resolve(),
        inbox_path=root / raw.get("inbox", "inbox.txt"),
        tz=timezone(timedelta(hours=float(raw.get("timezone_offset_hours", 8)))),
        min_body_chars=int(raw.get("min_body_chars", 300)),
        max_attempts=int(raw.get("max_attempts", 3)),
        request_timeout_s=float(raw.get("request_timeout_s", 30)),
        request_interval_s=float(raw.get("request_interval_s", 3)),
        max_fetch_per_run=int(raw.get("max_fetch_per_run", 20)),
        sources=sources,
    )
