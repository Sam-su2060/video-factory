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
    // Stub only what the test controls; newer packages (e.g. @remotion/three) may need other real exports.
    return {
      ...origLoad.apply(this, arguments),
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
assert(htmlByBeat[0].includes('data-comparison-index="0" data-focused="true" data-revealed="true"'));
assert(htmlByBeat[0].includes('data-comparison-index="1" data-focused="false" data-revealed="false"'));
assert(htmlByBeat[0].includes('data-active-insight="0"'));
assert(htmlByBeat[0].includes('data-insight-index="0" data-focused="true" data-revealed="true"'));
assert(htmlByBeat[0].includes('data-insight-index="1" data-focused="false" data-revealed="false"'));
assert(!htmlByBeat[0].includes('data-visual-hint'), 'Non-illustrative comparison must not render visual-hint pill');

assert(htmlByBeat[1].includes('data-comparison-index="0" data-focused="false" data-revealed="true"'));
assert(htmlByBeat[1].includes('data-comparison-index="1" data-focused="true" data-revealed="true"'));
assert(htmlByBeat[1].includes('data-active-insight="1"'));
assert(htmlByBeat[1].includes('data-insight-index="1" data-focused="true" data-revealed="true"'));

assert(htmlByBeat[2].includes('data-active-insight="2"'));
assert(htmlByBeat[2].includes('data-insight-index="2" data-focused="true" data-revealed="true"'));

// Illustrative example still renders data-visual-hint disclosure pill
const illHtml = renderToStaticMarkup(React.createElement(SectionVisual, {
  section: { ...compSection, content_kind: 'illustrative' },
  theme, topic: 'Test', sectionStartFrame: 15, sectionDurationFrames: 300, sectionIndex: 0, evidence: [],
}));
assert(illHtml.includes('data-visual-hint') && illHtml.includes('Illustrative example'));

// DiagramBoard reveals nodes one-by-one monotonically
const diagSec = {
  id: 'd1', section_title: 'Workflow', visual_hint: 'workflow', visual_icon: 'git-branch', text: 'D', audio_path: '', duration_seconds: 8,
  diagram_nodes: [{ id: 'a', label: 'A', kind: 'client' }, { id: 'b', label: 'B', kind: 'service' }, { id: 'c', label: 'C', kind: 'monitor' }],
  diagram_edges: [{ from: 'a', to: 'b', label: 'next' }, { from: 'b', to: 'c', label: 'done' }],
  beats: [
    { anchor_id: 'db0', section_id: 'd1', start_frame: 0, end_frame: 90, scene: 'diagram-reveal-node', focal_target: { active_node_id: 'a', revealed_node_ids: ['a'] } },
    { anchor_id: 'db1', section_id: 'd1', start_frame: 90, end_frame: 180, scene: 'diagram-reveal-node', focal_target: { active_node_id: 'b', revealed_node_ids: ['a', 'b'] } },
    { anchor_id: 'db2', section_id: 'd1', start_frame: 180, end_frame: 270, scene: 'diagram-reveal-node', focal_target: { active_node_id: 'c', revealed_node_ids: ['a', 'b', 'c'] } },
  ],
};
frame = 20;
const dHtml0 = renderToStaticMarkup(React.createElement(SectionVisual, { section: diagSec, theme, topic: 'Test', sectionStartFrame: 0, sectionDurationFrames: 270, sectionIndex: 1, evidence: [] }));
assert(dHtml0.includes('data-node-id="a" data-focused="true" data-revealed="true"'));
assert(dHtml0.includes('data-node-id="b" data-focused="false" data-revealed="false"'));
frame = 110;
const dHtml1 = renderToStaticMarkup(React.createElement(SectionVisual, { section: diagSec, theme, topic: 'Test', sectionStartFrame: 0, sectionDurationFrames: 270, sectionIndex: 1, evidence: [] }));
assert(dHtml1.includes('data-node-id="a" data-focused="false" data-revealed="true"'));
assert(dHtml1.includes('data-node-id="b" data-focused="true" data-revealed="true"'));
assert(dHtml1.includes('data-node-id="c" data-focused="false" data-revealed="false"'));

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

    def test_job_cc47f014_all_seven_sections_highlight_monotonically(self):
        sections = [
            {
                "id": "s1",
                "section_title": "The Illusion of Thought",
                "visual_hint": "comparison",
                "content_kind": "explanatory",
                "duration_seconds": 30.8,
                "text": (
                    "Every response from a large language model feels deliberate, but the runtime executes zero reasoning in the human sense. "
                    "When we evaluate Human Reasoning versus Transformer Inference, the mechanical contrast becomes clear. "
                    "Where human reasoning relies on intentional logic to evaluate factual validity, transformer inference executes vector projection across static weights. "
                    "The system treats your prompt entirely as numerical state transitions across billions of frozen parameters. "
                    "What appears to be logical deduction is actually pure geometric positioning in high-dimensional vector space."
                ),
                "comparison_items": [
                    {"label": "Human Reasoning", "value": "Intentional Logic", "detail": "Conscious deliberation"},
                    {"label": "Transformer Inference", "value": "Vector Projection", "detail": "Static weight transitions"},
                ],
                "key_points": [
                    "Zero human reasoning runtime",
                    "Deterministic vector calculations",
                    "Probabilistic token selection",
                ],
                "claim_ids": [],
            },
            {
                "id": "s2",
                "section_title": "Tokenizing to Embedding Index",
                "visual_hint": "motion",
                "content_kind": "explanatory",
                "duration_seconds": 30.6,
                "text": (
                    "Raw text input cannot interact directly with neural network mathematics. "
                    "The runtime first deploys a byte pair encoding tokenizer, fragmenting raw characters into discrete integer identifiers. "
                    "Each discrete token ID immediately acts as a lookup pointer into a massive embedding index table. "
                    "This table maps every token to a dense coordinate vector, typically spanning thousands of dimensions. "
                    "Positional encoding vectors are then added directly to these values, ensuring the neural network preserves exact sequence order before any deeper processing begins."
                ),
                "key_points": [
                    "String segmented into token IDs",
                    "Lookup into embedding index",
                    "Dense coordinate vector retrieval",
                    "Positional encodings merged",
                ],
                "claim_ids": [],
            },
            {
                "id": "s3",
                "section_title": "The Transformer Layer Stack",
                "visual_hint": "architecture",
                "content_kind": "explanatory",
                "duration_seconds": 36.2,
                "text": (
                    "Stacked transformer blocks now process the sequence through multiple sequential layers. "
                    "Within each block, multi-head self-attention computes dot-product correlation scores between every token in the context window. "
                    "Tokens dynamically exchange contextual information, adjusting their vector coordinates relative to surrounding words. "
                    "These updated hidden states pass through dense feed-forward networks, modulated entirely by static weights established during training. "
                    "Layer normalization and residual connections preserve gradient stability, refining representations so each vector captures both localized syntax and broad conversational context simultaneously."
                ),
                "diagram_nodes": [
                    {"id": "embed_in", "label": "Input Vectors", "kind": "client"},
                    {"id": "attn_layer", "label": "Self Attention", "kind": "model"},
                    {"id": "ffn_layer", "label": "Feed Forward", "kind": "service"},
                    {"id": "norm_res", "label": "Layer Norm", "kind": "gateway"},
                ],
                "diagram_edges": [
                    {"from": "embed_in", "to": "attn_layer", "label": "score"},
                    {"from": "attn_layer", "to": "ffn_layer", "label": "transform"},
                    {"from": "ffn_layer", "to": "norm_res", "label": "stabilize"},
                ],
                "key_points": [
                    "Multi-head self-attention scoring",
                    "Dynamic vector repositioning",
                    "Feed-forward network transformation",
                    "Layer normalization bounds",
                ],
                "claim_ids": [],
            },
            {
                "id": "s4",
                "section_title": "Computing Probability Distributions",
                "visual_hint": "concept",
                "content_kind": "explanatory",
                "duration_seconds": 31.6,
                "text": (
                    "Passing the final hidden state out of the transformer stack brings us to the output head. "
                    "The final token vector multiplies against the original unembedding matrix, producing raw unnormalized scores called logits across the entire vocabulary. "
                    "Running these logits through a softmax function normalizes them into a clean probability distribution that sums precisely to one. "
                    "Every possible next token receives an explicit mathematical likelihood score, transforming complex high-dimensional geometry back into concrete candidates for the very next emitted word."
                ),
                "key_points": [
                    "Final hidden state emitted",
                    "Unembedding matrix dot product",
                    "Logits generated across vocabulary",
                    "Softmax normalizes distribution",
                ],
                "claim_ids": [],
            },
            {
                "id": "s5",
                "section_title": "Autoregressive Generation Loop",
                "visual_hint": "workflow",
                "content_kind": "explanatory",
                "duration_seconds": 29.7,
                "text": (
                    "Generating complete paragraphs requires running this forward pass repeatedly in an autoregressive feedback loop. "
                    "The inference engine samples one single token from the probability distribution based on configured decoding parameters. "
                    "That single selected token is appended to the original input sequence, becoming part of the active context window. "
                    "The entire neural network then executes again to predict the subsequent token. "
                    "This continuous loop repeats hundreds of times until the model selects an explicit end-of-sequence token, terminating inference."
                ),
                "diagram_nodes": [
                    {"id": "sample_tok", "label": "Token Sampler", "kind": "model"},
                    {"id": "context_ctx", "label": "KV Cache Buffer", "kind": "database"},
                    {"id": "forward_pass", "label": "Forward Execution", "kind": "service"},
                    {"id": "eos_check", "label": "EOS Stop Evaluator", "kind": "monitor"},
                ],
                "diagram_edges": [
                    {"from": "forward_pass", "to": "sample_tok", "label": "logits"},
                    {"from": "sample_tok", "to": "context_ctx", "label": "append"},
                    {"from": "context_ctx", "to": "forward_pass", "label": "loop"},
                    {"from": "sample_tok", "to": "eos_check", "label": "halt check"},
                ],
                "key_points": [
                    "Sample single token from softmax",
                    "Append token back into context",
                    "Update key-value cache buffer",
                    "Iterate until EOS token reached",
                ],
                "claim_ids": [],
            },
            {
                "id": "s6",
                "section_title": "Failure Modes and Hallucinations",
                "visual_hint": "table",
                "content_kind": "explanatory",
                "duration_seconds": 34.4,
                "text": (
                    "Statistical probability explains why artificial intelligence hallucinates with complete grammatical confidence across three primary failure modes. "
                    "First, Hallucinated Citations emerge from high-probability pattern matching, resulting in invented papers and dead links. "
                    "Second, Stale Factual Drift stems from frozen offline weight parameters, causing outdated API and syntax usage. "
                    "Finally, Attention Degradation develops through long context window saturation, causing the model to drop critical constraints late in the loop. "
                    "Syntactic fluency is decoupled from underlying truth, making external guardrails non-negotiable for critical production applications."
                ),
                "table_headers": ["Failure Mode", "Root Cause", "Impact"],
                "table_rows": [
                    ["Hallucinated Citations", "Pattern matching", "Invented references"],
                    ["Stale Factual Drift", "Frozen weights", "Outdated syntax"],
                    ["Attention Degradation", "Context saturation", "Dropped constraints"],
                ],
                "key_points": [
                    "Plausibility over factual truth",
                    "Sparse vector interpolation errors",
                    "Fluency masks factual drift",
                ],
                "claim_ids": [],
            },
            {
                "id": "s7",
                "section_title": "Controlling the Probability Space",
                "visual_hint": "code",
                "content_kind": "explanatory",
                "duration_seconds": 31.8,
                "text": (
                    "Developers can directly constrain this vector pipeline using runtime inference hyperparameters and retrieval architectures. "
                    "Scaling temperature adjusts the sharpness of the softmax output curve, flattening probabilities for diverse output or steepening them for deterministic answers. "
                    "Meanwhile, retrieval-augmented generation forces verified external chunks directly into the prompt context. "
                    "This places correct factual vectors immediately in the attention path, grounding the model's static weights and ensuring every sampled token remains tightly bounded by real-world system data."
                ),
                "code": "const res = await llm.generate({\n  prompt: ctx + query,\n  temperature: 0.2,\n});",
                "key_points": [
                    "Temperature controls distribution entropy",
                    "Retrieval injects verified vectors",
                    "Grounding bounds generative drift",
                ],
                "claim_ids": [],
            },
        ]
        tts = build_prepared_tts(sections)
        sheet = plan_beat_sheet(
            {"title": "how ai model really works?", "sections": sections},
            tts,
            spine_template="how_it_works",
            motion_enabled=True,
        )

        def _non_decreasing(seq):
            vals = [x for x in seq if x is not None]
            return all(b >= a for a, b in zip(vals, vals[1:]))

        def _no_revisits(seq):
            seen, prev = set(), None
            for x in seq:
                if x is None:
                    continue
                if prev is not None and x != prev and x in seen:
                    return False
                seen.add(x)
                prev = x
            return True

        for sec_plan in sheet["sections"]:
            beats = sec_plan["beats"]
            focus_seq = [b["focal_target"].get("focus_index") for b in beats]
            kp_seq = [b["focal_target"].get("key_point_index") for b in beats]
            if any(x is not None for x in focus_seq):
                self.assertTrue(_non_decreasing(focus_seq), f"{sec_plan['section_id']} focus jumped backward: {focus_seq}")
                self.assertTrue(_no_revisits(focus_seq), f"{sec_plan['section_id']} focus revisited: {focus_seq}")
            if any(x is not None for x in kp_seq):
                self.assertTrue(_non_decreasing(kp_seq), f"{sec_plan['section_id']} key_points jumped backward: {kp_seq}")
                self.assertTrue(_no_revisits(kp_seq), f"{sec_plan['section_id']} key_points revisited: {kp_seq}")
            diag_seq = [b["focal_target"].get("active_node_id") for b in beats if b["beat_type"] == "diagram-reveal-node"]
            if diag_seq:
                self.assertTrue(_no_revisits(diag_seq), f"{sec_plan['section_id']} diagram revisited: {diag_seq}")

        # Verify specific fixed sections:
        s1_focus = [b["focal_target"].get("focus_index") for b in sheet["sections"][0]["beats"]]
        self.assertEqual([0, 1], sorted(set(x for x in s1_focus if x is not None)))
        s5_diag = [b["focal_target"]["active_node_id"] for b in sheet["sections"][4]["beats"]]
        self.assertEqual("eos_check", s5_diag[-1], f"s5 must terminate on eos_check: {s5_diag}")


if __name__ == "__main__":
    unittest.main()
