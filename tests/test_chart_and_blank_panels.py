"""Charts keep their stated scale, and panels never wait behind an empty card."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.stages.chart_scale import stated_maximum
from video_factory.stages.thumbnail import extract_thumbnail_hero_data
from video_factory.stages.verifier import run_ssr_contract_check


def chart(*items, **extra):
    return {"title": "Wins", "items": [{"label": f"Test {i}", "value": v, "display_value": d} for i, (v, d) in enumerate(items)], **extra}


def waiting(**visual):
    """A 20s section whose first item is named after 10s."""
    beats = [{"anchor_id": "a", "start_frame": 0, "end_frame": 300, "focal_target": {}},
             {"anchor_id": "b", "start_frame": 300, "end_frame": 600, "focal_target": {"focus_index": 0}}]
    cues = [{"field": "focus_index", "index": i, "word_index": i, "frame": f, "action": {"kind": "select", "frame": f}}
            for i, f in enumerate((300, 450))]
    return {"id": "s1", "section_title": "Results", "text": "Results follow.", "content_kind": "factual", "key_points": [],
            "duration_seconds": 20, "beats": beats, "narration_cues": cues, **visual}


class Scale(unittest.TestCase):
    def test_stated_scale(self):
        five = [(4, "4 out of 5"), (3, "3/5")]
        self.assertEqual(5, stated_maximum(chart(*five)))
        self.assertEqual(5, stated_maximum(chart((4, "4"), (4, "4")), "It won 4 out of 5 video tests and four out of five voice tests."))
        self.assertEqual(5, stated_maximum(chart((4, "4"), (2, "2"), title="Wins (out of 5)")))

    def test_unstated_or_conflicting_scale_is_left_alone(self):
        for data, text in ((chart((41, "41"), (26, "26")), "It has 41 voices, up from 26."),
                           (chart((4, "4 out of 5"), (4, "4 out of 6")), ""),
                           (chart((4, "4 out of 5"), (9, "9")), "It won 4 out of 5."),
                           (chart((7, "7"), (4, "4")), "Out of 5 tests, one failed."),
                           (chart((4, "4"), (2, "2")), "Released 4/5 and 2/5."), (None, "4 out of 5"), ({"items": []}, "")):
            self.assertIsNone(stated_maximum(data, text), (data, text))

    def test_thumbnail_uses_the_same_scale(self):
        section = {"id": "s1", "text": "It won.", "content_kind": "factual", "benchmark_chart": chart((4, "4 out of 5"), (3, "3 out of 5"))}
        hero = extract_thumbnail_hero_data([section], title="Benchmark wins")
        self.assertEqual([.8, .6], [item["ratio"] for item in hero["items"]])


class Panels(unittest.TestCase):
    PANELS = {
        "benchmark": {"visual_hint": "benchmark", "benchmark_chart": {**chart((4, "4 out of 5"), (4, "4 out of 5")), "max_value": 5}},
        "vertical": {"visual_hint": "benchmark", "benchmark_chart": chart((4, "4"), (3, "3"), orientation="vertical")},
        "comparison": {"visual_hint": "comparison", "comparison_items": [{"label": "Old", "value": "Slow"}, {"label": "New", "value": "Fast"}]},
        "scorecard": {"visual_hint": "scorecard", "metric_cards": [{"label": "Price", "value": "$3"}, {"label": "Speed", "value": "2x"}]},
        "leaderboard": {"visual_hint": "leaderboard", "leaderboard_items": [{"rank": 1, "name": "A", "score": "9"}, {"rank": 2, "name": "B", "score": "8"}]},
        "table": {"visual_hint": "table", "table_headers": ["Area", "Now"], "table_rows": [["Input", "Voice"], ["Output", "Speech"]]},
        "quotes": {"visual_hint": "quote_wall", "quote_wall": [{"quote": "Good", "author": "A"}, {"quote": "Fine", "author": "B"}]},
    }

    def report(self, section, remotion=ROOT / "video-factory/remotion", **extra):
        result = run_ssr_contract_check({"title": "Results", "sections": [section], "total_duration_frames": 600, "render_timing": {
            "sections": [{"start_frame": 0, "end_frame": 600}]}, **extra}, remotion_dir=remotion)
        if result["ssr_status"] == "skipped":
            self.skipTest("Node renderer unavailable")
        return result

    def test_names_show_before_the_first_cue_in_both_formats(self):
        for name, visual in self.PANELS.items():
            for aspect in ("16:9", "9:16"):
                for palette in ("midnight-cyan", "studio-cobalt"):
                    with self.subTest(panel=name, aspect=aspect, palette=palette):
                        report = self.report(waiting(**visual), aspect_ratio=aspect, theme_palette=palette)
                        self.assertEqual([], report["blank_visuals"])
                        self.assertEqual([], report["anomalies"])
                        self.assertGreater(report["cues_checked"], 0)

    def test_a_panel_hidden_until_its_cue_is_reported(self):
        import shutil, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "remotion"
            source = ROOT / "video-factory/remotion"
            shutil.copytree(source, copy, ignore=shutil.ignore_patterns("node_modules", "out", "public", "build"))
            (copy / "node_modules").symlink_to(source / "node_modules")
            helper = copy / "src/waitingRow.ts"
            helper.write_text(helper.read_text().replace("WAITING_OPACITY = 0.6", "WAITING_OPACITY = 0"))
            report = self.report(waiting(**self.PANELS["benchmark"]), copy)
        self.assertEqual([{"section_id": "s1", "start_frame": 0, "end_frame": 300}], report["blank_visuals"])
        self.assertEqual("pass", report["ssr_status"])


if __name__ == "__main__":
    unittest.main()
