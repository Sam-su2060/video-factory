"""Studio topic starts: one in-flight request per topic/format, reconciled by idempotency key."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(ROOT / "tests"))

from video_factory import state  # noqa: E402
from video_factory.stages import topic_scout  # noqa: E402
from test_topic_scout import _http_request, _load_studio  # noqa: E402

CSRF = {"Content-Type": "application/json", "X-Video-Factory-Studio": "1"}
NOW = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)


def _seed_topic(db_path: Path, data_root: Path) -> str:
    scouted = topic_scout.run_topic_scout(
        db_path=db_path,
        data_root=data_root,
        now_utc=NOW,
        fetchers=[lambda _dt: [
            {"title": "Claude 4.5 Tool Use Benchmarks", "url": "https://anthropic.com/news/claude-45", "source": "hacker_news", "engagement": 220},
        ]],
    )
    return scouted["candidates"][0]["topic_id"]


class LedgerReservationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.root / "_memory" / "topics.sqlite"
        self.tid = _seed_topic(self.db, self.root)

    def reserve(self, aspect="16:9", status="candidate", job=""):
        return topic_scout.reserve_topic_generation(self.db, self.tid, aspect, expected_status=status, expected_job_id=job)

    def test_second_reservation_returns_the_held_request(self):
        reserved, first = self.reserve()
        again, held = self.reserve()
        self.assertTrue(reserved)
        self.assertFalse(again)
        self.assertEqual(first["request_key"], held["request_key"])
        self.assertTrue(first["request_key"].startswith(f"studio:{self.tid}:16x9:"))
        # Long-form and Short slots are independent.
        self.assertTrue(self.reserve("9:16")[0])

    def test_concurrent_reservations_take_one_slot(self):
        results, barrier = [], threading.Barrier(8)

        def worker():
            barrier.wait()
            results.append(self.reserve()[0])

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(1, results.count(True))

    def test_reservation_refuses_a_topic_that_changed_since_it_was_read(self):
        topic_scout.mark_topic_queued(self.db, self.tid, job_id="job_aaaa0001")
        with self.assertRaisesRegex(topic_scout.TopicScoutError, "topic_changed"):
            self.reserve()
        self.assertTrue(self.reserve(status="queued", job="job_aaaa0001")[0])

    def test_complete_updates_topic_and_frees_slot_together(self):
        _, row = self.reserve()
        with self.assertRaisesRegex(topic_scout.TopicScoutError, "superseded"):
            topic_scout.complete_topic_generation(self.db, self.tid, "16:9", "studio:other", job_id="job_aaaa0002")
        topic = topic_scout.complete_topic_generation(self.db, self.tid, "16:9", row["request_key"], job_id="job_aaaa0002")
        self.assertEqual(("queued", "job_aaaa0002"), (topic["status"], topic["job_id"]))
        self.assertTrue(self.reserve(status="queued", job="job_aaaa0002")[0])

    def test_release_and_state_only_touch_the_matching_key(self):
        _, row = self.reserve()
        self.assertFalse(topic_scout.release_topic_generation(self.db, self.tid, "16:9", "studio:other"))
        self.assertFalse(topic_scout.set_topic_generation_state(self.db, self.tid, "16:9", "studio:other", state="uncertain"))
        self.assertTrue(topic_scout.set_topic_generation_state(self.db, self.tid, "16:9", row["request_key"], state="uncertain"))
        self.assertEqual("uncertain", self.reserve()[1]["state"])
        self.assertTrue(topic_scout.release_topic_generation(self.db, self.tid, "16:9", row["request_key"]))
        self.assertTrue(self.reserve()[0])


class StudioTopicStartTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data_root = self.root / "data"
        self.data_root.mkdir()
        self.db = self.data_root / "_memory" / "topics.sqlite"
        self.tid = _seed_topic(self.db, self.data_root)
        self.studio = _load_studio()
        httpd = self.studio.create_server(
            "127.0.0.1", 0,
            defaults_store=self.studio.DefaultsStore(self.root / "defaults.json"),
            job_reader=self.studio.JobReader(self.data_root, public_url="http://127.0.0.1:50094"),
            bridge_token="bridge-tok", ui_enabled=True, public_url="http://127.0.0.1:50094",
            kokoro_url="http://127.0.0.1:1", video_factory_url="http://127.0.0.1:50090",
            create_webhook_url="http://127.0.0.1:5678/webhook/test-create",
            upload_webhook_url="http://127.0.0.1:5678/webhook/test-upload",
            telegram_bot_token="", telegram_chat_id="",
        )
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{httpd.server_address[1]}/api/topics/{self.tid}/generate"
        self.sent: list[dict] = []

    def click(self, *replies, body=None):
        def fake(url, payload, **kwargs):
            self.sent.append(payload)
            return replies[len(self.sent) - before - 1]

        before = len(self.sent)
        with patch.object(self.studio, "_post_loopback_webhook", side_effect=fake):
            code, _, raw = _http_request(self.url, method="POST", headers=CSRF, body=json.dumps(body or {}).encode())
        return code, json.loads(raw)

    def held(self):
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(r) for r in conn.execute("SELECT * FROM topic_generation_requests")]

    def topic(self):
        return topic_scout.get_topic(self.db, self.tid)

    def test_success_sends_the_key_and_records_the_job(self):
        code, out = self.click((200, {"ok": True, "job_id": "job_00000001", "status": "queued"}))
        self.assertEqual((200, "job_00000001"), (code, out["job_id"]))
        self.assertTrue(self.sent[0]["idempotency_key"].startswith(f"studio:{self.tid}:16x9:"))
        self.assertEqual(("queued", "job_00000001"), (self.topic()["status"], self.topic()["job_id"]))
        self.assertEqual([], self.held())

    def test_lost_reply_is_reconciled_by_key_instead_of_starting_again(self):
        code, out = self.click((502, {"ok": False, "error": "n8n_webhook_unavailable"}))
        self.assertEqual((504, "n8n_start_unconfirmed"), (code, out["error"]))
        self.assertIn("detail", out)
        self.assertEqual("candidate", self.topic()["status"])
        key = self.sent[0]["idempotency_key"]
        self.assertEqual("uncertain", self.held()[0]["state"])

        # The factory has no record yet: wait, do not start a second job.
        code, out = self.click()
        self.assertEqual((409, "topic_start_unconfirmed"), (code, out["error"]))
        self.assertEqual(1, len(self.sent))

        # The factory recorded the job under that key: adopt it.
        with state.admission_lock(self.data_root):
            record = state.reserve_submission(self.data_root, key, state.digest({"topic": "t"}))
        code, out = self.click()
        self.assertEqual((200, record["job_id"], True), (code, out["job_id"], out["resumed"]))
        self.assertEqual(1, len(self.sent))
        self.assertEqual(record["job_id"], self.topic()["job_id"])
        self.assertEqual([], self.held())

    def test_reply_without_a_job_id_is_unconfirmed(self):
        code, out = self.click((200, {"ok": True, "job_id": "", "status": "queued"}))
        self.assertEqual((504, "n8n_start_unconfirmed"), (code, out["error"]))
        self.assertEqual("candidate", self.topic()["status"])
        self.assertEqual("", self.topic()["job_id"])

    def test_definite_failures_free_the_slot(self):
        for reply in ((502, {"ok": False, "error": "n8n_webhook_refused"}), (400, {"error": "bad_request"})):
            code, out = self.click(reply)
            self.assertEqual(502, code)
            self.assertEqual([], self.held())
        code, _ = self.click((200, {"job_id": "job_00000002"}))
        self.assertEqual(200, code)
        self.assertEqual(3, len(self.sent))

    def test_click_during_an_in_flight_start_is_rejected(self):
        topic_scout.reserve_topic_generation(self.db, self.tid, "16:9", expected_status="candidate", expected_job_id="")
        code, out = self.click()
        self.assertEqual((409, "topic_job_in_progress"), (code, out["error"]))
        self.assertEqual([], self.sent)

    def test_old_unconfirmed_start_with_no_factory_record_is_released(self):
        _, row = topic_scout.reserve_topic_generation(self.db, self.tid, "16:9", expected_status="candidate", expected_job_id="")
        old = datetime.now(timezone.utc) - timedelta(seconds=self.studio.TOPIC_START_SETTLE_SECONDS + 5)
        topic_scout.set_topic_generation_state(self.db, self.tid, "16:9", row["request_key"], state="uncertain", now_utc=old)
        code, out = self.click((200, {"job_id": "job_00000003"}))
        self.assertEqual((200, "job_00000003"), (code, out["job_id"]))
        self.assertNotEqual(row["request_key"], self.sent[0]["idempotency_key"])

    def test_ledger_failure_is_reported_and_healed_on_the_next_click(self):
        real = self.studio.complete_topic_generation
        with patch.object(self.studio, "complete_topic_generation", side_effect=sqlite3.OperationalError("locked")):
            code, out = self.click((200, {"job_id": "job_00000004"}))
        self.assertEqual((200, False), (code, out["ledger_updated"]))
        self.assertEqual(("uncertain", "job_00000004"), (self.held()[0]["state"], self.held()[0]["job_id"]))
        self.assertEqual("candidate", self.topic()["status"])
        with patch.object(self.studio, "complete_topic_generation", side_effect=real):
            code, out = self.click()
        self.assertEqual((200, "job_00000004", True), (code, out["job_id"], out["resumed"]))
        self.assertEqual("job_00000004", self.topic()["job_id"])
        self.assertEqual(1, len(self.sent))


class WorkflowKeyTest(unittest.TestCase):
    def test_studio_key_reaches_the_bridge_and_reply_ok_tracks_the_job(self):
        workflow = json.loads((ROOT / "workflows/video-factory-production.json").read_text())
        nodes = {n["name"]: n for n in workflow["nodes"]}
        self.assertIn("idempotency_key: String($json.idempotency_key)", nodes["Start Studio Job"]["parameters"]["jsonBody"])
        names = [a["name"] for a in nodes["Studio Inputs"]["parameters"]["assignments"]["assignments"]]
        self.assertIn("idempotency_key", names)
        self.assertIn("ok: /^job_[0-9a-f]{8}$/.test(", nodes["Respond to Studio"]["parameters"]["responseBody"])


if __name__ == "__main__":
    unittest.main()
