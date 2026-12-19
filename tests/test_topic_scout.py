"""Comprehensive offline tests for Trending AI Topic Scout, 3-layer dedup, bridge/Studio APIs, and n8n workflow."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(ROOT / "tests"))

from video_factory.stages import topic_scout  # noqa: E402
from test_bridge_job_upload import load_bridge_module  # noqa: E402
from test_video_style_server import load_server_module  # noqa: E402


def _load_studio():
    spec = importlib.util.spec_from_file_location("video_factory_studio_topic_scout_test", ROOT / "scripts/video_factory_studio.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
):
    parsed = urlsplit(url)
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    conn = HTTPConnection(parsed.hostname, parsed.port, timeout=5)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, dict(resp.getheaders()), resp.read()
    finally:
        conn.close()


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


class TopicScoutCoreUnitTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.tmp)
        self.db_path = self.root / "_memory" / "topics.sqlite"
        self.data_root = self.root / "data"
        self.data_root.mkdir()
        self.now = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)

    def test_editorial_score_keeps_source_signals_and_fallback_avoids_filler(self):
        cluster = dict(canonical_entity="queues", angle="explainer", request_category="technical_explainer",
                       title="How AI queues work", summary="How a queue handles retries", sources={"hn"},
                       source_items=[], heuristic_score=40)
        candidate = topic_scout._candidate_from_cluster
        weak = candidate(cluster, llm_item={"video_fit_score": 95})
        strong = candidate(dict(cluster, heuristic_score=90), llm_item={"video_fit_score": 80})
        self.assertGreater(strong["video_fit_score"], weak["video_fit_score"])
        self.assertEqual(40, candidate(cluster, llm_item={"video_fit_score": "invalid"})["video_fit_score"])
        self.assertEqual([cluster["summary"]], candidate(cluster)["key_points"])
        self.assertEqual(cluster["title"], candidate(cluster)["suggested_topic"])

    def test_canonicalize_url_and_external_id_extraction(self) -> None:
        self.assertEqual(
            "https://example.com/posts/deepseek-r2?id=42&tag=ai",
            topic_scout.canonicalize_url(
                "HTTPS://WWW.Example.COM/posts/deepseek-r2/?utm_source=hn&tag=ai&fbclid=abc&id=42&ref=top#comments"
            ),
        )
        self.assertEqual(
            "https://example.com/",
            topic_scout.canonicalize_url("https://example.com"),
        )
        for bad_url in ("javascript:alert(1)", "ftp://example.com/file", "not a url", "https://localhost/test"):
            with self.assertRaises(topic_scout.TopicScoutError):
                topic_scout.canonicalize_url(bad_url)

        self.assertEqual("arxiv:2612.01234", topic_scout.extract_external_id("https://arxiv.org/pdf/2612.01234v2"))
        self.assertEqual("arxiv:2612.01234", topic_scout.extract_external_id("https://huggingface.co/papers/2612.01234"))
        self.assertEqual(
            "gh:ollama/ollama@v0.15.0",
            topic_scout.extract_external_id("https://github.com/Ollama/ollama/releases/tag/v0.15.0"),
        )
        self.assertEqual(
            "hn:998877",
            topic_scout.extract_external_id("https://openai.com/news/o4", {"hn_id": "998877"}),
        )

    def test_sqlite_permissions_symlink_refusal_and_readonly_list(self) -> None:
        # Read-only list before DB creation returns empty structure without creating files.
        res = topic_scout.list_topics(self.db_path)
        self.assertEqual([], res["topics"])
        self.assertEqual({"candidate": 0, "covered": 0, "dismissed": 0, "all": 0}, res["counts"])
        self.assertIsNone(res["last_run"])
        self.assertFalse(self.db_path.exists())

        # Symlink DB path and symlink parent dir are rejected.
        real_file = self.root / "real.sqlite"
        real_file.write_text("", encoding="utf-8")
        sym_db = self.root / "sym.sqlite"
        sym_db.symlink_to(real_file)
        with self.assertRaisesRegex(topic_scout.TopicScoutError, "unsafe_topic_db_symlink"):
            topic_scout.init_topic_store(sym_db)

        real_dir = self.root / "real_mem"
        real_dir.mkdir()
        sym_dir = self.root / "sym_mem"
        sym_dir.symlink_to(real_dir)
        with self.assertRaisesRegex(topic_scout.TopicScoutError, "unsafe_topic_db_parent_symlink"):
            topic_scout.init_topic_store(sym_dir / "topics.sqlite")

        # Valid DB enforces 0700 parent dir and 0600 DB file.
        topic_scout.init_topic_store(self.db_path)
        self.assertEqual(0o700, self.db_path.parent.stat().st_mode & 0o777)
        self.assertEqual(0o600, self.db_path.stat().st_mode & 0o777)

    def test_job_backfill_and_reconciliation(self) -> None:
        # Completed manual job on disk gets backfilled as rendered.
        _write_json(
            self.data_root / "job_aaaa1111" / "request.json",
            {"job_id": "job_aaaa1111", "topic": "DeepSeek R2 reasoning model architecture", "created_at": "2026-12-10T10:00:00Z"},
        )
        _write_json(
            self.data_root / "job_aaaa1111" / "status.json",
            {"job_id": "job_aaaa1111", "status": "completed", "updated_at": "2026-12-10T10:12:00Z"},
        )
        # Active queued job gets backfilled as queued.
        _write_json(
            self.data_root / "job_bbbb2222" / "request.json",
            {"job_id": "job_bbbb2222", "topic": "Ollama v0.15 local inference tool", "created_at": "2026-12-12T08:00:00Z"},
        )
        _write_json(
            self.data_root / "job_bbbb2222" / "status.json",
            {"job_id": "job_bbbb2222", "status": "running", "updated_at": "2026-12-12T08:05:00Z"},
        )

        # First run creates a candidate we'll mark queued against job_cccc3333.
        scout_res = topic_scout.run_topic_scout(
            db_path=self.db_path,
            data_root=self.data_root,
            now_utc=self.now,
            fetchers=[
                lambda _dt: [{
                    "title": "MCP Server Specification v2",
                    "url": "https://github.com/modelcontextprotocol/specification/releases/tag/v2.0",
                    "source": "gh_mcp",
                    "engagement": 100,
                    "published_at": "2026-12-12T06:00:00Z",
                }]
            ],
        )
        self.assertEqual(1, scout_res["saved_count"])
        cand_id = scout_res["candidates"][0]["topic_id"]
        topic_scout.mark_topic_queued(self.db_path, cand_id, job_id="job_cccc3333", now_utc=self.now)

        # Simulate job_bbbb2222 completing and job_cccc3333 failing.
        _write_json(
            self.data_root / "job_bbbb2222" / "status.json",
            {"job_id": "job_bbbb2222", "status": "completed", "updated_at": "2026-12-12T09:00:00Z"},
        )
        _write_json(
            self.data_root / "job_cccc3333" / "status.json",
            {"job_id": "job_cccc3333", "status": "failed", "updated_at": "2026-12-12T09:10:00Z"},
        )
        sync_stats = topic_scout.sync_jobs_to_topic_ledger(
            self.db_path, self.data_root, now_utc=self.now + timedelta(hours=1),
        )
        self.assertEqual(1, sync_stats["reconciled_rendered"])
        self.assertEqual(1, sync_stats["reconciled_failed"])
        self.assertEqual(0, sync_stats["backfilled"])

        failed_row = topic_scout.get_topic(self.db_path, cand_id)
        assert failed_row is not None
        self.assertEqual("failed", failed_row["status"])
        self.assertEqual("", failed_row["cooldown_until"])

        covered = topic_scout.list_topics(self.db_path, status_filter="covered")
        self.assertEqual(2, covered["counts"]["covered"])
        self.assertTrue(all(t["status"] == "rendered" for t in covered["topics"]))

    def test_three_layer_dedup_clustering_cooldown_and_llm_safety_guard(self) -> None:
        # Pre-seed an already covered topic (covered 5 days ago -> active 45-day cooldown).
        five_days_ago = self.now - timedelta(days=5)
        topic_scout.record_manual_job_topic(
            self.db_path,
            topic="DeepSeek R2 reasoning model released",
            job_id="job_dddd4444",
            now_utc=five_days_ago,
        )

        # Feed 1: same topic paraphrased + cross-source novel topic (HN + HF Papers sharing arxiv ID)
        # + another distinct angle ("DeepSeek R2 vs OpenAI o3 benchmark comparison").
        def fake_hn(_dt):
            return [
                {
                    "title": "DeepSeek launches R2 reasoning model",
                    "url": "https://deepseek.com/news/r2?utm_source=hn",
                    "source": "hacker_news",
                    "hn_id": "555111",
                    "engagement": 450,
                    "published_at": "2026-12-12T07:00:00Z",
                },
                {
                    "title": "FlashAttention-4 Kernel Optimizations",
                    "url": "https://arxiv.org/abs/2612.09999",
                    "source": "hacker_news",
                    "hn_id": "555222",
                    "engagement": 320,
                    "published_at": "2026-12-12T08:00:00Z",
                },
                {
                    "title": "DeepSeek R2 vs OpenAI o3 benchmark comparison",
                    "url": "https://example.org/deepseek-vs-o3",
                    "source": "hacker_news",
                    "hn_id": "555333",
                    "engagement": 280,
                    "published_at": "2026-12-12T09:00:00Z",
                },
            ]

        def fake_hf(_dt):
            return [
                {
                    "title": "FlashAttention-4: Ultra-Fast Attention Kernels",
                    "url": "https://huggingface.co/papers/2612.09999",
                    "source": "huggingface_papers",
                    "external_id": "arxiv:2612.09999",
                    "engagement": 190,
                    "published_at": "2026-12-12T08:30:00Z",
                    "summary": "2.4x faster FP8 training throughput on H200 GPUs.",
                }
            ]

        # Mock LLM returns cluster 0 (even if LLM fails to reject paraphrased DeepSeek launch if any,
        # or explicitly flags duplicate_of_id). Also test post-LLM safety guard by having LLM return
        # a paraphrased DeepSeek R2 launch item with duplicate_of_id=None!
        def leaky_llm(_sys, user_prompt):
            parsed = json.loads(user_prompt)
            cands = parsed["candidates"]
            selected = []
            for c in cands:
                selected.append({
                    "cluster_index": c["cluster_index"],
                    "duplicate_of_id": None,
                    "canonical_entity": c["suggested_entity"],
                    "angle": c["suggested_angle"],
                    "request_category": c["suggested_category"],
                    "title": c["title"],
                    "suggested_topic": c["title"],
                    "why_trending": "High engagement across AI feeds",
                    "key_points": ["Point A", "Point B", "Point C"],
                    "video_fit_score": 90,
                })
            # Inject an extra paraphrased duplicate of the covered topic if not already there.
            selected.append({
                "cluster_index": 0,
                "duplicate_of_id": None,
                "canonical_entity": "deepseek-r2",
                "angle": "release",
                "request_category": "model_release",
                "title": "DeepSeek R2 reasoning model released today",
                "suggested_topic": "DeepSeek R2 reasoning model released",
                "why_trending": "Should be blocked by post-LLM safety guard",
                "key_points": ["Dup"],
                "video_fit_score": 99,
            })
            return json.dumps({"selected": selected})

        res1 = topic_scout.run_topic_scout(
            db_path=self.db_path,
            data_root=self.data_root,
            max_candidates=5,
            now_utc=self.now,
            fetchers=[fake_hn, fake_hf],
            llm_fn=leaky_llm,
        )
        self.assertTrue(res1["used_llm"])
        titles1 = [c["title"] for c in res1["candidates"]]
        # DeepSeek R2 launch was blocked by Layer 2 AND post-LLM safety guard;
        # FlashAttention-4 clustered into 1 topic with source_count=2;
        # DeepSeek R2 vs OpenAI o3 comparison (different angle) was allowed!
        self.assertFalse(any("launches R2" in t or "released today" in t for t in titles1), titles1)
        fa_items = [c for c in res1["candidates"] if "FlashAttention" in c["title"]]
        self.assertEqual(1, len(fa_items))
        self.assertEqual(2, fa_items[0]["source_count"])
        self.assertTrue(any("vs OpenAI o3" in t for t in titles1), titles1)

        # Second scout run immediately afterward with same sources: Layer 1 drops all seen URLs/arXiv IDs!
        res2 = topic_scout.run_topic_scout(
            db_path=self.db_path,
            data_root=self.data_root,
            max_candidates=5,
            now_utc=self.now + timedelta(hours=1),
            fetchers=[fake_hn, fake_hf],
        )
        self.assertEqual(0, res2["saved_count"])

        # After 50 days (> 45d cooldown), a NEW URL for DeepSeek R2 release IS allowed again!
        future = self.now + timedelta(days=50)
        res3 = topic_scout.run_topic_scout(
            db_path=self.db_path,
            data_root=self.data_root,
            max_candidates=5,
            now_utc=future,
            fetchers=[
                lambda _dt: [{
                    "title": "DeepSeek R2 open weights release",
                    "url": "https://deepseek.com/news/r2-weights-update",
                    "source": "hacker_news",
                    "hn_id": "888999",
                    "engagement": 500,
                    "published_at": topic_scout._format_utc(future - timedelta(hours=2)),
                }]
            ],
            llm_fn=lambda _s, _u: "not valid json",  # verify deterministic fallback on bad LLM output
        )
        self.assertFalse(res3["used_llm"])
        self.assertEqual(1, res3["saved_count"])
        self.assertIn("DeepSeek R2", res3["candidates"][0]["title"])

        # Snooze -> blocked while active, then after 14d snooze expires (+15d),
        # the resurfaced URL rebinds in topic_sources and deduplicates on the very next run.
        snooze_res = topic_scout.run_topic_scout(
            db_path=self.db_path,
            data_root=self.data_root,
            max_candidates=5,
            now_utc=future,
            fetchers=[
                lambda _dt: [{
                    "title": "Qwen3 Coder Architecture Deep Dive",
                    "url": "https://example.org/qwen3-coder",
                    "source": "hacker_news",
                    "hn_id": "777001",
                    "engagement": 260,
                    "published_at": topic_scout._format_utc(future - timedelta(hours=1)),
                }]
            ],
        )
        self.assertEqual(1, snooze_res["saved_count"])
        snooze_tid = snooze_res["candidates"][0]["topic_id"]
        topic_scout.apply_topic_action(self.db_path, snooze_tid, action="snooze", days=14, now_utc=future)

        after_snooze = future + timedelta(days=15)
        resurfaced = topic_scout.run_topic_scout(
            db_path=self.db_path,
            data_root=self.data_root,
            max_candidates=5,
            now_utc=after_snooze,
            fetchers=[
                lambda _dt: [{
                    "title": "Qwen3 Coder Architecture Deep Dive",
                    "url": "https://example.org/qwen3-coder",
                    "source": "hacker_news",
                    "hn_id": "777001",
                    "engagement": 260,
                    "published_at": topic_scout._format_utc(after_snooze - timedelta(hours=1)),
                }]
            ],
        )
        self.assertEqual(1, resurfaced["saved_count"])
        new_tid = resurfaced["candidates"][0]["topic_id"]
        self.assertNotEqual(snooze_tid, new_tid)

        rebound_dup = topic_scout.run_topic_scout(
            db_path=self.db_path,
            data_root=self.data_root,
            max_candidates=5,
            now_utc=after_snooze + timedelta(hours=1),
            fetchers=[
                lambda _dt: [{
                    "title": "Qwen3 Coder Architecture Deep Dive",
                    "url": "https://example.org/qwen3-coder",
                    "source": "hacker_news",
                    "hn_id": "777001",
                    "engagement": 260,
                    "published_at": topic_scout._format_utc(after_snooze - timedelta(hours=1)),
                }]
            ],
        )
        self.assertEqual(0, rebound_dup["saved_count"])

    def test_xml_doctype_rejected_in_rss_parser(self) -> None:
        unsafe_xml = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "bad">]><rss><channel></channel></rss>'
        with self.assertRaisesRegex(topic_scout.TopicScoutError, "unsafe_xml_doctype"):
            topic_scout._parse_feed_xml(unsafe_xml, "test_feed", self.now)

    def test_offline_hn_hf_and_rss_atom_feed_parsers(self) -> None:
        hn_json = json.dumps({
            "hits": [
                {
                    "objectID": "101",
                    "title": "DeepSeek R2 LLM benchmark breakdown",
                    "url": "https://example.org/deepseek-r2",
                    "points": 210,
                    "num_comments": 45,
                    "created_at": "2026-12-12T10:00:00Z",
                },
                {
                    "objectID": "102",
                    "title": "Homemade sourdough bread recipe",
                    "url": "https://example.org/bread",
                    "points": 300,
                    "num_comments": 20,
                    "created_at": "2026-12-12T10:00:00Z",
                },
            ]
        }).encode("utf-8")
        with patch.object(topic_scout, "_http_get_bytes", return_value=hn_json) as m_hn_get:
            hn_items = topic_scout._fetch_hn_ai(self.now)
        hn_url = m_hn_get.call_args.args[0]
        self.assertIn("tags=story", hn_url)
        self.assertIn("hitsPerPage=100", hn_url)
        self.assertNotIn("query=", hn_url)
        self.assertEqual(1, len(hn_items))
        self.assertEqual("101", hn_items[0]["hn_id"])

        hf_json = json.dumps([
            {
                "paper": {
                    "id": "2612.04321",
                    "title": "Sparse MoE Routing",
                    "summary": "Faster inference",
                    "upvotes": 88,
                    "publishedAt": "2026-12-12T05:00:00Z",
                }
            }
        ]).encode("utf-8")
        with patch.object(topic_scout, "_http_get_bytes", return_value=hf_json):
            hf_items = topic_scout._fetch_hf_daily_papers(self.now)
        self.assertEqual(1, len(hf_items))
        self.assertEqual("arxiv:2612.04321", hf_items[0]["external_id"])

        atom_xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<title>Release notes from ollama</title>'
            '<entry>'
            '<title>v0.16.0</title>'
            '<link rel="alternate" href="https://github.com/ollama/ollama/releases/tag/v0.16.0"/>'
            '<updated>2026-12-12T08:00:00Z</updated>'
            '<summary>New quantized model runner</summary>'
            '</entry>'
            '</feed>'
        )
        rss_items = topic_scout._parse_feed_xml(atom_xml, "gh_ollama", self.now)
        self.assertEqual(1, len(rss_items))
        self.assertIn("ollama", rss_items[0]["title"].lower())


class TopicScoutRoutesAndWorkflowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.tmp)
        self.data_root = self.root / "data"
        self.data_root.mkdir()
        self.defaults_path = self.root / "state" / "defaults.json"
        self.topic_db_path = self.data_root / "_memory" / "topics.sqlite"
        self.now = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)

    def test_server_and_bridge_topic_routes(self) -> None:
        server = load_server_module()
        with patch.object(server, "DATA_DIR", self.data_root):
            res = server._run_topic_scout_sync(
                SimpleNamespace(max_candidates=3, use_tavily=False, use_llm=False, dry_run=False),
                fetchers=[
                    lambda _dt: [{
                        "title": "vLLM 0.9 Quantized Speculative Decoding",
                        "url": "https://github.com/vllm-project/vllm/releases/tag/v0.9.0",
                        "source": "gh_vllm",
                        "engagement": 210,
                    }]
                ],
            )
            self.assertTrue(res["ok"])
            self.assertEqual(1, res["saved_count"])

            listed = asyncio.run(server.list_topics_endpoint(status="candidate", limit=10))
            self.assertTrue(listed["ok"])
            self.assertEqual(1, len(listed["topics"]))

            with self.assertRaises(server.HTTPException) as bad_req:
                server._run_topic_scout_sync(SimpleNamespace(max_candidates=99, use_tavily=False, use_llm=False, dry_run=False))
            self.assertEqual(422, bad_req.exception.status_code)

        # Bridge proxy test against an in-process mock factory server.
        seen_requests: list[tuple[str, str, str, bytes]] = []

        class MockFactory(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                seen_requests.append(("GET", self.path, self.headers.get("X-N8N-Bridge-Token", ""), b""))
                body = json.dumps({"ok": True, "topics": [{"topic_id": "topic_001122334455"}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length else b""
                seen_requests.append(("POST", self.path, self.headers.get("X-N8N-Bridge-Token", ""), raw))
                body = json.dumps({"ok": True, "run_id": "run_1234567890ab", "saved_count": 2, "candidates": []}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        factory_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockFactory)
        self.addCleanup(factory_srv.server_close)
        self.addCleanup(factory_srv.shutdown)
        threading.Thread(target=factory_srv.serve_forever, daemon=True).start()
        factory_port = factory_srv.server_address[1]

        bridge = load_bridge_module("n8n_bridge_topic_scout_test")
        bridge.TOKEN = "bridge-secret"
        bridge.VIDEO_FACTORY_BASE_URL = f"http://127.0.0.1:{factory_port}"
        bridge_srv = ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
        self.addCleanup(bridge_srv.server_close)
        self.addCleanup(bridge_srv.shutdown)
        threading.Thread(target=bridge_srv.serve_forever, daemon=True).start()
        bridge_url = f"http://127.0.0.1:{bridge_srv.server_address[1]}"

        code_unauth, _, _ = _http_request(f"{bridge_url}/topics")
        self.assertEqual(401, code_unauth)

        code_bad_qs, _, _ = _http_request(f"{bridge_url}/topics?status=bogus", headers={"X-N8N-Bridge-Token": "bridge-secret"})
        self.assertEqual(400, code_bad_qs)

        code_get, _, raw_get = _http_request(
            f"{bridge_url}/topics?status=candidate&limit=10",
            headers={"X-N8N-Bridge-Token": "bridge-secret"},
        )
        self.assertEqual(200, code_get)
        self.assertEqual("topic_001122334455", json.loads(raw_get)["topics"][0]["topic_id"])

        code_post, _, raw_post = _http_request(
            f"{bridge_url}/topics/scout",
            method="POST",
            headers={"Content-Type": "application/json", "X-N8N-Bridge-Token": "bridge-secret"},
            body=json.dumps({"max_candidates": 4, "use_tavily": False}).encode("utf-8"),
        )
        self.assertEqual(200, code_post)
        self.assertEqual("run_1234567890ab", json.loads(raw_post)["run_id"])
        self.assertEqual(2, len(seen_requests))
        self.assertEqual("bridge-secret", seen_requests[0][2])
        self.assertEqual("/topics?status=candidate&limit=10", seen_requests[0][1])
        self.assertEqual({"max_candidates": 4, "use_tavily": False}, json.loads(seen_requests[1][3]))

    def test_studio_topics_apis_generate_actions_manual_record_and_telegram_digest(self) -> None:
        studio = _load_studio()
        store = studio.DefaultsStore(self.defaults_path)
        reader = studio.JobReader(self.data_root, public_url="https://clawsrv.tail6629b1.ts.net:50494")
        httpd = studio.create_server(
            "127.0.0.1",
            0,
            defaults_store=store,
            job_reader=reader,
            bridge_token="studio-bridge-tok",
            ui_enabled=True,
            public_url="https://clawsrv.tail6629b1.ts.net:50494",
            kokoro_url="http://127.0.0.1:1",
            video_factory_url="http://127.0.0.1:50090",
            create_webhook_url="http://127.0.0.1:5678/webhook/video-factory-studio",
            upload_webhook_url="http://127.0.0.1:5678/webhook/video-factory-upload",
            telegram_bot_token="123456:BOT_TOKEN",
            telegram_chat_id="99887766",
        )
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
        csrf = {"Content-Type": "application/json", "X-Video-Factory-Studio": "1"}

        # Empty GET before DB exists returns 200 without creating DB.
        code_empty, _, raw_empty = _http_request(f"{base_url}/api/topics")
        self.assertEqual(200, code_empty)
        self.assertEqual([], json.loads(raw_empty)["topics"])
        self.assertFalse(self.topic_db_path.exists())

        # CSRF enforced on POST /api/topics/scout.
        code_no_csrf, _, _ = _http_request(
            f"{base_url}/api/topics/scout", method="POST", headers={"Content-Type": "application/json"}, body=b"{}",
        )
        self.assertEqual(403, code_no_csrf)

        with patch.object(studio, "_post_factory_json", return_value=(200, {"ok": True, "run_id": "run_abc123def456", "saved_count": 1})) as m_fac:
            code_scout, _, raw_scout = _http_request(
                f"{base_url}/api/topics/scout", method="POST", headers=csrf, body=json.dumps({"max_candidates": 5}).encode("utf-8"),
            )
        self.assertEqual(200, code_scout)
        self.assertTrue(json.loads(raw_scout)["ok"])
        m_fac.assert_called_once()

        # Populate two candidate topics.
        scouted = topic_scout.run_topic_scout(
            db_path=self.topic_db_path,
            data_root=self.data_root,
            now_utc=self.now,
            fetchers=[
                lambda _dt: [
                    {"title": "Claude 4.5 Tool Use Benchmarks", "url": "https://anthropic.com/news/claude-45", "source": "hacker_news", "engagement": 220},
                    {"title": "Ollama 0.16 Speculative Decoding", "url": "https://github.com/ollama/ollama/releases/tag/v0.16.0", "source": "gh_ollama", "engagement": 180},
                ]
            ],
        )
        self.assertEqual(2, scouted["saved_count"])
        t1, t2 = scouted["candidates"][0]["topic_id"], scouted["candidates"][1]["topic_id"]

        # Snooze & restore & dismiss actions.
        code_bad_act, _, _ = _http_request(
            f"{base_url}/api/topics/{t2}/action", method="POST", headers=csrf, body=json.dumps({"action": "bogus"}).encode("utf-8"),
        )
        self.assertEqual(400, code_bad_act)

        code_bad_id, _, _ = _http_request(
            f"{base_url}/api/topics/not_a_topic/action", method="POST", headers=csrf, body=json.dumps({"action": "dismiss"}).encode("utf-8"),
        )
        self.assertEqual(400, code_bad_id)

        code_snooze, _, raw_snooze = _http_request(
            f"{base_url}/api/topics/{t2}/action", method="POST", headers=csrf, body=json.dumps({"action": "snooze", "days": 7}).encode("utf-8"),
        )
        self.assertEqual(200, code_snooze)
        self.assertEqual("snoozed", json.loads(raw_snooze)["topic"]["status"])

        code_restore, _, raw_restore = _http_request(
            f"{base_url}/api/topics/{t2}/action", method="POST", headers=csrf, body=json.dumps({"action": "restore"}).encode("utf-8"),
        )
        self.assertEqual(200, code_restore)
        self.assertEqual("candidate", json.loads(raw_restore)["topic"]["status"])

        # Generate Video from t1 -> forwards topic + key_points (and NO seed_sources) to Studio Webhook.
        # Also verifies audience_preset resolution and invalid preset rejection.
        code_def, _, raw_def = _http_request(f"{base_url}/api/defaults")
        self.assertEqual(200, code_def)
        presets = json.loads(raw_def)["options"]["audience_presets"]
        preset_ids = [p["id"] for p in presets]
        self.assertEqual(["default", "general_public", "tech_curious", "builders", "deep_tech"], preset_ids)

        code_bad_aud, _, raw_bad_aud = _http_request(
            f"{base_url}/api/topics/{t1}/generate",
            method="POST",
            headers=csrf,
            body=json.dumps({"audience_preset": "unknown_preset"}).encode("utf-8"),
        )
        self.assertEqual(400, code_bad_aud)
        self.assertEqual("invalid_audience_preset", json.loads(raw_bad_aud)["error"])

        with patch.object(studio, "_post_loopback_webhook", return_value=(200, {"ok": True, "job_id": "job_face1234", "status": "queued"})) as m_wh:
            code_gen, _, raw_gen = _http_request(
                f"{base_url}/api/topics/{t1}/generate",
                method="POST",
                headers=csrf,
                body=json.dumps({"audience_preset": "general_public"}).encode("utf-8"),
            )
        self.assertEqual(200, code_gen)
        gen_payload = json.loads(raw_gen)
        self.assertEqual("job_face1234", gen_payload["job_id"])
        sent_webhook_payload = m_wh.call_args.args[1]
        self.assertNotIn("seed_sources", sent_webhook_payload)
        self.assertTrue(sent_webhook_payload["topic"])
        self.assertIsInstance(sent_webhook_payload["key_points"], list)
        self.assertIn("General public", sent_webhook_payload["audience"])
        self.assertIn("topicAudienceChoices", studio.STUDIO_HTML)
        self.assertIn("buildAudienceBar", studio.STUDIO_HTML)

        # Duplicate generate on already queued topic fails 409.
        code_dup, _, raw_dup = _http_request(
            f"{base_url}/api/topics/{t1}/generate", method="POST", headers=csrf, body=b"{}",
        )
        self.assertEqual(409, code_dup)
        self.assertEqual("topic_already_covered", json.loads(raw_dup)["error"])

        # If linked job fails, Studio overlays status=failed and permits retry.
        _write_json(self.data_root / "job_face1234" / "status.json", {"job_id": "job_face1234", "status": "failed", "stage": "render"})
        with patch.object(studio, "_post_loopback_webhook", return_value=(200, {"ok": True, "job_id": "job_cafe4321", "status": "queued"})):
            code_retry, _, raw_retry = _http_request(
                f"{base_url}/api/topics/{t1}/generate", method="POST", headers=csrf, body=b"{}",
            )
        self.assertEqual(200, code_retry)
        self.assertEqual("job_cafe4321", json.loads(raw_retry)["job_id"])

        # Live job status overlay marks job_cafe4321 as rendered on GET /api/topics?status=covered.
        _write_json(self.data_root / "job_cafe4321" / "status.json", {"job_id": "job_cafe4321", "status": "completed", "stage": "finalize"})
        code_cov, _, raw_cov = _http_request(f"{base_url}/api/topics?status=covered")
        self.assertEqual(200, code_cov)
        cov_topics = json.loads(raw_cov)["topics"]
        self.assertEqual("rendered", cov_topics[0]["status"])
        self.assertEqual("completed", cov_topics[0]["live_job_status"])

        # Covered/completed topic still blocks plain duplicate generate (409), validates bool regenerate (400),
        # and permits explicit fresh regeneration (regenerate=True) while blocking concurrent in-flight runs.
        code_cov_dup, _, raw_cov_dup = _http_request(
            f"{base_url}/api/topics/{t1}/generate", method="POST", headers=csrf, body=b"{}",
        )
        self.assertEqual(409, code_cov_dup)
        self.assertEqual("topic_already_covered", json.loads(raw_cov_dup)["error"])

        code_bad_regen, _, raw_bad_regen = _http_request(
            f"{base_url}/api/topics/{t1}/generate",
            method="POST",
            headers=csrf,
            body=json.dumps({"regenerate": "yes"}).encode("utf-8"),
        )
        self.assertEqual(400, code_bad_regen)
        self.assertEqual("invalid_regenerate", json.loads(raw_bad_regen)["error"])

        with patch.object(studio, "_post_loopback_webhook", return_value=(200, {"ok": True, "job_id": "job_dead1234", "status": "queued"})) as m_regen_wh:
            code_regen, _, raw_regen = _http_request(
                f"{base_url}/api/topics/{t1}/generate",
                method="POST",
                headers=csrf,
                body=json.dumps({"regenerate": True, "audience_preset": "builders"}).encode("utf-8"),
            )
        self.assertEqual(200, code_regen)
        regen_payload = json.loads(raw_regen)
        self.assertTrue(regen_payload["regenerated"])
        self.assertEqual("job_cafe4321", regen_payload["previous_job_id"])
        self.assertEqual("job_dead1234", regen_payload["job_id"])
        self.assertEqual("technical", regen_payload["angle_mode"])
        self.assertTrue(m_regen_wh.call_args.args[1]["topic"])
        t1_after_regen = topic_scout.get_topic(self.topic_db_path, t1)
        assert t1_after_regen is not None
        self.assertEqual("queued", t1_after_regen["status"])
        self.assertEqual("job_dead1234", t1_after_regen["job_id"])

        _write_json(self.data_root / "job_dead1234" / "status.json", {"job_id": "job_dead1234", "status": "running", "stage": "render"})
        code_inflight, _, raw_inflight = _http_request(
            f"{base_url}/api/topics/{t1}/generate",
            method="POST",
            headers=csrf,
            body=json.dumps({"regenerate": True}).encode("utf-8"),
        )
        self.assertEqual(409, code_inflight)
        self.assertEqual("topic_job_in_progress", json.loads(raw_inflight)["error"])
        _write_json(self.data_root / "job_dead1234" / "status.json", {"job_id": "job_dead1234", "status": "completed", "stage": "finalize"})

        # 9:16 Short creation + covered protection + fresh Short regeneration + UI control strings.
        with patch.object(studio, "_post_loopback_webhook", return_value=(200, {"ok": True, "job_id": "job_55667788", "status": "queued"})):
            code_short, _, raw_short = _http_request(
                f"{base_url}/api/topics/{t1}/generate",
                method="POST",
                headers=csrf,
                body=json.dumps({"aspect_ratio": "9:16"}).encode("utf-8"),
            )
        self.assertEqual(200, code_short)
        self.assertEqual("9:16", json.loads(raw_short)["aspect_ratio"])

        _write_json(self.data_root / "job_55667788" / "status.json", {"job_id": "job_55667788", "status": "completed", "stage": "finalize"})
        code_short_dup, _, raw_short_dup = _http_request(
            f"{base_url}/api/topics/{t1}/generate",
            method="POST",
            headers=csrf,
            body=json.dumps({"aspect_ratio": "9:16"}).encode("utf-8"),
        )
        self.assertEqual(409, code_short_dup)
        self.assertEqual("topic_short_already_covered", json.loads(raw_short_dup)["error"])

        with patch.object(studio, "_post_loopback_webhook", return_value=(200, {"ok": True, "job_id": "job_99aa11bb", "status": "queued"})):
            code_short_regen, _, raw_short_regen = _http_request(
                f"{base_url}/api/topics/{t1}/generate",
                method="POST",
                headers=csrf,
                body=json.dumps({"aspect_ratio": "9:16", "regenerate": True}).encode("utf-8"),
            )
        self.assertEqual(200, code_short_regen)
        short_regen_payload = json.loads(raw_short_regen)
        self.assertTrue(short_regen_payload["regenerated"])
        self.assertEqual("job_55667788", short_regen_payload["previous_job_id"])
        self.assertEqual("job_99aa11bb", short_regen_payload["job_id"])

        _write_json(self.data_root / "job_99aa11bb" / "status.json", {"job_id": "job_99aa11bb", "status": "running", "stage": "tts"})
        code_short_inflight, _, raw_short_inflight = _http_request(
            f"{base_url}/api/topics/{t1}/generate",
            method="POST",
            headers=csrf,
            body=json.dumps({"aspect_ratio": "9:16", "regenerate": True}).encode("utf-8"),
        )
        self.assertEqual(409, code_short_inflight)
        self.assertEqual("topic_short_in_progress", json.loads(raw_short_inflight)["error"])

        for expected_ui_token in ("Regenerate Fresh", "Regenerate Short (9:16)", "Load in Form", "isLongRendered"):
            self.assertIn(expected_ui_token, studio.STUDIO_HTML)

        # Manual /api/jobs/start records topic in topics.sqlite.
        with patch.object(studio, "_post_loopback_webhook", return_value=(200, {"ok": True, "job_id": "job_beef5678", "status": "queued"})):
            code_start, _, _ = _http_request(
                f"{base_url}/api/jobs/start",
                method="POST",
                headers=csrf,
                body=json.dumps({"topic": "Manual LangGraph v1 State Engine Walkthrough"}).encode("utf-8"),
            )
        self.assertEqual(200, code_start)
        all_topics = topic_scout.list_topics(self.topic_db_path, status_filter="all")["topics"]
        self.assertTrue(any(item["job_id"] == "job_beef5678" and item["origin"] == "manual_studio" for item in all_topics))

        # Telegram topic_digest notification formats escaped HTML & /#topics button.
        with patch.object(studio, "send_telegram_notification", return_value={"ok": True, "sent": True}) as m_tg:
            code_tg, _, _ = _http_request(
                f"{base_url}/internal/notify/telegram",
                method="POST",
                headers={"Content-Type": "application/json", "X-N8N-Bridge-Token": "studio-bridge-tok"},
                body=json.dumps({
                    "event": "topic_digest",
                    "fetched_count": 12,
                    "deduped_count": 3,
                    "candidates": [
                        {"title": "Agent <MCP> Spec v2", "video_fit_score": 91, "request_category": "tool_or_framework", "why_trending": "Official spec update"},
                    ],
                }).encode("utf-8"),
            )
        self.assertEqual(200, code_tg)
        tg_kwargs = m_tg.call_args.kwargs
        self.assertEqual("Review Topics in Studio", tg_kwargs["button_text"])
        self.assertTrue(tg_kwargs["preview_url"].endswith("/#topics"))
        self.assertIn("Agent &lt;MCP&gt; Spec v2", tg_kwargs["text_html"])
        self.assertIn("[91/100]", tg_kwargs["text_html"])

        # Symlink DB path returns 503 topic_store_unavailable on GET /api/topics.
        sym_db = self.root / "bad_topics.sqlite"
        sym_db.symlink_to(self.topic_db_path)
        with patch.dict(os.environ, {"VIDEO_FACTORY_TOPIC_MEMORY_PATH": str(sym_db)}):
            # TopicScoutError -> 400 on symlink, and sqlite3/OS error -> 503.
            code_sym, _, _ = _http_request(f"{base_url}/api/topics")
            self.assertEqual(400, code_sym)
        with patch.object(studio, "list_topics", side_effect=OSError("disk error")):
            code_503, _, raw_503 = _http_request(f"{base_url}/api/topics")
            self.assertEqual(503, code_503)
            self.assertEqual("topic_store_unavailable", json.loads(raw_503)["error"])

        # Embedded STUDIO_HTML JavaScript parses cleanly with node --check.
        if shutil.which("node"):
            match = re.search(r"<script>(.*)</script>", studio.STUDIO_HTML, re.S)
            assert match is not None
            js_file = self.root / "studio_topics_check.js"
            js_file.write_text(match.group(1), encoding="utf-8")
            res = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True, timeout=10)
            self.assertEqual(0, res.returncode, res.stderr)

    def test_topic_scout_workflow_contract_and_token_injection(self) -> None:
        wf_path = ROOT / "workflows" / "video-factory-topic-scout.json"
        raw = wf_path.read_bytes()
        generated = subprocess.check_output([sys.executable, "scripts/build_topic_scout_workflow.py"], cwd=ROOT, timeout=20)
        self.assertEqual(generated, raw)

        wf = json.loads(raw)
        self.assertIs(False, wf["active"])
        self.assertEqual({}, wf["pinData"])

        def collect_ids(obj):
            ids = [obj["id"], *(node["id"] for node in obj["nodes"])]
            for node in obj["nodes"]:
                for field in node.get("parameters", {}).get("assignments", {}).get("assignments", []):
                    ids.append(field["id"])
            return ids

        scout_ids = collect_ids(wf)
        self.assertEqual(len(scout_ids), len(set(scout_ids)))
        for existing_name in (
            "video-factory-production.json",
            "video-factory-upload-approved.json",
            "video-factory-run-and-preview.json",
            "video-factory-feature-preview.json",
        ):
            existing = json.loads((ROOT / "workflows" / existing_name).read_text(encoding="utf-8"))
            self.assertFalse(set(scout_ids).intersection(collect_ids(existing)), existing_name)

        nodes = {n["name"]: n for n in wf["nodes"]}
        self.assertIn("Daily AI Topic Schedule", nodes)
        self.assertEqual("n8n-nodes-base.scheduleTrigger", nodes["Daily AI Topic Schedule"]["type"])
        self.assertIn("Manual Trigger", nodes)
        self.assertEqual(False, nodes["Scout Trending AI Topics"]["retryOnFail"])
        self.assertEqual(False, nodes["Send Telegram Topic Digest"]["retryOnFail"])
        self.assertIn("__N8N_BRIDGE_TOKEN__", raw.decode("utf-8"))

        rendered_out = self.root / "scout.rendered.json"
        subprocess.run(
            [sys.executable, "scripts/import_video_factory_workflow.py", str(wf_path), str(rendered_out)],
            cwd=ROOT,
            env={**os.environ, "N8N_BRIDGE_TOKEN": "test-render-token-123"},
            check=True,
            capture_output=True,
            timeout=10,
        )
        rendered_text = rendered_out.read_text(encoding="utf-8")
        self.assertIn("test-render-token-123", rendered_text)
        self.assertNotIn("__N8N_BRIDGE_TOKEN__", rendered_text)

    def test_audience_adaptation_for_general_public_vs_technical_pipeline(self) -> None:
        from video_factory.stages import decision_engine

        server = load_server_module()
        pub_aud = "General public and everyday users — plain English, relatable real-world impact, avoid code and unexplained jargon"
        curious_aud = "Tech-curious general viewers and creators — clear big-picture concepts"
        eng_aud = "Senior engineers and technical specialists — deep architecture"

        self.assertEqual("general_public", server._audience_profile(pub_aud))
        self.assertEqual("tech_curious", server._audience_profile(curious_aud))
        self.assertEqual("technical", server._audience_profile(eng_aud))
        self.assertEqual("technical", server._audience_profile(""))

        # Architect and Script prompts shift away from senior-engineer / code/CLI mandates for general public.
        arch_pub = server.build_architect_prompt("Evolution Strategies vs RLHF", 3, audience=pub_aud)
        self.assertIn("accessible, mainstream YouTube explainer", arch_pub)
        self.assertIn("NEVER choose 'terminal', 'config', or 'code'", arch_pub)
        arch_def = server.build_architect_prompt("Evolution Strategies vs RLHF", 3, audience="")
        self.assertIn("technical YouTube explainer", arch_def)

        script_pub = server.build_prompt("Evolution Strategies vs RLHF", 3, audience=pub_aud)
        self.assertIn("science-and-tech storyteller", script_pub)
        self.assertIn("omit 'code', 'config_snippet', and 'command_list'", script_pub)
        self.assertNotIn("Write like a senior engineer", script_pub)
        script_def = server.build_prompt("Evolution Strategies vs RLHF", 3, audience="")
        self.assertIn("Write like a senior engineer", script_def)

        # Visual balance must NOT auto-inject synthetic terminal/config panels for general public or tech-curious audiences.
        def _sample_concept_sections():
            return [
                {"id": "s1", "text": "Intro text.", "duration_seconds": 15.0, "section_title": "Hook", "visual_hint": "concept", "visual_icon": "zap", "key_points": ["A", "B"]},
                {"id": "s2", "text": "Middle text.", "duration_seconds": 15.0, "section_title": "Impact", "visual_hint": "concept", "visual_icon": "globe", "key_points": ["C", "D"]},
                {"id": "s3", "text": "Takeaway text.", "duration_seconds": 15.0, "section_title": "Takeaway", "visual_hint": "concept", "visual_icon": "rocket", "key_points": ["E", "F"]},
            ]

        pub_balanced = server._apply_professional_visual_balance(
            _sample_concept_sections(),
            "Kubernetes API architecture",
            audience=pub_aud,
        )
        self.assertFalse(any(s["visual_hint"] in {"terminal", "config", "code"} for s in pub_balanced))
        tech_balanced = server._apply_professional_visual_balance(
            _sample_concept_sections(),
            "Kubernetes API architecture",
            audience="",
        )
        self.assertEqual(_sample_concept_sections(), tech_balanced)

        # Decision engine avoids code focus and 3D architecture for general public audience.
        pub_signals = decision_engine.analyze_topic_signals(
            "Kubernetes CLI kubectl cluster mesh architecture pipeline",
            audience=pub_aud,
        )
        self.assertNotEqual("code", pub_signals["recommended_visual_focus"])
        self.assertFalse(pub_signals["recommended_three_d_enabled"])
        triage_prompt = decision_engine.build_decision_triage_prompt(
            "GPT-6.3 Astra",
            pub_signals,
            audience=pub_aud,
        )
        self.assertIn("general public", triage_prompt.lower())

        # LLM SEO prompt adapts to general public audience.
        captured_prompts: list[str] = []

        def fake_completion(_client, **kwargs):
            captured_prompts.append(kwargs["messages"][0]["content"])
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"youtube_title": "What New AI Means For You"})))],
                usage=None,
            )

        with (
            patch.object(server, "make_openrouter_client", return_value=object()),
            patch.object(server, "_create_openrouter_completion", side_effect=fake_completion),
        ):
            seo_res = server.build_seo_metadata(
                {"title": "GPT-6.3 Astra", "subtitle": "Overview", "sections": [{"section_title": "Why It Matters"}]},
                "GPT-6.3 Astra Deep Dive",
                3,
                api_key="sk-or-test",
                use_llm=True,
                audience=pub_aud,
            )
        self.assertEqual("What New AI Means For You", seo_res["youtube_title"])
        self.assertIn("everyday, non-technical viewers", captured_prompts[0])

    def test_dual_angle_sqlite_migration_scout_persistence_and_studio_public_selection(self) -> None:
        import sqlite3
        import urllib.request

        # 1. Create a pre-Wave-1.3 legacy topics.sqlite lacking public_* columns.
        data_root = self.root / "dual_angle_data"
        (data_root / "_memory").mkdir(parents=True, exist_ok=True)
        db_path = data_root / "_memory" / "topics.sqlite"
        conn = sqlite3.connect(str(db_path))
        conn.execute(
            """
            CREATE TABLE topics (
                topic_id TEXT PRIMARY KEY,
                canonical_entity TEXT NOT NULL,
                angle TEXT NOT NULL,
                request_category TEXT NOT NULL,
                title TEXT NOT NULL,
                suggested_topic TEXT NOT NULL,
                why_trending TEXT NOT NULL,
                key_points_json TEXT NOT NULL,
                source_urls_json TEXT NOT NULL,
                source_count INTEGER NOT NULL,
                video_fit_score INTEGER NOT NULL,
                status TEXT NOT NULL,
                origin TEXT NOT NULL,
                job_id TEXT NOT NULL DEFAULT '',
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                covered_at TEXT NOT NULL DEFAULT '',
                cooldown_until TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE scout_runs (
                run_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                fetched_count INTEGER NOT NULL,
                deduped_count INTEGER NOT NULL,
                saved_count INTEGER NOT NULL,
                used_llm INTEGER NOT NULL,
                source_stats_json TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO topics VALUES (
                'topic_aabbccddeeff', 'legacy-ai', 'release', 'model_release',
                'Legacy AI Technical Release', 'Legacy AI: architecture and kernel details',
                'Trending on HN', '["Tech point 1"]', '[]', 1, 80, 'candidate', 'scout', '',
                '2026-12-10T00:00:00Z', '2026-12-10T00:00:00Z', '', '', '2026-12-10T00:00:00Z'
            )
            """
        )
        conn.commit()
        conn.close()

        # Read-only list_topics works safely on legacy DB before migration.
        pre_list = topic_scout.list_topics(db_path, status_filter="candidate")
        self.assertEqual(1, len(pre_list["topics"]))
        self.assertEqual("", pre_list["topics"][0]["public_title"])
        self.assertEqual([], pre_list["topics"][0]["public_key_points"])

        # init_topic_store safely migrates schema in place.
        topic_scout.init_topic_store(db_path)
        conn = sqlite3.connect(str(db_path))
        cols = {row[1] for row in conn.execute("PRAGMA table_info(topics)").fetchall()}
        conn.close()
        self.assertTrue({"public_title", "public_suggested_topic", "public_key_points_json"}.issubset(cols))

        # 2. Dual-angle scout persistence (LLM + deterministic fallback).
        now = datetime(2026, 12, 13, 18, 0, tzinfo=timezone.utc)

        def fetcher_dual(_now):
            return [
                {
                    "title": "Astra 6.3 Model Release With 10x Lower Inference Cost",
                    "url": "https://example.com/astra-6-3-release",
                    "source": "hn_ai",
                    "engagement": 220,
                    "published_at": "2026-12-13T16:00:00Z",
                    "summary": "New reasoning model cuts inference cost while keeping top accuracy.",
                },
                {
                    "title": "OpenVox Local Voice Engine Launches",
                    "url": "https://example.com/openvox-launch",
                    "source": "hf_papers",
                    "engagement": 140,
                    "published_at": "2026-12-13T15:00:00Z",
                    "summary": "Real-time voice synthesis runs on consumer laptops.",
                },
            ]

        def fake_llm(_sys, _usr):
            return json.dumps({
                "selected": [
                    {
                        "cluster_index": 0,
                        "duplicate_of_id": None,
                        "canonical_entity": "astra-6-3",
                        "angle": "release",
                        "request_category": "model_release",
                        "title": "Astra 6.3: Sparse MoE Architecture & API Benchmarks",
                        "suggested_topic": "Astra 6.3 sparse MoE routing, KV-cache quantization, and API pricing",
                        "key_points": ["Sparse MoE routing", "API token pricing", "Latency benchmarks"],
                        "public_title": "Astra 6.3 Just Made AI 10x Cheaper — What Changes For You?",
                        "public_suggested_topic": "How Astra 6.3 changes everyday AI apps, monthly costs, and where it still messes up",
                        "public_key_points": ["Everyday speed and cost drop", "What normal users can build", "Real mistakes it still makes"],
                        "why_trending": "Major cost breakthrough across Hacker News.",
                        "video_fit_score": 92,
                    }
                ]
            })

        res_llm = topic_scout.run_topic_scout(
            db_path=db_path,
            data_root=data_root,
            max_candidates=2,
            now_utc=now,
            fetchers=[fetcher_dual],
            llm_fn=fake_llm,
        )
        self.assertEqual(1, res_llm["saved_count"])
        llm_cand = res_llm["candidates"][0]
        self.assertIn("10x Cheaper", llm_cand["public_title"])
        self.assertIn("everyday AI apps", llm_cand["public_suggested_topic"])
        self.assertEqual(3, len(llm_cand["public_key_points"]))

        # Deterministic fallback also generates non-empty public framing for the second story.
        res_det = topic_scout.run_topic_scout(
            db_path=db_path,
            data_root=data_root,
            max_candidates=2,
            now_utc=now,
            fetchers=[fetcher_dual],
            llm_fn=None,
        )
        self.assertEqual(1, res_det["saved_count"])
        det_cand = res_det["candidates"][0]
        self.assertTrue(det_cand["public_title"])
        self.assertTrue(det_cand["public_suggested_topic"])
        self.assertTrue(det_cand["public_key_points"])

        # 3. Studio /api/topics/{id}/generate switches framing between General Public vs Deep Tech.
        studio_mod = _load_studio()
        defaults_store = studio_mod.DefaultsStore(self.root / "dual_defaults.json")
        job_reader = studio_mod.JobReader(data_root, public_url="http://127.0.0.1:50094")
        captured_payloads: list[dict] = []

        def fake_post_webhook(url, payload, **kwargs):
            captured_payloads.append(payload)
            return 200, {"ok": True, "job_id": f"job_0000000{len(captured_payloads)}", "status": "queued"}

        server = studio_mod.create_server(
            "127.0.0.1",
            0,
            defaults_store=defaults_store,
            job_reader=job_reader,
            bridge_token="bridge-tok",
            ui_enabled=True,
            public_url="http://127.0.0.1:50094",
            kokoro_url="http://127.0.0.1:1",
            video_factory_url="http://127.0.0.1:50090",
            create_webhook_url="http://127.0.0.1:5678/webhook/test-create",
            upload_webhook_url="http://127.0.0.1:5678/webhook/test-upload",
            telegram_bot_token="",
            telegram_chat_id="",
        )
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.object(studio_mod, "_post_loopback_webhook", side_effect=fake_post_webhook):
                # General Public picks public_suggested_topic + public_key_points.
                req_pub = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/topics/{llm_cand['topic_id']}/generate",
                    data=json.dumps({"audience_preset": "general_public", "overrides": {}}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Video-Factory-Studio": "1"},
                    method="POST",
                )
                with urllib.request.urlopen(req_pub, timeout=10) as resp:
                    pub_out = json.loads(resp.read().decode("utf-8"))
                self.assertEqual("public", pub_out["angle_mode"])
                self.assertEqual(llm_cand["public_suggested_topic"], captured_payloads[0]["topic"])
                self.assertEqual(llm_cand["public_key_points"], captured_payloads[0]["key_points"])

                # Deep Tech picks technical suggested_topic + key_points.
                req_tech = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/topics/{det_cand['topic_id']}/generate",
                    data=json.dumps({"audience_preset": "deep_tech", "overrides": {}}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Video-Factory-Studio": "1"},
                    method="POST",
                )
                with urllib.request.urlopen(req_tech, timeout=10) as resp:
                    tech_out = json.loads(resp.read().decode("utf-8"))
                self.assertEqual("technical", tech_out["angle_mode"])
                self.assertEqual(det_cand["suggested_topic"], captured_payloads[1]["topic"])
                self.assertEqual(det_cand["key_points"], captured_payloads[1]["key_points"])
        finally:
            server.shutdown()
            server.server_close()
