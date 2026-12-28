"""单元测试：URL 归一化、Markdown 转换、文章解析、配置校验。"""
import json
import unittest
from pathlib import Path

from tests.helpers import BIZ, TZ, article_url, good_page, short_page, tmpdir
from wxmon import article as A
from wxmon.config import ConfigError, load_config
from wxmon.markdown import html_to_markdown, visible_chars
from wxmon.urls import article_key, canonical_url


class UrlTests(unittest.TestCase):
    def test_key_ignores_volatile_params(self):
        a = article_key(f"http://mp.weixin.qq.com/s?__biz={BIZ}&mid=1&idx=1&sn=a&chksm=x#rd")
        b = article_key(f"https://mp.weixin.qq.com/s?__biz={BIZ}&mid=1&idx=1&sn=b&scene=21&chksm=y")
        self.assertEqual(a, b)
        self.assertEqual(a, f"{BIZ}:1:1")

    def test_different_idx_is_different_article(self):
        self.assertNotEqual(article_key(f"https://mp.weixin.qq.com/s?__biz={BIZ}&mid=1&idx=1"),
                            article_key(f"https://mp.weixin.qq.com/s?__biz={BIZ}&mid=1&idx=2"))

    def test_short_link_and_foreign_host(self):
        self.assertEqual(article_key("https://mp.weixin.qq.com/s/85rCpAsea0GKBwnqIB4Cqw"), "s:85rCpAsea0GKBwnqIB4Cqw")
        self.assertIsNone(article_key("https://example.com/s/abc"))
        self.assertIsNone(article_key("https://mp.weixin.qq.com/s?__biz=x"))

    def test_canonical_keeps_chksm_and_drops_fragment(self):
        u = canonical_url(article_url(5, "keepme"))
        self.assertTrue(u.startswith("https://") and "chksm=keepme" in u and "#" not in u)


class MarkdownTests(unittest.TestCase):
    def test_image_uses_data_src_and_noise_dropped(self):
        md, n = html_to_markdown('<div id="js_content"><p>你好</p><img data-src="https://x/y.png"/>'
                                 '<script>evil()</script><strong></strong></div><div>外部</div>')
        self.assertIn("![](https://x/y.png)", md)
        self.assertEqual(n, 1)
        self.assertNotIn("evil", md)
        self.assertNotIn("外部", md)
        self.assertNotIn("****", md)

    def test_table_pipe_escaped_and_bold_normalized(self):
        md, _ = html_to_markdown('<div id="js_content"><table><tr><td><strong>产品 </strong></td><td>a|b</td></tr>'
                                 '<tr><td>x</td><td>y</td></tr></table></div>')
        self.assertIn("| **产品** | a\\|b |", md)
        self.assertIn("| --- | --- |", md)

    def test_visible_chars_ignores_urls_and_images(self):
        self.assertEqual(visible_chars("![a](https://long.example/xxxxxxxx)\n[文字](https://u)\n"), 2)


class ParseTests(unittest.TestCase):
    def test_real_fixture_parses_all_metadata(self):
        out = A.parse_article(good_page(), article_url(2649627085), TZ, 300)
        a = out.article
        self.assertEqual(out.kind, A.OK)
        self.assertEqual((a.account_name, a.account_id), ("飞致云", "gh_e9f500d98184"))
        self.assertEqual(a.published, "2026-10-30T14:00+08:00")
        self.assertIn("飞致云开源社区月度动态报告", a.title)
        self.assertGreater(a.body_chars, 3000)
        self.assertIn("| **产品** |", a.body_md)

    def test_short_body_is_partial(self):
        self.assertEqual(A.parse_article(short_page(), article_url(1), TZ, 300).kind, A.PARTIAL)

    def test_missing_body_is_parse_error(self):
        self.assertEqual(A.parse_article("<html>nothing</html>", article_url(1), TZ, 300).kind, A.PARSE)


class ConfigTests(unittest.TestCase):
    def _load(self, obj):
        with tmpdir() as d:
            p = Path(d) / "sources.json"
            p.write_text(json.dumps(obj), encoding="utf-8")
            return load_config(p)

    def test_valid(self):
        cfg = self._load({"sources": [{"id": "a", "biz": "b", "queries": ["q"]}]})
        self.assertEqual(cfg.sources[0].id, "a")
        self.assertEqual(cfg.output_dir.name, "output")

    def test_rejects_bad_input(self):
        bad = [{"sources": [{"id": "A B", "biz": "b", "queries": ["q"]}]},
               {"sources": [{"id": "a", "biz": "", "queries": ["q"]}]},
               {"sources": [{"id": "a", "biz": "b", "queries": []}]},
               {"sources": [{"id": "a", "biz": "b", "queries": ["q"]}, {"id": "a", "biz": "c", "queries": ["q"]}]},
               {"sources": [{"id": "a", "biz": "b", "queries": ["q"], "enabled": False}]}]
        for obj in bad:
            with self.assertRaises(ConfigError, msg=str(obj)):
                self._load(obj)

    def test_missing_and_malformed_file(self):
        with tmpdir() as d:
            with self.assertRaises(ConfigError):
                load_config(Path(d) / "nope.json")
            (Path(d) / "bad.json").write_text("{", encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(Path(d) / "bad.json")


if __name__ == "__main__":
    unittest.main()
