import importlib.util
import os
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_DRAWIO_BIN = str(ROOT / "scripts" / "drawio_diagram.py")


def load_bridge_module_without_drawio_env():
    old_value = os.environ.pop("DRAWIO_DIAGRAM_BIN", None)
    try:
        spec = importlib.util.spec_from_file_location("n8n_bridge_under_test", ROOT / "scripts" / "n8n_bridge.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        if old_value is not None:
            os.environ["DRAWIO_DIAGRAM_BIN"] = old_value


class N8nBridgeDrawioConfigTest(unittest.TestCase):
    def test_bridge_defaults_to_repo_drawio_renderer(self):
        module = load_bridge_module_without_drawio_env()
        self.assertEqual(EXPECTED_DRAWIO_BIN, module.DRAWIO_DIAGRAM_BIN)
        self.assertTrue(Path(module.DRAWIO_DIAGRAM_BIN).is_file())

    def test_systemd_unit_sets_drawio_renderer_path(self):
        unit = (ROOT / "systemd" / "n8n-bridge.service").read_text(encoding="utf-8")
        self.assertIn(f"Environment=DRAWIO_DIAGRAM_BIN={EXPECTED_DRAWIO_BIN}", unit)


if __name__ == "__main__":
    unittest.main()
