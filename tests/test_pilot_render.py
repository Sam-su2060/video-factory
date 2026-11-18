"""No browser or live job is required to verify the 3D render budget and plan."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-factory/app"))
from video_factory.stages.beats import plan_beat_sheet
from video_factory.stages.feature_showcase import build_showcase_script
from video_factory.stages.pilot_render import plan_pilot_ranges
from video_factory.stages.timeline import build_timeline


class PilotRenderPlanTest(unittest.TestCase):
    def fixture(self, seconds=6):
        script = build_showcase_script()
        script["sections"][-1]["duration_seconds"] = seconds
        sheet = plan_beat_sheet(script, three_pilot_enabled=True)
        timeline = build_timeline(script["sections"], beat_sheet=sheet)
        composition = copy.deepcopy(script)
        composition["render_timing"] = {
            "version": timeline["timeline_version"],
            **{k: timeline[k] for k in ("fps", "total_duration_frames", "intro", "outro", "stinger")},
            "sections": [{k: s[k] for k in ("id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")}
                         for s in timeline["sections"]],
        }
        for section, row in zip(composition["sections"], timeline["sections"], strict=True):
            section["beats"] = copy.deepcopy(row["beat_anchors"])
        return timeline, composition

    def test_only_timed_opt_in_section_uses_swangle(self):
        timeline, composition = self.fixture()
        self.assertEqual((), plan_pilot_ranges(timeline, composition, enabled=False, gl_mode="swiftshader"))
        plan = plan_pilot_ranges(timeline, composition, enabled=True, gl_mode="swiftshader")
        pilot = timeline["sections"][-1]
        self.assertEqual([(0, pilot["start_frame"], "swiftshader"),
                          (pilot["start_frame"], pilot["end_frame"], "swangle"),
                          (pilot["end_frame"], timeline["total_duration_frames"], "swiftshader")], list(plan))
        self.assertEqual(f'{pilot["start_frame"]}-{pilot["end_frame"] - 1}', plan[1].cli_frames)

    def test_refuses_mismatched_plan_and_oversized_window(self):
        timeline, composition = self.fixture()
        composition["sections"][-1]["beats"][0]["scene"] = "motion-request-flow"
        self.assertEqual((), plan_pilot_ranges(timeline, composition, enabled=True, gl_mode="swiftshader"))
        with self.assertRaisesRegex(RuntimeError, "12-second"):
            plan_pilot_ranges(*self.fixture(seconds=13), enabled=True, gl_mode="swiftshader")
