"""Opt-in real locked FastAPI stack. No network/provider work, only temp data."""
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.environ.get("VIDEO_FACTORY_REAL_ASGI_TESTS") == "1", "opt-in: requires locked Python 3.11 runtime")
class RealAsgiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp/opencode")
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {"VIDEO_FACTORY_DATA_DIR": self.tmp.name, "N8N_BRIDGE_TOKEN": "fixture-only-token"})
        self.env.start()
        self.addCleanup(self.env.stop)
        sys.path.insert(0, str(ROOT / "video-factory/app"))
        self.server = importlib.import_module("video_factory.server")
        self.server.DATA_DIR = Path(self.tmp.name)
        self.server.N8N_BRIDGE_TOKEN = "fixture-only-token"
        for name in ("ensure_generation_credentials", "ensure_worker_thread"):
            mocked = patch.object(self.server, name)
            mocked.start()
            self.addCleanup(mocked.stop)
        from fastapi.testclient import TestClient
        self.client = self.enterContext(TestClient(self.server.app))
        self.headers = {"X-N8N-Bridge-Token": "fixture-only-token"}

    def post(self, **changes):
        return self.client.post("/generate", json={"topic": "Offline fixture", "duration_minutes": 1,
                                "idempotency_key": "asgi-fixture", **changes}, headers=self.headers)

    def test_real_auth_and_validation(self):
        self.assertEqual(200, self.client.get("/health").status_code)
        self.assertEqual(401, self.client.post("/generate", json={"topic": "No auth"}).status_code)
        self.assertEqual(422, self.post(duration_minutes="not a number").status_code)
        self.assertEqual(400, self.post(idempotency_key="x" * 241).status_code)

    def test_real_idempotency_conflict_drain_and_expiration(self):
        first = self.post()
        self.assertEqual(200, first.status_code, first.text)
        job_id = first.json()["job_id"]
        self.assertEqual(job_id, self.post().json()["job_id"])
        self.assertEqual(409, self.post(tone="Changed brief").status_code)
        (self.server.DATA_DIR / ".draining").touch()
        self.assertEqual(job_id, self.post().json()["job_id"])
        self.assertEqual(503, self.post(idempotency_key="different").status_code)
        path = self.server.DATA_DIR / job_id / "status.json"
        path.write_text(json.dumps({"status": "completed", "artifacts_expired": True}))
        self.assertEqual(410, self.client.get(f"/download/{job_id}", headers=self.headers).status_code)
        path.write_text("broken JSON")
        self.assertEqual(503, self.client.get(f"/status/{job_id}", headers=self.headers).status_code)


if __name__ == "__main__":
    unittest.main()
