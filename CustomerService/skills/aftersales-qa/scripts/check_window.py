#!/usr/bin/env python3
"""无理由退货期限核算。只做日期算术和活动范围判断，不做政策解释。

用法:
  python3 check_window.py --paid 2026-11-03 --marked yes --signed 2026-11-06 --applied 2026-11-16
  # 签收日期有争议时重复 --signed，分别核算:
  python3 check_window.py --paid unknown --marked yes --signed 2026-11-05 --signed 2026-11-10 --applied 2026-11-22

--paid    订单完成支付日期 YYYY-MM-DD，未知写 unknown
--marked  商品明细是否带活动标识: yes / no / unknown
--signed  签收日期，可重复
--applied 申请售后日期
输出 JSON。退出码 0 正常，2 参数错误。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

RULES = Path(__file__).resolve().parent.parent / "rules.json"


def parse_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"日期格式应为 YYYY-MM-DD：{text!r}")


def activity_state(paid: date | None, marked: str, rules: dict) -> dict:
    """返回 {state: yes|no|unknown, days, basis, reason}。支付时间与标识两个条件都要满足。"""
    act = rules["activities"][0]
    start, end = parse_date(act["pay_start"]), parse_date(act["pay_end"])
    in_window = None if paid is None else start <= paid <= end
    if in_window is False:
        return {"state": "no", "reason": f"支付日 {paid} 不在 {start} 至 {end} 范围内，不适用{act['name']}"}
    if marked == "no":
        return {"state": "no", "reason": "该商品没有活动标识，不适用活动规则"}
    if in_window and marked == "yes":
        return {"state": "yes", "days": act["days"], "reason": f"支付日在范围内且有活动标识，适用{act['name']}"}
    missing = []
    if in_window is None:
        missing.append("支付时间")
    if marked == "unknown":
        missing.append("活动标识")
    return {"state": "unknown", "reason": "待核实：" + "、".join(missing)}


def evaluate(paid, marked, signed_list, applied, rules) -> dict:
    act = activity_state(paid, marked, rules)
    base_days = rules["base"]["days"]
    if act["state"] == "yes":
        limits = [("活动规则", act["days"])]
    elif act["state"] == "no":
        limits = [("基础政策", base_days)]
    else:
        limits = [("若适用活动规则", rules["activities"][0]["days"]), ("若按基础政策", base_days)]

    rows = []
    for signed in signed_list:
        elapsed = (applied - signed).days
        for label, limit in limits:
            if elapsed < 0:
                verdict = "日期矛盾"
            else:
                # 资料未说明期限最后一天是否含当日：恰好等于期限天数时不下结论
                verdict = "期限内" if elapsed < limit else ("临界日" if elapsed == limit else "已超期")
            rows.append({
                "signed": signed.isoformat(),
                "elapsed_days": elapsed,
                "rule": label,
                "limit_days": limit,
                "deadline": (signed + timedelta(days=limit)).isoformat(),
                "verdict": verdict,
            })
    verdicts = {r["verdict"] for r in rows}
    conclusive = act["state"] != "unknown" and len(verdicts) == 1 and "日期矛盾" not in verdicts
    if len(signed_list) > 1 and len(verdicts) > 1:
        note = "不同签收日期得出不同结论，须记录双方说法并转人工核实物流，不能择一计算"
    elif act["state"] == "unknown":
        note = "活动条件未核实，期限结论不确定"
    elif "日期矛盾" in verdicts:
        note = "申请日早于签收日，日期记录有误，转人工核实"
    elif "临界日" in verdicts:
        note = "申请日恰为期限最后一天，资料未说明是否含当日，转人工确认"
        conclusive = False
    else:
        note = "期限仅是条件之一，仍需商品完好、不影响二次销售，并以售后核验为准"
    return {"activity": act, "results": rows, "conclusive": conclusive, "note": note}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paid", required=True)
    ap.add_argument("--marked", required=True, choices=["yes", "no", "unknown"])
    ap.add_argument("--signed", required=True, action="append")
    ap.add_argument("--applied", required=True)
    try:
        args = ap.parse_args(argv)
        paid = None if args.paid == "unknown" else parse_date(args.paid)
        signed = [parse_date(s) for s in args.signed]
        applied = parse_date(args.applied)
        rules = json.loads(RULES.read_text(encoding="utf-8"))
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f"错误：{e}", file=sys.stderr)
        return 2
    print(json.dumps(evaluate(paid, args.marked, signed, applied, rules), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
