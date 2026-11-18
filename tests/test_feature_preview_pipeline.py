"""Opt-in lease showcase integration, using only a local, pinned candidate image.

From the repository root (IMAGE is an existing candidate image ID):

    podman run --rm --pull=never --network=none --http-proxy=false --read-only \
      --cap-drop=ALL --security-opt=no-new-privileges --user=1000:1000 \
      --tmpfs /tmp:rw,nosuid,nodev,size=256m,mode=1777 --workdir=/app \
      -e VIDEO_FACTORY_FEATURE_PREVIEW_TESTS=1 \
      -v "$PWD/video-factory/app/video_factory:/app/video_factory:ro" \
      -v "$PWD/video-factory/remotion/scripts:/app/remotion/scripts:ro" \
      -v "$PWD/tests/test_feature_preview_pipeline.py:/app/test_feature_preview_pipeline.py:ro" \
      "$IMAGE" /opt/venv/bin/python -m unittest -v test_feature_preview_pipeline

Real ASGI, pipeline, Shiki/ELK, captions, FFmpeg thumbnail and finalization.
The speech and browser-render boundaries supply synthetic media; no Chromium,
WebGL, visual playback, provider or delivery qualification is implied.
"""

import hashlib
import importlib
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch


PRESET = "lease-showcase-v1"
REQUEST = {
    "topic": "Offline feature fixture",
    "duration_minutes": 0,
    "target_duration_seconds": 60,
    "captions_enabled": True,
    "three_pilot_enabled": True,
    "visual_test_preset": PRESET,
    "draft": False,
    "background_music": False,
    "delivery_targets": [],
}
SCENES = {
    "request": {"cold-open-hook", "motion-request-flow"},
    "shiki": {"code-line-focus"},
    "elk": {"diagram-reveal-node"},
    "terminal": {"terminal-step"},
    "scale": {"motion-worker-scale"},
    "recovery": {"motion-failure-recovery"},
    "three": {"motion-three-architecture"},
}
TOKEN = "fixture-only-token"


@unittest.skipUnless(os.environ.get("VIDEO_FACTORY_FEATURE_PREVIEW_TESTS") == "1",
                     "opt-in: requires network-none candidate with locked SDKs, Node and FFmpeg")
class FeaturePreviewPipelineTest(unittest.TestCase):
    def setUp(self):
        self.assertEqual({"lo"}, {name for _, name in socket.if_nameindex()}, "use --network=none")
        self.data_dir = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="feature-preview-")))
        self.enterContext(patch.dict(os.environ, {"VIDEO_FACTORY_DATA_DIR": str(self.data_dir)}))
        self.server = importlib.import_module("video_factory.server")
        self.enterContext(patch.multiple(
            self.server, DATA_DIR=self.data_dir, N8N_BRIDGE_TOKEN=TOKEN,
            OPENROUTER_API_KEY="fixture-only-provider-key", JOB_API_KEYS={},
            MIN_FREE_BYTES=0, _rate_limit_store={},
        ))
        for name in ("ensure_worker_thread", "stop_worker_thread"):
            self.enterContext(patch.object(self.server, name))
        from fastapi.testclient import TestClient
        self.client = self.enterContext(TestClient(self.server.app))
        self.headers = {"X-N8N-Bridge-Token": TOKEN}

    def post(self, **changes):
        return self.client.post("/generate", json={**REQUEST, **changes}, headers=self.headers)

    def test_preset_requires_sixty_seconds_and_literal_true_flags(self):
        for changes in (
            {"target_duration_seconds": 0}, {"target_duration_seconds": 61},
            {"captions_enabled": False}, {"captions_enabled": "true"},
            {"three_pilot_enabled": False}, {"three_pilot_enabled": "true"},
            {"visual_test_preset": "unknown"}, {"draft": True},
            {"background_music": True}, {"render_drawio_diagrams": True}, {"delivery_targets": ["youtube"]},
        ):
            with self.subTest(changes=changes):
                self.server._rate_limit_store.clear()
                self.assertEqual(422, self.post(**changes).status_code)
        self.assertEqual([], list(self.data_dir.glob("job_*")))

    def test_cached_free_showcase_plan_and_synthetic_media_finalize(self):
        from video_factory.providers.tts import speech_result
        from video_factory.stages.feature_showcase import build_showcase_script
        from video_factory.stages.terminal_capture import validate_terminal_recording

        submitted = self.post()
        self.assertEqual(200, submitted.status_code, submitted.text)
        job_id = submitted.json()["job_id"]
        job_dir = self.data_dir / job_id

        def read_json(name):
            return json.loads((job_dir / name).read_text(encoding="utf-8"))

        request = read_json("request.json")
        for key in ("visual_test_preset", "target_duration_seconds", "captions_enabled", "three_pilot_enabled"):
            self.assertEqual(REQUEST[key], request[key])
        self.assertFalse((job_dir / "script.json").exists())

        # Reuse the installed Node tools without writing generated assets into the image.
        # No browser manifest here: production thumbnail logic takes the FFmpeg fallback.
        remotion = self.data_dir / "remotion"
        remotion.mkdir()
        for name in ("node_modules", "scripts"):
            (remotion / name).symlink_to(Path("/app/remotion") / name, target_is_directory=True)

        def ffmpeg(*args):
            subprocess.run(["ffmpeg", "-v", "error", "-y", *args],
                           check=True, capture_output=True, timeout=30)

        def local_speech(text, audio_path, _api_key, *, speed, **_kwargs):
            ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=7",
                   "-c:a", "libmp3lame", str(audio_path))
            return speech_result(text, audio_path, provider="fixture", model="sine-wave", voice="440hz",
                                 settings={"response_format": "mp3", "speed": speed})

        def local_render(cmd, stage, *, cwd):
            self.assertEqual(("render", remotion), (stage, cwd))
            self.assertEqual(str(job_dir / "props.json"), cmd[cmd.index("--props") + 1])
            timeline = read_json("timeline.json")
            self.assertEqual(timeline["render_frame_range"], cmd[cmd.index("--frames") + 1])
            duration = timeline["total_duration_seconds"]
            ffmpeg("-f", "lavfi", "-i", f"color=c=blue:s=320x180:r=30:d={duration}",
                   "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={duration}",
                   "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                   "-c:a", "aac", str(job_dir / "output.mp4"))
            self.assertEqual(409, self.client.get(f"/download/{job_id}", headers=self.headers).status_code)

        def local_pilot(output_path, props_path, timeline, composition, **options):
            from video_factory.stages.pilot_render import plan_pilot_ranges
            plan = plan_pilot_ranges(timeline, composition, enabled=options["enabled"], gl_mode=options["gl_mode"])
            pilot, = [span for span in plan if span.gl_mode == "swangle"]
            self.assertEqual((timeline["sections"][-1]["start_frame"], timeline["sections"][-1]["end_frame"]),
                             (pilot.start, pilot.end))
            cmd = options["build_render_command"](output_path, props_path, timeline["render_frame_range"])
            local_render(cmd, "render", cwd=remotion)
            return True

        blocked = [
            self.enterContext(patch.object(self.server, name, side_effect=AssertionError(f"forbidden: {name}")))
            for name in ("gather_research", "generate_video_blueprint", "get_script_candidates",
                         "make_openrouter_client", "_llm_seo_overrides", "generate_drawio_assets")
        ]
        # Plain functions keep the production verifier's synthetic-fixture bypass off.
        with patch.multiple(self.server, REMOTION_DIR=remotion, RENDER_SCALE=str(1 / 6),
                            RESEARCH_ENABLED=True, LLM_SEO_ENABLED=True, SEMANTIC_CRITIC_ENABLED=False,
                            SUBTITLE_GENERATION=True, THUMBNAIL_GENERATION=True,
                             synthesize_speech=local_speech, render_pilot_ranges=local_pilot, run_command=local_render), \
             patch.object(self.server, "export_youtube_deliverable", return_value=False):
            topic, minutes = self.server.load_queued_job_request(job_dir)
            self.server.run_pipeline(job_id, job_dir, topic, minutes, self.server.resolve_worker_api_key(job_id))
        for provider in blocked:
            provider.assert_not_called()

        response = self.client.get(submitted.json()["status_endpoint"], headers=self.headers)
        self.assertEqual(200, response.status_code, response.text)
        status = response.json()
        self.assertEqual(("completed", "finalize"), (status["status"], status["stage"]), status)
        self.assertEqual(60, status["requested_duration_seconds"])
        self.assertEqual("prepared", status["showcase_inputs_status"])
        self.assertTrue(all(read_json("showcase_coverage.json")["prepared"].values()))
        self.assertFalse(status["upload_eligible"])
        self.assertEqual(build_showcase_script(), read_json("script.json"))

        props = read_json("props.json")
        sections = {section["id"]: section for section in props["sections"]}
        self.assertEqual(list(SCENES), [section["id"] for section in props["sections"]])
        for section_id, expected in SCENES.items():
            with self.subTest(section_id=section_id):
                self.assertEqual(expected, {beat["scene"] for beat in sections[section_id]["beats"]})
        self.assertIs(sections["three"]["three_pilot_enabled"], True)
        for key in ("code_token_warnings", "diagram_layout_warnings", "terminal_recording_warnings"):
            self.assertFalse(props.get(key), props.get(key))

        code = sections["shiki"]
        self.assertEqual("shiki", code["code_tokens"]["engine"])
        self.assertEqual(code["code"], "\n".join("".join(token["c"] for token in line)
                                               for line in code["code_tokens"]["lines"]))
        graph = sections["elk"]
        self.assertEqual(("animated_graph", "elkjs"), (graph["diagram_mode"], graph["diagram_layout"]["engine"]))
        self.assertEqual(["queue", "worker", "lease"], [node["id"] for node in graph["diagram_layout"]["nodes"]])
        terminal = validate_terminal_recording(sections["terminal"]["terminal_recording"])
        self.assertEqual(["vf-lease-verify-v1"], [step["fixture_id"] for step in terminal["steps"]])
        self.assertIn("stale_reclaim=refused", terminal["steps"][0]["output_lines"])

        self.assertIs(props["captions_enabled"], True)
        self.assertEqual("estimated", props["caption_timing_mode"])
        cues = props["caption_cues"]
        self.assertTrue(cues)
        self.assertEqual({"estimated"}, {cue["timing"] for cue in cues})
        self.assertEqual(cues, read_json("subtitles.json")["cues"])
        self.assertIn(cues[0]["text"], (job_dir / "subtitles.srt").read_text(encoding="utf-8"))

        self.assertTrue(status["media_verified"])
        verification = read_json("media_verification.json")
        self.assertIs(verification["full_decode"], True)
        for endpoint, name, expected_sha in (
            (status["download_endpoint"], "output.mp4", verification["sha256"]),
            (f"/thumbnail/{job_id}", "thumbnail.png", status["thumbnail_sha256"]),
        ):
            with self.subTest(artifact=name):
                self.assertEqual(401, self.client.get(endpoint).status_code)
                fetched = self.client.get(endpoint, headers=self.headers)
                self.assertEqual(200, fetched.status_code)
                self.assertEqual((job_dir / name).read_bytes(), fetched.content)
                self.assertEqual(expected_sha, hashlib.sha256(fetched.content).hexdigest())
