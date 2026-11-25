"""Server-side Node precomputation helpers for B3 (Shiki) and B4 (ELK.js)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Callable, Optional

from ..state import MAX_BOUNDED_JSON_DEPTH, parse_bounded_json

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_PRECOMPUTE_BYTES = 2 * 1024 * 1024


class PrecomputeError(ValueError):
    """Stable error codes for Shiki/ELK preprocessing failures."""


def _node_binary(preferred: Optional[str] = None) -> Optional[str]:
    if preferred and Path(preferred).is_file():
        return str(preferred)
    return shutil.which("node")


def _clean_node_env(remotion_dir: Path) -> dict[str, str]:
    env = {
        "HOME": "/tmp",
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "NODE_PATH": str((remotion_dir / "node_modules").resolve()),
    }
    return env


def _run_node_json(
    script_path: Path,
    payload: dict[str, Any],
    *,
    remotion_dir: Path,
    node_bin: Optional[str] = None,
    timeout: int = 30,
    run_subprocess_fn: Optional[Callable[..., Any]] = None,
) -> dict[str, Any]:
    executable = _node_binary(node_bin)
    if not executable or not script_path.is_file():
        raise PrecomputeError("precompute_tool_unavailable")
    encoded = json.dumps(payload, ensure_ascii=True, allow_nan=False)
    cmd = [executable, "--no-warnings", str(script_path)]
    if run_subprocess_fn is not None:
        proc = run_subprocess_fn(cmd, timeout=timeout, input=encoded, cwd=remotion_dir, env=_clean_node_env(remotion_dir))
    else:
        proc = subprocess.run(
            cmd,
            input=encoded,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=remotion_dir,
            env=_clean_node_env(remotion_dir),
            check=False,
        )
    if proc.returncode != 0:
        raise PrecomputeError("precompute_subprocess_failed")
    stdout = proc.stdout or ""
    if len(stdout.encode("utf-8")) > MAX_PRECOMPUTE_BYTES:
        raise PrecomputeError("precompute_output_size_limit")
    parsed = parse_bounded_json(stdout.encode("utf-8"), max_depth=MAX_BOUNDED_JSON_DEPTH, depth_error=lambda: PrecomputeError("precompute_json_depth_limit"))
    if not isinstance(parsed, dict):
        raise PrecomputeError("precompute_invalid_json")
    return parsed


def validate_shiki_artifact(artifact: Any, expected_code: str) -> dict[str, Any]:
    """Verify exact source reconstruction and safe style allowlist before admitting Shiki tokens."""
    if not isinstance(artifact, dict) or artifact.get("schema_version") != 1 or artifact.get("engine") != "shiki":
        raise PrecomputeError("invalid_shiki_schema")
    expected_sha = hashlib.sha256(expected_code.encode("utf-8")).hexdigest()
    if artifact.get("source_sha256") != expected_sha:
        raise PrecomputeError("shiki_source_sha256_mismatch")
    source_lines = expected_code.split("\n")
    lines = artifact.get("lines")
    if not isinstance(lines, list) or len(lines) != len(source_lines):
        raise PrecomputeError("shiki_line_count_mismatch")
    cleaned_lines = []
    for idx, row in enumerate(lines):
        if not isinstance(row, list):
            raise PrecomputeError("invalid_shiki_row")
        reconstructed = []
        cleaned_row = []
        for tok in row:
            if not isinstance(tok, dict) or not isinstance(tok.get("c"), str):
                raise PrecomputeError("invalid_shiki_token")
            color = str(tok.get("color", "#E6EDF3"))
            if not HEX_COLOR_RE.fullmatch(color):
                raise PrecomputeError("invalid_shiki_token_color")
            fs = tok.get("fs", 0)
            if type(fs) is not int or not 0 <= fs <= 7:
                raise PrecomputeError("invalid_shiki_font_style")
            reconstructed.append(tok["c"])
            cleaned_row.append({"c": tok["c"], "color": color, "fs": fs})
        if "".join(reconstructed) != source_lines[idx]:
            raise PrecomputeError("shiki_line_reconstruction_mismatch")
        cleaned_lines.append(cleaned_row)
    lang = str(artifact.get("language") or "text").strip().lower()
    return {
        "schema_version": 1,
        "engine": "shiki",
        "theme": "github-dark-default",
        "language": lang,
        "source_sha256": expected_sha,
        "lines": cleaned_lines,
    }


def precompute_shiki_tokens_for_sections(
    sections: list[dict[str, Any]],
    *,
    remotion_dir: Path,
    node_bin: Optional[str] = None,
    timeout: int = 30,
    run_subprocess_fn: Optional[Callable[..., Any]] = None,
) -> list[str]:
    """Attach validated Shiki precomputed tokens onto section dicts in-place cleanly.

    Returns warnings only on recoverable fallback; Remotion retains a bounded
    deterministic fallback if Shiki or Node is unavailable in lightweight tests.
    """
    warnings: list[str] = []
    items: list[dict[str, str]] = []
    lookup: dict[tuple[int, str], dict[str, Any]] = {}
    for idx, section in enumerate(sections):
        if not isinstance(section, dict):
            continue
        for src_field, dst_field in (("code", "code_tokens"), ("config_snippet", "config_tokens")):
            val = section.get(src_field)
            if isinstance(val, str) and val.strip():
                key = f"{idx}:{src_field}"
                items.append({
                    "id": key,
                    "field": src_field,
                    "code": val,
                    "language": str(section.get(f"{src_field}_language") or section.get("code_language") or "auto"),
                })
                lookup[(idx, dst_field)] = {"source": val, "id": key, "section": section}
    if not items:
        return warnings

    script_path = remotion_dir / "scripts" / "precompute-shiki-tokens.mjs"
    if not (remotion_dir / "node_modules" / "shiki").exists() and run_subprocess_fn is None:
        return ["shiki_dependency_not_installed"]
    try:
        parsed = _run_node_json(
            script_path,
            {"items": items},
            remotion_dir=remotion_dir,
            node_bin=node_bin,
            timeout=timeout,
            run_subprocess_fn=run_subprocess_fn,
        )
        by_id = {str(r.get("id", "")): r for r in (parsed.get("results") or []) if isinstance(r, dict)}
        for (_, dst_field), meta in lookup.items():
            raw_art = by_id.get(meta["id"])
            if raw_art is None:
                warnings.append(f"shiki_missing:{meta['id']}")
                continue
            meta["section"][dst_field] = validate_shiki_artifact(raw_art, meta["source"])
    except (PrecomputeError, subprocess.SubprocessError, OSError, ValueError) as exc:
        warnings.append(str(exc))
    return warnings


def _boxes_overlap(a: dict[str, Any], b: dict[str, Any], pad: float = 0.0) -> bool:
    return (
        a["x"] < b["x"] + b["width"] + pad
        and a["x"] + a["width"] + pad > b["x"]
        and a["y"] < b["y"] + b["height"] + pad
        and a["y"] + a["height"] + pad > b["y"]
    )


def validate_elk_layout_artifact(
    artifact: Any,
    expected_nodes: list[dict[str, Any]],
    expected_edges: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate precomputed ELK coordinates, routes, bounds, and collision-free clearance."""
    if not isinstance(artifact, dict) or artifact.get("schema_version") != 1 or artifact.get("engine") != "elkjs":
        raise PrecomputeError("invalid_elk_schema")
    nodes = artifact.get("nodes")
    edges = artifact.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise PrecomputeError("invalid_elk_lists")
    if len(nodes) != len(expected_nodes) or len(edges) != len(expected_edges):
        raise PrecomputeError("elk_topology_count_mismatch")

    cleaned_nodes = []
    for idx, (exp, got) in enumerate(zip(expected_nodes, nodes)):
        if not isinstance(got, dict) or got.get("id") != str(exp.get("id", "")).strip():
            raise PrecomputeError("elk_node_identity_mismatch")
        if got.get("label") != str(exp.get("label", "")).strip():
            raise PrecomputeError("elk_node_label_mismatch")
        coords = [got.get(k) for k in ("x", "y", "width", "height")]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in coords):
            raise PrecomputeError("invalid_elk_node_geometry")
        x, y, w, h = (float(v) for v in coords)
        if w < 200 or h < 100 or x < 0 or y < 0 or x + w > 1600 or y + h > 700:
            raise PrecomputeError("elk_node_out_of_bounds")
        node_entry = {
            "id": got["id"],
            "label": got["label"],
            "tone": str(got.get("tone") or exp.get("tone") or "infra"),
            "x": round(x, 2),
            "y": round(y, 2),
            "width": round(w, 2),
            "height": round(h, 2),
        }
        kind_val = got.get("kind") if isinstance(got.get("kind"), str) else exp.get("kind")
        if isinstance(kind_val, str) and kind_val.strip():
            node_entry["kind"] = kind_val.strip().lower()
        cleaned_nodes.append(node_entry)
    for i in range(len(cleaned_nodes)):
        for j in range(i + 1, len(cleaned_nodes)):
            if _boxes_overlap(cleaned_nodes[i], cleaned_nodes[j], pad=16.0):
                raise PrecomputeError("elk_node_collision")

    cleaned_edges = []
    label_boxes: list[dict[str, float]] = []
    for exp, got in zip(expected_edges, edges):
        if (
            not isinstance(got, dict)
            or got.get("from") != exp.get("from")
            or got.get("to") != exp.get("to")
            or str(got.get("label") or "") != str(exp.get("label") or "")
        ):
            raise PrecomputeError("elk_edge_identity_mismatch")
        pts = got.get("points")
        if not isinstance(pts, list) or len(pts) < 2:
            raise PrecomputeError("elk_missing_edge_points")
        cleaned_pts = []
        for pt in pts:
            if (
                not isinstance(pt, dict)
                or any(isinstance(pt.get(k), bool) or not isinstance(pt.get(k), (int, float)) for k in ("x", "y"))
            ):
                raise PrecomputeError("invalid_elk_edge_point")
            px, py = float(pt["x"]), float(pt["y"])
            if not (0 <= px <= 1600 and 0 <= py <= 700):
                raise PrecomputeError("elk_edge_point_out_of_bounds")
            cleaned_pts.append({"x": round(px, 2), "y": round(py, 2)})
        entry: dict[str, Any] = {
            "id": str(got.get("id") or f"edge_{len(cleaned_edges) + 1}"),
            "from": got["from"],
            "to": got["to"],
            "label": str(got.get("label") or ""),
            "points": cleaned_pts,
        }
        if isinstance(got.get("label_pos"), dict):
            lp = got["label_pos"]
            if all(not isinstance(lp.get(k), bool) and isinstance(lp.get(k), (int, float)) for k in ("x", "y", "width", "height")):
                cleaned_lp = {k: round(float(lp[k]), 2) for k in ("x", "y", "width", "height")}
                if (
                    cleaned_lp["width"] <= 0
                    or cleaned_lp["height"] <= 0
                    or cleaned_lp["x"] < 0
                    or cleaned_lp["y"] < 0
                    or cleaned_lp["x"] + cleaned_lp["width"] > 1600
                    or cleaned_lp["y"] + cleaned_lp["height"] > 700
                ):
                    raise PrecomputeError("elk_edge_label_out_of_bounds")
                for node_box in cleaned_nodes:
                    if _boxes_overlap(cleaned_lp, node_box, pad=2.0):
                        raise PrecomputeError("elk_edge_label_collision")
                for prev_lp in label_boxes:
                    if _boxes_overlap(cleaned_lp, prev_lp, pad=2.0):
                        raise PrecomputeError("elk_edge_label_collision")
                label_boxes.append(cleaned_lp)
                entry["label_pos"] = cleaned_lp
        if entry["label"].strip() and "label_pos" not in entry:
            raise PrecomputeError("elk_missing_edge_label_pos")
        cleaned_edges.append(entry)

    return {
        "schema_version": 1,
        "engine": "elkjs",
        "algorithm": "org.eclipse.elk.layered",
        "direction": "RIGHT",
        "board": {"width": 1600, "height": 700},
        "topology_sha256": str(artifact.get("topology_sha256") or ""),
        "nodes": cleaned_nodes,
        "edges": cleaned_edges,
    }


def precompute_elk_layouts_for_sections(
    sections: list[dict[str, Any]],
    *,
    remotion_dir: Path,
    node_bin: Optional[str] = None,
    timeout: int = 30,
    run_subprocess_fn: Optional[Callable[..., Any]] = None,
) -> list[str]:
    """Attach validated ELK.js layered coordinates onto animated diagram sections."""
    warnings: list[str] = []
    items: list[dict[str, Any]] = []
    lookup: dict[str, dict[str, Any]] = {}
    for idx, section in enumerate(sections):
        if not isinstance(section, dict):
            continue
        nodes = section.get("diagram_nodes")
        edges = section.get("diagram_edges")
        if (
            not isinstance(nodes, list)
            or not 2 <= len(nodes) <= 5
            or not isinstance(edges, list)
            or not edges
            or section.get("diagram_mode") == "static_asset"
        ):
            continue
        key = str(idx)
        items.append({"id": key, "nodes": nodes, "edges": edges})
        lookup[key] = {"section": section, "nodes": nodes, "edges": edges}
    if not items:
        return warnings

    script_path = remotion_dir / "scripts" / "precompute-elk-layout.mjs"
    if not (remotion_dir / "node_modules" / "elkjs").exists() and run_subprocess_fn is None:
        return ["elkjs_dependency_not_installed"]
    try:
        parsed = _run_node_json(
            script_path,
            {"items": items},
            remotion_dir=remotion_dir,
            node_bin=node_bin,
            timeout=timeout,
            run_subprocess_fn=run_subprocess_fn,
        )
        by_id = {str(r.get("id", "")): r for r in (parsed.get("results") or []) if isinstance(r, dict)}
        for key, meta in lookup.items():
            row = by_id.get(key)
            if not row or not row.get("ok"):
                err = str((row or {}).get("error") or "elk_layout_missing")
                warnings.append(f"{key}:{err}")
                continue
            meta["section"]["diagram_layout"] = validate_elk_layout_artifact(
                row.get("layout"), meta["nodes"], meta["edges"]
            )
    except (PrecomputeError, subprocess.SubprocessError, OSError, ValueError) as exc:
        warnings.append(str(exc))
    return warnings
