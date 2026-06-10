import os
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


if __name__ == "__main__":
    unittest.main()
