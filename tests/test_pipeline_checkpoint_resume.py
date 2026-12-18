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


def _generate_real_mp3(path: Path, duration_seconds: float = 3.0, freq: int = 440) -> None:
    import subprocess
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={freq}:sample_rate=48000:duration={duration_seconds}",
        "-c:a",
        "libmp3lame",
        "-q:a",
        "4",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg mp3 generation failed: {res.stderr}")


def _generate_real_mp4(
    path: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    duration_seconds: float = 13.133333,
    with_audio: bool = True,
) -> None:
    import subprocess
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=black:s={width}x{height}:r=30:d={duration_seconds}",
    ]
    if with_audio:
        cmd += [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={duration_seconds}",
        ]
    cmd += [
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "28",
        "-pix_fmt",
        "yuv420p",
    ]
    if with_audio:
        cmd += ["-c:a", "aac", "-b:a", "128k", "-ar", "48000"]
    cmd += ["-movflags", "+faststart", str(path)]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg mp4 generation failed: {res.stderr}")


def _corrupt_mp4_mdat_keep_moov(path: Path) -> None:
    """Corrupt the mdat payload of a +faststart MP4 while keeping moov headers intact."""
    data = bytearray(path.read_bytes())
    idx = 0
    mdat_payload_start = None
    mdat_payload_end = None
    while idx + 8 <= len(data):
        box_size = int.from_bytes(data[idx : idx + 4], "big")
        box_type = bytes(data[idx + 4 : idx + 8])
        header_len = 8
        if box_size == 1 and idx + 16 <= len(data):
            box_size = int.from_bytes(data[idx + 8 : idx + 16], "big")
            header_len = 16
        elif box_size == 0:
            box_size = len(data) - idx
        if box_size < header_len or idx + box_size > len(data):
            break
        if box_type == b"mdat":
            mdat_payload_start = idx + header_len
            mdat_payload_end = idx + box_size
            break
        idx += box_size
    if mdat_payload_start is None or mdat_payload_end is None:
        raise RuntimeError("mdat atom not found in MP4")
    for pos in range(mdat_payload_start, mdat_payload_end):
        data[pos] = 0xFF
    path.write_bytes(bytes(data))


class C3bPerSectionAudioCacheAndVoicePolicyTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.server.DATA_DIR = self.root
        self.server.REMOTION_DIR = self.root / "remotion"
        self.server.REMOTION_DIR.mkdir(exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _make_versioned_job(self, name: str = "job_c3b00001") -> Path:
        job_dir = self.root / name
        job_dir.mkdir(parents=True, exist_ok=True)
        script_data = {
            "title": "Checkpoint Resume Test",
            "subtitle": "Per-section validation",
            "claim_schema_version": 1,
            "claim_catalog": [],
            "sections": [
                {
                    "id": "s1",
                    "text": "First section narration about Kubernetes CLI.",
                    "duration_seconds": 3.0,
                    "section_title": "Part 1",
                    "visual_hint": "concept",
                    "visual_icon": "rocket",
                    "claim_ids": [],
                    "content_kind": "explanatory",
                },
                {
                    "id": "s2",
                    "text": "Second section narration about systemd journal.",
                    "duration_seconds": 3.0,
                    "section_title": "Part 2",
                    "visual_hint": "terminal",
                    "visual_icon": "terminal",
                    "command_list": ["journalctl -u app.service --since 10m"],
                    "claim_ids": [],
                    "content_kind": "explanatory",
                },
            ],
        }
        (job_dir / "script.json").write_text(json.dumps(script_data), encoding="utf-8")
        (job_dir / "request.json").write_text(
            json.dumps({"topic": "Checkpoint Resume Test", "duration_minutes": 1, "draft": True}),
            encoding="utf-8",
        )
        return job_dir

    def test_interrupted_or_partial_audio_reuses_valid_sections_and_regenerates_only_invalidated_within_locked_voice(self):
        from video_factory.providers.tts import speech_result
        from video_factory.stages.timeline import satisfies_checkpoint_contract

        job_dir = self._make_versioned_job()
        tts_calls: list[tuple[str, str, str]] = []

        def fake_tts(text, audio_path, _api_key, *, speed=1.0, required_provider="", on_tts_error=None):
            tts_calls.append((Path(audio_path).name, text, required_provider))
            _generate_real_mp3(Path(audio_path), duration_seconds=2.8)
            return speech_result(
                text,
                audio_path,
                provider="openai",
                model="tts-1",
                voice="alloy",
                settings={"response_format": "mp3", "speed": speed},
            )

        def fake_render(cmd, stage, **kwargs):
            timeline = json.loads((job_dir / "timeline.json").read_text())
            _generate_real_mp4(
                job_dir / "output.mp4",
                width=1920,
                height=1080,
                duration_seconds=timeline["total_duration_seconds"],
            )

        with patch.object(self.server, "synthesize_speech", side_effect=fake_tts), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job_dir.name, job_dir, "Checkpoint Resume Test", 1, "")

        status = json.loads((job_dir / "status.json").read_text())
        self.assertEqual("completed", status["status"], status)
        self.assertEqual(2, len(tts_calls))
        self.assertTrue(status["checkpoint_contract_satisfied"])
        self.assertTrue(satisfies_checkpoint_contract(job_dir))

        # Edit section 2 text while keeping section 1 untouched.
        tts_calls.clear()
        script_data = json.loads((job_dir / "script.json").read_text())
        script_data["sections"][1]["text"] = "Updated second section narration with new operational guidance."
        (job_dir / "script.json").write_text(json.dumps(script_data), encoding="utf-8")

        with patch.object(self.server, "synthesize_speech", side_effect=fake_tts), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job_dir.name, job_dir, "Checkpoint Resume Test", 1, "")

        status2 = json.loads((job_dir / "status.json").read_text())
        self.assertEqual("completed", status2["status"], status2)
        # Only section_1 was regenerated; section_0 was reused from cache!
        self.assertEqual(1, len(tts_calls))
        self.assertEqual("section_1.mp3", tts_calls[0][0])
        self.assertEqual("openai", tts_calls[0][2])
        manifest = json.loads((job_dir / "checkpoint_manifest.json").read_text())
        self.assertEqual("reused", manifest["audio_section_decisions"][0]["action"])
        self.assertEqual("regenerated", manifest["audio_section_decisions"][1]["action"])
        self.assertTrue(satisfies_checkpoint_contract(job_dir))

        # Now delete section_1.mp3 and make TTS attempt to switch voice from alloy to onyx -> fails closed.
        (job_dir / "audio" / "section_1.mp3").unlink()

        def drift_tts(text, audio_path, _api_key, *, speed=1.0, required_provider="", on_tts_error=None):
            _generate_real_mp3(Path(audio_path), duration_seconds=2.8)
            return speech_result(
                text,
                audio_path,
                provider="openai",
                model="tts-1",
                voice="onyx",
                settings={"response_format": "mp3", "speed": speed},
            )

        with patch.object(self.server, "synthesize_speech", side_effect=drift_tts), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job_dir.name, job_dir, "Checkpoint Resume Test", 1, "")

        drift_status = json.loads((job_dir / "status.json").read_text())
        self.assertEqual("failed", drift_status["status"])
        self.assertEqual("audio", drift_status["stage"])
        self.assertIn("TTS identity changed", drift_status["error"])

    def test_corrupt_cached_audio_bitstream_fails_decode_check_and_triggers_regeneration(self):
        from video_factory.providers.tts import file_artifact, speech_result

        job_dir = self._make_versioned_job("job_c3b00002")
        tts_calls: list[str] = []

        def fake_tts(text, audio_path, _api_key, *, speed=1.0, required_provider="", on_tts_error=None):
            tts_calls.append(Path(audio_path).name)
            _generate_real_mp3(Path(audio_path), duration_seconds=2.8)
            return speech_result(
                text,
                audio_path,
                provider="openai",
                model="tts-1",
                voice="alloy",
                settings={"response_format": "mp3", "speed": speed},
            )

        def fake_render(cmd, stage, **kwargs):
            timeline = json.loads((job_dir / "timeline.json").read_text())
            _generate_real_mp4(
                job_dir / "output.mp4",
                width=1920,
                height=1080,
                duration_seconds=timeline["total_duration_seconds"],
            )

        with patch.object(self.server, "synthesize_speech", side_effect=fake_tts), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job_dir.name, job_dir, "Checkpoint Resume Test", 1, "")

        # Corrupt section_0.mp3 bytes AND update receipt hashes so only ffprobe/ffmpeg decode catches it.
        sec0_mp3 = job_dir / "audio" / "section_0.mp3"
        sec0_mp3.write_bytes(b"\xff\xfb\x90\x64" + b"\x00\xff\x00\xff" * 400)
        receipt_path = job_dir / "audio" / "section_0.speech.json"
        receipt = json.loads(receipt_path.read_text())
        receipt["processed_audio"] = {
            **file_artifact(sec0_mp3),
            "path": "audio/section_0.mp3",
        }
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

        tts_calls.clear()
        with patch.object(self.server, "synthesize_speech", side_effect=fake_tts), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job_dir.name, job_dir, "Checkpoint Resume Test", 1, "")

        self.assertEqual(["section_0.mp3"], tts_calls)
        manifest = json.loads((job_dir / "checkpoint_manifest.json").read_text())
        self.assertEqual("regenerated", manifest["audio_section_decisions"][0]["action"])
        self.assertEqual("audio_stream_or_decode_failed", manifest["audio_section_decisions"][0]["reason"])
        self.assertEqual("reused", manifest["audio_section_decisions"][1]["action"])


class C3bTransitiveInvalidationAndLegacyContractTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.server.DATA_DIR = self.root
        self.server.REMOTION_DIR = self.root / "remotion"
        self.server.REMOTION_DIR.mkdir(exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_transitive_invalidation_across_script_audio_alignment_beats_theme_and_renderer(self):
        from video_factory.stages.timeline import (
            STAGE_DOWNSTREAM_ARTIFACTS,
            apply_artifact_invalidation,
            plan_transitive_invalidation,
        )

        baseline_fp = {
            "script_sha256": "s_v1",
            "prepared_tts_sha256": "p_v1",
            "audio_fingerprint": "a_v1",
            "speech_provenance_sha256": "sp_v1",
            "alignment_fingerprint": "al_v1",
            "beats_fingerprint": "b_v1",
            "theme_fingerprint": "t_v1",
            "renderer_fingerprint": "r_v1",
        }
        trigger_mutations = {
            "script": {"script_sha256": "s_v2"},
            "audio": {"audio_fingerprint": "a_v2"},
            "alignment": {"alignment_fingerprint": "al_v2"},
            "beats": {"beats_fingerprint": "b_v2"},
            "theme": {"theme_fingerprint": "t_v2"},
            "renderer": {"renderer_fingerprint": "r_v2"},
        }
        for trigger, mutation in trigger_mutations.items():
            with self.subTest(trigger=trigger):
                job_dir = self.root / f"job_inv_{trigger}"
                job_dir.mkdir(parents=True, exist_ok=True)
                all_files = {
                    "script.json",
                    "prepared_tts.json",
                    "final_text_checks.json",
                    "speech_provenance.json",
                    "timeline.json",
                    "props.json",
                    "subtitles.srt",
                    "subtitles.json",
                    "seo.json",
                    "output.mp4",
                    "output_compressed.mp4",
                    "output_with_music.mp4",
                    "output_youtube.mp4",
                    "thumbnail.png",
                    "media_verification.json",
                    "av_review.json",
                    "local_alignment.json",
                    "upload_qc.json",
                }
                for fname in all_files:
                    (job_dir / fname).write_text("artifact", encoding="utf-8")

                planned = plan_transitive_invalidation(baseline_fp, {**baseline_fp, **mutation})
                self.assertEqual([trigger], list(planned.keys()))
                self.assertEqual(list(STAGE_DOWNSTREAM_ARTIFACTS[trigger]), planned[trigger])

                records = apply_artifact_invalidation(job_dir, planned)
                self.assertEqual(1, len(records))
                for removed_name in STAGE_DOWNSTREAM_ARTIFACTS[trigger]:
                    self.assertFalse((job_dir / removed_name).exists(), f"{removed_name} should be removed for {trigger}")
                for kept_name in all_files - set(STAGE_DOWNSTREAM_ARTIFACTS[trigger]):
                    self.assertTrue((job_dir / kept_name).exists(), f"{kept_name} should be kept for {trigger}")

    def test_unversioned_legacy_artifacts_preview_in_draft_only_and_never_satisfy_checkpoint_contract(self):
        from video_factory.providers.tts import speech_result
        from video_factory.stages.timeline import satisfies_checkpoint_contract

        job_dir = self.root / "job_legacy01"
        job_dir.mkdir(parents=True, exist_ok=True)
        (job_dir / "audio").mkdir(exist_ok=True)
        # Unversioned legacy script (no claim_schema_version) and unversioned audio (no .speech.json receipt).
        legacy_script = {
            "title": "Legacy Job",
            "subtitle": "Unversioned",
            "sections": [
                {
                    "id": "s1",
                    "text": "Legacy section narration.",
                    "duration_seconds": 3.0,
                    "section_title": "Part 1",
                    "visual_hint": "concept",
                    "visual_icon": "rocket",
                }
            ],
        }
        (job_dir / "script.json").write_text(json.dumps(legacy_script), encoding="utf-8")
        _generate_real_mp3(job_dir / "audio" / "section_0.mp3", duration_seconds=2.8)
        (job_dir / "request.json").write_text(
            json.dumps({"topic": "Legacy Job", "duration_minutes": 1, "draft": True}),
            encoding="utf-8",
        )

        def fake_render(cmd, stage, **kwargs):
            timeline = json.loads((job_dir / "timeline.json").read_text())
            _generate_real_mp4(
                job_dir / "output.mp4",
                width=1920,
                height=1080,
                duration_seconds=timeline["total_duration_seconds"],
            )

        # In draft mode, legacy audio may be previewed without calling synthesize_speech,
        # but never satisfies the checkpoint contract.
        with patch.object(self.server, "synthesize_speech", side_effect=AssertionError("draft preview should not synthesize")), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job_dir.name, job_dir, "Legacy Job", 1, "")

        draft_status = json.loads((job_dir / "status.json").read_text())
        self.assertEqual("completed", draft_status["status"])
        self.assertEqual("legacy_untracked", draft_status["speech_provenance_status"])
        self.assertFalse(draft_status["checkpoint_contract_satisfied"])
        self.assertFalse(satisfies_checkpoint_contract(job_dir))

        # Switching to non-draft mode requires validation/regeneration of the unversioned audio.
        (job_dir / "request.json").write_text(
            json.dumps({"topic": "Legacy Job", "duration_minutes": 1, "draft": False}),
            encoding="utf-8",
        )
        (job_dir / "checkpoint_manifest.json").unlink(missing_ok=True)
        regen_called = False

        def fake_tts(text, audio_path, _api_key, *, speed=1.0, required_provider="", on_tts_error=None):
            nonlocal regen_called
            regen_called = True
            _generate_real_mp3(Path(audio_path), duration_seconds=2.8)
            return speech_result(
                text,
                audio_path,
                provider="openai",
                model="tts-1",
                voice="alloy",
                settings={"response_format": "mp3", "speed": speed},
            )

        def fake_prod_render(cmd, stage, **kwargs):
            timeline = json.loads((job_dir / "timeline.json").read_text())
            _generate_real_mp4(
                job_dir / "output.mp4",
                width=2560,
                height=1440,
                duration_seconds=timeline["total_duration_seconds"],
            )

        with patch.object(self.server, "synthesize_speech", side_effect=fake_tts), \
             patch.object(self.server, "run_command", side_effect=fake_prod_render), \
             patch.object(self.server, "THUMBNAIL_GENERATION", False), \
             patch.object(self.server, "export_youtube_deliverable", return_value=False), \
             patch.object(self.server, "embed_video_metadata"):
            self.server.run_pipeline(job_dir.name, job_dir, "Legacy Job", 1, "")

        self.assertTrue(regen_called, "Non-draft mode must not reuse unversioned legacy audio")
        # Because script.json is still unversioned (no claim_schema_version), checkpoint contract remains False.
        self.assertFalse(satisfies_checkpoint_contract(job_dir))


class C3bRenderedMediaDecodeVerificationTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.server.DATA_DIR = self.root
        self.server.REMOTION_DIR = self.root / "remotion"
        self.server.REMOTION_DIR.mkdir(exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _make_ready_audio_job(self, name: str) -> Path:
        from video_factory.providers.tts import speech_result

        job_dir = self.root / name
        job_dir.mkdir(parents=True, exist_ok=True)
        script_data = {
            "title": "Media Verify Test",
            "subtitle": "Decode check",
            "claim_schema_version": 1,
            "claim_catalog": [],
            "sections": [
                {
                    "id": "s1",
                    "text": "Section one narration for media verification.",
                    "duration_seconds": 3.0,
                    "section_title": "Part 1",
                    "visual_hint": "concept",
                    "visual_icon": "rocket",
                    "claim_ids": [],
                    "content_kind": "explanatory",
                }
            ],
        }
        (job_dir / "script.json").write_text(json.dumps(script_data), encoding="utf-8")
        (job_dir / "request.json").write_text(
            json.dumps({"topic": "Media Verify Test", "duration_minutes": 1, "draft": True}),
            encoding="utf-8",
        )

        def fake_tts(text, audio_path, _api_key, *, speed=1.0, required_provider="", on_tts_error=None):
            _generate_real_mp3(Path(audio_path), duration_seconds=2.8)
            return speech_result(
                text,
                audio_path,
                provider="openai",
                model="tts-1",
                voice="alloy",
                settings={"response_format": "mp3", "speed": speed},
            )

        def fake_render(cmd, stage, **kwargs):
            timeline = json.loads((job_dir / "timeline.json").read_text())
            _generate_real_mp4(
                job_dir / "output.mp4",
                width=1920,
                height=1080,
                duration_seconds=timeline["total_duration_seconds"],
            )

        with patch.object(self.server, "synthesize_speech", side_effect=fake_tts), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job_dir.name, job_dir, "Media Verify Test", 1, "")
        return job_dir

    def test_metadata_only_valid_header_with_corrupt_mdat_fails_full_decode_before_completed(self):
        job_dir = self._make_ready_audio_job("job_mverify1")

        def render_corrupt_mdat(cmd, stage, **kwargs):
            timeline = json.loads((job_dir / "timeline.json").read_text())
            out = job_dir / "output.mp4"
            _generate_real_mp4(
                out,
                width=1920,
                height=1080,
                duration_seconds=timeline["total_duration_seconds"],
            )
            _corrupt_mp4_mdat_keep_moov(out)
            # Confirm ffprobe metadata-only probe still succeeds on the intact moov header!
            probe = self.server.run_subprocess(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", str(out)],
                30,
            )
            self.assertEqual(0, probe.returncode, "ffprobe should still pass on intact moov atom")

        with patch.object(self.server, "run_command", side_effect=render_corrupt_mdat):
            self.server.run_pipeline(job_dir.name, job_dir, "Media Verify Test", 1, "")

        status = json.loads((job_dir / "status.json").read_text())
        self.assertEqual("failed", status["status"])
        self.assertEqual("finalize", status["stage"])
        self.assertIn("media_full_decode_failed", status["error"])

    def test_wrong_dimensions_missing_audio_stream_or_duration_mismatch_fail_before_completed(self):
        job_dir = self._make_ready_audio_job("job_mverify2")
        timeline = json.loads((job_dir / "timeline.json").read_text())
        expected_dur = timeline["total_duration_seconds"]

        cases = [
            ("wrong_dimensions", {"width": 1280, "height": 720, "duration_seconds": expected_dur, "with_audio": True}, "media_dimensions_mismatch"),
            ("missing_audio", {"width": 1920, "height": 1080, "duration_seconds": expected_dur, "with_audio": False}, "media_missing_audio_stream"),
            ("wrong_duration", {"width": 1920, "height": 1080, "duration_seconds": 2.0, "with_audio": True}, "media_duration_mismatch"),
        ]
        for label, mp4_kwargs, expected_error in cases:
            with self.subTest(case=label):
                def render_bad(cmd, stage, _kw=mp4_kwargs, **kwargs):
                    _generate_real_mp4(job_dir / "output.mp4", **_kw)

                with patch.object(self.server, "run_command", side_effect=render_bad):
                    self.server.run_pipeline(job_dir.name, job_dir, "Media Verify Test", 1, "")

                status = json.loads((job_dir / "status.json").read_text())
                self.assertEqual("failed", status["status"], status)
                self.assertIn(expected_error, status["error"])


class C3bTelemetryCostAndHeartbeatLockTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.server.DATA_DIR = self.root
        self.server.REMOTION_DIR = self.root / "remotion"
        self.server.REMOTION_DIR.mkdir(exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_telemetry_persists_stage_durations_provider_usage_and_marks_unavailable_costs_unknown(self):
        from video_factory.providers.tts import speech_result
        from video_factory.stages.timeline import JobTelemetry, PRICING_VERSION

        job_dir = self.root / "job_telem001"
        job_dir.mkdir(parents=True, exist_ok=True)
        (job_dir / "request.json").write_text(
            json.dumps({"topic": "Telemetry Topic", "duration_minutes": 1, "draft": True}),
            encoding="utf-8",
        )

        fake_script = {
            "title": "Telemetry Video",
            "subtitle": "Cost and stage tracking",
            "sections": [
                {
                    "id": "s1",
                    "text": "Section one narration with enough words to satisfy the normalization pass cleanly.",
                    "duration_seconds": 10.0,
                    "section_title": "Part 1",
                    "visual_hint": "concept",
                    "visual_icon": "rocket",
                    "claim_ids": [],
                    "content_kind": "explanatory",
                }
            ],
        }
        mock_client = MagicMock()
        mock_response = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(fake_script)), finish_reason="stop")],
            usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=500, total_tokens=1500),
        )
        mock_client.chat.completions.create.return_value = mock_response

        def fake_tts(text, audio_path, _api_key, *, speed=1.0, required_provider="", on_tts_error=None):
            Path(audio_path).write_bytes(b"raw-openai-bytes")
            return speech_result(
                text,
                audio_path,
                provider="openai",
                model="tts-1",
                voice="alloy",
                settings={"response_format": "mp3", "speed": speed},
            )

        def fake_render(cmd, stage, **kwargs):
            (job_dir / "output.mp4").write_bytes(b"fixture-only-not-real-video")

        # 1. Without pricing catalog, estimated_cost_usd MUST be "unknown", never 0.
        with patch.object(self.server, "ARCHITECT_ENABLED", False), \
             patch.object(self.server, "get_script_candidates", return_value=[(mock_client, "openai/gpt-4o", "openrouter")]), \
             patch.object(self.server, "synthesize_speech", side_effect=fake_tts), \
             patch.object(self.server, "normalize_audio_loudness", return_value="failed"), \
             patch.object(self.server, "audio_duration_seconds", return_value=4.0), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job_dir.name, job_dir, "Telemetry Topic", 1, "sk-or-test")

        status = json.loads((job_dir / "status.json").read_text())
        telemetry_data = json.loads((job_dir / "telemetry.json").read_text())
        self.assertEqual("completed", status["status"], status)
        self.assertEqual(PRICING_VERSION, status["pricing_version"])
        self.assertEqual("unknown", status["estimated_cost_usd"])
        self.assertEqual("unknown", status["cost_status"])
        self.assertNotEqual(0, status["estimated_cost_usd"])
        self.assertNotEqual("0", status["estimated_cost_usd"])
        self.assertEqual("unknown", telemetry_data["estimated_cost_usd"])
        self.assertIn("script", telemetry_data["stage_durations_seconds"])
        self.assertIn("audio", telemetry_data["stage_durations_seconds"])
        self.assertIn("render", telemetry_data["stage_durations_seconds"])
        self.assertEqual(2, len(telemetry_data["provider_usage"]))
        kinds = [u["kind"] for u in telemetry_data["provider_usage"]]
        self.assertEqual(["llm", "tts"], kinds)

        # 2. With complete pricing catalog, cost is estimated; with any unpriced/unreported call, total becomes "unknown".
        catalog_json = json.dumps({
            "openrouter:openai/gpt-4o": {"input_per_million": "2.50", "output_per_million": "10.00"},
            "openai:tts-1": {"per_million_chars": "15.00"},
        })
        priced_telem = JobTelemetry(job_dir, pricing_catalog_json=catalog_json)
        priced_telem.record_llm_call(
            stage="script",
            provider="openrouter",
            model="openai/gpt-4o",
            response=mock_response,
            prompt_text="prompt",
        )
        priced_telem.record_tts_call(
            stage="audio",
            provider="openai",
            model="tts-1",
            voice="alloy",
            spoken_text="a" * 1000,
            section_index=0,
        )
        summary = priced_telem.cost_summary()
        self.assertEqual("estimated", summary["cost_status"])
        # 1000 * 2.50 / 1e6 (0.0025) + 500 * 10.00 / 1e6 (0.005) + 1000 * 15.00 / 1e6 (0.015) = 0.0225
        self.assertEqual("0.0225", summary["estimated_cost_usd"])

        # Add an unpriced provider call -> overall estimated_cost_usd must become "unknown", not ignore the call.
        priced_telem.record_tts_call(
            stage="audio",
            provider="edge-tts",
            model=None,
            voice="en-US-GuyNeural",
            spoken_text="free or unpriced",
            section_index=1,
        )
        partial_summary = priced_telem.cost_summary()
        self.assertEqual("unknown", partial_summary["estimated_cost_usd"])
        self.assertEqual("unknown", partial_summary["cost_status"])
        self.assertEqual("0.0225", partial_summary["known_partial_cost_usd"])

    def test_periodic_heartbeats_during_long_subprocess_and_serialized_status_writers(self):
        import threading
        from video_factory.stages.timeline import JobTelemetry

        job_dir = self.root / "job_hb000001"
        job_dir.mkdir(parents=True, exist_ok=True)
        self.server.update_status(job_dir, status="running", stage="render")
        telemetry = JobTelemetry(job_dir, heartbeat_interval_seconds=0.04)

        res = self.server.run_subprocess(
            [sys.executable, "-c", "import time; time.sleep(0.18)"],
            timeout_secs=5,
            heartbeat_callback=lambda: self.server.record_stage_heartbeat(job_dir, stage="render", telemetry=telemetry),
            heartbeat_interval_secs=0.04,
        )
        self.assertEqual(0, res.returncode)
        status = json.loads((job_dir / "status.json").read_text())
        self.assertGreaterEqual(status.get("heartbeat_count", 0), 2)
        self.assertEqual("render", status.get("heartbeat_stage"))
        self.assertIsNotNone(status.get("heartbeat_at"))

        # Concurrent status writers and heartbeat writers must never lose updates under status_lock.
        barrier = threading.Barrier(2)
        errors: list[Exception] = []

        def status_writer():
            try:
                barrier.wait(timeout=5)
                for i in range(25):
                    self.server.update_status(
                        job_dir,
                        extra={
                            f"writer_key_{i}": i,
                            "stage_durations_seconds": {f"stage_{i}": float(i)},
                        },
                    )
            except Exception as exc:
                errors.append(exc)

        def heartbeat_writer():
            try:
                barrier.wait(timeout=5)
                for _ in range(25):
                    self.server.record_stage_heartbeat(job_dir, stage="render", telemetry=telemetry)
            except Exception as exc:
                errors.append(exc)

        t1 = threading.Thread(target=status_writer)
        t2 = threading.Thread(target=heartbeat_writer)
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)
        self.assertEqual([], errors)

        final_status = json.loads((job_dir / "status.json").read_text())
        for i in range(25):
            self.assertEqual(i, final_status.get(f"writer_key_{i}"))
            self.assertEqual(float(i), final_status["stage_durations_seconds"].get(f"stage_{i}"))
        self.assertGreaterEqual(final_status.get("heartbeat_count", 0), 27)


if __name__ == "__main__":
    unittest.main()
