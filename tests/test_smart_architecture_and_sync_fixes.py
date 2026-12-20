"""Regression suite for job_e1577441 & job_cc6253fe video anomalies, smart topic architecture, and visual-narration sync."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "video-factory/app"))

from test_video_style_server import load_server_module  # noqa: E402
from video_factory.providers.tts import build_prepared_tts  # noqa: E402
from video_factory.stages import thumbnail as thumb_stage  # noqa: E402
from video_factory.stages.beats import (  # noqa: E402
    _infer_2d_motion_variant,
    plan_beat_sheet,
)
from video_factory.stages.decision_engine import (  # noqa: E402
    build_decision_triage_prompt,
    decide_video_plan,
    extract_comparison_entities,
)
from video_factory.stages.intake import classify_video_request  # noqa: E402
from video_factory.stages.verifier import (  # noqa: E402
    repair_beat_sheet_deterministically,
    verify_pre_tts_plan,
)


def _find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    candidate = Path("/home/user3/.local/bin/node")
    if candidate.exists():
        return str(candidate)
    return None


class SmartArchitectureAndSyncFixesTest(unittest.TestCase):
    def test_stage0_decision_llm_triage_uses_make_openrouter_client_and_env_fallback(self) -> None:
        server = load_server_module()
        captured: dict = {}

        class FakeResponse:
            choices = [
                type(
                    "C",
                    (),
                    {
                        "message": type(
                            "M",
                            (),
                            {
                                "content": json.dumps(
                                    {
                                        "request_category": "incident_analysis",
                                        "subject": "Claude local file parsing refusal",
                                        "entities": ["Claude"],
                                        "editorial_angle": "Investigate why safety classifiers shut down local parsing loops.",
                                        "needs_web_research": True,
                                        "recommended_recency_days": 30,
                                        "recommended_spine": "incident_analysis",
                                        "recommended_visual_focus": "editorial",
                                        "recommended_theme_palette": "amber-incident",
                                        "recommended_motion_enabled": False,
                                        "recommended_three_d_enabled": False,
                                        "spatial_architecture_score": 0.3,
                                        "dynamic_flow_score": 0.2,
                                        "recommended_diagram_engine": "remotion_elk",
                                        "recommended_duration_seconds": 180,
                                        "research_queries": [
                                            {"angle": "incident", "query": "Claude refused shut down local file parsing"}
                                        ],
                                        "rationale": {"visual_focus": "Incident postmortem structure"},
                                    }
                                )
                            },
                        )()
                    },
                )()
            ]

        class FakeClient:
            def with_options(self, **kwargs):
                captured["options"] = kwargs
                return self

        def fake_make_client(key: str):
            captured["key"] = key
            return FakeClient()

        def fake_completion(client, **kwargs):
            captured["model"] = kwargs.get("model")
            return FakeResponse()

        with (
            patch.object(server, "DECISION_LLM_ENABLED", True),
            patch.object(server, "OPENROUTER_API_KEY", "sk-or-test-env-key"),
            patch.object(server, "make_openrouter_client", side_effect=fake_make_client),
            patch.object(server, "_create_openrouter_completion", side_effect=fake_completion),
        ):
            caller = server._run_decision_llm_triage(
                "Inside Frontier AI Guardrails: Why Claude Refused and Shut Down Over Local File Parsing",
                api_key="",  # Empty job key must fall back to OPENROUTER_API_KEY
            )
            self.assertIsNotNone(caller)
            plan = decide_video_plan(
                "Inside Frontier AI Guardrails: Why Claude Refused and Shut Down Over Local File Parsing",
                overrides={"motion_mode": "auto", "three_d_mode": "auto", "diagram_engine": "auto"},
                llm_caller=caller,
            )

        self.assertEqual("sk-or-test-env-key", captured["key"])
        self.assertEqual("llm_validated", plan["source"])
        self.assertEqual("incident_analysis", plan["request_category"])
        self.assertEqual("amber-incident", plan["effective_theme_palette"])
        self.assertIs(False, plan["effective_motion_enabled"])

    def test_topic_classification_entity_extraction_and_distinct_visual_styles(self) -> None:
        # 1. job_e1577441 topic: guardrail refusal/shutdown incident must NOT be model_release
        guardrail_topic = "Inside Frontier AI Guardrails: Why Claude Refused and Shut Down Over Local File Parsing"
        intake_inc = classify_video_request(guardrail_topic)
        self.assertEqual("incident_analysis", intake_inc["request_category"])
        plan_inc = decide_video_plan(
            guardrail_topic,
            overrides={"motion_mode": "auto", "three_d_mode": "auto", "diagram_engine": "auto"},
        )
        self.assertEqual("incident_analysis", plan_inc["request_category"])
        self.assertEqual("incident_analysis", plan_inc["effective_spine"])
        self.assertEqual("amber-incident", plan_inc["effective_theme_palette"])
        self.assertIs(False, plan_inc["effective_motion_enabled"])

        # 2. job_cc6253fe topic: decimal version numbers must NEVER split entities into ["2", "gemini"]
        vs_topic = "GPT-6.3 Astra vs fable5.2 vs gemini 4 neon"
        entities = extract_comparison_entities(vs_topic)
        self.assertEqual(["GPT-6.3 Astra", "fable5.2", "gemini 4 neon"], entities)
        plan_vs = decide_video_plan(
            vs_topic,
            overrides={"motion_mode": "auto", "three_d_mode": "auto", "diagram_engine": "auto"},
        )
        self.assertEqual("head_to_head_comparison", plan_vs["request_category"])
        self.assertEqual("comparison", plan_vs["effective_spine"])
        self.assertEqual("editorial-obsidian", plan_vs["effective_theme_palette"])
        self.assertEqual(["GPT-6.3 Astra", "fable5.2", "gemini 4 neon"], plan_vs["entities"])

        # 3. Four distinct archetypes produce distinct palettes & spines (no fixed template!)
        plan_ops = decide_video_plan("How to configure Kubernetes Ingress with Podman and Terraform")
        plan_sys = decide_video_plan("How Raft consensus handles leader elections and log replication")
        plan_cli_vs = decide_video_plan("herdr vs orca vs rex terminal multiplexers")
        palettes = {
            plan_inc["effective_theme_palette"],
            plan_vs["effective_theme_palette"],
            plan_ops["effective_theme_palette"],
            plan_sys["effective_theme_palette"],
            plan_cli_vs["effective_theme_palette"],
        }
        self.assertGreaterEqual(len(palettes), 5, f"Expected distinct topic palettes, got {palettes}")

        # 4. Architect prompt tailors storyboard architecture to the topic archetype
        server = load_server_module()
        inc_prompt = server.build_architect_prompt(guardrail_topic, 3, intake_plan=plan_inc, motion_enabled=False)
        vs_prompt = server.build_architect_prompt(vs_topic, 4, intake_plan=plan_vs, motion_enabled=False)
        self.assertIn("Incident / Failure Investigation", inc_prompt)
        self.assertIn("Head-to-Head Showdown", vs_prompt)
        self.assertNotIn("Incident / Failure Investigation", vs_prompt)
        self.assertIn("VISUAL IDENTITY & PALETTE VARIETY", build_decision_triage_prompt(guardrail_topic, plan_inc))

    def test_sanitizers_and_seo_fix_command_spacing_word_truncation_hashtags_and_sources(self) -> None:
        server = load_server_module()

        # Command spacing: preserve space before ./path and after error colons
        cmds = server._sanitize_command_list(
            [
                "python -m agent.runner --parse-dir ./media_tools",
                "APIError: 400 RefusalTriggered - Request flagged",
                "curl http : //localhost : 8080/health",
            ]
        )
        self.assertEqual("python -m agent.runner --parse-dir ./media_tools", cmds[0])
        self.assertEqual("APIError: 400 RefusalTriggered - Request flagged", cmds[1])
        self.assertIn("http://localhost:8080/health", cmds[2])

        # Comparison label truncation: never chop mid-word ("Survivabilit")
        comp = server._sanitize_comparison_items(
            [
                {
                    "label": "Autonomous Task Survivability",
                    "value": "Context Continuity",
                    "detail": "Local agent architectures require state persistence and graceful degradation.",
                }
            ]
        )
        self.assertEqual(1, len(comp))
        self.assertLessEqual(len(comp[0]["label"]), 28)
        self.assertNotIn("Survivabilit", comp[0]["label"])

        # Source citation truncation: strip dangling trailing question words ("what")
        cit = server._truncate_on_word_boundary(
            "GPT-6.3 Astra vs Gemini 4 Neon vs Claude Fable 5.2: what buys a better result?",
            60,
        )
        self.assertFalse(cit.lower().endswith(" what"), cit)
        self.assertTrue(cit.endswith("5.2"), cit)

        # SEO hashtags filter stopwords (#Why, #vs, #Inside) and Sources deduplicate trailing slashes
        seo_inc = server._build_seo_metadata(
            {"title": "Inside Frontier AI Guardrails: Why Claude Refused and Shut Down", "sections": []},
            "Inside Frontier AI Guardrails: Why Claude Refused and Shut Down",
            3,
        )
        self.assertNotIn("#Why", seo_inc["hashtags"])
        self.assertNotIn("#Inside", seo_inc["hashtags"])
        seo_vs = server._build_seo_metadata(
            {"title": "GPT-6.3 Astra vs Claude Fable 5.2 vs Gemini 4 Neon", "sections": []},
            "GPT-6.3 Astra vs Claude Fable 5.2 vs Gemini 4 Neon",
            4,
        )
        self.assertNotIn("#vs", seo_vs["hashtags"])

        desc = server._append_sources_to_description(
            "Summary",
            [
                "https://openai.com/index/introducing-gpt-6-3-astra",
                "https://llmleaderboard.com/guides/test",
                "https://openai.com/index/introducing-gpt-6-3-astra/",
            ],
        )
        self.assertEqual(1, desc.count("introducing-gpt-6-3-astra"))

        merged = server._merge_seo_metadata(
            seo_inc,
            {"pinned_comment": "Have you hit false-positive safety refusals in your coding agent?"},
        )
        self.assertEqual(
            "Have you hit false-positive safety refusals in your coding agent?",
            merged["pinned_comment"],
        )

    def test_beat_planner_fixes_scorecard_order_diagram_branches_and_motion_hijack(self) -> None:
        # 1. MetricScorecard must be strictly monotonic starting at 0 (never [2, 0, 0, 1, 1, 1] or blank Beat 0)
        sections = [
            {
                "id": "s1",
                "section_title": "Real Limits: The ==Developer Tax==",
                "visual_hint": "scorecard",
                "content_kind": "illustrative",
                "duration_seconds": 28.0,
                "text": (
                    "For example, unplanned refusal halts introduce measurable friction into production agents. "
                    "An abrupt shutdown inflicts a 100 percent context loss penalty, wiping traces instantly. "
                    "Rebuilding multi-step trajectory state incurs over 45 seconds of latency. "
                    "Repeated failed recovery loops multiply token overhead by 3.2 times across retries."
                ),
                "metric_cards": [
                    {"label": "Context Loss Penalty", "value": "100%", "badge": "Critical", "tone": "risk"},
                    {"label": "Trajectory Recovery Latency", "value": "+45s", "badge": "Overhead"},
                    {"label": "Redundant Token Overhead", "value": "3.2x", "badge": "Cost Tax"},
                ],
                "claim_ids": [],
            },
            {
                "id": "s2",
                "section_title": "Engineering the ==Sanitization Gateway==",
                "visual_hint": "workflow",
                "content_kind": "explanatory",
                "duration_seconds": 24.0,
                "text": (
                    "Raw local source files enter a sanitization gateway. "
                    "An AST token scrubber neutralizes regex patterns. "
                    "Clean prompts pass directly to provider APIs for inference. "
                    "Finally an on-disk metadata cache hydrates original signatures locally."
                ),
                "diagram_nodes": [
                    {"id": "g1", "label": "Local Source Tree", "kind": "storage"},
                    {"id": "g2", "label": "Sanitization Gateway", "kind": "gateway"},
                    {"id": "g3", "label": "AST Token Scrubber", "kind": "service"},
                    {"id": "g4", "label": "Hydration Metadata Cache", "kind": "cache"},
                    {"id": "g5", "label": "Frontier Inference API", "kind": "external"},
                ],
                "diagram_edges": [
                    {"from": "g1", "to": "g2", "label": "read files"},
                    {"from": "g2", "to": "g3", "label": "strip patterns"},
                    {"from": "g3", "to": "g4", "label": "cache keys"},
                    {"from": "g3", "to": "g5", "label": "clean prompt"},
                ],
                "claim_ids": [],
            },
            {
                "id": "s3",
                "section_title": "Tri-Model ==Production Router==",
                "visual_hint": "concept",
                "content_kind": "explanatory",
                "duration_seconds": 24.0,
                "text": (
                    "Production architectures route tasks across three models dynamically. "
                    "Incoming workloads hit a classification layer. "
                    "Gemini 4 Neon handles high-throughput triage. "
                    "Routine agents route to GPT-6.3 Astra, while Claude Fable 5.2 acts as an escalation fallback."
                ),
                "key_points": [
                    "Complexity classification layer",
                    "Neon handles triage",
                    "Astra runs core agents",
                    "Fable handles escalations",
                ],
                "claim_ids": [],
            },
        ]
        tts = build_prepared_tts(sections)
        sheet = plan_beat_sheet({"title": "Guardrails & Routing", "sections": sections}, tts)

        # s1 MetricScorecard: Beat 0 starts at focus_index 0, monotonically 0 -> 1 -> 2
        s1_focus = [b["focal_target"].get("focus_index") for b in sheet["sections"][0]["beats"]]
        self.assertEqual(0, s1_focus[0], f"Beat 0 must not be None or out-of-order: {s1_focus}")
        self.assertEqual(sorted(s1_focus), s1_focus, f"Expected monotonic sequence, got {s1_focus}")
        self.assertEqual({0, 1, 2}, set(s1_focus))

        # s2 Diagram: g5 (Frontier Inference API) must appear BEFORE g4 (Hydration Metadata Cache) to match narration!
        s2_active = [b["focal_target"].get("active_node_id") for b in sheet["sections"][1]["beats"]]
        self.assertIn("g5", s2_active)
        self.assertIn("g4", s2_active)
        self.assertLess(s2_active.index("g5"), s2_active.index("g4"), f"Expected g5 before g4: {s2_active}")

        # s3 Concept: single mention of "fallback" must NOT trigger SRE motion-failure-recovery
        self.assertNotEqual("motion-failure-recovery", _infer_2d_motion_variant(sections[2]["text"]))
        self.assertNotEqual("motion-failure-recovery", sheet["sections"][2].get("motion_scene"))

    def test_verifier_catches_backward_focus_jump_and_unspoken_stat_values(self) -> None:
        script = {
            "title": "Cost Trap & Tax",
            "sections": [
                {
                    "id": "s1",
                    "section_title": "The Cost Trap",
                    "visual_hint": "stat_contrast",
                    "content_kind": "factual",
                    "duration_seconds": 16.0,
                    "text": "Selecting models from leaderboards creates huge cost variance of over ten times between contenders.",
                    "stat_contrast": {
                        "before_label": "Claude Fable 5.2 Run",
                        "before_value": "$49.98",
                        "after_label": "GPT-6.3 Astra Run",
                        "after_value": "$4.40",
                        "delta_badge": "-91.2%",
                        "kicker": "Cost per task",
                    },
                    "claim_ids": [],
                },
                {
                    "id": "s2",
                    "section_title": "Developer Tax",
                    "visual_hint": "scorecard",
                    "content_kind": "illustrative",
                    "duration_seconds": 18.0,
                    "text": (
                        "For example, abrupt shutdowns cause 100 percent context loss penalty, "
                        "45 seconds of trajectory recovery latency, and repeated token overhead."
                    ),
                    "metric_cards": [
                        {"label": "Context Loss Penalty", "value": "100%"},
                        {"label": "Trajectory Recovery Latency", "value": "+45s"},
                        {"label": "Redundant Token Overhead", "value": "3.2x"},
                    ],
                    "claim_ids": [],
                },
            ],
        }
        tts = build_prepared_tts(script["sections"])
        sheet = plan_beat_sheet(script, tts)
        # Inject the exact job_e1577441 s5 backward jump [2, 0, 1] into s2 beats
        s2_beats = sheet["sections"][1]["beats"]
        for i, val in enumerate([2, 0, 1][: len(s2_beats)]):
            s2_beats[i]["focal_target"]["focus_index"] = val

        report = verify_pre_tts_plan(script, tts, sheet, topic=script["title"])
        anomalies = {(a["code"], a.get("section_id"), a["owner"]) for a in report["anomalies"]}
        self.assertIn(("visual_narration_parity_gap", "s1", "content_fixable"), anomalies)
        self.assertIn(("visual_narration_parity_gap", "s2", "content_fixable"), anomalies)
        self.assertIn(("beat_focus_oscillation", "s2", "plan_fixable"), anomalies)

        # Deterministic repair must fix s2's backward jump into clean monotonic order
        repaired_sheet, actions = repair_beat_sheet_deterministically(script, tts, sheet, report)
        self.assertTrue(any(a.startswith("smoothed_oscillation:s2") for a in actions))
        repaired_seq = [b["focal_target"]["focus_index"] for b in repaired_sheet["sections"][1]["beats"]]
        self.assertEqual(sorted(repaired_seq), repaired_seq, repaired_seq)

    def test_theme_aware_thumbnails_and_remotion_scene_visual_fixes(self) -> None:
        # Incident metric cards must extract warning tone (never positive green!)
        inc_hero = thumb_stage.extract_thumbnail_hero_data(
            [
                {
                    "section_title": "Real Limits: The Developer Tax",
                    "metric_cards": [
                        {"label": "Context Loss Penalty", "value": "100%", "badge": "Critical"},
                        {"label": "Trajectory Recovery Latency", "value": "+45s", "badge": "Overhead"},
                    ],
                }
            ],
            topic="Why Claude Refused and Shut Down",
            request_category="incident_analysis",
        )
        self.assertEqual("warning", inc_hero["tone"])

        node = _find_node()
        if not node or not (REMOTION / "node_modules/typescript").is_dir():
            self.skipTest("Node/Remotion unavailable")

        probe_js = r"""
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const { renderToStaticMarkup } = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
let frame = 10;
const Div = ({ children, ...props }) => React.createElement('div', props, children);
const remotion = {
  ...realRemotion,
  useCurrentFrame: () => frame,
  useVideoConfig: () => ({ fps: 30, width: 1920, height: 1080, durationInFrames: 900 }),
  AbsoluteFill: Div, Sequence: Div, Audio: () => null, Img: () => null, staticFile: (v) => v,
};
const origLoad = Module._load;
Module._load = function (id, parent, main) {
  return id === 'remotion' ? remotion : origLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) {
  Module._extensions[ext] = (m, filename) => {
    const out = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true },
    }).outputText;
    m._compile(out, filename);
  };
}
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };

const comp = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const thumbComp = localRequire(path.resolve('src/compositions/TopicThumbnailStill.tsx'));
const { MetricScorecard } = localRequire(path.resolve('src/scenes/MetricScorecard.tsx'));
const { KineticStatContrast } = localRequire(path.resolve('src/scenes/KineticStatContrast.tsx'));
const { ScoreboardTracker } = localRequire(path.resolve('src/scenes/ScoreboardTracker.tsx'));
const { MotionArchitectureScene } = localRequire(path.resolve('src/scenes/MotionArchitectureScene.tsx'));

// 1. MetricScorecard overview beat (focus_index omitted on Beat 0) renders visible preview instead of opacity:0 blank screen
frame = 10;
const mcBeats = [
  { anchor_id: 'b0', section_id: 's8', start_frame: 0, end_frame: 90, scene: 'metric-card', focal_target: { total_items: 2 } },
  { anchor_id: 'b1', section_id: 's8', start_frame: 90, end_frame: 180, scene: 'metric-card', focal_target: { focus_index: 0, total_items: 2 } },
  { anchor_id: 'b2', section_id: 's8', start_frame: 180, end_frame: 270, scene: 'metric-card', focal_target: { focus_index: 1, total_items: 2 } },
];
const mcOverview = renderToStaticMarkup(React.createElement(MetricScorecard, {
  items: [{ label: 'Terminal Champion', value: 'Astra' }, { label: 'Reasoning Ceiling', value: 'Fable' }],
  accent: '#34d399',
  beat: mcBeats[0],
  beats: mcBeats,
  sectionStartFrame: 0,
}));
assert(mcOverview.includes('opacity:0.72'), 'Overview beat must not hide all cards at opacity:0');

// 2. KineticStatContrast keeps teaser visible on Beat 1 (!rev1, non-cold-open)
frame = 140;
const scBeats = [
  { anchor_id: 'b0', section_id: 's1', start_frame: 0, end_frame: 120, scene: 'cold-open-hook', focal_target: { focus_index: 0 } },
  { anchor_id: 'b1', section_id: 's1', start_frame: 120, end_frame: 240, scene: 'stat-contrast', focal_target: { focus_index: 0 } },
  { anchor_id: 'b2', section_id: 's1', start_frame: 240, end_frame: 360, scene: 'stat-contrast', focal_target: { focus_index: 1 } },
];
const scBeat1 = renderToStaticMarkup(React.createElement(KineticStatContrast, {
  data: { before_label: 'Fable', before_value: '$49.98', after_label: 'Astra', after_value: '$4.40', delta_badge: '-91%', kicker: 'CLI Cost' },
  accent: '#34d399',
  beat: scBeats[1],
  beats: scBeats,
  sectionStartFrame: 0,
}));
assert(scBeat1.includes('data-pending-teaser="true"') && scBeat1.includes('Comparing...'));

// 3. ScoreboardTracker increments live score progressively (1 - 0 on Round 1, 2 - 0 on Round 2)
const sbBeats = [
  { anchor_id: 'b0', section_id: 's5', start_frame: 0, end_frame: 120, scene: 'scoreboard-round', focal_target: { focus_index: 0 } },
  { anchor_id: 'b1', section_id: 's5', start_frame: 120, end_frame: 240, scene: 'scoreboard-round', focal_target: { focus_index: 1 } },
];
const board = {
  left_name: 'Fable 5.2',
  right_name: 'Astra',
  left_score: 2,
  right_score: 0,
  rounds: [
    { category: 'Intelligence Index', winner: 'left', note: '64.8 vs 64.0' },
    { category: 'FrontierCode', winner: 'left', note: '48.8% vs 48.4%' },
  ],
};
frame = 30;
const sbRound1 = renderToStaticMarkup(React.createElement(ScoreboardTracker, { board, accent: '#34d399', beat: sbBeats[0], beats: sbBeats, sectionStartFrame: 0 }));
assert(sbRound1.includes('<span>1</span>') && !sbRound1.includes('<span>2</span>'), 'Round 1 should show live tally 1-0, not spoil 2-0');
frame = 150;
const sbRound2 = renderToStaticMarkup(React.createElement(ScoreboardTracker, { board, accent: '#34d399', beat: sbBeats[1], beats: sbBeats, sectionStartFrame: 0 }));
assert(sbRound2.includes('<span>2</span>'), 'Round 2 should reach final tally 2-0');

// 4. MotionArchitectureScene shows Stage 1..4 for 4 locked steps without duplicating Stage 1
frame = 50;
const m4 = renderToStaticMarkup(React.createElement(MotionArchitectureScene, {
  variant: 'motion-request-flow',
  stages: [
    { id: 'point_1', label: 'Parse', role: 'Step 01' },
    { id: 'point_2', label: 'Match', role: 'Step 02' },
    { id: 'point_3', label: 'Evaluate', role: 'Step 03' },
    { id: 'point_4', label: 'Terminate', role: 'Step 04' },
  ],
  accent: '#34d399',
  disclosureLabel: 'Step-by-step walkthrough',
  focusedStageIndex: 3,
}));
assert(m4.includes('Stage 4'), 'Step 4 must display Stage 4, not Stage 3');

// 5. TerminalPanel styles error/output lines without fake '$' prompt
const termHtml = renderToStaticMarkup(React.createElement(comp.SectionVisual, {
  section: {
    id: 's1',
    section_title: 'Crash Trace',
    text: 'Agent runner failed.',
    visual_hint: 'terminal',
    visual_icon: 'terminal',
    content_kind: 'illustrative',
    duration_seconds: 12,
    audio_path: '',
    command_list: [
      'python -m agent.runner --parse-dir ./media_tools',
      'APIError: 400 RefusalTriggered',
      'Process terminated: exit code 1',
    ],
    key_points: ['Command run', 'Safety refusal'],
  },
  theme: comp.getTheme('Guardrails', 'amber-incident'),
  topic: 'Guardrails',
  sectionStartFrame: 0,
}));
assert(termHtml.includes('data-terminal-line-kind="command"'));
assert(termHtml.includes('data-terminal-line-kind="output"'));
assert(termHtml.includes('APIError: 400 RefusalTriggered'));

// 6. TopicThumbnailStill adapts colors to theme_palette & warning tone (incident != obsidian emerald)
const thumbInc = renderToStaticMarkup(React.createElement(thumbComp.TopicThumbnailStill, {
  title: 'AGENT LOOP KILLED',
  subtitle: 'Why Claude Refused',
  theme_palette: 'amber-incident',
  request_category: 'incident_analysis',
  layout: 'data_hero',
  banner_text: 'GUARDRAIL ALERT',
  hero_data: {
    kind: 'points',
    tone: 'warning',
    kicker: 'DEVELOPER TAX',
    items: [{ label: 'Context Loss Penalty', display_value: '100%', highlight: true }],
  },
}));
const thumbObs = renderToStaticMarkup(React.createElement(thumbComp.TopicThumbnailStill, {
  title: 'WHICH MODEL WINS?',
  subtitle: 'Astra vs Fable vs Neon',
  theme_palette: 'editorial-obsidian',
  request_category: 'head_to_head_comparison',
  layout: 'data_hero',
  banner_text: 'PRODUCTION BENCHMARK',
  hero_data: {
    kind: 'bars',
    tone: 'positive',
    kicker: 'TERMINAL-BENCH',
    items: [
      { label: 'Astra', display_value: '67.3%', ratio: 0.94, highlight: true },
      { label: 'Fable', display_value: '65.8%', ratio: 0.91, highlight: false },
    ],
  },
}));
assert(thumbInc.includes('#f87171') && !thumbInc.includes('#34d399'), 'Incident thumbnail must use warning amber/red, never positive emerald');
assert(thumbObs.includes('#34d399'), 'Positive obsidian benchmark thumbnail keeps emerald highlight');

console.log('SMART_ARCH_SYNC_SSR_OK');
"""
        res = subprocess.run(
            [node, "-e", probe_js],
            cwd=REMOTION,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("SMART_ARCH_SYNC_SSR_OK", res.stdout)


class InventedNameTest(unittest.TestCase):
    def test_invented_names_are_sent_for_rewriting_and_real_names_are_kept(self):
        from video_factory.stages.verifier import invented_person_names
        corpus = "stripe explains how card payments are authorised"
        self.assertEqual(["Maya"], invented_person_names(
            "Maya taps her card. The bank that issued Maya\u2019s card checks it. Stripe\u2019s docs explain why.", corpus))
        self.assertEqual([], invented_person_names("Software uses rules. Who checks it? Fixing Hardware uses a camera.", corpus))
        self.assertEqual([], invented_person_names("You tap your card and someone at the till waits.", corpus))

if __name__ == "__main__":
    unittest.main()
