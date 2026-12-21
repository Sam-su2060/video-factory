"""Detected script problems must reach a correction. Provider replies are fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_factory.claims import claim_id_for_text, compact_claim_catalog, script_claims
from video_factory.stages import critic, semantic
from video_factory.stages.spend import CorrectionSpend
from test_video_style_server import load_server_module

PRICES = json.dumps({"google/gemini-3.8-flash": {"input_per_million": 0.825, "output_per_million": 4.125}})


def claim(text, excerpt=None):
    return {"claim_id": claim_id_for_text(text), "text": text,
            "supports": [{"source_id": "src_" + "a" * 24, "excerpt": excerpt or text}]}


CLAIMS = [
    claim("Acme Live 1.2 listens, speaks and sees through a camera.", "Acme Live 1.2 can see through your camera. It beat rivals on 4 of 5 tests."),
    claim("Acme added 15 new voices, bringing the total to 41.", "We added 15 new voices, for a total of 41 unique voices."),
    claim("The camera is only active when live video is turned on."),
]


def section(sid, title, text, points=("Camera feed", "Spoken answers"), ids=(1,)):
    return {"id": sid, "section_title": title, "visual_hint": "concept", "content_kind": "factual",
            "claim_ids": [CLAIMS[n - 1]["claim_id"] for n in ids], "duration_seconds": 20.0, "text": text, "key_points": list(points)}


GOOD = "Acme Live 1.2 uses the camera feed to see the room while it keeps listening. Spoken answers arrive as you work, so both hands stay free for the repair in front of you."
BAD = "An always active camera means you should watch the camera feed closely. Spoken answers arrive as you work, so check which apps are open before you begin a repair in the kitchen."
FIXED = "The camera is only active when live video is turned on, so you control the camera feed. Spoken answers arrive as you work, so check which apps are open before you begin a repair."


def reply(payload, finish="stop"):
    content = payload if isinstance(payload, str) else json.dumps(payload)
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish, message=SimpleNamespace(content=content, refusal=None))],
                           usage=SimpleNamespace(prompt_tokens=2000, completion_tokens=200))


class TextRules(unittest.TestCase):
    def test_only_material_values_are_reported(self):
        evidence = critic.claim_evidence(CLAIMS)
        for text in ("Zero-Delay Help", "It costs $20", "Version 1.3 of Acme Live 1.3", "42 voices", "30% faster", "Guaranteed results"):
            self.assertTrue(critic.material_unsupported(text, evidence), text)
        for text in ("Four steps to a fix", "A zero-day patch", "41 voices in total", "Acme Live 1.2", "4 of 5 tests"):
            self.assertEqual([], critic.material_unsupported(text, evidence), text)

    def test_plain_title_removes_only_the_unsupported_words(self):
        evidence = critic.claim_evidence(CLAIMS)
        self.assertEqual("==Split-Screen== Help",
                         critic.plain_title({"section_title": "Zero-Delay ==Split-Screen== Help"}, evidence))
        self.assertEqual("Camera feed", critic.plain_title({"section_title": "Unlimited", "key_points": ["Camera feed"]}, evidence))

    def test_final_report_accepts_a_value_from_the_cited_excerpt(self):
        facts, _ = critic.claim_evidence([CLAIMS[0]])
        self.assertTrue(critic.numeric_facts("4 of 5 tests") <= facts)


class ClaimSelection(unittest.TestCase):
    def test_writer_receives_claims_past_the_old_limit_of_eight(self):
        many = [claim(f"Fact number {n} about storage.") for n in range(1, 12)] + [claim("The camera stays off by default.")]
        self.assertEqual(many, script_claims(many))

    def test_over_the_limit_requested_points_win_and_order_is_kept(self):
        many = [claim(f"Fact {n} about storage.") for n in range(1, 24)] + [claim("The camera stays off by default.")]
        kept = script_claims(many, None, ["camera privacy"])
        self.assertEqual(16, len(kept))
        self.assertEqual(many[-1], kept[-1])
        self.assertEqual(many[:15], kept[:15])

    def test_saved_script_keeps_the_claims_it_was_written_with(self):
        many = [claim(f"Fact {n} about storage.") for n in range(1, 12)]
        saved = {"claim_catalog": compact_claim_catalog(many[:8])}
        self.assertEqual(many[:8], script_claims(many, saved))
        for damaged in ([], compact_claim_catalog(many[:3]), compact_claim_catalog(many[2:10])):
            self.assertEqual(many, script_claims(many, {"claim_catalog": damaged}))


class Spending(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.job = Path(self.dir.name)

    def test_limit_is_shared_by_every_attempt_of_a_job(self):
        spend = CorrectionSpend(self.job, "0.02", PRICES)
        self.assertIsNotNone(spend.reserve("review", "google/gemini-3.8-flash", "x" * 100, 4096))
        again = CorrectionSpend(self.job, "0.02", PRICES)
        self.assertEqual(spend.total, again.total)
        self.assertIsNone(again.reserve("review", "google/gemini-3.8-flash", "x" * 100, 4096))
        self.assertEqual("limit_reached", again.denial)

    def test_reported_usage_replaces_the_reservation_and_missing_usage_does_not(self):
        spend = CorrectionSpend(self.job, "0.10", PRICES)
        call = spend.reserve("review", "google/gemini-3.8-flash", "x", 4096)
        reserved = spend.total
        spend.settle(call, SimpleNamespace(usage=None))
        self.assertEqual(reserved, spend.total)
        spend.settle(call, reply({}))
        self.assertEqual("0.002475", str(spend.total.normalize()))

    def test_off_unpriced_or_damaged_records_refuse_calls(self):
        self.assertIsNone(CorrectionSpend(self.job, "0", PRICES).reserve("r", "google/gemini-3.8-flash", "x", 1))
        self.assertIsNone(CorrectionSpend(self.job, "0.10", "{}").reserve("r", "google/gemini-3.8-flash", "x", 1))
        (self.job / "correction_spend.json").write_text('{"calls": 3}')
        self.assertIsNone(CorrectionSpend(self.job, "0.10", PRICES).reserve("r", "google/gemini-3.8-flash", "x", 1))


class MeaningContract(unittest.TestCase):
    def setUp(self):
        self.packet = semantic.prepare_meaning_packet([section("s1", "==Live== Help", BAD)], CLAIMS)

    def test_exact_quotes_are_accepted_and_invented_ones_are_not(self):
        real = {"section": "s1", "quote": "always active camera", "reason": "Only active when turned on."}
        fake = {**real, "quote": "camera records everything"}
        self.assertEqual([real], semantic.validate_meaning_response({"reviewed": ["s1"], "findings": [real, fake]}, self.packet))
        with self.assertRaises(semantic.SemanticReviewError):
            semantic.validate_meaning_response({"reviewed": ["s1"], "findings": [fake]}, self.packet)

    def test_incomplete_coverage_is_not_a_pass(self):
        for data in ({"reviewed": [], "findings": []}, {"findings": []}, [], {"reviewed": ["s1", "s9"], "findings": []}):
            with self.assertRaises(semantic.SemanticReviewError):
                semantic.validate_meaning_response(data, self.packet)

    def test_packet_holds_excerpts_and_on_screen_copy(self):
        self.assertIn("It beat rivals on 4 of 5 tests.", self.packet["claims"][0]["excerpts"][0])
        self.assertIn("Camera feed", self.packet["sections"][0]["on_screen"])
        self.assertEqual("Live Help", self.packet["sections"][0]["title"])


class RepairLoop(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.job = Path(self.dir.name) / "job_aaaa1111"
        self.job.mkdir()
        self.server = load_server_module()

    def run_gate(self, sections, replies, *, budget="0.10", title="Acme Live camera", subtitle="Live help"):
        self.calls = []

        def complete(_client, **kwargs):
            self.calls.append(kwargs)
            answer = replies.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        server = self.server
        spend = CorrectionSpend(self.job, budget, PRICES)
        self.script = {"title": title, "subtitle": subtitle, "sections": sections}
        with patch.object(server, "SEMANTIC_CRITIC_MODEL", "google/gemini-3.8-flash"), \
             patch.object(server, "make_openrouter_client", return_value=MagicMock()), \
             patch.object(server, "get_script_candidates", return_value=[(MagicMock(), "google/gemini-3.8-flash", "openrouter")]), \
             patch.object(server, "_create_openrouter_completion", side_effect=complete):
            return server._run_gate1_verification_loop(
                self.job.name, self.job, topic="Acme Live camera", duration_minutes=0.5, script_data=self.script,
                script_sections=sections, claim_catalog=compact_claim_catalog(CLAIMS), openai_api_key="test-key",
                requested_script_model="", effective_reasoning_effort="high", effective_spine="how_it_works",
                effective_three_pilot_enabled=False, effective_motion_enabled=False, request_category="technical_explainer",
                telemetry=None, run_ssr=False, words_per_second=2.6, evidence_claims=CLAIMS, spend=spend)

    def codes(self, artifact):
        return {a["code"] for a in artifact["final_report"]["anomalies"]}

    def test_reversed_meaning_is_repaired_and_reviewed_again(self):
        sections = [section("s1", "Live Help", GOOD), section("s2", "Camera Privacy", BAD, ids=(3,))]
        before = deepcopy(sections)
        out, artifact = self.run_gate(sections, [
            reply({"reviewed": ["video_title", "s1", "s2"], "findings": [
                {"section": "s2", "quote": "always active camera", "reason": "The camera is only active when turned on."}]}),
            reply({"sections": [{"id": "s2", "text": FIXED, "key_points": ["Camera feed", "Spoken answers"]}]}),
            reply({"reviewed": ["s2"], "findings": []}),
        ])
        self.assertEqual(FIXED, out[1]["text"])
        self.assertEqual(before[0]["text"], out[0]["text"])
        self.assertEqual(before, sections)
        self.assertIn("unsupported_meaning", [a["code"] for a in artifact["initial_anomalies"]])
        self.assertNotIn("unsupported_meaning", self.codes(artifact))
        self.assertEqual("reviewed", artifact["meaning_review"]["status"])
        self.assertEqual(["s2"], [s["id"] for s in json.loads(self.calls[2]["messages"][1]["content"])["sections"]])
        # High effort used to consume the whole reply allowance.
        self.assertNotEqual("high", self.calls[1]["reasoning_effort"])
        self.assertEqual(3, len(json.loads((self.job / "correction_spend.json").read_text())["calls"]))

    def test_unsupported_number_is_repaired_without_the_paid_review(self):
        wrong = GOOD + " It speaks in 60 voices."
        out, artifact = self.run_gate([section("s1", "Live Help", wrong)], [
            reply({"sections": [{"id": "s1", "text": GOOD + " It speaks in 41 voices."}]})], budget="0")
        self.assertIn("41 voices", out[0]["text"])
        self.assertNotIn("unsupported_text", self.codes(artifact))
        self.assertEqual("not_enabled", artifact["meaning_review"]["status"])

    def test_a_later_partial_review_does_not_clear_a_failed_full_review(self):
        wrong = GOOD + " It speaks in 60 voices."
        _, artifact = self.run_gate([section("s1", "Live Help", GOOD), section("s2", "Live Help", wrong)], [
            reply("not json"),
            reply({"sections": [{"id": "s2", "text": GOOD + " It speaks in 41 voices."}]}),
            reply({"reviewed": ["s2"], "findings": []}),
        ])
        self.assertEqual(["s2"], [s["id"] for s in json.loads(self.calls[2]["messages"][1]["content"])["sections"]])
        self.assertEqual("invalid_response_json", artifact["meaning_review"]["status"])

    def test_damaged_spend_record_blocks_the_repair_call(self):
        (self.job / "correction_spend.json").write_text('{"calls": "damaged"}')
        wrong = GOOD + " It speaks in 60 voices."
        out, artifact = self.run_gate([section("s1", "Live Help", wrong)], [
            reply({"sections": [{"id": "s1", "text": GOOD + " It speaks in 41 voices."}]})])
        self.assertEqual([], self.calls)
        self.assertIn("60 voices", out[0]["text"])
        self.assertIn("repair_not_run:invalid_spend_policy_or_record", artifact["repaired_actions"])

    def test_a_timed_out_repair_is_retried_once_and_both_attempts_are_reserved(self):
        wrong = GOOD + " It speaks in 60 voices."
        out, _ = self.run_gate([section("s1", "Live Help", wrong)], [
            reply("not json"),
            TimeoutError("provider timed out"),
            reply({"sections": [{"id": "s1", "text": GOOD + " It speaks in 41 voices."}]}),
            reply({"reviewed": ["s1"], "findings": []}),
        ])
        self.assertIn("41 voices", out[0]["text"])
        purposes = [c["purpose"] for c in json.loads((self.job / "correction_spend.json").read_text())["calls"]]
        self.assertEqual(["meaning_review", "script_repair", "script_repair", "meaning_review"], purposes)

    def test_a_rejected_repair_request_is_not_retried(self):
        wrong = GOOD + " It speaks in 60 voices."
        rejected = ValueError("bad request")
        out, _ = self.run_gate([section("s1", "Live Help", wrong)], [reply("not json"), rejected])
        self.assertIn("60 voices", out[0]["text"])
        self.assertEqual(2, len(self.calls))

    def test_title_promise_is_removed_without_any_call(self):
        out, artifact = self.run_gate([section("s1", "Zero-Delay ==Live== Help", GOOD)], [], budget="0",
                                      title="Zero-Delay Acme Live Help", subtitle="Guaranteed answers")
        self.assertEqual("==Live== Help", out[0]["section_title"])
        self.assertEqual("Acme Live Help", self.script["title"])
        self.assertEqual("", self.script["subtitle"])
        self.assertIn("plain_title:s1", artifact["repaired_actions"])

    def test_failed_repair_keeps_the_original_and_stays_failed(self):
        out, artifact = self.run_gate([section("s1", "Camera Privacy", BAD, ids=(3,))], [
            reply({"reviewed": ["video_title", "s1"], "findings": [
                {"section": "s1", "quote": "always active camera", "reason": "Only active when on."}]}),
            reply('{"sections": [{"id": "s1", "te', finish="length")])
        self.assertEqual(BAD, out[0]["text"])
        self.assertEqual("fail", artifact["status"])
        self.assertIn("unsupported_meaning", self.codes(artifact))

    def test_failed_review_is_recorded_and_does_not_stop_the_job(self):
        _, artifact = self.run_gate([section("s1", "Live Help", GOOD)], [reply("not json")])
        self.assertEqual("invalid_response_json", artifact["meaning_review"]["status"])

    def test_spending_limit_stops_the_repair_call(self):
        _, artifact = self.run_gate([section("s1", "Camera Privacy", BAD, ids=(3,))], [
            reply({"reviewed": ["video_title", "s1"], "findings": [
                {"section": "s1", "quote": "always active camera", "reason": "Only active when on."}]})], budget="0.0155")
        self.assertEqual(1, len(self.calls))
        self.assertIn("repair_not_run:limit_reached", artifact["repaired_actions"])


class SeoCopy(unittest.TestCase):
    def test_only_unsupported_fields_return_to_the_plain_version(self):
        with tempfile.TemporaryDirectory() as folder:
            server = load_server_module()
            script = {"title": "Acme Live camera", "subtitle": "How it sees", "sections": [section("s1", "Live Help", GOOD)]}
            seo = {**server._build_seo_metadata(script, "Acme Live", 1), "seo_source": "llm", "youtube_title": "Acme Live: 10x Faster",
                   "pinned_comment": "Would you let an always active camera watch you?", "youtube_description": "A look at live help.\n\nChapters\n00:00 Live Help\n00:22 End"}
            finding = {"section": "pinned_comment", "quote": "always active camera", "reason": "Only active when on."}
            fields = ["youtube_description", "pinned_comment", "youtube_tags", "thumbnail_text"]
            with patch.object(server, "SEMANTIC_CRITIC_MODEL", "google/gemini-3.8-flash"), \
                 patch.object(server, "make_openrouter_client", return_value=MagicMock()), \
                 patch.object(server, "_create_openrouter_completion", return_value=reply({"reviewed": fields, "findings": [finding]})):
                result, record = server._ground_seo_copy(seo, script, "Acme Live", 1, CLAIMS,
                                                         CorrectionSpend(Path(folder), "0.10", PRICES), "key")
            self.assertEqual("reviewed", record["status"])
            self.assertEqual({"youtube_title", "pinned_comment"}, {r["field"] for r in record["reverted"]})
            self.assertEqual("Acme Live camera", result["youtube_title"])
            self.assertNotIn("always active", result["pinned_comment"])
            self.assertEqual(seo["youtube_description"], result["youtube_description"])


if __name__ == "__main__":
    unittest.main()
