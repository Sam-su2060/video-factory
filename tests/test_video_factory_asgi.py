"""Opt-in real locked FastAPI stack. No network/provider work, only temp data."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.environ.get("VIDEO_FACTORY_REAL_ASGI_TESTS") == "1", "opt-in: requires locked Python 3.11 runtime")
class RealAsgiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp/opencode")
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {"VIDEO_FACTORY_DATA_DIR": self.tmp.name, "N8N_BRIDGE_TOKEN": "fixture-only-token"})
        self.env.start()
        self.addCleanup(self.env.stop)
        sys.path.insert(0, str(ROOT / "video-factory/app"))
        self.server = importlib.import_module("video_factory.server")
        self.server.DATA_DIR = Path(self.tmp.name)
        self.server.N8N_BRIDGE_TOKEN = "fixture-only-token"
        self.server._rate_limit_store.clear()
        self.addCleanup(self.server._rate_limit_store.clear)
        for name in ("ensure_generation_credentials", "ensure_worker_thread"):
            mocked = patch.object(self.server, name)
            mocked.start()
            self.addCleanup(mocked.stop)
        from fastapi.testclient import TestClient
        self.client = self.enterContext(TestClient(self.server.app))
        self.headers = {"X-N8N-Bridge-Token": "fixture-only-token"}

    def post(self, **changes):
        return self.client.post("/generate", json={"topic": "Offline fixture", "duration_minutes": 1,
                                "idempotency_key": "asgi-fixture", **changes}, headers=self.headers)

    def test_real_auth_and_validation(self):
        self.assertEqual(200, self.client.get("/health").status_code)
        self.assertEqual(401, self.client.post("/generate", json={"topic": "No auth"}).status_code)
        # A Host header ending in "/health?" must not fake the exempt path (CVE-2026-48710).
        self.assertEqual(401, self.client.post("/generate", json={"topic": "No auth"},
                                               headers={"Host": "testserver/health?"}).status_code)
        self.assertEqual(422, self.post(duration_minutes="not a number").status_code)
        self.assertEqual(400, self.post(idempotency_key="x" * 241).status_code)

    def test_showcase_and_three_pilot_request_validation_is_strict(self):
        for overrides in (
            {"three_pilot_enabled": "true"}, {"three_pilot_enabled": 1}, {"three_pilot_enabled": None},
            {"visual_test_preset": False}, {"visual_test_preset": None},
            {"visual_test_preset": " lease-showcase-v1"}, {"visual_test_preset": "unknown"},
            {"visual_test_preset": "lease-showcase-v1", "target_duration_seconds": 60,
             "three_pilot_enabled": True, "captions_enabled": "true"},
        ):
            with self.subTest(overrides=overrides):
                self.assertEqual(422, self.post(**overrides).status_code)
        self.assertEqual([], list(self.server.DATA_DIR.glob("job_*")))

    def test_real_finalize_thumbnail_checksum_and_authenticated_download(self):
        from video_factory.providers.tts import speech_result

        response = self.post(draft=False, background_music=False, delivery_targets=[])
        self.assertEqual(200, response.status_code, response.text)
        job_id = response.json()["job_id"]
        job_dir = self.server.DATA_DIR / job_id
        (job_dir / "script.json").write_text(json.dumps({
            "title": "Offline finalize fixture",
            "subtitle": "Synthetic media, not a provider render",
            "claim_schema_version": 1,
            "claim_catalog": [],
            "sections": [{
                "id": "s1", "text": "A local fixture checks the completed video download.",
                "duration_seconds": 1.0, "section_title": "Download check",
                "visual_hint": "concept", "visual_icon": "rocket",
                "claim_ids": [], "content_kind": "explanatory",
            }],
        }))

        def ffmpeg(*args):
            subprocess.run(["ffmpeg", "-v", "error", "-y", *args],
                           check=True, capture_output=True, timeout=30)

        def local_speech(text, audio_path, _api_key, *, speed=1.0, **kwargs):
            ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1",
                   "-c:a", "libmp3lame", str(audio_path))
            return speech_result(text, audio_path, provider="openai", model="tts-1", voice="alloy",
                                 settings={"response_format": "mp3", "speed": speed})

        def local_render(cmd, stage, **kwargs):
            self.assertEqual("render", stage)
            duration = json.loads((job_dir / "timeline.json").read_text())["total_duration_seconds"]
            ffmpeg("-f", "lavfi", "-i", f"color=c=blue:s=320x180:r=30:d={duration}",
                   "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={duration}",
                   "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                   "-c:a", "aac", "-movflags", "+faststart", str(job_dir / "output.mp4"))
            ffmpeg("-i", str(job_dir / "output.mp4"), "-frames:v", "1",
                   str(job_dir / "thumbnail.png"))
            # Existing media must not become downloadable before real finalization.
            self.assertEqual(409, self.client.get(f"/download/{job_id}", headers=self.headers).status_code)

        # Replace only provider/browser/optional export work. Plain functions keep
        # the production verifier's synthetic-fixture bypass disabled.
        with patch.object(self.server, "REMOTION_DIR", job_dir / "remotion"), \
             patch.object(self.server, "RENDER_SCALE", "0.16666666666666666"), \
             patch.object(self.server, "SEMANTIC_CRITIC_ENABLED", False), \
             patch.object(self.server, "get_script_candidates", side_effect=AssertionError("provider forbidden")), \
             patch.object(self.server, "_llm_seo_overrides", return_value={}), \
             patch.object(self.server, "synthesize_speech", new=local_speech), \
             patch.object(self.server, "run_command", new=local_render), \
             patch.object(self.server, "generate_thumbnail", return_value=job_dir / "thumbnail.png"), \
             patch.object(self.server, "export_youtube_deliverable", return_value=False):
            self.server.run_pipeline(job_id, job_dir, "Offline fixture", 1, "")

        response = self.client.get(f"/status/{job_id}", headers=self.headers)
        self.assertEqual(200, response.status_code, response.text)
        status = response.json()
        self.assertEqual("completed", status["status"], status)
        self.assertEqual("finalize", status["stage"])
        self.assertTrue(status["media_verified"])
        self.assertFalse(status["upload_eligible"])
        thumbnail = (job_dir / "thumbnail.png").read_bytes()
        self.assertGreater(len(thumbnail), 0)
        self.assertEqual(hashlib.sha256(thumbnail).hexdigest(), status["thumbnail_sha256"])
        self.assertEqual(str(job_dir / "thumbnail.png"), status["thumbnail_path"])
        media = (job_dir / "output.mp4").read_bytes()
        self.assertGreater(len(media), 0)
        verification = json.loads((job_dir / "media_verification.json").read_text())
        self.assertTrue(verification["full_decode"])
        self.assertEqual(hashlib.sha256(media).hexdigest(), verification["sha256"])
        for endpoint, expected, media_type in (
            (status["download_endpoint"], media, "video/mp4"),
            (f"/thumbnail/{job_id}", thumbnail, "image/png"),
        ):
            with self.subTest(endpoint=endpoint):
                for headers in ({}, {"X-N8N-Bridge-Token": "wrong-fixture-token"}):
                    self.assertEqual(401, self.client.get(endpoint, headers=headers).status_code)
                downloaded = self.client.get(endpoint, headers=self.headers)
                self.assertEqual(200, downloaded.status_code, downloaded.text if downloaded.status_code != 200 else "")
                self.assertEqual(media_type, downloaded.headers["content-type"])
                self.assertEqual(expected, downloaded.content)

    def test_real_idempotency_conflict_drain_and_expiration(self):
        first = self.post()
        self.assertEqual(200, first.status_code, first.text)
        job_id = first.json()["job_id"]
        self.assertEqual(job_id, self.post().json()["job_id"])
        self.assertEqual(job_id, self.post(captions_enabled=False).json()["job_id"])
        self.assertEqual(409, self.post(captions_enabled=True).status_code)
        captioned = self.post(captions_enabled=True, idempotency_key="new-caption-preview")
        self.assertEqual(200, captioned.status_code, captioned.text)
        request_file = self.server.DATA_DIR / captioned.json()["job_id"] / "request.json"
        self.assertIs(json.loads(request_file.read_text())["captions_enabled"], True)
        self.assertEqual(409, self.post(tone="Changed brief").status_code)
        (self.server.DATA_DIR / ".draining").touch()
        self.assertEqual(job_id, self.post().json()["job_id"])
        self.assertEqual(503, self.post(idempotency_key="different").status_code)
        path = self.server.DATA_DIR / job_id / "status.json"
        path.write_text(json.dumps({"status": "completed", "artifacts_expired": True}))
        self.assertEqual(410, self.client.get(f"/download/{job_id}", headers=self.headers).status_code)
        path.write_text("broken JSON")
        self.assertEqual(503, self.client.get(f"/status/{job_id}", headers=self.headers).status_code)

    def test_bridge_cli_brief_reaches_real_api_metadata_and_identity(self):
        from test_creative_brief_forwarding import BRIEF
        from test_n8n_bridge_drawio_config import load_bridge_module_without_drawio_env
        from test_videojob_wait_limits import load_videojob_module
        bridge = load_bridge_module_without_drawio_env()
        cli = load_videojob_module()
        payloads = []

        def request(method, path, body, **kwargs):
            payloads.append(body)
            response = self.client.post(path, json=body, headers=self.headers)
            self.assertEqual(200, response.status_code, response.text)
            return response.json()

        command = bridge._build_videojob_start({"topic": "Offline fixture", "duration_minutes": 1,
                    "telegram_chat_id": "123", "idempotency_key": "asgi-fixture", **BRIEF})
        args = cli.build_parser().parse_args(command[1:])
        with patch.object(cli, "request_json", side_effect=request), patch.object(cli, "emit", return_value=0):
            self.assertEqual(0, args.func(args))
        jobs = list(self.server.DATA_DIR.glob("job_*"))
        self.assertEqual(1, len(jobs))
        metadata = json.loads((jobs[0] / "request.json").read_text())
        self.assertEqual(BRIEF, {name: metadata[name] for name in BRIEF})
        delivery = json.loads((jobs[0] / "delivery.json").read_text())
        self.assertFalse(delivery["telegram"]["enabled"])
        self.assertNotIn("openai_api_key", payloads[0])
        for name, value in {"audience": "Beginners", "key_points": [], "tone": "Different",
                            "draft": True, "background_music": True,
                            "delivery_targets": ["telegram"]}.items():
            with self.subTest(field=name):
                changed = {**payloads[0], name: value}
                self.assertEqual(409, self.client.post("/generate", json=changed, headers=self.headers).status_code)

    def test_seed_sources_require_strict_research_and_remain_discoverable_after_disable(self):
        seeds = ["https://docs.example.com/a"]
        with patch.object(self.server, "RESEARCH_ENABLED", False), patch.object(self.server, "RESEARCH_STRICT_FETCH", False):
            self.assertEqual(422, self.post(seed_sources=seeds).status_code)
        with patch.object(self.server, "RESEARCH_ENABLED", True), patch.object(self.server, "RESEARCH_STRICT_FETCH", True):
            first = self.post(seed_sources=seeds)
            self.assertEqual(200, first.status_code, first.text)
            job = self.server.DATA_DIR / first.json()["job_id"]
            self.assertEqual(seeds, json.loads((job / "request.json").read_text())["seed_sources"])
            self.assertEqual(409, self.post(seed_sources=["https://example.org/b"]).status_code)
        with patch.object(self.server, "RESEARCH_ENABLED", False), patch.object(self.server, "RESEARCH_STRICT_FETCH", False):
            self.assertEqual(first.json()["job_id"], self.post(seed_sources=seeds).json()["job_id"])

    def test_empty_seeds_preserve_legacy_request_hash_and_invalid_seeds_are_rejected(self):
        self.assertEqual(422, self.post(seed_sources=["http://127.0.0.1/private"]).status_code)
        first = self.post()
        self.assertEqual(200, first.status_code, first.text)
        job = self.server.DATA_DIR / first.json()["job_id"]
        metadata = json.loads((job / "request.json").read_text())
        old_hash = self.server.digest({k: v for k, v in metadata.items() if k not in
                        {"job_id", "created_at", "n8n_execution_id", "requested_by", "request_channel", "seed_sources", "spine_template", "target_duration_seconds"}})
        self.assertEqual(old_hash, json.loads((job / "submission.json").read_text())["request_hash"])
        self.assertEqual(first.json()["job_id"], self.post(seed_sources=[]).json()["job_id"])

    def test_exact_second_target_and_spine_persist_and_conflict_on_changes(self):
        first = self.post(duration_minutes=0, target_duration_seconds=181, spine_template="comparison")
        self.assertEqual(200, first.status_code, first.text)
        job = self.server.DATA_DIR / first.json()["job_id"]
        metadata = json.loads((job / "request.json").read_text())
        self.assertEqual(181, metadata["target_duration_seconds"])
        self.assertEqual(181 / 60, metadata["duration_minutes"])
        self.assertEqual("comparison", metadata["spine_template"])
        self.assertEqual(181 / 60, self.server.load_queued_job_request(job)[1])
        self.assertEqual(first.json()["job_id"], self.post(duration_minutes=0, target_duration_seconds=181, spine_template="comparison").json()["job_id"])
        self.assertEqual(409, self.post(duration_minutes=0, target_duration_seconds=182, spine_template="comparison").status_code)
        self.assertEqual(409, self.post(duration_minutes=0, target_duration_seconds=181, spine_template="walkthrough").status_code)

    def test_matching_second_target_reuses_legacy_minute_identity(self):
        first = self.post(duration_minutes=2)
        self.assertEqual(200, first.status_code, first.text)
        second = self.post(duration_minutes=0, target_duration_seconds=120, spine_template="")
        self.assertEqual(200, second.status_code, second.text)
        self.assertEqual(first.json()["job_id"], second.json()["job_id"])

    def test_conflicting_units_unknown_spine_and_out_of_range_seconds_fail(self):
        self.assertEqual(422, self.post(duration_minutes=2, target_duration_seconds=181).status_code)
        self.assertEqual(422, self.post(spine_template="unknown").status_code)
        self.assertEqual(422, self.post(duration_minutes=0, target_duration_seconds=59).status_code)


if __name__ == "__main__":
    unittest.main()
