"""check_window.py 的用例测试：覆盖 04_客服测试案例 中涉及日期判断的案例，以及负例。
运行: python3 -m unittest discover -s tests -v
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "aftersales-qa" / "scripts" / "check_window.py"


def run(*args):
    p = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)
    return p.returncode, (json.loads(p.stdout) if p.returncode == 0 else p.stderr)


class CaseTests(unittest.TestCase):
    def test_A_activity_day10_within_15(self):
        code, r = run("--paid", "2026-11-03", "--marked", "yes", "--signed", "2026-11-06", "--applied", "2026-11-16")
        self.assertEqual(code, 0)
        self.assertEqual(r["activity"]["state"], "yes")
        row = r["results"][0]
        self.assertEqual((row["elapsed_days"], row["limit_days"], row["verdict"], row["deadline"]),
                         (10, 15, "期限内", "2026-11-21"))
        self.assertTrue(r["conclusive"])

    def test_B_non_activity_day10_over_7(self):
        _, r = run("--paid", "2026-10-28", "--marked", "no", "--signed", "2026-11-02", "--applied", "2026-11-12")
        self.assertEqual(r["activity"]["state"], "no")
        self.assertEqual((r["results"][0]["limit_days"], r["results"][0]["verdict"]), (7, "已超期"))

    def test_H_unmarked_item_in_activity_window_uses_base(self):
        _, r = run("--paid", "2026-11-08", "--marked", "no", "--signed", "2026-11-20", "--applied", "2026-11-30")
        self.assertEqual((r["results"][0]["limit_days"], r["results"][0]["elapsed_days"], r["results"][0]["verdict"]),
                         (7, 10, "已超期"))

    def test_I_disputed_signed_date_not_conclusive(self):
        _, r = run("--paid", "unknown", "--marked", "yes", "--signed", "2026-11-05", "--signed", "2026-11-10",
                   "--applied", "2026-11-22")
        self.assertFalse(r["conclusive"])
        by = {(x["signed"], x["rule"]): x for x in r["results"]}
        self.assertEqual(by[("2026-11-05", "若适用活动规则")]["elapsed_days"], 17)
        self.assertEqual(by[("2026-11-05", "若适用活动规则")]["verdict"], "已超期")
        self.assertEqual(by[("2026-11-10", "若适用活动规则")]["elapsed_days"], 12)
        self.assertEqual(by[("2026-11-10", "若适用活动规则")]["verdict"], "期限内")

    def test_K_pay_date_oct31_not_activity(self):
        _, r = run("--paid", "2026-10-31", "--marked", "yes", "--signed", "2026-11-05", "--applied", "2026-11-15")
        self.assertEqual(r["activity"]["state"], "no")
        self.assertEqual((r["results"][0]["limit_days"], r["results"][0]["verdict"]), (7, "已超期"))


class EdgeTests(unittest.TestCase):
    def test_pay_window_boundaries(self):
        for paid, expect in [("2026-11-01", "yes"), ("2026-11-30", "yes"), ("2026-12-01", "no")]:
            _, r = run("--paid", paid, "--marked", "yes", "--signed", "2026-12-02", "--applied", "2026-12-03")
            self.assertEqual(r["activity"]["state"], expect, paid)

    def test_deadline_day_is_not_decided(self):
        _, r = run("--paid", "2026-11-03", "--marked", "yes", "--signed", "2026-11-06", "--applied", "2026-11-21")
        self.assertEqual(r["results"][0]["verdict"], "临界日")
        self.assertFalse(r["conclusive"])

    def test_marked_unknown_is_not_conclusive(self):
        _, r = run("--paid", "2026-11-03", "--marked", "unknown", "--signed", "2026-11-06", "--applied", "2026-11-16")
        self.assertEqual(r["activity"]["state"], "unknown")
        self.assertFalse(r["conclusive"])

    def test_applied_before_signed(self):
        _, r = run("--paid", "2026-11-03", "--marked", "yes", "--signed", "2026-11-06", "--applied", "2026-11-05")
        self.assertEqual(r["results"][0]["verdict"], "日期矛盾")
        self.assertFalse(r["conclusive"])

    def test_bad_date_exits_2(self):
        code, err = run("--paid", "11-03", "--marked", "yes", "--signed", "2026-11-06", "--applied", "2026-11-16")
        self.assertEqual(code, 2)
        self.assertIn("YYYY-MM-DD", err)

    def test_rules_json_matches_source_text(self):
        """rules.json 的数字必须能在 references 原文里找到，改了资料忘改配置会变红。"""
        root = SCRIPT.parent.parent
        rules = json.loads((root / "rules.json").read_text(encoding="utf-8"))
        base = (root / "references" / "01_自营商城售后政策_V1.md").read_text(encoding="utf-8")
        act = (root / "references" / "02_双十一安心购补充规则.md").read_text(encoding="utf-8")
        self.assertIn(f"{rules['base']['days']} 个自然日", base)
        a = rules["activities"][0]
        self.assertIn(f"{a['days']} 个自然日", act)
        self.assertIn("2026 年 11 月 1 日至 11 月 30 日", act)
        self.assertEqual((a["pay_start"], a["pay_end"]), ("2026-11-01", "2026-11-30"))


if __name__ == "__main__":
    unittest.main()
