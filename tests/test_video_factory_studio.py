"""Offline unit and HTTP contract tests for scripts/video_factory_studio.py."""

from __future__ import annotations

from http.client import HTTPConnection
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
STUDIO_PATH = ROOT / "scripts" / "video_factory_studio.py"

spec = importlib.util.spec_from_file_location("video_factory_studio", STUDIO_PATH)
assert spec is not None and spec.loader is not None
studio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(studio)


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


class StudioWorkspaceTest(unittest.TestCase):
    def test_navigation_and_controls_have_unique_targets(self):
        from html.parser import HTMLParser

        ids, labels, routes, pages, visible = [], [], [], [], []

        class Markup(HTMLParser):
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if "id" in attrs:
                    ids.append(attrs["id"])
                for key in ("for", "aria-controls", "aria-labelledby", "aria-describedby"):
                    labels.extend(attrs.get(key, "").split())
                if "data-route" in attrs:
                    routes.append(attrs["data-route"])
                if "data-page" in attrs:
                    pages.append(attrs["data-page"])
                    if "hidden" not in attrs:
                        visible.append(attrs["data-page"])

        Markup().feed(studio.STUDIO_HTML)
        self.assertCountEqual(pages, ["create", "topics", "videos", "style-playbook"])
        self.assertEqual(set(pages), set(routes))
        self.assertEqual(["create"], visible)
        self.assertEqual(len(set(ids)), len(ids))
        self.assertFalse(set(labels) - set(ids))
        self.assertIn('href="/#style-playbook"', studio.STUDIO_HTML)

    def test_workspace_controls_and_topic_generation(self):
        import shutil

        node = shutil.which("node")
        if not node:
            self.skipTest("Node required for Studio controls")
        result = subprocess.run(
            [node, str(ROOT / "tests" / "studio_workspace.cjs"), str(studio.STUDIO_ASSETS_DIR / "studio.js")],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(0, result.returncode, result.stderr)


class VideoFactoryStudioTest(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.root = Path(self.tmp)
        self.defaults_path = self.root / "state" / "defaults.json"
        self.data_root = self.root / "data"
        self.data_root.mkdir()
        self.token = "studio-test-bridge-token"
        self.store = studio.DefaultsStore(self.defaults_path)
        self.reader = studio.JobReader(self.data_root, public_url="https://clawsrv.tail6629b1.ts.net:50494")
        self.httpd = studio.create_server(
            "127.0.0.1",
            0,
            defaults_store=self.store,
            job_reader=self.reader,
            bridge_token=self.token,
            ui_enabled=True,
            public_url="https://clawsrv.tail6629b1.ts.net:50494",
            kokoro_url="http://127.0.0.1:1",
            create_webhook_url="http://127.0.0.1:5678/webhook/video-factory-studio",
            upload_webhook_url="http://127.0.0.1:5678/webhook/video-factory-upload",
            telegram_bot_token="123456:TEST_BOT_TOKEN_SECRET",
            telegram_chat_id="99887766",
        )
        self.port = self.httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.csrf_headers = {
            "Content-Type": "application/json",
            "X-Video-Factory-Studio": "1",
        }
        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def _create_sample_job(
        self,
        job_id: str = "job_1122aabb",
        *,
        status: str = "completed",
        expired: bool = False,
        with_thumb: bool = True,
        with_srt: bool = True,
        with_yt_mp4: bool = True,
        video_bytes: bytes = b"0123456789ABCDEFVIDEO",
    ) -> Path:
        job_dir = self.data_root / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        _write_json(
            job_dir / "request.json",
            {
                "job_id": job_id,
                "topic": "Zero-Trust Service Mesh <Demo>",
                "created_at": "2026-11-20T12:00:00Z",
                "tts_provider": "kokoro",
                "tts_voice": "am_liam",
                "visual_focus": "motion",
                "three_pilot_enabled": True,
            },
        )
        _write_json(
            job_dir / "props.json",
            {
                "sections": [
                    {"id": "s1", "three_pilot_enabled": True, "beats": [{"scene": "motion-three-architecture"}]}
                ]
            },
        )
        _write_json(
            job_dir / "seo.json",
            {
                "youtube_title": "Zero-Trust Mesh & Policy <Live>",
                "youtube_description": "00:00 Intro\n00:15 Architecture",
                "youtube_tags": ["kubernetes", "security"],
                "thumbnail_text": "ZERO TRUST",
                "pinned_comment": "Docs linked above.",
            },
        )
        _write_json(
            job_dir / "delivery.json",
            {
                "telegram": {"enabled": False},
                "youtube": {"video_id": None, "url": None, "last_error": None},
            },
        )
        if status == "completed" and not expired:
            (job_dir / "output.mp4").write_bytes(video_bytes)
            if with_yt_mp4:
                (job_dir / "output_youtube.mp4").write_bytes(b"YOUTUBE-" + video_bytes)
            if with_thumb:
                (job_dir / "thumbnail.png").write_bytes(b"\x89PNG\r\n\x1a\nFAKEPNG")
            if with_srt:
                (job_dir / "subtitles.srt").write_text(
                    "1\n00:00:00,000 --> 00:00:02,500\nHello world\n",
                    encoding="utf-8",
                )
        _write_json(
            job_dir / "status.json",
            {
                "job_id": job_id,
                "status": status,
                "stage": "finalize" if status == "completed" else "render",
                "artifacts_expired": expired,
                "selected_output_path": "output.mp4",
                "requested_duration_seconds": 60,
                "measured_duration_seconds": 54.2,
                "stage_durations_seconds": {"script": 4.5, "render": 20.0},
                "quality_status": "pass",
                "quality_diagnostic_status": "pass",
                "mix_diagnostic_status": "pass",
                "final_text_check_status": "pass",
                "upload_qc_status": "blocked",
                "upload_eligible": False,
                "output_path": "/secret/container/path/output.mp4",
                "error": "internal /secret/trace",
            },
        )
        return job_dir

    def test_cli_help_runs_with_site_packages_disabled(self):
        proc = subprocess.run(
            [sys.executable, "-S", str(STUDIO_PATH), "--help"],
            capture_output=True,
            text=True,
            timeout=10,
            env={"PYTHONDONTWRITEBYTECODE": "1"},
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("--defaults-path", proc.stdout)

    def test_health_and_ui_disabled_gates(self):
        code, _, raw = _http_request(f"{self.base_url}/health")
        self.assertEqual(200, code)
        health = json.loads(raw)
        self.assertTrue(health["ok"])
        self.assertTrue(health["ui_enabled"])
        self.assertTrue(health["telegram_configured"])
        self.assertTrue(health["telegram_bot_configured"])
        self.assertTrue(health["telegram_chat_configured"])
        self.assertNotIn("TEST_BOT_TOKEN_SECRET", raw.decode())

        self.httpd.telegram_chat_id = ""
        _, _, h2_raw = _http_request(f"{self.base_url}/health")
        h2 = json.loads(h2_raw)
        self.assertFalse(h2["telegram_configured"])
        self.assertTrue(h2["telegram_bot_configured"])
        self.assertFalse(h2["telegram_chat_configured"])
        self.httpd.telegram_chat_id = "99887766"

        with (
            patch.dict(
                os.environ,
                {
                    "TELEGRAM_BOT_TOKEN": "123:tok",
                    "TELEGRAM_CHAT_ID": "",
                    "ZEROCLAW_TELEGRAM_CHAT_ID": "77665544",
                    "N8N_BRIDGE_TOKEN": "t",
                },
                clear=False,
            ),
            patch.object(studio, "create_server") as mock_create,
        ):
            mock_srv = mock_create.return_value
            mock_srv.serve_forever.return_value = None
            rc = studio.main(["--defaults-path", str(self.defaults_path), "--data-root", str(self.data_root)])
        self.assertEqual(0, rc)
        self.assertEqual("123:tok", mock_create.call_args.kwargs["telegram_bot_token"])
        self.assertEqual("77665544", mock_create.call_args.kwargs["telegram_chat_id"])

        self.httpd.ui_enabled = False
        self.assertEqual(404, _http_request(f"{self.base_url}/")[0])
        self.assertEqual(404, _http_request(f"{self.base_url}/jobs/job_1122aabb")[0])
        self.assertEqual(401, _http_request(f"{self.base_url}/api/defaults")[0])
        ok_code, _, _ = _http_request(
            f"{self.base_url}/api/defaults",
            headers={"X-N8N-Bridge-Token": self.token},
        )
        self.assertEqual(200, ok_code)

    def test_persistent_defaults_crud_validation_and_restart_survival(self):
        code, _, raw = _http_request(f"{self.base_url}/api/defaults")
        self.assertEqual(200, code)
        initial = json.loads(raw)
        self.assertEqual(0, initial["defaults"]["target_duration_seconds"])
        self.assertEqual("am_liam", initial["defaults"]["tts_voice"])
        self.assertEqual("openai/gpt-6.2-sol", initial["defaults"]["script_model"])
        self.assertEqual("medium", initial["defaults"]["reasoning_effort"])
        self.assertEqual("theme", initial["defaults"]["frame_color"])
        self.assertIs(False, initial["defaults"]["captions_enabled"])
        self.assertEqual(studio.FALLBACK_KOKORO_VOICES, initial["options"]["voices"])
        self.assertIn("google/gemini-4-hydrogen", initial["options"]["script_models"])
        self.assertIn("low", initial["options"]["reasoning_efforts"])
        self.assertIn("purple", initial["options"]["frame_colors"])
        self.assertIn("default: false", studio.STUDIO_HTML)
        self.assertNotIn("default: true", studio.STUDIO_HTML)
        self.assertIn("collectChangedOverrides", studio.STUDIO_HTML)
        self.assertIn("defaultsFormTouched", studio.STUDIO_HTML)

        put_code, _, put_raw = _http_request(
            f"{self.base_url}/api/defaults",
            method="PUT",
            headers=self.csrf_headers,
            body=json.dumps({
                "target_duration_seconds": 180,
                "tts_voice": "bm_george",
                "tts_speed": 0.95,
                "visual_focus": "diagrams",
                "frame_color": "cyan",
                "script_model": "google/gemini-4-hydrogen:batch",
                "reasoning_effort": "minimal",
                "research_mode": "on_30d",
                "presenter": "Platform Ops",
                "background_music": True,
            }).encode("utf-8"),
        )
        self.assertEqual(200, put_code, put_raw)
        updated = json.loads(put_raw)
        self.assertEqual(180, updated["defaults"]["target_duration_seconds"])
        self.assertEqual("bm_george", updated["defaults"]["tts_voice"])
        self.assertEqual("cyan", updated["defaults"]["frame_color"])
        self.assertEqual("google/gemini-4-hydrogen:batch", updated["defaults"]["script_model"])
        self.assertEqual("minimal", updated["defaults"]["reasoning_effort"])
        self.assertTrue(updated["defaults"]["background_music"])

        # Survives fresh DefaultsStore reload ("restart").
        reloaded = studio.DefaultsStore(self.defaults_path).load()
        self.assertEqual(180, reloaded["defaults"]["target_duration_seconds"])
        self.assertEqual("bm_george", reloaded["defaults"]["tts_voice"])
        self.assertEqual("cyan", reloaded["defaults"]["frame_color"])
        self.assertEqual("google/gemini-4-hydrogen:batch", reloaded["defaults"]["script_model"])
        self.assertEqual("minimal", reloaded["defaults"]["reasoning_effort"])
        self.assertEqual("on_30d", reloaded["defaults"]["research_mode"])
        self.assertEqual(0o600, self.defaults_path.stat().st_mode & 0o777)

        # Forbidden and unknown keys fail closed without mutating persisted state.
        for bad_patch in (
            {"upload_to_youtube": True},
            {"youtube_privacy_status": "public"},
            {"unknown_field": "x"},
            {"target_duration_seconds": 45},
            {"tts_speed": True},
            {"youtube_category_id": "100"},
            {"script_model": "not-a-provider-slug"},
            {"script_model": "../evil/model"},
            {"reasoning_effort": "turbo"},
            {"frame_color": "chartreuse"},
        ):
            bad_code, _, _ = _http_request(
                f"{self.base_url}/api/defaults",
                method="PUT",
                headers=self.csrf_headers,
                body=json.dumps(bad_patch).encode("utf-8"),
            )
            self.assertEqual(400, bad_code, bad_patch)
        self.assertEqual("bm_george", studio.DefaultsStore(self.defaults_path).load()["defaults"]["tts_voice"])

        # Reset restores factory defaults.
        reset_code, _, reset_raw = _http_request(
            f"{self.base_url}/api/defaults/reset",
            method="POST",
            headers=self.csrf_headers,
            body=b"{}",
        )
        self.assertEqual(200, reset_code)
        self.assertEqual(0, json.loads(reset_raw)["defaults"]["target_duration_seconds"])
        self.assertEqual("am_liam", studio.DefaultsStore(self.defaults_path).load()["defaults"]["tts_voice"])

    def test_csrf_enforcement_and_no_wildcard_cors(self):
        # Missing CSRF header.
        code, hdrs, _ = _http_request(
            f"{self.base_url}/api/defaults",
            method="PUT",
            headers={"Content-Type": "application/json"},
            body=b'{"presenter":"Test"}',
        )
        self.assertEqual(403, code)
        self.assertNotIn("Access-Control-Allow-Origin", hdrs)

        # Cross-origin rejected even when header is supplied.
        bad_origin_code, _, _ = _http_request(
            f"{self.base_url}/api/defaults",
            method="PUT",
            headers={**self.csrf_headers, "Origin": "https://evil.example"},
            body=b'{"presenter":"Test"}',
        )
        self.assertEqual(403, bad_origin_code)

        # Cross-site Sec-Fetch-Site and cross-site Referer rejected.
        bad_sfs_code, _, _ = _http_request(
            f"{self.base_url}/api/defaults",
            method="PUT",
            headers={**self.csrf_headers, "Sec-Fetch-Site": "cross-site"},
            body=b'{"presenter":"Test"}',
        )
        self.assertEqual(403, bad_sfs_code)
        bad_ref_code, _, _ = _http_request(
            f"{self.base_url}/api/defaults",
            method="PUT",
            headers={**self.csrf_headers, "Referer": "https://evil.example/page"},
            body=b'{"presenter":"Test"}',
        )
        self.assertEqual(403, bad_ref_code)

        # Same-origin succeeds.
        ok_code, ok_hdrs, _ = _http_request(
            f"{self.base_url}/api/defaults",
            method="PUT",
            headers={**self.csrf_headers, "Origin": self.base_url},
            body=b'{"presenter":"Test"}',
        )
        self.assertEqual(200, ok_code)
        self.assertNotIn("Access-Control-Allow-Origin", ok_hdrs)

    def test_job_listing_detail_symlink_refusal_and_range_media_streaming(self):
        self._create_sample_job("job_1122aabb", video_bytes=b"0123456789ABCDEF")
        self._create_sample_job("job_3344ccdd", status="running")

        # Symlinked job dir is never exposed or served.
        outside = self.root / "outside"
        outside.mkdir()
        (self.data_root / "job_deadbeef").symlink_to(outside)

        list_code, _, list_raw = _http_request(f"{self.base_url}/api/jobs")
        self.assertEqual(200, list_code)
        listed_ids = {item["job_id"] for item in json.loads(list_raw)["jobs"]}
        self.assertEqual({"job_1122aabb", "job_3344ccdd"}, listed_ids)
        self.assertNotIn("/secret/", list_raw.decode())

        detail_code, _, detail_raw = _http_request(f"{self.base_url}/api/jobs/job_1122aabb")
        self.assertEqual(200, detail_code)
        detail = json.loads(detail_raw)["job"]
        self.assertEqual("Zero-Trust Mesh & Policy <Live>", detail["seo"]["youtube_title"])
        self.assertEqual("motion", detail["visual_focus"])
        self.assertIs(True, detail["three_pilot_enabled"])
        self.assertIs(True, detail["three_scene_rendered"])
        self.assertIs(False, detail["qc"]["upload_eligible"])
        self.assertNotIn("/secret/", detail_raw.decode())

        self.assertEqual(400, _http_request(f"{self.base_url}/api/jobs/job_deadbeef")[0])
        self.assertEqual(400, _http_request(f"{self.base_url}/api/jobs/not-a-job")[0])

        # Full MP4 + HEAD + Range requests + invalid Range 416.
        c_full, h_full, b_full = _http_request(f"{self.base_url}/media/job_1122aabb/video.mp4")
        self.assertEqual(200, c_full)
        self.assertEqual(b"0123456789ABCDEF", b_full)
        self.assertEqual("bytes", h_full["Accept-Ranges"])

        c_yt, _, b_yt = _http_request(f"{self.base_url}/media/job_1122aabb/video.mp4?variant=youtube")
        self.assertEqual(200, c_yt)
        self.assertEqual(b"YOUTUBE-0123456789ABCDEF", b_yt)

        # A failed export is not offered even when bytes were left behind.
        status_path = self.data_root / "job_1122aabb" / "status.json"
        saved = json.loads(status_path.read_text())
        _write_json(status_path, {**saved, "youtube_exported": False})
        self.assertEqual(404, _http_request(f"{self.base_url}/media/job_1122aabb/video.mp4?variant=youtube")[0])
        failed_detail = json.loads(_http_request(f"{self.base_url}/api/jobs/job_1122aabb")[2])["job"]
        self.assertFalse(failed_detail["artifacts"]["youtube_video_ready"])
        _write_json(status_path, saved)

        c_head, h_head, b_head = _http_request(f"{self.base_url}/media/job_1122aabb/video.mp4", method="HEAD")
        self.assertEqual(200, c_head)
        self.assertEqual("16", h_head["Content-Length"])
        self.assertEqual(b"", b_head)

        for r_hdr, expected_range, expected_bytes in (
            ("bytes=0-7", "bytes 0-7/16", b"01234567"),
            ("bytes=8-", "bytes 8-15/16", b"89ABCDEF"),
            ("bytes=-4", "bytes 12-15/16", b"CDEF"),
        ):
            rc, rh, rb = _http_request(
                f"{self.base_url}/media/job_1122aabb/video.mp4",
                headers={"Range": r_hdr},
            )
            self.assertEqual(206, rc, r_hdr)
            self.assertEqual(expected_range, rh["Content-Range"])
            self.assertEqual(expected_bytes, rb)

        self.assertEqual(
            416,
            _http_request(f"{self.base_url}/media/job_1122aabb/video.mp4", headers={"Range": "bytes=99-100"})[0],
        )
        # Running / expired gates.
        self.assertEqual(409, _http_request(f"{self.base_url}/media/job_3344ccdd/video.mp4")[0])
        self._create_sample_job("job_5566eeff", expired=True)
        self.assertEqual(410, _http_request(f"{self.base_url}/media/job_5566eeff/video.mp4")[0])

        # Thumbnail, SRT, and WebVTT conversion.
        tc, th, tb = _http_request(f"{self.base_url}/media/job_1122aabb/thumbnail.png")
        self.assertEqual((200, "image/png"), (tc, th["Content-Type"]))
        self.assertTrue(tb.startswith(b"\x89PNG"))

        sc, sh, sb = _http_request(f"{self.base_url}/media/job_1122aabb/subtitles.srt")
        self.assertEqual(200, sc)
        self.assertIn("00:00:02,500", sb.decode())

        vc, vh, vb = _http_request(f"{self.base_url}/media/job_1122aabb/subtitles.vtt")
        self.assertEqual((200, "text/vtt; charset=utf-8"), (vc, vh["Content-Type"]))
        self.assertTrue(vb.decode().startswith("WEBVTT\n\n"))
        self.assertIn("00:00:02.500", vb.decode())

    def test_preview_combines_defaults_and_overrides_without_writing_or_queuing(self):
        self.store.update({"target_duration_seconds": 240, "motion_mode": "off"})
        original = self.defaults_path.read_bytes()
        url = self.base_url + "/api/jobs/plan"
        request = {"topic": "Queue internals", "key_points": "Ingress\\nConsumers\\nRetries",
                   "overrides": {"aspect_ratio": "9:16"}, "save_as_defaults": True}
        with patch.object(studio, "_post_loopback_webhook") as start, patch.object(studio, "_post_factory_json") as remote:
            self.assertEqual(403, _http_request(url, method="POST", body=b"{}")[0])
            for body, expected, source in (
                (request, 75, "brief"),
                (dict(request, overrides={"target_duration_seconds": 181}), 181, "requested"),
                (dict(request, topic="A 6 minute explainer", overrides={"target_duration_seconds": 0}), 360, "requested"),
            ):
                code, _, raw = _http_request(url, method="POST", headers=self.csrf_headers, body=json.dumps(body).encode())
                self.assertEqual(200, code, raw)
                plan = json.loads(raw)["decision_plan"]
                self.assertEqual(expected, plan["effective_duration_seconds"])
                self.assertEqual(source, plan["duration_source"])
                self.assertEqual("preview", plan["triage_status"])
                self.assertTrue(plan["overridden_by_user"]["motion_mode"])
                self.assertFalse(plan["effective_motion_enabled"])
                self.assertTrue(plan["visual_demonstration"])
                self.assertNotIn("research_queries", plan)
            bad = dict(request, overrides={"aspect_ratio": "9:16", "target_duration_seconds": 180})
            self.assertEqual(400, _http_request(url, method="POST", headers=self.csrf_headers, body=json.dumps(bad).encode())[0])
            start.assert_not_called()
            remote.assert_not_called()
        self.assertEqual(original, self.defaults_path.read_bytes())
        self.assertFalse(list(self.data_root.glob("job_*")))

    def test_short_duration_survives_defaults_roundtrip_and_partial_edits(self):
        self.store.update({"aspect_ratio": "9:16", "target_duration_seconds": 45})
        self.assertEqual(45, self.store.load()["defaults"]["target_duration_seconds"])
        self.store.update({"target_duration_seconds": 51})
        defaults = self.store.load()["defaults"]
        self.assertEqual(51, defaults["target_duration_seconds"])
        payload = studio.build_start_payload(topic="Queues", defaults=defaults, overrides={"aspect_ratio": "16:9"})
        self.assertEqual(0, payload["target_duration_seconds"])

    def test_job_plan_reports_actual_target_alignment_and_review(self):
        self._create_sample_job()
        directory = self.data_root / "job_1122aabb"
        _write_json(directory / "request.json", {"target_duration_seconds": 240})
        _write_json(directory / "decision_plan.json", {
            "effective_duration_seconds": 210, "request_category": "technical_explainer",
            "triage_status": "validated", "matched_style_scopes": ["title"], "raw_prompt": "private",
        })
        _write_json(directory / "av_review.json", {
            "variety": {"opening_layout": "rotated", "sequence_similarity": 0.84, "palette": "private",
                        "opening_action": ["invalid"], "thumbnail": "pinned", "raw": "never forward"},
            "status": "review", "speech_check_status": "review", "narration": {
                "words_per_minute": 161.2, "fast_sections": ["s3", "s4"],
                "trailing_silence_seconds": 5.8, "private": "never forward"}})
        _write_json(directory / "local_alignment.json", {"sections": [{"status": "aligned"}, {"status": "estimated"}]})
        detail = self.reader.get_job("job_1122aabb")
        self.assertEqual(240, detail["decision_plan"]["effective_duration_seconds"])
        self.assertEqual(["title"], detail["decision_plan"]["matched_style_scopes"])
        self.assertNotIn("raw_prompt", detail["decision_plan"])
        self.assertEqual({"total": 2, "aligned": 1}, detail["local_alignment"])
        self.assertEqual("review", detail["av_review_status"])
        self.assertEqual("review", detail["speech_check_status"])
        self.assertEqual({"opening_layout": "rotated", "sequence_similarity": 0.84, "thumbnail": "pinned"},
                         detail["variety"])
        self.assertEqual({"words_per_minute": 161.2, "fast_sections": 2,
                          "trailing_silence_seconds": 5.8}, detail["narration"])

    def test_job_start_and_decoupled_upload_webhook_proxies(self):
        self.store.update({"tts_voice": "bm_daniel", "visual_focus": "code", "research_mode": "on_7d"})
        captured: list[tuple[str, dict, dict]] = []

        def fake_urlopen(req, timeout=5):
            captured.append((req.full_url, dict(req.header_items()), json.loads(req.data.decode("utf-8"))))
            if req.full_url.endswith("/video-factory-studio"):
                body = json.dumps({"ok": True, "job_id": "job_abcdef01", "status": "queued"}).encode("utf-8")
                return type("Resp", (), {
                    "status": 200,
                    "read": lambda self: body,
                    "__enter__": lambda self: self,
                    "__exit__": lambda self, *a: False,
                })()
            raise AssertionError(f"unexpected url: {req.full_url}")

        self.httpd.webhook_token = "studio-wh-secret"
        with patch.object(studio.urllib.request, "urlopen", side_effect=fake_urlopen):
            code, _, raw = _http_request(
                f"{self.base_url}/api/jobs/start",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({
                    "topic": "Linux cgroups v2 explained",
                    "key_points": "CPU weights\nMemory high",
                    "overrides": {"theme_palette": "emerald-ops"},
                    "save_as_defaults": True,
                }).encode("utf-8"),
            )
        self.assertEqual(200, code, raw)
        res = json.loads(raw)
        self.assertEqual("job_abcdef01", res["job_id"])
        self.assertTrue(res["saved_defaults"])
        self.assertEqual("emerald-ops", self.store.load()["defaults"]["theme_palette"])
        self.assertEqual(1, len(captured))
        wh_url, wh_headers, wh_body = captured[0]
        self.assertEqual("http://127.0.0.1:5678/webhook/video-factory-studio", wh_url)
        # Never leak bridge token to incoming n8n webhooks; forward Studio CSRF/webhook headers.
        self.assertFalse(any(k.lower() == "x-n8n-bridge-token" for k in wh_headers))
        lower_wh_headers = {k.lower(): v for k, v in wh_headers.items()}
        self.assertEqual("1", lower_wh_headers.get("x-video-factory-studio"))
        self.assertEqual("studio-wh-secret", lower_wh_headers.get("x-studio-webhook-token"))
        self.assertEqual("bm_daniel", wh_body["tts_voice"])
        self.assertEqual("code", wh_body["visual_focus"])
        self.assertIs(True, wh_body["research_enabled"])
        self.assertEqual(7, wh_body["research_recency_days"])
        self.assertIs(False, wh_body["upload_to_youtube"])
        self.assertEqual(["CPU weights", "Memory high"], wh_body["key_points"])

        # Blank topic rejected before calling webhook.
        self.assertEqual(
            400,
            _http_request(
                f"{self.base_url}/api/jobs/start",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({"topic": "   "}).encode("utf-8"),
            )[0],
        )

        # Decoupled upload proxy requires confirm=true, completed job, locks privacy, forwards 409 QC block.
        self._create_sample_job("job_1122aabb")
        self.assertEqual(
            400,
            _http_request(
                f"{self.base_url}/api/jobs/job_1122aabb/upload",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({"confirm": False}).encode("utf-8"),
            )[0],
        )

        def fake_upload_409(req, timeout=5):
            payload = json.loads(req.data.decode("utf-8"))
            self.assertEqual("private", payload["privacy_status"])
            self.assertIs(True, payload["confirm"])
            self.assertFalse(any(k.lower() == "x-n8n-bridge-token" for k in dict(req.header_items())))
            raise urllib.error.HTTPError(
                req.full_url,
                409,
                "Conflict",
                hdrs=None,
                fp=io.BytesIO(json.dumps({"ok": False, "error": "qc_record_not_passed"}).encode("utf-8")),
            )

        with patch.object(studio.urllib.request, "urlopen", side_effect=fake_upload_409):
            ucode, _, uraw = _http_request(
                f"{self.base_url}/api/jobs/job_1122aabb/upload",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({"confirm": True, "dry_run": False}).encode("utf-8"),
            )
        self.assertEqual(409, ucode)
        self.assertEqual("qc_record_not_passed", json.loads(uraw)["error"])

    def test_internal_telegram_notification_auth_sendphoto_and_fallbacks(self):
        self._create_sample_job("job_1122aabb", with_thumb=True)
        # Missing/wrong bridge token fails closed.
        self.assertEqual(
            401,
            _http_request(
                f"{self.base_url}/internal/notify/telegram",
                method="POST",
                headers={"Content-Type": "application/json"},
                body=json.dumps({"event": "completed", "job_id": "job_1122aabb"}).encode("utf-8"),
            )[0],
        )

        # Unconfigured Telegram returns safe no-op.
        self.httpd.telegram_bot_token = ""
        noop_code, _, noop_raw = _http_request(
            f"{self.base_url}/internal/notify/telegram",
            method="POST",
            headers={"Content-Type": "application/json", "X-N8N-Bridge-Token": self.token},
            body=json.dumps({"event": "completed", "job_id": "job_1122aabb"}).encode("utf-8"),
        )
        self.assertEqual(200, noop_code)
        self.assertEqual({"ok": True, "sent": False, "reason": "telegram_not_configured"}, json.loads(noop_raw))

        # Configured Telegram uses sendPhoto with thumbnail.png, HTML escaping, and Tailnet button.
        self.httpd.telegram_bot_token = "123456:TEST_BOT_TOKEN_SECRET"
        calls: list[tuple[str, bytes, str]] = []

        def fake_tg_sendphoto(req, timeout=15):
            calls.append((req.full_url, req.data, req.headers.get("Content-type", "")))
            body = json.dumps({"ok": True, "result": {"message_id": 42}}).encode("utf-8")
            return type("Resp", (), {
                "status": 200,
                "read": lambda self: body,
                "__enter__": lambda self: self,
                "__exit__": lambda self, *a: False,
            })()

        with patch.object(studio.urllib.request, "urlopen", side_effect=fake_tg_sendphoto):
            code, _, raw = _http_request(
                f"{self.base_url}/internal/notify/telegram",
                method="POST",
                headers={"Content-Type": "application/json", "X-N8N-Bridge-Token": self.token},
                body=json.dumps({
                    "event": "completed",
                    "job_id": "job_1122aabb",
                    "measured_duration_seconds": 54.2,
                    "requested_duration_seconds": 60,
                    "total_elapsed_seconds": 125.0,
                    "qc": {"quality_diagnostic_status": "pass", "mix_diagnostic_status": "pass", "final_text_check_status": "pass", "upload_qc_status": "blocked"},
                }).encode("utf-8"),
            )
        self.assertEqual(200, code)
        self.assertEqual("sendPhoto", json.loads(raw)["method"])
        tg_url, tg_body, tg_ct = calls[0]
        self.assertTrue(tg_url.endswith("/sendPhoto"))
        self.assertIn("multipart/form-data", tg_ct)
        self.assertIn(b"Zero-Trust Mesh &amp; Policy &lt;Live&gt;", tg_body)
        self.assertIn(b"https://clawsrv.tail6629b1.ts.net:50494/jobs/job_1122aabb", tg_body)
        self.assertIn(b"FAKEPNG", tg_body)

        # Fallback: sendPhoto HTTP error -> sendMessage; failed event -> sendMessage; markup 400 -> retry plain message.
        calls.clear()

        def fake_tg_fallback(req, timeout=15):
            calls.append((req.full_url, req.data, req.headers.get("Content-type", "")))
            if req.full_url.endswith("/sendPhoto"):
                raise urllib.error.HTTPError(req.full_url, 400, "Bad", hdrs=None, fp=io.BytesIO(b"{}"))
            parsed = json.loads(req.data.decode("utf-8"))
            if "reply_markup" in parsed:
                raise urllib.error.HTTPError(req.full_url, 400, "Bad button", hdrs=None, fp=io.BytesIO(b"{}"))
            body = json.dumps({"ok": True, "result": {"message_id": 43}}).encode("utf-8")
            return type("Resp", (), {
                "status": 200,
                "read": lambda self: body,
                "__enter__": lambda self: self,
                "__exit__": lambda self, *a: False,
            })()

        with patch.object(studio.urllib.request, "urlopen", side_effect=fake_tg_fallback):
            fb_code, _, fb_raw = _http_request(
                f"{self.base_url}/internal/notify/telegram",
                method="POST",
                headers={"Content-Type": "application/json", "X-N8N-Bridge-Token": self.token},
                body=json.dumps({"event": "completed", "job_id": "job_1122aabb"}).encode("utf-8"),
            )
            self.assertEqual(200, fb_code)
            self.assertEqual({"ok": True, "sent": True, "method": "sendMessage", "with_button": False}, json.loads(fb_raw))

            fail_code, _, fail_raw = _http_request(
                f"{self.base_url}/internal/notify/telegram",
                method="POST",
                headers={"Content-Type": "application/json", "X-N8N-Bridge-Token": self.token},
                body=json.dumps({"event": "failed", "job_id": "job_1122aabb", "stage": "render", "outcome": "failed"}).encode("utf-8"),
            )
            self.assertEqual(200, fail_code)
            self.assertTrue(json.loads(fail_raw)["sent"])

        # CSRF-protected test endpoint sends test message without exposing bot token.
        with patch.object(studio.urllib.request, "urlopen", side_effect=fake_tg_sendphoto):
            tcode, _, traw = _http_request(
                f"{self.base_url}/api/telegram/test",
                method="POST",
                headers=self.csrf_headers,
                body=b"{}",
            )
        self.assertEqual(200, tcode)
        self.assertTrue(json.loads(traw)["sent"])
        self.assertNotIn("TEST_BOT_TOKEN_SECRET", traw.decode())

    def test_job_id_logging_redaction_and_studio_logs_endpoint(self):
        from video_factory.state import log_job_event, read_job_events, redact_log_text

        job_dir = self._create_sample_job("job_deadbeef")
        # Mark job failed with a secret-bearing error to verify redaction everywhere.
        status_file = job_dir / "status.json"
        st = json.loads(status_file.read_text(encoding="utf-8"))
        st["status"] = "failed"
        st["stage"] = "render"
        st["error"] = "render failed with Authorization: Bearer secretToken12345 and sk-or-v1-secretkey999999"
        status_file.write_text(json.dumps(st), encoding="utf-8")

        stderr_buf = io.StringIO()
        with patch.object(sys, "stderr", stderr_buf):
            log_job_event(
                job_dir,
                "job_deadbeef",
                "job_failed",
                level="ERROR",
                stage="render",
                message="Failed using token=mysecret123456 and bot1234567:ABCDEFGHIJKLMNOPQRST",
                detail={"key": "sk-proj-supersecret987654", "url": "https://user:pass@example.com/a"},
            )
        stderr_out = stderr_buf.getvalue()
        self.assertIn("[job_deadbeef]", stderr_out)
        self.assertIn("[ERROR]", stderr_out)
        self.assertIn("stage=render", stderr_out)
        self.assertNotIn("mysecret123456", stderr_out)
        self.assertNotIn("ABCDEFGHIJKLMNOPQRST", stderr_out)

        events = read_job_events(job_dir)
        self.assertEqual(1, len(events))
        self.assertEqual("job_deadbeef", events[0]["job_id"])
        self.assertNotIn("supersecret987654", json.dumps(events))
        self.assertNotIn("user:pass", json.dumps(events))
        self.assertIn("[redacted]", redact_log_text("Bearer abcdefgh12345678"))

        # GET /api/jobs/job_deadbeef includes redacted error + events
        jcode, _, jraw = _http_request(f"{self.base_url}/api/jobs/job_deadbeef")
        self.assertEqual(200, jcode)
        jbody = json.loads(jraw)["job"]
        self.assertIn("[redacted]", jbody["error"])
        self.assertNotIn("secretToken123456", jbody["error"])
        self.assertNotIn("secretkey999999", jbody["error"])
        self.assertEqual(1, len(jbody["events"]))

        # GET /api/jobs/job_deadbeef/logs returns structured log payload + journalctl grep hint
        lcode, _, lraw = _http_request(f"{self.base_url}/api/jobs/job_deadbeef/logs")
        self.assertEqual(200, lcode)
        lbody = json.loads(lraw)
        self.assertEqual("job_deadbeef", lbody["job_id"])
        self.assertEqual("failed", lbody["status"])
        self.assertIn("grep job_deadbeef", lbody["journalctl_hint"])
        self.assertEqual(1, len(lbody["events"]))

        # Invalid job id returns 400
        self.assertEqual(400, _http_request(f"{self.base_url}/api/jobs/not-a-job/logs")[0])

    def test_studio_app_icon_and_failed_job_retry_and_regenerate_endpoints(self):
        # App icon served cleanly at /favicon.svg and /favicon.ico, and referenced in HTML.
        for icon_path in ("/favicon.svg", "/favicon.ico"):
            icode, ihdrs, iraw = _http_request(f"{self.base_url}{icon_path}")
            self.assertEqual(200, icode)
            self.assertIn("image/svg+xml", ihdrs.get("Content-Type", ""))
            self.assertIn(b"<svg", iraw)

        hcode, _, hraw = _http_request(f"{self.base_url}/")
        self.assertEqual(200, hcode)
        html_text = hraw.decode("utf-8")
        self.assertIn('rel="icon" type="image/svg+xml" href="/favicon.svg"', html_text)
        self.assertIn('id="btn-retry-job"', html_text)
        self.assertIn('id="btn-regenerate-job"', html_text)
        self.assertIn('id="job-log-details"', html_text)
        self.assertIn('const canRegenerate = isFailed || job.status === "completed";', html_text)

        # Verify inline JS in STUDIO_HTML parses cleanly under Node.
        import re
        import shutil
        import subprocess
        node = shutil.which("node") or "/home/user3/.local/bin/node"
        if Path(node).exists() or shutil.which("node"):
            m = re.search(r"<script>(.*)</script>", html_text, re.DOTALL)
            self.assertIsNotNone(m)
            js_file = self.root / "studio_inline.js"
            js_file.write_text(m.group(1), encoding="utf-8")
            chk = subprocess.run([str(node), "--check", str(js_file)], capture_output=True, text=True, timeout=15)
            self.assertEqual(0, chk.returncode, chk.stderr)

        # Completed job cannot be retried via mode=resume (409), failed job can.
        self._create_sample_job("job_1122aabb")
        # Missing CSRF header rejected
        self.assertEqual(
            403,
            _http_request(
                f"{self.base_url}/api/jobs/job_1122aabb/retry",
                method="POST",
                headers={"Content-Type": "application/json"},
                body=b"{}",
            )[0],
        )
        # Invalid mode rejected
        self.assertEqual(
            400,
            _http_request(
                f"{self.base_url}/api/jobs/job_1122aabb/retry",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({"mode": "bogus"}).encode("utf-8"),
            )[0],
        )
        # Completed job resume rejected with 409, while mode=regenerate succeeds (200)
        self.assertEqual(
            409,
            _http_request(
                f"{self.base_url}/api/jobs/job_1122aabb/retry",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({"mode": "resume"}).encode("utf-8"),
            )[0],
        )

        completed_regen_payloads: list[dict] = []

        def fake_completed_regen(req, timeout=30):
            completed_regen_payloads.append(json.loads(req.data.decode("utf-8")))
            body = json.dumps({"ok": True, "job_id": "job_55443322", "status": "queued"}).encode("utf-8")
            return type("Resp", (), {
                "status": 200,
                "read": lambda self: body,
                "__enter__": lambda self: self,
                "__exit__": lambda self, *a: False,
            })()

        with patch.object(studio.urllib.request, "urlopen", side_effect=fake_completed_regen):
            cgcode, _, cgraw = _http_request(
                f"{self.base_url}/api/jobs/job_1122aabb/retry",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({"mode": "regenerate"}).encode("utf-8"),
            )
        self.assertEqual(200, cgcode)
        cgbody = json.loads(cgraw)
        self.assertEqual("regenerate", cgbody["mode"])
        self.assertEqual("job_1122aabb", cgbody["previous_job_id"])
        self.assertEqual("job_55443322", cgbody["job_id"])
        self.assertEqual("Zero-Trust Service Mesh <Demo>", completed_regen_payloads[0]["topic"])

        # Create a failed job with original request.json
        failed_dir = self._create_sample_job("job_3344ccdd")
        st = json.loads((failed_dir / "status.json").read_text(encoding="utf-8"))
        st["status"] = "failed"
        st["stage"] = "render"
        st["error"] = "render command failed (rc=1)"
        (failed_dir / "status.json").write_text(json.dumps(st), encoding="utf-8")
        (failed_dir / "request.json").write_text(
            json.dumps({
                "job_id": "job_3344ccdd",
                "topic": "GPT-6.3 Astra Real Impact",
                "duration_minutes": 4,
                "aspect_ratio": "16:9",
                "audience": studio.AUDIENCE_PRESET_MAP["general_public"]["audience"],
                "visual_focus": "motion",
                "research_enabled": True,
                "tts_voice": "am_liam",
                "key_points": ["Real costs", "Where it stumbles"],
            }),
            encoding="utf-8",
        )

        # 1. mode=resume proxies to factory /jobs/job_3344ccdd/requeue with X-N8N-Bridge-Token
        seen_urls: list[str] = []

        def fake_requeue(req, timeout=30):
            seen_urls.append(req.full_url)
            self.assertEqual(self.token, dict(req.header_items()).get("X-n8n-bridge-token"))
            body = json.dumps({"job_id": "job_3344ccdd", "status": "queued", "requeued_at": "2026-12-13T22:30:00+00:00"}).encode("utf-8")
            return type("Resp", (), {
                "status": 200,
                "read": lambda self: body,
                "__enter__": lambda self: self,
                "__exit__": lambda self, *a: False,
            })()

        with patch.object(studio.urllib.request, "urlopen", side_effect=fake_requeue):
            rcode, _, rraw = _http_request(
                f"{self.base_url}/api/jobs/job_3344ccdd/retry",
                method="POST",
                headers=self.csrf_headers,
                body=b"",
            )
        self.assertEqual(200, rcode)
        rbody = json.loads(rraw)
        self.assertEqual("resume", rbody["mode"])
        self.assertEqual("job_3344ccdd", rbody["job_id"])
        self.assertEqual("queued", rbody["status"])
        self.assertTrue(seen_urls[0].endswith("/jobs/job_3344ccdd/requeue"))

        # 2. mode=regenerate submits a fresh payload to n8n Studio Webhook preserving topic & brief
        captured_payloads: list[dict] = []

        def fake_regen(req, timeout=30):
            captured_payloads.append(json.loads(req.data.decode("utf-8")))
            body = json.dumps({"ok": True, "job_id": "job_99887766", "status": "queued"}).encode("utf-8")
            return type("Resp", (), {
                "status": 200,
                "read": lambda self: body,
                "__enter__": lambda self: self,
                "__exit__": lambda self, *a: False,
            })()

        with patch.object(studio.urllib.request, "urlopen", side_effect=fake_regen):
            gcode, _, graw = _http_request(
                f"{self.base_url}/api/jobs/job_3344ccdd/retry",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({"mode": "regenerate"}).encode("utf-8"),
            )
        self.assertEqual(200, gcode)
        gbody = json.loads(graw)
        self.assertEqual("regenerate", gbody["mode"])
        self.assertEqual("job_3344ccdd", gbody["previous_job_id"])
        self.assertEqual("job_99887766", gbody["job_id"])
        self.assertEqual("GPT-6.3 Astra Real Impact", captured_payloads[0]["topic"])
        self.assertEqual(240, captured_payloads[0]["target_duration_seconds"])
        self.assertEqual("on_all", captured_payloads[0]["research_mode"])
        self.assertEqual(["Real costs", "Where it stumbles"], captured_payloads[0]["key_points"])

    def test_security_headers_and_strict_script_hash_csp(self):
        import base64
        import hashlib
        import re

        self._create_sample_job("job_778899aa")
        expected_hash = base64.b64encode(
            hashlib.sha256(
                re.search(r"<script>(.*?)</script>", studio.STUDIO_HTML, re.DOTALL).group(1).encode("utf-8")
            ).digest()
        ).decode("ascii")

        def lower_headers(hdrs: dict[str, str]) -> dict[str, str]:
            return {k.lower(): v for k, v in hdrs.items()}

        def assert_base_security_headers(hdrs: dict[str, str], label: str):
            lh = lower_headers(hdrs)
            self.assertEqual("nosniff", lh.get("x-content-type-options"), label)
            self.assertEqual("DENY", lh.get("x-frame-options"), label)
            self.assertEqual("no-referrer", lh.get("referrer-policy"), label)
            self.assertEqual("camera=(), microphone=(), geolocation=()", lh.get("permissions-policy"), label)
            return lh

        for method, path in (("GET", "/"), ("HEAD", "/")):
            code, hdrs, body = _http_request(f"{self.base_url}{path}", method=method)
            self.assertEqual(200, code)
            lh = assert_base_security_headers(hdrs, f"{method} {path}")
            csp = lh.get("content-security-policy", "")
            self.assertIn(f"script-src 'sha256-{expected_hash}'", csp)
            script_dir = next(d for d in csp.split(";") if d.strip().startswith("script-src"))
            self.assertNotIn("'unsafe-inline'", script_dir)
            self.assertIn("object-src 'none'", csp)
            self.assertIn("frame-ancestors 'none'", csp)
            if method == "HEAD":
                self.assertEqual(b"", body)

        code, hdrs, _ = _http_request(f"{self.base_url}/favicon.svg")
        self.assertEqual(200, code)
        lh = assert_base_security_headers(hdrs, "GET /favicon.svg")
        self.assertEqual("default-src 'none'; style-src 'unsafe-inline'; sandbox", lh.get("content-security-policy"))

        for path in ("/health", "/api/defaults", "/media/job_778899aa/video.mp4", "/media/job_778899aa/subtitles.vtt"):
            code, hdrs, _ = _http_request(f"{self.base_url}{path}")
            self.assertEqual(200, code, path)
            assert_base_security_headers(hdrs, f"GET {path}")

        hcode, hhdrs, hbody = _http_request(f"{self.base_url}/health", method="HEAD")
        self.assertEqual(200, hcode)
        self.assertEqual(b"", hbody)
        assert_base_security_headers(hhdrs, "HEAD /health")

    def test_studio_static_assets_exist_and_js_checks_cleanly(self):
        import shutil

        for name in ("index.html", "studio.css", "studio.js"):
            self.assertTrue((studio.STUDIO_ASSETS_DIR / name).is_file(), name)
        node = shutil.which("node") or "/home/user3/.local/bin/node"
        if Path(node).exists() or shutil.which("node"):
            chk = subprocess.run(
                [str(node), "--check", str(studio.STUDIO_ASSETS_DIR / "studio.js")],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(0, chk.returncode, chk.stderr)


if __name__ == "__main__":
    unittest.main()
