import copy
from copy import deepcopy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from tests import test_claim_references as claim_fixtures
from video_factory.providers.tts import (
    ALIGNMENT_SCHEMA_VERSION,
    COMMAND_PRONUNCIATIONS,
    IDENTITY_BASIS,
    PREPARATION_VERSION,
    PRONUNCIATION_GLOSSARY_VERSION,
    SPEECH_SCHEMA_VERSION,
    SpeechContractError,
    aggregate_character_alignment,
    archive_provider_speech,
    build_aligned_subtitle_cues,
    build_prepared_tts,
    edge_rate_from_speed,
    file_artifact,
    inspect_speech_receipt,
    normalize_raw_character_alignment,
    prepare_spoken_section,
    prepare_tts_text,
    prepare_tts_text_with_mappings,
    pronunciation_glossary_sha256,
    reconstruct_spoken_text,
    speech_identity,
    speech_receipt,
    speech_result,
    summarize_speech_provenance,
    text_sha256,
    validate_normalized_alignment,
    validate_prepared_spoken_section,
    validate_speech_result,
)
from video_factory.stages.critic import build_final_text_report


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
        self.assertEqual("needs_review", status["delivery_review"]["state"])
        self.assertIn("meaning_not_reviewed", [r["code"] for r in status["delivery_review"]["reasons"]])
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
            speed = kwargs.get("speed", 1.0)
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

        # 2. Stale/tampered processed audio invalidates provenance and triggers regeneration within locked voice policy.
        (job / "audio/section_0.mp3").write_bytes(b"tampered-processed-audio")
        prepared = json.loads((job / "prepared_tts.json").read_text())["sections"]
        filter_spec = f"{self.server.TTS_SILENCE_TRIM_FILTER},loudnorm=I=-14:TP=-1:LRA=11"
        stale_summary = summarize_speech_provenance(job, prepared, filter_spec, audio_cached=True)
        self.assertIsNone(stale_summary["provider"])
        self.assertIsNone(stale_summary["model"])
        self.assertIsNone(stale_summary["voice"])
        self.assertIsNone(stale_summary["voice_consistent"])
        self.assertEqual("unknown", stale_summary["timing_capability"])
        self.assertEqual("invalid_or_stale", stale_summary["provenance_status"])

        regen_calls = []

        def fake_regen_tts(text, audio_path, *args, **kwargs):
            regen_calls.append(kwargs.get("required_provider"))
            return fake_tts(text, audio_path, *args, **kwargs)

        with patch.object(self.server, "synthesize_speech", side_effect=fake_regen_tts), \
             patch.object(self.server, "normalize_audio_loudness", return_value="failed"), \
             patch.object(self.server, "audio_duration_seconds", return_value=4.0), \
             patch.object(self.server, "run_command", side_effect=fake_render):
            self.server.run_pipeline(job.name, job, "Synthetic", 1, "")

        self.assertEqual(["openai"], regen_calls)
        regen_status = json.loads((job / "status.json").read_text())
        self.assertEqual("completed", regen_status["status"])
        self.assertFalse(regen_status["audio_cached"])
        self.assertEqual("byte_bound", regen_status["speech_provenance_status"])
        self.assertEqual("alloy", regen_status["tts_voice"])

        # 3. Legacy untracked cache (no receipt file, no checkpoint manifest) in draft mode stays legacy_untracked and never invents edge-tts.
        (job / "audio/section_0.speech.json").unlink()
        (job / "checkpoint_manifest.json").unlink(missing_ok=True)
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
        self.assertFalse(legacy_status["checkpoint_contract_satisfied"])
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


def _char_alignment_for(spoken_text: str, step: float = 0.04) -> dict:
    chars = list(spoken_text)
    starts = [round(i * step, 6) for i in range(len(chars))]
    ends = [round((i + 1) * step, 6) for i in range(len(chars))]
    return {
        "characters": chars,
        "character_start_times_seconds": starts,
        "character_end_times_seconds": ends,
    }


class SpeechPronunciationAndAlignmentTest(unittest.TestCase):
    def setUp(self):
        self.server = claim_fixtures.load_server_module()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode")))

    def test_pronunciation_mappings_match_server_prepare_tts_and_reconstruct_spoken_text(self):
        samples = [
            "Well, running the command `kubectl get events --sort-by=.metadata.creationTimestamp` checks H T T P health.",
            "Using the command 'journalctl -u app.service --since 10m' and \"systemctl status nginx\" with soo doo and w get.",
            "Compare kubectl, etcdctl, and nerdctl with iptables, ufw, ssh, scp, rsync, npm, npx, and yaml in slash etsy.",
            "Inspect kubectl get events --sort-by=.lastTimestamp and systemctl status kubelet before ch mod.",
            "Plain prose without any CLI tokens stays untouched.",
        ]
        for idx, display_text in enumerate(samples):
            with self.subTest(idx=idx):
                expected_spoken = self.server._prepare_tts_text(display_text)
                spoken, mappings, words = prepare_tts_text_with_mappings(
                    display_text, section_id=f"s{idx}", glossary=COMMAND_PRONUNCIATIONS
                )
                self.assertEqual(expected_spoken, spoken)
                self.assertEqual(expected_spoken, prepare_tts_text(display_text))
                self.assertEqual(spoken, reconstruct_spoken_text(display_text, mappings))
                section_payload = prepare_spoken_section(f"s{idx}", display_text)
                self.assertEqual(spoken, section_payload["text"])
                self.assertEqual(display_text, section_payload["display_text"])
                self.assertEqual(" ".join(w["text"] for w in words), " ".join(spoken.split()))

    def test_invalid_pronunciation_mappings_and_word_bindings_fail_closed(self):
        display_text = "Inspect kubectl and systemctl status nginx."
        section = prepare_spoken_section("s1", display_text)

        # Overlapping or unsorted spans fail reconstruction.
        overlap = deepcopy(section)
        overlap["pronunciation_mappings"][1]["display_span"][0] = overlap["pronunciation_mappings"][0]["display_span"][0]
        with self.assertRaisesRegex(SpeechContractError, "invalid_pronunciation_mapping"):
            validate_prepared_spoken_section(overlap)

        # Tampered spoken replacement that breaks reconstruction fails validation.
        mismatch = deepcopy(section)
        mismatch["pronunciation_mappings"][0]["spoken_text"] = "Wrong CLI"
        mismatch["pronunciation_mappings"][0]["spoken_span"][1] = (
            mismatch["pronunciation_mappings"][0]["spoken_span"][0] + len("Wrong CLI")
        )
        with self.assertRaisesRegex(SpeechContractError, "invalid_pronunciation_mapping|pronunciation_mapping_reconstruction_mismatch"):
            validate_prepared_spoken_section(mismatch)

        # Unknown mapping_id on a word fails validation.
        bad_word = deepcopy(section)
        bad_word["words"][0]["mapping_id"] = "s1_m999"
        with self.assertRaisesRegex(SpeechContractError, "invalid_prepared_spoken_words"):
            validate_prepared_spoken_section(bad_word)

        # Critic fails prepared_section_identity when v2 pronunciation mappings are tampered.
        script = {
            "title": "Test",
            "claim_schema_version": 1,
            "claim_catalog": claim_fixtures.CATALOG,
            "sections": [{
                **claim_fixtures.sections()[0],
                "id": "s1",
                "text": display_text,
                "content_kind": "explanatory",
                "claim_ids": [],
            }],
        }
        tampered_prepared = build_prepared_tts(script["sections"], prepare_fn=self.server._prepare_tts_text)
        tampered_prepared["sections"][0]["pronunciation_mappings"][0]["display_text"] = "tampered"
        report = build_final_text_report(script, tampered_prepared, [])
        self.assertEqual(
            "fail",
            next(c["status"] for c in report["checks"] if c["code"] == "prepared_section_identity"),
        )

    def test_character_alignment_aggregates_into_monotonic_words_and_rejects_drift(self):
        display_text = "Run `kubectl get events` via ssh."
        prepared = prepare_spoken_section("s1", display_text)
        spoken = prepared["text"]
        self.assertEqual("Run the Kubernetes events command via S S H.", spoken)

        raw_parallel = _char_alignment_for(spoken, step=0.05)
        normalized = aggregate_character_alignment(prepared, raw_parallel, max_duration_seconds=5.0)
        self.assertEqual(ALIGNMENT_SCHEMA_VERSION, normalized["schema_version"])
        self.assertEqual("s1", normalized["section_id"])
        self.assertEqual(len(prepared["words"]), normalized["word_count"])
        self.assertEqual(
            ["Run", "the", "Kubernetes", "events", "command", "via", "S", "S", "H."],
            [w["text"] for w in normalized["words"]],
        )
        # Object-list character format normalizes identically.
        raw_objects = {
            "characters": [
                {
                    "char": ch,
                    "start_seconds": raw_parallel["character_start_times_seconds"][i],
                    "end_seconds": raw_parallel["character_end_times_seconds"][i],
                }
                for i, ch in enumerate(spoken)
            ]
        }
        self.assertEqual(normalized, aggregate_character_alignment(prepared, raw_objects, max_duration_seconds=5.0))

        # Character substitution or omission fails closed.
        substituted = deepcopy(raw_parallel)
        substituted["characters"][0] = "X"
        with self.assertRaisesRegex(SpeechContractError, "alignment_text_mismatch"):
            aggregate_character_alignment(prepared, substituted)

        omitted = deepcopy(raw_parallel)
        omitted["characters"].pop()
        omitted["character_start_times_seconds"].pop()
        omitted["character_end_times_seconds"].pop()
        with self.assertRaisesRegex(SpeechContractError, "alignment_text_mismatch"):
            aggregate_character_alignment(prepared, omitted)

        # Non-monotonic or negative character timing fails closed.
        non_monotonic = deepcopy(raw_parallel)
        non_monotonic["character_start_times_seconds"][3] = 0.01
        with self.assertRaisesRegex(SpeechContractError, "invalid_character_alignment_timing"):
            aggregate_character_alignment(prepared, non_monotonic)

        # Exceeding audio duration fails closed.
        with self.assertRaisesRegex(SpeechContractError, "alignment_exceeds_audio_duration"):
            aggregate_character_alignment(prepared, raw_parallel, max_duration_seconds=0.5)

        # Non-MP3-only provider can validate character_aligned speech_result; OpenAI/edge-tts still reject it.
        audio_path = self.root / "aligned.mp3"
        audio_path.write_bytes(b"synthetic-aligned-mp3")
        aligned_speech = speech_result(
            spoken,
            audio_path,
            provider="elevenlabs-with-timestamps",
            model="eleven_multilingual_v2",
            voice="Rachel",
            settings={"response_format": "mp3", "speed": 1.0},
            timing_capability="character_aligned",
            raw_alignment=raw_parallel,
            prepared_section=prepared,
            section_id="s1",
            max_duration_seconds=5.0,
        )
        self.assertEqual("character_aligned", aligned_speech["timing_capability"])
        self.assertEqual(normalized, aligned_speech["normalized_alignment"])

        with self.assertRaisesRegex(SpeechContractError, "alignment_not_collected_by_mp3_adapter"):
            validate_speech_result(
                {**aligned_speech, "provider": "openai", "model": "tts-1"},
                spoken,
                audio_path,
                prepared_section=prepared,
            )

    def test_subtitles_use_spoken_narration_or_word_alignment_without_mutating_visual_fields(self):
        section = {
            **claim_fixtures.sections()[0],
            "id": "s1",
            "text": "Inspect `kubectl get events` and systemctl status nginx.",
            "code": "kubectl get events --sort-by=.metadata.creationTimestamp",
            "command_list": ["kubectl get events", "systemctl status nginx"],
            "config_snippet": "service: systemctl\ntool: kubectl",
            "diagram_nodes": [
                {"id": "n1", "label": "kubectl CLI", "kind": "client"},
                {"id": "n2", "label": "API Server", "kind": "api"},
                {"id": "n3", "label": "etcd Store", "kind": "database"},
            ],
            "diagram_edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}],
            "duration_seconds": 6.0,
            "audio_duration_seconds": 5.0,
        }
        prepared_tts = build_prepared_tts([section], prepare_fn=self.server._prepare_tts_text)
        job_dir = self.root / "job_subs"
        job_dir.mkdir()

        # 1. Estimated subtitles use spoken text while visual fields remain literal.
        self.server.generate_subtitles([section], job_dir, prepared_tts=prepared_tts)
        subs_estimated = json.loads((job_dir / "subtitles.json").read_text())
        self.assertEqual("estimated", subs_estimated["timing"])
        combined_estimated = " ".join(c["text"].replace("\n", " ") for c in subs_estimated["cues"])
        self.assertIn("Kubernetes events command", combined_estimated)
        self.assertIn("system control status command", combined_estimated)
        self.assertNotIn("`kubectl get events`", combined_estimated)
        self.assertEqual("kubectl get events --sort-by=.metadata.creationTimestamp", section["code"])
        self.assertEqual(["kubectl get events", "systemctl status nginx"], section["command_list"])

        # 2. Word-aligned subtitles use normalized word timestamps offset by section audio start.
        prepared_section = prepared_tts["sections"][0]
        raw_alignment = _char_alignment_for(prepared_section["text"], step=0.04)
        norm_alignment = aggregate_character_alignment(prepared_section, raw_alignment, max_duration_seconds=5.0)
        aligned_section = {**section, "normalized_alignment": norm_alignment}
        self.server.generate_subtitles([aligned_section], job_dir, prepared_tts=prepared_tts)
        subs_aligned = json.loads((job_dir / "subtitles.json").read_text())
        self.assertEqual("word_aligned", subs_aligned["timing"])
        self.assertTrue(all("word_ids" in cue for cue in subs_aligned["cues"]))
        # Section 0 audio starts after INTRO_SECONDS (15 frames) + SECTION_AUDIO_LEAD_IN_FRAMES (7 frames) = 22/30s.
        self.assertAlmostEqual(22 / 30, subs_aligned["cues"][0]["start_seconds"], places=5)
        self.assertEqual(PREPARATION_VERSION, prepared_tts["preparation_version"])
        self.assertEqual(PRONUNCIATION_GLOSSARY_VERSION, prepared_tts["glossary_version"])
        self.assertEqual(pronunciation_glossary_sha256(COMMAND_PRONUNCIATIONS), prepared_tts["glossary_sha256"])


if __name__ == "__main__":
    unittest.main()
