"""C1 (opt-in phrase captions) & C2 (duration calibration and cost ceiling) tests."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(ROOT / "video-factory/app"))

from video_factory.stages.timeline import (
    build_duration_calibration,
    check_job_cost_ceiling,
    estimate_target_word_budget,
)


class CaptionsAndCalibrationTest(unittest.TestCase):
    def test_duration_calibration_and_voice_word_budget_math(self) -> None:
        in_tol = build_duration_calibration(360.0, 349.5, tolerance_pct=5.0)
        self.assertEqual("measured", in_tol["status"])
        self.assertEqual(-10.5, in_tol["duration_delta_seconds"])
        self.assertTrue(in_tol["within_tolerance"])

        out_tol = build_duration_calibration(360.0, 318.033, tolerance_pct=5.0)
        self.assertEqual("measured", out_tol["status"])
        self.assertLess(out_tol["duration_delta_pct"], -5.0)
        self.assertFalse(out_tol["within_tolerance"])

        no_req = build_duration_calibration(None, 120.0)
        self.assertEqual("no_request_target", no_req["status"])
        self.assertIsNone(no_req["within_tolerance"])

        budget = estimate_target_word_budget(120.0, provider="openai", voice="onyx")
        self.assertEqual("openai", budget["provider"])
        self.assertEqual(300, budget["target_words"])
        self.assertLessEqual(budget["min_words"], budget["target_words"])
        self.assertGreaterEqual(budget["max_words"], budget["target_words"])

    def test_cost_ceiling_guard_handles_estimated_partial_and_unknown_honestly(self) -> None:
        ok = check_job_cost_ceiling({"estimated_cost_usd": "0.18", "cost_status": "estimated"}, 0.50)
        self.assertTrue(ok["allowed"])
        self.assertEqual("within_ceiling", ok["reason"])

        blocked = check_job_cost_ceiling({"estimated_cost_usd": "0.72", "cost_status": "estimated"}, 0.50)
        self.assertFalse(blocked["allowed"])
        self.assertEqual("cost_ceiling_exceeded", blocked["reason"])

        partial_blocked = check_job_cost_ceiling(
            {"estimated_cost_usd": "unknown", "known_partial_cost_usd": "0.60", "cost_status": "unknown"},
            0.50,
        )
        self.assertFalse(partial_blocked["allowed"])

        unknown_allowed = check_job_cost_ceiling({"estimated_cost_usd": "unknown", "known_partial_cost_usd": None}, 0.50)
        self.assertTrue(unknown_allowed["allowed"])
        self.assertEqual("cost_unknown", unknown_allowed["reason"])

    def test_caption_bar_ssr_is_opt_in_default_false_and_honest(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node binary not available on PATH inside sandbox")

        node_script = """
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const {renderToStaticMarkup} = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
const Div = ({children, ...props}) => React.createElement('div', props, children);

let frame = 95;
const originalLoad = Module._load;
Module._load = function(id, parent, main) {
  if (id === 'remotion') {
    return {...realRemotion, useCurrentFrame: () => frame, useVideoConfig: () => ({fps: 30, width: 1920, height: 1080, durationInFrames: 400}), AbsoluteFill: Div, Sequence: Div, Img: props => React.createElement('img', props), staticFile: v => v};
  }
  return originalLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) {
  Module._extensions[ext] = (m, filename) => {
    m._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true}}).outputText, filename);
  };
}
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };

const comp = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const baseProps = {
  title: 'Caption Pilot',
  subtitle: 'Phrase timing',
  sections: [{
    id: 's1',
    section_title: 'Phrase Timing',
    text: 'Estimated phrase captions avoid overstating word alignment.',
    visual_hint: 'concept',
    visual_icon: 'layers',
    duration_seconds: 6,
    audio_path: '',
    key_points: ['First check', 'Second check'],
  }],
  caption_cues: [
    {text: 'Estimated phrase captions appear cleanly.', start_seconds: 3.0, end_seconds: 6.5, timing: 'estimated'},
  ],
  caption_timing_mode: 'estimated',
};

// Default (captions_enabled omitted / false): no caption overlay emitted, default purple video frame is active.
frame = 105; // 3.5s
const offHtml = renderToStaticMarkup(React.createElement(comp.AgentSkillsVideo, baseProps));
assert(!offHtml.includes('data-caption-bar="true"'));
assert(!offHtml.includes('Estimated phrase captions appear cleanly.'));
assert(offHtml.includes('data-video-frame="purple"'));

const cyanFrameHtml = renderToStaticMarkup(React.createElement(comp.AgentSkillsVideo, {...baseProps, frame_color: 'cyan'}));
assert(cyanFrameHtml.includes('data-video-frame="cyan"'));
const noFrameHtml = renderToStaticMarkup(React.createElement(comp.AgentSkillsVideo, {...baseProps, frame_color: 'none'}));
assert(!noFrameHtml.includes('data-video-frame='));

// Opt-in captions_enabled=true renders active cue + explicit Estimated captions label identically across repeats.
const onA = renderToStaticMarkup(React.createElement(comp.AgentSkillsVideo, {...baseProps, captions_enabled: true}));
const onB = renderToStaticMarkup(React.createElement(comp.AgentSkillsVideo, {...baseProps, captions_enabled: true}));
assert.equal(onA, onB);
assert(onA.includes('data-caption-bar="true"'));
assert(onA.includes('data-caption-timing-mode="estimated"'));
assert(onA.includes('Estimated phrase captions appear cleanly.'));
assert(onA.includes('Estimated captions'));

// Out-of-range frame hides caption cleanly.
frame = 30; // 1.0s during intro
const introHtml = renderToStaticMarkup(React.createElement(comp.AgentSkillsVideo, {...baseProps, captions_enabled: true}));
assert(!introHtml.includes('data-caption-bar="true"'));

console.log('CAPTION_SSR_OK');
"""
        res = subprocess.run(
            [node, "-e", node_script],
            cwd=REMOTION,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("CAPTION_SSR_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
