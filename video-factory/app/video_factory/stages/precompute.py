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
