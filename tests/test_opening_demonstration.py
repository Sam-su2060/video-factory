"""The opening shows what the narration puts in view, and never stock example text."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.sanitizers import _sanitize_metaphor
from video_factory.stages.demonstration import (
    SUBJECTS, OTHER_SUBJECT, attach_opening_demonstration, subject_icon, device_demo_frames, opening_demonstration)
from video_factory.stages.thumbnail import extract_thumbnail_hero_data
from video_factory.stages.verifier import run_ssr_contract_check

SPOKEN = ("What changes when your voice assistant stops waiting? For example, suppose Sam has an iPhone camera aimed at a blinking "
          "espresso machine. The assistant can see, listen, and speak at once.")


def opening(**extra):
    return {"id": "s1", "section_title": "Live Help", "visual_hint": "metaphor", "visual_icon": "video", "text": SPOKEN,
            "content_kind": "factual", "key_points": ["Phone camera feed", "Spoken answers"], **extra}


class Opening(unittest.TestCase):
    def test_spoken_object_replaces_a_generic_card(self):
        sections = [opening(metaphor={"kind": "replaces_crossing", "headline": "x"}, motion_scene="motion-request-flow")]
        attach_opening_demonstration(sections)
        self.assertEqual({"surface": "phone", "subject": "Blinking espresso machine", "icon": "espresso"}, sections[0]["device_demo"])
        self.assertEqual("demo", sections[0]["visual_hint"])
        self.assertNotIn("metaphor", sections[0])
        self.assertNotIn("motion_scene", sections[0])

    def test_proposed_object_must_be_spoken(self):
        terminal = {"text": "Open the terminal and run one command.", "device_demo": {"surface": "screen", "subject": "terminal"}}
        self.assertEqual({"surface": "screen", "subject": "Terminal", "icon": "terminal"}, opening_demonstration(terminal))
        self.assertIsNone(opening_demonstration({**terminal, "device_demo": {"surface": "screen", "subject": "espresso machine"}}))
        # A rewrite that removes the object also removes the picture.
        sections = [{**terminal, "device_demo": {"surface": "screen", "subject": "Terminal"}}]
        sections[0]["text"] = "Run one command."
        attach_opening_demonstration(sections)
        self.assertNotIn("device_demo", sections[0])

    def test_other_topics_keep_their_own_visual(self):
        for section in ({"text": "The model scored 41 on the benchmark."},
                        {"text": "Never point your phone at a password."},
                        {"text": "A phone at the office rings."},
                        {"text": "Your phone camera is aimed at a router.", "benchmark_chart": {"items": []}, "code": "x = 1"}):
            self.assertIsNone(opening_demonstration(section), section)
        router = opening_demonstration({"text": "Your phone camera is aimed at a flashing router while you talk."})
        self.assertEqual(("router", "Flashing router"), (router["icon"], router["subject"]))

    def test_name_and_voice_wait_for_their_words(self):
        section = opening()
        attach_opening_demonstration([section])
        words = [{"text": w, "timeline_start_seconds": i / 2} for i, w in enumerate(SPOKEN.split())]
        section["device_demo"] = device_demo_frames(section, words)
        tokens = SPOKEN.split()
        self.assertEqual(15 * tokens.index("blinking"), section["device_demo"]["subject_frame"])
        self.assertEqual(15 * tokens.index("listen,"), section["device_demo"]["voice_frame"])
        self.assertEqual(section["device_demo"], device_demo_frames(section, words))

    def test_thumbnail_uses_the_same_object(self):
        section = opening()
        attach_opening_demonstration([section])
        for category in ("technical_explainer", "model_release"):
            hero = extract_thumbnail_hero_data([section], title="Live video", request_category=category)
            self.assertEqual({"subject": "espresso", "context": "camera"}, hero["demonstration"])

    def test_qr_code_is_not_programming_code(self):
        for text in ("Point your phone at the QR code", "a fake qr-code sticker", "scan the QR"):
            self.assertEqual("qr", subject_icon(text))
        self.assertEqual("code", subject_icon("Step through the code in a debugger"))

    def test_renderer_knows_every_subject(self):
        source = (ROOT / "video-factory/remotion/src/demoSubjects.ts").read_text()
        table = source.split("demoSubjects = {", 1)[1].split("}", 1)[0]
        self.assertEqual({*SUBJECTS, OTHER_SUBJECT}, set(re.findall(r"(\w+):", table)))


class Metaphor(unittest.TestCase):
    def test_incomplete_cards_are_dropped_and_two_items_become_labels(self):
        card = {"kind": "replaces_crossing", "headline": "Help"}
        self.assertIsNone(_sanitize_metaphor(card))
        self.assertIsNone(_sanitize_metaphor({**card, "items": ["One", "Two", "Three"]}))
        both = _sanitize_metaphor({**card, "items": ["Typed turns", "Live camera"]})
        self.assertEqual(("Typed turns", "Live camera"), (both["legacy_label"], both["modern_label"]))
        self.assertIsNone(_sanitize_metaphor({"kind": "radial_timer", "headline": "Wait"}))
        self.assertIsNone(_sanitize_metaphor({"kind": "ratio_strip", "headline": "Share"}))
        strip = _sanitize_metaphor({"kind": "ratio_strip", "headline": "Share", "items": ["A", "B", "C"]})
        self.assertEqual((3, 3), (strip["ratio_total"], strip["ratio_filled"]))


class Render(unittest.TestCase):
    def check(self, sections, **extra):
        report = run_ssr_contract_check({"title": "Live Help", "sections": sections, **extra},
                                        remotion_dir=ROOT / "video-factory/remotion")
        if report["ssr_status"] == "skipped":
            self.skipTest("Node renderer unavailable")
        return report

    def test_object_is_visible_in_both_formats_and_missing_labels_fail(self):
        section = opening()
        attach_opening_demonstration([section])
        for extra in ({}, {"aspect_ratio": "9:16"}, {"theme_palette": "studio-cobalt"}, {"theme_palette": "studio-cobalt", "aspect_ratio": "9:16"}):
            report = self.check([section], **extra)
            self.assertEqual("pass", report["ssr_status"], report)
            self.assertGreater(report["demonstration_checks"], 0)
        broken = self.check([opening(metaphor={"kind": "replaces_crossing", "headline": "Help"})])
        self.assertIn("ssr_render_exception", [a["code"] for a in broken["anomalies"]])


if __name__ == "__main__":
    unittest.main()
