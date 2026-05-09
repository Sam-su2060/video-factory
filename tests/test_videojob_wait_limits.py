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


if __name__ == "__main__":
    unittest.main()
