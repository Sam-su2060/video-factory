"""True claims must survive the number check, and invented ones must not. Cases come from archived research."""
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.stages.critic import claim_evidence, material_unsupported, unsupported_claim_numbers
from video_factory.stages.research import build_research_ledger, make_source_document, validated_claims
from video_factory.stages.verifier import run_ssr_contract_check

OWNERS = {"acme.example": "acme"}
TABLE = ("Scores below come from the vendor.\n\n| Test | Acme-6.3 Nova | Beta Fable 5.2 |\n| --- | --- | --- |\n"
         "| Code Test 2.0 | 48.4% $7.78 | 48.8% $43.37 |\n\n"
         "Acme-Live-1.2 is available today.\n\nEven in noisy rooms, the model can tell speakers apart.\n\n"
         "Our agent processed over **5 million alerts** last year.")
ROW = "| Code Test 2.0 | 48.4% $7.78 | 48.8% $43.37 |"


def ledger(text, excerpt, page=TABLE):
    document = make_source_document({"url": "https://acme.example/a", "title": "Acme"}, page, retrieval_method="jina_reader",
                                    retrieved_at="2026-12-20T00:00:00Z", preferred_domains=(), source_owners=OWNERS)
    return build_research_ledger("t", "q", [document], {"claims": [{"text": text, "supports": [
        {"source_id": document["source_id"], "excerpt": excerpt}]}]}, min_corroboration=1, source_owners=OWNERS, require_numeric_support=True)


class ClaimNumbers(unittest.TestCase):
    def test_formatting_and_wording_do_not_reject_true_claims(self):
        for text, excerpt in (
            ("It processed over 5 million alerts.", "processed over **5 million alerts** last year"),
            ("It was a zero-day exploit built with AI.", "the first case of a zeroday exploit built with AI"),
            ("Nova had the highest score of the three at 71.7%.", "Nova scored 71.7%"),
            ("The task cost 39 cents.", "The task cost $0.39"),
        ):
            self.assertEqual([], unsupported_claim_numbers(text, [{"excerpt": excerpt}]), text)

    def test_wrong_values_are_still_rejected(self):
        for text, excerpt in (
            ("It processed over 5 million alerts.", "processed 5 million alerts last year"),
            ("It processed over 6 million alerts.", "processed over **5 million alerts** last year"),
            ("The task cost 93 cents.", "The task cost $0.39"),
            ("The task cost 39 cents.", "The task took 39 steps"),
            ("The three voices are new.", "We added 15 new voices"),
            ("It took the five minutes.", "It took 9 minutes"),
            ("Three engines failed.", "Two engines failed"),
        ):
            self.assertTrue(unsupported_claim_numbers(text, [{"excerpt": excerpt}]), text)

    def test_a_denied_promise_is_not_a_promise(self):
        evidence = claim_evidence([])
        for text in ("That is not a guaranteed fix.", "Access isn't unlimited.", "It is never guaranteed."):
            self.assertEqual([], material_unsupported(text, evidence), text)
        for text in ("A guaranteed fix.", "Not slow, guaranteed.", "Enjoy zero delay."):
            self.assertTrue(material_unsupported(text, evidence), text)


class ProductNames(unittest.TestCase):
    def test_the_page_names_the_product_so_the_passage_is_cited(self):
        for text, excerpt, named in (
            ("Acme-Live-1.2 can tell speakers apart in noisy rooms.", "Even in noisy rooms, the model can tell speakers apart.", "Acme-Live-1.2"),
            ("On Code Test 2.0, Beta Fable 5.2 scored 48.8% and Acme-6.3 Nova scored 48.4%.", ROW, "| Test | Acme-6.3 Nova | Beta Fable 5.2 |"),
        ):
            result = ledger(text, excerpt)
            self.assertEqual([text], [c["text"] for c in result["claims"]], result["unverified"])
            supports = result["claims"][0]["supports"]
            self.assertIn(named, supports[-1]["excerpt"])
            self.assertTrue(all(TABLE[s["start"]:s["end"]] == s["excerpt"] for s in supports))
            # A saved job is checked again from its stored passages.
            self.assertEqual(result["claims"], validated_claims(result, min_corroboration=1, source_owners=OWNERS))

    def test_names_never_excuse_other_numbers_or_versions(self):
        quote = "Even in noisy rooms, the model can tell speakers apart."
        for text in ("Acme-Live-1.3 can tell speakers apart.", "Acme-Live-1 can tell speakers apart.",
                     "Acme-Live-1.2 can tell 14 speakers apart.", "Acme-Live-1.2 is right 48.4% of the time.",
                     "Since 2031 the model can tell speakers apart."):
            result = ledger(text, quote, TABLE + " Launched in 2031.")
            self.assertEqual([], result["claims"], text)
            self.assertIn("claim_excerpt_numbers", result["unverified"][0]["reasons"])


class OpeningReveal(unittest.TestCase):
    def test_a_motion_panel_after_the_opening_card_is_not_a_regression(self):
        target = {"motion_variant": "motion-request-flow", "three_pilot_enabled": False, "total_key_points": 3}
        beats = [{"scene": "cold-open-hook", "beat_type": "cold-open-hook", "anchor_id": "a0", "start_frame": 0, "end_frame": 150,
                  "focal_target": {"headline": "The ==Blocked== Merge", "key_point_index": 0}}] + [
                 {"scene": "motion-request-flow", "beat_type": "motion-request-flow", "anchor_id": f"a{i}", "start_frame": 150 * i, "end_frame": 150 * i + 150,
                  "focal_target": {**target, "key_point_index": i}} for i in (1, 2)]
        section = {"id": "s1", "section_title": "The ==Blocked== Merge", "visual_hint": "motion", "visual_icon": "bell",
                   "content_kind": "illustrative", "text": "A merge is blocked.", "duration_seconds": 15,
                   "key_points": ["Retry ticket", "Flaky test", "Local test"], "beats": beats}
        result = run_ssr_contract_check({"title": "Merge", "sections": [section], "total_duration_frames": 450,
                                          "render_timing": {"sections": [{"start_frame": 0, "end_frame": 450}]}}, remotion_dir=ROOT / "video-factory/remotion")
        if result["ssr_status"] == "skipped":
            self.skipTest("Node renderer unavailable")
        self.assertNotIn("ui_progressive_reveal_regression", [a["code"] for a in result["anomalies"]])
        self.assertEqual(3, result["beats_checked"])


class ModelWiring(unittest.TestCase):
    def test_every_configured_model_is_priced_and_passed_to_the_container(self):
        unit = (ROOT / "systemd/video-factory.service").read_text()
        values = dict(re.findall(r"^Environment='?(VIDEO_FACTORY_\w+)=(.*?)'?$", unit, re.M))
        prices = json.loads(values["VIDEO_FACTORY_REWRITE_MODEL_PRICES"])
        for name in ("OPENROUTER_MODEL", "CRITIC_MODEL", "DECISION_MODEL", "POLISH_MODEL"):
            self.assertIn(values["VIDEO_FACTORY_" + name], prices, name)
            self.assertIn(f"--env VIDEO_FACTORY_{name} ", unit)
        # The meaning check should not share its writer's maker.
        self.assertNotEqual(*(values["VIDEO_FACTORY_" + n].split("/")[0] for n in ("OPENROUTER_MODEL", "CRITIC_MODEL")))


if __name__ == "__main__":
    unittest.main()
