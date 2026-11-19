"""Tests for job_id-based YouTube upload resolution in the n8n bridge."""

import importlib.util
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_bridge_module(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "n8n_bridge.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BridgeJobUploadResolutionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_root = Path(self._tmp.name)
        self.bridge = load_bridge_module("n8n_bridge_job_upload_test")
        self.bridge.VIDEO_FACTORY_DATA_ROOT = str(self.data_root)
        # Path/command construction only; real QC admission has separate tests.
        self.qc = patch.object(self.bridge, "require_upload_qc", return_value={"binding_digest": "fixture-qc"})
        self.qc.start()
        self.addCleanup(self.qc.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def _make_job(self, job_id: str, status: str = "completed", *, files=("output_youtube.mp4",), extra_status=None):
        job_dir = self.data_root / job_id
        job_dir.mkdir(parents=True)
        for name in files:
            (job_dir / name).write_bytes(b"fake-mp4")
        payload = {"status": status, "job_id": job_id}
        payload.update(extra_status or {})
        (job_dir / "status.json").write_text(json.dumps(payload), encoding="utf-8")
        return job_dir

    def test_resolves_container_youtube_path_to_host_file(self):
        job_dir = self._make_job(
            "job_abc123",
            extra_status={"youtube_output_path": "/app/data/job_abc123/output_youtube.mp4"},
        )
        resolved, status = self.bridge._resolve_job_upload_file("job_abc123")
        self.assertEqual(job_dir / "output_youtube.mp4", resolved)
        self.assertEqual("completed", status["status"])

    def test_falls_back_to_known_output_names(self):
        job_dir = self._make_job("job_fallback", files=("output.mp4",))
        resolved, _ = self.bridge._resolve_job_upload_file("job_fallback")
        self.assertEqual(job_dir / "output.mp4", resolved)

    def test_rejects_incomplete_job(self):
        self._make_job("job_running", status="running")
        with self.assertRaises(ValueError):
            self.bridge._resolve_job_upload_file("job_running")

    def test_rejects_traversal_job_id(self):
        for bad in ("../etc", "job/../../etc", "job id", ""):
            with self.assertRaises(ValueError):
                self.bridge._resolve_job_upload_file(bad)

    def test_rejects_unknown_job(self):
        with self.assertRaises(ValueError):
            self.bridge._resolve_job_upload_file("job_missing")

    def test_ignores_absolute_paths_outside_data_root(self):
        self._make_job(
            "job_escape",
            files=("output.mp4",),
            extra_status={"youtube_output_path": "/etc/passwd"},
        )
        resolved, _ = self.bridge._resolve_job_upload_file("job_escape")
        self.assertEqual(self.data_root / "job_escape" / "output.mp4", resolved)

    def test_build_upload_from_job_id_sets_allowlist_and_seo_title(self):
        self._make_job(
            "job_seo",
            extra_status={
                "youtube_output_path": "/app/data/job_seo/output_youtube.mp4",
                "seo": {
                    "youtube_title": "SEO Title",
                    "youtube_description": "SEO Description",
                    "youtube_tags": ["ai", "infra"],
                },
            },
        )
        cmd, env = self.bridge._build_youtube_upload({"job_id": "job_seo"})
        self.assertIn(str(self.data_root / "job_seo" / "output_youtube.mp4"), cmd)
        self.assertIn("SEO Title", cmd)
        self.assertIn("SEO Description", cmd)
        self.assertIn("ai,infra", cmd)
        self.assertEqual(f"/tmp:{self.data_root.resolve()}", env.get("YOUTUBE_UPLOAD_ALLOWED_DIRS"))

    def test_build_upload_explicit_fields_beat_seo(self):
        self._make_job(
            "job_explicit",
            extra_status={"seo": {"youtube_title": "SEO Title"}},
        )
        cmd, _ = self.bridge._build_youtube_upload({"job_id": "job_explicit", "title": "My Title"})
        self.assertIn("My Title", cmd)
        self.assertNotIn("SEO Title", cmd)

    def test_file_based_upload_still_supported_without_allowlist_override(self):
        cmd, env = self.bridge._build_youtube_upload({"file": "/tmp/render.mp4", "title": "Render"})
        self.assertIn("/tmp/render.mp4", cmd)
        self.assertNotIn("YOUTUBE_UPLOAD_ALLOWED_DIRS", env)

    def test_upload_requires_job_id_or_file(self):
        with self.assertRaises(ValueError):
            self.bridge._build_youtube_upload({"title": "No File"})

    def test_bridge_upload_defaults_to_private(self):
        cmd, _ = self.bridge._build_youtube_upload({"file": "/tmp/render.mp4", "title": "Render"})
        self.assertEqual("private", cmd[cmd.index("--privacy-status") + 1])

    def test_bridge_rejects_non_private_and_invalid_privacy(self):
        for privacy in ("public", "unlisted", "", None, "invalid"):
            with self.subTest(privacy=privacy), self.assertRaisesRegex(ValueError, "private"):
                self.bridge._build_youtube_upload({"file": "/tmp/render.mp4", "title": "Render", "privacy_status": privacy})

    def test_existing_upload_can_be_reused_after_local_media_expiration(self):
        job = self._make_job("job_expired", files=(), extra_status={"artifacts_expired": True})
        (job / "delivery.json").write_text('{"youtube":{"video_id":"existing-video","status":"uploaded"}}')
        cmd, _ = self.bridge._build_youtube_upload({"job_id": job.name})
        self.assertEqual(str(job), cmd[cmd.index("--job-dir") + 1])

    def test_expired_media_without_upload_returns_410(self):
        self._make_job("job_expired", files=(), extra_status={"artifacts_expired": True})
        with self.assertRaises(ValueError) as error:
            self.bridge._build_youtube_upload({"job_id": "job_expired"})
        self.assertEqual(410, error.exception.status_code)

    def test_upload_forwards_and_validates_category_and_caption_locale(self):
        job = self._make_job(
            "job_meta",
            files=("output_youtube.mp4", "subtitles.srt"),
            extra_status={"seo": {"youtube_title": "Meta Title"}},
        )
        cmd, _ = self.bridge._build_youtube_upload({
            "job_id": job.name,
            "category_id": "27",
            "upload_captions": True,
            "caption_language": "es",
            "caption_name": "Spanish",
        })
        self.assertEqual("27", cmd[cmd.index("--category-id") + 1])
        self.assertEqual("es", cmd[cmd.index("--caption-language") + 1])
        self.assertEqual("Spanish", cmd[cmd.index("--caption-name") + 1])

        cmd_default, _ = self.bridge._build_youtube_upload({"file": "/tmp/render.mp4", "title": "Render", "category_id": ""})
        self.assertEqual("28", cmd_default[cmd_default.index("--category-id") + 1])

        for bad_cat in ("0", "100", "abc", True):
            with self.subTest(bad_cat=bad_cat), self.assertRaisesRegex(ValueError, "category_id"):
                self.bridge._build_youtube_upload({"file": "/tmp/render.mp4", "title": "Render", "category_id": bad_cat})


if __name__ == "__main__":
    unittest.main()
