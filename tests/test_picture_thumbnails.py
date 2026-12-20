"""Automatic thumbnails: a picture of the subject, a headline that makes sense, and a different look each time."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "video-factory/app"), str(ROOT / "tests")]

from test_topic_thumbnail_and_operator_upload import FAKE_PNG  # noqa: E402
from test_verified_corrections import CLAIMS, GOOD, section  # noqa: E402
from test_video_style_server import load_server_module  # noqa: E402
from video_factory import seo as seo_module  # noqa: E402
from video_factory.stages import thumbnail as stage  # noqa: E402
from video_factory.stages.timeline import JobTelemetry  # noqa: E402

TOPIC = "Why your phone slows down charging after 80 percent, and whether stopping at 80 really protects the battery"
SCRIPT = {"title": "Why Charging Slows Near 80% and When to Stop There", "sections": []}


class Headline(unittest.TestCase):
    def ground(self, text, **extra):
        return seo_module.ground_thumbnail_copy({"thumbnail_text": text, **extra}, SCRIPT, TOPIC)["thumbnail_text"]

    def test_a_number_from_the_question_itself_is_allowed(self):
        self.assertEqual("STOP AT 80%?", self.ground("STOP AT 80%?"))

    def test_a_rejected_headline_uses_a_spare_one_before_the_title(self):
        self.assertEqual("UNPLUG EARLY?", self.ground("LASTS 3 YEARS", thumbnail_text_alternates=["2X LIFE", "Unplug early?"]))

    def test_the_tail_of_a_title_is_not_a_headline(self):
        for text in ("LASTS 3 YEARS", "40% MORE LIFE"):
            self.assertNotIn(self.ground(text), ("TO STOP THERE", text))

    def test_the_metadata_check_prefers_a_spare_headline_too(self):
        server = load_server_module()
        script = {"title": "Acme Live camera", "sections": [section("s1", "Live Help", GOOD)]}
        seo = {**server._build_seo_metadata(script, "Acme Live", 1), "seo_source": "llm",
               "thumbnail_text": "10X FASTER", "thumbnail_text_alternates": ["99% cheaper", "Who is watching?"]}
        result, record = server._ground_seo_copy(seo, script, "Acme Live", 1, CLAIMS, None, "")
        self.assertEqual("WHO IS WATCHING?", result["thumbnail_text"])
        self.assertEqual(["thumbnail_text"], [r["field"] for r in record["reverted"]])


class Tags(unittest.TestCase):
    def test_hashtags_come_from_search_phrases_not_stray_title_words(self):
        baseline = seo_module._build_seo_metadata(SCRIPT, TOPIC, 2)
        merged = seo_module._merge_seo_metadata(baseline, {
            "youtube_description": "A short look.",
            "youtube_tags": ["phone charging", "battery health", "80 percent limit", "fast charging", "is it bad to charge overnight", "iphone"]})
        self.assertEqual(["#PhoneCharging", "#BatteryHealth", "#FastCharging", "#Iphone"], merged["hashtags"])
        self.assertIn("#PhoneCharging #BatteryHealth", merged["youtube_description"])
        self.assertNotIn("There", merged["youtube_tags"])


class Look(unittest.TestCase):
    def test_automatic_layouts(self):
        pick = lambda hero, category="technical_explainer", recent=None: stage.resolve_thumbnail_layout(
            "auto", hero_data=hero, request_category=category, recent_layouts=recent)
        self.assertEqual("ai_hybrid", pick({"kind": "points"}))
        self.assertEqual("bold_banner", pick({"kind": "points"}, recent=["ai_hybrid"]))
        self.assertEqual("data_hero", pick({"kind": "bars"}))
        self.assertEqual("split_vs", pick({"kind": "points", "left_label": "A", "right_label": "B"}, "head_to_head_comparison"))
        self.assertEqual("auto", stage.resolve_effective_thumbnail_mode("", env_default="auto", has_api_key=True))
        self.assertEqual("remotion_data", stage.resolve_effective_thumbnail_mode("auto", env_default="auto", has_api_key=False))

    def test_looks_rotate(self):
        seen = []
        for _ in range(5):
            seen.insert(0, stage.choose_art_style(TOPIC, seen))
        self.assertEqual(5, len(set(seen)))

    def test_a_comparison_shows_both_products(self):
        prompt = stage.build_thumbnail_visual_prompt(topic="Wi-Fi 6E vs Wi-Fi 7", layout="split_vs", art_style="cobalt",
                                                     left_label="WI-FI 6E", right_label="WI-FI 7", llm_visual_prompt="A router beside a phone.")
        self.assertIn("WI-FI 6E on the left and WI-FI 7 on the right", prompt)
        self.assertNotIn("beside a phone", prompt)

    def generate(self, art):
        server = load_server_module()
        props, meta = {}, {}
        with tempfile.TemporaryDirectory() as folder:
            job = Path(folder) / "job_aa11bb22"
            job.mkdir()
            remotion = Path(folder) / "remotion"
            remotion.mkdir()

            def still(_, out, path):
                props.update(json.loads(path.read_text()))
                out.write_bytes(FAKE_PNG)
                return True

            def ffmpeg(cmd, *_, **__):
                Path(cmd[-1]).write_bytes(FAKE_PNG)
                return Mock(returncode=0)

            with patch.object(server, "REMOTION_DIR", remotion), patch.object(server, "run_subprocess", side_effect=ffmpeg), \
                 patch.object(server, "THUMBNAIL_MODE", "auto"), patch.object(server, "OPENROUTER_API_KEY", "fixture"):
                server.generate_thumbnail(job, job / "x.mp4", "STOP AT 80%?", "", topic=TOPIC, meta_out=meta,
                                          recent_art_styles=["emerald"], remotion_still_fn=still, art_fn=art)
        return props, meta

    def test_automatic_mode_makes_a_picture_in_a_fresh_look(self):
        props, meta = self.generate(Mock(return_value=(FAKE_PNG, "png", {"cost": 0.07})))
        self.assertEqual(("ai_hybrid", False), (meta["layout"], meta["fallback_used"]))
        self.assertNotEqual("emerald", meta["art_style"])
        self.assertEqual(stage.THUMBNAIL_ART_STYLES[meta["art_style"]]["accent"], props["art_style"]["accent"])

    def test_one_paid_picture_opens_the_video_and_makes_the_thumbnail(self):
        server = load_server_module()
        art = Mock(return_value=(FAKE_PNG, "png", {"cost": 0.07}))
        still = Mock(side_effect=lambda _, out, __: out.write_bytes(FAKE_PNG) or True)
        with tempfile.TemporaryDirectory() as folder:
            job = Path(folder) / "job_aa11bb22"
            job.mkdir()
            ffmpeg = Mock(side_effect=lambda cmd, *_, **__: Path(cmd[-1]).write_bytes(FAKE_PNG) and Mock(returncode=0))
            with patch.object(server, "REMOTION_DIR", Path(folder)), patch.object(server, "run_subprocess", ffmpeg), \
                 patch.object(server, "THUMBNAIL_MODE", "auto"), patch.object(server, "OPENROUTER_API_KEY", "fixture"):
                kwargs = dict(topic=TOPIC, recent_art_styles=["emerald"], art_fn=art)
                picture = server.generate_thumbnail(job, job / "missing.mp4", "STOP AT 80%?", "", picture_only=True,
                                                    remotion_still_fn=still, **kwargs)
                self.assertEqual(job / "thumbnail_bg.png", picture)
                still.assert_not_called()
                style = json.loads((job / "thumbnail_meta.json").read_text())["art_style"]
                meta = {}
                server.generate_thumbnail(job, job / "x.mp4", "STOP AT 80%?", "", reuse_background=True, meta_out=meta,
                                          remotion_still_fn=still, **{**kwargs, "recent_art_styles": [style]})
        self.assertEqual(1, art.call_count)
        self.assertEqual((True, style), (meta["background_reused"], meta["art_style"]))

    def test_a_drawn_layout_has_no_opening_picture(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as folder:
            job = Path(folder) / "job_aa11bb22"
            job.mkdir()
            with patch.object(server, "OPENROUTER_API_KEY", ""):
                self.assertIsNone(server.generate_thumbnail(job, job / "x.mp4", "Title", "", topic=TOPIC,
                                                            picture_only=True, remotion_still_fn=Mock()))

    def test_a_failed_picture_falls_back_to_a_drawn_layout(self):
        props, meta = self.generate(Mock(side_effect=RuntimeError("openrouter_image_http_503")))
        self.assertEqual(("remotion_data", "data_hero"), (meta["mode"], props["layout"]))
        self.assertNotIn("art_style", props)
        self.assertIn("503", meta["art_fallback"])

    def test_the_picture_cost_is_counted(self):
        telemetry = JobTelemetry.__new__(JobTelemetry)
        telemetry.pricing_version, telemetry.pricing_catalog, telemetry.provider_usage = "v", {}, []
        record = telemetry.record_llm_call(stage="thumbnail", provider="openrouter", model="google/gemini-3.1-flash-image",
                                           response=Mock(usage={"prompt_tokens": 1, "completion_tokens": 2, "cost": 0.0685}))
        self.assertEqual(("0.0685", "estimated"), (record["estimated_cost_usd"], record["cost_status"]))


if __name__ == "__main__":
    unittest.main()
