import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_discovery as bd  # noqa: E402
import seo_enhance as se  # noqa: E402
import site_pages as sp  # noqa: E402

HEAD = ('<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><title>{t}</title>'
        '<meta name="description" content="{d}"><link rel="canonical" href="https://www.preventloss.org/articles/x.html">'
        '<meta property="og:title" content="Og title"><meta property="article:section" content="Cost Control">'
        '<script type="application/ld+json">{{"@context":"https://schema.org","@type":"Article","headline":"H","datePublished":"2026-06-01"}}</script>'
        '</head><body></body></html>')


class EnhanceTests(unittest.TestCase):
    def run_enhance(self, title="Short title", desc="Short description."):
        return se.enhance("articles/x.html", HEAD.format(t=title, d=desc), listing={"x": "cost-control"})

    def test_canonical_is_normalised_to_the_apex_host(self):
        out = self.run_enhance()
        self.assertIn('<link rel="canonical" href="https://preventloss.org/articles/x.html" />', out)
        self.assertNotIn("www.preventloss.org", out)

    def test_social_robots_and_theme_tags_are_added(self):
        out = self.run_enhance()
        for needle in ("max-image-preview:large", "og:image", "summary_large_image", "twitter:image", "theme-color", "apple-touch-icon", "application/rss+xml"):
            self.assertIn(needle, out)
        self.assertIn("/assets/images/og/cost-control.png", out)

    def test_long_description_is_trimmed_without_breaking_words(self):
        long = "First useful sentence about shrink controls. " + "Another sentence that keeps going on and on about controls. " * 6
        out = self.run_enhance(desc=long)
        desc = re.search(r'name="description" content="([^"]*)"', out).group(1)
        self.assertLessEqual(len(desc), 160)
        self.assertTrue(desc.endswith("."))

    def test_article_schema_is_enriched_and_breadcrumbs_added(self):
        out = self.run_enhance()
        blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', out, re.S)]
        article = next(b for b in blocks if b["@type"] == "Article")
        self.assertIn("image", article)
        self.assertEqual(article["publisher"]["logo"]["width"], 500)
        crumbs = next(b for b in blocks if b["@type"] == "BreadcrumbList")
        self.assertEqual(crumbs["itemListElement"][2]["item"], "https://preventloss.org/categories/cost-control.html")

    def test_enhance_is_idempotent(self):
        once = self.run_enhance()
        self.assertEqual(se.enhance("articles/x.html", once, listing={"x": "cost-control"}), once)

    def test_graph_style_json_ld_is_understood(self):
        page = HEAD.format(t="T", d="D").replace('{"@context":"https://schema.org","@type":"Article","headline":"H","datePublished":"2026-06-01"}',
                                               '{"@context":"https://schema.org","@graph":[{"@type":"Article","headline":"H","datePublished":"2026-06-01"}]}')
        out = se.enhance("articles/x.html", page, listing={"x": "cost-control"})
        self.assertIn("BreadcrumbList", out)


class DiscoveryTests(unittest.TestCase):
    def test_feed_and_llms_are_well_formed_for_real_site(self):
        import xml.etree.ElementTree as ET
        items = bd.read_articles()
        self.assertGreater(len(items), 30)
        root = ET.fromstring(bd.build_feed(items))
        self.assertLessEqual(len(root.findall("./channel/item")), 30)
        llms = bd.build_llms(items)
        self.assertTrue(llms.startswith("# PreventLoss.org"))
        self.assertIn("/categories/loss-prevention.html", llms)

    def test_every_category_hub_matches_the_listing_counts(self):
        cards = bd.listing_cards()
        listing = (ROOT / "articles" / "index.html").read_text(encoding="utf-8")
        total, counts = sp.listing_counts(listing)
        items = bd.read_articles()
        template = listing
        for slug, name, desc in bd.CATEGORIES:
            if not cards.get(slug.lower()):
                continue
            page = bd.hub_page(template, slug, name, desc, cards[slug.lower()], items, {s: len(cards.get(s.lower(), [])) for s, _, _ in bd.CATEGORIES}, total)
            self.assertEqual(page.count('class="article-card'), counts[slug.lower()])
            ld = json.loads(re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)[0])
            self.assertEqual(ld["mainEntity"]["numberOfItems"], counts[slug.lower()])
            self.assertIn(f'href="https://preventloss.org/categories/{slug}.html"'.replace("href=", "").strip('"'), page)

    def test_sitemap_upsert_adds_then_updates(self):
        text = "<urlset>\n</urlset>"
        text = bd.upsert_sitemap(text, "https://preventloss.org/categories/a.html", "2026-12-01")
        text = bd.upsert_sitemap(text, "https://preventloss.org/categories/a.html", "2026-12-16")
        self.assertEqual(text.count("<url>"), 1)
        self.assertIn("2026-12-16", text)

    def test_related_links_exclude_self_and_stay_in_category(self):
        listing = (ROOT / "articles" / "index.html").read_text(encoding="utf-8")
        links = sp.related_links(listing, "Loss Prevention", "employee-theft-prevention", limit=4)
        self.assertEqual(len(links), 4)
        self.assertFalse(any(h.endswith("/employee-theft-prevention.html") for h, _ in links))


if __name__ == "__main__":
    unittest.main()
