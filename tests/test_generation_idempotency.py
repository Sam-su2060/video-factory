"""Exercise real filesystem state and concurrent submissions, without providers."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module
from test_review_hardening import make_request
from test_videojob_wait_limits import load_videojob_module


class GenerationIdentityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.server = load_server_module()
        self.server.DATA_DIR = self.root
        self.credentials = patch.object(self.server, "ensure_generation_credentials").start()
        self.worker = patch.object(self.server, "ensure_worker_thread").start()
        self.addCleanup(patch.stopall)

    def submit(self, **overrides):
        fields = {"idempotency_key": "operator:test", "n8n_execution_id": "", **overrides}
        request = make_request(**fields)
        return asyncio.run(self.server.generate_video(request))

    def test_repeat_returns_same_job_without_requiring_credentials_again(self):
        first = self.submit()
        self.credentials.reset_mock()
        second = self.submit(openai_api_key="different-secret")
        self.assertEqual(first["job_id"], second["job_id"])
        self.credentials.assert_not_called()
        self.assertEqual(1, len(list(self.root.glob("job_*"))))

    def test_concurrent_requests_create_one_job(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.submit(), range(8)))
        self.assertEqual(1, len({r["job_id"] for r in results}))

    def test_changed_brief_conflicts_instead_of_starting_another_job(self):
        self.submit()
        with self.assertRaises(Exception) as error:
            self.submit(tone="different intent")
        self.assertEqual(409, error.exception.status_code)

    def test_three_and_showcase_change_identity_but_explicit_defaults_do_not(self):
        first = self.submit(duration_minutes=1)
        defaults = self.submit(duration_minutes=1, visual_test_preset="", three_pilot_enabled=False)
        self.assertEqual(first["job_id"], defaults["job_id"])
        metadata = json.loads((self.root / first["job_id"] / "request.json").read_text())
        self.assertNotIn("three_pilot_enabled", metadata)
        self.assertNotIn("visual_test_preset", metadata)
        with self.assertRaises(Exception) as error:
            self.submit(duration_minutes=1, three_pilot_enabled=True)
        self.assertEqual(409, error.exception.status_code)

        fields = dict(duration_minutes=1, target_duration_seconds=60, idempotency_key="visual",
                      captions_enabled=True, three_pilot_enabled=True, draft=False, delivery_targets=[])
        self.submit(**fields)
        with self.assertRaises(Exception) as error:
            self.submit(**fields, visual_test_preset="lease-showcase-v1")
        self.assertEqual(409, error.exception.status_code)
        preset = self.submit(**{**fields, "idempotency_key": "showcase"}, visual_test_preset="lease-showcase-v1")
        metadata = json.loads((self.root / preset["job_id"] / "request.json").read_text())
        self.assertEqual("lease-showcase-v1", metadata["visual_test_preset"])
        self.assertIs(True, metadata["three_pilot_enabled"])
        self.assertIs(True, metadata["captions_enabled"])

    def test_showcase_refuses_incompatible_requests_before_reservation(self):
        base = dict(visual_test_preset="lease-showcase-v1", target_duration_seconds=60, duration_minutes=0,
                    captions_enabled=True, three_pilot_enabled=True, delivery_targets=[])
        for overrides in (
            {"target_duration_seconds": 0, "duration_minutes": 1}, {"target_duration_seconds": 61},
            {"duration_minutes": 2}, {"three_pilot_enabled": False}, {"three_pilot_enabled": "true"},
            {"captions_enabled": False}, {"captions_enabled": "true"},
            {"telegram_chat_id": "fixture"}, {"delivery_targets": ["telegram"]},
            {"seed_sources": ["https://example.org/docs"]}, {"render_drawio_diagrams": True},
            {"background_music": True}, {"spine_template": "walkthrough"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(Exception) as error:
                self.submit(**{**base, **overrides})
            self.assertEqual(422, error.exception.status_code)
        self.assertEqual([], list(self.root.glob("job_*")))
        self.credentials.assert_not_called()
        self.worker.assert_not_called()

    def test_failed_or_expired_job_is_returned_not_regenerated(self):
        first = self.submit()
        status = self.root / first["job_id"] / "status.json"
        data = json.loads(status.read_text())
        data.update(status="failed", artifacts_expired=True)
        status.write_text(json.dumps(data))
        second = self.submit()
        self.assertEqual(first["job_id"], second["job_id"])
        self.assertEqual("failed", second["status"])
        self.assertTrue(second["artifacts_expired"])

    def test_restart_uses_durable_identity(self):
        first = self.submit()
        self.server = load_server_module()
        self.server.DATA_DIR = self.root
        with patch.object(self.server, "ensure_worker_thread"), patch.object(self.server, "ensure_generation_credentials") as credentials:
            second = self.submit()
        self.assertEqual(first["job_id"], second["job_id"])
        credentials.assert_not_called()

    def test_interrupted_initialization_reuses_reserved_job_directory(self):
        with patch.object(self.server, "initialize_delivery_metadata", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                self.submit()
        reserved = list(self.root.glob("job_*"))
        self.assertEqual(1, len(reserved))
        result = self.submit()
        self.assertEqual(reserved[0].name, result["job_id"])

    def test_missing_index_recovers_from_job_submission_record(self):
        first = self.submit()
        for index in (self.root / ".idempotency").glob("*.json"):
            index.unlink()
        self.assertEqual(first["job_id"], self.submit()["job_id"])

    def test_corrupt_index_fails_closed(self):
        self.submit()
        for index in (self.root / ".idempotency").glob("*.json"):
            index.write_text("invalid")
        with self.assertRaises(Exception) as error:
            self.submit()
        self.assertEqual(503, error.exception.status_code)
        self.assertEqual(1, len(list(self.root.glob("job_*"))))

    def test_reused_job_returns_during_drain_but_new_job_is_rejected(self):
        first = self.submit()
        (self.root / ".draining").write_text("maintenance")
        self.assertEqual(first["job_id"], self.submit()["job_id"])
        with self.assertRaises(Exception) as error:
            self.submit(topic="A different topic", idempotency_key="new")
        self.assertEqual(503, error.exception.status_code)

    def test_ready_identity_with_missing_status_fails_closed(self):
        first = self.submit()
        (self.root / first["job_id"] / "status.json").unlink()
        with self.assertRaises(Exception) as error:
            self.submit()
        self.assertEqual(503, error.exception.status_code)
        self.assertEqual(1, len(list(self.root.glob("job_*"))))

    def test_architect_changes_do_not_replace_original_request_hash(self):
        first = self.submit(duration_minutes=0)
        path = self.root / first["job_id"] / "request.json"
        metadata = json.loads(path.read_text())
        metadata["duration_minutes"] = 9
        path.write_text(json.dumps(metadata))
        self.assertEqual(first["job_id"], self.submit(duration_minutes=0)["job_id"])

    def test_provider_credentials_are_not_persisted_in_identity_or_metadata(self):
        self.submit(openai_api_key="private-provider-key-fixture")
        persisted = "".join(path.read_text() for path in self.root.rglob("*.json"))
        self.assertNotIn("private-provider-key-fixture", persisted)

    def test_blank_or_oversized_keys_are_rejected(self):
        for key in ("", " ", "x" * 241):
            with self.subTest(key=key), self.assertRaises(Exception) as error:
                self.submit(idempotency_key=key)
            self.assertEqual(400, error.exception.status_code)

    def test_low_disk_does_not_hide_an_existing_job(self):
        first = self.submit()
        with patch.object(self.server.shutil, "disk_usage", return_value=type("Usage", (), {"free": 0})()):
            self.assertEqual(first["job_id"], self.submit()["job_id"])

    def test_request_credentials_are_registered_before_queue_visibility(self):
        update = self.server.update_status

        def inspect_queue(job_dir, **kwargs):
            if kwargs.get("status") == "queued":
                self.assertEqual("fixture-request-key", self.server.resolve_worker_api_key(job_dir.name))
            return update(job_dir, **kwargs)

        with patch.object(self.server, "update_status", side_effect=inspect_queue):
            self.submit(openai_api_key="fixture-request-key")

    def test_recovery_record_cannot_point_at_a_different_job_directory(self):
        first = self.submit()
        record_path = self.root / first["job_id"] / "submission.json"
        record = json.loads(record_path.read_text())
        record["job_id"] = "job_ffffffff" if first["job_id"] != "job_ffffffff" else "job_eeeeeeee"
        record_path.write_text(json.dumps(record))
        other_job = self.root / record["job_id"]
        other_job.mkdir()
        (other_job / "status.json").write_text('{"status":"completed"}')
        for index in (self.root / ".idempotency").glob("*.json"):
            index.unlink()
        with self.assertRaises(Exception) as error:
            self.submit()
        self.assertEqual(503, error.exception.status_code)
        self.assertEqual(2, len(list(self.root.glob("job_*"))))


class CliIdentityTest(unittest.TestCase):
    def test_one_key_survives_all_transient_retries(self):
        cli = load_videojob_module()
        keys = []

        def start(*args, **kwargs):
            keys.append(kwargs.get("idempotency_key"))
            if len(keys) == 1:
                raise TimeoutError("lost response")
            return {"job_id": "job_12345678"}

        with patch.object(cli, "start_job", side_effect=start):
            cli.start_job_with_retries("Topic", 1, "", backoff_secs=0)
        self.assertTrue(keys[0])
        self.assertEqual(keys[0], keys[1])

    def test_conflict_is_never_retried(self):
        cli = load_videojob_module()
        conflict = urllib.error.HTTPError("http://example.invalid", 409, "Conflict", {}, io.BytesIO(b"{}"))
        self.addCleanup(conflict.close)
        with patch.object(cli, "start_job", side_effect=conflict) as start:
            with self.assertRaises(urllib.error.HTTPError):
                cli.start_job_with_retries("Topic", 1, "", backoff_secs=0)
        self.assertEqual(1, start.call_count)


if __name__ == "__main__":
    unittest.main()
