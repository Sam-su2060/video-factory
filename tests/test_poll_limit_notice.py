"""A production run that stops polling a live job says so instead of reporting a failure."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from test_topic_scout import _load_studio  # noqa: E402


class PollLimitNoticeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.studio = _load_studio()
        self.reader = self.studio.JobReader(Path(self.enterContext(tempfile.TemporaryDirectory())))

    def caption(self, **payload):
        text, url = self.studio._build_telegram_caption(
            {"event": "failed", "job_id": "job_0000abcd", "stage": "render", **payload},
            job_reader=self.reader, public_url="https://studio.example",
        )
        return text, url

    def test_live_job_at_the_poll_limit_is_reported_as_still_running(self):
        for payload in ({"outcome": "in_progress"}, {"outcome": "unknown", "status": "running"}):
            text, url = self.caption(**payload)
            self.assertIn("Still Running", text)
            self.assertNotIn("Job Failed", text)
            self.assertIn("job_0000abcd", text)
            self.assertEqual("https://studio.example/jobs/job_0000abcd", url)

    def test_real_failures_keep_the_failure_notice(self):
        text, _ = self.caption(outcome="failed", status="failed")
        self.assertIn("Job Failed", text)

    def test_workflow_sends_status_and_names_the_live_job_when_it_stops(self):
        nodes = {n["name"]: n for n in json.loads((ROOT / "workflows/video-factory-production.json").read_text())["nodes"]}
        self.assertIn("status: $json.render_status", nodes["Notify Telegram Failure"]["parameters"]["jsonBody"])
        message = nodes["Stop Failed Production"]["parameters"]["errorMessage"]
        self.assertTrue(message.startswith("={{"))
        self.assertIn("after the poll limit", message)


if __name__ == "__main__":
    unittest.main()
