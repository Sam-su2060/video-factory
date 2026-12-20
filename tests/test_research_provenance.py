"""Synthetic, offline source snapshots and excerpt-provenance checks (not truth QA)."""
from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module

QUOTE = "The system supports a controlled rollback to the previous revision."
OWNERS = {"example.com": "vendor-a", "example.org": "vendor-b"}
NOW = "2026-11-05T00:00:00+00:00"


class SourceProvenanceTest(unittest.TestCase):
    def setUp(self):
        self.research = importlib.import_module("video_factory.stages.research")

    def document(self, url="https://docs.example.com/a", text=None, preferred=(), **changes):
        return self.research.make_source_document(
            {"url": url, "title": "Synthetic documentation", **changes}, text or QUOTE,
            retrieval_method="tavily_raw_content", retrieved_at=NOW,
            preferred_domains=list(preferred), source_owners=OWNERS,
        )

    def ledger(self, documents, claims, preferred=()):
        return self.research.build_research_ledger(
            "Synthetic topic", "Synthetic topic", documents, {"claims": claims},
            preferred_domains=list(preferred), source_owners=OWNERS,
        )

    def claim(self, documents, quote=QUOTE, **changes):
        return {"text": "A controlled rollback is supported.", "supports": [
            {"source_id": doc["source_id"], "excerpt": quote} for doc in documents
        ], **changes}

    def test_snapshot_records_exact_text_hash_metadata_and_unknown_final_url(self):
        doc = self.document(published_date="2026-10-20")
        self.assertEqual(QUOTE, doc["text"])
        self.assertEqual(hashlib.sha256(QUOTE.encode()).hexdigest(), doc["content_sha256"])
        self.assertEqual("tavily_raw_content", doc["retrieval_method"])
        self.assertEqual(NOW, doc["retrieved_at"])
        self.assertEqual("2026-10-20", doc["published_at"])
        self.assertIsNone(doc["final_url"])
        self.assertIsNone(doc["version"])
        self.assertEqual("vendor-a", doc["owner_id"])
        self.assertEqual("reported_source_url", doc["owner_basis"])

    def test_source_id_is_stable_but_binds_url_final_url_and_content(self):
        doc = self.document()
        self.assertEqual(doc["source_id"], self.document()["source_id"])
        self.assertNotEqual(doc["source_id"], self.document(text=QUOTE + " Changed.")["source_id"])
        self.assertNotEqual(doc["source_id"], self.document(url="https://docs.example.com/b")["source_id"])
        redirected = self.document(final_url="https://docs.example.org/final")
        self.assertNotEqual(doc["source_id"], redirected["source_id"])
        self.assertEqual("vendor-b", redirected["owner_id"])

    def test_snapshot_is_bounded_and_does_not_claim_to_store_the_full_page(self):
        text = QUOTE * 200
        doc = self.document(text=text)
        self.assertEqual(4000, len(doc["text"]))
        self.assertTrue(doc["text_truncated"])
        self.assertEqual("extracted_text_snapshot", doc["content_scope"])
        self.assertEqual(hashlib.sha256(doc["text"].encode()).hexdigest(), doc["content_sha256"])

    def test_invalid_or_credential_bearing_source_urls_are_rejected(self):
        urls = ["file:///etc/passwd", "http://localhost/a", "http://127.0.0.1/a",
                "http://[::1]/a", "http://169.254.169.254/latest", "http://10.1.2.3/a",
                "http://2130706433/a", "http://127.1/a", "https://user:password@example.com/a",
                "https://example.com/a?access_token=secret", "https://example.com/a?X-Amz-Signature=secret",
                "https://example.com:8443/a", "https://example.com\\@localhost/a", "https://example.com/\n"]
        for url in urls:
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.document(url=url)

    def test_final_url_is_validated_as_well_as_reported_url(self):
        with self.assertRaises(ValueError):
            self.document(final_url="http://127.0.0.1/secret")

    def test_primary_source_still_needs_an_exact_excerpt(self):
        doc = self.document(preferred=["example.com"])
        good = self.ledger([doc], [self.claim([doc])], preferred=["example.com"])
        self.assertEqual(1, len(good["claims"]))
        bad = self.ledger([doc], [self.claim([doc], quote="This sentence was never fetched.")], preferred=["example.com"])
        self.assertEqual([], bad["claims"])
        self.assertEqual([], bad["key_points"])
        self.assertEqual([], bad["cited_sources"])

    def test_raw_urls_old_tags_and_unknown_ids_do_not_count_as_support(self):
        doc = self.document(preferred=["example.com"])
        for source_id in (doc["url"], "S1", "src_invented"):
            claim = self.claim([doc], supports=[{"source_id": source_id, "excerpt": QUOTE}])
            with self.subTest(source_id=source_id):
                ledger = self.ledger([doc], [claim], preferred=["example.com"])
                self.assertEqual([], ledger["claims"])
                self.assertEqual([], ledger["key_points"])
        old = self.ledger([doc], [{"text": "An old claim.", "sources": ["S1", doc["url"]]}])
        self.assertEqual([], old["claims"])

    def test_valid_and_invented_supports_cannot_be_mixed_to_pass(self):
        doc = self.document(preferred=["example.com"])
        claim = self.claim([doc])
        claim["supports"].append({"source_id": "src_invented", "excerpt": QUOTE})
        self.assertEqual([], self.ledger([doc], [claim], preferred=["example.com"])["claims"])

    def test_two_urls_and_subdomains_of_one_owner_are_not_corroboration(self):
        docs = [self.document(), self.document(url="https://blog.example.com/b", text=QUOTE + " Extra.")]
        ledger = self.ledger(docs, [self.claim(docs)])
        self.assertEqual([], ledger["claims"])
        self.assertEqual([], ledger["key_points"])
        self.assertEqual(1, len(ledger["unverified"]))

    def test_different_known_owners_and_distinct_snapshots_can_corroborate(self):
        docs = [self.document(), self.document(url="https://example.org/b", text="Independent report. " + QUOTE)]
        ledger = self.ledger(docs, [self.claim(docs)])
        claim = ledger["claims"][0]
        self.assertEqual(2, len(claim["supports"]))
        self.assertEqual(["vendor-a", "vendor-b"], claim["owner_ids"])
        for support in claim["supports"]:
            doc = next(doc for doc in docs if doc["source_id"] == support["source_id"])
            self.assertEqual(support["excerpt"], doc["text"][support["start"]:support["end"]])
            self.assertEqual(doc["content_sha256"], support["content_sha256"])

    def test_identical_mirrored_text_is_not_independent_corroboration(self):
        docs = [self.document(), self.document(url="https://example.org/mirror")]
        self.assertEqual([], self.ledger(docs, [self.claim(docs)])["claims"])

    def test_mirror_cannot_borrow_independence_from_another_page_by_its_owner(self):
        docs = [self.document(), self.document(url="https://example.org/mirror"),
                self.document(url="https://docs.example.com/other", text=QUOTE + " More context.")]
        self.assertEqual([], self.ledger(docs, [self.claim(docs)])["claims"])

    def test_oversized_claims_or_support_lists_cannot_pass_after_silent_truncation(self):
        doc = self.document(preferred=["example.com"])
        for claim in (self.claim([doc], text="x" * 601),
                      self.claim([doc], supports=[{"source_id": doc["source_id"], "excerpt": QUOTE}] * 13)):
            self.assertEqual([], self.ledger([doc], [claim], preferred=["example.com"])["claims"])

    def test_unknown_owner_cannot_be_counted_as_independent(self):
        docs = [self.document(), self.document(url="https://unknown.example/report", text=QUOTE + " Extra.")]
        self.assertIsNone(docs[1]["owner_id"])
        self.assertEqual([], self.ledger(docs, [self.claim(docs)])["claims"])

    def test_hosted_repositories_and_user_content_are_not_blanket_authority(self):
        for url in ("https://github.com/anyone/repo", "https://github.com/kubernetes/kubernetes/issues/123",
                    "https://gitlab.com/anyone/repo", "https://huggingface.co/anyone/model", "https://arxiv.org/abs/123"):
            host = self.research.validate_source_url(url).split("/")[2]
            doc = self.research.make_source_document(
                {"url": url}, QUOTE, retrieval_method="tavily_raw_content", retrieved_at=NOW,
                preferred_domains=[host], source_owners={host: "platform-owner"},
            )
            with self.subTest(url=url):
                self.assertEqual("secondary", doc["tier"])
                self.assertIsNone(doc["owner_id"])

    def test_google_domains_share_one_curated_owner(self):
        docs = [self.research.make_source_document(
            {"url": url}, QUOTE + str(index), retrieval_method="tavily_raw_content", retrieved_at=NOW,
            preferred_domains=[], source_owners=self.research.DEFAULT_SOURCE_OWNERS,
        ) for index, url in enumerate(("https://cloud.google.com/docs", "https://sre.google/books"))]
        self.assertEqual(docs[0]["owner_id"], docs[1]["owner_id"])

    def test_expanded_official_docs_ownership_and_ibm_microsoft_grouping(self):
        gh_docs = self.research.make_source_document(
            {"url": "https://docs.github.com/en/actions"}, QUOTE,
            retrieval_method="tavily_raw_content", retrieved_at=NOW,
            preferred_domains=["docs.github.com"], source_owners=self.research.DEFAULT_SOURCE_OWNERS,
        )
        self.assertEqual("microsoft", gh_docs["owner_id"])
        self.assertEqual("primary", gh_docs["tier"])

        gh_repo = self.research.make_source_document(
            {"url": "https://github.com/someone/repo"}, QUOTE,
            retrieval_method="tavily_raw_content", retrieved_at=NOW,
            preferred_domains=["github.com"], source_owners=self.research.DEFAULT_SOURCE_OWNERS,
        )
        self.assertIsNone(gh_repo["owner_id"])
        self.assertEqual("secondary", gh_repo["tier"])

        # podman.io and docs.redhat.com share "ibm" ownership so they cannot corroborate each other.
        podman_doc = self.research.make_source_document(
            {"url": "https://podman.io/docs"}, QUOTE,
            retrieval_method="tavily_raw_content", retrieved_at=NOW,
            preferred_domains=["podman.io"], source_owners=self.research.DEFAULT_SOURCE_OWNERS,
        )
        redhat_doc = self.research.make_source_document(
            {"url": "https://docs.redhat.com/en/documentation"}, QUOTE + " Extra.",
            retrieval_method="tavily_raw_content", retrieved_at=NOW,
            preferred_domains=["docs.redhat.com"], source_owners=self.research.DEFAULT_SOURCE_OWNERS,
        )
        self.assertEqual("ibm", podman_doc["owner_id"])
        self.assertEqual("ibm", redhat_doc["owner_id"])
        ledger = self.research.build_research_ledger(
            "Podman", "Podman", [podman_doc, redhat_doc],
            {"claims": [self.claim([podman_doc, redhat_doc])]},
            preferred_domains=[], source_owners=self.research.DEFAULT_SOURCE_OWNERS,
        )
        self.assertEqual([], ledger["claims"])

        n8n_doc = self.research.make_source_document(
            {"url": "https://docs.n8n.io/workflows/"}, QUOTE + " Workflow.",
            retrieval_method="tavily_raw_content", retrieved_at=NOW,
            preferred_domains=["n8n.io"], source_owners=self.research.DEFAULT_SOURCE_OWNERS,
        )
        self.assertEqual("n8n", n8n_doc["owner_id"])
        self.assertEqual("primary", n8n_doc["tier"])

    def test_claim_ids_and_supports_survive_reordering_and_duplicate_claims(self):
        docs = [self.document(), self.document(url="https://example.org/b", text=QUOTE + " Extra.")]
        first = self.ledger(docs, [self.claim(docs)])
        second = self.ledger(list(reversed(docs)), [self.claim([docs[0]]), self.claim([docs[1]])])
        self.assertEqual(first["claims"][0]["claim_id"], second["claims"][0]["claim_id"])
        self.assertEqual(2, len(second["claims"][0]["supports"]))

    def test_invalid_explicit_offsets_or_snapshot_hash_fail_closed(self):
        doc = self.document(preferred=["example.com"])
        for change in ({"start": 1, "end": len(QUOTE)}, {"content_sha256": "invented"},
                       {"start": False, "end": len(QUOTE)}, {"offset_unit": "bytes"}):
            claim = self.claim([doc])
            claim["supports"][0].update(change)
            self.assertEqual([], self.ledger([doc], [claim], preferred=["example.com"])["claims"])

    def test_unicode_excerpt_offsets_are_codepoints_not_bytes_or_utf16(self):
        text = "🔧 Evidence. " + QUOTE
        doc = self.document(text=text, preferred=["example.com"])
        ledger = self.ledger([doc], [self.claim([doc])], preferred=["example.com"])
        support = ledger["claims"][0]["supports"][0]
        self.assertEqual(text.index(QUOTE), support["start"])
        self.assertEqual("unicode_codepoints", support["offset_unit"])
        self.assertEqual(QUOTE, text[support["start"]:support["end"]])

    def test_cached_attribution_is_recomputed_not_taken_from_all_sources(self):
        doc = self.document(preferred=["example.com"])
        ledger = self.ledger([doc], [self.claim([doc])], preferred=["example.com"])
        ledger["cited_sources"] = ["https://invented.example/claim"]
        self.assertEqual([doc["url"]], self.research.cited_source_urls(
            ledger, preferred_domains=["example.com"], source_owners=OWNERS))
        for tamper in ("text", "content_sha256", "excerpt", "claim_text"):
            changed = deepcopy(ledger)
            if tamper == "excerpt":
                changed["claims"][0]["supports"][0]["excerpt"] = "An invented replacement quotation."
            elif tamper == "claim_text":
                changed["claims"][0]["text"] = "The recorded claim text has changed."
            else:
                changed["documents"][0][tamper] += "changed"
            self.assertEqual([], self.research.cited_source_urls(
                changed, preferred_domains=["example.com"], source_owners=OWNERS))
        self.assertEqual([], self.research.cited_source_urls({"sources": [doc["url"]]}))
        ledger["claims"] = []
        self.assertEqual([], self.research.cited_source_urls(ledger))

    def test_cached_attribution_respects_current_ownership_and_attempt_status(self):
        doc = self.document(preferred=["example.com"])
        ledger = self.ledger([doc], [self.claim([doc])], preferred=["example.com"])
        self.assertEqual([], self.research.cited_source_urls(
            ledger, preferred_domains=["example.com"], source_owners={}))
        ledger["status"] = "unavailable"
        self.assertEqual([], self.research.cited_source_urls(
            ledger, preferred_domains=["example.com"], source_owners=OWNERS))

    def test_cached_self_declared_authority_is_not_trusted(self):
        doc = self.document(url="https://unknown.example/article")
        doc.update(owner_id="invented-owner", tier="primary")
        ledger = self.ledger([doc], [self.claim([doc])], preferred=["unknown.example"])
        self.assertEqual([], ledger["claims"])

    def test_attribution_only_includes_claims_selected_for_the_grounding_brief(self):
        docs = [self.document(preferred=["example.com"]),
                self.document(url="https://docs.example.com/b", text=QUOTE + " Extra.", preferred=["example.com"])]
        claims = [self.claim([docs[0]], text=f"Synthetic statement {index}.") for index in range(8)]
        claims.append(self.claim([docs[1]], text="An additional statement not selected for the brief."))
        ledger = self.ledger(docs, claims, preferred=["example.com"])
        self.assertEqual(9, len(ledger["claims"]))
        self.assertEqual(8, len(ledger["key_points"]))
        self.assertEqual([docs[0]["url"]], ledger["cited_sources"])


class ResearchSnapshotIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()
        self.server.RESEARCH_ENABLED = True
        self.server.RESEARCH_PREFERRED_DOMAINS = ["example.com"]
        self.server.RESEARCH_SOURCE_OWNERS = OWNERS

    def test_fresh_research_quarantines_uncited_versions_before_scripting(self):
        supported = "Model 1.2 supports a controlled rollback."
        absent = "Model 1.3 supports a controlled rollback."
        result = {"title": "Synthetic", "url": "https://docs.example.com/a", "raw_content": QUOTE + " " + supported}

        def claims(topic, documents, *args, **kwargs):
            return {"claims": [{"text": text, "supports": [
                {"source_id": documents[0]["source_id"], "excerpt": QUOTE}]} for text in (supported, absent)] + [
                {"text": "Rollback is available in 1.2.", "supports": [
                    {"source_id": documents[0]["source_id"], "excerpt": supported}]}]}

        with (patch.object(self.server, "search_sources", return_value=[result]),
              patch.object(self.server, "_distill_research", side_effect=claims)):
            ledger = self.server.gather_research("Synthetic", "")
        # A version named elsewhere on the cited page gains that passage. One the page never names is rejected.
        self.assertEqual([supported, "Rollback is available in 1.2."], ledger["key_points"])
        self.assertIn(supported, ledger["claims"][0]["supports"][-1]["excerpt"])
        self.assertEqual([absent], [c["text"] for c in ledger["unverified"]])
        self.assertEqual(["claim_excerpt_numbers"], ledger["unverified"][0]["reasons"])

    def test_snippets_are_not_usable_when_reader_fetch_fails(self):
        result = {"title": "Synthetic", "url": "https://docs.example.com/a", "content": QUOTE * 20}
        with patch.object(self.server, "search_sources", return_value=[result]), \
             patch.object(self.server, "extract_source_text", side_effect=RuntimeError("unavailable")), \
             patch.object(self.server, "_distill_research") as distill:
            ledger = self.server.gather_research("Synthetic", "")
        self.assertEqual([], ledger["documents"])
        self.assertEqual([], ledger["key_points"])
        distill.assert_not_called()

    def test_fetched_text_is_saved_atomically_even_when_claims_are_unverified(self):
        result = {"title": "Synthetic", "url": "https://docs.example.com/a", "raw_content": QUOTE}
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, \
             patch.object(self.server, "search_sources", return_value=[result]), \
             patch.object(self.server, "extract_source_text", side_effect=AssertionError("Unexpected reader call")), \
             patch.object(self.server, "_distill_research", return_value={"claims": [
                 {"text": "This claim lacks a valid excerpt.", "supports": []}
             ]}):
            ledger = self.server.gather_research("Synthetic", "", job_dir=Path(tmp))
            saved = json.loads((Path(tmp) / "research.json").read_text())
            self.assertEqual(ledger, saved)
            self.assertEqual(QUOTE, saved["documents"][0]["text"])
            self.assertEqual([], saved["key_points"])
            self.assertEqual(0o600, (Path(tmp) / "research.json").stat().st_mode & 0o777)

    def test_source_allowlist_and_private_url_checks_precede_reader_calls(self):
        for url in ("http://127.0.0.1/private", "https://outside.example/article"):
            with self.subTest(url=url), patch.object(self.server, "search_sources", return_value=[{"url": url}]), \
                 patch.object(self.server, "extract_source_text") as reader, \
                 patch.object(self.server, "_distill_research") as distill:
                ledger = self.server.gather_research("Synthetic", "", allowlist=["example.com"])
                self.assertEqual([], ledger["documents"])
                reader.assert_not_called()
                distill.assert_not_called()

    def test_reader_and_search_response_bodies_are_bounded(self):
        for helper in ("_research_get_text", "_research_post_json"):
            with self.subTest(helper=helper), patch.object(self.server, "RESEARCH_MAX_RESPONSE_BYTES", 32), \
                 patch.object(self.server.urllib.request, "urlopen") as open_url:
                response = open_url.return_value.__enter__.return_value
                response.read.return_value = b"x" * 33
                with self.assertRaises(ValueError):
                    if helper == "_research_get_text":
                        self.server._research_get_text("https://reader.example/", {}, 1)
                    else:
                        self.server._research_post_json("https://search.example/", {}, {}, 1)
                response.read.assert_called_once_with(33)

    def test_new_failed_attempt_does_not_leave_old_grounding_attribution(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, \
             patch.object(self.server, "search_sources", side_effect=RuntimeError("secret-provider-error")):
            path = Path(tmp) / "research.json"
            path.write_text('{"sources":["https://old.example/claim"]}')
            ledger = self.server.gather_research("Synthetic", "", job_dir=Path(tmp))
            self.assertEqual("unavailable", ledger["status"])
            self.assertNotIn("secret-provider-error", path.read_text())
            self.assertEqual([], json.loads(path.read_text())["cited_sources"])

    def test_missing_snapshots_prevent_persistence_errors_from_being_hidden(self):
        with patch.object(self.server, "search_sources", return_value=[]), \
             patch.object(self.server, "_atomic_write_json", side_effect=OSError("disk unavailable")):
            with self.assertRaises(OSError):
                self.server.gather_research("Synthetic", "", job_dir=Path("/unused"))


if __name__ == "__main__":
    unittest.main()
