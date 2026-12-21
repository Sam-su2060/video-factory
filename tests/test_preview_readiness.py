"""Offline readiness boundary tests; never contact a service or inspect live jobs."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_preview_readiness as cli
from video_factory.state import digest, job_lock


class PreviewReadinessTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode")))
        self.data = self.root / "data"
        self.data.mkdir()
        self.release = self.make_release("fixture image")
        (self.root / "current").symlink_to(self.release)
        self.health = self.enterContext(patch.object(cli, "check_health", return_value="healthy"))

    def make_release(self, name):
        image = "sha256:" + hashlib.sha256(name.encode()).hexdigest()
        content = f"VIDEO_FACTORY_IMAGE={image}\n"
        files = {"runtime.env": hashlib.sha256(content.encode()).hexdigest()}
        source_hash = digest(files)
        release = self.root / "releases" / source_hash[:24]
        release.mkdir(parents=True)
        (release / "runtime.env").write_text(content)
        (release / "manifest.json").write_text(json.dumps(
            {"schema_version": 1, "files": files, "source_hash": source_hash, "image": image}))
        return release

    def job(self, name="job_00000001", status="completed", **extra):
        job = self.data / name
        job.mkdir()
        record = {"status": status, "completed_at": "2026-11-18T00:00:00+00:00", **extra}
        (job / "status.json").write_text(json.dumps(record))
        (job / "output.mp4").write_bytes(b"not a playable video")
        return job

    def inspect(self, expected=True, health=True):
        return cli.readiness(self.root, self.data, self.release.name if expected else None, health=health)

    def assert_blocked(self, **kwargs):
        result = self.inspect(**kwargs)
        self.assertFalse(result["preliminary_checks_passed"])
        return result

    def test_matching_verified_idle_health_pass_is_not_download_or_playback_proof(self):
        self.job(error="secret-token", output_path="/private/secret", topic="private title")
        result = self.inspect()
        self.assertTrue(result["preliminary_checks_passed"])
        self.assertEqual("job_00000001", result["latest_completed_artifact_job"])
        self.assertFalse(result["download_verified"])
        self.assertFalse(result["playback_verified"])
        self.assertFalse(result["running_release_verified"])
        self.assertFalse(result["upload_approved"])
        self.assertNotIn("secret", json.dumps(result))
        self.assertTrue(all(value is None or type(value) in (str, int, bool) for value in result.values()))

    def test_explicit_expected_and_health_required(self):
        self.assert_blocked(expected=False)
        result = self.assert_blocked(health=False)
        self.assertEqual("not_run", result["factory_health"])
        self.health.reset_mock()
        self.inspect(health=False)
        self.health.assert_not_called()
        self.health.return_value = "unknown"
        self.assert_blocked()

    def test_staged_release_mismatch_and_missing_expected_block(self):
        other = self.make_release("staged newer image")
        for expected in (other.name, "f" * 24):
            with self.subTest(expected=expected):
                result = cli.readiness(self.root, self.data, expected, health=True)
                self.assertFalse(result["release_match"])
                self.assertFalse(result["preliminary_checks_passed"])
                self.assertEqual(self.release.name, result["selected_release"])

    def test_missing_current_manifest_tampering_and_regular_pointer_block(self):
        (self.release / "runtime.env").write_text("changed")
        self.assert_blocked()
        (self.root / "current").unlink()
        self.assertEqual("missing", self.assert_blocked()["selected_release_status"])
        (self.root / "current").mkdir()
        self.assert_blocked()

    def test_current_outside_managed_releases_never_emits_path(self):
        (self.root / "current").unlink()
        (self.root / "current").symlink_to(self.data)
        result = self.assert_blocked()
        self.assertIsNone(result["selected_release"])
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_release_permission_denied_is_safe_and_blocked(self):
        with patch.object(cli, "verify_release", side_effect=PermissionError("secret path")):
            result = self.assert_blocked()
        self.assertEqual("unreadable", result["expected_release_status"])
        self.assertNotIn("secret", json.dumps(result))

    def test_all_active_and_unknown_lifecycles_block(self):
        job = self.job()
        for status in ("queued", "processing", "running", "future", None, {}, []):
            with self.subTest(status=status):
                (job / "status.json").write_text(json.dumps({"status": status}))
                result = self.assert_blocked()
                self.assertEqual("active" if status in ("queued", "processing", "running") else "unknown",
                                 result["jobs"])
        (job / "status.json").write_text('{"status": "failed"}')
        self.assertTrue(self.inspect()["preliminary_checks_passed"])

    def test_malformed_missing_oversized_and_deep_status_block(self):
        job = self.job()
        for raw in (b"[]", b"{bad", b"x" * (cli.MAX_JSON + 1), b"[" * 65 + b"]" * 65,
                    b"\xff", b'{"status": "completed", "status": null}'):
            with self.subTest(raw=raw[:30]):
                (job / "status.json").write_bytes(raw)
                self.assert_blocked()
        (job / "status.json").unlink()
        self.assert_blocked()

    def test_duplicate_lifecycle_keys_block_in_both_orderings(self):
        job = self.job()
        for raw in ('{"status":"running","status":"completed"}',
                    '{"status":"completed","status":"running"}',
                    '{"status":null,"status":"failed"}',
                    '{"status":"failed","status":null}',
                    '{"status":"completed","extra":{"a":1,"a":2}}'):
            with self.subTest(raw=raw):
                (job / "status.json").write_text(raw)
                self.assertEqual("unknown", self.assert_blocked()["jobs"])

    def test_duplicate_manifest_keys_cannot_pass_shared_verification(self):
        manifest = self.release / "manifest.json"
        original = manifest.read_text()
        for addition in ('"schema_version":1,', '"schema_version":99,'):
            with self.subTest(addition=addition):
                manifest.write_text("{" + addition + original[1:])
                self.assert_blocked()

    def test_permission_denied_status_and_directory_block_without_leaks(self):
        self.job()
        with patch.object(cli, "read_object", side_effect=PermissionError("secret")):
            result = self.assert_blocked()
            self.assertEqual("unknown", result["jobs"])
        with patch.object(cli.os, "scandir", side_effect=PermissionError("secret")):
            result = self.assert_blocked()
            self.assertEqual("unknown", result["jobs"])
        self.assertNotIn("secret", json.dumps(result))

    def test_missing_empty_and_symlink_data_roots(self):
        missing = self.root / "missing"
        for path in (missing, self.root / "alias"):
            if path.name == "alias":
                path.symlink_to(self.data)
            result = cli.readiness(self.root, path, self.release.name, health=True)
            self.assertFalse(result["preliminary_checks_passed"])
            self.assertEqual("unknown", result["jobs"])
        self.assertTrue(self.inspect()["preliminary_checks_passed"])

    def test_symlink_jobs_status_and_invalid_job_names_block(self):
        job = self.job()
        (job / "status.json").unlink()
        target = self.root / "private.json"
        target.write_text('{"status":"completed"}')
        (job / "status.json").symlink_to(target)
        self.assert_blocked()
        (job / "status.json").unlink()
        (job / "status.json").write_text('{"status":"failed"}')
        (self.data / "job_bad-secret-name").symlink_to(job)
        result = self.assert_blocked()
        self.assertNotIn("secret", json.dumps(result))

    def test_existing_busy_lease_blocks_and_no_lock_is_created_for_legacy(self):
        job = self.job(status="failed")
        self.inspect()
        self.assertFalse((self.data / ".locks").exists())
        with job_lock(job):
            self.assertEqual("unknown", self.assert_blocked()["jobs"])

    def test_drain_and_scan_limit_block(self):
        (self.data / ".draining").write_text("private owner")
        self.assertEqual("on", self.assert_blocked()["drain"])
        (self.data / ".draining").unlink()
        self.job()
        with patch.object(cli, "MAX_ENTRIES", 0):
            result = self.assert_blocked()
        self.assertEqual("unknown", result["jobs"])
        self.assertFalse(result["job_scan_complete"])
        self.assertEqual("partial", result["artifact_scan"])
        self.assertIsNone(result["latest_completed_artifact_job"])

    def test_latest_artifact_uses_completed_time_not_mtime_and_ignores_record_paths(self):
        first = self.job(completed_at="2026-11-18T01:00:00+00:00")
        self.job("job_00000002", completed_at="2026-11-18T00:00:00+00:00",
                 output_path="/secret/outside.mp4")
        os.utime(first / "status.json", (0, 0))
        result = self.inspect()
        self.assertEqual(first.name, result["latest_completed_artifact_job"])
        self.assertEqual(len(b"not a playable video"), result["latest_completed_artifact_bytes"])

    def test_partial_artifact_or_job_scan_cannot_claim_latest_known_artifact(self):
        self.job()
        other = self.job("job_00000002")
        for record in ({"status": "future"}, {"status": "completed", "completed_at": "invalid"}):
            with self.subTest(record=record):
                (other / "status.json").write_text(json.dumps(record))
                result = self.assert_blocked()
                self.assertEqual("partial", result["artifact_scan"])
                self.assertIsNone(result["latest_completed_artifact_job"])
                self.assertIsNone(result["latest_completed_artifact_bytes"])

    def test_unknown_expiry_metadata_cannot_imply_pass_or_latest(self):
        job = self.job()
        for expired in (None, "false", 0, [], {}):
            with self.subTest(expired=expired):
                (job / "status.json").write_text(json.dumps({
                    "status": "completed", "artifacts_expired": expired,
                    "completed_at": "2026-11-18T00:00:00+00:00"}))
                result = self.assert_blocked()
                self.assertEqual("partial", result["artifact_scan"])
                self.assertIsNone(result["latest_completed_artifact_job"])

    def test_artifact_missing_empty_symlink_expired_or_invalid_not_reported(self):
        job = self.job()
        artifact = job / "output.mp4"
        artifact.unlink()
        self.assertIsNone(self.inspect()["latest_completed_artifact_job"])
        artifact.touch()
        self.assertIsNone(self.inspect()["latest_completed_artifact_job"])
        artifact.unlink()
        artifact.symlink_to(self.release / "runtime.env")
        self.assertIsNone(self.inspect()["latest_completed_artifact_job"])
        artifact.unlink()
        artifact.write_bytes(b"data")
        record = {"status": "completed", "completed_at": "not a time"}
        (job / "status.json").write_text(json.dumps(record))
        self.assertIsNone(self.inspect()["latest_completed_artifact_job"])
        record.update(completed_at="2026-11-18T00:00:00+00:00", artifacts_expired=True)
        (job / "status.json").write_text(json.dumps(record))
        self.assertIsNone(self.inspect()["latest_completed_artifact_job"])

    def test_artifact_permission_denied_blocks_even_with_idle_status(self):
        job = self.job()
        original = cli.os.open

        def denied(path, *args, **kwargs):
            if Path(path) == job / "output.mp4":
                raise PermissionError("secret artifact")
            return original(path, *args, **kwargs)

        with patch.object(cli.os, "open", side_effect=denied):
            result = self.assert_blocked()
        self.assertEqual("idle", result["jobs"])
        self.assertEqual("partial", result["artifact_scan"])
        self.assertNotIn("secret", json.dumps(result))

    def test_cli_default_offline_and_snapshot_preserves_bytes_modes_and_mtimes(self):
        self.job()
        before = {str(p): (p.lstat().st_mode, p.lstat().st_mtime_ns,
                          p.read_bytes() if p.is_file() else None)
                  for p in self.root.rglob("*")}
        result = subprocess.run(
            [sys.executable, "-S", str(ROOT / "scripts/check_preview_readiness.py"),
             "--release-root", str(self.root), "--data-dir", str(self.data),
             "--expected-release", self.release.name],
            env={"PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=5)
        self.assertEqual(1, result.returncode, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual("not_run", summary["factory_health"])
        after = {str(p): (p.lstat().st_mode, p.lstat().st_mtime_ns,
                         p.read_bytes() if p.is_file() else None)
                 for p in self.root.rglob("*")}
        self.assertEqual(before, after)
        self.assertEqual("", result.stderr)

    def test_cli_return_codes_and_bad_expected_does_not_echo_input(self):
        for expected, code in ((self.release.name, 0), ("f" * 24, 1), ("private-secret", 1)):
            output = io.StringIO()
            with redirect_stdout(output):
                result = cli.main(["--release-root", str(self.root), "--data-dir", str(self.data),
                                   "--expected-release", expected, "--check-health"])
            self.assertEqual(code, result)
            self.assertNotIn("secret", output.getvalue())

    def test_default_storage_matches_service_and_wrapper_not_release_location(self):
        path = str(cli.DEFAULT_DATA_DIR)
        service = (ROOT / "systemd/video-factory.service").read_text()
        wrapper = (ROOT / "scripts/deploy_video_factory_overrides.sh").read_text()
        self.assertIn(f"-v {path}:/app/data:Z", service)
        self.assertIn(f'DATA_DIR="{path}"', wrapper)
        with patch.object(cli, "ROOT", self.root / "installed-release"), \
                patch.object(cli, "readiness", return_value={"preliminary_checks_passed": False}) as check, \
                redirect_stdout(io.StringIO()):
            self.assertEqual(1, cli.main([]))
        self.assertEqual(cli.DEFAULT_DATA_DIR, check.call_args.args[1])
        self.assertFalse(check.call_args.kwargs["health"])

    def test_cli_global_deadline_interrupts_manifest_and_lock_and_restores_alarm(self):
        self.job()
        args = ["--release-root", str(self.root), "--data-dir", str(self.data),
                "--expected-release", self.release.name, "--check-health"]
        handler = signal.getsignal(signal.SIGALRM)
        for target in ("verify_release", "job_lock"):
            with self.subTest(target=target), patch.object(cli, "DEADLINE_SECONDS", 0.03), \
                    patch.object(cli, target, side_effect=lambda *a, **k: signal.pause()):
                output = io.StringIO()
                start = time.monotonic()
                with redirect_stdout(output):
                    self.assertEqual(1, cli.main(args))
                self.assertLess(time.monotonic() - start, 1)
                self.assertEqual({"preliminary_checks_passed": False, "error": "deadline_exceeded"},
                                 json.loads(output.getvalue()))
                self.assertEqual(handler, signal.getsignal(signal.SIGALRM))
                self.assertEqual((0.0, 0.0), signal.getitimer(signal.ITIMER_REAL))

    def test_alarm_cleanup_also_on_success_and_unexpected_exception(self):
        handler = signal.getsignal(signal.SIGALRM)
        with redirect_stdout(io.StringIO()):
            cli.main(["--release-root", str(self.root), "--data-dir", str(self.data)])
        self.assertEqual(handler, signal.getsignal(signal.SIGALRM))
        self.assertEqual((0.0, 0.0), signal.getitimer(signal.ITIMER_REAL))
        with patch.object(cli, "readiness", side_effect=RuntimeError("fixture")), \
                self.assertRaises(RuntimeError):
            cli.main([])
        self.assertEqual(handler, signal.getsignal(signal.SIGALRM))
        self.assertEqual((0.0, 0.0), signal.getitimer(signal.ITIMER_REAL))


class HealthTest(unittest.TestCase):
    def test_duplicate_health_keys_rejected_in_both_orderings(self):
        for raw in (b'{"ok":false,"ok":true}', b'{"ok":true,"ok":false}'):
            with self.subTest(raw=raw), patch.object(cli.http.client, "HTTPConnection") as factory:
                response = factory.return_value.getresponse.return_value
                response.status, response.read.return_value = 200, raw
                self.assertEqual("unknown", cli.check_health("bridge"))

    def test_single_cli_deadline_interrupts_slow_trickle_body_without_live_network(self):
        healthy = {"release_match": True, "jobs": "idle", "drain": "off", "artifact_scan": "complete"}
        handler = signal.getsignal(signal.SIGALRM)
        with patch.object(cli, "inspect_releases", return_value=healthy), \
                patch.object(cli, "inspect_jobs", return_value={}), \
                patch.object(cli, "DEADLINE_SECONDS", 0.03), \
                patch.object(cli.http.client, "HTTPConnection") as factory:
            response = factory.return_value.getresponse.return_value
            response.status = 200

            def trickle(size):
                # Models a read that keeps receiving bytes within each socket
                # timeout. The single CLI timer, not a socket timeout, ends it.
                while True:
                    signal.pause()

            response.read.side_effect = trickle
            output = io.StringIO()
            start = time.monotonic()
            with redirect_stdout(output):
                self.assertEqual(1, cli.main(["--check-health"]))
            self.assertLess(time.monotonic() - start, 1)
            self.assertEqual("deadline_exceeded", json.loads(output.getvalue())["error"])
            factory.return_value.close.assert_called_once()
        self.assertEqual(handler, signal.getsignal(signal.SIGALRM))
        self.assertEqual((0.0, 0.0), signal.getitimer(signal.ITIMER_REAL))

    def test_health_uses_only_fixed_gets_and_drops_all_extra_fields(self):
        for service, (port, path) in cli.HEALTH_ENDPOINTS.items():
            with self.subTest(service=service), patch.object(cli.http.client, "HTTPConnection") as factory:
                connection = factory.return_value
                response = connection.getresponse.return_value
                response.status = 200
                response.read.return_value = json.dumps({
                    "status": "ok", "ok": True, "worker_alive": True, "drain_supported": True,
                    "draining": False, "token": "secret", "url": "https://private.example"}).encode()
                self.assertEqual("healthy", cli.check_health(service))
                factory.assert_called_once_with("127.0.0.1", port, timeout=2)
                connection.request.assert_called_once_with("GET", path)
                response.read.assert_called_once_with(16385)
                connection.close.assert_called_once()

    def test_redirect_errors_malformed_oversized_and_unsafe_boolean_health_fail_closed(self):
        cases = [
            (302, b'{"status":"ok"}'), (500, b"secret"), (200, b"[]"),
            (200, b"invalid"), (200, b"x" * 16385),
            (200, b'{"status":"ok","worker_alive":1,"drain_supported":true,"draining":false}'),
            (200, b'{"status":"ok","worker_alive":true,"drain_supported":true,"draining":true}'),
            (200, b'{"status":"ok","worker_alive":true}'),
        ]
        for status, body in cases:
            with self.subTest(status=status, body=body[:50]), patch.object(cli.http.client, "HTTPConnection") as factory:
                response = factory.return_value.getresponse.return_value
                response.status, response.read.return_value = status, body
                self.assertIn(cli.check_health("factory"), ("unknown", "failed"))
                factory.return_value.request.assert_called_once_with("GET", "/health")
        with patch.object(cli.http.client, "HTTPConnection") as factory:
            factory.return_value.request.side_effect = TimeoutError("secret")
            self.assertEqual("unknown", cli.check_health("factory"))


if __name__ == "__main__":
    unittest.main()
