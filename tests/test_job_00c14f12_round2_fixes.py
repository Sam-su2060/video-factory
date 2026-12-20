"""Regression suite for job_00c14f12 Round 2 fixes, Obsidian Slate dark mode, and Smart Auto Remotion thumbnails."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "video-factory/app"))

from test_video_style_server import load_server_module  # noqa: E402
from video_factory.providers.tts import build_prepared_tts  # noqa: E402
from video_factory.stages import thumbnail as thumb_stage  # noqa: E402
from video_factory.stages.beats import _infer_2d_motion_variant, plan_beat_sheet  # noqa: E402
from video_factory.stages.decision_engine import decide_video_plan  # noqa: E402
from video_factory.stages.timeline import _subtitle_chunks  # noqa: E402


FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"x" * 64


def _find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    candidate = Path("/home/user3/.local/bin/node")
    if candidate.exists():
        return str(candidate)
    return None


class Job00c14f12Round2FixesTest(unittest.TestCase):
    def test_editorial_obsidian_dark_mode_is_auto_default_while_preserving_opt_in(self) -> None:
        comp_plan = decide_video_plan(
            "GPT-6.3 Astra : Benchmarks & comparison to other top tier models",
            audience="Tech-curious general viewers",
        )
        self.assertEqual("editorial-obsidian", comp_plan["effective_theme_palette"])

        rel_plan = decide_video_plan("GPT-6.3 Astra Release Deep Dive", overrides={"visual_focus": "editorial"})
        self.assertEqual("editorial-obsidian", rel_plan["effective_theme_palette"])

        opt_cobalt = decide_video_plan(
            "GPT-6.3 Astra vs Claude Fable 5.2",
            overrides={"theme_palette": "studio-cobalt"},
        )
        self.assertEqual("studio-cobalt", opt_cobalt["effective_theme_palette"])

        opt_contrast = decide_video_plan(
            "GPT-6.3 Astra Release",
            overrides={"theme_palette": "editorial-contrast"},
        )
        self.assertEqual("editorial-contrast", opt_contrast["effective_theme_palette"])

    def test_remotion_data_smart_auto_hero_extraction_and_zero_ai_generation(self) -> None:
        self.assertEqual("remotion_data", thumb_stage.DEFAULT_THUMBNAIL_MODE)
        self.assertEqual(
            "remotion_data",
            thumb_stage.resolve_effective_thumbnail_mode("auto", env_default="remotion_data", has_api_key=False),
        )
        self.assertEqual(
            "remotion_data",
            thumb_stage.resolve_effective_thumbnail_mode("", env_default="remotion_data", has_api_key=True),
        )

        # 1. Benchmark chart + scoreboard -> data_hero with bars and footer verdict
        bench_sections = [
            {
                "section_title": "The Frontier Standoff",
                "stat_contrast": {
                    "before_label": "Claude CLI",
                    "before_value": "$49.98",
                    "after_label": "Astra CLI",
                    "after_value": "$4.40",
                    "delta_badge": "-91% cost",
                    "tone": "positive",
                },
            },
            {
                "section_title": "Terminal-Bench 4.1",
                "benchmark_chart": {
                    "title": "Terminal-Bench 4.1 Success Rate (%)",
                    "items": [
                        {"label": "GPT-6.3 Astra", "value": 67.3, "display_value": "67.3% ($4.40)", "highlight": True},
                        {"label": "Claude Fable 5.2", "value": 65.8, "display_value": "65.8% ($49.98)"},
                        {"label": "Gemini 4 Neon", "value": 61.2, "display_value": "61.2% ($5.82)"},
                    ],
                },
            },
            {
                "section_title": "Legal Agent Benchmark",
                "scoreboard": {
                    "left_name": "GPT-6.3 Astra",
                    "right_name": "Frontier Rivals",
                    "left_score": 18,
                    "right_score": 7,
                    "rounds": [
                        {"category": "R1", "winner": "left"},
                        {"category": "R2", "winner": "left"},
                        {"category": "R3", "winner": "left"},
                    ],
                },
            },
        ]
        hero_bars = thumb_stage.extract_thumbnail_hero_data(
            bench_sections,
            topic="GPT-6.3 Astra Benchmarks",
            request_category="head_to_head_comparison",
            entities=["GPT-6.3 Astra", "Claude Fable 5.2"],
        )
        self.assertEqual("bars", hero_bars["kind"])
        self.assertEqual(3, len(hero_bars["items"]))
        self.assertEqual("3 - 0 (GPT-6.3 Astra)", hero_bars["footer_value"])
        self.assertEqual("-91% COST", hero_bars["auto_banner"])
        self.assertEqual(
            "data_hero",
            thumb_stage.resolve_thumbnail_layout("remotion_data", hero_data=hero_bars, request_category="head_to_head_comparison"),
        )

        # 2. Pure stat_contrast without benchmark/leaderboard -> metric_contrast
        hero_mc = thumb_stage.extract_thumbnail_hero_data([bench_sections[0]], topic="Astra Pricing")
        self.assertEqual("metric_contrast", hero_mc["kind"])
        self.assertEqual("$4.40", hero_mc["after_value"])
        self.assertEqual("metric_contrast", thumb_stage.resolve_thumbnail_layout("remotion_data", hero_data=hero_mc))

        # 3. Comparison with scoreboard only (no bars/metric_contrast) -> split_vs
        hero_vs = thumb_stage.extract_thumbnail_hero_data(
            [bench_sections[2]],
            topic="GPT-6.3 Astra vs Claude Fable 5.2",
            request_category="head_to_head_comparison",
            entities=["GPT-6.3 Astra", "Claude Fable 5.2"],
        )
        self.assertEqual("vs", hero_vs["kind"])
        self.assertEqual("3 WINS", hero_vs["left_stat"])
        self.assertEqual(
            "split_vs",
            thumb_stage.resolve_thumbnail_layout(
                "remotion_data",
                hero_data=hero_vs,
                request_category="head_to_head_comparison",
                entities=["GPT-6.3 Astra", "Claude Fable 5.2"],
            ),
        )

        # 4. Editorial points fallback -> data_hero points
        hero_pts = thumb_stage.extract_thumbnail_hero_data(
            [{"section_title": "Key Highlights", "key_points": ["1M context window", "Lower agent cost", "Legal accuracy"]}],
            topic="Astra Explainer",
        )
        self.assertEqual("points", hero_pts["kind"])
        self.assertEqual("data_hero", thumb_stage.resolve_thumbnail_layout("remotion_data", hero_data=hero_pts))

        # 5. server.generate_thumbnail with remotion_data skips AI art API completely
        server = load_server_module()
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            job_dir = Path(tmp) / "job_00c1_thumb"
            job_dir.mkdir()
            mp4 = job_dir / "output.mp4"
            mp4.write_bytes(b"mp4")
            remotion_dir = Path(tmp) / "remotion"
            remotion_dir.mkdir()
            captured_renders = []

            def fake_sub(cmd, timeout_secs, **kwargs):
                Path(cmd[-1]).write_bytes(FAKE_PNG + b"X" * 128)
                return subprocess.CompletedProcess(cmd, 0, "", "")

            def fake_still(comp_id: str, out_path: Path, props_path: Path) -> bool:
                captured_renders.append((comp_id, json.loads(props_path.read_text(encoding="utf-8"))))
                out_path.write_bytes(FAKE_PNG + b"Y" * 256)
                return True

            art_forbidden = Mock(side_effect=AssertionError("remotion_data must never call art_fn"))
            meta_out: dict = {}
            with (
                patch.object(server, "REMOTION_DIR", remotion_dir),
                patch.object(server, "run_subprocess", side_effect=fake_sub),
                patch.object(server, "OPENROUTER_API_KEY", ""),
            ):
                out_png = server.generate_thumbnail(
                    job_dir,
                    mp4,
                    "ASTRA VS THE BEST",
                    "GPT-6.3 Astra: Benchmarks",
                    topic="GPT-6.3 Astra",
                    thumbnail_mode="remotion_data",
                    sections=bench_sections,
                    presenter="TechHub",
                    request_category="head_to_head_comparison",
                    entities=["GPT-6.3 Astra", "Claude Fable 5.2"],
                    meta_out=meta_out,
                    remotion_still_fn=fake_still,
                    art_fn=art_forbidden,
                )
            self.assertEqual(job_dir / "thumbnail.png", out_png)
            self.assertEqual("remotion_data", meta_out["mode"])
            self.assertEqual("data_hero", meta_out["layout"])
            self.assertIsNone(meta_out["model"])
            self.assertEqual("TopicThumbnailStill", captured_renders[0][0])
            self.assertEqual("bars", captured_renders[0][1]["hero_data"]["kind"])
            self.assertEqual("-91% COST", captured_renders[0][1]["banner_text"])

    def test_scoreboard_and_table_sanitizers_fix_round2_defects(self) -> None:
        server = load_server_module()
        board = server._sanitize_scoreboard({
            "left_name": "GPT-6.3 Astra",
            "right_name": "Frontier Rivals",
            "left_score": 18,
            "right_score": 7,
            "rounds": [
                {"category": "vs Claude Fable 5.2", "winner": "left", "note": "17.5% vs 7.2%"},
                {"category": "vs Gemini 4 Neon", "winner": "left", "note": "17.5% vs 5.8%"},
                {"category": "vs Claude Opus 5.5", "winner": "left", "note": "17.5% vs 4.2%"},
            ],
        })
        self.assertIsNotNone(board)
        self.assertEqual(3, board["left_score"])
        self.assertEqual(0, board["right_score"])

        rows = server._sanitize_table_rows(
            [
                [
                    "GPT-6.3 Astra",
                    "Terminal agents & legal tasks ($4.40 CLI)",
                    "Trails slightly on pure coding benchmark suites",
                ],
                [
                    "Gemini 4 Neon",
                    "Balanced operational spending ($5.82 CLI)",
                    "Lower domain agent accuracy (5.8% legal)",
                ],
            ],
            3,
        )
        for row in rows:
            for cell in row:
                self.assertLessEqual(len(cell), 40, cell)
                self.assertEqual(cell.count("("), cell.count(")"), f"Unclosed paren in {cell!r}")
        self.assertNotIn("($4.40 CLI", rows[0][1])

    def test_beats_motion_inference_and_subtitle_two_line_rebalancing(self) -> None:
        self.assertEqual(
            "motion-request-flow",
            _infer_2d_motion_variant(
                "Decoding the Mega-Context Window: Handling enterprise-scale context requires an asymmetric memory architecture."
            ),
        )
        self.assertEqual(
            "motion-worker-scale",
            _infer_2d_motion_variant("Worker queues absorb bursts and parallel lanes fan out work cleanly."),
        )

        # Job 00c14f12's exact 3 previously orphaned sentences
        orphan_sentences = [
            "Handling enterprise-scale context requires an asymmetric memory architecture. GPT-6.3 Astra delivers a total capacity of 1,050,000 tokens, structured specifically to ingest 922,000 input tokens while generating up to 128,000 output tokens. This split accommodates full repository digestion and deep documentation archives without truncating lengthy multi-step synthesis plans or structured programmatic responses.",
            "In the Harvey Legal Agent Benchmark-AA v1.1, GPT-6.3 Astra secured 17.5%, more than doubling Claude Fable 5.2 at 7.2%. Gemini 4 Neon trailed further at 5.8%, followed by Claude Opus 5.5 at 4.2%, demonstrating Astra's dominant procedural synthesis in rigorous regulated environments.",
            "However, on Terminal-Bench 4.1, GPT-6.3 Astra edges ahead, proving that raw code generation and autonomous execution diverge.",
        ]
        for sentence in orphan_sentences:
            cues = _subtitle_chunks(sentence, 14.0)
            self.assertTrue(cues)
            for cue in cues:
                lines = cue.splitlines()
                self.assertLessEqual(len(lines), 2)
                for ln in lines:
                    self.assertLessEqual(len(ln), 42, cue)
                if len(lines) == 2:
                    self.assertGreater(len(lines[1].split()), 1, f"1-word orphan line 2 in {cue!r}")

    def test_elk_diagram_sizes_s8_five_node_diamond_cleanly(self) -> None:
        node = _find_node()
        if not node or not (REMOTION / "node_modules/elkjs").is_dir():
            self.skipTest("Node/elkjs unavailable")
        payload = {
            "items": [
                {
                    "id": "s8",
                    "nodes": [
                        {"id": "n1", "kind": "client", "label": "Client Prompt", "tone": "workload"},
                        {"id": "n2", "kind": "gateway", "label": "Gateway Router", "tone": "control"},
                        {"id": "n3", "kind": "model", "label": "Astra Agent Engine", "tone": "infra"},
                        {"id": "n4", "kind": "model", "label": "Claude Code Engine", "tone": "infra"},
                        {"id": "n5", "kind": "service", "label": "Unified Output", "tone": "workload"},
                    ],
                    "edges": [
                        {"from": "n1", "label": "API Request", "to": "n2"},
                        {"from": "n2", "label": "Agent Tasks", "to": "n3"},
                        {"from": "n2", "label": "Pure Coding", "to": "n4"},
                        {"from": "n3", "label": "Results", "to": "n5"},
                        {"from": "n4", "label": "Patches", "to": "n5"},
                    ],
                }
            ]
        }
        res = subprocess.run(
            [node, str(REMOTION / "scripts/precompute-elk-layout.mjs")],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        data = json.loads(res.stdout)
        item = data["results"][0]
        self.assertTrue(item["ok"], item)
        by_id = {n["id"]: n for n in item["layout"]["nodes"]}
        for nid, node_obj in by_id.items():
            self.assertGreaterEqual(node_obj["width"], 244, nid)
        # Measured in the browser, both names wrap to two lines at this width. Three lines need 196 or more.
        self.assertLessEqual(by_id["n3"]["height"], 184)
        self.assertLessEqual(by_id["n4"]["height"], 184)

    def test_remotion_ssr_round2_components_and_thumbnails(self) -> None:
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
let frame = 90;
const Div = ({ children, ...props }) => React.createElement('div', props, children);
const remotion = {
  ...realRemotion,
  useCurrentFrame: () => frame,
  useVideoConfig: () => ({ fps: 30, width: 1920, height: 1080, durationInFrames: 2400 }),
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
const { KineticStat } = localRequire(path.resolve('src/scenes/KineticStat.tsx'));
const { QuoteCard } = localRequire(path.resolve('src/scenes/QuoteCard.tsx'));
const { MotionArchitectureScene } = localRequire(path.resolve('src/scenes/MotionArchitectureScene.tsx'));
const { KineticStatContrast } = localRequire(path.resolve('src/scenes/KineticStatContrast.tsx'));

// 1. Obsidian Slate dark theme check
const darkTheme = comp.getTheme('GPT-6.3 Astra', 'editorial-obsidian');
assert.equal(darkTheme.bg1, '#0a0e17');
assert.equal(darkTheme.cardBg, '#131b2a');
assert.equal(darkTheme.headlineItalicColor, '#fde68a');

// 2. TopicThumbnailStill layouts: data_hero (bars & points), metric_contrast, split_vs, ai_hybrid
const dhBars = renderToStaticMarkup(React.createElement(thumbComp.TopicThumbnailStill, {
  title: 'ASTRA VS THE BEST',
  subtitle: 'GPT-6.3 Astra: Benchmarks',
  eyebrow: 'TechHub',
  layout: 'data_hero',
  banner_text: '-91% COST',
  hero_data: {
    kind: 'bars',
    kicker: 'TERMINAL-BENCH 4.1',
    items: [
      { label: 'GPT-6.3 Astra', display_value: '67.3% ($4.40)', ratio: 0.94, highlight: true },
      { label: 'Claude Fable 5.2', display_value: '65.8% ($49.98)', ratio: 0.91, highlight: false },
    ],
    footer_label: 'Legal Agent Scoreboard',
    footer_value: '3 - 0 (GPT-6.3 Astra)',
  },
}));
assert(dhBars.includes('data-thumbnail-layout="data_hero"'));
assert(dhBars.includes('67.3% ($4.40)'));
assert(dhBars.includes('3 - 0 (GPT-6.3 Astra)'));
assert(dhBars.includes('-91% COST'));

const dhPts = renderToStaticMarkup(React.createElement(thumbComp.TopicThumbnailStill, {
  title: 'INSIDE ASTRA',
  subtitle: 'Key Takeaways',
  layout: 'data_hero',
  hero_data: { kind: 'points', kicker: 'HIGHLIGHTS', items: [{ label: '1M context window' }, { label: '91% cheaper CLI runs' }] },
}));
assert(dhPts.includes('1M context window'));

const mcHtml = renderToStaticMarkup(React.createElement(thumbComp.TopicThumbnailStill, {
  title: 'GPT-6.3 ASTRA',
  subtitle: 'Autonomous Cost Shift',
  layout: 'metric_contrast',
  banner_text: '-91% COST',
  hero_data: {
    kind: 'metric_contrast',
    after_label: 'ASTRA CLI',
    before_value: '$49.98',
    after_value: '$4.40',
    delta_badge: '-91% CHEAPER',
    tone: 'positive',
  },
}));
assert(mcHtml.includes('data-thumbnail-layout="metric_contrast"'));
assert(mcHtml.includes('$49.98') && mcHtml.includes('$4.40'));

const vsHtml = renderToStaticMarkup(React.createElement(thumbComp.TopicThumbnailStill, {
  title: 'WHO WINS?',
  subtitle: 'Head to Head',
  layout: 'split_vs',
  left_label: 'GPT-6.3 ASTRA',
  right_label: 'CLAUDE 5.2',
  hero_data: { kind: 'vs', left_stat: '3 WINS', right_stat: '0 WINS' },
}));
assert(vsHtml.includes('3 WINS') && vsHtml.includes('0 WINS'));

const aiHtml = renderToStaticMarkup(React.createElement(thumbComp.TopicThumbnailStill, {
  title: 'ASTRA VS THE BEST',
  subtitle: 'Benchmark Comparison',
  layout: 'ai_hybrid',
  banner_text: 'NEW KING?',
}));
assert(aiHtml.includes('data-thumbnail-zone="left-copy"'));
assert(aiHtml.includes('width:52%'));

// 3. KineticStat & QuoteCard clean labels + DOM provenance
const ev = {
  claim_id: 'c1',
  source_id: 'src1',
  source_title: 'Google Cloud Astra Docs',
  source_url: 'https://docs.cloud.google.com/astra',
  content_sha256: 'abc',
  excerpt: 'Total context window: 1,050,000 tokens.',
  stat_values: ['1050000'],
  rights_status: 'review_required',
};
const ksHtml = renderToStaticMarkup(React.createElement(KineticStat, { evidence: ev, value: '1050000', label: 'Total context window', accent: '#34d399' }));
assert(ksHtml.includes('1,050,000'), 'KineticStat must format 1050000 as 1,050,000');
assert(ksHtml.includes('KEY METRIC'));
assert(!ksHtml.includes('interpretation still requires review'));

const qcHtml = renderToStaticMarkup(React.createElement(QuoteCard, { evidence: ev, quote: ev.excerpt, accent: '#34d399' }));
assert(qcHtml.includes('SOURCE EXCERPT'));
assert(!qcHtml.includes('not truth-certified'));
assert(!qcHtml.includes('docs.cloud.google.com · rights review required'));
assert(qcHtml.includes('data-provenance="excerpt matched"'));
assert(qcHtml.includes('data-rights-notice="rights review required"'));

// 4. MotionArchitectureScene neutral badge on key_point-derived flows
const mHtml = renderToStaticMarkup(React.createElement(MotionArchitectureScene, {
  variant: 'motion-request-flow',
  stages: [
    { id: 'point_1', label: 'Total context: 1,050,000 tokens', role: 'Step 01' },
    { id: 'point_2', label: 'Input window: 922,000 tokens', role: 'Step 02' },
  ],
  accent: '#34d399',
  disclosureLabel: 'Step-by-step walkthrough',
}));
assert(mHtml.includes('Step-by-Step Flow'));
assert(mHtml.includes('Stage 1') || mHtml.includes('Stage 2') || mHtml.includes('Stage 3'));
assert(!mHtml.includes('Request Flow'));

// 5. KineticStatContrast cold-open distinction
frame = 20;
const scBeats = [
  { anchor_id: 'b0', section_id: 's1', start_frame: 0, end_frame: 120, scene: 'cold-open-hook', focal_target: { focus_index: 0 } },
  { anchor_id: 'b1', section_id: 's1', start_frame: 120, end_frame: 240, scene: 'stat-contrast', focal_target: { focus_index: 0 } },
  { anchor_id: 'b2', section_id: 's1', start_frame: 240, end_frame: 360, scene: 'stat-contrast', focal_target: { focus_index: 1 } },
];
const scCold = renderToStaticMarkup(React.createElement(KineticStatContrast, {
  data: { before_label: 'Claude CLI', before_value: '$49.98', after_label: 'Astra CLI', after_value: '$4.40', delta_badge: '-91% cost', kicker: 'CLI Cost' },
  accent: '#34d399',
  beat: scBeats[0],
  beats: scBeats,
  sectionStartFrame: 0,
}));
assert(scCold.includes('data-cold-open-teaser="true"'));

console.log('ROUND2_REMOTION_SSR_OK');
"""
        res = subprocess.run(
            [node, "-e", probe_js],
            cwd=REMOTION,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("ROUND2_REMOTION_SSR_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
