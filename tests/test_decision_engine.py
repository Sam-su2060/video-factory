"""Tests for Stage 0 Decision Engine, auto-mode arbitration, and request conflict validation."""

import json
from pathlib import Path
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "video-factory" / "app"
sys.path.insert(0, str(APP_DIR))
sys.path.insert(0, str(ROOT / "tests"))

from video_factory.stages.decision_engine import (  # noqa: E402
    build_decision_triage_prompt,
    decide_video_plan,
    extract_comparison_entities,
)
from test_video_style_server import load_server_module  # noqa: E402

server = load_server_module()
HTTPException = server.HTTPException


class SimpleRateLimit(RuntimeError):
    status_code = 429


class DecisionEngineTests(unittest.TestCase):
    def test_safe_director_outcomes_and_fixed_settings(self):
        for error, reason in [(TimeoutError("private"), "timeout"), (RuntimeError("private"), "provider_failed"),
                              (SimpleRateLimit("private"), "rate_limited")]:
            def fail(_):
                raise error
            result = decide_video_plan("Queues", llm_caller=fail, overrides={"motion_mode":"off"})
            self.assertEqual(reason, result["triage_status"])
            self.assertFalse(result["effective_motion_enabled"])
            self.assertNotIn("private", json.dumps(result))
        self.assertEqual("disabled", decide_video_plan("Queues", constraints={"director_enabled": False})["triage_status"])
        self.assertEqual("unavailable", decide_video_plan("Queues")["triage_status"])

    def test_director_budget_and_distinct_fallback_causes(self):
        valid = json.dumps({"request_category": "technical_explainer"})
        limit = server.DECISION_TOKEN_LIMIT
        self.assertGreaterEqual(limit, 2 * 950)
        for content, reason, used, expected in (
            (valid, "stop", 1200, "validated"),
            ("```json\n" + valid + "\n```", None, 400, "validated"),
            ("{", "length", 900, "truncated"),
            (None, None, limit, "truncated"),
            ("{", "stop", 220, "invalid_response"),
            ("[]", "stop", 90, "invalid_response"),
        ):
            response = SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=reason)],
                usage=SimpleNamespace(completion_tokens=used),
            )
            with (self.subTest(reason=reason, used=used), patch.object(server, "DECISION_LLM_ENABLED", True),
                  patch.object(server, "make_openrouter_client") as client,
                  patch.object(server, "DECISION_LLM_MODEL", "pinned/director"),
                  patch.object(server, "_create_openrouter_completion", return_value=response) as create):
                caller = server._run_decision_llm_triage("Cameras", api_key="test", model_override="test/script")
                result = decide_video_plan("Cameras", llm_caller=caller, overrides={"target_duration_seconds": 150})
                self.assertEqual(expected, result["triage_status"])
                self.assertEqual(150, result["effective_duration_seconds"])
                create.assert_called_once()
                self.assertEqual("pinned/director", create.call_args.kwargs["model"])
                self.assertEqual(limit, create.call_args.kwargs["max_tokens"])
                self.assertEqual(0, client.return_value.with_options.call_args.kwargs["max_retries"])

    def test_compact_recovery_uses_normal_validation_and_honors_override(self):
        prompts = []
        def caller(prompt):
            prompts.append(prompt)
            return {"request_category":"technical_explainer", "recommended_duration_seconds": 80}
        for compact in (False, True):
            plan = decide_video_plan("Queues", constraints={"compact_prompt":compact, "aspect_ratio":"9:16"},
                                     overrides={"target_duration_seconds":50}, llm_caller=caller)
            self.assertEqual("validated", plan["triage_status"])
            self.assertEqual(50, plan["effective_duration_seconds"])
        self.assertLess(len(prompts[1]), len(prompts[0]))
        self.assertIn("visual_demonstration", prompts[1])

    def test_stdlib_only_import(self):
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.path.insert(0, 'video-factory/app'); import video_factory.stages.decision_engine as m; print(m.DECISION_ENGINE_VERSION)",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("decision-v1", proc.stdout)

    def test_herdr_vs_orca_vs_rex_comparison_plan(self):
        topic = "explain these terminal muliplexers with comparison of their different features and best fit ... herdr vs orca vs rex"
        entities = extract_comparison_entities(topic)
        self.assertEqual(["herdr", "orca", "rex"], entities)

        plan = decide_video_plan(
            topic,
            overrides={"motion_mode": "auto", "three_d_mode": "auto", "diagram_engine": "auto"},
            constraints={"draft": False, "default_research_enabled": True},
        )
        self.assertEqual("deterministic", plan["source"])
        self.assertEqual("head_to_head_comparison", plan["request_category"])
        self.assertEqual(["herdr", "orca", "rex"], plan["entities"])
        self.assertEqual("comparison", plan["effective_spine"])
        self.assertEqual("tables", plan["effective_visual_focus"])
        self.assertIs(True, plan["effective_research_enabled"])
        self.assertIs(False, plan["effective_motion_enabled"])
        self.assertIs(False, plan["effective_three_pilot_enabled"])
        # Ensure per-entity research queries cover all 3 contenders
        query_texts = " ".join(q["query"].lower() for q in plan["research_queries"])
        for name in ("herdr", "orca", "rex"):
            self.assertIn(name, query_texts)

    def test_auto_three_d_gating_for_architecture_short_and_draft(self):
        arch_topic = "How Kubernetes Scheduler, Ingress Controller, Queue Workers, and Database Replicas Route Requests Inside a Cluster Architecture"
        prod_plan = decide_video_plan(
            arch_topic,
            overrides={"target_duration_seconds": 180, "motion_mode": "auto", "three_d_mode": "auto"},
            constraints={"draft": False, "default_research_enabled": True},
        )
        self.assertIs(True, prod_plan["effective_motion_enabled"])
        self.assertIs(True, prod_plan["effective_three_pilot_enabled"])

        short_plan = decide_video_plan(
            arch_topic,
            overrides={"target_duration_seconds": 60, "motion_mode": "auto", "three_d_mode": "auto"},
            constraints={"draft": False, "default_research_enabled": True},
        )
        self.assertIs(False, short_plan["effective_three_pilot_enabled"])
        self.assertIn("auto_3d_disabled_short_duration", short_plan["policy_notes"])

        draft_plan = decide_video_plan(
            arch_topic,
            overrides={"target_duration_seconds": 180, "motion_mode": "auto", "three_d_mode": "auto"},
            constraints={"draft": True, "default_research_enabled": True},
        )
        self.assertIs(False, draft_plan["effective_three_pilot_enabled"])
        self.assertIn("auto_3d_disabled_in_draft", draft_plan["policy_notes"])

        non_sys_plan = decide_video_plan(
            "Study Guide and Certification Prep Roadmap",
            overrides={"target_duration_seconds": 180, "motion_mode": "auto", "three_d_mode": "auto", "diagram_engine": "auto"},
            constraints={"draft": False, "default_research_enabled": True},
        )
        self.assertIs(False, non_sys_plan["effective_three_pilot_enabled"])
        self.assertEqual("off", non_sys_plan["effective_diagram_engine"])

    def test_llm_triage_valid_and_malformed_fallback(self):
        topic = "Compare tmux vs zellij workflow and session persistence"
        prompt = build_decision_triage_prompt(topic, {})
        self.assertIn("request_category", prompt)

        llm_payload = {
            "request_category": "head_to_head_comparison",
            "subject": "tmux vs zellij",
            "entities": ["tmux", "zellij"],
            "needs_web_research": True,
            "recommended_recency_days": 30,
            "recommended_spine": "comparison",
            "recommended_visual_focus": "tables",
            "recommended_theme_palette": "teal-frost",
            "recommended_motion_enabled": False,
            "recommended_three_d_enabled": False,
            "spatial_architecture_score": 0.2,
            "dynamic_flow_score": 0.15,
            "recommended_diagram_engine": "remotion_elk",
            "recommended_duration_seconds": 180,
            "research_queries": [
                {"angle": "overview", "query": "tmux vs zellij comparison 2026"},
                {"angle": "entity_tmux", "query": "tmux session features"},
                {"angle": "entity_zellij", "query": "zellij layout plugins features"},
            ],
            "editorial_angle": "Compare pane management and plugin ergonomics.",
            "rationale": {"motion": "Comparison table communicates differences more clearly than motion flow."},
        }
        plan_llm = decide_video_plan(
            topic,
            overrides={"motion_mode": "auto", "three_d_mode": "auto"},
            constraints={"draft": False, "default_research_enabled": True},
            llm_caller=lambda _p: dict(llm_payload),
        )
        self.assertEqual("llm_validated", plan_llm["source"])
        self.assertEqual("teal-frost", plan_llm["effective_theme_palette"])
        self.assertIs(False, plan_llm["effective_motion_enabled"])
        for light, dark in (("studio-cobalt", "indigo-violet"), ("editorial-contrast", "editorial-obsidian")):
            def triage(_prompt):
                return dict(llm_payload, recommended_theme_palette=light)
            self.assertEqual(dark, decide_video_plan(topic, llm_caller=triage)["effective_theme_palette"])
            explicit = decide_video_plan(topic, overrides={"theme_palette": light}, llm_caller=triage)
            self.assertEqual(light, explicit["effective_theme_palette"])

        # Malformed or failing LLM falls back safely without raising
        plan_bad = decide_video_plan(
            topic,
            overrides={"motion_mode": "auto", "three_d_mode": "auto"},
            constraints={"draft": False, "default_research_enabled": True},
            llm_caller=lambda _p: json.loads("{bad json"),
        )
        self.assertEqual("deterministic", plan_bad["source"])
        self.assertEqual("head_to_head_comparison", plan_bad["request_category"])

    def test_topic_scope_changes_budget_and_invalid_triage_is_visible(self):
        short = {"aspect_ratio": "9:16"}
        quick = decide_video_plan("Quick overview of queues", constraints=short)
        deep = decide_video_plan("Queue internals", constraints=short, llm_caller=lambda _: {"request_category": "technical_explainer", "recommended_duration_seconds": 240})
        self.assertEqual((45, 75), (quick["effective_duration_seconds"], deep["effective_duration_seconds"]))
        self.assertEqual("brief", deep["duration_source"])
        self.assertLess(decide_video_plan("Quick overview of queues")["effective_duration_seconds"],
                        decide_video_plan("Queue internals")["effective_duration_seconds"])
        manual = decide_video_plan("Queue internals", constraints=short, overrides={"target_duration_seconds": 47})
        self.assertEqual((47, "requested"), (manual["effective_duration_seconds"], manual["duration_source"]))
        self.assertEqual("invalid_response", decide_video_plan("Queues", llm_caller=lambda _: {})["triage_status"])

        def fail(_):
            raise RuntimeError("private diagnostic")

        fallback = decide_video_plan("Queues", llm_caller=fail)
        self.assertEqual("provider_failed", fallback["triage_status"])
        self.assertNotIn("private diagnostic", str(fallback))

    def test_auto_flow_is_driven_by_story_and_fixed_settings_take_precedence(self):
        flow = decide_video_plan("How a request flows through a queue and worker pool")
        self.assertEqual("motion", flow["effective_visual_focus"])
        self.assertEqual("systems_blueprint", flow["effective_design_system"])
        self.assertTrue(flow["effective_motion_enabled"])
        locked = decide_video_plan("How queues work", overrides={"motion_mode": "off", "visual_focus": "tables"},
                                   llm_caller=lambda prompt: {"request_category": "technical_explainer",
                                       "recommended_visual_focus": "motion", "visual_demonstration": "Use a moving queue."})
        self.assertEqual("tables", locked["effective_visual_focus"])
        self.assertFalse(locked["effective_motion_enabled"])
        self.assertNotIn("moving queue", locked["visual_demonstration"])
        self.assertNotIn("motion", locked["rationale"])

    def test_director_guidance_reaches_prompts_without_imposing_automatic_spine(self):
        intake = {"request_category": "technical_explainer", "spine_explicit": False,
                  "visual_demonstration": "Show a packet reaching the router."}
        for build in (server.build_prompt, server.build_architect_prompt):
            prompt = build("Routing", 2, intake_plan=intake, spine_template="how_it_works")
            self.assertIn(intake["visual_demonstration"], prompt)
            self.assertNotIn("NARRATIVE SPINE (how_it_works)", prompt)
            requested = build("Routing", 2, intake_plan=dict(intake, spine_explicit=True), spine_template="walkthrough")
            self.assertIn("NARRATIVE SPINE (walkthrough)", requested)

    def test_user_overrides_and_request_conflicts(self):
        plan_ovr = decide_video_plan(
            "herdr vs orca vs rex",
            overrides={
                "motion_mode": "on",
                "three_d_mode": "on",
                "diagram_engine": "drawio",
                "research_enabled": False,
            },
            constraints={"draft": False, "default_research_enabled": True},
        )
        self.assertIs(False, plan_ovr["effective_research_enabled"])
        self.assertIs(True, plan_ovr["effective_motion_enabled"])
        self.assertIs(True, plan_ovr["effective_three_pilot_enabled"])
        self.assertEqual("drawio", plan_ovr["effective_diagram_engine"])
        self.assertTrue(plan_ovr["overridden_by_user"]["motion_mode"])
        self.assertTrue(plan_ovr["overridden_by_user"]["three_d_mode"])
        self.assertTrue(plan_ovr["overridden_by_user"]["diagram_engine"])

        req_3d_conflict = server.VideoRequest()
        req_3d_conflict.topic = "Test"
        req_3d_conflict.three_d_mode = "off"
        req_3d_conflict.three_pilot_enabled = True
        with self.assertRaises(HTTPException) as ctx1:
            server.normalized_request_metadata(req_3d_conflict, "Test", None)
        self.assertEqual(422, ctx1.exception.status_code)

        req_diag_conflict = server.VideoRequest()
        req_diag_conflict.topic = "Test"
        req_diag_conflict.diagram_engine = "off"
        req_diag_conflict.render_drawio_diagrams = True
        with self.assertRaises(HTTPException) as ctx2:
            server.normalized_request_metadata(req_diag_conflict, "Test", None)
        self.assertEqual(422, ctx2.exception.status_code)


if __name__ == "__main__":
    unittest.main()
