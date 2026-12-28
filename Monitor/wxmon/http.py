"""负责：单次 HTTP GET，把所有失败折叠为 HttpResult，不向外抛异常。
不负责：重试、判断页面是否为验证页（见 article.py）。
关键导出：HttpResult、http_get。
设计原因：业务层按 HttpResult 分支即可，测试时注入假的 get 函数。
"""
from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass

_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_MAX_BYTES = 15 * 1024 * 1024  # 实测文章页约 4 MB（含内联脚本），留足余量


@dataclass
class HttpResult:
    status: int | None
    final_url: str
    text: str
    error: str | None = None


def http_get(url: str, timeout_s: float = 30.0) -> HttpResult:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _UA,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = resp.read(_MAX_BYTES)
            return HttpResult(resp.status, resp.geturl(), body.decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read(_MAX_BYTES) if hasattr(exc, "read") else b""
        return HttpResult(exc.code, url, body.decode("utf-8", "replace"), f"HTTP {exc.code}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return HttpResult(None, url, "", f"{type(exc).__name__}: {exc}")
