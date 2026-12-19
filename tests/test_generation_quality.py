"""Regression cases for the automatic direction and rendering audit."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(ROOT / "video-factory/app"))

from video_factory.stages import beats
from video_factory.stages.critic import numeric_tokens
from video_factory.stages.timeline import build_timeline
from video_factory.stages.av_review import review_picture


def example_section():
    return {
        "id": "s1", "section_title": "Live help", "duration_seconds": 20, "visual_hint": "concept",
        "visual_icon": "video", "content_kind": "factual", "claim_ids": ["c"],
        "key_points": ["Camera feed", "Audio loop", "Screen sharing"],
        "text": ("Which cable is unplugged? Point your phone at the back of the router. "
                 "Camera feed turns on in Model-Live-1.2 and the delay drops to 20 ms. "
                 "Audio loop keeps the conversation moving. Screen sharing shows the setup app."),
    }


def claim():
    return {"claim_id": "c", "text": "Model-Live-1.2 supports a delay of 20 ms.",
            "supports": [{"source_id": "src", "excerpt": "The **device** supports simultaneous audio."}]}


class NarratedSceneTest(unittest.TestCase):
    def test_complete_spoken_series_and_motion_keep_their_stage(self):
        for hint in ("concept", "motion"):
            section = {**example_section(), "visual_hint": hint}
            if hint == "motion":
                section["key_points"] = ["Camera", "Voice", "App"]
            plan = beats.plan_beat_sheet({"sections": [section]}, verified_claims=[claim()], motion_enabled=True)
            scenes = {b["scene"] for b in plan["sections"][0]["beats"]}
            self.assertEqual({"cold-open-hook", "concept-focus" if hint == "concept" else "motion-request-flow"}, scenes)

    def test_versions_are_still_checked_but_not_advertised_as_metrics(self):
        text = "Model-Live-1.2, GPT‑4.1, Python 3.13, v3.2, and version 1.2.3 support 20 ms and 67.3%."
        self.assertIn("1.2", numeric_tokens(text))
        self.assertEqual(["20 ms", "67.3 %"], beats.visual_stat_tokens(text))
        self.assertEqual(["41"], beats.visual_stat_tokens("There are 41 voices."))
        self.assertEqual([], beats.visual_stat_tokens("GPT-4, GPT‑Live‑1.2 and v5 ship today."))

    def test_excerpts_require_spoken_context_and_do_not_repeat(self):
        section = {**example_section(), "key_points": [], "text":
                   "Consider the router in the back of the room. Follow the cable from the wall to the device. "
                   "It can take a moment to connect. The device supports simultaneous audio."}
        plan = beats.plan_beat_sheet({"sections": [section, {**section, "id": "s2"}]}, verified_claims=[claim()])
        quotes = [b["focal_target"]["quote_text"] for s in plan["sections"] for b in s["beats"] if b["scene"] == "quote-card"]
        self.assertEqual([claim()["supports"][0]["excerpt"]], quotes)
        section["text"] = section["text"].replace("simultaneous audio", "a different feature")
        plan = beats.plan_beat_sheet({"sections": [section]}, verified_claims=[claim()])
        self.assertNotIn("quote-card", [b["scene"] for b in plan["sections"][0]["beats"]])

    @unittest.skipUnless(shutil.which("node") and (REMOTION / "node_modules").is_dir(), "requires Remotion")
    def test_final_focus_checked_on_every_cue_in_both_formats(self):
        section = example_section()
        plan = beats.plan_beat_sheet({"sections": [section]}, verified_claims=[claim()])
        timeline = build_timeline([section], beat_sheet=plan)
        entry = timeline["sections"][0]
        section.update(beats=entry["beat_anchors"], narration_cues=entry["narration_cues"])
        props = {"sections": [section], "render_timing": timeline, "theme_palette": "teal-frost",
                 "visual_evidence": [{"claim_id": "c", "source_id": "src", "source_title": "Reference",
                                      "source_url": "https://example.org/", "stat_values": ["20 ms"],
                                      "excerpt": claim()["supports"][0]["excerpt"]}]}

        def check():
            result = subprocess.run(["node", str(REMOTION / "scripts/verify-ssr-contract.mjs")],
                                    input=json.dumps(props), capture_output=True, text=True, check=True)
            return json.loads(result.stdout)

        self.assertEqual(3, len(section["narration_cues"]))
        for ratio in ("9:16", "16:9"):
            props["aspect_ratio"] = ratio
            result = check()
            self.assertTrue(result["ok"], result)
            self.assertEqual(3, result["cues_checked"])
        last = section["beats"][-1]
        last.update(scene="quote-card", beat_type="quote-card", focal_target={
            "source_id": "src", "claim_id": "c", "quote_text": claim()["supports"][0]["excerpt"]})
        self.assertIn("s1/cue_obscured", review_picture(timeline, props)["errors"])
        self.assertIn("cue_not_visible", [a["code"] for a in check()["anomalies"]])
