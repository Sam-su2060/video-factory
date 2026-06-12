"""Tests for pipeline stage checkpoint/resume (Task 3.2).

Validates that:
- Jobs with existing valid artifacts skip completed stages.
- Failed jobs can be requeued and resume from the first missing artifact.
"""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module, server_dependency_stubs


class ScriptCheckpointTest(unittest.TestCase):
    def test_valid_script_json_skips_regeneration(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            script_data = {
                "title": "Test Video",
                "subtitle": "A test",
                "sections": [
                    {
                        "id": "s1",
                        "text": "Hello world.",
                        "duration_seconds": 10.0,
                        "section_title": "Intro",
                        "visual_hint": "concept",
                        "visual_icon": "rocket",
                    }
                ],
            }
            (job_dir / "script.json").write_text(json.dumps(script_data), encoding="utf-8")

            self.assertTrue(server.script_artifact_is_valid(job_dir))

    def test_missing_script_json_is_not_valid(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            self.assertFalse(server.script_artifact_is_valid(job_dir))

    def test_empty_script_json_is_not_valid(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            (job_dir / "script.json").write_text("{}", encoding="utf-8")
            self.assertFalse(server.script_artifact_is_valid(job_dir))

    def test_script_with_no_sections_is_not_valid(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            (job_dir / "script.json").write_text(
                json.dumps({"title": "T", "sections": []}), encoding="utf-8"
            )
            self.assertFalse(server.script_artifact_is_valid(job_dir))


class AudioCheckpointTest(unittest.TestCase):
    def test_all_audio_files_present_returns_true(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            audio_dir = job_dir / "audio"
            audio_dir.mkdir()
            for i in range(3):
                (audio_dir / f"section_{i}.mp3").write_bytes(b"\x00" * 100)
            self.assertTrue(server.audio_artifacts_are_complete(job_dir, 3))

    def test_missing_audio_file_returns_false(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            audio_dir = job_dir / "audio"
            audio_dir.mkdir()
            (audio_dir / "section_0.mp3").write_bytes(b"\x00" * 100)
            self.assertFalse(server.audio_artifacts_are_complete(job_dir, 3))

    def test_zero_byte_audio_file_is_not_complete(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            audio_dir = job_dir / "audio"
            audio_dir.mkdir()
            (audio_dir / "section_0.mp3").write_bytes(b"")
            self.assertFalse(server.audio_artifacts_are_complete(job_dir, 1))

    def test_missing_audio_dir_returns_false(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            self.assertFalse(server.audio_artifacts_are_complete(job_dir, 1))


class RequeueEndpointTest(unittest.TestCase):
    def test_requeue_failed_job_sets_queued_status(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir) / "job_abc12345"
            job_dir.mkdir()
            status_data = {
                "status": "failed",
                "stage": "render",
                "error": "render command failed",
                "created_at": "2026-06-09T10:00:00+00:00",
            }
            (job_dir / "status.json").write_text(json.dumps(status_data), encoding="utf-8")

            server.DATA_DIR = job_dir.parent
            server.requeue_job("job_abc12345")

            updated = json.loads((job_dir / "status.json").read_text())
            self.assertEqual("queued", updated["status"])
            self.assertEqual("queue", updated["stage"])
            self.assertNotIn("error", updated)
            self.assertIn("requeued_at", updated)

    def test_requeue_completed_job_raises(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir) / "job_abc12345"
            job_dir.mkdir()
            status_data = {"status": "completed", "stage": "finalize"}
            (job_dir / "status.json").write_text(json.dumps(status_data), encoding="utf-8")

            server.DATA_DIR = job_dir.parent
            with self.assertRaises(Exception) as ctx:
                server.requeue_job("job_abc12345")
            self.assertIn("completed", str(ctx.exception).lower())

    def test_requeue_missing_job_raises(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            server.DATA_DIR = Path(tmpdir)
            with self.assertRaises(Exception):
                server.requeue_job("job_00000000")


class PipelineSkipsCompletedStagesTest(unittest.TestCase):
    def test_pipeline_skips_script_and_tts_when_artifacts_exist(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir) / "job_test0001"
            job_dir.mkdir()
            audio_dir = job_dir / "audio"
            audio_dir.mkdir()

            script_data = {
                "title": "Cached Video",
                "subtitle": "Already generated",
                "sections": [
                    {
                        "id": "s1",
                        "text": "Section one text.",
                        "duration_seconds": 10.0,
                        "section_title": "Part 1",
                        "visual_hint": "concept",
                        "visual_icon": "rocket",
                    },
                    {
                        "id": "s2",
                        "text": "Section two text.",
                        "duration_seconds": 12.0,
                        "section_title": "Part 2",
                        "visual_hint": "list",
                        "visual_icon": "list",
                    },
                ],
            }
            (job_dir / "script.json").write_text(json.dumps(script_data), encoding="utf-8")

            for i in range(2):
                (audio_dir / f"section_{i}.mp3").write_bytes(b"\x00" * 1024)

            request_meta = {
                "topic": "Test topic",
                "duration_minutes": 2,
                "draft": True,
            }
            (job_dir / "request.json").write_text(json.dumps(request_meta), encoding="utf-8")

            script_gen_called = False
            tts_called = False

            original_get_script_candidates = server.get_script_candidates
            original_synthesize_speech = server.synthesize_speech

            def mock_get_script_candidates(api_key):
                nonlocal script_gen_called
                script_gen_called = True
                return original_get_script_candidates(api_key)

            def mock_synthesize_speech(*args, **kwargs):
                nonlocal tts_called
                tts_called = True
                return original_synthesize_speech(*args, **kwargs)

            server.DATA_DIR = Path(tmpdir)
            server.REMOTION_DIR = Path(tmpdir) / "remotion"
            server.REMOTION_DIR.mkdir(exist_ok=True)

            pipeline_error: Exception | None = None
            with patch.object(server, "get_script_candidates", side_effect=mock_get_script_candidates):
                with patch.object(server, "synthesize_speech", side_effect=mock_synthesize_speech):
                    with patch.object(server, "run_command") as mock_run:
                        mock_run.return_value = MagicMock(returncode=0)
                        with patch.object(server, "audio_duration_seconds", return_value=10.0):
                            try:
                                server.run_pipeline(
                                    "job_test0001", job_dir, "Test topic", 2, "sk-fake-key"
                                )
                            except Exception as exc:
                                pipeline_error = exc

            # Guard against vacuous passes: if the pipeline died before it
            # even reached the script/audio checkpoints, the "skipped" flags
            # below would be False for the wrong reason.
            status = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
            if pipeline_error is not None:
                self.assertNotIn(
                    status.get("stage"),
                    ("queue", "architect", "script", "audio"),
                    f"pipeline failed before passing the checkpoints: {pipeline_error}",
                )
            self.assertFalse(script_gen_called, "Script generation should be skipped when script.json exists")
            self.assertFalse(tts_called, "TTS should be skipped when audio files exist")


if __name__ == "__main__":
    unittest.main()
