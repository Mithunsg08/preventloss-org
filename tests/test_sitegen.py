import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sitegen as sg  # noqa: E402


class SiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arts = sg.load_articles()
        cls.out = sg.render_site(cls.arts, sg.load_bodies(cls.arts))

    def test_every_article_listed_has_a_page_and_a_category(self):
        for a in self.arts:
            self.assertTrue((ROOT / "articles" / f'{a["slug"]}.html').exists() or f'articles/{a["slug"]}.html' in self.out, a["slug"])
            self.assertIn(a["category"], sg.NAME)

    def test_homepage_lists_ten_latest_and_seven_topics(self):
        home = self.out["index.html"]
        self.assertEqual(home.count('class="row__title"') - 1 - len(sg.CATEGORIES), 10)  # 10 latest (+1 featured, +7 topics)
        for slug, name, *_ in sg.CATEGORIES:
            self.assertIn(f'/categories/{slug}.html', home)
        self.assertIn(f'<dd>{len(self.arts)}</dd>', home)

    def test_topic_counts_add_up(self):
        counts = sg.counts_of(self.arts)
        self.assertEqual(sum(counts.values()), len(self.arts))
        for slug in counts:
            page = self.out[f"categories/{slug}.html"]
            self.assertEqual(page.count('class="row"'), counts[slug])

    def test_every_page_has_complete_seo_metadata(self):
        for rel, html in self.out.items():
            if not rel.endswith(".html") or rel == "404.html":
                continue
            for needle in ('rel="canonical"', 'property="og:image"', 'name="twitter:card"', 'name="robots"', 'application/ld+json', 'name="description"'):
                self.assertIn(needle, html, f"{rel} missing {needle}")
            self.assertNotIn("www.preventloss.org", html)
            for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
                json.loads(block)
            self.assertEqual(html.count("<h1"), 1, rel)

    def test_titles_and_descriptions_are_search_friendly(self):
        for rel, html in self.out.items():
            if not rel.endswith(".html") or rel == "404.html":
                continue
            title = re.search(r"<title>(.*?)</title>", html, re.S).group(1)
            desc = re.search(r'name="description" content="([^"]*)"', html).group(1)
            self.assertLessEqual(len(title), 100, rel)
            self.assertTrue(40 <= len(desc) <= 200, f"{rel}: description {len(desc)}")

    def test_feed_sitemap_and_llms_are_valid(self):
        feed = ET.fromstring(self.out["feed.xml"])
        self.assertLessEqual(len(feed.findall("./channel/item")), 30)
        urls = ET.fromstring(self.out["sitemap.xml"]).findall("{http://www.sitemaps.org/schemas/sitemap/0.9}url")
        self.assertEqual(len(urls), len(self.arts) + len(sg.CATEGORIES) + 5)
        llms = self.out["llms.txt"]
        self.assertTrue(llms.startswith("# PreventLoss.org"))
        self.assertIn("Mithun GS", llms)

    def test_about_page_says_who_chooses_topics_and_that_claude_built_it(self):
        about = self.out["about.html"]
        self.assertIn("Mithun GS", about)
        self.assertIn("loss prevention team", about)
        self.assertIn("Claude", about)
        self.assertIn("India&rsquo;s biggest quick-commerce", about)

    def test_no_unsourced_marketing_statistics_on_home(self):
        home = self.out["index.html"]
        self.assertNotIn("$1B", home)
        self.assertNotIn("~65%", home)

    def test_statement_moment_words_are_all_wrapped(self):
        home = self.out["index.html"]
        self.assertEqual(len(re.findall(r'<span class="w( key)?">', home)), len("Most losses are not dramatic. They are a dock door nobody checked, a return nobody questioned and a stock count nobody trusted.".split()))

    def test_legacy_pages_get_the_new_shell(self):
        import legacy
        sample = (ROOT / "articles" / "employee-theft-prevention.html").read_text(encoding="utf-8")
        again = legacy.reskin(sample)
        self.assertEqual(legacy.reskin(again), again)          # idempotent
        self.assertIn("/assets/css/legacy.css", again)
        self.assertIn('class="closing"', again)
        self.assertIn("About this article", again)

    def test_hidden_rows_really_hide(self):
        css = (ROOT / "assets/css/site.css").read_text(encoding="utf-8")
        self.assertIn("[hidden]{display:none!important}", css)   # .row sets display:grid, which would otherwise beat the hidden attribute

    def test_banner_script_no_longer_opens_popups(self):
        js = (ROOT / "banner.js").read_text(encoding="utf-8")
        for needle in ("setTimeout", "modal", "position:fixed", "bottom"):
            self.assertNotIn(needle, js)


if __name__ == "__main__":
    unittest.main()
