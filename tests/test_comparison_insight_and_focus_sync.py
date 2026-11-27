"""Regressions for ComparisonPanel/InsightList focus reactivity, anti-oscillation, diagram coverage, and spoken decimals."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "video-factory" / "app"
REMOTION = ROOT / "video-factory" / "remotion"
sys.path.insert(0, str(APP_DIR))

from video_factory.providers.tts import build_prepared_tts  # noqa: E402
from video_factory.stages.beats import BEATS_SYNC_MODE, plan_beat_sheet  # noqa: E402
from video_factory.stages.critic import numeric_tokens  # noqa: E402


def _find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    candidate = Path("/home/user3/.local/bin/node")
    if candidate.exists():
        return str(candidate)
    return None


class ComparisonInsightAndFocusSyncTests(unittest.TestCase):
    def test_job_571c0ab4_comparison_s1_no_ping_pong_and_covers_insight_pills(self):
        sections = [
            {
                "id": "s1",
                "section_title": "The Generation Illusion",
                "visual_hint": "comparison",
                "duration_seconds": 28.066,
                "text": (
                    "Human intuition treats language model responses as evidence of deliberate synthetic reasoning. "
                    "In computational practice, that perception masks a purely statistical mechanism. "
                    "An engine does not plan out a thesis or evaluate conceptual truth before drafting words. "
                    "Instead, execution evaluates historical context through continuous probability vectors. "
                    "What appears to be conversational coherence is entirely the product of high-dimensional scoring running across tens of thousands of possible vocabulary candidates."
                ),
                "comparison_items": [
                    {
                        "label": "Perceived Logic",
                        "value": "Synthetic Reasoning",
                        "detail": "Appears to synthesize, evaluate, and plan abstract concepts.",
                    },
                    {
                        "label": "Computational Reality",
                        "value": "Sequential Scoring",
                        "detail": "Projects continuous vectors across static vocabulary logits.",
                    },
                ],
                "key_points": [
                    "Apparent reasoning masks statistical mechanics",
                    "No internal conceptual planning occurs",
                    "Tokens scored across vocabulary matrices",
                ],
                "claim_ids": [],
            },
            {
                "id": "s2",
                "section_title": "The Transformer Core",
                "visual_hint": "architecture",
                "duration_seconds": 27.85,
                "text": (
                    "Modern large language models are built on neural networks that utilize the transformer architecture. "
                    "The framework relies on feedforward blocks and multi-head attention layers to project incoming token embeddings into contextual representations. "
                    "By computing pairwise attention weights, every token captures relevance from preceding context without recurrent loops. "
                    "Dense residual connections then preserve signal integrity across deep stacks, producing calibrated output states for downstream projection."
                ),
                "diagram_nodes": [
                    {"id": "emb", "label": "Token Embeddings", "kind": "client"},
                    {"id": "attn", "label": "Multi-Head Attention", "kind": "model"},
                    {"id": "ffn", "label": "Feedforward Blocks", "kind": "service"},
                    {"id": "norm", "label": "Residual Paths", "kind": "gateway"},
                ],
                "diagram_edges": [
                    {"from": "emb", "to": "attn", "label": "project"},
                    {"from": "attn", "to": "ffn", "label": "transform"},
                    {"from": "ffn", "to": "norm", "label": "stabilize"},
                ],
                "key_points": [
                    "Transformer-based neural network backbone",
                    "Multi-head attention weights context",
                    "Residual paths preserve gradient flow",
                ],
                "claim_ids": [],
            },
            {
                "id": "s4",
                "section_title": "Error Compounding Limits",
                "visual_hint": "workflow",
                "duration_seconds": 27.85,
                "text": (
                    "Autoregressive generation introduces a structural vulnerability known as compounding error. "
                    "Because every generated token becomes permanent conditioning context for the next cycle, an early misprediction permanently alters the distribution. "
                    "The system cannot perform a rollback when semantic drift starts occurring. "
                    "Instead, attention layers faithfully attend to the flawed token in subsequent forward passes, multiplying uncertainty and generating confident hallucinations as the sequence stretches further across time."
                ),
                "diagram_nodes": [
                    {"id": "ctx", "label": "Conditioning Context", "kind": "database"},
                    {"id": "drift", "label": "Semantic Drift", "kind": "gateway"},
                    {"id": "attn_drift", "label": "Attention Loop", "kind": "model"},
                    {"id": "halluc", "label": "Confident Hallucinations", "kind": "monitor"},
                ],
                "diagram_edges": [
                    {"from": "ctx", "to": "drift", "label": "bias"},
                    {"from": "drift", "to": "attn_drift", "label": "ingest"},
                    {"from": "attn_drift", "to": "halluc", "label": "multiply"},
                ],
                "key_points": [
                    "Unidirectional context locks errors in",
                    "Subsequent attention steps ingest bias",
                    "Compounding uncertainty breeds hallucinations",
                ],
                "claim_ids": [],
            },
        ]
        tts = build_prepared_tts(sections)
        sheet = plan_beat_sheet(
            {"title": "Ai llm structure?", "sections": sections},
            tts,
            spine_template="how_it_works",
            motion_enabled=False,
        )
        self.assertEqual(BEATS_SYNC_MODE, sheet["sync_mode"])

        # s1: cold-open-hook preserved on Beat 0, focus_index preserved, no ping-pong, all 3 key_points covered
        s1 = sheet["sections"][0]
        s1_beats = s1["beats"]
        self.assertEqual("cold-open-hook", s1_beats[0]["scene"])
        self.assertEqual(0, s1_beats[0]["focal_target"].get("focus_index"))
        self.assertEqual(6, len(s1_beats))

        # Sentences 1-4 land cleanly on sentence boundaries; sentence 5 splits once to stay <= 8.0s
        words1 = tts["sections"][0]["words"]
        for beat in s1_beats[:4]:
            end_word = words1[beat["word_end_index"]]["display_text"]
            self.assertTrue(end_word.endswith((".", "?", "!")), f"Expected sentence boundary, got {end_word!r}")

        focus_seq = [b["focal_target"].get("focus_index") for b in s1_beats]
        compressed = []
        for val in focus_seq:
            if val is not None and (not compressed or compressed[-1] != val):
                compressed.append(val)
        self.assertLessEqual(len(compressed) - 1, 2, f"Expected <=2 focus transitions, got {focus_seq}")
        self.assertEqual({0, 1}, set(compressed))

        kp_seq = [b["focal_target"].get("key_point_index") for b in s1_beats]
        self.assertEqual({0, 1, 2}, set(kp_seq), f"All 3 bottom InsightList pills must highlight: {kp_seq}")

        # s2: final beat must not jump backward to 'ffn'
        s2_beats = sheet["sections"][1]["beats"]
        s2_active = [b["focal_target"]["active_node_id"] for b in s2_beats]
        self.assertEqual("norm", s2_active[-1], f"Expected terminal node 'norm', got {s2_active}")

        # s4: every diagram node including 'halluc' must become active_node_id
        s4_beats = sheet["sections"][2]["beats"]
        s4_active = [b["focal_target"]["active_node_id"] for b in s4_beats]
        self.assertIn("halluc", s4_active, f"Expected 'halluc' to be active in {s4_active}")
        self.assertEqual({"ctx", "drift", "attn_drift", "halluc"}, set(s4_active))

    def test_spoken_decimal_words_normalize_in_critic_numeric_tokens(self):
        tokens = numeric_tokens("Set temperature to zero point seven and top p to zero point nine.")
        self.assertIn("0.7", tokens)
        self.assertIn("0.9", tokens)
        self.assertNotIn("7", tokens)
        self.assertNotIn("9", tokens)

    def test_remotion_ssr_insight_list_and_comparison_focus_reactivity(self):
        node = _find_node()
        if not node or not (REMOTION / "node_modules").exists():
            self.skipTest("Node 24 or Remotion node_modules missing")

        node_script = r"""
const assert = require('node:assert/strict');
const esbuild = require('esbuild');
const path = require('node:path');
const fs = require('node:fs');
const Module = require('node:module');

let frame = 0;
const tmpDir = fs.mkdtempSync('/tmp/comp-insight-ssr-');
const outFile = path.join(tmpDir, 'AgentSkillsVideo.js');
esbuild.buildSync({
  entryPoints: [path.resolve(process.cwd(), 'src/compositions/AgentSkillsVideo.tsx')],
  outfile: outFile,
  bundle: true,
  platform: 'node',
  format: 'cjs',
  loader: { '.woff2': 'dataurl' },
  external: ['react', 'react/jsx-runtime', 'react-dom', 'remotion', '@remotion/three', 'three', 'lucide-react'],
});

const origLoad = Module._load;
Module._load = function(request, parent, isMain) {
  if (request === 'remotion') {
    const interp = (v, inp, out) => {
      const t = Math.max(0, Math.min(1, (v - inp[0]) / Math.max(1e-6, inp[1] - inp[0])));
      return out[0] + t * (out[1] - out[0]);
    };
    return {
      AbsoluteFill: ({children, style}) => require('react').createElement('div', {style}, children),
      Audio: () => null,
      Sequence: ({children}) => require('react').createElement('div', null, children),
      Img: () => null,
      Easing: { bezier: () => (t) => t, inOut: (f) => f, ease: (t) => t, linear: (t) => t },
      interpolate: interp,
      spring: () => 1,
      useCurrentFrame: () => frame,
      useVideoConfig: () => ({fps: 30, width: 1920, height: 1080, durationInFrames: 400}),
      staticFile: (p) => p,
      continueRender: () => {},
      delayRender: () => 0,
    };
  }
  return origLoad.apply(this, arguments);
};

const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { SectionVisual } = require(outFile);
const theme = { bg1: '#070b14', bg2: '#0f172a', accent: '#38bdf8' };

const compSection = {
  id: 's1',
  section_title: 'The Generation Illusion',
  visual_hint: 'comparison',
  visual_icon: 'layers',
  text: 'Comparison text.',
  audio_path: '',
  duration_seconds: 12,
  comparison_items: [
    { label: 'Perceived Logic', value: 'Synthetic Reasoning', detail: 'Appears to plan.' },
    { label: 'Computational Reality', value: 'Sequential Scoring', detail: 'Projects vectors.' },
  ],
  key_points: ['First insight pill', 'Second insight pill', 'Third insight pill'],
  beats: [
    { anchor_id: 'b0', section_id: 's1', start_frame: 15, end_frame: 115, scene: 'cold-open-hook', focal_target: { focus_index: 0, key_point_index: 0 } },
    { anchor_id: 'b1', section_id: 's1', start_frame: 115, end_frame: 215, scene: 'compare-row', focal_target: { focus_index: 1, key_point_index: 1 } },
    { anchor_id: 'b2', section_id: 's1', start_frame: 215, end_frame: 315, scene: 'compare-row', focal_target: { focus_index: 1, key_point_index: 2 } },
  ],
};

const htmlByBeat = [];
for (const f of [30, 140, 240]) {
  frame = f - 15;
  htmlByBeat.push(renderToStaticMarkup(React.createElement(SectionVisual, {
    section: compSection, theme, topic: 'Test', sectionStartFrame: 15, sectionDurationFrames: 300, sectionIndex: 0, evidence: [],
  })));
}
assert(htmlByBeat[0].includes('data-comparison-index="0" data-focused="true"'));
assert(htmlByBeat[0].includes('data-active-insight="0"'));
assert(htmlByBeat[0].includes('data-insight-index="0" data-focused="true"'));

assert(htmlByBeat[1].includes('data-comparison-index="1" data-focused="true"'));
assert(htmlByBeat[1].includes('data-active-insight="1"'));
assert(htmlByBeat[1].includes('data-insight-index="1" data-focused="true"'));

assert(htmlByBeat[2].includes('data-active-insight="2"'));
assert(htmlByBeat[2].includes('data-insight-index="2" data-focused="true"'));

// TablePanel, TerminalPanel, and CodeBlock also wire InsightList activeIndex
for (const sec of [
  {
    id: 't1', section_title: 'Table', visual_hint: 'table', visual_icon: 'table', text: 'T', audio_path: '', duration_seconds: 8,
    table_headers: ['A', 'B'], table_rows: [['R1', 'V1'], ['R2', 'V2']], key_points: ['P0', 'P1'],
    beats: [
      { anchor_id: 'tb0', section_id: 't1', start_frame: 0, end_frame: 120, scene: 'compare-row', focal_target: { focus_index: 0, key_point_index: 0 } },
      { anchor_id: 'tb1', section_id: 't1', start_frame: 120, end_frame: 240, scene: 'compare-row', focal_target: { focus_index: 1, key_point_index: 1 } },
    ],
  },
  {
    id: 'cmd1', section_title: 'CLI', visual_hint: 'terminal', visual_icon: 'terminal', text: 'C', audio_path: '', duration_seconds: 8,
    command_list: ['echo one', 'echo two'], key_points: ['P0', 'P1'],
    beats: [
      { anchor_id: 'cb0', section_id: 'cmd1', start_frame: 0, end_frame: 120, scene: 'terminal-step', focal_target: { command_index: 0, key_point_index: 0 } },
      { anchor_id: 'cb1', section_id: 'cmd1', start_frame: 120, end_frame: 240, scene: 'terminal-step', focal_target: { command_index: 1, key_point_index: 1 } },
    ],
  },
  {
    id: 'code1', section_title: 'Code', visual_hint: 'code', visual_icon: 'code', text: 'Code', audio_path: '', duration_seconds: 8,
    code: 'const a = 1;\nconst b = 2;\nreturn a + b;', key_points: ['P0', 'P1'],
    beats: [
      { anchor_id: 'cd0', section_id: 'code1', start_frame: 0, end_frame: 120, scene: 'code-line-focus', focal_target: { source_field: 'code', start_line: 1, end_line: 2, key_point_index: 0 } },
      { anchor_id: 'cd1', section_id: 'code1', start_frame: 120, end_frame: 240, scene: 'code-line-focus', focal_target: { source_field: 'code', start_line: 2, end_line: 3, key_point_index: 1 } },
    ],
  },
]) {
  frame = 40;
  const h0 = renderToStaticMarkup(React.createElement(SectionVisual, { section: sec, theme, topic: 'Test', sectionStartFrame: 0, sectionDurationFrames: 240, sectionIndex: 1, evidence: [] }));
  frame = 160;
  const h1 = renderToStaticMarkup(React.createElement(SectionVisual, { section: sec, theme, topic: 'Test', sectionStartFrame: 0, sectionDurationFrames: 240, sectionIndex: 1, evidence: [] }));
  assert(h0.includes('data-active-insight="0"'), `${sec.id} beat 0 must highlight insight 0`);
  assert(h1.includes('data-active-insight="1"'), `${sec.id} beat 1 must highlight insight 1`);
}

fs.rmSync(tmpDir, { recursive: true, force: true });
console.log('INSIGHT_SSR_OK');
"""
        res = subprocess.run(
            [node, "-e", node_script],
            cwd=REMOTION,
            env={**os.environ, "NODE_PATH": str(REMOTION / "node_modules")},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("INSIGHT_SSR_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
