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

    def test_unreadable_older_job_does_not_stall_the_queue(self):
        import asyncio

        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmp:
            server.DATA_DIR = Path(tmp)
            bad, queued = Path(tmp) / "job_0000000a", Path(tmp) / "job_0000000b"
            bad.mkdir()
            queued.mkdir()
            (bad / "status.json").write_bytes(b'{"status": "\xff\xfe"}')
            (queued / "status.json").write_text('{"status": "queued"}')
            os.utime(bad, (1, 1))
            self.assertEqual(queued, server.next_queued_job())
            self.assertEqual(b'{"status": "\xff\xfe"}', (bad / "status.json").read_bytes())
            scan = asyncio.run(server.health())["queue_scan"]
            self.assertEqual(1, scan["unreadable_jobs"])
            self.assertIsNotNone(scan["last_ok_age_seconds"])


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

    def test_script_covers_studio_and_kokoro_services(self):
        source = self.SCRIPT.read_text(encoding="utf-8")
        self.assertIn("video-factory-studio", source)
        self.assertIn("kokoro-tts", source)
        self.assertIn("STUDIO_HEALTH", source)
        self.assertIn("KOKORO_HEALTH", source)
        self.assertIn('"${restart_units[@]}"', source)

    def _prepare_isolated_env(self, root: Path, *, studio_fail_when_current_is: str = "", factory_dead_when_current_is: str = ""):
        data = root / "data"
        data.mkdir()
        systemd_dir = root / "systemd"
        systemd_dir.mkdir()
        for unit in ("video-factory.service", "n8n-bridge.service", "video-factory-studio.service", "kokoro-tts.service"):
            (systemd_dir / unit).write_text(f"[Unit]\nDescription={unit}\n", encoding="utf-8")
        bin_links = root / "usr_local_bin"
        bin_links.mkdir()
        commands = root / "bin"
        commands.mkdir()
        calls_log = root / "calls.log"
        scripts = {
            "id": "#!/bin/sh\necho 0\n",
            "sleep": "#!/bin/sh\nexit 0\n",
            "podman": "#!/bin/sh\n[ \"$1 $2\" = 'image exists' ] || exit 99\nexit 0\n",
            "runuser": '#!/bin/sh\nwhile [ "$1" != "--" ]; do shift; done\nshift\nexec "$@"\n',
            "systemctl": f"""#!/bin/sh
if [ "$1" = "show" ]; then
  echo '/app/video_factory:ro'
  exit 0
fi
if [ "$1" = "is-active" ]; then
  exit 0
fi
printf 'systemctl %s\\n' "$*" >> "{calls_log}"
exit 0
""",
            "curl": f"""#!/bin/sh
url=""
for arg in "$@"; do url="$arg"; done
printf 'curl %s\\n' "$url" >> "{calls_log}"
if [ "$url" = "http://127.0.0.1:50090/health" ]; then
  cur="$(readlink -f "{root}/current" || true)"
  if [ -n "{factory_dead_when_current_is}" ] && [ "$cur" = "{factory_dead_when_current_is}" ]; then
    printf '%s\\n' '{{"status":"ok","worker_alive":false,"drain_supported":true,"draining":true}}'
    exit 0
  fi
  printf '%s\\n' '{{"status":"ok","worker_alive":true,"drain_supported":true}}'
  exit 0
fi
if [ -n "{studio_fail_when_current_is}" ] && [ "$url" = "http://127.0.0.1:50094/health" ]; then
  cur="$(readlink -f "{root}/current" || true)"
  if [ "$cur" = "{studio_fail_when_current_is}" ]; then
    exit 22
  fi
fi
printf '%s\\n' '{{"ok":true}}'
exit 0
""",
        }
        for name, body in scripts.items():
            path = commands / name
            path.write_text(body, encoding="utf-8")
            path.chmod(0o700)
        source = self.SCRIPT.read_text(encoding="utf-8")
        source = source.replace('REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"', f'REPO_ROOT="{ROOT}"')
        source = source.replace('DATA_DIR="/home/user3/n8n_srv/video-factory/data"', f'DATA_DIR="{data}"')
        source = source.replace("/etc/systemd/system", str(systemd_dir))
        source = source.replace("/usr/local/bin", str(bin_links))
        deploy_copy = root / "deploy.sh"
        deploy_copy.write_text(source, encoding="utf-8")
        return deploy_copy, data, calls_log

    @staticmethod
    def _chmod_writable_tree(path: Path):
        if not path.exists():
            return
        for item in sorted(path.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if item.is_dir():
                item.chmod(0o755)
            elif item.is_file() and not item.is_symlink():
                item.chmod(0o644)
        if path.is_dir():
            path.chmod(0o755)

    def test_isolated_activation_restarts_studio_and_skips_unchanged_kokoro(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from video_factory_release import select_release, stage_release

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            try:
                rel_a = stage_release(ROOT, root / "releases", "sha256:" + "a" * 64)
                rel_b = stage_release(ROOT, root / "releases", "sha256:" + "b" * 64)
                select_release(root, rel_a)
                deploy_copy, data, calls_log = self._prepare_isolated_env(root)
                env = {
                    **os.environ,
                    "PATH": str(root / "bin") + ":" + os.environ["PATH"],
                    "RELEASE": str(rel_b),
                    "RELEASE_ROOT": str(root),
                    "ROLLBACK": "0",
                    "SKIP_TYPECHECK": "1",
                    "FORCE": "0",
                    "BOOTSTRAP_DRAIN": "0",
                }
                result = subprocess.run(["bash", str(deploy_copy)], capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual(rel_b.resolve(), (root / "current").resolve())
                self.assertEqual(rel_a.resolve(), (root / "previous").resolve())
                self.assertFalse((data / ".draining").exists())
                calls = calls_log.read_text(encoding="utf-8")
                self.assertIn("systemctl restart video-factory.service n8n-bridge.service video-factory-studio.service", calls)
                self.assertNotIn("kokoro-tts.service", calls)
                self.assertIn("curl http://127.0.0.1:50094/health", calls)
                self.assertNotIn("curl http://127.0.0.1:50093/health", calls)
                backups = list((root / "backups").iterdir())
                self.assertEqual(1, len(backups))
                self.assertTrue((backups[0] / "units" / "video-factory-studio.service").is_file())
                self.assertTrue((backups[0] / "units" / "kokoro-tts.service").is_file())
            finally:
                self._chmod_writable_tree(root / "releases")

    def test_isolated_kokoro_change_restarts_kokoro_and_rolls_back_studio(self):
        import shutil
        sys.path.insert(0, str(ROOT / "scripts"))
        from video_factory_release import digest, select_release, sha256, stage_release, verify_release

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            try:
                rel_a = stage_release(ROOT, root / "releases", "sha256:" + "a" * 64)
                staged_copy = root / "staged_b"
                shutil.copytree(rel_a, staged_copy)
                self._chmod_writable_tree(staged_copy)
                kokoro_helper = staged_copy / "helpers" / "kokoro_tts_service.py"
                kokoro_helper.write_text(kokoro_helper.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
                (staged_copy / "manifest.json").unlink()
                files = {str(p.relative_to(staged_copy)): sha256(p) for p in staged_copy.rglob("*") if p.is_file()}
                source_hash = digest(files)
                manifest = {
                    "schema_version": 1,
                    "source_hash": source_hash,
                    "image": "sha256:" + "a" * 64,
                    "files": files,
                    "dependency_hashes": {name: files[name] for name in ("requirements.lock", "remotion/package-lock.json")},
                }
                (staged_copy / "manifest.json").write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
                rel_b = root / "releases" / source_hash[:24]
                staged_copy.rename(rel_b)
                verify_release(rel_b)

                select_release(root, rel_a)
                deploy_copy, data, calls_log = self._prepare_isolated_env(root, studio_fail_when_current_is=str(rel_b.resolve()))
                env = {
                    **os.environ,
                    "PATH": str(root / "bin") + ":" + os.environ["PATH"],
                    "RELEASE": str(rel_b),
                    "RELEASE_ROOT": str(root),
                    "ROLLBACK": "0",
                    "SKIP_TYPECHECK": "1",
                    "FORCE": "0",
                    "BOOTSTRAP_DRAIN": "0",
                }
                result = subprocess.run(["bash", str(deploy_copy)], capture_output=True, text=True, env=env, timeout=20)
                self.assertNotEqual(0, result.returncode)
                self.assertEqual(rel_a.resolve(), (root / "current").resolve())
                self.assertFalse((data / ".draining").exists())
                calls = calls_log.read_text(encoding="utf-8").splitlines()
                restart_lines = [line for line in calls if line.startswith("systemctl restart ")]
                self.assertEqual(2, len(restart_lines), calls)
                for line in restart_lines:
                    self.assertEqual(
                        "systemctl restart video-factory.service n8n-bridge.service video-factory-studio.service kokoro-tts.service",
                        line,
                    )
                self.assertIn("curl http://127.0.0.1:50093/health", calls)
                self.assertIn("curl http://127.0.0.1:50094/health", calls)
            finally:
                self._chmod_writable_tree(root / "releases")

    def test_isolated_activation_rolls_back_when_the_worker_is_dead(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from video_factory_release import select_release, stage_release

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            try:
                rel_a = stage_release(ROOT, root / "releases", "sha256:" + "a" * 64)
                rel_b = stage_release(ROOT, root / "releases", "sha256:" + "b" * 64)
                select_release(root, rel_a)
                deploy_copy, data, _ = self._prepare_isolated_env(root, factory_dead_when_current_is=str(rel_b.resolve()))
                env = {**os.environ, "PATH": str(root / "bin") + ":" + os.environ["PATH"], "RELEASE": str(rel_b),
                       "RELEASE_ROOT": str(root), "ROLLBACK": "0", "SKIP_TYPECHECK": "1", "FORCE": "0", "BOOTSTRAP_DRAIN": "0"}
                result = subprocess.run(["bash", str(deploy_copy)], capture_output=True, text=True, env=env, timeout=20)
                self.assertNotEqual(0, result.returncode)
                self.assertEqual(rel_a.resolve(), (root / "current").resolve())
                self.assertFalse((data / ".draining").exists())
            finally:
                self._chmod_writable_tree(root / "releases")


class HostServerTimeoutTest(unittest.TestCase):
    def test_a_client_that_never_sends_headers_is_dropped(self):
        import importlib.util
        import socket
        from http.server import ThreadingHTTPServer

        spec = importlib.util.spec_from_file_location("bridge_timeout_probe", ROOT / "scripts" / "n8n_bridge.py")
        bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge)
        self.assertEqual(30, bridge.Handler.timeout)
        handler = type("FastTimeout", (bridge.Handler,), {"timeout": 0.3})
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(server.server_close)
        threading_ = __import__("threading")
        threading_.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        with socket.create_connection(server.server_address, timeout=5) as client:
            client.sendall(b"GET /health HTTP/1.1\r\n")  # Headers never finish.
            self.assertEqual(b"", client.recv(1024))  # The server hung up instead of waiting forever.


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
