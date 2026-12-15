import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("daily_publish", ROOT / "scripts" / "daily_publish.py")
daily_publish = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(daily_publish)


class CuratedSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = daily_publish.load_source_catalog()

    def selected(self, ids):
        return [
            {
                "id": source_id,
                "name": self.catalog[source_id]["name"],
                "url": self.catalog[source_id]["url"],
                "supports": self.catalog[source_id]["supports"],
            }
            for source_id in ids
        ]

    def test_catalog_has_unique_https_sources(self):
        self.assertGreaterEqual(len(self.catalog), 3)
        self.assertEqual(len(self.catalog), len(set(self.catalog)))
        for item in self.catalog.values():
            self.assertTrue(item["url"].startswith("https://"))

    def test_three_approved_sources_pass(self):
        ids = ["gao-green-book", "gao-fraud-framework", "sba-manage"]
        self.assertEqual(len(daily_publish.validate_sources(self.selected(ids), self.catalog, "Cost Control")), 3)

    def test_inventory_category_allowlist_excludes_general_control_sources(self):
        allowlist = daily_publish.eligible_sources_by_category(self.catalog)
        inventory_ids = {item["id"] for item in allowlist["Inventory Management"]}
        self.assertIn("gao-inventory", inventory_ids)
        self.assertIn("fda-traceability-faq", inventory_ids)
        self.assertNotIn("gao-green-book", inventory_ids)
        self.assertNotIn("gao-fraud-framework", inventory_ids)

    def test_source_must_match_article_category(self):
        ids = ["gao-green-book", "gao-fraud-framework", "gao-inventory"]
        with self.assertRaises(SystemExit):
            daily_publish.validate_sources(self.selected(ids), self.catalog, "Cost Control")

    def test_published_support_text_comes_from_catalog(self):
        ids = ["gao-green-book", "gao-fraud-framework", "sba-manage"]
        sources = self.selected(ids)
        sources[0]["supports"] = "Model-invented description"
        daily_publish.validate_sources(sources, self.catalog, "Cost Control")
        self.assertEqual(sources[0]["supports"], self.catalog[ids[0]]["supports"])

    def test_unapproved_source_is_rejected(self):
        sources = self.selected(list(self.catalog)[:3])
        sources[0]["url"] = "https://www.example.com/fake-reference"
        with self.assertRaises(SystemExit):
            daily_publish.validate_sources(sources, self.catalog)

    def test_modified_source_title_is_rejected(self):
        sources = self.selected(list(self.catalog)[:3])
        sources[0]["name"] = "Invented source name"
        with self.assertRaises(SystemExit):
            daily_publish.validate_sources(sources, self.catalog)

    def test_duplicate_source_is_rejected(self):
        ids = list(self.catalog)[:2]
        with self.assertRaises(SystemExit):
            daily_publish.validate_sources(self.selected(ids + [ids[0]]), self.catalog)

    def test_fewer_than_three_sources_is_rejected(self):
        with self.assertRaises(SystemExit):
            daily_publish.validate_sources(self.selected(list(self.catalog)[:2]), self.catalog)


if __name__ == "__main__":
    unittest.main()
