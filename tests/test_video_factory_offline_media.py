"""Real local media/export and JS/Python timing checks, without paid APIs.

No browser is downloaded. This is not a substitute for the separate Remotion
smoke render; the JS test executes timing/metadata, not Chromium layout.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
FIXTURES = Path(__file__).parent / "fixtures" / "video_factory"


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg/ffprobe not installed")
class OfflineMediaTest(unittest.TestCase):
    def test_real_original_master_export_has_valid_1440p_streams_and_decodes(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory(prefix="video-factory-media-") as tmp:
            job = Path(tmp)
            original = job / "output.mp4"
            output = job / "output_youtube.mp4"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=2560x1440:r=30",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "0.2",
                "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(original),
            ], check=True, capture_output=True, timeout=30)
            # A nonexistent compressed derivative must never become the source.
            source = server.select_youtube_source(original, job / "output_compressed.mp4")
            self.assertEqual(original, source)
            self.assertTrue(server.export_youtube_version(source, output))
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(output),
            ], check=True, capture_output=True, text=True, timeout=30)
            media = json.loads(probe.stdout)
            video = next(s for s in media["streams"] if s["codec_type"] == "video")
            self.assertEqual((2560, 1440), (video["width"], video["height"]))
            self.assertEqual("h264", video["codec_name"])
            self.assertTrue(any(s["codec_type"] == "audio" for s in media["streams"]))
            self.assertEqual(6, int(video["nb_frames"]))
            subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"],
                           check=True, capture_output=True, timeout=30)
            content = output.read_bytes()
            self.assertLess(content.index(b"moov"), content.index(b"mdat"))

    def test_program_loudnorm_and_youtube_export_satisfy_mix_diagnostics(self):
        server = load_server_module()
        from video_factory.stages.mix import write_mix_diagnostics
        from video_factory.stages.normalize import inspect_mp4_faststart

        with tempfile.TemporaryDirectory(prefix="video-factory-loudnorm-") as tmp:
            job = Path(tmp) / "job_12345678"
            job.mkdir()
            original = job / "output.mp4"
            youtube = job / "output_youtube.mp4"
            # Generate 4 seconds (>=3s minimum programme length) at quiet -26 dB volume (~-29 LUFS).
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=640x360:r=30",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                "-af", "volume=-16dB", "-t", "4.0",
                "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-ar", "48000", str(original),
            ], check=True, capture_output=True, timeout=30)
            self.assertTrue(server.normalize_rendered_program_audio(original))
            self.assertTrue(
                server.export_youtube_version(
                    original,
                    youtube,
                    metadata=("Test Title", "Test Desc", "Test Topic"),
                    copy_audio=True,
                )
            )
            faststart = inspect_mp4_faststart(youtube)
            self.assertLess(faststart["moov_offset"], faststart["mdat_offset"])

            def runner(cmd, timeout):
                return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)

            report = write_mix_diagnostics(job, [original, youtube], run_subprocess_fn=runner)
            self.assertEqual("pass", report["diagnostic_status"], report)
            self.assertEqual(2, len(report["files"]))
            for entry in report["files"]:
                self.assertEqual("pass", entry["status"], entry)
                metrics = entry["measurements"]["metrics"]
                self.assertGreater(metrics["integrated_lufs"]["value"], -15.0)
                self.assertLess(metrics["integrated_lufs"]["value"], -13.0)
                self.assertLessEqual(metrics["true_peak_dbtp"]["value"], -1.0)


@unittest.skipUnless(shutil.which("node") and (REMOTION / "node_modules/typescript").is_dir(), "Node/TypeScript dependencies not installed")
class CrossLanguageTimingTest(unittest.TestCase):
    def test_actual_typescript_duration_and_root_metadata_match_python(self):
        fixture = json.loads((FIXTURES / "baseline_script.json").read_text())
        cases = [fixture["sections"], [], [{"text": " ", "duration_seconds": 30}],
                 [{"text": "Frame tie.", "duration_seconds": 3.05}] * 100,
                 [{"text": "Default duration."}, {"text": "Short.", "duration_seconds": 1}]]
        server = load_server_module()
        payload = []
        timings = []
        for sections in cases:
            has_visible = any(
                isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"].strip()
                for s in sections
            )
            timing = server.build_composition_timing(sections)
            timings.append(timing)
            last_end = timing["sections"][-1]["end_frame"]
            payload.append({
                "sections": sections,
                "render_timing": {
                    "version": "timeline-v1",
                    "fps": 30,
                    "total_duration_frames": timing["total_duration_frames"],
                    "intro": {"start_frame": 0, "end_frame": timing["sections"][0]["start_frame"]},
                    "outro": {"start_frame": last_end, "end_frame": timing["total_duration_frames"]},
                    "sections": [
                        {
                            "id": (entry["section"].get("id") or f"section_{idx + 1}") if has_visible else "fallback",
                            "start_frame": entry["start_frame"],
                            "end_frame": entry["end_frame"],
                            "audio_start_frame": entry["audio_start_frame"],
                            "audio_end_frame": entry["end_frame"] - 10,
                        }
                        for idx, entry in enumerate(timing["sections"])
                    ],
                },
            })
        # Evaluate the actual TSX through TypeScript. Only fonts and imported
        # components are stubbed; execute the real duration and Root metadata.
        script = r"""
const fs = require('fs');
const path = require('path');
const Module = require('module');
const ts = require('typescript');
function load(relative, extra = {}) {
  const filename = path.resolve(relative);
  const compiled = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true}
  }).outputText;
  const m = new Module(filename, module);
  m.paths = module.paths;
  m.require = (id) => {
    if (id in extra) return extra[id];
    if (id.startsWith('@remotion/google-fonts/')) return {loadFont: () => ({fontFamily: 'sans-serif'})};
    if (id.startsWith('.') && id.endsWith('.json')) return require(path.resolve(path.dirname(filename), id));
    if (id.startsWith('.')) {
      for (const ext of ['.ts', '.tsx']) {
        const target = path.resolve(path.dirname(filename), id + ext);
        if (fs.existsSync(target)) return load(target);
      }
    }
    return require(id);
  };
  m._compile(compiled, filename);
  return m.exports;
}
const composition = load('src/compositions/AgentSkillsVideo.tsx', {
  '../fonts': {dmSansFontFamily: 'DM Sans', jetBrainsFontFamily: 'JetBrains Mono'},
  '../claimReferences': load('src/claimReferences.ts'),
});
const root = load('src/Root.tsx', {
  './compositions/AgentSkillsVideo': composition,
  './compositions/ThumbnailStill': {ThumbnailStill: () => null},
  './compositions/MainVideo': {MainVideo: () => null},
  './data/narration_timeline.json': {},
});
const element = root.Root().props.children.find(c => c.props.id === 'AgentSkillsVideo');
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(cases.map(({sections, render_timing}) => ({
  duration: composition.getAgentSkillsDurationInFrames(sections, [], undefined, render_timing),
  metadata: element.props.calculateMetadata({props: {sections, render_timing, total_duration_seconds: 999}}).durationInFrames,
  legacy_duration: composition.getAgentSkillsDurationInFrames(sections),
  legacy_metadata: element.props.calculateMetadata({props: {sections, total_duration_seconds: 999}}).durationInFrames,
}))));
"""
        result = subprocess.run(["node", "-e", script], input=json.dumps(payload), cwd=REMOTION,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stderr)
        for timing, actual in zip(timings, json.loads(result.stdout)):
            expected = timing["total_duration_frames"]
            self.assertEqual(expected, actual["duration"])
            self.assertEqual(expected, actual["metadata"])
            self.assertEqual(expected + 75, actual["legacy_duration"])
            self.assertEqual(expected + 75, actual["legacy_metadata"])


class UploaderPrivacyTest(unittest.TestCase):
    def test_cli_default_is_private_but_explicit_operator_privacy_is_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "fixture.mp4"
            video.write_bytes(b"dry-run fixture only")
            for extra, expected in (([], "private"), (["--privacy-status", "unlisted"], "unlisted")):
                result = subprocess.run([
                    sys.executable, str(ROOT / "scripts/youtube-upload"), "--file", str(video),
                    "--title", "Fixture", "--dry-run", *extra,
                ], env={**os.environ, "YOUTUBE_UPLOAD_ALLOWED_DIRS": tmp}, check=True,
                    capture_output=True, text=True, timeout=10)
                self.assertEqual(expected, json.loads(result.stdout)["metadata"]["status"]["privacyStatus"])


if __name__ == "__main__":
    unittest.main()
