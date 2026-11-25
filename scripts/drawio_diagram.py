#!/usr/bin/env python3
"""Build draw.io diagram assets from a structured JSON spec."""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


PAGE_PRESETS: dict[str, tuple[int, int]] = {
    "16:9": (1600, 900),
    "4:3": (1024, 768),
    "a4": (827, 1169),
    "letter": (850, 1100),
    "square": (800, 800),
}

SHAPE_STYLES: dict[str, str] = {
    "rectangle": "rounded=0;whiteSpace=wrap;html=1;spacing=8;fillColor=#dae8fc;strokeColor=#6c8ebf;fontSize=18;strokeWidth=2;",
    "rounded": "rounded=1;whiteSpace=wrap;html=1;spacing=8;fillColor=#dae8fc;strokeColor=#6c8ebf;fontSize=18;strokeWidth=2;",
    "process": "shape=process;whiteSpace=wrap;html=1;spacing=8;fillColor=#d5e8d4;strokeColor=#82b366;fontSize=18;strokeWidth=2;",
    "ellipse": "ellipse;whiteSpace=wrap;html=1;spacing=8;fillColor=#f8cecc;strokeColor=#b85450;fontSize=18;strokeWidth=2;",
    "diamond": "rhombus;whiteSpace=wrap;html=1;spacing=8;fillColor=#fff2cc;strokeColor=#d6b656;fontSize=18;strokeWidth=2;",
    "triangle": "triangle;whiteSpace=wrap;html=1;spacing=8;fillColor=#ffe6cc;strokeColor=#d79b00;fontSize=18;strokeWidth=2;",
    "hexagon": "shape=hexagon;perimeter=hexagonPerimeter2;whiteSpace=wrap;html=1;spacing=8;fillColor=#e1d5e7;strokeColor=#9673a6;fontSize=18;strokeWidth=2;",
    "cylinder": "shape=cylinder3;whiteSpace=wrap;html=1;spacing=8;boundedLbl=1;backgroundOutline=1;size=15;fillColor=#d5e8d4;strokeColor=#82b366;fontSize=18;strokeWidth=2;",
    "cloud": "ellipse;shape=cloud;whiteSpace=wrap;html=1;spacing=8;fillColor=#fff2cc;strokeColor=#d6b656;fontSize=18;strokeWidth=2;",
    "note": "shape=note;whiteSpace=wrap;html=1;spacing=8;backgroundOutline=1;size=15;fillColor=#fff2cc;strokeColor=#d6b656;fontSize=16;",
    "text": "text;html=1;align=center;verticalAlign=middle;resizable=0;points=[];autosize=1;spacing=8;fontSize=20;fontStyle=1;",
}

EDGE_STYLES: dict[str, str] = {
    "straight": "edgeStyle=none;rounded=0;jumpStyle=gap;jumpSize=15;strokeWidth=2.5;strokeColor=#ffffff;fontSize=12;fontColor=#e0e0e0;labelBackgroundColor=#2a2a2a;labelBorderColor=none;endArrow=classic;endFill=1;",
    "orthogonal": "edgeStyle=orthogonalEdgeStyle;rounded=1;jumpStyle=gap;jumpSize=15;orthogonalLoop=1;jettySize=auto;html=1;strokeWidth=2.5;strokeColor=#ffffff;fontSize=12;fontColor=#e0e0e0;labelBackgroundColor=#2a2a2a;labelBorderColor=none;endArrow=classic;endFill=1;",
    "curved": "edgeStyle=orthogonalEdgeStyle;curved=1;rounded=1;jumpStyle=gap;jumpSize=15;orthogonalLoop=1;jettySize=auto;html=1;strokeWidth=2.5;strokeColor=#ffffff;fontSize=12;fontColor=#e0e0e0;labelBackgroundColor=#2a2a2a;labelBorderColor=none;endArrow=classic;endFill=1;",
}

EXPORT_FORMATS = {"svg", "png", "pdf"}


def _style_to_dict(style_text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for part in style_text.split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            key, value = part.split("=", 1)
            parsed[key] = value
        else:
            parsed[part] = ""
    return parsed


def _dict_to_style(style_map: dict[str, str]) -> str:
    return ";".join(f"{key}={value}" if value != "" else key for key, value in style_map.items()) + ";"


def _merge_style(base_style: str, extra_style: Any) -> str:
    if not extra_style:
        return base_style
    if isinstance(extra_style, str):
        return base_style + extra_style.strip().rstrip(";") + ";"
    if isinstance(extra_style, dict):
        merged = _style_to_dict(base_style)
        for key, value in extra_style.items():
            merged[str(key)] = str(value)
        return _dict_to_style(merged)
    raise ValueError("style must be a string or object")


def _safe_name(value: str, default: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip()).strip("-._")
    return cleaned or default


def _new_id(prefix: str) -> str:
    return f"{prefix}_{int(time.time() * 1000000)}"


def _resolve_page(spec: dict[str, Any]) -> tuple[int, int]:
    page = spec.get("page")
    if isinstance(page, dict):
        width = int(page.get("width", 0) or 0)
        height = int(page.get("height", 0) or 0)
        if width > 0 and height > 0:
            return width, height
    preset = str(spec.get("preset", "16:9")).strip() or "16:9"
    return PAGE_PRESETS.get(preset, PAGE_PRESETS["16:9"])


def _find_drawio_binary() -> str | None:
    env_value = os.environ.get("DRAWIO_BIN", "").strip()
    candidates = []
    if env_value:
        candidates.append(env_value)
    candidates.extend(["drawio", "draw.io", "/Applications/draw.io.app/Contents/MacOS/draw.io"])
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    return None


def _make_base_xml(page_width: int, page_height: int) -> ET.Element:
    mxfile = ET.Element("mxfile")
    mxfile.set("host", "n8n-bridge")
    mxfile.set("agent", "drawio-diagram/1.0.0")

    diagram = ET.SubElement(mxfile, "diagram")
    diagram.set("id", _new_id("diagram"))
    diagram.set("name", "Page-1")

    model = ET.SubElement(diagram, "mxGraphModel")
    model.set("dx", "1200")
    model.set("dy", "800")
    model.set("grid", "1")
    model.set("gridSize", "10")
    model.set("guides", "1")
    model.set("tooltips", "1")
    model.set("connect", "1")
    model.set("arrows", "1")
    model.set("fold", "1")
    model.set("page", "1")
    model.set("pageScale", "1")
    model.set("pageWidth", str(page_width))
    model.set("pageHeight", str(page_height))
    model.set("math", "0")
    model.set("shadow", "0")

    root = ET.SubElement(model, "root")
    cell0 = ET.SubElement(root, "mxCell")
    cell0.set("id", "0")
    cell1 = ET.SubElement(root, "mxCell")
    cell1.set("id", "1")
    cell1.set("parent", "0")
    return mxfile


def _add_cell(root: ET.Element, cell_id: str, value: str, style: str, *, vertex: bool = False, edge: bool = False, parent: str = "1", x: float | None = None, y: float | None = None, width: float | None = None, height: float | None = None, source: str | None = None, target: str | None = None) -> None:
    cell = ET.SubElement(root, "mxCell")
    cell.set("id", cell_id)
    cell.set("value", value)
    cell.set("style", style)
    cell.set("parent", parent)
    if vertex:
        cell.set("vertex", "1")
    if edge:
        cell.set("edge", "1")
    if source:
        cell.set("source", source)
    if target:
        cell.set("target", target)

    geometry = ET.SubElement(cell, "mxGeometry")
    geometry.set("as", "geometry")
    if edge:
        geometry.set("relative", "1")
    else:
        geometry.set("x", str(x or 0))
        geometry.set("y", str(y or 0))
        geometry.set("width", str(width or 0))
        geometry.set("height", str(height or 0))


def _add_export_padding(root: ET.Element, page_width: int, page_height: int) -> None:
    padding = 60
    _add_cell(
        root,
        _new_id("exportpad"),
        "",
        "rounded=0;whiteSpace=wrap;html=1;fillOpacity=0;strokeOpacity=0;",
        vertex=True,
        x=padding,
        y=padding,
        width=max(1, page_width - padding * 2),
        height=max(1, page_height - padding * 2),
    )


def _default_position(
    index: int,
    total_nodes: int,
    page_width: int,
    page_height: int,
    title_offset: int,
    node_width: float,
    node_height: float,
) -> tuple[int, int]:
    outer_margin_x = max(240, int(page_width * 0.16))
    outer_margin_y = max(180, int(page_height * 0.20))
    left_x = outer_margin_x
    right_x = max(left_x + 160, int(page_width - node_width - outer_margin_x))
    center_x = int((page_width - node_width) / 2)

    # Increase top margin so nodes don't crowd below the title
    top_y = max(title_offset + 160, outer_margin_y)
    # Ensure bottom row has enough breathing room from both top row and page edge
    natural_bottom = int(page_height - node_height - outer_margin_y)
    min_bottom = int(top_y + node_height * 1.6 + 100)
    bottom_y = max(min_bottom, natural_bottom)
    middle_y = int((top_y + bottom_y) / 2)

    if total_nodes <= 2:
        # Side-by-side in the vertical centre
        slots: list[tuple[int, int]] = [(left_x, middle_y), (right_x, middle_y)]
    elif total_nodes == 3:
        # Linear left-to-right flow: clean pipeline A → B → C
        # Calculate equal third-width positions
        usable_width = page_width - 2 * outer_margin_x - int(node_width)
        step = usable_width // 2
        mid_x = left_x + step
        slots = [(left_x, middle_y), (mid_x, middle_y), (right_x, middle_y)]
    elif total_nodes == 4:
        # 2×2 grid with guaranteed row gap
        slots = [(left_x, top_y), (right_x, top_y), (left_x, bottom_y), (right_x, bottom_y)]
    else:
        # For ≥5 nodes: top-right, centre-middle, bottom-left, bottom-right, then overflow
        slots = [(left_x, top_y), (right_x, top_y), (center_x, middle_y), (left_x, bottom_y), (right_x, bottom_y)]

    if index < len(slots):
        return slots[index]

    # Overflow fallback: dynamic column spacing based on page width
    columns = 2
    avail_col_width = max(int(page_width - 2 * outer_margin_x - node_width), int(node_width + 120))
    col_step = avail_col_width // max(1, columns - 1)
    col_step = max(col_step, int(node_width + 100))
    row_step = max(int(node_height + 120), 260)
    column = index % columns
    row = index // columns
    return (
        left_x + column * col_step,
        top_y + row * row_step,
    )


def _extract_font_size(style: str) -> float:
    props = _style_to_dict(style)
    try:
        return float(props.get("fontSize", "18"))
    except (ValueError, TypeError):
        return 18.0


def _extract_spacing(style: str) -> float:
    props = _style_to_dict(style)
    try:
        return float(props.get("spacing", "8"))
    except (ValueError, TypeError):
        return 8.0


_CHAR_WIDTH_FACTOR = 0.6
_MAX_NODE_WIDTH = 400.0
_LINE_HEIGHT_FACTOR = 1.4
_FALLBACK_NODE_FONT_SIZE = 26.0


def _autosize_node(label: str, width: float, height: float, style: str) -> tuple[str, float, float]:
    if not label or " " not in label:
        return label, width, height
    font_size = max(_extract_font_size(style), _FALLBACK_NODE_FONT_SIZE)
    spacing = _extract_spacing(style)
    usable = width - 2 * spacing
    if usable <= 0:
        return label, width, height
    char_w = font_size * _CHAR_WIDTH_FACTOR
    est_width = len(label) * char_w
    if est_width <= usable:
        return label, width, height
    target_w = min(max(width, est_width), _MAX_NODE_WIDTH)
    target_usable = target_w - 2 * spacing
    max_chars = max(1, int(target_usable / char_w))
    words = label.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        if current and len(current) + 1 + len(word) > max_chars:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    if current:
        lines.append(current)
    if len(lines) <= 1:
        return label, width, height
    new_label = "<br>".join(lines)
    line_h = font_size * _LINE_HEIGHT_FACTOR
    base_h = font_size + 2 * spacing
    needed_h = base_h + len(lines) * line_h
    new_height = max(height, needed_h)
    new_width = max(width, target_w)
    return new_label, new_width, new_height


def _build_drawio(payload: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    spec = payload.get("spec")
    if not isinstance(spec, dict):
        raise ValueError("spec is required and must be an object")

    nodes = spec.get("nodes", [])
    edges = spec.get("edges", [])
    if not isinstance(nodes, list):
        raise ValueError("spec.nodes must be an array")
    if not isinstance(edges, list):
        raise ValueError("spec.edges must be an array")
    if not nodes:
        raise ValueError("spec.nodes must contain at least one node")

    base_name = _safe_name(str(payload.get("base_name", "diagram")), "diagram")
    output_dir = Path(str(payload.get("output_dir", "")).strip() or ".").resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    page_width, page_height = _resolve_page(spec)
    root_xml = _make_base_xml(page_width, page_height)
    root = root_xml.find("diagram/mxGraphModel/root")
    if root is None:
        raise RuntimeError("failed to build draw.io root")

    title = str(spec.get("title", "")).strip()
    title_offset = 0
    if title:
        title_offset = 70
        title_x = max(20, (page_width - 760) // 2)
        _add_cell(
            root,
            _new_id("title"),
            title,
            _merge_style(SHAPE_STYLES["text"], {"fontSize": "28"}),
            vertex=True,
            x=title_x,
            y=20,
            width=min(760, page_width - 40),
            height=40,
        )

    _add_export_padding(root, page_width, page_height)

    node_id_map: dict[str, str] = {}
    used_cell_ids: set[str] = set()
    total_nodes = len(nodes)
    for index, raw_node in enumerate(nodes):
        if not isinstance(raw_node, dict):
            raise ValueError("each spec.nodes item must be an object")
        node_name = str(raw_node.get("id", "")).strip() or f"node-{index + 1}"
        cell_id = _safe_name(node_name, f"node-{index + 1}")
        if cell_id in used_cell_ids:
            raise ValueError(f"duplicate node id: {node_name}")
        shape = str(raw_node.get("shape", "rounded")).strip() or "rounded"
        base_style = SHAPE_STYLES.get(shape, shape if ";" in shape else SHAPE_STYLES["rounded"])
        x = raw_node.get("x")
        y = raw_node.get("y")
        width = float(raw_node.get("width", 240))
        height = float(raw_node.get("height", 90))
        merged_style = _merge_style(base_style, raw_node.get("style"))
        label = str(raw_node.get("label", node_name))
        label, width, height = _autosize_node(label, width, height, merged_style)
        if x is None or y is None:
            x, y = _default_position(index, total_nodes, page_width, page_height, title_offset, width, height)
        _add_cell(
            root,
            cell_id,
            label,
            merged_style,
            vertex=True,
            x=float(x),
            y=float(y),
            width=width,
            height=height,
        )
        node_id_map[node_name] = cell_id
        used_cell_ids.add(cell_id)

    for index, raw_edge in enumerate(edges):
        if not isinstance(raw_edge, dict):
            raise ValueError("each spec.edges item must be an object")
        source_name = str(raw_edge.get("from", "")).strip()
        target_name = str(raw_edge.get("to", "")).strip()
        if not source_name or not target_name:
            raise ValueError("each edge requires from and to")
        if source_name not in node_id_map or target_name not in node_id_map:
            raise ValueError(f"edge references unknown node: {source_name} -> {target_name}")
        edge_style = str(raw_edge.get("style", "orthogonal")).strip() or "orthogonal"
        base_style = EDGE_STYLES.get(edge_style, edge_style if ";" in edge_style else EDGE_STYLES["orthogonal"])
        label = str(raw_edge.get("label", "")).strip()
        _add_cell(
            root,
            _new_id(f"edge{index + 1}"),
            label,
            _merge_style(base_style, raw_edge.get("style_overrides")),
            edge=True,
            source=node_id_map[source_name],
            target=node_id_map[target_name],
        )

    drawio_path = output_dir / f"{base_name}.drawio"
    tree = ET.ElementTree(root_xml)
    ET.indent(tree, space="  ")
    tree.write(drawio_path, xml_declaration=True, encoding="utf-8")

    summary = {
        "node_count": len(nodes),
        "edge_count": len(edges),
        "page": {"width": page_width, "height": page_height},
        "title": title,
    }
    return drawio_path, summary


def _export_diagram(drawio_path: Path, output_dir: Path, base_name: str, export_formats: list[str]) -> tuple[dict[str, str], list[str], bool]:
    exports: dict[str, str] = {}
    warnings: list[str] = []
    drawio_binary = _find_drawio_binary()
    if not drawio_binary:
        if "svg" in export_formats:
            svg_path = output_dir / f"{base_name}.svg"
            _write_fallback_svg(drawio_path, svg_path)
            exports["svg"] = str(svg_path)
            warnings.append("draw.io CLI not found; generated fallback SVG from .drawio source")
        else:
            warnings.append("draw.io CLI not found; created .drawio source only")
        return exports, warnings, False

    use_xvfb = not os.environ.get("DISPLAY") and shutil.which("xvfb-run") is not None
    used_drawio_cli = False
    drawio_dir = str(Path(drawio_binary).resolve().parent)
    env = os.environ.copy()
    existing_ld_path = env.get("LD_LIBRARY_PATH", "").strip()
    env["LD_LIBRARY_PATH"] = drawio_dir if not existing_ld_path else f"{drawio_dir}:{existing_ld_path}"
    for fmt in export_formats:
        output_path = output_dir / f"{base_name}.{fmt}"
        cmd: list[str] = []
        if use_xvfb:
            cmd.extend(["xvfb-run", "-a"])
        # Scale diagram explicitly by 4.0x to significantly improve resolution and legibility on video
        cmd.extend([drawio_binary, "-x", "-s", "4.0", "-f", fmt, "-o", str(output_path), str(drawio_path)])
        if fmt == "png":
            cmd.append("-t")
        if fmt == "svg":
            cmd.extend(["--svg-theme", "light", "-e"])
        result = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=120, env=env)
        if result.returncode != 0 or not output_path.exists():
            stderr = (result.stderr or result.stdout or "export failed").strip()
            warnings.append(f"{fmt} export failed: {stderr[-300:]}")
            continue
        exports[fmt] = str(output_path)
        used_drawio_cli = True
    return exports, warnings, used_drawio_cli


def _split_svg_label(value: str) -> list[str]:
    label = re.sub(r"<br\s*/?>", "\n", str(value), flags=re.IGNORECASE)
    lines = [part.strip() for part in label.split("\n") if part.strip()]
    return lines or [""]


def _append_svg_text(
    lines: list[str],
    output: list[str],
    *,
    x: float,
    y: float,
    fill: str,
    font_size: int,
    font_weight: int,
    halo: bool = False,
) -> None:
    # A dark stroke halo keeps labels legible when they sit on top of edges.
    halo_attrs = ' stroke="#0b1220" stroke-width="8" stroke-linejoin="round" paint-order="stroke"' if halo else ""
    if len(lines) == 1:
        label = html.escape(lines[0])
        output.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="middle" fill="{fill}" font-size="{font_size}" font-weight="{font_weight}"{halo_attrs}>{label}</text>')
        return

    line_height = font_size * 1.2
    start_y = y - ((len(lines) - 1) * line_height / 2)
    output.append(f'<text x="{x:.1f}" y="{start_y:.1f}" text-anchor="middle" fill="{fill}" font-size="{font_size}" font-weight="{font_weight}"{halo_attrs}>')
    for index, raw_line in enumerate(lines):
        label = html.escape(raw_line)
        dy = 0 if index == 0 else line_height
        output.append(f'<tspan x="{x:.1f}" dy="{dy:.1f}">{label}</tspan>')
    output.append("</text>")


def _edge_anchor_points(source: dict[str, Any], target: dict[str, Any]) -> tuple[float, float, float, float]:
    if target["x"] >= source["x"] + source["width"]:
        return (
            source["x"] + source["width"],
            source["y"] + source["height"] / 2,
            target["x"],
            target["y"] + target["height"] / 2,
        )
    if source["x"] >= target["x"] + target["width"]:
        return (
            source["x"],
            source["y"] + source["height"] / 2,
            target["x"] + target["width"],
            target["y"] + target["height"] / 2,
        )
    if target["y"] >= source["y"] + source["height"]:
        return (
            source["x"] + source["width"] / 2,
            source["y"] + source["height"],
            target["x"] + target["width"] / 2,
            target["y"],
        )
    return (
        source["x"] + source["width"] / 2,
        source["y"],
        target["x"] + target["width"] / 2,
        target["y"] + target["height"],
    )


def _segment_crosses_rect(x1: float, y1: float, x2: float, y2: float, rects: list[tuple[float, float, float, float]]) -> bool:
    samples = 24
    for rx, ry, rw, rh in rects:
        left, top, right, bottom = rx - 6, ry - 6, rx + rw + 6, ry + rh + 6
        for step in range(1, samples):
            t = step / samples
            px = x1 + (x2 - x1) * t
            py = y1 + (y2 - y1) * t
            if left < px < right and top < py < bottom:
                return True
    return False


_FALLBACK_SHAPE_STROKES = {
    "rounded": "#38bdf8",
    "process": "#38bdf8",
    "cylinder": "#34d399",
    "hexagon": "#c084fc",
    "cloud": "#fbbf24",
    "ellipse": "#f472b6",
    "diamond": "#f59e0b",
    "note": "#fbbf24",
}


def _fallback_shape_from_style(style: str) -> str:
    text = style or ""
    if "shape=cylinder" in text:
        return "cylinder"
    if "shape=cloud" in text:
        return "cloud"
    if "shape=hexagon" in text:
        return "hexagon"
    if "rhombus" in text:
        return "diamond"
    if "shape=process" in text:
        return "process"
    if "shape=note" in text:
        return "note"
    if text.startswith("ellipse"):
        return "ellipse"
    return "rounded"


def _fallback_node_markup(shape: str, x: float, y: float, w: float, h: float) -> list[str]:
    """Draw infra-style component silhouettes so diagrams read as real systems."""
    stroke = _FALLBACK_SHAPE_STROKES.get(shape, "#38bdf8")
    fill = "#111827"
    common = f'fill="{fill}" stroke="{stroke}" stroke-width="3"'
    if shape == "cylinder":
        ry = min(18.0, h * 0.18)
        cx = x + w / 2
        return [
            f'<path d="M {x:.1f} {y + ry:.1f} A {w / 2:.1f} {ry:.1f} 0 0 1 {x + w:.1f} {y + ry:.1f} '
            f'L {x + w:.1f} {y + h - ry:.1f} A {w / 2:.1f} {ry:.1f} 0 0 1 {x:.1f} {y + h - ry:.1f} Z" {common} />',
            f'<ellipse cx="{cx:.1f}" cy="{y + ry:.1f}" rx="{w / 2:.1f}" ry="{ry:.1f}" {common} />',
        ]
    if shape == "cloud":
        return [
            f'<path d="M {x + 0.22 * w:.1f} {y + 0.85 * h:.1f} '
            f'A {0.18 * w:.1f} {0.28 * h:.1f} 0 0 1 {x + 0.18 * w:.1f} {y + 0.40 * h:.1f} '
            f'A {0.22 * w:.1f} {0.34 * h:.1f} 0 0 1 {x + 0.55 * w:.1f} {y + 0.22 * h:.1f} '
            f'A {0.20 * w:.1f} {0.30 * h:.1f} 0 0 1 {x + 0.86 * w:.1f} {y + 0.46 * h:.1f} '
            f'A {0.15 * w:.1f} {0.22 * h:.1f} 0 0 1 {x + 0.82 * w:.1f} {y + 0.85 * h:.1f} Z" {common} />'
        ]
    if shape == "hexagon":
        inset = min(28.0, w * 0.18)
        points = (
            f"{x + inset:.1f},{y:.1f} {x + w - inset:.1f},{y:.1f} {x + w:.1f},{y + h / 2:.1f} "
            f"{x + w - inset:.1f},{y + h:.1f} {x + inset:.1f},{y + h:.1f} {x:.1f},{y + h / 2:.1f}"
        )
        return [f'<polygon points="{points}" {common} />']
    if shape == "diamond":
        points = f"{x + w / 2:.1f},{y:.1f} {x + w:.1f},{y + h / 2:.1f} {x + w / 2:.1f},{y + h:.1f} {x:.1f},{y + h / 2:.1f}"
        return [f'<polygon points="{points}" {common} />']
    if shape == "ellipse":
        return [f'<ellipse cx="{x + w / 2:.1f}" cy="{y + h / 2:.1f}" rx="{w / 2:.1f}" ry="{h / 2:.1f}" {common} />']
    if shape == "process":
        bar = min(12.0, w * 0.08)
        return [
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" {common} />',
            f'<line x1="{x + bar:.1f}" y1="{y:.1f}" x2="{x + bar:.1f}" y2="{y + h:.1f}" stroke="{stroke}" stroke-width="2" />',
            f'<line x1="{x + w - bar:.1f}" y1="{y:.1f}" x2="{x + w - bar:.1f}" y2="{y + h:.1f}" stroke="{stroke}" stroke-width="2" />',
        ]
    return [f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="18" {common} />']


def _write_fallback_svg(drawio_path: Path, svg_path: Path) -> None:
    tree = ET.parse(drawio_path)
    model = tree.find("diagram/mxGraphModel")
    if model is None:
        raise ValueError("draw.io source is missing mxGraphModel")

    cells = model.findall("root/mxCell")
    vertices: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []

    for cell in cells:
        cell_id = cell.get("id", "")
        value = cell.get("value", "")
        geometry = cell.find("mxGeometry")
        if not cell_id or geometry is None:
            continue
        if cell.get("vertex") == "1" and value:
            vertices[cell_id] = {
                "value": value,
                "style": cell.get("style", ""),
                "x": float(geometry.get("x", "0")),
                "y": float(geometry.get("y", "0")),
                "width": float(geometry.get("width", "0")),
                "height": float(geometry.get("height", "0")),
            }
        elif cell.get("edge") == "1":
            edges.append(
                {
                    "value": value,
                    "source": cell.get("source", ""),
                    "target": cell.get("target", ""),
                }
            )

    title_vertices = [v for v in vertices.values() if "text;" in str(v["style"])]
    content_vertices = [v for v in vertices.values() if "text;" not in str(v["style"])]

    if content_vertices:
        min_x = min(v["x"] for v in content_vertices)
        min_y = min(v["y"] for v in content_vertices)
        max_x = max(v["x"] + v["width"] for v in content_vertices)
        max_y = max(v["y"] + v["height"] for v in content_vertices)
    else:
        min_x, min_y = 0.0, 0.0
        max_x = float(model.get("pageWidth", "1600"))
        max_y = float(model.get("pageHeight", "900"))

    top_extent = min_y
    edge_lines: list[str] = []
    vertex_markup: list[str] = []
    edge_label_markup: list[str] = []

    content_rects = [(v["x"], v["y"], v["width"], v["height"]) for v in content_vertices]
    placed_label_rects: list[tuple[float, float, float, float]] = []

    def _rect_overlaps_any(rx: float, ry: float, rw: float, rh: float, rects: list[tuple[float, float, float, float]], pad: float = 6.0) -> bool:
        for ox, oy, ow, oh in rects:
            if rx < ox + ow + pad and rx + rw + pad > ox and ry < oy + oh + pad and ry + rh + pad > oy:
                return True
        return False

    for edge in edges:
        source = vertices.get(str(edge["source"]))
        target = vertices.get(str(edge["target"]))
        if not source or not target:
            continue
        x1, y1, x2, y2 = _edge_anchor_points(source, target)
        mid_x = (x1 + x2) / 2
        obstacle_rects = [
            rect
            for rect in content_rects
            if rect != (source["x"], source["y"], source["width"], source["height"])
            and rect != (target["x"], target["y"], target["width"], target["height"])
        ]
        if _segment_crosses_rect(x1, y1, x2, y2, obstacle_rects):
            # Arc over intermediate nodes instead of drawing through them.
            ctrl_y = min(y1, y2) - 150
            apex_y = 0.25 * y1 + 0.5 * ctrl_y + 0.25 * y2
            top_extent = min(top_extent, apex_y)
            edge_lines.append(
                f'<path d="M {x1:.1f} {y1:.1f} Q {mid_x:.1f} {ctrl_y:.1f} {x2:.1f} {y2:.1f}" fill="none" '
                f'stroke="#38bdf8" stroke-width="5" marker-end="url(#arrow)" />'
            )
            label_y = apex_y - 14
        else:
            edge_lines.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="#38bdf8" stroke-width="5" marker-end="url(#arrow)" />'
            )
            label_y = (y1 + y2) / 2 - 12
        if edge["value"]:
            label_lines = _split_svg_label(str(edge["value"]))
            est_w = max(48.0, max((len(line) for line in label_lines), default=1) * 14.0 + 16.0)
            est_h = max(28.0, len(label_lines) * 27.0 + 10.0)
            chosen_y = label_y
            for dy in (0.0, -32.0, 32.0, -60.0, 60.0, -90.0, 90.0):
                cand_y = label_y + dy
                cand_rect = (mid_x - est_w / 2.0, cand_y - est_h / 2.0 - 8.0, est_w, est_h)
                if not _rect_overlaps_any(*cand_rect, content_rects) and not _rect_overlaps_any(*cand_rect, placed_label_rects):
                    chosen_y = cand_y
                    placed_label_rects.append(cand_rect)
                    break
            else:
                placed_label_rects.append((mid_x - est_w / 2.0, chosen_y - est_h / 2.0 - 8.0, est_w, est_h))
            top_extent = min(top_extent, chosen_y - est_h / 2.0 - 12.0)
            max_y = max(max_y, chosen_y + est_h / 2.0)
            min_x = min(min_x, mid_x - est_w / 2.0)
            max_x = max(max_x, mid_x + est_w / 2.0)
            _append_svg_text(
                label_lines,
                edge_label_markup,
                x=mid_x,
                y=chosen_y,
                fill="#bae6fd",
                font_size=22,
                font_weight=700,
                halo=True,
            )

    for vertex in content_vertices:
        label_lines = _split_svg_label(str(vertex["value"]))
        x = vertex["x"]
        y = vertex["y"]
        w = vertex["width"]
        h = vertex["height"]
        shape = _fallback_shape_from_style(str(vertex["style"]))
        vertex_markup.extend(_fallback_node_markup(shape, x, y, w, h))
        label_y = y + h / 2 + 8
        if shape == "cylinder":
            # Drop the label below the top ellipse so it stays inside the body.
            label_y = y + h / 2 + min(18.0, h * 0.18) / 2 + 8
        _append_svg_text(
            label_lines,
            vertex_markup,
            x=x + w / 2,
            y=label_y,
            fill="#f8fafc",
            font_size=26,
            font_weight=700,
        )

    body: list[str] = [*edge_lines, *vertex_markup, *edge_label_markup]

    # Anchor the title just above the diagram content so the exported image
    # stays tightly cropped instead of spanning the full page canvas.
    for title in title_vertices[:1]:
        title_y = top_extent - 46
        top_extent = title_y - 44
        _append_svg_text(
            _split_svg_label(str(title["value"])),
            body,
            x=(min_x + max_x) / 2,
            y=title_y,
            fill="#f8fafc",
            font_size=38,
            font_weight=800,
        )

    pad = 48
    vb_x = min_x - pad
    vb_y = top_extent - pad
    vb_w = max(1.0, (max_x + pad) - vb_x)
    vb_h = max(1.0, (max_y + pad) - vb_y)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb_x:.1f} {vb_y:.1f} {vb_w:.1f} {vb_h:.1f}" width="{vb_w:.0f}" height="{vb_h:.0f}">',
        "<defs>",
        '<marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth">',
        '<path d="M0,0 L0,6 L9,3 z" fill="#38bdf8" />',
        "</marker>",
        "</defs>",
        '<g font-family="Arial, Helvetica, sans-serif">',
    ]
    lines.extend(body)
    lines.extend(["</g>", "</svg>"])
    svg_path.write_text("\n".join(lines), encoding="utf-8")


def _parse_payload() -> dict[str, Any]:
    parser = argparse.ArgumentParser(description="Render draw.io assets from a structured JSON payload")
    parser.add_argument("--payload-json", required=True)
    args = parser.parse_args()
    payload = json.loads(args.payload_json)
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    return payload


def main() -> int:
    try:
        payload = _parse_payload()
        export_formats_raw = payload.get("export_formats", ["svg", "png"])
        if isinstance(export_formats_raw, str):
            export_formats = [part.strip() for part in export_formats_raw.split(",") if part.strip()]
        elif isinstance(export_formats_raw, list):
            export_formats = [str(part).strip() for part in export_formats_raw if str(part).strip()]
        else:
            raise ValueError("export_formats must be an array or comma-separated string")
        invalid_formats = sorted({fmt for fmt in export_formats if fmt not in EXPORT_FORMATS})
        if invalid_formats:
            raise ValueError(f"unsupported export format(s): {', '.join(invalid_formats)}")

        drawio_path, summary = _build_drawio(payload)
        exports, warnings, used_drawio_cli = _export_diagram(
            drawio_path,
            drawio_path.parent,
            drawio_path.stem,
            export_formats,
        )

        response = {
            "ok": True,
            "drawio_file": str(drawio_path),
            "exports": exports,
            "warnings": warnings,
            "used_drawio_cli": used_drawio_cli,
            "output_dir": str(drawio_path.parent),
            "requested_export_formats": export_formats,
            "diagram": summary,
        }
        json.dump(response, sys.stdout, ensure_ascii=True)
        sys.stdout.write("\n")
        return 0
    except Exception as exc:
        json.dump({"ok": False, "error": str(exc)}, sys.stdout, ensure_ascii=True)
        sys.stdout.write("\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
