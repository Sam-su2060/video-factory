import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DrawioDiagramFallbackTest(unittest.TestCase):
    def test_svg_export_is_created_without_drawio_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {
                "base_name": "fallback-smoke",
                "output_dir": tmp,
                "export_formats": ["svg"],
                "spec": {
                    "title": "Fallback Smoke",
                    "preset": "16:9",
                    "nodes": [
                        {"id": "input", "label": "Input", "shape": "rounded"},
                        {"id": "output", "label": "Output", "shape": "rounded"},
                    ],
                    "edges": [{"from": "input", "to": "output", "label": "renders"}],
                },
            }
            env = os.environ.copy()
            env["PATH"] = tmp
            env.pop("DRAWIO_BIN", None)

            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "drawio_diagram.py"),
                    "--payload-json",
                    json.dumps(payload),
                ],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )

            self.assertEqual(0, result.returncode, result.stderr or result.stdout)
            response = json.loads(result.stdout)
            svg_path = Path(response["exports"]["svg"])
            self.assertTrue(svg_path.is_file())
            self.assertIn("Fallback Smoke", svg_path.read_text(encoding="utf-8"))
            self.assertFalse(response["used_drawio_cli"])


if __name__ == "__main__":
    unittest.main()
