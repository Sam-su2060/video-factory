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
    read_job_events,
    read_json,
    redact_log_text,
    utc_now,
)
from video_factory.stages.lesson_memory import LessonMemoryError, list_lessons, record_operator_lesson
from video_factory.stages.topic_scout import (
    TOPIC_ID_RE,
    TopicScoutError,
    apply_topic_action,
    get_topic,
    list_topics,
    mark_topic_queued,
    mark_topic_short_queued,
    record_manual_job_topic,
)
from video_factory.stages.youtube_style_scout import (
    PATTERN_ID_RE,
    StyleScoutError,
    apply_pattern_action as apply_style_pattern_action,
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
    "remotion_data",
    "metric_contrast",
    "blueprint_schematic",
    "editorial_poster",
    "ai_hybrid",
    "bold_banner",
    "split_vs",
    "remotion_template",
    "auto",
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
    "target_duration_seconds": 60,
    "tts_voice": "am_liam",
    "tts_speed": 1.1,
    "tts_provider": "",
    "spine_template": "",
    "visual_focus": "",
    "theme_palette": "",
    "frame_color": "theme",
    "script_model": "google/gemini-3.8-flash",
    "reasoning_effort": "low",
    "research_mode": "auto",
    "motion_mode": "auto",
    "three_d_mode": "auto",
    "diagram_engine": "auto",
    "thumbnail_mode": "remotion_data",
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
            normalized = "remotion_data"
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


def validate_defaults_patch(patch: Any) -> dict[str, Any]:
    """Validate a partial or full defaults dictionary."""
    if not isinstance(patch, dict):
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "defaults_must_be_object")
    patch_ar = "16:9"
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
                    merged[key] = validate_default_value(key, val)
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
        validated = validate_defaults_patch(patch)
        with self._lock():
            current = self.load()["defaults"]
            merged = {**current, **validated}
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

    validated_overrides = validate_defaults_patch(overrides) if overrides is not None else {}
    effective = {**defaults, **validated_overrides}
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
        render_drawio_diagrams = bool(effective.get("render_drawio_diagrams", False))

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
        "thumbnail_mode": str(effective.get("thumbnail_mode", "remotion_data")).strip().lower() or "remotion_data",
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
        yt_file = self.safe_job_file(job_dir, "output_youtube.mp4") if status_val == "completed" and not expired else None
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
                summary["decision_plan"] = {
                    "source": str(decision_data.get("source") or "deterministic"),
                    "request_category": str(decision_data.get("request_category") or ""),
                    "entities": [str(e) for e in (decision_data.get("entities") or [])[:5]],
                    "effective_research_enabled": bool(decision_data.get("effective_research_enabled")),
                    "effective_visual_focus": str(decision_data.get("effective_visual_focus") or ""),
                    "effective_motion_enabled": decision_data.get("effective_motion_enabled"),
                    "effective_three_pilot_enabled": bool(decision_data.get("effective_three_pilot_enabled")),
                    "effective_diagram_engine": str(decision_data.get("effective_diagram_engine") or ""),
                    "rationale": decision_data.get("rationale") if isinstance(decision_data.get("rationale"), dict) else {},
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
                target = self.safe_job_file(job_dir, "output_youtube.mp4")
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
    if job_id:
        try:
            detail = job_reader.get_job(job_id)
            title = str(detail.get("seo", {}).get("youtube_title") or detail.get("topic") or "").strip()
        except RequestValidationError:
            title = ""

    if event == "failed":
        stage = str(payload.get("stage") or "unknown").strip() or "unknown"
        outcome = str(payload.get("outcome") or "failed").strip() or "failed"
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

    lines = ["<b>Video Ready for Tailnet Preview</b>"]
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
    lines.append(f'<a href="{html.escape(preview_url, quote=True)}">Open Tailnet Preview</a>')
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

STUDIO_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Video Factory Studio</title>
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="apple-touch-icon" href="/favicon.svg">
<meta name="theme-color" content="#050a18">
<style>
  :root {
    --bg: #050a18;
    --panel: rgba(11, 20, 40, 0.94);
    --card: rgba(15, 23, 42, 0.95);
    --border: rgba(56, 189, 248, 0.25);
    --text: #f8fafc;
    --muted: #94a3b8;
    --cyan: #38bdf8;
    --emerald: #34d399;
    --amber: #f59e0b;
    --rose: #fb7185;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: radial-gradient(circle at 18% 10%, #0f1f3d 0%, var(--bg) 60%);
    color: var(--text);
    min-height: 100vh;
  }
  .wrap { max-width: 1280px; margin: 0 auto; padding: 24px 18px 64px; display: grid; gap: 18px; }
  .header, .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 18px;
    padding: 18px 22px;
    box-shadow: 0 20px 50px rgba(0, 0, 0, 0.42);
  }
  .header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 14px; }
  .title { margin: 0; font-size: 24px; font-weight: 800; letter-spacing: -0.02em; }
  .subtitle { color: var(--muted); font-size: 13px; margin-top: 4px; }
  .badges { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .badge {
    padding: 6px 12px; border-radius: 999px; font-size: 12px; font-weight: 700;
    background: rgba(56, 189, 248, 0.14); border: 1px solid rgba(56, 189, 248, 0.4); color: #7dd3fc;
    text-decoration: none;
  }
  .badge.ok { background: rgba(52, 211, 153, 0.16); border-color: rgba(52, 211, 153, 0.45); color: #6ee7b7; }
  .badge.warn { background: rgba(245, 158, 11, 0.16); border-color: rgba(245, 158, 11, 0.45); color: #fcd34d; }
  .badge.err { background: rgba(251, 113, 133, 0.16); border-color: rgba(251, 113, 133, 0.45); color: #fda4af; }
  .badge.short { background: rgba(168, 85, 247, 0.20); border-color: rgba(192, 132, 252, 0.55); color: #e9d5ff; }
  .layout { display: grid; grid-template-columns: 1.05fr 1.25fr; gap: 18px; align-items: start; }
  @media (max-width: 980px) { .layout { grid-template-columns: 1fr; } }
  .section-title { margin: 0 0 12px; font-size: 17px; font-weight: 700; }
  label { display: block; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); margin-bottom: 6px; }
  input[type="text"], textarea, select {
    width: 100%; background: #060d1f; color: var(--text);
    border: 1px solid rgba(148, 163, 184, 0.28); border-radius: 10px;
    padding: 9px 12px; font-size: 14px; font-family: inherit;
  }
  textarea { min-height: 76px; resize: vertical; }
  .row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
  .grid-2 { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 12px; }
  .btn {
    cursor: pointer; border: 1px solid rgba(56, 189, 248, 0.5); border-radius: 10px;
    background: rgba(56, 189, 248, 0.18); color: #e0f2fe; font-weight: 700; font-size: 13px;
    padding: 9px 15px; text-decoration: none; display: inline-flex; align-items: center; gap: 6px;
  }
  .btn:hover { background: rgba(56, 189, 248, 0.3); }
  .btn.primary { background: linear-gradient(135deg, #0284c7, #2563eb); border-color: #38bdf8; color: #fff; }
  .btn.good { background: rgba(16, 185, 129, 0.2); border-color: rgba(52, 211, 153, 0.55); color: #a7f3d0; }
  .btn.secondary { background: rgba(30, 41, 59, 0.78); border-color: rgba(148, 163, 184, 0.32); color: #cbd5e1; }
  .btn:disabled { opacity: 0.5; cursor: not-allowed; }
  .pills { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 14px; }
  .pill {
    font-size: 12px; padding: 4px 10px; border-radius: 999px;
    background: rgba(15, 23, 42, 0.9); border: 1px solid rgba(148, 163, 184, 0.25); color: #cbd5e1;
  }
  .drawer { margin-top: 14px; padding-top: 14px; border-top: 1px solid rgba(148, 163, 184, 0.18); display: grid; gap: 12px; }
  .hidden { display: none !important; }
  .check { display: flex; align-items: center; gap: 8px; font-size: 13px; color: #e2e8f0; cursor: pointer; text-transform: none; letter-spacing: 0; font-weight: 500; }
  .check input { width: auto; }
  .status-msg { font-size: 13px; color: #7dd3fc; min-height: 18px; }
  .job-list { display: grid; gap: 8px; max-height: 360px; overflow-y: auto; margin-top: 10px; }
  .job-item {
    cursor: pointer; padding: 11px 13px; border-radius: 12px;
    background: var(--card); border: 1px solid rgba(148, 163, 184, 0.2);
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
  }
  .job-item.active { border-color: var(--cyan); box-shadow: 0 0 18px rgba(56, 189, 248, 0.2); }
  .job-id { font-family: ui-monospace, monospace; font-size: 12px; color: #93c5fd; }
  .topic-list { display: grid; gap: 10px; max-height: 440px; overflow-y: auto; margin-top: 10px; }
  .topic-item {
    padding: 12px 14px; border-radius: 12px;
    background: var(--card); border: 1px solid rgba(148, 163, 184, 0.22);
    display: grid; gap: 8px;
  }
  .topic-item.covered { border-color: rgba(52, 211, 153, 0.35); }
  .topic-sources { display: flex; flex-wrap: wrap; gap: 6px; }
  .topic-source-link {
    font-size: 11px; color: #7dd3fc; text-decoration: none;
    padding: 2px 8px; border-radius: 999px;
    background: rgba(56, 189, 248, 0.12); border: 1px solid rgba(56, 189, 248, 0.3);
  }
  .topic-kps { margin: 0; padding-left: 18px; color: #cbd5e1; font-size: 12px; display: grid; gap: 2px; }
  .aud-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; }
  .aud-label { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); margin-right: 2px; }
  .aud-btn {
    cursor: pointer; border: 1px solid rgba(148, 163, 184, 0.28); border-radius: 999px;
    background: rgba(15, 23, 42, 0.85); color: #cbd5e1; font-size: 11px; font-weight: 600;
    padding: 4px 9px; line-height: 1.2;
  }
  .aud-btn:hover { border-color: rgba(56, 189, 248, 0.55); color: #f8fafc; }
  .aud-btn.active { background: rgba(56, 189, 248, 0.22); border-color: var(--cyan); color: #e0f2fe; }
  .btn.sm { padding: 6px 10px; font-size: 12px; }
  .btn.warn { background: rgba(245, 158, 11, 0.2); border-color: rgba(251, 191, 36, 0.6); color: #fef3c7; }
  .btn.warn:hover { background: rgba(245, 158, 11, 0.34); }
  .btn.short { background: rgba(139, 92, 246, 0.22); border-color: rgba(167, 139, 250, 0.58); color: #ede9fe; }
  .btn.short:hover { background: rgba(139, 92, 246, 0.36); }
  .app-brand { display: flex; align-items: center; gap: 12px; }
  .app-icon { width: 40px; height: 40px; border-radius: 11px; flex-shrink: 0; box-shadow: 0 8px 24px rgba(56, 189, 248, 0.22); }
  .error-banner {
    background: rgba(251, 113, 133, 0.12); border: 1px solid rgba(251, 113, 133, 0.45);
    border-radius: 12px; padding: 12px 14px; display: grid; gap: 10px;
  }
  .error-banner-title { font-size: 13px; font-weight: 800; color: #fda4af; }
  .error-banner-msg { font-family: ui-monospace, monospace; font-size: 12px; color: #ffe4e6; white-space: pre-wrap; word-break: break-word; }
  .log-details { background: #060d1f; border: 1px solid rgba(148, 163, 184, 0.22); border-radius: 12px; padding: 10px 12px; }
  .log-details summary { cursor: pointer; font-size: 13px; font-weight: 700; color: #cbd5e1; list-style: none; display: flex; justify-content: space-between; align-items: center; }
  .log-lines { margin-top: 10px; display: grid; gap: 5px; max-height: 260px; overflow-y: auto; font-family: ui-monospace, monospace; font-size: 11.5px; }
  .log-line { padding: 4px 7px; border-radius: 6px; background: rgba(15, 23, 42, 0.72); color: #cbd5e1; word-break: break-word; }
  .log-line.ERROR { background: rgba(251, 113, 133, 0.16); color: #fecdd3; border-left: 3px solid #fb7185; }
  .log-line.WARNING { background: rgba(245, 158, 11, 0.14); color: #fde68a; border-left: 3px solid #f59e0b; }
  .btn-ico { width: 15px; height: 15px; flex-shrink: 0; }
  video { width: 100%; border-radius: 12px; background: #000; max-height: 460px; }
  video.shorts-player { max-width: 360px; margin: 0 auto; aspect-ratio: 9 / 16; display: block; max-height: 640px; }
  .thumb { width: 100%; max-width: 340px; border-radius: 12px; border: 1px solid rgba(148, 163, 184, 0.25); }
  .seo-box { background: #060d1f; border: 1px solid rgba(148, 163, 184, 0.2); border-radius: 10px; padding: 10px 12px; font-size: 13px; white-space: pre-wrap; word-break: break-word; }
</style>
</head>
<body>
<div class="wrap">
  <div class="header">
    <div class="app-brand">
      <img class="app-icon" src="/favicon.svg" alt="Video Factory Studio icon">
      <div>
        <h1 class="title">Video Factory Studio</h1>
        <div class="subtitle" id="studio-meta">Tailnet control plane · Topic-first creation, persistent defaults, full-res preview &amp; private YouTube upload</div>
      </div>
    </div>
    <div class="badges">
      <span class="badge" id="defaults-badge">Defaults: loading</span>
      <span class="badge warn" id="tg-badge">Telegram: checking</span>
      <a class="badge" id="kokoro-link" href="#" target="_blank" rel="noopener">Kokoro Voice Gallery</a>
      <button type="button" class="btn secondary" id="btn-tg-test">Test Telegram</button>
    </div>
  </div>

  <div class="layout">
    <div style="display:grid;gap:18px;">
      <div class="card">
        <h2 class="section-title">Create Video</h2>
        <div style="display:grid;gap:12px;">
          <div>
            <label for="topic-input">Video Topic / Prompt</label>
            <textarea id="topic-input" placeholder="Enter the topic you want turned into a video..."></textarea>
          </div>
          <div>
            <label for="keypoints-input">Key Points (optional, one per line)</label>
            <textarea id="keypoints-input" style="min-height:54px;" placeholder="Optional points to cover..."></textarea>
          </div>
          <div class="aud-bar" id="create-audience-bar"></div>
        </div>
        <div class="pills" id="defaults-summary"></div>
        <div class="row">
          <button type="button" class="btn primary" id="btn-generate">Generate Video</button>
          <button type="button" class="btn secondary" id="btn-toggle-defaults">Edit Persistent Defaults</button>
          <label class="check"><input type="checkbox" id="chk-save-on-run"> Save edits as new defaults</label>
        </div>
        <div class="status-msg" id="create-status" style="margin-top:8px;"></div>

        <div class="drawer hidden" id="defaults-drawer">
          <div class="grid-2" id="defaults-fields"></div>
          <div class="row">
            <button type="button" class="btn good" id="btn-save-defaults">Save Defaults</button>
            <button type="button" class="btn secondary" id="btn-reset-defaults">Reset Built-in Defaults</button>
            <span class="status-msg" id="defaults-status"></span>
          </div>
        </div>
      </div>

      <div class="card" id="topics">
        <div class="row" style="justify-content:space-between;">
          <div class="row">
            <h2 class="section-title" style="margin:0;">Trending AI Topics</h2>
            <span class="badge" id="topics-count-badge">0 pending</span>
          </div>
          <div class="row">
            <select id="topic-filter" style="width:auto;padding:6px 10px;font-size:12px;">
              <option value="candidate">Queue</option>
              <option value="covered">Covered</option>
              <option value="dismissed">Snoozed / Dismissed</option>
              <option value="all">All</option>
            </select>
            <button type="button" class="btn primary sm" id="btn-scout-topics">Scout Now</button>
            <button type="button" class="btn secondary sm" id="btn-refresh-topics">Refresh</button>
          </div>
        </div>
        <div class="subtitle" id="topics-run-meta" style="margin-top:6px;">Scheduled discovery queue deduplicated across feeds and existing jobs.</div>
        <div class="status-msg" id="topics-status" style="margin-top:6px;"></div>
        <div class="topic-list" id="topic-list"></div>
      </div>

      <div class="card" id="style-playbook">
        <div class="row" style="justify-content:space-between;">
          <div class="row">
            <h2 class="section-title" style="margin:0;">YouTube Style Playbook</h2>
            <span class="badge" id="style-count-badge">0 active</span>
          </div>
          <div class="row">
            <select id="style-filter" style="width:auto;padding:6px 10px;font-size:12px;">
              <option value="all">All</option>
              <option value="candidate">Pending Review</option>
              <option value="enabled">Active &amp; Pinned</option>
              <option value="disabled">Disabled</option>
            </select>
            <button type="button" class="btn primary sm" id="btn-scout-style">Scout Styles</button>
            <button type="button" class="btn secondary sm" id="btn-refresh-style">Refresh</button>
          </div>
        </div>
        <div class="subtitle" id="style-run-meta" style="margin-top:6px;">API-only packaging &amp; thumbnail telemetry (zero yt-dlp, 29-day observation TTL).</div>
        <div class="row" style="margin-top:8px;gap:8px;flex-wrap:wrap;align-items:center;">
          <label class="row" style="gap:6px;font-size:12px;cursor:pointer;">
            <input type="checkbox" id="chk-style-auto-activate" />
            <span>Auto-activate high-confidence patterns (&ge;</span>
          </label>
          <input type="number" id="inp-style-threshold" min="60" max="95" value="80" style="width:62px;padding:4px 6px;font-size:12px;" />
          <span style="font-size:12px;color:var(--muted);">, min samples</span>
          <input type="number" id="inp-style-min-samples" min="2" max="20" value="3" style="width:54px;padding:4px 6px;font-size:12px;" />
          <span style="font-size:12px;color:var(--muted);">)</span>
          <button type="button" class="btn secondary sm" id="btn-save-style-settings">Save Policy</button>
        </div>
        <div class="status-msg" id="style-status" style="margin-top:6px;"></div>
        <div class="topic-list" id="style-pattern-list" style="margin-top:8px;"></div>
        <details id="style-obs-details" style="margin-top:10px;">
          <summary style="cursor:pointer;font-size:13px;font-weight:600;color:var(--accent);">Scouted Outlier Videos &mdash; Preview on YouTube (<span id="style-obs-count">0</span>)</summary>
          <div class="subtitle" style="margin-top:4px;">Safe official YouTube watch links &amp; local telemetry for the videos behind these patterns (auto-purged within 29 days).</div>
          <div id="style-obs-list" style="display:grid;gap:6px;margin-top:8px;"></div>
        </details>
        <details id="style-watchlist-details" style="margin-top:10px;">
          <summary style="cursor:pointer;font-size:13px;font-weight:600;color:var(--accent);">Reference Channel Watchlist (<span id="style-watchlist-count">0</span>)</summary>
          <div class="row" style="margin-top:8px;gap:6px;flex-wrap:wrap;">
            <input type="text" id="inp-watchlist-id" placeholder="@handle or UC... channel ID" style="flex:1;min-width:170px;padding:6px 8px;font-size:12px;" />
            <input type="text" id="inp-watchlist-name" placeholder="Label (optional)" style="width:140px;padding:6px 8px;font-size:12px;" />
            <button type="button" class="btn primary sm" id="btn-watchlist-add">Add</button>
            <button type="button" class="btn secondary sm" id="btn-watchlist-reset">Reset Defaults</button>
          </div>
          <div id="style-watchlist-list" style="display:grid;gap:6px;margin-top:8px;"></div>
        </details>
      </div>

      <div class="card">
        <div class="row" style="justify-content:space-between;">
          <h2 class="section-title" style="margin:0;">Recent Jobs</h2>
          <button type="button" class="btn secondary" id="btn-refresh-jobs">Refresh</button>
        </div>
        <div class="job-list" id="job-list"></div>
      </div>
    </div>

    <div class="card" id="preview-panel">
      <div class="row" style="justify-content:space-between;margin-bottom:10px;">
        <div>
          <h2 class="section-title" style="margin:0;" id="preview-title">Select or Generate a Job</h2>
          <div class="subtitle" id="preview-subtitle">Full-resolution Tailnet preview and private YouTube upload live here.</div>
        </div>
        <div class="badges" id="preview-badges"></div>
      </div>

      <div id="preview-body" class="hidden" style="display:grid;gap:14px;">
        <div class="row" id="media-controls">
          <button type="button" class="btn warn hidden" id="btn-retry-job" title="Resume failed job from its last saved stage"><svg class="btn-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/></svg>Retry Failed Job</button>
          <button type="button" class="btn secondary hidden" id="btn-regenerate-job" title="Start a brand-new job with the same brief and settings"><svg class="btn-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/></svg>Regenerate Fresh</button>
          <button type="button" class="btn secondary" id="btn-variant-std">Standard MP4</button>
          <button type="button" class="btn secondary" id="btn-variant-yt">YouTube Export MP4</button>
          <a class="btn secondary" id="link-dl-mp4" href="#" download>Download MP4</a>
          <a class="btn secondary" id="link-dl-thumb" href="#" download>Thumbnail PNG</a>
          <a class="btn secondary" id="link-dl-srt" href="#" download>Subtitles SRT</a>
          <button type="button" class="btn short hidden" id="btn-create-short">Create 60s Short from Job</button>
        </div>
        <div class="error-banner hidden" id="job-error-banner">
          <div class="row" style="justify-content:space-between;">
            <span class="error-banner-title" id="job-error-title">Job Failed</span>
            <div class="row">
              <button type="button" class="btn warn sm" id="btn-banner-retry"><svg class="btn-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/></svg>Retry (Resume)</button>
              <button type="button" class="btn secondary sm" id="btn-banner-regenerate"><svg class="btn-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/></svg>Regenerate Fresh</button>
            </div>
          </div>
          <div class="error-banner-msg" id="job-error-msg"></div>
        </div>
        <div class="status-msg hidden" id="retry-job-status"></div>
        <div class="row hidden" id="companion-jobs-row"></div>
        <div class="status-msg hidden" id="short-create-status"></div>
        <video id="video-player" controls playsinline preload="metadata"></video>
        <div class="pills" id="qc-pills"></div>
        <details class="log-details" id="job-log-details">
          <summary>
            <span id="job-log-summary">Execution Log (0 events)</span>
            <button type="button" class="btn secondary sm" id="btn-refresh-log">Refresh Log</button>
          </summary>
          <div class="subtitle" id="job-log-hint" style="margin-top:6px;font-family:ui-monospace,monospace;font-size:11px;"></div>
          <div class="log-lines" id="job-log-lines"></div>
        </details>

        <div class="drawer" style="margin-top:0;">
          <div class="row" style="justify-content:space-between;">
            <div>
              <h3 class="section-title" style="margin:0;font-size:15px;">Topic Thumbnail</h3>
              <div class="subtitle" id="thumb-meta-text">Pure Remotion data-driven cards or optional AI artwork (1280x720, &lt;2 MiB PNG)</div>
            </div>
            <div class="row">
              <button type="button" class="btn" id="btn-regen-thumb">Regenerate Thumbnail</button>
              <button type="button" class="btn secondary" id="btn-toggle-thumb-edit">Edit Thumbnail</button>
            </div>
          </div>
          <div class="row" style="align-items:flex-start;">
            <img id="thumb-img" class="thumb hidden" alt="Job thumbnail">
            <div style="flex:1;min-width:240px;display:grid;gap:8px;">
              <div class="status-msg" id="thumb-status"></div>
              <div class="drawer hidden" id="thumb-edit-drawer" style="margin-top:0;padding-top:10px;">
                <div class="grid-2">
                  <div>
                    <label for="thumb-edit-title">Thumbnail Headline (2-4 words)</label>
                    <input type="text" id="thumb-edit-title" maxlength="48" placeholder="HOW LLMS WORK">
                  </div>
                  <div>
                    <label for="thumb-edit-subtitle">Thumbnail Subtitle (optional)</label>
                    <input type="text" id="thumb-edit-subtitle" maxlength="64" placeholder="Short supporting line">
                  </div>
                  <div>
                    <label for="thumb-edit-mode">Thumbnail Style</label>
                    <select id="thumb-edit-mode">
                      <option value="remotion_data">remotion_data (Smart Auto — rotates data/metric/blueprint/editorial layouts, zero AI)</option>
                      <option value="metric_contrast">metric_contrast (Before vs After giant stat contrast)</option>
                      <option value="blueprint_schematic">blueprint_schematic (Architecture schematic flow card)</option>
                      <option value="editorial_poster">editorial_poster (High-contrast magazine cover + pull-quote)</option>
                      <option value="bold_banner">bold_banner (Giant headline + vivid impact ribbon)</option>
                      <option value="split_vs">split_vs (50/50 head-to-head VS showdown)</option>
                      <option value="ai_hybrid">ai_hybrid (AI topic art + crisp text)</option>
                      <option value="remotion_template">remotion_template (Studio vector card)</option>
                      <option value="auto">auto (Pick archetype by topic)</option>
                    </select>
                  </div>
                  <div>
                    <label for="thumb-edit-frame">Frame Color</label>
                    <select id="thumb-edit-frame">
                      <option value="purple">purple</option>
                      <option value="cyan">cyan</option>
                      <option value="emerald">emerald</option>
                      <option value="blue">blue</option>
                      <option value="amber">amber</option>
                      <option value="rose">rose</option>
                      <option value="none">none</option>
                    </select>
                  </div>
                  <div>
                    <label for="thumb-edit-banner">Impact Banner / Punch Strip (optional)</label>
                    <input type="text" id="thumb-edit-banner" maxlength="24" placeholder="10X CHEAPER! / BEATS RIVALS?">
                  </div>
                  <div>
                    <label for="thumb-edit-callout">Corner Badge (optional, bold_banner)</label>
                    <input type="text" id="thumb-edit-callout" maxlength="20" placeholder="NEW 2026 / TESTED">
                  </div>
                  <div>
                    <label for="thumb-edit-left">VS Left Contender (optional, split_vs)</label>
                    <input type="text" id="thumb-edit-left" maxlength="18" placeholder="GPT-6.3">
                  </div>
                  <div>
                    <label for="thumb-edit-right">VS Right Contender (optional, split_vs)</label>
                    <input type="text" id="thumb-edit-right" maxlength="18" placeholder="CLAUDE 4">
                  </div>
                </div>
                <div>
                  <label for="thumb-edit-prompt">Visual Scene Prompt (optional override, text-free illustration)</label>
                  <textarea id="thumb-edit-prompt" style="min-height:60px;" maxlength="600" placeholder="Leave blank to auto-generate from the topic, or describe the scene you want on the right side..."></textarea>
                </div>
                <div class="row">
                  <button type="button" class="btn primary" id="btn-regen-thumb-custom">Apply &amp; Regenerate</button>
                  <label class="check"><input type="checkbox" id="chk-thumb-reuse-bg"> Reuse current AI background (text/frame only)</label>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="drawer" style="margin-top:0;">
          <div class="row" style="justify-content:space-between;">
            <div>
              <h3 class="section-title" style="margin:0;font-size:15px;">Upload to YouTube (Private)</h3>
              <div class="subtitle">Operator-reviewed private upload with editable metadata. Publish publicly inside YouTube Studio.</div>
            </div>
            <span class="badge ok">Privacy: Private Only</span>
          </div>
          <div>
            <div class="row" style="justify-content:space-between;">
              <label for="yt-edit-title" style="margin:0;">YouTube Title</label>
              <span class="subtitle" id="yt-title-count">0 / 100</span>
            </div>
            <input type="text" id="yt-edit-title" maxlength="100" placeholder="Video title for YouTube">
          </div>
          <div>
            <div class="row" style="justify-content:space-between;">
              <label for="yt-edit-desc" style="margin:0;">Description &amp; Chapters</label>
              <span class="subtitle" id="yt-desc-count">0 / 5000</span>
            </div>
            <textarea id="yt-edit-desc" style="min-height:130px;" maxlength="5000" placeholder="Video description and chapter timestamps..."></textarea>
          </div>
          <div>
            <label for="yt-edit-tags">Tags (comma-separated, max 500 chars)</label>
            <input type="text" id="yt-edit-tags" maxlength="500" placeholder="ai, llm, transformers, engineering">
          </div>
          <div class="grid-2">
            <div>
              <label for="yt-edit-category">YouTube Category</label>
              <select id="yt-edit-category">
                <option value="28">28 (Science &amp; Tech)</option>
                <option value="27">27 (Education)</option>
                <option value="26">26 (Howto &amp; Style)</option>
                <option value="25">25 (News &amp; Politics)</option>
                <option value="22">22 (People &amp; Blogs)</option>
              </select>
            </div>
            <div>
              <label for="yt-edit-cap-lang">Caption Language</label>
              <input type="text" id="yt-edit-cap-lang" maxlength="16" value="en">
            </div>
            <div>
              <label for="yt-edit-cap-name">Caption Track Label</label>
              <input type="text" id="yt-edit-cap-name" maxlength="100" value="English">
            </div>
          </div>
          <div class="row">
            <label class="check"><input type="checkbox" id="yt-chk-thumb" checked> Upload Thumbnail PNG</label>
            <label class="check"><input type="checkbox" id="yt-chk-captions" checked> Upload YouTube CC (.srt)</label>
            <label class="check"><input type="checkbox" id="yt-chk-kids"> Made for Kids</label>
            <label class="check"><input type="checkbox" id="chk-dry-run"> Dry Run (no YouTube call)</label>
          </div>
          <div class="row">
            <button type="button" class="btn good" id="btn-upload-yt">Upload to YouTube (Private)</button>
            <button type="button" class="btn secondary" id="btn-reset-seo">Reset to Generated SEO</button>
          </div>
          <div class="status-msg" id="upload-status"></div>
        </div>

        <div>
          <label>Suggested Pinned Comment</label>
          <div class="seo-box" id="seo-pinned"></div>
        </div>
      </div>
    </div>
  </div>
</div>

<script>
const STUDIO_HEADERS = { "Content-Type": "application/json", "X-Video-Factory-Studio": "1" };
let defaultsData = {};
let optionsData = {};
let selectedJobId = "";
let selectedJobData = null;
let uploadFormDirty = false;
let activeVariant = "std";
let pollTimer = null;
let defaultsFormTouched = false;
let activeTopicFilter = "candidate";
let createAudiencePreset = "default";
const topicAudienceChoices = {};
const FALLBACK_AUDIENCE_PRESETS = [
  { id: "default", label: "Default", description: "Use your saved Studio default audience", audience: "" },
  { id: "general_public", label: "General Public", description: "Everyday users — plain English, relatable real-world impact, no code or unexplained jargon", audience: "General public and everyday users — plain English, relatable real-world impact, everyday analogies, avoid code and unexplained jargon" },
  { id: "tech_curious", label: "Tech Curious", description: "Curious general viewers — clear big-picture concepts and practical takeaways", audience: "Tech-curious general viewers and creators — clear big-picture concepts, practical takeaways, explain technical terms simply" },
  { id: "builders", label: "Builders", description: "Developers and AI builders — practical workflows, real trade-offs, and concrete examples", audience: "Software developers and AI builders — practical workflows, real-world trade-offs, and concrete examples" },
  { id: "deep_tech", label: "Deep Tech", description: "Senior engineers — deep architecture, benchmarks, and production trade-offs", audience: "Senior engineers and technical specialists — deep architecture, benchmarks, system internals, and production trade-offs" }
];

function getAudiencePresets() {
  const list = optionsData.audience_presets;
  return (Array.isArray(list) && list.length) ? list : FALLBACK_AUDIENCE_PRESETS;
}

function getAudiencePresetById(id) {
  const presets = getAudiencePresets();
  return presets.find(p => p.id === id) || presets[0];
}

function audienceLabelForValue(raw) {
  const txt = String(raw || "").trim();
  if (!txt) return "";
  const match = getAudiencePresets().find(p => p.audience && p.audience === txt);
  return match ? match.label : (txt.length > 36 ? txt.slice(0, 35) + "…" : txt);
}

function buildAudienceBar(selectedId, onSelect) {
  const bar = el("div", { className: "aud-bar" });
  bar.appendChild(el("span", { className: "aud-label" }, "Audience:"));
  for (const preset of getAudiencePresets()) {
    const btn = el("button", {
      type: "button",
      className: "aud-btn" + (preset.id === selectedId ? " active" : ""),
      title: preset.description || preset.label
    }, preset.label);
    btn.dataset.audiencePreset = preset.id;
    btn.onclick = () => {
      for (const sibling of bar.querySelectorAll(".aud-btn")) {
        sibling.classList.toggle("active", sibling.dataset.audiencePreset === preset.id);
      }
      onSelect(preset);
    };
    bar.appendChild(btn);
  }
  return bar;
}

function renderCreateAudienceBar() {
  const host = document.getElementById("create-audience-bar");
  if (!host) return;
  host.replaceChildren();
  const bar = buildAudienceBar(createAudiencePreset, (preset) => {
    createAudiencePreset = preset.id;
    const defInput = document.getElementById("def_audience");
    if (defInput) {
      defInput.value = preset.id === "default" ? String(defaultsData.audience || "") : preset.audience;
      defaultsFormTouched = true;
    }
  });
  host.append(...bar.childNodes);
}

function safeHttpUrl(raw) {
  try {
    const parsed = new URL(String(raw || ""));
    if (parsed.protocol === "https:" || parsed.protocol === "http:") return parsed.href;
  } catch (_err) {}
  return "";
}

function el(tag, props, text) {
  const node = document.createElement(tag);
  if (props) Object.assign(node, props);
  if (text !== undefined) node.textContent = text;
  return node;
}

function parseJobIdFromPath() {
  const m = window.location.pathname.match(/^\\/jobs\\/(job_[0-9a-f]{8})\\/?$/);
  return m ? m[1] : "";
}

function buildFieldControl(spec, value) {
  const wrap = el("div");
  const lbl = el("label", { htmlFor: "def_" + spec.key }, spec.label);
  let ctrl;
  if (spec.type === "bool") {
    ctrl = el("select", { id: "def_" + spec.key });
    ctrl.append(el("option", { value: "true" }, "true"), el("option", { value: "false" }, "false"));
    ctrl.value = value ? "true" : "false";
  } else if (spec.type === "model_select") {
    ctrl = el("select", { id: "def_" + spec.key });
    const known = new Set();
    for (const opt of spec.options) {
      known.add(String(opt.value));
      ctrl.append(el("option", { value: String(opt.value) }, opt.label));
    }
    ctrl.append(el("option", { value: "__custom__" }, "Custom OpenRouter ID..."));
    const strVal = String(value ?? "");
    const customInput = el("input", {
      type: "text",
      id: "def_" + spec.key + "_custom",
      placeholder: "provider/model-slug (e.g. google/gemini-3.8-flash)",
      style: "margin-top:6px;",
    });
    if (known.has(strVal)) {
      ctrl.value = strVal;
      customInput.classList.add("hidden");
    } else {
      ctrl.value = "__custom__";
      customInput.value = strVal;
    }
    ctrl.onchange = () => {
      if (ctrl.value === "__custom__") customInput.classList.remove("hidden");
      else customInput.classList.add("hidden");
    };
    wrap.append(lbl, ctrl, customInput);
    return wrap;
  } else if (spec.type === "select") {
    ctrl = el("select", { id: "def_" + spec.key });
    for (const opt of spec.options) {
      ctrl.append(el("option", { value: String(opt.value) }, opt.label));
    }
    ctrl.value = String(value ?? "");
    if (ctrl.value !== String(value ?? "") && String(value ?? "")) {
      ctrl.append(el("option", { value: String(value) }, String(value)));
      ctrl.value = String(value);
    }
  } else if (spec.type === "textarea") {
    ctrl = el("textarea", { id: "def_" + spec.key, style: "min-height:56px;" });
    ctrl.value = String(value ?? "");
  } else {
    ctrl = el("input", { type: "text", id: "def_" + spec.key });
    ctrl.value = String(value ?? "");
  }
  wrap.append(lbl, ctrl);
  return wrap;
}

function fieldSpecs() {
  const voices = (optionsData.voices || []).map(v => ({ value: v, label: v }));
  const frameColors = optionsData.frame_colors || ["purple", "cyan", "emerald", "blue", "amber", "rose", "theme", "none"];
  const efforts = optionsData.reasoning_efforts || ["", "minimal", "low", "medium", "high", "none", "xhigh"];
  return [
    { key: "aspect_ratio", label: "Aspect Ratio", type: "select", options: [
      { value: "16:9", label: "16:9 (Landscape YouTube)" }, { value: "9:16", label: "9:16 (Vertical YouTube Short)" }
    ]},
    { key: "target_duration_seconds", label: "Target Duration", type: "select", num: true, options: [
      { value: 0, label: "0 (Auto)" }, { value: 45, label: "45s (Short)" }, { value: 60, label: "60s (1 min / Short)" }, { value: 90, label: "90s (1.5 min)" },
      { value: 120, label: "120s (2 min)" }, { value: 180, label: "180s (3 min)" }, { value: 240, label: "240s (4 min)" },
      { value: 300, label: "300s (5 min)" }, { value: 420, label: "420s (7 min)" }, { value: 600, label: "600s (10 min)" }
    ]},
    { key: "tts_voice", label: "Kokoro Voice", type: "select", options: [{ value: "", label: "Server default" }, ...voices] },
    { key: "tts_speed", label: "Narration Speed", type: "select", floatNum: true, options: [
      { value: 0, label: "0 (Server default)" }, { value: 0.85, label: "0.85x (Slow)" }, { value: 0.95, label: "0.95x (Relaxed)" },
      { value: 1.0, label: "1.0x (Natural)" }, { value: 1.1, label: "1.1x (Crisp)" }, { value: 1.2, label: "1.2x (Energetic)" },
      { value: 1.3, label: "1.3x (Fast)" }
    ]},
    { key: "tts_provider", label: "TTS Provider", type: "select", options: [
      { value: "", label: "auto (Kokoro)" }, { value: "kokoro", label: "kokoro" },
      { value: "openai", label: "openai" }, { value: "edge-tts", label: "edge-tts" }
    ]},
    { key: "spine_template", label: "Narrative Spine", type: "select", options: (optionsData.spine_templates || []).map(v => ({ value: v, label: v || "auto" })) },
    { key: "visual_focus", label: "Visual Focus", type: "select", options: (optionsData.visual_focus || []).map(v => ({ value: v, label: v || "auto" })) },
    { key: "theme_palette", label: "Theme Palette", type: "select", options: (optionsData.theme_palettes || []).map(v => ({ value: v, label: v || "auto" })) },
    { key: "frame_color", label: "Video Frame Color", type: "select", options: frameColors.map(v => ({ value: v, label: v === "purple" ? "purple (default)" : v })) },
    { key: "script_model", label: "Script LLM Model", type: "model_select", options: (optionsData.script_models || []).map(v => ({ value: v, label: v || "server default (google/gemini-3.8-flash)" })) },
    { key: "reasoning_effort", label: "Reasoning Effort", type: "select", options: efforts.map(v => ({ value: v, label: v || "auto (low)" })) },
    { key: "research_mode", label: "Web Research", type: "select", options: (optionsData.research_modes || []).map(v => ({ value: v, label: v === "auto" ? "auto (Decision Engine)" : v })) },
    { key: "motion_mode", label: "Motion Graphics", type: "select", options: (optionsData.motion_modes || ["auto", "on", "off"]).map(v => ({ value: v, label: v === "auto" ? "auto (Decision Engine)" : v })) },
    { key: "three_d_mode", label: "3D Architecture Scenes", type: "select", options: (optionsData.three_d_modes || ["auto", "on", "off"]).map(v => ({ value: v, label: v === "auto" ? "auto (bounded by Decision Engine)" : v })) },
    { key: "diagram_engine", label: "Diagram Engine", type: "select", options: (optionsData.diagram_engines || ["auto", "remotion_elk", "drawio", "off"]).map(v => ({ value: v, label: v === "auto" ? "auto (Decision Engine)" : v })) },
    { key: "thumbnail_mode", label: "Thumbnail Style", type: "select", options: (optionsData.thumbnail_modes || ["remotion_data", "metric_contrast", "blueprint_schematic", "editorial_poster", "ai_hybrid", "bold_banner", "split_vs", "remotion_template", "auto"]).map(v => ({
      value: v,
      label: v === "remotion_data"
        ? "remotion_data (Smart Auto — rotates data/metric/blueprint/editorial layouts, zero AI)"
        : v === "metric_contrast"
          ? "metric_contrast (Before vs After giant stat contrast)"
          : v === "blueprint_schematic"
            ? "blueprint_schematic (Architecture schematic flow card)"
            : v === "editorial_poster"
              ? "editorial_poster (High-contrast magazine cover + pull-quote)"
              : v === "ai_hybrid"
                ? "ai_hybrid (AI topic art + crisp text)"
                : v === "bold_banner"
                  ? "bold_banner (Giant headline + impact ribbon)"
                  : v === "split_vs"
                    ? "split_vs (50/50 head-to-head VS showdown)"
                    : v === "remotion_template"
                      ? "remotion_template (Studio vector card)"
                      : "auto (Pick archetype by topic)"
    })) },
    { key: "captions_enabled", label: "Burned-in Captions (video pixels)", type: "bool" },
    { key: "background_music", label: "Background Music", type: "bool" },
    { key: "draft", label: "Fast Draft Mode", type: "bool" },
    { key: "youtube_category_id", label: "YouTube Category ID", type: "select", options: [
      { value: "28", label: "28 (Science & Tech)" }, { value: "27", label: "27 (Education)" },
      { value: "26", label: "26 (Howto & Style)" }, { value: "25", label: "25 (News & Politics)" }, { value: "22", label: "22 (People & Blogs)" }
    ]},
    { key: "caption_language", label: "Subtitle Language", type: "text" },
    { key: "caption_name", label: "Subtitle Label", type: "text" },
    { key: "upload_thumbnail", label: "Upload Thumbnail", type: "bool" },
    { key: "upload_captions", label: "Upload YouTube CC (.srt)", type: "bool" },
    { key: "audience", label: "Target Audience", type: "text" },
    { key: "tone", label: "Brand Tone", type: "text" },
    { key: "presenter", label: "Presenter / Channel", type: "text" },
    { key: "call_to_action", label: "Outro CTA", type: "text" },
    { key: "description_footer", label: "Description Footer", type: "textarea" }
  ];
}

function collectDefaultsForm() {
  const out = {};
  for (const spec of fieldSpecs()) {
    const input = document.getElementById("def_" + spec.key);
    if (!input) continue;
    if (spec.type === "bool") out[spec.key] = input.value === "true";
    else if (spec.type === "model_select") {
      if (input.value === "__custom__") {
        const customEl = document.getElementById("def_" + spec.key + "_custom");
        out[spec.key] = customEl ? customEl.value.trim() : "";
      } else {
        out[spec.key] = input.value;
      }
    }
    else if (spec.num) out[spec.key] = Number(input.value);
    else if (spec.floatNum) out[spec.key] = Number(input.value);
    else out[spec.key] = input.value;
  }
  return out;
}

function collectChangedOverrides() {
  const drawer = document.getElementById("defaults-drawer");
  if (!drawer.classList.contains("hidden")) return collectDefaultsForm();
  if (!defaultsFormTouched) return {};
  const form = collectDefaultsForm();
  const changed = {};
  for (const [key, val] of Object.entries(form)) {
    if (defaultsData[key] !== val) changed[key] = val;
  }
  return changed;
}

function renderDefaults() {
  const pills = document.getElementById("defaults-summary");
  pills.replaceChildren();
  const items = [
    `Format: ${defaultsData.aspect_ratio || "16:9"}`,
    `Duration: ${defaultsData.target_duration_seconds || "auto"}s`,
    `Voice: ${defaultsData.tts_voice || "default"} (${defaultsData.tts_speed || "default"}x)`,
    `Model: ${defaultsData.script_model || "gemini-3.8-flash"} (${defaultsData.reasoning_effort || "low"})`,
    `Research: ${defaultsData.research_mode || "auto"}`,
    `Motion: ${defaultsData.motion_mode || "auto"}`,
    `3D: ${defaultsData.three_d_mode || (defaultsData.three_pilot_enabled ? "on" : "auto")}`,
    `Diagrams: ${defaultsData.diagram_engine || (defaultsData.render_drawio_diagrams ? "drawio" : "auto")}`,
    `Thumbnail: ${defaultsData.thumbnail_mode || "remotion_data"}`,
    `Frame: ${defaultsData.frame_color || "purple"}`,
    `Focus: ${defaultsData.visual_focus || "auto"}`,
    `Theme: ${defaultsData.theme_palette || "auto"}`,
    `Burned-in CC: ${defaultsData.captions_enabled ? "on" : "off (YouTube CC only)"}`
  ];
  const audLbl = audienceLabelForValue(defaultsData.audience);
  if (audLbl) items.push(`Audience: ${audLbl}`);
  for (const txt of items) pills.appendChild(el("span", { className: "pill" }, txt));

  const host = document.getElementById("defaults-fields");
  host.replaceChildren();
  for (const spec of fieldSpecs()) host.appendChild(buildFieldControl(spec, defaultsData[spec.key]));
  defaultsFormTouched = false;
  createAudiencePreset = "default";
  renderCreateAudienceBar();
  if (!host.dataset.dirtyBound) {
    host.dataset.dirtyBound = "1";
    host.addEventListener("input", () => { defaultsFormTouched = true; });
    host.addEventListener("change", () => { defaultsFormTouched = true; });
  }
}

async function loadDefaults() {
  const resp = await fetch("/api/defaults");
  const data = await resp.json();
  defaultsData = data.defaults || {};
  optionsData = data.options || {};
  document.getElementById("defaults-badge").textContent = data.updated_at ? "Defaults: saved" : "Defaults: built-in";
  const tg = document.getElementById("tg-badge");
  tg.textContent = data.telegram_configured ? "Telegram: ready" : "Telegram: not configured";
  tg.className = "badge " + (data.telegram_configured ? "ok" : "warn");
  const kLink = document.getElementById("kokoro-link");
  kLink.href = data.kokoro_gallery_url || "#";
  renderDefaults();
}

function renderJobList(jobs) {
  const host = document.getElementById("job-list");
  host.replaceChildren();
  if (!jobs.length) {
    host.appendChild(el("div", { className: "subtitle" }, "No jobs found yet."));
    return;
  }
  for (const job of jobs) {
    const row = el("div", { className: "job-item" + (job.job_id === selectedJobId ? " active" : "") });
    const left = el("div");
    left.append(
      el("div", { style: "font-weight:600;font-size:14px;" }, job.topic || "(Untitled)"),
      el("div", { className: "job-id" }, `${job.job_id} · stage=${job.stage}`)
    );
    const rightBadges = el("div", { className: "row", style: "gap:6px;" });
    if (job.aspect_ratio === "9:16") {
      rightBadges.appendChild(el("span", { className: "badge short" }, "9:16 Short"));
    }
    const pillClass = job.status === "completed" ? "badge ok" : (job.status === "failed" ? "badge err" : "badge warn");
    rightBadges.appendChild(el("span", { className: pillClass }, job.status));
    if (job.status === "failed") {
      const quickRetry = el("button", {
        type: "button",
        className: "btn warn sm",
        title: "Retry failed job (resume)"
      }, "↻ Retry");
      quickRetry.onclick = (ev) => {
        ev.stopPropagation();
        retryJob(job.job_id, "resume");
      };
      rightBadges.appendChild(quickRetry);
    }
    row.append(left, rightBadges);
    row.onclick = () => selectJob(job.job_id);
    host.appendChild(row);
  }
}

async function refreshJobs() {
  const resp = await fetch("/api/jobs");
  const data = await resp.json();
  const jobs = data.jobs || [];
  renderJobList(jobs);
  if (!selectedJobId && jobs.length) {
    await selectJob(jobs[0].job_id, false);
  }
}

async function selectJob(jobId, updateUrl = true) {
  const prevJobId = selectedJobId;
  selectedJobId = jobId;
  if (prevJobId !== jobId) {
    uploadFormDirty = false;
    document.getElementById("upload-status").textContent = "";
    document.getElementById("thumb-status").textContent = "";
  }
  if (updateUrl && window.history && window.history.replaceState) {
    window.history.replaceState(null, "", "/jobs/" + jobId);
  }
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
  const resp = await fetch("/api/jobs/" + encodeURIComponent(jobId));
  if (!resp.ok) {
    document.getElementById("preview-title").textContent = "Job Not Found";
    document.getElementById("preview-body").classList.add("hidden");
    return;
  }
  const data = await resp.json();
  const job = data.job;
  document.getElementById("preview-title").textContent = job.topic || job.job_id;
  document.getElementById("preview-subtitle").textContent =
    `${job.job_id} · status=${job.status} · stage=${job.stage} · measured=${job.measured_duration_seconds || "?"}s / target=${job.requested_duration_seconds || "auto"}s`;

  const badges = document.getElementById("preview-badges");
  badges.replaceChildren(el("span", {
    className: "badge " + (job.status === "completed" ? "ok" : (job.status === "failed" ? "err" : "warn"))
  }, job.status));
  if (job.aspect_ratio === "9:16") {
    badges.appendChild(el("span", { className: "badge short" }, "9:16 Short"));
  }
  if (job.delivery && job.delivery.youtube && job.delivery.youtube.video_id) {
    badges.appendChild(el("a", {
      className: "badge ok",
      href: job.delivery.youtube.url,
      target: "_blank",
      rel: "noopener"
    }, "YouTube: " + job.delivery.youtube.video_id));
  }

  document.getElementById("preview-body").classList.remove("hidden");
  const qcPills = document.getElementById("qc-pills");
  qcPills.replaceChildren(
    el("span", { className: "pill" }, "visual: " + job.qc.quality_diagnostic_status),
    el("span", { className: "pill" }, "mix: " + job.qc.mix_diagnostic_status),
    el("span", { className: "pill" }, "text: " + job.qc.final_text_check_status),
    el("span", { className: "pill" }, "upload_qc: " + job.qc.upload_qc_status),
    el("span", { className: "pill" }, "burned-in: " + (job.captions_enabled ? "on" : "off")),
    el("span", { className: "pill" }, "cc_srt: " + (job.artifacts.subtitles_ready ? "ready" : "none")),
    el("span", { className: "pill" }, "frame: " + (job.frame_color || "purple")),
    el("span", { className: "pill" }, "3d: " + (job.three_scene_rendered ? "rendered" : (job.three_pilot_enabled ? "requested (skipped)" : "off")))
  );
  if (job.visual_focus) {
    qcPills.appendChild(el("span", { className: "pill" }, "focus: " + job.visual_focus));
  }
  if (job.audience) {
    qcPills.appendChild(el("span", { className: "pill" }, "audience: " + audienceLabelForValue(job.audience)));
  }
  if (job.decision_plan && job.decision_plan.request_category) {
    const dp = job.decision_plan;
    qcPills.appendChild(el("span", { className: "pill" }, "engine: " + dp.source + " (" + dp.request_category + ")"));
    qcPills.appendChild(el("span", { className: "pill" }, "auto search=" + (dp.effective_research_enabled ? "on" : "off") + " motion=" + (dp.effective_motion_enabled ? "on" : "off") + " diagrams=" + (dp.effective_diagram_engine || "auto")));
  }
  if (job.script_model) {
    qcPills.appendChild(el("span", { className: "pill" }, "model: " + job.script_model + (job.reasoning_effort ? " (" + job.reasoning_effort + ")" : "")));
  }
  if (job.verification && job.verification.status) {
    const v = job.verification;
    qcPills.appendChild(el("span", { className: "pill" }, "verify: " + v.status + " (" + v.remaining_errors + " err, " + v.attempts + " tries)"));
  }

  selectedJobData = job;
  const seo = job.seo || {};
  document.getElementById("seo-pinned").textContent = seo.pinned_comment || "(none)";

  const populateUploadForm = (forceReset = false) => {
    if (uploadFormDirty && !forceReset) return;
    const titleInput = document.getElementById("yt-edit-title");
    const descInput = document.getElementById("yt-edit-desc");
    const tagsInput = document.getElementById("yt-edit-tags");
    const catSelect = document.getElementById("yt-edit-category");
    const capLangInput = document.getElementById("yt-edit-cap-lang");
    const capNameInput = document.getElementById("yt-edit-cap-name");
    const chkThumb = document.getElementById("yt-chk-thumb");
    const chkCaps = document.getElementById("yt-chk-captions");
    const chkKids = document.getElementById("yt-chk-kids");
    titleInput.value = (seo.youtube_title || job.topic || "").slice(0, 100);
    descInput.value = (seo.youtube_description || "").slice(0, 5000);
    tagsInput.value = (seo.youtube_tags || []).join(", ").slice(0, 500);
    const catVal = String(defaultsData.youtube_category_id || "28");
    if ([...catSelect.options].some(o => o.value === catVal)) catSelect.value = catVal;
    capLangInput.value = defaultsData.caption_language || "en";
    capNameInput.value = defaultsData.caption_name || "English";
    chkThumb.checked = Boolean(defaultsData.upload_thumbnail !== false && job.artifacts.thumbnail_ready);
    chkThumb.disabled = !job.artifacts.thumbnail_ready;
    chkCaps.checked = Boolean(defaultsData.upload_captions !== false && job.artifacts.subtitles_ready);
    chkCaps.disabled = !job.artifacts.subtitles_ready;
    chkKids.checked = false;
    document.getElementById("yt-title-count").textContent = `${titleInput.value.length} / 100`;
    document.getElementById("yt-desc-count").textContent = `${descInput.value.length} / 5000`;
    uploadFormDirty = false;
  };
  populateUploadForm(prevJobId !== jobId);

  const tm = job.thumbnail_meta || {};
  const thumbMetaEl = document.getElementById("thumb-meta-text");
  if (tm.mode) {
    const kb = tm.size_bytes ? `${Math.round(tm.size_bytes / 1024)} KB` : "";
    const parts = [tm.layout && tm.layout !== tm.mode ? `${tm.mode} (${tm.layout})` : tm.mode];
    if (tm.model) parts.push(tm.model);
    if (kb) parts.push(kb);
    if (tm.fallback_used) parts.push("fallback");
    thumbMetaEl.textContent = parts.join(" · ");
  } else {
    thumbMetaEl.textContent = "Hybrid AI topic artwork + crisp typography (1280x720, <2 MiB PNG)";
  }
  if (prevJobId !== jobId) {
    document.getElementById("thumb-edit-title").value = tm.title || seo.thumbnail_text || "";
    document.getElementById("thumb-edit-subtitle").value = tm.subtitle || "";
    document.getElementById("thumb-edit-prompt").value = seo.thumbnail_visual_prompt || "";
    document.getElementById("thumb-edit-banner").value = tm.banner_text || seo.thumbnail_banner || "";
    document.getElementById("thumb-edit-callout").value = tm.badge_callout || "";
    document.getElementById("thumb-edit-left").value = tm.left_label || "";
    document.getElementById("thumb-edit-right").value = tm.right_label || "";
    const modeSel = document.getElementById("thumb-edit-mode");
    const desiredMode = tm.mode === "remotion_data" && [...modeSel.options].some(o => o.value === "remotion_data")
      ? "remotion_data"
      : tm.layout && [...modeSel.options].some(o => o.value === tm.layout)
        ? tm.layout
        : (tm.mode && [...modeSel.options].some(o => o.value === tm.mode) ? tm.mode : "remotion_data");
    modeSel.value = desiredMode;
    const fc = tm.frame_color || job.frame_color || defaultsData.frame_color || "purple";
    const frameSel = document.getElementById("thumb-edit-frame");
    frameSel.value = [...frameSel.options].some(o => o.value === fc) ? fc : "purple";
    document.getElementById("chk-thumb-reuse-bg").checked = false;
  }

  const retryBtn = document.getElementById("btn-retry-job");
  const regenBtn = document.getElementById("btn-regenerate-job");
  const errBanner = document.getElementById("job-error-banner");
  const errTitle = document.getElementById("job-error-title");
  const errMsg = document.getElementById("job-error-msg");
  const retryStatusEl = document.getElementById("retry-job-status");
  if (prevJobId !== jobId) {
    retryStatusEl.textContent = "";
    retryStatusEl.classList.add("hidden");
  }
  const isFailed = job.status === "failed";
  const canRegenerate = isFailed || job.status === "completed";
  retryBtn.classList.toggle("hidden", !isFailed);
  regenBtn.classList.toggle("hidden", !canRegenerate);
  retryBtn.disabled = !isFailed;
  regenBtn.disabled = !canRegenerate;
  document.getElementById("btn-banner-retry").disabled = !isFailed;
  document.getElementById("btn-banner-regenerate").disabled = !isFailed;
  if (isFailed) {
    errTitle.textContent = `Job Failed at stage=${job.stage || "unknown"} (${job.job_id})`;
    errMsg.textContent = job.error || "Pipeline failed without a recorded error string; check the execution log below.";
    errBanner.classList.remove("hidden");
  } else {
    errBanner.classList.add("hidden");
  }
  renderJobEvents(job.job_id, job.events || [], isFailed && prevJobId !== jobId);

  const player = document.getElementById("video-player");
  player.classList.toggle("shorts-player", job.aspect_ratio === "9:16");
  const createShortBtn = document.getElementById("btn-create-short");
  const shortStatusEl = document.getElementById("short-create-status");
  const companionRow = document.getElementById("companion-jobs-row");
  if (prevJobId !== jobId) {
    shortStatusEl.textContent = "";
    shortStatusEl.classList.add("hidden");
  }
  const canCreateShort = job.status === "completed" && job.aspect_ratio !== "9:16";
  createShortBtn.classList.toggle("hidden", !canCreateShort);
  createShortBtn.disabled = !canCreateShort;
  companionRow.replaceChildren();
  if (Array.isArray(job.companion_jobs) && job.companion_jobs.length) {
    companionRow.appendChild(el("span", { className: "aud-label" }, "Companion:"));
    for (const comp of job.companion_jobs) {
      const label = comp.relation === "parent"
        ? `Open Parent 16:9 (${comp.job_id})`
        : `Open Short ${comp.job_id} (${comp.status})`;
      const btn = el("button", { type: "button", className: "btn secondary sm" }, label);
      btn.onclick = () => selectJob(comp.job_id);
      companionRow.appendChild(btn);
    }
    companionRow.classList.remove("hidden");
  } else {
    companionRow.classList.add("hidden");
  }
  const thumb = document.getElementById("thumb-img");
  const dlMp4 = document.getElementById("link-dl-mp4");
  const dlThumb = document.getElementById("link-dl-thumb");
  const dlSrt = document.getElementById("link-dl-srt");

  if (job.status === "completed" && job.artifacts.video_ready) {
    const suffix = activeVariant === "yt" && job.artifacts.youtube_video_ready ? "?variant=youtube" : "";
    const srcUrl = `/media/${job.job_id}/video.mp4${suffix}`;
    if (!player.dataset.loaded || player.dataset.loaded !== srcUrl) {
      player.replaceChildren();
      player.src = srcUrl;
      if (job.artifacts.subtitles_ready) {
        const track = el("track", {
          kind: "subtitles",
          srclang: defaultsData.caption_language || "en",
          label: defaultsData.caption_name || "Subtitles",
          src: `/media/${job.job_id}/subtitles.vtt`,
          default: false
        });
        player.appendChild(track);
        const disableTracks = () => {
          for (const t of Array.from(player.textTracks || [])) {
            t.mode = "disabled";
          }
        };
        disableTracks();
        player.addEventListener("loadedmetadata", disableTracks, { once: true });
      }
      player.dataset.loaded = srcUrl;
    }
    dlMp4.href = srcUrl;
    dlMp4.classList.remove("hidden");
  } else {
    player.removeAttribute("src");
    player.dataset.loaded = "";
    dlMp4.classList.add("hidden");
  }

  if (job.status === "completed" && job.artifacts.thumbnail_ready) {
    const thumbBust = (tm.sha256 || job.artifacts.thumbnail_sha256 || Date.now()).toString().slice(0, 12);
    thumb.src = `/media/${job.job_id}/thumbnail.png?v=${encodeURIComponent(thumbBust)}`;
    thumb.classList.remove("hidden");
    dlThumb.href = `/media/${job.job_id}/thumbnail.png`;
    dlThumb.classList.remove("hidden");
  } else {
    thumb.classList.add("hidden");
    dlThumb.classList.add("hidden");
  }

  if (job.status === "completed" && job.artifacts.subtitles_ready) {
    dlSrt.href = `/media/${job.job_id}/subtitles.srt`;
    dlSrt.classList.remove("hidden");
  } else {
    dlSrt.classList.add("hidden");
  }

  document.getElementById("btn-variant-yt").disabled = !(job.status === "completed" && job.artifacts.youtube_video_ready);
  document.getElementById("btn-upload-yt").disabled = job.status !== "completed";
  document.getElementById("btn-regen-thumb").disabled = job.status !== "completed";
  document.getElementById("btn-regen-thumb-custom").disabled = job.status !== "completed";

  if (["queued", "processing", "running"].includes(job.status)) {
    pollTimer = setTimeout(() => { selectJob(jobId, false).catch(() => {}); refreshJobs().catch(() => {}); }, 5000);
  }
}

document.getElementById("btn-toggle-defaults").onclick = () => {
  document.getElementById("defaults-drawer").classList.toggle("hidden");
};
document.getElementById("btn-save-defaults").onclick = async () => {
  const statusEl = document.getElementById("defaults-status");
  statusEl.textContent = "Saving...";
  const resp = await fetch("/api/defaults", { method: "PUT", headers: STUDIO_HEADERS, body: JSON.stringify(collectDefaultsForm()) });
  const data = await resp.json();
  if (!resp.ok) { statusEl.textContent = "Error: " + (data.error || resp.status); return; }
  defaultsData = data.defaults || {};
  renderDefaults();
  document.getElementById("defaults-badge").textContent = "Defaults: saved";
  statusEl.textContent = "Saved!";
};
document.getElementById("btn-reset-defaults").onclick = async () => {
  const statusEl = document.getElementById("defaults-status");
  const resp = await fetch("/api/defaults/reset", { method: "POST", headers: STUDIO_HEADERS, body: "{}" });
  const data = await resp.json();
  if (!resp.ok) { statusEl.textContent = "Error: " + (data.error || resp.status); return; }
  defaultsData = data.defaults || {};
  renderDefaults();
  statusEl.textContent = "Reset to built-in defaults";
};
document.getElementById("btn-generate").onclick = async () => {
  const statusEl = document.getElementById("create-status");
  const topic = document.getElementById("topic-input").value.trim();
  if (!topic) { statusEl.textContent = "Enter a video topic first."; return; }
  statusEl.textContent = "Starting job via n8n...";
  const payload = {
    topic,
    key_points: document.getElementById("keypoints-input").value,
    overrides: collectChangedOverrides(),
    save_as_defaults: document.getElementById("chk-save-on-run").checked
  };
  if (createAudiencePreset && createAudiencePreset !== "default") {
    payload.audience_preset = createAudiencePreset;
  }
  const resp = await fetch("/api/jobs/start", { method: "POST", headers: STUDIO_HEADERS, body: JSON.stringify(payload) });
  const data = await resp.json();
  if (!resp.ok) { statusEl.textContent = "Start failed: " + (data.error || resp.status); return; }
  if (data.saved_defaults) await loadDefaults();
  statusEl.textContent = `Started ${data.job_id || "job"}!`;
  await refreshJobs();
  if (data.job_id) await selectJob(data.job_id);
};
for (const id of ["yt-edit-title", "yt-edit-desc", "yt-edit-tags", "yt-edit-category", "yt-edit-cap-lang", "yt-edit-cap-name", "yt-chk-thumb", "yt-chk-captions", "yt-chk-kids"]) {
  const node = document.getElementById(id);
  if (!node) continue;
  node.addEventListener("input", () => {
    uploadFormDirty = true;
    if (id === "yt-edit-title") document.getElementById("yt-title-count").textContent = `${node.value.length} / 100`;
    if (id === "yt-edit-desc") document.getElementById("yt-desc-count").textContent = `${node.value.length} / 5000`;
  });
  node.addEventListener("change", () => { uploadFormDirty = true; });
}
document.getElementById("btn-reset-seo").onclick = () => {
  if (!selectedJobData) return;
  uploadFormDirty = false;
  const seo = selectedJobData.seo || {};
  document.getElementById("yt-edit-title").value = (seo.youtube_title || selectedJobData.topic || "").slice(0, 100);
  document.getElementById("yt-edit-desc").value = (seo.youtube_description || "").slice(0, 5000);
  document.getElementById("yt-edit-tags").value = (seo.youtube_tags || []).join(", ").slice(0, 500);
  document.getElementById("yt-title-count").textContent = `${document.getElementById("yt-edit-title").value.length} / 100`;
  document.getElementById("yt-desc-count").textContent = `${document.getElementById("yt-edit-desc").value.length} / 5000`;
  document.getElementById("yt-chk-kids").checked = false;
  document.getElementById("upload-status").textContent = "Restored generated SEO values.";
};
document.getElementById("btn-toggle-thumb-edit").onclick = () => {
  document.getElementById("thumb-edit-drawer").classList.toggle("hidden");
};
async function runThumbnailRegenerate(payload) {
  if (!selectedJobId) return;
  const statusEl = document.getElementById("thumb-status");
  const btnQuick = document.getElementById("btn-regen-thumb");
  const btnCustom = document.getElementById("btn-regen-thumb-custom");
  btnQuick.disabled = true;
  btnCustom.disabled = true;
  statusEl.textContent = "Generating topic thumbnail...";
  try {
    const resp = await fetch(`/api/jobs/${encodeURIComponent(selectedJobId)}/thumbnail/regenerate`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify(payload)
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = `Thumbnail error (${resp.status}): ${data.error || data.detail || "unknown"}`;
      return;
    }
    const meta = data.thumbnail_meta || {};
    const kb = data.thumbnail_size_bytes ? `${Math.round(data.thumbnail_size_bytes / 1024)} KB` : "";
    statusEl.textContent = meta.fallback_used
      ? `Thumbnail updated via fallback template (${kb}).`
      : `Thumbnail regenerated (${meta.mode || "remotion_data"}${kb ? ", " + kb : ""})!`;
    await selectJob(selectedJobId, false);
  } catch (_err) {
    statusEl.textContent = "Thumbnail regeneration request failed.";
  } finally {
    if (selectedJobData && selectedJobData.status === "completed") {
      btnQuick.disabled = false;
      btnCustom.disabled = false;
    }
  }
}
document.getElementById("btn-regen-thumb").onclick = () => {
  runThumbnailRegenerate({ mode: (defaultsData && defaultsData.thumbnail_mode) || "remotion_data", reuse_background: false });
};
document.getElementById("btn-regen-thumb-custom").onclick = () => {
  const payload = {
    mode: document.getElementById("thumb-edit-mode").value,
    frame_color: document.getElementById("thumb-edit-frame").value,
    reuse_background: document.getElementById("chk-thumb-reuse-bg").checked
  };
  const titleVal = document.getElementById("thumb-edit-title").value.trim();
  const subVal = document.getElementById("thumb-edit-subtitle").value.trim();
  const promptVal = document.getElementById("thumb-edit-prompt").value.trim();
  const bannerVal = document.getElementById("thumb-edit-banner").value.trim();
  const calloutVal = document.getElementById("thumb-edit-callout").value.trim();
  const leftVal = document.getElementById("thumb-edit-left").value.trim();
  const rightVal = document.getElementById("thumb-edit-right").value.trim();
  if (titleVal) payload.title = titleVal;
  payload.subtitle = subVal;
  payload.banner_text = bannerVal;
  payload.badge_callout = calloutVal;
  payload.left_label = leftVal;
  payload.right_label = rightVal;
  if (promptVal) payload.custom_prompt = promptVal;
  runThumbnailRegenerate(payload);
};
document.getElementById("btn-upload-yt").onclick = async () => {
  if (!selectedJobId) return;
  const title = document.getElementById("yt-edit-title").value.trim();
  if (!title) {
    document.getElementById("upload-status").textContent = "Enter a YouTube title before uploading.";
    return;
  }
  const dryRun = document.getElementById("chk-dry-run").checked;
  const uploadThumb = document.getElementById("yt-chk-thumb").checked && !document.getElementById("yt-chk-thumb").disabled;
  const uploadCaps = document.getElementById("yt-chk-captions").checked && !document.getElementById("yt-chk-captions").disabled;
  const summaryLines = [
    `Job: ${selectedJobId}`,
    `Title: ${title}`,
    `Privacy: PRIVATE`,
    `Thumbnail: ${uploadThumb ? "yes" : "no"} · Captions: ${uploadCaps ? "yes" : "no"}`,
    dryRun ? "Mode: DRY RUN (no YouTube API call)" : "Mode: LIVE PRIVATE UPLOAD"
  ];
  if (!window.confirm(`Confirm YouTube Private Upload?\\n\\n${summaryLines.join("\\n")}`)) return;
  const statusEl = document.getElementById("upload-status");
  const btn = document.getElementById("btn-upload-yt");
  btn.disabled = true;
  statusEl.textContent = dryRun ? "Running dry-run upload validation via n8n..." : "Uploading video as PRIVATE via n8n...";
  try {
    const resp = await fetch(`/api/jobs/${encodeURIComponent(selectedJobId)}/upload`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({
        confirm: true,
        privacy_status: "private",
        title,
        description: document.getElementById("yt-edit-desc").value,
        tags: document.getElementById("yt-edit-tags").value,
        category_id: document.getElementById("yt-edit-category").value,
        caption_language: document.getElementById("yt-edit-cap-lang").value.trim() || "en",
        caption_name: document.getElementById("yt-edit-cap-name").value.trim() || "English",
        upload_thumbnail: uploadThumb,
        upload_captions: uploadCaps,
        made_for_kids: document.getElementById("yt-chk-kids").checked,
        dry_run: dryRun
      })
    });
    const data = await resp.json();
    if (!resp.ok) {
      if (data.video_id) {
        const att = data.attachments || {};
        const attParts = [];
        if (att.thumbnail) attParts.push(`thumb=${att.thumbnail.status}`);
        if (att.captions) attParts.push(`cc=${att.captions.status}`);
        const attSuffix = attParts.length ? ` (${attParts.join(", ")})` : "";
        const videoUrl = data.url || `https://www.youtube.com/watch?v=${data.video_id}`;
        statusEl.textContent = `Uploaded Private: ${videoUrl}${attSuffix} — attachment error (${resp.status}): ${data.error || data.detail || "unknown"}`;
        await selectJob(selectedJobId, false);
      } else {
        statusEl.textContent = `Upload failed (${resp.status}): ${data.error || data.detail || "unknown"}`;
      }
      return;
    }
    if (data.status === "dry_run") {
      const mb = data.bytes ? `${(data.bytes / (1024 * 1024)).toFixed(1)} MB` : "?";
      statusEl.textContent = `Dry Run OK (${mb}) · operator_ready=${data.operator_upload_ready ? "yes" : "no"} · title="${(data.metadata && data.metadata.snippet && data.metadata.snippet.title) || title}"`;
      return;
    }
    const att = data.attachments || {};
    const attParts = [];
    if (att.thumbnail) attParts.push(`thumb=${att.thumbnail.status}`);
    if (att.captions) attParts.push(`cc=${att.captions.status}`);
    const attSuffix = attParts.length ? ` (${attParts.join(", ")})` : "";
    statusEl.textContent = data.video_id ? `Uploaded Private: ${data.url}${attSuffix}` : "Upload request completed.";
    await selectJob(selectedJobId, false);
  } catch (_err) {
    statusEl.textContent = "Upload request failed (network/timeout).";
  } finally {
    if (selectedJobData && selectedJobData.status === "completed") btn.disabled = false;
  }
};
document.getElementById("btn-tg-test").onclick = async () => {
  const statusEl = document.getElementById("create-status");
  const resp = await fetch("/api/telegram/test", { method: "POST", headers: STUDIO_HEADERS, body: "{}" });
  const data = await resp.json();
  statusEl.textContent = resp.ok && data.sent ? "Telegram test message sent!" : `Telegram test: ${data.error || data.reason || resp.status}`;
};
document.getElementById("btn-variant-std").onclick = () => { activeVariant = "std"; if (selectedJobId) selectJob(selectedJobId, false); };
document.getElementById("btn-variant-yt").onclick = () => { activeVariant = "yt"; if (selectedJobId) selectJob(selectedJobId, false); };
document.getElementById("btn-refresh-jobs").onclick = () => refreshJobs().catch(() => {});

function renderJobEvents(jobId, events, autoOpen = false) {
  const detailsEl = document.getElementById("job-log-details");
  const summaryEl = document.getElementById("job-log-summary");
  const hintEl = document.getElementById("job-log-hint");
  const linesEl = document.getElementById("job-log-lines");
  const list = Array.isArray(events) ? events : [];
  summaryEl.textContent = `Execution Log [${jobId}] (${list.length} events)`;
  hintEl.textContent = `journalctl -u video-factory -u n8n-bridge -u video-factory-studio | grep ${jobId}`;
  linesEl.replaceChildren();
  if (!list.length) {
    linesEl.appendChild(el("div", { className: "log-line" }, "No structured events recorded yet for this job."));
  } else {
    for (const ev of list) {
      const ts = String(ev.ts || "").replace("T", " ").slice(0, 19);
      const lvl = String(ev.level || "INFO").toUpperCase();
      const stg = ev.stage ? ` stage=${ev.stage}` : "";
      const txt = `[${ts}] [${lvl}]${stg} ${ev.event || ""}${ev.message ? " — " + ev.message : ""}`;
      linesEl.appendChild(el("div", { className: "log-line " + lvl }, txt));
    }
  }
  if (autoOpen) detailsEl.open = true;
}

async function retryJob(jobId, mode = "resume") {
  if (!jobId) return;
  const statusEl = document.getElementById("retry-job-status");
  const btns = [
    document.getElementById("btn-retry-job"),
    document.getElementById("btn-regenerate-job"),
    document.getElementById("btn-banner-retry"),
    document.getElementById("btn-banner-regenerate")
  ].filter((b) => b && !b.classList.contains("hidden"));
  btns.forEach((b) => { b.disabled = true; });
  statusEl.textContent = mode === "regenerate"
    ? `Starting fresh regeneration from ${jobId}...`
    : `Retrying failed job ${jobId} (resuming from saved stages)...`;
  statusEl.classList.remove("hidden");
  try {
    const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/retry`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({ mode })
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = `Retry failed: ${data.error || data.detail || resp.status}`;
      btns.forEach((b) => { b.disabled = false; });
      return;
    }
    const targetId = data.job_id || jobId;
    statusEl.textContent = mode === "regenerate"
      ? `Queued fresh job ${targetId}!`
      : `Requeued ${targetId} — worker resumed.`;
    await refreshJobs();
    await selectJob(targetId);
  } catch (_err) {
    statusEl.textContent = "Retry request failed (network error).";
    btns.forEach((b) => { b.disabled = false; });
  }
}

document.getElementById("btn-retry-job").onclick = () => retryJob(selectedJobId, "resume");
document.getElementById("btn-regenerate-job").onclick = () => retryJob(selectedJobId, "regenerate");
document.getElementById("btn-banner-retry").onclick = () => retryJob(selectedJobId, "resume");
document.getElementById("btn-banner-regenerate").onclick = () => retryJob(selectedJobId, "regenerate");
document.getElementById("btn-refresh-log").onclick = async (ev) => {
  ev.preventDefault();
  ev.stopPropagation();
  if (!selectedJobId) return;
  const resp = await fetch(`/api/jobs/${encodeURIComponent(selectedJobId)}/logs`);
  if (!resp.ok) return;
  const data = await resp.json();
  renderJobEvents(selectedJobId, data.events || [], true);
};
document.getElementById("btn-create-short").onclick = async () => {
  if (!selectedJobId) return;
  const btn = document.getElementById("btn-create-short");
  const statusEl = document.getElementById("short-create-status");
  btn.disabled = true;
  statusEl.textContent = `Queuing 60s 9:16 Short from ${selectedJobId}...`;
  statusEl.classList.remove("hidden");
  try {
    const resp = await fetch(`/api/jobs/${encodeURIComponent(selectedJobId)}/short`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({})
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Create Short failed: " + (data.error || data.detail || resp.status);
      btn.disabled = false;
      return;
    }
    statusEl.textContent = `Queued Short ${data.job_id || "job"} (60s 9:16)!`;
    await refreshJobs();
    if (data.job_id) await selectJob(data.job_id);
  } catch (_err) {
    statusEl.textContent = "Create Short request failed.";
    btn.disabled = false;
  }
};

function renderTopicList(topics, counts, lastRun) {
  const badge = document.getElementById("topics-count-badge");
  const pending = (counts && typeof counts.candidate === "number") ? counts.candidate : 0;
  badge.textContent = `${pending} pending`;
  badge.className = "badge " + (pending > 0 ? "ok" : "");

  const metaEl = document.getElementById("topics-run-meta");
  if (lastRun && lastRun.created_at) {
    metaEl.textContent = `Last scout: ${lastRun.created_at} · scanned ${lastRun.fetched_count} · novel ${lastRun.deduped_count} · saved ${lastRun.saved_count}`;
  } else {
    metaEl.textContent = "No scout runs recorded yet. Click Scout Now or run the scheduled n8n scout.";
  }

  const host = document.getElementById("topic-list");
  host.replaceChildren();
  if (!topics.length) {
    host.appendChild(el("div", { className: "subtitle" }, "No topics in this view."));
    return;
  }

  const topicFramingForPreset = (topicObj, presetId) => {
    const pid = String(presetId || "default").trim().toLowerCase();
    const wantsPublic = pid === "general_public" || pid === "tech_curious";
    const hasPublic = Boolean(
      (topicObj.public_title && String(topicObj.public_title).trim())
      || (topicObj.public_suggested_topic && String(topicObj.public_suggested_topic).trim())
      || (Array.isArray(topicObj.public_key_points) && topicObj.public_key_points.length)
    );
    if (wantsPublic && hasPublic) {
      return {
        isPublic: true,
        title: topicObj.public_title || topicObj.title || topicObj.suggested_topic || "(Untitled)",
        suggestedTopic: topicObj.public_suggested_topic || topicObj.suggested_topic || topicObj.title || "",
        keyPoints: (Array.isArray(topicObj.public_key_points) && topicObj.public_key_points.length)
          ? topicObj.public_key_points
          : (Array.isArray(topicObj.key_points) ? topicObj.key_points : []),
      };
    }
    return {
      isPublic: false,
      title: topicObj.title || topicObj.suggested_topic || "(Untitled)",
      suggestedTopic: topicObj.suggested_topic || topicObj.title || "",
      keyPoints: Array.isArray(topicObj.key_points) ? topicObj.key_points : [],
    };
  };

  for (const t of topics) {
    const card = el("div", {
      className: "topic-item" + (t.status === "rendered" || t.status === "queued" ? " covered" : ""),
    });
    const initialAud = topicAudienceChoices[t.topic_id] || "default";
    const topRow = el("div", { className: "row", style: "justify-content:space-between;align-items:flex-start;" });
    const titleWrap = el("div", { style: "flex:1;min-width:200px;" });
    const titleEl = el("div", { style: "font-weight:700;font-size:14px;" }, "");
    titleWrap.append(
      titleEl,
      el("div", { className: "job-id" }, `${t.canonical_entity || ""} · ${t.angle || ""} · ${t.request_category || ""} · status=${t.status}`)
    );
    const pillRow = el("div", { className: "row" });
    const publicPill = el("span", { className: "pill hidden", style: "background:rgba(16,185,129,0.18);border-color:rgba(16,185,129,0.45);color:#6ee7b7;" }, "Public angle");
    pillRow.appendChild(publicPill);
    if (typeof t.video_fit_score === "number" && t.video_fit_score > 0) {
      pillRow.appendChild(el("span", { className: "pill" }, `${t.video_fit_score}/100`));
    }
    if (typeof t.source_count === "number" && t.source_count > 0) {
      pillRow.appendChild(el("span", { className: "pill" }, `${t.source_count} src`));
    }
    topRow.append(titleWrap, pillRow);
    card.appendChild(topRow);

    if (t.why_trending) {
      card.appendChild(el("div", { className: "subtitle", style: "margin-top:0;" }, t.why_trending));
    }
    const kpListEl = el("ul", { className: "topic-kps" });
    card.appendChild(kpListEl);
    const applyCardFraming = (presetId) => {
      const framing = topicFramingForPreset(t, presetId);
      titleEl.textContent = framing.title;
      publicPill.classList.toggle("hidden", !framing.isPublic);
      kpListEl.replaceChildren();
      if (framing.keyPoints.length) {
        for (const kp of framing.keyPoints.slice(0, 4)) {
          kpListEl.appendChild(el("li", null, kp));
        }
        kpListEl.classList.remove("hidden");
      } else {
        kpListEl.classList.add("hidden");
      }
    };
    applyCardFraming(initialAud);
    if (Array.isArray(t.source_urls) && t.source_urls.length) {
      const linksRow = el("div", { className: "topic-sources" });
      for (const src of t.source_urls.slice(0, 4)) {
        const href = safeHttpUrl(src && src.url);
        if (!href) continue;
        const label = (src.source || "source") + (src.title ? ": " + String(src.title).slice(0, 34) : "");
        linksRow.appendChild(el("a", {
          className: "topic-source-link",
          href,
          target: "_blank",
          rel: "noopener noreferrer",
        }, label));
      }
      if (linksRow.childNodes.length) card.appendChild(linksRow);
    }

    const btnRow = el("div", { className: "row" });
    const isLongFailed = t.status === "failed" || t.live_job_status === "failed";
    const isLongActive = !isLongFailed && (
      t.live_job_status === "queued"
      || t.live_job_status === "running"
      || t.live_job_status === "processing"
      || (t.status === "queued" && t.live_job_status !== "completed")
    );
    const isLongRendered = !isLongFailed && !isLongActive && (t.status === "rendered" || t.live_job_status === "completed");
    const canGenerate = t.status === "candidate" || isLongFailed;
    const shortFailed = Boolean(t.short_job_id && t.live_short_job_status === "failed");
    const shortCompleted = Boolean(t.short_job_id && t.live_short_job_status === "completed");
    const canGenerateShort = (canGenerate || isLongActive || isLongRendered) && (!t.short_job_id || shortFailed);
    const canRegenerateShort = (canGenerate || isLongActive || isLongRendered) && shortCompleted;

    if (canGenerate || isLongRendered || isLongActive) {
      card.appendChild(buildAudienceBar(initialAud, (preset) => {
        topicAudienceChoices[t.topic_id] = preset.id;
        applyCardFraming(preset.id);
      }));
    }

    const loadBtn = el("button", {
      type: "button",
      className: "btn secondary sm",
      title: "Copy topic, key points, and audience preset into the Create Video form to edit before generating",
    }, "Load in Form");
    loadBtn.onclick = () => {
      const chosenId = topicAudienceChoices[t.topic_id] || "default";
      const framing = topicFramingForPreset(t, chosenId);
      document.getElementById("topic-input").value = framing.suggestedTopic;
      document.getElementById("keypoints-input").value = framing.keyPoints.join("\\n");
      const preset = getAudiencePresetById(chosenId);
      createAudiencePreset = preset.id;
      const defInput = document.getElementById("def_audience");
      if (defInput) {
        defInput.value = preset.id === "default" ? String(defaultsData.audience || "") : preset.audience;
        if (preset.id !== "default") defaultsFormTouched = true;
      }
      renderCreateAudienceBar();
      const createStatus = document.getElementById("create-status");
      if (createStatus) {
        createStatus.textContent = `Loaded topic "${framing.title.slice(0, 72)}" into form — adjust prompt, key points, or defaults and click Generate Video.`;
      }
      document.getElementById("topic-input").focus();
      window.scrollTo({ top: 0, behavior: "smooth" });
    };

    const appendShortBtn = () => {
      if (canGenerateShort) {
        const shortBtn = el("button", { type: "button", className: "btn short sm" }, shortFailed ? "Retry Short (9:16)" : "Generate Short (9:16)");
        shortBtn.onclick = () => generateFromTopic(t.topic_id, shortBtn, topicAudienceChoices[t.topic_id] || "default", "9:16", false);
        btnRow.appendChild(shortBtn);
      } else if (canRegenerateShort) {
        const regenShortBtn = el("button", {
          type: "button",
          className: "btn short sm",
          title: "Start a brand-new 60s 9:16 Short for this topic using current defaults",
        }, "Regenerate Short (9:16)");
        regenShortBtn.onclick = () => generateFromTopic(t.topic_id, regenShortBtn, topicAudienceChoices[t.topic_id] || "default", "9:16", true);
        btnRow.appendChild(regenShortBtn);
      }
    };

    if (canGenerate) {
      const genBtn = el("button", { type: "button", className: "btn primary sm" }, isLongFailed ? "Retry Video" : "Generate Video");
      genBtn.onclick = () => generateFromTopic(t.topic_id, genBtn, topicAudienceChoices[t.topic_id] || "default", "16:9", false);
      const snoozeBtn = el("button", { type: "button", className: "btn secondary sm" }, "Snooze 14d");
      snoozeBtn.onclick = () => topicAction(t.topic_id, "snooze", 14);
      const dismissBtn = el("button", { type: "button", className: "btn secondary sm" }, "Dismiss");
      dismissBtn.onclick = () => topicAction(t.topic_id, "dismiss");
      btnRow.append(genBtn);
      appendShortBtn();
      btnRow.append(loadBtn, snoozeBtn, dismissBtn);
    } else if (isLongRendered) {
      const regenBtn = el("button", {
        type: "button",
        className: "btn primary sm",
        title: "Start a brand-new 16:9 video job for this topic using current form defaults/overrides",
      }, "Regenerate Fresh");
      regenBtn.onclick = () => generateFromTopic(t.topic_id, regenBtn, topicAudienceChoices[t.topic_id] || "default", "16:9", true);
      btnRow.append(regenBtn);
      appendShortBtn();
      btnRow.append(loadBtn);
    } else if (t.status === "dismissed" || t.status === "snoozed") {
      const restoreBtn = el("button", { type: "button", className: "btn secondary sm" }, "Restore to Queue");
      restoreBtn.onclick = () => topicAction(t.topic_id, "restore");
      btnRow.append(restoreBtn, loadBtn);
    } else {
      appendShortBtn();
      btnRow.append(loadBtn);
    }
    if (t.job_id) {
      const openJobBtn = el("button", { type: "button", className: "btn secondary sm" }, `Open ${t.job_id}`);
      openJobBtn.onclick = () => selectJob(t.job_id);
      btnRow.appendChild(openJobBtn);
    }
    if (t.short_job_id) {
      const openShortBtn = el("button", { type: "button", className: "btn short sm" }, `Open Short ${t.short_job_id}`);
      openShortBtn.onclick = () => selectJob(t.short_job_id);
      btnRow.appendChild(openShortBtn);
    }
    if (btnRow.childNodes.length) card.appendChild(btnRow);
    host.appendChild(card);
  }
}

async function refreshTopics() {
  const statusEl = document.getElementById("topics-status");
  try {
    const resp = await fetch("/api/topics?status=" + encodeURIComponent(activeTopicFilter));
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Topics unavailable: " + (data.error || resp.status);
      return;
    }
    renderTopicList(data.topics || [], data.counts || {}, data.last_run || null);
  } catch (_err) {
    statusEl.textContent = "Failed to load topics.";
  }
}

async function runTopicScout() {
  const statusEl = document.getElementById("topics-status");
  const btn = document.getElementById("btn-scout-topics");
  btn.disabled = true;
  statusEl.textContent = "Scouting trending AI sources (HN, HF Papers, RSS, Tavily)...";
  try {
    const resp = await fetch("/api/topics/scout", {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({ max_candidates: 5, use_tavily: true, use_llm: true })
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Scout failed: " + (data.error || data.detail || resp.status);
      return;
    }
    statusEl.textContent = `Scout complete: scanned ${data.fetched_count || 0}, novel ${data.deduped_count || 0}, saved ${data.saved_count || 0}.`;
    activeTopicFilter = "candidate";
    document.getElementById("topic-filter").value = "candidate";
    await refreshTopics();
  } catch (_err) {
    statusEl.textContent = "Topic scout request failed.";
  } finally {
    btn.disabled = false;
  }
}

async function generateFromTopic(topicId, btnEl, audiencePresetId = "default", aspectRatio = "16:9", regenerate = false) {
  const statusEl = document.getElementById("topics-status");
  if (btnEl) btnEl.disabled = true;
  const preset = getAudiencePresetById(audiencePresetId || "default");
  const audSuffix = (preset && preset.id !== "default") ? ` (${preset.label})` : "";
  const isShort = aspectRatio === "9:16";
  const targetLabel = isShort ? "60s Short (9:16)" : "video";
  statusEl.textContent = regenerate
    ? `Starting fresh ${targetLabel} regeneration for ${topicId}${audSuffix}...`
    : `Starting ${targetLabel} generation for ${topicId}${audSuffix}...`;
  try {
    const overrides = { ...collectChangedOverrides() };
    const reqBody = { overrides, aspect_ratio: aspectRatio };
    if (regenerate) reqBody.regenerate = true;
    if (isShort) {
      reqBody.overrides.aspect_ratio = "9:16";
      reqBody.overrides.target_duration_seconds = 60;
      reqBody.overrides.captions_enabled = true;
    }
    if (preset && preset.id !== "default" && preset.audience) {
      overrides.audience = preset.audience;
      reqBody.audience_preset = preset.id;
    }
    const resp = await fetch(`/api/topics/${encodeURIComponent(topicId)}/generate`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify(reqBody)
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = (regenerate ? "Regenerate failed: " : "Generate failed: ") + (data.error || resp.status);
      if (btnEl) btnEl.disabled = false;
      return;
    }
    const prefix = data.regenerated ? "Queued fresh " : "Queued ";
    statusEl.textContent = `${prefix}${isShort ? "Short " : ""}${data.job_id || "job"} from topic ${topicId}${audSuffix}!`;
    await Promise.all([refreshTopics(), refreshJobs()]);
    if (data.job_id) await selectJob(data.job_id);
  } catch (_err) {
    statusEl.textContent = regenerate ? "Failed to start fresh regeneration from topic." : "Failed to start job from topic.";
    if (btnEl) btnEl.disabled = false;
  }
}

async function topicAction(topicId, action, days) {
  const statusEl = document.getElementById("topics-status");
  const payload = { action };
  if (typeof days === "number") payload.days = days;
  try {
    const resp = await fetch(`/api/topics/${encodeURIComponent(topicId)}/action`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify(payload)
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Topic action failed: " + (data.error || resp.status);
      return;
    }
    statusEl.textContent = `Updated ${topicId} (${action}).`;
    await refreshTopics();
  } catch (_err) {
    statusEl.textContent = "Topic action request failed.";
  }
}

document.getElementById("topic-filter").onchange = (ev) => {
  activeTopicFilter = ev.target.value || "candidate";
  refreshTopics().catch(() => {});
};
document.getElementById("btn-scout-topics").onclick = () => runTopicScout();
document.getElementById("btn-refresh-topics").onclick = () => refreshTopics().catch(() => {});

let activeStyleFilter = "all";

function renderStylePlaybook(data) {
  const listEl = document.getElementById("style-pattern-list");
  const badgeEl = document.getElementById("style-count-badge");
  const metaEl = document.getElementById("style-run-meta");
  const counts = (data && data.counts) || {};
  const activeCount = Number(counts.active || 0) + Number(counts.pinned || 0);
  const candCount = Number(counts.candidate || 0);
  badgeEl.textContent = `${activeCount} active · ${candCount} pending`;

  const settings = (data && data.settings) || {};
  document.getElementById("chk-style-auto-activate").checked = Boolean(settings.auto_activate_enabled);
  if (settings.auto_activate_threshold) {
    document.getElementById("inp-style-threshold").value = String(settings.auto_activate_threshold);
  }
  if (settings.auto_activate_min_samples) {
    document.getElementById("inp-style-min-samples").value = String(settings.auto_activate_min_samples);
  }

  const lastRun = data && data.last_run;
  const freshObs = Number((data && data.fresh_observations_count) || 0);
  const apiReady = data && data.youtube_api_configured !== false;
  if (lastRun) {
    const runTs = String(lastRun.created_at || "").replace("T", " ").replace("Z", " UTC");
    metaEl.textContent =
      `Last scout: ${runTs} · ${lastRun.channels_checked || 0} ch / ${lastRun.videos_analyzed || 0} videos · ` +
      `${lastRun.outliers_found || 0} outliers · ${lastRun.quota_units_used || 0} quota units · ${freshObs} fresh obs (<=29d TTL)`;
  } else {
    metaEl.textContent = apiReady
      ? `No style scout runs yet · ${Number((data && data.watchlist_count) || 0)} watchlist channels ready (API-only, <=29d TTL).`
      : "Provision YOUTUBE_API_KEY in BWS to enable live YouTube Style Scout runs (zero yt-dlp).";
  }

  const patterns = (data && Array.isArray(data.patterns)) ? data.patterns : [];
  listEl.innerHTML = "";
  if (!patterns.length) {
    const empty = document.createElement("div");
    empty.className = "subtitle";
    empty.textContent = "No style patterns in this filter yet.";
    listEl.appendChild(empty);
    renderStyleObservations((data && data.observations) || []);
    return;
  }
  for (const pat of patterns) {
    const card = document.createElement("div");
    card.className = "topic-item";

    const top = document.createElement("div");
    top.className = "row";
    top.style.justifyContent = "space-between";
    const metaBadges = document.createElement("div");
    metaBadges.className = "badges";
    for (const [label, cls] of [
      [pat.status || "candidate", pat.status === "pinned" || pat.status === "active" ? "ok" : (pat.status === "disabled" ? "err" : "warn")],
      [pat.scope || "style", ""],
      [pat.request_category || "*", ""],
      [`conf ${pat.confidence || 0}`, ""],
      [`n=${pat.sample_size || 0}`, ""],
    ]) {
      const b = document.createElement("span");
      b.className = "badge" + (cls ? " " + cls : "");
      b.textContent = label;
      metaBadges.appendChild(b);
    }
    top.appendChild(metaBadges);
    card.appendChild(top);

    const ruleEl = document.createElement("div");
    ruleEl.style.fontSize = "13px";
    ruleEl.style.marginTop = "6px";
    ruleEl.textContent = pat.rule_text || "";
    card.appendChild(ruleEl);

    const bias = pat.structured_bias || {};
    const biasChips = [];
    if (Array.isArray(bias.preferred_thumbnail_layouts) && bias.preferred_thumbnail_layouts.length) {
      biasChips.push("thumb layouts: " + bias.preferred_thumbnail_layouts.join(", "));
    }
    if (Array.isArray(bias.preferred_design_systems) && bias.preferred_design_systems.length) {
      biasChips.push("design: " + bias.preferred_design_systems.join(", "));
    }
    if (Array.isArray(bias.preferred_palettes) && bias.preferred_palettes.length) {
      biasChips.push("palette: " + bias.preferred_palettes.join(", "));
    }
    if (bias.preferred_canvas_mode) biasChips.push("canvas: " + bias.preferred_canvas_mode);
    if (bias.max_thumbnail_words) biasChips.push("thumb <= " + bias.max_thumbnail_words + "w");
    if (bias.target_hook_seconds) biasChips.push("hook <= " + bias.target_hook_seconds + "s");
    if (bias.target_section_seconds) biasChips.push("section ~" + bias.target_section_seconds + "s");
    if (biasChips.length) {
      const biasRow = document.createElement("div");
      biasRow.className = "badges";
      biasRow.style.marginTop = "6px";
      for (const chip of biasChips) {
        const cb = document.createElement("span");
        cb.className = "pill";
        cb.textContent = chip;
        biasRow.appendChild(cb);
      }
      card.appendChild(biasRow);
    }

    const actions = document.createElement("div");
    actions.className = "row";
    actions.style.marginTop = "8px";
    actions.style.gap = "6px";
    for (const [act, lbl, btnCls] of [
      ["approve", "Approve", "btn primary sm"],
      ["pin", "Pin", "btn secondary sm"],
      ["disable", "Disable", "btn secondary sm"],
    ]) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = btnCls;
      b.textContent = lbl;
      if ((act === "approve" && pat.status === "active") || (act === "pin" && pat.status === "pinned") || (act === "disable" && pat.status === "disabled")) {
        b.disabled = true;
      }
      b.onclick = () => stylePatternAction(pat.pattern_id, act);
      actions.appendChild(b);
    }
    card.appendChild(actions);
    listEl.appendChild(card);
  }
  renderStyleObservations((data && data.observations) || []);
}

function renderStyleObservations(observations) {
  const listEl = document.getElementById("style-obs-list");
  const countEl = document.getElementById("style-obs-count");
  if (!listEl || !countEl) return;
  const rows = Array.isArray(observations) ? observations : [];
  countEl.textContent = String(rows.length);
  listEl.innerHTML = "";
  if (!rows.length) {
    const empty = document.createElement("div");
    empty.className = "subtitle";
    empty.textContent = "No fresh outlier observations yet. Click Scout Styles to scan your watchlist.";
    listEl.appendChild(empty);
    return;
  }
  for (const obs of rows) {
    const vid = String(obs.video_id || "").trim();
    const validVid = /^[A-Za-z0-9_-]{11}$/.test(vid);
    const card = document.createElement("div");
    card.className = "row";
    card.style.justifyContent = "space-between";
    card.style.alignItems = "flex-start";
    card.style.gap = "8px";
    card.style.padding = "8px 10px";
    card.style.borderRadius = "8px";
    card.style.background = "rgba(15,23,42,0.45)";

    const left = document.createElement("div");
    left.style.flex = "1";
    left.style.minWidth = "180px";
    const titleDiv = document.createElement("div");
    titleDiv.style.fontSize = "12.5px";
    titleDiv.style.fontWeight = "600";
    const chLabel = obs.channel_name || obs.channel_handle || "YouTube";
    titleDiv.textContent = obs.video_title ? `${obs.video_title}` : `${chLabel} · Video ${vid}`;
    left.appendChild(titleDiv);

    const subDiv = document.createElement("div");
    subDiv.className = "subtitle";
    subDiv.style.fontSize = "11.5px";
    const durSec = Number(obs.duration_seconds || 0);
    const durLbl = durSec >= 60 ? `${Math.floor(durSec / 60)}m ${String(durSec % 60).padStart(2, "0")}s` : `${durSec}s`;
    const viewsLbl = Number(obs.view_count || 0).toLocaleString();
    subDiv.textContent = `${chLabel} · ${viewsLbl} views · ${obs.outlier_ratio || 0}x median · ${durLbl} · ${obs.format_cohort || "16:9"}`;
    left.appendChild(subDiv);

    const chips = document.createElement("div");
    chips.className = "badges";
    chips.style.marginTop = "4px";
    const chipItems = [
      `appeal ${obs.appeal_score || 0}/100`,
      obs.inferred_layout ? `layout: ${obs.inferred_layout}` : "",
      obs.canvas_mode ? `canvas: ${obs.canvas_mode}` : "",
      obs.thumb_word_count ? `thumb ${obs.thumb_word_count}w` : "",
      obs.chapter_count ? `${obs.chapter_count} ch` + (obs.avg_chapter_seconds ? ` (~${obs.avg_chapter_seconds}s)` : "") : "",
    ].filter(Boolean);
    for (const cText of chipItems) {
      const sp = document.createElement("span");
      sp.className = "pill";
      sp.textContent = cText;
      chips.appendChild(sp);
    }
    left.appendChild(chips);
    card.appendChild(left);

    if (validVid) {
      const link = document.createElement("a");
      link.className = "btn secondary sm";
      link.href = `https://www.youtube.com/watch?v=${vid}`;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "Watch on YouTube";
      card.appendChild(link);
    }
    listEl.appendChild(card);
  }
}

function renderStyleWatchlist(channels) {
  const listEl = document.getElementById("style-watchlist-list");
  const countEl = document.getElementById("style-watchlist-count");
  const rows = Array.isArray(channels) ? channels : [];
  countEl.textContent = String(rows.length);
  listEl.innerHTML = "";
  if (!rows.length) {
    const empty = document.createElement("div");
    empty.className = "subtitle";
    empty.textContent = "Watchlist is empty. Add a @handle / UC... ID or click Reset Defaults.";
    listEl.appendChild(empty);
    return;
  }
  for (const ch of rows) {
    const row = document.createElement("div");
    row.className = "row";
    row.style.justifyContent = "space-between";
    row.style.padding = "6px 8px";
    row.style.borderRadius = "8px";
    row.style.background = "rgba(15,23,42,0.45)";

    const left = document.createElement("div");
    left.style.fontSize = "12px";
    const idLabel = ch.handle || ch.channel_id || ch.channel_key;
    left.textContent = `${ch.name || idLabel} (${idLabel})` + (ch.median_views ? ` · med ${ch.median_views.toLocaleString()} views` : "");
    row.appendChild(left);

    const right = document.createElement("div");
    right.className = "row";
    right.style.gap = "6px";
    const toggleBtn = document.createElement("button");
    toggleBtn.type = "button";
    toggleBtn.className = "btn secondary sm";
    toggleBtn.textContent = ch.enabled ? "Pause" : "Enable";
    toggleBtn.onclick = () => watchlistAction("toggle", ch.channel_key);
    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn secondary sm";
    delBtn.textContent = "Remove";
    delBtn.onclick = () => watchlistAction("remove", ch.channel_key);
    right.appendChild(toggleBtn);
    right.appendChild(delBtn);
    row.appendChild(right);
    listEl.appendChild(row);
  }
}

async function refreshStylePlaybook() {
  const statusEl = document.getElementById("style-status");
  try {
    const [pbResp, wlResp] = await Promise.all([
      fetch("/api/style/playbook?status=" + encodeURIComponent(activeStyleFilter)),
      fetch("/api/style/watchlist"),
    ]);
    const pbData = await pbResp.json();
    if (pbResp.ok) {
      renderStylePlaybook(pbData);
      if (statusEl.textContent.startsWith("Failed to load") || statusEl.textContent.startsWith("Style playbook unavailable")) {
        statusEl.textContent = "";
      }
    } else {
      statusEl.textContent = "Style playbook unavailable: " + (pbData.error || pbResp.status);
    }
    if (wlResp.ok) {
      const wlData = await wlResp.json();
      renderStyleWatchlist(wlData.channels || []);
    }
  } catch (_err) {
    statusEl.textContent = "Failed to load style playbook.";
  }
}

async function runStyleScout() {
  const statusEl = document.getElementById("style-status");
  const btn = document.getElementById("btn-scout-style");
  btn.disabled = true;
  statusEl.textContent = "Scouting YouTube watchlist outliers (API-only, local ffmpeg+tesseract)...";
  try {
    const resp = await fetch("/api/style/scout", {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({ max_quota_units: 300, allow_search: false, use_llm: true })
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Style scout failed: " + (data.error || data.detail || resp.status);
      return;
    }
    statusEl.textContent = `Style scout complete: ${data.outliers_found || 0} outliers, ${data.patterns_proposed || 0} patterns (${data.quota_units_used || 0} quota units).`;
    await refreshStylePlaybook();
  } catch (_err) {
    statusEl.textContent = "Style scout request failed.";
  } finally {
    btn.disabled = false;
  }
}

async function stylePatternAction(patternId, action) {
  const statusEl = document.getElementById("style-status");
  try {
    const resp = await fetch(`/api/style/patterns/${encodeURIComponent(patternId)}/action`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({ action })
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Pattern update failed: " + (data.error || resp.status);
      return;
    }
    statusEl.textContent = `Pattern ${patternId} updated (${action}).`;
    await refreshStylePlaybook();
  } catch (_err) {
    statusEl.textContent = "Pattern action request failed.";
  }
}

async function saveStyleSettings() {
  const statusEl = document.getElementById("style-status");
  const enabled = document.getElementById("chk-style-auto-activate").checked;
  const threshold = parseInt(document.getElementById("inp-style-threshold").value, 10);
  const minSamples = parseInt(document.getElementById("inp-style-min-samples").value, 10);
  try {
    const resp = await fetch("/api/style/settings", {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({
        auto_activate_enabled: enabled,
        auto_activate_threshold: threshold,
        auto_activate_min_samples: minSamples,
      })
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Failed to save style policy: " + (data.error || resp.status);
      return;
    }
    statusEl.textContent = enabled
      ? `Auto-activation enabled (>= ${data.settings.auto_activate_threshold}, n>=${data.settings.auto_activate_min_samples}).`
      : "Manual review mode enabled (new patterns require Approve).";
    await refreshStylePlaybook();
  } catch (_err) {
    statusEl.textContent = "Failed to save style policy.";
  }
}

async function watchlistAction(action, identifier = "") {
  const statusEl = document.getElementById("style-status");
  const payload = { action };
  if (action === "add") {
    payload.identifier = document.getElementById("inp-watchlist-id").value.trim();
    payload.name = document.getElementById("inp-watchlist-name").value.trim();
    if (!payload.identifier) {
      statusEl.textContent = "Enter a @handle or UC... channel ID first.";
      return;
    }
  } else if (identifier) {
    payload.identifier = identifier;
  }
  try {
    const resp = await fetch("/api/style/watchlist", {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify(payload)
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Watchlist update failed: " + (data.error || resp.status);
      return;
    }
    if (action === "add") {
      document.getElementById("inp-watchlist-id").value = "";
      document.getElementById("inp-watchlist-name").value = "";
    }
    statusEl.textContent = `Watchlist updated (${action}).`;
    await refreshStylePlaybook();
  } catch (_err) {
    statusEl.textContent = "Watchlist request failed.";
  }
}

document.getElementById("style-filter").onchange = (ev) => {
  activeStyleFilter = ev.target.value || "all";
  refreshStylePlaybook().catch(() => {});
};
document.getElementById("btn-scout-style").onclick = () => runStyleScout();
document.getElementById("btn-refresh-style").onclick = () => refreshStylePlaybook().catch(() => {});
document.getElementById("btn-save-style-settings").onclick = () => saveStyleSettings();
document.getElementById("btn-watchlist-add").onclick = () => watchlistAction("add");
document.getElementById("btn-watchlist-reset").onclick = () => watchlistAction("reset_defaults");

(async function boot() {
  await loadDefaults();
  const initialJob = parseJobIdFromPath();
  if (initialJob) selectedJobId = initialJob;
  await Promise.all([refreshJobs(), refreshTopics().catch(() => {}), refreshStylePlaybook().catch(() => {})]);
  if (initialJob) await selectJob(initialJob, false);
})().catch(() => { document.getElementById("studio-meta").textContent = "Failed to load Studio API"; });
</script>
</body>
</html>
"""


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


class StudioHandler(BaseHTTPRequestHandler):
    """HTTP handler for Video Factory Studio UI, APIs, media Range streaming, and Telegram notify."""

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
        if hmac.compare_digest(provided, srv.bridge_token):
            return True
        self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
        return False

    def _require_ui_or_token(self) -> bool:
        srv: StudioHTTPServer = self.server  # type: ignore[assignment]
        if srv.ui_enabled:
            return True
        return self._require_bridge_token()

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

    def _handle_job_start(self, body: dict[str, Any]) -> None:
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
            raw_dur = effective_overrides.get("target_duration_seconds")
            if type(raw_dur) is not int or not 45 <= raw_dur <= 90:
                effective_overrides["target_duration_seconds"] = 60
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
                effective_overrides["aspect_ratio"] = "9:16"
                effective_overrides.setdefault("captions_enabled", True)
                raw_dur = effective_overrides.get("target_duration_seconds")
                if type(raw_dur) is not int or not 45 <= raw_dur <= 90:
                    effective_overrides["target_duration_seconds"] = 60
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
            if requested_aspect_ratio == "9:16":
                mark_topic_short_queued(db_path, topic_id, short_job_id=job_id)
            else:
                mark_topic_queued(db_path, topic_id, job_id=job_id)
        except (TopicScoutError, OSError, sqlite3.Error):
            pass
        if regenerate:
            log_job_event(
                None,
                job_id or previous_job_id,
                "studio_topic_regenerate_queued",
                level="INFO",
                stage="studio",
                message=f"Queued fresh {requested_aspect_ratio} regeneration from topic {topic_id} (previous={previous_job_id or 'none'}) -> {job_id or 'pending'}",
                service="video-factory-studio",
            )
        resp_body: dict[str, Any] = {
            "ok": True,
            "topic_id": topic_id,
            "job_id": job_id,
            "aspect_ratio": requested_aspect_ratio,
            "angle_mode": "public" if use_public_angle else "technical",
            "regenerated": regenerate,
            "status": str(resp_payload.get("status") or "queued"),
            "preview_url": f"{srv.public_url}/jobs/{job_id}" if job_id else srv.public_url,
        }
        if regenerate and previous_job_id:
            resp_body["previous_job_id"] = previous_job_id
        self._send_json(HTTPStatus.OK, resp_body)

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
        if path == "/api/jobs/start":
            self._handle_job_start(body)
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
