"""Sentence/identity safety and bounded optional rewrites; no live billing/media."""
from copy import deepcopy
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_factory.stages.narration import (
    FITTER_VERSION, RewriteBudget, sentence_prefix, fit_narration, duration_checks, narration_projection,
    recent_voice_pace, script_word_rate,
    narration_policy, MAX_REWRITE_INPUT_BYTES, MAX_REWRITE_OUTPUT_TOKENS, MAX_REWRITE_RESPONSE_BYTES,
)
from video_factory.state import digest
from video_factory.stages.critic import build_final_text_report
from video_factory.stages.semantic import prepare_semantic_packet
from test_video_style_server import load_server_module, approved_rewrite_budget, approved_rewrite_environment
import test_claim_references as claim_fixtures
import test_final_text_checks as text_fixtures


class SentenceFitTest(unittest.TestCase):
    def test_voice_measurements_normalize_speed_and_exclude_unrelated_or_duplicate_takes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = []
            for idx, changes in enumerate(({}, {"tts_voice": "other"}, {"audio_cached": True},
                                          {"tts_voice_consistent": False}, {"status": "failed"}, {})):
                job = root / f"job_{idx:08x}"
                job.mkdir()
                jobs.append({"job_id": job.name})
                status = dict(status="completed", tts_voice="speaker", tts_provider="kokoro",
                              tts_model="test", tts_voice_consistent=True)
                (job / "status.json").write_text(json.dumps({**status, **changes}))
                speed = 1.25 if idx else 1.0
                section = {"text": "sample " * 60, "audio_duration_seconds": 30 / speed, "tts_speed": speed}
                (job / "props.json").write_text(json.dumps({"sections": [section]}))
            options = dict(provider="kokoro", model="test", voice="speaker", speed=1.2)
            self.assertIsNone(recent_voice_pace(root, jobs[:-1] + jobs[:1], **options))
            pace = recent_voice_pace(root, jobs, **options)
            self.assertEqual(2, pace["sample_jobs"])
            self.assertEqual(2.4, pace["words_per_second"])
            self.assertEqual(16.8, pace["chars_per_second"])
            self.assertGreater(script_word_rate([{"text": "small " * 60}], pace), 2.4)
            self.assertLess(script_word_rate([{"text": "technical " * 60}], pace), 2.4)

    def test_trims_only_at_complete_sentence_end_without_fabricating_punctuation(self):
        text = "A complete sentence. Another complete sentence. A trailing fragment without punctuation"
        self.assertEqual(("A complete sentence.", "sentence_prefix_trimmed"), sentence_prefix(text, 5))
        original = "A long indivisible fragment containing no sentence boundary at all"
        self.assertEqual((original, "no_complete_prefix"), sentence_prefix(original, 5))

    def test_oversized_first_sentence_and_protected_suffix_remain_unmodified(self):
        for text, expected in (("A sentence with far too many words for this budget.", "no_complete_prefix"),
                               ("Run the example. Never run it on production data.", "protected_qualifier_in_suffix"),
                               ("Run the example. It works only with the tested release.", "protected_qualifier_in_suffix"),
                               ("A short introduction. Imagine a fictional queue receives the request.", "protected_qualifier_in_suffix")):
            with self.subTest(text=text):
                self.assertEqual((text, expected), sentence_prefix(text, 4))

    def test_decimals_versions_urls_abbreviations_and_initials_are_not_internal_boundaries(self):
        first = "Dr. A. Smith tests e.g. version v1.2.3 with a 2.5 second timeout."
        text = first + " Another long sentence explains the remaining implementation details."
        self.assertEqual(first, sentence_prefix(text, len(first.split()))[0])
        first = "Open https://example.com/v1.2 for reference."
        self.assertEqual(first, sentence_prefix(first + " Additional words exceed the target budget.", len(first.split()))[0])

    def test_quotes_parentheses_and_inline_code_are_not_cut_mid_delimiter(self):
        for first in ('The guide says "Check state. Inspect logs."',
                      "The guide says 'Check state. Inspect logs.'",
                      "The guide says (check state. Inspect logs.)",
                      "Use `check state. Inspect logs.`"):
            text = first + " Additional words are beyond the budget for this section."
            with self.subTest(first=first):
                self.assertEqual(first, sentence_prefix(text, len(first.split()))[0])

    def test_numbered_list_marker_is_not_a_complete_sentence(self):
        text = "1. Check state. 2. Inspect logs. 3. Examine the complete record."
        fitted, _ = sentence_prefix(text, 4)
        self.assertEqual("1. Check state.", fitted)

    def test_text_within_budget_is_byte_identical_and_unpunctuated_tail_is_not_faked(self):
        text = "A   short line\nwith original spacing"
        self.assertEqual((text, "within_budget"), sentence_prefix(text, 20))
        self.assertEqual(text, sentence_prefix(text, 2)[0])

    def test_fitting_does_not_mutate_inputs_or_drop_reorder_retag_sections(self):
        sections = [{"id": f"s{i}", "text": "Complete sentence. " * 20, "claim_ids": [],
                     "content_kind": "illustrative", "key_points": ["Synthetic"]} for i in range(10)]
        saved = deepcopy(sections)
        fitted, report = fit_narration(sections, 50, 2)
        self.assertEqual(saved, sections)
        self.assertEqual([s["id"] for s in sections], [s["id"] for s in fitted])
        self.assertTrue(all(s["claim_ids"] == [] and s["content_kind"] == "illustrative" for s in fitted))
        self.assertEqual(digest(narration_projection(fitted)), report["after_digest"])
        self.assertEqual(digest(narration_projection(sections)), report["before_digest"])
        self.assertTrue(all(s["text"].endswith(".") and len(s["text"].split()) <= 24 for s in fitted))

    def test_final_script_and_prepared_word_counts_are_checked_independently(self):
        sections = [{"id": "s1", "text": "word " * 80}]
        prepared = [{"id": "s1", "text": "word " * 150}]
        checks = duration_checks(sections, prepared, {"target_narration_seconds": 50, "words_per_second": 2})
        self.assertTrue(any(c["path"] == "prepared_tts.sections[0]" and c["status"] == "fail" for c in checks))
        self.assertTrue(any(c["code"] == "sentence_fit_history" and c["status"] == "unknown" for c in checks))
        self.assertTrue(any(c["code"] == "total_narration_budget" and c["path"] == "script" and c["status"] == "unknown" for c in checks))

    def test_fractional_target_uses_exact_seconds_and_does_not_guarantee_runtime(self):
        server = load_server_module()
        history = []
        sections = [{"id": "s1", "text": "A complete sentence. " * 200, "duration_seconds": 3}]
        fitted = server._fit_sections_to_duration_budget(sections, 181 / 60, fit_history=history, phase="polish")
        self.assertEqual(175, history[0]["target_narration_seconds"])
        self.assertEqual("polish", history[0]["phase"])
        self.assertTrue(len(fitted[0]["text"].split()) <= int(175 * server.effective_narration_wps()))

    def test_stale_or_missing_audit_never_borrows_sentence_fit_approval(self):
        sections = [{"id": "s1", "text": "A sentence."}]
        passes = []
        for phase in ("normalization", "expansion", "polish"):
            sections, report = fit_narration(sections, 50, 2)
            passes.append({"phase": phase, **report})
        audit = {"schema_version": 1, "fitter_version": FITTER_VERSION, "final_digest": digest(narration_projection(sections)),
                 "target_narration_seconds": 50, "words_per_second": 2,
                 "passes": passes}
        self.assertEqual("tracked", narration_policy(sections, 50, 2, audit)["fit_history_status"])
        self.assertEqual("unknown", narration_policy(sections, 51, 2, audit)["fit_history_status"])
        self.assertEqual("unknown", narration_policy(sections, 50, 2)["fit_history_status"])
        sections[0]["text"] = "Changed statement."
        self.assertEqual("unknown", narration_policy(sections, 50, 2, audit)["fit_history_status"])


class RewriteBudgetTest(unittest.TestCase):
    def setUp(self):
        self.temporary = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.root = Path(self.temporary)
        self.prices = json.dumps({"fixture": {"input_per_million": "1", "output_per_million": "2"}})

    def budget(self, limit="1", prices=None):
        return RewriteBudget(self.root, limit, self.prices if prices is None else prices)

    def test_default_and_unpriced_budget_refuse_requests(self):
        self.assertFalse(RewriteBudget(self.root).approved)
        self.assertFalse(self.budget("0").reserve("expansion", "Prompt", "fixture"))
        self.assertFalse(self.budget().reserve("expansion", "Prompt", "unknown-model"))
        self.assertFalse((self.root / "narration_rewrite_budget.json").exists())

    def test_two_operations_reserve_before_call_and_cannot_repeat_after_restart_or_changed_input(self):
        budget = self.budget()
        self.assertTrue(budget.reserve("expansion", "Prompt", "fixture"))
        path = self.root / "narration_rewrite_budget.json"
        saved = json.loads(path.read_text())
        self.assertEqual("reserved", saved["operations"]["expansion"]["phase"])
        self.assertEqual(0o600, path.stat().st_mode & 0o777)
        self.assertFalse(self.budget().reserve("expansion", "Changed input", "fixture"))
        self.assertTrue(self.budget().reserve("polish", "Polish", "fixture"))
        self.assertFalse(self.budget().reserve("polish", "Restored input", "fixture"))
        self.assertEqual(2, len(json.loads(path.read_text())["operations"]))

    def test_monetary_reservations_use_exact_decimal_and_never_refund_failures(self):
        budget = self.budget("0.02")
        self.assertTrue(budget.reserve("expansion", "Prompt", "fixture"))
        amount = Decimal(budget.state["operations"]["expansion"]["reserved_usd"])
        self.assertEqual((Decimal(6 + 1024) + 8192 * 2) / 1000000, amount)
        budget.finish("expansion", False)
        self.assertFalse(self.budget("0.02").reserve("polish", "Prompt", "fixture"))
        self.assertEqual("failed", json.loads((self.root / "narration_rewrite_budget.json").read_text())["operations"]["expansion"]["phase"])

    def test_input_size_and_invalid_money_or_rates_fail_closed(self):
        self.assertFalse(self.budget().reserve("expansion", "x" * (MAX_REWRITE_INPUT_BYTES + 1), "fixture"))
        for value in ("NaN", "Infinity", "-1", True, "not money"):
            with self.subTest(value=value):
                self.assertFalse(self.budget(value).approved)
        for prices in ("[]", "not JSON", '{"fixture":{"input_per_million":"NaN","output_per_million":"1"}}'):
            with self.subTest(prices=prices):
                self.assertFalse(self.budget(prices=prices).reserve("expansion", "Prompt", "fixture"))

    def test_corrupt_or_partial_ledger_is_not_overwritten_or_retried(self):
        path = self.root / "narration_rewrite_budget.json"
        for raw in ('{broken', '{"schema_version":1,"operations":{"expansion":{"phase":"reserved","reserved_usd":"0"}}}'):
            path.write_text(raw)
            budget = self.budget()
            self.assertFalse(budget.reserve("polish", "Prompt", "fixture"))
            self.assertEqual(raw, path.read_text())

    def test_tampered_reservation_amount_cannot_understate_previous_spend(self):
        self.assertTrue(self.budget().reserve("expansion", "Prompt", "fixture"))
        path = self.root / "narration_rewrite_budget.json"
        state = json.loads(path.read_text())
        state["operations"]["expansion"]["reserved_usd"] = "0"
        path.write_text(json.dumps(state))
        self.assertFalse(self.budget().reserve("polish", "Prompt", "fixture"))


class NarrationPipelineTest(unittest.TestCase):
    def setUp(self):
        fixture = claim_fixtures.ServerClaimFlowTest()
        fixture.setUp()
        self.server, self.job = fixture.server, fixture.job

    def test_explicit_pace_and_nonmatching_voices_use_the_selected_speed_without_history(self):
        with (patch.dict(os.environ, {"VIDEO_FACTORY_NARRATION_WPS": "2.5"}),
              patch.object(self.server, "recent_voice_pace") as measured):
            for provider in ("kokoro", "edge-tts"):
                self.assertEqual((2.0, None), self.server._script_narration_pace(
                    Path("unused"), [], provider, "test", 0.8, cached=False, showcase=False))
            measured.assert_not_called()

    def test_measured_rate_guides_prompt_fitting_and_cached_policy(self):
        server = self.server
        fixture = claim_fixtures.ServerClaimFlowTest()
        client = fixture.client({"title": "Synthetic", "sections": claim_fixtures.sections()})
        pace = dict(provider="kokoro", model=server.KOKORO_TTS_MODEL, voice="speaker", speed=1.2,
                    words_per_second=2.7, chars_per_second=18, sample_jobs=3)
        with (tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp,
              patch.dict(os.environ, {"VIDEO_FACTORY_NARRATION_WPS": ""}),
              patch.object(server, "generate_video_blueprint", return_value=None),
              patch.object(server, "get_script_candidates", return_value=[(client, "fixture", "fixture")]),
              patch.object(server, "recent_voice_pace", return_value=pace) as measured,
              patch.object(server, "synthesize_speech", side_effect=RuntimeError("fixture end"))):
            job = self.job(Path(tmp))
            request = json.loads((job / "request.json").read_text())
            request.update(tts_speed=1.2, tts_voice="speaker", tts_provider="kokoro")
            (job / "request.json").write_text(json.dumps(request))
            server.run_pipeline(job.name, job, "Synthetic", 1, "")
            self.assertIn("characters including spaces", str(client.chat.completions.create.call_args))
            audit = json.loads((job / "narration_fit.json").read_text())
            self.assertEqual(1.2, measured.call_args.kwargs["speed"])
            self.assertEqual(pace, audit["voice_pace"])
            self.assertEqual({2.7}, {p["words_per_second"] for p in audit["passes"]})
            server.run_pipeline(job.name, job, "Synthetic", 1, "")
            measured.assert_called_once()
            report = json.loads((job / "final_text_checks.json").read_text())
            self.assertEqual("tracked", report["narration_policy"]["fit_history_status"])
            self.assertEqual(2.7, report["narration_policy"]["words_per_second"])

    def test_unapproved_rewrites_do_not_select_clients_or_call_any_provider(self):
        original = claim_fixtures.sections()
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, patch.object(self.server, "get_script_candidates") as candidates, \
             patch.object(self.server, "make_openrouter_client") as client:
            budget = RewriteBudget(Path(tmp))
            self.assertEqual((original, False), self.server._expand_underfilled_narration(original, "Synthetic", 1, "", claim_catalog=claim_fixtures.CATALOG, rewrite_budget=budget))
            self.assertEqual(original, self.server._polish_narration(original, "Synthetic", "", claim_catalog=claim_fixtures.CATALOG, rewrite_budget=budget))
            candidates.assert_not_called()
            client.assert_not_called()

    def test_failure_never_tries_fallback_or_sdk_retry_and_keeps_original(self):
        budget = approved_rewrite_budget(self)
        first, fallback = Mock(), Mock()
        first.with_options.return_value = first

        def fail(**kwargs):
            saved = json.loads(budget.path.read_text())
            self.assertEqual("reserved", saved["operations"]["expansion"]["phase"])
            self.assertEqual(MAX_REWRITE_OUTPUT_TOKENS, saved["operations"]["expansion"]["max_output_tokens"])
            raise RuntimeError("fixture-sensitive-failure")

        first.chat.completions.create.side_effect = fail
        original = claim_fixtures.sections()
        with patch.object(self.server, "get_script_candidates", return_value=[(first, "fixture", "fixture"), (fallback, "fixture", "fixture")]):
            result, changed = self.server._expand_underfilled_narration(original, "Synthetic", 1, "", claim_catalog=claim_fixtures.CATALOG, rewrite_budget=budget)
            self.server._expand_underfilled_narration(original, "Synthetic", 1, "", claim_catalog=claim_fixtures.CATALOG, rewrite_budget=budget)
        self.assertFalse(changed)
        self.assertEqual(original, result)
        first.chat.completions.create.assert_called_once()
        first.with_options.assert_called_once_with(max_retries=0, timeout=90)
        self.assertEqual(MAX_REWRITE_OUTPUT_TOKENS, first.chat.completions.create.call_args.kwargs["max_tokens"])
        fallback.chat.completions.create.assert_not_called()
        self.assertNotIn("fixture-sensitive-failure", budget.path.read_text())

    def test_insufficient_approved_cost_budget_prevents_the_request(self):
        original = claim_fixtures.sections()
        fixture = claim_fixtures.ServerClaimFlowTest()
        client = fixture.client({"sections": [{"id": "s1", "text": "Changed text."}]})
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            env = approved_rewrite_environment()
            budget = RewriteBudget(Path(tmp), "0.00000001", env["VIDEO_FACTORY_REWRITE_MODEL_PRICES"])
            with patch.object(self.server, "make_openrouter_client", return_value=client):
                self.assertEqual(original, self.server._polish_narration(original, "Synthetic", "", claim_catalog=claim_fixtures.CATALOG, rewrite_budget=budget))
            client.chat.completions.create.assert_not_called()
            self.assertEqual("rewrite_cost_budget_exceeded", budget.denial)

    def test_truncated_or_oversize_optional_response_never_changes_text(self):
        original = claim_fixtures.sections()
        fixture = claim_fixtures.ServerClaimFlowTest()
        for reason in ("length", "oversize"):
            client = fixture.client({"sections": [{"id": "s1", "text": "Changed text."}]})
            if reason == "length":
                client.chat.completions.create.return_value.choices[0].finish_reason = "length"
            else:
                client.chat.completions.create.return_value.choices[0].message.content = "x" * (MAX_REWRITE_RESPONSE_BYTES + 1)
            with self.subTest(reason=reason), patch.object(self.server, "make_openrouter_client", return_value=client):
                self.assertEqual(original, self.server._polish_narration(original, "Synthetic", "", claim_catalog=claim_fixtures.CATALOG, rewrite_budget=approved_rewrite_budget(self)))

    def test_polish_is_refitted_before_script_persistence_and_tts_then_checks_recompute(self):
        server = self.server
        fixture = claim_fixtures.ServerClaimFlowTest()
        script_client = fixture.client({"title": "Synthetic", "sections": claim_fixtures.sections()})
        expansion = fixture.client({"sections": [{"id": "s1", "text": "Controllers reconcile state. " * 30}]}).chat.completions.create.return_value
        script_client.chat.completions.create.side_effect = [script_client.chat.completions.create.return_value, expansion]
        polished = "Controllers reconcile desired and observed state. " * 100
        polish_client = fixture.client({"sections": [{"id": "s1", "text": polished}]})
        speech_inputs = []
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, patch.dict(os.environ, approved_rewrite_environment()), \
             patch.object(server, "generate_video_blueprint", return_value=None), \
             patch.object(server, "get_script_candidates", return_value=[(script_client, "fixture", "fixture")]), \
             patch.object(server, "make_openrouter_client", return_value=polish_client), \
             patch.object(server, "audio_duration_seconds", return_value=3), patch.object(server, "normalize_audio_loudness"):
            job = self.job(Path(tmp))

            def tts(text, path, *args, **kwargs):
                script = json.loads((job / "script.json").read_text())
                self.assertEqual(script["sections"][0]["text"], text)
                self.assertLess(len(text.split()), len(polished.split()))
                self.assertTrue(text.endswith("state."))
                speech_inputs.append(text)
                path.write_bytes(b"fixture-only-not-real-audio")
                speed = kwargs.get("speed", 1.0)
                return server.speech_result(
                    text,
                    path,
                    provider="edge-tts",
                    model=None,
                    voice="en-US-GuyNeural",
                    settings={"response_format": "mp3", "speed": speed, "rate": server._edge_rate_from_speed(speed)},
                )

            def render(cmd, stage, **kwargs):
                (job / "output.mp4").write_bytes(b"fixture-only-not-real-video")

            with patch.object(server, "synthesize_speech", side_effect=tts), patch.object(server, "run_command", side_effect=render):
                server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("completed", status["status"], status)
            self.assertEqual(1, len(speech_inputs))
            audit = json.loads((job / "narration_fit.json").read_text())
            self.assertEqual(["normalization", "expansion", "polish"], [p["phase"] for p in audit["passes"]])
            self.assertEqual("sentence_prefix_trimmed", audit["passes"][-1]["sections"][0]["reason"])
            self.assertEqual(0o600, (job / "narration_fit.json").stat().st_mode & 0o777)
            report = json.loads((job / "final_text_checks.json").read_text())
            self.assertEqual("tracked", report["narration_policy"]["fit_history_status"])
            self.assertTrue(any(c["code"] == "section_word_budget" for c in report["checks"]))
            script = json.loads((job / "script.json").read_text())
            self.assertEqual(claim_fixtures.CATALOG, script["claim_catalog"])
            self.assertEqual(claim_fixtures.sections()[0]["claim_ids"], script["sections"][0]["claim_ids"])
            self.assertEqual(2, len(json.loads((job / "narration_rewrite_budget.json").read_text())["operations"]))

    def test_cached_script_and_audio_are_inspected_without_silent_refitting(self):
        server = self.server
        script = {"claim_schema_version": 1, "claim_catalog": claim_fixtures.CATALOG,
                  "sections": [{**claim_fixtures.sections()[0], "text": "One indivisible sentence " + "word " * 200 + "ends here."}]}
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, patch.object(server, "audio_duration_seconds", return_value=3), \
             patch.object(server, "synthesize_speech") as tts, patch.object(server, "get_script_candidates") as provider:
            job = self.job(Path(tmp), script)
            (job / "audio").mkdir()
            audio = job / "audio/section_0.mp3"
            audio.write_bytes(b"fixture-only-cache")

            def render(cmd, stage, **kwargs):
                (job / "output.mp4").write_bytes(b"fixture-only-render")

            with patch.object(server, "run_command", side_effect=render):
                server.run_pipeline(job.name, job, "Synthetic", 1, "")
            report = json.loads((job / "final_text_checks.json").read_text())
            self.assertEqual(script, json.loads((job / "script.json").read_text()))
            self.assertEqual(b"fixture-only-cache", audio.read_bytes())
            self.assertEqual("unknown", report["narration_policy"]["fit_history_status"])
            self.assertTrue(any(c["code"] == "section_word_budget" and c["status"] == "fail" for c in report["checks"]))
            tts.assert_not_called()
            provider.assert_not_called()

    def test_duration_policy_changes_invalidate_semantic_input_binding(self):
        script, prepared, claims = text_fixtures.fixture()
        policy = {"fitter_version": FITTER_VERSION, "target_narration_seconds": 50, "words_per_second": 2,
                  "fit_history_status": "unknown", "fit_audit_digest": None}
        report = build_final_text_report(script, prepared, claims, composition=script, seo={}, narration_policy=policy)
        packet = prepare_semantic_packet(script, prepared, claims, report, composition=script, seo={})
        changed = {**policy, "words_per_second": 3}
        updated = build_final_text_report(script, prepared, claims, composition=script, seo={}, narration_policy=changed)
        new_packet = prepare_semantic_packet(script, prepared, claims, updated, composition=script, seo={})
        self.assertNotEqual(packet["packet_digest"], new_packet["packet_digest"])


if __name__ == "__main__":
    unittest.main()
