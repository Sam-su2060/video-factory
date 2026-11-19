"""Tests for opt-in stdlib-only QC assessment assembly."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.state import atomic_write_json, digest, job_lock  # noqa: E402
from video_factory.stages.qc_assessment import QCAssessmentError, assess_job_qc  # noqa: E402
from video_factory import upload_qc  # noqa: E402


CLI = ROOT / "scripts" / "assess_job_qc.py"


class QCAssessmentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.job = Path(self.tmp) / "job_12abcdef"
        self.job.mkdir(mode=0o700)
        (self.job / "audio").mkdir(mode=0o700)
        (self.job / "audio/section_0.mp3").write_bytes(b"mp3-bytes-0")
        (self.job / "output.mp4").write_bytes(b"mp4-bytes-master")
        (self.job / "output_youtube.mp4").write_bytes(b"mp4-bytes-youtube")

        atomic_write_json(self.job / "status.json", {"status": "completed", "artifacts_expired": False})
        atomic_write_json(self.job / "script.json", {"sections": [{"id": "s0"}]})
        atomic_write_json(self.job / "prepared_tts.json", {"sections": [{"id": "s0", "text": "Hello"}]})
        atomic_write_json(self.job / "speech_provenance.json", {"voice_consistent": True, "provenance_status": "byte_bound"})
        atomic_write_json(self.job / "mix_diagnostics.json", {"diagnostic_status": "pass"})
        atomic_write_json(self.job / "media_verification.json", {"status": "pass", "full_decode": True, "duration_seconds": 60.0})
        atomic_write_json(self.job / "quality.json", {"diagnostic_status": "pass"})
        atomic_write_json(self.job / "props.json", {"title": "Test", "sections": []})
        atomic_write_json(self.job / "final_text_checks.json", {"input_digest": "a" * 64})
        atomic_write_json(self.job / "timeline.json", {"total_duration_seconds": 60.0})

    def test_dry_run_does_not_write_and_stays_truthfully_unknown(self):
        result = assess_job_qc(self.job, write=False)
        self.assertTrue(result["ok"])
        self.assertFalse(result["written"])
        self.assertFalse((self.job / "audio_qc.json").exists())
        self.assertFalse((self.job / "media_qc.json").exists())
        self.assertEqual("unknown", result["audio_qc"]["status"])
        self.assertEqual("not_run", result["audio_qc"]["speech_fidelity"])
        self.assertEqual("pass", result["audio_qc"]["voice_consistency"])
        self.assertFalse(result["audio_qc"]["upload_eligible"])
        self.assertEqual("unknown", result["media_qc"]["status"])
        self.assertEqual("unknown", result["media_qc"]["quality_checks"])
        self.assertTrue(result["media_qc"]["full_decode"])
        self.assertFalse(result["media_qc"]["upload_eligible"])

    def test_write_mode_writes_0600_files_matching_upload_qc_hashes(self):
        result = assess_job_qc(self.job, policy_id="local-check-v1", write=True)
        self.assertTrue(result["written"])
        audio_path = self.job / "audio_qc.json"
        media_path = self.job / "media_qc.json"
        self.assertEqual(0o600, audio_path.stat().st_mode & 0o777)
        self.assertEqual(0o600, media_path.stat().st_mode & 0o777)

        audio_saved = json.loads(audio_path.read_text(encoding="utf-8"))
        media_saved = json.loads(media_path.read_text(encoding="utf-8"))
        self.assertEqual(result["audio_qc"], audio_saved)
        self.assertEqual(result["media_qc"], media_saved)
        self.assertEqual(
            hashlib.sha256(audio_path.read_bytes()).hexdigest(),
            media_saved["audio_qc_sha256"],
        )
        # Verify structural compatibility with upload_qc bindings.
        self.assertEqual(
            hashlib.sha256((self.job / "prepared_tts.json").read_bytes()).hexdigest(),
            audio_saved["prepared_tts_sha256"],
        )
        self.assertEqual(
            hashlib.sha256((self.job / "props.json").read_bytes()).hexdigest(),
            media_saved["props_sha256"],
        )
        self.assertEqual(
            set(media_saved["files"]),
            {"output.mp4", "output_youtube.mp4"},
        )
        self.assertEqual({}, upload_qc.QUALIFIED_PROFILES)

    def test_failures_propagate_to_fail_status(self):
        atomic_write_json(self.job / "mix_diagnostics.json", {"diagnostic_status": "fail"})
        result = assess_job_qc(self.job, write=False)
        self.assertEqual("fail", result["audio_qc"]["status"])
        self.assertEqual("fail", result["media_qc"]["status"])

    def test_refuses_active_expired_busy_and_symlink_jobs(self):
        atomic_write_json(self.job / "status.json", {"status": "running"})
        with self.assertRaisesRegex(QCAssessmentError, "job_active"):
            assess_job_qc(self.job)

        atomic_write_json(self.job / "status.json", {"status": "completed", "artifacts_expired": True})
        with self.assertRaisesRegex(QCAssessmentError, "job_artifacts_expired"):
            assess_job_qc(self.job)

        atomic_write_json(self.job / "status.json", {"status": "completed", "artifacts_expired": False})
        with job_lock(self.job):
            with self.assertRaisesRegex(QCAssessmentError, "qc_job_busy"):
                assess_job_qc(self.job)

        link_dir = Path(self.tmp) / "job_link"
        link_dir.symlink_to(self.job)
        with self.assertRaisesRegex(QCAssessmentError, "unsafe_job_path"):
            assess_job_qc(link_dir)

    def test_cli_runs_stdlib_only_under_python_S(self):
        proc = subprocess.run(
            [sys.executable, "-S", str(CLI), "--job-dir", str(self.job)],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["written"])
        self.assertFalse((self.job / "audio_qc.json").exists())


if __name__ == "__main__":
    unittest.main()
