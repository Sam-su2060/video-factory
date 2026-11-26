"""Offline checks for the curated test storyboard and its canonical visual inputs."""
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory" / "remotion"
sys.path.insert(0, str(ROOT / "video-factory" / "app"))

from video_factory.claims import validate_script_claims
from video_factory.providers.tts import build_prepared_tts
from video_factory.stages.beats import plan_beat_sheet
from video_factory.stages.critic import EXAMPLE_CUE
from video_factory.stages.feature_showcase import SHOWCASE_PRESET, build_showcase_script
from video_factory.stages.precompute import precompute_elk_layouts_for_sections, precompute_shiki_tokens_for_sections
from video_factory.stages.terminal_capture import APPROVED_TERMINAL_FIXTURES, attach_terminal_recordings_for_sections
from video_factory.stages.timeline import build_timeline, timeline_subtitles


class FeatureShowcaseTest(unittest.TestCase):
    def test_canonical_illustrative_script_is_fresh(self):
        script = build_showcase_script()
        self.assertEqual("lease-showcase-v1", SHOWCASE_PRESET)
        self.assertEqual(([], "tracked"), validate_script_claims(script, []))
        self.assertTrue(script["title"].strip())
        self.assertTrue(script["subtitle"].strip())
        sections = script["sections"]
        self.assertEqual(["request", "shiki", "elk", "terminal", "scale", "recovery", "three"],
                         [section["id"] for section in sections])
        for section in sections:
            with self.subTest(section=section["id"]):
                self.assertEqual("illustrative", section["content_kind"])
                self.assertEqual([], section["claim_ids"])
                self.assertRegex(section["text"], EXAMPLE_CUE)

        pristine = build_showcase_script()
        self.assertEqual(pristine, script)
        sections[0]["key_points"][0] = "Changed"
        self.assertEqual("Gateway", sections[-1]["key_points"][0])
        sections[0]["claim_ids"].append("changed")
        self.assertEqual([], sections[1]["claim_ids"])
        sections[2]["diagram_nodes"][0]["label"] = "Changed"
        sections[3]["approved_terminal_fixtures"].clear()
        self.assertEqual(pristine, build_showcase_script())

    def test_fixed_inputs_plan_all_seven_visuals_at_one_minute(self):
        script = build_showcase_script()
        sections = script["sections"]
        prepared = build_prepared_tts(sections)
        spoken_words = sum(len(section["words"]) for section in prepared["sections"])
        self.assertTrue(100 <= spoken_words <= 115, spoken_words)

        self.assertEqual([], attach_terminal_recordings_for_sections(sections))
        terminal = sections[3]
        recording = terminal["terminal_recording"]
        fixture = APPROVED_TERMINAL_FIXTURES["vf-lease-verify-v1"]
        self.assertEqual(["vf-lease-verify-v1"], terminal["approved_terminal_fixtures"])
        self.assertEqual([fixture["command"]], terminal["command_list"])
        self.assertEqual(list(fixture["output_lines"]), recording["steps"][0]["output_lines"])
        self.assertFalse(recording["generated_execution"])
        self.assertFalse(recording["live_production_run"])

        sheet = plan_beat_sheet(script, prepared, three_pilot_enabled=True)
        self.assertEqual("pass", sheet["cold_open"]["status"])
        request, code, graph, terminal_plan, scale, recovery, three = sheet["sections"]
        self.assertEqual("animated_graph", graph["diagram_mode"])
        self.assertEqual([["queue", "worker"], ["queue", "worker", "lease"]],
                         [beat["focal_target"]["revealed_node_ids"] for beat in graph["beats"]])
        self.assertEqual([(1, 5), (6, 9)],
                         [(beat["focal_target"]["start_line"], beat["focal_target"]["end_line"])
                          for beat in code["beats"]])
        self.assertTrue(three["beats"][0]["focal_target"]["three_pilot_enabled"])
        for beat in terminal_plan["beats"]:
            self.assertEqual(0, beat["focal_target"]["recording_step_index"])
            self.assertEqual(terminal["duration_seconds"], beat["focal_target"]["step_end_seconds"])

        timeline = build_timeline(sections, prepared_tts=prepared, beat_sheet=sheet)
        self.assertAlmostEqual(57.4667, timeline["total_duration_seconds"], delta=0.1)
        self.assertEqual([
            ["cold-open-hook", "motion-request-flow"],
            ["code-line-focus", "code-line-focus"],
            ["diagram-reveal-node", "diagram-reveal-node"],
            ["terminal-step", "terminal-step"],
            ["motion-worker-scale"],
            ["motion-failure-recovery"],
            ["motion-three-architecture"],
        ], [[beat["scene"] for beat in section["beat_anchors"]] for section in timeline["sections"]])
        for plan in (request, scale, recovery, three):
            self.assertNotIn("diagram_mode", plan)
        _, captions = timeline_subtitles(timeline)
        self.assertTrue(captions["cues"])
        self.assertEqual({"estimated"}, {cue["timing"] for cue in captions["cues"]})

    def test_explicit_motion_beats_inference_and_three_requires_planner_opt_in(self):
        script = build_showcase_script()
        scale = script["sections"][4]
        scale.update(duration_seconds=8.0, text="Suppose recovery fills the queue. Parallel workers take separate jobs.")
        plan = plan_beat_sheet(script)["sections"]
        self.assertEqual("motion-worker-scale", plan[4]["motion_scene"])
        self.assertEqual("motion-request-flow", plan[-1]["motion_scene"])

        del scale["motion_scene"]
        plan = plan_beat_sheet(script)["sections"]
        self.assertEqual("motion-failure-recovery", plan[4]["motion_scene"])

    def test_terminal_command_alone_does_not_grant_a_recording(self):
        terminal = build_showcase_script()["sections"][3]
        del terminal["approved_terminal_fixtures"]
        self.assertEqual([], attach_terminal_recordings_for_sections([terminal]))
        self.assertNotIn("terminal_recording", terminal)

    def test_local_shiki_and_elk_preprocessors(self):
        if not shutil.which("node") or not all(
            (REMOTION / "node_modules" / dep).is_dir() for dep in ("shiki", "elkjs")
        ):
            self.skipTest("Node with local Shiki and ELK dependencies required")
        sections = build_showcase_script()["sections"]
        self.assertEqual([], precompute_shiki_tokens_for_sections(sections, remotion_dir=REMOTION))
        self.assertEqual([], precompute_elk_layouts_for_sections(sections, remotion_dir=REMOTION))
        self.assertEqual(["shiki"], [s["id"] for s in sections if "code_tokens" in s])
        self.assertEqual(["elk"], [s["id"] for s in sections if "diagram_layout" in s])
        code = sections[1]
        self.assertEqual("typescript", code["code_tokens"]["language"])
        self.assertEqual(code["code"].split("\n"),
                         ["".join(token["c"] for token in line) for line in code["code_tokens"]["lines"]])
        layout = sections[2]["diagram_layout"]
        self.assertEqual("elkjs", layout["engine"])
        self.assertEqual(["queue", "worker", "lease"], [node["id"] for node in layout["nodes"]])
        self.assertEqual([("queue", "worker"), ("worker", "lease")],
                         [(edge["from"], edge["to"]) for edge in layout["edges"]])
