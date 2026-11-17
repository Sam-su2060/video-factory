"""C4 (thumbnail colon fix & ThumbnailStill coercion) and E5 (credential-free subprocess env) tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from test_video_style_server import load_server_module


class ThumbnailAndIsolationTest(unittest.TestCase):
    def setUp(self) -> None:
        Path("/tmp/opencode").mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp/opencode")
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_sanitized_subprocess_env_strips_secrets_and_tokens(self) -> None:
        server = load_server_module()
        polluted = {
            "PATH": "/usr/local/bin:/usr/bin",
            "HOME": "/home/worker",
            "LANG": "C.UTF-8",
            "REMOTION_CACHE_DIR": "/tmp/remotion",
            "OPENAI_API_KEY": "sk-secret-openai",
            "OPENROUTER_API_KEY": "sk-or-secret",
            "ELEVENLABS_API_KEY": "el-secret",
            "YOUTUBE_CLIENT_SECRET": "yt-secret",
            "BWS_ACCESS_TOKEN": "bws-secret",
            "VIDEO_FACTORY_API_TOKEN": "vf-secret",
            "N8N_API_KEY": "n8n-secret",
            "HTTP_PROXY": "http://proxy.internal:8080",
            "REMOTION_AUTH_TOKEN": "should-be-stripped",
        }
        cleaned = server.sanitized_subprocess_env(polluted)
        self.assertEqual("/usr/local/bin:/usr/bin", cleaned["PATH"])
        self.assertEqual("/home/worker", cleaned["HOME"])
        self.assertEqual("C.UTF-8", cleaned["LANG"])
        self.assertEqual("/tmp/remotion", cleaned["REMOTION_CACHE_DIR"])
        for secret_key in (
            "OPENAI_API_KEY",
            "OPENROUTER_API_KEY",
            "ELEVENLABS_API_KEY",
            "YOUTUBE_CLIENT_SECRET",
            "BWS_ACCESS_TOKEN",
            "VIDEO_FACTORY_API_TOKEN",
            "N8N_API_KEY",
            "HTTP_PROXY",
            "REMOTION_AUTH_TOKEN",
        ):
            self.assertNotIn(secret_key, cleaned)

        # Actual run_subprocess strips parent env secrets when env=None.
        with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-leaked-in-parent", "BWS_ACCESS_TOKEN": "bws-leaked"}):
            res = server.run_subprocess(
                [sys.executable, "-c", "import os; print('OPENAI' in os.environ or 'OPENAI_API_KEY' in os.environ or 'BWS_ACCESS_TOKEN' in os.environ)"],
                timeout_secs=10,
            )
            self.assertEqual(0, res.returncode, res.stderr)
            self.assertEqual("False", res.stdout.strip())

    def test_coerce_thumbnail_props_respects_16x3_and_32x2_ascii_bounds(self) -> None:
        server = load_server_module()
        props = server.coerce_thumbnail_props(
            "Kubernetes: Production Operators & SuperLongWordExceedingLimit Overview 🚀",
            "Practical Guide: Pod Recovery & Queue Scaling Beyond Expectations Today",
        )
        self.assertTrue(props["title"].isascii())
        self.assertTrue(props["subtitle"].isascii())
        self.assertLessEqual(len(props["title"]), 48)
        self.assertLessEqual(len(props["subtitle"]), 64)
        self.assertTrue(all(len(w) <= 16 for w in props["title"].split()))
        self.assertTrue(all(len(w) <= 32 for w in props["subtitle"].split()))

        # Cross-check against real attachments.validate_thumbnail_props.
        sys.path.insert(0, str(ROOT / "video-factory/app"))
        from video_factory.stages.attachments import validate_thumbnail_props
        validated = validate_thumbnail_props(props)
        self.assertEqual(props, validated)

    def test_generate_thumbnail_uses_textfile_so_colons_do_not_break_ffmpeg(self) -> None:
        server = load_server_module()
        job_dir = self.root / "job_thumb01"
        job_dir.mkdir(parents=True, exist_ok=True)
        mp4 = job_dir / "output.mp4"
        mp4.write_bytes(b"fake-mp4")

        seen_cmds = []

        def fake_sub(cmd, timeout_secs, **kwargs):
            seen_cmds.append(list(cmd))
            if cmd[0] == "ffprobe":
                return subprocess.CompletedProcess(cmd, 0, "10.0\n", "")
            if cmd[0] == "ffmpeg":
                out_path = Path(cmd[-1])
                out_path.write_bytes(b"\x89PNG\r\n\x1a\nthumbnail")
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return subprocess.CompletedProcess(cmd, 1, "", "")

        with patch.object(server, "THUMBNAIL_GENERATION", True), patch.object(server, "run_subprocess", side_effect=fake_sub):
            thumb = server.generate_thumbnail(
                job_dir,
                mp4,
                "Kubernetes: Failure Recovery",
                "Step 1: Isolate & Retry",
            )

        self.assertIsNotNone(thumb)
        self.assertTrue((job_dir / "thumbnail_props.json").exists())
        draw_cmd = seen_cmds[-1]
        self.assertEqual("ffmpeg", draw_cmd[0])
        vf_arg = draw_cmd[draw_cmd.index("-vf") + 1]
        self.assertIn("textfile=", vf_arg)
        self.assertNotIn("text='Kubernetes: Failure Recovery'", vf_arg)
        # Temporary text files are cleaned up.
        self.assertFalse((job_dir / "thumb_title.txt").exists())
        self.assertFalse((job_dir / "thumb_sub.txt").exists())
        self.assertFalse((job_dir / "thumb_frame.png").exists())

    def test_compute_thumbnail_sha256_hashes_real_png_and_handles_missing(self) -> None:
        import hashlib

        server = load_server_module()
        self.assertIsNone(server.compute_thumbnail_sha256(None))
        missing = self.root / "missing.png"
        self.assertIsNone(server.compute_thumbnail_sha256(missing))

        thumb = self.root / "thumbnail.png"
        payload = b"\x89PNG\r\n\x1a\nthumbnail-bytes"
        thumb.write_bytes(payload)
        self.assertEqual(
            hashlib.sha256(payload).hexdigest(),
            server.compute_thumbnail_sha256(thumb),
        )


if __name__ == "__main__":
    unittest.main()
