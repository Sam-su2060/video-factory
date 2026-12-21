#!/usr/bin/env python3
"""Tailnet-only Video Factory Studio UI, persistent defaults, media preview, and outbound Telegram notifier."""

from __future__ import annotations

import argparse
import base64
import hashlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import html
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlsplit
import uuid
from typing import Any

_source_root = Path(__file__).resolve().parents[1]
for _app in (_source_root / "video-factory/app", _source_root / "app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break
from video_factory.state import (
    StateError,
    atomic_write_json,
    file_lock,
    log_job_event,
    lookup_submission,
    read_job_events,
    read_json,
    redact_log_text,
    utc_now,
)
from video_factory.stages.decision_engine import _duration_from_topic, decide_video_plan
from video_factory.stages.intake import classify_video_request
from video_factory.stages.lesson_memory import LessonMemoryError, list_lessons, record_operator_lesson
from video_factory.stages.topic_scout import (
    TOPIC_ID_RE,
    TopicScoutError,
    apply_topic_action,
    get_topic,
    list_topics,
    complete_topic_generation,
    mark_topic_queued,
    mark_topic_short_queued,
    record_manual_job_topic,
    release_topic_generation,
    reserve_topic_generation,
    set_topic_generation_state,
)
from video_factory.stages.youtube_style_scout import (
    PATTERN_ID_RE,
    StyleScoutError,
    apply_pattern_action as apply_style_pattern_action,
    get_active_style_playbook,
    list_style_playbook,
    list_watchlist as list_style_watchlist,
    manage_watchlist_channel,
    update_playbook_settings as update_style_playbook_settings,
)


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 50094
DEFAULT_PUBLIC_URL = "https://clawsrv.tail6629b1.ts.net:50494"
DEFAULT_DEFAULTS_PATH = "/var/lib/video-factory-studio/defaults.json"
DEFAULT_DATA_ROOT = "/home/user3/n8n_srv/video-factory/data"
DEFAULT_KOKORO_URL = "http://127.0.0.1:50093"
DEFAULT_KOKORO_GALLERY_URL = "https://clawsrv.tail6629b1.ts.net:50493/"
DEFAULT_VIDEO_FACTORY_URL = "http://127.0.0.1:50090"
DEFAULT_CREATE_WEBHOOK_URL = "http://127.0.0.1:5678/webhook/video-factory-studio"
DEFAULT_UPLOAD_WEBHOOK_URL = "http://127.0.0.1:5678/webhook/video-factory-upload"

MAX_JSON_BODY_BYTES = 1024 * 1024
MAX_SUBTITLE_BYTES = 2 * 1024 * 1024
MAX_TELEGRAM_PHOTO_BYTES = 10 * 1024 * 1024
MEDIA_CHUNK_BYTES = 256 * 1024
DEFAULT_JOB_LIST_LIMIT = 50

JOB_ID_RE = re.compile(r"job_[0-9a-f]{8}")
# Set by the tailnet proxy (Caddy header_up) when STUDIO_PROXY_SECRET is configured.
STUDIO_PROXY_SECRET_HEADER = "X-Studio-Proxy-Secret"
# A topic start whose reply is still pending is a concurrent click; past this
# age the Studio request that held it has ended without recording an outcome.
TOPIC_START_PENDING_STALE_SECONDS = 120
# An unconfirmed start whose key the factory never recorded is released after
# this long: n8n's start node times out at 30 seconds, so it can no longer land.
TOPIC_START_SETTLE_SECONDS = 300
VOICE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
CAPTION_LANGUAGE_RE = re.compile(r"[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{2,8})?")
SRT_TS_RE = re.compile(r"(\d{2}:\d{2}:\d{2}),(\d{3})")

ALLOWED_TTS_PROVIDERS = ("", "kokoro", "openai", "edge-tts")
ALLOWED_SPINE_TEMPLATES = (
    "",
    "how_it_works",
    "walkthrough",
    "comparison",
    "release_explainer",
    "incident_analysis",
)
ALLOWED_VISUAL_FOCUS = ("", "diagrams", "code", "motion", "tables", "editorial")
ALLOWED_THEME_PALETTES = (
    "",
    "midnight-cyan",
    "teal-frost",
    "indigo-violet",
    "emerald-ops",
    "purple-neon",
    "amber-incident",
    "rose-pulse",
    "editorial-obsidian",
    "editorial-contrast",
    "studio-cobalt",
)
OPENROUTER_MODEL_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,40}/[a-z0-9][a-z0-9._:-]{0,80}")
ALLOWED_SCRIPT_MODELS = (
    "",
    "openai/gpt-6.2-sol",
    "google/gemini-helium",
    "openai/gpt-6.1-terra",
    "google/gemini-3.8-flash",
    "google/gemini-4-hydrogen",
    "google/gemini-4-argon",
    "google/gemini-4-neon",
    "google/gemini-2.5-flash",
    "google/gemini-2.5-pro",
    "anthropic/claude-sonnet-4.5",
    "anthropic/claude-sonnet-4",
    "openai/gpt-4.1",
    "openai/gpt-4o",
    "openai/gpt-4o-mini",
    "deepseek/deepseek-chat",
)
ALLOWED_REASONING_EFFORTS = ("", "none", "minimal", "low", "medium", "high", "xhigh")
ALLOWED_FRAME_COLORS = ("purple", "cyan", "emerald", "blue", "amber", "rose", "theme", "none")
ALLOWED_RESEARCH_MODES = ("auto", "on_all", "on_7d", "on_30d", "on_90d", "off")
ALLOWED_MOTION_MODES = ("auto", "on", "off")
ALLOWED_THREE_D_MODES = ("auto", "on", "off")
ALLOWED_DIAGRAM_ENGINES = ("auto", "remotion_elk", "drawio", "off")
ALLOWED_THUMBNAIL_MODES = (
    "auto",
    "remotion_data",
    "metric_contrast",
    "blueprint_schematic",
    "editorial_poster",
    "ai_hybrid",
    "bold_banner",
    "split_vs",
    "remotion_template",
)
ALLOWED_ASPECT_RATIOS = ("16:9", "9:16")
AUDIENCE_PRESETS: tuple[dict[str, str], ...] = (
    {
        "id": "default",
        "label": "Default",
        "description": "Use your saved Studio default audience",
        "audience": "",
    },
    {
        "id": "general_public",
        "label": "General Public",
        "description": "Everyday users — plain English, relatable real-world impact, no code or unexplained jargon",
        "audience": "General public and everyday users — plain English, relatable real-world impact, everyday analogies, avoid code and unexplained jargon",
    },
    {
        "id": "tech_curious",
        "label": "Tech Curious",
        "description": "Curious general viewers — clear big-picture concepts and practical takeaways",
        "audience": "Tech-curious general viewers and creators — clear big-picture concepts, practical takeaways, explain technical terms simply",
    },
    {
        "id": "builders",
        "label": "Builders",
        "description": "Developers and AI builders — practical workflows, real trade-offs, and concrete examples",
        "audience": "Software developers and AI builders — practical workflows, real-world trade-offs, and concrete examples",
    },
    {
        "id": "deep_tech",
        "label": "Deep Tech",
        "description": "Senior engineers — deep architecture, benchmarks, and production trade-offs",
        "audience": "Senior engineers and technical specialists — deep architecture, benchmarks, system internals, and production trade-offs",
    },
)
AUDIENCE_PRESET_MAP: dict[str, dict[str, str]] = {item["id"]: item for item in AUDIENCE_PRESETS}
FORBIDDEN_DEFAULT_KEYS = frozenset({"upload_to_youtube", "youtube_privacy_status"})

FALLBACK_KOKORO_VOICES = [
    "am_liam",
    "am_michael",
    "am_adam",
    "am_echo",
    "am_eric",
    "af_heart",
    "af_bella",
    "af_nova",
    "af_sky",
    "bm_george",
    "bm_daniel",
    "bm_lewis",
    "bf_emma",
    "bf_alice",
]

FACTORY_DEFAULTS: dict[str, Any] = {
    "target_duration_seconds": 0,
    "tts_voice": "am_liam",
    "tts_speed": 1.1,
    "tts_provider": "",
    "spine_template": "",
    "visual_focus": "",
    "theme_palette": "",
    "frame_color": "theme",
    "script_model": "openai/gpt-6.2-sol",
    "reasoning_effort": "medium",
    "research_mode": "auto",
    "motion_mode": "auto",
    "three_d_mode": "auto",
    "diagram_engine": "auto",
    "thumbnail_mode": "auto",
    "aspect_ratio": "16:9",
    "audience": "",
    "tone": "",
    "presenter": "",
    "call_to_action": "",
    "description_footer": "",
    "captions_enabled": False,
    "three_pilot_enabled": False,
    "render_drawio_diagrams": False,
    "draft": False,
    "background_music": False,
    "youtube_category_id": "28",
    "caption_language": "en",
    "caption_name": "English",
    "upload_thumbnail": True,
    "upload_captions": True,
}

PREVIEW_STAGES = {
    "queue",
    "decision",
    "research",
    "architect",
    "script",
    "polish",
    "verify",
    "text_checks",
    "audio",
    "diagram",
    "render",
    "compress",
    "enhance",
    "mix_diagnostics",
    "visual_qc",
    "finalize",
}
PREVIEW_STATUSES = {"queued", "processing", "running", "completed", "failed"}
DIAGNOSTIC_STATUSES = {"pass", "fail", "unknown", "not_run"}


class RequestValidationError(ValueError):
    """Structured HTTP validation error with safe status code and reason."""

    def __init__(self, status: int | HTTPStatus, reason: str) -> None:
        super().__init__(reason)
        self.status = int(status)
        self.reason = reason


class RangeNotSatisfiableError(ValueError):
    """Raised when an HTTP Range header cannot be satisfied for the file size."""

    def __init__(self, total_size: int) -> None:
        super().__init__("range_not_satisfiable")
        self.total_size = total_size


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes"}


def _clean_single_line(value: str, max_len: int, field: str) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) > max_len:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"value_too_long:{field}")
    return cleaned


def _clean_multiline(value: str, max_len: int, field: str) -> str:
    cleaned = re.sub(r"\n{3,}", "\n\n", value.replace("\r\n", "\n").replace("\r", "\n").strip())
    if len(cleaned) > max_len:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"value_too_long:{field}")
    return cleaned


def validate_default_value(key: str, value: Any, *, aspect_ratio: str = "16:9") -> Any:
    """Validate and normalize one persistent defaults field."""
    if key in FORBIDDEN_DEFAULT_KEYS:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"forbidden_default_key:{key}")
    if key not in FACTORY_DEFAULTS:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"unknown_default_key:{key}")

    if key == "target_duration_seconds":
        is_short = str(aspect_ratio or "").strip().lower() == "9:16"
        min_sec, max_sec = (45, 90) if is_short else (60, 600)
        if type(value) is not int or (value != 0 and not min_sec <= value <= max_sec):
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
        return value

    if key == "tts_speed":
        if isinstance(value, bool) or type(value) not in (int, float) or not math.isfinite(float(value)):
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
        num = float(value)
        if num != 0.0 and not 0.75 <= num <= 1.35:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
        return 0.0 if num == 0.0 else round(num, 3)

    if key in {
        "captions_enabled",
        "three_pilot_enabled",
        "render_drawio_diagrams",
        "draft",
        "background_music",
        "upload_thumbnail",
        "upload_captions",
    }:
        if type(value) is not bool:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
        return value

    if not isinstance(value, str):
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
    raw = value.strip()

    if key == "tts_voice":
        if raw in {"", "server_default"}:
            return ""
        if VOICE_ID_RE.fullmatch(raw) is None:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
        return raw

    if key == "script_model":
        if raw.lower() in {"", "auto", "default"}:
            return ""
        if len(raw) > 120 or ".." in raw or OPENROUTER_MODEL_RE.fullmatch(raw) is None:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
        return raw

    if key == "frame_color":
        normalized_fc = raw.lower()
        if normalized_fc in {"", "auto", "default"}:
            return "purple"
        if normalized_fc not in ALLOWED_FRAME_COLORS:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
        return normalized_fc

    enum_map: dict[str, tuple[str, ...]] = {
        "tts_provider": ALLOWED_TTS_PROVIDERS,
        "spine_template": ALLOWED_SPINE_TEMPLATES,
        "visual_focus": ALLOWED_VISUAL_FOCUS,
        "theme_palette": ALLOWED_THEME_PALETTES,
        "reasoning_effort": ALLOWED_REASONING_EFFORTS,
        "research_mode": ALLOWED_RESEARCH_MODES,
        "motion_mode": ALLOWED_MOTION_MODES,
        "three_d_mode": ALLOWED_THREE_D_MODES,
        "diagram_engine": ALLOWED_DIAGRAM_ENGINES,
        "thumbnail_mode": ALLOWED_THUMBNAIL_MODES,
        "aspect_ratio": ALLOWED_ASPECT_RATIOS,
    }
    if key in enum_map:
        normalized = raw.lower()
        if key == "aspect_ratio" and normalized in {"", "auto", "default"}:
            normalized = "16:9"
        elif key not in {"aspect_ratio", "research_mode", "motion_mode", "three_d_mode", "diagram_engine", "thumbnail_mode"} and normalized in {"auto", "default"}:
            normalized = ""
        elif key in {"motion_mode", "three_d_mode", "diagram_engine"} and normalized in {"", "default"}:
            normalized = "auto"
        elif key == "thumbnail_mode" and normalized in {"", "default"}:
            normalized = "auto"
        if normalized not in enum_map[key]:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
        return normalized

    if key == "youtube_category_id":
        if not re.fullmatch(r"\d{1,2}", raw) or not 1 <= int(raw) <= 99:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
        return str(int(raw))

    if key == "caption_language":
        if CAPTION_LANGUAGE_RE.fullmatch(raw) is None:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_default_value:{key}")
        return raw

    if key == "caption_name":
        cleaned = _clean_single_line(raw, 100, key)
        return cleaned or "English"

    if key == "presenter":
        return _clean_single_line(raw, 80, key)

    if key == "call_to_action":
        return _clean_single_line(raw, 120, key)

    if key == "description_footer":
        return _clean_multiline(value, 600, key)

    if key in {"audience", "tone"}:
        return _clean_multiline(value, 600, key)

    raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"unknown_default_key:{key}")


def validate_defaults_patch(patch: Any, *, aspect_ratio: str = "16:9") -> dict[str, Any]:
    """Validate a partial or full defaults dictionary."""
    if not isinstance(patch, dict):
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "defaults_must_be_object")
    patch_ar = aspect_ratio
    if "aspect_ratio" in patch and patch["aspect_ratio"] is not None:
        if not isinstance(patch["aspect_ratio"], str):
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_default_value:aspect_ratio")
        raw_ar = patch["aspect_ratio"].strip().lower()
        patch_ar = "16:9" if raw_ar in {"", "auto", "default", "16:9"} else raw_ar
    return {key: validate_default_value(key, val, aspect_ratio=patch_ar) for key, val in patch.items()}


class DefaultsStore:
    """Thread- and process-safe atomic persistence for Studio defaults."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _ensure_parent_dir(self) -> None:
        parent = self.path.parent
        if parent.is_symlink():
            raise StateError("Defaults directory symlink is not allowed")
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass

    def _lock(self):
        self._ensure_parent_dir()
        return file_lock(self.path.parent / ".defaults.lock")

    def _coerce_loaded(self, stored: dict[str, Any]) -> dict[str, Any]:
        merged = dict(FACTORY_DEFAULTS)
        raw_defaults = stored.get("defaults")
        if not isinstance(raw_defaults, dict):
            return merged
        for key, val in raw_defaults.items():
            if key in FACTORY_DEFAULTS:
                try:
                    merged[key] = validate_default_value(key, val, aspect_ratio=raw_defaults.get("aspect_ratio", "16:9"))
                except RequestValidationError:
                    continue
        if "three_d_mode" not in raw_defaults and raw_defaults.get("three_pilot_enabled") is True:
            merged["three_d_mode"] = "on"
        if "diagram_engine" not in raw_defaults and raw_defaults.get("render_drawio_diagrams") is True:
            merged["diagram_engine"] = "drawio"
        return merged

    def load(self) -> dict[str, Any]:
        if not self.path.exists() and not self.path.is_symlink():
            return {"schema_version": 1, "updated_at": None, "defaults": dict(FACTORY_DEFAULTS)}
        stored = read_json(self.path, default={})
        updated_at = stored.get("updated_at")
        return {
            "schema_version": 1,
            "updated_at": updated_at if isinstance(updated_at, str) else None,
            "defaults": self._coerce_loaded(stored),
        }

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock():
            current = self.load()["defaults"]
            validated = validate_defaults_patch(patch, aspect_ratio=current["aspect_ratio"])
            merged = _merge_format_defaults(current, validated)
            record = {
                "schema_version": 1,
                "updated_at": utc_now(),
                "defaults": merged,
            }
            atomic_write_json(self.path, record)
            os.chmod(self.path, 0o600)
            return record

    def reset(self) -> dict[str, Any]:
        with self._lock():
            record = {
                "schema_version": 1,
                "updated_at": utc_now(),
                "defaults": dict(FACTORY_DEFAULTS),
            }
            atomic_write_json(self.path, record)
            os.chmod(self.path, 0o600)
            return record


def _normalize_key_points(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = [line.strip() for line in re.split(r"\r?\n|;", raw) if line.strip()]
    elif isinstance(raw, list):
        parts = []
        for item in raw:
            if not isinstance(item, str):
                raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_key_points")
            cleaned = item.strip()
            if cleaned:
                parts.append(cleaned)
    else:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_key_points")
    if len(parts) > 30:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "too_many_key_points")
    for item in parts:
        if len(item) > 300:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "key_point_too_long")
    return parts


def _research_fields_from_mode(mode: str) -> dict[str, Any]:
    if mode == "off":
        return {"research_enabled": False, "research_recency_days": 0}
    if mode == "on_all":
        return {"research_enabled": True, "research_recency_days": 0}
    match = re.fullmatch(r"on_(\d+)d", mode)
    if match:
        return {"research_enabled": True, "research_recency_days": int(match.group(1))}
    return {"research_enabled": "", "research_recency_days": 0}


def _resolve_audience_overrides(overrides: Any, audience_preset: Any) -> Any:
    """Apply an optional validated audience_preset when overrides does not set audience."""
    if audience_preset is None or audience_preset == "":
        return overrides
    if not isinstance(audience_preset, str):
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_audience_preset")
    preset_key = audience_preset.strip().lower()
    preset = AUDIENCE_PRESET_MAP.get(preset_key)
    if preset is None:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_audience_preset")
    if overrides is not None and not isinstance(overrides, dict):
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "defaults_must_be_object")
    merged = dict(overrides or {})
    if preset["audience"] and "audience" not in merged:
        merged["audience"] = preset["audience"]
    return merged


def _is_public_audience_selection(audience_preset: Any, effective_audience: str) -> bool:
    """Return True when the chosen audience favors broad public framing over developer framing."""
    preset_key = str(audience_preset or "").strip().lower()
    if preset_key in {"general_public", "tech_curious"}:
        return True
    if preset_key in {"builders", "deep_tech"}:
        return False
    low = str(effective_audience or "").strip().lower()
    if not low:
        return False
    if any(tok in low for tok in ("deep-tech", "staff engineer", "senior developer", "builders and engineers")):
        return False
    return any(
        tok in low
        for tok in (
            "general public",
            "everyday user",
            "everyday viewer",
            "non-technical",
            "mainstream",
            "tech-curious",
            "curious general",
            "beginners",
            "normal user",
        )
    )


def _merge_format_defaults(defaults: dict[str, Any], edits: dict[str, Any]) -> dict[str, Any]:
    merged = {**defaults, **edits}
    # Switching format must not inherit an out-of-range target from the previous format.
    if "target_duration_seconds" not in edits and merged["aspect_ratio"] != defaults["aspect_ratio"]:
        if not 60 <= merged["target_duration_seconds"] <= 90:
            merged["target_duration_seconds"] = 0
    return merged


def build_start_payload(
    *,
    topic: Any,
    defaults: dict[str, Any],
    overrides: Any = None,
    key_points: Any = None,
    source_job_id: str = "",
) -> dict[str, Any]:
    """Build a sanitized n8n creation webhook payload from saved defaults + per-run overrides."""
    if not isinstance(topic, str):
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_topic")
    cleaned_topic = topic.strip()
    if not cleaned_topic:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "topic_required")
    if len(cleaned_topic) > 2000:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "topic_too_long")

    clean_source_job = str(source_job_id or "").strip()
    if clean_source_job and JOB_ID_RE.fullmatch(clean_source_job) is None:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_source_job_id")

    validated_overrides = validate_defaults_patch(overrides, aspect_ratio=defaults["aspect_ratio"]) if overrides is not None else {}
    effective = _merge_format_defaults(defaults, validated_overrides)
    effective_aspect_ratio = str(effective.get("aspect_ratio", "16:9")).strip().lower() or "16:9"
    if effective_aspect_ratio not in ALLOWED_ASPECT_RATIOS:
        effective_aspect_ratio = "16:9"
    points = _normalize_key_points(key_points)
    research_fields = _research_fields_from_mode(str(effective.get("research_mode", "auto")))
    motion_mode = str(effective.get("motion_mode", "auto")).strip().lower() or "auto"
    if "three_d_mode" in validated_overrides:
        three_d_mode = validated_overrides["three_d_mode"]
    elif validated_overrides.get("three_pilot_enabled") is True:
        three_d_mode = "on"
    elif validated_overrides.get("three_pilot_enabled") is False:
        three_d_mode = "off"
    else:
        three_d_mode = str(effective.get("three_d_mode", "auto")).strip().lower() or "auto"
    if three_d_mode == "on":
        three_pilot_enabled = True
    elif three_d_mode == "off":
        three_pilot_enabled = False
    else:
        three_pilot_enabled = bool(effective.get("three_pilot_enabled", False)) if "three_d_mode" not in effective else False

    if motion_mode == "off" and three_pilot_enabled:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "3D requires motion. Set motion to Auto or On.")

    if "diagram_engine" in validated_overrides:
        diagram_engine = validated_overrides["diagram_engine"]
    elif validated_overrides.get("render_drawio_diagrams") is True:
        diagram_engine = "drawio"
    else:
        diagram_engine = str(effective.get("diagram_engine", "auto")).strip().lower() or "auto"
    if diagram_engine == "drawio":
        render_drawio_diagrams = True
    elif diagram_engine in {"off", "remotion_elk"}:
        render_drawio_diagrams = False
    else:
        render_drawio_diagrams = False

    return {
        "_source": "video_factory_studio",
        "topic": cleaned_topic,
        "duration_minutes": 0,
        "target_duration_seconds": effective["target_duration_seconds"],
        "tts_voice": effective["tts_voice"],
        "tts_speed": effective["tts_speed"],
        "tts_provider": effective["tts_provider"],
        "spine_template": effective["spine_template"],
        "visual_focus": effective["visual_focus"],
        "theme_palette": effective["theme_palette"],
        "frame_color": effective["frame_color"],
        "script_model": effective["script_model"],
        "reasoning_effort": effective["reasoning_effort"],
        "research_mode": effective["research_mode"],
        **research_fields,
        "motion_mode": motion_mode,
        "three_d_mode": three_d_mode,
        "diagram_engine": diagram_engine,
        "thumbnail_mode": str(effective.get("thumbnail_mode", "auto")).strip().lower() or "auto",
        "aspect_ratio": effective_aspect_ratio,
        **({"source_job_id": clean_source_job} if clean_source_job else {}),
        "audience": effective["audience"],
        "tone": effective["tone"],
        "key_points": points,
        "presenter": effective["presenter"],
        "call_to_action": effective["call_to_action"],
        "description_footer": effective["description_footer"],
        "captions_enabled": effective["captions_enabled"],
        "three_pilot_enabled": three_pilot_enabled,
        "render_drawio_diagrams": render_drawio_diagrams,
        "draft": effective["draft"],
        "background_music": effective["background_music"],
        "youtube_category_id": effective["youtube_category_id"],
        "caption_language": effective["caption_language"],
        "caption_name": effective["caption_name"],
        "upload_thumbnail": effective["upload_thumbnail"],
        "upload_captions": effective["upload_captions"],
        "upload_to_youtube": False,
    }


def fetch_kokoro_voices(kokoro_url: str, *, timeout: float = 1.5) -> list[str]:
    """Fetch available Kokoro voices without exposing errors when Kokoro is unreachable."""
    target = f"{kokoro_url.rstrip('/')}/api/gallery"
    req = urllib.request.Request(target, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        voices = payload.get("voices")
        if isinstance(voices, list):
            cleaned = [str(v).strip() for v in voices if isinstance(v, str) and VOICE_ID_RE.fullmatch(v.strip())]
            if cleaned:
                return cleaned
    except Exception:
        pass
    return list(FALLBACK_KOKORO_VOICES)


def parse_byte_range(range_header: str | None, total_size: int) -> tuple[int, int] | None:
    """Parse a single HTTP byte range header or raise RangeNotSatisfiableError."""
    if not range_header:
        return None
    raw = range_header.strip()
    if not raw:
        return None
    if not raw.lower().startswith("bytes=") or "," in raw:
        raise RangeNotSatisfiableError(total_size)
    spec = raw[6:].strip()
    if "-" not in spec or total_size <= 0:
        raise RangeNotSatisfiableError(total_size)
    start_s, end_s = spec.split("-", 1)
    start_s = start_s.strip()
    end_s = end_s.strip()
    try:
        if not start_s:
            if not end_s:
                raise RangeNotSatisfiableError(total_size)
            suffix = int(end_s)
            if suffix <= 0:
                raise RangeNotSatisfiableError(total_size)
            start = max(0, total_size - suffix)
            return start, total_size - 1
        start = int(start_s)
        if start < 0 or start >= total_size:
            raise RangeNotSatisfiableError(total_size)
        if not end_s:
            return start, total_size - 1
        end = int(end_s)
        if end < start:
            raise RangeNotSatisfiableError(total_size)
        return start, min(end, total_size - 1)
    except ValueError as exc:
        if isinstance(exc, RangeNotSatisfiableError):
            raise
        raise RangeNotSatisfiableError(total_size) from None


def srt_to_webvtt(srt_text: str) -> str:
    """Convert SRT subtitle text to WebVTT for HTML5 <track> playback."""
    cleaned = srt_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    converted = SRT_TS_RE.sub(r"\1.\2", cleaned).strip()
    if not converted:
        return "WEBVTT\n\n"
    return f"WEBVTT\n\n{converted}\n"


def _bounded_number(val: Any, *, max_val: float) -> int | float | None:
    if isinstance(val, bool) or type(val) not in (int, float):
        return None
    num = float(val)
    if not math.isfinite(num) or num <= 0 or num > max_val:
        return None
    return val


def _bounded_nonneg_number(val: Any, *, max_val: float) -> int | float | None:
    if isinstance(val, bool) or type(val) not in (int, float):
        return None
    num = float(val)
    if not math.isfinite(num) or num < 0 or num > max_val:
        return None
    return val


def _delivery_review(value: Any) -> dict[str, Any] | None:
    """Whether a finished video is ready to use. Advice only, never upload approval."""
    if not isinstance(value, dict) or value.get("state") not in {"ready", "needs_review"}:
        return None
    reasons = [
        {"message": " ".join(str(item["message"]).split())[:200], "seconds": _bounded_nonneg_number(item.get("seconds"), max_val=3600)}
        for item in (value.get("reasons") if isinstance(value.get("reasons"), list) else [])[:12]
        if isinstance(item, dict) and isinstance(item.get("message"), str) and item["message"].strip()
    ]
    count = _bounded_nonneg_number(value.get("reason_count"), max_val=1000)
    # A listed reason always wins over the recorded state.
    state = "needs_review" if reasons or value["state"] != "ready" else "ready"
    return {"state": state, "reasons": reasons, "reason_count": max(len(reasons), int(count or 0))}


def _decision_summary(plan: dict[str, Any]) -> dict[str, Any]:
    """Expose choices and explanations without raw prompts, source material or provider responses."""
    result = {key: str(plan.get(key) or "")[:320] for key in (
        "request_category", "triage_status", "duration_source", "visual_demonstration",
        "effective_spine", "effective_design_system", "effective_theme_palette",
        "effective_visual_focus", "effective_diagram_engine",
    )}
    result["source"] = "llm_validated" if plan.get("source") == "llm_validated" else "deterministic"
    result["reused"] = plan.get("reused") is True
    if result["triage_status"] not in {"validated", "disabled", "unavailable", "truncated", "timeout",
                                       "rate_limited", "provider_failed", "invalid_response", "preview"}:
        result["triage_status"] = "unknown"
    result["effective_duration_seconds"] = _bounded_number(plan.get("effective_duration_seconds"), max_val=600)
    for key in ("effective_research_enabled", "effective_motion_enabled", "effective_three_pilot_enabled"):
        result[key] = plan.get(key) is True
    for key in ("matched_style_scopes", "policy_notes", "entities"):
        items = plan.get(key)
        result[key] = [item[:100] for item in items[:8] if isinstance(item, str)] if isinstance(items, list) else []
    flags = plan.get("overridden_by_user")
    result["overridden_by_user"] = {k: v is True for k, v in flags.items()} if isinstance(flags, dict) else {}
    reasons = plan.get("rationale")
    result["rationale"] = {key: str(reasons[key])[:240] for key in (
        "duration", "research", "motion", "three_d", "diagram_engine", "visual_focus"
    ) if isinstance(reasons, dict) and key in reasons}
    return result


def _preview_decision(payload: dict[str, Any], style_db: Path) -> dict[str, Any]:
    topic, aspect = payload["topic"], payload["aspect_ratio"]
    brief = {key: payload[key] for key in ("audience", "key_points", "tone")}
    category = classify_video_request(topic, **brief)["request_category"]
    try:
        playbook = get_active_style_playbook(style_db, request_category=category, format_cohort=aspect)
    except (StyleScoutError, OSError, sqlite3.Error):
        playbook = {}
    overrides = dict(payload)
    if aspect == "16:9" and not overrides["target_duration_seconds"]:
        overrides["target_duration_seconds"] = 60 * (_duration_from_topic(topic) or 0)
    plan = decide_video_plan(
        topic, **brief, overrides=overrides, style_playbook=playbook,
        constraints={"aspect_ratio": aspect, "draft": payload["draft"]},
    )
    plan["matched_style_scopes"] = sorted({p["scope"] for p in playbook.get("patterns", [])})
    plan["triage_status"] = "preview"
    return _decision_summary(plan)


class JobReader:
    """Read-only, symlink-safe job projection and media resolution."""

    def __init__(self, data_root: str | Path, *, public_url: str = DEFAULT_PUBLIC_URL) -> None:
        self.data_root = Path(data_root)
        self.public_url = public_url.rstrip("/")

    def safe_job_dir(self, job_id: str) -> Path:
        if JOB_ID_RE.fullmatch(job_id) is None:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_job_id")
        root = self.data_root.resolve()
        candidate = root / job_id
        if candidate.is_symlink():
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "job_symlink_forbidden")
        resolved = candidate.resolve()
        if resolved.parent != root or not resolved.is_dir():
            raise RequestValidationError(HTTPStatus.NOT_FOUND, "job_not_found")
        return resolved

    def safe_job_file(self, job_dir: Path, filename: str) -> Path | None:
        candidate = job_dir / filename
        if candidate.is_symlink():
            return None
        try:
            resolved = candidate.resolve()
        except OSError:
            return None
        if resolved.parent != job_dir or not resolved.is_file():
            return None
        return resolved

    def _read_optional_json(self, path: Path) -> dict[str, Any]:
        if not path.exists() and not path.is_symlink():
            return {}
        try:
            return read_json(path, default={})
        except StateError:
            return {}

    def _resolve_master_video(self, job_dir: Path, status: dict[str, Any]) -> Path | None:
        candidates: list[str] = ["output.mp4"]
        selected_raw = str(status.get("selected_output_path") or "").strip()
        if selected_raw:
            selected_name = Path(selected_raw).name
            if selected_name and selected_name not in candidates:
                candidates.append(selected_name)
        candidates.append("output_compressed.mp4")
        for name in candidates:
            target = self.safe_job_file(job_dir, name)
            if target is not None:
                return target
        return None

    def _project_job(self, job_dir: Path, *, include_detail: bool) -> dict[str, Any]:
        job_id = job_dir.name
        status_data = self._read_optional_json(job_dir / "status.json")
        if not status_data:
            raise RequestValidationError(HTTPStatus.NOT_FOUND, "job_status_missing")
        request_data = self._read_optional_json(job_dir / "request.json")
        seo_data = self._read_optional_json(job_dir / "seo.json")
        if not seo_data and isinstance(status_data.get("seo"), dict):
            seo_data = status_data["seo"]
        delivery_data = self._read_optional_json(job_dir / "delivery.json")

        raw_status = str(status_data.get("status") or "").strip()
        status_val = raw_status if raw_status in PREVIEW_STATUSES else "unknown"
        raw_stage = str(status_data.get("stage") or "").strip()
        stage_val = raw_stage if raw_stage in PREVIEW_STAGES else "unknown"
        expired = status_data.get("artifacts_expired") is True
        if expired:
            outcome = "expired"
        elif status_val == "completed":
            outcome = "completed"
        elif status_val == "failed":
            outcome = "failed"
        elif status_val in {"queued", "processing", "running"}:
            outcome = "in_progress"
        else:
            outcome = "unknown"

        sec_done = status_data.get("section_completed")
        sec_total = status_data.get("section_total")
        if type(sec_done) is not int or type(sec_total) is not int or not (0 <= sec_done <= sec_total <= 64):
            sec_done = None
            sec_total = None

        stage_durs = status_data.get("stage_durations_seconds")
        total_elapsed = None
        render_seconds = None
        if isinstance(stage_durs, dict):
            valid_durs = [
                float(v)
                for k, v in stage_durs.items()
                if k in PREVIEW_STAGES and not isinstance(v, bool) and type(v) in (int, float)
                and math.isfinite(float(v)) and 0 <= float(v) <= 86400
            ]
            if valid_durs:
                total_elapsed = round(sum(valid_durs), 3)
            render_seconds = _bounded_nonneg_number(stage_durs.get("render"), max_val=86400)

        def _enum_qc(field: str, allowed: set[str]) -> str:
            val = status_data.get(field)
            return val if isinstance(val, str) and val in allowed else "unknown"

        qc = {
            "assessment": "reported_unverified",
            "upload_qc_status": _enum_qc("upload_qc_status", {"blocked", "pass", "unknown"}),
            "quality_status": _enum_qc("quality_status", DIAGNOSTIC_STATUSES),
            "quality_diagnostic_status": _enum_qc("quality_diagnostic_status", DIAGNOSTIC_STATUSES),
            "mix_diagnostic_status": _enum_qc("mix_diagnostic_status", DIAGNOSTIC_STATUSES),
            "final_text_check_status": _enum_qc("final_text_check_status", DIAGNOSTIC_STATUSES),
            "upload_eligible": status_data.get("upload_eligible") is True,
        }

        video_file = self._resolve_master_video(job_dir, status_data) if status_val == "completed" and not expired else None
        # A failed export (flag false) is never offered; jobs from before the flag keep the file check.
        yt_ok = status_val == "completed" and not expired and status_data.get("youtube_exported") is not False
        yt_file = self.safe_job_file(job_dir, "output_youtube.mp4") if yt_ok else None
        thumb_file = self.safe_job_file(job_dir, "thumbnail.png") if status_val == "completed" and not expired else None
        srt_file = self.safe_job_file(job_dir, "subtitles.srt") if status_val == "completed" and not expired else None

        yt_delivery = delivery_data.get("youtube") if isinstance(delivery_data.get("youtube"), dict) else {}
        yt_video_id = str(yt_delivery.get("video_id") or "").strip()
        youtube_info = None
        if yt_video_id:
            live_att = yt_delivery.get("live_attachments") if isinstance(yt_delivery.get("live_attachments"), dict) else {}
            attachments_summary = {}
            for att_key in ("thumbnail", "captions"):
                att_rec = live_att.get(att_key)
                if isinstance(att_rec, dict) and att_rec.get("status"):
                    attachments_summary[att_key] = str(att_rec.get("status"))
            youtube_info = {
                "video_id": yt_video_id,
                "url": str(yt_delivery.get("url") or f"https://www.youtube.com/watch?v={yt_video_id}"),
                "privacy_status": str(yt_delivery.get("privacy_status") or "private"),
                "approval_mode": str(yt_delivery.get("approval_mode") or "").strip() or None,
                "attachments": attachments_summary or None,
            }

        topic = str(request_data.get("topic") or status_data.get("topic") or "").strip()
        raw_ar = str(request_data.get("aspect_ratio") or status_data.get("aspect_ratio") or "").strip().lower()
        aspect_ratio = "9:16" if raw_ar == "9:16" else "16:9"
        source_job_id = str(request_data.get("source_job_id") or status_data.get("source_job_id") or "").strip()
        if source_job_id and JOB_ID_RE.fullmatch(source_job_id) is None:
            source_job_id = ""
        updated_at = status_data.get("updated_at") or request_data.get("created_at")
        summary: dict[str, Any] = {
            "job_id": job_id,
            "topic": topic[:300],
            "aspect_ratio": aspect_ratio,
            "source_job_id": source_job_id or None,
            "status": status_val,
            "stage": stage_val,
            "outcome": outcome,
            "updated_at": updated_at if isinstance(updated_at, str) else None,
            "requested_duration_seconds": _bounded_number(status_data.get("requested_duration_seconds"), max_val=3600),
            "measured_duration_seconds": _bounded_number(status_data.get("measured_duration_seconds"), max_val=3600),
            "render_seconds": render_seconds,
            "total_elapsed_seconds": total_elapsed,
            "progress": {"section_completed": sec_done, "section_total": sec_total},
            "qc": qc,
            "artifacts": {
                "video_ready": video_file is not None,
                "video_size_bytes": video_file.stat().st_size if video_file is not None else None,
                "youtube_video_ready": yt_file is not None,
                "youtube_video_size_bytes": yt_file.stat().st_size if yt_file is not None else None,
                "thumbnail_ready": thumb_file is not None,
                "thumbnail_size_bytes": thumb_file.stat().st_size if thumb_file is not None else None,
                "thumbnail_sha256": str(status_data.get("thumbnail_sha256") or "").strip() or None,
                "subtitles_ready": srt_file is not None,
            },
            "delivery": {"youtube": youtube_info},
            "delivery_review": _delivery_review(status_data.get("delivery_review")) if status_val == "completed" else None,
            "preview_url": f"{self.public_url}/jobs/{job_id}",
        }
        if include_detail:
            raw_tags = seo_data.get("youtube_tags")
            if isinstance(raw_tags, list):
                tags = [str(t).strip() for t in raw_tags if isinstance(t, str) and t.strip()]
            elif isinstance(raw_tags, str):
                tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
            else:
                tags = []
            summary["seo"] = {
                "youtube_title": str(seo_data.get("youtube_title") or "").strip(),
                "youtube_description": str(seo_data.get("youtube_description") or "").strip(),
                "youtube_tags": tags,
                "thumbnail_text": str(seo_data.get("thumbnail_text") or "").strip(),
                "thumbnail_banner": str(seo_data.get("thumbnail_banner") or "").strip()[:32],
                "thumbnail_visual_prompt": str(seo_data.get("thumbnail_visual_prompt") or "").strip()[:500],
                "pinned_comment": str(seo_data.get("pinned_comment") or "").strip(),
            }
            thumb_meta = self._read_optional_json(job_dir / "thumbnail_meta.json")
            if isinstance(thumb_meta, dict) and thumb_meta.get("mode"):
                summary["thumbnail_meta"] = {
                    "mode": str(thumb_meta.get("mode") or ""),
                    "layout": str(thumb_meta.get("layout") or thumb_meta.get("mode") or ""),
                    "model": str(thumb_meta.get("model") or "").strip() or None,
                    "prompt": str(thumb_meta.get("prompt") or "").strip()[:600],
                    "frame_color": str(thumb_meta.get("frame_color") or "").strip() or None,
                    "title": str(thumb_meta.get("title") or "").strip(),
                    "subtitle": str(thumb_meta.get("subtitle") or "").strip(),
                    "banner_text": str(thumb_meta.get("banner_text") or "").strip()[:32],
                    "badge_callout": str(thumb_meta.get("badge_callout") or "").strip()[:24],
                    "left_label": str(thumb_meta.get("left_label") or "").strip()[:24],
                    "right_label": str(thumb_meta.get("right_label") or "").strip()[:24],
                    "fallback_used": bool(thumb_meta.get("fallback_used", False)),
                    "fallback_reason": str(thumb_meta.get("fallback_reason") or "").strip()[:160] or None,
                    "size_bytes": _bounded_nonneg_number(thumb_meta.get("size_bytes"), max_val=20 * 1024 * 1024),
                    "sha256": str(thumb_meta.get("sha256") or "").strip() or None,
                    "generated_at": str(thumb_meta.get("generated_at") or "").strip() or None,
                }
            summary["tts_provider"] = str(status_data.get("tts_provider") or request_data.get("tts_provider") or "").strip()
            summary["tts_voice"] = str(status_data.get("tts_voice") or request_data.get("tts_voice") or "").strip()
            summary["script_model"] = str(status_data.get("script_model") or request_data.get("script_model") or "").strip()
            summary["reasoning_effort"] = str(status_data.get("reasoning_effort") or request_data.get("reasoning_effort") or "").strip()
            summary["frame_color"] = str(request_data.get("frame_color") or "purple").strip()
            summary["captions_enabled"] = bool(request_data.get("captions_enabled", False))
            summary["visual_focus"] = str(request_data.get("visual_focus") or "").strip()
            summary["audience"] = str(request_data.get("audience") or "").strip()[:240]
            summary["three_pilot_enabled"] = bool(request_data.get("three_pilot_enabled", False))
            props_data = self._read_optional_json(job_dir / "props.json")
            summary["three_scene_rendered"] = any(
                isinstance(sec, dict)
                and (
                    sec.get("three_pilot_enabled") is True
                    or any(
                        isinstance(beat, dict) and beat.get("scene") == "motion-three-architecture"
                        for beat in (sec.get("beats") or [])
                    )
                )
                for sec in (props_data.get("sections") or [])
            )
            decision_data = self._read_optional_json(job_dir / "decision_plan.json")
            if isinstance(decision_data, dict) and decision_data.get("request_category"):
                summary["decision_plan"] = _decision_summary(decision_data)
                # Older runs stored a recommendation even if the architect subsequently changed it.
                actual_target = _bounded_number(request_data.get("target_duration_seconds"), max_val=600)
                if actual_target:
                    summary["decision_plan"]["effective_duration_seconds"] = actual_target
                if status_data.get("duration_source") in {"architect", "default"}:
                    summary["decision_plan"]["duration_source"] = status_data["duration_source"]
            review = self._read_optional_json(job_dir / "av_review.json")
            if review.get("status") in {"pass", "fail", "review", "pending"}:
                summary["av_review_status"] = review["status"]
            if review.get("speech_check_status") in {"review", "unmeasured", "no_discrepancy", "not_applicable"}:
                summary["speech_check_status"] = review["speech_check_status"]
            variety = review.get("variety")
            if isinstance(variety, dict):
                choices = ("rotated", "pinned", "content_specific", "no_history", "distinct", "repeated", "unmeasured")
                summary["variety"] = {
                    key: variety[key] for key in ("opening_layout", "opening_action", "thumbnail", "palette", "design")
                    if variety.get(key) in choices
                }
                summary["variety"]["sequence_similarity"] = _bounded_nonneg_number(
                    variety.get("sequence_similarity"), max_val=1)
            narration = review.get("narration")
            if isinstance(narration, dict):
                fast = narration.get("fast_sections")
                summary["narration"] = {
                    "words_per_minute": _bounded_number(narration.get("words_per_minute"), max_val=1000),
                    "trailing_silence_seconds": _bounded_nonneg_number(narration.get("trailing_silence_seconds"), max_val=900),
                    "fast_sections": len(fast) if isinstance(fast, list) else None,
                }
            aligned = self._read_optional_json(job_dir / "local_alignment.json").get("sections")
            if isinstance(aligned, list) and aligned:
                summary["local_alignment"] = {
                    "total": len(aligned),
                    "aligned": sum(isinstance(sec, dict) and sec.get("status") == "aligned" for sec in aligned),
                }
            verification_data = self._read_optional_json(job_dir / "verification.json")
            if isinstance(verification_data, dict) and verification_data.get("status"):
                summary["verification"] = {
                    "status": str(verification_data.get("status") or "unknown"),
                    "attempts": int(verification_data.get("attempts") or 0),
                    "initial_errors": int(verification_data.get("initial_errors") or 0),
                    "remaining_errors": int(verification_data.get("remaining_errors") or 0),
                    "repaired_codes": [str(c) for c in (verification_data.get("repaired_codes") or [])[:12]],
                    "code_defects": len(verification_data.get("code_defects") or []),
                    "lessons_applied_count": int(verification_data.get("lessons_applied_count") or 0),
                }
            companions: list[dict[str, Any]] = []
            resolved_root = self.data_root.resolve()
            if resolved_root.exists() and resolved_root.is_dir():
                for child in sorted(resolved_root.iterdir(), key=lambda p: p.name):
                    if child.is_symlink() or not child.is_dir() or JOB_ID_RE.fullmatch(child.name) is None or child.name == job_id:
                        continue
                    c_req = self._read_optional_json(child / "request.json")
                    c_stat = self._read_optional_json(child / "status.json")
                    if not c_stat:
                        continue
                    c_src = str(c_req.get("source_job_id") or c_stat.get("source_job_id") or "").strip()
                    is_child_short = c_src == job_id
                    is_parent_source = bool(source_job_id and child.name == source_job_id)
                    if not (is_child_short or is_parent_source):
                        continue
                    c_ar = "9:16" if str(c_req.get("aspect_ratio") or c_stat.get("aspect_ratio") or "").strip().lower() == "9:16" else "16:9"
                    c_status = str(c_stat.get("status") or "unknown").strip()
                    if c_status not in PREVIEW_STATUSES:
                        c_status = "unknown"
                    companions.append({
                        "job_id": child.name,
                        "aspect_ratio": c_ar,
                        "status": c_status,
                        "relation": "parent" if is_parent_source else "short",
                        "preview_url": f"{self.public_url}/jobs/{child.name}",
                    })
            summary["companion_jobs"] = companions
            raw_err = str(status_data.get("error") or "").strip()
            summary["error"] = redact_log_text(raw_err, max_chars=500) if (status_val == "failed" and raw_err) else None
            summary["events"] = read_job_events(job_dir, limit=60)
        return summary

    def get_job_logs(self, job_id: str, *, limit: int = 200) -> dict[str, Any]:
        job_dir = self.safe_job_dir(job_id)
        status_data = self._read_optional_json(job_dir / "status.json")
        if not status_data:
            raise RequestValidationError(HTTPStatus.NOT_FOUND, "job_not_found")
        status_val = str(status_data.get("status") or "unknown").strip()
        if status_val not in PREVIEW_STATUSES:
            status_val = "unknown"
        stage_val = str(status_data.get("stage") or "unknown").strip()
        if stage_val not in PREVIEW_STAGES:
            stage_val = "unknown"
        raw_err = str(status_data.get("error") or "").strip()
        return {
            "job_id": job_id,
            "status": status_val,
            "stage": stage_val,
            "error": redact_log_text(raw_err, max_chars=800) if (status_val == "failed" and raw_err) else None,
            "events": read_job_events(job_dir, limit=max(1, min(500, int(limit)))),
            "journalctl_hint": f"journalctl -u video-factory -u n8n-bridge -u video-factory-studio | grep {job_id}",
        }

    def list_jobs(self, *, limit: int = DEFAULT_JOB_LIST_LIMIT) -> list[dict[str, Any]]:
        root = self.data_root
        if not root.exists() or not root.is_dir():
            return []
        resolved_root = root.resolve()
        entries: list[tuple[int, Path]] = []
        for child in resolved_root.iterdir():
            if child.is_symlink() or not child.is_dir() or JOB_ID_RE.fullmatch(child.name) is None:
                continue
            status_path = child / "status.json"
            if status_path.is_symlink() or not status_path.is_file():
                continue
            try:
                mtime = status_path.stat().st_mtime_ns
            except OSError:
                continue
            entries.append((mtime, child))
        entries.sort(key=lambda item: item[0], reverse=True)
        jobs: list[dict[str, Any]] = []
        for _, child in entries[:limit]:
            try:
                jobs.append(self._project_job(child, include_detail=False))
            except RequestValidationError:
                continue
        return jobs

    def get_job(self, job_id: str) -> dict[str, Any]:
        job_dir = self.safe_job_dir(job_id)
        return self._project_job(job_dir, include_detail=True)

    def resolve_media(self, job_id: str, media_name: str, *, variant: str = "") -> tuple[Path, str]:
        job_dir = self.safe_job_dir(job_id)
        status_data = self._read_optional_json(job_dir / "status.json")
        if not status_data:
            raise RequestValidationError(HTTPStatus.NOT_FOUND, "job_not_found")
        if status_data.get("artifacts_expired") is True:
            raise RequestValidationError(HTTPStatus.GONE, "artifacts_expired")
        if str(status_data.get("status") or "").strip() != "completed":
            raise RequestValidationError(HTTPStatus.CONFLICT, "job_not_completed")

        if media_name == "video.mp4":
            if variant == "youtube":
                exported = status_data.get("youtube_exported") is not False
                target = self.safe_job_file(job_dir, "output_youtube.mp4") if exported else None
            elif variant == "":
                target = self._resolve_master_video(job_dir, status_data)
            else:
                raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_media_variant")
            if target is None:
                raise RequestValidationError(HTTPStatus.NOT_FOUND, "video_not_found")
            return target, "video/mp4"

        if media_name == "thumbnail.png":
            target = self.safe_job_file(job_dir, "thumbnail.png")
            if target is None:
                raise RequestValidationError(HTTPStatus.NOT_FOUND, "thumbnail_not_found")
            return target, "image/png"

        if media_name in {"subtitles.srt", "subtitles.vtt"}:
            target = self.safe_job_file(job_dir, "subtitles.srt")
            if target is None:
                raise RequestValidationError(HTTPStatus.NOT_FOUND, "subtitles_not_found")
            return target, "text/vtt; charset=utf-8" if media_name == "subtitles.vtt" else "text/plain; charset=utf-8"

        raise RequestValidationError(HTTPStatus.NOT_FOUND, "media_not_found")


def _topic_db_path(srv: StudioHTTPServer) -> Path:
    override = os.environ.get("VIDEO_FACTORY_TOPIC_MEMORY_PATH", "").strip()
    if override:
        return Path(override)
    return srv.job_reader.data_root / "_memory" / "topics.sqlite"


def _style_db_path(srv: StudioHTTPServer) -> Path:
    override = os.environ.get("VIDEO_FACTORY_STYLE_PLAYBOOK_PATH", "").strip()
    if override:
        return Path(override)
    return srv.job_reader.data_root / "_memory" / "style_playbook.sqlite"


def _format_duration_label(seconds: Any) -> str:
    val = _bounded_number(seconds, max_val=86400)
    if val is None:
        return "unknown"
    rounded = int(round(float(val)))
    mins, secs = divmod(rounded, 60)
    return f"{mins}m {secs:02d}s" if mins else f"{secs}s"


def _build_telegram_caption(
    payload: dict[str, Any],
    *,
    job_reader: JobReader,
    public_url: str,
) -> tuple[str, str]:
    event = str(payload.get("event") or "completed").strip().lower()
    if event not in {"completed", "failed", "topic_digest", "style_digest"}:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_telegram_event")

    if event == "style_digest":
        style_url = f"{public_url.rstrip('/')}/#style-playbook"
        lines = ["<b>YouTube Style Playbook Digest</b>"]
        ch_n = payload.get("channels_checked")
        vid_n = payload.get("videos_analyzed")
        out_n = payload.get("outliers_found")
        quota_n = payload.get("quota_units_used")
        if type(vid_n) is int and type(out_n) is int:
            q_lbl = f" · <b>Quota:</b> {quota_n}u" if type(quota_n) is int else ""
            c_lbl = f"{ch_n} ch / " if type(ch_n) is int else ""
            lines.append(f"<b>Analyzed:</b> {c_lbl}{vid_n} videos · <b>Outliers:</b> {out_n}{q_lbl}")
        patterns = payload.get("patterns")
        if isinstance(patterns, list):
            for idx, item in enumerate(patterns[:5], start=1):
                if not isinstance(item, dict):
                    continue
                rule = str(item.get("rule_text") or "").strip()
                if not rule:
                    continue
                scope = str(item.get("scope") or "style").strip()
                st = str(item.get("status") or "candidate").strip()
                lines.append(f"{idx}. [{html.escape(scope[:16])}/{html.escape(st[:12])}] {html.escape(rule[:120])}")
        lines.append(f'<a href="{html.escape(style_url, quote=True)}">Review Style Playbook in Studio</a>')
        return "\n".join(lines)[:900], style_url

    if event == "topic_digest":
        topics_url = f"{public_url.rstrip('/')}/#topics"
        lines = ["<b>Trending AI Topics Ready for Review</b>"]
        fetched = payload.get("fetched_count")
        deduped = payload.get("deduped_count")
        if type(fetched) is int and type(deduped) is int:
            lines.append(f"<b>Scanned:</b> {fetched} items · <b>Novel:</b> {deduped}")
        candidates = payload.get("candidates")
        if isinstance(candidates, list):
            for idx, item in enumerate(candidates[:5], start=1):
                if not isinstance(item, dict):
                    continue
                t_title = str(item.get("title") or item.get("suggested_topic") or "").strip()
                if not t_title:
                    continue
                score = item.get("video_fit_score")
                cat = str(item.get("request_category") or "").strip()
                why = str(item.get("why_trending") or "").strip()
                score_lbl = f" [{int(score)}/100]" if type(score) is int else ""
                cat_lbl = f" ({html.escape(cat[:28])})" if cat else ""
                lines.append(f"{idx}. <b>{html.escape(t_title[:110])}</b>{score_lbl}{cat_lbl}")
                if why:
                    lines.append(f"   <i>{html.escape(why[:120])}</i>")
        lines.append(f'<a href="{html.escape(topics_url, quote=True)}">Review Topics in Studio</a>')
        return "\n".join(lines)[:900], topics_url

    job_id = str(payload.get("job_id") or "").strip()
    if job_id and JOB_ID_RE.fullmatch(job_id) is None:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_job_id")

    preview_url = f"{public_url.rstrip('/')}/jobs/{job_id}" if job_id else public_url.rstrip("/")
    title = ""
    detail: dict[str, Any] = {}
    if job_id:
        try:
            detail = job_reader.get_job(job_id)
            title = str(detail.get("seo", {}).get("youtube_title") or detail.get("topic") or "").strip()
        except RequestValidationError:
            title = ""

    if event == "failed":
        stage = str(payload.get("stage") or "unknown").strip() or "unknown"
        outcome = str(payload.get("outcome") or "failed").strip() or "failed"
        live = outcome == "in_progress" or str(payload.get("status") or "").strip().lower() in {"queued", "processing", "running"}
        if live:
            # n8n stopped polling at its limit; the render itself is still going.
            lines = ["<b>Video Factory: Still Running</b>"]
            if title:
                lines.append(f"<b>Topic:</b> {html.escape(title[:180])}")
            if job_id:
                lines.append(f"<b>Job:</b> <code>{html.escape(job_id)}</code>")
            lines.append(f"<b>Stage:</b> {html.escape(stage[:60])}")
            lines.append("n8n stopped waiting, so this run will not upload or notify again. The job keeps rendering; check it in Studio and upload from there when it finishes.")
            lines.append(f'<a href="{html.escape(preview_url, quote=True)}">Open Tailnet Studio</a>')
            return "\n".join(lines)[:900], preview_url
        lines = ["<b>Video Factory: Job Failed</b>"]
        if title:
            lines.append(f"<b>Topic:</b> {html.escape(title[:180])}")
        if job_id:
            lines.append(f"<b>Job:</b> <code>{html.escape(job_id)}</code>")
        lines.append(f"<b>Stage:</b> {html.escape(stage[:60])} ({html.escape(outcome[:40])})")
        lines.append(f'<a href="{html.escape(preview_url, quote=True)}">Open Tailnet Studio</a>')
        return "\n".join(lines)[:900], preview_url

    measured = _format_duration_label(payload.get("measured_duration_seconds"))
    requested = _format_duration_label(payload.get("requested_duration_seconds"))
    elapsed = _format_duration_label(payload.get("total_elapsed_seconds"))
    qc = payload.get("qc") if isinstance(payload.get("qc"), dict) else {}
    vis = str(qc.get("quality_diagnostic_status") or "unknown")
    mix = str(qc.get("mix_diagnostic_status") or "unknown")
    txt = str(qc.get("final_text_check_status") or "unknown")
    uqc = str(qc.get("upload_qc_status") or "unknown")

    review = detail.get("delivery_review")
    heading = {"ready": "Video Ready", "needs_review": "Video Needs Review"}.get(
        (review or {}).get("state"), "Video Rendered, Not Checked")
    lines = [f"<b>{heading}</b>"]
    if title:
        lines.append(f"<b>Title:</b> {html.escape(title[:200])}")
    if job_id:
        lines.append(f"<b>Job:</b> <code>{html.escape(job_id)}</code>")
    lines.append(f"<b>Length:</b> {html.escape(measured)} (target {html.escape(requested)}) · <b>Render:</b> {html.escape(elapsed)}")
    lines.append(
        "<b>QC:</b> "
        f"visual={html.escape(vis[:16])}, "
        f"mix={html.escape(mix[:16])}, "
        f"text={html.escape(txt[:16])}, "
        f"upload_qc={html.escape(uqc[:16])}"
    )
    link = f'<a href="{html.escape(preview_url, quote=True)}">Open Tailnet Preview</a>'
    if review and review["state"] == "needs_review":
        # Whole lines only: a cut inside a tag would make Telegram reject the message.
        room = 900 - len("\n".join([*lines, link])) - 40
        shown = 0
        for reason in review["reasons"][:4]:
            line = "• " + html.escape(reason["message"])
            if len(line) + 1 > room:
                break
            lines.append(line)
            room -= len(line) + 1
            shown += 1
        if review["reason_count"] > shown:
            lines.append(f"{review['reason_count'] - shown} more in Studio")
    lines.append(link)
    return "\n".join(lines)[:900], preview_url


def _encode_multipart_form(fields: dict[str, str], file_field: str, filename: str, content_type: str, data: bytes) -> tuple[bytes, str]:
    boundary = f"----vfStudio{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode("ascii"))
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("ascii"))
        chunks.append(value.encode("utf-8"))
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}\r\n".encode("ascii"))
    chunks.append(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n".encode("ascii")
    )
    chunks.append(data)
    chunks.append(f"\r\n--{boundary}--\r\n".encode("ascii"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _telegram_api_post(
    *,
    bot_token: str,
    method: str,
    body: bytes,
    content_type: str,
    timeout: float = 15.0,
) -> dict[str, Any]:
    url = f"https://api.telegram.org/bot{bot_token}/{method}"
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": content_type},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            parsed = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        raise RuntimeError(f"telegram_http_{code}") from None
    except Exception:
        raise RuntimeError("telegram_request_failed") from None
    if not isinstance(parsed, dict) or parsed.get("ok") is not True:
        raise RuntimeError("telegram_api_rejected")
    return parsed


def send_telegram_notification(
    *,
    bot_token: str,
    chat_id: str,
    text_html: str,
    preview_url: str,
    thumbnail_path: Path | None = None,
    button_text: str = "Open Tailnet Preview",
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Send an outbound-only Telegram notification with optional thumbnail photo and button fallback."""
    if not bot_token or not chat_id:
        return {"ok": True, "sent": False, "reason": "telegram_not_configured"}

    markup = json.dumps({"inline_keyboard": [[{"text": button_text, "url": preview_url}]]}, ensure_ascii=True)
    if thumbnail_path is not None:
        try:
            stat_res = thumbnail_path.stat()
            if 0 < stat_res.st_size <= MAX_TELEGRAM_PHOTO_BYTES:
                photo_bytes = thumbnail_path.read_bytes()
                body, content_type = _encode_multipart_form(
                    {
                        "chat_id": chat_id,
                        "caption": text_html,
                        "parse_mode": "HTML",
                        "reply_markup": markup,
                    },
                    "photo",
                    "thumbnail.png",
                    "image/png",
                    photo_bytes,
                )
                _telegram_api_post(bot_token=bot_token, method="sendPhoto", body=body, content_type=content_type, timeout=timeout)
                return {"ok": True, "sent": True, "method": "sendPhoto", "with_button": True}
        except Exception:
            pass

    for include_markup in (True, False):
        msg_payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text_html,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if include_markup:
            msg_payload["reply_markup"] = {"inline_keyboard": [[{"text": button_text, "url": preview_url}]]}
        try:
            _telegram_api_post(
                bot_token=bot_token,
                method="sendMessage",
                body=json.dumps(msg_payload, ensure_ascii=True).encode("utf-8"),
                content_type="application/json",
                timeout=timeout,
            )
            return {"ok": True, "sent": True, "method": "sendMessage", "with_button": include_markup}
        except RuntimeError as exc:
            if include_markup and exc.args and str(exc.args[0]).startswith("telegram_http_400"):
                continue
            return {"ok": True, "sent": False, "reason": str(exc.args[0]) if exc.args else "telegram_failed"}
    return {"ok": True, "sent": False, "reason": "telegram_failed"}


def _post_loopback_webhook(
    url: str,
    payload: dict[str, Any],
    *,
    timeout: float,
    webhook_token: str = "",
) -> tuple[int, dict[str, Any]]:
    """POST JSON to a local n8n webhook without ever forwarding N8N_BRIDGE_TOKEN."""
    body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-Video-Factory-Studio": "1",
    }
    if webhook_token:
        headers["X-Studio-Webhook-Token"] = webhook_token
    req = urllib.request.Request(
        url,
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw.strip() else {}
            return resp.status, parsed if isinstance(parsed, dict) else {"ok": True}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        exc.close()
        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except ValueError:
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        return exc.code, parsed
    except (urllib.error.URLError, OSError) as exc:
        # A refused connection never reached n8n, so nothing was started; any
        # other failure (timeout, reset) may have happened after n8n acted.
        reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        if isinstance(reason, ConnectionRefusedError):
            return HTTPStatus.BAD_GATEWAY, {"ok": False, "error": "n8n_webhook_refused"}
        return HTTPStatus.BAD_GATEWAY, {"ok": False, "error": "n8n_webhook_unavailable"}
    except Exception:
        return HTTPStatus.BAD_GATEWAY, {"ok": False, "error": "n8n_webhook_unavailable"}


def _post_factory_json(
    url: str,
    payload: dict[str, Any],
    *,
    bridge_token: str,
    timeout: float = 180.0,
) -> tuple[int, dict[str, Any]]:
    """POST JSON to the local video-factory API with X-N8N-Bridge-Token auth."""
    body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if bridge_token:
        headers["X-N8N-Bridge-Token"] = bridge_token
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw.strip() else {}
            return resp.status, parsed if isinstance(parsed, dict) else {"ok": True}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        exc.close()
        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except ValueError:
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        return exc.code, parsed
    except Exception:
        return HTTPStatus.BAD_GATEWAY, {"ok": False, "error": "video_factory_unavailable"}


STUDIO_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<defs><linearGradient id="vf-g" x1="0" y1="0" x2="1" y2="1">'
    '<stop offset="0%" stop-color="#38bdf8"/><stop offset="55%" stop-color="#6366f1"/>'
    '<stop offset="100%" stop-color="#8b5cf6"/></linearGradient></defs>'
    '<rect width="64" height="64" rx="16" fill="#070d1f"/>'
    '<rect x="3" y="3" width="58" height="58" rx="14" fill="none" stroke="url(#vf-g)" stroke-width="3.5"/>'
    '<path d="M24 19l22 13-22 13V19z" fill="url(#vf-g)"/>'
    '</svg>'
)

STUDIO_ASSETS_DIR = Path(__file__).resolve().parent / "studio_assets"


def _load_studio_html(assets_dir: Path = STUDIO_ASSETS_DIR) -> str:
    """Assemble Studio UI HTML from static assets in studio_assets/."""
    template = (assets_dir / "index.html").read_text(encoding="utf-8")
    css = (assets_dir / "studio.css").read_text(encoding="utf-8")
    js = (assets_dir / "studio.js").read_text(encoding="utf-8")
    if "/*__STUDIO_CSS__*/" not in template or "/*__STUDIO_JS__*/" not in template:
        raise RuntimeError("Studio HTML template missing asset placeholders")
    return template.replace("/*__STUDIO_CSS__*/", css, 1).replace("/*__STUDIO_JS__*/", js, 1)


STUDIO_HTML = _load_studio_html()


def _studio_script_sha256(html_doc: str) -> str:
    match = re.search(r"<script>(.*?)</script>", html_doc, re.DOTALL)
    if match is None:
        raise RuntimeError("STUDIO_HTML missing inline <script> block")
    digest = hashlib.sha256(match.group(1).encode("utf-8")).digest()
    return base64.b64encode(digest).decode("ascii")


STUDIO_SCRIPT_SHA256 = _studio_script_sha256(STUDIO_HTML)
STUDIO_HTML_CSP = (
    "default-src 'self'; "
    f"script-src 'sha256-{STUDIO_SCRIPT_SHA256}'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self'; "
    "media-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)
STUDIO_SVG_CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox"


class StudioHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying Video Factory Studio configuration and state."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        *,
        defaults_store: DefaultsStore,
        job_reader: JobReader,
        bridge_token: str,
        allow_insecure: bool = False,
        ui_enabled: bool = False,
        public_url: str = DEFAULT_PUBLIC_URL,
        kokoro_url: str = DEFAULT_KOKORO_URL,
        kokoro_gallery_url: str = DEFAULT_KOKORO_GALLERY_URL,
        video_factory_url: str = DEFAULT_VIDEO_FACTORY_URL,
        create_webhook_url: str = DEFAULT_CREATE_WEBHOOK_URL,
        upload_webhook_url: str = DEFAULT_UPLOAD_WEBHOOK_URL,
        telegram_bot_token: str = "",
        telegram_chat_id: str = "",
        webhook_token: str = "",
        proxy_secret: str = "",
    ) -> None:
        super().__init__(server_address, handler_cls)
        self.defaults_store = defaults_store
        self.job_reader = job_reader
        self.bridge_token = bridge_token
        self.allow_insecure = allow_insecure
        self.ui_enabled = bool(ui_enabled)
        self.public_url = public_url.rstrip("/")
        self.kokoro_url = kokoro_url.rstrip("/")
        self.kokoro_gallery_url = kokoro_gallery_url
        self.video_factory_url = video_factory_url.rstrip("/")
        self.create_webhook_url = create_webhook_url
        self.upload_webhook_url = upload_webhook_url
        self.telegram_bot_token = telegram_bot_token
        self.telegram_chat_id = telegram_chat_id
        self.webhook_token = webhook_token
        self.proxy_secret = proxy_secret


def _secret_matches(provided: str, expected: str) -> bool:
    return bool(provided and expected) and hmac.compare_digest(provided.encode("utf-8", "replace"), expected.encode("utf-8"))


class StudioHandler(BaseHTTPRequestHandler):
    """HTTP handler for Video Factory Studio UI, APIs, media Range streaming, and Telegram notify."""

    # Longer than Caddy's two-minute idle keep-alive, so Caddy always closes idle
    # connections first; still frees threads held by stalled clients.
    timeout = 300

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_security_headers(self, *, csp: str | None = None) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if csp:
            self.send_header("Content-Security-Policy", csp)

    def _send_json(self, status: int | HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html_text: str) -> None:
        body = html_text.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers(csp=STUDIO_HTML_CSP)
        self.end_headers()
        self.wfile.write(body)

    def _require_bridge_token(self) -> bool:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        if not srv.bridge_token:
            if srv.allow_insecure:
                return True
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "bridge_token_not_configured"})
            return False
        provided = (self.headers.get("X-N8N-Bridge-Token") or "").strip()
        if _secret_matches(provided, srv.bridge_token):
            return True
        self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
        return False

    def _require_ui_or_token(self) -> bool:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        if not srv.ui_enabled:
            return self._require_bridge_token()
        if not srv.proxy_secret:
            return True
        # With a proxy secret configured, the UI is reachable only through the
        # proxy that injects it; local automation keeps using the bridge token.
        if _secret_matches((self.headers.get(STUDIO_PROXY_SECRET_HEADER) or "").strip(), srv.proxy_secret):
            return True
        if _secret_matches((self.headers.get("X-N8N-Bridge-Token") or "").strip(), srv.bridge_token):
            return True
        self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
        return False

    def _require_csrf(self) -> bool:
        sec_fetch_site = self.headers.get("Sec-Fetch-Site")
        if sec_fetch_site is not None and sec_fetch_site.strip().lower() not in {"same-origin", "none"}:
            self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "forbidden_fetch_site"})
            return False
        host_hdr = (self.headers.get("Host") or "").strip().lower()
        origin = self.headers.get("Origin")
        if origin is not None:
            parsed = urlsplit(origin.strip())
            if parsed.scheme not in {"http", "https"} or not host_hdr or parsed.netloc.lower() != host_hdr:
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "forbidden_origin"})
                return False
        else:
            referer = self.headers.get("Referer")
            if referer is not None:
                parsed_ref = urlsplit(referer.strip())
                if parsed_ref.scheme not in {"http", "https"} or not host_hdr or parsed_ref.netloc.lower() != host_hdr:
                    self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "forbidden_referer"})
                    return False
        if (self.headers.get("X-Video-Factory-Studio") or "").strip() != "1":
            self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "missing_csrf_header"})
            return False
        return True

    def _read_json_body(self, *, allow_empty: bool = False) -> dict[str, Any]:
        raw_len = (self.headers.get("Content-Length") or "").strip()
        if not raw_len:
            if allow_empty:
                return {}
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "missing_content_length")
        try:
            length = int(raw_len)
        except ValueError:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_content_length") from None
        if length < 0:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_content_length")
        if length > MAX_JSON_BODY_BYTES:
            raise RequestValidationError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "payload_too_large")
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            if allow_empty:
                return {}
            return {}
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_json") from None
        if not isinstance(parsed, dict):
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "json_must_be_object")
        return parsed

    def _serve_media(self, job_id: str, media_name: str, query: str, *, head_only: bool) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        variant = ""
        if query:
            for pair in query.split("&"):
                if pair.startswith("variant="):
                    variant = pair[8:].strip()
        try:
            target, content_type = srv.job_reader.resolve_media(job_id, media_name, variant=variant)
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        if media_name == "subtitles.vtt":
            if target.stat().st_size > MAX_SUBTITLE_BYTES:
                self._send_json(HTTPStatus.PAYLOAD_TOO_LARGE, {"ok": False, "error": "subtitles_too_large"})
                return
            vtt_bytes = srt_to_webvtt(target.read_text(encoding="utf-8", errors="replace")).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(vtt_bytes)))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers()
            self.end_headers()
            if not head_only:
                self.wfile.write(vtt_bytes)
            return

        total_size = target.stat().st_size
        try:
            byte_range = parse_byte_range(self.headers.get("Range"), total_size)
        except RangeNotSatisfiableError:
            self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
            self.send_header("Content-Range", f"bytes */{total_size}")
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers()
            self.end_headers()
            return

        if byte_range is not None:
            start, end = byte_range
            length = end - start + 1
            self.send_response(HTTPStatus.PARTIAL_CONTENT)
            self.send_header("Content-Range", f"bytes {start}-{end}/{total_size}")
        else:
            start, length = 0, total_size
            self.send_response(HTTPStatus.OK)

        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self._send_security_headers()
        self.end_headers()
        if head_only or length == 0:
            return
        try:
            with target.open("rb") as stream:
                if start:
                    stream.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = stream.read(min(MEDIA_CHUNK_BYTES, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return

    def _handle_get_head(self, *, head_only: bool) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        parsed = urlsplit(self.path)
        path = parsed.path

        if path == "/health":
            payload = {
                "ok": True,
                "service": "video-factory-studio",
                "ui_enabled": srv.ui_enabled,
                "telegram_configured": bool(srv.telegram_bot_token and srv.telegram_chat_id),
                "telegram_bot_configured": bool(srv.telegram_bot_token),
                "telegram_chat_configured": bool(srv.telegram_chat_id),
                "defaults_path": str(srv.defaults_store.path),
                "data_root": str(srv.job_reader.data_root),
            }
            if head_only:
                body = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self._send_security_headers()
                self.end_headers()
                return
            self._send_json(HTTPStatus.OK, payload)
            return

        if path in {"/favicon.svg", "/favicon.ico"}:
            body = STUDIO_ICON_SVG.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self._send_security_headers(csp=STUDIO_SVG_CSP)
            self.end_headers()
            if not head_only:
                self.wfile.write(body)
            return

        if path == "/" or re.fullmatch(r"/jobs/job_[0-9a-f]{8}/?", path):
            if not srv.ui_enabled:
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "studio_ui_disabled"})
                return
            if head_only:
                body = STUDIO_HTML.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self._send_security_headers(csp=STUDIO_HTML_CSP)
                self.end_headers()
                return
            self._send_html(STUDIO_HTML)
            return

        if not self._require_ui_or_token():
            return

        if path == "/api/defaults":
            record = srv.defaults_store.load()
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    **record,
                    "telegram_configured": bool(srv.telegram_bot_token and srv.telegram_chat_id),
                    "kokoro_gallery_url": srv.kokoro_gallery_url,
                    "options": {
                        "voices": fetch_kokoro_voices(srv.kokoro_url),
                        "tts_providers": list(ALLOWED_TTS_PROVIDERS),
                        "spine_templates": list(ALLOWED_SPINE_TEMPLATES),
                        "visual_focus": list(ALLOWED_VISUAL_FOCUS),
                        "theme_palettes": list(ALLOWED_THEME_PALETTES),
                        "frame_colors": list(ALLOWED_FRAME_COLORS),
                        "script_models": list(ALLOWED_SCRIPT_MODELS),
                        "reasoning_efforts": list(ALLOWED_REASONING_EFFORTS),
                        "research_modes": list(ALLOWED_RESEARCH_MODES),
                        "motion_modes": list(ALLOWED_MOTION_MODES),
                        "three_d_modes": list(ALLOWED_THREE_D_MODES),
                        "diagram_engines": list(ALLOWED_DIAGRAM_ENGINES),
                        "thumbnail_modes": list(ALLOWED_THUMBNAIL_MODES),
                        "aspect_ratios": list(ALLOWED_ASPECT_RATIOS),
                        "audience_presets": [dict(item) for item in AUDIENCE_PRESETS],
                    },
                },
            )
            return

        if path == "/api/jobs":
            self._send_json(HTTPStatus.OK, {"ok": True, "jobs": srv.job_reader.list_jobs()})
            return

        if path == "/api/lessons":
            db_path = Path(os.environ.get("VIDEO_FACTORY_LESSON_MEMORY_PATH") or (srv.job_reader.data_root / "_memory" / "lessons.sqlite"))
            try:
                lessons = list_lessons(db_path)
            except LessonMemoryError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            except (OSError, sqlite3.Error):
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "lesson_store_unavailable"})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "lessons": lessons})
            return

        if path == "/api/topics":
            qs = parse_qs(parsed.query, keep_blank_values=False)
            status_filter = (qs.get("status", ["candidate"])[0] or "candidate").strip().lower()
            raw_limit = (qs.get("limit", ["50"])[0] or "50").strip()
            try:
                limit_val = int(raw_limit)
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_limit"})
                return
            try:
                result = list_topics(_topic_db_path(srv), status_filter=status_filter, limit=limit_val)
            except TopicScoutError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            except (OSError, sqlite3.Error):
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "topic_store_unavailable"})
                return
            for item in result.get("topics", []):
                jid = str(item.get("job_id") or "").strip()
                if jid and JOB_ID_RE.fullmatch(jid):
                    try:
                        job_detail = srv.job_reader.get_job(jid)
                    except RequestValidationError:
                        continue
                    item["live_job_status"] = job_detail["status"]
                    item["live_job_stage"] = job_detail["stage"]
                    if item.get("status") == "queued":
                        if job_detail["status"] == "completed":
                            item["status"] = "rendered"
                        elif job_detail["status"] == "failed":
                            item["status"] = "failed"
                sjid = str(item.get("short_job_id") or "").strip()
                if sjid and JOB_ID_RE.fullmatch(sjid):
                    try:
                        short_detail = srv.job_reader.get_job(sjid)
                    except RequestValidationError:
                        continue
                    item["live_short_job_status"] = short_detail["status"]
                    item["live_short_job_stage"] = short_detail["stage"]
            self._send_json(HTTPStatus.OK, {"ok": True, **result})
            return

        if path == "/api/style/playbook":
            qs = parse_qs(parsed.query, keep_blank_values=False)
            status_filter = (qs.get("status", ["all"])[0] or "all").strip().lower()
            scope_filter = (qs.get("scope", ["all"])[0] or "all").strip().lower()
            raw_limit = (qs.get("limit", ["50"])[0] or "50").strip()
            try:
                limit_val = int(raw_limit)
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_limit"})
                return
            try:
                result = list_style_playbook(
                    _style_db_path(srv),
                    status_filter=status_filter,
                    scope_filter=scope_filter,
                    limit=limit_val,
                )
            except StyleScoutError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            except (OSError, sqlite3.Error):
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "style_store_unavailable"})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, **result})
            return

        if path == "/api/style/watchlist":
            try:
                channels = list_style_watchlist(_style_db_path(srv))
            except StyleScoutError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            except (OSError, sqlite3.Error):
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "style_store_unavailable"})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "channels": channels})
            return

        logs_match = re.fullmatch(r"/api/jobs/(job_[0-9a-f]{8})/logs", path)
        if logs_match:
            q = parse_qs(parsed.query)
            try:
                raw_lim = int((q.get("limit") or ["200"])[0])
            except ValueError:
                raw_lim = 200
            try:
                logs_payload = srv.job_reader.get_job_logs(logs_match.group(1), limit=raw_lim)
            except RequestValidationError as exc:
                self._send_json(exc.status, {"ok": False, "error": exc.reason})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, **logs_payload})
            return
        if path.startswith("/api/jobs/") and path.endswith("/logs"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_job_id"})
            return

        if path.startswith("/api/jobs/"):
            job_id = path.removeprefix("/api/jobs/").strip("/")
            try:
                detail = srv.job_reader.get_job(job_id)
            except RequestValidationError as exc:
                self._send_json(exc.status, {"ok": False, "error": exc.reason})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "job": detail})
            return

        media_match = re.fullmatch(r"/media/(job_[0-9a-f]{8})/(video\.mp4|thumbnail\.png|subtitles\.srt|subtitles\.vtt)", path)
        if media_match:
            self._serve_media(media_match.group(1), media_match.group(2), parsed.query, head_only=head_only)
            return
        if path.startswith("/media/"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_media_request"})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not_found"})

    def do_GET(self) -> None:
        self._handle_get_head(head_only=False)

    def do_HEAD(self) -> None:
        self._handle_get_head(head_only=True)

    def _handle_defaults_update(self, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        patch = body.get("defaults") if ("defaults" in body and len(body) == 1 and isinstance(body["defaults"], dict)) else body
        try:
            record = srv.defaults_store.update(patch)
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return
        self._send_json(HTTPStatus.OK, {"ok": True, **record})

    def _handle_job_start(self, body: dict[str, Any], *, preview: bool = False) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        save_flag = body.get("save_as_defaults", False)
        if type(save_flag) is not bool:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_save_as_defaults"})
            return
        overrides = body.get("overrides")
        try:
            effective_overrides = _resolve_audience_overrides(overrides, body.get("audience_preset"))
            current_defaults = srv.defaults_store.load()["defaults"]
            payload = build_start_payload(
                topic=body.get("topic"),
                defaults=current_defaults,
                overrides=effective_overrides,
                key_points=body.get("key_points"),
            )
            if preview:
                plan = _preview_decision(payload, _style_db_path(srv))
                self._send_json(HTTPStatus.OK, {"ok": True, "decision_plan": plan})
                return
            saved_defaults = False
            if save_flag and isinstance(effective_overrides, dict) and effective_overrides:
                srv.defaults_store.update(effective_overrides)
                saved_defaults = True
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        status_code, resp_payload = _post_loopback_webhook(
            srv.create_webhook_url,
            payload,
            timeout=30.0,
            webhook_token=srv.webhook_token,
        )
        if status_code < 200 or status_code >= 300:
            err = str(resp_payload.get("error") or resp_payload.get("message") or "n8n_create_failed")
            self._send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": err[:200]})
            return
        job_id = str(resp_payload.get("job_id") or "").strip()
        if job_id and JOB_ID_RE.fullmatch(job_id) is None:
            job_id = ""
        try:
            record_manual_job_topic(
                _topic_db_path(srv),
                topic=payload["topic"],
                job_id=job_id,
            )
        except (TopicScoutError, OSError, sqlite3.Error):
            pass
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "job_id": job_id,
                "status": str(resp_payload.get("status") or "queued"),
                "preview_url": f"{srv.public_url}/jobs/{job_id}" if job_id else srv.public_url,
                "saved_defaults": saved_defaults,
            },
        )

    def _handle_job_upload(self, job_id: str, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        if body.get("confirm") is not True:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "upload_confirmation_required"})
            return
        raw_privacy = body.get("privacy_status")
        if raw_privacy is not None and str(raw_privacy).strip().lower() != "private":
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "private_upload_only"})
            return
        dry_run = body.get("dry_run", False)
        if type(dry_run) is not bool:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_dry_run"})
            return
        made_for_kids = body.get("made_for_kids", False)
        if type(made_for_kids) is not bool:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_made_for_kids"})
            return
        try:
            detail = srv.job_reader.get_job(job_id)
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return
        if detail["status"] != "completed":
            self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "job_not_completed"})
            return

        defaults = srv.defaults_store.load()["defaults"]
        upload_payload: dict[str, Any] = {
            "job_id": job_id,
            "confirm": True,
            "operator_approved": True,
            "privacy_status": "private",
            "made_for_kids": made_for_kids,
            "dry_run": dry_run,
        }

        try:
            if "title" in body and body["title"] is not None:
                if not isinstance(body["title"], str):
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_title")
                clean_title = _clean_single_line(body["title"], 100, "title")
                if not clean_title:
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_title")
                upload_payload["title"] = clean_title

            if "description" in body and body["description"] is not None:
                if not isinstance(body["description"], str):
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_description")
                norm_desc = body["description"].replace("\r\n", "\n").replace("\r", "\n")
                if len(norm_desc) > 5000:
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "value_too_long:description")
                upload_payload["description"] = norm_desc

            if "tags" in body and body["tags"] is not None:
                raw_tags = body["tags"]
                if isinstance(raw_tags, list):
                    if not all(isinstance(t, str) for t in raw_tags):
                        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_tags")
                    tag_list = [t.strip() for t in raw_tags if t.strip()]
                elif isinstance(raw_tags, str):
                    tag_list = [t.strip() for t in raw_tags.split(",") if t.strip()]
                else:
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_tags")
                joined_tags = ",".join(tag_list)
                if len(joined_tags) > 500:
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "value_too_long:tags")
                upload_payload["tags"] = joined_tags

            raw_cat = body.get("category_id")
            if raw_cat is None or raw_cat == "":
                upload_payload["category_id"] = defaults["youtube_category_id"]
            else:
                upload_payload["category_id"] = validate_default_value("youtube_category_id", str(raw_cat))

            raw_lang = body.get("caption_language")
            if raw_lang is None or raw_lang == "":
                upload_payload["caption_language"] = defaults["caption_language"]
            else:
                upload_payload["caption_language"] = validate_default_value("caption_language", raw_lang)

            raw_cname = body.get("caption_name")
            if raw_cname is None or raw_cname == "":
                upload_payload["caption_name"] = defaults["caption_name"]
            else:
                upload_payload["caption_name"] = validate_default_value("caption_name", raw_cname)

            for bool_key in ("upload_thumbnail", "upload_captions"):
                if bool_key in body and body[bool_key] is not None:
                    if type(body[bool_key]) is not bool:
                        raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_{bool_key}")
                    upload_payload[bool_key] = body[bool_key]
                else:
                    upload_payload[bool_key] = defaults[bool_key]
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        status_code, resp_payload = _post_loopback_webhook(
            srv.upload_webhook_url,
            upload_payload,
            timeout=900.0,
            webhook_token=srv.webhook_token,
        )
        self._send_json(status_code, resp_payload)

    def _handle_job_thumbnail_regenerate(self, job_id: str, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        try:
            detail = srv.job_reader.get_job(job_id)
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return
        if detail["status"] != "completed":
            self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "job_not_completed"})
            return

        regen_payload: dict[str, Any] = {}
        try:
            if "title" in body and body["title"] is not None:
                if not isinstance(body["title"], str):
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_title")
                regen_payload["title"] = _clean_single_line(body["title"], 100, "title")
            if "subtitle" in body and body["subtitle"] is not None:
                if not isinstance(body["subtitle"], str):
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_subtitle")
                regen_payload["subtitle"] = _clean_single_line(body["subtitle"], 160, "subtitle")
            if "custom_prompt" in body and body["custom_prompt"] is not None:
                if not isinstance(body["custom_prompt"], str):
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_custom_prompt")
                regen_payload["custom_prompt"] = _clean_single_line(body["custom_prompt"], 600, "custom_prompt")
            if "mode" in body and body["mode"] is not None:
                if not isinstance(body["mode"], str):
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_mode")
                cleaned_mode = body["mode"].strip().lower()
                if cleaned_mode and cleaned_mode not in ALLOWED_THUMBNAIL_MODES:
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_mode")
                if cleaned_mode:
                    regen_payload["mode"] = cleaned_mode
            if "model" in body and body["model"] is not None:
                if not isinstance(body["model"], str):
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_model")
                cleaned_model = body["model"].strip()
                if cleaned_model and (len(cleaned_model) > 120 or ".." in cleaned_model or OPENROUTER_MODEL_RE.fullmatch(cleaned_model) is None):
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_model")
                if cleaned_model:
                    regen_payload["model"] = cleaned_model
            if "frame_color" in body and body["frame_color"] is not None:
                regen_payload["frame_color"] = validate_default_value("frame_color", body["frame_color"])
            for field_name, max_len in (
                ("banner_text", 32),
                ("badge_callout", 24),
                ("left_label", 24),
                ("right_label", 24),
            ):
                if field_name in body and body[field_name] is not None:
                    if not isinstance(body[field_name], str):
                        raise RequestValidationError(HTTPStatus.BAD_REQUEST, f"invalid_{field_name}")
                    regen_payload[field_name] = _clean_single_line(body[field_name], max_len, field_name)
            if "reuse_background" in body and body["reuse_background"] is not None:
                if type(body["reuse_background"]) is not bool:
                    raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_reuse_background")
                regen_payload["reuse_background"] = body["reuse_background"]
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        status_code, resp_payload = _post_factory_json(
            f"{srv.video_factory_url}/jobs/{job_id}/thumbnail/regenerate",
            regen_payload,
            bridge_token=srv.bridge_token,
            timeout=180.0,
        )
        self._send_json(status_code, resp_payload)

    def _handle_job_create_short(self, job_id: str, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        try:
            detail = srv.job_reader.get_job(job_id)
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return
        if detail["status"] != "completed":
            self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "source_job_not_completed"})
            return
        if detail.get("aspect_ratio") == "9:16":
            self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "source_job_already_short"})
            return

        source_req: dict[str, Any] = {}
        source_script: dict[str, Any] = {}
        try:
            job_dir = srv.job_reader.safe_job_dir(job_id)
            req_file = srv.job_reader.safe_job_file(job_dir, "request.json")
            if req_file:
                source_req = srv.job_reader._read_optional_json(req_file)
            script_file = srv.job_reader.safe_job_file(job_dir, "script.json")
            if script_file:
                source_script = srv.job_reader._read_optional_json(script_file)
        except RequestValidationError:
            pass

        seo_info = detail.get("seo") if isinstance(detail.get("seo"), dict) else {}
        short_topic = str(
            body.get("topic")
            or detail.get("topic")
            or seo_info.get("youtube_title")
            or source_script.get("title")
            or ""
        ).strip()
        if not short_topic:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "topic_required"})
            return

        source_kps = body.get("key_points")
        if source_kps is None:
            raw_req_kps = source_req.get("key_points")
            if isinstance(raw_req_kps, list) and raw_req_kps:
                source_kps = [str(k).strip() for k in raw_req_kps if str(k).strip()][:5]
            elif isinstance(source_script.get("sections"), list):
                source_kps = [
                    str(sec.get("section_title") or "").replace("==", "").strip()
                    for sec in source_script["sections"]
                    if isinstance(sec, dict) and str(sec.get("section_title") or "").strip()
                ][:5]

        try:
            effective_overrides = dict(_resolve_audience_overrides(body.get("overrides"), body.get("audience_preset")) or {})
            current_defaults = srv.defaults_store.load()["defaults"]
            effective_overrides["aspect_ratio"] = "9:16"
            effective_overrides.setdefault("captions_enabled", True)
            if "audience" not in effective_overrides:
                effective_overrides["audience"] = (
                    str(detail.get("audience") or "").strip()
                    or AUDIENCE_PRESET_MAP["general_public"]["audience"]
                )
            payload = build_start_payload(
                topic=short_topic,
                defaults=current_defaults,
                overrides=effective_overrides,
                key_points=source_kps,
                source_job_id=job_id,
            )
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        status_code, resp_payload = _post_loopback_webhook(
            srv.create_webhook_url,
            payload,
            timeout=30.0,
            webhook_token=srv.webhook_token,
        )
        if status_code < 200 or status_code >= 300:
            err = str(resp_payload.get("error") or resp_payload.get("message") or "n8n_create_failed")
            self._send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": err[:200]})
            return
        short_job_id = str(resp_payload.get("job_id") or "").strip()
        if short_job_id and JOB_ID_RE.fullmatch(short_job_id) is None:
            short_job_id = ""
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "source_job_id": job_id,
                "job_id": short_job_id,
                "aspect_ratio": "9:16",
                "status": str(resp_payload.get("status") or "queued"),
                "preview_url": f"{srv.public_url}/jobs/{short_job_id}" if short_job_id else srv.public_url,
            },
        )

    def _handle_job_retry(self, job_id: str, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        mode = str(body.get("mode") or "resume").strip().lower()
        if mode not in {"resume", "regenerate"}:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_retry_mode"})
            return
        try:
            detail = srv.job_reader.get_job(job_id)
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        if mode == "resume":
            if detail.get("status") != "failed":
                self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "only_failed_jobs_can_be_retried"})
                return
            status_code, resp_payload = _post_factory_json(
                f"{srv.video_factory_url}/jobs/{job_id}/requeue",
                {},
                bridge_token=srv.bridge_token,
                timeout=30.0,
            )
            if status_code < 200 or status_code >= 300:
                err = str(resp_payload.get("detail") or resp_payload.get("error") or "requeue_failed")
                log_job_event(
                    None,
                    job_id,
                    "studio_retry_failed",
                    level="ERROR",
                    stage="studio",
                    message=f"mode=resume http={status_code} {err}",
                    service="video-factory-studio",
                )
                http_err = HTTPStatus(status_code) if 400 <= status_code < 500 else HTTPStatus.BAD_GATEWAY
                self._send_json(http_err, {"ok": False, "error": redact_log_text(err, max_chars=240)})
                return
            log_job_event(
                None,
                job_id,
                "studio_retry_queued",
                level="INFO",
                stage="studio",
                message="Requeued failed job from Studio UI (mode=resume)",
                service="video-factory-studio",
            )
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "mode": "resume",
                    "job_id": job_id,
                    "status": str(resp_payload.get("status") or "queued"),
                    "requeued_at": resp_payload.get("requeued_at"),
                    "preview_url": f"{srv.public_url}/jobs/{job_id}",
                },
            )
            return

        # mode == "regenerate": start a brand-new job with the same original brief/settings via n8n webhook.
        source_req: dict[str, Any] = {}
        try:
            job_dir = srv.job_reader.safe_job_dir(job_id)
            req_file = srv.job_reader.safe_job_file(job_dir, "request.json")
            if req_file:
                source_req = srv.job_reader._read_optional_json(req_file)
        except RequestValidationError:
            pass

        regen_topic = str(source_req.get("topic") or detail.get("topic") or "").strip()
        if not regen_topic:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "topic_required"})
            return

        source_kps = source_req.get("key_points") if isinstance(source_req.get("key_points"), list) else None
        regen_ar = "9:16" if str(source_req.get("aspect_ratio") or detail.get("aspect_ratio") or "").strip().lower() == "9:16" else "16:9"
        raw_overrides: dict[str, Any] = {"aspect_ratio": regen_ar}
        for key in (
            "audience",
            "tone",
            "presenter",
            "tts_provider",
            "tts_voice",
            "tts_speed",
            "spine_template",
            "visual_focus",
            "theme_palette",
            "frame_color",
            "thumbnail_mode",
            "motion_mode",
            "three_d_mode",
            "diagram_engine",
            "script_model",
            "reasoning_effort",
            "captions_enabled",
            "background_music",
            "draft",
            "call_to_action",
            "description_footer",
        ):
            val = source_req.get(key)
            if val is None or val == "":
                continue
            try:
                raw_overrides[key] = validate_default_value(key, val, aspect_ratio=regen_ar)
            except RequestValidationError:
                continue
        raw_dur_sec = source_req.get("target_duration_seconds")
        if not (isinstance(raw_dur_sec, int) and raw_dur_sec > 0):
            raw_dur_min = source_req.get("duration_minutes")
            if isinstance(raw_dur_min, int) and raw_dur_min > 0:
                raw_dur_sec = raw_dur_min * 60
        if isinstance(raw_dur_sec, int) and raw_dur_sec > 0:
            try:
                raw_overrides["target_duration_seconds"] = validate_default_value(
                    "target_duration_seconds", raw_dur_sec, aspect_ratio=regen_ar
                )
            except RequestValidationError:
                pass
        if isinstance(source_req.get("research_enabled"), bool):
            if not source_req["research_enabled"]:
                raw_overrides["research_mode"] = "off"
            else:
                rec = source_req.get("research_recency_days")
                raw_overrides["research_mode"] = f"on_{rec}d" if rec in {7, 30, 90} else "on_all"

        src_parent = str(source_req.get("source_job_id") or detail.get("source_job_id") or "").strip()
        if src_parent and JOB_ID_RE.fullmatch(src_parent) is None:
            src_parent = ""

        try:
            current_defaults = srv.defaults_store.load()["defaults"]
            payload = build_start_payload(
                topic=regen_topic,
                defaults=current_defaults,
                overrides=raw_overrides,
                key_points=source_kps,
                source_job_id=src_parent,
            )
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        status_code, resp_payload = _post_loopback_webhook(
            srv.create_webhook_url,
            payload,
            timeout=30.0,
            webhook_token=srv.webhook_token,
        )
        if status_code < 200 or status_code >= 300:
            err = str(resp_payload.get("error") or resp_payload.get("message") or "n8n_create_failed")
            log_job_event(
                None,
                job_id,
                "studio_regenerate_failed",
                level="ERROR",
                stage="studio",
                message=f"mode=regenerate http={status_code} {err}",
                service="video-factory-studio",
            )
            self._send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": redact_log_text(err, max_chars=200)})
            return
        new_job_id = str(resp_payload.get("job_id") or "").strip()
        if new_job_id and JOB_ID_RE.fullmatch(new_job_id) is None:
            new_job_id = ""
        log_job_event(
            None,
            new_job_id or job_id,
            "studio_regenerate_queued",
            level="INFO",
            stage="studio",
            message=f"Queued fresh regeneration from {job_id} -> {new_job_id or 'pending'}",
            service="video-factory-studio",
        )
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "mode": "regenerate",
                "previous_job_id": job_id,
                "job_id": new_job_id,
                "status": str(resp_payload.get("status") or "queued"),
                "preview_url": f"{srv.public_url}/jobs/{new_job_id}" if new_job_id else srv.public_url,
            },
        )

    def _handle_internal_notify_telegram(self, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        try:
            text_html, preview_url = _build_telegram_caption(
                body,
                job_reader=srv.job_reader,
                public_url=srv.public_url,
            )
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        thumb_path: Path | None = None
        event_name = str(body.get("event") or "completed").strip().lower()
        job_id = str(body.get("job_id") or "").strip()
        if event_name == "completed" and job_id:
            try:
                job_dir = srv.job_reader.safe_job_dir(job_id)
                thumb_path = srv.job_reader.safe_job_file(job_dir, "thumbnail.png")
            except RequestValidationError:
                thumb_path = None

        result = send_telegram_notification(
            bot_token=srv.telegram_bot_token,
            chat_id=srv.telegram_chat_id,
            text_html=text_html,
            preview_url=preview_url,
            thumbnail_path=thumb_path,
            button_text=(
                "Review Topics in Studio"
                if event_name == "topic_digest"
                else ("Review Style Playbook in Studio" if event_name == "style_digest" else "Open Tailnet Preview")
            ),
        )
        self._send_json(HTTPStatus.OK, result)

    def _handle_style_scout(self, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        scout_payload: dict[str, Any] = {}
        for int_key, low, high in (
            ("max_quota_units", 1, 600),
            ("min_views", 100, 10_000_000),
            ("max_outliers", 1, 25),
        ):
            if int_key in body and body[int_key] is not None:
                val = body[int_key]
                if isinstance(val, bool) or type(val) is not int or not low <= val <= high:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"invalid_{int_key}"})
                    return
                scout_payload[int_key] = val
        for key in ("allow_search", "use_llm", "dry_run", "auto_activate"):
            if key in body and body[key] is not None:
                if type(body[key]) is not bool:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"invalid_{key}"})
                    return
                scout_payload[key] = body[key]
        status_code, resp_payload = _post_factory_json(
            f"{srv.video_factory_url}/style/scout",
            scout_payload,
            bridge_token=srv.bridge_token,
            timeout=180.0,
        )
        self._send_json(status_code, resp_payload)

    def _handle_style_pattern_action(self, pattern_id: str, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        action = str(body.get("action") or "").strip().lower()
        try:
            updated = apply_style_pattern_action(_style_db_path(srv), pattern_id, action=action)
        except StyleScoutError as exc:
            status = HTTPStatus.NOT_FOUND if str(exc) == "pattern_not_found" else HTTPStatus.BAD_REQUEST
            self._send_json(status, {"ok": False, "error": str(exc)})
            return
        except (OSError, sqlite3.Error):
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "style_store_unavailable"})
            return
        self._send_json(HTTPStatus.OK, {"ok": True, "pattern": updated})

    def _handle_style_settings(self, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        try:
            updated = update_style_playbook_settings(
                _style_db_path(srv),
                guidance_enabled=body.get("guidance_enabled"),
                auto_activate_enabled=body.get("auto_activate_enabled"),
                auto_activate_threshold=body.get("auto_activate_threshold"),
                auto_activate_min_samples=body.get("auto_activate_min_samples"),
            )
        except StyleScoutError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return
        except (OSError, sqlite3.Error):
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "style_store_unavailable"})
            return
        self._send_json(HTTPStatus.OK, {"ok": True, "settings": updated})

    def _handle_style_watchlist(self, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        try:
            res = manage_watchlist_channel(
                _style_db_path(srv),
                action=str(body.get("action") or ""),
                identifier=str(body.get("identifier") or ""),
                name=str(body.get("name") or ""),
                category_focus=str(body.get("category_focus") or "model_release"),
                enabled=body.get("enabled"),
            )
        except StyleScoutError as exc:
            status = HTTPStatus.NOT_FOUND if str(exc) == "watchlist_channel_not_found" else HTTPStatus.BAD_REQUEST
            self._send_json(status, {"ok": False, "error": str(exc)})
            return
        except (OSError, sqlite3.Error):
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "style_store_unavailable"})
            return
        self._send_json(HTTPStatus.OK, res)

    def _handle_topics_scout(self, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        scout_payload: dict[str, Any] = {}
        if "max_candidates" in body and body["max_candidates"] is not None:
            val = body["max_candidates"]
            if isinstance(val, bool) or type(val) is not int or not 1 <= val <= 10:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_max_candidates"})
                return
            scout_payload["max_candidates"] = val
        for key in ("use_tavily", "use_llm", "dry_run"):
            if key in body and body[key] is not None:
                if type(body[key]) is not bool:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"invalid_{key}"})
                    return
                scout_payload[key] = body[key]
        status_code, resp_payload = _post_factory_json(
            f"{srv.video_factory_url}/topics/scout",
            scout_payload,
            bridge_token=srv.bridge_token,
            timeout=180.0,
        )
        self._send_json(status_code, resp_payload)

    def _handle_topic_generate(self, topic_id: str, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        raw_aspect = body.get("aspect_ratio")
        if raw_aspect is None or raw_aspect == "":
            requested_aspect_ratio = "16:9"
        elif isinstance(raw_aspect, str) and raw_aspect.strip().lower() in {"16:9", "9:16"}:
            requested_aspect_ratio = raw_aspect.strip().lower()
        else:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_aspect_ratio"})
            return

        raw_regenerate = body.get("regenerate")
        if raw_regenerate is None:
            regenerate = False
        elif type(raw_regenerate) is bool:
            regenerate = raw_regenerate
        else:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_regenerate"})
            return

        db_path = _topic_db_path(srv)
        try:
            topic = get_topic(db_path, topic_id)
        except TopicScoutError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return
        except (OSError, sqlite3.Error):
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "topic_store_unavailable"})
            return
        if topic is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "topic_not_found"})
            return

        previous_job_id = ""
        if requested_aspect_ratio == "9:16":
            previous_job_id = str(topic.get("short_job_id") or "").strip()
            if previous_job_id:
                short_status = ""
                try:
                    short_detail = srv.job_reader.get_job(previous_job_id)
                    short_status = str(short_detail.get("status") or "").strip().lower()
                except RequestValidationError:
                    short_status = ""
                if short_status != "failed":
                    if not regenerate:
                        self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "topic_short_already_covered"})
                        return
                    if short_status != "completed":
                        self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "topic_short_in_progress"})
                        return
        elif topic["status"] in {"queued", "rendered"}:
            previous_job_id = str(topic.get("job_id") or "").strip()
            live_status = ""
            if previous_job_id:
                try:
                    live_detail = srv.job_reader.get_job(previous_job_id)
                    live_status = str(live_detail.get("status") or "").strip().lower()
                except RequestValidationError:
                    live_status = ""
            if live_status != "failed":
                if not regenerate:
                    self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "topic_already_covered"})
                    return
                if live_status in {"queued", "running", "processing"} or (topic["status"] == "queued" and live_status != "completed"):
                    self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "topic_job_in_progress"})
                    return
        try:
            effective_overrides = dict(_resolve_audience_overrides(body.get("overrides"), body.get("audience_preset")) or {})
            current_defaults = srv.defaults_store.load()["defaults"]
            if requested_aspect_ratio == "9:16":
                preset_key = str(body.get("audience_preset") or "").strip().lower()
                if "audience" not in effective_overrides and preset_key not in {"builders", "deep_tech"}:
                    effective_overrides["audience"] = AUDIENCE_PRESET_MAP["general_public"]["audience"]
                effective_overrides.setdefault("captions_enabled", True)
            effective_overrides["aspect_ratio"] = requested_aspect_ratio
            resolved_audience = str(
                effective_overrides.get("audience")
                if "audience" in effective_overrides
                else current_defaults.get("audience", "") or ""
            )
            use_public_angle = _is_public_audience_selection(body.get("audience_preset"), resolved_audience)
            if requested_aspect_ratio == "9:16" and str(body.get("audience_preset") or "").strip().lower() not in {"builders", "deep_tech"}:
                use_public_angle = True
            chosen_topic = (
                (topic.get("public_suggested_topic") or topic["suggested_topic"])
                if use_public_angle
                else topic["suggested_topic"]
            )
            chosen_key_points = (
                (topic.get("public_key_points") or topic.get("key_points"))
                if use_public_angle
                else topic.get("key_points")
            )
            payload = build_start_payload(
                topic=chosen_topic,
                defaults=current_defaults,
                overrides=effective_overrides,
                key_points=chosen_key_points,
            )
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        expected_job_id = previous_job_id if requested_aspect_ratio == "9:16" else str(topic.get("job_id") or "").strip()
        slot = self._take_topic_generation_slot(db_path, topic_id, requested_aspect_ratio, topic["status"], expected_job_id)
        if slot is None:
            return
        request_key = slot["request_key"]
        job_id = str(slot.get("resumed_job_id") or "")
        resp_status = "queued"
        if not job_id:
            status_code, resp_payload = _post_loopback_webhook(
                srv.create_webhook_url,
                {**payload, "idempotency_key": request_key},
                timeout=45.0,
                webhook_token=srv.webhook_token,
            )
            job_id = str(resp_payload.get("job_id") or "").strip() if 200 <= status_code < 300 else ""
            if JOB_ID_RE.fullmatch(job_id) is None:
                job_id = ""
            if not job_id:
                err = str(resp_payload.get("error") or resp_payload.get("message") or "n8n_create_failed")[:200]
                # 4xx and refused connections are definite: n8n started nothing.
                definite = 400 <= status_code < 500 or err == "n8n_webhook_refused"
                try:
                    if definite:
                        release_topic_generation(db_path, topic_id, requested_aspect_ratio, request_key)
                    else:
                        set_topic_generation_state(db_path, topic_id, requested_aspect_ratio, request_key, state="uncertain")
                except (TopicScoutError, OSError, sqlite3.Error) as exc:
                    print(f"studio: topic {topic_id} start slot update failed: {type(exc).__name__}", file=sys.stderr, flush=True)
                if definite:
                    self._send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": err})
                else:
                    self._send_json(HTTPStatus.GATEWAY_TIMEOUT, {
                        "ok": False,
                        "error": "n8n_start_unconfirmed",
                        "detail": "n8n did not confirm the start. Click Generate again in a minute; Studio will find the job if it was created instead of starting another.",
                    })
                return
            resp_status = str(resp_payload.get("status") or "queued")
        ledger_updated = True
        try:
            complete_topic_generation(db_path, topic_id, requested_aspect_ratio, request_key, job_id=job_id)
        except (TopicScoutError, OSError, sqlite3.Error) as exc:
            ledger_updated = False
            try:
                set_topic_generation_state(db_path, topic_id, requested_aspect_ratio, request_key, state="uncertain", job_id=job_id)
            except (TopicScoutError, OSError, sqlite3.Error):
                pass
            log_job_event(
                None,
                job_id,
                "studio_topic_ledger_update_failed",
                level="WARNING",
                stage="studio",
                message=f"Job {job_id} started from topic {topic_id} but the topic ledger was not updated: {type(exc).__name__}",
                service="video-factory-studio",
            )
        if regenerate:
            log_job_event(
                None,
                job_id or previous_job_id,
                "studio_topic_regenerate_queued",
                level="INFO",
                stage="studio",
                message=f"Queued fresh {requested_aspect_ratio} regeneration from topic {topic_id} (previous={previous_job_id or 'none'}) -> {job_id}",
                service="video-factory-studio",
            )
        resp_body: dict[str, Any] = {
            "ok": True,
            "topic_id": topic_id,
            "job_id": job_id,
            "aspect_ratio": requested_aspect_ratio,
            "angle_mode": "public" if use_public_angle else "technical",
            "regenerated": regenerate,
            "status": resp_status,
            "preview_url": f"{srv.public_url}/jobs/{job_id}",
        }
        if slot.get("resumed_job_id"):
            resp_body["resumed"] = True
        if not ledger_updated:
            resp_body["ledger_updated"] = False
        if regenerate and previous_job_id:
            resp_body["previous_job_id"] = previous_job_id
        self._send_json(HTTPStatus.OK, resp_body)

    def _take_topic_generation_slot(
        self, db_path: Path, topic_id: str, aspect_ratio: str, expected_status: str, expected_job_id: str
    ) -> dict[str, Any] | None:
        """Return the start slot for this topic/format, or send the reason it is busy and return None.

        A slot left by an earlier unconfirmed start is resolved by its request
        key: if the factory recorded a job for that key, the job is adopted;
        if nothing was recorded long after the attempt, the slot is released.
        """
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        for _ in range(2):
            try:
                reserved, row = reserve_topic_generation(
                    db_path, topic_id, aspect_ratio, expected_status=expected_status, expected_job_id=expected_job_id
                )
            except TopicScoutError as exc:
                code = HTTPStatus.CONFLICT if str(exc) == "topic_changed" else HTTPStatus.BAD_REQUEST
                self._send_json(code, {"ok": False, "error": str(exc)})
                return None
            except (OSError, sqlite3.Error):
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "topic_store_unavailable"})
                return None
            if reserved:
                return row
            if row["state"] == "pending" and row["age_seconds"] < TOPIC_START_PENDING_STALE_SECONDS:
                self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "topic_job_in_progress"})
                return None
            job_id = str(row.get("job_id") or "")
            if not job_id:
                try:
                    record = lookup_submission(srv.job_reader.data_root, row["request_key"])
                except (StateError, OSError, ValueError):
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "job_store_unavailable"})
                    return None
                job_id = str((record or {}).get("job_id") or "")
            if JOB_ID_RE.fullmatch(job_id):
                return {**row, "resumed_job_id": job_id}
            if row["age_seconds"] < TOPIC_START_SETTLE_SECONDS:
                self._send_json(HTTPStatus.CONFLICT, {
                    "ok": False,
                    "error": "topic_start_unconfirmed",
                    "detail": "The last start for this topic is still unconfirmed. Try again in a few minutes.",
                })
                return None
            try:
                release_topic_generation(db_path, topic_id, aspect_ratio, row["request_key"])
            except (TopicScoutError, OSError, sqlite3.Error):
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "topic_store_unavailable"})
                return None
        self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": "topic_job_in_progress"})
        return None

    def _handle_topic_action(self, topic_id: str, body: dict[str, Any]) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        action = str(body.get("action") or "").strip().lower()
        days = body.get("days")
        try:
            updated = apply_topic_action(
                _topic_db_path(srv),
                topic_id,
                action=action,
                days=days,
            )
        except TopicScoutError as exc:
            code = HTTPStatus.NOT_FOUND if str(exc) == "topic_not_found" else HTTPStatus.BAD_REQUEST
            self._send_json(code, {"ok": False, "error": str(exc)})
            return
        except (OSError, sqlite3.Error):
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "topic_store_unavailable"})
            return
        self._send_json(HTTPStatus.OK, {"ok": True, "topic": updated})

    def _handle_telegram_test(self) -> None:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        if not srv.telegram_bot_token or not srv.telegram_chat_id:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "sent": False, "error": "telegram_not_configured"})
            return
        text_html = (
            "<b>Video Factory Studio Telegram test OK</b>\n"
            f'<a href="{html.escape(srv.public_url, quote=True)}">Open Video Factory Studio</a>'
        )
        result = send_telegram_notification(
            bot_token=srv.telegram_bot_token,
            chat_id=srv.telegram_chat_id,
            text_html=text_html,
            preview_url=srv.public_url,
            button_text="Open Video Factory Studio",
        )
        self._send_json(HTTPStatus.OK if result.get("sent") else HTTPStatus.BAD_GATEWAY, result)

    def do_PUT(self) -> None:
        path = urlsplit(self.path).path
        if path != "/api/defaults":
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not_found"})
            return
        if not self._require_ui_or_token():
            return
        if not self._require_csrf():
            return
        try:
            body = self._read_json_body()
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return
        self._handle_defaults_update(body)

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path == "/internal/notify/telegram":
            if not self._require_bridge_token():
                return
            try:
                body = self._read_json_body()
            except RequestValidationError as exc:
                self._send_json(exc.status, {"ok": False, "error": exc.reason})
                return
            self._handle_internal_notify_telegram(body)
            return

        if not self._require_ui_or_token():
            return
        if not self._require_csrf():
            return

        allow_empty = path in {"/api/defaults/reset", "/api/telegram/test", "/api/topics/scout", "/api/style/scout"} or bool(
            re.fullmatch(r"/api/topics/topic_[0-9a-f]{12}/generate", path)
            or re.fullmatch(r"/api/jobs/job_[0-9a-f]{8}/(short|retry)", path)
        )
        try:
            body = self._read_json_body(allow_empty=allow_empty)
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        if path == "/api/style/scout":
            self._handle_style_scout(body)
            return
        style_pat_match = re.fullmatch(r"/api/style/patterns/(pat_[0-9a-f]{12})/action", path)
        if style_pat_match:
            self._handle_style_pattern_action(style_pat_match.group(1), body)
            return
        if path.startswith("/api/style/patterns/") and path.endswith("/action"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_pattern_id"})
            return
        if path == "/api/style/settings":
            self._handle_style_settings(body)
            return
        if path == "/api/style/watchlist":
            self._handle_style_watchlist(body)
            return

        if path == "/api/topics/scout":
            self._handle_topics_scout(body)
            return
        topic_gen_match = re.fullmatch(r"/api/topics/(topic_[0-9a-f]{12})/generate", path)
        if topic_gen_match:
            self._handle_topic_generate(topic_gen_match.group(1), body)
            return
        topic_action_match = re.fullmatch(r"/api/topics/(topic_[0-9a-f]{12})/action", path)
        if topic_action_match:
            self._handle_topic_action(topic_action_match.group(1), body)
            return
        if path.startswith("/api/topics/") and (path.endswith("/generate") or path.endswith("/action")):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_topic_id"})
            return

        if path == "/api/defaults":
            self._handle_defaults_update(body)
            return
        if path == "/api/defaults/reset":
            srv: StudioHTTPServer = self.server  # type: ignore[assignment]
            record = srv.defaults_store.reset()
            self._send_json(HTTPStatus.OK, {"ok": True, **record})
            return
        if path == "/api/lessons":
            srv: StudioHTTPServer = self.server  # type: ignore[assignment]
            db_path = Path(os.environ.get("VIDEO_FACTORY_LESSON_MEMORY_PATH") or (srv.job_reader.data_root / "_memory" / "lessons.sqlite"))
            try:
                lesson = record_operator_lesson(
                    db_path,
                    anomaly_code=str(body.get("anomaly_code") or ""),
                    rule_text=body.get("rule_text"),
                    request_category=str(body.get("request_category") or "*"),
                    scene_type=str(body.get("scene_type") or "*"),
                    job_id=str(body.get("job_id") or "operator"),
                )
            except LessonMemoryError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            except (OSError, sqlite3.Error):
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "lesson_store_unavailable"})
                return
            self._send_json(HTTPStatus.CREATED, {"ok": True, "lesson": lesson})
            return
        if path in {"/api/jobs/start", "/api/jobs/plan"}:
            self._handle_job_start(body, preview=path == "/api/jobs/plan")
            return
        if path == "/api/telegram/test":
            self._handle_telegram_test()
            return

        upload_match = re.fullmatch(r"/api/jobs/(job_[0-9a-f]{8})/upload", path)
        if upload_match:
            self._handle_job_upload(upload_match.group(1), body)
            return
        if path.startswith("/api/jobs/") and path.endswith("/upload"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_job_id"})
            return

        thumb_regen_match = re.fullmatch(r"/api/jobs/(job_[0-9a-f]{8})/thumbnail/regenerate", path)
        if thumb_regen_match:
            self._handle_job_thumbnail_regenerate(thumb_regen_match.group(1), body)
            return
        if path.startswith("/api/jobs/") and path.endswith("/thumbnail/regenerate"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_job_id"})
            return

        short_match = re.fullmatch(r"/api/jobs/(job_[0-9a-f]{8})/short", path)
        if short_match:
            self._handle_job_create_short(short_match.group(1), body)
            return
        if path.startswith("/api/jobs/") and path.endswith("/short"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_job_id"})
            return

        retry_match = re.fullmatch(r"/api/jobs/(job_[0-9a-f]{8})/retry", path)
        if retry_match:
            self._handle_job_retry(retry_match.group(1), body)
            return
        if path.startswith("/api/jobs/") and path.endswith("/retry"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_job_id"})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not_found"})


def create_server(
    host: str,
    port: int,
    *,
    defaults_store: DefaultsStore,
    job_reader: JobReader,
    bridge_token: str,
    allow_insecure: bool = False,
    ui_enabled: bool = False,
    public_url: str = DEFAULT_PUBLIC_URL,
    kokoro_url: str = DEFAULT_KOKORO_URL,
    kokoro_gallery_url: str = DEFAULT_KOKORO_GALLERY_URL,
    video_factory_url: str = DEFAULT_VIDEO_FACTORY_URL,
    create_webhook_url: str = DEFAULT_CREATE_WEBHOOK_URL,
    upload_webhook_url: str = DEFAULT_UPLOAD_WEBHOOK_URL,
    telegram_bot_token: str = "",
    telegram_chat_id: str = "",
    webhook_token: str = "",
    proxy_secret: str = "",
) -> StudioHTTPServer:
    """Create a configured Video Factory Studio HTTP server instance."""
    return StudioHTTPServer(
        (host, port),
        StudioHandler,
        defaults_store=defaults_store,
        job_reader=job_reader,
        bridge_token=bridge_token,
        allow_insecure=allow_insecure,
        ui_enabled=ui_enabled,
        public_url=public_url,
        kokoro_url=kokoro_url,
        kokoro_gallery_url=kokoro_gallery_url,
        video_factory_url=video_factory_url,
        create_webhook_url=create_webhook_url,
        upload_webhook_url=upload_webhook_url,
        telegram_bot_token=telegram_bot_token,
        telegram_chat_id=telegram_chat_id,
        webhook_token=webhook_token,
        proxy_secret=proxy_secret,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("STUDIO_HOST", DEFAULT_HOST))
    parser.add_argument("--port", type=int, default=int(os.environ.get("STUDIO_PORT", str(DEFAULT_PORT))))
    parser.add_argument("--defaults-path", default=os.environ.get("STUDIO_DEFAULTS_PATH", DEFAULT_DEFAULTS_PATH))
    parser.add_argument("--data-root", default=os.environ.get("VIDEO_FACTORY_DATA_ROOT", DEFAULT_DATA_ROOT))
    parser.add_argument("--public-url", default=os.environ.get("STUDIO_PUBLIC_URL", DEFAULT_PUBLIC_URL))
    parser.add_argument("--create-webhook-url", default=os.environ.get("STUDIO_N8N_CREATE_WEBHOOK_URL", DEFAULT_CREATE_WEBHOOK_URL))
    parser.add_argument("--upload-webhook-url", default=os.environ.get("STUDIO_N8N_UPLOAD_WEBHOOK_URL", DEFAULT_UPLOAD_WEBHOOK_URL))
    parser.add_argument("--kokoro-url", default=os.environ.get("STUDIO_KOKORO_URL", DEFAULT_KOKORO_URL))
    parser.add_argument("--kokoro-gallery-url", default=os.environ.get("STUDIO_KOKORO_GALLERY_URL", DEFAULT_KOKORO_GALLERY_URL))
    parser.add_argument("--video-factory-url", default=os.environ.get("STUDIO_VIDEO_FACTORY_URL", DEFAULT_VIDEO_FACTORY_URL))
    args = parser.parse_args(argv)

    bridge_token = os.environ.get("N8N_BRIDGE_TOKEN", "").strip()
    allow_insecure = _truthy(os.environ.get("STUDIO_ALLOW_INSECURE"))
    ui_enabled = _truthy(os.environ.get("STUDIO_UI_ENABLED"))
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat_id = (os.environ.get("TELEGRAM_CHAT_ID") or os.environ.get("ZEROCLAW_TELEGRAM_CHAT_ID") or "").strip()
    webhook_token = os.environ.get("STUDIO_WEBHOOK_TOKEN", "").strip()
    proxy_secret = os.environ.get("STUDIO_PROXY_SECRET", "").strip()
    if ui_enabled and not proxy_secret:
        print(
            "video-factory-studio: warning: STUDIO_UI_ENABLED without STUDIO_PROXY_SECRET; "
            "any local process can use the Studio API",
            file=sys.stderr,
            flush=True,
        )

    store = DefaultsStore(args.defaults_path)
    reader = JobReader(args.data_root, public_url=args.public_url)
    server = create_server(
        args.host,
        args.port,
        defaults_store=store,
        job_reader=reader,
        bridge_token=bridge_token,
        allow_insecure=allow_insecure,
        ui_enabled=ui_enabled,
        public_url=args.public_url,
        kokoro_url=args.kokoro_url,
        kokoro_gallery_url=args.kokoro_gallery_url,
        video_factory_url=args.video_factory_url,
        create_webhook_url=args.create_webhook_url,
        upload_webhook_url=args.upload_webhook_url,
        telegram_bot_token=tg_token,
        telegram_chat_id=tg_chat_id,
        webhook_token=webhook_token,
        proxy_secret=proxy_secret,
    )
    print(
        f"video-factory-studio ready on http://{args.host}:{args.port} "
        f"(ui={'on' if ui_enabled else 'off'}, telegram={'on' if (tg_token and tg_chat_id) else 'off'})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
