"""Tests for visual-narration semantic beat sync, prompt parity contract, and non-repeating Remotion renders."""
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
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(APP_DIR))
sys.path.insert(0, str(ROOT / "tests"))

from video_factory.providers.tts import build_prepared_tts  # noqa: E402
from video_factory.stages.beats import BEATS_SYNC_MODE, plan_beat_sheet  # noqa: E402
from video_factory.stages.critic import build_final_text_report  # noqa: E402
from test_video_style_server import load_server_module  # noqa: E402

server = load_server_module()


class NarrationVisualSyncTests(unittest.TestCase):
    def test_job_6e6dfaef_concept_comparison_beats_sync_to_spoken_entity(self):
        # Mirrors the bug class observed in job_6e6dfaef: concept/comparison sections must stay concept/comparison
        # when motion is off, start with an overview Beat 0 when multi-beat, and highlight only the spoken contender.
        sections = [
            {
                "id": "s1",
                "section_title": "Terminal Multiplexers Overview",
                "visual_hint": "concept",
                "duration_seconds": 18.0,
                "text": (
                    "Choosing between modern terminal multiplexers shapes your remote workflow. "
                    "Herdr focuses on fast agent supervision and pane orchestration. "
                    "Orca emphasizes persistent session replay and multi-host attach. "
                    "Rex targets minimal latency multiplexing over unreliable links."
                ),
                "key_points": [
                    "Herdr pane supervision",
                    "Orca session replay",
                    "Rex low-latency links",
                ],
                "claim_ids": [],
            },
            {
                "id": "s2",
                "section_title": "Head-to-Head Matrix",
                "visual_hint": "table",
                "duration_seconds": 16.0,
                "text": (
                    "Here is how the three compare side by side. "
                    "Rex leads on weak SSH connections with tiny frame overhead. "
                    "Herdr shines when coordinating parallel CLI workers. "
                    "Orca preserves full scrollback across disconnects."
                ),
                "table_headers": ["Tool", "Strength", "Best Fit"],
                "table_rows": [
                    ["Herdr", "Worker panes", "Agent workflows"],
                    ["Orca", "Session replay", "Long remote audits"],
                    ["Rex", "Resilient link", "Unstable networks"],
                ],
                "claim_ids": [],
            },
        ]
        tts = build_prepared_tts(sections)
        sheet = plan_beat_sheet(
            {"title": "herdr vs orca vs rex", "sections": sections},
            tts,
            spine_template="comparison",
            motion_enabled=False,
        )
        self.assertEqual(BEATS_SYNC_MODE, sheet["sync_mode"])

        sec1 = sheet["sections"][0]
        self.assertIsNone(sec1.get("motion_scene"))
        s1_beats = sec1["beats"]
        self.assertGreaterEqual(len(s1_beats), 3)
        for beat in s1_beats:
            self.assertNotIn("motion", beat["scene"])

        # Inspect which key_point_index is focused when "Herdr", "Orca", or "Rex" is spoken
        words = tts["sections"][0]["words"]
        by_id = {w["word_id"]: w["display_text"] for w in words}
        for beat in s1_beats:
            spoken = " ".join(by_id[wid] for wid in beat["word_ids"]).lower()
            kp_idx = beat.get("focal_target", {}).get("key_point_index")
            if beat["beat_index"] == 0 and kp_idx is None:
                continue  # Overview beat
            if "herdr" in spoken and "orca" not in spoken and "rex" not in spoken:
                self.assertEqual(0, kp_idx)
            if "orca" in spoken and "herdr" not in spoken and "rex" not in spoken:
                self.assertEqual(1, kp_idx)
            if "rex" in spoken and "herdr" not in spoken and "orca" not in spoken:
                self.assertEqual(2, kp_idx)

        # Reverse order on table section (Rex -> Herdr -> Orca): semantic match highlights row 2 ("Rex"), then 0 ("Herdr"), then 1 ("Orca")!
        sec2_beats = sheet["sections"][1]["beats"]
        words2 = {w["word_id"]: w["display_text"] for w in tts["sections"][1]["words"]}
        matched_rows = []
        for beat in sec2_beats:
            spoken = " ".join(words2[wid] for wid in beat["word_ids"]).lower()
            idx = beat.get("focal_target", {}).get("focus_index")
            if "rex" in spoken and idx is not None:
                self.assertEqual(2, idx)
                matched_rows.append(idx)
            elif "herdr" in spoken and idx is not None:
                self.assertEqual(0, idx)
                matched_rows.append(idx)
            elif "orca" in spoken and idx is not None:
                self.assertEqual(1, idx)
                matched_rows.append(idx)
        self.assertTrue(len(matched_rows) >= 2)

    def test_prompts_and_visual_balance_respect_motion_and_tables(self):
        arch_prompt = server.build_architect_prompt(
            "herdr vs orca vs rex",
            3,
            visual_focus="tables",
            motion_enabled=False,
            diagram_engine="remotion_elk",
        )
        self.assertIn("VISUAL-NARRATION SYNC (MANDATORY)", arch_prompt)
        self.assertIn("Motion scenes are OFF", arch_prompt)

        script_prompt = server.build_prompt(
            "herdr vs orca vs rex",
            3,
            visual_focus="tables",
            motion_enabled=False,
        )
        self.assertIn("NEVER set visual_hint to 'motion'", script_prompt)

        # Ensure technical comparison with visual_focus="tables" is NOT overwritten with kubectl/journalctl
        raw_sections = [
            {"id": "s1", "text": "Intro text about herdr vs orca vs rex panes.", "duration_seconds": 12.0, "visual_hint": "motion", "section_title": "Overview"},
            {"id": "s2", "text": "Feature comparison table row details.", "duration_seconds": 12.0, "visual_hint": "table", "section_title": "Matrix", "table_headers": ["Tool", "Mode"], "table_rows": [["herdr", "lanes"], ["orca", "replay"]]},
            {"id": "s3", "text": "Key takeaways for each tool.", "duration_seconds": 12.0, "visual_hint": "concept", "section_title": "Takeaway", "key_points": ["Herdr", "Orca"]},
        ]
        balanced = server.normalize_sections(
            raw_sections,
            1.0,
            topic="terminal multiplexers herdr vs orca vs rex kubernetes comparison",
            visual_focus="tables",
            motion_enabled=False,
        )
        self.assertNotEqual("motion", balanced[0]["visual_hint"])
        for sec in balanced:
            cmds = " ".join(sec.get("command_list") or [])
            self.assertNotIn("kubectl", cmds)
            self.assertNotIn("journalctl", cmds)

    def test_critic_visual_narration_parity_diagnostic(self):
        script = {
            "title": "Test Parity",
            "subtitle": "Sub",
            "sections": [
                {
                    "id": "s1",
                    "text": "Today we look at Herdr and Orca in terminal sessions.",
                    "content_kind": "explanatory",
                    "claim_ids": [],
                    "comparison_items": [
                        {"label": "Herdr", "value": "Fast", "detail": "Parallel panes"},
                        {"label": "ZedTerm", "value": "Slow", "detail": "Unspoken label"},
                    ],
                }
            ],
        }
        tts = build_prepared_tts(script["sections"])
        script_aligned = {
            "title": "Test Parity",
            "subtitle": "Sub",
            "sections": [
                {
                    "id": "s1",
                    "text": "Today we look at Herdr and Orca in terminal sessions.",
                    "content_kind": "explanatory",
                    "claim_ids": [],
                    "comparison_items": [
                        {"label": "Herdr", "value": "Fast", "detail": "Parallel panes"},
                        {"label": "Orca", "value": "Durable", "detail": "Persistent replay"},
                    ],
                }
            ],
        }
        report_aligned = build_final_text_report(script_aligned, build_prepared_tts(script_aligned["sections"]), [])
        parity_aligned = next((c for c in report_aligned["checks"] if c["code"] == "visual_narration_parity"), None)
        self.assertIsNotNone(parity_aligned)
        self.assertEqual("pass", parity_aligned["status"])

        report = build_final_text_report(script, tts, [])
        parity = next((c for c in report["checks"] if c["code"] == "visual_narration_parity"), None)
        self.assertIsNotNone(parity)
        self.assertEqual("unknown", parity["status"])
        self.assertEqual(1, parity["warning_count"])
        # Non-blocking: visual_narration_parity does not alter deterministic_status or trigger a fail
        self.assertNotEqual("fail", report["deterministic_status"])
        self.assertEqual(report_aligned["deterministic_status"], report["deterministic_status"])

    def test_remotion_ssr_monotonic_bars_locked_focus_and_single_sweep(self):
        node = shutil.which("node")
        if not node or not (REMOTION / "node_modules").exists():
            self.skipTest("Node 24 or Remotion node_modules missing")

        node_script = r"""
const assert = require('node:assert/strict');
const esbuild = require('esbuild');
const path = require('node:path');
const fs = require('node:fs');
const Module = require('node:module');

let frame = 0;
const tmpDir = fs.mkdtempSync('/tmp/sync-ssr-');
for (const [name, entry] of [
  ['MotionArchitectureScene.js', 'src/scenes/MotionArchitectureScene.tsx'],
  ['ThreeArchitecturePilot.js', 'src/scenes/ThreeArchitecturePilot.tsx'],
  ['DocumentHighlightSplit.js', 'src/scenes/DocumentHighlightSplit.tsx'],
  ['AgentSkillsVideo.js', 'src/compositions/AgentSkillsVideo.tsx'],
]) {
  esbuild.buildSync({
    entryPoints: [path.resolve(process.cwd(), entry)],
    outfile: path.join(tmpDir, name),
    bundle: true,
    platform: 'node',
    format: 'cjs',
    loader: { '.woff2': 'dataurl' },
    external: ['react', 'react/jsx-runtime', 'react-dom', 'remotion', '@remotion/three', 'three', 'lucide-react'],
  });
}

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
      interpolate: interp,
      spring: () => 1,
      useCurrentFrame: () => frame,
      useVideoConfig: () => ({fps: 30, width: 1920, height: 1080, durationInFrames: 300}),
      staticFile: (p) => p,
      continueRender: () => {},
      delayRender: () => 0,
    };
  }
  return origLoad.apply(this, arguments);
};

const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { MotionArchitectureScene, normalizeMotionStages } = require(path.join(tmpDir, 'MotionArchitectureScene.js'));
const { ThreeArchitecturePilot, computeThreePilotPose } = require(path.join(tmpDir, 'ThreeArchitecturePilot.js'));
const { DocumentHighlightSplit } = require(path.join(tmpDir, 'DocumentHighlightSplit.js'));

const stages = normalizeMotionStages(undefined, ['Queue Intake', 'Worker Pool', 'Result Cache'], 'Scaling', 'motion-worker-scale');
assert.equal(stages[0].role, 'Stage 01');

// Check monotonic progress bar inside beat 1 (frames 60..120) with focusedStageIndex=1
const widths = [];
for (const f of [60, 80, 100, 119]) {
  frame = f;
  const html = renderToStaticMarkup(React.createElement(MotionArchitectureScene, {
    variant: 'motion-worker-scale',
    stages,
    accent: '#22d3ee',
    disclosureLabel: 'Architecture flow',
    beatStart: 60,
    beatDuration: 60,
    focusedStageIndex: 1,
    sectionDurationFrames: 240,
  }));
  assert(html.includes('data-active-stage="point_2"'), `Expected locked stage point_2 at frame ${f}`);
  const m = [...html.matchAll(/width:(\d+)%;height:100%;border-radius:999px/g)].map(x => Number(x[1]));
  assert.equal(m.length, 3, `Expected 3 capacity bar widths, got ${JSON.stringify(m)}`);
  assert.equal(m[0], 100, 'Completed stage 0 must remain 100%');
  assert.equal(m[2], 14, 'Future stage 2 must stay waiting at 14%');
  widths.push(m[1]);
}
for (let i = 1; i < widths.length; i++) {
  assert(widths[i] >= widths[i - 1], `Bar ratio must be monotonic non-decreasing: ${widths}`);
}

// Three.js pose respects locked focusedStageIndex and continuous sectionDurationFrames
const pose = computeThreePilotPose(100, 90, 40, 3, 2, 240);
assert.equal(pose.activeIndex, 2);

// DocumentHighlightSplit sweeps once on section frame [8, 28], not on beat 2 cut at frame 120
frame = 122;
const docA = renderToStaticMarkup(React.createElement(DocumentHighlightSplit, {
  clipping: { headline: 'Spec', excerpt: 'Herdr orchestrates agent terminals cleanly.', highlight_phrase: 'agent terminals', source_label: 'Docs' },
  accent: '#22d3ee',
  beatStart: 120,
}));
frame = 150;
const docB = renderToStaticMarkup(React.createElement(DocumentHighlightSplit, {
  clipping: { headline: 'Spec', excerpt: 'Herdr orchestrates agent terminals cleanly.', highlight_phrase: 'agent terminals', source_label: 'Docs' },
  accent: '#22d3ee',
  beatStart: 120,
}));
assert.equal(docA, docB, 'Highlight sweep must not reset and animate again at beatStart=120');

fs.rmSync(tmpDir, { recursive: true, force: true });
console.log('SYNC_SSR_OK');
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
        self.assertIn("SYNC_SSR_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
