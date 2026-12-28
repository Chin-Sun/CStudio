"""测试公共件：假 HTTP、临时配置、搜狗页夹具生成。不负责断言。"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from wxmon.config import load_config
from wxmon.http import HttpResult

HERE = Path(__file__).resolve().parent
BIZ = "MzI4OTA1NzQ1OQ=="
TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 2, 9, 0, tzinfo=TZ)


def article_url(mid: int, chksm: str = "abc") -> str:
    return f"http://mp.weixin.qq.com/s?__biz={BIZ}&mid={mid}&idx=1&sn=sn{mid}&chksm={chksm}#rd"


def good_page(mid: int = 2649627085) -> str:
    return (HERE / "fixture_article_ok.html").read_text(encoding="utf-8")


def short_page() -> str:
    return good_page().split('id="js_content"')[0] + 'id="js_content"><p>只有一句话</p></div></body></html>'


def sogou_page(urls: list[str], extra_biz_url: str | None = None) -> str:
    links = list(urls) + ([extra_biz_url] if extra_biz_url else [])
    cards = "".join(f'<a href="{u.replace("&", "&amp;")}" data-log="{{&quot;linkid&quot;:&quot;title&quot;}}" class="t">标题{i}</a>'
                    f'<a href="{u.replace("&", "&amp;")}" class="s"><p>摘要</p></a>' for i, u in enumerate(links))
    return f"<html><body>{cards}</body></html>"


BLOCKED = "<html><body>请登录后继续查看内容</body></html>"
EMPTY = "<html><body>抱歉，没有找到相关网页</body></html>"
CAPTCHA_URL = "https://mp.weixin.qq.com/mp/wappoc_appmsgcaptcha?poc_token=x"


class FakeWeb:
    """按子串匹配 URL 返回预设结果；记录所有请求以便断言“没有多余请求”。"""

    def __init__(self) -> None:
        self.rules: list[tuple[str, HttpResult]] = []
        self.calls: list[str] = []

    def on(self, needle: str, text: str = "", status: int | None = 200, final_url: str | None = None,
           error: str | None = None) -> "FakeWeb":
        self.rules.append((needle, HttpResult(status, final_url or needle, text, error)))
        return self

    def __call__(self, url: str, timeout_s: float = 0) -> HttpResult:
        self.calls.append(url)
        for needle, res in self.rules:
            if needle in url:
                return HttpResult(res.status, res.final_url if "://" in res.final_url and res.final_url != needle else url,
                                  res.text, res.error)
        return HttpResult(None, url, "", "no rule")

    def article_calls(self) -> list[str]:
        return [c for c in self.calls if "mp.weixin.qq.com" in c]


def make_cfg(tmp: Path, inbox: list[str] | None = None, user_name: str = "gh_e9f500d98184", **over):
    conf = {"output_dir": "output", "inbox": "inbox.txt", "request_interval_s": 0, "max_attempts": 3,
            "min_body_chars": 300,
            "sources": [{"id": "fit2cloud", "name": "飞致云", "biz": BIZ, "user_name": user_name,
                         "queries": ["飞致云"], "enabled": True}], **over}
    (tmp / "sources.json").write_text(json.dumps(conf, ensure_ascii=False), encoding="utf-8")
    (tmp / "inbox.txt").write_text("\n".join(inbox or []), encoding="utf-8")
    return load_config(tmp / "sources.json")


def tmpdir() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix="wxmon-")
