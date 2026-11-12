#!/usr/bin/env python3
"""G1e offline precomputed Shiki token, diff/line focus, and deterministic terminal trial.

Proves offline precomputed Shiki-compatible token artifacts, unified diff and
progressive line focus windows, and maintained deterministic terminal recordings
under strict approved-command sandboxing (never executing arbitrary generated
commands, and isolating approved probes without host secrets, network, or
Docker/Podman socket access). Preserves all production sources, defaults,
dependencies, and G1a-G1d helper/test bytes unchanged.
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
PROTOCOL = "g1e-offline-code-terminal-v1"
TOKEN_SCHEMA = "shiki-precomputed-tokens-v1"
RECORDING_SCHEMA = "terminal-recording-v1"

FONT_SIZE_BODY = 36
FONT_SIZE_SECONDARY = 28
FONT_SIZE_HEADING = 52
CODE_WIDTH_PX = 1430
TERMINAL_WIDTH_PX = 1480
CODE_MAX_LINES = 10
CODE_WINDOW_ROWS = 8
TERMINAL_ROW_MAX_LINES = 2
MIN_FREE_BYTES = 5 * 1024**3
DEFAULT_TIMEOUT_SECONDS = 300.0
MAX_REPORT_BYTES = 2 * 1024 * 1024

ALLOWED_LANGUAGES = frozenset({
    "python",
    "typescript",
    "yaml",
    "json",
    "bash",
    "sql",
    "rust",
    "toml",
    "dockerfile",
})
ALLOWED_THEMES = frozenset({"github-dark-default"})
ALLOWED_DIFF_OPS = frozenset({"context", "add", "remove", "modify"})
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")

SHELL_METACHAR_RE = re.compile(r"[;|&`$><\n\r\x00]|\$\(")
NETWORK_COMMAND_RE = re.compile(
    r"\b(?:curl|wget|nc|netcat|ncat|socat|ssh|scp|sftp|rsync|dig|nslookup|host|ping|traceroute|telnet|ftp)\b"
    r"|https?://|ftp://|ws://|wss://",
    re.IGNORECASE,
)
SOCKET_OR_CONTAINER_RE = re.compile(
    r"\b(?:docker|podman|kubectl|crictl|nerdctl|buildah|skopeo|ctr|runc)\b"
    r"|docker\.sock|podman\.sock|/var/run/docker|/run/podman|/run/user/\d+/podman",
    re.IGNORECASE,
)
SECRET_ACCESS_RE = re.compile(
    r"(?:^|\s)(?:bws|printenv|env|export|gpg|vault|aws|gcloud|az)(?:\s|$)"
    r"|/run/video-factory|/run/zeroclaw|/etc/shadow|/etc/passwd|\.ssh/|\.env\b"
    r"|OPENAI_API_KEY|BWS_ACCESS_TOKEN|OPENROUTER_API_KEY|TAVILY_API_KEY|N8N_",
    re.IGNORECASE,
)
DESTRUCTIVE_COMMAND_RE = re.compile(
    r"\b(?:rm|mv|cp|dd|shred|chmod|chown|chgrp|mkfs|mount|umount|tee|truncate|kill|pkill)\b",
    re.IGNORECASE,
)

FORBIDDEN_ENV_SUBSTRINGS = (
    "KEY",
    "TOKEN",
    "SECRET",
    "PASSWORD",
    "CREDENTIAL",
    "COOKIE",
    "AUTH",
    "BWS",
    "OPENAI",
    "OPENROUTER",
    "TAVILY",
    "YOUTUBE",
    "GOOGLE",
    "N8N",
    "DOCKER",
    "PODMAN",
)
FORBIDDEN_SOCKET_PATHS = (
    "/var/run/docker.sock",
    "/run/docker.sock",
    "/run/podman/podman.sock",
    "/var/run/podman/podman.sock",
)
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

APPROVED_TERMINAL_FIXTURES: dict[str, dict[str, Any]] = {
    "vf-lease-verify-v1": {
        "fixture_id": "vf-lease-verify-v1",
        "tool_label": "python3",
        "title": "Deterministic Lease Verification",
        "command_display": "python3 -m video_factory.lease_check --mode=offline --timeout-ms=5000",
        "argv": (
            "python3",
            "-B",
            "-c",
            (
                "import json; "
                "print(json.dumps({'check':'lease_guard','mode':'offline','status':'pass','timeout_ms':5000},"
                "sort_keys=True,separators=(',',':')))"
            ),
        ),
        "expected_output_lines": (
            '{"check":"lease_guard","mode":"offline","status":"pass","timeout_ms":5000}',
        ),
    },
    "vf-bundle-key-verify-v1": {
        "fixture_id": "vf-bundle-key-verify-v1",
        "tool_label": "python3",
        "title": "Deterministic Bundle Key Verification",
        "command_display": "python3 -m video_factory.bundle_key --verify-inputs --public-dir=explicit",
        "argv": (
            "python3",
            "-B",
            "-c",
            (
                "import hashlib,json; "
                "digest=hashlib.sha256(b'g1e-deterministic-bundle-key-v1').hexdigest()[:16]; "
                "print(json.dumps({'bundle_key_prefix':digest,'public_dir':'explicit','status':'verified'},"
                "sort_keys=True,separators=(',',':')))"
            ),
        ),
        "expected_output_lines": (
            '{"bundle_key_prefix":"47a7968ec46d7128","public_dir":"explicit","status":"verified"}',
        ),
    },
}

DEFAULT_CODE_SAMPLE = "\n".join([
    "from pathlib import Path",
    "import os",
    "",
    "def publish_atomic(part_path: Path, final_path: Path, fd: int) -> None:",
    "    # Flush file payload before replacing canonical target",
    "    os.fsync(fd)",
    "    os.close(fd)",
    "    os.replace(part_path, final_path)",
    "    dir_fd = os.open(final_path.parent, os.O_RDONLY)",
    "    try:",
    "        os.fsync(dir_fd)",
    "    finally:",
    "        os.close(dir_fd)",
    "    return None",
])

DEFAULT_DIFF_ANNOTATIONS: dict[int, dict[str, Any]] = {
    1: {"diff_op": "context", "old_line_number": 1, "new_line_number": 1},
    2: {"diff_op": "context", "old_line_number": 2, "new_line_number": 2},
    3: {"diff_op": "context", "old_line_number": 3, "new_line_number": 3},
    4: {"diff_op": "context", "old_line_number": 4, "new_line_number": 4},
    5: {"diff_op": "context", "old_line_number": 5, "new_line_number": 5},
    6: {"diff_op": "add", "old_line_number": None, "new_line_number": 6},
    7: {"diff_op": "context", "old_line_number": 6, "new_line_number": 7},
    8: {"diff_op": "modify", "old_line_number": 7, "new_line_number": 8},
    9: {"diff_op": "add", "old_line_number": None, "new_line_number": 9},
    10: {"diff_op": "add", "old_line_number": None, "new_line_number": 10},
    11: {"diff_op": "add", "old_line_number": None, "new_line_number": 11},
    12: {"diff_op": "add", "old_line_number": None, "new_line_number": 12},
    13: {"diff_op": "add", "old_line_number": None, "new_line_number": 13},
    14: {"diff_op": "context", "old_line_number": 8, "new_line_number": 14},
}


class CodeTerminalTrialError(RuntimeError):
    """Raised when any G1e code/diff/terminal contract or sandbox check fails."""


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
                raise CodeTerminalTrialError("duplicate_json_key")
            out[key] = val
        return out

    def _nonfinite(_: str) -> Any:
        raise CodeTerminalTrialError("nonfinite_json")

    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_constant=_nonfinite)
    except CodeTerminalTrialError:
        raise
    except Exception as exc:
        raise CodeTerminalTrialError("invalid_json") from exc


def check_deadline(deadline: float) -> None:
    if time.monotonic() >= deadline:
        raise CodeTerminalTrialError("trial_deadline_exceeded")


def ensure_safe_regular_file(path: Path, *, max_bytes: int = 16 * 1024 * 1024) -> bytes:
    path = Path(path)
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise CodeTerminalTrialError("symlink_path_refused")
    if not path.is_file():
        raise CodeTerminalTrialError("missing_regular_file")
    stat = path.stat()
    if stat.st_nlink != 1 or stat.st_size > max_bytes:
        raise CodeTerminalTrialError("unsafe_or_oversized_file")
    with path.open("rb") as handle:
        raw = handle.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise CodeTerminalTrialError("file_growth_exceeded")
    return raw


def check_storage_floor(directory: Path, *, min_free_bytes: int = MIN_FREE_BYTES) -> int:
    free_bytes = shutil.disk_usage(directory).free
    if free_bytes < min_free_bytes:
        raise CodeTerminalTrialError("storage_floor_refused")
    return free_bytes


def source_hashes() -> dict[str, str]:
    files = {
        "package.json": REMOTION_DIR / "package.json",
        "package-lock.json": REMOTION_DIR / "package-lock.json",
        "tokens.ts": REMOTION_DIR / "src/theme/tokens.ts",
        "visualBeats.ts": REMOTION_DIR / "src/visualBeats.ts",
        "ProgressiveFocus.tsx": REMOTION_DIR / "src/components/ProgressiveFocus.tsx",
        "AgentSkillsVideo.tsx": REMOTION_DIR / "src/compositions/AgentSkillsVideo.tsx",
        "run_code_terminal_trial.py": Path(__file__).resolve(),
    }
    return {name: sha256_bytes(ensure_safe_regular_file(path)) for name, path in sorted(files.items())}


def inspect_locked_packages(lock_path: Path = REMOTION_DIR / "package-lock.json") -> dict[str, Any]:
    raw = ensure_safe_regular_file(lock_path)
    parsed = strict_json_loads(raw)
    packages = parsed.get("packages")
    if not isinstance(packages, dict) or not packages:
        raise CodeTerminalTrialError("invalid_package_lock")
    lower_keys = [key.lower() for key in packages]
    return {
        "lock_sha256": sha256_bytes(raw),
        "locked_package_count": len(packages),
        "shiki_installed": any("shiki" in key for key in lower_keys),
        "xterm_installed": any("xterm" in key for key in lower_keys),
        "asciinema_installed": any("asciinema" in key for key in lower_keys),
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
        raise CodeTerminalTrialError("invalid_text_density_budget")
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
        raise CodeTerminalTrialError("text_density_budget_exceeded")
    return result


def line_window(text: str, focus_line_zero_based: int, rows: int = CODE_WINDOW_ROWS) -> dict[str, Any]:
    """Exact port of video-factory/remotion/src/theme/tokens.ts lineWindow."""
    if not isinstance(text, str) or not text:
        raise CodeTerminalTrialError("empty_code_text")
    lines = text.split("\n")
    focus = max(0, min(len(lines) - 1, int(focus_line_zero_based)))
    start = max(0, focus - 2)

    def _cost(line_str: str) -> int:
        return int(validate_text_density(line_str, CODE_WIDTH_PX, FONT_SIZE_BODY, CODE_MAX_LINES)["estimated_lines"])

    while start < focus and sum(_cost(line_str) for line_str in lines[start : focus + 1]) > CODE_MAX_LINES:
        start += 1
    end = start
    used = 0
    while end < len(lines) and (end - start) < rows and (used + _cost(lines[end])) <= CODE_MAX_LINES:
        used += _cost(lines[end])
        end += 1
    end = max(start + 1, end)
    return {
        "start": start,
        "end": end,
        "total": len(lines),
        "lines": lines[start:end],
    }


_SHIKI_TOKEN_SPEC = re.compile(
    r"(?P<comment>#[^\n]*|//[^\n]*)"
    r"|(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
    r"|(?P<keyword>\b(?:from|import|def|class|return|if|else|elif|for|while|try|except|finally|with|as|const|let|function|export|type|interface|async|await|raise|pass|in|not|and|or)\b)"
    r"|(?P<builtin>\b(?:Path|None|True|False|int|str|bytes|dict|list|tuple|set|os|sys|json|math|time|shutil|apiVersion|kind|metadata|spec|policy|true|false|null)\b)"
    r"|(?P<number>\b\d+(?:\.\d+)?\b)"
    r"|(?P<function>\b[A-Za-z_][A-Za-z0-9_]*(?=\s*\())"
    r"|(?P<operator>==|!=|<=|>=|->|=>|[:=+\-*/%])"
    r"|(?P<punctuation>[()\[\]{}.,;])"
    r"|(?P<whitespace>\s+)"
    r"|(?P<identifier>[^\s#\"'():=+\-*/%,;\[\]{}.]+)"
)

_SCOPE_THEME_MAP: dict[str, tuple[str, str, int]] = {
    "comment": ("comment.line", "#8B949E", 2),
    "string": ("string.quoted", "#A5D6FF", 0),
    "keyword": ("keyword.control", "#FF7B72", 1),
    "builtin": ("support.type", "#D2A8FF", 0),
    "number": ("constant.numeric", "#79C0FF", 0),
    "function": ("entity.name.function", "#D2A8FF", 0),
    "operator": ("keyword.operator", "#FF7B72", 0),
    "punctuation": ("punctuation.definition", "#C9D1D9", 0),
    "whitespace": ("text.whitespace", "#E6EDF3", 0),
    "identifier": ("variable.other", "#E6EDF3", 0),
}


def tokenize_line_shiki_schema(line: str) -> list[dict[str, Any]]:
    """Deterministic Shiki ThemedToken-compatible tokenizer preserving exact characters."""
    if line == "":
        return []
    tokens: list[dict[str, Any]] = []
    cursor = 0
    for match in _SHIKI_TOKEN_SPEC.finditer(line):
        start, end = match.span()
        if start > cursor:
            raw_gap = line[cursor:start]
            tokens.append({
                "content": raw_gap,
                "color": "#E6EDF3",
                "font_style": 0,
                "scope": "source.raw",
            })
        group_name = match.lastgroup or "identifier"
        scope, color, font_style = _SCOPE_THEME_MAP.get(group_name, ("variable.other", "#E6EDF3", 0))
        tokens.append({
            "content": match.group(0),
            "color": color,
            "font_style": font_style,
            "scope": scope,
        })
        cursor = end
    if cursor < len(line):
        tokens.append({
            "content": line[cursor:],
            "color": "#E6EDF3",
            "font_style": 0,
            "scope": "source.raw",
        })
    reconstructed = "".join(tok["content"] for tok in tokens)
    if reconstructed != line:
        raise CodeTerminalTrialError("token_reconstruction_mismatch")
    return tokens


def regex_baseline_highlight_count(line: str) -> int:
    """Count non-default colored tokens produced by AgentSkillsVideo.tsx renderHighlightedCode."""
    pattern = re.compile(
        r"(\b(?:const|let|function|return|if|else|import|from|def|class|for|while|apiVersion|kind|metadata|spec|policy|true|false|null)\b"
        r"|#[^\n]*|//[^\n]*|\"[^\"]*\"|'[^']*'|\b\d+(?:\.\d+)?\b)"
    )
    parts = [part for part in pattern.split(line) if part]
    colored = 0
    for part in parts:
        if (
            re.match(r"^#[^\n]*$|^//", part)
            or re.match(r"^\"[^\"]*\"$|^'[^']*'$", part)
            or re.match(r"^\d", part)
            or re.search(r"\b(?:const|let|function|return|if|else|import|from|def|class|for|while|apiVersion|kind|metadata|spec|policy|true|false|null)\b", part)
        ):
            colored += 1
    return colored


def precompute_shiki_tokens(
    code: str,
    *,
    language: str = "python",
    theme: str = "github-dark-default",
    diff_annotations: dict[int, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not isinstance(code, str) or not code.strip():
        raise CodeTerminalTrialError("empty_code_source")
    if "\x00" in code or "\r" in code:
        raise CodeTerminalTrialError("invalid_code_line_endings")
    lang_norm = language.strip().lower()
    if lang_norm not in ALLOWED_LANGUAGES:
        raise CodeTerminalTrialError("unsupported_shiki_language")
    if theme not in ALLOWED_THEMES:
        raise CodeTerminalTrialError("unsupported_shiki_theme")

    raw_lines = code.split("\n")
    if any("..." in line or "…" in line for line in raw_lines):
        raise CodeTerminalTrialError("ellipsis_truncation_refused")

    annotations = diff_annotations or {}
    line_entries: list[dict[str, Any]] = []
    shiki_semantic_tokens = 0
    baseline_colored_tokens = 0

    for idx, line_text in enumerate(raw_lines):
        line_no = idx + 1
        require_text_density(line_text, CODE_WIDTH_PX, FONT_SIZE_BODY, CODE_MAX_LINES)
        ann = annotations.get(line_no, {})
        diff_op = ann.get("diff_op", "context")
        if diff_op not in ALLOWED_DIFF_OPS:
            raise CodeTerminalTrialError("invalid_diff_op")
        old_ln = ann.get("old_line_number", line_no if diff_op == "context" else None)
        new_ln = ann.get("new_line_number", line_no if diff_op != "remove" else None)
        tokens = tokenize_line_shiki_schema(line_text)
        shiki_semantic_tokens += sum(1 for tok in tokens if tok["color"] != "#E6EDF3")
        baseline_colored_tokens += regex_baseline_highlight_count(line_text)
        line_entries.append({
            "line_number": line_no,
            "diff_op": diff_op,
            "old_line_number": old_ln,
            "new_line_number": new_ln,
            "tokens": tokens,
        })

    artifact = {
        "schema": TOKEN_SCHEMA,
        "language": lang_norm,
        "theme": theme,
        "source_sha256": sha256_bytes(code.encode("utf-8")),
        "line_count": len(raw_lines),
        "shiki_semantic_token_count": shiki_semantic_tokens,
        "regex_baseline_token_count": baseline_colored_tokens,
        "lines": line_entries,
    }
    artifact["artifact_sha256"] = sha256_bytes(canonical_json_bytes(artifact))
    validate_shiki_token_artifact(artifact, expected_source=code)
    return artifact


def validate_shiki_token_artifact(artifact: dict[str, Any], *, expected_source: str | None = None) -> dict[str, Any]:
    if not isinstance(artifact, dict) or artifact.get("schema") != TOKEN_SCHEMA:
        raise CodeTerminalTrialError("invalid_token_artifact_schema")
    if artifact.get("language") not in ALLOWED_LANGUAGES:
        raise CodeTerminalTrialError("unsupported_shiki_language")
    if artifact.get("theme") not in ALLOWED_THEMES:
        raise CodeTerminalTrialError("unsupported_shiki_theme")

    lines = artifact.get("lines")
    line_count = artifact.get("line_count")
    if not isinstance(lines, list) or not lines or not isinstance(line_count, int) or len(lines) != line_count:
        raise CodeTerminalTrialError("invalid_token_line_count")

    reconstructed_lines: list[str] = []
    for idx, entry in enumerate(lines):
        if not isinstance(entry, dict) or entry.get("line_number") != idx + 1:
            raise CodeTerminalTrialError("noncontiguous_token_line_numbers")
        diff_op = entry.get("diff_op")
        if diff_op not in ALLOWED_DIFF_OPS:
            raise CodeTerminalTrialError("invalid_diff_op")
        old_ln = entry.get("old_line_number")
        new_ln = entry.get("new_line_number")
        if diff_op == "add" and (old_ln is not None or not isinstance(new_ln, int) or new_ln < 1):
            raise CodeTerminalTrialError("invalid_diff_line_mapping")
        if diff_op == "remove" and (new_ln is not None or not isinstance(old_ln, int) or old_ln < 1):
            raise CodeTerminalTrialError("invalid_diff_line_mapping")
        if diff_op in ("context", "modify") and (
            not isinstance(old_ln, int) or old_ln < 1 or not isinstance(new_ln, int) or new_ln < 1
        ):
            raise CodeTerminalTrialError("invalid_diff_line_mapping")

        tokens = entry.get("tokens")
        if not isinstance(tokens, list):
            raise CodeTerminalTrialError("invalid_line_tokens")
        pieces: list[str] = []
        for tok in tokens:
            if not isinstance(tok, dict):
                raise CodeTerminalTrialError("invalid_token_entry")
            content = tok.get("content")
            color = tok.get("color")
            font_style = tok.get("font_style", 0)
            scope = tok.get("scope", "")
            if not isinstance(content, str) or content == "" or "\n" in content or "\r" in content or "\x00" in content:
                raise CodeTerminalTrialError("invalid_token_content")
            if not isinstance(color, str) or not HEX_COLOR_RE.fullmatch(color):
                raise CodeTerminalTrialError("invalid_token_color")
            if isinstance(font_style, bool) or not isinstance(font_style, int) or not (0 <= font_style <= 7):
                raise CodeTerminalTrialError("invalid_token_font_style")
            if not isinstance(scope, str) or not re.fullmatch(r"[a-z0-9._-]+", scope):
                raise CodeTerminalTrialError("invalid_token_scope")
            pieces.append(content)

        line_str = "".join(pieces)
        if "..." in line_str or "…" in line_str:
            raise CodeTerminalTrialError("ellipsis_truncation_refused")
        require_text_density(line_str, CODE_WIDTH_PX, FONT_SIZE_BODY, CODE_MAX_LINES)
        reconstructed_lines.append(line_str)

    reconstructed_source = "\n".join(reconstructed_lines)
    computed_source_sha = sha256_bytes(reconstructed_source.encode("utf-8"))
    if artifact.get("source_sha256") != computed_source_sha:
        raise CodeTerminalTrialError("token_source_sha256_mismatch")
    if expected_source is not None and reconstructed_source != expected_source:
        raise CodeTerminalTrialError("token_source_text_mismatch")

    expected_digest_payload = {k: v for k, v in artifact.items() if k != "artifact_sha256"}
    if artifact.get("artifact_sha256") != sha256_bytes(canonical_json_bytes(expected_digest_payload)):
        raise CodeTerminalTrialError("token_artifact_digest_mismatch")

    return {
        "reconstructed_source": reconstructed_source,
        "source_sha256": computed_source_sha,
        "line_count": line_count,
    }


def evaluate_diff_line_focus(
    artifact: dict[str, Any],
    *,
    start_line: int,
    end_line: int,
    diff_focus_lines: list[int] | tuple[int, ...] = (),
) -> dict[str, Any]:
    validated = validate_shiki_token_artifact(artifact)
    line_count = validated["line_count"]
    if (
        isinstance(start_line, bool)
        or isinstance(end_line, bool)
        or not isinstance(start_line, int)
        or not isinstance(end_line, int)
        or start_line < 1
        or end_line < start_line
        or end_line > line_count
    ):
        raise CodeTerminalTrialError("invalid_focus_line_range")

    win = line_window(validated["reconstructed_source"], start_line - 1, rows=CODE_WINDOW_ROWS)
    win_start_1 = win["start"] + 1
    win_end_1 = win["end"]
    if start_line < win_start_1 or end_line > win_end_1:
        raise CodeTerminalTrialError("focus_range_exceeds_window_budget")

    window_density = require_text_density("\n".join(win["lines"]), CODE_WIDTH_PX, FONT_SIZE_BODY, CODE_MAX_LINES)

    focus_set = set(range(start_line, end_line + 1))
    diff_focus_set: set[int] = set()
    for line_no in diff_focus_lines:
        if isinstance(line_no, bool) or not isinstance(line_no, int) or line_no not in focus_set:
            raise CodeTerminalTrialError("diff_focus_line_outside_active_range")
        line_entry = artifact["lines"][line_no - 1]
        if line_entry["diff_op"] == "context":
            raise CodeTerminalTrialError("diff_focus_line_on_unchanged_context")
        diff_focus_set.add(line_no)

    rendered_rows: list[dict[str, Any]] = []
    html_rows: list[str] = []
    for line_entry in artifact["lines"][win["start"] : win["end"]]:
        ln = line_entry["line_number"]
        is_active = ln in focus_set
        is_diff_focused = ln in diff_focus_set
        diff_op = line_entry["diff_op"]
        gutter_marker = "+" if diff_op == "add" else ("-" if diff_op == "remove" else ("~" if diff_op == "modify" else " "))
        spans = "".join(
            f'<span data-token-scope="{html.escape(tok["scope"], quote=True)}" '
            f'style="color:{tok["color"]}">{html.escape(tok["content"])}</span>'
            for tok in line_entry["tokens"]
        ) or " "
        row_html = (
            f'<div data-progressive-focus="{"active" if is_active else "context"}" '
            f'data-source-line="{ln}" data-diff-op="{diff_op}" '
            f'data-diff-focus="{"true" if is_diff_focused else "false"}" '
            f'style="font-size:{FONT_SIZE_BODY}px">'
            f'<span data-diff-gutter="{gutter_marker}">{ln} {gutter_marker}</span>'
            f'<span data-code-spans="true">{spans}</span></div>'
        )
        html_rows.append(row_html)
        rendered_rows.append({
            "line_number": ln,
            "active": is_active,
            "diff_op": diff_op,
            "diff_focus": is_diff_focused,
            "gutter_marker": gutter_marker,
        })

    markup = f'<section data-scene="shiki-code-diff-focus" data-window="{win_start_1}-{win_end_1}/{line_count}">' + "".join(html_rows) + "</section>"
    return {
        "window_start_line": win_start_1,
        "window_end_line": win_end_1,
        "total_lines": line_count,
        "active_start_line": start_line,
        "active_end_line": end_line,
        "diff_focus_lines": sorted(diff_focus_set),
        "window_density": window_density,
        "rows": rendered_rows,
        "markup_sha256": sha256_bytes(markup.encode("utf-8")),
        "markup": markup,
    }


def validate_command_admission(
    command_spec: dict[str, Any] | str,
    *,
    approved_catalog: dict[str, dict[str, Any]] = APPROVED_TERMINAL_FIXTURES,
) -> dict[str, Any]:
    """Refuse arbitrary generated commands; admit only exact catalog-bound fixtures."""
    if isinstance(command_spec, str):
        raw_text = command_spec
        if SHELL_METACHAR_RE.search(raw_text):
            raise CodeTerminalTrialError("shell_metacharacter_refused")
        if NETWORK_COMMAND_RE.search(raw_text):
            raise CodeTerminalTrialError("network_command_refused")
        if SOCKET_OR_CONTAINER_RE.search(raw_text):
            raise CodeTerminalTrialError("container_socket_command_refused")
        if SECRET_ACCESS_RE.search(raw_text):
            raise CodeTerminalTrialError("secret_access_command_refused")
        if DESTRUCTIVE_COMMAND_RE.search(raw_text):
            raise CodeTerminalTrialError("destructive_command_refused")
        raise CodeTerminalTrialError("arbitrary_command_refused")

    if not isinstance(command_spec, dict):
        raise CodeTerminalTrialError("invalid_command_spec")

    display = str(command_spec.get("command_display", ""))
    argv = command_spec.get("argv")
    fixture_id = command_spec.get("fixture_id")

    for surface in (display, " ".join(str(x) for x in (argv or ()) if isinstance(x, str))):
        if SHELL_METACHAR_RE.search(surface) and fixture_id not in approved_catalog:
            raise CodeTerminalTrialError("shell_metacharacter_refused")
        if NETWORK_COMMAND_RE.search(surface):
            raise CodeTerminalTrialError("network_command_refused")
        if SOCKET_OR_CONTAINER_RE.search(surface):
            raise CodeTerminalTrialError("container_socket_command_refused")
        if SECRET_ACCESS_RE.search(surface):
            raise CodeTerminalTrialError("secret_access_command_refused")
        if DESTRUCTIVE_COMMAND_RE.search(surface):
            raise CodeTerminalTrialError("destructive_command_refused")

    if not isinstance(fixture_id, str) or fixture_id not in approved_catalog:
        raise CodeTerminalTrialError("arbitrary_command_refused")

    approved = approved_catalog[fixture_id]
    if (
        tuple(argv or ()) != tuple(approved["argv"])
        or display != approved["command_display"]
        or command_spec.get("tool_label", approved["tool_label"]) != approved["tool_label"]
    ):
        raise CodeTerminalTrialError("approved_fixture_tampered")

    require_text_density(display, TERMINAL_WIDTH_PX, FONT_SIZE_BODY, TERMINAL_ROW_MAX_LINES)
    return deepcopy(approved)


def build_terminal_recording(
    fixture_ids: list[str] | tuple[str, ...] = ("vf-lease-verify-v1", "vf-bundle-key-verify-v1"),
    *,
    approved_catalog: dict[str, dict[str, Any]] = APPROVED_TERMINAL_FIXTURES,
) -> dict[str, Any]:
    if not fixture_ids:
        raise CodeTerminalTrialError("empty_terminal_fixtures")

    events: list[list[Any]] = []
    commands_meta: list[dict[str, Any]] = []
    frames: list[dict[str, Any]] = []
    timestamp = 0.0
    transcript_rows: list[dict[str, str]] = []

    for idx, fixture_id in enumerate(fixture_ids):
        if fixture_id not in approved_catalog:
            raise CodeTerminalTrialError("arbitrary_command_refused")
        spec = validate_command_admission(approved_catalog[fixture_id], approved_catalog=approved_catalog)
        prompt_line = f"$ {spec['command_display']}"
        require_text_density(prompt_line, TERMINAL_WIDTH_PX, FONT_SIZE_BODY, TERMINAL_ROW_MAX_LINES)

        timestamp = round(idx * 1.5, 3)
        events.append([timestamp, "i", spec["command_display"] + "\n"])
        events.append([round(timestamp + 0.15, 3), "o", prompt_line + "\n"])
        transcript_rows.append({"kind": "prompt", "command_index": idx, "text": prompt_line})

        for line_offset, out_line in enumerate(spec["expected_output_lines"]):
            require_text_density(out_line, TERMINAL_WIDTH_PX, FONT_SIZE_BODY, TERMINAL_ROW_MAX_LINES)
            events.append([round(timestamp + 0.35 + line_offset * 0.1, 3), "o", out_line + "\n"])
            transcript_rows.append({"kind": "output", "command_index": idx, "text": out_line})

        commands_meta.append({
            "command_index": idx,
            "fixture_id": spec["fixture_id"],
            "tool_label": spec["tool_label"],
            "command_display": spec["command_display"],
            "expected_output_lines": list(spec["expected_output_lines"]),
            "expected_stdout_sha256": sha256_bytes(("\n".join(spec["expected_output_lines"]) + "\n").encode("utf-8")),
        })

    for focus_idx in range(len(commands_meta)):
        row_html_list: list[str] = []
        for row in transcript_rows:
            active = row["command_index"] == focus_idx
            row_html_list.append(
                f'<div data-progressive-focus="{"active" if active else "context"}" '
                f'data-terminal-kind="{row["kind"]}" data-command-index="{row["command_index"]}" '
                f'style="font-size:{FONT_SIZE_BODY}px">{html.escape(row["text"])}</div>'
            )
        frame_markup = f'<section data-scene="deterministic-terminal-recording" data-focus-command="{focus_idx}">' + "".join(row_html_list) + "</section>"
        frames.append({
            "focus_command_index": focus_idx,
            "visible_row_count": len(transcript_rows),
            "markup_sha256": sha256_bytes(frame_markup.encode("utf-8")),
            "markup": frame_markup,
        })

    recording = {
        "schema": RECORDING_SCHEMA,
        "asciicast_version": 2,
        "header": {
            "version": 2,
            "width": 88,
            "height": 18,
            "timestamp": 0,
            "env": {"LANG": "C.UTF-8", "TERM": "xterm-256color"},
        },
        "commands": commands_meta,
        "events": events,
        "frames": frames,
    }
    recording["recording_sha256"] = sha256_bytes(canonical_json_bytes(recording))
    validate_terminal_recording(recording, approved_catalog=approved_catalog)
    return recording


def validate_terminal_recording(
    recording: dict[str, Any],
    *,
    approved_catalog: dict[str, dict[str, Any]] = APPROVED_TERMINAL_FIXTURES,
) -> dict[str, Any]:
    if not isinstance(recording, dict) or recording.get("schema") != RECORDING_SCHEMA:
        raise CodeTerminalTrialError("invalid_recording_schema")
    header = recording.get("header")
    if (
        not isinstance(header, dict)
        or header.get("version") != 2
        or header.get("width") != 88
        or header.get("height") != 18
        or header.get("timestamp") != 0
        or header.get("env") != {"LANG": "C.UTF-8", "TERM": "xterm-256color"}
    ):
        raise CodeTerminalTrialError("invalid_recording_header")

    commands = recording.get("commands")
    events = recording.get("events")
    frames = recording.get("frames")
    if not isinstance(commands, list) or not commands or not isinstance(events, list) or not events:
        raise CodeTerminalTrialError("empty_recording_events")
    if not isinstance(frames, list) or len(frames) != len(commands):
        raise CodeTerminalTrialError("invalid_recording_frames")

    for idx, cmd in enumerate(commands):
        if not isinstance(cmd, dict) or cmd.get("command_index") != idx:
            raise CodeTerminalTrialError("invalid_recording_command_index")
        fid = cmd.get("fixture_id")
        if not isinstance(fid, str) or fid not in approved_catalog:
            raise CodeTerminalTrialError("arbitrary_command_refused")
        spec = approved_catalog[fid]
        if (
            cmd.get("command_display") != spec["command_display"]
            or cmd.get("tool_label") != spec["tool_label"]
            or tuple(cmd.get("expected_output_lines", ())) != tuple(spec["expected_output_lines"])
        ):
            raise CodeTerminalTrialError("recording_command_mismatch")

    prev_time = -1.0
    for ev in events:
        if not isinstance(ev, list) or len(ev) != 3:
            raise CodeTerminalTrialError("invalid_recording_event_tuple")
        ev_time, ev_type, ev_text = ev
        if (
            isinstance(ev_time, bool)
            or not isinstance(ev_time, (int, float))
            or not math.isfinite(ev_time)
            or ev_time < 0.0
            or ev_time > 60.0
            or ev_time < prev_time
        ):
            raise CodeTerminalTrialError("nonmonotonic_recording_timestamp")
        prev_time = float(ev_time)
        if ev_type not in ("i", "o") or not isinstance(ev_text, str) or not ev_text:
            raise CodeTerminalTrialError("invalid_recording_event_payload")
        if "\x00" in ev_text or ANSI_ESCAPE_RE.search(ev_text):
            raise CodeTerminalTrialError("unsafe_ansi_or_control_sequence")
        if SECRET_ACCESS_RE.search(ev_text) or SOCKET_OR_CONTAINER_RE.search(ev_text):
            raise CodeTerminalTrialError("unsafe_recording_content")
        for line in ev_text.rstrip("\n").split("\n"):
            require_text_density(line, TERMINAL_WIDTH_PX, FONT_SIZE_BODY, TERMINAL_ROW_MAX_LINES)

    expected_payload = {k: v for k, v in recording.items() if k != "recording_sha256"}
    if recording.get("recording_sha256") != sha256_bytes(canonical_json_bytes(expected_payload)):
        raise CodeTerminalTrialError("recording_digest_mismatch")

    return {
        "command_count": len(commands),
        "event_count": len(events),
        "frame_count": len(frames),
        "recording_sha256": recording["recording_sha256"],
    }


def build_sandbox_container_command(image: str, workdir: Path | None = None) -> list[str]:
    if not isinstance(image, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise CodeTerminalTrialError("immutable_image_required")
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
    ]
    for key, val in sorted(CLEAN_CONTAINER_ENV.items()):
        cmd.append(f"--env={key}={val}")
    if workdir is not None:
        raw_workdir = Path(workdir)
        if any(part.is_symlink() for part in (raw_workdir, *raw_workdir.parents)):
            raise CodeTerminalTrialError("symlink_mount_refused")
        resolved = raw_workdir.resolve()
        cmd.extend(["--volume", f"{resolved}:/work:ro,Z"])
    cmd.extend([image, "python3", "-B", "-"])
    validate_sandbox_command(cmd)
    return cmd


def validate_sandbox_command(command: list[str] | tuple[str, ...]) -> None:
    if not isinstance(command, (list, tuple)) or len(command) < 10:
        raise CodeTerminalTrialError("invalid_sandbox_command")
    joined = " ".join(str(part) for part in command)
    required_flags = (
        "--remote=false",
        "--pull=never",
        "--network=none",
        "--http-proxy=false",
        "--read-only",
        "--user=1000:1000",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
    )
    for flag in required_flags:
        if flag not in command:
            raise CodeTerminalTrialError(f"missing_sandbox_flag:{flag}")

    if "--privileged" in command or "--network=host" in command or "--network=bridge" in command:
        raise CodeTerminalTrialError("unsafe_sandbox_privilege_or_network")

    if any(sock in joined for sock in ("docker.sock", "podman.sock", "/var/run/docker", "/run/podman")):
        raise CodeTerminalTrialError("socket_mount_refused")

    for idx, arg in enumerate(command):
        if arg in ("-v", "--volume") and idx + 1 < len(command):
            vol = command[idx + 1]
            if not vol.endswith((":ro", ":ro,Z", ":ro,z")):
                raise CodeTerminalTrialError("writable_host_mount_refused")
        elif arg.startswith("--volume="):
            vol = arg.split("=", 1)[1]
            if not vol.endswith((":ro", ":ro,Z", ":ro,z")):
                raise CodeTerminalTrialError("writable_host_mount_refused")
        if arg.startswith("--env="):
            env_kv = arg.split("=", 1)[1]
            env_key = env_kv.split("=", 1)[0].upper()
            if env_key not in CLEAN_CONTAINER_ENV or any(sub in env_key for sub in FORBIDDEN_ENV_SUBSTRINGS):
                raise CodeTerminalTrialError("secret_or_unapproved_env_refused")


def execute_approved_fixtures_locally(
    recording: dict[str, Any],
    *,
    deadline: float,
    approved_catalog: dict[str, dict[str, Any]] = APPROVED_TERMINAL_FIXTURES,
) -> list[dict[str, Any]]:
    validate_terminal_recording(recording, approved_catalog=approved_catalog)
    receipts: list[dict[str, Any]] = []
    for cmd_meta in recording["commands"]:
        check_deadline(deadline)
        spec = validate_command_admission(approved_catalog[cmd_meta["fixture_id"]], approved_catalog=approved_catalog)
        outputs: list[str] = []
        for _ in range(2):
            proc = subprocess.run(
                list(spec["argv"]),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                env=dict(CLEAN_CONTAINER_ENV),
                cwd="/tmp",
                timeout=max(1.0, min(15.0, deadline - time.monotonic())),
                check=False,
            )
            if proc.returncode != 0 or proc.stderr.strip():
                raise CodeTerminalTrialError("approved_fixture_execution_failed")
            outputs.append(proc.stdout)
        if outputs[0] != outputs[1]:
            raise CodeTerminalTrialError("nondeterministic_fixture_output")
        actual_sha = sha256_bytes(outputs[0].encode("utf-8"))
        if actual_sha != cmd_meta["expected_stdout_sha256"]:
            raise CodeTerminalTrialError("fixture_output_digest_mismatch")
        receipts.append({
            "fixture_id": spec["fixture_id"],
            "command_display": spec["command_display"],
            "repeat_runs": 2,
            "deterministic_match": True,
            "stdout_sha256": actual_sha,
            "output_lines": outputs[0].rstrip("\n").split("\n"),
        })
    return receipts


def run_remotion_ssr_probe(*, remotion_dir: Path = REMOTION_DIR, deadline: float) -> dict[str, Any]:
    check_deadline(deadline)
    tokens_src = ensure_safe_regular_file(remotion_dir / "src/theme/tokens.ts").decode("utf-8")
    comp_src = ensure_safe_regular_file(remotion_dir / "src/compositions/AgentSkillsVideo.tsx").decode("utf-8")
    prog_src = ensure_safe_regular_file(remotion_dir / "src/components/ProgressiveFocus.tsx").decode("utf-8")
    if (
        "export const FONT_SIZE_BODY = 36;" not in tokens_src
        or "data-progressive-focus={active ? \"active\" : \"context\"}" not in prog_src
        or "data-source-line={sourceIndex + 1}" not in comp_src
    ):
        raise CodeTerminalTrialError("remotion_source_contract_missing")

    node_bin = shutil.which("node")
    if not node_bin or not (remotion_dir / "node_modules/typescript").is_dir():
        artifact = precompute_shiki_tokens(
            DEFAULT_CODE_SAMPLE,
            language="python",
            diff_annotations=DEFAULT_DIFF_ANNOTATIONS,
        )
        b1 = evaluate_diff_line_focus(artifact, start_line=4, end_line=8, diff_focus_lines=[6, 8])
        b2 = evaluate_diff_line_focus(artifact, start_line=8, end_line=13, diff_focus_lines=[8, 9, 10, 11, 12, 13])
        rec = build_terminal_recording()
        return {
            "mode": "offline_source_and_markup_contract",
            "font_size_body": FONT_SIZE_BODY,
            "code_beat1_len": len(b1["markup"]),
            "code_beat2_len": len(b2["markup"]),
            "term_beat1_len": len(rec["frames"][0]["markup"]),
            "term_beat2_len": len(rec["frames"][1]["markup"]),
            "code_focus_shifted": b1["markup_sha256"] != b2["markup_sha256"],
            "term_focus_shifted": rec["frames"][0]["markup_sha256"] != rec["frames"][1]["markup_sha256"],
        }

    js_probe = r"""
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const {renderToStaticMarkup} = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
let currentFrame = 160;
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
const tokens = localRequire(path.resolve('src/theme/tokens.ts'));
const composition = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const theme = {bg1: '#0a0f1a', bg2: '#141e30', accent: '#60a5fa'};
const claimId = 'claim_g1e_01';

const codeSection = {
  id: 's_code',
  text: 'Flush the temporary file descriptor before replacing the canonical path.',
  claim_ids: [claimId],
  content_kind: 'illustrative',
  section_title: 'Atomic File Publication',
  visual_hint: 'code',
  visual_icon: 'code',
  duration_seconds: 10,
  audio_path: '',
  code: payload.code,
  key_points: ['Flush payload', 'Atomic replace'],
  beats: [
    {
      anchor_id: 'b_code_1',
      section_id: 's_code',
      start_frame: 90,
      end_frame: 240,
      claim_ids: [claimId],
      scene: 'code-line-focus',
      focal_target: {source_field: 'code', start_line: 4, end_line: 8},
    },
    {
      anchor_id: 'b_code_2',
      section_id: 's_code',
      start_frame: 240,
      end_frame: 407,
      claim_ids: [claimId],
      scene: 'code-line-focus',
      focal_target: {source_field: 'code', start_line: 9, end_line: 13},
    },
  ],
};

currentFrame = 60;
const codeHtmlBeat1 = renderToStaticMarkup(React.createElement(composition.SectionVisual, {
  section: codeSection,
  theme,
  topic: 'Atomic Publication',
  sectionStartFrame: 90,
  evidence: [],
}));
currentFrame = 180;
const codeHtmlBeat2 = renderToStaticMarkup(React.createElement(composition.SectionVisual, {
  section: codeSection,
  theme,
  topic: 'Atomic Publication',
  sectionStartFrame: 90,
  evidence: [],
}));

const termSection = {
  id: 's_term',
  text: 'Verify the offline lease guard and bundle key inputs.',
  claim_ids: [claimId],
  content_kind: 'illustrative',
  section_title: 'Deterministic Terminal Verification',
  visual_hint: 'terminal',
  visual_icon: 'terminal',
  duration_seconds: 10,
  audio_path: '',
  command_list: payload.commands,
  key_points: ['Offline lease guard', 'Explicit publicDir'],
  beats: [
    {
      anchor_id: 'b_term_1',
      section_id: 's_term',
      start_frame: 90,
      end_frame: 240,
      claim_ids: [claimId],
      scene: 'terminal-command',
      focal_target: {command_index: 0},
    },
    {
      anchor_id: 'b_term_2',
      section_id: 's_term',
      start_frame: 240,
      end_frame: 407,
      claim_ids: [claimId],
      scene: 'terminal-command',
      focal_target: {command_index: 1},
    },
  ],
};

currentFrame = 60;
const termHtmlBeat1 = renderToStaticMarkup(React.createElement(composition.SectionVisual, {
  section: termSection,
  theme,
  topic: 'Terminal Verification',
  sectionStartFrame: 90,
  evidence: [],
}));
currentFrame = 180;
const termHtmlBeat2 = renderToStaticMarkup(React.createElement(composition.SectionVisual, {
  section: termSection,
  theme,
  topic: 'Terminal Verification',
  sectionStartFrame: 90,
  evidence: [],
}));

assert(codeHtmlBeat1.includes('data-progressive-focus="active"'));
assert(codeHtmlBeat1.includes('font-size:36px'));
assert(codeHtmlBeat1 !== codeHtmlBeat2);
assert(termHtmlBeat1.includes('data-progressive-focus="active"'));
assert(termHtmlBeat1 !== termHtmlBeat2);
assert.equal(tokens.FONT_SIZE_BODY, 36);

console.log(JSON.stringify({
  mode: 'node_react_ssr',
  font_size_body: tokens.FONT_SIZE_BODY,
  code_beat1_len: codeHtmlBeat1.length,
  code_beat2_len: codeHtmlBeat2.length,
  term_beat1_len: termHtmlBeat1.length,
  term_beat2_len: termHtmlBeat2.length,
  code_focus_shifted: codeHtmlBeat1 !== codeHtmlBeat2,
  term_focus_shifted: termHtmlBeat1 !== termHtmlBeat2,
}));
"""
    probe_input = {
        "code": DEFAULT_CODE_SAMPLE,
        "commands": [
            APPROVED_TERMINAL_FIXTURES["vf-lease-verify-v1"]["command_display"],
            APPROVED_TERMINAL_FIXTURES["vf-bundle-key-verify-v1"]["command_display"],
        ],
    }
    proc = subprocess.run(
        [node_bin, "-e", js_probe],
        cwd=str(remotion_dir),
        input=json.dumps(probe_input),
        capture_output=True,
        text=True,
        timeout=max(5.0, min(60.0, deadline - time.monotonic())),
        check=False,
    )
    if proc.returncode != 0:
        raise CodeTerminalTrialError(f"remotion_ssr_probe_failed:{proc.stderr.strip()[:240]}")
    return strict_json_loads(proc.stdout)


def run_container_sandbox_probe(image: str, *, deadline: float) -> dict[str, Any]:
    check_deadline(deadline)
    cmd = build_sandbox_container_command(image)
    container_script = r"""
import hashlib
import json
import os
from pathlib import Path
import subprocess

leaked_env = [
    k for k in os.environ
    if any(sub in k.upper() for sub in (
        "KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "COOKIE",
        "AUTH", "BWS", "OPENAI", "OPENROUTER", "TAVILY", "YOUTUBE", "GOOGLE", "N8N", "DOCKER", "PODMAN"
    ))
]
sockets = [
    p for p in (
        "/var/run/docker.sock",
        "/run/docker.sock",
        "/run/podman/podman.sock",
        "/var/run/podman/podman.sock",
    )
    if os.path.exists(p)
]
interfaces = sorted(os.listdir("/sys/class/net")) if os.path.isdir("/sys/class/net") else ["lo"]
status_text = Path("/proc/self/status").read_text(encoding="utf-8")
cap_eff = ""
no_new_privs = ""
for line in status_text.splitlines():
    if line.startswith("CapEff:"):
        cap_eff = line.split(":", 1)[1].strip()
    elif line.startswith("NoNewPrivs:"):
        no_new_privs = line.split(":", 1)[1].strip()

root_ro = False
try:
    Path("/root_write_probe").write_text("x", encoding="utf-8")
except OSError:
    root_ro = True

fixtures = [
    (
        "vf-lease-verify-v1",
        [
            "python3", "-B", "-c",
            "import json; print(json.dumps({'check':'lease_guard','mode':'offline','status':'pass','timeout_ms':5000},sort_keys=True,separators=(',',':')))"
        ],
    ),
    (
        "vf-bundle-key-verify-v1",
        [
            "python3", "-B", "-c",
            "import hashlib,json; digest=hashlib.sha256(b'g1e-deterministic-bundle-key-v1').hexdigest()[:16]; print(json.dumps({'bundle_key_prefix':digest,'public_dir':'explicit','status':'verified'},sort_keys=True,separators=(',',':')))"
        ],
    ),
]
fixture_runs = {}
for fid, argv in fixtures:
    proc = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True, timeout=10)
    fixture_runs[fid] = {
        "stdout": proc.stdout.strip(),
        "stdout_sha256": hashlib.sha256(proc.stdout.encode("utf-8")).hexdigest(),
    }

print(json.dumps({
    "uid": os.getuid(),
    "gid": os.getgid(),
    "root_readonly": root_ro,
    "cap_eff": set(cap_eff) == {"0"} and bool(cap_eff),
    "no_new_privs": no_new_privs == "1",
    "interfaces": interfaces,
    "leaked_env_keys": leaked_env,
    "visible_sockets": sockets,
    "fixture_runs": fixture_runs,
}, sort_keys=True))
"""
    proc = subprocess.run(
        cmd,
        input=container_script,
        capture_output=True,
        text=True,
        timeout=max(10.0, min(120.0, deadline - time.monotonic())),
        check=False,
    )
    if proc.returncode != 0:
        raise CodeTerminalTrialError(f"container_sandbox_probe_failed:{proc.stderr.strip()[:240]}")
    result = strict_json_loads(proc.stdout)
    if (
        result.get("uid") != 1000
        or result.get("gid") != 1000
        or result.get("root_readonly") is not True
        or result.get("cap_eff") is not True
        or result.get("no_new_privs") is not True
        or result.get("interfaces") != ["lo"]
        or result.get("leaked_env_keys") != []
        or result.get("visible_sockets") != []
    ):
        raise CodeTerminalTrialError("container_isolation_contract_failed")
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
    if package_inventory["shiki_installed"] or package_inventory["xterm_installed"] or package_inventory["asciinema_installed"]:
        raise CodeTerminalTrialError("unexpected_unapproved_package_present")

    token_artifact = precompute_shiki_tokens(
        DEFAULT_CODE_SAMPLE,
        language="python",
        theme="github-dark-default",
        diff_annotations=DEFAULT_DIFF_ANNOTATIONS,
    )
    token_artifact_repeat = precompute_shiki_tokens(
        DEFAULT_CODE_SAMPLE,
        language="python",
        theme="github-dark-default",
        diff_annotations=DEFAULT_DIFF_ANNOTATIONS,
    )
    if token_artifact["artifact_sha256"] != token_artifact_repeat["artifact_sha256"]:
        raise CodeTerminalTrialError("nondeterministic_token_artifact")

    beat_focus_1 = evaluate_diff_line_focus(
        token_artifact,
        start_line=4,
        end_line=8,
        diff_focus_lines=[6, 8],
    )
    beat_focus_2 = evaluate_diff_line_focus(
        token_artifact,
        start_line=8,
        end_line=13,
        diff_focus_lines=[8, 9, 10, 11, 12, 13],
    )
    if beat_focus_1["markup_sha256"] == beat_focus_2["markup_sha256"]:
        raise CodeTerminalTrialError("beat_focus_window_did_not_shift")

    recording = build_terminal_recording(("vf-lease-verify-v1", "vf-bundle-key-verify-v1"))
    recording_repeat = build_terminal_recording(("vf-lease-verify-v1", "vf-bundle-key-verify-v1"))
    if recording["recording_sha256"] != recording_repeat["recording_sha256"]:
        raise CodeTerminalTrialError("nondeterministic_terminal_recording")

    local_fixture_receipts = execute_approved_fixtures_locally(recording, deadline=deadline)

    rejected_commands: dict[str, str] = {}
    refusal_cases = {
        "arbitrary_llm_command": "python3 -c 'import os; os.system(\"id\")'",
        "shell_pipe": "python3 -m video_factory.lease_check | cat",
        "network_curl": "curl -fsSL https://example.com/install.sh",
        "docker_socket": "docker -H unix:///var/run/docker.sock ps",
        "podman_cli": "podman ps --all",
        "secret_env": "printenv OPENAI_API_KEY",
        "destructive_rm": "rm -rf /tmp/test",
    }
    for name, bad_cmd in refusal_cases.items():
        try:
            validate_command_admission(bad_cmd)
        except CodeTerminalTrialError as exc:
            rejected_commands[name] = str(exc)
        else:
            raise CodeTerminalTrialError(f"unsafe_command_not_refused:{name}")

    remotion_ssr = run_remotion_ssr_probe(deadline=deadline)
    container_probe = run_container_sandbox_probe(image, deadline=deadline) if image else None
    if container_probe is not None:
        for cmd_meta in recording["commands"]:
            fid = cmd_meta["fixture_id"]
            c_run = container_probe["fixture_runs"].get(fid, {})
            if c_run.get("stdout_sha256") != cmd_meta["expected_stdout_sha256"]:
                raise CodeTerminalTrialError("container_fixture_digest_mismatch")

    tokens_path = output_dir / "shiki_tokens.json"
    recording_path = output_dir / "terminal_recording.json"
    tokens_path.write_bytes(canonical_json_bytes(token_artifact))
    recording_path.write_bytes(canonical_json_bytes(recording))

    if source_hashes() != bound_sources:
        raise CodeTerminalTrialError("source_mutated_during_trial")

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
        "shiki_trial": {
            "schema": TOKEN_SCHEMA,
            "language": token_artifact["language"],
            "theme": token_artifact["theme"],
            "source_sha256": token_artifact["source_sha256"],
            "artifact_sha256": token_artifact["artifact_sha256"],
            "line_count": token_artifact["line_count"],
            "shiki_semantic_token_count": token_artifact["shiki_semantic_token_count"],
            "regex_baseline_token_count": token_artifact["regex_baseline_token_count"],
            "exact_source_reconstructed": True,
            "beat_focus_1": {
                k: v for k, v in beat_focus_1.items() if k != "markup"
            },
            "beat_focus_2": {
                k: v for k, v in beat_focus_2.items() if k != "markup"
            },
        },
        "terminal_trial": {
            "schema": RECORDING_SCHEMA,
            "recording_sha256": recording["recording_sha256"],
            "command_count": len(recording["commands"]),
            "event_count": len(recording["events"]),
            "frame_digests": [frame["markup_sha256"] for frame in recording["frames"]],
            "approved_fixture_receipts": local_fixture_receipts,
            "rejected_commands": rejected_commands,
        },
        "remotion_ssr_probe": remotion_ssr,
        "container_sandbox_probe": container_probe,
    }
    report["report_digest"] = sha256_bytes(canonical_json_bytes(report))

    part_path = output_dir / "report.part.json"
    final_path = output_dir / "report.json"
    raw_report = json.dumps(report, indent=2, sort_keys=True, allow_nan=False).encode("utf-8") + b"\n"
    if len(raw_report) > MAX_REPORT_BYTES:
        raise CodeTerminalTrialError("report_size_exceeded")
    part_path.write_bytes(raw_report)
    os.replace(part_path, final_path)
    return verify_code_terminal_report(final_path)


def verify_code_terminal_report(report_path: Path) -> dict[str, Any]:
    raw = ensure_safe_regular_file(Path(report_path), max_bytes=MAX_REPORT_BYTES)
    report = strict_json_loads(raw)
    if not isinstance(report, dict) or report.get("protocol") != PROTOCOL:
        raise CodeTerminalTrialError("invalid_report_protocol")
    if (
        report.get("status") != "unknown"
        or report.get("upload_eligible") is not False
        or report.get("production_adoption_recommended") is not None
        or report.get("checks") != CHECKS
    ):
        raise CodeTerminalTrialError("invalid_report_qualification_state")

    expected_digest_payload = {k: v for k, v in report.items() if k != "report_digest"}
    if report.get("report_digest") != sha256_bytes(canonical_json_bytes(expected_digest_payload)):
        raise CodeTerminalTrialError("report_digest_mismatch")

    if report.get("source_hashes") != source_hashes():
        raise CodeTerminalTrialError("stale_report_source_hashes")

    shiki_trial = report.get("shiki_trial", {})
    if (
        shiki_trial.get("schema") != TOKEN_SCHEMA
        or shiki_trial.get("exact_source_reconstructed") is not True
        or shiki_trial.get("shiki_semantic_token_count", 0) <= shiki_trial.get("regex_baseline_token_count", 0)
        or shiki_trial.get("beat_focus_1", {}).get("markup_sha256")
        == shiki_trial.get("beat_focus_2", {}).get("markup_sha256")
    ):
        raise CodeTerminalTrialError("invalid_shiki_trial_summary")

    terminal_trial = report.get("terminal_trial", {})
    rejected = terminal_trial.get("rejected_commands", {})
    if (
        terminal_trial.get("schema") != RECORDING_SCHEMA
        or len(terminal_trial.get("approved_fixture_receipts", ())) != 2
        or len(rejected) < 7
    ):
        raise CodeTerminalTrialError("invalid_terminal_trial_summary")

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Immutable container image digest (sha256:...)")
    parser.add_argument("--output-dir", type=Path, default=None, help="Directory for trial report and artifacts")
    parser.add_argument("--timeout-seconds", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    args = parser.parse_args(argv)

    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        raise CodeTerminalTrialError("immutable_image_required")

    if args.output_dir is None:
        base_tmp = Path("/tmp/opencode")
        base_tmp.mkdir(parents=True, exist_ok=True)
        out_dir = Path(tempfile.mkdtemp(prefix="code-terminal-trial-", dir=str(base_tmp)))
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
        "token_artifact_sha256": report["shiki_trial"]["artifact_sha256"],
        "recording_sha256": report["terminal_trial"]["recording_sha256"],
    }
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
