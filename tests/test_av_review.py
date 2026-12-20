from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-factory/app"))
from video_factory.stages.av_review import compare_envelopes, review_master, review_picture
from video_factory.stages.timeline import build_timeline, timeline_subtitles, STAGE_DOWNSTREAM_ARTIFACTS


class ReviewTest(unittest.TestCase):
    def setUp(self):
        section = {"id": "one", "duration_seconds": 4, "text": "Browser checks files. Server sends data.",
                   "key_points": ["Browser", "Server"]}
        self.timeline = build_timeline([section])
        entry = self.timeline["sections"][0]
        timing = {k: self.timeline.get(k) for k in ("fps", "intro", "outro", "stinger", "total_duration_frames")}
        timing["sections"] = [deepcopy(entry)]
        self.props = deepcopy(dict(render_timing=timing, captions_enabled=True,
                                   caption_cues=timeline_subtitles(self.timeline)[1]["cues"],
                                   sections=[dict(section, beats=entry["beat_anchors"],
                                                  narration_cues=entry["narration_cues"])]))

    def test_actual_pace_and_trailing_silence_are_distinct_from_audio_sync(self):
        from video_factory.stages.av_review import narration_review
        entry = dict(self.timeline["sections"][0], audio_duration_seconds=10,
                     spoken_text="payment " * 30)
        timeline = dict(self.timeline, sections=[entry])
        check = narration_review(timeline, [-21]*200 + [-55]*116)
        self.assertEqual(check["words_per_minute"], 180)
        self.assertEqual(check["fast_sections"], ["one"])
        # The same word rate in one-syllable words is a normal speaking speed.
        short = dict(entry, spoken_text="the tap is done " * 7 + "so pay")
        check_short = narration_review(dict(self.timeline, sections=[short]), [-21]*200)
        self.assertEqual(check_short["words_per_minute"], 180)
        self.assertEqual(check_short["fast_sections"], [])
        self.assertEqual(check["trailing_silence_seconds"], 5.8)
        self.assertEqual(check["status"], "review")
        self.assertIsNone(narration_review(timeline, [])["trailing_silence_seconds"])
        self.assertIsNone(narration_review(timeline, [-55]*100)["trailing_silence_seconds"])

    def test_resume_invalidates_only_affected_diagnostics(self):
        for stage, paths in STAGE_DOWNSTREAM_ARTIFACTS.items():
            self.assertIn("av_review.json", paths)
            self.assertEqual(stage in ("script", "audio", "alignment"), "local_alignment.json" in paths)

    def test_projection_corruption(self):
        report = review_picture(self.timeline, self.props)
        self.assertEqual("pass", report["status"])
        self.assertEqual("estimated", report["sections"][0]["timing"])
        for change in (lambda p: p.update(caption_cues=[]),
                       lambda p: p["render_timing"]["sections"][0].update(audio_start_frame=999),
                       lambda p: p["caption_cues"][0].update(text="Elsewhere"),
                       lambda p: p["sections"][0].update(key_points=["Disk", "Server"]),
                       lambda p: p["sections"][0].update(text="Changed take."),
                       lambda p: p["sections"][0]["narration_cues"][0]["action"].update(frame=987)):
            data = deepcopy(self.props)
            change(data)
            self.assertEqual("fail", review_picture(self.timeline, data)["status"])
        self.timeline["sections"][0]["narration_cues"][0]["frame"] += 1
        self.assertEqual("fail", review_picture(self.timeline, self.props)["status"])

    def test_estimated_audio_unavailable_is_distinct_from_silence(self):
        report = review_picture(self.timeline, self.props)
        review_master(report, self.timeline, None, None, None, synthetic=True)
        self.assertEqual("unmeasured", report["audio"])
        self.assertEqual("review", report["status"])
        source = [-50, -24, -10, -32, -45, -18, -17, -13, -55, -55, -55, -27, -19, -22, -40] * 3
        self.assertEqual("silent_window", compare_envelopes([-55]*50, source, 0)["audio"])
        self.assertEqual("pass", compare_envelopes([v+2 for v in source], source, 0)["audio"])
        delayed = compare_envelopes([-55]*6 + source, source, 0)
        self.assertEqual("possible_shift", delayed["audio"])
        self.assertEqual(300, delayed["offset_ms"])
