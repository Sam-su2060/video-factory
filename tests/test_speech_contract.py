import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from tests import test_claim_references as claim_fixtures
from video_factory.providers.tts import (
    IDENTITY_BASIS,
    SPEECH_SCHEMA_VERSION,
    SpeechContractError,
    archive_provider_speech,
    edge_rate_from_speed,
    file_artifact,
    inspect_speech_receipt,
    speech_identity,
    speech_receipt,
    speech_result,
    summarize_speech_provenance,
    text_sha256,
    validate_speech_result,
)


class SpeechContractUnitTest(unittest.TestCase):
    def setUp(self):
        self.server = claim_fixtures.load_server_module()
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.root = Path(self.tmp)

    def test_edge_adapter_returns_validated_contract_with_null_model_and_alignment(self):
        output = self.root / "edge.mp3"
        seen = {}

        async def fake_edge_async(text, output_path, voice, rate="+0%"):
            seen.update(text=text, output_path=Path(output_path), voice=voice, rate=rate)
            Path(output_path).write_bytes(b"edge-provider-mp3-bytes")

        with patch.object(self.server, "_edge_tts_async", side_effect=fake_edge_async), \
             patch.dict(os.environ, {"VIDEO_FACTORY_TTS_VOICE": "en-US-AriaNeural"}, clear=False):
            result = self.server.synthesize_edge_tts("Prepared narration text.", output, speed=1.05)

        self.assertEqual(SPEECH_SCHEMA_VERSION, result["schema_version"])
        self.assertEqual("edge-tts", result["provider"])
        self.assertIsNone(result["model"])
        self.assertEqual("en-US-AriaNeural", result["voice"])
        self.assertEqual({"response_format": "mp3", "speed": 1.05, "rate": "+5%"}, result["settings"])
        self.assertEqual(IDENTITY_BASIS, result["identity_basis"])
        self.assertEqual(text_sha256("Prepared narration text."), result["spoken_text_sha256"])
        self.assertEqual("none", result["timing_capability"])
        self.assertIsNone(result["raw_alignment"])
        self.assertIsNone(result["normalized_alignment"])
        self.assertEqual({**file_artifact(output), "format": "mp3", "stage": "provider_output"}, result["audio"])
        self.assertEqual("+5%", seen["rate"])

    def test_openai_adapter_returns_validated_contract_without_credentials_or_alignment(self):
        output = self.root / "openai.mp3"
        self.server.OPENAI_TTS_API_KEY = "sk-test-tts-secret"
        self.server.OPENAI_TTS_MODEL = "tts-1-hd"
        self.server.OPENAI_TTS_VOICE = "onyx"
        seen = {}

        class FakeSpeechResponse:
            def iter_bytes(self, chunk_size=8192):
                yield b"openai-raw-"
                yield b"mp3-bytes"

        class FakeSpeech:
            def create(self, **kwargs):
                seen["kwargs"] = kwargs
                return FakeSpeechResponse()

        class FakeOpenAI:
            def __init__(self, api_key, timeout):
                seen["api_key"] = api_key
                self.audio = SimpleNamespace(speech=FakeSpeech())

        self.server.OpenAI = FakeOpenAI
        result = self.server.synthesize_speech("Prepared OpenAI narration.", output, "", speed=0.96)

        self.assertEqual("openai", result["provider"])
        self.assertEqual("tts-1-hd", result["model"])
        self.assertEqual("onyx", result["voice"])
        self.assertEqual({"response_format": "mp3", "speed": 0.96}, result["settings"])
        self.assertEqual("none", result["timing_capability"])
        self.assertIsNone(result["raw_alignment"])
        self.assertIsNone(result["normalized_alignment"])
        self.assertEqual(text_sha256("Prepared OpenAI narration."), result["spoken_text_sha256"])
        self.assertNotIn("sk-", json.dumps(result))
        self.assertEqual(("openai", "tts-1-hd", "onyx"), speech_identity(result))

    def test_contract_rejects_empty_mismatched_credential_or_fake_alignment_payloads(self):
        audio = self.root / "sample.mp3"
        audio.write_bytes(b"valid-audio")
        valid = speech_result(
            "Valid narration.",
            audio,
            provider="openai",
            model="tts-1",
            voice="alloy",
            settings={"response_format": "mp3", "speed": 1.0},
        )

        for bad_text in ("", "   ", None):
            with self.assertRaises(SpeechContractError):
                text_sha256(bad_text)

        for bad_speed in (True, False, 0.1, 4.5, float("nan"), float("inf"), "1.0"):
            with self.assertRaises(SpeechContractError):
                edge_rate_from_speed(bad_speed)

        for bad_voice in ("sk-secret-key", "Bearer:token", "token:abc", "voice with spaces"):
            tampered = copy.deepcopy(valid)
            tampered["voice"] = bad_voice
            with self.assertRaises(SpeechContractError):
                validate_speech_result(tampered, "Valid narration.", audio)

        for field, value in (
            ("timing_capability", "estimated"),
            ("raw_alignment", [{"word": "Valid"}]),
            ("normalized_alignment", [{"word": "Valid"}]),
            ("model", None),
        ):
            tampered = copy.deepcopy(valid)
            tampered[field] = value
            with self.assertRaises(SpeechContractError):
                validate_speech_result(tampered, "Valid narration.", audio)

        edge_with_model = copy.deepcopy(valid)
        edge_with_model.update(provider="edge-tts", model="fake-edge-model",
                               settings={"response_format": "mp3", "speed": 1.0, "rate": "+0%"})
        with self.assertRaises(SpeechContractError):
            validate_speech_result(edge_with_model, "Valid narration.", audio)

        audio.write_bytes(b"mutated-after-result")
        with self.assertRaises(SpeechContractError):
            validate_speech_result(valid, "Valid narration.", audio)

        empty_audio = self.root / "empty.mp3"
        empty_audio.write_bytes(b"")
        with self.assertRaises(SpeechContractError):
            file_artifact(empty_audio)

        symlink_audio = self.root / "link.mp3"
        symlink_audio.symlink_to(audio)
        with self.assertRaises(SpeechContractError):
            file_artifact(symlink_audio)

    def test_openai_contract_violation_does_not_retry_or_fallback_to_edge(self):
        output = self.root / "empty_openai.mp3"
        self.server.OPENAI_TTS_API_KEY = "sk-test-tts-secret"
        attempts = []
        edge_calls = []

        class EmptySpeechResponse:
            def iter_bytes(self, chunk_size=8192):
                return iter(())

        class FakeSpeech:
            def create(self, **_kwargs):
                attempts.append(1)
                return EmptySpeechResponse()

        class FakeOpenAI:
            def __init__(self, api_key, timeout):
                self.audio = SimpleNamespace(speech=FakeSpeech())

        self.server.OpenAI = FakeOpenAI
        self.server.synthesize_edge_tts = lambda *args, **kwargs: edge_calls.append(1)

        with self.assertRaises(SpeechContractError):
            self.server.synthesize_speech("Narration text.", output, "")

        self.assertEqual(1, len(attempts))
        self.assertEqual([], edge_calls)
        self.assertFalse(output.exists())


class SpeechPipelineProvenanceTest(unittest.TestCase):
    def setUp(self):
        fixture_case = claim_fixtures.ServerClaimFlowTest()
        fixture_case.setUp()
        self.server, self.job = fixture_case.server, fixture_case.job
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.root = Path(self.tmp)

    def _make_job(self, sections=None):
        if sections is None:
            sections = [{**claim_fixtures.sections()[0], "content_kind": "factual"}]
        script = {
            "title": "Synthetic",
            "claim_schema_version": 1,
            "claim_catalog": claim_fixtures.CATALOG,
            "sections": sections,
        }
        job_root = self.root / f"job_{len(list(self.root.iterdir()))}"
        job_root.mkdir(parents=True, exist_ok=True)
        return self.job(job_root, script)

    def test_pipeline_archives_raw_bytes_before_normalization_and_persists_private_receipts(self):
        job = self._make_job()

        def fake_tts(text, audio_path, *args, **kwargs):
            Path(audio_path).write_bytes(b"raw-provider-mp3-bytes")
            speed = kwargs.get("speed", 1.0)
            return speech_result(
                text,
                audio_path,
                provider="openai",
                model="tts-1",
                voice="alloy",
                settings={"response_format": "mp3", "speed": speed},
            )

        def fake_normalize(path):
            self.assertEqual(b"raw-provider-mp3-bytes", Path(path).read_bytes())
            Path(path).write_bytes(b"normalized-loudnorm-mp3-bytes")
            return "applied_unmeasured"

        def fake_render(cmd, stage, **kwargs):
            (job / "output.mp4").write_bytes(b"fixture-only-not-real-video")

        with patch.object(self.server, "synthesize_speech", side_effect=fake_tts), \
             patch.object(self.server, "normalize_audio_loudness", side_effect=fake_normalize), \
             patch.object(self.server, "audio_duration_seconds", return_value=4.0), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job.name, job, "Synthetic", 1, "")

        status = json.loads((job / "status.json").read_text())
        self.assertEqual("completed", status["status"], status)
        self.assertEqual("openai", status["tts_provider"])
        self.assertEqual("tts-1", status["tts_model"])
        self.assertEqual("alloy", status["tts_voice"])
        self.assertTrue(status["tts_voice_consistent"])
        self.assertEqual("none", status["tts_timing_capability"])
        self.assertEqual("byte_bound", status["speech_provenance_status"])
        self.assertEqual("blocked", status["upload_qc_status"])
        self.assertFalse(status["upload_eligible"])

        raw_file = job / "audio/raw/section_0.mp3"
        processed_file = job / "audio/section_0.mp3"
        receipt_file = job / "audio/section_0.speech.json"
        provenance_file = job / "speech_provenance.json"

        self.assertEqual(b"raw-provider-mp3-bytes", raw_file.read_bytes())
        self.assertEqual(b"normalized-loudnorm-mp3-bytes", processed_file.read_bytes())
        for private_file in (raw_file, receipt_file, provenance_file):
            self.assertEqual(0o600, private_file.stat().st_mode & 0o777)

        receipt = json.loads(receipt_file.read_text())
        self.assertEqual("audio/raw/section_0.mp3", receipt["speech"]["audio"]["path"])
        self.assertEqual("audio/section_0.mp3", receipt["processed_audio"]["path"])
        self.assertNotEqual(receipt["speech"]["audio"]["sha256"], receipt["processed_audio"]["sha256"])
        self.assertEqual("applied_unmeasured", receipt["processing"]["normalization_outcome"])
        self.assertIsNone(receipt["processing"]["timing_transform"])
        self.assertEqual(
            {"byte_binding": "pass", "decode": "not_run", "speech_fidelity": "not_run", "alignment": "not_run"},
            receipt["verification"],
        )

        provenance = json.loads(provenance_file.read_text())
        self.assertEqual("byte_bound", provenance["provenance_status"])
        self.assertFalse(provenance["verification"]["cache_reuse_qualified"])
        self.assertFalse(provenance["verification"]["upload_qualified"])

    def test_mid_job_provider_model_or_voice_drift_fails_before_render(self):
        base = claim_fixtures.sections()[0]
        two_sections = [
            {**base, "id": "s1", "section_title": "Part 1", "content_kind": "factual"},
            {**base, "id": "s2", "section_title": "Part 2", "text": "Second section verified narration.", "content_kind": "factual"},
        ]
        cases = [
            (
                "provider_change",
                ("openai", "tts-1", "alloy", {"response_format": "mp3", "speed": 1.0}),
                ("edge-tts", None, "en-US-GuyNeural", {"response_format": "mp3", "speed": 1.0, "rate": "+0%"}),
            ),
            (
                "model_change",
                ("openai", "tts-1", "alloy", {"response_format": "mp3", "speed": 1.0}),
                ("openai", "tts-1-hd", "alloy", {"response_format": "mp3", "speed": 1.0}),
            ),
            (
                "voice_change",
                ("openai", "tts-1", "alloy", {"response_format": "mp3", "speed": 1.0}),
                ("openai", "tts-1", "onyx", {"response_format": "mp3", "speed": 1.0}),
            ),
        ]

        for label, first_spec, second_spec in cases:
            with self.subTest(case=label):
                job = self._make_job(sections=copy.deepcopy(two_sections))
                specs = [first_spec, second_spec]
                render_calls = []

                def fake_tts(text, audio_path, *args, **kwargs):
                    provider, model, voice, settings = specs.pop(0)
                    Path(audio_path).write_bytes(f"audio-{label}-{len(specs)}".encode())
                    return speech_result(text, audio_path, provider=provider, model=model, voice=voice, settings=settings)

                with patch.object(self.server, "synthesize_speech", side_effect=fake_tts), \
                     patch.object(self.server, "normalize_audio_loudness", return_value="applied_unmeasured"), \
                     patch.object(self.server, "audio_duration_seconds", return_value=4.0), \
                     patch.object(self.server, "run_command", side_effect=lambda *a, **kw: render_calls.append(1)):
                    self.server.run_pipeline(job.name, job, "Synthetic", 1, "")

                status = json.loads((job / "status.json").read_text())
                self.assertEqual("failed", status["status"], status)
                self.assertEqual("audio", status["stage"])
                self.assertIn("TTS identity changed", status["error"])
                self.assertEqual([], render_calls)

    def test_cached_audio_restores_identity_only_from_valid_receipts_and_keeps_missing_or_stale_unknown(self):
        job = self._make_job()

        def fake_tts(text, audio_path, *args, **kwargs):
            Path(audio_path).write_bytes(b"raw-openai-bytes")
            return speech_result(
                text,
                audio_path,
                provider="openai",
                model="tts-1",
                voice="alloy",
                settings={"response_format": "mp3", "speed": 1.0},
            )

        def fake_render(cmd, stage, **kwargs):
            (job / "output.mp4").write_bytes(b"fixture-only-not-real-video")

        with patch.object(self.server, "synthesize_speech", side_effect=fake_tts), \
             patch.object(self.server, "normalize_audio_loudness", return_value="failed"), \
             patch.object(self.server, "audio_duration_seconds", return_value=4.0), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job.name, job, "Synthetic", 1, "")

        # 1. Valid cached run restores recorded OpenAI identity without calling synthesize_speech.
        with patch.object(self.server, "synthesize_speech", side_effect=AssertionError("should not synthesize")), \
             patch.object(self.server, "audio_duration_seconds", return_value=4.0), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job.name, job, "Synthetic", 1, "")

        cached_status = json.loads((job / "status.json").read_text())
        self.assertEqual("completed", cached_status["status"])
        self.assertTrue(cached_status["audio_cached"])
        self.assertEqual("openai", cached_status["tts_provider"])
        self.assertEqual("tts-1", cached_status["tts_model"])
        self.assertEqual("alloy", cached_status["tts_voice"])
        self.assertTrue(cached_status["tts_voice_consistent"])
        self.assertEqual("none", cached_status["tts_timing_capability"])
        self.assertEqual("byte_bound", cached_status["speech_provenance_status"])
        self.assertFalse(cached_status["upload_eligible"])

        # 2. Stale/tampered processed audio invalidates provenance and clears identity to None.
        (job / "audio/section_0.mp3").write_bytes(b"tampered-processed-audio")
        with patch.object(self.server, "synthesize_speech", side_effect=AssertionError("should not synthesize")), \
             patch.object(self.server, "audio_duration_seconds", return_value=4.0), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job.name, job, "Synthetic", 1, "")

        stale_status = json.loads((job / "status.json").read_text())
        self.assertEqual("completed", stale_status["status"])
        self.assertIsNone(stale_status["tts_provider"])
        self.assertIsNone(stale_status["tts_model"])
        self.assertIsNone(stale_status["tts_voice"])
        self.assertIsNone(stale_status["tts_voice_consistent"])
        self.assertEqual("unknown", stale_status["tts_timing_capability"])
        self.assertEqual("invalid_or_stale", stale_status["speech_provenance_status"])
        self.assertFalse(stale_status["upload_eligible"])

        # 3. Legacy untracked cache (no receipt file) stays legacy_untracked and never invents edge-tts.
        (job / "audio/section_0.speech.json").unlink()
        with patch.object(self.server, "synthesize_speech", side_effect=AssertionError("should not synthesize")), \
             patch.object(self.server, "audio_duration_seconds", return_value=4.0), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job.name, job, "Synthetic", 1, "")

        legacy_status = json.loads((job / "status.json").read_text())
        self.assertEqual("completed", legacy_status["status"])
        self.assertIsNone(legacy_status["tts_provider"])
        self.assertIsNone(legacy_status["tts_model"])
        self.assertIsNone(legacy_status["tts_voice"])
        self.assertIsNone(legacy_status["tts_voice_consistent"])
        self.assertEqual("unknown", legacy_status["tts_timing_capability"])
        self.assertEqual("legacy_untracked", legacy_status["speech_provenance_status"])
        self.assertFalse((job / "audio_qc.json").exists())
        self.assertFalse(legacy_status["upload_eligible"])

    def test_mixed_identity_or_symlinked_cached_receipts_never_restore_identity(self):
        base = claim_fixtures.sections()[0]
        two_sections = [
            {**base, "id": "s1", "section_title": "Part 1", "content_kind": "factual"},
            {**base, "id": "s2", "section_title": "Part 2", "text": "Second section verified narration.", "content_kind": "factual"},
        ]
        job = self._make_job(sections=two_sections)
        audio_dir = job / "audio"
        raw_dir = audio_dir / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        filter_spec = f"{self.server.TTS_SILENCE_TRIM_FILTER},loudnorm=I=-14:TP=-1:LRA=11"
        prepared = [
            {"id": "s1", "text": self.server._prepare_tts_text(two_sections[0]["text"])},
            {"id": "s2", "text": self.server._prepare_tts_text(two_sections[1]["text"])},
        ]
        for idx, voice in enumerate(("alloy", "onyx")):
            proc = audio_dir / f"section_{idx}.mp3"
            raw = raw_dir / f"section_{idx}.mp3"
            proc.write_bytes(f"raw-{idx}".encode())
            res = speech_result(
                prepared[idx]["text"],
                proc,
                provider="openai",
                model="tts-1",
                voice=voice,
                settings={"response_format": "mp3", "speed": 1.0},
            )
            archived = archive_provider_speech(res, prepared[idx]["text"], proc, raw)
            (audio_dir / f"section_{idx}.speech.json").write_text(
                json.dumps(speech_receipt(
                    archived,
                    prepared[idx]["text"],
                    job,
                    processed_path=proc,
                    processing_filter=filter_spec,
                    normalization_outcome="failed",
                ))
            )

        summary = summarize_speech_provenance(job, prepared, filter_spec, audio_cached=True)
        self.assertEqual("invalid_or_stale", summary["provenance_status"])
        self.assertIsNone(summary["provider"])
        self.assertIsNone(summary["model"])
        self.assertIsNone(summary["voice"])
        self.assertFalse(summary["voice_consistent"])
        self.assertEqual("unknown", summary["timing_capability"])
        self.assertEqual("fail", summary["verification"]["byte_binding"])

        # Edited prepared text invalidates an otherwise byte-bound receipt.
        edited = [{"id": "s1", "text": "Different spoken text."}, prepared[1]]
        edited_summary = summarize_speech_provenance(job, edited, filter_spec, audio_cached=True)
        self.assertEqual("invalid_or_stale", edited_summary["sections"][0]["provenance_status"])

        # Symlinked receipt is rejected as invalid_or_stale.
        target_receipt = self.root / "external_receipt.json"
        target_receipt.write_text((audio_dir / "section_0.speech.json").read_text())
        (audio_dir / "section_0.speech.json").unlink()
        (audio_dir / "section_0.speech.json").symlink_to(target_receipt)
        inspected = inspect_speech_receipt(job, 0, prepared[0]["text"], filter_spec)
        self.assertEqual("invalid_or_stale", inspected["provenance_status"])
        self.assertIsNone(inspected["provider"])


if __name__ == "__main__":
    unittest.main()
