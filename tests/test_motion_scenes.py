"""B2a tests for deterministic 2D/2.5D motion scenes, opt-in Three.js pilot, and fallback contracts."""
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

from video_factory.providers.tts import build_prepared_tts
from video_factory.stages.beats import (
    VALID_BEAT_TYPES,
    VALID_MOTION_SCENES,
    plan_beat_sheet,
    validate_beat_sheet,
)


class MotionScenesTest(unittest.TestCase):
    def test_valid_motion_scenes_registered_and_3d_opt_in_default_false(self) -> None:
        for scene in VALID_MOTION_SCENES:
            self.assertIn(scene, VALID_BEAT_TYPES)

        long_text = " ".join(f"token{i}" for i in range(42))
        sections = [
            {
                "id": "s1",
                "section_title": "Context & Goal",
                "visual_hint": "concept",
                "duration_seconds": 16.0,
                "text": long_text,
                "key_points": ["Define contract", "Isolate boundaries", "Verify state"],
                "claim_ids": [],
            },
            {
                "id": "s2",
                "section_title": "Request Routing Pipeline",
                "visual_hint": "architecture",
                "duration_seconds": 16.0,
                "text": "Ingress routes validated requests across workers into state storage.",
                "key_points": ["Ingress Gateway", "Policy Check", "Worker Pool", "State Ledger"],
                "claim_ids": [],
            },
            {
                "id": "s3",
                "section_title": "Worker Pool Scaling",
                "visual_hint": "motion",
                "duration_seconds": 16.0,
                "text": "Worker queues absorb bursts and scale parallel lanes cleanly.",
                "key_points": ["Intake Queue", "Pool A", "Pool B", "Result Sink"],
                "claim_ids": [],
            },
            {
                "id": "s4",
                "section_title": "Failover & Recovery Path",
                "visual_hint": "concept",
                "duration_seconds": 16.0,
                "text": "When primary nodes fail, retry gates divert traffic onto standby recovery.",
                "key_points": ["Primary Route", "Fault Gate", "Standby Path"],
                "claim_ids": [],
            },
        ]
        tts = build_prepared_tts(sections)

        # Default (opt-in omitted / False): selects 2D/2.5D motion scenes, never 3D.
        sheet_default = plan_beat_sheet({"title": "Architecture", "sections": sections}, tts)
        validated_default = validate_beat_sheet(sheet_default, prepared_tts=tts)
        self.assertEqual("cold-open-hook", validated_default["sections"][0]["beats"][0]["scene"])
        self.assertEqual("motion-request-flow", validated_default["sections"][1]["motion_scene"])
        self.assertEqual("motion-worker-scale", validated_default["sections"][2]["motion_scene"])
        self.assertEqual("motion-failure-recovery", validated_default["sections"][3]["motion_scene"])
        for sec in validated_default["sections"]:
            self.assertFalse(sec.get("three_pilot_enabled", False))
            for beat in sec["beats"]:
                self.assertNotEqual("motion-three-architecture", beat["scene"])

        # Opting into 3D without flag via explicit motion_scene falls back safely to 2D.
        forced_3d_without_flag = [
            {**sections[1], "motion_scene": "motion-three-architecture"},
        ]
        tts_one = build_prepared_tts(forced_3d_without_flag)
        fallback_sheet = plan_beat_sheet({"title": "Fallback", "sections": forced_3d_without_flag}, tts_one)
        self.assertEqual("motion-request-flow", fallback_sheet["sections"][0]["motion_scene"])

        # Explicit opt-in three_pilot_enabled=True permits 3D pilot on architecture section.
        sheet_3d = plan_beat_sheet(
            {"title": "3D Pilot", "sections": sections},
            tts,
            three_pilot_enabled=True,
        )
        validated_3d = validate_beat_sheet(sheet_3d, prepared_tts=tts)
        self.assertEqual("motion-three-architecture", validated_3d["sections"][1]["motion_scene"])
        self.assertTrue(validated_3d["sections"][1]["three_pilot_enabled"])
        self.assertTrue(validated_3d["sections"][1]["beats"][0]["focal_target"]["three_pilot_enabled"])

    def test_remotion_ssr_determinism_phase_progression_and_3d_fallback(self) -> None:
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

let frame = 45;
const originalLoad = Module._load;
Module._load = function(id, parent, main) {
  if (id === 'remotion') {
    return {
      ...realRemotion,
      useCurrentFrame: () => frame,
      useVideoConfig: () => ({fps: 30, width: 1920, height: 1080, durationInFrames: 600}),
      AbsoluteFill: Div,
      Sequence: Div,
      Img: (props) => React.createElement('img', props),
      staticFile: (v) => v,
    };
  }
  return originalLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) {
  Module._extensions[ext] = (m, filename) => {
    const out = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true},
    }).outputText;
    m._compile(out, filename);
  };
}
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };

const comp = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const theme = {bg1: '#0a0f1a', bg2: '#141e30', accent: '#60a5fa'};
const evidence = [{
  claim_id: 'clm_01',
  source_id: 'src_' + 'a'.repeat(24),
  source_title: 'Queue Architecture Spec',
  source_url: 'https://docs.python.org/3.11/library/asyncio-task.html',
  content_sha256: 'b'.repeat(64),
  excerpt: 'Workers process queued jobs independently.',
  stat_values: ['4 lanes'],
  rights_status: 'review_required',
}];

function makeSection(sceneName, threeOptIn) {
  return {
    id: 'sec_motion',
    section_title: 'Worker Dispatch Pipeline',
    text: 'Requests traverse validation and worker execution lanes.',
    visual_hint: 'architecture',
    visual_icon: 'layers',
    content_kind: 'illustrative',
    duration_seconds: 6,
    audio_path: '',
    claim_ids: ['clm_01'],
    key_points: ['Ingress Router', 'Policy Gate', 'Worker Pool', 'Ledger Commit'],
    three_pilot_enabled: threeOptIn,
    beats: [{
      anchor_id: 'b1',
      section_id: 'sec_motion',
      start_frame: 0,
      end_frame: 180,
      claim_ids: ['clm_01'],
      scene: sceneName,
      focal_target: {motion_variant: sceneName, three_pilot_enabled: threeOptIn},
      camera_motion: {mode: 'push-in', start_scale: 1.0, end_scale: 1.04},
    }],
  };
}

// 1. All 2D motion variants render clean SSR markup with progression & byte-identical repeatability.
for (const variant of ['motion-request-flow', 'motion-worker-scale', 'motion-failure-recovery']) {
  const sec = makeSection(variant, false);
  frame = 45;
  const htmlA = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: sec, theme, topic: 'Arch', sectionStartFrame: 0, evidence}));
  const htmlB = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: sec, theme, topic: 'Arch', sectionStartFrame: 0, evidence}));
  assert.equal(htmlA, htmlB, `Repeated frame=45 render drifted for ${variant}`);
  assert(htmlA.includes(`data-scene="${variant}"`));
  assert(htmlA.includes('Illustrative architecture flow'));
  assert(htmlA.includes('4 lanes · Claim-linked'));

  frame = 10;
  const early = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: sec, theme, topic: 'Arch', sectionStartFrame: 0, evidence}));
  frame = 150;
  const late = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: sec, theme, topic: 'Arch', sectionStartFrame: 0, evidence}));
  assert.notEqual(early, late, `Frame progression missing for ${variant}`);
  assert(!htmlA.includes('NaN'), `Unexpected NaN in ${variant}`);
}

// 2. Three.js scene without opt-in automatically falls back to 2D motion-request-flow.
frame = 45;
const fallbackHtml = renderToStaticMarkup(React.createElement(comp.SectionVisual, {
  section: makeSection('motion-three-architecture', false),
  theme,
  topic: 'Arch',
  sectionStartFrame: 0,
  evidence,
}));
assert(fallbackHtml.includes('data-scene="motion-request-flow"'));
assert(!fallbackHtml.includes('data-three-pilot="true"'));

// 3. Opt-in 3D pilot renders deterministically in SSR with explicit engine & camera pose.
const threeSec = makeSection('motion-three-architecture', true);
const threeA = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: threeSec, theme, topic: 'Arch', sectionStartFrame: 0, evidence}));
const threeB = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: threeSec, theme, topic: 'Arch', sectionStartFrame: 0, evidence}));
assert.equal(threeA, threeB);
assert(threeA.includes('data-scene="motion-three-architecture"'));
assert(threeA.includes('data-three-pilot="true"'));
assert(threeA.includes('data-three-engine="remotion-three-ssr"'));
assert(threeA.includes('3D Architecture Pilot'));

frame = 150;
const threeLate = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: threeSec, theme, topic: 'Arch', sectionStartFrame: 0, evidence}));
assert.notEqual(threeA, threeLate);

// A spoken walkthrough carries its subject into the next shot. Future labels
// and objects stay off screen until the exact word that introduces them.
const spoken = {
  ...makeSection('motion-request-flow', false), visual_hint:'motion', content_kind:'factual',
  text:'Point at the router. Live camera frames stream as the voice loop gives guidance.',
  key_points:['Live camera frames', 'Voice loop', 'Guidance'],
  narration_cues:[4,10,13].map((word_index,index) => ({field:'key_point_index',index,word_index,frame:30+50*index})),
};
function shot(f) {
  frame = f;
  return renderToStaticMarkup(React.createElement(comp.SectionVisual, {section:spoken, theme, topic:'Camera', sectionStartFrame:0, evidence}));
}
assert(shot(29).includes('lucide-router') && !shot(29).includes('Live camera frames'));
assert(shot(30).includes('data-signal="camera"') && shot(30).includes('lucide-router'));
assert(!shot(79).includes('Voice loop'));
assert(shot(80).includes('data-signal="audio"') && shot(80).includes('data-active-stage="point_2"'));
assert(!shot(129).includes('Guidance'));
assert(shot(130).includes('lucide-list-checks') && shot(130).includes('data-active-stage="point_3"'));
assert(!shot(130).includes('Step-by-Step Flow'));

console.log('MOTION_SSR_OK');
"""
        res = subprocess.run(
            [node, "-e", node_script],
            cwd=REMOTION,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("MOTION_SSR_OK", res.stdout)


    def test_gl_mode_selection_and_webgl_fallback_guard(self) -> None:
        sys.path.insert(0, str(ROOT / "tests"))
        from test_video_style_server import load_server_module

        server = load_server_module()

        cmd_default = server.build_render_command(Path("/tmp/out.mp4"), Path("/tmp/props.json"), "0-100")
        gl_default_idx = cmd_default.index("--gl") + 1
        self.assertEqual(server.RENDER_GL_MODE, cmd_default[gl_default_idx])

        cmd_swangle = server.build_render_command(
            Path("/tmp/out.mp4"), Path("/tmp/props.json"), "0-100", gl_mode="swangle"
        )
        gl_swangle_idx = cmd_swangle.index("--gl") + 1
        self.assertEqual("swangle", cmd_swangle[gl_swangle_idx])

        three_src = (REMOTION / "src/scenes/ThreeArchitecturePilot.tsx").read_text(encoding="utf-8")
        self.assertIn("detectBrowserWebGL", three_src)
        self.assertIn("ThreeErrorBoundary", three_src)
        self.assertIn("2D fallback (WebGL unavailable)", three_src)


if __name__ == "__main__":
    unittest.main()
