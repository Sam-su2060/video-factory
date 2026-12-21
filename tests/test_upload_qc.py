"""Upload admission fixtures, NOT actual model/audio/media qualification."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_factory import upload_qc as qc
from video_factory.state import atomic_write_json, digest
from video_factory.stages.research import validated_claims
from video_factory.stages.narration import FITTER_VERSION, narration_projection, narration_policy
from video_factory.stages.critic import build_final_text_report
from video_factory.stages.semantic import (
    prepare_semantic_packet, prepare_semantic_plan, attach_semantic_review, SYSTEM_PROMPT, PROMPT_VERSION,
)
import test_claim_references as claim_fixtures
import test_semantic_critic as semantic_fixtures
from test_youtube_delivery_state import load_uploader
from test_bridge_job_upload import load_bridge_module


class UploadQCFixture(unittest.TestCase):
    narration_target = 56

    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        case = claim_fixtures.ServerClaimFlowTest()
        case.setUp()
        self.server = case.server
        self.job = case.job(Path(self.tmp))
        self.media = self.job / "output_youtube.mp4"
        self.media.write_bytes(b"synthetic bytes, not qualified media")
        (self.job / "audio").mkdir()
        (self.job / "audio/section_0.mp3").write_bytes(b"synthetic bytes, not qualified speech")
        self.policy = {"preferred_domains": ["example.com"], "source_owners": {"example.com": "fixture-owner"},
                       "min_corroboration": 2, "required_network_policy": None}
        self.profile = {"research_policy": self.policy, "narration_words_per_second": self.server.effective_narration_wps(),
                        "critic_model": "fixture-model", "semantic_prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest(),
                        "audio_policy_id": "fixture-audio-v1", "media_policy_id": "fixture-media-v1", "duration_tolerance_seconds": 1}
        self.profile_patch = patch.dict(qc.QUALIFIED_PROFILES, {"fixture-only": self.profile}, clear=True)
        self.profile_patch.start()
        self.addCleanup(self.profile_patch.stop)
        atomic_write_json(self.job / "request.json", {"topic": "Synthetic", "duration_minutes": 1,
                          "target_duration_seconds": 60, "draft": False, "delivery_targets": []})
        sections, history = [{**claim_fixtures.sections()[0], "content_kind": "factual"}], []
        with patch("video_factory.section_normalization.narration_seconds", return_value=self.narration_target):
            for phase in ("normalization", "expansion", "polish"):
                sections = self.server._fit_sections_to_duration_budget(sections, 1, fit_history=history, phase=phase)
        self.script = {"title": "Synthetic", "claim_schema_version": 1, "claim_catalog": claim_fixtures.CATALOG, "sections": sections}
        self.props = deepcopy(self.script)
        self.prepared = {"schema_version": 1, "sections": [{"id": "s1", "text": sections[0]["text"]}]}
        self.seo = {"youtube_title": "Synthetic", "youtube_description": "Explanation", "youtube_tags": ["synthetic"]}
        self.fit = {"schema_version": 1, "fitter_version": FITTER_VERSION, "passes": history,
                    "target_narration_seconds": self.narration_target, "words_per_second": self.profile["narration_words_per_second"],
                    "final_digest": digest(narration_projection(sections))}
        for name, data in (("script.json", self.script), ("props.json", self.props), ("prepared_tts.json", self.prepared),
                           ("seo.json", self.seo), ("narration_fit.json", self.fit)):
            atomic_write_json(self.job / name, data)
        ledger = json.loads((self.job / "research.json").read_text())
        claims = validated_claims(ledger, **self.policy)[:8]
        fit_policy = narration_policy(sections, self.narration_target, self.profile["narration_words_per_second"], self.fit)
        fresh = build_final_text_report(self.script, self.prepared, claims, composition=self.props, seo=self.seo, narration_policy=fit_policy)
        packet = prepare_semantic_packet(self.script, self.prepared, claims, fresh, composition=self.props, seo=self.seo)
        self.review = {"schema_version": 1, "prompt_version": PROMPT_VERSION, "input_digest": fresh["input_digest"],
                       "packet_digest": packet["packet_digest"], "model": "fixture-model", "status": "reviewed",
                       "attempted": True, "reason": "fixture_only_not_live_calibration", "calibrated": False,
                       "response": semantic_fixtures.complete_response(packet)}
        self.review["attempt_id"] = digest({"packet_digest": packet["packet_digest"], "model": "fixture-model"})
        (self.job / "semantic_reviews").mkdir(mode=0o700)
        self.attempt = self.job / "semantic_reviews" / (self.review["attempt_id"] + ".json")
        for name, data in (("semantic_input.json", packet), ("semantic_review.json", self.review),
                           ("final_text_checks.json", attach_semantic_review(fresh, self.review))):
            atomic_write_json(self.job / name, data)
        atomic_write_json(self.attempt, self.review)
        audio_files = {"section_0.mp3": qc._read(self.job, "audio/section_0.mp3")[0]}
        audio = {"schema_version": 1, "policy_id": "fixture-audio-v1", "status": "pass", "speech_fidelity": "pass",
                 "voice_consistency": "pass", "files": audio_files,
                 "prepared_tts_sha256": qc._read(self.job, "prepared_tts.json")[0]["sha256"]}
        atomic_write_json(self.job / "audio_qc.json", audio)
        media = {"schema_version": 1, "policy_id": "fixture-media-v1", "status": "pass", "full_decode": True,
                 "quality_checks": "pass", "duration_seconds": 60, "files": {self.media.name: qc._read(self.job, self.media.name)[0]},
                 "props_sha256": qc._read(self.job, "props.json")[0]["sha256"],
                 "audio_qc_sha256": qc._read(self.job, "audio_qc.json")[0]["sha256"], "final_text_input_digest": fresh["input_digest"]}
        atomic_write_json(self.job / "media_qc.json", media)
        atomic_write_json(self.job / "status.json", {"status": "completed", "draft": False,
                          "job_id": self.job.name, "youtube_output_path": str(self.media), "seo": self.seo})
        atomic_write_json(self.job / "delivery.json", {"schema_version": 1, "youtube": {"status": "disabled"}})
        self.metadata = qc.metadata_for_seo(self.seo)
        self.record = self.write()
        self.assertEqual("pass", self.record["status"], self.record)

    def write(self):
        return qc.write_upload_qc(self.job, [self.media], self.metadata, self.policy, "fixture-only")

    def edit(self, name, change):
        path = self.job / name
        data = json.loads(path.read_text())
        change(data)
        atomic_write_json(path, data)


class EarlierVideoTest(UploadQCFixture):
    """Videos made while the ending was still given ten seconds."""
    narration_target = 50

    def test_the_length_rule_of_the_time_still_passes(self):
        self.assertTrue(qc.require_upload_qc(self.job, self.media, self.metadata)["binding_digest"])


class UploadQCGateTest(UploadQCFixture):
    def test_complete_synthetic_qualified_contract_passes_and_is_private(self):
        result = qc.require_upload_qc(self.job, self.media, self.metadata)
        self.assertEqual(self.record["binding_digest"], result["binding_digest"])
        self.assertEqual(0o600, (self.job / "upload_qc.json").stat().st_mode & 0o777)

    def test_no_real_profile_is_approved_and_job_flags_cannot_approve_one(self):
        with patch.dict(qc.QUALIFIED_PROFILES, {}, clear=True):
            with self.assertRaisesRegex(qc.UploadQCError, "qualification_not_approved"):
                qc.require_upload_qc(self.job, self.media, self.metadata)
            record = self.write()
            self.assertEqual("blocked", record["status"])
            self.assertFalse(record["upload_eligible"])

    def test_each_artifact_edit_invalidates_current_bindings(self):
        for name in qc.ARTIFACTS:
            path = self.job / name
            saved = path.read_bytes()
            with self.subTest(name=name):
                self.edit(name, lambda data: data.update(unreviewed_change=True))
                with self.assertRaisesRegex(qc.UploadQCError, "stale_artifact"):
                    qc.require_upload_qc(self.job, self.media, self.metadata)
            path.write_bytes(saved)

    def test_media_audio_metadata_and_alternate_output_cannot_borrow_approval(self):
        for path in (self.media, self.job / "audio/section_0.mp3"):
            saved = path.read_bytes()
            path.write_bytes(saved + b"changed")
            with self.subTest(path=path.name), self.assertRaises(qc.UploadQCError):
                qc.require_upload_qc(self.job, self.media, self.metadata)
            path.write_bytes(saved)
        changed = deepcopy(self.metadata)
        changed["snippet"]["title"] = "Unreviewed claim"
        with self.assertRaises(qc.UploadQCError):
            qc.require_upload_qc(self.job, self.media, changed)
        alternate = self.job / "other.mp4"
        alternate.write_bytes(self.media.read_bytes())
        with self.assertRaisesRegex(qc.UploadQCError, "selected_media_not_bound"):
            qc.require_upload_qc(self.job, alternate, self.metadata)

    def test_rebinding_edited_claims_or_metadata_does_not_make_checks_current(self):
        self.edit("seo.json", lambda data: data.update(youtube_title="99 percent faster"))
        self.metadata = qc.metadata_for_seo(json.loads((self.job / "seo.json").read_text()))
        self.assertEqual("blocked", self.write()["status"])
        with self.assertRaises(qc.UploadQCError):
            qc.require_upload_qc(self.job, self.media, self.metadata)

    def test_rebinding_invalid_source_spans_cannot_restore_research_verification(self):
        self.edit("research.json", lambda data: data["claims"][0]["supports"][0].update(excerpt="Fabricated excerpt."))
        record = self.write()
        self.assertEqual("blocked", record["status"])
        self.assertEqual("research_not_verified", record["reason"])

    def test_missing_corrupt_unknown_failed_and_not_run_records_are_blocked(self):
        path = self.job / "upload_qc.json"
        for status in ("unknown", "fail", "not_run", "blocked"):
            self.edit(path.name, lambda data: data.update(status=status, upload_eligible=True))
            with self.subTest(status=status), self.assertRaises(qc.UploadQCError):
                qc.require_upload_qc(self.job, self.media, self.metadata)
        path.write_text('{"status":"pass","status":"pass","upload_eligible":true}')
        with self.assertRaisesRegex(qc.UploadQCError, "duplicate_artifact_keys"):
            qc.require_upload_qc(self.job, self.media, self.metadata)
        path.unlink()
        with self.assertRaisesRegex(qc.UploadQCError, "qc_record_missing"):
            qc.require_upload_qc(self.job, self.media, self.metadata)

    def test_unqualified_or_incomplete_semantic_verdicts_cannot_be_rebound(self):
        self.review["response"]["surface_reviews"].pop()
        atomic_write_json(self.job / "semantic_review.json", self.review)
        atomic_write_json(self.attempt, self.review)
        self.assertEqual("blocked", self.write()["status"])

    def test_multi_batch_113_surface_semantic_review_verifies_complete_coverage(self):
        labels = [f"{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(42)]
        self.script["sections"][0]["key_points"] = [f"Boundary point {label}" for label in labels]
        self.props = deepcopy(self.script)
        seo_labels = [f"{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(20)]
        self.seo["youtube_tags"] = [f"tag-{lbl}" for lbl in seo_labels]
        self.seo["search_keywords"] = [f"keyword-{lbl}" for lbl in seo_labels]
        self.metadata = qc.metadata_for_seo(self.seo)
        for name, data in (("script.json", self.script), ("props.json", self.props), ("seo.json", self.seo)):
            atomic_write_json(self.job / name, data)
        ledger = json.loads((self.job / "research.json").read_text())
        claims = validated_claims(ledger, **self.policy)[:8]
        fit_policy = narration_policy(self.script["sections"], self.narration_target, self.profile["narration_words_per_second"], self.fit)
        fresh = build_final_text_report(self.script, self.prepared, claims, composition=self.props, seo=self.seo, narration_policy=fit_policy)
        self.assertGreaterEqual(len(fresh["surfaces"]), 113)
        semantic_input, batches = prepare_semantic_plan(self.script, self.prepared, claims, fresh, composition=self.props, seo=self.seo)
        self.assertEqual(2, len(batches))
        batch_responses = [semantic_fixtures.complete_response(pkt) for pkt in batches]
        from video_factory.stages.semantic import validate_semantic_plan_responses
        verdict, merged = validate_semantic_plan_responses(semantic_input, batches, batch_responses)
        self.assertEqual("reviewed", verdict)
        attempt_id = digest({"packet_digest": semantic_input["packet_digest"], "model": "fixture-model"})
        review = {"schema_version": 1, "prompt_version": PROMPT_VERSION, "input_digest": fresh["input_digest"],
                  "packet_digest": semantic_input["packet_digest"], "model": "fixture-model", "status": "reviewed",
                  "attempted": True, "reason": "fixture_only_batched", "calibrated": False,
                  "batch_count": 2, "batch_responses": batch_responses, "response": merged, "attempt_id": attempt_id}
        for name, data in (("semantic_input.json", semantic_input), ("semantic_review.json", review),
                           ("final_text_checks.json", attach_semantic_review(fresh, review))):
            atomic_write_json(self.job / name, data)
        atomic_write_json(self.job / "semantic_reviews" / f"{attempt_id}.json", review)
        self.edit("media_qc.json", lambda data: data.update(
            props_sha256=qc._read(self.job, "props.json")[0]["sha256"],
            final_text_input_digest=fresh["input_digest"],
        ))
        passed = self.write()
        self.assertEqual("pass", passed["status"], passed)
        res = qc.require_upload_qc(self.job, self.media, self.metadata)
        self.assertEqual(passed["binding_digest"], res["binding_digest"])

        # Dropping a surface review from batch 2 must fail closed even if merged response looks complete.
        tampered = deepcopy(review)
        tampered["batch_responses"][1]["surface_reviews"].pop()
        atomic_write_json(self.job / "semantic_review.json", tampered)
        atomic_write_json(self.job / "semantic_reviews" / f"{attempt_id}.json", tampered)
        blocked = self.write()
        self.assertEqual("blocked", blocked["status"])

    def test_unknown_audio_and_failed_media_evidence_cannot_be_rebound(self):
        self.edit("audio_qc.json", lambda data: data.update(speech_fidelity="not_run"))
        self.assertEqual("audio_qc_not_current_or_passed", self.write()["reason"])

    def test_failed_or_unknown_media_grade_cannot_be_rebound(self):
        for status in ("fail", "unknown", "not_run"):
            self.edit("media_qc.json", lambda data: data.update(status=status))
            with self.subTest(status=status):
                self.assertEqual("media_qc_not_current_or_passed", self.write()["reason"])

    def test_conflicting_request_units_or_draft_cannot_be_rebound(self):
        original = (self.job / "request.json").read_bytes()
        for change in ({"duration_minutes": 2}, {"draft": True}):
            self.edit("request.json", lambda data: data.update(change))
            with self.subTest(change=change):
                self.assertEqual("blocked", self.write()["status"])
            (self.job / "request.json").write_bytes(original)

    def test_short_length_bounds_follow_the_factory(self):
        original = (self.job / "request.json").read_bytes()
        for aspect, bound in (("9:16", True), ("16:9", False)):
            self.edit("request.json", lambda data: data.update(
                aspect_ratio=aspect, target_duration_seconds=45, duration_minutes=0.75))
            with self.subTest(aspect=aspect):
                self.assertEqual(not bound, self.write()["reason"] == "duration_target_not_bound")
            (self.job / "request.json").write_bytes(original)

    def test_media_grader_must_bind_current_render_and_audio_inputs(self):
        self.edit("media_qc.json", lambda data: data.update(props_sha256="0" * 64))
        self.assertEqual("render_inputs_not_bound_to_media_qc", self.write()["reason"])

    def test_profile_revocation_or_changed_policy_invalidates_existing_qc(self):
        with patch.dict(qc.QUALIFIED_PROFILES, {"fixture-only": {**self.profile, "critic_model": "different-model"}}):
            with self.assertRaises(qc.UploadQCError):
                qc.require_upload_qc(self.job, self.media, self.metadata)
        with patch.dict(qc.QUALIFIED_PROFILES, {"fixture-only": {**self.profile, "research_policy": {**self.policy, "min_corroboration": 3}}}):
            with self.assertRaises(qc.UploadQCError):
                qc.require_upload_qc(self.job, self.media, self.metadata)

    def test_draft_expired_incomplete_and_symlinked_inputs_are_refused(self):
        original = (self.job / "status.json").read_bytes()
        for change in ({"draft": True}, {"artifacts_expired": True}, {"status": "running"}):
            self.edit("status.json", lambda data: data.update(change))
            with self.subTest(change=change), self.assertRaises(qc.UploadQCError):
                qc.require_upload_qc(self.job, self.media, self.metadata)
            (self.job / "status.json").write_bytes(original)
        source = self.job / "seo.json"
        saved = source.read_bytes()
        other = self.job / "untrusted.json"
        other.write_bytes(saved)
        source.unlink()
        source.symlink_to(other)
        with self.assertRaisesRegex(qc.UploadQCError, "unsafe_artifact_path"):
            qc.require_upload_qc(self.job, self.media, self.metadata)


class UploadQCIntegrationTest(UploadQCFixture):
    def setUp(self):
        super().setUp()
        self.uploader = load_uploader()
        self.bridge = load_bridge_module("bridge_qc_integration")
        self.bridge.VIDEO_FACTORY_DATA_ROOT = str(self.job.parent)
        self.token = Mock(return_value="fixture-token")
        self.requests = []

    def request(self, url, **kwargs):
        self.requests.append((url, kwargs["method"]))
        if kwargs["method"] == "GET":
            return 200, {"items": [{"id": "fixture-channel"}]}, {}
        if kwargs["method"] == "POST":
            return 200, {}, {"location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=fixture"}
        return 200, {"id": "fixture-video"}, {}

    def upload(self, **kwargs):
        return self.uploader.upload_video(self.job, self.media, self.metadata, self.token, **kwargs)

    def test_actual_shared_gate_allows_only_the_complete_synthetic_contract(self):
        command, env = self.bridge._build_youtube_upload({"job_id": self.job.name})
        self.assertIn("--job-dir", command)
        with patch.object(self.uploader, "youtube_request", side_effect=self.request):
            self.assertEqual("fixture-video", self.upload()["video_id"])
        saved = json.loads((self.job / "delivery.json").read_text())["youtube"]
        self.assertEqual(self.record["binding_digest"], saved["qc_binding_digest"])
        self.assertEqual(digest(self.metadata), saved["metadata_sha256"])

    def test_bridge_direct_file_and_force_paths_cannot_bypass_failed_qc_before_network(self):
        self.edit("upload_qc.json", lambda data: data.update(status="unknown", upload_eligible=True))
        for body in ({"job_id": self.job.name}, {"file": str(self.media), "title": "Synthetic"}):
            with self.subTest(body=body), self.assertRaises(self.bridge.BridgeRequestError) as error:
                self.bridge._build_youtube_upload(body, access_token="fixture-never-forwarded")
            self.assertEqual(409, error.exception.status_code)
        for force in (False, True):
            with patch.object(self.uploader, "youtube_request") as remote, self.assertRaises(self.uploader.UploadError) as error:
                self.upload(force=force)
            self.assertEqual("blocked_qc", error.exception.state)
            remote.assert_not_called()
        self.token.assert_not_called()

    def test_changed_metadata_and_saved_session_without_metadata_binding_are_not_resumed(self):
        self.metadata["snippet"]["title"] = "Unreviewed override"
        with patch.object(self.uploader, "youtube_request") as remote, self.assertRaises(self.uploader.UploadError):
            self.upload()
        self.token.assert_not_called()
        remote.assert_not_called()
        self.metadata = qc.metadata_for_seo(self.seo)
        self.edit("delivery.json", lambda data: data.update(youtube={"status": "resumable", "session_uri":
            "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=old"}))
        with patch.object(self.uploader, "youtube_request") as remote, self.assertRaises(self.uploader.UploadError) as error:
            self.upload()
        self.assertEqual("needs_reconciliation", error.exception.state)
        remote.assert_not_called()

    def test_bridge_preflight_does_not_authorize_artifact_changes_before_cli_execution(self):
        self.bridge._build_youtube_upload({"job_id": self.job.name})
        self.edit("props.json", lambda data: data.update(title="Changed after bridge check"))
        with patch.object(self.uploader, "youtube_request") as remote, self.assertRaises(self.uploader.UploadError):
            self.upload()
        remote.assert_not_called()
        self.token.assert_not_called()

    def test_change_during_channel_lookup_stops_before_insert(self):
        def mutate(url, **kwargs):
            if kwargs["method"] == "GET":
                self.edit("seo.json", lambda data: data.update(youtube_title="Changed during OAuth/channel check"))
            return self.request(url, **kwargs)
        with patch.object(self.uploader, "youtube_request", side_effect=mutate), self.assertRaises(self.uploader.UploadError):
            self.upload()
        self.assertEqual(["GET"], [method for _, method in self.requests])

    def test_change_after_session_creation_stops_before_any_media_bytes(self):
        def mutate(url, **kwargs):
            if kwargs["method"] == "POST":
                self.media.write_bytes(b"changed after session creation")
            return self.request(url, **kwargs)
        with patch.object(self.uploader, "youtube_request", side_effect=mutate), self.assertRaises(self.uploader.UploadError):
            self.upload()
        self.assertEqual(["GET", "POST"], [method for _, method in self.requests])
        saved = json.loads((self.job / "delivery.json").read_text())["youtube"]
        self.assertTrue(saved["session_uri"])
        self.assertEqual("blocked_qc", saved["status"])

    def test_qualified_resume_preserves_session_and_stale_qc_stops_resume_before_token(self):
        def interrupted(url, **kwargs):
            if kwargs["method"] == "PUT":
                raise RuntimeError("fixture lost final response")
            return self.request(url, **kwargs)
        with patch.object(self.uploader, "youtube_request", side_effect=interrupted), self.assertRaises(self.uploader.UploadError):
            self.upload()
        self.requests.clear()
        self.token.reset_mock()
        saved = (self.job / "seo.json").read_bytes()
        self.edit("seo.json", lambda data: data.update(youtube_title="Unreviewed retry title"))
        with patch.object(self.uploader, "youtube_request") as remote, self.assertRaises(self.uploader.UploadError):
            self.upload()
        remote.assert_not_called()
        self.token.assert_not_called()
        (self.job / "seo.json").write_bytes(saved)
        with patch.object(self.uploader, "youtube_request", side_effect=self.request):
            self.assertEqual("fixture-video", self.upload()["video_id"])
        self.assertEqual(["GET", "PUT"], [method for _, method in self.requests])

    def test_existing_id_discovery_needs_neither_qc_nor_media_nor_network(self):
        self.edit("delivery.json", lambda data: data.update(youtube={"status": "uploaded", "video_id": "existing-video"}))
        self.media.unlink()
        (self.job / "upload_qc.json").unlink()
        self.edit("status.json", lambda data: data.update(artifacts_expired=True))
        command, _ = self.bridge._build_youtube_upload({"job_id": self.job.name})
        self.assertIn("--job-dir", command)
        with patch.object(self.uploader, "youtube_request") as remote:
            self.assertEqual("existing-video", self.upload()["video_id"])
        remote.assert_not_called()
        self.token.assert_not_called()

    def test_real_cli_direct_file_and_force_stop_before_missing_oauth_credentials(self):
        # Child process has the real empty qualification registry, not this
        # test-only profile patch. No amount of job-side flags enables a profile.
        result = subprocess.run([sys.executable, str(ROOT / "scripts/youtube-upload"), "--file", str(self.media),
                  "--job-dir", str(self.job), "--title", "Synthetic", "--force"], cwd=ROOT,
                  capture_output=True, text=True, timeout=15,
                  env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1", "YOUTUBE_UPLOAD_ALLOWED_DIRS": self.tmp})
        self.assertEqual(1, result.returncode)
        data = json.loads(result.stdout)
        self.assertEqual("blocked_qc", data["status"])
        self.assertNotIn("credentials", data["error"].lower())
        self.assertEqual(409, data["status_code"])

    def test_dry_run_is_planning_not_an_upload_approval(self):
        result = subprocess.run([sys.executable, str(ROOT / "scripts/youtube-upload"), "--file", str(self.media),
                  "--title", "Synthetic", "--dry-run"], cwd=ROOT, capture_output=True, text=True, timeout=15,
                  env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1", "YOUTUBE_UPLOAD_ALLOWED_DIRS": self.tmp})
        self.assertEqual(0, result.returncode, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual("dry_run", data["status"])
        self.assertFalse(data["upload_eligible"])
        self.assertEqual("blocked", data["qc"]["status"])

    def test_generation_can_complete_as_blocked_draft_without_upload_qualification(self):
        # Use a distinct ordinary draft job, not the synthetic qualified contract.
        case = claim_fixtures.ServerClaimFlowTest()
        case.setUp()
        server = case.server
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, patch.object(server, "audio_duration_seconds", return_value=3), \
             patch.object(server, "synthesize_speech") as tts:
            job = case.job(Path(tmp), {"title": "Synthetic", "claim_schema_version": 1,
                           "claim_catalog": claim_fixtures.CATALOG, "sections": claim_fixtures.sections()})
            (job / "audio").mkdir()
            (job / "audio/section_0.mp3").write_bytes(b"fixture cache, not qualified speech")

            def render(cmd, stage, **kwargs):
                (job / "output.mp4").write_bytes(b"fixture render, not qualified media")

            with patch.object(server, "run_command", side_effect=render):
                server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("completed", status["status"], status)
            self.assertEqual("blocked", status["upload_qc_status"])
            self.assertFalse(status["upload_eligible"])
            record = json.loads((job / "upload_qc.json").read_text())
            self.assertEqual("qualification_not_approved", record["reason"])
            self.assertEqual(0o600, (job / "upload_qc.json").stat().st_mode & 0o777)
            self.assertIn("output.mp4", record["bindings"]["media"])
            tts.assert_not_called()

    def test_host_gate_imports_no_api_or_provider_sdks(self):
        code = "import video_factory.upload_qc,sys; assert not any(n in sys.modules for n in ('openai','fastapi','pydantic')); print('stdlib gate only')"
        result = subprocess.run([sys.executable, "-S", "-c", code], capture_output=True, text=True, timeout=10,
                 env={"PATH": os.defpath, "PYTHONPATH": str(ROOT / "video-factory/app"), "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("stdlib gate only", result.stdout)


if __name__ == "__main__":
    unittest.main()
