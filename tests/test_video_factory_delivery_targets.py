import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module
from test_review_hardening import make_request


class DeliveryTargetsTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()

    def test_no_chat_and_no_targets_means_no_telegram(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp)
            self.server.write_request_metadata(job, "job_test", make_request(), "Topic", 2)
            self.assertEqual([], json.loads((job / "request.json").read_text())["delivery_targets"])

    def test_explicit_empty_targets_with_chat_disables_media_delivery(self):
        req = make_request(telegram_chat_id="123", delivery_targets=[])
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp)
            self.server.write_request_metadata(job, "job_test", req, "Topic", 2)
            self.server.initialize_delivery_metadata(job, req)
            self.assertEqual([], json.loads((job / "request.json").read_text())["delivery_targets"])
            self.assertFalse(json.loads((job / "delivery.json").read_text())["telegram"]["enabled"])

    def test_legacy_chat_without_target_field_keeps_media_delivery(self):
        req = make_request(telegram_chat_id="123")
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp)
            self.server.write_request_metadata(job, "job_test", req, "Topic", 2)
            self.assertEqual(["telegram"], json.loads((job / "request.json").read_text())["delivery_targets"])

    def test_large_youtube_only_output_never_calls_compression(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp)
            output = job / "output.mp4"
            output.touch()
            (job / "request.json").write_text('{"delivery_targets": ["youtube"]}')
            with patch.object(self.server, "TELEGRAM_MAX_SIZE", -1), patch.object(self.server, "compress_video") as compress:
                self.assertEqual(output, self.server.prepare_telegram_output(output, job))
                compress.assert_not_called()

    def test_explicit_telegram_output_calls_compression(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp)
            output = job / "output.mp4"
            output.write_bytes(b"original")
            (job / "request.json").write_text('{"delivery_targets": ["youtube", "telegram"]}')
            with patch.object(self.server, "TELEGRAM_MAX_SIZE", 1), patch.object(self.server, "compress_video", return_value=True) as compress:
                self.assertEqual(job / "output_compressed.mp4", self.server.prepare_telegram_output(output, job))
                compress.assert_called_once()

    def test_full_quality_default_is_exact_four_thirds(self):
        self.assertEqual(4 / 3, float(self.server.RENDER_SCALE))


if __name__ == "__main__":
    unittest.main()
