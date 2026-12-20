"""Everyday topics need real publishers. The first pilot video was given five Facebook posts."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module
from video_factory.stages.critic import RESEARCH_REMARK, research_remarks

BODY = "Lithium-ion charging slows near full because the charger holds the voltage steady. " * 5


class Search(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()

    def research(self, search, **kwargs):
        with patch.object(self.server, "RESEARCH_ENABLED", True), patch.object(self.server, "search_sources", side_effect=search), \
             patch.object(self.server, "extract_source_text", side_effect=RuntimeError("unreadable")), \
             patch.object(self.server, "_distill_research", return_value={"claims": []}):
            return self.server.gather_research("Why phone charging slows", "", **kwargs)

    def test_planned_queries_reach_known_publishers_and_are_not_crowded_out(self):
        calls = []

        def search(query, *, include_domains, **_):
            calls.append((query, include_domains))
            host = "batteryuniversity.com" if include_domains else "blog.example"
            return [{"url": f"https://{host}/{len(calls)}-{n}", "title": "t", "raw_content": BODY + str((len(calls), n))} for n in range(6)]

        ledger = self.research(search, extra_queries=["CC CV charging phase", "80 percent battery health"])
        self.assertEqual(["Why phone charging slows", "CC CV charging phase", "80 percent battery health"], [q for q, _ in calls])
        self.assertEqual([], calls[0][1])
        self.assertIn("batteryuniversity.com", calls[1][1])
        self.assertNotIn("gov", calls[1][1])
        self.assertLessEqual(len(calls[1][1]), 300)
        hosts = [d["url"].split("/")[2] for d in ledger["documents"]]
        self.assertEqual(["batteryuniversity.com"] * 3, hosts[:3])
        self.assertIn("blog.example", hosts[3:])  # One publisher cannot fill every place.
        self.assertEqual(8, len(hosts))

    def test_a_topic_without_planned_queries_still_reaches_known_publishers(self):
        calls = []
        self.research(lambda q, *, include_domains, **_: calls.append(bool(include_domains)) or [])
        self.assertEqual([False, True], calls)

    def test_an_operator_allowlist_is_never_widened(self):
        calls = []
        self.research(lambda q, *, include_domains, **_: calls.append(include_domains) or [],
                      allowlist=["kubernetes.io"], extra_queries=["pods"])
        self.assertEqual([["kubernetes.io"]] * 2, calls)

    def test_social_posts_are_dropped_and_unreadable_pages_are_replaced(self):
        items = [{"url": "https://www.facebook.com/a/posts/1", "raw_content": BODY}, {"url": "https://ieeexplore.ieee.org/document/1", "raw_content": ""},
                 {"url": "http://www.cnet.com/x", "raw_content": BODY}, {"url": "https://www.cnet.com/x/", "raw_content": BODY}]
        ledger = self.research(lambda *_, **__: items)
        self.assertEqual(["http://www.cnet.com/x"], [d["url"] for d in ledger["documents"]])
        self.assertIn("excluded_source", ledger["errors"])

    def test_menus_bot_checks_and_regional_copies_do_not_use_up_places(self):
        menu = "[Home](https://a.example/) [Support](https://a.example/s)\n* [Routers](https://a.example/r)\n"
        table = "| [Test 1](https://a.example/t) | 40% |\n"
        items = [{"url": "https://www.tp-link.com/us/blog/which-standard", "raw_content": menu + table + "See [the guide](https://a.example/g). " + BODY},
                 {"url": "https://www.tp-link.com/ca/blog/which-standard", "raw_content": BODY},
                 {"url": "https://www.sciencedirect.com/a", "raw_content": "Title: Just a moment...\nVerify you are human."}]
        documents = self.research(lambda *_, **__: items)["documents"]
        self.assertEqual(1, len(documents))
        self.assertTrue(documents[0]["text"].startswith(table + "See [the guide]"), documents[0]["text"][:80])

    def test_only_recent_windows_use_news_mode(self):
        seen = {}
        with patch.object(self.server, "TAVILY_API_KEY", "k"), \
             patch.object(self.server, "_research_post_json", side_effect=lambda url, payload, **_: seen.update(payload=payload) or {}):
            for days, news in ((0, False), (7, True), (90, True), (365, False)):
                self.server.search_sources("q", max_results=5, include_domains=[], recency_days=days)
                self.assertEqual(news, "topic" in seen["payload"], days)

    def test_government_pages_are_primary_and_lookalikes_are_not(self):
        def document(url):
            return self.server.make_source_document(
                {"url": url}, BODY, retrieval_method="tavily_raw_content", retrieved_at="2026-12-20T00:00:00Z",
                preferred_domains=self.server.RESEARCH_PREFERRED_DOMAINS, source_owners=self.server.RESEARCH_SOURCE_OWNERS)
        self.assertEqual("primary", document("https://consumer.ftc.gov/a")["tier"])
        for url in ("https://ftc.gov.example/a", "https://notgov/a.example", "https://fakebatteryuniversity.com/a"):
            try:
                self.assertIsNone(document(url)["owner_id"], url)
            except ValueError:
                pass


class ResearchRemarks(unittest.TestCase):
    def test_remarks_about_the_research_are_found(self):
        for text in ("No source claims or phone measurements were supplied.", "The sources here do not say.",
                     "The evidence provided here doesn't establish that."):
            self.assertEqual([text], research_remarks({"text": "It slows down. " + text}), text)
        self.assertEqual("A walkthrough of charging speed.",
                         RESEARCH_REMARK.sub("", "A walkthrough of charging speed. No source claims were supplied."))

    def test_ordinary_narration_is_left_alone(self):
        for text in ("Check the source of the power first.", "The charger provides steady current.", "Open source tools help.",
                     "The bank supplied a new card.", "Google claims it is faster.", "Evidence shows heat matters."):
            self.assertEqual([], research_remarks({"text": text}), text)


if __name__ == "__main__":
    unittest.main()
