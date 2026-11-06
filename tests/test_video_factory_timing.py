"""Offline, frame-exact compatibility timing (not word alignment)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module

FIXTURES = Path(__file__).parent / "fixtures" / "video_factory"


class CompositionTimingTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()
        self.fixture = json.loads((FIXTURES / "baseline_script.json").read_text())

    def test_fractional_sections_round_individually_like_remotion(self):
        timing = self.server.build_composition_timing(self.fixture["sections"])
        # JS Math.round: 3.017s -> 91f, 3.05s -> 92f, 3.083s -> 92f.
        self.assertEqual([90, 198, 307], [s["start_frame"] for s in timing["sections"]])
        self.assertEqual([97, 205, 314], [s["audio_start_frame"] for s in timing["sections"]])
        self.assertEqual(566, timing["total_duration_frames"])

    def test_many_sections_do_not_accumulate_float_padding_drift(self):
        sections = [{"text": "A section.", "duration_seconds": 3.05}] * 100
        timing = self.server.build_composition_timing(sections)
        self.assertEqual(90 + 100 * (92 + 7 + 10) + 150, timing["total_duration_frames"])
        self.assertEqual(90 + 99 * 109, timing["sections"][-1]["start_frame"])

    def test_empty_sections_are_filtered_like_the_composition(self):
        sections = [self.fixture["sections"][0], {"text": " ", "duration_seconds": 30}, self.fixture["sections"][1]]
        timing = self.server.build_composition_timing(sections)
        self.assertEqual(2, len(timing["sections"]))
        self.assertEqual(198, timing["sections"][1]["start_frame"])

    def test_no_sections_matches_the_remotion_fallback(self):
        timing = self.server.build_composition_timing([])
        self.assertEqual(90 + 180 + 17 + 150, timing["total_duration_frames"])

    def test_subtitles_are_readable_estimated_and_bounded_by_speech(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.server.generate_subtitles(self.fixture["sections"], Path(tmp))
            metadata = json.loads((Path(tmp) / "subtitles.json").read_text())
            self.assertEqual("estimated", metadata["timing"])
            self.assertTrue(metadata["reading_speed_exceeded"])
            self.assertIn("00:00:03,233", path.read_text())
            cues = metadata["cues"]
            self.assertGreater(len(cues), 3)
            previous_end = 0
            for cue in cues:
                self.assertGreater(cue["end_seconds"], cue["start_seconds"])
                self.assertGreaterEqual(cue["start_seconds"], previous_end)
                self.assertLessEqual(len(cue["text"].splitlines()), 2)
                self.assertTrue(all(len(line) <= 42 for line in cue["text"].splitlines()))
                previous_end = cue["end_seconds"]
            self.assertLessEqual(cues[-1]["end_seconds"], 314 / 30 + 2.95 + 0.001)

    def test_caption_chunks_respect_six_second_target_for_slow_speech(self):
        sections = [{"text": "A short phrase, followed by another short phrase.", "duration_seconds": 30}]
        with tempfile.TemporaryDirectory() as tmp:
            self.server.generate_subtitles(sections, Path(tmp))
            cues = json.loads((Path(tmp) / "subtitles.json").read_text())["cues"]
            self.assertTrue(all(c["end_seconds"] - c["start_seconds"] <= 6.001 for c in cues))

    def test_srt_time_rounds_milliseconds_with_carry(self):
        self.assertEqual("00:01:00,000", self.server._format_srt_time(59.9996))

    def test_short_videos_do_not_emit_ineligible_chapters(self):
        seo = self.server._build_seo_metadata(self.fixture, "fixture", 1)
        self.assertEqual([], seo["chapters"])
        self.assertNotIn("\nChapters\n", seo["youtube_description"])

    def test_chapters_use_frame_boundaries_and_merge_short_intro(self):
        sections = [dict(s, duration_seconds=20.05) for s in self.fixture["sections"]]
        seo = self.server._build_seo_metadata({"sections": sections}, "fixture", 2)
        self.assertEqual(["00:00 Inspect the command", "00:23 Follow the artifact", "00:44 Read the evidence card"], seo["chapters"])
        self.assertNotIn("00:03", "\n".join(seo["chapters"]))

    def test_short_final_chapter_is_coalesced(self):
        sections = [{"text": "Fixture.", "section_title": str(i), "duration_seconds": d} for i, d in enumerate((20, 20, 20, 3))]
        seo = self.server._build_seo_metadata({"sections": sections}, "fixture", 2)
        self.assertEqual(3, len(seo["chapters"]))
        self.assertFalse(any(chapter.endswith(" 3") for chapter in seo["chapters"]))

    def test_measured_speech_duration_is_preserved_separately(self):
        section = self.server._build_composition_section_payload(
            self.fixture["sections"][0], job_id="job_fixture", section_index=0,
            duration=3.1, cursor=0, measured_duration=2.85,
        )
        self.assertEqual(2.85, section["audio_duration_seconds"])
        self.assertEqual(3.1, section["duration_seconds"])

    def test_cached_pipeline_uses_exact_frame_range_and_skips_telegram(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job_12345678"
            job.mkdir()
            (job / "audio").mkdir()
            (job / "script.json").write_text(json.dumps(self.fixture))
            (job / "request.json").write_text(json.dumps({"topic": "Fixture", "duration_minutes": 1, "draft": True, "delivery_targets": ["youtube"]}))
            for index in range(3):
                (job / "audio" / f"section_{index}.mp3").write_bytes(b"cached-test-audio")
            self.server.DATA_DIR = Path(tmp)
            self.server.REMOTION_DIR = Path(tmp) / "remotion"
            self.server.REMOTION_DIR.mkdir()
            calls = []

            def render(cmd, stage, **kwargs):
                self.assertEqual("render", stage)
                calls.append(cmd)
                (job / "output.mp4").write_bytes(b"render-stub-only")

            with patch.object(self.server, "audio_duration_seconds", side_effect=[2.85, 2.9, 2.95]), \
                 patch.object(self.server, "run_command", side_effect=render), \
                 patch.object(self.server, "TELEGRAM_MAX_SIZE", 1), \
                 patch.object(self.server, "compress_video") as compress, \
                 patch.object(self.server, "synthesize_speech") as synthesize:
                self.server.run_pipeline(job.name, job, "Fixture", 1, "")
                compress.assert_not_called()
                synthesize.assert_not_called()
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("completed", status["status"], status)
            self.assertEqual("estimated", status["subtitle_timing"])
            self.assertEqual(566, status["total_duration_frames"])
            self.assertEqual(566 / 30, status["total_duration_seconds"])
            props = json.loads((job / "props.json").read_text())
            self.assertEqual(566, props["total_duration_frames"])
            self.assertEqual(566 / 30, props["total_duration_seconds"])
            self.assertEqual("0-565", calls[0][calls[0].index("--frames") + 1])
            self.assertEqual("legacy_untracked", status["claim_linkage"])

    def test_overlong_pipeline_fails_instead_of_truncating_outro(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job_12345678"
            job.mkdir()
            (job / "audio").mkdir()
            (job / "script.json").write_text(json.dumps(self.fixture))
            (job / "request.json").write_text('{"draft": true}')
            for index in range(3):
                (job / "audio" / f"section_{index}.mp3").write_bytes(b"cached-test-audio")
            self.server.REMOTION_DIR = Path(tmp) / "remotion"
            self.server.REMOTION_DIR.mkdir()
            with patch.object(self.server, "audio_duration_seconds", return_value=3), \
                 patch.object(self.server, "MAX_RENDER_SECONDS", 1), \
                 patch.object(self.server, "run_command") as render:
                self.server.run_pipeline(job.name, job, "Fixture", 1, "")
                render.assert_not_called()
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("failed", status["status"])
            self.assertIn("refusing to truncate", status["error"])


if __name__ == "__main__":
    unittest.main()
