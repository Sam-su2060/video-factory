"""Project-publication policy, not individual-author or factual certification."""
from copy import deepcopy
import importlib
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_source_fetch import PUBLIC, TEXT, response
from test_video_style_server import load_server_module

K8S_SHA = "7c48c2bd72b9bf5c44d21d7338cc7bea77d0ad2a"
PROM_SHA = "879d80922a227c37df502e7315fad8ceb10a986d"
RAW = f"https://raw.githubusercontent.com/kubernetes/kubernetes/{K8S_SHA}/README.md"
DISPLAY = "https://github.com/kubernetes/kubernetes/blob/v1.30.0/README.md"


class RepositoryPublicationTest(unittest.TestCase):
    def setUp(self):
        self.policy = importlib.import_module("video_factory.repository_sources")
        self.research = importlib.import_module("video_factory.stages.research")

    def snapshot(self, url=RAW, text=TEXT, **changes):
        item = {"url": url, "final_url": url, "redirect_chain": [url], "body_sha256": "a" * 64,
                "network_policy": "public-pinned-v1", "source_content_type": "text/plain",
                "subresources_fetched": 0, **changes}
        return self.research.make_source_document(item, text, retrieval_method="public_http_text",
                retrieved_at="2026-11-06T00:00:00+00:00", preferred_domains=["raw.githubusercontent.com", "gitlab.com"])

    def test_curated_project_ref_content_and_project_publisher_are_explicit(self):
        publication = self.policy.repository_publication(RAW)
        self.assertEqual("github:kubernetes/kubernetes", publication["project_id"])
        self.assertEqual(K8S_SHA, publication["revision"])
        self.assertEqual("project:kubernetes", publication["publisher_id"])
        self.assertEqual("project_publication", publication["author_kind"])
        self.assertIsNone(publication["individual_author"])
        self.assertEqual("documentation", publication["content_type"])
        self.assertTrue(publication["is_canonical_raw"])
        document = self.snapshot()
        self.assertEqual("linux-foundation", document["owner_id"])
        self.assertEqual("primary", document["tier"])
        self.assertEqual(publication["publisher_id"], document["repository_publication"]["publisher_id"])

    def test_display_and_friendly_tag_refs_map_to_reviewed_immutable_commit(self):
        for url in (DISPLAY, "https://raw.githubusercontent.com/kubernetes/kubernetes/v1.30.0/README.md"):
            publication = self.policy.repository_publication(url)
            self.assertEqual(RAW, publication["canonical_url"])
            self.assertFalse(publication["is_canonical_raw"])
            self.assertEqual(K8S_SHA, publication["revision"])

    def test_release_notes_have_a_separate_selected_content_scope(self):
        for url in (f"https://raw.githubusercontent.com/kubernetes/kubernetes/{K8S_SHA}/CHANGELOG/CHANGELOG-1.30.md",
                    f"https://raw.githubusercontent.com/prometheus/prometheus/{PROM_SHA}/CHANGELOG.md"):
            self.assertEqual("release_notes", self.policy.repository_publication(url)["content_type"])

    def test_unknown_projects_refs_paths_and_user_content_are_not_approved(self):
        urls = ["https://github.com/kubernetes/kubernetes/issues/1",
                "https://github.com/kubernetes/kubernetes/pull/1", "https://github.com/kubernetes/kubernetes/discussions/1",
                "https://github.com/kubernetes/kubernetes/wiki/README", "https://gist.github.com/kubernetes/example",
                "https://raw.githubusercontent.com/anyone/kubernetes/v1.30.0/README.md",
                f"https://raw.githubusercontent.com/kubernetes/not-kubernetes/{K8S_SHA}/README.md",
                "https://raw.githubusercontent.com/kubernetes/kubernetes/main/README.md",
                "https://raw.githubusercontent.com/kubernetes/kubernetes/v1.31.0/README.md",
                f"https://raw.githubusercontent.com/kubernetes/kubernetes/{'b' * 40}/README.md",
                f"https://raw.githubusercontent.com/kubernetes/kubernetes/{K8S_SHA}/pkg/example.go",
                f"https://raw.githubusercontent.com/kubernetes/kubernetes/{K8S_SHA}/docs/unreviewed.md"]
        for url in urls:
            with self.subTest(url=url):
                self.assertIsNone(self.policy.repository_publication(url))

    def test_ambiguous_urls_cannot_rewrite_or_gain_authority(self):
        urls = [RAW + "?plain=1", RAW.replace("/README.md", "/../README.md"),
                RAW.replace("/README.md", "/%52EADME.md"), RAW.replace("/README.md", "//README.md"),
                RAW.replace("https://", "http://"), RAW.replace("raw.githubusercontent.com", "raw.githubusercontent.com.evil.example"),
                RAW.replace("https://", "https://fixture:password@"), DISPLAY.replace("/blob/", "/pull/1/blob/")]
        for url in urls:
            with self.subTest(url=url):
                self.assertIsNone(self.policy.repository_publication(url))

    def test_provider_managed_or_html_snapshots_are_not_raw_project_publications(self):
        for method, mime in (("tavily_raw_content", "text/plain"), ("jina_reader", "text/plain"),
                             ("public_http_text", "text/html")):
            fields = {"url": RAW, "final_url": RAW, "redirect_chain": [RAW], "body_sha256": "a" * 64,
                      "network_policy": "public-pinned-v1", "subresources_fetched": 0, "source_content_type": mime}
            doc = self.research.make_source_document(fields, TEXT, retrieval_method=method,
                    retrieved_at="2026-11-06T00:00:00+00:00", preferred_domains=["raw.githubusercontent.com"],
                    source_owners={"raw.githubusercontent.com": "hosting-platform"})
            self.assertEqual("secondary", doc["tier"])
            self.assertIsNone(doc["owner_id"])

    def test_older_cache_without_raw_content_type_cannot_gain_new_project_authority(self):
        document = self.snapshot()
        document.pop("source_content_type")
        claim = {"text": "A controlled rollback is supported.", "supports": [{"source_id": document["source_id"], "excerpt": TEXT}]}
        ledger = self.research.build_research_ledger("Synthetic", "Synthetic", [document], {"claims": [claim]},
                preferred_domains=["raw.githubusercontent.com"])
        self.assertEqual([], ledger["claims"])
        self.assertNotIn("repository_publication", ledger["documents"][0])

    def test_maintainer_looking_author_or_content_metadata_cannot_elevate_a_comment(self):
        url = "https://github.com/kubernetes/kubernetes/issues/1"
        doc = self.snapshot(url, author_login="maintainer", author_verified=True,
                repository_publication={"publisher_id": "project:kubernetes", "content_type": "documentation"})
        self.assertEqual("secondary", doc["tier"])
        self.assertIsNone(doc["owner_id"])
        self.assertNotIn("repository_publication", doc)

    def test_display_page_itself_is_not_treated_as_the_raw_document(self):
        doc = self.snapshot(DISPLAY, source_content_type="text/html")
        self.assertEqual("secondary", doc["tier"])
        self.assertNotIn("repository_publication", doc)

    def test_cached_publication_is_recomputed_and_revoked_approvals_stop_attribution(self):
        doc = self.snapshot()
        claim = {"text": "A controlled rollback is supported.", "supports": [{"source_id": doc["source_id"], "excerpt": TEXT}]}
        ledger = self.research.build_research_ledger("Synthetic", "Synthetic", [doc], {"claims": [claim]},
                preferred_domains=["raw.githubusercontent.com"])
        self.assertEqual([RAW], ledger["cited_sources"])
        changed = deepcopy(ledger)
        changed["documents"][0]["repository_publication"]["publisher_id"] = "invented"
        rebuilt = self.research.build_research_ledger("Synthetic", "Synthetic", changed["documents"],
                {"claims": changed["claims"]}, preferred_domains=["raw.githubusercontent.com"])
        self.assertEqual("project:kubernetes", rebuilt["documents"][0]["repository_publication"]["publisher_id"])
        with patch.dict(self.policy.REPOSITORY_PUBLICATIONS, {}, clear=True):
            self.assertEqual([], self.research.cited_source_urls(ledger, preferred_domains=["raw.githubusercontent.com"]))
            rebuilt = self.research.build_research_ledger("Synthetic", "Synthetic", changed["documents"],
                    {"claims": changed["claims"]}, preferred_domains=["raw.githubusercontent.com"])
            self.assertNotIn("repository_publication", rebuilt["documents"][0])

    def test_preference_does_not_override_curation_and_curated_docs_keep_owner_group(self):
        first = self.snapshot()
        other_url = f"https://raw.githubusercontent.com/prometheus/prometheus/{PROM_SHA}/README.md"
        second = self.snapshot(other_url, text="A second project publication. " + TEXT)
        self.assertEqual(first["owner_id"], second["owner_id"])
        claim = {"text": "A controlled rollback is supported.", "supports": [
            {"source_id": doc["source_id"], "excerpt": TEXT} for doc in (first, second)]}
        ledger = self.research.build_research_ledger("Synthetic", "Synthetic", [first, second],
                {"claims": [claim]}, preferred_domains=[])
        self.assertEqual([], ledger["claims"])
        for url in ("https://raw.githubusercontent.com/anyone/repo/main/README.md", "https://gitlab.com/anyone/repo/-/raw/main/README.md"):
            self.assertIsNone(self.snapshot(url)["owner_id"])
        doc = self.research.make_source_document({**first}, TEXT, retrieval_method="public_http_text",
                    retrieved_at="2026-11-06T00:00:00+00:00", preferred_domains=[])
        self.assertEqual("secondary", doc["tier"])

    def test_gitlab_requires_an_explicit_profile_revision_publisher_and_exact_path(self):
        sha = "c" * 40
        profile = {"owner_id": "fixture-owner", "publisher_id": "project:fixture", "author_kind": "project_publication",
                   "revisions": {"v1.0.0": sha}, "paths": {"README.md": "documentation"},
                   "reviewed_at": "2026-11-06", "evidence_url": "https://gitlab.com/fixture/project"}
        key = "gitlab:fixture/project"
        raw = f"https://gitlab.com/fixture/project/-/raw/{sha}/README.md"
        with patch.dict(self.policy.REPOSITORY_PUBLICATIONS, {key: profile}):
            publication = self.policy.repository_publication(raw)
            self.assertEqual("fixture-owner", publication["owner_id"])
            self.assertTrue(publication["is_canonical_raw"])
            display = "https://gitlab.com/fixture/project/-/blob/v1.0.0/README.md"
            self.assertEqual(raw, self.policy.repository_publication(display)["canonical_url"])
            self.assertEqual("primary", self.snapshot(raw)["tier"])
            self.assertIsNone(self.policy.repository_publication(raw.replace("/-/raw/", "/-/issues/")))
            self.assertIsNone(self.policy.repository_publication(raw.replace("/fixture/project/", "/Fixture/Project/")))
        self.assertIsNone(self.policy.repository_publication(raw))

    def test_incomplete_or_individual_author_profiles_cannot_grant_authority(self):
        key = "github:kubernetes/kubernetes"
        original = self.policy.REPOSITORY_PUBLICATIONS[key]
        for changes in ({"author_kind": "individual"}, {"publisher_id": "project:"},
                        {"reviewed_at": "not a date"}, {"evidence_url": "http://example.com/not-reviewed"},
                        {"paths": {"README.md": ["documentation"]}}, {"revisions": {"v1.30.0": "not-a-commit"}}):
            with self.subTest(changes=changes), patch.dict(self.policy.REPOSITORY_PUBLICATIONS, {key: {**original, **changes}}):
                self.assertIsNone(self.policy.repository_publication(RAW))

    def test_redirected_source_cannot_inherit_original_project_publisher(self):
        target = "https://unmapped.example/article"
        doc = self.snapshot(final_url=target, redirect_chain=[RAW, target],
                            repository_publication={"publisher_id": "project:kubernetes"})
        self.assertIsNone(doc["owner_id"])
        self.assertNotIn("repository_publication", doc)

    def test_distiller_receives_revision_context_without_inventing_currentness(self):
        import json
        from types import SimpleNamespace
        server = load_server_module()
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content='{"claims":[]}'))])
        with patch.object(server, "get_script_candidates", return_value=[(client, "fixture", "fixture")]):
            server._distill_research("Synthetic", [self.snapshot()], "")
        prompt = client.chat.completions.create.call_args.kwargs["messages"][0]["content"]
        source = next(json.loads(line) for line in prompt.splitlines() if line.startswith('{"source_id":'))
        self.assertEqual(K8S_SHA, source["repository_publication"]["revision"])
        self.assertIsNone(source["repository_publication"]["individual_author"])
        self.assertIn("Never infer 'latest'", prompt)


class RepositoryAcquisitionTest(unittest.TestCase):
    def setUp(self):
        self.fetch = importlib.import_module("video_factory.source_fetch")
        self.research = importlib.import_module("video_factory.stages.research")

    def acquire(self, url=DISPLAY, **kwargs):
        connection = Mock()
        connection.getresponse.return_value = response()
        with patch.object(self.fetch.socket, "getaddrinfo", return_value=[PUBLIC]) as dns, \
             patch.object(self.fetch, "PinnedConnection", return_value=connection) as connect:
            result = self.fetch.fetch_public_source(url, **kwargs)
        return result, dns, connect, connection

    def test_approved_display_acquires_only_immutable_raw_content_and_records_rewrite(self):
        result, dns, connect, connection = self.acquire()
        self.assertEqual(RAW, result["url"])
        self.assertEqual(RAW, result["final_url"])
        self.assertEqual(DISPLAY, result["requested_url"])
        self.assertEqual([RAW], result["redirect_chain"])
        self.assertEqual("repository-publication-v1", result["normalization_policy"])
        self.assertEqual("raw.githubusercontent.com", dns.call_args.args[0])
        self.assertEqual(1, connect.call_count)
        self.assertEqual(f"/kubernetes/kubernetes/{K8S_SHA}/README.md", connection.request.call_args.args[1])
        doc = self.research.make_source_document(result, result["text"], retrieval_method="public_http_text",
                    retrieved_at="2026-11-06T00:00:00+00:00", preferred_domains=["raw.githubusercontent.com"])
        self.assertEqual(DISPLAY, doc["requested_url"])
        self.assertEqual("project:kubernetes", doc["repository_publication"]["publisher_id"])

    def test_normalization_does_not_bypass_original_or_raw_host_domain_policy(self):
        for policy in ({"allowed_domains": ["github.com"]}, {"allowed_domains": ["raw.githubusercontent.com"]},
                       {"excluded_domains": ["github.com"]}, {"excluded_domains": ["raw.githubusercontent.com"]}):
            with self.subTest(policy=policy), patch.object(self.fetch.socket, "getaddrinfo") as dns:
                with self.assertRaises(self.fetch.SourceFetchError):
                    self.fetch.fetch_public_source(DISPLAY, **policy)
                dns.assert_not_called()
        result, _, _, _ = self.acquire(allowed_domains=["github.com", "raw.githubusercontent.com"])
        self.assertEqual(RAW, result["final_url"])

    def test_caller_cannot_self_assert_an_unapproved_source_normalization(self):
        item = {"url": RAW, "final_url": RAW, "redirect_chain": [RAW], "body_sha256": "a" * 64,
                "network_policy": "public-pinned-v1", "subresources_fetched": 0, "source_content_type": "text/plain",
                "requested_url": "https://github.com/anyone/repo/blob/main/README.md",
                "normalization_policy": "repository-publication-v1"}
        with self.assertRaises(ValueError):
            self.research.make_source_document(item, TEXT, retrieval_method="public_http_text",
                    retrieved_at="2026-11-06T00:00:00+00:00", preferred_domains=["raw.githubusercontent.com"])

    def test_normalized_source_still_rejects_a_redirect_to_private_before_connecting(self):
        connection = Mock()
        connection.getresponse.return_value = response(302, Location="https://127.0.0.1/private")
        with patch.object(self.fetch.socket, "getaddrinfo", return_value=[PUBLIC]) as dns, \
             patch.object(self.fetch, "PinnedConnection", return_value=connection) as connect:
            with self.assertRaises(self.fetch.SourceFetchError):
                self.fetch.fetch_public_source(DISPLAY)
        self.assertEqual(1, dns.call_count)
        self.assertEqual("raw.githubusercontent.com", dns.call_args.args[0])
        self.assertEqual(1, connect.call_count)
        connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
