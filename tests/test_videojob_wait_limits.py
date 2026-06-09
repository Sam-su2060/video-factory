import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
VIDEOJOB_PATH = ROOT / "scripts" / "videojob.py"


def load_videojob_module():
    spec = importlib.util.spec_from_file_location("videojob_under_test", VIDEOJOB_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class VideoJobWaitLimitsTest(unittest.TestCase):
    def test_requested_n8n_wait_window_is_not_capped_to_30_minutes(self):
        videojob = load_videojob_module()

        self.assertEqual(2400, videojob._bounded_wait_secs(2400))

    def test_wait_window_still_has_upper_safety_bound(self):
        videojob = load_videojob_module()

        self.assertEqual(videojob.MAX_WAIT_SECS, videojob._bounded_wait_secs(videojob.MAX_WAIT_SECS + 1))

    def test_completed_wait_result_includes_seo_metadata_from_status(self):
        videojob = load_videojob_module()
        captured = {}
        seo = {"youtube_title": "Generated SEO Title", "youtube_tags": ["AI", "SRE"]}

        videojob.download_job = lambda job_id, out_path: out_path

        def fake_emit(payload, code=0):
            captured["payload"] = payload
            captured["code"] = code
            return code

        videojob.emit = fake_emit

        code = videojob._emit_wait_result(
            "job_abc12345",
            {
                "status": "completed",
                "stage": "finalize",
                "output_size_bytes": 123,
                "download_endpoint": "/download/job_abc12345",
                "seo": seo,
            },
        )

        self.assertEqual(0, code)
        self.assertEqual(seo, captured["payload"]["seo"])


if __name__ == "__main__":
    unittest.main()
