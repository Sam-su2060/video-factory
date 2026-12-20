"""Cross-job Creative History & Anti-Repetition Director Ledger (stdlib SQLite only).

Stores visual design choices (palette, presentation design system, thumbnail layout,
opening/closing visuals, section sequence, and chapter titles) for completed jobs in a
private SQLite store under ``<data_root>/_memory/creative_history.sqlite`` so sequential
topics vary authentically instead of converging onto a single repeated template.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Optional
from urllib.parse import quote


CREATIVE_HISTORY_SCHEMA_VERSION = 1

VALID_DESIGN_SYSTEMS: tuple[str, ...] = (
    "editorial_magazine",
    "systems_blueprint",
    "benchmark_lab",
    "incident_dossier",
    "clean_keynote",
)

CATEGORY_PALETTE_POOLS: dict[str, tuple[str, ...]] = {
    "model_release": (
        "editorial-obsidian",
        "studio-cobalt",
        "indigo-violet",
        "editorial-contrast",
        "midnight-cyan",
        "purple-neon",
    ),
    "head_to_head_comparison": (
        "editorial-contrast",
        "indigo-violet",
        "editorial-obsidian",
        "studio-cobalt",
        "teal-frost",
        "midnight-cyan",
    ),
    "incident_analysis": (
        "amber-incident",
        "rose-pulse",
        "editorial-obsidian",
        "editorial-contrast",
    ),
    "tool_or_framework": (
        "midnight-cyan",
        "emerald-ops",
        "studio-cobalt",
        "teal-frost",
        "indigo-violet",
    ),
    "technical_explainer": (
        "teal-frost",
        "purple-neon",
        "editorial-contrast",
        "midnight-cyan",
        "studio-cobalt",
        "emerald-ops",
    ),
}

CATEGORY_DESIGN_SYSTEM_POOLS: dict[str, tuple[str, ...]] = {
    "model_release": ("editorial_magazine", "benchmark_lab", "systems_blueprint", "clean_keynote"),
    "head_to_head_comparison": ("benchmark_lab", "editorial_magazine", "clean_keynote", "systems_blueprint"),
    "incident_analysis": ("incident_dossier", "editorial_magazine", "systems_blueprint"),
    "tool_or_framework": ("systems_blueprint", "clean_keynote", "editorial_magazine", "benchmark_lab"),
    "technical_explainer": ("clean_keynote", "systems_blueprint", "editorial_magazine", "benchmark_lab"),
}

CATEGORY_OPENING_HINTS: dict[str, tuple[str, ...]] = {
    "model_release": ("editorial", "stat_contrast", "architecture", "benchmark", "metaphor"),
    "head_to_head_comparison": ("scoreboard", "benchmark", "stat_contrast", "comparison", "editorial"),
    "incident_analysis": ("terminal", "quote_wall", "editorial", "stat_contrast", "architecture"),
    "tool_or_framework": ("code", "terminal", "architecture", "stat_contrast", "metaphor"),
    "technical_explainer": ("metaphor", "architecture", "editorial", "concept", "stat_contrast"),
}

_DEFAULT_PALETTE_POOL: tuple[str, ...] = (
    "editorial-obsidian",
    "midnight-cyan",
    "teal-frost",
    "indigo-violet",
    "editorial-contrast",
    "studio-cobalt",
    "emerald-ops",
    "purple-neon",
)
_DEFAULT_DESIGN_POOL: tuple[str, ...] = VALID_DESIGN_SYSTEMS
_DEFAULT_OPENING_POOL: tuple[str, ...] = ("editorial", "architecture", "stat_contrast", "benchmark", "metaphor")

_SAFE_JOB_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SAFE_TOKEN_RE = re.compile(r"^[a-z0-9_:-]{1,48}$")


class CreativeHistoryError(ValueError):
    """Raised when creative history inputs or SQLite store paths fail safety checks."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _strip_editorial_markers(text: str) -> str:
    cleaned = re.sub(r"==([^=\n]+)==", r"\1", str(text or ""))
    cleaned = re.sub(r"\*([^*\n]+)\*", r"\1", cleaned)
    return " ".join(cleaned.split()).strip()


def _clean_short_str(value: Any, max_len: int = 80, *, lower: bool = False) -> str:
    text = _strip_editorial_markers(str(value or ""))
    text = re.sub(r"https?://\S+", "", text)
    text = " ".join(text.split()).strip()[:max_len]
    return text.lower() if lower else text


def _validate_safe_db_path(db_path: Path | str) -> Path:
    candidate = Path(db_path)
    if candidate.is_symlink():
        raise CreativeHistoryError("unsafe_creative_history_db_symlink")
    for parent in candidate.parents:
        if parent.exists() and parent.is_symlink():
            raise CreativeHistoryError("unsafe_creative_history_db_parent_symlink")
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


def default_design_system_for_category(request_category: str, visual_focus: str = "") -> str:
    """Return the primary presentation design system for a topic category/focus."""
    cat = str(request_category or "").strip().lower()
    pool = CATEGORY_DESIGN_SYSTEM_POOLS.get(cat)
    if pool:
        return pool[0]
    focus = str(visual_focus or "").strip().lower()
    if focus in {"code", "diagrams"}:
        return "systems_blueprint"
    if focus == "tables":
        return "benchmark_lab"
    return "editorial_magazine"


def init_creative_history_store(db_path: Path | str) -> Path:
    """Initialize the private SQLite creative history ledger with 0700/0600 permissions."""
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
                CREATE TABLE IF NOT EXISTS job_creative_history (
                    job_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    request_category TEXT NOT NULL,
                    spine_template TEXT NOT NULL,
                    aspect_ratio TEXT NOT NULL,
                    theme_palette TEXT NOT NULL,
                    design_system TEXT NOT NULL,
                    visual_focus TEXT NOT NULL,
                    frame_color TEXT NOT NULL,
                    thumbnail_mode TEXT NOT NULL,
                    thumbnail_layout TEXT NOT NULL,
                    thumbnail_hero_kind TEXT NOT NULL,
                    opening_visual_hint TEXT NOT NULL,
                    closing_visual_hint TEXT NOT NULL,
                    section_count INTEGER NOT NULL,
                    section_sequence_json TEXT NOT NULL,
                    section_titles_json TEXT NOT NULL,
                    blueprint_signature TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_creative_history_created
                ON job_creative_history(created_at DESC, recorded_at DESC)
                """
            )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def _safe_read_json(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


_CONCEPT_LAYOUTS = ("split-signals", "spotlight-grid", "step-timeline")


def _opening_action(section):
    # Keep previous spoken text private. Only pass the type of opening to writers.
    text = str(section.get("text") or "").strip()
    if re.match(r"^[^.!?\n]{1,120}\?", text):
        return "question"
    if re.match(r"^(open|point|tap|try|start|check|watch|connect|select|run|click)\b", text, re.I):
        return "instruction"
    if re.match(r"^(imagine|suppose|picture)\b", text, re.I):
        return "scenario"
    return "statement" if text else ""


def add_opening_history(root, recent):
    """Read the actual rendered opening without changing the existing history database."""
    for record in recent[:3]:
        job_id = str(record.get("job_id") or "")
        if not _SAFE_JOB_RE.fullmatch(job_id) or not job_id.startswith("job_"):
            continue
        job = root / job_id
        if job.is_symlink():
            continue
        sections = _safe_read_json(job / "props.json").get("sections")
        if not isinstance(sections, list) or not sections or not isinstance(sections[0], dict):
            continue
        first = sections[0]
        record["opening_action"] = _opening_action(first)
        if first.get("visual_hint") == "concept" and first.get("layout_variant") in _CONCEPT_LAYOUTS:
            record["opening_layout"] = first["layout_variant"]


def vary_opening(section, plan, recent):
    """Only rotate compatible automatic concept layouts. Preserve spoken order and item identity."""
    if section.get("layout_variant"):
        return "pinned"
    if (section.get("visual_hint") != "concept" or len(section.get("key_points") or []) < 2
            or plan.get("motion_scene") or any(section.get(k) for k in (
                "diagram_nodes", "diagram_asset_path", "code", "command_list", "config_snippet", "table_rows",
                "comparison_items", "stat_contrast", "benchmark_chart", "metric_cards", "editorial_clipping",
                "leaderboard_items", "quote_wall", "stinger_data", "scoreboard", "logo_row", "metaphor"))):
        return "content_specific"
    previous = [r["opening_layout"] for r in recent[:3]
                if isinstance(r, dict) and r.get("opening_layout") in _CONCEPT_LAYOUTS] if isinstance(recent, list) else []
    if not previous:
        return "no_history"
    if plan.get("layout_variant") not in previous[:2]:
        return "distinct"
    plan["layout_variant"] = next(layout for layout in _CONCEPT_LAYOUTS if layout not in previous[:2])
    return "rotated"


def variety_review(props, recent, thumbnail, *, opening_reason, overrides, thumbnail_pinned):
    """Report the actual results independently of the director's palette rotation flag."""
    sections = props["sections"]
    sequence = [s.get("visual_hint") or "concept" for s in sections]
    similarities = [sequence_similarity(sequence, r["section_sequence"]) for r in recent[:3] if r.get("section_sequence")]

    def compare(key, value, pinned=False):
        previous = [r[key] for r in recent[:3] if r.get(key)]
        if pinned:
            return "pinned"
        if not value:
            return "unmeasured"
        if not previous:
            return "no_history"
        return "repeated" if value in previous else "distinct"

    return {
        "opening_layout": opening_reason,
        "opening_action": compare("opening_action", _opening_action(sections[0])),
        "sequence_similarity": max(similarities, default=None),
        "palette": compare("theme_palette", props.get("theme_palette"), overrides.get("theme_palette")),
        "design": compare("design_system", props.get("design_system"), overrides.get("design_system")),
        "thumbnail": compare("thumbnail_layout", thumbnail, thumbnail_pinned),
    }


def extract_job_creative_record(
    job_dir: Path,
    *,
    status: Optional[dict[str, Any]] = None,
    props: Optional[dict[str, Any]] = None,
    decision: Optional[dict[str, Any]] = None,
    thumb_meta: Optional[dict[str, Any]] = None,
    topic_thumb_props: Optional[dict[str, Any]] = None,
    request_meta: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Build a sanitized creative history record from a job directory or in-memory metadata."""
    st = status if isinstance(status, dict) else _safe_read_json(job_dir / "status.json")
    pr = props if isinstance(props, dict) else _safe_read_json(job_dir / "props.json")
    dec = decision if isinstance(decision, dict) else _safe_read_json(job_dir / "decision_plan.json")
    if not dec:
        dec = _safe_read_json(job_dir / "intake.json")
    tm = thumb_meta if isinstance(thumb_meta, dict) else _safe_read_json(job_dir / "thumbnail_meta.json")
    ttp = topic_thumb_props if isinstance(topic_thumb_props, dict) else _safe_read_json(job_dir / "topic_thumbnail_props.json")
    req = request_meta if isinstance(request_meta, dict) else _safe_read_json(job_dir / "request.json")

    raw_job_id = str(st.get("job_id") or job_dir.name or "job").strip()[:64]
    job_id = raw_job_id if _SAFE_JOB_RE.fullmatch(raw_job_id) else "job"

    created_at = str(st.get("completed_at") or st.get("created_at") or st.get("updated_at") or _utc_now()).strip()[:40]
    topic = _clean_short_str(st.get("topic") or req.get("topic") or pr.get("title") or "", 180)
    category = _clean_short_str(
        dec.get("request_category") or st.get("request_category") or ttp.get("request_category") or "",
        48,
        lower=True,
    )
    spine = _clean_short_str(
        dec.get("effective_spine") or st.get("intake_spine") or st.get("spine_template") or "",
        48,
        lower=True,
    )
    aspect_ratio = _clean_short_str(pr.get("aspect_ratio") or st.get("aspect_ratio") or req.get("aspect_ratio") or "16:9", 16)
    visual_focus = _clean_short_str(
        dec.get("effective_visual_focus") or st.get("intake_visual_focus") or req.get("visual_focus") or "",
        32,
        lower=True,
    )
    theme_palette = _clean_short_str(
        pr.get("theme_palette") or dec.get("effective_theme_palette") or ttp.get("theme_palette") or req.get("theme_palette") or "",
        48,
        lower=True,
    )
    design_system = _clean_short_str(
        pr.get("design_system") or dec.get("effective_design_system") or ttp.get("design_system") or "",
        48,
        lower=True,
    )
    if design_system not in VALID_DESIGN_SYSTEMS:
        design_system = default_design_system_for_category(category, visual_focus)
    frame_color = _clean_short_str(pr.get("frame_color") or tm.get("frame_color") or req.get("frame_color") or "", 24, lower=True)
    thumb_mode = _clean_short_str(tm.get("mode") or req.get("thumbnail_mode") or "", 32, lower=True)
    thumb_layout = _clean_short_str(tm.get("layout") or ttp.get("layout") or "", 32, lower=True)
    hero_data = ttp.get("hero_data") if isinstance(ttp.get("hero_data"), dict) else {}
    thumb_hero_kind = _clean_short_str(hero_data.get("kind") or "", 32, lower=True)

    sections = [s for s in (pr.get("sections") or []) if isinstance(s, dict)]
    sequence: list[str] = []
    titles: list[str] = []
    for sec in sections:
        hint = _clean_short_str(sec.get("visual_hint") or "", 32, lower=True)
        if hint:
            sequence.append(hint)
        sec_title = _clean_short_str(sec.get("section_title") or "", 72)
        if sec_title:
            titles.append(sec_title)

    opening_hint = sequence[0] if sequence else ""
    closing_hint = sequence[-1] if sequence else ""
    sig_payload = "|".join([category, spine, theme_palette, design_system, thumb_layout, *sequence])
    signature = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:16]

    return {
        "job_id": job_id,
        "created_at": created_at,
        "recorded_at": _utc_now(),
        "topic": topic,
        "request_category": category,
        "spine_template": spine,
        "aspect_ratio": aspect_ratio or "16:9",
        "theme_palette": theme_palette,
        "design_system": design_system,
        "visual_focus": visual_focus,
        "frame_color": frame_color,
        "thumbnail_mode": thumb_mode,
        "thumbnail_layout": thumb_layout,
        "thumbnail_hero_kind": thumb_hero_kind,
        "opening_visual_hint": opening_hint,
        "closing_visual_hint": closing_hint,
        "section_count": len(sequence),
        "section_sequence": sequence,
        "section_titles": titles,
        "blueprint_signature": signature,
    }


def _row_to_record(row: sqlite3.Row) -> dict[str, Any]:
    try:
        seq = json.loads(row["section_sequence_json"])
        if not isinstance(seq, list):
            seq = []
    except Exception:
        seq = []
    try:
        titles = json.loads(row["section_titles_json"])
        if not isinstance(titles, list):
            titles = []
    except Exception:
        titles = []
    return {
        "job_id": row["job_id"],
        "created_at": row["created_at"],
        "recorded_at": row["recorded_at"],
        "topic": row["topic"],
        "request_category": row["request_category"],
        "spine_template": row["spine_template"],
        "aspect_ratio": row["aspect_ratio"],
        "theme_palette": row["theme_palette"],
        "design_system": row["design_system"],
        "visual_focus": row["visual_focus"],
        "frame_color": row["frame_color"],
        "thumbnail_mode": row["thumbnail_mode"],
        "thumbnail_layout": row["thumbnail_layout"],
        "thumbnail_hero_kind": row["thumbnail_hero_kind"],
        "opening_visual_hint": row["opening_visual_hint"],
        "closing_visual_hint": row["closing_visual_hint"],
        "section_count": int(row["section_count"]),
        "section_sequence": [str(x) for x in seq if str(x)],
        "section_titles": [str(x) for x in titles if str(x)],
        "blueprint_signature": row["blueprint_signature"],
    }


def record_job_creative_history(db_path: Path | str, record: dict[str, Any]) -> None:
    """Persist or update a completed job's creative choices in SQLite."""
    path = init_creative_history_store(db_path)
    raw_job = str(record.get("job_id") or "").strip()[:64]
    if not _SAFE_JOB_RE.fullmatch(raw_job):
        raise CreativeHistoryError("invalid_creative_history_job_id")
    seq = [str(x).strip().lower()[:32] for x in (record.get("section_sequence") or []) if str(x).strip()][:16]
    titles = [_clean_short_str(x, 72) for x in (record.get("section_titles") or []) if _clean_short_str(x, 72)][:16]
    with closing(_open_db(path)) as conn:
        with conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO job_creative_history (
                    job_id, created_at, recorded_at, topic, request_category, spine_template,
                    aspect_ratio, theme_palette, design_system, visual_focus, frame_color,
                    thumbnail_mode, thumbnail_layout, thumbnail_hero_kind,
                    opening_visual_hint, closing_visual_hint, section_count,
                    section_sequence_json, section_titles_json, blueprint_signature
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    raw_job,
                    str(record.get("created_at") or _utc_now())[:40],
                    str(record.get("recorded_at") or _utc_now())[:40],
                    _clean_short_str(record.get("topic") or "", 180),
                    _clean_short_str(record.get("request_category") or "", 48, lower=True),
                    _clean_short_str(record.get("spine_template") or "", 48, lower=True),
                    _clean_short_str(record.get("aspect_ratio") or "16:9", 16),
                    _clean_short_str(record.get("theme_palette") or "", 48, lower=True),
                    _clean_short_str(record.get("design_system") or "", 48, lower=True),
                    _clean_short_str(record.get("visual_focus") or "", 32, lower=True),
                    _clean_short_str(record.get("frame_color") or "", 24, lower=True),
                    _clean_short_str(record.get("thumbnail_mode") or "", 32, lower=True),
                    _clean_short_str(record.get("thumbnail_layout") or "", 32, lower=True),
                    _clean_short_str(record.get("thumbnail_hero_kind") or "", 32, lower=True),
                    seq[0] if seq else _clean_short_str(record.get("opening_visual_hint") or "", 32, lower=True),
                    seq[-1] if seq else _clean_short_str(record.get("closing_visual_hint") or "", 32, lower=True),
                    int(record.get("section_count") if record.get("section_count") is not None else len(seq)),
                    json.dumps(seq, ensure_ascii=True),
                    json.dumps(titles, ensure_ascii=True),
                    str(record.get("blueprint_signature") or "")[:32],
                ),
            )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def update_job_thumbnail_history(
    db_path: Path | str,
    job_id: str,
    *,
    thumbnail_mode: str,
    thumbnail_layout: str,
    thumbnail_hero_kind: str = "",
) -> None:
    """Update thumbnail metadata columns on an already-recorded creative history entry."""
    path = _validate_safe_db_path(db_path)
    if not path.is_file():
        return
    clean_job = str(job_id or "").strip()[:64]
    if not _SAFE_JOB_RE.fullmatch(clean_job):
        return
    with closing(_open_db(path)) as conn:
        with conn:
            conn.execute(
                """
                UPDATE job_creative_history
                SET thumbnail_mode = ?, thumbnail_layout = ?, thumbnail_hero_kind = ?, recorded_at = ?
                WHERE job_id = ?
                """,
                (
                    _clean_short_str(thumbnail_mode, 32, lower=True),
                    _clean_short_str(thumbnail_layout, 32, lower=True),
                    _clean_short_str(thumbnail_hero_kind, 32, lower=True),
                    _utc_now(),
                    clean_job,
                ),
            )


def sync_completed_jobs_to_creative_history(
    data_root: Path | str,
    db_path: Optional[Path | str] = None,
    *,
    max_jobs: int = 40,
) -> int:
    """Backfill completed jobs under ``data_root`` that are not yet stored in SQLite."""
    root = Path(data_root)
    if not root.is_dir() or root.is_symlink():
        return 0
    target_db = Path(db_path) if db_path is not None else (root / "_memory" / "creative_history.sqlite")
    path = init_creative_history_store(target_db)

    with closing(_open_db(path)) as conn:
        existing_ids = {row[0] for row in conn.execute("SELECT job_id FROM job_creative_history").fetchall()}

    candidates: list[tuple[float, Path, dict[str, Any]]] = []
    for entry in root.iterdir():
        if entry.is_symlink() or not entry.is_dir() or not entry.name.startswith("job_"):
            continue
        if entry.name in existing_ids:
            continue
        status = _safe_read_json(entry / "status.json")
        if status.get("status") != "completed" or status.get("draft") is True:
            continue
        if not (entry / "props.json").is_file():
            continue
        try:
            mtime = (entry / "status.json").stat().st_mtime
        except OSError:
            mtime = 0.0
        candidates.append((mtime, entry, status))

    candidates.sort(key=lambda item: item[0], reverse=True)
    added = 0
    for _mtime, job_dir, status in candidates[: max(1, int(max_jobs))]:
        try:
            rec = extract_job_creative_record(job_dir, status=status)
            if rec.get("section_count", 0) <= 0 and not rec.get("thumbnail_layout"):
                continue
            record_job_creative_history(path, rec)
            added += 1
        except Exception:
            continue
    return added


def get_recent_creative_history(
    db_path: Path | str,
    *,
    limit: int = 6,
    exclude_job_id: str = "",
    aspect_ratio: str = "",
) -> list[dict[str, Any]]:
    """Read newest-first creative history entries without mutating disk when absent."""
    path = _validate_safe_db_path(db_path)
    if not path.is_file():
        return []
    safe_limit = max(1, min(50, int(limit)))
    clauses: list[str] = []
    params: list[Any] = []
    if exclude_job_id:
        clauses.append("job_id != ?")
        params.append(str(exclude_job_id).strip()[:64])
    if aspect_ratio:
        clauses.append("(aspect_ratio = ? OR aspect_ratio = '')")
        params.append(str(aspect_ratio).strip()[:16])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM job_creative_history{where} ORDER BY created_at DESC, recorded_at DESC LIMIT ?"
    params.append(safe_limit)
    with closing(_open_db(path, read_only=True)) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [_row_to_record(r) for r in rows]


def sequence_similarity(seq_a: list[str], seq_b: list[str]) -> float:
    """Return 0.0..1.0 structural similarity combining positional overlap and visual-hint bigrams."""
    a = [str(x).strip().lower() for x in seq_a if str(x).strip()]
    b = [str(x).strip().lower() for x in seq_b if str(x).strip()]
    if not a or not b:
        return 0.0
    max_len = max(len(a), len(b))
    min_len = min(len(a), len(b))
    pos_matches = sum(1 for i in range(min_len) if a[i] == b[i])
    pos_score = pos_matches / max_len

    bigrams_a = set(zip(a, a[1:])) if len(a) >= 2 else {(a[0],)}
    bigrams_b = set(zip(b, b[1:])) if len(b) >= 2 else {(b[0],)}
    union = len(bigrams_a | bigrams_b)
    bigram_score = (len(bigrams_a & bigrams_b) / union) if union else 0.0
    return round(0.55 * pos_score + 0.45 * bigram_score, 3)


def _rank_pool_by_novelty(pool: tuple[str, ...] | list[str], recent_values: list[str], cooldown_window: int = 2) -> tuple[list[str], list[str]]:
    clean_recent = [str(v).strip().lower() for v in recent_values if str(v).strip()]
    effective_window = cooldown_window
    if len(pool) >= 4 and len(set(clean_recent[:3])) <= len(pool) - 2:
        effective_window = max(cooldown_window, min(3, len(clean_recent)))

    avoid: list[str] = []
    for val in clean_recent[:effective_window]:
        if val not in avoid:
            avoid.append(val)

    last_idx: dict[str, int] = {}
    for idx, val in enumerate(clean_recent):
        if val not in last_idx:
            last_idx[val] = idx

    # Fresh options first (preserving category affinity order), then least-recently-used.
    fresh = [item for item in pool if item not in last_idx]
    stale = sorted(
        [item for item in pool if item in last_idx and item not in avoid],
        key=lambda item: (-last_idx[item], pool.index(item) if item in pool else 0),
    )
    preferred = fresh + stale
    if not preferred:
        preferred = sorted(
            list(pool),
            key=lambda item: (-(last_idx.get(item, 999)), pool.index(item) if item in pool else 0),
        )
    return avoid, preferred


def build_creative_constraints(
    recent_jobs: list[dict[str, Any]] | None,
    *,
    request_category: str = "",
    topic: str = "",
) -> dict[str, Any]:
    """Compute anti-repetition cooldown lists and prompt summaries from recent job history."""
    _ = topic
    jobs = [j for j in (recent_jobs or []) if isinstance(j, dict)]
    cat = str(request_category or "").strip().lower()
    palette_pool = CATEGORY_PALETTE_POOLS.get(cat, _DEFAULT_PALETTE_POOL)
    design_pool = CATEGORY_DESIGN_SYSTEM_POOLS.get(cat, _DEFAULT_DESIGN_POOL)
    opening_pool = CATEGORY_OPENING_HINTS.get(cat, _DEFAULT_OPENING_POOL)

    if not jobs:
        return {
            "avoid_palettes": [],
            "preferred_palettes": list(palette_pool),
            "avoid_design_systems": [],
            "preferred_design_systems": list(design_pool),
            "avoid_opening_hints": [],
            "preferred_opening_hints": list(opening_pool),
            "avoid_thumbnail_layouts": [],
            "avoid_section_titles": [],
            "recent_section_sequences": [],
            "recent_summary_lines": [],
        }

    avoid_palettes, preferred_palettes = _rank_pool_by_novelty(
        palette_pool, [str(j.get("theme_palette") or "") for j in jobs], cooldown_window=2
    )
    avoid_designs, preferred_designs = _rank_pool_by_novelty(
        design_pool, [str(j.get("design_system") or "") for j in jobs], cooldown_window=2
    )
    avoid_openings, preferred_openings = _rank_pool_by_novelty(
        opening_pool, [str(j.get("opening_visual_hint") or "") for j in jobs], cooldown_window=2
    )

    avoid_thumbs: list[str] = []
    for j in jobs[:3]:
        tl = str(j.get("thumbnail_layout") or "").strip().lower()
        if tl and tl not in avoid_thumbs:
            avoid_thumbs.append(tl)

    avoid_titles: list[str] = []
    seen_titles_cf: set[str] = set()
    for j in jobs[:4]:
        for t in j.get("section_titles") or []:
            cleaned = _clean_short_str(t, 72)
            if cleaned and cleaned.casefold() not in seen_titles_cf:
                seen_titles_cf.add(cleaned.casefold())
                avoid_titles.append(cleaned)
            if len(avoid_titles) >= 24:
                break
        if len(avoid_titles) >= 24:
            break

    recent_seqs = [
        [str(x) for x in (j.get("section_sequence") or []) if str(x)]
        for j in jobs[:3]
        if j.get("section_sequence")
    ]
    summaries: list[str] = []
    for j in jobs[:4]:
        seq = " -> ".join(j.get("section_sequence") or [])
        summaries.append(
            f"- [{j.get('job_id', '?')}] topic=\"{_clean_short_str(j.get('topic') or '', 52)}\" | "
            f"palette={j.get('theme_palette') or '-'} | design={j.get('design_system') or '-'} | "
            f"opening={j.get('opening_action') or '-'} | thumb={j.get('thumbnail_layout') or '-'} | flow=[{seq}]"
        )

    return {
        "avoid_palettes": avoid_palettes,
        "preferred_palettes": preferred_palettes,
        "avoid_design_systems": avoid_designs,
        "preferred_design_systems": preferred_designs,
        "avoid_opening_hints": avoid_openings,
        "preferred_opening_hints": preferred_openings,
        "avoid_thumbnail_layouts": avoid_thumbs,
        "avoid_section_titles": avoid_titles,
        "recent_section_sequences": recent_seqs,
        "recent_summary_lines": summaries,
    }


def choose_novel_palette(
    candidate_palette: str,
    request_category: str,
    recent_jobs: Optional[list[dict[str, Any]]],
    *,
    explicit_override: bool = False,
    exclude: tuple[str, ...] = (),
) -> tuple[str, bool]:
    """Rotate away from recently used palettes unless explicitly pinned by the user."""
    cand = str(candidate_palette or "").strip().lower()
    if explicit_override or not recent_jobs or not cand:
        return cand, False
    recent_two = {str(j.get("theme_palette") or "").strip().lower() for j in recent_jobs[:2] if j.get("theme_palette")}
    if cand not in recent_two:
        return cand, False
    constraints = build_creative_constraints(recent_jobs, request_category=request_category)
    for opt in constraints["preferred_palettes"]:
        if opt and opt != cand and opt not in exclude:
            return opt, True
    return cand, False


def choose_novel_design_system(
    candidate_design: str,
    request_category: str,
    recent_jobs: Optional[list[dict[str, Any]]],
    *,
    explicit_override: bool = False,
) -> tuple[str, bool]:
    """Rotate presentation design system away from the last 2 videos unless pinned."""
    cand = str(candidate_design or "").strip().lower()
    if cand not in VALID_DESIGN_SYSTEMS:
        cand = default_design_system_for_category(request_category)
    if explicit_override or not recent_jobs:
        return cand, False
    recent_two = {str(j.get("design_system") or "").strip().lower() for j in recent_jobs[:2] if j.get("design_system")}
    if cand not in recent_two:
        return cand, False
    constraints = build_creative_constraints(recent_jobs, request_category=request_category)
    for opt in constraints["preferred_design_systems"]:
        if opt in VALID_DESIGN_SYSTEMS and opt != cand:
            return opt, True
    return cand, False


def choose_novel_thumbnail_layout(
    available_layouts: list[str],
    preferred_layout: str,
    recent_jobs: Optional[list[dict[str, Any]]] = None,
    *,
    recent_layouts: Optional[list[str]] = None,
    explicit_override: bool = False,
) -> tuple[str, bool]:
    """Pick a fresh thumbnail layout that avoids repeating recent thumbnails back-to-back."""
    pref = str(preferred_layout or "").strip().lower()
    pool: list[str] = []
    for item in available_layouts:
        val = str(item or "").strip().lower()
        if val and val not in pool:
            pool.append(val)
    if pref and pref not in pool:
        pool.insert(0, pref)

    if recent_layouts is not None:
        recent = [str(x).strip().lower() for x in recent_layouts if str(x).strip()]
    else:
        recent = [str(j.get("thumbnail_layout") or "").strip().lower() for j in (recent_jobs or []) if j.get("thumbnail_layout")]

    if explicit_override or not recent or len(pool) <= 1:
        return (pref or (pool[0] if pool else "data_hero")), False

    cooldown = set(recent[:3])
    if pref and pref not in cooldown:
        return pref, False

    last_idx: dict[str, int] = {}
    for idx, val in enumerate(recent):
        if val not in last_idx:
            last_idx[val] = idx

    fresh = [x for x in pool if x not in last_idx]
    if fresh:
        chosen = fresh[0]
        return chosen, chosen != pref

    outside_cooldown = [x for x in pool if x not in cooldown]
    if outside_cooldown:
        chosen = max(outside_cooldown, key=last_idx.get)
        return chosen, chosen != pref

    not_prev = [x for x in pool if x != recent[0]]
    if not_prev:
        chosen = sorted(not_prev, key=lambda x: (-last_idx.get(x, 999), pool.index(x)))[0]
        return chosen, chosen != pref

    return pref, False


def format_creative_history_for_prompt(constraints: dict[str, Any], *, target: str = "architect") -> str:
    """Format concise anti-repetition creative constraints for Stage 0 or Architect prompts."""
    lines = constraints.get("recent_summary_lines") or []
    if not lines:
        return ""
    if target == "decision":
        avoid_p = ", ".join(constraints.get("avoid_palettes") or []) or "none"
        pref_p = ", ".join((constraints.get("preferred_palettes") or [])[:3]) or "editorial-obsidian"
        avoid_d = ", ".join(constraints.get("avoid_design_systems") or []) or "none"
        pref_d = ", ".join((constraints.get("preferred_design_systems") or [])[:3]) or "editorial_magazine"
        return (
            "RECENT CHANNEL CREATIVE HISTORY (AVOID FIXED-TEMPLATE REPETITION):\n"
            + "\n".join(lines[:3])
            + f"\nPALETTE COOLDOWN: Avoid repeating [{avoid_p}] back-to-back; prefer topic-matched fresh palettes [{pref_p}]."
            + f"\nDESIGN SYSTEM COOLDOWN: Avoid repeating [{avoid_d}] back-to-back; prefer [{pref_d}]."
        )

    avoid_open = ", ".join(constraints.get("avoid_opening_hints") or []) or "none"
    pref_open = ", ".join((constraints.get("preferred_opening_hints") or [])[:4]) or "editorial, architecture"
    avoid_titles = constraints.get("avoid_section_titles") or []
    banned_titles_preview = "; ".join(f'"{t}"' for t in avoid_titles[:8])
    return (
        "RECENT CHANNEL HISTORY — AVOID REPEATING THE SAME TEMPLATE OR OPENING:\n"
        + "\n".join(lines[:4])
        + f"\nANTI-REPETITION RULES: Do NOT open Section 1 with [{avoid_open}] (choose a fresh opening visual such as [{pref_open}]). "
        + "Vary how the explanation begins. For a walkthrough, show the object, action and visible result. "
        + "After a question opening, try a direct instruction or a concrete scenario. Use tables only for real comparisons. "
        + "Do NOT mirror the same section sequence (>50% overlap) as the recent videos above; vary section count organically (6-9 sections) and mix visual families deliberately. "
        + (
            f"Do NOT reuse any recent exact chapter title (especially banned verbatim repeats like {banned_titles_preview} or 'Where It Doesn\\'t Win'). "
            if banned_titles_preview
            else "Invent fresh, topic-specific chapter titles rather than generic boilerplate headers. "
        )
    )
