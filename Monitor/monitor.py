#!/usr/bin/env python3
"""公众号竞品监控入口。

负责：命令行解析、退出码、把运行摘要以 JSON 打到 stdout 供智能体读取。
不负责：任何业务逻辑（见 wxmon/）。

子命令：
  run          执行一次检查（定时任务调用这个）
  set-summary  用模型摘要替换文章的抽取式摘要
退出码：0 正常完成（含“无新文章”）；1 配置或 state 错误；2 发现步骤全部失败且无 inbox 兜底。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from wxmon.config import ConfigError, load_config
from wxmon.runner import run_once, set_summary
from wxmon.state import StateError

HERE = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(HERE / "sources.json"))
    ap.add_argument("--output-dir", default=None, help="覆盖配置里的输出目录")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--no-sogou", action="store_true", help="跳过搜狗，只处理 inbox.txt")
    s = sub.add_parser("set-summary")
    s.add_argument("--key", required=True)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--text")
    g.add_argument("--text-file")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(Path(args.config), Path(args.output_dir) if args.output_dir else None)
        now = datetime.now(cfg.tz)
        if args.cmd == "run":
            run = run_once(cfg, now, use_sogou=not args.no_sogou)
            print(json.dumps({"date": run["date"], "new": run["new"], "stats": run["stats"],
                              "notes": run["notes"], "digest": run["digest"]}, ensure_ascii=False, indent=2))
            degraded = any("所有搜狗查询都被拦截" in n for n in run["notes"])
            return 2 if degraded else 0
        text = args.text if args.text is not None else Path(args.text_file).read_text(encoding="utf-8")
        print(set_summary(cfg, args.key, text, now))
        return 0
    except (ConfigError, StateError, KeyError, ValueError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
