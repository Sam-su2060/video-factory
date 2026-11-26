"""Tests for Stage 0 request classification, multi-angle research, and architect grounding."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "video-factory/app"))

from test_video_style_server import load_server_module  # noqa: E402
from video_factory.stages.intake import (  # noqa: E402
    INTAKE_CLASSIFIER_VERSION,
    classify_video_request,
    extract_clean_subject,
    format_architect_evidence_brief,
    validate_intake_plan,
)
from video_factory.stages.research import DEFAULT_SOURCE_OWNERS  # noqa: E402


class IntakeAndResearchUpgradeTest(unittest.TestCase):
    def test_intake_module_imports_with_site_packages_disabled(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "-S",
                "-c",
                (
                    f"import sys; sys.path.insert(0, {str(ROOT / 'video-factory/app')!r}); "
                    "from video_factory.stages.intake import classify_video_request; "
                    "res = classify_video_request('Gemini 4 Neon model release'); "
                    "assert res['request_category'] == 'model_release'"
                ),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)

    def test_classify_video_request_covers_all_five_categories_and_overrides(self) -> None:
        cases = [
            ("Google launches Gemini 4 Neon model card and pricing", "model_release", "release_explainer", 30, "editorial"),
            ("How to set up MCP server CLI and Docker workflow", "tool_or_framework", "walkthrough", 90, ""),
            ("Claude Opus vs GPT-6.2 Astra benchmark comparison", "head_to_head_comparison", "comparison", 60, "tables"),
            ("CVE-2026-8461 FFmpeg vulnerability postmortem and mitigation", "incident_analysis", "incident_analysis", 30, "editorial"),
            ("How Raft consensus replicates log entries cleanly", "technical_explainer", "how_it_works", 0, ""),
        ]
        for topic, expected_cat, expected_spine, expected_recency, expected_focus in cases:
            with self.subTest(topic=topic):
                plan = classify_video_request(topic)
                self.assertEqual(INTAKE_CLASSIFIER_VERSION, plan["classifier_version"])
                self.assertEqual(expected_cat, plan["request_category"])
                self.assertEqual(expected_spine, plan["recommended_spine"])
                self.assertEqual(expected_recency, plan["recommended_recency_days"])
                self.assertEqual(expected_focus, plan["recommended_visual_focus"])
                self.assertGreaterEqual(len(plan["research_queries"]), 2)
                self.assertTrue(plan["editorial_angle"])

        overridden = classify_video_request(
            "Google launches Gemini 4 Neon",
            explicit_spine="comparison",
            explicit_visual_focus="code",
            explicit_recency_days=7,
        )
        self.assertEqual("model_release", overridden["request_category"])
        self.assertEqual("comparison", overridden["effective_spine"])
        self.assertEqual("code", overridden["effective_visual_focus"])
        self.assertEqual(7, overridden["effective_recency_days"])

    def test_extract_clean_subject_and_validate_intake_plan_fallback(self) -> None:
        subject = extract_clean_subject(
            'Create a 5 minute explainer titled "Gemini 4 Neon Architecture". Audience: engineers.'
        )
        self.assertEqual("Gemini 4 Neon Architecture", subject)
        fallback = classify_video_request("Gemini 4 Neon launch")
        self.assertEqual(fallback, validate_intake_plan({"request_category": "invalid"}, fallback))
        refined = validate_intake_plan(
            {
                "request_category": "head_to_head_comparison",
                "subject": "Gemini 4 Neon vs Carbon",
                "editorial_angle": "Compare speed, pricing, and safety skips.",
                "research_queries": [{"angle": "bench", "query": "Gemini 4 Neon vs Carbon benchmark"}],
            },
            fallback,
        )
        self.assertEqual("head_to_head_comparison", refined["request_category"])
        self.assertEqual(1, len(refined["research_queries"]))

    def test_owner_groupings_prevent_same_vendor_corroboration_and_allow_independent(self) -> None:
        self.assertEqual("google", DEFAULT_SOURCE_OWNERS["blog.google"])
        self.assertEqual("google", DEFAULT_SOURCE_OWNERS["deepmind.google"])
        self.assertNotEqual(
            DEFAULT_SOURCE_OWNERS["blog.google"],
            DEFAULT_SOURCE_OWNERS["artificialanalysis.ai"],
        )
        self.assertNotEqual(
            DEFAULT_SOURCE_OWNERS["blog.google"],
            DEFAULT_SOURCE_OWNERS["redwoodresearch.org"],
        )

    def test_gather_research_multi_query_dedup_and_partial_fault_tolerance(self) -> None:
        server = load_server_module()
        queries_seen: list[str] = []
        long_a = "Gemini 4 Neon scored 51.3 percent on WebExploitBench. " + ("detail " * 80)
        long_b = "Artificial Analysis measured 110 tokens per second for Neon. " + ("detail " * 80)

        def fake_search(query, *, max_results, include_domains, recency_days):
            queries_seen.append(query)
            if "error" in query:
                raise RuntimeError("transient secondary query timeout")
            if "benchmarks" in query:
                return [
                    {"title": "Blog", "url": "https://blog.google/neon", "raw_content": long_a},
                    {"title": "Bench", "url": "https://artificialanalysis.ai/neon", "raw_content": long_b},
                ]
            return [{"title": "Blog", "url": "https://blog.google/neon", "raw_content": long_a}]

        class FakeCompletions:
            def create(self, **kwargs):
                docs = [
                    json.loads(line)
                    for line in kwargs["messages"][0]["content"].splitlines()
                    if line.startswith('{"source_id":')
                ]
                claims = [
                    {
                        "text": "Gemini 4 Neon scored 51.3 percent on WebExploitBench.",
                        "supports": [{"source_id": docs[0]["source_id"], "excerpt": docs[0]["text"][:60]}],
                    }
                ]
                msg = type("M", (), {"content": json.dumps({"claims": claims})})()
                ch = type("C", (), {"message": msg})()
                return type("R", (), {"choices": [ch]})()

        fake_client = type("Client", (), {"chat": type("Chat", (), {"completions": FakeCompletions()})()})()
        with patch.object(server, "RESEARCH_ENABLED", True), \
             patch.object(server, "search_sources", side_effect=fake_search), \
             patch.object(server, "get_script_candidates", return_value=[(fake_client, "fake-model", "fake")]), \
             tempfile.TemporaryDirectory() as tmp:
            ledger = server.gather_research(
                "Gemini 4 Neon",
                "",
                job_dir=Path(tmp),
                extra_queries=["Gemini 4 Neon benchmarks", "Gemini 4 Neon error query"],
            )
            self.assertEqual(3, len(queries_seen))
            self.assertEqual("grounded", ledger["status"])
            self.assertEqual(2, len(ledger["documents"]))
            brief = format_architect_evidence_brief(
                ledger,
                [{"claim_id": ledger["claims"][0]["claim_id"], "text": ledger["claims"][0]["text"]}],
                classify_video_request("Gemini 4 Neon launch"),
            )
            self.assertIn("REQUEST CATEGORY: model_release", brief)
            self.assertIn("51.3 percent", brief)
            self.assertIn("artificialanalysis.ai", brief)

    def test_architect_and_script_prompts_include_intake_and_evidence_brief(self) -> None:
        server = load_server_module()
        intake = classify_video_request("Google launches Gemini 4 Neon")
        arch = server.build_architect_prompt(
            "Google launches Gemini 4 Neon",
            3,
            visual_focus="editorial",
            intake_plan=intake,
            evidence_brief="REQUEST CATEGORY: model_release. VERIFIED RESEARCH CLAIMS: 1. Neon hits 110 tok/s.",
        )
        script_p = server.build_prompt("Google launches Gemini 4 Neon", 3, visual_focus="editorial", intake_plan=intake)
        self.assertIn("VISUAL FOCUS (editorial)", arch)
        self.assertIn("110 tok/s", arch)
        self.assertIn("benchmark|leaderboard|scorecard|editorial", arch)
        self.assertIn("REQUEST CATEGORY: model_release", script_p)
        self.assertIn("benchmark_chart", script_p)
        self.assertIn("editorial_clipping", script_p)

    def test_systemd_unit_enables_research_by_default(self) -> None:
        unit = (ROOT / "systemd/video-factory.service").read_text(encoding="utf-8")
        self.assertIn("Environment=VIDEO_FACTORY_RESEARCH=true", unit)
        self.assertIn("--env VIDEO_FACTORY_RESEARCH", unit)


if __name__ == "__main__":
    unittest.main()
