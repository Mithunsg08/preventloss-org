import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import site_pages as sp  # noqa: E402

LISTING = (ROOT / "articles" / "index.html").read_text(encoding="utf-8")
HOME = (ROOT / "index.html").read_text(encoding="utf-8")


def card(n, cat="Cost Control"):
    return sp.listing_card(f"new-{n}", f"New article number {n}", "An excerpt.", cat, "Dec 2026", 7)


class ArticlesPageTests(unittest.TestCase):
    def test_new_card_goes_first_among_standard_cards(self):
        page = sp.insert_listing_card(LISTING, card(1))
        first = re.search(r"STANDARD ARTICLES.*?-->\s*<a class=\"article-card\"\s+href=\"([^\"]+)\"", page, re.S).group(1)
        self.assertEqual(first, "/articles/new-1.html")
        # featured cards stay above it
        self.assertLess(page.index("article-card featured"), page.index("/articles/new-1.html"))

    def test_case_study_uses_the_slug_the_page_styles_expect(self):
        self.assertIn('data-cat="Real-case-study"', sp.listing_card("x", "T", "E", "Real Case Study", "Dec 2026", 6))
        self.assertIn('[data-cat="Real-case-study"]', LISTING)

    def test_counts_match_cards_and_update_after_insert(self):
        total, counts = sp.listing_counts(LISTING)
        page = sp.insert_listing_card(LISTING, card(2, "Procurement"))
        total2, counts2 = sp.listing_counts(page)
        self.assertEqual(total2, total + 1)
        self.assertEqual(counts2["procurement"], counts["procurement"] + 1)
        page = sp.refresh_listing_counts(page)
        self.assertIn(f'<span class="pill-count">{total2}</span>', page)
        self.assertEqual(sp.refresh_listing_counts(page), page)  # idempotent

    def test_category_param_is_supported(self):
        self.assertIn("URLSearchParams(location.search).get('cat')", sp.refresh_listing_counts(LISTING))


class HomepageTests(unittest.TestCase):
    def test_recent_grid_keeps_newest_ten_and_featured_is_untouched(self):
        page = HOME
        for n in range(14):
            page = sp.insert_home_card(page, sp.home_card(f"new-{n}", f"New {n}", "Excerpt", "Loss Prevention", "Dec 2026", 6))
        self.assertEqual(sp.home_recent_count(page), 10)
        self.assertIn("/articles/new-13.html", page)      # newest kept
        self.assertNotIn("/articles/new-0.html", page)    # oldest dropped
        self.assertEqual(page.count('class="featured-article"'), 1)
        self.assertIn('href="/articles/what-is-loss-prevention.html" class="featured-article"', page)

    def test_same_article_is_not_duplicated(self):
        c = sp.home_card("dup", "Dup", "E", "Cost Control", "Dec 2026", 6)
        page = sp.insert_home_card(sp.insert_home_card(HOME, c), c)
        self.assertEqual(page.count('href="/articles/dup.html"'), 1)

    def test_category_counts_are_pluralised(self):
        page = sp.refresh_home_counts(HOME, {"loss-prevention": 1, "cost-control": 4})
        self.assertIn(">1 article<", page)
        self.assertIn(">4 articles<", page)
        self.assertIn(">0 articles<", page)

    def test_seventh_category_card_heading_and_balanced_grid(self):
        page = sp.ensure_home_case_study_card(HOME)
        self.assertEqual(page.count('class="cat-card"'), 7)
        self.assertIn('href="/categories/real-case-study.html" class="cat-card" data-c="cs"', page)
        self.assertIn("Seven topics. One goal.", page)
        self.assertNotIn("Six disciplines", page)
        self.assertIn("justify-content: center", page)
        self.assertIn('.cat-card[data-c="cs"]', page)
        self.assertEqual(sp.ensure_home_case_study_card(page), page)  # idempotent

    def test_case_study_count_is_filled_in(self):
        page = sp.refresh_home_counts(sp.ensure_home_case_study_card(HOME), {"real-case-study": 2, "loss-prevention": 19})
        self.assertRegex(page, r'(?s)real-case-study\.html".*?cat-count">2 articles<')

    def test_case_study_cards_have_colour_rules(self):
        page = sp.ensure_home_case_study_style(HOME)
        self.assertIn('.a-card[data-c="cs"]', page)
        self.assertEqual(sp.ensure_home_case_study_style(page), page)


if __name__ == "__main__":
    unittest.main()
