"""Trending AI Topic Scout & Persistent SQLite Topic Ledger (stdlib only).

Discovers trending AI topics across structured feeds (Hacker News, Hugging Face
Daily Papers, official lab/OSS RSS/Atom feeds, and optional Tavily queries),
deduplicates them against a private SQLite ledger and existing Video Factory
jobs in three layers (URL/ID, entity+angle cooldown, and LLM + deterministic
semantic similarity), and scores top candidates for Video Factory production.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Callable, Iterable, Optional
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET

from .intake import classify_video_request, extract_clean_subject
from .youtube_style_scout import get_youtube_demand_boost

TOPIC_SCOUT_SCHEMA_VERSION = 1
DEFAULT_COVERED_COOLDOWN_DAYS = 45
DEFAULT_DISMISSED_COOLDOWN_DAYS = 180
DEFAULT_SNOOZE_DAYS = 14
MAX_FETCH_BYTES = 2 * 1024 * 1024
DEFAULT_FETCH_TIMEOUT = 10.0
USER_AGENT = "VideoFactoryTopicScout/1.0"

ALLOWED_ANGLES = (
    "release",
    "benchmark",
    "architecture",
    "comparison",
    "incident",
    "tutorial",
    "explainer",
)
ALLOWED_CATEGORIES = (
    "model_release",
    "tool_or_framework",
    "head_to_head_comparison",
    "incident_analysis",
    "technical_explainer",
)
ALLOWED_STATUSES = (
    "candidate",
    "queued",
    "rendered",
    "failed",
    "snoozed",
    "dismissed",
)

TOPIC_ID_RE = re.compile(r"topic_[0-9a-f]{12}")
JOB_ID_RE = re.compile(r"job_[0-9a-f]{8}")
_SAFE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
_XML_UNSAFE_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)

_TRACKING_QUERY_PARAMS = frozenset({
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "ref_src",
    "si",
    "source",
})

_STOPWORDS = frozenset({
    "a", "an", "and", "announcing", "announce", "are", "by", "explainer",
    "for", "from", "how", "in", "introducing", "introduces", "is", "launch",
    "launched", "launches", "new", "of", "on", "or", "release", "released",
    "releases", "the", "to", "update", "using", "via", "video", "vs",
    "versus", "what", "why", "with",
})

_SLUG_DROP_WORDS = frozenset({
    "a", "an", "and", "announcing", "announce", "explainer", "for", "from",
    "how", "in", "introducing", "introduces", "is", "launch", "launched",
    "launches", "new", "of", "on", "or", "release", "released", "releases",
    "the", "to", "update", "video", "why", "with",
})

_AI_RELEVANCE_RE = re.compile(
    r"\b(?:ai|llm|llms|gpt|gpt-\d+|claude|gemini|deepseek|qwen|llama|mistral|"
    r"openai|anthropic|deepmind|huggingface|hugging\s+face|transformer|"
    r"reasoning|agent|agents|agentic|mcp|model\s+weights|open\s+weights|"
    r"neural|diffusion|rag|inference|vllm|ollama|benchmark|swe-bench|"
    r"fine-tun(?:e|ing)|multimodal|embedding|pytorch|cuda|grok|xai|"
    r"copilot|cursor|codex|synthetic\s+data|rlhf|grpo)\b",
    re.IGNORECASE,
)

_FIT_KEYWORDS_RE = re.compile(
    r"\b(?:benchmark|eval|release|launch|open[- ]source|open[- ]weights|"
    r"architecture|vs\.?|versus|comparison|cli|sdk|mcp|agent|latency|"
    r"throughput|pricing|context|cve|postmortem|outage|tutorial|walkthrough)\b",
    re.IGNORECASE,
)

DEFAULT_AI_FEEDS: tuple[tuple[str, str], ...] = (
    ("openai_news", "https://openai.com/news/rss.xml"),
    ("google_ai_blog", "https://blog.google/technology/ai/rss/"),
    ("huggingface_blog", "https://huggingface.co/blog/feed.xml"),
    ("simon_willison_ai", "https://simonwillison.net/tags/ai/atom/"),
    ("gh_ollama", "https://github.com/ollama/ollama/releases.atom"),
    ("gh_vllm", "https://github.com/vllm-project/vllm/releases.atom"),
    ("gh_mcp", "https://github.com/modelcontextprotocol/specification/releases.atom"),
)

_ARXIV_URL_RE = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf|html)|huggingface\.co/papers)/(\d{4}\.\d{4,5})(?:v\d+)?\b",
    re.IGNORECASE,
)
_GITHUB_RELEASE_RE = re.compile(
    r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/releases/tag/([^/?#]+)",
    re.IGNORECASE,
)
_HN_ITEM_RE = re.compile(r"news\.ycombinator\.com/item\?(?:[^#]*&)?id=(\d+)\b", re.IGNORECASE)


class TopicScoutError(ValueError):
    """Raised when topic scout inputs, URLs, XML payloads, or store paths are invalid."""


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
        try:
            dt = parsedate_to_datetime(raw.strip())
        except (TypeError, ValueError):
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _add_days(base_dt: datetime, days: int) -> str:
    return _format_utc(_utc_now(base_dt) + timedelta(days=int(days)))


def _clean_text(value: Any, max_len: int) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(html.unescape(value).split()).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3].rstrip() + "..."
    return cleaned


def canonicalize_url(raw_url: str) -> str:
    """Normalize an HTTP(S) URL for deterministic Layer 1 deduplication."""
    if not isinstance(raw_url, str):
        raise TopicScoutError("invalid_source_url")
    raw = raw_url.strip()
    if not raw or len(raw) > 2048 or any(ord(ch) < 32 or ch.isspace() for ch in raw):
        raise TopicScoutError("invalid_source_url")
    try:
        parts = urlsplit(raw)
    except ValueError as exc:
        raise TopicScoutError("invalid_source_url") from exc
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise TopicScoutError("invalid_source_url")
    host = (parts.hostname or "").lower()
    if not host or "." not in host:
        raise TopicScoutError("invalid_source_url")
    if host.startswith("www.") and len(host) > 4:
        host = host[4:]
    try:
        port = parts.port
    except ValueError as exc:
        raise TopicScoutError("invalid_source_url") from exc
    netloc = host
    if port is not None and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/") or "/"
    filtered_q = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_QUERY_PARAMS
    ]
    filtered_q.sort(key=lambda pair: (pair[0], pair[1]))
    query = urlencode(filtered_q, doseq=True)
    return urlunsplit((scheme, netloc, path, query, ""))


def extract_external_id(url: str, source_item: Optional[dict[str, Any]] = None) -> str:
    """Extract a canonical external identifier (arXiv, GitHub release, or HN item) when present."""
    url_str = str(url or "").strip()
    m_arxiv = _ARXIV_URL_RE.search(url_str)
    if m_arxiv:
        return f"arxiv:{m_arxiv.group(1)}"
    m_gh = _GITHUB_RELEASE_RE.search(url_str)
    if m_gh:
        return f"gh:{m_gh.group(1).lower()}@{m_gh.group(2)}"
    m_hn = _HN_ITEM_RE.search(url_str)
    if m_hn:
        return f"hn:{m_hn.group(1)}"
    if isinstance(source_item, dict):
        hn_id = str(source_item.get("hn_id") or "").strip()
        if hn_id.isdigit():
            return f"hn:{hn_id}"
        ext = str(source_item.get("external_id") or "").strip()
        if ext and len(ext) <= 128 and re.fullmatch(r"[a-z0-9]+:[A-Za-z0-9._/@:-]+", ext):
            return ext
    return ""


def _normalize_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", str(text or "").lower())
    tokens: set[str] = set()
    for word in words:
        if word in _STOPWORDS:
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        if word and word not in _STOPWORDS:
            tokens.add(word)
    return tokens


def compute_topic_similarity(a_text: str, b_text: str) -> float:
    """Compute bounded lexical+sequence similarity in [0.0, 1.0] for topic dedup."""
    toks_a = _normalize_tokens(a_text)
    toks_b = _normalize_tokens(b_text)
    if not toks_a or not toks_b:
        return 0.0
    union = toks_a | toks_b
    jaccard = len(toks_a & toks_b) / len(union) if union else 0.0
    norm_a = " ".join(re.findall(r"[a-z0-9]+", str(a_text or "").lower()))
    norm_b = " ".join(re.findall(r"[a-z0-9]+", str(b_text or "").lower()))
    seq_ratio = SequenceMatcher(None, norm_a, norm_b).ratio() if (norm_a and norm_b) else 0.0
    return max(jaccard, 0.85 * seq_ratio)


def slugify_entity(text: str) -> str:
    """Derive a stable slug identifier for a topic entity."""
    subject = extract_clean_subject(str(text or ""))
    raw_words = re.findall(r"[a-z0-9]+", subject.lower())
    filtered = [w for w in raw_words if w not in _SLUG_DROP_WORDS]
    chosen = (filtered or raw_words)[:5]
    slug = "-".join(chosen)
    slug = re.sub(r"-{2,}", "-", slug).strip("-")[:64].strip("-")
    if len(slug) < 2 or _SAFE_SLUG_RE.fullmatch(slug) is None:
        return "ai-topic"
    return slug


def _infer_angle(title: str, summary: str = "", category: str = "") -> str:
    combined = f"{title} {summary}".strip()
    if category == "incident_analysis" or re.search(
        r"\b(?:cve-\d{4}-\d+|outage|breach|incident|postmortem|post-mortem|vulnerability|exploit)\b",
        combined,
        re.IGNORECASE,
    ):
        return "incident"
    if category == "head_to_head_comparison" or re.search(
        r"\b(?:vs\.?|versus|compared\s+to|comparison|head-to-head|alternative)\b",
        combined,
        re.IGNORECASE,
    ):
        return "comparison"
    if re.search(r"\b(?:benchmark|benchmarks|eval|evals|leaderboard|latency|throughput|mmlu|swe-bench)\b", combined, re.IGNORECASE):
        return "benchmark"
    if re.search(r"\b(?:architecture|under\s+the\s+hood|internals|how\s+.+\s+works|design)\b", combined, re.IGNORECASE):
        return "architecture"
    if re.search(r"\b(?:tutorial|walkthrough|guide|step-by-step|how\s+to)\b", combined, re.IGNORECASE):
        return "tutorial"
    if category == "model_release" or re.search(
        r"\b(?:release|released|launch|launched|introduc|announc|v\d+\.\d+|open-source|open\s+weights|model\s+card)\b",
        combined,
        re.IGNORECASE,
    ):
        return "release"
    return "explainer"


def _validate_safe_db_path(db_path: Path | str) -> Path:
    candidate = Path(db_path)
    if candidate.is_symlink():
        raise TopicScoutError("unsafe_topic_db_symlink")
    for parent in candidate.parents:
        if parent.exists() and parent.is_symlink():
            raise TopicScoutError("unsafe_topic_db_parent_symlink")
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


def init_topic_store(db_path: Path | str) -> Path:
    """Initialize the private SQLite topic ledger if absent and enforce 0700/0600 permissions."""
    path = _validate_safe_db_path(db_path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    with closing(_open_db(path)) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS topics (
                    topic_id TEXT PRIMARY KEY,
                    canonical_entity TEXT NOT NULL,
                    angle TEXT NOT NULL,
                    request_category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    suggested_topic TEXT NOT NULL,
                    public_title TEXT NOT NULL DEFAULT '',
                    public_suggested_topic TEXT NOT NULL DEFAULT '',
                    public_key_points_json TEXT NOT NULL DEFAULT '[]',
                    why_trending TEXT NOT NULL,
                    key_points_json TEXT NOT NULL,
                    source_urls_json TEXT NOT NULL,
                    source_count INTEGER NOT NULL,
                    video_fit_score INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    origin TEXT NOT NULL,
                    job_id TEXT NOT NULL DEFAULT '',
                    short_job_id TEXT NOT NULL DEFAULT '',
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    covered_at TEXT NOT NULL DEFAULT '',
                    cooldown_until TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            existing_cols = {
                str(r["name"]) for r in conn.execute("PRAGMA table_info(topics)").fetchall()
            }
            for col_name, col_def in (
                ("public_title", "TEXT NOT NULL DEFAULT ''"),
                ("public_suggested_topic", "TEXT NOT NULL DEFAULT ''"),
                ("public_key_points_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("short_job_id", "TEXT NOT NULL DEFAULT ''"),
            ):
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE topics ADD COLUMN {col_name} {col_def}")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS topic_sources (
                    canonical_url TEXT PRIMARY KEY,
                    external_id TEXT NOT NULL DEFAULT '',
                    topic_id TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    seen_at TEXT NOT NULL,
                    FOREIGN KEY (topic_id) REFERENCES topics(topic_id)
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_topic_sources_external_id
                ON topic_sources(external_id)
                WHERE external_id <> ''
                """
            )
            _ensure_generation_table(conn)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scout_runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    fetched_count INTEGER NOT NULL,
                    deduped_count INTEGER NOT NULL,
                    saved_count INTEGER NOT NULL,
                    used_llm INTEGER NOT NULL,
                    source_stats_json TEXT NOT NULL
                )
                """
            )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def _row_to_topic_dict(row: sqlite3.Row) -> dict[str, Any]:
    row_keys = set(row.keys())
    try:
        key_points = json.loads(row["key_points_json"])
    except (ValueError, TypeError):
        key_points = []
    if not isinstance(key_points, list):
        key_points = []
    public_key_points: list[Any] = []
    if "public_key_points_json" in row_keys:
        try:
            parsed_pub_kps = json.loads(row["public_key_points_json"])
        except (ValueError, TypeError):
            parsed_pub_kps = []
        if isinstance(parsed_pub_kps, list):
            public_key_points = parsed_pub_kps
    try:
        source_urls = json.loads(row["source_urls_json"])
    except (ValueError, TypeError):
        source_urls = []
    if not isinstance(source_urls, list):
        source_urls = []
    return {
        "topic_id": row["topic_id"],
        "canonical_entity": row["canonical_entity"],
        "angle": row["angle"],
        "request_category": row["request_category"],
        "title": row["title"],
        "suggested_topic": row["suggested_topic"],
        "public_title": str(row["public_title"] or "").strip() if "public_title" in row_keys else "",
        "public_suggested_topic": str(row["public_suggested_topic"] or "").strip() if "public_suggested_topic" in row_keys else "",
        "public_key_points": [str(x) for x in public_key_points[:5]],
        "why_trending": row["why_trending"],
        "key_points": [str(x) for x in key_points[:5]],
        "source_urls": [s for s in source_urls if isinstance(s, dict)][:6],
        "source_count": int(row["source_count"]),
        "video_fit_score": int(row["video_fit_score"]),
        "status": row["status"],
        "origin": row["origin"],
        "job_id": row["job_id"],
        "short_job_id": str(row["short_job_id"] or "").strip() if "short_job_id" in row_keys else "",
        "first_seen_at": row["first_seen_at"],
        "last_seen_at": row["last_seen_at"],
        "covered_at": row["covered_at"],
        "cooldown_until": row["cooldown_until"],
        "updated_at": row["updated_at"],
    }


def _read_job_json_safe(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        return {}
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _scan_job_records(data_root: Path | str) -> dict[str, dict[str, str]]:
    root = Path(data_root)
    if not root.exists() or not root.is_dir():
        return {}
    records: dict[str, dict[str, str]] = {}
    try:
        resolved_root = root.resolve()
        children = list(resolved_root.iterdir())
    except OSError:
        return {}
    for child in children:
        if child.is_symlink() or not child.is_dir() or JOB_ID_RE.fullmatch(child.name) is None:
            continue
        status_data = _read_job_json_safe(child / "status.json")
        if not status_data:
            continue
        request_data = _read_job_json_safe(child / "request.json")
        job_status = str(status_data.get("status") or "").strip().lower()
        topic = _clean_text(request_data.get("topic") or status_data.get("topic") or "", 240)
        created_dt = _parse_utc(request_data.get("created_at") or status_data.get("updated_at"))
        updated_dt = _parse_utc(status_data.get("updated_at") or request_data.get("created_at"))
        records[child.name] = {
            "job_id": child.name,
            "job_status": job_status,
            "topic": topic,
            "source_job_id": str(request_data.get("source_job_id") or "").strip(),
            "created_at": _format_utc(created_dt) if created_dt else "",
            "updated_at": _format_utc(updated_dt) if updated_dt else "",
        }
    return records


def _allocate_topic_id(seed: str, existing_ids: set[str]) -> str:
    counter = 0
    while True:
        suffix = f"|{counter}" if counter else ""
        digest_hex = hashlib.sha256(f"{seed}{suffix}".encode("utf-8")).hexdigest()[:12]
        candidate = f"topic_{digest_hex}"
        if candidate not in existing_ids:
            existing_ids.add(candidate)
            return candidate
        counter += 1


def _build_backfill_row(job_rec: dict[str, str], now_dt: datetime, existing_ids: set[str]) -> dict[str, Any]:
    job_id = job_rec["job_id"]
    raw_topic = job_rec["topic"]
    intake = classify_video_request(raw_topic)
    category = intake.get("request_category") or "technical_explainer"
    if category not in ALLOWED_CATEGORIES:
        category = "technical_explainer"
    subject = _clean_text(intake.get("subject") or raw_topic, 160) or raw_topic[:160]
    entity = slugify_entity(subject)
    angle = _infer_angle(raw_topic, category=category)
    status_val = "rendered" if job_rec["job_status"] == "completed" else "queued"
    covered_dt = _parse_utc(job_rec.get("created_at")) or now_dt
    covered_iso = _format_utc(covered_dt)
    cooldown_iso = _add_days(covered_dt, DEFAULT_COVERED_COOLDOWN_DAYS)
    topic_id = _allocate_topic_id(f"job|{job_id}|{entity}|{angle}", existing_ids)
    return {
        "topic_id": topic_id,
        "canonical_entity": entity,
        "angle": angle,
        "request_category": category,
        "title": subject[:160],
        "suggested_topic": raw_topic[:240],
        "why_trending": f"Covered by Video Factory job {job_id}",
        "key_points_json": "[]",
        "source_urls_json": "[]",
        "source_count": 0,
        "video_fit_score": 0,
        "status": status_val,
        "origin": "backfill_job",
        "job_id": job_id,
        "first_seen_at": covered_iso,
        "last_seen_at": covered_iso,
        "covered_at": covered_iso,
        "cooldown_until": cooldown_iso,
        "updated_at": _format_utc(now_dt),
    }


def sync_jobs_to_topic_ledger(
    db_path: Path | str,
    data_root: Path | str,
    *,
    now_utc: Optional[datetime] = None,
) -> dict[str, int]:
    """Reconcile linked jobs and backfill existing manual/form jobs into topics.sqlite."""
    path = init_topic_store(db_path)
    now_dt = _utc_now(now_utc)
    now_iso = _format_utc(now_dt)
    disk_jobs = _scan_job_records(data_root)
    reconciled_rendered = 0
    reconciled_failed = 0
    backfilled = 0

    with closing(_open_db(path)) as conn:
        with conn:
            rows = conn.execute("SELECT topic_id, status, job_id, short_job_id, covered_at FROM topics").fetchall()
            existing_ids = {str(r["topic_id"]) for r in rows}
            linked_job_ids = {str(r["job_id"]) for r in rows if r["job_id"]} | {
                str(r["short_job_id"]) for r in rows if r["short_job_id"]
            }

            for row in rows:
                job_id = str(row["job_id"] or "")
                if not job_id or job_id not in disk_jobs:
                    continue
                job_rec = disk_jobs[job_id]
                job_status = job_rec["job_status"]
                if row["status"] == "queued" and job_status == "completed":
                    covered_dt = _parse_utc(row["covered_at"]) or _parse_utc(job_rec["updated_at"]) or now_dt
                    covered_iso = _format_utc(covered_dt)
                    cooldown_iso = _add_days(covered_dt, DEFAULT_COVERED_COOLDOWN_DAYS)
                    conn.execute(
                        """
                        UPDATE topics
                        SET status = 'rendered', covered_at = ?, cooldown_until = ?, updated_at = ?
                        WHERE topic_id = ?
                        """,
                        (covered_iso, cooldown_iso, now_iso, row["topic_id"]),
                    )
                    reconciled_rendered += 1
                elif row["status"] == "queued" and job_status == "failed":
                    conn.execute(
                        """
                        UPDATE topics
                        SET status = 'failed', cooldown_until = '', updated_at = ?
                        WHERE topic_id = ?
                        """,
                        (now_iso, row["topic_id"]),
                    )
                    reconciled_failed += 1

            for job_id in sorted(disk_jobs):
                if job_id in linked_job_ids:
                    continue
                job_rec = disk_jobs[job_id]
                if job_rec.get("source_job_id"):
                    continue
                if job_rec["job_status"] not in {"completed", "queued", "processing", "running"}:
                    continue
                if not job_rec["topic"]:
                    continue
                entry = _build_backfill_row(job_rec, now_dt, existing_ids)
                conn.execute(
                    """
                    INSERT INTO topics (
                        topic_id, canonical_entity, angle, request_category, title,
                        suggested_topic, why_trending, key_points_json, source_urls_json,
                        source_count, video_fit_score, status, origin, job_id,
                        first_seen_at, last_seen_at, covered_at, cooldown_until, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry["topic_id"],
                        entry["canonical_entity"],
                        entry["angle"],
                        entry["request_category"],
                        entry["title"],
                        entry["suggested_topic"],
                        entry["why_trending"],
                        entry["key_points_json"],
                        entry["source_urls_json"],
                        entry["source_count"],
                        entry["video_fit_score"],
                        entry["status"],
                        entry["origin"],
                        entry["job_id"],
                        entry["first_seen_at"],
                        entry["last_seen_at"],
                        entry["covered_at"],
                        entry["cooldown_until"],
                        entry["updated_at"],
                    ),
                )
                linked_job_ids.add(job_id)
                backfilled += 1

    return {
        "reconciled_rendered": reconciled_rendered,
        "reconciled_failed": reconciled_failed,
        "backfilled": backfilled,
    }


def _http_get_bytes(url: str, *, timeout: float = DEFAULT_FETCH_TIMEOUT, max_bytes: int = MAX_FETCH_BYTES) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, application/atom+xml, application/rss+xml, application/xml, text/xml;q=0.9",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise TopicScoutError("fetch_response_too_large")
    return data


def _fetch_hn_ai(now_dt: datetime, *, lookback_hours: int = 48) -> list[dict[str, Any]]:
    cutoff_ts = int((_utc_now(now_dt) - timedelta(hours=lookback_hours)).timestamp())
    query = urlencode({
        "tags": "story",
        "numericFilters": f"points>=40,created_at_i>{cutoff_ts}",
        "hitsPerPage": 100,
    })
    url = f"https://hn.algolia.com/api/v1/search?{query}"
    payload = json.loads(_http_get_bytes(url).decode("utf-8", errors="replace"))
    hits = payload.get("hits") if isinstance(payload, dict) else None
    if not isinstance(hits, list):
        return []
    items: list[dict[str, Any]] = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        title = _clean_text(hit.get("title") or "", 180)
        if not title or _AI_RELEVANCE_RE.search(title) is None:
            continue
        obj_id = str(hit.get("objectID") or "").strip()
        target_url = str(hit.get("url") or "").strip()
        if not target_url and obj_id.isdigit():
            target_url = f"https://news.ycombinator.com/item?id={obj_id}"
        if not target_url:
            continue
        points = int(hit.get("points") or 0)
        comments = int(hit.get("num_comments") or 0)
        pub_dt = _parse_utc(hit.get("created_at"))
        items.append({
            "title": title,
            "url": target_url,
            "source": "hacker_news",
            "hn_id": obj_id if obj_id.isdigit() else "",
            "engagement": max(0, points + comments),
            "published_at": _format_utc(pub_dt) if pub_dt else "",
            "summary": f"HN {points} pts, {comments} comments",
        })
    return items


def _fetch_hf_daily_papers(now_dt: datetime) -> list[dict[str, Any]]:
    url = "https://huggingface.co/api/daily_papers"
    raw = json.loads(_http_get_bytes(url).decode("utf-8", errors="replace"))
    if not isinstance(raw, list):
        return []
    items: list[dict[str, Any]] = []
    for entry in raw[:30]:
        if not isinstance(entry, dict):
            continue
        paper = entry.get("paper") if isinstance(entry.get("paper"), dict) else entry
        paper_id = str(paper.get("id") or entry.get("id") or "").strip()
        title = _clean_text(entry.get("title") or paper.get("title") or "", 180)
        if not paper_id or not title:
            continue
        if re.fullmatch(r"\d{4}\.\d{4,5}", paper_id):
            paper_url = f"https://arxiv.org/abs/{paper_id}"
            ext_id = f"arxiv:{paper_id}"
        else:
            paper_url = f"https://huggingface.co/papers/{paper_id}"
            ext_id = ""
        upvotes = int(paper.get("upvotes") or entry.get("upvotes") or 0)
        summary = _clean_text(paper.get("summary") or entry.get("summary") or "", 260)
        pub_dt = _parse_utc(paper.get("publishedAt") or entry.get("publishedAt"))
        items.append({
            "title": title,
            "url": paper_url,
            "source": "huggingface_papers",
            "external_id": ext_id,
            "engagement": max(0, upvotes),
            "published_at": _format_utc(pub_dt) if pub_dt else _format_utc(now_dt),
            "summary": summary,
        })
    return items


def _parse_feed_xml(xml_text: str, source_name: str, now_dt: datetime, *, max_age_days: int = 7) -> list[dict[str, Any]]:
    if _XML_UNSAFE_RE.search(xml_text):
        raise TopicScoutError("unsafe_xml_doctype")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise TopicScoutError("invalid_feed_xml") from exc

    cutoff = _utc_now(now_dt) - timedelta(days=max_age_days)
    items: list[dict[str, Any]] = []
    atom_ns = "{http://www.w3.org/2005/Atom}"

    def _text(node: ET.Element, *tags: str) -> str:
        for tag in tags:
            child = node.find(tag)
            if child is not None and child.text:
                return child.text.strip()
        return ""

    is_github_rel = source_name.startswith("gh_")
    repo_label = ""
    if is_github_rel:
        feed_title = _text(root, f"{atom_ns}title", "title")
        m_repo = re.search(r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", feed_title)
        repo_label = m_repo.group(1) if m_repo else source_name.removeprefix("gh_")

    # RSS 2.0 items
    rss_items = root.findall("./channel/item")
    for elem in rss_items[:25]:
        title = _clean_text(_text(elem, "title"), 180)
        link = _text(elem, "link")
        pub_dt = _parse_utc(_text(elem, "pubDate", "{http://purl.org/dc/elements/1.1/}date"))
        summary = _clean_text(re.sub(r"<[^>]+>", " ", _text(elem, "description")), 240)
        if not title or not link:
            continue
        if pub_dt is not None and pub_dt < cutoff:
            continue
        items.append({
            "title": title,
            "url": link,
            "source": source_name,
            "engagement": 25,
            "published_at": _format_utc(pub_dt) if pub_dt else "",
            "summary": summary,
        })

    # Atom entries
    atom_entries = root.findall(f"./{atom_ns}entry") or root.findall("./entry")
    for elem in atom_entries[:25]:
        title = _clean_text(_text(elem, f"{atom_ns}title", "title"), 180)
        link = ""
        for link_el in list(elem.findall(f"{atom_ns}link")) + list(elem.findall("link")):
            rel = (link_el.attrib.get("rel") or "alternate").lower()
            href = (link_el.attrib.get("href") or "").strip()
            if href and rel in {"alternate", ""}:
                link = href
                break
            if href and not link:
                link = href
        pub_dt = _parse_utc(
            _text(elem, f"{atom_ns}published", f"{atom_ns}updated", "published", "updated")
        )
        raw_sum = _text(elem, f"{atom_ns}summary", f"{atom_ns}content", "summary", "content")
        summary = _clean_text(re.sub(r"<[^>]+>", " ", raw_sum), 240)
        if not title or not link:
            continue
        if is_github_rel and repo_label and repo_label.lower() not in title.lower():
            title = f"{repo_label} {title}"
        if pub_dt is not None and pub_dt < cutoff:
            continue
        items.append({
            "title": title,
            "url": link,
            "source": source_name,
            "engagement": 30 if is_github_rel else 25,
            "published_at": _format_utc(pub_dt) if pub_dt else "",
            "summary": summary,
        })
    return items


def _fetch_rss_feeds(
    now_dt: datetime,
    *,
    feeds: Iterable[tuple[str, str]] = DEFAULT_AI_FEEDS,
    max_age_days: int = 7,
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    for source_name, feed_url in feeds:
        try:
            xml_bytes = _http_get_bytes(feed_url)
            xml_text = xml_bytes.decode("utf-8", errors="replace")
            collected.extend(_parse_feed_xml(xml_text, source_name, now_dt, max_age_days=max_age_days))
        except Exception:
            continue
    return collected


def _is_layer2_blocking(row: dict[str, Any], now_dt: datetime) -> bool:
    status = str(row.get("status") or "")
    if status in {"candidate", "queued"}:
        return True
    if status == "failed":
        return False
    if status in {"rendered", "dismissed", "snoozed"}:
        cooldown_dt = _parse_utc(row.get("cooldown_until"))
        if cooldown_dt is not None:
            return cooldown_dt > now_dt
        return status == "rendered"
    return False


def _is_layer1_source_blocking(row: dict[str, Any], now_dt: datetime) -> bool:
    status = str(row.get("status") or "")
    if status in {"candidate", "queued", "rendered"}:
        return True
    cooldown_dt = _parse_utc(row.get("cooldown_until"))
    return cooldown_dt is not None and cooldown_dt > now_dt


def _load_ledger_snapshot(
    db_path: Path,
    now_dt: datetime,
    *,
    disk_jobs: Optional[dict[str, dict[str, str]]] = None,
) -> tuple[list[dict[str, Any]], set[str], set[str]]:
    if not db_path.exists():
        rows: list[dict[str, Any]] = []
        active_urls: set[str] = set()
        active_ext_ids: set[str] = set()
        if disk_jobs:
            existing_ids: set[str] = set()
            for job_id in sorted(disk_jobs):
                job_rec = disk_jobs[job_id]
                if job_rec["job_status"] in {"completed", "queued", "processing", "running"} and job_rec["topic"]:
                    rows.append(_build_backfill_row(job_rec, now_dt, existing_ids))
        return rows, active_urls, active_ext_ids

    with closing(_open_db(db_path, read_only=True)) as conn:
        topic_rows = conn.execute("SELECT * FROM topics ORDER BY updated_at DESC").fetchall()
        rows = [_row_to_topic_dict(r) for r in topic_rows]
        source_rows = conn.execute("SELECT canonical_url, external_id, topic_id FROM topic_sources").fetchall()

    by_id = {r["topic_id"]: r for r in rows}
    active_urls = set()
    active_ext_ids = set()
    for src in source_rows:
        parent = by_id.get(str(src["topic_id"]))
        if parent and _is_layer1_source_blocking(parent, now_dt):
            active_urls.add(str(src["canonical_url"]))
            ext = str(src["external_id"] or "")
            if ext:
                active_ext_ids.add(ext)
    return rows, active_urls, active_ext_ids


def _score_cluster(cluster: dict[str, Any], now_dt: datetime) -> int:
    engagement = max(0, int(cluster["engagement"]))
    eng_pts = min(35.0, math.log1p(engagement) * 5.2)
    distinct_sources = len(cluster["sources"])
    corr_pts = min(30.0, max(0, distinct_sources - 1) * 15.0)
    if any(s in {"openai_news", "google_ai_blog", "huggingface_blog", "huggingface_papers"} for s in cluster["sources"]):
        corr_pts = min(30.0, corr_pts + 8.0)

    recency_pts = 4.0
    pub_dt = cluster.get("latest_published_dt")
    if pub_dt is not None:
        age_hours = max(0.0, (now_dt - pub_dt).total_seconds() / 3600.0)
        if age_hours <= 24.0:
            recency_pts = 15.0
        elif age_hours <= 72.0:
            recency_pts = 10.0
        elif age_hours <= 168.0:
            recency_pts = 6.0

    combined = f"{cluster['title']} {cluster['summary']}"
    fit_matches = len(set(m.lower() for m in _FIT_KEYWORDS_RE.findall(combined)))
    fit_pts = min(20.0, 4.0 + fit_matches * 4.5)
    return max(1, min(100, int(round(eng_pts + corr_pts + recency_pts + fit_pts))))


def _build_clusters(
    raw_items: list[dict[str, Any]],
    active_urls: set[str],
    active_ext_ids: set[str],
    now_dt: datetime,
) -> list[dict[str, Any]]:
    clusters: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        title = _clean_text(item.get("title") or "", 180)
        if not title:
            continue
        try:
            canon_url = canonicalize_url(str(item.get("url") or ""))
        except TopicScoutError:
            continue
        ext_id = extract_external_id(canon_url, item)
        if canon_url in active_urls or (ext_id and ext_id in active_ext_ids):
            continue

        source_name = _clean_text(str(item.get("source") or "web"), 48) or "web"
        summary = _clean_text(item.get("summary") or "", 260)
        engagement = max(0, int(item.get("engagement") or 0))
        pub_dt = _parse_utc(item.get("published_at"))
        pub_iso = _format_utc(pub_dt) if pub_dt else ""
        src_entry = {
            "title": title,
            "url": canon_url,
            "source": source_name,
            "external_id": ext_id,
            "published_at": pub_iso,
            "engagement": engagement,
        }

        matched = None
        for cluster in clusters:
            if (
                canon_url in cluster["canonical_urls"]
                or (ext_id and ext_id in cluster["external_ids"])
                or compute_topic_similarity(title, cluster["title"]) >= 0.52
            ):
                matched = cluster
                break

        if matched is None:
            clusters.append({
                "title": title,
                "summary": summary,
                "engagement": engagement,
                "sources": {source_name},
                "canonical_urls": {canon_url},
                "external_ids": {ext_id} if ext_id else set(),
                "source_items": [src_entry],
                "latest_published_dt": pub_dt,
            })
        else:
            if canon_url not in matched["canonical_urls"]:
                matched["canonical_urls"].add(canon_url)
                matched["source_items"].append(src_entry)
                matched["engagement"] += engagement
            if ext_id:
                matched["external_ids"].add(ext_id)
            matched["sources"].add(source_name)
            if len(summary) > len(matched["summary"]):
                matched["summary"] = summary
            if pub_dt is not None and (
                matched["latest_published_dt"] is None or pub_dt > matched["latest_published_dt"]
            ):
                matched["latest_published_dt"] = pub_dt

    for cluster in clusters:
        intake = classify_video_request(f"{cluster['title']} {cluster['summary']}")
        cat = intake.get("request_category") or "technical_explainer"
        if cat not in ALLOWED_CATEGORIES:
            cat = "technical_explainer"
        cluster["request_category"] = cat
        cluster["canonical_entity"] = slugify_entity(intake.get("subject") or cluster["title"])
        cluster["angle"] = _infer_angle(cluster["title"], cluster["summary"], cat)
        cluster["heuristic_score"] = _score_cluster(cluster, now_dt)
    clusters.sort(key=lambda c: (-c["heuristic_score"], -len(c["sources"]), c["title"]))
    return clusters


def _matches_blocking_history(
    *,
    entity: str,
    angle: str,
    title: str,
    suggested_topic: str,
    blocking_rows: list[dict[str, Any]],
    similarity_threshold: float,
) -> bool:
    for row in blocking_rows:
        if row["canonical_entity"] == entity and row["angle"] == angle:
            return True
        if compute_topic_similarity(title, row["title"]) >= similarity_threshold:
            return True
        if suggested_topic and compute_topic_similarity(suggested_topic, row["title"]) >= similarity_threshold:
            return True
        if row.get("suggested_topic"):
            if compute_topic_similarity(title, row["suggested_topic"]) >= similarity_threshold:
                return True
            if suggested_topic and compute_topic_similarity(suggested_topic, row["suggested_topic"]) >= similarity_threshold:
                return True
    return False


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


def _default_suggested_topic(cluster: dict[str, Any]) -> str:
    return _clean_text(cluster["title"], 240)


def _default_key_points(cluster: dict[str, Any]) -> list[str]:
    # Scout metadata belongs on the card. Do not turn it into a script requirement.
    return [_clean_text(cluster["summary"], 110)] if cluster["summary"] else []


def _default_public_title(cluster: dict[str, Any]) -> str:
    return _clean_text(cluster["title"], 160)


def _default_public_topic(cluster: dict[str, Any]) -> str:
    return _clean_text(f"Explain {cluster['title']} in plain English. Why would it matter to the viewer?", 240)


def _default_public_key_points(cluster: dict[str, Any]) -> list[str]:
    return _default_key_points(cluster)


def _build_llm_prompts(clusters: list[dict[str, Any]], history_rows: list[dict[str, Any]], max_candidates: int) -> tuple[str, str]:
    system_prompt = (
        "You are an editorial producer for an AI YouTube channel serving BOTH technical builders AND curious mainstream viewers. "
        "Review candidate trending AI stories against covered/dismissed topic history. "
        "Reject any candidate that duplicates or closely paraphrases a recent topic in history, "
        "unless it represents a genuinely distinct angle. Prefer stories with concrete benchmarks, "
        "real-world impact, open-source workflows, or clear head-to-head comparisons. "
        "For EACH selected candidate, produce BOTH: "
        "(1) technical framing ('title', 'suggested_topic', 'key_points') for developers/engineers, AND "
        "(2) broad public framing ('public_title', 'public_suggested_topic', 'public_key_points') written in plain, curiosity-driven English "
        "focused on everyday impact, real cost, and honest limits with zero unexplained jargon. "
        "Tie each point to a specific detail or question in the source. Never assume benchmarks, pricing, CLI steps or a confirmed cause. "
        "Return strict JSON only: {\"selected\": [{\"cluster_index\": 0, \"duplicate_of_id\": null, "
        "\"canonical_entity\": \"slug\", \"angle\": \"release|benchmark|architecture|comparison|incident|tutorial|explainer\", "
        "\"request_category\": \"model_release|tool_or_framework|head_to_head_comparison|incident_analysis|technical_explainer\", "
        "\"title\": \"short technical headline\", \"suggested_topic\": \"clear technical YouTube video topic prompt\", "
        "\"public_title\": \"plain-English curiosity headline for general viewers\", "
        "\"public_suggested_topic\": \"plain-English YouTube topic prompt focused on real-world impact\", "
        "\"public_key_points\": [\"everyday impact 1\", \"real cost/benefit 2\", \"honest limit 3\"], "
        "\"why_trending\": \"concise 1-sentence rationale\", \"key_points\": [\"point 1\", \"point 2\", \"point 3\"], "
        "\"video_fit_score\": 85}]}."
    )
    compact_clusters = [
        {
            "cluster_index": idx,
            "title": c["title"],
            "summary": c["summary"][:180],
            "sources": sorted(c["sources"]),
            "source_count": len(c["sources"]),
            "engagement": c["engagement"],
            "heuristic_score": c["heuristic_score"],
            "suggested_entity": c["canonical_entity"],
            "suggested_angle": c["angle"],
            "suggested_category": c["request_category"],
        }
        for idx, c in enumerate(clusters)
    ]
    compact_history = [
        {
            "topic_id": r["topic_id"],
            "canonical_entity": r["canonical_entity"],
            "angle": r["angle"],
            "title": r["title"],
            "status": r["status"],
            "covered_at": r["covered_at"],
        }
        for r in history_rows[:100]
    ]
    user_prompt = json.dumps(
        {
            "max_select": max_candidates,
            "candidates": compact_clusters,
            "recent_history": compact_history,
        },
        ensure_ascii=True,
    )
    return system_prompt, user_prompt


def _candidate_from_cluster(cluster: dict[str, Any], *, llm_item: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    if llm_item is not None:
        entity = slugify_entity(llm_item.get("canonical_entity") or cluster["canonical_entity"])
        angle = str(llm_item.get("angle") or "").strip().lower()
        if angle not in ALLOWED_ANGLES:
            angle = cluster["angle"]
        cat = str(llm_item.get("request_category") or "").strip().lower()
        if cat not in ALLOWED_CATEGORIES:
            cat = cluster["request_category"]
        title = _clean_text(llm_item.get("title") or cluster["title"], 160) or cluster["title"][:160]
        suggested_topic = _clean_text(llm_item.get("suggested_topic") or "", 240) or _default_suggested_topic(cluster)
        public_title = _clean_text(llm_item.get("public_title") or "", 160) or _default_public_title(cluster)
        public_suggested_topic = _clean_text(llm_item.get("public_suggested_topic") or "", 240) or _default_public_topic(cluster)
        why_trending = _clean_text(llm_item.get("why_trending") or "", 300) or (
            f"Trending across {len(cluster['sources'])} source(s): {', '.join(sorted(cluster['sources']))}"
        )
        raw_kps = llm_item.get("key_points")
        if isinstance(raw_kps, list):
            key_points = [_clean_text(str(k), 120) for k in raw_kps if _clean_text(str(k), 120)][:5]
        else:
            key_points = []
        if not key_points:
            key_points = _default_key_points(cluster)
        raw_pub_kps = llm_item.get("public_key_points")
        if isinstance(raw_pub_kps, list):
            public_key_points = [_clean_text(str(k), 120) for k in raw_pub_kps if _clean_text(str(k), 120)][:5]
        else:
            public_key_points = []
        if not public_key_points:
            public_key_points = _default_public_key_points(cluster)
        raw_score = llm_item.get("video_fit_score")
        try:
            # Keep freshness, source breadth, engagement and bounded YouTube demand
            # in the ranking even when the model supplies an editorial score.
            editorial = max(0, min(100, int(raw_score)))
            fit_score = round(0.6 * cluster["heuristic_score"] + 0.4 * editorial)
        except (TypeError, ValueError, OverflowError):
            fit_score = cluster["heuristic_score"]
    else:
        entity = cluster["canonical_entity"]
        angle = cluster["angle"]
        cat = cluster["request_category"]
        title = _clean_text(cluster["title"], 160)
        suggested_topic = _default_suggested_topic(cluster)
        public_title = _default_public_title(cluster)
        public_suggested_topic = _default_public_topic(cluster)
        why_trending = _clean_text(
            cluster["summary"] or f"Trending across {len(cluster['sources'])} source(s): {', '.join(sorted(cluster['sources']))}",
            300,
        )
        key_points = _default_key_points(cluster)
        public_key_points = _default_public_key_points(cluster)
        fit_score = cluster["heuristic_score"]

    return {
        "canonical_entity": entity,
        "angle": angle,
        "request_category": cat,
        "title": title,
        "suggested_topic": suggested_topic,
        "public_title": public_title,
        "public_suggested_topic": public_suggested_topic,
        "public_key_points": public_key_points,
        "why_trending": why_trending,
        "key_points": key_points,
        "source_urls": cluster["source_items"][:6],
        "source_count": len(cluster["sources"]),
        "video_fit_score": fit_score,
    }


def run_topic_scout(
    *,
    db_path: Path | str,
    data_root: Path | str,
    max_candidates: int = 5,
    now_utc: Optional[datetime] = None,
    fetchers: Optional[Iterable[Callable[[datetime], list[dict[str, Any]]]]] = None,
    tavily_fn: Optional[Callable[..., list[dict[str, Any]]]] = None,
    llm_fn: Optional[Callable[[str, str], str]] = None,
    dry_run: bool = False,
    style_db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Fetch trending AI topics, deduplicate against ledger + jobs in 3 layers, and store top candidates."""
    path = _validate_safe_db_path(db_path)
    max_keep = max(1, min(int(max_candidates), 10))
    now_dt = _utc_now(now_utc)
    now_iso = _format_utc(now_dt)

    if dry_run:
        disk_jobs = _scan_job_records(data_root)
        history_rows, active_urls, active_ext_ids = _load_ledger_snapshot(path, now_dt, disk_jobs=disk_jobs)
    else:
        sync_jobs_to_topic_ledger(path, data_root, now_utc=now_dt)
        history_rows, active_urls, active_ext_ids = _load_ledger_snapshot(path, now_dt)

    blocking_rows = [r for r in history_rows if _is_layer2_blocking(r, now_dt)]

    active_fetchers = list(fetchers) if fetchers is not None else [
        _fetch_hn_ai,
        _fetch_hf_daily_papers,
        _fetch_rss_feeds,
    ]
    raw_items: list[dict[str, Any]] = []
    source_stats: dict[str, dict[str, Any]] = {}
    for idx, fn in enumerate(active_fetchers):
        stat_key = getattr(fn, "__name__", "").removeprefix("_fetch_")
        if not stat_key or stat_key == "<lambda>":
            stat_key = f"source_{idx + 1}"
        try:
            fetched = fn(now_dt) or []
            raw_items.extend(fetched)
            source_stats[stat_key] = {"ok": True, "fetched": len(fetched)}
        except Exception as exc:
            source_stats[stat_key] = {"ok": False, "fetched": 0, "error": type(exc).__name__}

    if tavily_fn is not None:
        tavily_queries = (
            "trending AI model release benchmark developer tool",
            "new open source AI agent framework launch",
        )
        tavily_count = 0
        tavily_ok = True
        tavily_err = ""
        for tq in tavily_queries:
            try:
                t_results = tavily_fn(tq, max_results=6, recency_days=3) or []
                for res in t_results:
                    if isinstance(res, dict) and res.get("url") and res.get("title"):
                        raw_items.append({
                            "title": res.get("title"),
                            "url": res.get("url"),
                            "source": "tavily_news",
                            "engagement": 30,
                            "published_at": res.get("published_date") or "",
                            "summary": _clean_text(res.get("content") or "", 240),
                        })
                        tavily_count += 1
            except Exception as exc:
                tavily_ok = False
                tavily_err = type(exc).__name__
        source_stats["tavily_news"] = {"ok": tavily_ok, "fetched": tavily_count}
        if tavily_err:
            source_stats["tavily_news"]["error"] = tavily_err

    fetched_count = len(raw_items)
    clusters = _build_clusters(raw_items, active_urls, active_ext_ids, now_dt)

    # Optional read-only YouTube demand validation boost (0 API calls; fresh local observations only)
    if style_db_path is not None:
        yt_boosted = 0
        for c in clusters:
            try:
                yt_demand = get_youtube_demand_boost(
                    style_db_path,
                    title=c["title"],
                    canonical_entity=c["canonical_entity"],
                    now_utc=now_dt,
                )
            except Exception:
                yt_demand = {"boost": 0, "matched_outliers": 0, "top_appeal_score": 0, "top_outlier_ratio": 0.0}
            if yt_demand.get("boost", 0) > 0:
                c["heuristic_score"] = min(100, int(c["heuristic_score"]) + int(yt_demand["boost"]))
                c["youtube_demand"] = yt_demand
                yt_boosted += 1
        if yt_boosted > 0:
            clusters.sort(key=lambda c: (-c["heuristic_score"], -len(c["sources"]), c["title"]))
            source_stats["youtube_demand_cache"] = {"ok": True, "boosted_clusters": yt_boosted}

    # Layer 2: deterministic entity+angle + high-overlap filter against blocking history
    layer2_clusters = [
        c for c in clusters
        if not _matches_blocking_history(
            entity=c["canonical_entity"],
            angle=c["angle"],
            title=c["title"],
            suggested_topic="",
            blocking_rows=blocking_rows,
            similarity_threshold=0.72,
        )
    ]
    deduped_count = len(layer2_clusters)
    shortlist = layer2_clusters[:16]

    # Layer 3: LLM semantic dedup & editorial scoring with deterministic fallback
    used_llm = False
    raw_candidates: list[dict[str, Any]] = []
    if llm_fn is not None and shortlist:
        sys_prompt, user_prompt = _build_llm_prompts(shortlist, history_rows, max_keep)
        try:
            llm_raw = llm_fn(sys_prompt, user_prompt)
            parsed = _extract_json_object(llm_raw)
        except Exception:
            parsed = None
        if isinstance(parsed, dict) and isinstance(parsed.get("selected"), list):
            used_llm = True
            seen_cluster_indices: set[int] = set()
            for item in parsed["selected"]:
                if not isinstance(item, dict):
                    continue
                dup_id = item.get("duplicate_of_id")
                if dup_id is not None and str(dup_id).strip().lower() not in {"", "null", "none"}:
                    continue
                try:
                    c_idx = int(item.get("cluster_index"))
                except (TypeError, ValueError):
                    continue
                if not (0 <= c_idx < len(shortlist)) or c_idx in seen_cluster_indices:
                    continue
                seen_cluster_indices.add(c_idx)
                raw_candidates.append(_candidate_from_cluster(shortlist[c_idx], llm_item=item))

    if not used_llm:
        raw_candidates = [_candidate_from_cluster(c) for c in shortlist]

    # Post-LLM deterministic safety guard (history + intra-batch dedup)
    accepted: list[dict[str, Any]] = []
    existing_ids = {str(r["topic_id"]) for r in history_rows}
    batch_rows: list[dict[str, Any]] = []
    for cand in sorted(raw_candidates, key=lambda item: -item["video_fit_score"]):
        if len(accepted) >= max_keep:
            break
        if _matches_blocking_history(
            entity=cand["canonical_entity"],
            angle=cand["angle"],
            title=cand["title"],
            suggested_topic=cand["suggested_topic"],
            blocking_rows=blocking_rows + batch_rows,
            similarity_threshold=0.68,
        ):
            continue
        topic_id = _allocate_topic_id(
            f"{cand['canonical_entity']}|{cand['angle']}|{now_dt.strftime('%Y-%m-%d')}",
            existing_ids,
        )
        full_cand = {
            "topic_id": topic_id,
            **cand,
            "status": "candidate",
            "origin": "scout",
            "job_id": "",
            "first_seen_at": now_iso,
            "last_seen_at": now_iso,
            "covered_at": "",
            "cooldown_until": "",
            "updated_at": now_iso,
        }
        accepted.append(full_cand)
        batch_rows.append(full_cand)

    run_id = "run_" + hashlib.sha256(f"{now_iso}|{fetched_count}|{len(accepted)}".encode("utf-8")).hexdigest()[:12]
    if not dry_run:
        init_topic_store(path)
        with closing(_open_db(path)) as conn:
            with conn:
                for cand in accepted:
                    conn.execute(
                        """
                        INSERT INTO topics (
                            topic_id, canonical_entity, angle, request_category, title,
                            suggested_topic, public_title, public_suggested_topic, public_key_points_json,
                            why_trending, key_points_json, source_urls_json,
                            source_count, video_fit_score, status, origin, job_id,
                            first_seen_at, last_seen_at, covered_at, cooldown_until, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            cand["topic_id"],
                            cand["canonical_entity"],
                            cand["angle"],
                            cand["request_category"],
                            cand["title"],
                            cand["suggested_topic"],
                            cand.get("public_title", ""),
                            cand.get("public_suggested_topic", ""),
                            json.dumps(cand.get("public_key_points", []), ensure_ascii=True),
                            cand["why_trending"],
                            json.dumps(cand["key_points"], ensure_ascii=True),
                            json.dumps(cand["source_urls"], ensure_ascii=True),
                            cand["source_count"],
                            cand["video_fit_score"],
                            cand["status"],
                            cand["origin"],
                            cand["job_id"],
                            cand["first_seen_at"],
                            cand["last_seen_at"],
                            cand["covered_at"],
                            cand["cooldown_until"],
                            cand["updated_at"],
                        ),
                    )
                    for src in cand["source_urls"]:
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO topic_sources (
                                canonical_url, external_id, topic_id, source_name, seen_at
                            ) VALUES (?, ?, ?, ?, ?)
                            """,
                            (
                                src["url"],
                                str(src.get("external_id") or ""),
                                cand["topic_id"],
                                str(src.get("source") or "web"),
                                now_iso,
                            ),
                        )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO scout_runs (
                        run_id, created_at, fetched_count, deduped_count, saved_count, used_llm, source_stats_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        now_iso,
                        fetched_count,
                        deduped_count,
                        len(accepted),
                        1 if used_llm else 0,
                        json.dumps(source_stats, ensure_ascii=True),
                    ),
                )

    return {
        "ok": True,
        "schema_version": TOPIC_SCOUT_SCHEMA_VERSION,
        "run_id": run_id,
        "created_at": now_iso,
        "fetched_count": fetched_count,
        "deduped_count": deduped_count,
        "saved_count": len(accepted),
        "used_llm": used_llm,
        "dry_run": bool(dry_run),
        "source_stats": source_stats,
        "candidates": accepted,
    }


def list_topics(
    db_path: Path | str,
    *,
    status_filter: str = "candidate",
    limit: int = 50,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Read-only projection of topics in the ledger without mutating or creating the database."""
    _ = now_utc
    path = _validate_safe_db_path(db_path)
    filt = str(status_filter or "candidate").strip().lower()
    if filt not in {"candidate", "covered", "dismissed", "all"}:
        raise TopicScoutError("invalid_status_filter")
    lim = max(1, min(int(limit), 200))

    empty_counts = {"candidate": 0, "covered": 0, "dismissed": 0, "all": 0}
    if not path.exists():
        return {
            "schema_version": TOPIC_SCOUT_SCHEMA_VERSION,
            "topics": [],
            "counts": empty_counts,
            "last_run": None,
        }

    with closing(_open_db(path, read_only=True)) as conn:
        count_rows = conn.execute("SELECT status, COUNT(*) AS cnt FROM topics GROUP BY status").fetchall()
        counts = dict(empty_counts)
        for cr in count_rows:
            st = str(cr["status"])
            cnt = int(cr["cnt"])
            counts["all"] += cnt
            if st in {"candidate", "failed"}:
                counts["candidate"] += cnt
            elif st in {"queued", "rendered"}:
                counts["covered"] += cnt
            elif st in {"dismissed", "snoozed"}:
                counts["dismissed"] += cnt

        where_map = {
            "candidate": "WHERE status IN ('candidate', 'failed')",
            "covered": "WHERE status IN ('queued', 'rendered')",
            "dismissed": "WHERE status IN ('dismissed', 'snoozed')",
            "all": "",
        }
        order_sql = (
            "ORDER BY video_fit_score DESC, last_seen_at DESC"
            if filt == "candidate"
            else "ORDER BY updated_at DESC, video_fit_score DESC"
        )
        rows = conn.execute(
            f"SELECT * FROM topics {where_map[filt]} {order_sql} LIMIT ?",
            (lim,),
        ).fetchall()
        run_row = conn.execute(
            "SELECT * FROM scout_runs ORDER BY created_at DESC LIMIT 1"
        ).fetchone()

    last_run = None
    if run_row is not None:
        try:
            stats = json.loads(run_row["source_stats_json"])
        except (ValueError, TypeError):
            stats = {}
        last_run = {
            "run_id": run_row["run_id"],
            "created_at": run_row["created_at"],
            "fetched_count": int(run_row["fetched_count"]),
            "deduped_count": int(run_row["deduped_count"]),
            "saved_count": int(run_row["saved_count"]),
            "used_llm": bool(run_row["used_llm"]),
            "source_stats": stats if isinstance(stats, dict) else {},
        }
    return {
        "schema_version": TOPIC_SCOUT_SCHEMA_VERSION,
        "topics": [_row_to_topic_dict(r) for r in rows],
        "counts": counts,
        "last_run": last_run,
    }


def get_topic(db_path: Path | str, topic_id: str) -> Optional[dict[str, Any]]:
    """Read-only lookup for a single topic by validated topic_id."""
    tid = str(topic_id or "").strip()
    if TOPIC_ID_RE.fullmatch(tid) is None:
        raise TopicScoutError("invalid_topic_id")
    path = _validate_safe_db_path(db_path)
    if not path.exists():
        return None
    with closing(_open_db(path, read_only=True)) as conn:
        row = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (tid,)).fetchone()
    return _row_to_topic_dict(row) if row is not None else None


def apply_topic_action(
    db_path: Path | str,
    topic_id: str,
    *,
    action: str,
    days: Optional[int] = None,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Update topic status for operator dismiss, snooze, or restore actions."""
    tid = str(topic_id or "").strip()
    if TOPIC_ID_RE.fullmatch(tid) is None:
        raise TopicScoutError("invalid_topic_id")
    act = str(action or "").strip().lower()
    if act not in {"dismiss", "snooze", "restore"}:
        raise TopicScoutError("invalid_topic_action")
    now_dt = _utc_now(now_utc)
    now_iso = _format_utc(now_dt)

    if act == "dismiss":
        new_status = "dismissed"
        cooldown = _add_days(now_dt, DEFAULT_DISMISSED_COOLDOWN_DAYS)
    elif act == "snooze":
        if days is not None and (isinstance(days, bool) or type(days) is not int or not 1 <= days <= 90):
            raise TopicScoutError("invalid_snooze_days")
        snooze_days = DEFAULT_SNOOZE_DAYS if days is None else days
        new_status = "snoozed"
        cooldown = _add_days(now_dt, snooze_days)
    else:
        new_status = "candidate"
        cooldown = ""

    path = init_topic_store(db_path)
    with closing(_open_db(path)) as conn:
        with conn:
            row = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (tid,)).fetchone()
            if row is None:
                raise TopicScoutError("topic_not_found")
            conn.execute(
                """
                UPDATE topics
                SET status = ?, cooldown_until = ?, updated_at = ?
                WHERE topic_id = ?
                """,
                (new_status, cooldown, now_iso, tid),
            )
            updated = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (tid,)).fetchone()
    assert updated is not None
    return _row_to_topic_dict(updated)


def _apply_topic_queued(conn: sqlite3.Connection, tid: str, aspect_ratio: str, job_id: str, now_dt: datetime) -> None:
    now_iso = _format_utc(now_dt)
    if aspect_ratio == "9:16":
        conn.execute(
            "UPDATE topics SET short_job_id = ?, updated_at = ? WHERE topic_id = ?",
            (job_id, now_iso, tid),
        )
        return
    conn.execute(
        """
        UPDATE topics
        SET status = 'queued', job_id = ?, covered_at = ?, cooldown_until = ?, updated_at = ?
        WHERE topic_id = ?
        """,
        (job_id, now_iso, _add_days(now_dt, DEFAULT_COVERED_COOLDOWN_DAYS), now_iso, tid),
    )


def _clean_queue_args(topic_id: str, job_id: str) -> tuple[str, str]:
    tid = str(topic_id or "").strip()
    if TOPIC_ID_RE.fullmatch(tid) is None:
        raise TopicScoutError("invalid_topic_id")
    clean_job = str(job_id or "").strip()
    if clean_job and JOB_ID_RE.fullmatch(clean_job) is None:
        raise TopicScoutError("invalid_job_id")
    return tid, clean_job


def _mark_queued(db_path: Path | str, topic_id: str, aspect_ratio: str, job_id: str, now_utc: Optional[datetime]) -> dict[str, Any]:
    tid, clean_job = _clean_queue_args(topic_id, job_id)
    now_dt = _utc_now(now_utc)
    path = init_topic_store(db_path)
    with closing(_open_db(path)) as conn:
        with conn:
            if conn.execute("SELECT 1 FROM topics WHERE topic_id = ?", (tid,)).fetchone() is None:
                raise TopicScoutError("topic_not_found")
            _apply_topic_queued(conn, tid, aspect_ratio, clean_job, now_dt)
            updated = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (tid,)).fetchone()
    assert updated is not None
    return _row_to_topic_dict(updated)


def mark_topic_queued(
    db_path: Path | str,
    topic_id: str,
    *,
    job_id: str = "",
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Mark a candidate topic as queued for generation with a 45-day coverage cooldown."""
    return _mark_queued(db_path, topic_id, "16:9", job_id, now_utc)


def mark_topic_short_queued(
    db_path: Path | str,
    topic_id: str,
    *,
    short_job_id: str = "",
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Attach a 9:16 Short job_id to a topic without clobbering its long-form status/job_id."""
    return _mark_queued(db_path, topic_id, "9:16", short_job_id, now_utc)


# One Studio start request may be in flight per topic and format. The row is
# taken before n8n is called and holds the idempotency key sent to the factory,
# so a lost reply can be matched to its job instead of starting a second one.
GENERATION_ASPECTS = frozenset({"16:9", "9:16"})
GENERATION_STATES = frozenset({"pending", "uncertain"})


def _ensure_generation_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS topic_generation_requests (
            topic_id TEXT NOT NULL,
            aspect_ratio TEXT NOT NULL,
            request_key TEXT NOT NULL UNIQUE,
            state TEXT NOT NULL,
            job_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (topic_id, aspect_ratio)
        )
        """
    )


def _generation_args(topic_id: str, aspect_ratio: str) -> tuple[str, str]:
    tid = str(topic_id or "").strip()
    if TOPIC_ID_RE.fullmatch(tid) is None:
        raise TopicScoutError("invalid_topic_id")
    if aspect_ratio not in GENERATION_ASPECTS:
        raise TopicScoutError("invalid_aspect_ratio")
    return tid, aspect_ratio


def _generation_row(row: sqlite3.Row, now_dt: datetime) -> dict[str, Any]:
    out = {k: row[k] for k in row.keys()}
    updated = _parse_utc(out.get("updated_at"))
    out["age_seconds"] = max(0.0, (now_dt - updated).total_seconds()) if updated else float("inf")
    return out


def reserve_topic_generation(
    db_path: Path | str,
    topic_id: str,
    aspect_ratio: str,
    *,
    expected_status: str,
    expected_job_id: str,
    now_utc: Optional[datetime] = None,
) -> tuple[bool, dict[str, Any]]:
    """Atomically take the start slot for a topic/format, or return the request already holding it.

    The topic must still match what the caller checked, so a click that read the
    topic before another click finished cannot start a second job.
    """
    tid, aspect = _generation_args(topic_id, aspect_ratio)
    now_dt = _utc_now(now_utc)
    path = init_topic_store(db_path)
    with closing(_open_db(path)) as conn:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        try:
            held = conn.execute(
                "SELECT * FROM topic_generation_requests WHERE topic_id = ? AND aspect_ratio = ?", (tid, aspect)
            ).fetchone()
            if held is not None:
                conn.execute("COMMIT")
                return False, _generation_row(held, now_dt)
            topic = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (tid,)).fetchone()
            if topic is None:
                raise TopicScoutError("topic_not_found")
            current = (
                ("", str(topic["short_job_id"] or "").strip())
                if aspect == "9:16"
                else (str(topic["status"] or "").strip(), str(topic["job_id"] or "").strip())
            )
            expected = ("" if aspect == "9:16" else str(expected_status or "").strip(), str(expected_job_id or "").strip())
            if current != expected:
                raise TopicScoutError("topic_changed")
            now_iso = _format_utc(now_dt)
            key = f"studio:{tid}:{aspect.replace(':', 'x')}:{uuid.uuid4().hex}"
            conn.execute(
                """
                INSERT INTO topic_generation_requests
                    (topic_id, aspect_ratio, request_key, state, job_id, created_at, updated_at)
                VALUES (?, ?, ?, 'pending', '', ?, ?)
                """,
                (tid, aspect, key, now_iso, now_iso),
            )
            row = conn.execute("SELECT * FROM topic_generation_requests WHERE request_key = ?", (key,)).fetchone()
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    return True, _generation_row(row, now_dt)


def set_topic_generation_state(
    db_path: Path | str,
    topic_id: str,
    aspect_ratio: str,
    request_key: str,
    *,
    state: str,
    job_id: str = "",
    now_utc: Optional[datetime] = None,
) -> bool:
    """Record what is known about a start request; only the key's own row changes."""
    tid, aspect = _generation_args(topic_id, aspect_ratio)
    if state not in GENERATION_STATES:
        raise TopicScoutError("invalid_generation_state")
    _, clean_job = _clean_queue_args(tid, job_id)
    path = init_topic_store(db_path)
    with closing(_open_db(path)) as conn:
        with conn:
            cur = conn.execute(
                """
                UPDATE topic_generation_requests SET state = ?, job_id = ?, updated_at = ?
                WHERE topic_id = ? AND aspect_ratio = ? AND request_key = ?
                """,
                (state, clean_job, _format_utc(_utc_now(now_utc)), tid, aspect, request_key),
            )
    return cur.rowcount == 1


def release_topic_generation(db_path: Path | str, topic_id: str, aspect_ratio: str, request_key: str) -> bool:
    """Drop a start request that definitely created no job."""
    tid, aspect = _generation_args(topic_id, aspect_ratio)
    path = init_topic_store(db_path)
    with closing(_open_db(path)) as conn:
        with conn:
            cur = conn.execute(
                "DELETE FROM topic_generation_requests WHERE topic_id = ? AND aspect_ratio = ? AND request_key = ?",
                (tid, aspect, request_key),
            )
    return cur.rowcount == 1


def complete_topic_generation(
    db_path: Path | str,
    topic_id: str,
    aspect_ratio: str,
    request_key: str,
    *,
    job_id: str,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Record the started job on the topic and free the slot in one transaction."""
    tid, aspect = _generation_args(topic_id, aspect_ratio)
    _, clean_job = _clean_queue_args(tid, job_id)
    if not clean_job:
        raise TopicScoutError("invalid_job_id")
    now_dt = _utc_now(now_utc)
    path = init_topic_store(db_path)
    with closing(_open_db(path)) as conn:
        with conn:
            if conn.execute("SELECT 1 FROM topics WHERE topic_id = ?", (tid,)).fetchone() is None:
                raise TopicScoutError("topic_not_found")
            held = conn.execute(
                "SELECT request_key FROM topic_generation_requests WHERE topic_id = ? AND aspect_ratio = ?",
                (tid, aspect),
            ).fetchone()
            if held is None or held["request_key"] != request_key:
                raise TopicScoutError("generation_request_superseded")
            _apply_topic_queued(conn, tid, aspect, clean_job, now_dt)
            conn.execute("DELETE FROM topic_generation_requests WHERE request_key = ?", (request_key,))
            updated = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (tid,)).fetchone()
    assert updated is not None
    return _row_to_topic_dict(updated)


def record_manual_job_topic(
    db_path: Path | str,
    *,
    topic: str,
    job_id: str = "",
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Record a manually submitted Studio job in topics.sqlite so future scouts avoid repeating it."""
    cleaned_topic = _clean_text(topic, 240)
    if not cleaned_topic:
        raise TopicScoutError("invalid_topic")
    clean_job = str(job_id or "").strip()
    if clean_job and JOB_ID_RE.fullmatch(clean_job) is None:
        raise TopicScoutError("invalid_job_id")
    now_dt = _utc_now(now_utc)
    now_iso = _format_utc(now_dt)
    cooldown = _add_days(now_dt, DEFAULT_COVERED_COOLDOWN_DAYS)

    intake = classify_video_request(cleaned_topic)
    cat = intake.get("request_category") or "technical_explainer"
    if cat not in ALLOWED_CATEGORIES:
        cat = "technical_explainer"
    subject = _clean_text(intake.get("subject") or cleaned_topic, 160) or cleaned_topic[:160]
    entity = slugify_entity(subject)
    angle = _infer_angle(cleaned_topic, category=cat)

    path = init_topic_store(db_path)
    with closing(_open_db(path)) as conn:
        with conn:
            if clean_job:
                existing = conn.execute("SELECT * FROM topics WHERE job_id = ?", (clean_job,)).fetchone()
                if existing is not None:
                    return _row_to_topic_dict(existing)
            id_rows = conn.execute("SELECT topic_id FROM topics").fetchall()
            existing_ids = {str(r["topic_id"]) for r in id_rows}
            seed = f"manual|{clean_job or now_iso}|{entity}|{angle}|{cleaned_topic}"
            topic_id = _allocate_topic_id(seed, existing_ids)
            conn.execute(
                """
                INSERT INTO topics (
                    topic_id, canonical_entity, angle, request_category, title,
                    suggested_topic, why_trending, key_points_json, source_urls_json,
                    source_count, video_fit_score, status, origin, job_id,
                    first_seen_at, last_seen_at, covered_at, cooldown_until, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    topic_id,
                    entity,
                    angle,
                    cat,
                    subject[:160],
                    cleaned_topic,
                    "Submitted manually in Video Factory Studio",
                    "[]",
                    "[]",
                    0,
                    0,
                    "queued",
                    "manual_studio",
                    clean_job,
                    now_iso,
                    now_iso,
                    now_iso,
                    cooldown,
                    now_iso,
                ),
            )
            inserted = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (topic_id,)).fetchone()
    assert inserted is not None
    return _row_to_topic_dict(inserted)
