"""Real filesystem/OS-lock and admission tests; no services or provider SDKs."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_factory import state
from test_video_style_server import load_server_module
from test_review_hardening import make_request
from test_prune_video_factory_jobs import _load_prune_module, _age_directory
from test_bridge_job_upload import load_bridge_module


def reserve_in_process(root, results):
    with state.admission_lock(root):
        record = state.reserve_submission(root, "process-key", state.digest({"topic": "Fixture"}))
        results.put(record["job_id"])


def hold_job_lease(job, acquired, release):
    with state.job_lock(job):
        acquired.set()
        release.wait(10)


class StateProtocolTest(unittest.TestCase):
    def test_atomic_state_is_private_and_has_no_orphan_temp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "delivery.json"
            state.atomic_write_json(path, {"youtube": {"session_uri": "fixture-only"}})
            self.assertEqual(0o600, path.stat().st_mode & 0o777)
            self.assertEqual({"youtube": {"session_uri": "fixture-only"}}, state.read_json(path))
            self.assertEqual([path], list(Path(tmp).iterdir()))

    def test_state_symlinks_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.json"
            target.write_text("{}")
            link = Path(tmp) / "link.json"
            link.symlink_to(target)
            with self.assertRaises(state.StateError):
                state.atomic_write_json(link, {})
            with self.assertRaises(state.StateError):
                state.read_json(link)

    def test_two_processes_reserve_only_one_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = multiprocessing.get_context("fork")
            results = ctx.Queue()
            children = [ctx.Process(target=reserve_in_process, args=(Path(tmp), results)) for _ in range(2)]
            for child in children:
                child.start()
            ids = [results.get(timeout=5) for _ in children]
            for child in children:
                child.join(timeout=5)
                self.assertEqual(0, child.exitcode)
            self.assertEqual(1, len(set(ids)))

    def test_pruner_skips_a_cross_process_upload_or_worker_lease(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = root / "job_12345678"
            job.mkdir()
            (job / "status.json").write_text('{"status":"completed"}')
            (job / "output.mp4").write_bytes(b"fixture")
            _age_directory(job, 30)
            ctx = multiprocessing.get_context("fork")
            acquired, release = ctx.Event(), ctx.Event()
            child = ctx.Process(target=hold_job_lease, args=(job, acquired, release))
            child.start()
            try:
                self.assertTrue(acquired.wait(5))
                result = _load_prune_module().prune_jobs(root, dry_run=False)
                self.assertEqual(0, result["files_deleted"])
                self.assertIn({"job_id": job.name, "reason": "locked"}, result["skipped"])
            finally:
                release.set()
                child.join(5)
                if child.is_alive():
                    child.terminate()
                    child.join(5)

    def test_drain_can_only_be_cleared_by_its_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            state.set_draining(tmp, True, "operator-a")
            with self.assertRaises(state.StateConflict):
                state.set_draining(tmp, False, "operator-b")
            self.assertTrue((Path(tmp) / ".draining").exists())
            state.set_draining(tmp, False, "operator-a")
            self.assertFalse((Path(tmp) / ".draining").exists())


class AdmissionTest(unittest.TestCase):
    def test_concurrent_submissions_start_only_one_worker(self):
        server = load_server_module()
        callers = threading.Barrier(8)
        created = []

        class Worker:
            def __init__(self, **kwargs):
                self.started = False
                created.append(self)

            def is_alive(self):
                return self.started

            def start(self):
                time.sleep(0.03)  # Let other callers race the startup window.
                self.started = True

        def ensure(_):
            callers.wait(timeout=5)
            server.ensure_worker_thread()

        with patch.object(server, "threading", SimpleNamespace(Thread=Worker)):
            with ThreadPoolExecutor(8) as pool:
                list(pool.map(ensure, range(8)))
        self.assertEqual(1, len(created))

    def test_pipeline_lease_covers_the_complete_run_including_cleanup(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job_12345678"
            job.mkdir()

            def complete_run(*args):
                with self.assertRaises(BlockingIOError):
                    with state.job_lock(job, blocking=False):
                        pass

            with patch.object(server, "_run_pipeline_locked", side_effect=complete_run) as run:
                server.run_pipeline(job.name, job, "Fixture", 1, "")
                run.assert_called_once()
            with state.job_lock(job, blocking=False):
                pass  # Lease is released after completion as well.

    def test_low_disk_rejects_new_job_before_credentials_or_reservation(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmp:
            server.DATA_DIR = Path(tmp)
            with patch.object(server.shutil, "disk_usage", return_value=SimpleNamespace(free=0)), \
                 patch.object(server, "ensure_generation_credentials") as credentials:
                with self.assertRaises(Exception) as error:
                    asyncio.run(server.generate_video(make_request(idempotency_key="new")))
                self.assertEqual(507, error.exception.status_code)
                credentials.assert_not_called()
            self.assertEqual([], list(Path(tmp).glob("job_*")))

    def test_expired_downloads_have_distinct_410(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmp:
            server.DATA_DIR = Path(tmp)
            job = Path(tmp) / "job_12345678"
            job.mkdir()
            (job / "status.json").write_text('{"status":"completed","artifacts_expired":true}')
            for download in (server.download_video, server.download_youtube_version):
                with self.assertRaises(Exception) as error:
                    asyncio.run(download(job.name))
                self.assertEqual(410, error.exception.status_code)

    def test_corrupt_status_is_503_not_a_fictional_queued_job(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmp:
            server.DATA_DIR = Path(tmp)
            job = Path(tmp) / "job_12345678"
            job.mkdir()
            (job / "status.json").write_text("broken JSON")
            with self.assertRaises(Exception) as error:
                asyncio.run(server.get_status(job.name))
            self.assertEqual(503, error.exception.status_code)

    def test_requeue_refuses_expired_artifacts(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmp:
            server.DATA_DIR = Path(tmp)
            job = Path(tmp) / "job_12345678"
            job.mkdir()
            (job / "status.json").write_text('{"status":"failed","artifacts_expired":true}')
            with self.assertRaises(Exception) as error:
                server.requeue_job(job.name)
            self.assertEqual(409, error.exception.status_code)

    def test_concurrent_status_updates_do_not_lose_fields(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as tmp:
            with ThreadPoolExecutor(8) as pool:
                list(pool.map(lambda i: server.update_status(Path(tmp), extra={f"field_{i}": i}), range(8)))
            value = json.loads((Path(tmp) / "status.json").read_text())
            for i in range(8):
                self.assertEqual(i, value[f"field_{i}"])


class BridgeReliabilityTest(unittest.TestCase):
    def test_helper_timeout_kills_descendants_and_returns_504(self):
        bridge = load_bridge_module("bridge_timeout_test")
        started = time.monotonic()
        code, payload = bridge._run_json_command(["bash", "-c", "sleep 30 & wait"], timeout=0.1)
        self.assertEqual(124, code)
        self.assertEqual(504, payload["status_code"])
        self.assertLess(time.monotonic() - started, 3)

    def test_identity_is_scoped_by_instance_and_workflow(self):
        bridge = load_bridge_module("bridge_identity_test")
        bridge.N8N_INSTANCE_ID = "production"
        cmd = bridge._build_videojob_start({"topic": "Fixture", "n8n_execution_id": "42", "n8n_workflow_id": "workflow-a"})
        self.assertEqual("n8n:production:workflow-a:42", cmd[cmd.index("--idempotency-key") + 1])

    def test_bridge_preserves_storage_and_conflict_status_codes(self):
        bridge = load_bridge_module("bridge_status_codes_test")
        for code in (409, 410, 503, 504, 507):
            self.assertEqual(code, bridge._command_http_status("/videojob/start", 3, {"status_code": code}))


if __name__ == "__main__":
    unittest.main()
