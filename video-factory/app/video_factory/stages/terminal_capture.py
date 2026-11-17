"""Approved sandboxed terminal fixture recording & validation (B5, stdlib only).

Captures strictly allowlisted, repeatable demonstration fixtures under a sanitized
environment with bounded ANSI-stripped output. Never executes arbitrary LLM or
user-supplied command strings, never mounts host sockets, and never exposes
credentials or network tools.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import re
from typing import Any, Callable, Iterable, Optional, Sequence

RECORDING_SCHEMA = "terminal-recording-v1"
RECORDING_VERSION = "sandbox-terminal-v1"
SANITIZED_TERMINAL_ENV = {"LANG": "C.UTF-8", "TERM": "xterm-256color"}
TRUTHFUL_DISCLOSURE = "Approved sandboxed fixture · repeatable output"

MAX_STEPS_PER_RECORDING = 4
MAX_OUTPUT_LINES_PER_STEP = 4
MAX_LINE_CHARS = 72
TERM_WIDTH = 88
TERM_HEIGHT = 18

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
    r"|OPENAI_API_KEY|BWS_ACCESS_TOKEN|OPENROUTER_API_KEY|TAVILY_API_KEY|N8N_|YOUTUBE_|ELEVENLABS_",
    re.IGNORECASE,
)
DESTRUCTIVE_COMMAND_RE = re.compile(
    r"\b(?:rm|mv|cp|dd|shred|chmod|chown|chgrp|mkfs|mount|umount|tee|truncate|kill|pkill)\b",
    re.IGNORECASE,
)
FORBIDDEN_ENV_KEYS_RE = re.compile(
    r"(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|COOKIE|AUTH|BWS|OPENAI|OPENROUTER|TAVILY|YOUTUBE|GOOGLE|N8N|ELEVENLABS)",
    re.IGNORECASE,
)


class TerminalRecordingError(ValueError):
    """Raised when an unapproved command, unsafe env, or tampered recording is supplied."""


APPROVED_TERMINAL_FIXTURES: dict[str, dict[str, Any]] = {
    "vf-lease-verify-v1": {
        "fixture_id": "vf-lease-verify-v1",
        "command": "python3 -m video_factory.lease --verify-contract",
        "duration_seconds": 3.0,
        "exit_code": 0,
        "output_lines": (
            "lease_schema=1",
            "atomic_acquire=pass",
            "stale_reclaim=refused",
        ),
        "explanation": "Verifies atomic worker lease acquisition and stale lock refusal.",
    },
    "vf-bundle-key-verify-v1": {
        "fixture_id": "vf-bundle-key-verify-v1",
        "command": "python3 -m video_factory.bundle_cache --verify-key-order",
        "duration_seconds": 3.0,
        "exit_code": 0,
        "output_lines": (
            "cache_key=deterministic",
            "symlink_escape=refused",
            "dirty_worktree=blocked",
        ),
        "explanation": "Confirms deterministic cache key hashing and symlink boundary checks.",
    },
    "vf-ffmpeg-floor-verify-v1": {
        "fixture_id": "vf-ffmpeg-floor-verify-v1",
        "command": "python3 video-factory/build/check-ffmpeg-security.py --dry-summary",
        "duration_seconds": 3.0,
        "exit_code": 0,
        "output_lines": (
            "cve_gate=CVE-2026-8461",
            "debian_5_1_9=blocked",
            "floor_8_x=8.0.3",
        ),
        "explanation": "Audits FFmpeg security floor against CVE-2026-8461 before ingestion.",
    },
    "vf-qc-profile-verify-v1": {
        "fixture_id": "vf-qc-profile-verify-v1",
        "command": "python3 -m video_factory.upload_qc --check-defaults",
        "duration_seconds": 3.0,
        "exit_code": 0,
        "output_lines": (
            "upload_eligible=false",
            "qualified_profiles=0",
            "fail_closed=active",
        ),
        "explanation": "Confirms fail-closed upload gates remain locked without qualified evidence.",
    },
}


def sanitize_terminal_line(line: str, *, max_chars: int = MAX_LINE_CHARS) -> str:
    """Strip ANSI escapes/control chars and enforce line length."""
    cleaned = ANSI_ESCAPE_RE.sub("", str(line or ""))
    cleaned = "".join(ch for ch in cleaned if ch == "\t" or 32 <= ord(ch) < 127).rstrip()
    if len(cleaned) > max_chars:
        raise TerminalRecordingError(f"terminal_line_exceeds_budget:{len(cleaned)}")
    return cleaned


def assert_admitted_terminal_command(command: str) -> dict[str, Any]:
    """Allow only reviewed fixture commands; reject generated/unsafe strings before execution."""
    if not isinstance(command, str) or not command.strip():
        raise TerminalRecordingError("empty_terminal_command")
    stripped = command.strip()
    if SHELL_METACHAR_RE.search(stripped):
        raise TerminalRecordingError("forbidden_shell_metacharacters")
    if NETWORK_COMMAND_RE.search(stripped):
        raise TerminalRecordingError("forbidden_network_command")
    if SOCKET_OR_CONTAINER_RE.search(stripped):
        raise TerminalRecordingError("forbidden_socket_or_container_command")
    if SECRET_ACCESS_RE.search(stripped):
        raise TerminalRecordingError("forbidden_secret_access_command")
    if DESTRUCTIVE_COMMAND_RE.search(stripped):
        raise TerminalRecordingError("forbidden_destructive_command")

    for spec in APPROVED_TERMINAL_FIXTURES.values():
        if stripped == spec["command"]:
            return spec
    raise TerminalRecordingError(f"unapproved_terminal_command:{stripped[:48]}")


def _canonical_recording_digest(recording: dict[str, Any]) -> str:
    body = {k: v for k, v in recording.items() if k != "recording_sha256"}
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_terminal_recording(
    fixture_ids: Sequence[str],
    *,
    section_duration_seconds: Optional[float] = None,
    runner: Optional[Callable[[dict[str, Any], dict[str, str]], list[str]]] = None,
) -> dict[str, Any]:
    """Build a deterministic, hash-bound terminal recording from reviewed fixtures only."""
    if not isinstance(fixture_ids, (list, tuple)) or not fixture_ids:
        raise TerminalRecordingError("empty_fixture_id_list")
    if len(fixture_ids) > MAX_STEPS_PER_RECORDING:
        raise TerminalRecordingError("too_many_terminal_steps")

    specs: list[dict[str, Any]] = []
    for raw_id in fixture_ids:
        if not isinstance(raw_id, str) or raw_id.strip() not in APPROVED_TERMINAL_FIXTURES:
            raise TerminalRecordingError(f"unknown_terminal_fixture:{raw_id!r}")
        spec = APPROVED_TERMINAL_FIXTURES[raw_id.strip()]
        assert_admitted_terminal_command(spec["command"])
        specs.append(spec)

    total_fixture_sec = sum(float(s["duration_seconds"]) for s in specs)
    target_total = (
        float(section_duration_seconds)
        if section_duration_seconds is not None and float(section_duration_seconds) > 0
        else total_fixture_sec
    )
    cursor = 0.0
    steps: list[dict[str, Any]] = []
    cast_events: list[list[Any]] = []
    env = dict(SANITIZED_TERMINAL_ENV)

    for idx, spec in enumerate(specs):
        raw_lines = runner(spec, dict(env)) if callable(runner) else list(spec["output_lines"])
        if not isinstance(raw_lines, list) or not raw_lines or len(raw_lines) > MAX_OUTPUT_LINES_PER_STEP:
            raise TerminalRecordingError("invalid_terminal_step_output_count")
        cleaned_lines = [sanitize_terminal_line(line) for line in raw_lines]
        cmd_line = sanitize_terminal_line(spec["command"])

        if idx == len(specs) - 1:
            end_sec = round(target_total, 3)
        else:
            step_span = target_total * (float(spec["duration_seconds"]) / max(0.001, total_fixture_sec))
            end_sec = round(cursor + max(1.0, step_span), 3)
        start_sec = round(cursor, 3)
        cursor = end_sec

        steps.append({
            "step_index": idx,
            "fixture_id": spec["fixture_id"],
            "command": cmd_line,
            "output_lines": cleaned_lines,
            "exit_code": int(spec["exit_code"]),
            "start_seconds": start_sec,
            "end_seconds": end_sec,
            "explanation": spec["explanation"],
        })
        cast_events.append([start_sec, "o", f"$ {cmd_line}\r\n"])
        for out_idx, out_line in enumerate(cleaned_lines):
            cast_events.append([round(start_sec + 0.1 * (out_idx + 1), 3), "o", f"{out_line}\r\n"])

    recording: dict[str, Any] = {
        "schema": RECORDING_SCHEMA,
        "version": RECORDING_VERSION,
        "width": TERM_WIDTH,
        "height": TERM_HEIGHT,
        "timestamp": 0,
        "env": env,
        "disclosure": TRUTHFUL_DISCLOSURE,
        "generated_execution": False,
        "live_production_run": False,
        "steps": steps,
        "asciicast_events": cast_events,
    }
    recording["recording_sha256"] = _canonical_recording_digest(recording)
    validate_terminal_recording(recording)
    return recording


def validate_terminal_recording(recording: Any) -> dict[str, Any]:
    """Validate structure, safety invariants, fixture allowlist, timestamps, and digest."""
    if not isinstance(recording, dict):
        raise TerminalRecordingError("terminal_recording_not_object")
    if recording.get("schema") != RECORDING_SCHEMA or recording.get("version") != RECORDING_VERSION:
        raise TerminalRecordingError("invalid_terminal_recording_schema")
    if recording.get("generated_execution") is not False or recording.get("live_production_run") is not False:
        raise TerminalRecordingError("forbidden_execution_claim")
    if recording.get("disclosure") != TRUTHFUL_DISCLOSURE:
        raise TerminalRecordingError("invalid_terminal_disclosure")
    env = recording.get("env")
    if env != SANITIZED_TERMINAL_ENV or any(FORBIDDEN_ENV_KEYS_RE.search(k) for k in env):
        raise TerminalRecordingError("unsafe_terminal_env")

    steps = recording.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS_PER_RECORDING:
        raise TerminalRecordingError("invalid_terminal_steps")

    prev_end = -0.001
    for idx, step in enumerate(steps):
        if not isinstance(step, dict) or step.get("step_index") != idx:
            raise TerminalRecordingError("invalid_terminal_step_index")
        fid = step.get("fixture_id")
        if fid not in APPROVED_TERMINAL_FIXTURES:
            raise TerminalRecordingError("unapproved_terminal_fixture_step")
        spec = APPROVED_TERMINAL_FIXTURES[fid]
        if step.get("command") != spec["command"]:
            raise TerminalRecordingError("terminal_command_mismatch_with_fixture")
        assert_admitted_terminal_command(step["command"])
        out = step.get("output_lines")
        if not isinstance(out, list) or not 1 <= len(out) <= MAX_OUTPUT_LINES_PER_STEP:
            raise TerminalRecordingError("invalid_terminal_output_lines")
        for line in out:
            if not isinstance(line, str) or sanitize_terminal_line(line) != line:
                raise TerminalRecordingError("unsanitized_terminal_output_line")
        start_s = step.get("start_seconds")
        end_s = step.get("end_seconds")
        if (
            isinstance(start_s, bool)
            or isinstance(end_s, bool)
            or not isinstance(start_s, (int, float))
            or not isinstance(end_s, (int, float))
            or start_s < prev_end
            or end_s <= start_s
        ):
            raise TerminalRecordingError("invalid_terminal_step_timestamps")
        prev_end = float(end_s)

    digest = recording.get("recording_sha256")
    if not isinstance(digest, str) or digest != _canonical_recording_digest(recording):
        raise TerminalRecordingError("terminal_recording_sha256_mismatch")
    return recording


def attach_terminal_recordings_for_sections(sections: Iterable[dict[str, Any]]) -> list[str]:
    """Attach/validate sandboxed terminal recordings in-place without executing LLM commands."""
    warnings: list[str] = []
    for idx, sec in enumerate(sections):
        if not isinstance(sec, dict):
            continue
        sec_id = str(sec.get("id") or f"section_{idx + 1}")
        explicit_recording = sec.get("terminal_recording")
        if explicit_recording is not None:
            try:
                validated = validate_terminal_recording(explicit_recording)
                sec["terminal_recording"] = deepcopy(validated)
                sec["command_list"] = [step["command"] for step in validated["steps"]]
            except TerminalRecordingError as exc:
                sec.pop("terminal_recording", None)
                warnings.append(f"{sec_id}:refused_terminal_recording:{exc}")
            continue

        fixture_ids = sec.get("approved_terminal_fixtures")
        if fixture_ids is not None:
            try:
                recording = build_terminal_recording(
                    fixture_ids,
                    section_duration_seconds=sec.get("duration_seconds"),
                )
                sec["terminal_recording"] = recording
                sec["command_list"] = [step["command"] for step in recording["steps"]]
            except TerminalRecordingError as exc:
                warnings.append(f"{sec_id}:refused_fixture_capture:{exc}")
    return warnings
