"""Offline, frame-exact compatibility timing (not word alignment)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-factory/app"))
from test_video_style_server import load_server_module
from video_factory.providers.tts import aggregate_character_alignment, prepare_spoken_section
from video_factory.stages.timeline import (
    END_FRAME_CONVENTION,
    ROUNDING_RULE,
    SAMPLE_RATE_HZ,
    SAMPLES_PER_FRAME,
    TIMELINE_SCHEMA_VERSION,
    TIMELINE_VERSION,
    TimelineContractError,
    boundary_seconds_to_frame,
    build_timeline,
    build_timing_transform,
    frames_to_samples,
    frames_to_seconds,
    resolve_processed_word_alignment,
    samples_to_seconds,
    seconds_to_frames,
    seconds_to_samples,
    timeline_chapters,
    timeline_subtitles,
    validate_timeline,
)

FIXTURES = Path(__file__).parent / "fixtures" / "video_factory"


class CompositionTimingTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()
        self.fixture = json.loads((FIXTURES / "baseline_script.json").read_text())

    def test_compact_outro_changes_only_the_automatic_hold(self):
        sections = self.fixture["sections"]
        original = build_timeline(sections)
        compact = build_timeline(sections, compact_outro=True)
        self.assertEqual(compact["sections"], original["sections"])
        self.assertEqual(compact["outro"]["duration_frames"], 30)
        self.assertEqual(compact["total_duration_frames"], original["total_duration_frames"] - 120)
        self.assertEqual(compact["outro"]["start_frame"], original["outro"]["start_frame"])
        self.assertEqual(compact["outro"]["end_sample"], compact["total_duration_samples"])
        compact["outro"].pop("compact")
        with self.assertRaises(TimelineContractError):
            validate_timeline(compact)
        validate_timeline(original)

    def test_fractional_sections_round_individually_like_remotion(self):
        timing = self.server.build_composition_timing(self.fixture["sections"])
        # JS Math.round: 3.017s -> 91f, 3.05s -> 92f, 3.083s -> 92f.
        self.assertEqual([15, 123, 232], [s["start_frame"] for s in timing["sections"]])
        self.assertEqual([22, 130, 239], [s["audio_start_frame"] for s in timing["sections"]])
        self.assertEqual(491, timing["total_duration_frames"])

    def test_many_sections_do_not_accumulate_float_padding_drift(self):
        sections = [{"text": "A section.", "duration_seconds": 3.05}] * 100
        timing = self.server.build_composition_timing(sections)
        self.assertEqual(15 + 100 * (92 + 7 + 10) + 150, timing["total_duration_frames"])
        self.assertEqual(15 + 99 * 109, timing["sections"][-1]["start_frame"])

    def test_empty_sections_are_filtered_like_the_composition(self):
        sections = [self.fixture["sections"][0], {"text": " ", "duration_seconds": 30}, self.fixture["sections"][1]]
        timing = self.server.build_composition_timing(sections)
        self.assertEqual(2, len(timing["sections"]))
        self.assertEqual(123, timing["sections"][1]["start_frame"])

    def test_no_sections_matches_the_remotion_fallback(self):
        timing = self.server.build_composition_timing([])
        self.assertEqual(15 + 180 + 17 + 150, timing["total_duration_frames"])

    def test_subtitles_are_readable_estimated_and_bounded_by_speech(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.server.generate_subtitles(self.fixture["sections"], Path(tmp))
            metadata = json.loads((Path(tmp) / "subtitles.json").read_text())
            self.assertEqual("estimated", metadata["timing"])
            self.assertTrue(metadata["reading_speed_exceeded"])
            self.assertIn("00:00:00,733", path.read_text())
            cues = metadata["cues"]
            self.assertGreater(len(cues), 3)
            previous_end = 0
            for cue in cues:
                self.assertGreater(cue["end_seconds"], cue["start_seconds"])
                self.assertGreaterEqual(cue["start_seconds"], previous_end)
                self.assertLessEqual(len(cue["text"].splitlines()), 2)
                self.assertTrue(all(len(line) <= 42 for line in cue["text"].splitlines()))
                previous_end = cue["end_seconds"]
            self.assertLessEqual(cues[-1]["end_seconds"], 239 / 30 + 2.95 + 0.001)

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
        self.assertEqual(["00:00 Inspect the command", "00:21 Follow the artifact", "00:41 Read the evidence card"], seo["chapters"])
        self.assertNotIn("00:00.5", "\n".join(seo["chapters"]))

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
            (job / "request.json").write_text(json.dumps({"topic": "Fixture", "duration_minutes": 1, "draft": True, "delivery_targets": ["youtube"], "captions_enabled": True}))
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
                 patch.object(self.server, "timeline_subtitles", wraps=timeline_subtitles) as subtitles, \
                 patch.object(self.server, "compress_video") as compress, \
                 patch.object(self.server, "synthesize_speech") as synthesize:
                self.server.run_pipeline(job.name, job, "Fixture", 1, "")
                compress.assert_not_called()
                synthesize.assert_not_called()
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("completed", status["status"], status)
            subtitles.assert_called_once()
            self.assertEqual(json.loads((job / "subtitles.json").read_text())["cues"],
                             json.loads((job / "props.json").read_text())["caption_cues"])
            self.assertEqual("estimated", status["subtitle_timing"])
            self.assertEqual(491, status["total_duration_frames"])
            self.assertEqual(491 / 30, status["total_duration_seconds"])
            props = json.loads((job / "props.json").read_text())
            self.assertEqual(491, props["total_duration_frames"])
            self.assertEqual(491 / 30, props["total_duration_seconds"])
            self.assertEqual("0-490", calls[0][calls[0].index("--frames") + 1])
            self.assertEqual("legacy_untracked", status["claim_linkage"])
            self.assertEqual(TIMELINE_VERSION, status["timeline_version"])
            self.assertEqual("estimated", status["timeline_timing_mode"])
            timeline = json.loads((job / "timeline.json").read_text())
            self.assertEqual(491, timeline["total_duration_frames"])
            self.assertEqual("0-490", timeline["render_frame_range"])
            self.assertEqual(END_FRAME_CONVENTION, timeline["end_frame_convention"])
            self.assertEqual(ROUNDING_RULE, timeline["rounding_rule"])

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

    def test_authoritative_timeline_enforces_exclusive_end_frames_sample_conversions_and_beat_anchors(self):
        timeline = build_timeline(self.fixture["sections"], prepare_fn=self.server._prepare_tts_text)
        self.assertEqual(TIMELINE_SCHEMA_VERSION, timeline["schema_version"])
        self.assertEqual(TIMELINE_VERSION, timeline["timeline_version"])
        self.assertEqual(SAMPLE_RATE_HZ, timeline["sample_rate_hz"])
        self.assertEqual(SAMPLES_PER_FRAME, timeline["samples_per_frame"])
        self.assertEqual(491, timeline["total_duration_frames"])
        self.assertEqual(491 * 1600, timeline["total_duration_samples"])
        self.assertEqual(0, timeline["intro"]["start_frame"])
        self.assertEqual(15, timeline["intro"]["end_frame"])

        cursor = timeline["intro"]["end_frame"]
        for entry in timeline["sections"]:
            self.assertEqual(cursor, entry["start_frame"])
            self.assertEqual(cursor + 7, entry["audio_start_frame"])
            self.assertEqual(entry["audio_end_frame"] + 10, entry["end_frame"])
            self.assertEqual(frames_to_samples(entry["start_frame"]), entry["start_sample"])
            self.assertEqual(frames_to_samples(entry["end_frame"]), entry["end_sample"])
            self.assertEqual(entry["start_frame"], entry["beat_anchors"][0]["start_frame"])
            self.assertEqual(entry["end_frame"], entry["beat_anchors"][-1]["end_frame"])
            cursor = entry["end_frame"]
        self.assertEqual(cursor, timeline["outro"]["start_frame"])
        self.assertEqual(491, timeline["outro"]["end_frame"])
        self.assertEqual(91, seconds_to_frames(3.017))
        self.assertEqual(0, boundary_seconds_to_frame(0.0))
        self.assertEqual(48000, seconds_to_samples(1.0))
        self.assertEqual(1.0, samples_to_seconds(48000))
        self.assertEqual(3.0, frames_to_seconds(90))

    def test_timing_transform_never_infers_trim_from_filter_string_and_verifies_raw_word_alignment(self):
        unmeasured = build_timing_transform(
            raw_duration_seconds=4.5,
            processed_duration_seconds=4.1,
            requested_speed=1.0,
            normalization_outcome="applied_unmeasured",
            filter_string="silenceremove=start_periods=1:start_silence=0.1,loudnorm=I=-14",
        )
        self.assertEqual("unmeasured_postprocess", unmeasured["status"])
        self.assertIsNone(unmeasured["lead_trim_seconds"])
        self.assertIsNone(unmeasured["tail_trim_seconds"])
        self.assertFalse(unmeasured["inferred_from_filter"])

        measured = build_timing_transform(
            raw_duration_seconds=4.5,
            processed_duration_seconds=4.1,
            requested_speed=1.0,
            normalization_outcome="applied_measured",
            lead_trim_seconds=0.15,
            tail_trim_seconds=0.25,
        )
        self.assertEqual("measured_trim_verified", measured["status"])
        self.assertEqual(0.15, measured["lead_trim_seconds"])
        self.assertEqual(0.25, measured["tail_trim_seconds"])

        with self.assertRaisesRegex(TimelineContractError, "measured_trim_duration_mismatch"):
            build_timing_transform(
                raw_duration_seconds=4.5,
                processed_duration_seconds=4.1,
                requested_speed=1.0,
                normalization_outcome="applied_measured",
                lead_trim_seconds=0.05,
                tail_trim_seconds=0.05,
            )

        prepared = prepare_spoken_section("s1", "Run kubectl status check.")
        spoken = prepared["text"]
        chars = list(spoken)
        # Start raw speech at 0.20s so a 0.15s lead trim leaves positive word starts.
        raw_alignment = {
            "characters": chars,
            "character_start_times_seconds": [round(0.20 + i * 0.05, 6) for i in range(len(chars))],
            "character_end_times_seconds": [round(0.20 + (i + 1) * 0.05, 6) for i in range(len(chars))],
        }
        norm_raw = aggregate_character_alignment(prepared, raw_alignment, max_duration_seconds=4.5)

        # Raw alignment cannot be applied on an unmeasured post-processed audio transform.
        with self.assertRaisesRegex(TimelineContractError, "unverified_trim_transform_for_raw_alignment"):
            resolve_processed_word_alignment(
                norm_raw,
                prepared,
                processed_duration_seconds=4.1,
                alignment_source="raw_audio",
                timing_transform=unmeasured,
            )

        # Measured trim shifts word timestamps accurately without frame quantization loss.
        shifted = resolve_processed_word_alignment(
            norm_raw,
            prepared,
            processed_duration_seconds=4.1,
            alignment_source="raw_audio",
            timing_transform=measured,
        )
        self.assertAlmostEqual(0.05, shifted["words"][0]["start_seconds"], places=6)

        # High-resolution word times survive into timeline and subtitles without 1/30s frame quantization.
        section = {
            "id": "s1",
            "text": "Run kubectl status check.",
            "section_title": "Status",
            "duration_seconds": 4.1,
            "audio_duration_seconds": 4.1,
            "normalized_alignment": shifted,
            "alignment_source": "processed_audio",
        }
        tl = build_timeline([section], prepare_fn=self.server._prepare_tts_text)
        self.assertEqual("word_aligned", tl["timing_mode"])
        first_word = tl["sections"][0]["words"][0]
        self.assertAlmostEqual(22 / 30 + 0.05, first_word["timeline_start_seconds"], places=6)
        _srt, sub_payload = timeline_subtitles(tl)
        self.assertEqual("word_aligned", sub_payload["timing"])
        self.assertAlmostEqual(22 / 30 + 0.05, sub_payload["cues"][0]["start_seconds"], places=6)

        # The overlay needs cue-level provenance when only some sections have
        # verified word timing. A timeline-level "mixed" label is insufficient.
        mixed = build_timeline([section, {"id": "s2", "text": "Next step.", "duration_seconds": 3}],
                               prepare_fn=self.server._prepare_tts_text)
        _, subtitles = timeline_subtitles(mixed)
        self.assertEqual("mixed", subtitles["timing"])
        self.assertEqual({"word_aligned", "estimated"}, {cue["timing"] for cue in subtitles["cues"]})
        self.assertTrue(all(c["timing"] == ("word_aligned" if c.get("word_ids") else "estimated")
                            for c in subtitles["cues"]))


if __name__ == "__main__":
    unittest.main()
