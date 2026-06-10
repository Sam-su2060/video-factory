import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]


def _load_drawio_module():
    spec = importlib.util.spec_from_file_location(
        "drawio_diagram_under_test",
        ROOT / "scripts" / "drawio_diagram.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _build_and_parse(module, nodes, **kwargs):
    with tempfile.TemporaryDirectory() as tmp:
        payload = {
            "base_name": "autosize-test",
            "output_dir": tmp,
            "spec": {"nodes": nodes, "edges": [], **kwargs},
        }
        drawio_path, _ = module._build_drawio(payload)
        tree = ET.parse(drawio_path)
    return tree


def _get_vertex_geometry(tree, cell_id):
    root = tree.find("diagram/mxGraphModel/root")
    for cell in root.findall("mxCell"):
        if cell.get("id") == cell_id:
            geo = cell.find("mxGeometry")
            return {
                "width": float(geo.get("width", "0")),
                "height": float(geo.get("height", "0")),
                "value": cell.get("value", ""),
                "style": cell.get("style", ""),
            }
    return None


class DrawioDiagramAutoSizeTest(unittest.TestCase):
    def setUp(self):
        self.mod = _load_drawio_module()

    def test_short_label_keeps_default_dimensions(self):
        tree = _build_and_parse(self.mod, [
            {"id": "short", "label": "Input", "shape": "rounded"},
        ])
        geo = _get_vertex_geometry(tree, "short")
        self.assertIsNotNone(geo)
        self.assertEqual(240, geo["width"])
        self.assertEqual(90, geo["height"])

    def test_long_label_gets_wider_or_wrapped(self):
        long_label = "This is a very long node label that would clip at default width"
        tree = _build_and_parse(self.mod, [
            {"id": "long", "label": long_label, "shape": "rounded"},
        ])
        geo = _get_vertex_geometry(tree, "long")
        self.assertIsNotNone(geo)
        wider_than_default = geo["width"] > 240
        has_line_breaks = "<br>" in geo["value"] or "<br/>" in geo["value"]
        taller_than_default = geo["height"] > 90
        self.assertTrue(
            wider_than_default or has_line_breaks or taller_than_default,
            f"Long label should produce wider node, word-wrapped label, or taller node. "
            f"Got width={geo['width']}, height={geo['height']}, value={geo['value']!r}",
        )

    def test_long_label_preserves_full_text(self):
        long_label = "Comprehensive data processing pipeline with validation"
        tree = _build_and_parse(self.mod, [
            {"id": "pipe", "label": long_label, "shape": "rounded"},
        ])
        geo = _get_vertex_geometry(tree, "pipe")
        self.assertIsNotNone(geo)
        plain_value = geo["value"].replace("<br>", "").replace("<br/>", "")
        for word in long_label.split():
            self.assertIn(word, plain_value)

    def test_short_label_regression_fixture(self):
        tree = _build_and_parse(self.mod, [
            {"id": "a", "label": "Start", "shape": "rounded"},
            {"id": "b", "label": "End", "shape": "rounded"},
        ])
        geo_a = _get_vertex_geometry(tree, "a")
        geo_b = _get_vertex_geometry(tree, "b")
        self.assertEqual(240, geo_a["width"])
        self.assertEqual(90, geo_a["height"])
        self.assertEqual(240, geo_b["width"])
        self.assertEqual(90, geo_b["height"])
        self.assertEqual("Start", geo_a["value"])
        self.assertEqual("End", geo_b["value"])

    def test_explicit_width_is_respected_for_short_labels(self):
        tree = _build_and_parse(self.mod, [
            {"id": "custom", "label": "Hi", "shape": "rounded", "width": 300, "height": 100},
        ])
        geo = _get_vertex_geometry(tree, "custom")
        self.assertIsNotNone(geo)
        self.assertEqual(300, geo["width"])
        self.assertEqual(100, geo["height"])


if __name__ == "__main__":
    unittest.main()
