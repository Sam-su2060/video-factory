from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / "video-factory/remotion"
spec = spec_from_file_location("pilot", ROOT / "pilots/hyperframes/prepare.py")
pilot = module_from_spec(spec)
spec.loader.exec_module(pilot)


class CountPilotTest(unittest.TestCase):
    def setUp(self):
        self.cues = [{"field": "focus_index", "index": 0, "frame": 422},
                     {"field": "focus_index", "index": 1, "frame": 571,
                      "action": {"kind": "reduce", "frame": 571}}]
        self.section = dict(id="pages", stat_contrast={"before_value": "24", "after_value": "1"},
                            narration_cues=self.cues)
        self.props = dict(sections=[self.section], render_timing=dict(fps=30, sections=[
            dict(id="pages", start_frame=395, end_frame=634)]))

    def test_source_clock_and_fallback_boundary(self):
        self.assertEqual((27, 176, 239), pilot.clock(self.props))
        for bad in ("24%", "24 ms", "25", "<script>"):
            self.section["stat_contrast"]["before_value"] = bad
            with self.assertRaises(ValueError):
                pilot.clock(self.props)

    def test_mismatched_action_and_early_frame(self):
        for bad in (572, 10, 635, 571.0):
            self.cues[1]["frame"] = bad
            with self.assertRaises(ValueError):
                pilot.clock(self.props)

    def test_native_roots_do_not_register_pilot(self):
        for entry in ("src/Root.tsx", "src/shorts-index.tsx"):
            self.assertNotIn("CountPilot", (ROOT / entry).read_text())
