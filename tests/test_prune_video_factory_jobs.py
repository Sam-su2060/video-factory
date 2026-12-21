import os
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import importlib.util

ROOT = Path(__file__).resolve().parents[1]


def _load_prune_module():
    spec = importlib.util.spec_from_file_location(
        "prune_video_factory_jobs_under_test",
        ROOT / "scripts" / "prune_video_factory_jobs.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _touch(path: Path, content: str = ""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def _age_directory(path: Path, days: float):
    ts = time.time() - days * 86400
    for child in path.rglob("*"):
        if not child.is_symlink():
            os.utime(child, (ts, ts))
    os.utime(path, (ts, ts))


class PruneJobArtifactsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data_dir = Path(self.tmp) / "data"
        self.data_dir.mkdir()
        self.mod = _load_prune_module()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_job(self, name: str, age_days: float = 30, with_artifacts: bool = True):
        job_dir = self.data_dir / name
        job_dir.mkdir()
        _touch(job_dir / "status.json", '{"status":"completed"}')
        _touch(job_dir / "seo.json", '{"title":"test"}')
        _touch(job_dir / "subtitles.srt", "subtitle data")
        _touch(job_dir / "script.json", "{}")
        _touch(job_dir / "request.json", "{}")
        if with_artifacts:
            _touch(job_dir / "output.mp4")
            _touch(job_dir / "output_compressed.mp4")
            _touch(job_dir / "output_youtube.mp4")
            _touch(job_dir / "thumbnail.png")
            _touch(job_dir / "ffmpeg2pass-0.log")
            _touch(job_dir / "ffmpeg2pass-0.log.mbtree")
            audio_dir = job_dir / "audio"
            audio_dir.mkdir()
            _touch(audio_dir / "section_0.mp3")
            _touch(audio_dir / "section_1.mp3")
            diagrams_dir = job_dir / "diagrams"
            diagrams_dir.mkdir()
            _touch(diagrams_dir / "diagram_0.svg")
        _age_directory(job_dir, age_days)
        return job_dir

    def _set_review(self, job, review):
        status = json.loads((job / "status.json").read_text())
        _touch(job / "status.json", json.dumps({**status, "delivery_review": review}))
        _age_directory(job, 30)

    def test_needs_review_jobs_age_out_like_ready_ones(self):
        old = self._make_job("job_abc12345")
        young = self._make_job("job_abc12346")
        self._set_review(old, {"version": 1, "state": "needs_review", "reasons": []})
        self._set_review(young, {"version": 1, "state": "needs_review", "reasons": []})
        _age_directory(old, 31)
        _age_directory(young, 29)
        result = self.mod.prune_jobs(self.data_dir, max_age_days=30, dry_run=False)
        self.assertEqual(1, result["jobs_pruned"])
        self.assertEqual([{"job_id": young.name, "reason": "recent"}], result["skipped"])
        self.assertFalse((old / "output.mp4").exists())
        self.assertTrue((young / "output.mp4").exists())

    def test_default_retention_is_thirty_days(self):
        self._make_job("job_abc12345", age_days=29)
        self.assertEqual(0, self.mod.prune_jobs(self.data_dir, dry_run=True)["jobs_pruned"])
        self._make_job("job_abc12346", age_days=31)
        self.assertEqual(1, self.mod.prune_jobs(self.data_dir, dry_run=True)["jobs_pruned"])

    def test_ready_and_legacy_jobs_follow_age_and_malformed_reviews_are_held(self):
        ready, legacy, odd = (self._make_job(name) for name in ("job_aaaa0001", "job_aaaa0002", "job_aaaa0003"))
        self._set_review(ready, {"version": 1, "state": "ready"})
        self._set_review(odd, "needs_review")
        result = self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=True)
        self.assertEqual(2, result["jobs_pruned"])
        self.assertEqual([{"job_id": odd.name, "reason": "unknown_review"}], result["skipped"])

    def test_dry_run_does_not_delete_anything(self):
        job = self._make_job("job_abc12345", age_days=30)
        result = self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=True)
        self.assertGreater(result["files_to_delete"], 0)
        self.assertTrue((job / "output.mp4").exists())
        self.assertTrue((job / "audio" / "section_0.mp3").exists())

    def test_execute_deletes_mp4_mp3_and_frame_artifacts_from_old_jobs(self):
        job = self._make_job("job_abc12345", age_days=30)
        self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=False)
        self.assertFalse((job / "output.mp4").exists())
        self.assertFalse((job / "output_compressed.mp4").exists())
        self.assertFalse((job / "output_youtube.mp4").exists())
        self.assertFalse((job / "thumbnail.png").exists())
        self.assertFalse((job / "ffmpeg2pass-0.log").exists())
        self.assertFalse((job / "ffmpeg2pass-0.log.mbtree").exists())
        self.assertFalse((job / "audio" / "section_0.mp3").exists())
        self.assertFalse((job / "audio" / "section_1.mp3").exists())
        self.assertFalse((job / "diagrams" / "diagram_0.svg").exists())

    def test_always_keeps_status_seo_subtitles(self):
        job = self._make_job("job_abc12345", age_days=30)
        self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=False)
        self.assertTrue((job / "status.json").exists())
        self.assertTrue((job / "seo.json").exists())
        self.assertTrue((job / "subtitles.srt").exists())

    def test_keeps_metadata_json_files(self):
        job = self._make_job("job_abc12345", age_days=30)
        self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=False)
        self.assertTrue((job / "script.json").exists())
        self.assertTrue((job / "request.json").exists())

    def test_never_touches_recent_jobs(self):
        job = self._make_job("job_recent01", age_days=5)
        self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=False)
        self.assertTrue((job / "output.mp4").exists())
        self.assertTrue((job / "audio" / "section_0.mp3").exists())
        self.assertTrue((job / "thumbnail.png").exists())

    def test_never_touches_non_job_paths(self):
        other = self.data_dir / "some_other_dir"
        other.mkdir()
        _touch(other / "output.mp4")
        _touch(other / "important.txt")
        self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=False)
        self.assertTrue((other / "output.mp4").exists())
        self.assertTrue((other / "important.txt").exists())

    def test_custom_max_age_days(self):
        job = self._make_job("job_custom0001", age_days=3)
        self.mod.prune_jobs(self.data_dir, max_age_days=2, dry_run=False)
        self.assertFalse((job / "output.mp4").exists())

    def test_returns_summary_counts(self):
        self._make_job("job_sum00001", age_days=30)
        self._make_job("job_sum00002", age_days=30)
        result = self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=False)
        self.assertIn("files_deleted", result)
        self.assertIn("jobs_pruned", result)
        self.assertEqual(result["jobs_pruned"], 2)
        self.assertGreater(result["files_deleted"], 0)

    def test_empty_audio_dir_removed(self):
        job = self._make_job("job_emptydir1", age_days=30)
        self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=False)
        self.assertFalse((job / "audio").exists())

    def test_empty_diagrams_dir_removed(self):
        job = self._make_job("job_emptydir2", age_days=30)
        self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=False)
        self.assertFalse((job / "diagrams").exists())

    def test_boundary_age_just_under_threshold(self):
        job = self._make_job("job_boundary1", age_days=13.99)
        self.mod.prune_jobs(self.data_dir, max_age_days=14, dry_run=False)
        self.assertTrue((job / "output.mp4").exists())

    def test_active_and_pinned_jobs_are_protected(self):
        for name, status in (("job_active", {"status": "running"}), ("job_queued", {"status": "queued"}),
                             ("job_pinned", {"status": "completed", "pinned": True})):
            job = self._make_job(name)
            (job / "status.json").write_text(json.dumps(status))
            _age_directory(job, 30)
        self.mod.prune_jobs(self.data_dir, dry_run=False)
        self.assertTrue(all((job / "output.mp4").exists() for job in self.data_dir.glob("job_*")))

    def test_keep_marker_and_pending_review_are_protected(self):
        pin = self._make_job("job_keep")
        (pin / ".keep").touch()
        review = self._make_job("job_review")
        (review / "delivery.json").write_text('{"youtube":{"status":"uploaded","review_state":"awaiting_review"}}')
        for job in (pin, review):
            _age_directory(job, 30)
        result = self.mod.prune_jobs(self.data_dir, dry_run=False)
        self.assertEqual(0, result["files_deleted"])

    def test_corrupt_status_is_never_assumed_completed(self):
        job = self._make_job("job_corrupt")
        (job / "status.json").write_text("invalid")
        _age_directory(job, 30)
        result = self.mod.prune_jobs(self.data_dir, dry_run=False)
        self.assertEqual(0, result["files_deleted"])

    def test_symlink_artifacts_do_not_escape_job_storage(self):
        job = self._make_job("job_links")
        outside = self.data_dir / "outside.mp4"
        outside.write_bytes(b"do not delete")
        (job / "linked.mp4").symlink_to(outside)
        _age_directory(job, 30)
        self.mod.prune_jobs(self.data_dir, dry_run=False)
        self.assertTrue(outside.exists())
        self.assertTrue((job / "output.mp4").exists())

    def test_dry_run_reports_exact_bytes_and_does_not_create_lock_files(self):
        job = self._make_job("job_bytes")
        (job / "output.mp4").write_bytes(b"1234567")
        _age_directory(job, 30)
        before = {str(p): p.read_bytes() for p in job.rglob("*") if p.is_file()}
        result = self.mod.prune_jobs(self.data_dir)
        self.assertEqual(7, result["bytes_to_delete"])
        self.assertEqual(0, result["bytes_deleted"])
        self.assertFalse((self.data_dir / ".locks").exists())
        self.assertEqual(before, {str(p): p.read_bytes() for p in job.rglob("*") if p.is_file()})

    def test_expiration_is_recorded_and_metadata_preserved(self):
        job = self._make_job("job_expire")
        (job / "output.mp4").write_bytes(b"1234567")
        _age_directory(job, 30)
        result = self.mod.prune_jobs(self.data_dir, dry_run=False)
        self.assertEqual(7, result["bytes_deleted"])
        state = json.loads((job / "status.json").read_text())
        self.assertTrue(state["artifacts_expired"])
        self.assertIsNone(state["output_path"])

    def test_recent_status_update_protects_old_directory(self):
        job = self._make_job("job_recent_status")
        os.utime(job / "status.json", None)
        self.mod.prune_jobs(self.data_dir, dry_run=False)
        self.assertTrue((job / "output.mp4").exists())

    def test_resumable_and_uncertain_uploads_are_protected(self):
        for index, status in enumerate(("initializing", "uploading", "resumable", "needs_reconciliation")):
            job = self._make_job(f"job_upload_{index}")
            (job / "delivery.json").write_text(json.dumps({"youtube": {"status": status}}))
            _age_directory(job, 30)
        result = self.mod.prune_jobs(self.data_dir, dry_run=False)
        self.assertEqual(0, result["files_deleted"])

    def test_corrupt_delivery_state_is_protected(self):
        job = self._make_job("job_bad_delivery")
        (job / "delivery.json").write_text("bad JSON")
        _age_directory(job, 30)
        result = self.mod.prune_jobs(self.data_dir, dry_run=False)
        self.assertEqual(0, result["files_deleted"])
        self.assertTrue(result["errors"])

    def test_unknown_or_malformed_delivery_states_are_protected(self):
        for index, youtube in enumerate(({"status": "unknown-state"}, {"status": []},
                                         {"status": "uploaded", "review_state": "unknown-state"},
                                         {"status": "pending", "session_uri": "fixture-session"})):
            job = self._make_job(f"job_unknown_{index}")
            (job / "delivery.json").write_text(json.dumps({"youtube": youtube}))
            _age_directory(job, 30)
        result = self.mod.prune_jobs(self.data_dir, dry_run=False)
        self.assertEqual(0, result["files_deleted"])
        self.assertEqual(4, len(result["skipped"]))

    def test_cli_dry_run_lists_protection_reasons(self):
        job = self._make_job("job_pinned_cli")
        (job / ".keep").touch()
        result = subprocess.run([sys.executable, str(ROOT / "scripts/prune_video_factory_jobs.py"),
                                 "--data-dir", str(self.data_dir)], capture_output=True, text=True, timeout=10)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("job_pinned_cli", result.stdout)
        self.assertIn("pinned", result.stdout)
        self.assertFalse((self.data_dir / ".locks").exists())


if __name__ == "__main__":
    unittest.main()
