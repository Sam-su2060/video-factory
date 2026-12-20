"""Offline deterministic diagnostics: lexical consistency is not semantic truth."""
from copy import deepcopy
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_factory.claims import ClaimReferenceError, claim_id_for_text, apply_text_rewrites
from video_factory.stages.critic import build_final_text_report, input_digest, numeric_tokens, VISIBLE_FIELDS, SEO_FIELDS
import test_claim_references as claim_fixtures
from test_claim_references import CATALOG, sections as old_sections
from test_video_style_server import approved_rewrite_budget


def fixture(text="The timeout is 5 seconds."):
    claim = {"claim_id": claim_id_for_text(text), "text": text,
             "supports": [{"excerpt": text, "source_id": "fixture-only", "content_sha256": "a" * 64}]}
    section = {"id": "s1", "text": text, "content_kind": "factual", "claim_ids": [claim["claim_id"]],
               "section_title": "Timeout"}
    script = {"title": "Timeout", "claim_schema_version": 1, "claim_catalog": [{k: claim[k] for k in ("claim_id", "text")}],
              "sections": [section]}
    prepared = {"schema_version": 1, "sections": [{"id": "s1", "text": text}]}
    return script, prepared, [claim]


def codes(report, code):
    return [item for item in report["checks"] if item["code"] == code]


class FinalTextReportTest(unittest.TestCase):
    def test_version_must_identify_the_same_model_and_keep_trailing_zero(self):
        script, prepared, claims = fixture("Model-Live-1.2 can guide a repair.")
        for wrong in ("Other-Live-1.2", "Model-Live-1.20", "Model-Live-1.2.1"):
            claims[0]["supports"][0]["excerpt"] = wrong + " can guide a repair."
            result = build_final_text_report(script, prepared, claims)
            self.assertEqual(codes(result, "claim_excerpt_numbers")[0]["status"], "fail", wrong)
        claims[0]["supports"][0]["excerpt"] = "Try model‑live‑1.2 for repairs."
        self.assertEqual(codes(build_final_text_report(script, prepared, claims), "claim_excerpt_numbers")[0]["status"], "pass")
        script["sections"][0]["text"] = "Other-Live-1.2 can guide a repair."
        self.assertEqual(build_final_text_report(script, prepared, claims)["status"], "fail")

    def test_count_subject_and_bound_cannot_be_swapped_or_dropped(self):
        from video_factory.stages.critic import unsupported_claim_numbers
        support = [{"excerpt": "Up to 20 ms. We added 15 new voices, for a total of 41 unique voices across 11 languages."}]
        for claim in ("20 ms", "at least 20 ms", "41 new voices", "11 voices", "15 languages"):
            self.assertTrue(unsupported_claim_numbers(claim, support), claim)
        self.assertFalse(unsupported_claim_numbers("Up to 20 milliseconds. 15 new voices, 41 voices in 11 languages.", support))
        script, prepared, claims = fixture("15 new voices bring the total to 41 voices.")
        script["sections"][0]["text"] = "41 new voices bring the total to 15 voices."
        self.assertEqual("fail", build_final_text_report(script, prepared, claims)["surfaces"][0]["numeric_status"])

    def test_captions_match_prepared_speech_across_wraps_and_cue_boundaries(self):
        script, prepared, claims = fixture()
        props = dict(script, captions_enabled=True, caption_cues=[{"text":"The timeout"}, {"text":"is 5\nseconds."}])
        def status():
            return codes(build_final_text_report(script, prepared, claims, composition=props), "caption_text_parity")[0]["status"]
        self.assertEqual(status(), "pass")
        props["caption_cues"][1]["text"] = "is 50 seconds."
        self.assertEqual(status(), "fail")
        props["caption_cues"] = []
        self.assertEqual(status(), "fail")

    def test_matching_numbers_do_not_certify_semantics_or_audio_or_upload(self):
        script, prepared, claims = fixture()
        report = build_final_text_report(script, prepared, claims, composition=script, seo={})
        self.assertEqual("unknown", report["status"])
        self.assertEqual("not_run", report["semantic_status"])
        self.assertEqual("not_run", codes(report, "audio_fidelity")[0]["status"])
        self.assertFalse(report["upload_eligible"])
        self.assertTrue(all(s["numeric_status"] == "pass" for s in report["surfaces"] if s["numeric_tokens"]))
        self.assertTrue(all(s["semantic_status"] == "unknown" for s in report["surfaces"]))

    def test_invented_rewrite_numbers_and_units_are_flagged(self):
        for text in ("The timeout is 99 seconds.", "The timeout is 5 minutes.", "The timeout is nine seconds."):
            script, prepared, claims = fixture()
            script["sections"][0]["text"] = text
            prepared["sections"][0]["text"] = text
            report = build_final_text_report(script, prepared, claims)
            self.assertEqual("fail", report["status"], text)
            self.assertTrue(next(s for s in report["surfaces"] if s["path"].endswith(".text"))["unmatched_numeric_tokens"])

    def test_ledger_number_itself_must_occur_in_its_exact_support_excerpt(self):
        script, prepared, claims = fixture()
        claims[0]["supports"][0]["excerpt"] = "The timeout is configurable."
        report = build_final_text_report(script, prepared, claims)
        self.assertEqual("fail", codes(report, "claim_excerpt_numbers")[0]["status"])

    def test_missing_reference_is_failure_for_factual_and_unknown_for_other_kinds(self):
        for kind in ("factual", "explanatory", "unknown", "illustrative"):
            script, prepared, claims = fixture("Imagine a hypothetical queue.")
            script["sections"][0].update(content_kind=kind, claim_ids=[])
            report = build_final_text_report(script, prepared, claims)
            item = next(s for s in report["surfaces"] if s["path"] == "script.sections[0].text")
            self.assertEqual("fail" if kind == "factual" else "unknown", item["reference_status"])
            self.assertFalse(report["upload_eligible"])

    def test_example_label_cannot_waive_real_world_allegation_or_numeric_checks(self):
        script, prepared, claims = fixture("Controllers reconcile state.")
        script["sections"][0].update(text="Hypothetical scenario: RealVendor stole 9 million records.",
                                     content_kind="illustrative", claim_ids=[])
        prepared["sections"][0]["text"] = script["sections"][0]["text"]
        report = build_final_text_report(script, prepared, claims)
        self.assertEqual("fail", report["status"])
        self.assertEqual("not_run", report["semantic_status"])
        # No-number allegations also cannot become semantic passes from a label.
        script["sections"][0]["text"] = "Hypothetical scenario: RealVendor stole customer records."
        prepared["sections"][0]["text"] = script["sections"][0]["text"]
        report = build_final_text_report(script, prepared, claims)
        self.assertEqual("unknown", report["status"])

    def test_example_requires_spoken_disclosure_and_preparation_cannot_remove_it(self):
        script, prepared, claims = fixture("A fictional queue receives requests.")
        script["sections"][0]["content_kind"] = "illustrative"
        prepared["sections"][0]["text"] = "A queue receives requests."
        report = build_final_text_report(script, prepared, claims)
        self.assertEqual("fail", codes(report, "prepared_example_disclosure")[0]["status"])
        script["sections"][0]["text"] = prepared["sections"][0]["text"]
        report = build_final_text_report(script, prepared, claims)
        self.assertEqual("fail", codes(report, "spoken_example_disclosure")[0]["status"])

    def test_known_placeholder_commands_expose_gaps_even_without_legacy_classification(self):
        script, prepared, claims = fixture("Inspect the service dashboard.")
        section = script["sections"][0]
        section.pop("content_kind")
        section["command_list"] = ["monitoring-tool query --metric cpu", "$ dashboard show health"]
        saved = deepcopy(script)
        report = build_final_text_report(script, prepared, claims, composition=script)
        self.assertEqual(saved, script)
        self.assertEqual("unknown", codes(report, "declared_content_kind")[0]["content_kind"])
        self.assertEqual("fail", codes(report, "spoken_example_disclosure")[0]["status"])
        self.assertEqual("fail", codes(report, "visible_example_disclosure")[0]["status"])
        self.assertTrue(all(c["status"] == "fail" for c in codes(report, "command_example_support")))
        # A label makes the example more honest, not a vetted executable.
        section.update(content_kind="illustrative", text="Hypothetical non-executable pseudocode.")
        prepared["sections"][0]["text"] = section["text"]
        report = build_final_text_report(script, prepared, claims, composition=script)
        self.assertEqual("pass", codes(report, "visible_example_disclosure")[0]["status"])
        self.assertEqual("pass", codes(report, "spoken_example_disclosure")[0]["status"])
        self.assertEqual("fail", report["status"])
        self.assertFalse(report["upload_eligible"])
        self.assertEqual("not_run", report["semantic_status"])
        prepared["sections"][0]["text"] = "Inspect the service."
        report = build_final_text_report(script, prepared, claims)
        self.assertEqual("fail", codes(report, "prepared_example_disclosure")[0]["status"])

    def test_other_tool_names_are_unverified_not_certified_by_placeholder_diagnostic(self):
        script, prepared, claims = fixture("Inspect the service.")
        script["sections"][0]["command_list"] = ["kubectl get pods", "custom-cli inspect"]
        report = build_final_text_report(script, prepared, claims)
        checks = codes(report, "command_example_support")
        self.assertEqual(2, len(checks))
        self.assertTrue(all(c["status"] == "unknown" and not c["placeholder_names"] for c in checks))
        self.assertFalse(report["upload_eligible"])

    def test_ami_config_version_literals_are_preserved_and_never_numeric_exemptions(self):
        script, prepared, claims = fixture("Hypothetical infrastructure example.")
        section = script["sections"][0]
        section.update(content_kind="illustrative", claim_ids=[],
                       code='ami = "ami-12345678"\ninstance_type = "t3.micro"',
                       config_snippet='version: 1.2.3\nreplicas: 3\nwebhook: https://deploy.example/hook',
                       command_list=["custom-cli deploy --version v1.2.4"])
        saved = deepcopy(script)
        report = build_final_text_report(script, prepared, claims, composition=script)
        self.assertEqual(saved, script)
        for prefix in ("script", "composition"):
            for key in ("code", "config_snippet", "command_list"):
                item = next(s for s in report["surfaces"] if s["path"].startswith(f"{prefix}.sections[0].{key}"))
                self.assertEqual("literal_payload", item["numeric_context"])
                self.assertEqual("fail", item["numeric_status"])
                self.assertTrue(item["unmatched_numeric_tokens"])
        # Lexer findings are gaps, not AMI/version validity or grounding proof.
        self.assertEqual("not_run", report["semantic_status"])
        self.assertFalse(report["upload_eligible"])

    def test_prepared_text_is_checked_independently_and_removed_numbers_remain_unresolved(self):
        script, prepared, claims = fixture()
        prepared["sections"][0]["text"] = "The timeout is 99 seconds."
        report = build_final_text_report(script, prepared, claims)
        self.assertEqual(["99 seconds"], codes(report, "prepared_numeric_delta")[0]["added"])
        self.assertEqual("fail", report["status"])
        prepared["sections"][0]["text"] = "The timeout is configurable."
        report = build_final_text_report(script, prepared, claims)
        self.assertEqual("unknown", codes(report, "prepared_numeric_delta")[0]["status"])
        self.assertEqual("unknown", codes(report, "prepared_text_identity")[0]["status"])

    def test_prepared_section_order_duplicates_and_empty_text_are_not_checked_as_pass(self):
        for change in ({"sections": []}, {"sections": [{"id": "other", "text": "Timeout."}]},
                       {"sections": [{"id": "s1", "text": ""}]}, {"schema_version": True}):
            script, prepared, claims = fixture()
            report = build_final_text_report(script, {**prepared, **change}, claims)
            self.assertEqual("fail", codes(report, "prepared_section_identity")[0]["status"])

    def test_all_visible_payload_leaves_including_stats_quotes_code_and_diagrams_are_inspected(self):
        payloads = {"section_title": "99 percent faster", "key_points": ["99 percent faster"],
                    "code": "replicas = 99", "config_snippet": "replicas: 99", "command_list": ["scale --replicas=99"],
                    "table_headers": ["99 percent"], "table_rows": [["99 percent"]],
                    "comparison_items": [{"label": "Result", "value": "99 percent", "detail": "99 seconds"}],
                    "diagram_nodes": [{"id": "not-a-claim-123", "label": "99 percent", "kind": "service"}],
                    "diagram_edges": [{"from": "a", "to": "b", "label": "99 seconds"}],
                    "beats": [{"focal_target": {"quote_text": "99 percent", "stat_value": "99 seconds"}}],
                    "logo_row": [{"name": "99 percent", "trademark_notice": "Fixture notice", "attribution": "Fixture attribution"}],
                    "benchmark_chart": {"title": "99 percent", "items": [{"label": "A", "value": 99}]},
                    "leaderboard_items": [{"rank": 1, "name": "Model", "score": "99 percent"}],
                    "metric_cards": [{"label": "Latency", "value": "99 seconds"}],
                    "editorial_clipping": {"excerpt": "Score is 99 percent.", "source_label": "Official 99"},
                    "stat_contrast": {"before_label": "Old", "before_value": "99 seconds", "after_label": "New", "after_value": "1 second", "kicker": "99 percent faster"},
                    "quote_wall": [{"quote": "99 percent faster build.", "author": "Engineer"}],
                    "scoreboard": {"left_name": "A", "right_name": "B", "left_score": 1, "right_score": 0, "rounds": [{"category": "Speed", "winner": "left", "note": "99 percent faster"}]},
                    "metaphor": {"kind": "radial_timer", "headline": "99 seconds saved", "timer_value": "99 seconds"},
                    "stinger_data": {"chapter_number": "01", "chapter_title": "99 percent Shift"},
                    "code_callouts": [{"line": 1, "label": "99 seconds"}],
                    "source_citation": "Source 99"}
        self.assertEqual(set(VISIBLE_FIELDS), set(payloads))
        for key, value in payloads.items():
            script, prepared, claims = fixture()
            script["sections"][0][key] = value
            composition = deepcopy(script)
            report = build_final_text_report(script, prepared, claims, composition=composition)
            for prefix in ("script", "composition"):
                matches = [s for s in report["surfaces"] if s["path"].startswith(f"{prefix}.sections[0].{key}")]
                self.assertTrue(matches, (prefix, key))
                self.assertTrue(any(s["numeric_status"] == "fail" for s in matches), key)

    def test_titles_subtitles_all_seo_and_thumbnail_hooks_are_checked(self):
        for key in SEO_FIELDS:
            script, prepared, claims = fixture()
            value = ["99 percent faster"] if key in {"youtube_tags", "hashtags", "chapters", "search_keywords"} else "99 percent faster"
            report = build_final_text_report(script, prepared, claims, seo={key: value})
            self.assertTrue(any(s["path"].startswith("seo." + key) and s["numeric_status"] == "fail" for s in report["surfaces"]))
        script, prepared, claims = fixture()
        composition = deepcopy(script)
        composition.update(title="99 percent faster", subtitle="99 seconds")
        report = build_final_text_report(script, prepared, claims, composition=composition)
        self.assertEqual({"composition.title", "composition.subtitle"}, {
            s["path"] for s in report["surfaces"] if s["numeric_status"] == "fail"})

    def test_section_can_only_use_its_own_refs_not_other_sections_numeric_pool(self):
        script, prepared, claims = fixture()
        extra = {"claim_id": claim_id_for_text("The timeout is 99 seconds."), "text": "The timeout is 99 seconds.",
                 "supports": [{"excerpt": "The timeout is 99 seconds."}]}
        claims.append(extra)
        script["claim_catalog"].append({key: extra[key] for key in ("claim_id", "text")})
        script["sections"][0]["text"] = extra["text"]
        report = build_final_text_report(script, prepared, claims)
        self.assertEqual(["99 seconds"], report["surfaces"][0]["unmatched_numeric_tokens"])

    def test_composition_cannot_silently_change_text_refs_or_classification(self):
        for change in ({"text": "Changed"}, {"claim_ids": []}, {"content_kind": "illustrative"}):
            script, prepared, claims = fixture()
            composition = deepcopy(script)
            composition["sections"][0].update(change)
            report = build_final_text_report(script, prepared, claims, composition=composition)
            self.assertEqual("fail", codes(report, "composition_section_parity")[0]["status"])

    def test_report_is_repeatable_binds_each_exact_input_and_does_not_mutate_inputs(self):
        script, prepared, claims = fixture()
        inputs = {"script": script, "prepared_tts": prepared, "verified_claims": claims, "composition": deepcopy(script), "seo": {}}
        saved = deepcopy(inputs)
        report = build_final_text_report(**inputs)
        self.assertEqual(saved, inputs)
        self.assertEqual(report, build_final_text_report(**inputs))
        for name in inputs:
            changed = deepcopy(inputs)
            if name == "verified_claims":
                changed[name][0]["supports"][0]["content_sha256"] = "b" * 64
            elif name in {"script", "composition", "seo"}:
                changed[name]["title"] = "Changed input"
            else:
                changed[name]["sections"][0]["text"] = "Changed input"
            updated = build_final_text_report(**changed)
            self.assertNotEqual(report["input_hashes"][name], updated["input_hashes"][name], name)
            self.assertNotEqual(report["input_digest"], updated["input_digest"], name)

    def test_preflight_missing_surfaces_and_legacy_research_are_explicitly_unresolved(self):
        script, prepared, claims = fixture()
        report = build_final_text_report(script, prepared, claims)
        self.assertEqual("not_run", codes(report, "composition_checked")[0]["status"])
        self.assertEqual("not_run", codes(report, "seo_checked")[0]["status"])
        legacy = {"sections": [{"id": "s1", "text": "A conceptual explanation."}]}
        report = build_final_text_report(legacy, prepared, claims)
        self.assertEqual("legacy_untracked", report["claim_linkage"])
        self.assertTrue(all(not surface["claim_ids"] for surface in report["surfaces"]))

    def test_reversed_meaning_with_matching_numbers_is_not_mislabeled_semantically_verified(self):
        script, prepared, claims = fixture("The timeout must not exceed 5 seconds.")
        script["sections"][0]["text"] = "The timeout must exceed 5 seconds."
        prepared["sections"][0]["text"] = script["sections"][0]["text"]
        report = build_final_text_report(script, prepared, claims, composition=script, seo={})
        self.assertEqual("pass", report["surfaces"][0]["numeric_status"])
        self.assertEqual("unknown", report["surfaces"][0]["semantic_status"])
        self.assertEqual("unknown", report["status"])
        self.assertFalse(report["upload_eligible"])

    def test_numeric_normalization_is_limited_and_keeps_unit_and_version_differences(self):
        self.assertEqual(["5 seconds"], numeric_tokens("five seconds, 5 seconds"))
        self.assertEqual(["50 %"], numeric_tokens("50% and 50 percent"))
        self.assertEqual(["99 x"], numeric_tokens("99x faster"))
        self.assertNotEqual(numeric_tokens("$50"), numeric_tokens("€50"))
        self.assertNotEqual(numeric_tokens("5 seconds"), numeric_tokens("5 minutes"))
        self.assertNotEqual(numeric_tokens("v1.2.3"), numeric_tokens("v1.2.4"))
        self.assertEqual([], numeric_tokens("n8n 0:01".split()[0]))
        self.assertEqual(["5 seconds"], numeric_tokens("0:01 Timeout 5 seconds\nhttps://example.com/v9/2026"))


class ContentClassificationTest(unittest.TestCase):
    def test_classification_is_immutable_through_rewrite_and_missing_is_unknown(self):
        section = {"id": "s1", "text": "Suppose a fictional queue.", "claim_ids": [], "content_kind": "illustrative"}
        updated = apply_text_rewrites([section], [{"id": "s1", "text": "Imagine a fictional queue."}], [])
        self.assertEqual("illustrative", updated[0]["content_kind"])
        with self.assertRaises(ClaimReferenceError):
            apply_text_rewrites([section], [{"id": "s1", "text": "Real-world claim.", "content_kind": "factual"}], [])
        server = importlib.import_module("video_factory.claims")
        self.assertEqual("unknown", server.content_kind({}))


class FinalTextPipelineTest(unittest.TestCase):
    def setUp(self):
        # Reuse the existing credential-free ledger/job fixture, not its tests.
        fixture_case = claim_fixtures.ServerClaimFlowTest()
        fixture_case.setUp()
        self.server, self.job = fixture_case.server, fixture_case.job

    def test_prompt_normalization_and_composition_preserve_classifications(self):
        server = self.server
        self.assertIn("real-world allegations", server.build_prompt("Synthetic", 1, claim_catalog=CATALOG))
        for kind in ("factual", "explanatory", "illustrative", "unknown"):
            normalized = server.normalize_sections([{**old_sections()[0], "content_kind": kind}], 1, claim_catalog=CATALOG)
            self.assertEqual(kind, normalized[0]["content_kind"])
            payload = server._build_composition_section_payload(normalized[0], job_id="job_12345678", section_index=0,
                       duration=3, cursor=0, claim_catalog=CATALOG)
            self.assertEqual(kind, payload["content_kind"])
        with self.assertRaises(ClaimReferenceError):
            server.normalize_sections([{**old_sections()[0], "content_kind": "verified"}], 1, claim_catalog=CATALOG)
        legacy = server.normalize_sections(old_sections(), 1, claim_catalog=CATALOG)
        self.assertEqual("unknown", legacy[0]["content_kind"])

    def test_expansion_and_polish_preserve_classification_claims_and_literal_payloads(self):
        original = [{**old_sections()[0], "content_kind": "illustrative",
                     "text": "Hypothetical controller example.",
                     "code": 'ami = "ami-12345678"',
                     "config_snippet": "version: 1.2.3\nreplicas: 3",
                     "command_list": ["custom-cli inspect --version v1.2.4"]}]
        saved = deepcopy(original)
        case = claim_fixtures.ServerClaimFlowTest()
        client = case.client({"sections": [{"id": "s1", "text": "Hypothetical controller example with an unresolved evidence gap."}]})
        budget = approved_rewrite_budget(self)
        with patch.object(self.server, "get_script_candidates", return_value=[(client, "fixture", "fixture")]):
            expanded, changed = self.server._expand_underfilled_narration(
                original, "Synthetic", 1, "", claim_catalog=CATALOG, rewrite_budget=budget)
        self.assertTrue(changed)
        with patch.object(self.server, "make_openrouter_client", return_value=client):
            polished = self.server._polish_narration(
                expanded, "Synthetic", "", claim_catalog=CATALOG, rewrite_budget=budget)
        self.assertEqual(saved, original)
        for key in ("content_kind", "claim_ids", "code", "config_snippet", "command_list"):
            self.assertEqual(original[0][key], expanded[0][key], key)
            self.assertEqual(original[0][key], polished[0][key], key)

    def test_numeric_polish_invention_is_flagged_even_when_reference_ids_survive(self):
        original = [{**old_sections()[0], "content_kind": "factual"}]
        case = claim_fixtures.ServerClaimFlowTest()
        client = case.client({"sections": [{"id": "s1", "text": "Controllers deliver 99 percent improvement."}]})
        with patch.object(self.server, "make_openrouter_client", return_value=client):
            polished = self.server._polish_narration(original, "Synthetic", "", claim_catalog=CATALOG, rewrite_budget=approved_rewrite_budget(self))
        self.assertEqual(original[0]["claim_ids"], polished[0]["claim_ids"])
        script = {"claim_schema_version": 1, "claim_catalog": CATALOG, "sections": polished}
        report = build_final_text_report(script, {"schema_version": 1, "sections": [
            {"id": "s1", "text": polished[0]["text"]}]}, CATALOG)
        self.assertEqual("fail", report["status"])
        self.assertEqual(["99 %"], report["surfaces"][0]["unmatched_numeric_tokens"])
        # Optional rewriters also reject attempts to reclassify a factual section.
        client = case.client({"sections": [{"id": "s1", "text": "Suppose a hypothetical example.", "content_kind": "illustrative"}]})
        with patch.object(self.server, "make_openrouter_client", return_value=client):
            self.assertEqual(original, self.server._polish_narration(original, "Synthetic", "", claim_catalog=CATALOG, rewrite_budget=approved_rewrite_budget(self)))

    def test_cached_checks_are_recomputed_instead_of_trusting_a_stored_pass(self):
        script = {"claim_schema_version": 1, "claim_catalog": CATALOG, "sections": old_sections()}
        prepared = {"schema_version": 1, "sections": [{"id": "s1", "text": script["sections"][0]["text"]}]}
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            job = self.job(Path(tmp), script)
            (job / "final_text_checks.json").write_text('{"status":"pass","upload_eligible":true}')
            report = self.server._write_final_text_checks(job, script, prepared)
            self.assertEqual("unknown", report["status"])
            self.assertFalse(report["upload_eligible"])
            prepared["sections"][0]["text"] = "Invented 99 percent improvement."
            updated = self.server._write_final_text_checks(job, script, prepared)
            self.assertEqual("fail", updated["status"])
            self.assertNotEqual(report["input_digest"], updated["input_digest"])
            self.assertEqual(updated, json.loads((job / "final_text_checks.json").read_text()))

    def test_empty_evidence_and_placeholder_diagnostics_do_not_block_cached_preview(self):
        server = self.server
        script = {"title": "Synthetic", "claim_schema_version": 1, "claim_catalog": [], "sections": [{
            "id": "s1", "text": "Inspect the service.", "claim_ids": [], "duration_seconds": 3,
            "command_list": ["monitoring-tool inspect", "dashboard show health"]}]}
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, \
             patch.object(server, "_verified_claims_for_job", return_value=[]), \
             patch.object(server, "audio_duration_seconds", return_value=3), \
             patch.object(server, "synthesize_speech") as tts:
            job = self.job(Path(tmp), script)
            (job / "audio").mkdir()
            (job / "audio/section_0.mp3").write_bytes(b"fixture-only-not-real-audio")

            def render(cmd, stage, **kwargs):
                (job / "output.mp4").write_bytes(b"fixture-only-not-real-video")

            with patch.object(server, "run_command", side_effect=render):
                server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            report = json.loads((job / "final_text_checks.json").read_text())
            self.assertEqual("completed", status["status"], status)
            self.assertEqual("fail", status["final_text_check_status"])
            self.assertEqual("unknown", codes(report, "declared_content_kind")[0]["content_kind"])
            self.assertTrue(all(c["status"] == "fail" for c in codes(report, "command_example_support")))
            self.assertFalse(report["upload_eligible"])
            tts.assert_not_called()

    def test_all_persistent_visual_headers_label_illustrative_examples(self):
        source = (ROOT / "video-factory/remotion/src/compositions/AgentSkillsVideo.tsx").read_text()
        self.assertEqual(3, source.count("Illustrative example"))
        self.assertNotIn(": section.visual_hint}", source)

    def test_pre_audio_report_exists_and_exact_saved_text_is_passed_to_tts_then_final_report_checks_seo(self):
        server = self.server
        script = {"title": "Synthetic", "claim_schema_version": 1, "claim_catalog": CATALOG,
                  "sections": [{**old_sections()[0], "content_kind": "factual"}]}
        seen = []
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, \
             patch.object(server, "audio_artifacts_are_complete", return_value=False), \
             patch.object(server, "audio_duration_seconds", return_value=3), \
             patch.object(server, "normalize_audio_loudness"), \
             patch.object(server, "_prepare_tts_text", return_value="Invented 99 percent improvement."), \
             patch.object(server, "build_seo_metadata", return_value={"youtube_title": "99 percent faster", "thumbnail_text": "99x"}):
            job = self.job(Path(tmp), script)

            def tts(text, audio_path, *args, **kwargs):
                report = json.loads((job / "final_text_checks.json").read_text())
                self.assertEqual("not_run", codes(report, "seo_checked")[0]["status"])
                self.assertEqual("fail", report["status"])
                saved = json.loads((job / "prepared_tts.json").read_text())
                self.assertEqual(saved["sections"][0]["text"], text)
                seen.append(text)
                audio_path.write_bytes(b"fixture-only-not-real-audio")
                speed = kwargs.get("speed", 1.0)
                return server.speech_result(
                    text,
                    audio_path,
                    provider="edge-tts",
                    model=None,
                    voice="en-US-GuyNeural",
                    settings={"response_format": "mp3", "speed": speed, "rate": server._edge_rate_from_speed(speed)},
                )

            def render(cmd, stage, **kwargs):
                self.assertEqual("render", stage)
                (job / "output.mp4").write_bytes(b"fixture-only-not-real-video")

            with patch.object(server, "synthesize_speech", side_effect=tts), patch.object(server, "run_command", side_effect=render):
                server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("completed", status["status"], status)
            self.assertEqual(["Invented 99 percent improvement."], seen)
            report = json.loads((job / "final_text_checks.json").read_text())
            self.assertEqual("fail", status["final_text_check_status"])
            self.assertEqual(report["input_digest"], status["final_text_check_digest"])
            self.assertEqual("not_run", status["semantic_check_status"])
            self.assertTrue(any(s["path"] == "seo.youtube_title" and s["numeric_status"] == "fail" for s in report["surfaces"]))
            for filename in ("prepared_tts.json", "final_text_checks.json"):
                self.assertEqual(0o600, (job / filename).stat().st_mode & 0o777)
            self.assertEqual(input_digest(json.loads((job / "props.json").read_text())), report["input_hashes"]["composition"])
            self.assertEqual(input_digest(json.loads((job / "seo.json").read_text())), report["input_hashes"]["seo"])

    def test_run_pipeline_cleans_unprotected_banned_prose_without_paid_rewrite_budget(self):
        server = self.server
        client = claim_fixtures.ServerClaimFlowTest().client({
            "title": "Synthetic",
            "sections": [{
                **old_sections()[0],
                "content_kind": "factual",
                "text": "The service will leverage `--robust-mode` for robust lease failover.",
                "code": "run --robust-mode",
            }],
        })
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, \
             patch.object(server, "_verified_claims_for_job", return_value=CATALOG), \
             patch.object(server, "get_script_candidates", return_value=[(client, "fixture", "fixture")]), \
             patch.object(server, "audio_artifacts_are_complete", return_value=False), \
             patch.object(server, "audio_duration_seconds", return_value=6.0), \
             patch.object(server, "normalize_audio_loudness"):
            job = Path(tmp) / "job_prose01"
            job.mkdir()
            (job / "request.json").write_text(json.dumps({
                "job_id": job.name, "topic": "Synthetic", "duration_minutes": 1,
                "target_duration_seconds": 60, "research_claims": CATALOG,
            }))

            def tts(text, audio_path, *args, **kwargs):
                audio_path.write_bytes(b"fixture-only-not-real-audio")
                speed = kwargs.get("speed", 1.0)
                return server.speech_result(
                    text,
                    audio_path,
                    provider="edge-tts",
                    model=None,
                    voice="en-US-GuyNeural",
                    settings={"response_format": "mp3", "speed": speed, "rate": server._edge_rate_from_speed(speed)},
                )

            def render(cmd, stage, **kwargs):
                (job / "output.mp4").write_bytes(b"fixture-only-not-real-video")

            with patch.object(server, "synthesize_speech", side_effect=tts), patch.object(server, "run_command", side_effect=render):
                server.run_pipeline(job.name, job, "Synthetic", 1, "")

            saved_script = json.loads((job / "script.json").read_text())
            cleaned = saved_script["sections"][0]["text"]
            self.assertIn("--robust-mode", cleaned)
            self.assertNotIn("leverage", cleaned.lower())
            self.assertIn("use `--robust-mode` for reliable lease failover", cleaned)
            report = json.loads((job / "final_text_checks.json").read_text())
            self.assertEqual("pass", codes(report, "banned_prose_lint")[0]["status"])


if __name__ == "__main__":
    unittest.main()
