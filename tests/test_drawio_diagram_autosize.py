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

    def test_medium_label_accounts_for_fallback_svg_font_size(self):
        tree = _build_and_parse(self.mod, [
            {"id": "prod", "label": "Production System", "shape": "rounded"},
        ])
        geo = _get_vertex_geometry(tree, "prod")
        self.assertIsNotNone(geo)
        self.assertTrue(
            geo["width"] > 240 or "<br>" in geo["value"],
            f"Fallback SVG renders node labels at a larger font, so medium labels need more room. Got {geo}",
        )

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

    def test_fallback_svg_renders_wrapped_label_as_tspans(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {
                "base_name": "fallback-wrap-test",
                "output_dir": tmp,
                "spec": {
                    "nodes": [
                        {
                            "id": "long",
                            "label": "Incident response automation with clear operator handoff boundaries",
                            "shape": "rounded",
                            "width": 260,
                            "height": 90,
                        }
                    ],
                    "edges": [],
                },
            }
            drawio_path, _ = self.mod._build_drawio(payload)
            svg_path = Path(tmp) / "fallback-wrap-test.svg"
            self.mod._write_fallback_svg(drawio_path, svg_path)

            svg = svg_path.read_text(encoding="utf-8")

        self.assertIn("<tspan", svg)
        self.assertNotIn("&lt;br&gt;", svg)

    def _render_fallback_svg(self, nodes, edges, **spec_extra):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {
                "base_name": "fallback-test",
                "output_dir": tmp,
                "spec": {"nodes": nodes, "edges": edges, **spec_extra},
            }
            drawio_path, _ = self.mod._build_drawio(payload)
            svg_path = Path(tmp) / "fallback-test.svg"
            self.mod._write_fallback_svg(drawio_path, svg_path)
            return svg_path.read_text(encoding="utf-8")

    def test_fallback_svg_crops_to_content_instead_of_full_page(self):
        svg = self._render_fallback_svg(
            [
                {"id": "a", "label": "Source", "shape": "rounded"},
                {"id": "b", "label": "Processor", "shape": "rounded"},
                {"id": "c", "label": "Sink", "shape": "rounded"},
            ],
            [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}],
            title="Pipeline",
        )
        import re as _re

        match = _re.search(r'viewBox="([-\d.]+) ([-\d.]+) ([\d.]+) ([\d.]+)"', svg)
        self.assertIsNotNone(match, f"missing viewBox in {svg[:200]}")
        vb_w = float(match.group(3))
        vb_h = float(match.group(4))
        self.assertLess(vb_h, 600, "fallback SVG should crop to content height, not the 900px page")
        self.assertGreater(vb_w / vb_h, 1.5, "three-node pipeline should export as a wide strip")
        self.assertNotIn('fill="#0f172a"', svg, "fallback SVG must not paint an opaque full-page background")

    def test_fallback_svg_edge_labels_have_halo_for_readability(self):
        svg = self._render_fallback_svg(
            [
                {"id": "a", "label": "Ingest", "shape": "rounded"},
                {"id": "b", "label": "Process", "shape": "rounded"},
            ],
            [{"from": "a", "to": "b", "label": "Stream"}],
        )
        self.assertIn('paint-order="stroke"', svg)

    def test_fallback_svg_draws_infra_component_shapes(self):
        svg = self._render_fallback_svg(
            [
                {"id": "u", "label": "Client", "shape": "ellipse"},
                {"id": "db", "label": "Postgres", "shape": "cylinder"},
                {"id": "q", "label": "Queue", "shape": "hexagon"},
                {"id": "ext", "label": "Stripe", "shape": "cloud"},
            ],
            [{"from": "u", "to": "db"}],
        )
        self.assertIn("<ellipse", svg, "ellipse shape should render as an SVG ellipse")
        self.assertIn("<polygon", svg, "hexagon shape should render as an SVG polygon")
        self.assertGreaterEqual(svg.count("<path"), 2, "cylinder and cloud should render as SVG paths")
        self.assertNotIn('rx="18"', svg, "no node in this spec should fall back to a generic rounded box")

    def test_fallback_svg_shape_strokes_differ_by_component(self):
        svg = self._render_fallback_svg(
            [
                {"id": "svc", "label": "API", "shape": "rounded"},
                {"id": "db", "label": "Postgres", "shape": "cylinder"},
            ],
            [{"from": "svc", "to": "db"}],
        )
        self.assertIn('stroke="#38bdf8"', svg)
        self.assertIn('stroke="#34d399"', svg, "data stores should use a distinct accent stroke")

    def test_fallback_svg_routes_edges_around_intermediate_nodes(self):
        svg = self._render_fallback_svg(
            [
                {"id": "a", "label": "Left", "shape": "rounded"},
                {"id": "b", "label": "Middle", "shape": "rounded"},
                {"id": "c", "label": "Right", "shape": "rounded"},
            ],
            [{"from": "a", "to": "c"}, {"from": "b", "to": "c"}],
        )
        self.assertIn("<path d=\"M", svg)
        self.assertIn(" Q ", svg)


if __name__ == "__main__":
    unittest.main()
