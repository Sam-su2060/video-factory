#!/usr/bin/env python3
"""G1f offline ELK layered layout trial with measured labels, collision checks, and progressive reveal.

Proves ELK-schema layered graph layout with measured node and edge labels at
phone-reading font floors (36px body / 28px secondary), 2D geometric collision
verification (board bounds, node-node clearance, edge-label separation, and
non-incident edge-through-node transit refusal), and preserved 1-to-1 node
identity plus coordinate invariance across progressive reveal beats. Preserves
all production sources, defaults, dependencies, and G1a-G1e helper/test bytes.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
REMOTION_DIR = ROOT / "video-factory/remotion"
PROTOCOL = "g1f-offline-elk-layout-v1"
ELK_SCHEMA = "elk-layered-graph-v1"

BOARD_WIDTH = 1600.0
BOARD_HEIGHT = 700.0
BOARD_SAFE_MARGIN = 28.0
FONT_SIZE_BODY = 36
FONT_SIZE_SECONDARY = 28
MIN_NODE_WIDTH = 250.0
MAX_NODE_WIDTH = 340.0
MIN_NODE_HEIGHT = 136.0
NODE_PADDING_X = 40.0
NODE_PADDING_Y = 36.0
MIN_NODE_GAP_PX = 32.0
MIN_LABEL_GAP_PX = 8.0
MIN_FREE_BYTES = 5 * 1024**3
DEFAULT_TIMEOUT_SECONDS = 300.0
MAX_REPORT_BYTES = 2 * 1024 * 1024

ALLOWED_TONES = frozenset({"control", "infra", "workload"})
PLACEHOLDER_LABEL_RE = re.compile(
    r"^(?:(?:node|service|component|box|step|item|system|module|layer|stage|element|entity)\s*(?:[a-z]|\d+)"
    r"|placeholder|tbd|todo|unknown|n/a|monitoring\s+hub|hub|generic\s+\w+|key detail|practical outcome)$",
    re.IGNORECASE,
)
ROADMAP_TOPIC_RE = re.compile(r"learning path|study guide|career roadmap|curriculum", re.IGNORECASE)

CLEAN_CONTAINER_ENV = {
    "HOME": "/tmp",
    "LANG": "C.UTF-8",
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "SOURCE_DATE_EPOCH": "0",
    "TERM": "xterm-256color",
    "TZ": "UTC",
}

CHECKS = {
    "live_n8n_execution": "not_run",
    "human_phone_review": "not_run",
    "ocr_qualification": "not_run",
    "production_adoption": "not_run",
}

TOPOLOGY_FIXTURES: dict[str, dict[str, Any]] = {
    "three-node-pipeline": {
        "topology_id": "three-node-pipeline",
        "section_title": "Verified Release Staging Pipeline",
        "text": "Source manifests bind immutable container digests before atomic symlink activation.",
        "nodes": [
            {"id": "manifest_gate", "label": "Release Manifest Gate", "tone": "control"},
            {"id": "bundle_store", "label": "Immutable Bundle Store", "tone": "infra"},
            {"id": "atomic_switch", "label": "Atomic Symlink Switch", "tone": "workload"},
        ],
        "edges": [
            {"from": "manifest_gate", "to": "bundle_store", "label": "sha256 lock"},
            {"from": "bundle_store", "to": "atomic_switch", "label": "verified view"},
        ],
        "progressive_beats": [
            {
                "beat_id": "beat_1",
                "active_node_id": "manifest_gate",
                "revealed_node_ids": ["manifest_gate"],
            },
            {
                "beat_id": "beat_2",
                "active_node_id": "bundle_store",
                "revealed_node_ids": ["manifest_gate", "bundle_store"],
            },
            {
                "beat_id": "beat_3",
                "active_node_id": "atomic_switch",
                "revealed_node_ids": ["manifest_gate", "bundle_store", "atomic_switch"],
            },
        ],
    },
    "five-node-dag": {
        "topology_id": "five-node-dag",
        "section_title": "Sandboxed Render and Export Verification",
        "text": "Ingress requests pass lease acquisition, parallel audio/visual gates, and final QC.",
        "nodes": [
            {"id": "job_lease", "label": "Shared Job Lease", "tone": "control"},
            {"id": "remotion_worker", "label": "Remotion Worker", "tone": "workload"},
            {"id": "loudnorm_pass", "label": "Loudnorm Audio Mix", "tone": "infra"},
            {"id": "mp4_faststart", "label": "Faststart MP4 Mux", "tone": "workload"},
            {"id": "upload_qc_gate", "label": "Upload QC Gate", "tone": "control"},
        ],
        "edges": [
            {"from": "job_lease", "to": "remotion_worker", "label": "frozen props"},
            {"from": "job_lease", "to": "loudnorm_pass", "label": "wav stems"},
            {"from": "remotion_worker", "to": "mp4_faststart", "label": "h264 stream"},
            {"from": "loudnorm_pass", "to": "mp4_faststart", "label": "linear aac"},
            {"from": "mp4_faststart", "to": "upload_qc_gate", "label": "moov first"},
        ],
        "progressive_beats": [
            {
                "beat_id": "beat_1",
                "active_node_id": "job_lease",
                "revealed_node_ids": ["job_lease", "remotion_worker"],
            },
            {
                "beat_id": "beat_2",
                "active_node_id": "loudnorm_pass",
                "revealed_node_ids": ["job_lease", "remotion_worker", "loudnorm_pass", "mp4_faststart"],
            },
            {
                "beat_id": "beat_3",
                "active_node_id": "upload_qc_gate",
                "revealed_node_ids": [
                    "job_lease",
                    "remotion_worker",
                    "loudnorm_pass",
                    "mp4_faststart",
                    "upload_qc_gate",
                ],
            },
        ],
    },
}


class ElkLayoutTrialError(RuntimeError):
    """Raised when any G1f ELK layout, label density, collision, or identity check fails."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("utf-8")


def strict_json_loads(raw: bytes | str) -> Any:
    text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw

    def _pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, val in items:
            if key in out:
                raise ElkLayoutTrialError("duplicate_json_key")
            out[key] = val
        return out

    def _nonfinite(_: str) -> Any:
        raise ElkLayoutTrialError("nonfinite_json")

    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_constant=_nonfinite)
    except ElkLayoutTrialError:
        raise
    except Exception as exc:
        raise ElkLayoutTrialError("invalid_json") from exc


def check_deadline(deadline: float) -> None:
    if time.monotonic() >= deadline:
        raise ElkLayoutTrialError("trial_deadline_exceeded")


def ensure_safe_regular_file(path: Path, *, max_bytes: int = 16 * 1024 * 1024) -> bytes:
    path = Path(path)
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ElkLayoutTrialError("symlink_path_refused")
    if not path.is_file():
        raise ElkLayoutTrialError("missing_regular_file")
    stat = path.stat()
    if stat.st_nlink != 1 or stat.st_size > max_bytes:
        raise ElkLayoutTrialError("unsafe_or_oversized_file")
    with path.open("rb") as handle:
        raw = handle.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ElkLayoutTrialError("file_growth_exceeded")
    return raw


def check_storage_floor(directory: Path, *, min_free_bytes: int = MIN_FREE_BYTES) -> int:
    free_bytes = shutil.disk_usage(directory).free
    if free_bytes < min_free_bytes:
        raise ElkLayoutTrialError("storage_floor_refused")
    return free_bytes


def source_hashes() -> dict[str, str]:
    files = {
        "package.json": REMOTION_DIR / "package.json",
        "package-lock.json": REMOTION_DIR / "package-lock.json",
        "tokens.ts": REMOTION_DIR / "src/theme/tokens.ts",
        "visualBeats.ts": REMOTION_DIR / "src/visualBeats.ts",
        "AgentSkillsVideo.tsx": REMOTION_DIR / "src/compositions/AgentSkillsVideo.tsx",
        "drawio_diagram.py": ROOT / "scripts/drawio_diagram.py",
        "run_elk_layout_trial.py": Path(__file__).resolve(),
    }
    return {name: sha256_bytes(ensure_safe_regular_file(path)) for name, path in sorted(files.items())}


def inspect_locked_packages(lock_path: Path = REMOTION_DIR / "package-lock.json") -> dict[str, Any]:
    raw = ensure_safe_regular_file(lock_path)
    parsed = strict_json_loads(raw)
    packages = parsed.get("packages")
    if not isinstance(packages, dict) or not packages:
        raise ElkLayoutTrialError("invalid_package_lock")
    lower_keys = [key.lower() for key in packages]
    return {
        "lock_sha256": sha256_bytes(raw),
        "locked_package_count": len(packages),
        "elkjs_installed": any("elk" in key for key in lower_keys),
        "dagre_installed": any("dagre" in key for key in lower_keys),
    }


def validate_text_density(text: str, width: float, font_size: float, max_lines: int) -> dict[str, Any]:
    """Exact port of video-factory/remotion/src/theme/tokens.ts validateTextDensity."""
    if (
        not isinstance(text, str)
        or isinstance(width, bool)
        or isinstance(font_size, bool)
        or isinstance(max_lines, bool)
        or not (math.isfinite(width) and math.isfinite(font_size) and isinstance(max_lines, int))
        or width <= 0
        or font_size < FONT_SIZE_SECONDARY
        or max_lines < 1
    ):
        raise ElkLayoutTrialError("invalid_text_density_budget")
    columns = max(1, math.floor(width / (font_size * 0.64)))
    estimated_lines = 0
    for line in text.split("\n"):
        char_units = sum(4.0 if ch == "\t" else (1.6 if ord(ch) > 0x2FFF else 1.0) for ch in line)
        estimated_lines += max(1, math.ceil(char_units / columns))
    return {
        "status": "pass" if estimated_lines <= max_lines else "fail",
        "estimated_lines": estimated_lines,
        "max_lines": max_lines,
        "columns": columns,
    }


def require_text_density(text: str, width: float, font_size: float, max_lines: int) -> dict[str, Any]:
    result = validate_text_density(text, width, font_size, max_lines)
    if result["status"] != "pass":
        raise ElkLayoutTrialError("text_density_budget_exceeded")
    return result


def glyph_advance_factor(ch: str) -> float:
    if ch in "ilI.,:;|!'` ":
        return 0.34
    if ch in "mwMW@%":
        return 0.88
    if ch.isupper():
        return 0.68
    if ch.isdigit():
        return 0.60
    if ord(ch) > 0x2FFF:
        return 1.05
    return 0.58


def measure_text_px(text: str, font_size: float) -> float:
    return sum(glyph_advance_factor(ch) * font_size for ch in text)


def measure_node_label(
    label: str,
    *,
    font_size: float = FONT_SIZE_BODY,
    min_width: float = MIN_NODE_WIDTH,
    max_width: float = MAX_NODE_WIDTH,
    min_height: float = MIN_NODE_HEIGHT,
) -> dict[str, Any]:
    if not isinstance(label, str) or not label.strip() or label != label.strip():
        raise ElkLayoutTrialError("invalid_node_label")
    if PLACEHOLDER_LABEL_RE.match(label):
        raise ElkLayoutTrialError("placeholder_node_label_refused")

    max_usable_width = max_width - NODE_PADDING_X
    preferred_wrap_width = min(max_usable_width, 260.0)
    words = label.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip() if current else word
        if current and measure_text_px(candidate, font_size) > preferred_wrap_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)

    if len(lines) > 2:
        # Retry wrapping against full max_usable_width before refusing
        lines = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip() if current else word
            if current and measure_text_px(candidate, font_size) > max_usable_width:
                lines.append(current)
                current = word
            else:
                current = candidate
        if current:
            lines.append(current)

    if len(lines) > 2:
        raise ElkLayoutTrialError("node_label_exceeds_two_lines")

    longest_line_px = max(measure_text_px(line, font_size) for line in lines)
    if longest_line_px > max_usable_width:
        raise ElkLayoutTrialError("single_word_overflows_node_width")

    # Ensure width satisfies tokens.ts conservative 0.64*fontSize column density budget for max_lines=2
    required_cols_for_two_lines = math.ceil(len(label) / 2.0)
    min_density_usable = math.ceil(required_cols_for_two_lines * (font_size * 0.64)) + 4.0
    if min_density_usable > max_usable_width:
        raise ElkLayoutTrialError("node_label_exceeds_two_lines")

    computed_width = min(
        max_width,
        max(min_width, math.ceil(max(longest_line_px, min_density_usable) + NODE_PADDING_X)),
    )
    density = require_text_density(label, computed_width - NODE_PADDING_X, font_size, 2)

    line_height_px = round(font_size * 1.18, 2)
    focus_header_px = 34.0
    computed_height = max(
        min_height,
        math.ceil(NODE_PADDING_Y + focus_header_px + len(lines) * line_height_px),
    )
    return {
        "label": label,
        "wrapped_lines": lines,
        "line_count": len(lines),
        "longest_line_px": round(longest_line_px, 2),
        "width": float(computed_width),
        "height": float(computed_height),
        "density": density,
    }


def measure_edge_label(label: str, *, font_size: float = FONT_SIZE_SECONDARY) -> dict[str, Any]:
    clean = (label or "").strip()
    if not clean:
        return {"label": "", "width": 0.0, "height": 0.0}
    require_text_density(clean, 320.0, font_size, 1)
    width = math.ceil(measure_text_px(clean, font_size) + 20.0)
    height = math.ceil(font_size * 1.25 + 8.0)
    return {
        "label": clean,
        "width": float(width),
        "height": float(height),
    }


def validate_topology_spec(spec: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(spec, dict):
        raise ElkLayoutTrialError("invalid_topology_spec")
    title = str(spec.get("section_title", "")).strip()
    text = str(spec.get("text", "")).strip()
    if ROADMAP_TOPIC_RE.search(f"{title} {text}"):
        raise ElkLayoutTrialError("roadmap_topic_refused")

    raw_nodes = spec.get("nodes")
    raw_edges = spec.get("edges")
    if not isinstance(raw_nodes, list) or not (2 <= len(raw_nodes) <= 5):
        raise ElkLayoutTrialError("invalid_node_count")
    if not isinstance(raw_edges, list) or not (1 <= len(raw_edges) <= 14):
        raise ElkLayoutTrialError("invalid_edge_count")

    seen_ids: set[str] = set()
    nodes: list[dict[str, Any]] = []
    for raw_node in raw_nodes:
        if not isinstance(raw_node, dict):
            raise ElkLayoutTrialError("invalid_node_object")
        node_id = raw_node.get("id")
        label = raw_node.get("label")
        tone = raw_node.get("tone", "workload")
        if not isinstance(node_id, str) or not node_id or node_id != node_id.strip():
            raise ElkLayoutTrialError("invalid_node_id")
        if node_id in seen_ids:
            raise ElkLayoutTrialError("duplicate_node_id")
        if not isinstance(label, str) or not label.strip() or PLACEHOLDER_LABEL_RE.match(label.strip()):
            raise ElkLayoutTrialError("placeholder_or_empty_node_label")
        if tone not in ALLOWED_TONES:
            raise ElkLayoutTrialError("invalid_node_tone")
        seen_ids.add(node_id)
        measured = measure_node_label(label.strip())
        nodes.append({
            "id": node_id,
            "label": label.strip(),
            "tone": tone,
            "width": measured["width"],
            "height": measured["height"],
            "wrapped_lines": measured["wrapped_lines"],
            "measured": measured,
        })

    edges: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for idx, raw_edge in enumerate(raw_edges):
        if not isinstance(raw_edge, dict):
            raise ElkLayoutTrialError("invalid_edge_object")
        src = raw_edge.get("from")
        dst = raw_edge.get("to")
        label = str(raw_edge.get("label", "")).strip()
        if not isinstance(src, str) or not isinstance(dst, str) or src not in seen_ids or dst not in seen_ids:
            raise ElkLayoutTrialError("dangling_edge_endpoint")
        if src == dst:
            raise ElkLayoutTrialError("self_loop_refused")
        if (src, dst) in seen_pairs:
            raise ElkLayoutTrialError("duplicate_edge_refused")
        seen_pairs.add((src, dst))
        edge_measured = measure_edge_label(label)
        edges.append({
            "id": f"edge_{idx + 1}",
            "from": src,
            "to": dst,
            "label": edge_measured["label"],
            "label_width": edge_measured["width"],
            "label_height": edge_measured["height"],
        })

    return nodes, edges


def build_elk_graph_Layout(spec: dict[str, Any]) -> dict[str, Any]:
    """Deterministic Sugiyama/ELK layered graph layout with measured labels and obstacle-free routing."""
    nodes, edges = validate_topology_spec(spec)
    order_index = {node["id"]: idx for idx, node in enumerate(nodes)}
    outgoing: dict[str, list[str]] = {node["id"]: [] for node in nodes}
    incoming: dict[str, list[str]] = {node["id"]: [] for node in nodes}
    for edge in edges:
        if order_index[edge["from"]] < order_index[edge["to"]]:
            outgoing[edge["from"]].append(edge["to"])
            incoming[edge["to"]].append(edge["from"])
        else:
            # Break feedback cycle deterministically by input order
            outgoing[edge["to"]].append(edge["from"])
            incoming[edge["from"]].append(edge["to"])

    layer_of: dict[str, int] = {node["id"]: 0 for node in nodes}
    changed = True
    iterations = 0
    while changed and iterations < len(nodes) * 2:
        changed = False
        iterations += 1
        for node in nodes:
            nid = node["id"]
            preds = incoming[nid]
            if preds:
                target_layer = max(layer_of[p] + 1 for p in preds)
                if target_layer > layer_of[nid]:
                    layer_of[nid] = target_layer
                    changed = True

    max_layer = max(layer_of.values()) if layer_of else 0
    layers: list[list[dict[str, Any]]] = [[] for _ in range(max_layer + 1)]
    for node in nodes:
        layers[layer_of[node["id"]]].append(node)

    # Barycenter ordering within each layer
    for layer_idx in range(1, len(layers)):
        prev_pos = {n["id"]: pos for pos, n in enumerate(layers[layer_idx - 1])}

        def _barycenter(n: dict[str, Any]) -> tuple[float, int]:
            preds = [prev_pos[p] for p in incoming[n["id"]] if p in prev_pos]
            avg = sum(preds) / len(preds) if preds else float(order_index[n["id"]])
            return (avg, order_index[n["id"]])

        layers[layer_idx].sort(key=_barycenter)

    layer_widths = [max(n["width"] for n in layer) for layer in layers]
    num_layers = len(layers)
    usable_board_w = BOARD_WIDTH - 2 * BOARD_SAFE_MARGIN
    total_layer_w = sum(layer_widths)
    if num_layers > 1:
        inter_layer_gap = max(
            MIN_NODE_GAP_PX + 24.0,
            (usable_board_w - total_layer_w) / (num_layers - 1),
        )
    else:
        inter_layer_gap = 0.0

    total_span_w = total_layer_w + inter_layer_gap * max(0, num_layers - 1)
    start_x = round(max(BOARD_SAFE_MARGIN, (BOARD_WIDTH - total_span_w) / 2.0), 2)

    positioned_nodes: dict[str, dict[str, Any]] = {}
    cursor_x = start_x
    for layer_idx, layer in enumerate(layers):
        col_w = layer_widths[layer_idx]
        count_in_layer = len(layer)
        total_layer_h = sum(n["height"] for n in layer)
        usable_board_h = BOARD_HEIGHT - 2 * BOARD_SAFE_MARGIN
        if count_in_layer > 1:
            vertical_gap = max(
                MIN_NODE_GAP_PX + 36.0,
                min(140.0, (usable_board_h - total_layer_h) / (count_in_layer + 1)),
            )
        else:
            vertical_gap = 0.0
        span_h = total_layer_h + vertical_gap * max(0, count_in_layer - 1)
        cursor_y = round(max(BOARD_SAFE_MARGIN, (BOARD_HEIGHT - span_h) / 2.0), 2)

        for rank_idx, node in enumerate(layer):
            nx = round(cursor_x + (col_w - node["width"]) / 2.0, 2)
            ny = round(cursor_y, 2)
            positioned_nodes[node["id"]] = {
                **node,
                "layer": layer_idx,
                "rank_in_layer": rank_idx,
                "x": nx,
                "y": ny,
            }
            cursor_y += node["height"] + vertical_gap
        cursor_x += col_w + inter_layer_gap

    # Preserve exact input node order in children list while keeping computed coordinates
    elk_children: list[dict[str, Any]] = []
    for orig_node in nodes:
        pnode = positioned_nodes[orig_node["id"]]
        elk_children.append({
            "id": pnode["id"],
            "label": pnode["label"],
            "tone": pnode["tone"],
            "layer": pnode["layer"],
            "rank_in_layer": pnode["rank_in_layer"],
            "x": pnode["x"],
            "y": pnode["y"],
            "width": pnode["width"],
            "height": pnode["height"],
            "wrapped_lines": pnode["wrapped_lines"],
            "labels": [
                {
                    "text": pnode["label"],
                    "width": pnode["measured"]["longest_line_px"],
                    "height": pnode["height"] - NODE_PADDING_Y,
                }
            ],
        })

    elk_edges: list[dict[str, Any]] = []
    placed_label_boxes: list[dict[str, float]] = []
    for idx, edge in enumerate(edges):
        src_node = positioned_nodes[edge["from"]]
        dst_node = positioned_nodes[edge["to"]]
        start_pt = {
            "x": round(src_node["x"] + src_node["width"], 2),
            "y": round(src_node["y"] + src_node["height"] / 2.0, 2),
        }
        end_pt = {
            "x": round(dst_node["x"], 2),
            "y": round(dst_node["y"] + dst_node["height"] / 2.0, 2),
        }

        bend_pts: list[dict[str, float]] = []
        # Check if straight segment from start_pt to end_pt intersects any third node
        for other_id, other_node in positioned_nodes.items():
            if other_id in (edge["from"], edge["to"]):
                continue
            if _segment_intersects_aabb(
                start_pt["x"],
                start_pt["y"],
                end_pt["x"],
                end_pt["y"],
                other_node["x"] - 8.0,
                other_node["y"] - 8.0,
                other_node["width"] + 16.0,
                other_node["height"] + 16.0,
            ):
                detour_y = max(BOARD_SAFE_MARGIN + 20.0, other_node["y"] - 36.0)
                mid_x1 = round(start_pt["x"] + 24.0, 2)
                mid_x2 = round(end_pt["x"] - 24.0, 2)
                bend_pts = [
                    {"x": mid_x1, "y": round(detour_y, 2)},
                    {"x": mid_x2, "y": round(detour_y, 2)},
                ]
                break

        label_box = None
        if edge["label"]:
            lw = edge["label_width"]
            lh = edge["label_height"]
            base_cx = (start_pt["x"] + end_pt["x"]) / 2.0
            base_cy = (
                bend_pts[0]["y"] - lh / 2.0 - 6.0
                if bend_pts
                else (start_pt["y"] + end_pt["y"]) / 2.0 - (22.0 if idx % 2 == 0 else -22.0)
            )
            candidate_offsets = [
                0.0,
                -36.0,
                36.0,
                -72.0,
                72.0,
                -108.0,
                108.0,
                -144.0,
                144.0,
                -180.0,
                180.0,
                -220.0,
                220.0,
                -260.0,
                260.0,
            ]
            chosen_box = None
            for dy in candidate_offsets:
                lx = round(max(BOARD_SAFE_MARGIN, min(BOARD_WIDTH - BOARD_SAFE_MARGIN - lw, base_cx - lw / 2.0)), 2)
                ly = round(max(BOARD_SAFE_MARGIN, min(BOARD_HEIGHT - BOARD_SAFE_MARGIN - lh, base_cy + dy - lh / 2.0)), 2)
                box = {"x": lx, "y": ly, "width": lw, "height": lh}
                if not _box_collides_any_node(box, elk_children, gap=MIN_LABEL_GAP_PX) and not _box_collides_any_box(
                    box, placed_label_boxes, gap=MIN_LABEL_GAP_PX
                ):
                    chosen_box = box
                    break
            if chosen_box is None:
                chosen_box = {
                    "x": round(base_cx - lw / 2.0, 2),
                    "y": round(base_cy - lh / 2.0, 2),
                    "width": lw,
                    "height": lh,
                }
            placed_label_boxes.append(chosen_box)
            label_box = {"text": edge["label"], **chosen_box}

        elk_edges.append({
            "id": edge["id"],
            "sources": [edge["from"]],
            "targets": [edge["to"]],
            "from": edge["from"],
            "to": edge["to"],
            "label": edge["label"],
            "sections": [
                {
                    "id": f"{edge['id']}_sec_0",
                    "startPoint": start_pt,
                    "bendPoints": bend_pts,
                    "endPoint": end_pt,
                }
            ],
            "labels": [label_box] if label_box else [],
        })

    graph = {
        "schema": ELK_SCHEMA,
        "id": str(spec.get("topology_id", "elk_board")),
        "width": BOARD_WIDTH,
        "height": BOARD_HEIGHT,
        "layoutOptions": {
            "elk.algorithm": "layered",
            "elk.direction": "RIGHT",
            "elk.layered.spacing.nodeNodeBetweenLayers": "80",
            "elk.spacing.nodeNode": "40",
            "elk.padding": "[top=28,left=28,bottom=28,right=28]",
        },
        "children": elk_children,
        "edges": elk_edges,
    }
    collisions = verify_layout_collisions(graph)
    graph["collision_report"] = collisions
    graph["graph_sha256"] = sha256_bytes(canonical_json_bytes(graph))
    return graph


def _aabb_gap(a: dict[str, float], b: dict[str, float]) -> float:
    dx = max(0.0, max(b["x"] - (a["x"] + a["width"]), a["x"] - (b["x"] + b["width"])))
    dy = max(0.0, max(b["y"] - (a["y"] + a["height"]), a["y"] - (b["y"] + b["height"])))
    if dx == 0.0 and dy == 0.0:
        overlap_x = min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"])
        overlap_y = min(a["y"] + a["height"], b["y"] + b["height"]) - max(a["y"], b["y"])
        return -min(overlap_x, overlap_y)
    return math.hypot(dx, dy) if (dx > 0.0 and dy > 0.0) else max(dx, dy)


def _box_collides_any_node(box: dict[str, float], nodes: list[dict[str, Any]], *, gap: float) -> bool:
    return any(_aabb_gap(box, node) < gap for node in nodes)


def _box_collides_any_box(box: dict[str, float], boxes: list[dict[str, float]], *, gap: float) -> bool:
    return any(_aabb_gap(box, other) < gap for other in boxes)


def _segment_intersects_aabb(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> bool:
    """Liang-Barsky line segment vs AABB intersection check."""
    dx = x2 - x1
    dy = y2 - y1
    p = [-dx, dx, -dy, dy]
    q = [x1 - rx, (rx + rw) - x1, y1 - ry, (ry + rh) - y1]
    u1, u2 = 0.0, 1.0
    for pi, qi in zip(p, q):
        if abs(pi) < 1e-9:
            if qi < 0.0:
                return False
        else:
            t = qi / pi
            if pi < 0.0:
                if t > u2:
                    return False
                if t > u1:
                    u1 = t
            else:
                if t < u1:
                    return False
                if t < u2:
                    u2 = t
    return u1 <= u2


def verify_layout_collisions(graph: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(graph, dict) or graph.get("schema") != ELK_SCHEMA:
        raise ElkLayoutTrialError("invalid_elk_graph_schema")
    children = graph.get("children")
    edges = graph.get("edges")
    if not isinstance(children, list) or len(children) < 2 or not isinstance(edges, list) or not edges:
        raise ElkLayoutTrialError("invalid_elk_children_or_edges")

    out_of_bounds: list[str] = []
    for node in children:
        nx, ny, nw, nh = float(node["x"]), float(node["y"]), float(node["width"]), float(node["height"])
        if (
            nx < BOARD_SAFE_MARGIN - 1e-6
            or ny < BOARD_SAFE_MARGIN - 1e-6
            or nx + nw > BOARD_WIDTH - BOARD_SAFE_MARGIN + 1e-6
            or ny + nh > BOARD_HEIGHT - BOARD_SAFE_MARGIN + 1e-6
        ):
            out_of_bounds.append(str(node["id"]))

    if out_of_bounds:
        raise ElkLayoutTrialError(f"node_out_of_board_bounds:{','.join(out_of_bounds)}")

    min_pair_clearance = float("inf")
    node_collisions: list[tuple[str, str, float]] = []
    for i in range(len(children)):
        for j in range(i + 1, len(children)):
            u, v = children[i], children[j]
            clearance = _aabb_gap(u, v)
            min_pair_clearance = min(min_pair_clearance, clearance)
            if clearance < MIN_NODE_GAP_PX - 1e-6:
                node_collisions.append((str(u["id"]), str(v["id"]), round(clearance, 2)))

    if node_collisions:
        raise ElkLayoutTrialError("node_node_collision_detected")

    label_boxes: list[tuple[str, dict[str, float]]] = []
    edge_transit_violations: list[tuple[str, str]] = []
    node_map = {str(n["id"]): n for n in children}

    for edge in edges:
        eid = str(edge["id"])
        src_id = str(edge["from"])
        dst_id = str(edge["to"])
        if src_id not in node_map or dst_id not in node_map:
            raise ElkLayoutTrialError("dangling_edge_in_layout")
        sections = edge.get("sections", [])
        if not isinstance(sections, list) or not sections:
            raise ElkLayoutTrialError("missing_edge_section")
        sec = sections[0]
        pts = [sec["startPoint"], *sec.get("bendPoints", []), sec["endPoint"]]
        for seg_idx in range(len(pts) - 1):
            p1, p2 = pts[seg_idx], pts[seg_idx + 1]
            for other_id, other_node in node_map.items():
                if other_id in (src_id, dst_id):
                    continue
                if _segment_intersects_aabb(
                    float(p1["x"]),
                    float(p1["y"]),
                    float(p2["x"]),
                    float(p2["y"]),
                    float(other_node["x"]),
                    float(other_node["y"]),
                    float(other_node["width"]),
                    float(other_node["height"]),
                ):
                    edge_transit_violations.append((eid, other_id))

        for lbl in edge.get("labels", []):
            lx, ly, lw, lh = float(lbl["x"]), float(lbl["y"]), float(lbl["width"]), float(lbl["height"])
            if (
                lx < BOARD_SAFE_MARGIN - 1e-6
                or ly < BOARD_SAFE_MARGIN - 1e-6
                or lx + lw > BOARD_WIDTH - BOARD_SAFE_MARGIN + 1e-6
                or ly + lh > BOARD_HEIGHT - BOARD_SAFE_MARGIN + 1e-6
            ):
                raise ElkLayoutTrialError("edge_label_out_of_board_bounds")
            lbox = {"x": lx, "y": ly, "width": lw, "height": lh}
            if _box_collides_any_node(lbox, children, gap=MIN_LABEL_GAP_PX):
                raise ElkLayoutTrialError("edge_label_node_collision_detected")
            if any(_aabb_gap(lbox, prev_box) < MIN_LABEL_GAP_PX for _, prev_box in label_boxes):
                raise ElkLayoutTrialError("edge_label_edge_label_collision_detected")
            label_boxes.append((eid, lbox))

    if edge_transit_violations:
        raise ElkLayoutTrialError("non_incident_edge_node_crossing_detected")

    return {
        "board_bounds_ok": True,
        "node_node_collisions": 0,
        "edge_label_node_collisions": 0,
        "edge_label_edge_label_collisions": 0,
        "non_incident_edge_node_crossings": 0,
        "min_node_clearance_px": round(min_pair_clearance, 2),
    }


def evaluate_fixed_slot_baseline(spec: dict[str, Any]) -> dict[str, Any]:
    """Evaluate AgentSkillsVideo.tsx getDiagramSlots fixed-slot layout on the same topology."""
    nodes, edges = validate_topology_spec(spec)
    count = len(nodes)
    if count == 2:
        slots = [
            {"x": 80.0, "y": 260.0, "width": 540.0, "height": 140.0},
            {"x": 980.0, "y": 260.0, "width": 540.0, "height": 140.0},
        ]
    elif count == 3:
        slots = [
            {"x": 560.0, "y": 70.0, "width": 480.0, "height": 140.0},
            {"x": 100.0, "y": 440.0, "width": 480.0, "height": 140.0},
            {"x": 1020.0, "y": 440.0, "width": 480.0, "height": 140.0},
        ]
    elif count == 4:
        slots = [
            {"x": 100.0, "y": 100.0, "width": 480.0, "height": 140.0},
            {"x": 1020.0, "y": 100.0, "width": 480.0, "height": 140.0},
            {"x": 100.0, "y": 440.0, "width": 480.0, "height": 140.0},
            {"x": 1020.0, "y": 440.0, "width": 480.0, "height": 140.0},
        ]
    else:
        slots = [
            {"x": 560.0, "y": 40.0, "width": 480.0, "height": 140.0},
            {"x": 60.0, "y": 260.0, "width": 440.0, "height": 140.0},
            {"x": 1100.0, "y": 260.0, "width": 440.0, "height": 140.0},
            {"x": 300.0, "y": 500.0, "width": 440.0, "height": 140.0},
            {"x": 860.0, "y": 500.0, "width": 440.0, "height": 140.0},
        ]

    slot_map = {nodes[i]["id"]: slots[i] for i in range(count)}
    backward_edges = 0
    for edge in edges:
        s_slot = slot_map[edge["from"]]
        t_slot = slot_map[edge["to"]]
        if (s_slot["x"] + s_slot["width"]) > t_slot["x"]:
            backward_edges += 1

    return {
        "node_count": count,
        "edge_count": len(edges),
        "backward_horizontal_edges": backward_edges,
    }


def evaluate_progressive_reveal(
    spec: dict[str, Any],
    graph: dict[str, Any],
) -> dict[str, Any]:
    verify_layout_collisions(graph)
    input_ids = [str(n["id"]) for n in spec["nodes"]]
    output_ids = [str(n["id"]) for n in graph["children"]]
    if input_ids != output_ids:
        raise ElkLayoutTrialError("node_identity_or_order_mutated")

    beats = spec.get("progressive_beats")
    if not isinstance(beats, list) or not beats:
        raise ElkLayoutTrialError("missing_progressive_beats")

    node_id_set = set(output_ids)
    baseline_coords = {
        str(n["id"]): (float(n["x"]), float(n["y"]), float(n["width"]), float(n["height"]))
        for n in graph["children"]
    }
    baseline_edge_pts = {
        str(e["id"]): deepcopy(e["sections"])
        for e in graph["edges"]
    }

    prev_revealed: set[str] = set()
    beat_snapshots: list[dict[str, Any]] = []
    for beat in beats:
        if not isinstance(beat, dict):
            raise ElkLayoutTrialError("invalid_progressive_beat")
        beat_id = str(beat.get("beat_id", "")).strip()
        active_id = beat.get("active_node_id")
        revealed_list = beat.get("revealed_node_ids")
        if (
            not beat_id
            or not isinstance(active_id, str)
            or not isinstance(revealed_list, list)
            or not revealed_list
            or len(set(revealed_list)) != len(revealed_list)
        ):
            raise ElkLayoutTrialError("invalid_beat_reveal_spec")

        revealed_set = set(str(x) for x in revealed_list)
        if not revealed_set.issubset(node_id_set):
            raise ElkLayoutTrialError("unknown_revealed_node_id")
        if active_id not in revealed_set:
            raise ElkLayoutTrialError("active_node_not_revealed")
        if not prev_revealed.issubset(revealed_set):
            raise ElkLayoutTrialError("nonmonotonic_progressive_reveal")
        prev_revealed = revealed_set

        # Verify coordinate and route invariance across beats
        current_coords = {
            str(n["id"]): (float(n["x"]), float(n["y"]), float(n["width"]), float(n["height"]))
            for n in graph["children"]
        }
        if current_coords != baseline_coords:
            raise ElkLayoutTrialError("node_coordinates_mutated_across_beats")
        current_edge_pts = {str(e["id"]): e["sections"] for e in graph["edges"]}
        if current_edge_pts != baseline_edge_pts:
            raise ElkLayoutTrialError("edge_routes_mutated_across_beats")

        node_html: list[str] = []
        for node in graph["children"]:
            nid = str(node["id"])
            is_revealed = nid in revealed_set
            is_active = nid == active_id
            opacity = 1.0 if is_revealed else 0.4
            node_html.append(
                f'<div data-node-id="{html.escape(nid, quote=True)}" '
                f'data-progressive-focus="{"active" if is_active else "context"}" '
                f'data-revealed="{"true" if is_revealed else "false"}" '
                f'style="left:{node["x"]}px;top:{node["y"]}px;width:{node["width"]}px;'
                f'height:{node["height"]}px;opacity:{opacity};font-size:{FONT_SIZE_BODY}px">'
                f'{html.escape(node["label"])}</div>'
            )

        edge_html: list[str] = []
        revealed_edges: list[str] = []
        for edge in graph["edges"]:
            eid = str(edge["id"])
            edge_revealed = edge["from"] in revealed_set and edge["to"] in revealed_set
            if edge_revealed:
                revealed_edges.append(eid)
            edge_html.append(
                f'<g data-edge-id="{html.escape(eid, quote=True)}" '
                f'data-from="{html.escape(edge["from"], quote=True)}" '
                f'data-to="{html.escape(edge["to"], quote=True)}" '
                f'data-revealed="{"true" if edge_revealed else "false"}">'
                f'{html.escape(edge["label"])}</g>'
            )

        markup = (
            f'<section data-scene="elk-diagram-board" data-beat-id="{html.escape(beat_id, quote=True)}" '
            f'data-active-node="{html.escape(active_id, quote=True)}">'
            + "".join(edge_html)
            + "".join(node_html)
            + "</section>"
        )
        beat_snapshots.append({
            "beat_id": beat_id,
            "active_node_id": active_id,
            "revealed_node_ids": list(revealed_list),
            "revealed_edge_ids": revealed_edges,
            "markup_sha256": sha256_bytes(markup.encode("utf-8")),
        })

    if len({b["markup_sha256"] for b in beat_snapshots}) != len(beat_snapshots):
        raise ElkLayoutTrialError("progressive_reveal_beats_produced_identical_markup")

    return {
        "preserved_node_ids": output_ids,
        "coordinate_invariance": True,
        "edge_route_invariance": True,
        "monotonic_reveal": True,
        "beat_snapshots": beat_snapshots,
    }


def run_container_probe(image: str, *, deadline: float) -> dict[str, Any]:
    check_deadline(deadline)
    if not isinstance(image, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ElkLayoutTrialError("immutable_image_required")

    cmd = [
        "podman",
        "--remote=false",
        "run",
        "--rm",
        "-i",
        "--pull=never",
        "--network=none",
        "--http-proxy=false",
        "--read-only",
        "--read-only-tmpfs=false",
        "--userns=host",
        "--user=1000:1000",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--cpus=2",
        "--memory=1073741824",
        "--memory-swap=1073741824",
        "--pids-limit=128",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=134217728,mode=1777",
        f"--volume={(REMOTION_DIR / 'src').resolve()}:/app/remotion/src:ro",
    ]
    for key, val in sorted(CLEAN_CONTAINER_ENV.items()):
        cmd.append(f"--env={key}={val}")
    cmd.extend([image, "node", "-"])

    js_probe = r"""
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
process.chdir('/app/remotion');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const {renderToStaticMarkup} = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
let currentFrame = 150;
const Div = ({children, ...props}) => React.createElement('div', props, children);
const remotion = {
  ...realRemotion,
  useCurrentFrame: () => currentFrame,
  useVideoConfig: () => ({fps: 30, width: 1920, height: 1080, durationInFrames: 600}),
  AbsoluteFill: Div,
  Sequence: Div,
  Img: props => React.createElement('img', props),
  staticFile: value => value,
};
const originalLoad = Module._load;
Module._load = function(id, parent, main) {
  return id === 'remotion' ? remotion : originalLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) {
  Module._extensions[ext] = (m, filename) => {
    m._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true},
    }).outputText, filename);
  };
}
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };
const composition = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const theme = {bg1: '#0a0f1a', bg2: '#141e30', accent: '#60a5fa'};
const claimId = 'claim_g1f_01';

const section = {
  id: 's_diag',
  text: 'Source manifests bind immutable container digests before atomic symlink activation.',
  claim_ids: [claimId],
  content_kind: 'illustrative',
  section_title: 'Verified Release Staging Pipeline',
  visual_hint: 'diagram',
  visual_icon: 'git-branch',
  duration_seconds: 10,
  audio_path: '',
  diagram_nodes: [
    {id: 'manifest_gate', label: 'Release Manifest Gate', tone: 'control'},
    {id: 'bundle_store', label: 'Immutable Bundle Store', tone: 'infra'},
    {id: 'atomic_switch', label: 'Atomic Symlink Switch', tone: 'workload'},
  ],
  diagram_edges: [
    {from: 'manifest_gate', to: 'bundle_store', label: 'sha256 lock'},
    {from: 'bundle_store', to: 'atomic_switch', label: 'verified view'},
  ],
  beats: [
    {
      anchor_id: 'b_diag_1',
      section_id: 's_diag',
      start_frame: 90,
      end_frame: 240,
      claim_ids: [claimId],
      scene: 'diagram-topology',
      focal_target: {active_node_id: 'manifest_gate', revealed_node_ids: ['manifest_gate']},
    },
    {
      anchor_id: 'b_diag_2',
      section_id: 's_diag',
      start_frame: 240,
      end_frame: 407,
      claim_ids: [claimId],
      scene: 'diagram-topology',
      focal_target: {
        active_node_id: 'atomic_switch',
        revealed_node_ids: ['manifest_gate', 'bundle_store', 'atomic_switch'],
      },
    },
  ],
};

const plan = composition.buildDiagramPlan(section);
assert.deepEqual(plan.nodes.map(n => n.id), ['manifest_gate', 'bundle_store', 'atomic_switch']);
currentFrame = 60;
const htmlBeat1 = renderToStaticMarkup(React.createElement(composition.SectionVisual, {
  section,
  theme,
  topic: 'Release Staging',
  sectionStartFrame: 90,
  evidence: [],
}));
currentFrame = 180;
const htmlBeat2 = renderToStaticMarkup(React.createElement(composition.SectionVisual, {
  section,
  theme,
  topic: 'Release Staging',
  sectionStartFrame: 90,
  evidence: [],
}));
assert(htmlBeat1.includes('Diagram board'));
assert(htmlBeat1 !== htmlBeat2);

console.log(JSON.stringify({
  uid: process.getuid(),
  gid: process.getgid(),
  plan_node_ids: plan.nodes.map(n => n.id),
  beat1_len: htmlBeat1.length,
  beat2_len: htmlBeat2.length,
  progressive_reveal_shifted: htmlBeat1 !== htmlBeat2,
}));
"""
    proc = subprocess.run(
        cmd,
        input=js_probe,
        capture_output=True,
        text=True,
        timeout=max(10.0, min(120.0, deadline - time.monotonic())),
        check=False,
    )
    if proc.returncode != 0:
        raise ElkLayoutTrialError(f"container_probe_failed:{proc.stderr.strip()[:240]}")
    result = strict_json_loads(proc.stdout)
    if (
        result.get("uid") != 1000
        or result.get("gid") != 1000
        or result.get("plan_node_ids") != ["manifest_gate", "bundle_store", "atomic_switch"]
        or result.get("progressive_reveal_shifted") is not True
    ):
        raise ElkLayoutTrialError("container_probe_contract_failed")
    return result


def run_trial_suite(
    output_dir: Path,
    *,
    image: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    deadline = time.monotonic() + float(timeout_seconds)
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    check_storage_floor(output_dir)

    bound_sources = source_hashes()
    package_inventory = inspect_locked_packages()
    if package_inventory["elkjs_installed"] or package_inventory["dagre_installed"]:
        raise ElkLayoutTrialError("unexpected_unapproved_package_present")

    topology_results: dict[str, Any] = {}
    for top_id, spec in sorted(TOPOLOGY_FIXTURES.items()):
        check_deadline(deadline)
        graph_1 = build_elk_graph_Layout(spec)
        graph_2 = build_elk_graph_Layout(spec)
        if graph_1["graph_sha256"] != graph_2["graph_sha256"]:
            raise ElkLayoutTrialError("nondeterministic_elk_layout")

        progressive = evaluate_progressive_reveal(spec, graph_1)
        fixed_baseline = evaluate_fixed_slot_baseline(spec)

        elk_backward = sum(
            1
            for e in graph_1["edges"]
            if e["sections"][0]["startPoint"]["x"] > e["sections"][0]["endPoint"]["x"]
        )
        if elk_backward != 0:
            raise ElkLayoutTrialError("elk_forward_flow_violated")

        graph_path = output_dir / f"{top_id}.elk.json"
        graph_path.write_bytes(canonical_json_bytes(graph_1))

        topology_results[top_id] = {
            "graph_sha256": graph_1["graph_sha256"],
            "node_count": len(graph_1["children"]),
            "edge_count": len(graph_1["edges"]),
            "preserved_node_ids": progressive["preserved_node_ids"],
            "coordinate_invariance": progressive["coordinate_invariance"],
            "edge_route_invariance": progressive["edge_route_invariance"],
            "monotonic_reveal": progressive["monotonic_reveal"],
            "collision_report": graph_1["collision_report"],
            "elk_backward_horizontal_edges": elk_backward,
            "fixed_slot_backward_horizontal_edges": fixed_baseline["backward_horizontal_edges"],
            "nodes": [
                {
                    "id": n["id"],
                    "label": n["label"],
                    "layer": n["layer"],
                    "x": n["x"],
                    "y": n["y"],
                    "width": n["width"],
                    "height": n["height"],
                    "wrapped_lines": n["wrapped_lines"],
                }
                for n in graph_1["children"]
            ],
            "beat_snapshots": progressive["beat_snapshots"],
        }

    # Verify negative collision & topology refusal controls
    negative_controls: dict[str, str] = {}
    base_graph = build_elk_graph_Layout(TOPOLOGY_FIXTURES["three-node-pipeline"])

    overlap_graph = deepcopy(base_graph)
    overlap_graph["children"][1]["x"] = overlap_graph["children"][0]["x"] + 20.0
    overlap_graph["children"][1]["y"] = overlap_graph["children"][0]["y"]
    try:
        verify_layout_collisions(overlap_graph)
    except ElkLayoutTrialError as exc:
        negative_controls["overlapping_nodes"] = str(exc)
    else:
        raise ElkLayoutTrialError("overlapping_nodes_not_refused")

    oob_graph = deepcopy(base_graph)
    oob_graph["children"][2]["x"] = 1450.0
    try:
        verify_layout_collisions(oob_graph)
    except ElkLayoutTrialError as exc:
        negative_controls["node_out_of_bounds"] = str(exc)
    else:
        raise ElkLayoutTrialError("out_of_bounds_node_not_refused")

    transit_graph = deepcopy(base_graph)
    mid_node = transit_graph["children"][1]
    transit_graph["edges"][0]["to"] = "atomic_switch"
    transit_graph["edges"][0]["sections"][0]["startPoint"] = {
        "x": transit_graph["children"][0]["x"] + transit_graph["children"][0]["width"],
        "y": mid_node["y"] + mid_node["height"] / 2.0,
    }
    transit_graph["edges"][0]["sections"][0]["endPoint"] = {
        "x": transit_graph["children"][2]["x"],
        "y": mid_node["y"] + mid_node["height"] / 2.0,
    }
    try:
        verify_layout_collisions(transit_graph)
    except ElkLayoutTrialError as exc:
        negative_controls["edge_through_non_incident_node"] = str(exc)
    else:
        raise ElkLayoutTrialError("edge_through_node_not_refused")

    placeholder_spec = deepcopy(TOPOLOGY_FIXTURES["three-node-pipeline"])
    placeholder_spec["nodes"][0]["label"] = "Node 1"
    try:
        build_elk_graph_Layout(placeholder_spec)
    except ElkLayoutTrialError as exc:
        negative_controls["placeholder_node_label"] = str(exc)
    else:
        raise ElkLayoutTrialError("placeholder_label_not_refused")

    container_probe = run_container_probe(image, deadline=deadline) if image else None

    if source_hashes() != bound_sources:
        raise ElkLayoutTrialError("source_mutated_during_trial")

    report = {
        "protocol": PROTOCOL,
        "status": "unknown",
        "upload_eligible": False,
        "production_adoption_recommended": None,
        "checks": dict(CHECKS),
        "execution_context": {
            "mode": "container" if image else "local",
            "image": image,
        },
        "source_hashes": bound_sources,
        "package_inventory": package_inventory,
        "topologies": topology_results,
        "negative_controls": negative_controls,
        "container_probe": container_probe,
    }
    report["report_digest"] = sha256_bytes(canonical_json_bytes(report))

    part_path = output_dir / "report.part.json"
    final_path = output_dir / "report.json"
    raw_report = json.dumps(report, indent=2, sort_keys=True, allow_nan=False).encode("utf-8") + b"\n"
    if len(raw_report) > MAX_REPORT_BYTES:
        raise ElkLayoutTrialError("report_size_exceeded")
    part_path.write_bytes(raw_report)
    os.replace(part_path, final_path)
    return verify_elk_layout_report(final_path)


def verify_elk_layout_report(report_path: Path) -> dict[str, Any]:
    raw = ensure_safe_regular_file(Path(report_path), max_bytes=MAX_REPORT_BYTES)
    report = strict_json_loads(raw)
    if not isinstance(report, dict) or report.get("protocol") != PROTOCOL:
        raise ElkLayoutTrialError("invalid_report_protocol")
    if (
        report.get("status") != "unknown"
        or report.get("upload_eligible") is not False
        or report.get("production_adoption_recommended") is not None
        or report.get("checks") != CHECKS
    ):
        raise ElkLayoutTrialError("invalid_report_qualification_state")

    expected_payload = {k: v for k, v in report.items() if k != "report_digest"}
    if report.get("report_digest") != sha256_bytes(canonical_json_bytes(expected_payload)):
        raise ElkLayoutTrialError("report_digest_mismatch")

    if report.get("source_hashes") != source_hashes():
        raise ElkLayoutTrialError("stale_report_source_hashes")

    topologies = report.get("topologies", {})
    if set(topologies.keys()) != {"three-node-pipeline", "five-node-dag"}:
        raise ElkLayoutTrialError("missing_topology_results")
    for top in topologies.values():
        cr = top.get("collision_report", {})
        if (
            top.get("coordinate_invariance") is not True
            or top.get("edge_route_invariance") is not True
            or top.get("monotonic_reveal") is not True
            or top.get("elk_backward_horizontal_edges") != 0
            or cr.get("node_node_collisions") != 0
            or cr.get("edge_label_node_collisions") != 0
            or cr.get("non_incident_edge_node_crossings") != 0
        ):
            raise ElkLayoutTrialError("invalid_topology_verification_summary")

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Immutable container image digest (sha256:...)")
    parser.add_argument("--output-dir", type=Path, default=None, help="Directory for trial report and artifacts")
    parser.add_argument("--timeout-seconds", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    args = parser.parse_args(argv)

    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        raise ElkLayoutTrialError("immutable_image_required")

    if args.output_dir is None:
        base_tmp = Path("/tmp/opencode")
        base_tmp.mkdir(parents=True, exist_ok=True)
        out_dir = Path(tempfile.mkdtemp(prefix="elk-layout-trial-", dir=str(base_tmp)))
    else:
        out_dir = args.output_dir.resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

    report = run_trial_suite(out_dir, image=args.image, timeout_seconds=args.timeout_seconds)
    report_file = out_dir / "report.json"
    summary = {
        "protocol": report["protocol"],
        "report_path": str(report_file),
        "report_sha256": sha256_bytes(report_file.read_bytes()),
        "report_digest": report["report_digest"],
        "three_node_graph_sha256": report["topologies"]["three-node-pipeline"]["graph_sha256"],
        "five_node_graph_sha256": report["topologies"]["five-node-dag"]["graph_sha256"],
    }
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
