"""Tests for the 2026-06-11 review hardening round: subprocess timeouts,
download gating, background_music persistence, field bounds, diagram cache
restore, and import-helper sanitization."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module  # noqa: E402


def make_request(**overrides):
    base = dict(
        topic="Test topic",
        duration_minutes=2,
        openai_api_key=None,
        telegram_chat_id="",
        request_channel="api",
        requested_by="tester",
        delivery_targets=None,
        render_drawio_diagrams=False,
        draft=True,
        audience=None,
        key_points=None,
        tone=None,
        background_music=False,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


class SubprocessTimeoutTest(unittest.TestCase):
    def test_timeout_kills_process_group_and_returns_rc_124(self):
        server = load_server_module()
        started = time.monotonic()
        result = server.run_subprocess(["bash", "-c", "sleep 30 & sleep 30"], 1)
        elapsed = time.monotonic() - started

        self.assertEqual(server.SUBPROCESS_TIMEOUT_RC, result.returncode)
        self.assertIn("timed out", result.stderr)
        self.assertLess(elapsed, 10, "timeout must not wait for the full sleep")

    def test_successful_command_passes_through(self):
        server = load_server_module()
        result = server.run_subprocess(["bash", "-c", "echo hello"], 10)
        self.assertEqual(0, result.returncode)
        self.assertEqual("hello", result.stdout.strip())

    def test_run_command_defaults_render_stage_to_render_timeout(self):
        server = load_server_module()
        self.assertGreaterEqual(server.RENDER_TIMEOUT_SECONDS, 3600, "long renders are normal; keep headroom")
        self.assertGreater(server.FFMPEG_TIMEOUT_SECONDS, server.FFPROBE_TIMEOUT_SECONDS)


class RequestMetadataTest(unittest.TestCase):
    def test_background_music_is_persisted_through_write_request_metadata(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            req = make_request(background_music=True)
            server.write_request_metadata(job_dir, "job_music", req, "Test topic", 2)
            request = json.loads((job_dir / "request.json").read_text(encoding="utf-8"))
            self.assertIs(True, request["background_music"])
            self.assertTrue(server.should_mix_background_music(job_dir))

    def test_creative_brief_fields_are_clamped(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            req = make_request(
                audience="x" * 10_000,
                tone="y" * 10_000,
                key_points=["z" * 10_000, "short point"],
            )
            server.write_request_metadata(job_dir, "job_clamp", req, "Test topic", 2)
            request = json.loads((job_dir / "request.json").read_text(encoding="utf-8"))
            self.assertEqual(server.MAX_BRIEF_FIELD_CHARS, len(request["audience"]))
            self.assertEqual(server.MAX_BRIEF_FIELD_CHARS, len(request["tone"]))
            self.assertEqual(server.MAX_KEY_POINT_CHARS, len(request["key_points"][0]))
            self.assertEqual("short point", request["key_points"][1])


class DownloadGatingTest(unittest.TestCase):
    def _write_status(self, job_dir: Path, status: str) -> None:
        (job_dir / "status.json").write_text(json.dumps({"status": status}), encoding="utf-8")

    def test_incomplete_job_download_is_rejected(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            self._write_status(job_dir, "running")
            (job_dir / "output.mp4").write_bytes(b"partial")
            with self.assertRaises(Exception) as ctx:
                server._require_completed_status(job_dir, "job_x")
            self.assertEqual(409, getattr(ctx.exception, "status_code", None))

    def test_missing_job_is_404(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(Exception) as ctx:
                server._require_completed_status(Path(tmpdir), "job_x")
            self.assertEqual(404, getattr(ctx.exception, "status_code", None))

    def test_completed_job_passes(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            job_dir = Path(tmpdir)
            self._write_status(job_dir, "completed")
            status = server._require_completed_status(job_dir, "job_x")
            self.assertEqual("completed", status["status"])


class DiagramCacheRestoreTest(unittest.TestCase):
    def test_restores_missing_public_assets_from_job_dir(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            server.REMOTION_DIR = tmp / "remotion"
            job_dir = tmp / "job_a"
            (job_dir / "diagrams").mkdir(parents=True)
            (job_dir / "diagrams" / "section-01-intro.svg").write_text("<svg/>", encoding="utf-8")

            assets = {"s1": "generated/job_a/diagrams/section-01-intro.svg"}
            self.assertTrue(server.restore_cached_diagram_assets(job_dir, assets))
            self.assertTrue((server.REMOTION_DIR / "public" / "generated/job_a/diagrams/section-01-intro.svg").exists())

    def test_returns_false_when_source_is_gone(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            server.REMOTION_DIR = tmp / "remotion"
            job_dir = tmp / "job_b"
            job_dir.mkdir()
            assets = {"s1": "generated/job_b/diagrams/missing.svg"}
            self.assertFalse(server.restore_cached_diagram_assets(job_dir, assets))

    def test_rejects_unsafe_cached_paths(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            server.REMOTION_DIR = tmp / "remotion"
            job_dir = tmp / "job_c"
            job_dir.mkdir()
            for bad in ("/etc/passwd", "../escape.svg", ""):
                self.assertFalse(server.restore_cached_diagram_assets(job_dir, {"s1": bad}))


class WorkerHealthTest(unittest.TestCase):
    def test_health_reports_worker_liveness(self):
        import asyncio

        server = load_server_module()
        payload = asyncio.run(server.health())
        self.assertEqual("ok", payload["status"])
        self.assertIn("worker_alive", payload)


class ImportHelperSanitizationTest(unittest.TestCase):
    HELPER = ROOT / "scripts" / "import_video_factory_workflow.py"
    TEMPLATE = ROOT / "workflows" / "video-factory-run-and-preview.json"

    def _run(self, *args, token="test-token"):
        env = {**os.environ, "N8N_BRIDGE_TOKEN": token}
        return subprocess.run(
            [sys.executable, str(self.HELPER), *args],
            capture_output=True,
            text=True,
            env=env,
        )

    def test_renders_api_safe_payload_outside_repo(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "rendered.json"
            result = self._run(str(self.TEMPLATE), str(out_path))
            self.assertEqual(0, result.returncode, result.stderr)
            rendered = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual({"name", "nodes", "connections", "settings"}, set(rendered))
            self.assertNotIn("__N8N_BRIDGE_TOKEN__", out_path.read_text(encoding="utf-8"))

    def test_refuses_output_inside_repo(self):
        result = self._run(str(self.TEMPLATE), str(ROOT / "rendered-should-not-exist.json"))
        self.assertEqual(7, result.returncode)
        self.assertFalse((ROOT / "rendered-should-not-exist.json").exists())

    def test_requires_token(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "rendered.json"
            result = self._run(str(self.TEMPLATE), str(out_path), token="")
            self.assertEqual(3, result.returncode)


class DeployScriptGuardTest(unittest.TestCase):
    SCRIPT = ROOT / "scripts" / "deploy_video_factory_overrides.sh"

    def test_script_syntax_is_valid(self):
        result = subprocess.run(["bash", "-n", str(self.SCRIPT)], capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_script_guards_in_flight_jobs_and_release_integrity(self):
        source = self.SCRIPT.read_text(encoding="utf-8")
        self.assertIn("in-flight", source)
        self.assertIn("FORCE", source)
        self.assertIn('"${TOOL}" verify', source)
        self.assertIn("typecheck", source)


class SystemdOrderingTest(unittest.TestCase):
    def test_video_factory_requires_secrets_and_network_online(self):
        unit = (ROOT / "systemd" / "video-factory.service").read_text(encoding="utf-8")
        self.assertIn("Requires=video-factory-secrets.service", unit)
        self.assertIn("After=network-online.target", unit)
        self.assertIn("ExecStartPre=/usr/bin/test -r /run/video-factory/video-factory.env", unit)

    def test_secrets_unit_waits_for_network_online(self):
        unit = (ROOT / "systemd" / "video-factory-secrets.service").read_text(encoding="utf-8")
        self.assertIn("After=network-online.target", unit)


if __name__ == "__main__":
    unittest.main()
