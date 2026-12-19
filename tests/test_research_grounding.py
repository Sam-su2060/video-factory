"""Source-grounding research stage: search → extract → distill → corroborate.

Provider failures are recorded as ungrounded ledgers, never promoted into evidence.
Exact excerpts prove provenance only; semantic/final-script QA is separate work.
"""

from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_video_style_server import load_server_module  # noqa: E402


def _fake_candidates(claims):
    """Return a get_script_candidates replacement whose LLM emits the given claims."""

    class FakeCompletions:
        def create(self, **kwargs):
            # Fixture indexes become actual IDs/excerpts from the supplied corpus.
            # The runtime never accepts these old S1/S2 fixture labels as citations.
            documents = [json.loads(line) for line in kwargs["messages"][0]["content"].splitlines()
                         if line.startswith('{"source_id":')]
            converted = []
            for claim in claims:
                supports = [{"source_id": documents[int(tag[1:]) - 1]["source_id"],
                             "excerpt": documents[int(tag[1:]) - 1]["text"][:120]}
                            for tag in claim.get("sources", [])]
                converted.append({"text": claim["text"], "supports": supports})
            payload = {"claims": converted}
            message = type("M", (), {"content": json.dumps(payload)})()
            choice = type("C", (), {"message": message})()
            return type("R", (), {"choices": [choice]})()

    class FakeClient:
        chat = type("Chat", (), {"completions": FakeCompletions()})()

    return lambda key: [(FakeClient(), "fake-model", "fake")]


class ResearchGatherTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def setUp(self):
        s = self.server
        # Snapshot module config we mutate so tests stay isolated.
        self._saved = {
            "RESEARCH_ENABLED": s.RESEARCH_ENABLED,
            "RESEARCH_MIN_CORROBORATION": s.RESEARCH_MIN_CORROBORATION,
            "RESEARCH_PREFERRED_DOMAINS": s.RESEARCH_PREFERRED_DOMAINS,
            "RESEARCH_SOURCE_OWNERS": s.RESEARCH_SOURCE_OWNERS,
            "RESEARCH_MAX_EXTRACT": s.RESEARCH_MAX_EXTRACT,
            "search_sources": s.search_sources,
            "extract_source_text": s.extract_source_text,
            "get_script_candidates": s.get_script_candidates,
        }
        s.RESEARCH_ENABLED = True
        s.RESEARCH_MIN_CORROBORATION = 2
        # Neutralize the preferred tier so corroboration tests are deterministic;
        # the preference-specific tests set it explicitly.
        s.RESEARCH_PREFERRED_DOMAINS = []
        s.RESEARCH_SOURCE_OWNERS = {**s.RESEARCH_SOURCE_OWNERS, "example.com": "synthetic-owner-a",
                                    "example.org": "synthetic-owner-b"}

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(self.server, k, v)

    def _two_sources(self):
        long_text = " ".join(["fact"] * 200)
        return [
            {"title": "Official Docs", "url": "https://docs.example.com/a", "raw_content": long_text},
            {"title": "Standards Body", "url": "https://standards.example.org/b", "raw_content": "Independent report. " + long_text},
        ]

    def test_disabled_returns_none(self):
        self.server.RESEARCH_ENABLED = False
        self.assertIsNone(self.server.gather_research("anything", ""))

    def test_corroborated_claims_become_grounded_key_points(self):
        s = self.server
        sources = self._two_sources()
        for source in sources:
            source["raw_content"] = "The protocol uses TLS 1.3. " + source["raw_content"]
        s.search_sources = lambda q, **kw: sources
        s.get_script_candidates = _fake_candidates(
            [{"text": "The protocol uses TLS 1.3.", "sources": ["S1", "S2"]}]
        )
        brief = s.gather_research("secure transport", "")
        self.assertIsNotNone(brief)
        self.assertEqual(len(brief["claims"]), 1)
        self.assertEqual(brief["unverified"], [])
        self.assertIn("The protocol uses TLS 1.3.", brief["key_points"])
        self.assertEqual(
            brief["sources"],
            ["https://docs.example.com/a", "https://standards.example.org/b"],
        )

    def test_two_sources_without_the_version_cannot_ground_it(self):
        s = self.server
        s.search_sources = lambda q, **kw: self._two_sources()
        s.get_script_candidates = _fake_candidates(
            [{"text": "The protocol uses TLS 1.3.", "sources": ["S1", "S2"]}]
        )
        brief = s.gather_research("secure transport", "")
        self.assertEqual([], brief["claims"])
        self.assertEqual(["claim_excerpt_numbers"], brief["unverified"][0]["reasons"])

    def test_single_secondary_source_claim_does_not_ground_or_cite(self):
        s = self.server
        s.search_sources = lambda q, **kw: self._two_sources()
        s.get_script_candidates = _fake_candidates(
            [{"text": "Only one source says this.", "sources": ["S1"]}]
        )
        brief = s.gather_research("niche topic", "")
        self.assertEqual(brief["claims"], [])  # did not meet corroboration
        self.assertEqual(len(brief["unverified"]), 1)
        self.assertEqual([], brief["key_points"])
        self.assertEqual([], brief["cited_sources"])

    def test_search_failure_records_unavailable_ledger(self):
        s = self.server

        def boom(*a, **k):
            raise RuntimeError("provider down")

        s.search_sources = boom
        self.assertEqual("unavailable", s.gather_research("topic", "")["status"])

    def test_empty_results_records_no_sources(self):
        s = self.server
        s.search_sources = lambda q, **kw: []
        self.assertEqual("no_sources", s.gather_research("topic", "")["status"])

    def test_thin_snippet_triggers_full_extraction(self):
        s = self.server
        called = {}

        def thin_search(q, **kw):
            return [{"title": "T", "url": "https://docs.example.com/a", "content": "tiny"}]

        def fake_extract(url):
            called["url"] = url
            return " ".join(["expanded"] * 200)

        s.search_sources = thin_search
        s.extract_source_text = fake_extract
        s.get_script_candidates = _fake_candidates(
            [{"text": "Claim from expanded text.", "sources": ["S1"]}]
        )
        brief = s.gather_research("topic", "")
        self.assertEqual(called["url"], "https://docs.example.com/a")
        self.assertIsNotNone(brief)
        self.assertEqual("jina_reader", brief["documents"][0]["retrieval_method"])

    def test_distiller_yields_nothing_preserves_documents_without_grounding(self):
        s = self.server
        s.search_sources = lambda q, **kw: self._two_sources()
        s.get_script_candidates = _fake_candidates([])
        brief = s.gather_research("topic", "")
        self.assertEqual(2, len(brief["documents"]))
        self.assertEqual([], brief["key_points"])

    def test_authoritative_single_source_is_verified(self):
        s = self.server
        s.RESEARCH_PREFERRED_DOMAINS = ["kubernetes.io"]
        long_text = " ".join(["fact"] * 200)
        s.search_sources = lambda q, **kw: [
            {"title": "K8s Docs", "url": "https://kubernetes.io/docs/x", "raw_content": long_text}
        ]
        s.get_script_candidates = _fake_candidates(
            [{"text": "Pods share a network namespace.", "sources": ["S1"]}]
        )
        brief = s.gather_research("kubernetes networking", "")
        # Single source, but official/primary → credible without a second opinion.
        self.assertEqual(len(brief["claims"]), 1)
        self.assertTrue(brief["claims"][0]["authoritative"])
        self.assertEqual(brief["unverified"], [])

    def test_preferred_domain_is_floated_first_for_extraction(self):
        s = self.server
        s.RESEARCH_PREFERRED_DOMAINS = ["kubernetes.io"]
        s.RESEARCH_MAX_EXTRACT = 1  # only the top-ranked source survives to distillation
        long_text = " ".join(["fact"] * 200)
        # Authoritative source is ranked LAST by the provider; preference must float it up.
        s.search_sources = lambda q, **kw: [
            {"title": "Random Blog", "url": "https://randomblog.example/post", "raw_content": long_text},
            {"title": "K8s Docs", "url": "https://kubernetes.io/docs/x", "raw_content": long_text},
        ]
        s.get_script_candidates = _fake_candidates(
            [{"text": "Claim grounded in the official doc.", "sources": ["S1"]}]
        )
        brief = s.gather_research("kubernetes", "")
        self.assertEqual(brief["sources"], ["https://kubernetes.io/docs/x"])


class TavilyPayloadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def test_payload_includes_allowlist_and_recency(self):
        s = self.server
        captured = {}

        def fake_post(url, payload, headers, timeout):
            captured["url"] = url
            captured["payload"] = payload
            return {"results": [{"title": "t", "url": "https://x.com", "raw_content": "body"}]}

        saved_post = s._research_post_json
        saved_key = s.TAVILY_API_KEY
        s._research_post_json = fake_post
        s.TAVILY_API_KEY = "test-key"
        try:
            out = s.search_sources(
                "query", max_results=5, include_domains=["docs.example.com"], recency_days=30
            )
        finally:
            s._research_post_json = saved_post
            s.TAVILY_API_KEY = saved_key

        self.assertEqual(captured["payload"]["include_domains"], ["docs.example.com"])
        self.assertEqual(captured["payload"]["days"], 30)
        self.assertEqual(captured["payload"]["query"], "query")
        self.assertEqual(out[0]["url"], "https://x.com")
        self.assertEqual(out[0]["raw_content"], "body")
        self.assertEqual(out[0]["content"], "")

    def test_missing_key_raises(self):
        s = self.server
        saved_key = s.TAVILY_API_KEY
        s.TAVILY_API_KEY = ""
        try:
            with self.assertRaises(Exception):
                s.search_sources("q", max_results=5, include_domains=[], recency_days=0)
        finally:
            s.TAVILY_API_KEY = saved_key

    def test_malformed_raw_content_is_not_coerced_into_a_fetched_document(self):
        s = self.server
        with patch.object(s, "TAVILY_API_KEY", "fixture-only-key"), \
             patch.object(s, "_research_post_json", return_value={"results": [
                 {"url": "https://example.com/a", "content": "Search snippet", "raw_content": {"error": "not text"}}
             ]}):
            result = s.search_sources("Synthetic", max_results=1, include_domains=[], recency_days=0)
        self.assertEqual("Search snippet", result[0]["content"])
        self.assertEqual("", result[0]["raw_content"])

    def test_exclude_domains_passed_to_tavily(self):
        s = self.server
        captured = {}

        def fake_post(url, payload, headers, timeout):
            captured["payload"] = payload
            return {"results": []}

        saved_post, saved_key, saved_excl = s._research_post_json, s.TAVILY_API_KEY, s.RESEARCH_EXCLUDE_DOMAINS
        s._research_post_json = fake_post
        s.TAVILY_API_KEY = "test-key"
        s.RESEARCH_EXCLUDE_DOMAINS = ["w3schools.com"]
        try:
            s.search_sources("q", max_results=5, include_domains=[], recency_days=0)
        finally:
            s._research_post_json, s.TAVILY_API_KEY, s.RESEARCH_EXCLUDE_DOMAINS = saved_post, saved_key, saved_excl
        self.assertEqual(captured["payload"]["exclude_domains"], ["w3schools.com"])


class ResearchQueryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def test_quoted_title_is_extracted(self):
        q = self.server._research_query(
            'Create a stunning 2 minute YouTube explainer titled "Master Kubernetes". '
            "Audience: CTOs. Tone: authoritative."
        )
        self.assertEqual(q, "Master Kubernetes")

    def test_directive_and_duration_stripped(self):
        q = self.server._research_query("Make a 5 minute explainer about Postgres replication")
        self.assertNotIn("explainer", q.lower())
        self.assertNotIn("5 minute", q.lower())
        self.assertIn("postgres", q.lower())

    def test_audience_trailer_dropped(self):
        q = self.server._research_query("Kubernetes operators. Audience: SREs. Tone: practical.")
        self.assertNotIn("audience", q.lower())
        self.assertIn("kubernetes operators", q.lower())

    def test_plain_topic_passthrough(self):
        self.assertEqual(self.server._research_query("Service mesh internals"), "Service mesh internals")


class CitedSourcesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def setUp(self):
        s = self.server
        self._saved = {k: getattr(s, k) for k in (
            "RESEARCH_ENABLED", "RESEARCH_MIN_CORROBORATION", "RESEARCH_PREFERRED_DOMAINS",
            "RESEARCH_SOURCE_OWNERS", "search_sources", "get_script_candidates",
        )}
        s.RESEARCH_ENABLED = True
        s.RESEARCH_MIN_CORROBORATION = 2
        s.RESEARCH_PREFERRED_DOMAINS = []
        s.RESEARCH_SOURCE_OWNERS = {"a.example": "synthetic-owner-a", "b.example": "synthetic-owner-b"}

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(self.server, k, v)

    def test_cited_sources_exclude_unused_fetched_urls(self):
        s = self.server
        long_text = " ".join(["fact"] * 200)
        # Three fetched; only two back the (corroborated) claim. The third is noise.
        s.search_sources = lambda q, **kw: [
            {"title": "A", "url": "https://a.example/used", "raw_content": long_text},
            {"title": "B", "url": "https://b.example/used", "raw_content": "Independent report. " + long_text},
            {"title": "Noise", "url": "https://noise.example/unused", "raw_content": long_text},
        ]
        s.get_script_candidates = _fake_candidates(
            [{"text": "A corroborated fact.", "sources": ["S1", "S2"]}]
        )
        brief = s.gather_research("topic", "")
        self.assertEqual(len(brief["sources"]), 3)  # all fetched recorded
        self.assertEqual(
            brief["cited_sources"], ["https://a.example/used", "https://b.example/used"]
        )
        self.assertNotIn("https://noise.example/unused", brief["cited_sources"])


class DomainMatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def test_exact_and_subdomain_match(self):
        s = self.server
        self.assertTrue(s._domain_matches("https://kubernetes.io/docs", ["kubernetes.io"]))
        self.assertTrue(s._domain_matches("https://v1-29.docs.kubernetes.io/x", ["kubernetes.io"]))

    def test_non_match_and_suffix_spoof(self):
        s = self.server
        self.assertFalse(s._domain_matches("https://example.com", ["kubernetes.io"]))
        # "notkubernetes.io" must NOT match "kubernetes.io".
        self.assertFalse(s._domain_matches("https://notkubernetes.io", ["kubernetes.io"]))


class AppendSourcesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def test_appends_unique_sources_block(self):
        out = self.server._append_sources_to_description(
            "A great video.",
            ["https://a.com", "https://b.com", "https://a.com"],
        )
        self.assertIn("Sources", out)
        self.assertIn("https://a.com", out)
        self.assertIn("https://b.com", out)
        self.assertEqual(out.count("https://a.com"), 1)

    def test_no_sources_leaves_description_unchanged(self):
        out = self.server._append_sources_to_description("Body.", [])
        self.assertEqual(out, "Body.")


if __name__ == "__main__":
    unittest.main()
