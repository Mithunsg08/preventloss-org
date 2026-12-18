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


def good_article(catalog_ids=("gao-green-book","gao-fraud-framework","sba-manage")):
    catalog = daily_publish.load_source_catalog()
    para = " ".join(["controls"] * 80)
    sections = [
        {"heading": f"Section {n}", "paragraphs": [para, para], "bullets": ["One", "Two"], "source_ids": [(n % 3) + 1]}
        for n in range(7)
    ]
    return {
        "title": "Operational Margin Erosion: A Practical Control Guide",
        "slug": "operational-margin-erosion-control-guide",
        "category": "Cost Control",
        "primary_keyword": "margin erosion",
        "secondary_keywords": ["cost control", "variance"],
        "meta_description": "A practical guide to finding and controlling margin erosion with clear ownership, evidence, exceptions and review cadence for operators.",
        "excerpt": "How operators find, investigate and control margin erosion with clear ownership, evidence and follow-up that actually closes the loop.",
        "key_takeaways": [
            "Margin erosion is usually found by comparing price, volume and mix against a clear standard.",
            "Every variance needs an owner, evidence and a dated follow-up or it will repeat.",
            "Small leaks across many lines often cost more than one visible failure.",
        ],
        "introduction": [para, para],
        "sections": sections,
        "faqs": [{"question": f"Question {n}?", "answer": "A useful answer."} for n in range(3)],
        "conclusion": [para],
        "sources": [
            {"id": i, "name": catalog[i]["name"], "url": catalog[i]["url"], "supports": catalog[i]["supports"]}
            for i in catalog_ids
        ],
        "editorial_review": {"score": 9, "unsupported_claims_removed": True},
    }


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = daily_publish.load_source_catalog()

    def test_quality_gate_error_is_a_catchable_system_exit(self):
        with self.assertRaises(SystemExit):
            daily_publish.stop("boom")
        try:
            daily_publish.stop("boom", fatal=True)
        except daily_publish.QualityGateError as e:
            self.assertTrue(e.fatal)
            self.assertEqual(e.msg, "boom")

    def test_model_json_with_markdown_fence_is_accepted(self):
        self.assertEqual(daily_publish.parse_model_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(daily_publish.parse_model_json('Here you go: {"a": 1} thanks'), {"a": 1})

    def test_truncated_model_json_is_a_retryable_gate_failure(self):
        with self.assertRaises(daily_publish.QualityGateError) as ctx:
            daily_publish.parse_model_json('{"title": "cut off', "MAX_TOKENS")
        self.assertFalse(ctx.exception.fatal)

    def test_every_roadmap_category_has_three_approved_sources(self):
        import json
        pools = daily_publish.eligible_sources_by_category(self.catalog)
        for topic in json.loads(daily_publish.TOPICS.read_text(encoding="utf-8")):
            self.assertIn(topic["category"], daily_publish.CATS)
            self.assertGreaterEqual(len(pools[topic["category"]]), 3, topic["category"])

    def test_next_topics_skips_published_and_rotates_categories(self):
        roadmap = [
            {"category": "Cost Control", "topic": "A"},
            {"category": "Cost Control", "topic": "B"},
            {"category": "Procurement", "topic": "C"},
        ]
        published = [{"category": "Cost Control", "topic": "A"}]
        picked = daily_publish.next_topics(roadmap, published, 3)
        self.assertEqual([t["topic"] for t in picked], ["C", "B"])

    def test_exhausted_roadmap_is_fatal(self):
        roadmap = [{"category": "Cost Control", "topic": "A"}]
        with self.assertRaises(daily_publish.QualityGateError) as ctx:
            daily_publish.next_topics(roadmap, [{"category": "Cost Control", "topic": "A"}])
        self.assertTrue(ctx.exception.fatal)

    def test_prompt_contains_only_category_sources_and_feedback(self):
        pool = daily_publish.eligible_sources_by_category(self.catalog)["Cost Control"]
        topic = {"category": "Cost Control", "topic": "Margin erosion", "angle": "x"}
        prompt = daily_publish.build_prompt(topic, ["Existing"], pool, "Title length must be 35-85 characters.")
        self.assertIn("Title length must be 35-85 characters.", prompt)
        self.assertIn("gao-green-book", prompt)
        self.assertNotIn("gao-inventory", prompt)

    def test_valid_article_passes_gates_and_renders_valid_page(self):
        import sitegen
        d = daily_publish.validate(good_article(), [], set(), self.catalog)
        meta = daily_publish.article_record(d, {"category": "Cost Control"})
        arts = sitegen.load_articles() + [meta]
        page = sitegen.render_article(d, meta, arts, sitegen.counts_of(arts))
        daily_publish.check_page(page)
        for needle in ('"@type":"FAQPage"', "G-45J6FRBJN0", "summary_large_image", "/assets/images/og/cost-control.png", "Key takeaways",
                       "/categories/cost-control.html", '"citation"', 'class="progress"', "Topic by"):
            self.assertIn(needle, page)

    def test_stock_ai_phrasing_is_rejected_with_a_clear_reason(self):
        article = good_article()
        article["introduction"][0] = "In today's fast-paced world, it is important to note that we must delve into controls. " + article["introduction"][0]
        with self.assertRaises(daily_publish.QualityGateError) as ctx:
            daily_publish.validate(article, [], set(), self.catalog)
        self.assertIn("machine-written", ctx.exception.msg)

    def test_invented_personal_experience_is_rejected(self):
        article = good_article()
        article["sections"][0]["paragraphs"][0] = "In my experience, this fails every time. " + article["sections"][0]["paragraphs"][0]
        with self.assertRaises(daily_publish.QualityGateError):
            daily_publish.validate(article, [], set(), self.catalog)

    def test_too_many_em_dashes_are_rejected(self):
        article = good_article()
        article["conclusion"][0] = "One \u2014 two \u2014 three \u2014 four \u2014 five \u2014 six \u2014 seven \u2014 eight \u2014 nine. " + article["conclusion"][0]
        with self.assertRaises(daily_publish.QualityGateError):
            daily_publish.validate(article, [], set(), self.catalog)

    def test_malformed_faq_is_a_gate_failure_not_a_crash(self):
        article = good_article()
        article["faqs"][0] = {"question": "Only a question"}
        with self.assertRaises(daily_publish.QualityGateError):
            daily_publish.validate(article, [], set(), self.catalog)

    def test_non_numeric_review_score_is_a_gate_failure_not_a_crash(self):
        article = good_article()
        article["editorial_review"]["score"] = "nine out of ten"
        with self.assertRaises(daily_publish.QualityGateError):
            daily_publish.validate(article, [], set(), self.catalog)

    def test_missing_or_bad_key_takeaways_are_a_gate_failure(self):
        for bad in (None, ["too short"], ["x" * 60] * 2):
            article = good_article()
            if bad is None:
                article.pop("key_takeaways")
            else:
                article["key_takeaways"] = bad
            with self.assertRaises(daily_publish.QualityGateError):
                daily_publish.validate(article, [], set(), self.catalog)

    def test_bad_source_bookkeeping_is_repaired_not_rejected(self):
        article = good_article()
        ids = [s["id"] for s in article["sources"]]
        article["sections"][0]["source_ids"] = [1, 9, "2", 2]          # one impossible, one duplicate, one numeric string
        article["sections"][1]["source_ids"] = [ids[2]]                  # a listed source's id instead of its number
        d = daily_publish.validate(article, [], set(), self.catalog)
        for sec in d["sections"]:
            self.assertTrue(sec["source_ids"])
            self.assertTrue(all(1 <= r <= len(d["sources"]) for r in sec["source_ids"]))
        self.assertEqual(d["sections"][1]["source_ids"], [3])

    def test_uncited_sources_stay_listed_as_further_reading(self):
        article = good_article()
        for sec in article["sections"]:
            sec["source_ids"] = [1, 2]
        d = daily_publish.validate(article, [], set(), self.catalog)
        self.assertEqual(len(d["sources"]), 3)

    def test_a_section_without_a_valid_citation_or_a_single_source_overall_is_rejected(self):
        article = good_article()
        article["sections"][0]["source_ids"] = [9]
        with self.assertRaises(daily_publish.QualityGateError):
            daily_publish.validate(article, [], set(), self.catalog)
        article = good_article()
        for sec in article["sections"]:
            sec["source_ids"] = [1]
        with self.assertRaises(daily_publish.QualityGateError):
            daily_publish.validate(article, [], set(), self.catalog)

    def test_busy_model_falls_through_to_the_next_model(self):
        calls = []
        def fake_call(prompt, model):
            calls.append(model)
            if model == "busy-one":
                raise daily_publish.ModelBusy("HTTP 503 high demand")
            if model == "gone":
                raise daily_publish.ModelUnavailable("404")
            return {"candidates": [{"content": {"parts": [{"text": "{\"ok\": true}"}]}, "finishReason": "STOP"}]}
        old = (daily_publish.call_gemini, daily_publish.MODEL, daily_publish.FALLBACK_MODELS, daily_publish.KEY)
        try:
            daily_publish.call_gemini, daily_publish.MODEL, daily_publish.FALLBACK_MODELS, daily_publish.KEY = fake_call, "busy-one", ["gone", "works"], "k"
            self.assertEqual(daily_publish.api("x"), {"ok": True})
        finally:
            daily_publish.call_gemini, daily_publish.MODEL, daily_publish.FALLBACK_MODELS, daily_publish.KEY = old
        self.assertEqual(calls, ["busy-one", "gone", "works"])

    def test_all_models_busy_is_a_retryable_failure_not_fatal(self):
        def fake_call(prompt, model):
            raise daily_publish.ModelBusy("503")
        old = (daily_publish.call_gemini, daily_publish.MODEL, daily_publish.FALLBACK_MODELS, daily_publish.KEY)
        try:
            daily_publish.call_gemini, daily_publish.MODEL, daily_publish.FALLBACK_MODELS, daily_publish.KEY = fake_call, "a", ["b"], "k"
            with self.assertRaises(daily_publish.QualityGateError) as ctx:
                daily_publish.api("x")
            self.assertFalse(ctx.exception.fatal)
        finally:
            daily_publish.call_gemini, daily_publish.MODEL, daily_publish.FALLBACK_MODELS, daily_publish.KEY = old

    def test_short_article_is_rejected(self):
        article = good_article()
        article["sections"] = article["sections"][:6]
        for s in article["sections"]:
            s["paragraphs"] = ["too short", "too short"]
        with self.assertRaises(daily_publish.QualityGateError):
            daily_publish.validate(article, [], set(), self.catalog)


if __name__ == "__main__":
    unittest.main()
