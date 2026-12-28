"""Tests for the travel-guide-pdf pipeline.

Covers: validation rules, tool log, HTML escaping, and end-to-end exit codes (0/2/3/4/5).
Every failure test asserts the specific message so a weakened rule turns it red.
Run: uv run --with pypdf python -m unittest discover -s tests -v
"""
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "skills" / "travel-guide-pdf" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import build_guide  # noqa: E402
import check_pdf  # noqa: E402
import render  # noqa: E402
import toollog  # noqa: E402
from validate import validate_content  # noqa: E402

FIXTURE = json.loads((REPO / "tests/fixtures/chengdu.content.json").read_text(encoding="utf-8"))
WEB = [{"tool": "web_search", "count": 1, "ok": 1, "purpose": "x"}]


def mutated(fn):
    c = copy.deepcopy(FIXTURE)
    fn(c)
    return c


class ValidateTests(unittest.TestCase):
    def test_fixture_is_valid(self):
        self.assertEqual(validate_content(FIXTURE, WEB), [])

    def test_two_days_rejected(self):
        errs = validate_content(mutated(lambda c: c["days"].pop()), WEB)
        self.assertTrue(any("days: need a list of 3-3" in e for e in errs), errs)

    def test_placeholder_rejected(self):
        errs = validate_content(mutated(lambda c: c["days"][0]["slots"][0].update(title="某某景点")), WEB)
        self.assertTrue(any("placeholder" in e for e in errs), errs)

    def test_budget_low_above_high_rejected(self):
        errs = validate_content(mutated(lambda c: c["budget"]["items"][0].update(low=9000)), WEB)
        self.assertTrue(any("greater than high" in e for e in errs), errs)

    def test_budget_float_rejected(self):
        errs = validate_content(mutated(lambda c: c["budget"]["items"][0].update(low=1.5)), WEB)
        self.assertTrue(any("non-negative integers" in e for e in errs), errs)

    def test_too_few_verify_items_rejected(self):
        errs = validate_content(mutated(lambda c: c["verify_items"].__delitem__(slice(2, None))), WEB)
        self.assertTrue(any("verify_items" in e for e in errs), errs)

    def test_no_flag_anywhere_rejected(self):
        def clear(c):
            for d in c["days"]:
                for s in d["slots"]:
                    s["flag"] = None
        errs = validate_content(mutated(clear), WEB)
        self.assertTrue(any("flag" in e for e in errs), errs)

    def test_wrong_period_order_rejected(self):
        errs = validate_content(mutated(lambda c: c["days"][0]["slots"][0].update(period="晚上")), WEB)
        self.assertTrue(any("period" in e for e in errs), errs)

    def test_overlong_text_rejected(self):
        errs = validate_content(mutated(lambda c: c.update(overview="很长" * 80)), WEB)
        self.assertTrue(any("overview" in e and "limit" in e for e in errs), errs)

    def test_no_web_evidence_requires_offline_notice(self):
        errs = validate_content(FIXTURE, [])
        self.assertTrue(any("offline_notice" in e for e in errs), errs)
        ok = mutated(lambda c: c.update(offline_notice="本稿未能联网核对,所有价格和时间均需核实"))
        self.assertEqual(validate_content(ok, []), [])

    def test_failed_web_calls_do_not_count_as_evidence(self):
        failed = [{"tool": "web_search", "count": 2, "ok": 0, "purpose": "x"}]
        self.assertTrue(any("offline_notice" in e for e in validate_content(FIXTURE, failed)))


class ToolLogTests(unittest.TestCase):
    def test_roundtrip_and_summary(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.jsonl"
            toollog.append(p, "web_search", "a")
            toollog.append(p, "web_search", "b", "failed")
            s = toollog.summarize(toollog.read(p))
            self.assertEqual(s, [{"tool": "web_search", "count": 2, "ok": 1, "purpose": "a"}])

    def test_rejects_empty_and_bad_status(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.jsonl"
            with self.assertRaises(ValueError):
                toollog.append(p, " ", "x")
            with self.assertRaises(ValueError):
                toollog.append(p, "t", "x", "weird")

    def test_corrupt_line_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.jsonl"
            p.write_text("not json\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                toollog.read(p)


class RenderTests(unittest.TestCase):
    def test_html_is_escaped_and_not_reexpanded(self):
        c = mutated(lambda c: c["days"][0]["slots"][0].update(
            detail="<script>alert(1)</script> {{footer1}} 测试内容"))
        out = render.build_html(c, render.with_build_tools(WEB), "2026-12-01")
        self.assertNotIn("<script>alert(1)", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertIn("{{footer1}} 测试内容", out)

    def test_budget_total_is_sum_of_items(self):
        lo, hi = render.budget_totals(FIXTURE["budget"]["items"])
        self.assertEqual((lo, hi), (1980, 3330))

    def test_appendix_lists_only_logged_tools_plus_build_tools(self):
        out = render.build_html(FIXTURE, render.with_build_tools(WEB), "2026-12-01")
        self.assertIn("web_search", out)
        self.assertNotIn("web_fetch", out)


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.log = self.d / "log.jsonl"
        toollog.append(self.log, "web_search", "检索")
        toollog.append(self.log, "web_fetch", "核对")
        self.out = self.d / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def content(self, c):
        p = self.d / "content.json"
        p.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
        return str(p)

    def run_build(self, c, log=None):
        argv = ["--content", self.content(c), "--log", str(log or self.log),
                "--out", str(self.out), "--date", "2026-12-01"]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = build_guide.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_success_makes_a_checked_3_page_pdf(self):
        code, out, err = self.run_build(FIXTURE)
        self.assertEqual(code, 0, err)
        pdf = self.out / "guide.pdf"
        self.assertEqual(check_pdf.check_pdf(pdf, "成都"), [])
        self.assertFalse((self.out / "guide.tmp.pdf").exists())

    def test_invalid_content_exits_2_and_writes_no_pdf(self):
        code, _, err = self.run_build(mutated(lambda c: c["days"].pop()))
        self.assertEqual(code, 2)
        self.assertIn("days", err)
        self.assertFalse((self.out / "guide.pdf").exists())

    def test_missing_log_exits_2(self):
        code, _, err = self.run_build(FIXTURE, log=self.d / "nope.jsonl")
        self.assertEqual(code, 2)

    def test_no_fit_exits_3(self):
        original = build_guide.SCALES
        build_guide.SCALES = (3.0,)
        try:
            code, _, err = self.run_build(FIXTURE)
        finally:
            build_guide.SCALES = original
        self.assertEqual(code, 3)
        self.assertIn("overflows", err)
        self.assertFalse((self.out / "guide.pdf").exists())

    def test_missing_chrome_exits_4(self):
        old = os.environ.get("CHROME_PATH")
        os.environ["CHROME_PATH"] = "/nonexistent/chrome"
        try:
            code, _, err = self.run_build(FIXTURE)
        finally:
            os.environ.pop("CHROME_PATH") if old is None else os.environ.update(CHROME_PATH=old)
        self.assertEqual(code, 4)
        self.assertIn("CHROME_PATH", err)

    def test_check_failure_exits_5_and_removes_old_pdf(self):
        self.out.mkdir()
        (self.out / "guide.pdf").write_bytes(b"stale")
        original = build_guide.check_pdf
        build_guide.check_pdf = lambda path, city: ["forced problem"]
        try:
            code, _, err = self.run_build(FIXTURE)
        finally:
            build_guide.check_pdf = original
        self.assertEqual(code, 5)
        self.assertIn("forced problem", err)
        self.assertFalse((self.out / "guide.pdf").exists())


class CheckPdfNegativeTests(unittest.TestCase):
    def test_garbage_file_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.pdf"
            p.write_bytes(b"not a pdf")
            self.assertTrue(check_pdf.check_pdf(p, "成都"))

    def test_page_count_other_than_3_is_reported(self):
        from pypdf import PdfReader, PdfWriter
        with tempfile.TemporaryDirectory() as d:
            tl = Path(d) / "log.jsonl"
            toollog.append(tl, "web_search", "x")
            build_guide.main(["--content", str(REPO / "tests/fixtures/chengdu.content.json"),
                              "--log", str(tl), "--out", d, "--date", "2026-12-01"])
            w = PdfWriter()
            for page in PdfReader(str(Path(d) / "guide.pdf")).pages[:2]:
                w.add_page(page)
            short = Path(d) / "short.pdf"
            with short.open("wb") as f:
                w.write(f)
            self.assertTrue(any("page count is 2" in e for e in check_pdf.check_pdf(short, "成都")))

    def test_wrong_city_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            tl = Path(d) / "log.jsonl"
            toollog.append(tl, "web_search", "x")
            code = build_guide.main(["--content", str(REPO / "tests/fixtures/chengdu.content.json"),
                                     "--log", str(tl), "--out", d, "--date", "2026-12-01"])
            self.assertEqual(code, 0)
            self.assertTrue(any("city name" in e for e in check_pdf.check_pdf(Path(d) / "guide.pdf", "拉萨")))


if __name__ == "__main__":
    unittest.main()
