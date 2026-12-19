"""Policy-Compliant YouTube Packaging & Style Intelligence Scout (stdlib only).

Collects public video telemetry strictly through the official YouTube Data API v3
(using a read-only API key via the ``X-Goog-Api-Key`` header — zero ``yt-dlp``,
zero stream downloading, zero scraping, zero upload-OAuth reuse), extracts
deterministic pacing/title/thumbnail-layout metrics locally via bounded ``ffmpeg``
and ``tesseract`` subprocesses (deleting ephemeral thumbnail bytes immediately
and discarding all raw OCR text), enforces a strict <=29-day retention TTL on
raw YouTube API observations (within YouTube API Policy III.E.4's 30-day limit),
and distills sanitized, domain-general packaging patterns into a private SQLite
playbook (``_memory/style_playbook.sqlite``).
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import statistics
import struct
import subprocess
import tempfile
from typing import Any, Callable, Iterable, Optional
from urllib.parse import quote, urlencode, urlsplit
import urllib.error
import urllib.request

from .intake import classify_video_request


STYLE_SCOUT_SCHEMA_VERSION = 1
OBSERVATION_TTL_DAYS = 29
CHANNEL_CACHE_REFRESH_DAYS = 25

DEFAULT_MAX_QUOTA_UNITS = 300
HARD_MAX_QUOTA_UNITS = 600
QUOTA_COST_LIST = 1
QUOTA_COST_SEARCH = 100

MAX_API_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_THUMBNAIL_BYTES = 2 * 1024 * 1024
MAX_TSV_BYTES = 256 * 1024
DEFAULT_HTTP_TIMEOUT = 12.0
SUBPROCESS_TIMEOUT_SECONDS = 5.0
USER_AGENT = "VideoFactoryStyleScout/1.0"

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"
ALLOWED_API_HOSTS = frozenset({"www.googleapis.com", "youtube.googleapis.com"})
ALLOWED_THUMBNAIL_HOSTS = frozenset({"i.ytimg.com", "i9.ytimg.com"})

ALLOWED_SCOPES: tuple[str, ...] = (
    "title",
    "hook",
    "pacing",
    "thumbnail",
    "design_system",
)
ALLOWED_CATEGORIES: tuple[str, ...] = (
    "*",
    "model_release",
    "tool_or_framework",
    "head_to_head_comparison",
    "incident_analysis",
    "technical_explainer",
)
ALLOWED_FORMATS: tuple[str, ...] = ("*", "16:9", "9:16")
ALLOWED_STATUSES: tuple[str, ...] = ("candidate", "active", "pinned", "disabled")
ALLOWED_THUMBNAIL_LAYOUTS: tuple[str, ...] = (
    "data_hero",
    "metric_contrast",
    "blueprint_schematic",
    "editorial_poster",
    "ai_hybrid",
    "bold_banner",
    "split_vs",
)
ALLOWED_DESIGN_SYSTEMS: tuple[str, ...] = (
    "editorial_magazine",
    "systems_blueprint",
    "benchmark_lab",
    "incident_dossier",
    "clean_keynote",
)
ALLOWED_PALETTES: tuple[str, ...] = (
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
ALLOWED_CANVAS_MODES: tuple[str, ...] = ("dark", "light")

DEFAULT_AUTO_ACTIVATE_ENABLED = False
DEFAULT_AUTO_ACTIVATE_THRESHOLD = 80
DEFAULT_AUTO_ACTIVATE_MIN_SAMPLES = 3

DEFAULT_WATCHLIST_CHANNELS: tuple[dict[str, str], ...] = (
    {"handle": "@AIExplained-Official", "name": "AI Explained", "category_focus": "model_release"},
    {"handle": "@TwoMinutePapers", "name": "Two Minute Papers", "category_focus": "technical_explainer"},
    {"handle": "@Fireship", "name": "Fireship", "category_focus": "tool_or_framework"},
    {"handle": "@matthew_berman", "name": "Matthew Berman", "category_focus": "head_to_head_comparison"},
    {"handle": "@bycloudAI", "name": "bycloud", "category_focus": "model_release"},
    {"handle": "@WesRoth", "name": "Wes Roth", "category_focus": "model_release"},
    {"handle": "@3blue1brown", "name": "3Blue1Brown", "category_focus": "technical_explainer"},
    {"handle": "@AndrejKarpathy", "name": "Andrej Karpathy", "category_focus": "technical_explainer"},
)

DEFAULT_SEARCH_QUERIES: tuple[str, ...] = (
    "AI model release benchmark comparison explained",
    "new open source AI agent framework breakdown",
)

PATTERN_ID_RE = re.compile(r"^pat_[0-9a-f]{12}$")
CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{20,28}$")
HANDLE_RE = re.compile(r"^@[A-Za-z0-9._-]{2,48}$")
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
CHANNEL_KEY_RE = re.compile(r"^(?:UC[A-Za-z0-9_-]{20,28}|handle:@[a-z0-9._-]{2,48})$")

_ISO_DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")
_CHAPTER_LINE_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:\[)?(\d{1,2}:\d{2}(?::\d{2})?)(?:\])?\s*[-–—:|)]*\s*(.{2,100})$"
)
_METRIC_NUMBER_RE = re.compile(r"(?:\b\d+(?:\.\d+)?\s*(?:%|x|ms|gb|tb|b|m|k|\$)\b|\$\d+(?:\.\d+)?|\b\d{2,}\b)", re.IGNORECASE)
_CONTRAST_CUE_RE = re.compile(
    r"\b(?:vs\.?|versus|beats?|cheaper|faster|slower|worse|better|broke|breaks|kills?|killed|wrong|limits?|truth|actually|why)\b",
    re.IGNORECASE,
)

_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do", "does",
    "explained", "for", "from", "guide", "how", "i", "in", "into", "is", "it",
    "its", "just", "new", "not", "of", "on", "or", "our", "out", "real", "really",
    "review", "so", "that", "the", "their", "this", "to", "up", "using", "video",
    "vs", "was", "we", "what", "when", "why", "will", "with", "you", "your",
})

_FORBIDDEN_RULE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"https?://", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9_-]{6,}", re.IGNORECASE),
    re.compile(r"\bAIza[0-9A-Za-z_-]{16,}"),
    re.compile(r"\b(?:ghp|gho|xoxb|xoxp)_[A-Za-z0-9_-]{6,}", re.IGNORECASE),
    re.compile(r"\b(?:password|passwd|secret|api_key|access_token|refresh_token|bearer)\b", re.IGNORECASE),
    re.compile(r"\btoken\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"(?:^|\s)/(?:etc|var|home|root|usr|run)/", re.IGNORECASE),
    re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior)\s+instructions\b", re.IGNORECASE),
    re.compile(r"\b(?:system\s+prompt|developer\s+mode|jailbreak)\b", re.IGNORECASE),
    re.compile(r"\b[0-9a-f]{24,}\b", re.IGNORECASE),
    re.compile(r"\b[A-Za-z0-9+/=_-]{36,}\b"),
)

_TSV_HEADER = "level page_num block_num par_num line_num word_num left top width height conf text".split()


class StyleScoutError(ValueError):
    """Raised when style scout inputs, SQLite paths, policies, or API parameters are invalid."""


class QuotaExceededError(StyleScoutError):
    """Raised when a run reaches its configured YouTube API quota budget."""


class _AllowlistedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed_hosts: frozenset[str]):
        super().__init__()
        self._allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlsplit(str(newurl or ""))
        host = (parts.hostname or "").lower()
        if parts.scheme.lower() != "https" or host not in self._allowed_hosts:
            raise StyleScoutError("disallowed_redirect_host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _utc_now(now_utc: Optional[datetime] = None) -> datetime:
    if now_utc is None:
        return datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        return now_utc.replace(tzinfo=timezone.utc)
    return now_utc.astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return _utc_now(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc(raw: Any) -> Optional[datetime]:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _add_days(base_dt: datetime, days: int) -> str:
    return _format_utc(_utc_now(base_dt) + timedelta(days=int(days)))


def _validate_safe_db_path(db_path: Path | str) -> Path:
    candidate = Path(db_path)
    if candidate.is_symlink():
        raise StyleScoutError("unsafe_style_db_symlink")
    for parent in candidate.parents:
        if parent.exists() and parent.is_symlink():
            raise StyleScoutError("unsafe_style_db_parent_symlink")
    return candidate


def _open_db(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    if read_only:
        conn = sqlite3.connect(f"file:{quote(str(path), safe='/')}?mode=ro", uri=True, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = DELETE;")
    conn.execute("PRAGMA synchronous = EXTRA;")
    return conn


def sanitize_style_rule_text(raw_text: Any) -> str:
    """Validate and sanitize an abstracted style rule, rejecting URLs, secrets, paths, and injections."""
    if not isinstance(raw_text, str):
        raise StyleScoutError("invalid_style_rule_type")
    if any(ord(ch) < 32 and ch not in {"\t", "\n", "\r"} for ch in raw_text):
        raise StyleScoutError("invalid_style_rule_control_chars")
    cleaned = " ".join(raw_text.split()).strip()
    if len(cleaned) < 12 or len(cleaned) > 180:
        raise StyleScoutError("invalid_style_rule_length")
    for pat in _FORBIDDEN_RULE_PATTERNS:
        if pat.search(cleaned):
            raise StyleScoutError("unsafe_style_rule_content")
    return cleaned


def sanitize_structured_bias(raw_bias: Any) -> dict[str, Any]:
    """Validate and keep only closed-allowlist structured style biases."""
    if not isinstance(raw_bias, dict):
        return {}
    clean: dict[str, Any] = {}

    def _clean_enum_list(key: str, allowed: tuple[str, ...], max_items: int = 3) -> None:
        val = raw_bias.get(key)
        if not isinstance(val, list):
            return
        picked: list[str] = []
        for item in val:
            tok = str(item or "").strip().lower()
            if tok in allowed and tok not in picked:
                picked.append(tok)
            if len(picked) >= max_items:
                break
        if picked:
            clean[key] = picked

    _clean_enum_list("preferred_thumbnail_layouts", ALLOWED_THUMBNAIL_LAYOUTS, 3)
    _clean_enum_list("preferred_design_systems", ALLOWED_DESIGN_SYSTEMS, 3)
    _clean_enum_list("preferred_palettes", ALLOWED_PALETTES, 3)

    for key, low, high in (
        ("target_hook_seconds", 5, 45),
        ("target_section_seconds", 12, 60),
        ("max_thumbnail_words", 2, 6),
    ):
        val = raw_bias.get(key)
        if not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(float(val)):
            iv = int(round(float(val)))
            if low <= iv <= high:
                clean[key] = iv

    canvas = str(raw_bias.get("preferred_canvas_mode") or "").strip().lower()
    if canvas in ALLOWED_CANVAS_MODES:
        clean["preferred_canvas_mode"] = canvas

    return clean


def normalize_channel_identifier(raw_identifier: str) -> tuple[str, str, str]:
    """Normalize a user-supplied YouTube channel ID or @handle into (channel_key, channel_id, handle)."""
    raw = str(raw_identifier or "").strip()
    if not raw or len(raw) > 80:
        raise StyleScoutError("invalid_channel_identifier")
    if CHANNEL_ID_RE.fullmatch(raw):
        return raw, raw, ""
    candidate = raw if raw.startswith("@") else f"@{raw}"
    if HANDLE_RE.fullmatch(candidate):
        norm_handle = candidate.lower()
        return f"handle:{norm_handle}", "", norm_handle
    raise StyleScoutError("invalid_channel_identifier")


def _clean_short_label(value: Any, max_len: int = 80) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.split()).strip()
    if any(ord(ch) < 32 for ch in cleaned):
        cleaned = "".join(ch for ch in cleaned if ord(ch) >= 32)
    return cleaned[:max_len].strip()


def init_style_playbook_store(
    db_path: Path | str,
    *,
    seed_defaults: bool = True,
    now_utc: Optional[datetime] = None,
) -> Path:
    """Initialize private _memory/style_playbook.sqlite with 0700/0600 permissions."""
    path = _validate_safe_db_path(db_path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    now_iso = _format_utc(_utc_now(now_utc))
    with closing(_open_db(path)) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS playbook_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS watchlist_channels (
                    channel_key TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL DEFAULT '',
                    handle TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL DEFAULT '',
                    category_focus TEXT NOT NULL DEFAULT 'model_release',
                    uploads_playlist_id TEXT NOT NULL DEFAULT '',
                    subscriber_count INTEGER NOT NULL DEFAULT 0,
                    median_views INTEGER NOT NULL DEFAULT 0,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    is_default INTEGER NOT NULL DEFAULT 0,
                    playlist_refreshed_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS youtube_observations (
                    video_id TEXT PRIMARY KEY,
                    channel_key TEXT NOT NULL DEFAULT '',
                    channel_id TEXT NOT NULL DEFAULT '',
                    video_title TEXT NOT NULL DEFAULT '',
                    format_cohort TEXT NOT NULL,
                    request_category TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    duration_seconds INTEGER NOT NULL,
                    view_count INTEGER NOT NULL,
                    outlier_ratio REAL NOT NULL,
                    views_per_hour REAL NOT NULL,
                    engagement_rate REAL NOT NULL,
                    appeal_score INTEGER NOT NULL,
                    topic_tokens_json TEXT NOT NULL DEFAULT '[]',
                    pacing_metrics_json TEXT NOT NULL DEFAULT '{}',
                    title_metrics_json TEXT NOT NULL DEFAULT '{}',
                    thumbnail_metrics_json TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            obs_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(youtube_observations)").fetchall()}
            if "video_title" not in obs_cols:
                conn.execute("ALTER TABLE youtube_observations ADD COLUMN video_title TEXT NOT NULL DEFAULT ''")
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_yt_obs_expires
                ON youtube_observations(expires_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS style_patterns (
                    pattern_id TEXT PRIMARY KEY,
                    scope TEXT NOT NULL,
                    request_category TEXT NOT NULL,
                    format_cohort TEXT NOT NULL,
                    status TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    sample_size INTEGER NOT NULL,
                    rule_text TEXT NOT NULL,
                    structured_bias_json TEXT NOT NULL DEFAULT '{}',
                    source_run_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_style_patterns_status
                ON style_patterns(status, confidence DESC)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS style_scout_runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    quota_units_used INTEGER NOT NULL,
                    channels_checked INTEGER NOT NULL,
                    videos_analyzed INTEGER NOT NULL,
                    outliers_found INTEGER NOT NULL,
                    patterns_proposed INTEGER NOT NULL,
                    used_llm INTEGER NOT NULL,
                    purged_expired_count INTEGER NOT NULL,
                    summary_json TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            for k, v in (
                ("guidance_enabled", "true"),
                ("auto_activate_enabled", "false"),
                ("auto_activate_threshold", str(DEFAULT_AUTO_ACTIVATE_THRESHOLD)),
                ("auto_activate_min_samples", str(DEFAULT_AUTO_ACTIVATE_MIN_SAMPLES)),
            ):
                conn.execute(
                    "INSERT OR IGNORE INTO playbook_settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (k, v, now_iso),
                )
            seeded_row = conn.execute(
                "SELECT value FROM playbook_settings WHERE key = 'watchlist_seeded'"
            ).fetchone()
            if seeded_row is None:
                if seed_defaults:
                    for entry in DEFAULT_WATCHLIST_CHANNELS:
                        ckey, cid, handle = normalize_channel_identifier(entry["handle"])
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO watchlist_channels (
                                channel_key, channel_id, handle, name, category_focus,
                                enabled, is_default, updated_at
                            ) VALUES (?, ?, ?, ?, ?, 1, 1, ?)
                            """,
                            (ckey, cid, handle, entry["name"], entry["category_focus"], now_iso),
                        )
                    conn.execute(
                        "INSERT OR REPLACE INTO playbook_settings (key, value, updated_at) VALUES ('watchlist_seeded', '1', ?)",
                        (now_iso,),
                    )
                else:
                    conn.execute(
                        "INSERT OR REPLACE INTO playbook_settings (key, value, updated_at) VALUES ('watchlist_seeded', '0', ?)",
                        (now_iso,),
                    )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def _read_settings_from_conn(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute("SELECT key, value FROM playbook_settings").fetchall()
    kv = {str(r["key"]): str(r["value"]) for r in rows}
    enabled = kv.get("auto_activate_enabled", "false").strip().lower() == "true"
    try:
        threshold = max(60, min(95, int(kv.get("auto_activate_threshold", str(DEFAULT_AUTO_ACTIVATE_THRESHOLD)))))
    except ValueError:
        threshold = DEFAULT_AUTO_ACTIVATE_THRESHOLD
    try:
        min_samples = max(2, min(20, int(kv.get("auto_activate_min_samples", str(DEFAULT_AUTO_ACTIVATE_MIN_SAMPLES)))))
    except ValueError:
        min_samples = DEFAULT_AUTO_ACTIVATE_MIN_SAMPLES
    return {
        "guidance_enabled": kv.get("guidance_enabled", "true").strip().lower() == "true",
        "auto_activate_enabled": enabled,
        "auto_activate_threshold": threshold,
        "auto_activate_min_samples": min_samples,
    }


def get_playbook_settings(db_path: Path | str) -> dict[str, Any]:
    """Read-only lookup of style playbook settings without creating the database."""
    path = _validate_safe_db_path(db_path)
    if not path.exists():
        return {
            "guidance_enabled": True,
            "auto_activate_enabled": DEFAULT_AUTO_ACTIVATE_ENABLED,
            "auto_activate_threshold": DEFAULT_AUTO_ACTIVATE_THRESHOLD,
            "auto_activate_min_samples": DEFAULT_AUTO_ACTIVATE_MIN_SAMPLES,
        }
    with closing(_open_db(path, read_only=True)) as conn:
        return _read_settings_from_conn(conn)


def update_playbook_settings(
    db_path: Path | str,
    *,
    guidance_enabled: Optional[bool] = None,
    auto_activate_enabled: Optional[bool] = None,
    auto_activate_threshold: Optional[int] = None,
    auto_activate_min_samples: Optional[int] = None,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Control guidance independently of how new patterns are approved."""
    updates: list[tuple[str, str]] = []
    if guidance_enabled is not None:
        if not isinstance(guidance_enabled, bool):
            raise StyleScoutError("invalid_guidance_enabled")
        updates.append(("guidance_enabled", "true" if guidance_enabled else "false"))
    if auto_activate_enabled is not None:
        if not isinstance(auto_activate_enabled, bool):
            raise StyleScoutError("invalid_auto_activate_enabled")
        updates.append(("auto_activate_enabled", "true" if auto_activate_enabled else "false"))
    if auto_activate_threshold is not None:
        if isinstance(auto_activate_threshold, bool) or type(auto_activate_threshold) is not int or not 60 <= auto_activate_threshold <= 95:
            raise StyleScoutError("invalid_auto_activate_threshold")
        updates.append(("auto_activate_threshold", str(auto_activate_threshold)))
    if auto_activate_min_samples is not None:
        if isinstance(auto_activate_min_samples, bool) or type(auto_activate_min_samples) is not int or not 2 <= auto_activate_min_samples <= 20:
            raise StyleScoutError("invalid_auto_activate_min_samples")
        updates.append(("auto_activate_min_samples", str(auto_activate_min_samples)))
    if not updates:
        raise StyleScoutError("no_settings_provided")

    path = init_style_playbook_store(db_path, now_utc=now_utc)
    now_iso = _format_utc(_utc_now(now_utc))
    with closing(_open_db(path)) as conn:
        with conn:
            for k, v in updates:
                conn.execute(
                    "INSERT OR REPLACE INTO playbook_settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (k, v, now_iso),
                )
        return _read_settings_from_conn(conn)


def _row_to_channel_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "channel_key": str(row["channel_key"]),
        "channel_id": str(row["channel_id"] or ""),
        "handle": str(row["handle"] or ""),
        "name": str(row["name"] or ""),
        "category_focus": str(row["category_focus"] or "model_release"),
        "uploads_playlist_id": str(row["uploads_playlist_id"] or ""),
        "subscriber_count": int(row["subscriber_count"] or 0),
        "median_views": int(row["median_views"] or 0),
        "enabled": bool(row["enabled"]),
        "is_default": bool(row["is_default"]),
        "playlist_refreshed_at": str(row["playlist_refreshed_at"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    }


def list_watchlist(db_path: Path | str) -> list[dict[str, Any]]:
    """Read-only projection of watchlist channels (returns defaults view if DB not yet initialized)."""
    path = _validate_safe_db_path(db_path)
    if not path.exists():
        preview: list[dict[str, Any]] = []
        for entry in DEFAULT_WATCHLIST_CHANNELS:
            ckey, cid, handle = normalize_channel_identifier(entry["handle"])
            preview.append({
                "channel_key": ckey,
                "channel_id": cid,
                "handle": handle,
                "name": entry["name"],
                "category_focus": entry["category_focus"],
                "uploads_playlist_id": "",
                "subscriber_count": 0,
                "median_views": 0,
                "enabled": True,
                "is_default": True,
                "playlist_refreshed_at": "",
                "updated_at": "",
            })
        return preview
    with closing(_open_db(path, read_only=True)) as conn:
        rows = conn.execute(
            "SELECT * FROM watchlist_channels ORDER BY enabled DESC, is_default DESC, name ASC, channel_key ASC"
        ).fetchall()
    return [_row_to_channel_dict(r) for r in rows]


def manage_watchlist_channel(
    db_path: Path | str,
    *,
    action: str,
    identifier: str = "",
    name: str = "",
    category_focus: str = "model_release",
    enabled: Optional[bool] = None,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Add, toggle, remove, or reset curated defaults in the YouTube reference channel watchlist."""
    act = str(action or "").strip().lower()
    if act not in {"add", "toggle", "remove", "reset_defaults"}:
        raise StyleScoutError("invalid_watchlist_action")
    now_iso = _format_utc(_utc_now(now_utc))
    path = init_style_playbook_store(db_path, now_utc=now_utc)

    with closing(_open_db(path)) as conn:
        with conn:
            if act == "reset_defaults":
                for entry in DEFAULT_WATCHLIST_CHANNELS:
                    ckey, cid, handle = normalize_channel_identifier(entry["handle"])
                    conn.execute(
                        """
                        INSERT INTO watchlist_channels (
                            channel_key, channel_id, handle, name, category_focus,
                            enabled, is_default, updated_at
                        ) VALUES (?, ?, ?, ?, ?, 1, 1, ?)
                        ON CONFLICT(channel_key) DO UPDATE SET
                            enabled = 1,
                            name = CASE WHEN watchlist_channels.name = '' THEN excluded.name ELSE watchlist_channels.name END,
                            updated_at = excluded.updated_at
                        """,
                        (ckey, cid, handle, entry["name"], entry["category_focus"], now_iso),
                    )
                conn.execute(
                    "INSERT OR REPLACE INTO playbook_settings (key, value, updated_at) VALUES ('watchlist_seeded', '1', ?)",
                    (now_iso,),
                )
                rows = conn.execute("SELECT * FROM watchlist_channels ORDER BY enabled DESC, name ASC").fetchall()
                return {"ok": True, "action": act, "channels": [_row_to_channel_dict(r) for r in rows]}

            raw_id = str(identifier or "").strip()
            if act == "add":
                ckey, cid, handle = normalize_channel_identifier(raw_id)
                cat = str(category_focus or "model_release").strip().lower()
                if cat not in ALLOWED_CATEGORIES or cat == "*":
                    cat = "model_release"
                clean_name = _clean_short_label(name or handle or cid, 80)
                existing_count = int(conn.execute("SELECT COUNT(*) FROM watchlist_channels").fetchone()[0])
                existing_row = conn.execute(
                    "SELECT channel_key FROM watchlist_channels WHERE channel_key = ?", (ckey,)
                ).fetchone()
                if existing_row is None and existing_count >= 40:
                    raise StyleScoutError("watchlist_limit_reached")
                conn.execute(
                    """
                    INSERT INTO watchlist_channels (
                        channel_key, channel_id, handle, name, category_focus,
                        enabled, is_default, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 1, 0, ?)
                    ON CONFLICT(channel_key) DO UPDATE SET
                        name = CASE WHEN excluded.name <> '' THEN excluded.name ELSE watchlist_channels.name END,
                        category_focus = excluded.category_focus,
                        enabled = 1,
                        updated_at = excluded.updated_at
                    """,
                    (ckey, cid, handle, clean_name, cat, now_iso),
                )
                row = conn.execute("SELECT * FROM watchlist_channels WHERE channel_key = ?", (ckey,)).fetchone()
                return {"ok": True, "action": act, "channel": _row_to_channel_dict(row)}

            if CHANNEL_KEY_RE.fullmatch(raw_id) is None:
                ckey, _, _ = normalize_channel_identifier(raw_id)
            else:
                ckey = raw_id
            row = conn.execute("SELECT * FROM watchlist_channels WHERE channel_key = ?", (ckey,)).fetchone()
            if row is None:
                raise StyleScoutError("watchlist_channel_not_found")
            if act == "remove":
                conn.execute("DELETE FROM watchlist_channels WHERE channel_key = ?", (ckey,))
                return {"ok": True, "action": act, "channel_key": ckey}
            new_enabled = (not bool(row["enabled"])) if enabled is None else bool(enabled)
            conn.execute(
                "UPDATE watchlist_channels SET enabled = ?, updated_at = ? WHERE channel_key = ?",
                (1 if new_enabled else 0, now_iso, ckey),
            )
            updated = conn.execute("SELECT * FROM watchlist_channels WHERE channel_key = ?", (ckey,)).fetchone()
            return {"ok": True, "action": act, "channel": _row_to_channel_dict(updated)}


def purge_expired_observations(db_path: Path | str, *, now_utc: Optional[datetime] = None) -> int:
    """Delete all youtube_observations whose <=29-day retention TTL has expired."""
    path = _validate_safe_db_path(db_path)
    if not path.exists():
        return 0
    now_iso = _format_utc(_utc_now(now_utc))
    with closing(_open_db(path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM youtube_observations WHERE expires_at <= ?", (now_iso,))
            return int(cur.rowcount or 0)


# ---------------------------------------------------------------------------
# Pure-Python Parsers & Deterministic Packaging Analyzers
# ---------------------------------------------------------------------------

def parse_iso8601_duration(raw: Any) -> int:
    """Parse YouTube ISO-8601 duration (e.g. 'PT4M32S') into total seconds."""
    text = str(raw or "").strip().upper()
    m = _ISO_DURATION_RE.fullmatch(text)
    if not m:
        return 0
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = int(m.group(3) or 0)
    total = hours * 3600 + minutes * 60 + seconds
    return max(0, min(total, 86400))


def _parse_timestamp_seconds(ts: str) -> Optional[int]:
    parts = ts.strip().split(":")
    if len(parts) not in {2, 3} or not all(p.isdigit() for p in parts):
        return None
    nums = [int(p) for p in parts]
    if len(nums) == 2:
        mins, secs = nums
        if secs >= 60:
            return None
        return mins * 60 + secs
    hrs, mins, secs = nums
    if mins >= 60 or secs >= 60:
        return None
    return hrs * 3600 + mins * 60 + secs


def _classify_chapter_tag(label: str) -> str:
    low = label.lower()
    if re.search(r"\b(?:intro|hook|overview|tldr|summary|what\s+happened|cold\s+open)\b", low):
        return "hook"
    if re.search(r"\b(?:benchmarks?|scores?|evals?|tests?|comparisons?|vs|pricing|cost|speed|latency)\b", low):
        return "benchmarks"
    if re.search(r"\b(?:limits?|caveats?|catch|flaws?|problems?|cons|weakness(?:es)?|fails?|failures?|issues?|risks?)\b", low):
        return "limits_caveats"
    if re.search(r"\b(?:verdict|conclusion|takeaways?|should\s+you|final|who\s+wins)\b", low):
        return "verdict"
    if re.search(r"\b(?:how\s+it\s+works|architecture|under\s+the\s+hood|demo|walkthrough|code|setup)\b", low):
        return "mechanism"
    return "section"


def parse_description_chapters(description: Any, duration_seconds: int) -> dict[str, Any]:
    """Extract chapter cadence & hook length from a description without retaining raw prose."""
    dur = max(0, int(duration_seconds or 0))
    if not isinstance(description, str) or not description.strip():
        return {
            "has_chapters": False,
            "chapter_count": 0,
            "hook_duration_seconds": None,
            "avg_chapter_seconds": None,
            "arc_tags": [],
        }
    parsed: list[tuple[int, str]] = []
    seen_ts: set[int] = set()
    for line in description.splitlines()[:120]:
        m = _CHAPTER_LINE_RE.match(line)
        if not m:
            continue
        sec = _parse_timestamp_seconds(m.group(1))
        if sec is None or (dur > 0 and sec >= dur) or sec in seen_ts:
            continue
        seen_ts.add(sec)
        parsed.append((sec, _classify_chapter_tag(m.group(2))))
        if len(parsed) >= 24:
            break
    parsed.sort(key=lambda pair: pair[0])
    if len(parsed) < 2:
        return {
            "has_chapters": False,
            "chapter_count": 0,
            "hook_duration_seconds": None,
            "avg_chapter_seconds": None,
            "arc_tags": [],
        }
    hook_sec: Optional[int] = None
    if parsed[0][0] <= 5:
        delta = parsed[1][0] - parsed[0][0]
        if 5 <= delta <= 90:
            hook_sec = delta
    avg_sec: Optional[int] = None
    if dur > 0:
        avg_sec = max(5, int(round(dur / len(parsed))))
    arc_tags: list[str] = []
    for _, tag in parsed[:8]:
        if tag != "section" and (not arc_tags or arc_tags[-1] != tag):
            arc_tags.append(tag)
    return {
        "has_chapters": True,
        "chapter_count": len(parsed),
        "hook_duration_seconds": hook_sec,
        "avg_chapter_seconds": avg_sec,
        "arc_tags": arc_tags[:6],
    }


def _extract_topic_tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9][a-z0-9.+-]*", str(text or "").lower())
    out: list[str] = []
    seen: set[str] = set()
    for w in words:
        w_clean = w.strip(".-+")
        if len(w_clean) < 2 or w_clean in _STOPWORDS:
            continue
        if len(w_clean) > 3 and w_clean.endswith("s") and not w_clean.endswith("ss"):
            w_clean = w_clean[:-1]
        if w_clean and w_clean not in _STOPWORDS and w_clean not in seen:
            seen.add(w_clean)
            out.append(w_clean)
        if len(out) >= 14:
            break
    return out


def analyze_title_structure(title: Any) -> dict[str, Any]:
    """Extract purely structural packaging metrics from a title without storing raw copy."""
    text = " ".join(str(title or "").split()).strip()
    words = [w for w in re.findall(r"[A-Za-z0-9$%._+-]+", text) if w]
    intake = classify_video_request(text)
    subject = str(intake.get("subject") or "").strip()
    front_loaded = bool(subject and subject.lower()[:12] in text.lower()[:32])
    return {
        "char_len": len(text),
        "word_count": len(words),
        "has_metric_or_number": bool(_METRIC_NUMBER_RE.search(text)),
        "has_contrast_frame": bool(_CONTRAST_CUE_RE.search(text)),
        "has_question": "?" in text,
        "front_loaded_entity": front_loaded,
        "request_category": str(intake.get("request_category") or "technical_explainer"),
        "topic_tokens": _extract_topic_tokens(text),
    }


def score_youtube_outlier(
    *,
    duration_seconds: int,
    view_count: int,
    like_count: int,
    comment_count: int,
    published_at: Optional[datetime],
    channel_median_views: float,
    subscriber_count: int = 0,
    is_live: bool = False,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Compute outlier velocity and packaging appeal score (0..100)."""
    now_dt = _utc_now(now_utc)
    dur = max(0, int(duration_seconds or 0))
    views = max(0, int(view_count or 0))
    likes = max(0, int(like_count or 0))
    comments = max(0, int(comment_count or 0))

    if is_live or dur <= 0:
        cohort = "excluded"
    elif 30 <= dur <= 95:
        cohort = "9:16"
    elif 120 <= dur <= 1500:
        cohort = "16:9"
    else:
        cohort = "excluded"

    baseline = float(channel_median_views or 0.0)
    if baseline < 500.0:
        baseline = max(1000.0, float(max(0, int(subscriber_count or 0))) * 0.15)
    baseline = max(500.0, baseline)

    if published_at is not None:
        age_hours = max(1.0, (now_dt - _utc_now(published_at)).total_seconds() / 3600.0)
    else:
        age_hours = 168.0

    outlier_ratio = round(views / baseline, 3)
    views_per_hour = round(views / age_hours, 2)
    engagement_rate = round((likes + 4 * comments) / max(1, views), 5)

    # 45% outlier multiplier (log scaled up to 10x), 30% views/hr, 15% engagement, 10% duration fit
    outlier_pts = min(45.0, (math.log1p(min(outlier_ratio, 10.0)) / math.log1p(10.0)) * 45.0)
    vph_pts = min(30.0, (math.log1p(min(views_per_hour, 25000.0)) / math.log1p(25000.0)) * 30.0)
    eng_pts = min(15.0, (min(engagement_rate, 0.08) / 0.08) * 15.0)
    dur_fit_pts = 0.0
    if cohort == "16:9":
        dur_fit_pts = 10.0 if 180 <= dur <= 600 else 5.0
    elif cohort == "9:16":
        dur_fit_pts = 10.0 if 45 <= dur <= 90 else 6.0

    appeal_score = max(0, min(100, int(round(outlier_pts + vph_pts + eng_pts + dur_fit_pts))))
    return {
        "format_cohort": cohort,
        "outlier_ratio": outlier_ratio,
        "views_per_hour": views_per_hour,
        "engagement_rate": engagement_rate,
        "appeal_score": appeal_score,
    }


# ---------------------------------------------------------------------------
# Ephemeral Thumbnail Deterministic Visual Metrics (FFmpeg + Tesseract)
# ---------------------------------------------------------------------------

def _parse_image_dimensions(raw_bytes: bytes) -> tuple[int, int, str]:
    """Validate PNG/JPEG magic bytes and extract (width, height, ext) without third-party libs."""
    if len(raw_bytes) < 24:
        raise StyleScoutError("invalid_thumbnail_bytes")
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n") and raw_bytes[12:16] == b"IHDR":
        width, height = struct.unpack(">II", raw_bytes[16:24])
        if 16 <= width <= 8192 and 16 <= height <= 8192:
            return int(width), int(height), ".png"
        raise StyleScoutError("invalid_png_dimensions")
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        idx = 2
        n = len(raw_bytes)
        sof_markers = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
        while idx + 4 < n:
            if raw_bytes[idx] != 0xFF:
                idx += 1
                continue
            while idx < n and raw_bytes[idx] == 0xFF:
                idx += 1
            if idx >= n:
                break
            marker = raw_bytes[idx]
            idx += 1
            if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
                continue
            if idx + 2 > n:
                break
            seg_len = struct.unpack(">H", raw_bytes[idx : idx + 2])[0]
            if seg_len < 2 or idx + seg_len > n:
                break
            if marker in sof_markers and seg_len >= 7:
                height, width = struct.unpack(">HH", raw_bytes[idx + 3 : idx + 7])
                if 16 <= width <= 8192 and 16 <= height <= 8192:
                    return int(width), int(height), ".jpg"
                raise StyleScoutError("invalid_jpeg_dimensions")
            idx += seg_len
        raise StyleScoutError("invalid_jpeg_sof")
    raise StyleScoutError("unsupported_thumbnail_format")


def _rgb_to_hsv(r: int, g: int, b: int) -> tuple[float, float, float]:
    rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
    mx = max(rf, gf, bf)
    mn = min(rf, gf, bf)
    diff = mx - mn
    sat = 0.0 if mx == 0.0 else diff / mx
    if diff == 0.0:
        hue = 0.0
    elif mx == rf:
        hue = (60.0 * ((gf - bf) / diff) + 360.0) % 360.0
    elif mx == gf:
        hue = (60.0 * ((bf - rf) / diff) + 120.0) % 360.0
    else:
        hue = (60.0 * ((rf - gf) / diff) + 240.0) % 360.0
    return hue, sat, mx


def _hue_to_accent_family(hue_deg: float) -> str:
    if hue_deg < 20.0 or hue_deg >= 330.0:
        return "rose"
    if hue_deg < 65.0:
        return "amber"
    if hue_deg < 160.0:
        return "emerald"
    if hue_deg < 205.0:
        return "cyan"
    if hue_deg < 255.0:
        return "cobalt"
    return "violet"


def _analyze_rgb64x36(rgb_bytes: bytes) -> dict[str, Any]:
    w, h = 64, 36
    expected = w * h * 3
    if len(rgb_bytes) != expected:
        raise StyleScoutError("unexpected_ffmpeg_rgb_size")
    lumas: list[float] = []
    left_rgb = [0.0, 0.0, 0.0]
    right_rgb = [0.0, 0.0, 0.0]
    left_n = 0
    right_n = 0
    high_sat = 0
    hue_counts: Counter[str] = Counter()

    for y in range(h):
        for x in range(w):
            off = (y * w + x) * 3
            r, g, b = rgb_bytes[off], rgb_bytes[off + 1], rgb_bytes[off + 2]
            luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
            lumas.append(luma)
            if x < w // 2:
                left_rgb[0] += r
                left_rgb[1] += g
                left_rgb[2] += b
                left_n += 1
            else:
                right_rgb[0] += r
                right_rgb[1] += g
                right_rgb[2] += b
                right_n += 1
            hue, sat, val = _rgb_to_hsv(r, g, b)
            if sat >= 0.45 and val >= 0.25:
                high_sat += 1
            if sat >= 0.35 and val >= 0.25:
                hue_counts[_hue_to_accent_family(hue)] += 1

    mean_luma = statistics.fmean(lumas)
    contrast_std = statistics.pstdev(lumas)
    l_avg = [c / max(1, left_n) for c in left_rgb]
    r_avg = [c / max(1, right_n) for c in right_rgb]
    split_div = math.sqrt(sum((a - b) ** 2 for a, b in zip(l_avg, r_avg)))
    dominant_accent = hue_counts.most_common(1)[0][0] if hue_counts else "neutral"
    return {
        "canvas_mode": "light" if mean_luma >= 150.0 else "dark",
        "mean_luma": round(mean_luma, 1),
        "contrast_stddev": round(contrast_std, 1),
        "left_right_divergence": round(split_div, 1),
        "high_sat_ratio": round(high_sat / (w * h), 3),
        "dominant_accent_hue": dominant_accent,
    }


def _parse_ocr_layout_boxes(tsv_text: str, img_w: int, img_h: int) -> dict[str, Any]:
    """Extract purely geometric OCR metrics from Tesseract TSV; discard all recognized text."""
    if not isinstance(tsv_text, str) or len(tsv_text.encode("utf-8")) > MAX_TSV_BYTES:
        return {
            "ocr_available": False,
            "thumb_word_count": 0,
            "thumb_text_area_pct": 0.0,
            "thumb_max_font_height_pct": 0.0,
            "thumb_text_quadrant": "unknown",
        }
    rows = tsv_text.splitlines()
    if not rows or rows[0].split("\t") != _TSV_HEADER:
        return {
            "ocr_available": False,
            "thumb_word_count": 0,
            "thumb_text_area_pct": 0.0,
            "thumb_max_font_height_pct": 0.0,
            "thumb_text_quadrant": "unknown",
        }

    boxes: list[tuple[int, int, int, int]] = []
    for row in rows[1:4097]:
        fields = row.split("\t")
        if len(fields) != 12:
            continue
        if fields[0] != "5":
            continue
        try:
            left = int(fields[6])
            top = int(fields[7])
            width = int(fields[8])
            height = int(fields[9])
            conf = float(fields[10])
        except ValueError:
            continue
        # Only check whether token contains an alphanumeric character; discard text immediately.
        token_text = fields[11].strip()
        if conf < 55.0 or width <= 0 or height <= 0 or not any(ch.isalnum() for ch in token_text):
            continue
        if (height / max(1, img_h)) < 0.025:
            continue
        boxes.append((left, top, width, height))

    if not boxes:
        return {
            "ocr_available": True,
            "thumb_word_count": 0,
            "thumb_text_area_pct": 0.0,
            "thumb_max_font_height_pct": 0.0,
            "thumb_text_quadrant": "no_text",
        }

    total_area = float(max(1, img_w * img_h))
    text_area = sum(w * h for _, _, w, h in boxes)
    max_h = max(h for _, _, _, h in boxes)
    cx_norm = statistics.fmean((l + w / 2.0) / max(1, img_w) for l, _, w, _ in boxes)
    cy_norm = statistics.fmean((t + h / 2.0) / max(1, img_h) for _, t, _, h in boxes)
    has_left = any((l + w / 2.0) / max(1, img_w) < 0.38 for l, _, w, _ in boxes)
    has_right = any((l + w / 2.0) / max(1, img_w) > 0.62 for l, _, w, _ in boxes)

    if has_left and has_right and len(boxes) >= 2 and abs(cx_norm - 0.5) < 0.16:
        quadrant = "split_both"
    elif cy_norm <= 0.32:
        quadrant = "top_banner"
    elif cy_norm >= 0.68:
        quadrant = "bottom_banner"
    elif cx_norm <= 0.44:
        quadrant = "left_zone"
    elif cx_norm >= 0.56:
        quadrant = "right_zone"
    else:
        quadrant = "center_hero"

    return {
        "ocr_available": True,
        "thumb_word_count": len(boxes),
        "thumb_text_area_pct": round(min(100.0, (text_area / total_area) * 100.0), 1),
        "thumb_max_font_height_pct": round(min(100.0, (max_h / max(1, img_h)) * 100.0), 1),
        "thumb_text_quadrant": quadrant,
    }


def _classify_thumbnail_archetype(color: dict[str, Any], ocr: dict[str, Any], *, title_has_contrast: bool = False) -> str:
    """Deterministically map local FFmpeg+Tesseract telemetry onto TopicThumbnailStill archetypes."""
    split_div = float(color.get("left_right_divergence") or 0.0)
    canvas = str(color.get("canvas_mode") or "dark")
    quad = str(ocr.get("thumb_text_quadrant") or "unknown")
    words = int(ocr.get("thumb_word_count") or 0)
    max_font = float(ocr.get("thumb_max_font_height_pct") or 0.0)
    high_sat = float(color.get("high_sat_ratio") or 0.0)

    if split_div >= 46.0 and (quad == "split_both" or title_has_contrast):
        return "split_vs"
    if canvas == "light" and words <= 6:
        return "editorial_poster"
    if quad in {"top_banner", "bottom_banner"} or (1 <= words <= 4 and max_font >= 11.0 and high_sat >= 0.12):
        return "bold_banner"
    if title_has_contrast and 1 <= words <= 5:
        return "metric_contrast"
    if quad == "left_zone" and words >= 2:
        return "data_hero"
    if words == 0:
        return "ai_hybrid"
    return "data_hero"


def analyze_thumbnail_bytes(
    raw_bytes: bytes,
    *,
    title_has_contrast: bool = False,
    ffmpeg_bin: Optional[str] = None,
    tesseract_bin: Optional[str] = None,
) -> dict[str, Any]:
    """Analyze thumbnail bytes ephemerally in a 0700 tempdir with ffmpeg + tesseract; delete immediately."""
    if not isinstance(raw_bytes, (bytes, bytearray)) or not raw_bytes or len(raw_bytes) > MAX_THUMBNAIL_BYTES:
        raise StyleScoutError("invalid_thumbnail_size")
    img_w, img_h, ext = _parse_image_dimensions(bytes(raw_bytes))
    ff = ffmpeg_bin if ffmpeg_bin is not None else (shutil.which("ffmpeg") or "")
    tess = tesseract_bin if tesseract_bin is not None else (shutil.which("tesseract") or "")

    color_metrics: dict[str, Any] = {
        "canvas_mode": "dark",
        "mean_luma": 0.0,
        "contrast_stddev": 0.0,
        "left_right_divergence": 0.0,
        "high_sat_ratio": 0.0,
        "dominant_accent_hue": "neutral",
    }
    ocr_metrics: dict[str, Any] = {
        "ocr_available": False,
        "thumb_word_count": 0,
        "thumb_text_area_pct": 0.0,
        "thumb_max_font_height_pct": 0.0,
        "thumb_text_quadrant": "unknown",
    }

    tmp_dir = tempfile.mkdtemp(prefix="vf_yt_thumb_")
    try:
        try:
            os.chmod(tmp_dir, 0o700)
        except OSError:
            pass
        img_path = Path(tmp_dir) / f"thumb{ext}"
        img_path.write_bytes(bytes(raw_bytes))

        if ff:
            ff_res = subprocess.run(
                [
                    ff,
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    str(img_path),
                    "-vf",
                    "scale=64:36:flags=area",
                    "-frames:v",
                    "1",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "rgb24",
                    "pipe:1",
                ],
                capture_output=True,
                timeout=SUBPROCESS_TIMEOUT_SECONDS,
                check=False,
            )
            if ff_res.returncode == 0 and len(ff_res.stdout) == 64 * 36 * 3:
                color_metrics = _analyze_rgb64x36(ff_res.stdout)

        if tess:
            clean_env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "OMP_THREAD_LIMIT": "1",
                "LC_ALL": "C",
            }
            tess_res = subprocess.run(
                [tess, str(img_path), "stdout", "--psm", "11", "-l", "eng", "tsv"],
                capture_output=True,
                timeout=SUBPROCESS_TIMEOUT_SECONDS,
                env=clean_env,
                check=False,
            )
            if tess_res.returncode == 0 and tess_res.stdout:
                ocr_metrics = _parse_ocr_layout_boxes(
                    tess_res.stdout[: MAX_TSV_BYTES + 1].decode("utf-8", errors="replace"),
                    img_w,
                    img_h,
                )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    inferred_layout = _classify_thumbnail_archetype(
        color_metrics, ocr_metrics, title_has_contrast=title_has_contrast
    )
    return {
        "width": img_w,
        "height": img_h,
        **color_metrics,
        **ocr_metrics,
        "inferred_layout": inferred_layout,
    }


def _fetch_allowlisted_bytes(
    url: str,
    *,
    allowed_hosts: frozenset[str],
    headers: Optional[dict[str, str]] = None,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    max_bytes: int = MAX_API_RESPONSE_BYTES,
) -> bytes:
    parts = urlsplit(str(url or "").strip())
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() != "https" or host not in allowed_hosts:
        raise StyleScoutError("disallowed_remote_host")
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    opener = urllib.request.build_opener(_AllowlistedRedirectHandler(allowed_hosts))
    req = urllib.request.Request(str(url).strip(), headers=req_headers, method="GET")
    with opener.open(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise StyleScoutError("remote_response_too_large")
    return data


def fetch_thumbnail_bytes(url: str, *, timeout: float = DEFAULT_HTTP_TIMEOUT) -> bytes:
    """Fetch a public YouTube thumbnail strictly from allowlisted ytimg hosts (never persisted)."""
    return _fetch_allowlisted_bytes(
        url,
        allowed_hosts=ALLOWED_THUMBNAIL_HOSTS,
        headers={"Accept": "image/jpeg, image/png;q=0.9"},
        timeout=timeout,
        max_bytes=MAX_THUMBNAIL_BYTES,
    )


# ---------------------------------------------------------------------------
# Quota-Guarded Official YouTube Data API v3 Client
# ---------------------------------------------------------------------------

class QuotaTracker:
    def __init__(self, max_units: int = DEFAULT_MAX_QUOTA_UNITS):
        if isinstance(max_units, bool) or type(max_units) is not int or not 1 <= max_units <= HARD_MAX_QUOTA_UNITS:
            raise StyleScoutError("invalid_max_quota_units")
        self.max_units = max_units
        self.used_units = 0

    def can_spend(self, cost: int) -> bool:
        return self.used_units + cost <= self.max_units

    def spend(self, cost: int) -> None:
        if not self.can_spend(cost):
            raise QuotaExceededError("youtube_quota_budget_exhausted")
        self.used_units += cost


class YouTubeDataClient:
    """Minimal stdlib-only YouTube Data API v3 client using X-Goog-Api-Key header."""

    def __init__(
        self,
        api_key: str,
        *,
        quota: QuotaTracker,
        http_get_fn: Optional[Callable[[str, dict[str, str]], bytes]] = None,
        timeout: float = DEFAULT_HTTP_TIMEOUT,
    ):
        self._api_key = str(api_key or "").strip()
        if not self._api_key:
            raise StyleScoutError("youtube_api_key_not_configured")
        self.quota = quota
        self._http_get_fn = http_get_fn
        self._timeout = timeout

    def _get_json(self, endpoint: str, params: dict[str, Any], *, cost: int) -> dict[str, Any]:
        self.quota.spend(cost)
        query = urlencode({k: str(v) for k, v in params.items() if v is not None and str(v) != ""})
        url = f"{YOUTUBE_API_BASE}/{endpoint}?{query}"
        headers = {
            "X-Goog-Api-Key": self._api_key,
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        try:
            if self._http_get_fn is not None:
                raw = self._http_get_fn(url, headers)
            else:
                raw = _fetch_allowlisted_bytes(
                    url,
                    allowed_hosts=ALLOWED_API_HOSTS,
                    headers=headers,
                    timeout=self._timeout,
                    max_bytes=MAX_API_RESPONSE_BYTES,
                )
        except urllib.error.HTTPError as exc:
            raise StyleScoutError(f"youtube_api_http_{exc.code}") from None
        except StyleScoutError:
            raise
        except Exception as exc:
            raise StyleScoutError(f"youtube_api_request_failed:{type(exc).__name__}") from None
        try:
            parsed = json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            raise StyleScoutError("youtube_api_invalid_json") from None
        if not isinstance(parsed, dict):
            raise StyleScoutError("youtube_api_invalid_payload")
        return parsed

    def resolve_channel(self, *, channel_id: str = "", handle: str = "") -> Optional[dict[str, Any]]:
        params: dict[str, Any] = {"part": "snippet,contentDetails,statistics", "maxResults": 1}
        if channel_id:
            params["id"] = channel_id
        elif handle:
            params["forHandle"] = handle.lstrip("@")
        else:
            return None
        data = self._get_json("channels", params, cost=QUOTA_COST_LIST)
        items = data.get("items")
        if not isinstance(items, list) or not items or not isinstance(items[0], dict):
            return None
        item = items[0]
        cid = str(item.get("id") or "").strip()
        snippet = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
        related = (
            (item.get("contentDetails") or {}).get("relatedPlaylists")
            if isinstance(item.get("contentDetails"), dict)
            else {}
        )
        stats = item.get("statistics") if isinstance(item.get("statistics"), dict) else {}
        uploads = str((related or {}).get("uploads") or "").strip()
        try:
            subs = max(0, int(stats.get("subscriberCount") or 0))
        except (TypeError, ValueError):
            subs = 0
        return {
            "channel_id": cid,
            "name": _clean_short_label(snippet.get("title") or handle or cid, 80),
            "uploads_playlist_id": uploads,
            "subscriber_count": subs,
        }

    def list_playlist_video_ids(self, playlist_id: str, *, max_results: int = 15) -> list[str]:
        data = self._get_json(
            "playlistItems",
            {"part": "contentDetails", "playlistId": playlist_id, "maxResults": max(1, min(50, int(max_results)))},
            cost=QUOTA_COST_LIST,
        )
        ids: list[str] = []
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            cd = item.get("contentDetails") if isinstance(item.get("contentDetails"), dict) else {}
            vid = str(cd.get("videoId") or "").strip()
            if VIDEO_ID_RE.fullmatch(vid) and vid not in ids:
                ids.append(vid)
        return ids

    def search_recent_video_ids(self, query: str, *, published_after_iso: str, max_results: int = 10) -> list[str]:
        data = self._get_json(
            "search",
            {
                "part": "id",
                "type": "video",
                "q": str(query or "").strip()[:120],
                "order": "viewCount",
                "publishedAfter": published_after_iso,
                "videoDuration": "medium",
                "relevanceLanguage": "en",
                "maxResults": max(1, min(25, int(max_results))),
            },
            cost=QUOTA_COST_SEARCH,
        )
        ids: list[str] = []
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            id_obj = item.get("id") if isinstance(item.get("id"), dict) else {}
            vid = str(id_obj.get("videoId") or "").strip()
            if VIDEO_ID_RE.fullmatch(vid) and vid not in ids:
                ids.append(vid)
        return ids

    def fetch_videos_batch(self, video_ids: list[str]) -> list[dict[str, Any]]:
        clean_ids = [v for v in dict.fromkeys(video_ids) if VIDEO_ID_RE.fullmatch(v)]
        results: list[dict[str, Any]] = []
        for start in range(0, len(clean_ids), 50):
            chunk = clean_ids[start : start + 50]
            if not self.quota.can_spend(QUOTA_COST_LIST):
                break
            data = self._get_json(
                "videos",
                {"part": "snippet,statistics,contentDetails", "id": ",".join(chunk)},
                cost=QUOTA_COST_LIST,
            )
            for item in data.get("items") or []:
                if isinstance(item, dict) and VIDEO_ID_RE.fullmatch(str(item.get("id") or "")):
                    results.append(item)
        return results


def _pick_thumbnail_url(snippet: dict[str, Any]) -> str:
    thumbs = snippet.get("thumbnails") if isinstance(snippet.get("thumbnails"), dict) else {}
    for key in ("maxres", "standard", "high", "medium", "default"):
        entry = thumbs.get(key)
        if isinstance(entry, dict):
            raw = str(entry.get("url") or "").strip()
            parts = urlsplit(raw)
            if parts.scheme.lower() == "https" and (parts.hostname or "").lower() in ALLOWED_THUMBNAIL_HOSTS:
                return raw
    return ""


# ---------------------------------------------------------------------------
# Pattern Synthesis (Aggregated Telemetry -> Sanitized Candidate/Active Rules)
# ---------------------------------------------------------------------------

def _aggregate_outlier_cohort(outliers: list[dict[str, Any]]) -> dict[str, Any]:
    if not outliers:
        return {"count": 0}
    hook_secs = [
        o["pacing_metrics"]["hook_duration_seconds"]
        for o in outliers
        if isinstance(o["pacing_metrics"].get("hook_duration_seconds"), int)
    ]
    chap_secs = [
        o["pacing_metrics"]["avg_chapter_seconds"]
        for o in outliers
        if isinstance(o["pacing_metrics"].get("avg_chapter_seconds"), int)
    ]
    thumb_words = [
        o["thumbnail_metrics"]["thumb_word_count"]
        for o in outliers
        if o["thumbnail_metrics"].get("ocr_available") and int(o["thumbnail_metrics"].get("thumb_word_count") or 0) > 0
    ]
    layouts = Counter(
        str(o["thumbnail_metrics"].get("inferred_layout") or "")
        for o in outliers
        if str(o["thumbnail_metrics"].get("inferred_layout") or "") in ALLOWED_THUMBNAIL_LAYOUTS
    )
    canvas_modes = Counter(
        str(o["thumbnail_metrics"].get("canvas_mode") or "")
        for o in outliers
        if str(o["thumbnail_metrics"].get("canvas_mode") or "") in ALLOWED_CANVAS_MODES
    )
    categories = Counter(str(o.get("request_category") or "technical_explainer") for o in outliers)
    formats = Counter(str(o.get("format_cohort") or "16:9") for o in outliers)
    title_lens = [int(o["title_metrics"].get("char_len") or 0) for o in outliers if o["title_metrics"].get("char_len")]
    contrast_ratio = sum(1 for o in outliers if o["title_metrics"].get("has_contrast_frame")) / len(outliers)
    metric_ratio = sum(1 for o in outliers if o["title_metrics"].get("has_metric_or_number")) / len(outliers)
    front_ratio = sum(1 for o in outliers if o["title_metrics"].get("front_loaded_entity")) / len(outliers)
    avg_outlier = statistics.fmean(float(o["outlier_ratio"]) for o in outliers)
    avg_appeal = statistics.fmean(int(o["appeal_score"]) for o in outliers)

    return {
        "count": len(outliers),
        "avg_outlier_ratio": round(avg_outlier, 2),
        "avg_appeal_score": int(round(avg_appeal)),
        "median_hook_seconds": int(round(statistics.median(hook_secs))) if hook_secs else None,
        "median_chapter_seconds": int(round(statistics.median(chap_secs))) if chap_secs else None,
        "median_title_chars": int(round(statistics.median(title_lens))) if title_lens else None,
        "title_contrast_ratio": round(contrast_ratio, 2),
        "title_metric_ratio": round(metric_ratio, 2),
        "title_front_loaded_ratio": round(front_ratio, 2),
        "median_thumb_words": int(round(statistics.median(thumb_words))) if thumb_words else None,
        "top_thumbnail_layouts": [k for k, _ in layouts.most_common(3)],
        "canvas_distribution": dict(canvas_modes),
        "top_categories": [k for k, _ in categories.most_common(3)],
        "format_distribution": dict(formats),
    }


def _deterministic_patterns_from_summary(summary: dict[str, Any]) -> list[dict[str, Any]]:
    count = int(summary.get("count") or 0)
    if count <= 0:
        return []
    base_conf = min(92, max(55, int(round(52 + min(count, 10) * 3.2 + min(float(summary.get("avg_outlier_ratio") or 1.5), 4.0) * 2.5))))
    patterns: list[dict[str, Any]] = []

    top_layouts = [x for x in (summary.get("top_thumbnail_layouts") or []) if x in ALLOWED_THUMBNAIL_LAYOUTS]
    med_words = summary.get("median_thumb_words")
    canvas_dist = summary.get("canvas_distribution") or {}
    pref_canvas = "dark" if int(canvas_dist.get("dark", 0)) >= int(canvas_dist.get("light", 0)) else "light"
    if top_layouts:
        word_cap = max(2, min(5, int(med_words))) if isinstance(med_words, int) else 4
        patterns.append({
            "scope": "thumbnail",
            "request_category": "*",
            "format_cohort": "16:9",
            "confidence": base_conf,
            "sample_size": count,
            "rule_text": (
                f"Favor high-contrast {top_layouts[0].replace('_', ' ')} thumbnails with <= {word_cap} bold words "
                f"and {pref_canvas}-canvas focal separation."
            ),
            "structured_bias": {
                "preferred_thumbnail_layouts": top_layouts[:3],
                "max_thumbnail_words": word_cap,
                "preferred_canvas_mode": pref_canvas,
            },
        })

    med_hook = summary.get("median_hook_seconds")
    if isinstance(med_hook, int) and 8 <= med_hook <= 45:
        patterns.append({
            "scope": "hook",
            "request_category": "*",
            "format_cohort": "16:9",
            "confidence": min(90, base_conf),
            "sample_size": count,
            "rule_text": f"Complete the cold-open stakes hook within {med_hook} seconds before transitioning into chapter two.",
            "structured_bias": {"target_hook_seconds": med_hook},
        })

    med_chap = summary.get("median_chapter_seconds")
    if isinstance(med_chap, int) and 15 <= med_chap <= 60:
        patterns.append({
            "scope": "pacing",
            "request_category": "*",
            "format_cohort": "16:9",
            "confidence": min(88, base_conf - 2),
            "sample_size": count,
            "rule_text": f"Keep chapter beats brisk around {med_chap} seconds per segment with clear visual resets between topics.",
            "structured_bias": {"target_section_seconds": med_chap},
        })

    contrast_r = float(summary.get("title_contrast_ratio") or 0.0)
    metric_r = float(summary.get("title_metric_ratio") or 0.0)
    med_tlen = summary.get("median_title_chars") or 58
    if contrast_r >= 0.4 or metric_r >= 0.35:
        patterns.append({
            "scope": "title",
            "request_category": "*",
            "format_cohort": "*",
            "confidence": min(90, base_conf),
            "sample_size": count,
            "rule_text": (
                f"Front-load the named subject within ~{min(68, max(38, int(med_tlen)))} chars using concrete contrast "
                "or measurable stakes instead of generic explainer phrasing."
            ),
            "structured_bias": {},
        })

    return patterns[:6]


def _extract_json_object(raw_text: str) -> Optional[dict[str, Any]]:
    text = str(raw_text or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except ValueError:
                return None
    return None


def _build_style_distill_prompts(summary: dict[str, Any]) -> tuple[str, str]:
    sys_prompt = (
        "You are a YouTube packaging strategist distilling anonymized aggregate telemetry from top-performing AI videos "
        "into concise, generalizable editorial/design rules for a programmatic Remotion video pipeline. "
        "NEVER mention specific creators, video URLs, or copied titles. "
        "Return strict JSON only: {\"patterns\": [{\"scope\": \"title|hook|pacing|thumbnail|design_system\", "
        "\"request_category\": \"*|model_release|tool_or_framework|head_to_head_comparison|incident_analysis|technical_explainer\", "
        "\"format_cohort\": \"*|16:9|9:16\", \"confidence\": 80, \"rule_text\": \"concise actionable rule 20-160 chars\", "
        "\"structured_bias\": {\"preferred_thumbnail_layouts\": [], \"preferred_design_systems\": [], "
        "\"target_hook_seconds\": 20, \"target_section_seconds\": 25, \"max_thumbnail_words\": 4, \"preferred_canvas_mode\": \"dark\"}}]}. "
        f"Allowed thumbnail layouts: {list(ALLOWED_THUMBNAIL_LAYOUTS)}. "
        f"Allowed design systems: {list(ALLOWED_DESIGN_SYSTEMS)}. "
        "Produce at most 6 non-overlapping rules."
    )
    user_prompt = json.dumps({"cohort_summary": summary}, ensure_ascii=True)
    return sys_prompt, user_prompt


def _validate_proposed_patterns(
    raw_items: Iterable[dict[str, Any]],
    *,
    sample_size: int,
) -> list[dict[str, Any]]:
    validated: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        scope = str(item.get("scope") or "").strip().lower()
        if scope not in ALLOWED_SCOPES:
            continue
        cat = str(item.get("request_category") or "*").strip().lower()
        if cat not in ALLOWED_CATEGORIES:
            cat = "*"
        fmt = str(item.get("format_cohort") or "*").strip()
        if fmt not in ALLOWED_FORMATS:
            fmt = "*"
        try:
            rule_text = sanitize_style_rule_text(item.get("rule_text"))
        except StyleScoutError:
            continue
        raw_conf = item.get("confidence", 70)
        try:
            conf = max(40, min(95, int(raw_conf)))
        except (TypeError, ValueError):
            conf = 70
        bias = sanitize_structured_bias(item.get("structured_bias"))
        validated.append({
            "scope": scope,
            "request_category": cat,
            "format_cohort": fmt,
            "confidence": conf,
            "sample_size": max(1, int(item.get("sample_size") or sample_size)),
            "rule_text": rule_text,
            "structured_bias": bias,
        })
        if len(validated) >= 6:
            break
    return validated


def _pattern_similarity(a: str, b: str) -> float:
    na = " ".join(re.findall(r"[a-z0-9]+", a.lower()))
    nb = " ".join(re.findall(r"[a-z0-9]+", b.lower()))
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def run_youtube_style_scout(
    *,
    db_path: Path | str,
    api_key: str = "",
    max_quota_units: int = DEFAULT_MAX_QUOTA_UNITS,
    allow_search: bool = False,
    search_queries: Optional[Iterable[str]] = None,
    use_llm: bool = True,
    dry_run: bool = False,
    auto_activate: Optional[bool] = None,
    min_views: int = 5000,
    min_outlier_ratio: float = 1.5,
    max_outliers: int = 12,
    now_utc: Optional[datetime] = None,
    http_get_fn: Optional[Callable[[str, dict[str, str]], bytes]] = None,
    thumb_fetch_fn: Optional[Callable[[str], bytes]] = None,
    thumb_analyze_fn: Optional[Callable[[bytes, bool], dict[str, Any]]] = None,
    llm_fn: Optional[Callable[[str, str], str]] = None,
) -> dict[str, Any]:
    """Run one quota-guarded YouTube Packaging & Style Scout cycle."""
    path = _validate_safe_db_path(db_path)
    now_dt = _utc_now(now_utc)
    now_iso = _format_utc(now_dt)
    expires_iso = _add_days(now_dt, OBSERVATION_TTL_DAYS)

    max_keep_outliers = max(1, min(int(max_outliers), 25))
    quota = QuotaTracker(max_units=max_quota_units)
    client = YouTubeDataClient(api_key, quota=quota, http_get_fn=http_get_fn)

    purged_expired = 0
    if not dry_run:
        init_style_playbook_store(path, now_utc=now_dt)
        purged_expired = purge_expired_observations(path, now_utc=now_dt)
        settings = get_playbook_settings(path)
        watchlist = [c for c in list_watchlist(path) if c["enabled"]]
    else:
        settings = get_playbook_settings(path)
        watchlist = [c for c in list_watchlist(path) if c["enabled"]]

    effective_auto_activate = (
        bool(auto_activate) if isinstance(auto_activate, bool) else bool(settings["auto_activate_enabled"])
    )
    auto_threshold = int(settings["auto_activate_threshold"])
    auto_min_samples = int(settings["auto_activate_min_samples"])

    # 1. Poll enabled watchlist channels (1 unit per playlistItems.list)
    channel_video_map: dict[str, list[str]] = {}
    channel_meta: dict[str, dict[str, Any]] = {}
    channels_checked = 0
    all_video_ids: list[str] = []

    for ch in watchlist:
        if not quota.can_spend(QUOTA_COST_LIST):
            break
        ckey = ch["channel_key"]
        cid = ch["channel_id"]
        uploads_id = ch["uploads_playlist_id"]
        subs = int(ch["subscriber_count"] or 0)
        name = ch["name"]
        refreshed_dt = _parse_utc(ch["playlist_refreshed_at"])
        needs_resolve = (
            not cid
            or not uploads_id
            or refreshed_dt is None
            or (now_dt - refreshed_dt) >= timedelta(days=CHANNEL_CACHE_REFRESH_DAYS)
        )
        if needs_resolve:
            if not quota.can_spend(QUOTA_COST_LIST):
                break
            try:
                resolved = client.resolve_channel(channel_id=cid, handle=ch["handle"])
            except StyleScoutError:
                resolved = None
            if not resolved or not resolved.get("uploads_playlist_id"):
                continue
            cid = resolved["channel_id"]
            uploads_id = resolved["uploads_playlist_id"]
            subs = int(resolved.get("subscriber_count") or subs)
            name = resolved.get("name") or name
            ch["channel_id"] = cid
            ch["uploads_playlist_id"] = uploads_id
            ch["subscriber_count"] = subs
            ch["name"] = name
            ch["playlist_refreshed_at"] = now_iso

        if not quota.can_spend(QUOTA_COST_LIST):
            break
        try:
            vids = client.list_playlist_video_ids(uploads_id, max_results=15)
        except StyleScoutError:
            continue
        channels_checked += 1
        channel_video_map[ckey] = vids
        channel_meta[ckey] = ch
        for vid in vids:
            if vid not in all_video_ids:
                all_video_ids.append(vid)

    # 2. Optional bounded discovery search (100 units/query, max 2 queries)
    if allow_search:
        queries = list(search_queries) if search_queries is not None else list(DEFAULT_SEARCH_QUERIES)
        published_after_iso = _add_days(now_dt, -14)
        for q in queries[:2]:
            if not quota.can_spend(QUOTA_COST_SEARCH):
                break
            try:
                found_ids = client.search_recent_video_ids(q, published_after_iso=published_after_iso, max_results=10)
            except StyleScoutError:
                continue
            for vid in found_ids:
                if vid not in all_video_ids:
                    all_video_ids.append(vid)

    # 3. Fetch full video metadata in 50-ID batches (1 unit per 50 videos)
    videos = client.fetch_videos_batch(all_video_ids)
    by_video_id = {str(v.get("id")): v for v in videos}

    # Compute per-channel view lists & medians from recent watchlist videos
    channel_view_pairs: dict[str, list[tuple[str, int]]] = {}
    channel_medians: dict[str, float] = {}
    for ckey, vids in channel_video_map.items():
        pairs: list[tuple[str, int]] = []
        for vid in vids:
            v = by_video_id.get(vid)
            if not v:
                continue
            stats = v.get("statistics") if isinstance(v.get("statistics"), dict) else {}
            try:
                vc = int(stats.get("viewCount") or 0)
            except (TypeError, ValueError):
                vc = 0
            if vc > 0:
                pairs.append((vid, vc))
        if pairs:
            channel_view_pairs[ckey] = pairs
            med = float(statistics.median([vc for _, vc in pairs]))
            channel_medians[ckey] = med
            channel_meta[ckey]["median_views"] = int(round(med))

    cid_to_ckey = {
        str(meta.get("channel_id") or ""): ckey
        for ckey, meta in channel_meta.items()
        if meta.get("channel_id")
    }

    # 4. Score all videos and filter outliers
    scored_candidates: list[dict[str, Any]] = []
    for vid, v in by_video_id.items():
        snippet = v.get("snippet") if isinstance(v.get("snippet"), dict) else {}
        stats = v.get("statistics") if isinstance(v.get("statistics"), dict) else {}
        cd = v.get("contentDetails") if isinstance(v.get("contentDetails"), dict) else {}
        cid = str(snippet.get("channelId") or "").strip()
        ckey = cid_to_ckey.get(cid, "")
        meta = channel_meta.get(ckey, {})
        dur_sec = parse_iso8601_duration(cd.get("duration"))
        try:
            view_cnt = max(0, int(stats.get("viewCount") or 0))
            like_cnt = max(0, int(stats.get("likeCount") or 0))
            comm_cnt = max(0, int(stats.get("commentCount") or 0))
        except (TypeError, ValueError):
            view_cnt, like_cnt, comm_cnt = 0, 0, 0
        is_live = str(snippet.get("liveBroadcastContent") or "none").strip().lower() in {"live", "upcoming"}
        pub_dt = _parse_utc(snippet.get("publishedAt"))
        pairs_for_ch = channel_view_pairs.get(ckey) or []
        if len(pairs_for_ch) >= 4:
            other_views = [vc for v_id, vc in pairs_for_ch if v_id != vid]
            effective_median = float(statistics.median(other_views)) if other_views else channel_medians.get(ckey, 0.0)
        else:
            effective_median = channel_medians.get(ckey, float(meta.get("median_views") or 0))
        score = score_youtube_outlier(
            duration_seconds=dur_sec,
            view_count=view_cnt,
            like_count=like_cnt,
            comment_count=comm_cnt,
            published_at=pub_dt,
            channel_median_views=effective_median,
            subscriber_count=int(meta.get("subscriber_count") or 0),
            is_live=is_live,
            now_utc=now_dt,
        )
        if score["format_cohort"] == "excluded":
            continue
        if view_cnt < int(min_views) or score["outlier_ratio"] < float(min_outlier_ratio):
            continue
        title_metrics = analyze_title_structure(snippet.get("title") or "")
        pacing_metrics = parse_description_chapters(snippet.get("description") or "", dur_sec)
        scored_candidates.append({
            "video_id": vid,
            "channel_key": ckey,
            "channel_id": cid,
            "video_title": _clean_short_label(snippet.get("title") or "", 140),
            "format_cohort": score["format_cohort"],
            "request_category": title_metrics["request_category"],
            "published_at": _format_utc(pub_dt) if pub_dt else now_iso,
            "duration_seconds": dur_sec,
            "view_count": view_cnt,
            "outlier_ratio": score["outlier_ratio"],
            "views_per_hour": score["views_per_hour"],
            "engagement_rate": score["engagement_rate"],
            "appeal_score": score["appeal_score"],
            "topic_tokens": title_metrics["topic_tokens"],
            "pacing_metrics": pacing_metrics,
            "title_metrics": {k: v for k, v in title_metrics.items() if k != "topic_tokens"},
            "thumb_url": _pick_thumbnail_url(snippet),
        })

    scored_candidates.sort(key=lambda x: (-x["appeal_score"], -x["outlier_ratio"], x["video_id"]))
    outliers = scored_candidates[:max_keep_outliers]

    # 5. Ephemeral local thumbnail analysis on top outliers (zero persistence!)
    fetch_thumb = thumb_fetch_fn or fetch_thumbnail_bytes
    for out in outliers:
        t_metrics: dict[str, Any] = {"inferred_layout": "data_hero", "ocr_available": False}
        t_url = out.pop("thumb_url", "")
        if t_url:
            try:
                raw_img = fetch_thumb(t_url)
                if thumb_analyze_fn is not None:
                    t_metrics = thumb_analyze_fn(raw_img, bool(out["title_metrics"].get("has_contrast_frame")))
                else:
                    t_metrics = analyze_thumbnail_bytes(
                        raw_img,
                        title_has_contrast=bool(out["title_metrics"].get("has_contrast_frame")),
                    )
            except Exception:
                t_metrics = {"inferred_layout": "data_hero", "ocr_available": False}
        out["thumbnail_metrics"] = t_metrics

    # 6. Aggregate cohort telemetry & synthesize sanitized patterns
    cohort_summary = _aggregate_outlier_cohort(outliers)
    used_llm = False
    proposed_patterns: list[dict[str, Any]] = []
    if use_llm and llm_fn is not None and outliers:
        sys_p, user_p = _build_style_distill_prompts(cohort_summary)
        try:
            llm_raw = llm_fn(sys_p, user_p)
            parsed = _extract_json_object(llm_raw)
            if isinstance(parsed, dict) and isinstance(parsed.get("patterns"), list):
                proposed_patterns = _validate_proposed_patterns(parsed["patterns"], sample_size=len(outliers))
                if proposed_patterns:
                    used_llm = True
        except Exception:
            proposed_patterns = []

    if not proposed_patterns:
        proposed_patterns = _validate_proposed_patterns(
            _deterministic_patterns_from_summary(cohort_summary),
            sample_size=len(outliers),
        )

    run_id = "srun_" + hashlib.sha256(
        f"{now_iso}|{quota.used_units}|{len(videos)}|{len(outliers)}".encode("utf-8")
    ).hexdigest()[:12]

    saved_patterns: list[dict[str, Any]] = []
    for pat in proposed_patterns:
        should_activate = (
            effective_auto_activate
            and pat["confidence"] >= auto_threshold
            and pat["sample_size"] >= auto_min_samples
        )
        initial_status = "active" if should_activate else "candidate"
        pid = "pat_" + hashlib.sha256(
            f"{pat['scope']}|{pat['request_category']}|{pat['format_cohort']}|{pat['rule_text'].lower()}".encode("utf-8")
        ).hexdigest()[:12]
        saved_patterns.append({
            "pattern_id": pid,
            **pat,
            "status": initial_status,
            "source_run_id": run_id,
            "created_at": now_iso,
            "updated_at": now_iso,
        })

    if not dry_run:
        with closing(_open_db(path)) as conn:
            with conn:
                for ckey, meta in channel_meta.items():
                    conn.execute(
                        """
                        UPDATE watchlist_channels
                        SET channel_id = ?, name = ?, uploads_playlist_id = ?,
                            subscriber_count = ?, median_views = ?,
                            playlist_refreshed_at = ?, updated_at = ?
                        WHERE channel_key = ?
                        """,
                        (
                            str(meta.get("channel_id") or ""),
                            str(meta.get("name") or ""),
                            str(meta.get("uploads_playlist_id") or ""),
                            int(meta.get("subscriber_count") or 0),
                            int(meta.get("median_views") or 0),
                            str(meta.get("playlist_refreshed_at") or ""),
                            now_iso,
                            ckey,
                        ),
                    )
                for out in outliers:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO youtube_observations (
                            video_id, channel_key, channel_id, video_title, format_cohort, request_category,
                            published_at, fetched_at, expires_at, duration_seconds, view_count,
                            outlier_ratio, views_per_hour, engagement_rate, appeal_score,
                            topic_tokens_json, pacing_metrics_json, title_metrics_json, thumbnail_metrics_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            out["video_id"],
                            out["channel_key"],
                            out["channel_id"],
                            out.get("video_title", ""),
                            out["format_cohort"],
                            out["request_category"],
                            out["published_at"],
                            now_iso,
                            expires_iso,
                            out["duration_seconds"],
                            out["view_count"],
                            out["outlier_ratio"],
                            out["views_per_hour"],
                            out["engagement_rate"],
                            out["appeal_score"],
                            json.dumps(out["topic_tokens"], ensure_ascii=True),
                            json.dumps(out["pacing_metrics"], ensure_ascii=True),
                            json.dumps(out["title_metrics"], ensure_ascii=True),
                            json.dumps(out["thumbnail_metrics"], ensure_ascii=True),
                        ),
                    )
                existing_patterns = conn.execute("SELECT * FROM style_patterns").fetchall()
                persisted_final: list[dict[str, Any]] = []
                for pat in saved_patterns:
                    matched_row = None
                    for er in existing_patterns:
                        if (
                            str(er["scope"]) == pat["scope"]
                            and str(er["request_category"]) == pat["request_category"]
                            and str(er["format_cohort"]) == pat["format_cohort"]
                            and (
                                str(er["pattern_id"]) == pat["pattern_id"]
                                or _pattern_similarity(str(er["rule_text"]), pat["rule_text"]) >= 0.72
                            )
                        ):
                            matched_row = er
                            break
                    if matched_row is not None:
                        existing_status = str(matched_row["status"])
                        # Never override operator-pinned or disabled patterns; only allow upgrade candidate->active if auto_activate is on
                        next_status = existing_status
                        if existing_status == "candidate" and pat["status"] == "active":
                            next_status = "active"
                        conn.execute(
                            """
                            UPDATE style_patterns
                            SET status = ?, confidence = ?, sample_size = ?,
                                structured_bias_json = ?, source_run_id = ?, updated_at = ?
                            WHERE pattern_id = ?
                            """,
                            (
                                next_status,
                                max(int(matched_row["confidence"]), pat["confidence"]),
                                max(int(matched_row["sample_size"]), pat["sample_size"]),
                                json.dumps(pat["structured_bias"], ensure_ascii=True),
                                run_id,
                                now_iso,
                                str(matched_row["pattern_id"]),
                            ),
                        )
                        pat["pattern_id"] = str(matched_row["pattern_id"])
                        pat["status"] = next_status
                    else:
                        conn.execute(
                            """
                            INSERT INTO style_patterns (
                                pattern_id, scope, request_category, format_cohort, status,
                                confidence, sample_size, rule_text, structured_bias_json,
                                source_run_id, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                pat["pattern_id"],
                                pat["scope"],
                                pat["request_category"],
                                pat["format_cohort"],
                                pat["status"],
                                pat["confidence"],
                                pat["sample_size"],
                                pat["rule_text"],
                                json.dumps(pat["structured_bias"], ensure_ascii=True),
                                run_id,
                                now_iso,
                                now_iso,
                            ),
                        )
                    persisted_final.append(pat)
                saved_patterns = persisted_final

                conn.execute(
                    """
                    INSERT OR REPLACE INTO style_scout_runs (
                        run_id, created_at, quota_units_used, channels_checked,
                        videos_analyzed, outliers_found, patterns_proposed,
                        used_llm, purged_expired_count, summary_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        now_iso,
                        quota.used_units,
                        channels_checked,
                        len(videos),
                        len(outliers),
                        len(saved_patterns),
                        1 if used_llm else 0,
                        purged_expired,
                        json.dumps(cohort_summary, ensure_ascii=True),
                    ),
                )

    return {
        "ok": True,
        "schema_version": STYLE_SCOUT_SCHEMA_VERSION,
        "run_id": run_id,
        "created_at": now_iso,
        "dry_run": bool(dry_run),
        "quota_units_used": quota.used_units,
        "quota_units_budget": quota.max_units,
        "channels_checked": channels_checked,
        "videos_analyzed": len(videos),
        "outliers_found": len(outliers),
        "patterns_proposed": len(saved_patterns),
        "used_llm": used_llm,
        "auto_activate_applied": effective_auto_activate,
        "purged_expired_count": purged_expired,
        "cohort_summary": cohort_summary,
        "patterns": saved_patterns,
    }


# ---------------------------------------------------------------------------
# Pattern Governance & Read-Only Pipeline Consumers
# ---------------------------------------------------------------------------

def _row_to_pattern_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        bias = json.loads(row["structured_bias_json"])
    except (TypeError, ValueError):
        bias = {}
    return {
        "pattern_id": str(row["pattern_id"]),
        "scope": str(row["scope"]),
        "request_category": str(row["request_category"]),
        "format_cohort": str(row["format_cohort"]),
        "status": str(row["status"]),
        "confidence": int(row["confidence"]),
        "sample_size": int(row["sample_size"]),
        "rule_text": str(row["rule_text"]),
        "structured_bias": sanitize_structured_bias(bias),
        "source_run_id": str(row["source_run_id"] or ""),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def apply_pattern_action(
    db_path: Path | str,
    pattern_id: str,
    *,
    action: str,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Operator governance action on a style pattern: approve, pin, or disable."""
    pid = str(pattern_id or "").strip()
    if PATTERN_ID_RE.fullmatch(pid) is None:
        raise StyleScoutError("invalid_pattern_id")
    act = str(action or "").strip().lower()
    status_map = {"approve": "active", "pin": "pinned", "disable": "disabled"}
    if act not in status_map:
        raise StyleScoutError("invalid_pattern_action")
    new_status = status_map[act]
    now_iso = _format_utc(_utc_now(now_utc))
    path = init_style_playbook_store(db_path, now_utc=now_utc)
    with closing(_open_db(path)) as conn:
        with conn:
            row = conn.execute("SELECT * FROM style_patterns WHERE pattern_id = ?", (pid,)).fetchone()
            if row is None:
                raise StyleScoutError("pattern_not_found")
            conn.execute(
                "UPDATE style_patterns SET status = ?, updated_at = ? WHERE pattern_id = ?",
                (new_status, now_iso, pid),
            )
            updated = conn.execute("SELECT * FROM style_patterns WHERE pattern_id = ?", (pid,)).fetchone()
    assert updated is not None
    return _row_to_pattern_dict(updated)


def list_style_playbook(
    db_path: Path | str,
    *,
    status_filter: str = "all",
    scope_filter: str = "all",
    limit: int = 50,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Read-only projection of style patterns, settings, watchlist count, and last run."""
    path = _validate_safe_db_path(db_path)
    st_filt = str(status_filter or "all").strip().lower()
    if st_filt not in {"all", "candidate", "active", "pinned", "disabled", "enabled"}:
        raise StyleScoutError("invalid_status_filter")
    sc_filt = str(scope_filter or "all").strip().lower()
    if sc_filt != "all" and sc_filt not in ALLOWED_SCOPES:
        raise StyleScoutError("invalid_scope_filter")
    lim = max(1, min(int(limit), 200))
    now_iso = _format_utc(_utc_now(now_utc))

    empty_counts = {"candidate": 0, "active": 0, "pinned": 0, "disabled": 0, "all": 0}
    if not path.exists():
        return {
            "schema_version": STYLE_SCOUT_SCHEMA_VERSION,
            "patterns": [],
            "observations": [],
            "counts": empty_counts,
            "settings": get_playbook_settings(path),
            "watchlist_count": len(DEFAULT_WATCHLIST_CHANNELS),
            "fresh_observations_count": 0,
            "last_run": None,
        }

    with closing(_open_db(path, read_only=True)) as conn:
        counts = dict(empty_counts)
        for cr in conn.execute("SELECT status, COUNT(*) AS cnt FROM style_patterns GROUP BY status").fetchall():
            st = str(cr["status"])
            cnt = int(cr["cnt"])
            counts["all"] += cnt
            if st in counts:
                counts[st] += cnt

        clauses: list[str] = []
        params: list[Any] = []
        if st_filt == "enabled":
            clauses.append("status IN ('pinned', 'active')")
        elif st_filt != "all":
            clauses.append("status = ?")
            params.append(st_filt)
        if sc_filt != "all":
            clauses.append("scope = ?")
            params.append(sc_filt)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT * FROM style_patterns
            {where_sql}
            ORDER BY CASE status WHEN 'pinned' THEN 0 WHEN 'active' THEN 1 WHEN 'candidate' THEN 2 ELSE 3 END,
                     confidence DESC, updated_at DESC
            LIMIT ?
            """,
            (*params, lim),
        ).fetchall()
        settings = _read_settings_from_conn(conn)
        wl_cnt = int(conn.execute("SELECT COUNT(*) FROM watchlist_channels WHERE enabled = 1").fetchone()[0])
        obs_cnt = int(
            conn.execute("SELECT COUNT(*) FROM youtube_observations WHERE expires_at > ?", (now_iso,)).fetchone()[0]
        )
        obs_rows = conn.execute(
            """
            SELECT o.*,
                   COALESCE(w.name, '') AS channel_name,
                   COALESCE(w.handle, '') AS channel_handle
            FROM youtube_observations o
            LEFT JOIN watchlist_channels w
              ON (o.channel_key <> '' AND o.channel_key = w.channel_key)
              OR (o.channel_id <> '' AND o.channel_id = w.channel_id)
            WHERE o.expires_at > ?
            ORDER BY o.appeal_score DESC, o.outlier_ratio DESC, o.published_at DESC
            LIMIT 15
            """,
            (now_iso,),
        ).fetchall()
        run_row = conn.execute("SELECT * FROM style_scout_runs ORDER BY created_at DESC LIMIT 1").fetchone()

    observations: list[dict[str, Any]] = []
    for orow in obs_rows:
        vid = str(orow["video_id"] or "").strip()
        if VIDEO_ID_RE.fullmatch(vid) is None:
            continue
        row_keys = set(orow.keys())
        try:
            t_meta = json.loads(orow["thumbnail_metrics_json"] or "{}")
        except (TypeError, ValueError):
            t_meta = {}
        try:
            p_meta = json.loads(orow["pacing_metrics_json"] or "{}")
        except (TypeError, ValueError):
            p_meta = {}
        observations.append({
            "video_id": vid,
            "watch_url": f"https://www.youtube.com/watch?v={vid}",
            "video_title": str(orow["video_title"] or "").strip() if "video_title" in row_keys else "",
            "channel_name": str(orow["channel_name"] or "").strip(),
            "channel_handle": str(orow["channel_handle"] or "").strip(),
            "format_cohort": str(orow["format_cohort"] or "16:9"),
            "request_category": str(orow["request_category"] or ""),
            "duration_seconds": int(orow["duration_seconds"] or 0),
            "view_count": int(orow["view_count"] or 0),
            "outlier_ratio": round(float(orow["outlier_ratio"] or 0.0), 2),
            "appeal_score": int(orow["appeal_score"] or 0),
            "inferred_layout": str(t_meta.get("inferred_layout") or ""),
            "canvas_mode": str(t_meta.get("canvas_mode") or ""),
            "thumb_word_count": int(t_meta.get("thumb_word_count") or 0),
            "chapter_count": int(p_meta.get("chapter_count") or 0),
            "hook_duration_seconds": p_meta.get("hook_duration_seconds"),
            "avg_chapter_seconds": p_meta.get("avg_chapter_seconds"),
            "published_at": str(orow["published_at"] or ""),
            "expires_at": str(orow["expires_at"] or ""),
        })

    last_run = None
    if run_row is not None:
        try:
            summ = json.loads(run_row["summary_json"])
        except (TypeError, ValueError):
            summ = {}
        last_run = {
            "run_id": str(run_row["run_id"]),
            "created_at": str(run_row["created_at"]),
            "quota_units_used": int(run_row["quota_units_used"]),
            "channels_checked": int(run_row["channels_checked"]),
            "videos_analyzed": int(run_row["videos_analyzed"]),
            "outliers_found": int(run_row["outliers_found"]),
            "patterns_proposed": int(run_row["patterns_proposed"]),
            "used_llm": bool(run_row["used_llm"]),
            "purged_expired_count": int(run_row["purged_expired_count"]),
            "cohort_summary": summ if isinstance(summ, dict) else {},
        }

    return {
        "schema_version": STYLE_SCOUT_SCHEMA_VERSION,
        "patterns": [_row_to_pattern_dict(r) for r in rows],
        "observations": observations,
        "counts": counts,
        "settings": settings,
        "watchlist_count": wl_cnt,
        "fresh_observations_count": obs_cnt,
        "last_run": last_run,
    }


def get_active_style_playbook(
    db_path: Path | str,
    *,
    request_category: str = "",
    format_cohort: str = "16:9",
    limit: int = 8,
) -> dict[str, Any]:
    """Read-only lookup of approved (pinned/active) style patterns & merged biases for generation."""
    path = _validate_safe_db_path(db_path)
    empty = {"patterns": [], "merged_bias": {}}
    if not path.exists():
        return empty
    cat = str(request_category or "").strip().lower()
    fmt = "9:16" if str(format_cohort or "").strip() == "9:16" else "16:9"
    lim = max(1, min(int(limit), 16))
    try:
        with closing(_open_db(path, read_only=True)) as conn:
            if not _read_settings_from_conn(conn)["guidance_enabled"]:
                return empty
            rows = conn.execute(
                """
                SELECT * FROM style_patterns
                WHERE status IN ('pinned', 'active')
                  AND (request_category = '*' OR request_category = ?)
                  AND (format_cohort = '*' OR format_cohort = ?)
                ORDER BY CASE status WHEN 'pinned' THEN 0 ELSE 1 END,
                         CASE WHEN request_category = ? AND ? <> '' THEN 0 ELSE 1 END,
                         confidence DESC, updated_at DESC
                LIMIT ?
                """,
                (cat, fmt, cat, cat, lim),
            ).fetchall()
    except Exception:
        return empty

    patterns: list[dict[str, Any]] = []
    merged_layouts: list[str] = []
    merged_designs: list[str] = []
    merged_palettes: list[str] = []
    merged_bias: dict[str, Any] = {}

    for row in rows:
        item = _row_to_pattern_dict(row)
        try:
            item["rule_text"] = sanitize_style_rule_text(item["rule_text"])
        except StyleScoutError:
            continue
        patterns.append(item)
        b = item["structured_bias"]
        for ly in b.get("preferred_thumbnail_layouts") or []:
            if ly in ALLOWED_THUMBNAIL_LAYOUTS and ly not in merged_layouts:
                merged_layouts.append(ly)
        for ds in b.get("preferred_design_systems") or []:
            if ds in ALLOWED_DESIGN_SYSTEMS and ds not in merged_designs:
                merged_designs.append(ds)
        for pal in b.get("preferred_palettes") or []:
            if pal in ALLOWED_PALETTES and pal not in merged_palettes:
                merged_palettes.append(pal)
        for scalar_key in ("target_hook_seconds", "target_section_seconds", "max_thumbnail_words", "preferred_canvas_mode"):
            if scalar_key in b and scalar_key not in merged_bias:
                merged_bias[scalar_key] = b[scalar_key]

    if merged_layouts:
        merged_bias["preferred_thumbnail_layouts"] = merged_layouts[:4]
    if merged_designs:
        merged_bias["preferred_design_systems"] = merged_designs[:3]
    if merged_palettes:
        merged_bias["preferred_palettes"] = merged_palettes[:3]
    return {"patterns": patterns, "merged_bias": merged_bias}


def format_style_playbook_for_prompt(
    playbook: Optional[dict[str, Any]],
    *,
    target: str = "architect",
) -> str:
    """Format approved style patterns into a compact, bounded prompt guidance block."""
    if not isinstance(playbook, dict):
        return ""
    patterns = playbook.get("patterns")
    if not isinstance(patterns, list) or not patterns:
        return ""
    target_scopes = {
        "decision": {"design_system", "pacing", "hook"},
        "architect": {"hook", "pacing", "design_system"},
        "seo": {"title", "thumbnail"},
    }.get(str(target or "architect").strip().lower(), {"hook", "pacing"})
    max_rules = 2 if target == "seo" else 3
    lines: list[str] = []
    for pat in patterns:
        if not isinstance(pat, dict):
            continue
        if str(pat.get("scope") or "") not in target_scopes:
            continue
        try:
            rule = sanitize_style_rule_text(pat.get("rule_text"))
        except StyleScoutError:
            continue
        lines.append(f"- [{pat['scope']}] {rule}")
        if len(lines) >= max_rules:
            break
    if not lines:
        return ""
    block = (
        "APPROVED YOUTUBE PACKAGING PLAYBOOK (advisory style craft only — never invent facts or override user requests): "
        + " ".join(lines)
    )
    return block[:650].rstrip()


def get_youtube_demand_boost(
    db_path: Path | str,
    *,
    title: str = "",
    canonical_entity: str = "",
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Read-only zero-API-call viewer-demand boost for Topic Scout using fresh local observations."""
    empty = {"boost": 0, "matched_outliers": 0, "top_appeal_score": 0, "top_outlier_ratio": 0.0}
    path = _validate_safe_db_path(db_path)
    if not path.exists():
        return empty
    query_tokens = set(_extract_topic_tokens(f"{title} {canonical_entity.replace('-', ' ')}"))
    if not query_tokens:
        return empty
    now_iso = _format_utc(_utc_now(now_utc))
    try:
        with closing(_open_db(path, read_only=True)) as conn:
            if not _read_settings_from_conn(conn)["guidance_enabled"]:
                return empty
            rows = conn.execute(
                """
                SELECT appeal_score, outlier_ratio, topic_tokens_json
                FROM youtube_observations
                WHERE expires_at > ?
                ORDER BY appeal_score DESC
                LIMIT 60
                """,
                (now_iso,),
            ).fetchall()
    except Exception:
        return empty

    matched = 0
    top_appeal = 0
    top_ratio = 0.0
    for row in rows:
        try:
            obs_tokens = set(json.loads(row["topic_tokens_json"]))
        except (TypeError, ValueError):
            continue
        if not obs_tokens:
            continue
        overlap = len(query_tokens & obs_tokens)
        if overlap >= 2 or (overlap == 1 and len(query_tokens) <= 2):
            matched += 1
            top_appeal = max(top_appeal, int(row["appeal_score"] or 0))
            top_ratio = max(top_ratio, float(row["outlier_ratio"] or 0.0))

    if matched == 0:
        return empty
    boost = min(12, 4 + matched * 2 + (3 if top_appeal >= 75 else 1) + (2 if top_ratio >= 3.0 else 0))
    return {
        "boost": boost,
        "matched_outliers": matched,
        "top_appeal_score": top_appeal,
        "top_outlier_ratio": round(top_ratio, 2),
    }
