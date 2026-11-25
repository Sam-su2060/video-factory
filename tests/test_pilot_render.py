"""No browser or live job is required to verify the 3D render budget and plan."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-factory/app"))
from video_factory.providers.tts import build_prepared_tts
from video_factory.stages.beats import plan_beat_sheet
from video_factory.stages.feature_showcase import build_showcase_script
from video_factory.stages.pilot_render import MAX_PILOT_FRAMES, plan_pilot_ranges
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

    def test_beat_scoped_swangle_windows_allow_long_sections_within_12s_budget(self):
        sections = [
            {
                "id": "s1",
                "section_title": "Model Mode Overview",
                "visual_hint": "comparison",
                "duration_seconds": 17.0,
                "text": "Compare planning mode versus fast execution mode in Google Antigravity IDE.",
                "comparison_items": [
                    {"title": "Planning Mode", "points": ["Inspects architecture first"]},
                    {"title": "Fast Mode", "points": ["Edits directly in parallel"]},
                ],
                "claim_ids": [],
            },
            {
                "id": "s2",
                "section_title": "Agent Mode Request Flow",
                "visual_hint": "motion",
                "duration_seconds": 19.2,
                "text": "Requests route from planner selection into isolated worker lanes with strict verification.",
                "key_points": ["Select mode", "Build plan", "Run worker", "Verify diff"],
                "claim_ids": [],
            },
            {
                "id": "s3",
                "section_title": "Model Selection Config",
                "visual_hint": "config",
                "duration_seconds": 17.5,
                "text": "Configure model slugs in settings YAML for repeatable runs.",
                "config_snippet": "model: google/gemini-3.8-flash\neffort: low\nmode: planning\n",
                "key_points": ["model", "effort", "mode"],
                "claim_ids": [],
            },
            {
                "id": "s4",
                "section_title": "Escalation & Recovery Lifecycle",
                "visual_hint": "concept",
                "duration_seconds": 18.6,
                "text": "When checks fail twice, workers pause and hand control back to the planning loop.",
                "key_points": ["Failure guard", "Plan review escalation", "Safe resume"],
                "claim_ids": [],
            },
        ]
        tts = build_prepared_tts(sections)
        sheet = plan_beat_sheet({"title": "Google Antigravity Modes", "sections": sections}, tts, three_pilot_enabled=True)
        timeline = build_timeline(sections, prepared_tts=tts, beat_sheet=sheet)
        composition = {"sections": copy.deepcopy(sections)}
        composition["render_timing"] = {
            "version": timeline["timeline_version"],
            **{k: timeline[k] for k in ("fps", "total_duration_frames", "intro", "outro", "stinger")},
            "sections": [
                {k: s[k] for k in ("id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")}
                for s in timeline["sections"]
            ],
        }
        for sec, row in zip(composition["sections"], timeline["sections"]):
            sec["beats"] = copy.deepcopy(row["beat_anchors"])
            if sec["id"] in ("s2", "s4"):
                sec["three_pilot_enabled"] = True

        plan = plan_pilot_ranges(timeline, composition, enabled=True, gl_mode="swiftshader")
        swangle_spans = [r for r in plan if r.gl_mode == "swangle"]
        swift_spans = [r for r in plan if r.gl_mode == "swiftshader"]
        self.assertEqual(2, len(swangle_spans))
        self.assertGreater(len(swift_spans), 2)
        total_swangle_frames = sum(r.end - r.start for r in swangle_spans)
        self.assertGreater(total_swangle_frames, 0)
        self.assertLessEqual(total_swangle_frames, MAX_PILOT_FRAMES)
        self.assertEqual(timeline["sections"][1]["beat_anchors"][0]["start_frame"], swangle_spans[0].start)
        self.assertEqual(timeline["sections"][1]["beat_anchors"][0]["end_frame"], swangle_spans[0].end)
        self.assertEqual(timeline["sections"][3]["beat_anchors"][0]["start_frame"], swangle_spans[1].start)
        self.assertEqual(timeline["sections"][3]["beat_anchors"][0]["end_frame"], swangle_spans[1].end)
