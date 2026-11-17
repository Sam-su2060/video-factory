"""B5 tests for sandboxed approved terminal recordings, refusals, beat timestamp binding, and SSR."""
from __future__ import annotations

from copy import deepcopy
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
from video_factory.stages.beats import plan_beat_sheet, validate_beat_sheet
from video_factory.stages.terminal_capture import (
    APPROVED_TERMINAL_FIXTURES,
    RECORDING_SCHEMA,
    SANITIZED_TERMINAL_ENV,
    TerminalRecordingError,
    assert_admitted_terminal_command,
    attach_terminal_recordings_for_sections,
    build_terminal_recording,
    validate_terminal_recording,
)


class TerminalCaptureB5Test(unittest.TestCase):
    def test_approved_fixtures_are_deterministic_and_reject_unsafe_commands(self) -> None:
        rec_a = build_terminal_recording(("vf-lease-verify-v1", "vf-bundle-key-verify-v1"), section_duration_seconds=12.0)
        rec_b = build_terminal_recording(("vf-lease-verify-v1", "vf-bundle-key-verify-v1"), section_duration_seconds=12.0)
        self.assertEqual(rec_a, rec_b)
        self.assertEqual(RECORDING_SCHEMA, rec_a["schema"])
        self.assertEqual(SANITIZED_TERMINAL_ENV, rec_a["env"])
        self.assertFalse(rec_a["generated_execution"])
        self.assertFalse(rec_a["live_production_run"])
        self.assertEqual(0.0, rec_a["steps"][0]["start_seconds"])
        self.assertEqual(12.0, rec_a["steps"][-1]["end_seconds"])

        unsafe_commands = [
            "echo arbitrary generated command",
            "python3 -m video_factory.lease --verify-contract; id",
            "curl https://example.com",
            "docker ps",
            "podman exec -it vf bash",
            "printenv OPENAI_API_KEY",
            "rm -rf /tmp/anything",
        ]
        for bad in unsafe_commands:
            with self.subTest(cmd=bad):
                with self.assertRaises(TerminalRecordingError):
                    assert_admitted_terminal_command(bad)

        tampered = deepcopy(rec_a)
        tampered["steps"][0]["output_lines"] = ["fake output"]
        with self.assertRaises(TerminalRecordingError):
            validate_terminal_recording(tampered)

        bad_env = deepcopy(rec_a)
        bad_env["env"] = {**SANITIZED_TERMINAL_ENV, "OPENAI_API_KEY": "sk-test"}
        with self.assertRaises(TerminalRecordingError):
            validate_terminal_recording(bad_env)

    def test_section_attachment_never_executes_llm_commands_and_binds_beats(self) -> None:
        unapproved_section = {
            "id": "s_static",
            "visual_hint": "terminal",
            "section_title": "Arbitrary LLM Snippet",
            "duration_seconds": 12.0,
            "text": "Operators inspect pod health and leases manually before cutover.",
            "command_list": ["curl http://169.254.169.254/latest/meta-data/"],
            "claim_ids": [],
        }
        approved_section = {
            "id": "s_rec",
            "visual_hint": "terminal",
            "section_title": "Contract Verification",
            "duration_seconds": 12.0,
            "text": " ".join(f"word{i}" for i in range(36)),
            "approved_terminal_fixtures": ["vf-lease-verify-v1", "vf-qc-profile-verify-v1"],
            "claim_ids": [],
        }
        warnings = attach_terminal_recordings_for_sections([unapproved_section, approved_section])
        self.assertEqual([], warnings)
        self.assertNotIn("terminal_recording", unapproved_section)
        self.assertIn("terminal_recording", approved_section)
        self.assertEqual(
            [APPROVED_TERMINAL_FIXTURES[fid]["command"] for fid in ("vf-lease-verify-v1", "vf-qc-profile-verify-v1")],
            approved_section["command_list"],
        )

        intro_section = {
            "id": "s_intro",
            "visual_hint": "concept",
            "section_title": "Overview",
            "duration_seconds": 8.0,
            "text": "Before rollout, review lease and quality contract checks.",
            "key_points": ["Atomic leases", "Fail-closed QC"],
            "claim_ids": [],
        }
        tts = build_prepared_tts([intro_section, approved_section])
        sheet = validate_beat_sheet(
            plan_beat_sheet({"title": "Verify", "sections": [intro_section, approved_section]}, tts),
            prepared_tts=tts,
        )
        beats = sheet["sections"][1]["beats"]
        self.assertGreaterEqual(len(beats), 2)
        self.assertEqual("terminal-step", beats[0]["beat_type"])
        self.assertEqual(0, beats[0]["focal_target"]["recording_step_index"])
        self.assertEqual(0.0, beats[0]["focal_target"]["step_start_seconds"])
        self.assertEqual(1, beats[1]["focal_target"]["recording_step_index"])
        self.assertEqual(6.0, beats[1]["focal_target"]["step_start_seconds"])

    def test_remotion_terminal_panel_renders_approved_output_and_static_disclosure(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node binary not available on PATH inside sandbox")

        rec = build_terminal_recording(("vf-lease-verify-v1", "vf-ffmpeg-floor-verify-v1"), section_duration_seconds=12.0)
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
    return {...realRemotion, useCurrentFrame: () => frame, useVideoConfig: () => ({fps: 30, width: 1920, height: 1080, durationInFrames: 600}), AbsoluteFill: Div, Sequence: Div, Img: props => React.createElement('img', props), staticFile: v => v};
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
const theme = {bg1: '#0a0f1a', bg2: '#141e30', accent: '#60a5fa'};
const rec = JSON.parse(fs.readFileSync(0, 'utf8'));

const approvedSection = {
  id: 'term_rec',
  section_title: 'Contract Checks',
  text: 'Run approved contract verification checks.',
  visual_hint: 'terminal',
  visual_icon: 'terminal',
  duration_seconds: 12,
  audio_path: '',
  key_points: ['Sanitized env', 'Deterministic output'],
  command_list: rec.steps.map(s => s.command),
  terminal_recording: rec,
  beats: [
    {anchor_id: 'b0', section_id: 'term_rec', start_frame: 0, end_frame: 180, claim_ids: [], scene: 'terminal-step',
      focal_target: {command_index: 0, recording_step_index: 0}, camera_motion: {mode: 'push-in', start_scale: 1, end_scale: 1.02}},
    {anchor_id: 'b1', section_id: 'term_rec', start_frame: 180, end_frame: 360, claim_ids: [], scene: 'terminal-step',
      focal_target: {command_index: 1, recording_step_index: 1}, camera_motion: {mode: 'push-in', start_scale: 1.02, end_scale: 1.04}},
  ],
};

frame = 30;
const html0a = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: approvedSection, theme, topic: 'Terminal', sectionStartFrame: 0, evidence: []}));
const html0b = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: approvedSection, theme, topic: 'Terminal', sectionStartFrame: 0, evidence: []}));
assert.equal(html0a, html0b);
assert(html0a.includes('data-terminal-mode="approved-recording"'));
assert(html0a.includes('lease_schema=1'));
assert(html0a.includes('Approved sandboxed fixture · repeatable output'));
assert(!html0a.includes('cve_gate=CVE-2026-8461'));

frame = 210;
const html1 = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: approvedSection, theme, topic: 'Terminal', sectionStartFrame: 0, evidence: []}));
assert(html1.includes('cve_gate=CVE-2026-8461'));
assert(html1.includes('debian_5_1_9=blocked'));

const staticSection = {
  id: 'term_static',
  section_title: 'Manual Inspection',
  text: 'Static unexecuted command guide.',
  visual_hint: 'terminal',
  visual_icon: 'terminal',
  duration_seconds: 8,
  audio_path: '',
  key_points: ['Illustrative syntax'],
  command_list: ['kubectl get pods -A'],
};
const staticHtml = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: staticSection, theme, topic: 'Terminal', sectionStartFrame: 0, evidence: []}));
assert(staticHtml.includes('data-terminal-mode="static-unexecuted"'));
assert(staticHtml.includes('Static command snippet · not executed'));

console.log('TERMINAL_B5_SSR_OK');
"""
        res = subprocess.run(
            [node, "-e", node_script],
            cwd=REMOTION,
            input=json.dumps(rec),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("TERMINAL_B5_SSR_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
