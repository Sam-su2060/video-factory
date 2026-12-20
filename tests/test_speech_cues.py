"""Offline playback timing, without network or TTS credentials."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-factory/app"))
from video_factory.stages.speech_cues import speech_pauses
from video_factory.providers.tts import aggregate_character_alignment, build_prepared_tts
from video_factory.stages.timeline import (
    TimelineContractError, build_timeline, timeline_subtitles, validate_timeline,
)


class SpeechCueTest(unittest.TestCase):
    def setUp(self):
        self.section = {
            "id": "request", "duration_seconds": 6,
            "text": "The browser sends a request. The server sends a reply.",
            "key_points": ["browser", "server"], "speech_pauses": [(2.5, 3)],
            "beats": [{"word_start_index": 0, "word_end_index": 4},
                      {"word_start_index": 5, "word_end_index": 9}],
        }

    def test_pause_and_label_share_processed_audio_clock(self):
        timeline = build_timeline([self.section])
        entry = timeline["sections"][0]
        self.assertEqual("estimated", entry["timing_mode"])
        self.assertEqual(2.5, entry["words"][4]["end_seconds"])
        self.assertEqual(3, entry["words"][5]["start_seconds"])
        self.assertEqual(entry["audio_start_frame"] + 90, entry["beat_anchors"][1]["start_frame"])
        self.assertEqual([1, 6], [cue["word_index"] for cue in entry["narration_cues"]])
        self.assertEqual([31, 125], [cue["frame"] for cue in entry["narration_cues"]])
        _, payload = timeline_subtitles(timeline)
        first, second = payload["cues"]
        self.assertAlmostEqual(0.5, second["start_seconds"] - first["end_seconds"])
        self.assertEqual(entry["words"][6]["timeline_start_seconds"], second["word_starts"][1])
        entry["narration_cues"][1]["frame"] += 1
        with self.assertRaisesRegex(TimelineContractError, "invalid_narration_cues"):
            validate_timeline(timeline)

    def test_caption_holds_use_pauses_and_preserve_old_exports(self):
        section = {"id": "x", "text": "Browser. Server.", "duration_seconds": 4}
        prep = build_prepared_tts([section])
        from video_factory.stages.local_alignment import _validated
        section["normalized_alignment"] = _validated(prep["sections"][0], {"words": [
            dict(word="Browser.", start=.1, end=.38, score=.95),
            dict(word="Server.", start=1.8, end=2.4, score=.95)]}, 4)
        timeline = build_timeline([section], prepared_tts=prep, subtitle_max_chars_per_second=6)
        srt, info = timeline_subtitles(timeline)
        a, b = info["cues"]
        self.assertFalse(info["reading_speed_exceeded"])
        self.assertEqual(6, info["max_chars_per_second"])
        self.assertLess(a["end_seconds"], b["start_seconds"])
        self.assertEqual(b["word_starts"][0], b["start_seconds"])
        self.assertIn("00:00:02,533", srt)
        self.assertTrue(timeline_subtitles(timeline, max_chars_per_second=2)[1]["reading_speed_exceeded"])
        for value in (0, -1, float("nan"), True):
            with self.assertRaises(TimelineContractError):
                timeline_subtitles(timeline, max_chars_per_second=value)
        timeline.pop("subtitle_max_chars_per_second")
        self.assertTrue(timeline_subtitles(timeline)[1]["reading_speed_exceeded"])
        self.assertAlmostEqual(.38 + 22/30, timeline_subtitles(timeline)[1]["cues"][0]["end_seconds"], places=6)

    def test_estimated_fast_phrase_uses_only_the_available_pause(self):
        section = dict(self.section, speech_pauses=[(2.5, 3.5)])
        timeline = build_timeline([section], subtitle_max_chars_per_second=10)
        _, captions = timeline_subtitles(timeline)
        a, b = captions["cues"]
        self.assertEqual("estimated", captions["timing"])
        self.assertGreater(a["end_seconds"], timeline["sections"][0]["words"][4]["timeline_end_seconds"])
        self.assertLessEqual(a["end_seconds"], b["start_seconds"])
        self.assertLessEqual(a["chars_per_second"], 10)
        self.assertEqual(b["start_seconds"], b["word_starts"][0])

    def test_reflow_keeps_fast_words_and_never_previews_a_later_phrase(self):
        text = "Pointing your phone at the blinking router keeps live camera frames streaming even while people talk nearby."
        section = {"id": "fast", "text": text, "duration_seconds": 6}
        prep = build_prepared_tts([section])
        starts = [0, .34, .5, .74, .84, .94, 1.3, 1.62, 1.88, 2.14, 2.52, 2.88, 3.42, 3.6, 3.78, 4.08, 4.32, 4.75]
        from video_factory.stages.local_alignment import _validated
        section["normalized_alignment"] = _validated(prep["sections"][0], {"words": [
            dict(word=w, start=s, end=e-.02, score=.95)
            for w, s, e in zip(text.split(), starts, starts[1:])]}, 6)
        timeline = build_timeline([section], prepared_tts=prep)
        words = timeline["sections"][0]["words"]
        srt, info = timeline_subtitles(timeline)
        self.assertFalse(info["reading_speed_exceeded"])
        self.assertEqual(text.split(), [w for c in info["cues"] for w in c["text"].split()])
        self.assertEqual([w["timeline_start_seconds"] for w in words],
                         [t for c in info["cues"] for t in c["word_starts"]])
        a, b = info["cues"]
        self.assertLessEqual(a["end_seconds"], b["start_seconds"])
        self.assertGreaterEqual(b["start_seconds"], b["word_starts"][0])
        self.assertLess(b["start_seconds"], words[len(a["word_ids"])]["timeline_end_seconds"])
        for cue in (a, b):
            self.assertIn(cue["text"], srt)
            self.assertLessEqual(len(cue["text"].splitlines()), 2)
            self.assertTrue(all(len(line) <= 42 for line in cue["text"].splitlines()))

    def test_ambiguous_incomplete_or_reversed_labels_keep_beat_fallback(self):
        for points in (["browser", "reply", "unknown"], ["server", "browser"], ["sends", "server"],
                       ["browser", "browser"], ["brow", "server"]):
            with self.subTest(points=points):
                section = {**self.section, "key_points": points}
                self.assertEqual([], build_timeline([section])["sections"][0]["narration_cues"])

    def test_structured_labels_take_priority_and_are_absolute(self):
        section = {**self.section, "id": "second",
                   "comparison_items": [{"label": "Browser"}, {"label": "Server"}]}
        a, b = build_timeline([self.section, section])["sections"]
        self.assertEqual("focus_index", b["narration_cues"][1]["field"])
        self.assertEqual(b["start_frame"] - a["start_frame"],
                         b["narration_cues"][0]["frame"] - a["narration_cues"][0]["frame"])

    def test_ordered_diagram_labels_follow_the_spoken_nodes(self):
        section = {**self.section, "diagram_nodes": [{"id": "a", "label": "Browser"}, {"id": "b", "label": "Server"}],
                   "diagram_edges": [{"from": "a", "to": "b"}]}
        cues = build_timeline([section])["sections"][0]["narration_cues"]
        self.assertEqual([("node_index", 1), ("node_index", 6)], [(c["field"], c["word_index"]) for c in cues])
        self.assertEqual("transfer", cues[1]["action"]["kind"])
        section["diagram_edges"] = [{"from": "b", "to": "a"}]
        self.assertEqual("focus", build_timeline([section])["sections"][0]["narration_cues"][1]["action"]["kind"])
        section["diagram_mode"] = "static_asset"
        self.assertEqual("key_point_index", build_timeline([section])["sections"][0]["narration_cues"][0]["field"])

    def test_actions_bind_direct_verbs_and_reject_early_or_negative_motion(self):
        section = {**self.section, "text": "Your browser checks files. The server never sends a reply."}
        timeline = build_timeline([section])
        cues = timeline["sections"][0]["narration_cues"]
        self.assertEqual(["inspect", "introduce"], [c["action"]["kind"] for c in cues])
        self.assertGreater(cues[0]["action"]["frame"], cues[0]["frame"])
        cues[0]["action"]["frame"] -= 1
        with self.assertRaisesRegex(TimelineContractError, "invalid_visual_action"):
            validate_timeline(timeline)

    def test_reduction_requires_exact_whole_counts(self):
        for a, expected in (("24", "reduce"), ("24%", "focus"), ("0", "focus")):
            section = {"id": "n", "text": f"From {a} pages to 1 download.", "duration_seconds": 3,
                       "stat_contrast": {"before_value": a, "after_value": "1"}}
            self.assertEqual(expected, build_timeline([section])["sections"][0]["narration_cues"][1]["action"]["kind"])

    def test_processed_word_alignment_wins_over_conflicting_pauses(self):
        prepared = build_prepared_tts([self.section])
        speech = prepared["sections"][0]
        chars = list(speech["text"])
        alignment = aggregate_character_alignment(speech, {
            "characters": chars,
            "character_start_times_seconds": [i * .06 for i in range(len(chars))],
            "character_end_times_seconds": [(i + 1) * .06 for i in range(len(chars))],
        }, max_duration_seconds=6)
        aligned = {**self.section, "normalized_alignment": alignment}
        timeline = build_timeline([aligned], prepared_tts=prepared)
        entry = timeline["sections"][0]
        self.assertEqual("word_aligned", entry["timing_mode"])
        self.assertAlmostEqual(speech["text"].index("server") * .06, entry["words"][6]["start_seconds"])
        _, captions = timeline_subtitles(timeline)
        onsets = [t for cue in captions["cues"] for t in cue["word_starts"]]
        self.assertEqual(entry["words"][6]["timeline_start_seconds"], onsets[6])
        self.assertEqual(round(onsets[6] * 30), entry["narration_cues"][1]["frame"])

    def test_similar_units_and_languages_are_not_interchangeable(self):
        for phrase, points in (("The cost fell by 10%. Then it rose to 20%.", ["10", "20"]),
                               ("C++ compiles quickly. Rust takes longer.", ["C", "Rust"])):
            section = {"id": "terms", "text": phrase, "key_points": points, "duration_seconds": 6}
            self.assertEqual([], build_timeline([section])["sections"][0]["narration_cues"])

    def test_only_plausible_processed_pauses_change_timing(self):
        self.assertEqual([(2.5, 3)], speech_pauses(
            "silence_end: 0.3 | silence_duration: 0.3\n"
            "silence_end: 3 | silence_duration: 0.5\n"
            "silence_end: 4 | silence_duration: 0.02\n"
            "silence_end: 5 | silence_duration: 1..2"))
        a = build_timeline([{**self.section, "speech_pauses": []}])["sections"][0]
        b = build_timeline([{**self.section, "speech_pauses": [(0.4, 0.7), (5.4, 5.8)]}])["sections"][0]
        self.assertEqual(a["words"], b["words"])

    def test_chart_entries_follow_their_spoken_figures(self):
        chart = {"title": "Codes", "items": [
            {"label": "Caught", "value": 98.5, "display_value": "98.5%"},
            {"label": "False alarms", "value": 1.1, "display_value": "1.1%"}]}
        section = {"id": "s", "duration_seconds": 8, "benchmark_chart": chart,
                   "text": "It found 98.5% of the bad codes. It wrongly flagged only 1.1% of the good ones."}
        cues = build_timeline([section])["sections"][0]["narration_cues"]
        self.assertEqual([("focus_index", 0, 2), ("focus_index", 1, 11)],
                         [(c["field"], c["index"], c["word_index"]) for c in cues])
