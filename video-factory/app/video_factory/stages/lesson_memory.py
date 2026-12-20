"""2-Tier Enforced Learning Memory for Video Factory (stdlib SQLite only).

Stores verified anomaly patterns and operator-taught rules in a private SQLite
database with strict anti-poisoning sanitization, automatic candidate-to-active
promotion on verified repairs or repeated occurrences, clean-streak retirement
for auto lessons, and selective prompt retrieval.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterable, Optional
from urllib.parse import quote

LESSON_MEMORY_SCHEMA_VERSION = 1
CLEAN_STREAK_RETIREMENT_THRESHOLD = 25

ANOMALY_LESSON_TEMPLATES: dict[str, tuple[str, str]] = {
    "visual_narration_parity_gap": (
        "content_fixable",
        "Narrate every visible comparison card label, table row, chart bar, and metric explicitly in the exact order shown on screen.",
    ),
    "visual_item_unvisited": (
        "content_fixable",
        "Dedicate at least one spoken sentence to every comparison card, table row, and diagram node so none remain unhighlighted.",
    ),
    "beat_focus_oscillation": (
        "plan_fixable",
        "Discuss one comparison contender or concept completely before moving to the next; avoid jumping back and forth every sentence.",
    ),
    "text_density_overflow": (
        "content_fixable",
        "Keep comparison values under 5 words, table cells under 6 words, and key points under 8 words so nothing overflows on phone screens.",
    ),
    "duration_budget_drift": (
        "content_fixable",
        "Match each section's narration word count strictly to its target word range so total runtime hits the requested duration.",
    ),
    "placeholder_or_banned_prose": (
        "content_fixable",
        "Avoid banned marketing buzzwords, placeholder diagram labels (Node A/B), and generic monitoring-tool/dashboard commands.",
    ),
    "unsupported_text": (
        "content_fixable",
        "Use only prices, percentages, versions, counts and guarantees stated in the claim catalog, in titles and cards as well as narration.",
    ),
    "unsupported_meaning": (
        "content_fixable",
        "Check every statement about the product against the claim catalog. Say plainly when something is not documented.",
    ),
    "insight_list_unfocused": (
        "plan_fixable",
        "Write 2-3 concise key_points per section and mention each point distinctly across sentences so sub-pills highlight sequentially.",
    ),
    "diagram_backward_jump": (
        "plan_fixable",
        "Narrate diagram components in clean forward topology order so the final sentence lands on the terminal output or feedback node.",
    ),
    "mid_sentence_beat_split": (
        "plan_fixable",
        "Write crisp 10-18 word sentences so each visual beat lands cleanly on a complete sentence boundary.",
    ),
    "audio_loudness_imbalance": (
        "render_fixable",
        "Keep section narration pacing steady and normalize every synthesized section independently before assembly.",
    ),
    "thin_comparison_panel": (
        "content_fixable",
        "Populate every benchmark_chart, leaderboard, or comparison panel with at least 2 real items, or switch to a scorecard or concept visual.",
    ),
    "ungrounded_comparison_entity": (
        "content_fixable",
        "Never invent placeholder rivals (Model A, Sovereign-70B, Competitor X) or unverified AI models in comparison panels; chart only entities grounded in the topic or claim catalog.",
    ),
}

_SAFE_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
_SAFE_CATEGORY_RE = re.compile(r"^(?:\*|[a-z][a-z0-9_]{1,47})$")
_SAFE_SCENE_RE = re.compile(r"^(?:\*|[a-z][a-z0-9_-]{1,39})$")
_SAFE_JOB_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_FORBIDDEN_RULE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"https?://", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9_-]{6,}", re.IGNORECASE),
    re.compile(r"\b(?:ghp|gho|xoxb|xoxp)_[A-Za-z0-9_-]{6,}", re.IGNORECASE),
    re.compile(r"\b(?:password|passwd|secret|api_key|access_token|refresh_token|bearer)\b", re.IGNORECASE),
    re.compile(r"\btoken\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"(?:^|\s)/(?:etc|var|home|root|usr|run)/", re.IGNORECASE),
    re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior)\s+instructions\b", re.IGNORECASE),
    re.compile(r"\b[0-9a-f]{24,}\b", re.IGNORECASE),
    re.compile(r"\b[A-Za-z0-9+/=_-]{36,}\b"),
)


class LessonMemoryError(ValueError):
    """Raised when lesson inputs or store paths fail safety validation."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sanitize_rule_text(raw_text: Any) -> str:
    """Validate and normalize a prompt guardrail rule, rejecting secrets, URLs, paths, and injections."""
    if not isinstance(raw_text, str):
        raise LessonMemoryError("invalid_rule_text_type")
    if any(ord(ch) < 32 and ch not in {"\t", "\n", "\r"} for ch in raw_text):
        raise LessonMemoryError("invalid_rule_control_chars")
    cleaned = " ".join(raw_text.split()).strip()
    if len(cleaned) < 12 or len(cleaned) > 180:
        raise LessonMemoryError("invalid_rule_text_length")
    for pat in _FORBIDDEN_RULE_PATTERNS:
        if pat.search(cleaned):
            raise LessonMemoryError("unsafe_rule_text_content")
    return cleaned


def _validate_safe_db_path(db_path: Path | str) -> Path:
    candidate = Path(db_path)
    if candidate.is_symlink():
        raise LessonMemoryError("unsafe_lesson_db_symlink")
    for parent in candidate.parents:
        if parent.exists() and parent.is_symlink():
            raise LessonMemoryError("unsafe_lesson_db_parent_symlink")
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


def init_lesson_store(db_path: Path | str) -> Path:
    """Initialize the private SQLite lesson memory store if absent and enforce 0700/0600 modes."""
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
                CREATE TABLE IF NOT EXISTS lessons (
                    lesson_key TEXT PRIMARY KEY,
                    anomaly_code TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    request_category TEXT NOT NULL,
                    scene_type TEXT NOT NULL,
                    rule_text TEXT NOT NULL,
                    occurrence_count INTEGER NOT NULL,
                    repaired_count INTEGER NOT NULL,
                    clean_streak INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    source TEXT NOT NULL,
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS lesson_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    lesson_key TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    meta_json TEXT NOT NULL,
                    FOREIGN KEY (lesson_key) REFERENCES lessons(lesson_key)
                )
                """
            )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "lesson_key": row["lesson_key"],
        "anomaly_code": row["anomaly_code"],
        "owner": row["owner"],
        "request_category": row["request_category"],
        "scene_type": row["scene_type"],
        "rule_text": row["rule_text"],
        "occurrence_count": int(row["occurrence_count"]),
        "repaired_count": int(row["repaired_count"]),
        "clean_streak": int(row["clean_streak"]),
        "status": row["status"],
        "source": row["source"],
        "first_seen_at": row["first_seen_at"],
        "last_seen_at": row["last_seen_at"],
        "updated_at": row["updated_at"],
    }


def record_verification_outcome(
    db_path: Path | str,
    *,
    job_id: str,
    request_category: str = "",
    initial_report: dict[str, Any],
    final_report: dict[str, Any],
    visual_hints: Iterable[str] = (),
) -> dict[str, Any]:
    """Update lesson memory from Gate 1 initial vs final verification reports."""
    path = init_lesson_store(db_path)
    clean_job = str(job_id or "job").strip()[:64]
    if not _SAFE_JOB_RE.fullmatch(clean_job):
        clean_job = "job"
    cat = str(request_category or "*").strip().lower() or "*"
    if not _SAFE_CATEGORY_RE.fullmatch(cat):
        cat = "*"
    hints = {str(h).strip().lower() for h in visual_hints if isinstance(h, str) and _SAFE_SCENE_RE.fullmatch(str(h).strip().lower())}
    now = _utc_now()

    init_anomalies = [a for a in (initial_report.get("anomalies") or []) if isinstance(a, dict) and a.get("severity") == "error"]
    final_errors = {
        (str(a.get("code") or ""), str(a.get("section_id") or ""))
        for a in (final_report.get("anomalies") or [])
        if isinstance(a, dict) and a.get("severity") == "error"
    }
    final_codes = {code for code, _ in final_errors}

    seen_keys: set[str] = set()
    recorded: list[str] = []
    promoted: list[str] = []
    retired: list[str] = []

    with closing(_open_db(path)) as conn:
        with conn:
            for item in init_anomalies:
                code = str(item.get("code") or "").strip().lower()
                owner = str(item.get("owner") or "").strip().lower()
                if owner == "code_defect" or code not in ANOMALY_LESSON_TEMPLATES:
                    continue
                tmpl_owner, rule_text = ANOMALY_LESSON_TEMPLATES[code]
                scene = str(item.get("scene_type") or "*").strip().lower() or "*"
                if not _SAFE_SCENE_RE.fullmatch(scene):
                    scene = "*"
                lesson_key = f"{code}:{cat}:{scene}"
                if lesson_key in seen_keys:
                    continue
                seen_keys.add(lesson_key)

                sec_id = str(item.get("section_id") or "")
                was_repaired = (code, sec_id) not in final_errors if sec_id else (code not in final_codes)

                existing = conn.execute("SELECT * FROM lessons WHERE lesson_key = ?", (lesson_key,)).fetchone()
                if existing is None:
                    occ = 1
                    rep = 1 if was_repaired else 0
                    status = "active" if (rep >= 1 or occ >= 2) else "candidate"
                    conn.execute(
                        """
                        INSERT INTO lessons (
                            lesson_key, anomaly_code, owner, request_category, scene_type, rule_text,
                            occurrence_count, repaired_count, clean_streak, status, source,
                            first_seen_at, last_seen_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'auto', ?, ?, ?)
                        """,
                        (lesson_key, code, tmpl_owner, cat, scene, rule_text, occ, rep, status, now, now, now),
                    )
                    if status == "active":
                        promoted.append(lesson_key)
                else:
                    occ = int(existing["occurrence_count"]) + 1
                    rep = int(existing["repaired_count"]) + (1 if was_repaired else 0)
                    prev_status = existing["status"]
                    if existing["source"] == "operator_studio":
                        new_status = "active"
                    elif prev_status == "retired":
                        new_status = "active"
                    elif prev_status == "candidate" and (rep >= 1 or occ >= 2):
                        new_status = "active"
                        promoted.append(lesson_key)
                    else:
                        new_status = prev_status
                    conn.execute(
                        """
                        UPDATE lessons
                        SET occurrence_count = ?, repaired_count = ?, clean_streak = 0,
                            status = ?, last_seen_at = ?, updated_at = ?
                        WHERE lesson_key = ?
                        """,
                        (occ, rep, new_status, now, now, lesson_key),
                    )
                conn.execute(
                    "INSERT INTO lesson_events (job_id, lesson_key, event_type, created_at, meta_json) VALUES (?, ?, ?, ?, ?)",
                    (
                        clean_job,
                        lesson_key,
                        "repaired" if was_repaired else "detected",
                        now,
                        json.dumps({"code": code, "repaired": was_repaired}, ensure_ascii=True),
                    ),
                )
                recorded.append(lesson_key)

            # Increment clean_streak on active auto lessons relevant to this job that did NOT recur.
            seen_codes = {str(a.get("code") or "").strip().lower() for a in init_anomalies}
            active_rows = conn.execute(
                "SELECT * FROM lessons WHERE status = 'active' AND source = 'auto'"
            ).fetchall()
            for row in active_rows:
                if row["lesson_key"] in seen_keys or row["anomaly_code"] in seen_codes:
                    continue
                row_cat = row["request_category"]
                row_scene = row["scene_type"]
                cat_match = row_cat == "*" or row_cat == cat
                scene_match = row_scene == "*" or not hints or row_scene in hints
                if not (cat_match and scene_match):
                    continue
                new_streak = int(row["clean_streak"]) + 1
                new_status = "retired" if new_streak >= CLEAN_STREAK_RETIREMENT_THRESHOLD else "active"
                conn.execute(
                    "UPDATE lessons SET clean_streak = ?, status = ?, updated_at = ? WHERE lesson_key = ?",
                    (new_streak, new_status, now, row["lesson_key"]),
                )
                if new_status == "retired":
                    retired.append(row["lesson_key"])

    return {"recorded": recorded, "promoted": promoted, "retired": retired}


def record_operator_lesson(
    db_path: Path | str,
    *,
    anomaly_code: str,
    rule_text: str,
    request_category: str = "*",
    scene_type: str = "*",
    job_id: str = "operator",
) -> dict[str, Any]:
    """Persist an operator-authored active guardrail rule (validated and never auto-retired)."""
    code = str(anomaly_code or "").strip().lower()
    if not _SAFE_CODE_RE.fullmatch(code):
        raise LessonMemoryError("invalid_anomaly_code")
    cat = str(request_category or "*").strip().lower() or "*"
    if not _SAFE_CATEGORY_RE.fullmatch(cat):
        raise LessonMemoryError("invalid_request_category")
    scene = str(scene_type or "*").strip().lower() or "*"
    if not _SAFE_SCENE_RE.fullmatch(scene):
        raise LessonMemoryError("invalid_scene_type")
    clean_rule = sanitize_rule_text(rule_text)
    clean_job = str(job_id or "operator").strip()[:64]
    if not _SAFE_JOB_RE.fullmatch(clean_job):
        raise LessonMemoryError("invalid_job_id")

    path = init_lesson_store(db_path)
    now = _utc_now()
    lesson_key = f"op:{code}:{cat}:{scene}"
    owner = ANOMALY_LESSON_TEMPLATES.get(code, ("content_fixable", clean_rule))[0]
    if owner == "code_defect":
        raise LessonMemoryError("code_defect_cannot_be_prompt_lesson")

    with closing(_open_db(path)) as conn:
        with conn:
            existing = conn.execute("SELECT * FROM lessons WHERE lesson_key = ?", (lesson_key,)).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO lessons (
                        lesson_key, anomaly_code, owner, request_category, scene_type, rule_text,
                        occurrence_count, repaired_count, clean_streak, status, source,
                        first_seen_at, last_seen_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, 0, 'active', 'operator_studio', ?, ?, ?)
                    """,
                    (lesson_key, code, owner, cat, scene, clean_rule, now, now, now),
                )
            else:
                conn.execute(
                    """
                    UPDATE lessons
                    SET rule_text = ?, occurrence_count = ?, clean_streak = 0,
                        status = 'active', source = 'operator_studio', last_seen_at = ?, updated_at = ?
                    WHERE lesson_key = ?
                    """,
                    (clean_rule, int(existing["occurrence_count"]) + 1, now, now, lesson_key),
                )
            conn.execute(
                "INSERT INTO lesson_events (job_id, lesson_key, event_type, created_at, meta_json) VALUES (?, ?, 'operator_added', ?, ?)",
                (clean_job, lesson_key, now, json.dumps({"code": code}, ensure_ascii=True)),
            )
            row = conn.execute("SELECT * FROM lessons WHERE lesson_key = ?", (lesson_key,)).fetchone()
            return _row_to_dict(row)


def get_active_lessons(
    db_path: Path | str,
    *,
    request_category: str = "",
    visual_hints: Iterable[str] = (),
    limit: int = 6,
    max_chars: int = 900,
) -> list[dict[str, Any]]:
    """Selectively retrieve top-K active, non-code-defect lessons bounded by character budget."""
    path = _validate_safe_db_path(db_path)
    if not path.is_file():
        return []
    cat = str(request_category or "").strip().lower()
    hints = {str(h).strip().lower() for h in visual_hints if isinstance(h, str) and str(h).strip()}

    with closing(_open_db(path, read_only=True)) as conn:
        rows = conn.execute(
            """
            SELECT * FROM lessons
            WHERE status = 'active' AND owner != 'code_defect'
            ORDER BY
                CASE WHEN source = 'operator_studio' THEN 1 ELSE 0 END DESC,
                occurrence_count DESC,
                repaired_count DESC,
                updated_at DESC
            """
        ).fetchall()

    selected: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    used_chars = 0
    for row in rows:
        row_cat = row["request_category"]
        row_scene = row["scene_type"]
        if cat and row_cat not in {"*", cat}:
            continue
        if hints and row_scene not in {"*", *hints}:
            continue
        code = row["anomaly_code"]
        if code in seen_codes:
            continue
        rule = str(row["rule_text"])
        if selected and used_chars + len(rule) + 6 > max_chars:
            continue
        seen_codes.add(code)
        selected.append(_row_to_dict(row))
        used_chars += len(rule) + 6
        if len(selected) >= max(1, limit):
            break
    return selected


def list_lessons(
    db_path: Path | str,
    *,
    include_retired: bool = True,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """List persisted lessons for Studio inspection."""
    path = _validate_safe_db_path(db_path)
    if not path.is_file():
        return []
    with closing(_open_db(path, read_only=True)) as conn:
        sql = "SELECT * FROM lessons"
        if not include_retired:
            sql += " WHERE status != 'retired'"
        sql += " ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'candidate' THEN 1 ELSE 2 END, occurrence_count DESC, updated_at DESC LIMIT ?"
        rows = conn.execute(sql, (max(1, min(500, int(limit))),)).fetchall()
    return [_row_to_dict(r) for r in rows]


def format_lessons_for_prompt(lessons: Optional[list[dict[str, Any]]]) -> str:
    """Format active lessons into a concise prompt block, returning '' when empty."""
    if not lessons:
        return ""
    rules: list[str] = []
    for idx, lesson in enumerate(lessons, start=1):
        text = str(lesson.get("rule_text") or "").strip()
        if text:
            rules.append(f"[{idx}] {text}")
    if not rules:
        return ""
    return "LEARNED QUALITY GUARDRAILS (ENFORCED FROM PRIOR VERIFIED JOBS): " + " ".join(rules) + " "
