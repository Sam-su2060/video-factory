"""A finished video says whether it is ready, and why not, without touching upload approval."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "video-factory/app"), str(ROOT / "scripts")]
import video_factory_studio as studio
from video_factory.stages.critic import cited_claim_gaps
from video_factory.stages.delivery import delivery_review

WORDS = "It beat 4 of 5 tests and OpenAI added 15 new voices".split()
CLEAN = {
    "timeline": {"fps": 30, "sections": [
        {"id": "s1", "audio_start_frame": 15, "spoken_text": "Hello there", "words": []},
        {"id": "s2", "audio_start_frame": 2100, "spoken_text": " ".join(WORDS),
         "words": [{"text": w, "timeline_start_seconds": 70 + i} for i, w in enumerate(WORDS)]}]},
    "av_review": {"sections": [{"id": "s1", "audio": "pass"}, {"id": "s2", "audio": "pass"}],
                  "cue_review": {"ssr_status": "pass", "blank_visuals": []},
                  "narration": {"words_per_minute": 155.0, "fast_sections": [], "section_wpm": {"s1": 150, "s2": 160},
                                "target_seconds": 150, "duration_seconds": 153.7, "trailing_silence_seconds": 1.2}},
    "alignment": {"sections": [{"speech_check": {"status": "not_applicable"}}, {"speech_check": {"status": "no_discrepancy"}}]},
    "verification": {"final_report": {"anomalies": []}, "meaning_review": {"status": "reviewed"}},
    "text_findings": [], "claim_gaps": [], "seo_review": {"status": "reviewed"}, "claims_checked": True, "media_ok": True, "probe_expected": True}


class Review(unittest.TestCase):
    def codes(self, edit):
        facts = copy.deepcopy(CLEAN)
        edit(facts)
        return {r["code"]: r for r in delivery_review(**facts)["reasons"]}

    def test_clean_video_is_ready(self):
        self.assertEqual({"version": 1, "state": "ready", "reason_count": 0, "reasons": []}, delivery_review(**copy.deepcopy(CLEAN)))

    def test_spelling_differences_and_repaired_numbers_stay_ready(self):
        def edit(f):
            f["alignment"]["sections"][1] = {"speech_check": {"status": "review", "missing_names": ["OpenAI"]},
                                            "number_check": {"status": "repaired", "first_take": ["15"]}}
        self.assertEqual({}, self.codes(edit))

    def test_each_open_problem_has_a_reason(self):
        review = lambda f: f["av_review"]
        cases = {
            "media": lambda f: f.update(media_ok=False),
            "facts_not_checked": lambda f: f.update(claims_checked=False),
            "unsupported_text": lambda f: f.update(text_findings=[{"section_index": 0, "path": "section_title", "values": ["zero-delay"]}]),
            "claim_source_gap": lambda f: f.update(claim_gaps=[["1.2", "gpt-live-1.2"]]),
            "unsupported_meaning": lambda f: f["verification"]["final_report"]["anomalies"].append(
                {"code": "unsupported_meaning", "severity": "error", "section_id": "s2"}),
            "plan_errors": lambda f: f["verification"]["final_report"]["anomalies"].append({"code": "thin_panel", "severity": "error"}),
            "meaning_not_reviewed": lambda f: f["verification"].update(meaning_review={"status": "budget_exceeded"}),
            "metadata_not_reviewed": lambda f: f.update(seo_review={"status": "not_enabled"}),
            "numbers_not_checked": lambda f: f.update(alignment=None),
            "audio_match": lambda f: review(f)["sections"][1].update(audio="silent_window"),
            "pace": lambda f: review(f)["narration"].update(words_per_minute=172.3),
            "fast_section": lambda f: review(f)["narration"].update(fast_sections=["s2"], section_wpm={"s2": 181}),
            "length": lambda f: review(f)["narration"].update(duration_seconds=136.7),
            "silent_ending": lambda f: review(f)["narration"].update(trailing_silence_seconds=5.8),
            "picture_not_checked": lambda f: review(f).pop("cue_review"),
            "blank_scene": lambda f: review(f)["cue_review"].update(blank_visuals=[{"section_id": "s2", "start_frame": 2100, "end_frame": 2355}]),
        }
        for code, edit in cases.items():
            with self.subTest(code):
                self.assertEqual({code}, set(self.codes(edit)))

    def test_a_cited_claim_must_match_its_quoted_source(self):
        claims = [{"claim_id": "a", "text": "Model-1.2 adds 15 voices.", "supports": [{"excerpt": "We added 15 voices."}]},
                  {"claim_id": "b", "text": "Model-1.2 is out.", "supports": [{"excerpt": "Model-1.2 is out."}]},
                  {"claim_id": "c", "text": "It costs $9.", "supports": [{"excerpt": "Prices vary."}]}]
        self.assertEqual([["1.2", "model-1.2"]], cited_claim_gaps([{"claim_ids": ["a", "b"]}, {}], claims))

    def test_reasons_point_to_the_moment(self):
        number = self.codes(lambda f: f["alignment"]["sections"].__setitem__(1, {"number_check": {"status": "listen", "first_take": ["15"]}}))
        self.assertEqual("Listen to the number 15 (1:19)", number["listen_to_number"]["message"])
        blank = self.codes(lambda f: f["av_review"]["cue_review"].update(blank_visuals=[{"section_id": "s2", "start_frame": 2100, "end_frame": 2355}]))
        self.assertEqual("The main visual is empty for 8.5s (1:10)", blank["blank_scene"]["message"])

    def test_a_requested_speed_is_not_a_defect(self):
        def edit(f):
            f["pace_requested"] = True
            f["av_review"]["narration"].update(words_per_minute=190, fast_sections=["s2"])
        self.assertEqual({}, self.codes(edit))


class Studio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.job = Path(tmp.name) / "job_1122aabb"
        self.job.mkdir()
        self.reader = studio.JobReader(Path(tmp.name), public_url="https://studio.example")

    def message(self, review, **status):
        (self.job / "request.json").write_text(json.dumps({"topic": "Voices & <faces>"}))
        (self.job / "status.json").write_text(json.dumps({"status": "completed", "delivery_review": review, **status}))
        text, _ = studio._build_telegram_caption({"event": "completed", "job_id": "job_1122aabb"}, job_reader=self.reader,
                                                public_url="https://studio.example")
        return self.reader.get_job("job_1122aabb"), text

    def test_needs_review_lists_reasons_and_never_grants_upload(self):
        reasons = [{"code": "x", "message": f"Reason {i} <b>", "seconds": i} for i in range(6)]
        detail, text = self.message({"state": "needs_review", "reasons": reasons, "reason_count": 6})
        self.assertTrue(text.startswith("<b>Video Needs Review</b>"))
        self.assertIn("• Reason 0 &lt;b&gt;", text)
        self.assertIn("2 more in Studio", text)
        self.assertNotIn("Video Ready", text)
        self.assertEqual(6, len(detail["delivery_review"]["reasons"]))
        self.assertIs(False, detail["qc"]["upload_eligible"])

    def test_ready_and_unchecked(self):
        detail, text = self.message({"state": "ready", "reasons": [], "reason_count": 0})
        self.assertTrue(text.startswith("<b>Video Ready</b>"))
        self.assertIs(False, detail["qc"]["upload_eligible"])
        detail, text = self.message(None)
        self.assertTrue(text.startswith("<b>Video Rendered, Not Checked</b>"))
        self.assertIsNone(detail["delivery_review"])

    def test_listed_reasons_override_ready_and_long_ones_keep_the_link(self):
        long = [{"message": "&" * 190} for _ in range(4)]
        detail, text = self.message({"state": "ready", "reasons": long, "reason_count": 4})
        self.assertEqual("needs_review", detail["delivery_review"]["state"])
        self.assertLessEqual(len(text), 900)
        self.assertTrue(text.endswith("Open Tailnet Preview</a>"))


if __name__ == "__main__":
    unittest.main()
