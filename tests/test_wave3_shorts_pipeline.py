"""Tests for Wave 3 native 9:16 vertical Shorts pipeline and Studio workflow."""
from __future__ import annotations

from contextlib import closing
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "video-factory/app"))

from test_n8n_bridge_drawio_config import load_bridge_module_without_drawio_env  # noqa: E402
from test_review_hardening import make_request  # noqa: E402
from test_video_style_server import load_server_module  # noqa: E402
from test_videojob_wait_limits import load_videojob_module  # noqa: E402
from video_factory.stages import topic_scout  # noqa: E402
import video_factory_studio as studio  # noqa: E402


def _http_call(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            return int(resp.status), dict(resp.headers), resp.read()
    except urllib.error.HTTPError as err:
        try:
            return int(err.code), dict(err.headers), err.read()
        finally:
            err.close()


class Wave3ShortsPipelineTest(unittest.TestCase):
    def test_shorts_video_and_shorts_index_render_in_node_ssr_without_touching_root(self) -> None:
        root_tsx = (REMOTION / "src/Root.tsx").read_text(encoding="utf-8")
        self.assertNotIn("ShortsVideo", root_tsx)

        shorts_index = (REMOTION / "src/shorts-index.tsx").read_text(encoding="utf-8")
        self.assertIn('id="ShortsVideo"', shorts_index)
        self.assertIn("width={1080}", shorts_index)
        self.assertIn("height={1920}", shorts_index)

        node = shutil.which("node") or "/home/user3/.local/bin/node"
        if not Path(node).exists() and not shutil.which("node"):
            self.skipTest("Node binary unavailable")

        node_script = r"""
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const { renderToStaticMarkup } = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
let frame = 95;
const Div = ({ children, ...props }) => React.createElement('div', props, children);
const remotion = {
  ...realRemotion,
  useCurrentFrame: () => frame,
  useVideoConfig: () => ({ fps: 30, width: 1080, height: 1920, durationInFrames: 1800 }),
  AbsoluteFill: Div,
  Sequence: Div,
  Audio: () => null,
  Img: (props) => React.createElement('img', props),
  staticFile: (value) => value,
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

const shorts = localRequire(path.resolve('src', 'compositions/ShortsVideo.tsx'));
const html = renderToStaticMarkup(React.createElement(shorts.ShortsVideo, {
  title: 'Why ==Agents== Win',
  theme_palette: 'studio-cobalt',
  captions_enabled: true,
  caption_timing_mode: 'estimated',
  caption_cues: [
    { text: 'Agents cut manual triage down fast.', start_seconds: 0.0, end_seconds: 6.0, timing: 'estimated' },
  ],
  sections: [
    {
      id: 's1',
      text: 'Agents cut manual triage down fast.',
      audio_path: '',
      duration_seconds: 10,
      section_title: 'Triage ==Speed==',
      visual_hint: 'stat_contrast',
      visual_icon: 'zap',
      stat_contrast: { before_label: 'Manual', before_value: '42m', after_label: 'Automated', after_value: '4m', delta_badge: '-90%', kicker: 'Cuts incident wait time' },
    },
  ],
}));
assert.ok(html.includes('data-aspect-ratio="9:16"'));
assert.ok(html.includes('data-shorts-safe-bottom="350"'));
assert.ok(html.includes('data-shorts-safe-right="136"'));
assert.ok(html.includes('data-shorts-header="true"'));
assert.ok(html.includes('data-shorts-stage="true"'));
assert.ok(html.includes('data-shorts-captions="true"'));
assert.ok(html.includes('data-caption-active-word="true"'));
assert.ok(html.includes('data-caption-timing-mode="estimated"'));
assert.ok(html.includes('data-scene="kinetic-stat-contrast"'));
assert.ok(html.includes('data-card-surface="light"'));
process.stdout.write('OK\n');
"""
        res = subprocess.run([str(node), "-e", node_script], cwd=REMOTION, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, res.returncode, res.stderr or res.stdout)
        self.assertIn("OK", res.stdout)

    def test_shorts_camera_frame_bounds_caption_gaps_and_9_16_ssr_contract(self) -> None:
        from video_factory.stages.verifier import _build_ssr_probe_props

        node = shutil.which("node") or "/home/user3/.local/bin/node"
        if not Path(node).exists() and not shutil.which("node"):
            self.skipTest("Node binary unavailable")

        # 1. Verify _build_ssr_probe_props preserves aspect_ratio="9:16" only for Shorts.
        prep = {"sections": [{"id": "s1", "words": [{"word": "hello"}]}]}
        beat_sheet = {"sections": [{"id": "s1", "beats": [{"beat_id": "b0", "beat_type": "concept-focus", "scene": "concept-focus", "focal_target": {}}]}]}
        probe_16_9 = _build_ssr_probe_props({"title": "Wide", "sections": [{"id": "s1", "section_title": "Intro", "text": "hello", "duration_seconds": 6}]}, prep, beat_sheet)
        self.assertNotIn("aspect_ratio", probe_16_9)
        probe_9_16 = _build_ssr_probe_props({"title": "Tall", "aspect_ratio": "9:16", "sections": [{"id": "s1", "section_title": "Intro", "text": "hello", "duration_seconds": 6}]}, prep, beat_sheet)
        self.assertEqual("9:16", probe_9_16.get("aspect_ratio"))

        # 2. Verify Shorts CameraFrame uses 9:16 bounds across all scenes and captions stay silent between explicit cues.
        node_script = r"""
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const { renderToStaticMarkup } = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
let frame = 95;
const Div = ({ children, ...props }) => React.createElement('div', props, children);
const remotion = {
  ...realRemotion,
  useCurrentFrame: () => frame,
  useVideoConfig: () => ({ fps: 30, width: 1080, height: 1920, durationInFrames: 1800 }),
  AbsoluteFill: Div,
  Sequence: Div,
  Audio: () => null,
  Img: (props) => React.createElement('img', props),
  staticFile: (value) => value,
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

const shorts = localRequire(path.resolve('src', 'compositions/ShortsVideo.tsx'));
const camera = localRequire(path.resolve('src', 'components/CameraFrame.tsx'));

assert.equal(shorts.SHORTS_SAFE_FRAME.width, 888);
assert.equal(shorts.SHORTS_PRIMARY_VISUAL.width, 852);
assert.ok(shorts.SHORTS_PRIMARY_VISUAL.width * 1.04 <= shorts.SHORTS_SAFE_FRAME.width);

for (let f = 0; f <= 150; f += 15) {
  const pose = camera.cameraAtFrame(
    { mode: 'pan-focus', start_scale: 1, end_scale: 1.04, focus_box: { x: 0, y: 0, width: 0.1, height: 0.1 } },
    f,
    150,
    undefined,
    shorts.SHORTS_SAFE_FRAME,
    shorts.SHORTS_PRIMARY_VISUAL,
  );
  assert.ok(Math.abs(pose.x) + (shorts.SHORTS_PRIMARY_VISUAL.width * pose.scale) / 2 <= shorts.SHORTS_SAFE_FRAME.width / 2 + 0.001);
  assert.ok(Math.abs(pose.y) + (shorts.SHORTS_PRIMARY_VISUAL.height * pose.scale) / 2 <= shorts.SHORTS_SAFE_FRAME.height / 2 + 0.001);
}

const theme = shorts.getTheme('HDCP Breach', 'rose-pulse');
const testSections = [
  { id: 's_concept', text: 'First words start the pipeline and final words end it.', audio_path: '', duration_seconds: 10, section_title: 'Decompilation ==Pipeline==', visual_hint: 'workflow', visual_icon: 'git-branch', key_points: ['Firmware image ingestion', 'Headless binary analysis', 'Protocol fuzzing loops'] },
  { id: 's_comp', text: 'Revocation vs enclaves.', audio_path: '', duration_seconds: 10, section_title: 'Revocation ==Dilemma==', visual_hint: 'comparison', visual_icon: 'lock', comparison_items: [{ label: 'Software CRL', value: 'Blackout', detail: 'Breaks valid displays.' }, { label: 'Hardware Enclave', value: 'Root-of-Trust', detail: 'On-die key storage.' }] },
  { id: 's_table', text: 'Compare modes.', audio_path: '', duration_seconds: 10, section_title: 'Mode ==Table==', visual_hint: 'table', visual_icon: 'table', table_headers: ['Mode', 'Risk'], table_rows: [['Plaintext SPI', 'High'], ['Enclave', 'Low']] },
  { id: 's_metrics', text: 'Key metrics.', audio_path: '', duration_seconds: 10, section_title: 'Key ==Metrics==', visual_hint: 'metrics', visual_icon: 'bar-chart', metric_cards: [{ label: 'Monitors', value: '303', tone: 'risk' }, { label: 'Patchable', value: '0%', tone: 'neutral' }] },
];

for (const sec of testSections) {
  const html = renderToStaticMarkup(React.createElement(shorts.ShortsSectionVisual, {
    section: sec,
    theme,
    sectionStartFrame: 15,
    sectionIndex: 0,
    totalSections: testSections.length,
    presenter: 'TechHub',
  }));
  assert.ok(html.includes('data-camera-frame="true" style="width:888px;height:960px'), `Expected 888px CameraFrame for ${sec.id}`);
  assert.ok(html.includes('style="width:852px;height:920px'), `Expected 852px inner visual frame for ${sec.id}`);
  assert.ok(!html.includes('width:1728px'), `16:9 SAFE_FRAME leaked into ${sec.id}`);
  assert.ok(!html.includes('width:1600px'), `16:9 PRIMARY_VISUAL leaked into ${sec.id}`);
}

const renderTiming = {
  version: 'timeline-v1',
  fps: 30,
  total_duration_frames: 780,
  intro: { start_frame: 0, end_frame: 15 },
  outro: { start_frame: 630, end_frame: 780 },
  sections: [
    { id: 's_concept', start_frame: 15, end_frame: 338, audio_start_frame: 22, audio_end_frame: 328 },
    { id: 's_comp', start_frame: 338, end_frame: 630, audio_start_frame: 345, audio_end_frame: 620 },
  ],
};
const twoSecs = [
  { ...testSections[0], text: 'Opening section ends here.' },
  { ...testSections[1], text: 'Alpha beta gamma delta epsilon zeta eta theta finalword.' },
];

// Explicit cues present: inter-section silence gap at frame 338 (11.267s) must NOT flash "finalword."
frame = 338;
const gapHtml = renderToStaticMarkup(React.createElement(shorts.ShortsVideo, {
  title: 'Short',
  theme_palette: 'rose-pulse',
  captions_enabled: true,
  caption_cues: [
    { text: 'Opening section ends here.', start_seconds: 0.73, end_seconds: 10.93, timing: 'estimated' },
    { text: 'Alpha beta gamma delta epsilon.', start_seconds: 11.50, end_seconds: 16.00, timing: 'estimated' },
  ],
  render_timing: renderTiming,
  sections: twoSecs,
}));
assert.ok(!gapHtml.includes('data-shorts-captions="true"'), 'Silent gap between explicit cues should not render spoiler caption');
assert.ok(!gapHtml.includes('finalword'), 'Silent gap must not flash trailing section text');

// No explicit cues: fallback at start of s2 (frame 340) uses section-relative time and shows opening words, not "finalword."
frame = 340;
const fallbackHtml = renderToStaticMarkup(React.createElement(shorts.ShortsVideo, {
  title: 'Short',
  theme_palette: 'rose-pulse',
  captions_enabled: true,
  caption_cues: [],
  render_timing: renderTiming,
  sections: twoSecs,
}));
assert.ok(fallbackHtml.includes('Alpha'), 'Section-relative fallback should start at opening words of s2');
assert.ok(!fallbackHtml.includes('finalword'), 'Section-relative fallback must not clamp global seconds to final chunk');

process.stdout.write('OK\n');
"""
        res = subprocess.run([str(node), "-e", node_script], cwd=REMOTION, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, res.returncode, res.stderr or res.stdout)
        self.assertIn("OK", res.stdout)

        # 3. Verify verify-ssr-contract.mjs validates 9:16 ShortsSectionVisual and enforces camera_frame_overflow.
        ssr_payload = {
            "aspect_ratio": "9:16",
            "title": "Breaching HDCP 2.x DRM",
            "presenter": "TechHub",
            "theme_palette": "rose-pulse",
            "total_duration_frames": 900,
            "render_timing": {
                "version": "timeline-v1",
                "fps": 30,
                "total_duration_frames": 900,
                "intro": {"start_frame": 0, "end_frame": 15},
                "outro": {"start_frame": 750, "end_frame": 900},
                "sections": [
                    {"id": "s1", "start_frame": 15, "end_frame": 375, "audio_start_frame": 22, "audio_end_frame": 365},
                    {"id": "s2", "start_frame": 375, "end_frame": 750, "audio_start_frame": 382, "audio_end_frame": 740},
                ],
            },
            "sections": [
                {
                    "id": "s1",
                    "section_title": "Autonomous ==Pipeline==",
                    "text": "Firmware image ingestion and analysis.",
                    "duration_seconds": 12,
                    "visual_hint": "workflow",
                    "visual_icon": "git-branch",
                    "content_kind": "explanatory",
                    "key_points": ["Firmware image ingestion", "Headless binary analysis"],
                    "beats": [
                        {"anchor_id": "b0", "start_frame": 15, "end_frame": 200, "scene": "concept-focus", "focal_target": {"key_point_index": 0}},
                        {"anchor_id": "b1", "start_frame": 200, "end_frame": 375, "scene": "concept-focus", "focal_target": {"key_point_index": 1}},
                    ],
                },
                {
                    "id": "s2",
                    "section_title": "Revocation ==Dilemma==",
                    "text": "Software CRL vs hardware enclaves.",
                    "duration_seconds": 12,
                    "visual_hint": "comparison",
                    "visual_icon": "lock",
                    "content_kind": "explanatory",
                    "comparison_items": [
                        {"label": "Software CRL", "value": "Blackout", "detail": "Breaks valid screens."},
                        {"label": "Hardware Enclave", "value": "Root-of-Trust", "detail": "On-die key storage."},
                    ],
                    "beats": [
                        {"anchor_id": "b2", "start_frame": 375, "end_frame": 560, "scene": "compare-row", "focal_target": {"focus_index": 0}},
                        {"anchor_id": "b3", "start_frame": 560, "end_frame": 750, "scene": "compare-row", "focal_target": {"focus_index": 1}},
                    ],
                },
            ],
        }
        ssr_res = subprocess.run(
            [str(node), str(REMOTION / "scripts" / "verify-ssr-contract.mjs")],
            input=json.dumps(ssr_payload),
            cwd=REMOTION,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, ssr_res.returncode, ssr_res.stderr or ssr_res.stdout)
        parsed_ssr = json.loads(ssr_res.stdout)
        self.assertTrue(parsed_ssr["ok"], parsed_ssr)
        self.assertEqual("pass", parsed_ssr["ssr_status"])
        self.assertEqual([], parsed_ssr["anomalies"])

    def test_server_shorts_validation_hash_parity_commands_and_pipeline(self) -> None:
        server = load_server_module()

        self.assertEqual("16:9", server.normalize_aspect_ratio(None))
        self.assertEqual("16:9", server.normalize_aspect_ratio("auto"))
        self.assertEqual("9:16", server.normalize_aspect_ratio("9:16"))
        with self.assertRaises(server.HTTPException):
            server.normalize_aspect_ratio("4:3")

        self.assertEqual(45, server.normalize_target_seconds(45, aspect_ratio="9:16"))
        self.assertEqual(90, server.normalize_target_seconds(90, aspect_ratio="9:16"))
        with self.assertRaises(server.HTTPException):
            server.normalize_target_seconds(45, aspect_ratio="16:9")

        # Default 16:9 omits aspect_ratio and empty source_job_id -> identical request_hash.
        req_default = make_request(topic="Legacy Parity", target_duration_seconds=120)
        req_explicit_16_9 = make_request(topic="Legacy Parity", target_duration_seconds=120, aspect_ratio="16:9", source_job_id="")
        meta_default = server.normalized_request_metadata(req_default, "Legacy Parity", 2)
        meta_explicit = server.normalized_request_metadata(req_explicit_16_9, "Legacy Parity", 2)
        self.assertNotIn("aspect_ratio", meta_default)
        self.assertEqual(meta_default, meta_explicit)

        req_short = make_request(topic="Short Test", duration_minutes=None, aspect_ratio="9:16", source_job_id="job_11223344")
        t_short, d_short = server.validate_request(req_short)
        self.assertIsNone(d_short)
        with self.assertRaises(server.HTTPException):
            server.validate_request(make_request(topic="Too Long Short", duration_minutes=2, aspect_ratio="9:16"))
        meta_short = server.normalized_request_metadata(req_short, t_short, d_short)
        self.assertEqual(0, meta_short["target_duration_seconds"])
        self.assertEqual("9:16", meta_short["aspect_ratio"])
        self.assertEqual("job_11223344", meta_short["source_job_id"])

        out_mp4 = Path("/tmp/out.mp4")
        props_json = Path("/tmp/props.json")
        cmd_default = server.build_render_command(out_mp4, props_json, "0-100")
        self.assertEqual(["npx", "remotion", "render", "AgentSkillsVideo", str(out_mp4)], cmd_default[:5])

        cmd_short = server.build_render_command(
            out_mp4, props_json, "0-1800", composition_id="ShortsVideo", entry_point="src/shorts-index.tsx", scale_override="1.0"
        )
        self.assertEqual(
            ["npx", "remotion", "render", "src/shorts-index.tsx", "ShortsVideo", str(out_mp4)],
            cmd_short[:6],
        )
        self.assertEqual("1.0", cmd_short[cmd_short.index("--scale") + 1])

        yt_cmd = server.build_youtube_export_command(Path("/tmp/in.mp4"), Path("/tmp/yt.mp4"), aspect_ratio="9:16")
        self.assertIn("-profile:v", yt_cmd)
        self.assertIn("high", yt_cmd)
        self.assertIn("128k", yt_cmd)

        arch_prompt = server.build_architect_prompt("Quick Topic", 1, aspect_ratio="9:16")
        script_prompt = server.build_prompt("Quick Topic", 1, aspect_ratio="9:16")
        self.assertIn("VERTICAL SHORTS FORMAT (9:16", arch_prompt)
        self.assertIn("VERTICAL SHORTS MODE (9:16", script_prompt)
        for prompt in (arch_prompt, script_prompt):
            self.assertIn("Never give a person a name", prompt)
            self.assertIn("Never name an invented place", prompt)
        self.assertNotIn("SHORT VIDEO VOICE", server.build_prompt("Quick Topic", 3))
        self.assertIn("Never give a person a name", server.build_prompt("Quick Topic", 3))

        # Full mocked _run_pipeline_locked execution for a 9:16 Short.
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            job_dir = data_dir / "job_aa11bb22"
            job_dir.mkdir(parents=True)
            req_meta = server.normalized_request_metadata(req_short, "Short Test", 1)
            (job_dir / "request.json").write_text(json.dumps(req_meta), encoding="utf-8")

            sample_script = {
                "title": "Agent Short *Hook*",
                "subtitle": "60s AI Breakdown",
                "sections": [
                    {
                        "id": f"s{i+1}",
                        "section_title": f"Beat *{i+1}*",
                        "text": f"Teams cut manual review from forty minutes to four minutes during incident triage step {i+1}.",
                        "visual_hint": "stat_contrast" if i == 0 else "concept",
                        "visual_icon": "zap",
                        "content_kind": "illustrative",
                        "claim_ids": [],
                        "key_points": [f"Point {i+1}A", f"Point {i+1}B"],
                        **(
                            {"stat_contrast": {"before_label": "Manual", "before_value": "40m", "after_label": "Agent", "after_value": "4m", "kicker": "Illustrative cut"}}
                            if i == 0
                            else {}
                        ),
                    }
                    for i in range(4)
                ],
            }
            (job_dir / "script.json").write_text(
                json.dumps({**sample_script, "claim_schema_version": 1, "claim_catalog": []}),
                encoding="utf-8",
            )
            render_cmds: list[list[str]] = []
            verify_dims: list[tuple[int, int]] = []

            def fake_run_command(cmd, stage="", **kwargs):
                render_cmds.append(list(cmd))
                out_path = Path(cmd[cmd.index("--props") - 1])
                out_path.write_bytes(b"fixture-only-not-real-video")

            def fake_synth(text, audio_path, openai_api_key="", **kwargs):
                out = Path(audio_path)
                out.write_bytes(b"fixture-only-not-real-audio")
                speed = kwargs.get("speed", 1.0)
                return server.speech_result(
                    text,
                    out,
                    provider="kokoro",
                    model="kokoro-v1",
                    voice=kwargs.get("voice") or "am_liam",
                    settings={"response_format": "mp3", "speed": speed},
                )

            def fake_verify(path, **kwargs):
                verify_dims.append((kwargs["expected_width"], kwargs["expected_height"]))
                return {"status": "pass", "width": kwargs["expected_width"], "height": kwargs["expected_height"]}

            with (
                patch.object(server, "DATA_DIR", data_dir),
                patch.object(server, "REMOTION_DIR", Path(tmp) / "remotion"),
                patch.object(server, "MUSIC_DIR", Path(tmp) / "music"),
                patch.object(server, "VERIFIER_ENABLED", False),
                patch.object(server, "_verified_claims_for_job", return_value=[]),
                patch.object(server, "run_command", side_effect=fake_run_command),
                patch.object(server, "synthesize_speech", side_effect=fake_synth),
                patch.object(server, "audio_duration_seconds", return_value=12.0),
                patch.object(server, "normalize_audio_loudness", return_value=None),
                patch.object(server, "prepare_telegram_output", side_effect=lambda src, _d: src),
                patch.object(server, "generate_thumbnail", return_value=None),
                patch.object(server, "export_youtube_deliverable", return_value=False),
                patch.object(server, "embed_video_metadata", return_value=None),
                patch.object(server, "verify_rendered_media", side_effect=fake_verify),
            ):
                server.run_pipeline("job_aa11bb22", job_dir, "Short Test", 1.0, "fake-key")

            status_written = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
            self.assertEqual("completed", status_written["status"], status_written)
            self.assertEqual(1, len(render_cmds), status_written)
            self.assertEqual(["npx", "remotion", "render", "src/shorts-index.tsx", "ShortsVideo"], render_cmds[0][:5])
            self.assertEqual([(1080, 1920)], verify_dims)
            props_written = json.loads((job_dir / "props.json").read_text(encoding="utf-8"))
            self.assertEqual("9:16", props_written["aspect_ratio"])
            self.assertTrue(props_written["captions_enabled"])
            seo_written = json.loads((job_dir / "seo.json").read_text(encoding="utf-8"))
            self.assertIn("#Shorts", seo_written["hashtags"])
            self.assertIn("Shorts", seo_written["youtube_tags"])
            self.assertIn("#Shorts", seo_written["youtube_description"])
            self.assertEqual("9:16", status_written["aspect_ratio"])
            self.assertEqual("job_11223344", status_written["source_job_id"])

    def test_shorts_transport_and_production_workflow_forwarding(self) -> None:
        cli = load_videojob_module()
        bridge = load_bridge_module_without_drawio_env()

        # videojob brief validation accepts 45..90 for 9:16 and rejects <60 for 16:9.
        validated = cli._validated_brief({"aspect_ratio": "9:16", "target_duration_seconds": 45, "source_job_id": "job_aabbccdd"})
        self.assertEqual("9:16", validated["aspect_ratio"])
        with self.assertRaises(ValueError):
            cli._validated_brief({"aspect_ratio": "16:9", "target_duration_seconds": 45})
        with self.assertRaises(ValueError):
            cli._validated_brief({"source_job_id": "not_a_job"})

        self.assertEqual(
            cli._canonical_reuse_brief({}),
            cli._canonical_reuse_brief({"aspect_ratio": "16:9", "source_job_id": ""}),
        )

        cmd = bridge._build_videojob_start({
            "topic": "Vertical Short",
            "aspect_ratio": "9:16",
            "source_job_id": "job_aabbccdd",
            "target_duration_seconds": 60,
        })
        args = cli.build_parser().parse_args(cmd[1:])
        brief = cli._brief_from_args(args)
        self.assertEqual("9:16", brief["aspect_ratio"])
        self.assertEqual("job_aabbccdd", brief["source_job_id"])

        wf = json.loads((ROOT / "workflows/video-factory-production.json").read_text(encoding="utf-8"))
        form_node = next(n for n in wf["nodes"] if n["name"] == "Production Form")
        fields = {f["fieldName"]: f for f in form_node["parameters"]["formFields"]["values"]}
        self.assertIn("aspect_ratio", fields)
        start_node = next(n for n in wf["nodes"] if n["name"] == "Start Video Job")
        self.assertIn("aspect_ratio", start_node["parameters"]["jsonBody"])
        self.assertIn("source_job_id", start_node["parameters"]["jsonBody"])

    def test_topic_scout_short_migration_and_studio_short_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_root = root / "data"
            db_path = data_root / "_memory" / "topics.sqlite"
            defaults_path = root / "defaults.json"
            (data_root / "_memory").mkdir(parents=True)

            # Simulate legacy SQLite DB missing short_job_id column.
            with closing(sqlite3.connect(db_path)) as conn:
                with conn:
                    conn.execute(
                        """
                        CREATE TABLE topics (
                            topic_id TEXT PRIMARY KEY,
                            canonical_entity TEXT NOT NULL,
                            angle TEXT NOT NULL,
                            request_category TEXT NOT NULL,
                            title TEXT NOT NULL,
                            suggested_topic TEXT NOT NULL,
                            why_trending TEXT NOT NULL,
                            key_points_json TEXT NOT NULL,
                            source_urls_json TEXT NOT NULL,
                            source_count INTEGER NOT NULL,
                            video_fit_score INTEGER NOT NULL,
                            status TEXT NOT NULL,
                            origin TEXT NOT NULL,
                            job_id TEXT NOT NULL DEFAULT '',
                            first_seen_at TEXT NOT NULL,
                            last_seen_at TEXT NOT NULL,
                            covered_at TEXT NOT NULL DEFAULT '',
                            cooldown_until TEXT NOT NULL DEFAULT '',
                            updated_at TEXT NOT NULL
                        )
                        """
                    )
                    conn.execute(
                        """
                        INSERT INTO topics VALUES (
                            'topic_aabbccddeeff', 'agent_sdk', 'release', 'model_release',
                            'Agent SDK v2', 'Explain Agent SDK v2', 'Trending on HN',
                            '["Fast tools", "Built-in tracing"]', '[]', 2, 88,
                            'rendered', 'scout', 'job_11112222',
                            '2026-12-13T00:00:00+00:00', '2026-12-13T00:00:00+00:00',
                            '2026-12-13T00:00:00+00:00', '2027-01-27T00:00:00+00:00',
                            '2026-12-13T00:00:00+00:00'
                        )
                        """
                    )

            topic_scout.init_topic_store(db_path)
            with closing(sqlite3.connect(db_path)) as conn:
                cols = {r[1] for r in conn.execute("PRAGMA table_info(topics)").fetchall()}
            self.assertIn("short_job_id", cols)

            # Create a completed 16:9 job and a queued 9:16 Short linked to it on disk.
            parent_dir = data_root / "job_11112222"
            parent_dir.mkdir(parents=True)
            (parent_dir / "request.json").write_text(json.dumps({"topic": "Agent SDK v2", "key_points": ["Fast tools", "Built-in tracing"]}), encoding="utf-8")
            (parent_dir / "status.json").write_text(json.dumps({"status": "completed", "stage": "finalize"}), encoding="utf-8")

            incomp_dir = data_root / "job_33334444"
            incomp_dir.mkdir(parents=True)
            (incomp_dir / "request.json").write_text(json.dumps({"topic": "In Progress"}), encoding="utf-8")
            (incomp_dir / "status.json").write_text(json.dumps({"status": "running", "stage": "render"}), encoding="utf-8")

            short_existing_dir = data_root / "job_55556666"
            short_existing_dir.mkdir(parents=True)
            (short_existing_dir / "request.json").write_text(
                json.dumps({"topic": "Agent SDK Short", "aspect_ratio": "9:16", "source_job_id": "job_11112222"}),
                encoding="utf-8",
            )
            (short_existing_dir / "status.json").write_text(
                json.dumps({"status": "completed", "stage": "finalize", "aspect_ratio": "9:16", "source_job_id": "job_11112222"}),
                encoding="utf-8",
            )

            store = studio.DefaultsStore(defaults_path)
            store.update({"target_duration_seconds": 180})
            reader = studio.JobReader(data_root, public_url="https://clawsrv.tail6629b1.ts.net:50494")
            httpd = studio.create_server(
                "127.0.0.1",
                0,
                defaults_store=store,
                job_reader=reader,
                bridge_token="bridge-tok",
                ui_enabled=True,
                public_url="https://clawsrv.tail6629b1.ts.net:50494",
                kokoro_url="http://127.0.0.1:1",
                video_factory_url="http://127.0.0.1:50090",
                create_webhook_url="http://127.0.0.1:5678/webhook/video-factory-studio",
                upload_webhook_url="http://127.0.0.1:5678/webhook/video-factory-upload",
            )
            self.addCleanup(httpd.server_close)
            self.addCleanup(httpd.shutdown)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
            csrf = {"Content-Type": "application/json", "X-Video-Factory-Studio": "1"}

            # JobReader exposes aspect_ratio, source_job_id, and companion_jobs.
            parent_proj = reader.get_job("job_11112222")
            self.assertEqual("16:9", parent_proj["aspect_ratio"])
            self.assertIsNone(parent_proj["source_job_id"])
            self.assertEqual("job_55556666", parent_proj["companion_jobs"][0]["job_id"])
            self.assertEqual("short", parent_proj["companion_jobs"][0]["relation"])

            # STUDIO_HTML contains required Wave 3.2 controls & CSS.
            self.assertIn("Generate Short (9:16)", studio.STUDIO_HTML)
            self.assertIn("Create Short from Job", studio.STUDIO_HTML)
            self.assertIn(".shorts-player", studio.STUDIO_HTML)
            self.assertIn('key: "aspect_ratio"', studio.STUDIO_HTML)
            self.assertIn('id: "def_" + spec.key', studio.STUDIO_HTML)

            # Topic already covered by 16:9 job still allows generating a 9:16 Short and preserves long-form job_id!
            captured_payloads: list[dict[str, object]] = []

            def fake_webhook(url, payload, **kwargs):
                captured_payloads.append(dict(payload))
                jid = "job_77778888" if len(captured_payloads) == 1 else "job_99990000"
                return 200, {"ok": True, "job_id": jid, "status": "queued"}

            with patch.object(studio, "_post_loopback_webhook", side_effect=fake_webhook):
                c1, _, r1 = _http_call(
                    f"{base_url}/api/topics/topic_aabbccddeeff/generate",
                    method="POST",
                    headers=csrf,
                    body=json.dumps({"aspect_ratio": "9:16"}).encode("utf-8"),
                )
                self.assertEqual(200, c1, r1)
                d1 = json.loads(r1)
                self.assertEqual("9:16", d1["aspect_ratio"])
                self.assertEqual("public", d1["angle_mode"])
                self.assertEqual("job_77778888", d1["job_id"])
                self.assertEqual("9:16", captured_payloads[0]["aspect_ratio"])
                self.assertEqual(0, captured_payloads[0]["target_duration_seconds"])
                self.assertTrue(captured_payloads[0]["captions_enabled"])

                # Duplicate 9:16 Short for same topic conflicts with 409.
                c_dup, _, _ = _http_call(
                    f"{base_url}/api/topics/topic_aabbccddeeff/generate",
                    method="POST",
                    headers=csrf,
                    body=json.dumps({"aspect_ratio": "9:16"}).encode("utf-8"),
                )
                self.assertEqual(409, c_dup)

                updated_topic = topic_scout.get_topic(db_path, "topic_aabbccddeeff")
                self.assertEqual("job_11112222", updated_topic["job_id"])
                self.assertEqual("job_77778888", updated_topic["short_job_id"])
                self.assertEqual("rendered", updated_topic["status"])

                # POST /api/jobs/{id}/short validation & creation.
                c_nocsrf, _, _ = _http_call(f"{base_url}/api/jobs/job_11112222/short", method="POST", body=b"{}")
                self.assertEqual(403, c_nocsrf)

                c_incomp, _, _ = _http_call(f"{base_url}/api/jobs/job_33334444/short", method="POST", headers=csrf, body=b"{}")
                self.assertEqual(409, c_incomp)

                c_already_short, _, _ = _http_call(f"{base_url}/api/jobs/job_55556666/short", method="POST", headers=csrf, body=b"{}")
                self.assertEqual(409, c_already_short)

                c2, _, r2 = _http_call(f"{base_url}/api/jobs/job_11112222/short", method="POST", headers=csrf, body=b"")
                self.assertEqual(200, c2, r2)
                d2 = json.loads(r2)
                self.assertEqual("job_11112222", d2["source_job_id"])
                self.assertEqual("job_99990000", d2["job_id"])
                self.assertEqual("9:16", d2["aspect_ratio"])
                self.assertEqual("job_11112222", captured_payloads[1]["source_job_id"])
                self.assertEqual("9:16", captured_payloads[1]["aspect_ratio"])
                self.assertEqual(0, captured_payloads[1]["target_duration_seconds"])
                self.assertTrue(captured_payloads[1]["captions_enabled"])


if __name__ == "__main__":
    unittest.main()
