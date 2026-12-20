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
    def test_attribution_uses_linked_primary_source_and_avoids_clipped_titles(self):
        primary = dict(claim_id="a", source_id="doc", source_url="https://www.vendor.example/news")
        secondary = dict(claim_id="b", source_id="mirror", source_url="https://mirror.example/post")
        docs = [{"source_id":"doc", "tier":"primary"}]
        for rows in ([primary, secondary], [secondary, primary]):
            self.assertEqual(beats.section_attribution(["b", "a"], rows, docs), "vendor.example")
            self.assertEqual(beats.section_attribution(["b"], rows, docs), "mirror.example")
            self.assertFalse(beats.section_attribution([], rows, docs))

    def test_visual_excerpts_exclude_unlinked_and_extraneous_numbers_without_editing_source(self):
        first = claim()
        first["supports"].append({"source_id": "old", "excerpt": "The previous model 1.1 handled audio."})
        items = beats.visual_claims_for_sections([first, {**claim(), "claim_id": "other"}], [example_section()])
        self.assertEqual(1, len(items))
        self.assertEqual(claim()["supports"], items[0]["supports"])
        self.assertEqual(2, len(first["supports"]))

    def test_complete_spoken_series_and_motion_keep_their_stage(self):
        for hint in ("concept", "motion"):
            section = {**example_section(), "visual_hint": hint}
            if hint == "motion":
                section["key_points"] = ["Camera", "Voice", "App"]
            plan = beats.plan_beat_sheet({"sections": [section]}, verified_claims=[claim()], motion_enabled=True)
            scenes = {b["scene"] for b in plan["sections"][0]["beats"]}
            self.assertEqual({"cold-open-hook", "concept-focus" if hint == "concept" else "motion-request-flow"}, scenes)

    def test_cable_motion_requires_the_spoken_problem_action_and_result(self):
        text = "Live Camera shows a loose WAN patch cable. Snap it back into place. The Setup App connection turns green."
        section = {**example_section(), "visual_hint": "diagram", "text": text,
                   "diagram_nodes": [{"id": "a", "label": "Live Camera"}, {"id": "b", "label": "Setup App"}],
                   "diagram_edges": [{"from": "a", "to": "b", "label": "Status"}]}
        entry = build_timeline([section])["sections"][0]
        frames = beats.cable_demo_frames(section, entry["words"])
        expected = {w["text"].lower().strip("."): round(w["timeline_start_seconds"] * 30) for w in entry["words"]}
        self.assertEqual({"loose": expected["loose"], "connect": expected["snap"], "green": expected["green"]}, frames)
        for unsafe in ("Never snap it back into place.", "Snap it back into place?", "Check the plug.",
                       "Snap it back into place. Snap it back into place."):
            candidate = dict(section, text=text.replace("Snap it back into place.", unsafe))
            self.assertIsNone(beats.cable_demo_frames(candidate, build_timeline([candidate])["sections"][0]["words"]))
        self.assertIsNone(beats.cable_demo_frames(dict(section, diagram_mode="static_asset"), entry["words"]))
        self.assertIsNone(beats.cable_demo_frames(dict(section, visual_hint="code"), entry["words"]))

        plan = beats.plan_beat_sheet({"sections": [section]}, motion_enabled=False)
        timeline = build_timeline([section], beat_sheet=plan)
        entry = timeline["sections"][0]
        section.update(beats=entry["beat_anchors"], narration_cues=entry["narration_cues"], cable_demo=frames)
        props = {"sections": [section], "render_timing": timeline, "theme_palette": "teal-frost"}
        self.assertFalse(review_picture(timeline, props)["errors"])
        if shutil.which("node") and (REMOTION / "node_modules").is_dir():
            for ratio in ("16:9", "9:16"):
                result = subprocess.run(["node", str(REMOTION / "scripts/verify-ssr-contract.mjs")],
                    input=json.dumps(dict(props, aspect_ratio=ratio)), capture_output=True, text=True, check=True)
                report = json.loads(result.stdout)
                self.assertTrue(report["ok"], report)
                self.assertEqual(3, report["demonstration_checks"])
        frames["green"] -= 5
        self.assertIn("s1/cable_timing", review_picture(timeline, props)["errors"])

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


class ThumbnailDirectionTest(unittest.TestCase):
    def setUp(self):
        self.sections = [example_section(), {"visual_hint": "motion", "text": "The router flashes."},
                         {"visual_hint": "editorial", "metric_cards": [{"label": "Score", "value": "4 of 5"},
                                                                        {"label": "Voices", "value": "41"}]}]
        self.sections[0]["key_points"] = ["Camera feed", "Audio loop", "Live router troubleshooting"]

    def test_story_beats_incidental_metrics_even_with_guidance(self):
        from video_factory.stages.thumbnail import extract_thumbnail_hero_data, resolve_thumbnail_layout
        hero = extract_thumbnail_hero_data(self.sections, title="Live video help", request_category="technical_explainer")
        self.assertEqual("router", hero["demonstration"]["subject"])
        self.assertEqual("camera", hero["demonstration"]["context"])
        for prefs in ([], ["data_hero", "bold_banner"]):
            self.assertEqual("demonstration", resolve_thumbnail_layout(
                "remotion_data", hero_data=hero, preferred_layouts=prefs,
                recent_layouts=["metric_contrast", "bold_banner", "data_hero"]))
        self.assertEqual("demo_detail", resolve_thumbnail_layout(
            "remotion_data", hero_data=dict(hero, schematic_edges=[{"from": "a", "to": "b"}]),
            preferred_layouts=["blueprint_schematic"], recent_layouts=["demonstration"]))
        self.assertEqual("data_hero", resolve_thumbnail_layout(
            "remotion_data", hero_data={"available_layouts": ["demo_detail"]}, preferred_layouts=["demo_detail"]))
        self.assertEqual("editorial_poster", resolve_thumbnail_layout("editorial_poster", hero_data=hero))
        benchmark = extract_thumbnail_hero_data(self.sections, title="Router benchmarks", request_category="technical_explainer")
        self.assertEqual("data_hero", resolve_thumbnail_layout("remotion_data", hero_data=benchmark))
        self.assertEqual("41", benchmark["items"][1]["display_value"])

    def test_no_inferred_objects_from_an_illustration_or_an_unspoken_keyword(self):
        from video_factory.stages.thumbnail import extract_thumbnail_hero_data
        for change in ({"content_kind": "illustrative"}, {"text": "Check the status indicator."}):
            sections = [{**self.sections[0], **change}, self.sections[-1]]
            hero = extract_thumbnail_hero_data(sections, title="Camera setup", request_category="technical_explainer")
            self.assertNotIn("demonstration", hero)

    def test_layout_rotation_reaches_third_recent_job(self):
        from video_factory.stages.creative_history import choose_novel_thumbnail_layout
        result = choose_novel_thumbnail_layout(["data_hero", "editorial_poster"], "data_hero",
                                              recent_layouts=["metric_contrast", "bold_banner", "data_hero"])
        self.assertEqual(("editorial_poster", True), result)

    def test_unsupported_hook_and_banner_replaced_before_seo_checks(self):
        from video_factory.seo import ground_thumbnail_copy, select_thumbnail_copy
        comp = {"title": "Inside OpenAI's Continuous Live Video Mode", "sections": self.sections,
                "claim_catalog": [claim(), {"claim_id": "other", "text": "Zero delay elsewhere."}]}
        raw = {"thumbnail_text": "ZERO DELAY AI", "thumbnail_banner": "10X FASTER"}
        safe = ground_thumbnail_copy(raw, comp)
        self.assertEqual("LIVE VIDEO MODE", safe["thumbnail_text"])
        self.assertFalse(safe.get("thumbnail_banner"))
        self.assertEqual("LIVE VIDEO MODE", select_thumbnail_copy(raw, comp, "Live video")[0])
        for hook in ("20 MS", "ZERO TRUST MESH", "CAMERA PRIVACY?"):
            self.assertEqual(hook, ground_thumbnail_copy({"thumbnail_text": hook}, comp)["thumbnail_text"])
        for hook in ("NO LAG", "0ms delay", "100% PRIVATE", "10X faster"):
            self.assertNotEqual(hook, ground_thumbnail_copy({"thumbnail_text": hook}, comp)["thumbnail_text"])

    def test_thumbnail_preserves_the_product_and_count_qualifiers(self):
        from video_factory.seo import ground_thumbnail_copy
        composition = {"title": "A live demo", "sections": self.sections, "claim_catalog": [
            {"claim_id": "c", "text": "Model-Live-1.2 adds 15 new voices for a total of 41 voices in 11 languages."}]}
        for bad in ("OTHER-1.2", "MODEL-LIVE-1.20", "41 NEW VOICES", "11 VOICES", "15 LANGUAGES"):
            safe = ground_thumbnail_copy({"thumbnail_text": bad, "thumbnail_banner": bad}, composition)
            self.assertNotEqual(bad, safe["thumbnail_text"])
            self.assertNotIn("thumbnail_banner", safe)
        for good in ("MODEL‑LIVE‑1.2", "15 NEW VOICES", "41 VOICES", "11 LANGUAGES"):
            self.assertEqual(good, ground_thumbnail_copy({"thumbnail_text": good}, composition)["thumbnail_text"])

    def test_legacy_model_names_do_not_allow_new_versions_or_numeric_promises(self):
        from video_factory.seo import ground_thumbnail_copy
        legacy = {"title": "Model-Live-1.2 camera setup"}
        def hook(text):
            return ground_thumbnail_copy({"thumbnail_text": text}, legacy)["thumbnail_text"]
        self.assertEqual("Model-Live-1.2", hook("Model-Live-1.2"))
        for text in ("Model-Live-1.3", "Model-Live-1.2 20% FASTER", "1.2"):
            self.assertNotEqual(text, hook(text))
