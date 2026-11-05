"""Offline transport enforcement; no connection to a real source or provider."""
from email.message import Message
import importlib
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module

fetch = importlib.import_module("video_factory.source_fetch")
URL = "https://docs.example.com/a"
TEXT = "A controlled rollback restores the previously approved revision safely."
PUBLIC = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 443))


def response(status=200, body=TEXT.encode(), **headers):
    result = Mock(status=status)
    result.headers = Message()
    result.headers["Content-Type"] = "text/plain; charset=utf-8"
    for key, value in headers.items():
        result.headers.replace_header(key, value) if key in result.headers else result.headers.__setitem__(key, value)
    result.getheader.side_effect = lambda key, default=None: result.headers.get(key, default)
    result.read.return_value = body
    return result


class PublicFetchTest(unittest.TestCase):
    def acquire(self, responses, **kwargs):
        connections = [Mock() for _ in responses]
        for connection, item in zip(connections, responses):
            connection.getresponse.return_value = item
        with patch.object(fetch.socket, "getaddrinfo", return_value=[PUBLIC]), \
             patch.object(fetch, "PinnedConnection", side_effect=connections) as factory:
            result = fetch.fetch_public_source(URL, **kwargs)
        return result, connections, factory

    def test_pins_public_address_and_records_observed_final_url(self):
        result, connections, factory = self.acquire([response()])
        self.assertEqual(URL, result["final_url"])
        self.assertEqual([URL], result["redirect_chain"])
        self.assertEqual("public-pinned-v1", result["network_policy"])
        self.assertEqual((socket.AF_INET, "93.184.216.34"), factory.call_args.kwargs["address"])
        self.assertEqual(0, result["subresources_fetched"])
        self.assertEqual("identity", connections[0].request.call_args.kwargs["headers"]["Accept-Encoding"])
        connections[0].close.assert_called_once()

    def test_rejects_any_private_or_mixed_dns_answer_before_connect(self):
        for ip in ("127.0.0.1", "169.254.169.254", "10.0.0.2", "192.168.1.1", "100.64.0.1", "224.0.0.1"):
            bad = (*PUBLIC[:4], (ip, 443))
            with self.subTest(ip=ip), patch.object(fetch.socket, "getaddrinfo", return_value=[PUBLIC, bad]), \
                 patch.object(fetch, "PinnedConnection") as connection:
                with self.assertRaises(fetch.SourceFetchError):
                    fetch.fetch_public_source(URL)
                connection.assert_not_called()

    def test_rejects_private_ipv6_transition_and_scoped_addresses(self):
        for ip, scope in (("::1", 0), ("fd00::1", 0), ("fe80::1", 1), ("::ffff:93.184.216.34", 0),
                          ("2002:5db8:d822::1", 0), ("2606:4700:4700::1111", 2)):
            answer = (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443, 0, scope))
            with self.subTest(ip=ip), patch.object(fetch.socket, "getaddrinfo", return_value=[answer]), \
                 patch.object(fetch, "PinnedConnection") as connection:
                with self.assertRaises(fetch.SourceFetchError):
                    fetch.fetch_public_source(URL)
                connection.assert_not_called()

    def test_redirect_to_private_is_rejected_before_second_connection(self):
        first = Mock()
        first.getresponse.return_value = response(302, Location="http://127.0.0.1/metadata")
        with patch.object(fetch.socket, "getaddrinfo", return_value=[PUBLIC]) as resolver, \
             patch.object(fetch, "PinnedConnection", return_value=first) as connection:
            with self.assertRaises(fetch.SourceFetchError):
                fetch.fetch_public_source(URL)
        self.assertEqual(1, resolver.call_count)
        self.assertEqual(1, connection.call_count)
        first.close.assert_called_once()

    def test_redirect_hostname_is_resolved_and_checked_again(self):
        first = Mock()
        first.getresponse.return_value = response(302, Location="https://redirect.example/page")
        private = (*PUBLIC[:4], ("10.0.0.1", 443))
        with patch.object(fetch.socket, "getaddrinfo", side_effect=[[PUBLIC], [private]]) as resolver, \
             patch.object(fetch, "PinnedConnection", return_value=first) as connection:
            with self.assertRaises(fetch.SourceFetchError):
                fetch.fetch_public_source(URL)
        self.assertEqual(2, resolver.call_count)
        self.assertEqual(1, connection.call_count)

    def test_redirects_respect_domain_policy_tls_and_limits(self):
        for location, kwargs in (("http://docs.example.com/plain", {}),
                                 ("https://outside.example/a", {"allowed_domains": ["example.com"]}),
                                 ("https://blocked.example.com/a", {"excluded_domains": ["blocked.example.com"]}),
                                 ("https://user:fixture-password@docs.example.com/a", {}),
                                 (URL, {})):
            with self.subTest(location=location), self.assertRaises(fetch.SourceFetchError):
                self.acquire([response(302, Location=location)], **kwargs)
        with self.assertRaises(fetch.SourceFetchError):
            self.acquire([response(302, Location=f"/hop{index}") for index in range(4)])

    def test_valid_redirect_chain_records_final_target(self):
        result, _, _ = self.acquire([response(302, Location="/final"), response()])
        self.assertEqual([URL, "https://docs.example.com/final"], result["redirect_chain"])
        self.assertEqual("https://docs.example.com/final", result["final_url"])

    def test_html_is_static_text_without_script_or_subresource_fetches(self):
        html = f'<title>Reference</title><script>fetch("http://127.0.0.1/secret")</script><img src="http://10.0.0.1/x"><p>{TEXT}</p>'
        result, _, factory = self.acquire([response(body=html.encode(), **{"Content-Type": "text/html"})])
        self.assertEqual(1, factory.call_count)
        self.assertIn(TEXT, result["text"])
        self.assertNotIn("fetch(", result["text"])
        self.assertEqual("Reference", result["title"])

    def test_invalid_body_types_encoding_sizes_and_challenges_fail_closed(self):
        cases = [response(403), response(**{"Content-Type": "application/octet-stream"}),
                 response(**{"Content-Encoding": "gzip"}), response(**{"Content-Length": "9999999"}),
                 response(body=b"short"), response(body=b"Verify you are human. " + TEXT.encode()),
                 response(body=b"x" * (fetch.MAX_BYTES + 1))]
        for item in cases:
            with self.subTest(item=item), self.assertRaises(fetch.SourceFetchError):
                self.acquire([item])


class PinnedSocketTest(unittest.TestCase):
    def test_socket_connects_to_numeric_ip_without_resolving_hostname_again(self):
        sock = Mock()
        sock.getpeername.return_value = ("93.184.216.34", 443)
        with patch.object(fetch.socket, "getaddrinfo", return_value=[PUBLIC]) as resolver, \
             patch.object(fetch.socket, "socket", return_value=sock):
            address = fetch.resolve_public_address("docs.example.com", 443)
            connection = fetch.PinnedConnection("docs.example.com", 443, address=address, secure=False, timeout=1)
            connection.connect()
            connection.close()
        resolver.assert_called_once()
        sock.connect.assert_called_once_with(("93.184.216.34", 443))

    def test_tls_verifies_original_hostname_and_closes_on_certificate_failure(self):
        sock = Mock()
        sock.getpeername.return_value = ("93.184.216.34", 443)
        connection = fetch.PinnedConnection("docs.example.com", 443,
                    address=(socket.AF_INET, "93.184.216.34"), secure=True, timeout=1)
        self.assertTrue(connection.tls_context.check_hostname)
        self.assertEqual(ssl.CERT_REQUIRED, connection.tls_context.verify_mode)
        context = Mock()
        context.wrap_socket.side_effect = ssl.SSLCertVerificationError("fixture certificate failure")
        connection.tls_context = context
        with patch.object(fetch.socket, "socket", return_value=sock), self.assertRaises(ssl.SSLError):
            connection.connect()
        context.wrap_socket.assert_called_once_with(sock, server_hostname="docs.example.com")
        sock.close.assert_called_once()


class AcquisitionProcessTest(unittest.TestCase):
    def test_child_receives_no_service_credentials_or_proxy_environment(self):
        server = load_server_module()
        result = subprocess.CompletedProcess([], 0, json.dumps({"ok": True, "network_policy": fetch.POLICY_VERSION}), "")
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "fixture-key", "HTTP_PROXY": "fixture-proxy"}), \
             patch.object(server, "run_subprocess", return_value=result) as run:
            server.fetch_source_snapshot(URL, allowed_domains=["example.com"])
        env = run.call_args.kwargs["env"]
        self.assertEqual({"PATH", "PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "PYTHONUTF8"}, set(env))
        self.assertNotIn("fixture-key", json.dumps(run.call_args.kwargs, default=str))
        self.assertIn("-S", run.call_args.args[0])
        payload = json.loads(run.call_args.kwargs["input_text"])
        self.assertEqual(["example.com"], payload["allowed_domains"])

    def test_hard_process_deadline_covers_a_blocked_dns_resolver(self):
        server = load_server_module()
        code = 'import socket,time; socket.getaddrinfo=lambda *a,**k: time.sleep(30); from video_factory.source_fetch import main; main()'
        started = time.monotonic()
        result = server.run_subprocess([sys.executable, "-c", code], 0.3,
                  cwd=ROOT / "video-factory/app", env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"},
                  input_text=json.dumps({"url": URL}))
        self.assertEqual(124, result.returncode)
        self.assertLess(time.monotonic() - started, 3)

    def test_actual_child_rejects_private_url_without_network_and_without_traceback(self):
        result = subprocess.run([sys.executable, "-S", "-m", "video_factory.source_fetch"],
                 cwd=ROOT / "video-factory/app", input=json.dumps({"url": "http://127.0.0.1/private"}),
                 text=True, capture_output=True, timeout=3, env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(2, result.returncode)
        self.assertEqual("unsafe_source_url", json.loads(result.stdout)["error"])
        self.assertEqual("", result.stderr)


class StrictResearchIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()
        self.server.RESEARCH_ENABLED = True
        self.server.RESEARCH_STRICT_FETCH = True
        self.server.RESEARCH_SOURCE_OWNERS = {"example.com": "synthetic-owner"}
        self.server.RESEARCH_PREFERRED_DOMAINS = ["example.com"]

    def snapshot(self):
        return {"url": URL, "final_url": "https://docs.example.com/final", "title": "Controlled page",
                "redirect_chain": [URL, "https://docs.example.com/final"], "body_sha256": "a" * 64,
                "network_policy": fetch.POLICY_VERSION, "text": TEXT, "subresources_fetched": 0}

    def distill(self, topic, documents, key):
        return {"claims": [{"text": "Controlled rollback restores a previous revision.", "supports": [
            {"source_id": documents[0]["source_id"], "excerpt": TEXT}
        ]}]}

    def test_seed_and_discovered_urls_share_the_controlled_fetch_boundary(self):
        for seeds in ([], [URL]):
            with self.subTest(seeds=seeds), patch.object(self.server, "search_sources", return_value=[
                    {"url": URL, "raw_content": "UNTRUSTED stale provider text", "published_date": "old"}]) as search, \
                 patch.object(self.server, "fetch_source_snapshot", return_value=self.snapshot()) as acquire, \
                 patch.object(self.server, "_distill_research", side_effect=self.distill):
                ledger = self.server.gather_research("Synthetic", "", seed_sources=seeds, allowlist=["example.com"])
                self.assertEqual(int(not seeds), search.call_count)
                acquire.assert_called_once_with(URL, allowed_domains=["example.com"])
                self.assertEqual("grounded", ledger["status"])
                doc = ledger["documents"][0]
                self.assertEqual("public_http_text", doc["retrieval_method"])
                self.assertEqual("observed_final_url", doc["owner_basis"])
                self.assertEqual(self.snapshot()["final_url"], doc["final_url"])
                self.assertIsNone(doc["published_at"])
                self.assertEqual(TEXT, doc["text"])

    def test_failed_acquisition_never_falls_back_to_provider_raw_text(self):
        with patch.object(self.server, "search_sources", return_value=[{"url": URL, "raw_content": TEXT}]), \
             patch.object(self.server, "fetch_source_snapshot", side_effect=RuntimeError("unavailable")), \
             patch.object(self.server, "_distill_research") as distill:
            ledger = self.server.gather_research("Synthetic", "")
        self.assertEqual([], ledger["documents"])
        self.assertEqual([], ledger["key_points"])
        distill.assert_not_called()

    def test_strict_cache_attribution_rejects_provider_managed_snapshots(self):
        research = importlib.import_module("video_factory.stages.research")
        document = research.make_source_document({"url": URL}, TEXT, retrieval_method="tavily_raw_content",
                       retrieved_at="2026-11-05T00:00:00+00:00", preferred_domains=["example.com"],
                       source_owners=self.server.RESEARCH_SOURCE_OWNERS)
        ledger = research.build_research_ledger("Synthetic", "Synthetic", [document], self.distill("", [document], ""),
                      preferred_domains=["example.com"], source_owners=self.server.RESEARCH_SOURCE_OWNERS)
        self.assertEqual("grounded", ledger["status"])
        self.assertEqual([], research.cited_source_urls(ledger, preferred_domains=["example.com"],
                        source_owners=self.server.RESEARCH_SOURCE_OWNERS, required_network_policy=fetch.POLICY_VERSION))
        ledger["documents"][0]["network_policy"] = fetch.POLICY_VERSION
        self.assertEqual([], research.cited_source_urls(ledger, preferred_domains=["example.com"],
                        source_owners=self.server.RESEARCH_SOURCE_OWNERS, required_network_policy=fetch.POLICY_VERSION))

    def test_acquisition_provenance_cannot_claim_subrequests_or_tls_downgrade(self):
        research = importlib.import_module("video_factory.stages.research")
        for changes in ({"subresources_fetched": 1}, {"subresources_fetched": False},
                        {"final_url": "http://docs.example.com/plain", "redirect_chain": [URL, "http://docs.example.com/plain"]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                research.make_source_document({**self.snapshot(), **changes}, TEXT,
                    retrieval_method="public_http_text", retrieved_at="2026-11-05T00:00:00+00:00",
                    preferred_domains=["example.com"], source_owners=self.server.RESEARCH_SOURCE_OWNERS)

    def test_plain_http_is_not_automatically_primary_evidence(self):
        research = importlib.import_module("video_factory.stages.research")
        document = research.make_source_document({"url": "http://docs.example.com/plain"}, TEXT,
                    retrieval_method="tavily_raw_content", retrieved_at="2026-11-05T00:00:00+00:00",
                    preferred_domains=["example.com"], source_owners=self.server.RESEARCH_SOURCE_OWNERS)
        self.assertEqual("secondary", document["tier"])

    def test_seeds_fail_closed_when_strict_research_is_disabled(self):
        for enabled, strict in ((True, False), (False, True)):
            with patch.object(self.server, "RESEARCH_ENABLED", enabled), \
                 patch.object(self.server, "RESEARCH_STRICT_FETCH", strict), \
                 patch.object(self.server, "fetch_source_snapshot") as acquire:
                with self.assertRaises(RuntimeError):
                    self.server.gather_research("Synthetic", "", seed_sources=[URL])
                acquire.assert_not_called()

    def test_bridge_cli_seed_payload_preserves_scope_and_changes_active_job_reuse(self):
        from test_n8n_bridge_drawio_config import load_bridge_module_without_drawio_env
        from test_videojob_wait_limits import load_videojob_module
        bridge, cli = load_bridge_module_without_drawio_env(), load_videojob_module()
        command = bridge._build_videojob_start({"topic": "Synthetic", "seed_sources": [URL]})
        args = cli.build_parser().parse_args(command[1:])
        with patch.object(cli, "request_json", return_value={}) as request, patch.object(cli, "emit", return_value=0):
            args.func(args)
        self.assertEqual([URL], request.call_args.args[2]["seed_sources"])
        state = {"topic": "Synthetic", "duration": 0, "brief": {"seed_sources": [URL]}}
        self.assertTrue(cli._same_reuse_scope(state, "Synthetic", 0, "", False, "", brief={"seed_sources": [URL]}))
        self.assertFalse(cli._same_reuse_scope(state, "Synthetic", 0, "", False, "", brief={"seed_sources": []}))


if __name__ == "__main__":
    unittest.main()
