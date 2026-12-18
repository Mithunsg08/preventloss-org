import datetime as dt
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("submit_indexnow", ROOT / "scripts" / "submit_indexnow.py")
si = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(si)

SITEMAP = """<urlset>
<url><loc>https://preventloss.org/</loc><lastmod>2026-06-01</lastmod></url>
<url><loc>https://preventloss.org/articles/new.html</loc><lastmod>2026-12-15</lastmod></url>
<url><loc>https://preventloss.org/articles/old.html</loc><lastmod>2026-11-01</lastmod></url>
</urlset>"""


class IndexNowTests(unittest.TestCase):
    def test_file_paths_map_to_public_urls(self):
        self.assertEqual(si.url_for("index.html"), "https://preventloss.org/")
        self.assertEqual(si.url_for("articles/index.html"), "https://preventloss.org/articles/")
        self.assertEqual(si.url_for("articles/a.html"), "https://preventloss.org/articles/a.html")
        self.assertIsNone(si.url_for("sitemap.xml"))
        self.assertIsNone(si.url_for("scripts/daily_publish.py"))

    def test_only_recent_sitemap_entries_are_picked(self):
        urls = si.recent_sitemap_urls(SITEMAP, today=dt.date(2026, 12, 15))
        self.assertEqual(urls, ["https://preventloss.org/articles/new.html"])

    def test_url_list_always_has_hubs_and_no_duplicates(self):
        urls = si.build_url_list(["articles/new.html", "articles/index.html", "README.md"], SITEMAP.replace("2026-11-01", "2026-12-15"), today=dt.date(2026, 12, 15))
        self.assertEqual(urls[:2], ["https://preventloss.org/", "https://preventloss.org/articles/"])
        self.assertEqual(len(urls), len(set(urls)))
        self.assertIn("https://preventloss.org/articles/new.html", urls)
        self.assertIn("https://preventloss.org/articles/old.html", urls)


if __name__ == "__main__":
    unittest.main()
