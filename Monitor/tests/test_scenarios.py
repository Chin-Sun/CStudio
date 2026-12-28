"""场景测试：通过 run_once（生产入口）驱动，用假 HTTP 注入各种失败，断言产物与状态。"""
import json
import unittest
from datetime import timedelta
from pathlib import Path

from tests.helpers import (BIZ, BLOCKED, CAPTCHA_URL, EMPTY, NOW, FakeWeb, article_url, good_page,
                           make_cfg, short_page, sogou_page, tmpdir)
from wxmon.runner import run_once, set_summary
from wxmon.state import State, StateError

U1, U2 = article_url(101), article_url(102)
SOGOU = "sogou.com/iweixin"


def run(cfg, web, day=0, **kw):
    return run_once(cfg, NOW + timedelta(days=day), get=web, sleep=lambda s: None, **kw)


def md_files(cfg):
    return sorted((cfg.output_dir / "articles").rglob("*.md"))


class DedupTests(unittest.TestCase):
    def test_second_run_makes_no_new_files_and_no_article_requests(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d))
            web = FakeWeb().on(SOGOU, sogou_page([U1, U2])).on("mid=101", good_page()).on("mid=102", good_page())
            r1 = run(cfg, web)
            self.assertEqual(len(r1["new"]), 2)
            self.assertEqual(len(md_files(cfg)), 2)
            web.calls.clear()
            r2 = run(cfg, web, day=1)
            self.assertEqual(r2["new"], [])
            self.assertEqual(r2["stats"]["skipped_known"], 2)
            self.assertEqual(web.article_calls(), [])  # 已处理的文章不再请求
            self.assertEqual(len(md_files(cfg)), 2)
            self.assertIn("今天没有发现新文章", (cfg.output_dir / "digest" / "2026-12-03.md").read_text(encoding="utf-8"))

    def test_same_article_with_different_params_is_not_reprocessed(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d))
            web = FakeWeb().on(SOGOU, sogou_page([article_url(101, "AAA")])).on("mid=101", good_page())
            run(cfg, web)
            web2 = FakeWeb().on(SOGOU, sogou_page([article_url(101, "BBB") + "&scene=21"])).on("mid=101", good_page())
            self.assertEqual(run(cfg, web2, day=1)["new"], [])
            self.assertEqual(len(md_files(cfg)), 1)

    def test_inbox_and_sogou_overlap_processed_once(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[U1, "垃圾行", "# 注释"])
            web = FakeWeb().on(SOGOU, sogou_page([U1])).on("mid=101", good_page())
            r = run(cfg, web)
            self.assertEqual(len(r["new"]), 1)
            self.assertTrue(any("垃圾行" in n for n in r["notes"]))


class FilterTests(unittest.TestCase):
    def test_third_party_articles_from_sogou_are_dropped(self):
        other = "http://mp.weixin.qq.com/s?__biz=OTHERBIZ&mid=9&idx=1&sn=x&chksm=y"
        with tmpdir() as d:
            cfg = make_cfg(Path(d))
            web = FakeWeb().on(SOGOU, sogou_page([U1], extra_biz_url=other)).on("mid=101", good_page())
            r = run(cfg, web)
            self.assertEqual(len(r["new"]), 1)
            self.assertFalse(any("OTHERBIZ" in c for c in web.article_calls()))

    def test_account_id_mismatch_is_rejected_and_not_saved(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), user_name="gh_someone_else")
            web = FakeWeb().on(SOGOU, sogou_page([U1])).on("mid=101", good_page())
            r = run(cfg, web)
            self.assertEqual(r["new"], [])
            self.assertEqual(md_files(cfg), [])
            self.assertTrue(any("账号不匹配" in n for n in r["notes"]))
            web.calls.clear()
            run(cfg, web, day=1)
            self.assertEqual(web.article_calls(), [])  # 被拒的文章不再反复请求


class FailureTests(unittest.TestCase):
    def test_captcha_is_retried_next_day_without_burning_attempts(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[U1])
            cap = FakeWeb().on("mid=101", "<title>验证</title>", final_url=CAPTCHA_URL)
            for day in range(5):
                r = run(cfg, cap, day=day, use_sogou=False)
                self.assertEqual(r["stats"]["pending"], 1)
            st = State(cfg.state_path)
            self.assertEqual(st.articles[next(iter(st.articles))]["status"], "pending")
            ok = FakeWeb().on("mid=101", good_page())
            self.assertEqual(len(run(cfg, ok, day=5, use_sogou=False)["new"]), 1)

    def test_deleted_article_is_final_and_not_retried(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[U1])
            web = FakeWeb().on("mid=101", "<html><body>该内容已被发布者删除</body></html>")
            r = run(cfg, web, use_sogou=False)
            self.assertEqual((r["stats"]["failed"], md_files(cfg)), (1, []))
            web.calls.clear()
            run(cfg, web, day=1, use_sogou=False)
            self.assertEqual(web.calls, [])

    def test_network_error_keeps_pending_and_other_articles_still_processed(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[U1, U2])
            web = FakeWeb().on("mid=101", error="TimeoutError: x", status=None).on("mid=102", good_page())
            r = run(cfg, web, use_sogou=False)
            self.assertEqual((len(r["new"]), r["stats"]["pending"]), (1, 1))

    def test_partial_body_retries_then_saves_flagged_incomplete(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[U1], max_attempts=3)
            web = FakeWeb().on("mid=101", short_page())
            for day in (0, 1):
                r = run(cfg, web, day=day, use_sogou=False)
                self.assertEqual((r["new"], md_files(cfg)), ([], []))
            r = run(cfg, web, day=2, use_sogou=False)
            self.assertEqual(len(r["new"]), 1)
            text = md_files(cfg)[0].read_text(encoding="utf-8")
            self.assertIn("complete: false", text)
            self.assertIn("正文可能不完整", text)
            web.calls.clear()
            run(cfg, web, day=3, use_sogou=False)
            self.assertEqual(web.calls, [])

    def test_unparseable_page_gives_up_after_max_attempts(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[U1], max_attempts=2)
            web = FakeWeb().on("mid=101", "<html>weird</html>")
            run(cfg, web, use_sogou=False)
            run(cfg, web, day=1, use_sogou=False)
            web.calls.clear()
            run(cfg, web, day=2, use_sogou=False)
            self.assertEqual(web.calls, [])

    def test_sogou_blocked_is_reported_not_silently_success(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d))
            r = run(cfg, FakeWeb().on(SOGOU, BLOCKED))
            self.assertEqual(r["new"], [])
            self.assertTrue(any("无法确认今天是否有新文章" in n for n in r["notes"]))
            self.assertTrue(any(x["status"] == "blocked" for x in r["discover"]))

    def test_sogou_blocked_but_inbox_still_works(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[U1])
            web = FakeWeb().on(SOGOU, BLOCKED).on("mid=101", good_page())
            r = run(cfg, web)
            self.assertEqual(len(r["new"]), 1)
            self.assertFalse(any("无法确认" in n for n in r["notes"]))

    def test_sogou_empty_result_is_a_normal_no_news_day(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d))
            r = run(cfg, FakeWeb().on(SOGOU, EMPTY))
            self.assertEqual((r["new"], r["notes"]), ([], []))

    def test_corrupt_state_aborts_without_overwriting(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[U1])
            cfg.output_dir.mkdir(parents=True)
            cfg.state_path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(StateError):
                run(cfg, FakeWeb().on("mid=101", good_page()), use_sogou=False)
            self.assertEqual(cfg.state_path.read_text(encoding="utf-8"), "{broken")

    def test_per_run_fetch_cap(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[article_url(i) for i in range(1, 6)], max_fetch_per_run=2)
            web = FakeWeb()
            for i in range(1, 6):
                web.on(f"mid={i}&", good_page())
            r = run(cfg, web, use_sogou=False)
            self.assertEqual(len(r["new"]), 2)
            self.assertTrue(any("超过单次上限" in n for n in r["notes"]))


class OutputTests(unittest.TestCase):
    def test_article_file_has_required_fields_and_source(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[U1])
            run(cfg, FakeWeb().on("mid=101", good_page()), use_sogou=False)
            text = md_files(cfg)[0].read_text(encoding="utf-8")
            for needle in ('title: "飞致云开源社区月度动态报告', 'published: "2026-10-30T14:00+08:00"',
                           "source_url: \"https://mp.weixin.qq.com/s?__biz=" + BIZ, "complete: true",
                           "<!-- summary:start -->", "## 正文", "| **产品** |"):
                self.assertIn(needle, text)
            self.assertNotIn("<section", text)
            self.assertNotIn("style=", text)

    def test_set_summary_replaces_only_summary_and_updates_digest(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d), inbox=[U1])
            r = run(cfg, FakeWeb().on("mid=101", good_page()), use_sogou=False)
            key = r["new"][0]
            before = md_files(cfg)[0].read_text(encoding="utf-8")
            body_before = before.split("## 正文", 1)[1]
            set_summary(cfg, key, "这是模型写的摘要。", NOW)
            after = md_files(cfg)[0].read_text(encoding="utf-8")
            self.assertIn("这是模型写的摘要。", after)
            self.assertIn('summary_source: "llm"', after)
            self.assertEqual(after.split("## 正文", 1)[1], body_before)
            self.assertIn("这是模型写的摘要。", (cfg.output_dir / "digest" / "2026-12-02.md").read_text(encoding="utf-8"))

    def test_set_summary_unknown_key_fails(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d))
            with self.assertRaises(KeyError):
                set_summary(cfg, "nope", "x", NOW)

    def test_run_record_written(self):
        with tmpdir() as d:
            cfg = make_cfg(Path(d))
            run(cfg, FakeWeb().on(SOGOU, EMPTY))
            rec = json.loads(next((cfg.output_dir / "runs").glob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual(rec["stats"]["sources_checked"], 1)
            self.assertEqual(rec["discover"][0]["status"], "empty")


if __name__ == "__main__":
    unittest.main()
