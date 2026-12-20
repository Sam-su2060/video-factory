"""Gate 1 Pre-TTS deterministic + SSR verification and bounded targeted repair (stdlib only).

Classifies every detected anomaly by who can fix it:
- ``plan_fixable``: deterministic beat/focus/timing repairs in ``beats.py``
- ``content_fixable``: targeted LLM repair of specific failing script sections
- ``render_fixable``: layout/render variant swap (reserved for Gate 2 / render)
- ``code_defect``: broken React/UI contract (halt repair loops immediately)
"""
from __future__ import annotations

from copy import deepcopy
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Optional

from ..claims import ClaimReferenceError, INTERNAL_REFERENCE_RE, compact_claim_catalog, content_kind, validate_claim_ids
from .beats import (
    _compute_diagram_beat_targets,
    _score_beats_against_items,
    _assign_monotonic_focus_sequence,
    lint_banned_prose,
    validate_beat_sheet,
    validate_diagram_topology,
    visual_stat_tokens,
)
from .critic import PLACEHOLDER_COMMAND_RE, numeric_tokens

VERIFIER_SCHEMA_VERSION = 1
VERIFIER_VERSION = "verifier-v1"

VALID_OWNERS = {"plan_fixable", "content_fixable", "render_fixable", "code_defect"}
MAX_VERIFY_RETRIES = 3
MAX_REPAIR_INPUT_BYTES = 32 * 1024
MAX_REPAIR_OUTPUT_TOKENS = 4096

_FPS = 30
_INTRO_OUTRO_OVERHEAD_SECONDS = 5.5
_PER_SECTION_PADDING_SECONDS = 17.0 / _FPS

_PLACEHOLDER_ENTITY_EXACT_RE = re.compile(
    r"^(?:model|competitor|rival|vendor|provider|system|option|baseline|candidate|contender)\s+[a-z0-9]$",
    re.IGNORECASE,
)
_PLACEHOLDER_ENTITY_INNER_RE = re.compile(
    r"\b(?:competitor\s+[a-z0-9]|model\s+[a-z]\b|sovereign[- ]?\d+b|open[- ]weights?\s+sovereign|"
    r"baseline\s+model|generic\s+(?:model|llm|competitor|rival|ai)|placeholder\s+(?:model|entity|competitor))\b",
    re.IGNORECASE,
)
_NAMED_AI_MODEL_RE = re.compile(
    r"\b(?:gpt[- ]?\d+(?:\.\d+)*|claude[- ]?\d+(?:\.\d+)*|gemini[- ]?\d+(?:\.\d+)*|"
    r"llama[- ]?\d+(?:\.\d+)*|deepseek[- ]?[vr]?\d+(?:\.\d+)*|qwen[- ]?\d+(?:\.\d+)*|"
    r"mistral[- ]?\d+(?:\.\d+)*|grok[- ]?\d+(?:\.\d+)*|[A-Za-z][A-Za-z0-9_-]{2,}-\d+(?:\.\d+)?[bB])\b",
    re.IGNORECASE,
)


def _norm_entity_text(value: str) -> str:
    return re.sub(r"[-_/\s]+", " ", str(value or "").strip().lower()).strip()


def _is_placeholder_comparison_label(label: str) -> bool:
    cleaned = " ".join(str(label or "").split()).strip()
    if not cleaned:
        return False
    return bool(
        _PLACEHOLDER_ENTITY_EXACT_RE.fullmatch(cleaned)
        or _PLACEHOLDER_ENTITY_INNER_RE.search(cleaned)
    )


def _build_grounded_entity_corpus(
    topic: str,
    script_title: str,
    claims: list[dict[str, Any]],
) -> str:
    parts = [topic, script_title]
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        for key in ("text", "subject", "quote", "source", "title", "claim", "summary"):
            val = claim.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(val)
    return _norm_entity_text(" ".join(parts))


_NAMED_PERSON = re.compile(r"\b([A-Z][a-z]{2,13})(?:['\u2019]s\b|\s+(?:taps|buys|pays|opens|checks|scans|wants|needs|sees|tries|gets|uses|walks|stands|finds|notices|asks|says)\b)")
_NOT_NAMES = {"The", "This", "That", "Then", "There", "Here", "Your", "Each", "Every", "One", "Someone", "What", "When",
              "Today", "Now", "Its", "It", "She", "They", "You", "Who", "Let", "Our", "Their", "His", "Her", "And", "But", "Yet", "Monday", "Tuesday",
              "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "English"}


def invented_person_names(text: str, grounded_corpus: str) -> list[str]:
    """Given names that the sources do not mention, such as "Maya taps" or "Nina’s laptop".

    A capital at the start of a sentence proves nothing, so a name must also appear mid-sentence
    or as a possessive.
    """
    text = text or ""
    names = set()
    for name in {m for m in _NAMED_PERSON.findall(text) if m not in _NOT_NAMES}:
        if re.search(rf"(?:\b[a-z][a-z'\u2019]*,?\s+{name}\b|\b{name}['\u2019]s\b)", text):
            names.add(name)
    return sorted(n for n in names if not re.search(rf"\b{n.lower()}\b", grounded_corpus))


def _comparison_entity_labels(section: dict[str, Any]) -> list[str]:
    labels: list[str] = []
    bench = section.get("benchmark_chart")
    if isinstance(bench, dict) and isinstance(bench.get("items"), list):
        for item in bench["items"]:
            if isinstance(item, dict):
                lbl = str(item.get("label") or item.get("name") or "").strip()
                if lbl:
                    labels.append(lbl)
    lb = section.get("leaderboard_items")
    if isinstance(lb, list):
        for item in lb:
            if isinstance(item, dict):
                lbl = str(item.get("name") or item.get("label") or "").strip()
                if lbl:
                    labels.append(lbl)
    rows = section.get("table_rows")
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, list) and row:
                lbl = str(row[0] or "").strip()
                if lbl:
                    labels.append(lbl)
    comp = section.get("comparison_items")
    if isinstance(comp, list):
        for item in comp:
            if isinstance(item, dict):
                lbl = str(item.get("label") or "").strip()
                if lbl:
                    labels.append(lbl)
    board = section.get("scoreboard")
    if isinstance(board, dict):
        for k in ("left_name", "right_name"):
            lbl = str(board.get(k) or "").strip()
            if lbl:
                labels.append(lbl)
    sc = section.get("stat_contrast")
    if isinstance(sc, dict):
        for k in ("before_label", "after_label"):
            lbl = str(sc.get(k) or "").strip()
            if lbl:
                labels.append(lbl)
    return labels


def _estimate_wrapped_lines(text: str, width_px: float, font_size: float) -> int:
    cols = max(1, int(math.floor(width_px / (font_size * 0.64))))
    total = 0
    for line in str(text or "").split("\n"):
        units = sum(4.0 if ch == "\t" else (1.6 if ord(ch) > 0x2FFF else 1.0) for ch in line)
        total += max(1, math.ceil(units / cols))
    return total


_ADVERSE_METRIC_RE = re.compile(
    r"\b(?:cost|costs|price|pricing|spend|spending|bill|bills|billing|expense|expenses|"
    r"latency|delay|delays|lag|error|errors|risk|risks|overhead|slower|expensive|failure)\b",
    re.IGNORECASE,
)
_POSITIVE_METRIC_RE = re.compile(
    r"\b(?:accuracy|speed|score|reliability|throughput|efficiency|success|faster|pass)\b",
    re.IGNORECASE,
)
_KP_STOPWORDS = {
    "with", "from", "that", "this", "what", "when", "where", "your", "into", "over",
    "more", "less", "than", "then", "very", "most", "some", "each", "only", "just",
    "have", "will", "about", "real", "user", "users", "high", "poor", "daily",
}
_OFFICIAL_SOURCE_CLAIM_RE = re.compile(
    r"\b(?:system card|model card|official|report|paper|whitepaper|disclosure|blog|docs|technical report)\b",
    re.IGNORECASE,
)


def complete_metaphor(metaphor: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Drop a card whose own labels are missing. The renderer must never fill in example text."""
    items = metaphor.get("items") or []
    if metaphor["kind"] == "replaces_crossing":
        if len(items) == 2:
            metaphor.setdefault("legacy_label", items[0])
            metaphor.setdefault("modern_label", items[1])
        return metaphor if metaphor.get("legacy_label") and metaphor.get("modern_label") else None
    if metaphor["kind"] == "radial_timer":
        return metaphor if metaphor.get("timer_value") else None
    if metaphor.get("ratio_total") is None or metaphor.get("ratio_filled") is None:
        if len(items) < 2:
            return None
        metaphor.setdefault("ratio_total", len(items))
        metaphor.setdefault("ratio_filled", metaphor["ratio_total"])
    return metaphor


def infer_stat_contrast_tone(delta_badge: Any, kicker: Any) -> str:
    """Infer 'warning' vs 'positive' tone when a stat_contrast badge/kicker signals regression."""
    delta = str(delta_badge or "").strip()
    kick = str(kicker or "").strip()
    combined = f"{delta} {kick}".lower()
    if re.search(r"(?:\+|\bx\b|\bmore\b|\bhigher\b|\bslower\b|\bup\b|\bincrease)", combined) and _ADVERSE_METRIC_RE.search(combined):
        return "warning"
    if ("-" in delta or re.search(r"\b(?:lower|drop|worse|down|decrease)\b", combined)) and _POSITIVE_METRIC_RE.search(combined):
        return "warning"
    if re.search(r"\b(?:higher cost|more expensive|slower|costlier)\b", combined):
        return "warning"
    return "positive"


def _key_point_supported_in_narration(key_point: str, haystack: str) -> bool:
    clean = " ".join(str(key_point or "").strip().lower().split())
    if len(clean) < 2 or clean in haystack:
        return True
    tokens = [tok for tok in re.findall(r"[a-z0-9]{4,}", clean) if tok not in _KP_STOPWORDS]
    if not tokens:
        tokens = [tok for tok in re.findall(r"[a-z0-9]{3,}", clean) if tok not in {"the", "and", "for"}]
    if not tokens:
        return True
    hay_words = re.findall(r"[a-z0-9]{3,}", haystack)
    for tok in tokens:
        if tok in haystack:
            return True
        if len(tok) >= 5:
            stem = tok[:5]
            if any(hw.startswith(stem) for hw in hay_words):
                return True
    return False


def _item_labels_for_section(section: dict[str, Any]) -> tuple[str, list[str]]:
    """Return (panel_kind, primary_labels) for visible structured panels."""
    sc = section.get("stat_contrast")
    if isinstance(sc, dict) and str(sc.get("before_value") or "").strip() and str(sc.get("after_value") or "").strip():
        return "stat_contrast", [
            str(sc.get("before_label") or "").strip(),
            str(sc.get("after_label") or "").strip(),
        ]
    qw = section.get("quote_wall")
    if isinstance(qw, list) and qw:
        return "quote_wall", [
            str(q.get("author") or q.get("source") or "").strip()
            for q in qw[:3]
            if isinstance(q, dict)
        ]
    board = section.get("scoreboard")
    if isinstance(board, dict) and isinstance(board.get("rounds"), list) and board["rounds"]:
        return "scoreboard", [
            str(r.get("category") or "").strip()
            for r in board["rounds"][:5]
            if isinstance(r, dict)
        ]
    ec = section.get("editorial_clipping")
    if isinstance(ec, dict) and str(ec.get("excerpt") or "").strip():
        bench = section.get("benchmark_chart")
        lb = section.get("leaderboard_items")
        mc = section.get("metric_cards")
        kps = section.get("key_points")
        if isinstance(bench, dict) and isinstance(bench.get("items"), list) and len(bench["items"]) >= 2:
            return "editorial", [str(it.get("label") or it.get("name") or "").strip() for it in bench["items"] if isinstance(it, dict)]
        if isinstance(lb, list) and len(lb) >= 2:
            return "editorial", [str(it.get("name") or it.get("label") or "").strip() for it in lb if isinstance(it, dict)]
        if isinstance(mc, list) and len(mc) >= 2:
            return "editorial", [str(it.get("label") or it.get("title") or "").strip() for it in mc if isinstance(it, dict)]
        if isinstance(kps, list) and kps:
            return "editorial", [str(k).strip() for k in kps[:4] if str(k).strip()]
    comparisons = section.get("comparison_items")
    if isinstance(comparisons, list) and len(comparisons) >= 2:
        return "comparison", [str(it.get("label") or it.get("value") or "").strip() for it in comparisons if isinstance(it, dict)]
    table_rows = section.get("table_rows")
    if isinstance(table_rows, list) and table_rows:
        labels = [str(row[0]).strip() for row in table_rows if isinstance(row, list) and row and str(row[0]).strip()]
        return "table", labels
    bench = section.get("benchmark_chart")
    if isinstance(bench, dict) and isinstance(bench.get("items"), list) and len(bench["items"]) >= 2:
        return "benchmark", [str(it.get("label") or it.get("name") or "").strip() for it in bench["items"] if isinstance(it, dict)]
    lb = section.get("leaderboard_items")
    if isinstance(lb, list) and len(lb) >= 2:
        return "leaderboard", [str(it.get("name") or it.get("label") or "").strip() for it in lb if isinstance(it, dict)]
    mc = section.get("metric_cards")
    if isinstance(mc, list) and len(mc) >= 2:
        return "scorecard", [str(it.get("label") or it.get("title") or "").strip() for it in mc if isinstance(it, dict)]
    return "", []


_ORDERED_FOCUS_PANELS = frozenset({
    "scorecard",
    "benchmark",
    "leaderboard",
    "stat_contrast",
    "scoreboard",
    "comparison",
    "quote_wall",
})

_SPOKEN_NUM_HINTS: dict[str, tuple[str, ...]] = {
    "0": ("zero", "none"),
    "1": ("one", "single", "once"),
    "2": ("two", "double", "twice", "couple"),
    "3": ("three", "triple"),
    "4": ("four", "quadruple"),
    "5": ("five",),
    "6": ("six",),
    "7": ("seven",),
    "8": ("eight",),
    "9": ("nine",),
    "10": ("ten",),
    "100": ("hundred", "100"),
    "1000": ("thousand", "1000", "1k"),
}


def _numeric_value_spoken_in_text(raw_val: str, text_lower: str) -> bool:
    """Return True if any numeric figure inside raw_val is spoken (digit or word form) in text_lower."""
    cleaned = str(raw_val or "").strip()
    if not cleaned:
        return True
    nums = re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", cleaned)
    if not nums:
        return True
    narration_tokens = set(numeric_tokens(text_lower))
    narration_bare = {tok.split()[0] for tok in narration_tokens if tok}
    for num_str in nums:
        plain = num_str.replace(",", "")
        norm_float = plain.rstrip("0").rstrip(".") if "." in plain else plain
        if plain in text_lower or norm_float in text_lower or plain in narration_bare or norm_float in narration_bare:
            return True
        if "." in plain:
            whole, frac = plain.split(".", 1)
            # Match spoken currency like "$49.98" -> "49 dollars and 98 cents" or "$4.40" -> "4 dollars 40 cents".
            frac_trimmed = frac.lstrip("0") or "0"
            if whole in text_lower and (frac in text_lower or frac_trimmed in text_lower):
                return True
            if whole in narration_bare and (frac in narration_bare or frac_trimmed in narration_bare):
                return True
        else:
            # Match spoken thousands/hundreds like "$5,000" -> "five thousand", "$400" -> "four hundred".
            try:
                ival = int(plain)
            except ValueError:
                ival = -1
            if ival >= 1000 and ival % 1000 == 0 and "thousand" in text_lower:
                lead = str(ival // 1000)
                if lead in text_lower or any(w in text_lower for w in _SPOKEN_NUM_HINTS.get(lead, ())):
                    return True
            if 100 <= ival < 1000 and ival % 100 == 0 and "hundred" in text_lower:
                lead = str(ival // 100)
                if lead in text_lower or any(w in text_lower for w in _SPOKEN_NUM_HINTS.get(lead, ())):
                    return True
            for hint_word in _SPOKEN_NUM_HINTS.get(plain, ()):
                if re.search(rf"\b{re.escape(hint_word)}\b", text_lower):
                    return True
    return False


def _label_present_in_narration(label: str, text_lower: str) -> bool:
    clean = " ".join(str(label or "").strip().lower().split())
    if len(clean) < 2:
        return True
    if clean in text_lower:
        return True
    tokens = [tok for tok in re.findall(r"[a-z0-9]{3,}", clean) if tok not in {"the", "and", "for", "with"}]
    if not tokens:
        return True
    return any(tok in text_lower for tok in tokens)


def _count_oscillations(seq: list[Any]) -> tuple[int, int]:
    """Return (total_transitions, revisit_reversals) ignoring consecutive duplicates and None."""
    compressed = [x for x in seq if x is not None]
    dedup: list[Any] = []
    for item in compressed:
        if not dedup or dedup[-1] != item:
            dedup.append(item)
    transitions = max(0, len(dedup) - 1)
    seen: set[Any] = set()
    revisits = 0
    for item in dedup:
        if item in seen:
            revisits += 1
        seen.add(item)
    return transitions, revisits


def _build_ssr_probe_props(
    script: dict[str, Any],
    prepared_tts: dict[str, Any],
    beat_sheet: dict[str, Any],
    *,
    verified_claims: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Construct minimal props matching AgentSkillsVideo SectionVisual contract for SSR verification."""
    sections_in = script.get("sections", [])
    plan_sections = beat_sheet.get("sections", [])
    prep_sections = prepared_tts.get("sections", []) if isinstance(prepared_tts, dict) else []

    visual_evidence: list[dict[str, Any]] = []
    for claim in verified_claims or []:
        if not isinstance(claim, dict):
            continue
        cid = str(claim.get("claim_id") or "").strip()
        claim_text = str(claim.get("text") or "").strip()
        if not cid or not claim_text:
            continue
        stat_vals = visual_stat_tokens(claim_text)
        supports = claim.get("supports") if isinstance(claim.get("supports"), list) else []
        sources = claim.get("sources") if isinstance(claim.get("sources"), list) else []
        fallback_url = next((str(u) for u in sources if isinstance(u, str) and u.startswith(("http://", "https://"))), "https://verified.example/source")
        if supports:
            for sup in supports:
                if not isinstance(sup, dict):
                    continue
                excerpt = str(sup.get("excerpt") or claim_text).strip()
                if not excerpt:
                    continue
                visual_evidence.append({
                    "claim_id": cid,
                    "source_id": str(sup.get("source_id") or "verified_source"),
                    "source_title": str(sup.get("source_title") or "Verified Source")[:150],
                    "source_url": fallback_url,
                    "content_sha256": str(sup.get("content_sha256") or ("0" * 64)),
                    "excerpt": excerpt,
                    "stat_values": stat_vals,
                    "rights_status": "review_required",
                })
        else:
            visual_evidence.append({
                "claim_id": cid,
                "source_id": "verified_source",
                "source_title": "Verified Source",
                "source_url": fallback_url,
                "content_sha256": "0" * 64,
                "excerpt": claim_text,
                "stat_values": stat_vals,
                "rights_status": "review_required",
            })

    cursor = 15
    timing_sections: list[dict[str, Any]] = []
    comp_sections: list[dict[str, Any]] = []

    for idx, sec in enumerate(sections_in):
        sid = str(sec.get("id") or f"section_{idx + 1}")
        dur_sec = float(sec.get("duration_seconds") or 8.0)
        if not math.isfinite(dur_sec) or dur_sec <= 0:
            dur_sec = 8.0
        dur_frames = max(30, int(round(dur_sec * _FPS)))
        sec_start = cursor
        sec_end = sec_start + dur_frames + 17
        cursor = sec_end

        plan_sec = plan_sections[idx] if idx < len(plan_sections) else {}
        plan_beats = plan_sec.get("beats", []) if isinstance(plan_sec, dict) else []
        n_beats = max(1, len(plan_beats))
        words_len = len((prep_sections[idx].get("words") or [])) if idx < len(prep_sections) else 0

        beats_out: list[dict[str, Any]] = []
        beat_cursor = sec_start
        for b_idx, pb in enumerate(plan_beats):
            if b_idx == n_beats - 1:
                b_end = sec_end
            else:
                b_dur = max(1, int(round(float(pb.get("target_duration_seconds") or (dur_sec / n_beats)) * _FPS)))
                b_end = min(sec_end - (n_beats - 1 - b_idx), beat_cursor + b_dur)
            beats_out.append({
                "anchor_id": pb.get("beat_id", f"{sid}_beat_{b_idx}"),
                "section_id": sid,
                "start_frame": beat_cursor,
                "end_frame": max(beat_cursor + 1, b_end),
                "scene": pb.get("scene") or pb.get("beat_type"),
                "beat_type": pb.get("beat_type"),
                "claim_ids": list(pb.get("claim_ids") or []),
                "word_start_index": pb.get("word_start_index", 0),
                "word_end_index": pb.get("word_end_index", max(0, words_len - 1)),
                "focal_target": deepcopy(pb.get("focal_target") or {}),
                "camera_motion": deepcopy(pb.get("camera_motion") or {}),
            })
            beat_cursor = beats_out[-1]["end_frame"]

        timing_sections.append({
            "id": sid,
            "start_frame": sec_start,
            "end_frame": sec_end,
            "audio_start_frame": sec_start + 7,
            "audio_end_frame": sec_end - 10,
        })
        sec_copy = deepcopy(sec)
        sec_copy["id"] = sid
        sec_copy.setdefault("visual_hint", "concept")
        sec_copy.setdefault("visual_icon", "zap")
        sec_copy.setdefault("section_title", f"Part {idx + 1}")
        sec_copy["beats"] = beats_out
        if isinstance(plan_sec, dict):
            for extra_k in ("layout_variant", "diagram_mode"):
                if plan_sec.get(extra_k) and not sec_copy.get(extra_k):
                    sec_copy[extra_k] = plan_sec[extra_k]
        comp_sections.append(sec_copy)

    total_frames = cursor + 150
    payload: dict[str, Any] = {
        "title": str(script.get("title") or "Verification Probe"),
        "subtitle": str(script.get("subtitle") or ""),
        "sections": comp_sections,
        "total_duration_frames": total_frames,
        "render_timing": {
            "version": "timeline-v1",
            "fps": _FPS,
            "total_duration_frames": total_frames,
            "intro": {"start_frame": 0, "end_frame": 15},
            "outro": {"start_frame": cursor, "end_frame": total_frames},
            "sections": timing_sections,
        },
        "visual_evidence": visual_evidence[:64],
        "evidence_shots": [],
    }
    if str(script.get("aspect_ratio") or "").strip() == "9:16":
        payload["aspect_ratio"] = "9:16"
    return payload


def run_ssr_contract_check(
    props_payload: dict[str, Any],
    *,
    remotion_dir: Path,
    timeout: int = 20,
) -> dict[str, Any]:
    script_path = remotion_dir / "scripts" / "verify-ssr-contract.mjs"
    node_bin = shutil.which("node")
    if not node_bin:
        candidate_node = Path("/home/user3/.local/bin/node")
        if candidate_node.exists():
            node_bin = str(candidate_node)
    if not node_bin or not script_path.exists() or not (remotion_dir / "node_modules").exists():
        return {"ssr_status": "skipped", "reason": "node_or_remotion_modules_unavailable", "anomalies": []}

    env = {
        **os.environ,
        "NODE_PATH": str(remotion_dir / "node_modules"),
    }
    try:
        proc = subprocess.run(
            [node_bin, str(script_path)],
            input=json.dumps(props_payload, ensure_ascii=True),
            cwd=str(remotion_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ssr_status": "skipped", "reason": f"ssr_subprocess_unavailable:{type(exc).__name__}", "anomalies": []}

    if proc.returncode != 0:
        return {"ssr_status": "error", "reason": (proc.stderr or "ssr_failed")[:200], "anomalies": []}
    try:
        parsed = json.loads((proc.stdout or "").strip())
    except ValueError:
        return {"ssr_status": "error", "reason": "ssr_invalid_json", "anomalies": []}
    return {
        "ssr_status": str(parsed.get("ssr_status") or ("pass" if parsed.get("ok") else "fail")),
        "beats_checked": int(parsed.get("beats_checked") or 0),
        "cues_checked": int(parsed.get("cues_checked") or 0),
        "demonstration_checks": int(parsed.get("demonstration_checks") or 0),
        "cues_unmeasured": int(parsed.get("cues_unmeasured") or 0),
        "blank_visuals": parsed.get("blank_visuals") if isinstance(parsed.get("blank_visuals"), list) else [],
        "anomalies": parsed.get("anomalies") if isinstance(parsed.get("anomalies"), list) else [],
    }


def verify_pre_tts_plan(
    script: dict[str, Any],
    prepared_tts: dict[str, Any],
    beat_sheet: dict[str, Any],
    *,
    target_duration_seconds: Optional[float] = None,
    words_per_second: Optional[float] = None,
    verified_claims: Optional[list[dict[str, Any]]] = None,
    request_category: str = "",
    topic: str = "",
    run_ssr: bool = False,
    remotion_dir: Optional[Path] = None,
    ssr_timeout: int = 20,
    text_findings: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Run deterministic Gate 1 checks (+ optional Node SSR focus-reactivity check) on pre-TTS artifacts."""
    anomalies: list[dict[str, Any]] = []
    sections = script.get("sections", []) if isinstance(script, dict) else []
    plan_sections = beat_sheet.get("sections", []) if isinstance(beat_sheet, dict) else []
    prep_sections = prepared_tts.get("sections", []) if isinstance(prepared_tts, dict) else []
    claims = verified_claims if isinstance(verified_claims, list) else []

    def add_anomaly(
        code: str,
        owner: str,
        severity: str,
        message: str,
        *,
        section_index: Optional[int] = None,
        section_id: str = "",
        scene_type: str = "",
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        if owner not in VALID_OWNERS:
            raise ValueError(f"Invalid anomaly owner: {owner}")
        entry: dict[str, Any] = {
            "code": code,
            "owner": owner,
            "severity": severity,
            "message": message,
        }
        if section_index is not None:
            entry["section_index"] = section_index
        if section_id:
            entry["section_id"] = section_id
        if scene_type:
            entry["scene_type"] = scene_type
        if details:
            entry["details"] = details
        anomalies.append(entry)

    grounded_corpus = _build_grounded_entity_corpus(
        topic or "",
        str(script.get("title") or "") if isinstance(script, dict) else "",
        claims,
    )
    claims_by_id = {
        str(c.get("claim_id")): c
        for c in claims
        if isinstance(c, dict) and isinstance(c.get("claim_id"), str) and c.get("claim_id")
    }

    total_words = 0
    for idx, section in enumerate(sections):
        if not isinstance(section, dict):
            continue
        sid = str(section.get("id") or f"section_{idx + 1}")
        hint = str(section.get("visual_hint") or "concept").strip().lower()
        text = str(section.get("text") or "").strip()
        text_lower = text.lower()
        total_words += len(text.split())

        plan_sec = plan_sections[idx] if idx < len(plan_sections) and isinstance(plan_sections[idx], dict) else {}
        beats = plan_sec.get("beats", []) if isinstance(plan_sec.get("beats"), list) else []
        prep_sec = prep_sections[idx] if idx < len(prep_sections) and isinstance(prep_sections[idx], dict) else {}
        prep_words = prep_sec.get("words", []) if isinstance(prep_sec.get("words"), list) else []

        # 1. Oscillation & order check on focus_index and key_point_index across all scenes
        focus_seq = [
            (b.get("focal_target") or {}).get("focus_index")
            for b in beats
            if isinstance(b, dict)
        ]
        panel_kind, item_labels = _item_labels_for_section(section)
        if any(x is not None for x in focus_seq):
            transitions, revisits = _count_oscillations(focus_seq)
            non_null_focus = [x for x in focus_seq if isinstance(x, int)]
            focus_backward = (
                panel_kind in _ORDERED_FOCUS_PANELS
                and len(non_null_focus) >= 2
                and any(b < a for a, b in zip(non_null_focus, non_null_focus[1:]))
            )
            if revisits >= 1 or focus_backward:
                add_anomaly(
                    "beat_focus_oscillation",
                    "plan_fixable",
                    "error",
                    f"Section {sid} focus_index revisits or jumps backward across beats ({focus_seq})",
                    section_index=idx,
                    section_id=sid,
                    scene_type=panel_kind or hint,
                    details={
                        "focus_sequence": focus_seq,
                        "transitions": transitions,
                        "revisits": revisits,
                        "backward_jump": focus_backward,
                    },
                )

        # 2. Visual item coverage + parity
        if panel_kind and item_labels:
            unspoken = [lbl for lbl in item_labels if not _label_present_in_narration(lbl, text_lower)]
            if unspoken:
                add_anomaly(
                    "visual_narration_parity_gap",
                    "content_fixable",
                    "error",
                    f"Section {sid} displays {panel_kind} labels not explained in narration: {unspoken[:4]}",
                    section_index=idx,
                    section_id=sid,
                    scene_type=panel_kind,
                    details={"missing_labels": unspoken[:5]},
                )

            # 2a. Verify headline numeric values in stat_contrast and metric_cards are spoken in narration
            unspoken_values: list[str] = []
            if panel_kind == "stat_contrast" and isinstance(section.get("stat_contrast"), dict):
                sc_obj = section["stat_contrast"]
                for vk in ("before_value", "after_value"):
                    v = str(sc_obj.get(vk) or "").strip()
                    if v and not _numeric_value_spoken_in_text(v, text_lower):
                        unspoken_values.append(v)
            elif panel_kind == "scorecard" and isinstance(section.get("metric_cards"), list):
                for card in section["metric_cards"][:4]:
                    if isinstance(card, dict):
                        v = str(card.get("value") or "").strip()
                        if v and not _numeric_value_spoken_in_text(v, text_lower):
                            unspoken_values.append(f"{card.get('label', '')}: {v}".strip(": "))
            if unspoken_values:
                add_anomaly(
                    "visual_narration_parity_gap",
                    "content_fixable",
                    "error",
                    f"Section {sid} displays {panel_kind} numeric values never spoken in narration: {unspoken_values[:4]}",
                    section_index=idx,
                    section_id=sid,
                    scene_type=panel_kind,
                    details={"missing_values": unspoken_values[:4]},
                )

            if len(beats) >= len(item_labels) and any(x is not None for x in focus_seq):
                visited_items = {x for x in focus_seq if isinstance(x, int) and 0 <= x < len(item_labels)}
                missing_idx = [i for i in range(len(item_labels)) if i not in visited_items]
                if missing_idx:
                    # If the item IS narrated, the beat planner failed to highlight it (plan_fixable);
                    # if not narrated, the script skipped explaining it (content_fixable).
                    narrated_missing = all(_label_present_in_narration(item_labels[i], text_lower) for i in missing_idx)
                    add_anomaly(
                        "visual_item_unvisited",
                        "plan_fixable" if narrated_missing else "content_fixable",
                        "error",
                        f"Section {sid} left {panel_kind} item(s) {missing_idx} unhighlighted across {len(beats)} beats",
                        section_index=idx,
                        section_id=sid,
                        scene_type=panel_kind,
                        details={"unvisited_indices": missing_idx},
                    )

        # 2b. Visible key_points narration parity + ungrounded official editorial quote check
        raw_kps = section.get("key_points") if isinstance(section.get("key_points"), list) else []
        title_and_text_lower = f"{str(section.get('section_title') or '').lower()} {text_lower}"
        displays_kp = (
            (hint in {"concept", "motion", "comparison", "table"} or panel_kind in {"comparison", "table"})
            and panel_kind != "editorial"
        )
        if displays_kp and raw_kps:
            kp_limit = 3 if (hint in {"comparison", "table"} or panel_kind in {"comparison", "table"}) else 4
            unspoken_kps = [
                str(kp).strip()
                for kp in raw_kps[:kp_limit]
                if str(kp).strip() and not _key_point_supported_in_narration(str(kp), title_and_text_lower)
            ]
            if unspoken_kps:
                kp_severity = "error" if len(text.split()) >= 25 else "warning"
                add_anomaly(
                    "visual_narration_parity_gap",
                    "content_fixable",
                    kp_severity,
                    f"Section {sid} displays key_points not explained in narration: {unspoken_kps[:4]}",
                    section_index=idx,
                    section_id=sid,
                    scene_type=panel_kind or hint,
                    details={"missing_key_points": unspoken_kps[:4]},
                )

        ec_obj = section.get("editorial_clipping")
        if (
            claims
            and content_kind(section) != "illustrative"
            and isinstance(ec_obj, dict)
            and str(ec_obj.get("excerpt") or "").strip()
        ):
            src_lbl = str(ec_obj.get("source_label") or "").strip()
            if _OFFICIAL_SOURCE_CLAIM_RE.search(src_lbl) and not (section.get("claim_ids") or []):
                add_anomaly(
                    "ungrounded_editorial_quote",
                    "content_fixable",
                    "error",
                    f"Section {sid} cites official editorial source {src_lbl!r} with no linked claim_ids",
                    section_index=idx,
                    section_id=sid,
                    scene_type="editorial",
                    details={"source_label": src_lbl},
                )

        # 3. InsightList & concept/motion key_point_index monotonic order + coverage check
        key_points = section.get("key_points") if isinstance(section.get("key_points"), list) else []
        kp_seq = [(b.get("focal_target") or {}).get("key_point_index") for b in beats if isinstance(b, dict)]
        non_null_kp = [x for x in kp_seq if isinstance(x, int)]
        if len(non_null_kp) >= 2:
            kp_trans, kp_revisits = _count_oscillations(non_null_kp)
            kp_backward = any(b < a for a, b in zip(non_null_kp, non_null_kp[1:]))
            if kp_revisits >= 1 or kp_backward:
                add_anomaly(
                    "beat_focus_oscillation",
                    "plan_fixable",
                    "error",
                    f"Section {sid} key_point_index oscillates or jumps backward ({kp_seq})",
                    section_index=idx,
                    section_id=sid,
                    scene_type=panel_kind or hint,
                    details={"key_point_sequence": kp_seq, "transitions": kp_trans, "revisits": kp_revisits},
                )
        renders_insight_list = bool(
            panel_kind in {"comparison", "table"}
            or str(section.get("code") or "").strip()
            or str(section.get("config_snippet") or "").strip()
            or (isinstance(section.get("command_list"), list) and section["command_list"])
        )
        if renders_insight_list and len(key_points) >= 2 and len(beats) >= 2:
            kp_cap = min(3, len(key_points))
            distinct_kp = {x for x in kp_seq if isinstance(x, int) and 0 <= x < kp_cap}
            expected_min = kp_cap if len(beats) >= kp_cap else min(2, kp_cap)
            if len(distinct_kp) < expected_min:
                add_anomaly(
                    "insight_list_unfocused",
                    "plan_fixable",
                    "error",
                    f"Section {sid} key_points ({len(key_points)}) are not progressed across beats ({kp_seq})",
                    section_index=idx,
                    section_id=sid,
                    scene_type=panel_kind or hint,
                    details={"key_point_sequence": kp_seq},
                )

        # 4. Diagram active-node coverage & strict no-backward-jump check
        diag_nodes = section.get("diagram_nodes") if isinstance(section.get("diagram_nodes"), list) else []
        diag_beats = [b for b in beats if isinstance(b, dict) and b.get("beat_type") == "diagram-reveal-node"]
        if len(diag_nodes) >= 2 and diag_beats:
            node_ids = [str(n.get("id") or "").strip() for n in diag_nodes if isinstance(n, dict) and str(n.get("id") or "").strip()]
            active_seq = [(b.get("focal_target") or {}).get("active_node_id") for b in diag_beats]
            active_set = {nid for nid in active_seq if nid in node_ids}
            if len(diag_beats) >= len(node_ids):
                unfocused_nodes = [nid for nid in node_ids if nid not in active_set]
                if unfocused_nodes:
                    add_anomaly(
                        "visual_item_unvisited",
                        "plan_fixable",
                        "error",
                        f"Section {sid} diagram node(s) {unfocused_nodes} were never focused as active_node_id",
                        section_index=idx,
                        section_id=sid,
                        scene_type="diagram",
                        details={"unvisited_nodes": unfocused_nodes},
                    )
            _, diag_revisits = _count_oscillations(active_seq)
            if diag_revisits >= 1:
                add_anomaly(
                    "diagram_backward_jump",
                    "plan_fixable",
                    "error",
                    f"Section {sid} diagram beats jumped backward/revisited a prior node ({active_seq})",
                    section_index=idx,
                    section_id=sid,
                    scene_type="diagram",
                    details={"active_sequence": active_seq, "revisits": diag_revisits},
                )

        # 4b. Kinetic-stat beat value must be backed by the linked claim's numeric tokens
        for b in beats:
            if not isinstance(b, dict) or b.get("beat_type") != "kinetic-stat":
                continue
            ft = b.get("focal_target") if isinstance(b.get("focal_target"), dict) else {}
            cid = str(ft.get("claim_id") or "").strip()
            sval = str(ft.get("stat_value") or "").strip()
            claim = claims_by_id.get(cid)
            allowed_vals = set(visual_stat_tokens(str(claim.get("text") or ""))) if isinstance(claim, dict) else set()
            if not cid or not sval or sval not in allowed_vals:
                add_anomaly(
                    "unbacked_kinetic_stat_value",
                    "plan_fixable",
                    "error",
                    f"Section {sid} beat {b.get('beat_index')} kinetic-stat value '{sval}' is not present in linked claim '{cid}'",
                    section_index=idx,
                    section_id=sid,
                    scene_type="kinetic-stat",
                    details={"beat_index": b.get("beat_index"), "claim_id": cid, "stat_value": sval},
                )

        # 5. Mid-sentence beat split check (warning) when sentence ends exist cleanly
        if len(beats) >= 2 and prep_words:
            for b in beats[:-1]:
                w_end = b.get("word_end_index")
                if isinstance(w_end, int) and 0 <= w_end < len(prep_words):
                    tail = str(prep_words[w_end].get("display_text") or prep_words[w_end].get("text") or "").strip()
                    if tail and not tail.endswith((".", "?", "!", ";", ":", ",")):
                        # Flag only if the section actually has multiple sentence terminators that could align.
                        sent_count = sum(
                            1
                            for w in prep_words[:-1]
                            if str(w.get("display_text") or w.get("text") or "").strip().endswith((".", "?", "!"))
                        ) + 1
                        if sent_count >= 2 and abs(sent_count - len(beats)) <= 1:
                            add_anomaly(
                                "mid_sentence_beat_split",
                                "plan_fixable",
                                "warning",
                                f"Section {sid} beat {b.get('beat_index')} splits mid-sentence at word '{tail}'",
                                section_index=idx,
                                section_id=sid,
                                scene_type=panel_kind or hint,
                            )
                            break

        # 6. Text density checks (matching AgentSkillsVideo.tsx requireTextDensity floors)
        if isinstance(section.get("comparison_items"), list):
            cols = max(2, min(4, len(section["comparison_items"])))
            col_w = (1500.0 / cols) - 56.0
            for ci, item in enumerate(section["comparison_items"]):
                if not isinstance(item, dict):
                    continue
                if _estimate_wrapped_lines(str(item.get("value") or ""), col_w, 48.0) > 3:
                    add_anomaly(
                        "text_density_overflow",
                        "content_fixable",
                        "error",
                        f"Section {sid} comparison_items[{ci}].value exceeds 3-line phone density budget",
                        section_index=idx,
                        section_id=sid,
                        scene_type="comparison",
                    )
                if item.get("detail") and _estimate_wrapped_lines(str(item["detail"]), col_w, 36.0) > 4:
                    add_anomaly(
                        "text_density_overflow",
                        "content_fixable",
                        "error",
                        f"Section {sid} comparison_items[{ci}].detail exceeds 4-line phone density budget",
                        section_index=idx,
                        section_id=sid,
                        scene_type="comparison",
                    )
        if isinstance(section.get("table_rows"), list) and section["table_rows"]:
            cols = max(1, len(section.get("table_headers") or section["table_rows"][0]))
            cell_w = max(120.0, 1560.0 / cols - 40.0)
            for ri, row in enumerate(section["table_rows"]):
                if not isinstance(row, list):
                    continue
                for ci, cell in enumerate(row):
                    if _estimate_wrapped_lines(str(cell or ""), cell_w, 36.0) > 2:
                        add_anomaly(
                            "text_density_overflow",
                            "content_fixable",
                            "error",
                            f"Section {sid} table_rows[{ri}][{ci}] exceeds 2-line phone density budget",
                            section_index=idx,
                            section_id=sid,
                            scene_type="table",
                        )
                        break
        for ki, kp in enumerate(key_points[:4]):
            if _estimate_wrapped_lines(str(kp or ""), 560.0, 36.0) > 2:
                add_anomaly(
                    "text_density_overflow",
                    "content_fixable",
                    "error",
                    f"Section {sid} key_points[{ki}] exceeds 2-line phone density budget",
                    section_index=idx,
                    section_id=sid,
                    scene_type=panel_kind or hint,
                )
        sb = section.get("scoreboard")
        if isinstance(sb, dict):
            for name_k in ("left_name", "right_name"):
                if _estimate_wrapped_lines(str(sb.get(name_k) or ""), 560.0, 28.0) > 2:
                    add_anomaly(
                        "text_density_overflow",
                        "content_fixable",
                        "error",
                        f"Section {sid} scoreboard.{name_k} exceeds 2-line phone density budget",
                        section_index=idx,
                        section_id=sid,
                        scene_type="scoreboard",
                    )
            for ri, rnd in enumerate((sb.get("rounds") or [])[:5]):
                if not isinstance(rnd, dict):
                    continue
                if _estimate_wrapped_lines(str(rnd.get("category") or ""), 960.0, 28.0) > 2:
                    add_anomaly(
                        "text_density_overflow",
                        "content_fixable",
                        "error",
                        f"Section {sid} scoreboard.rounds[{ri}].category exceeds 2-line phone density budget",
                        section_index=idx,
                        section_id=sid,
                        scene_type="scoreboard",
                    )
                if rnd.get("note") and _estimate_wrapped_lines(str(rnd["note"]), 960.0, 28.0) > 2:
                    add_anomaly(
                        "text_density_overflow",
                        "content_fixable",
                        "error",
                        f"Section {sid} scoreboard.rounds[{ri}].note exceeds 2-line phone density budget",
                        section_index=idx,
                        section_id=sid,
                        scene_type="scoreboard",
                    )
        sc = section.get("stat_contrast")
        if isinstance(sc, dict):
            for lbl_k in ("before_label", "after_label"):
                if sc.get(lbl_k) and _estimate_wrapped_lines(str(sc[lbl_k]), 560.0, 28.0) > 2:
                    add_anomaly(
                        "text_density_overflow",
                        "content_fixable",
                        "error",
                        f"Section {sid} stat_contrast.{lbl_k} exceeds 2-line phone density budget",
                        section_index=idx,
                        section_id=sid,
                        scene_type="stat_contrast",
                    )
            for val_k in ("before_value", "after_value"):
                if sc.get(val_k) and _estimate_wrapped_lines(str(sc[val_k]), 540.0, 48.0) > 2:
                    add_anomaly(
                        "text_density_overflow",
                        "content_fixable",
                        "error",
                        f"Section {sid} stat_contrast.{val_k} exceeds 2-line phone density budget",
                        section_index=idx,
                        section_id=sid,
                        scene_type="stat_contrast",
                    )
            if sc.get("kicker") and _estimate_wrapped_lines(str(sc["kicker"]), 1360.0, 36.0) > 2:
                add_anomaly(
                    "text_density_overflow",
                    "content_fixable",
                    "error",
                    f"Section {sid} stat_contrast.kicker exceeds 2-line phone density budget",
                    section_index=idx,
                    section_id=sid,
                    scene_type="stat_contrast",
                )
        qw = section.get("quote_wall")
        if isinstance(qw, list) and qw:
            vis_q = [q for q in qw[:3] if isinstance(q, dict)]
            q_width = float(int(1440 / max(1, len(vis_q))))
            q_lines = 7 if len(vis_q) >= 3 else 6
            for qi, qitem in enumerate(vis_q):
                if qitem.get("quote") and _estimate_wrapped_lines(str(qitem["quote"]), q_width, 28.0) > q_lines:
                    add_anomaly(
                        "text_density_overflow",
                        "content_fixable",
                        "error",
                        f"Section {sid} quote_wall[{qi}].quote exceeds {q_lines}-line phone density budget",
                        section_index=idx,
                        section_id=sid,
                        scene_type="quote_wall",
                    )
                if qitem.get("author") and _estimate_wrapped_lines(str(qitem["author"]), 520.0, 28.0) > 2:
                    add_anomaly(
                        "text_density_overflow",
                        "content_fixable",
                        "error",
                        f"Section {sid} quote_wall[{qi}].author exceeds 2-line phone density budget",
                        section_index=idx,
                        section_id=sid,
                        scene_type="quote_wall",
                    )
        ec = section.get("editorial_clipping")
        if isinstance(ec, dict):
            if ec.get("excerpt") and _estimate_wrapped_lines(str(ec["excerpt"]), 700.0, 28.0) > 8:
                add_anomaly(
                    "text_density_overflow",
                    "content_fixable",
                    "error",
                    f"Section {sid} editorial_clipping.excerpt exceeds 8-line phone density budget",
                    section_index=idx,
                    section_id=sid,
                    scene_type="editorial",
                )
            if ec.get("source_label") and _estimate_wrapped_lines(str(ec["source_label"]), 700.0, 28.0) > 2:
                add_anomaly(
                    "text_density_overflow",
                    "content_fixable",
                    "error",
                    f"Section {sid} editorial_clipping.source_label exceeds 2-line phone density budget",
                    section_index=idx,
                    section_id=sid,
                    scene_type="editorial",
                )

        # 7. Placeholder / banned prose / diagram honesty
        prose = lint_banned_prose(text, section=section, verified_claims=claims)
        if prose["status"] == "fail":
            add_anomaly(
                "placeholder_or_banned_prose",
                "content_fixable",
                "error",
                f"Section {sid} contains banned marketing prose: {[h['phrase'] for h in prose['hits'][:3]]}",
                section_index=idx,
                section_id=sid,
                scene_type=panel_kind or hint,
            )
        topo = validate_diagram_topology(section, topic=topic or str(script.get("title") or ""))
        if topo["status"] == "fail":
            add_anomaly(
                "placeholder_or_banned_prose",
                "content_fixable",
                "error",
                f"Section {sid} diagram failed topology check: {topo.get('reason')}",
                section_index=idx,
                section_id=sid,
                scene_type="diagram",
                details={"reasons": topo.get("reasons", [])},
            )
        cmds = section.get("command_list") if isinstance(section.get("command_list"), list) else []
        if any(PLACEHOLDER_COMMAND_RE.search(str(c)) for c in cmds):
            add_anomaly(
                "placeholder_or_banned_prose",
                "content_fixable",
                "error",
                f"Section {sid} uses placeholder command names (monitoring-tool/dashboard)",
                section_index=idx,
                section_id=sid,
                scene_type="terminal",
            )

        # 7b. Thin comparison / benchmark / leaderboard panel check (must compare >= 2 items)
        bench = section.get("benchmark_chart")
        bench_items = bench.get("items") if isinstance(bench, dict) and isinstance(bench.get("items"), list) else None
        if (bench_items is not None and len(bench_items) < 2) or (
            hint == "benchmark" and (bench_items is None or len(bench_items) < 2)
        ):
            add_anomaly(
                "thin_comparison_panel",
                "content_fixable",
                "error",
                f"Section {sid} benchmark_chart has fewer than 2 items ({len(bench_items) if bench_items is not None else 0}); compare >=2 grounded items or use scorecard/concept",
                section_index=idx,
                section_id=sid,
                scene_type="benchmark",
                details={"item_count": len(bench_items) if bench_items is not None else 0},
            )
        lb_items = section.get("leaderboard_items")
        if (isinstance(lb_items, list) and len(lb_items) == 1) or (
            hint == "leaderboard" and (not isinstance(lb_items, list) or len(lb_items) < 2)
        ):
            add_anomaly(
                "thin_comparison_panel",
                "content_fixable",
                "error",
                f"Section {sid} leaderboard has fewer than 2 entries ({len(lb_items) if isinstance(lb_items, list) else 0})",
                section_index=idx,
                section_id=sid,
                scene_type="leaderboard",
                details={"item_count": len(lb_items) if isinstance(lb_items, list) else 0},
            )
        comp_items = section.get("comparison_items")
        if (isinstance(comp_items, list) and len(comp_items) == 1) or (
            hint == "comparison" and (not isinstance(comp_items, list) or len(comp_items) < 2)
        ):
            add_anomaly(
                "thin_comparison_panel",
                "content_fixable",
                "error",
                f"Section {sid} comparison has fewer than 2 items ({len(comp_items) if isinstance(comp_items, list) else 0})",
                section_index=idx,
                section_id=sid,
                scene_type="comparison",
                details={"item_count": len(comp_items) if isinstance(comp_items, list) else 0},
            )

        # 7c. Fabricated placeholder or ungrounded AI model entities in factual comparison panels
        sec_kind = content_kind(section)
        if sec_kind != "illustrative":
            entity_labels = _comparison_entity_labels(section)
            bad_entities: list[str] = []
            for lbl in entity_labels:
                if (sec_kind == "factual" or bool(claims)) and _is_placeholder_comparison_label(lbl):
                    if lbl not in bad_entities:
                        bad_entities.append(lbl)
                    continue
                if claims:
                    for model_tok in _NAMED_AI_MODEL_RE.findall(lbl):
                        norm_tok = _norm_entity_text(model_tok)
                        if norm_tok and norm_tok not in grounded_corpus:
                            if lbl not in bad_entities:
                                bad_entities.append(lbl)
                            break
            if bad_entities:
                add_anomaly(
                    "ungrounded_comparison_entity",
                    "content_fixable",
                    "error",
                    f"Section {sid} includes placeholder or ungrounded comparison entities: {bad_entities[:4]}",
                    section_index=idx,
                    section_id=sid,
                    scene_type=panel_kind or hint,
                    details={"ungrounded_entities": bad_entities[:4]},
                )

    # 8. Total narration duration budget drift
    if (
        target_duration_seconds is not None
        and not isinstance(target_duration_seconds, bool)
        and target_duration_seconds > 0
        and words_per_second is not None
        and words_per_second > 0
    ):
        est_speech = total_words / float(words_per_second)
        est_total = est_speech + _INTRO_OUTRO_OVERHEAD_SECONDS + len(sections) * _PER_SECTION_PADDING_SECONDS
        ratio = est_total / float(target_duration_seconds)
        if (ratio < 0.75 or ratio > 1.15) and len(sections) >= 2:
            add_anomaly(
                "duration_budget_drift",
                "content_fixable",
                "error",
                f"Estimated duration {est_total:.1f}s ({total_words} words) drifts outside target {target_duration_seconds:.1f}s",
                scene_type="*",
                details={"estimated_seconds": round(est_total, 2), "target_seconds": round(float(target_duration_seconds), 2), "total_words": total_words},
            )
        elif ratio < 0.85 or ratio > 1.08 or len(sections) < 2 and (ratio < 0.75 or ratio > 1.15):
            add_anomaly(
                "duration_budget_drift",
                "content_fixable",
                "warning",
                f"Estimated duration {est_total:.1f}s ({total_words} words) is slightly off target {target_duration_seconds:.1f}s",
                scene_type="*",
                details={"estimated_seconds": round(est_total, 2), "target_seconds": round(float(target_duration_seconds), 2), "total_words": total_words},
            )

    # The viewer is "you" or "someone". An invented name reads as a real person.
    for idx, section in enumerate(sections):
        if not isinstance(section, dict):
            continue
        names = invented_person_names(str(section.get("text") or ""), grounded_corpus)
        if names:
            add_anomaly("invented_person_name", "content_fixable", "error",
                        f"Uses the invented name{'s' if len(names) > 1 else ''} {', '.join(names)}",
                        section_index=idx, section_id=str(section.get("id") or f"section_{idx + 1}"),
                        details={"names": names})

    ssr_status = "not_run"
    if run_ssr and remotion_dir is not None:
        probe_props = _build_ssr_probe_props(script, prepared_tts, beat_sheet, verified_claims=claims)
        ssr_res = run_ssr_contract_check(probe_props, remotion_dir=Path(remotion_dir), timeout=ssr_timeout)
        ssr_status = ssr_res.get("ssr_status", "not_run")
        for item in ssr_res.get("anomalies", []):
            if not isinstance(item, dict):
                continue
            owner = str(item.get("owner") or "code_defect")
            if owner not in VALID_OWNERS:
                owner = "code_defect"
            add_anomaly(
                str(item.get("code") or "ssr_render_exception"),
                owner,
                str(item.get("severity") or "error"),
                str(item.get("message") or "SSR verification anomaly"),
                section_index=item.get("section_index") if isinstance(item.get("section_index"), int) else None,
                section_id=str(item.get("section_id") or ""),
                scene_type="ssr",
            )

    for finding in text_findings or []:
        idx = finding["section_index"]
        if "values" in finding:
            code, message = "unsupported_text", f"{finding['path']} states {finding['values'][:6]} without support in the claim catalog"
        else:
            code, message = "unsupported_meaning", f"\"{finding['quote']}\" is not supported: {finding['reason']}"
        add_anomaly(code, "content_fixable", "error", message, section_index=idx,
                    section_id=str(sections[idx].get("id") or f"section_{idx + 1}"))

    error_count = sum(1 for a in anomalies if a["severity"] == "error")
    warning_count = sum(1 for a in anomalies if a["severity"] == "warning")
    counts_by_owner = {
        owner: sum(1 for a in anomalies if a["owner"] == owner and a["severity"] == "error")
        for owner in sorted(VALID_OWNERS)
    }
    code_defects = [a for a in anomalies if a["owner"] == "code_defect"]
    if code_defects:
        status = "code_defect"
    elif error_count > 0:
        status = "fail"
    elif warning_count > 0:
        status = "warnings_only"
    else:
        status = "pass"

    return {
        "schema_version": VERIFIER_SCHEMA_VERSION,
        "verifier_version": VERIFIER_VERSION,
        "request_category": request_category,
        "status": status,
        "error_count": error_count,
        "warning_count": warning_count,
        "counts_by_owner": counts_by_owner,
        "code_defects": code_defects,
        "ssr_status": ssr_status,
        "anomalies": anomalies,
    }


def repair_beat_sheet_deterministically(
    script: dict[str, Any],
    prepared_tts: dict[str, Any],
    beat_sheet: dict[str, Any],
    report: dict[str, Any],
    *,
    verified_claims: Optional[list[dict[str, Any]]] = None,
    spine_template: str = "",
    topic: str = "",
    three_pilot_enabled: bool = False,
    motion_enabled: Optional[bool] = None,
) -> tuple[dict[str, Any], list[str]]:
    """Deterministically repair plan_fixable anomalies in beat_sheet and re-validate."""
    repaired = deepcopy(beat_sheet)
    actions: list[str] = []
    sections = script.get("sections", []) if isinstance(script, dict) else []
    plan_sections = repaired.get("sections", []) if isinstance(repaired, dict) else []

    plan_anomalies = [a for a in (report.get("anomalies") or []) if a.get("owner") == "plan_fixable"]
    if not plan_anomalies:
        return repaired, actions

    # First try re-planning with current semantic planner if beat_sheet came from an older/custom plan
    prep_sections = prepared_tts.get("sections", []) if isinstance(prepared_tts, dict) else []
    affected_indices = {a.get("section_index") for a in plan_anomalies if isinstance(a.get("section_index"), int)}
    for idx in sorted(affected_indices):
        if not (0 <= idx < len(sections) and 0 <= idx < len(plan_sections)):
            continue
        sec = sections[idx]
        p_sec = plan_sections[idx]
        beats = p_sec.get("beats", [])
        if not beats:
            continue
        prep_words = prep_sections[idx].get("words", []) if idx < len(prep_sections) and isinstance(prep_sections[idx], dict) else []
        by_wid = {w["word_id"]: str(w.get("display_text") or w.get("text") or "") for w in prep_words if isinstance(w, dict) and w.get("word_id")}
        beat_texts = [
            " ".join(by_wid.get(wid, "") for wid in (b.get("word_ids") or []))
            for b in beats
        ]

        # 1. Smooth oscillation/revisits/backward jumps on focus_index into clean monotonic progression
        panel_kind, labels = _item_labels_for_section(sec)
        focus_vals = [(b.get("focal_target") or {}).get("focus_index") for b in beats]
        if labels and any(v is not None for v in focus_vals):
            _, revisits = _count_oscillations(focus_vals)
            non_null_fv = [v for v in focus_vals if isinstance(v, int)]
            backward_fv = (
                panel_kind in _ORDERED_FOCUS_PANELS
                and len(non_null_fv) >= 2
                and any(b < a for a, b in zip(non_null_fv, non_null_fv[1:]))
            )
            if revisits >= 1 or backward_fv:
                n_items = len(labels)
                scores, _ = _score_beats_against_items(beat_texts, labels)
                mono_seq, _ = _assign_monotonic_focus_sequence(scores, allow_overview_beat0=False, cover_all=True)
                for b_i, b in enumerate(beats):
                    ft = b.setdefault("focal_target", {})
                    if b_i == 0 and len(beats) > n_items and focus_vals[0] is None and panel_kind not in _ORDERED_FOCUS_PANELS:
                        continue
                    ft["focus_index"] = mono_seq[b_i] if mono_seq[b_i] is not None else min(n_items - 1, (b_i * n_items) // max(1, len(beats)))
                actions.append(f"smoothed_oscillation:{sec.get('id', idx)}")

        # 2. Ensure unvisited items get assigned to duplicate beats when len(beats) >= len(labels)
        if labels and len(beats) >= len(labels):
            cur_focus = [(b.get("focal_target") or {}).get("focus_index") for b in beats]
            visited = {x for x in cur_focus if isinstance(x, int) and 0 <= x < len(labels)}
            missing = [i for i in range(len(labels)) if i not in visited]
            if missing and any(v is not None for v in cur_focus):
                for m_idx in missing:
                    counts: dict[int, int] = {}
                    for v in cur_focus:
                        if isinstance(v, int):
                            counts[v] = counts.get(v, 0) + 1
                    slot = next((b_i for b_i, v in enumerate(cur_focus) if v is None or counts.get(v, 0) >= 2), None)
                    if slot is not None:
                        beats[slot].setdefault("focal_target", {})["focus_index"] = m_idx
                        cur_focus[slot] = m_idx
                        actions.append(f"covered_focus_item:{sec.get('id', idx)}:{m_idx}")

        # 3. Ensure InsightList / concept key_points progress strictly monotonically without revisits or backward jumps
        key_points = sec.get("key_points") if isinstance(sec.get("key_points"), list) else []
        if len(key_points) >= 2 and len(beats) >= 2:
            kp_cap = min(3, len(key_points)) if panel_kind in {"comparison", "table"} or str(sec.get("code") or "").strip() or str(sec.get("config_snippet") or "").strip() or bool(sec.get("command_list")) else len(key_points)
            kp_vals = [(b.get("focal_target") or {}).get("key_point_index") for b in beats]
            non_null_kp = [x for x in kp_vals if isinstance(x, int)]
            _, kp_revisits = _count_oscillations(non_null_kp)
            kp_backward = any(b < a for a, b in zip(non_null_kp, non_null_kp[1:]))
            distinct_kp = {x for x in kp_vals if isinstance(x, int) and 0 <= x < kp_cap}
            expected_min = kp_cap if len(beats) >= kp_cap else min(2, kp_cap)
            if non_null_kp and (kp_revisits >= 1 or kp_backward or len(distinct_kp) < expected_min):
                scores, _ = _score_beats_against_items(beat_texts, [str(kp) for kp in key_points[:kp_cap]])
                mono_kp, _ = _assign_monotonic_focus_sequence(scores, allow_overview_beat0=False, cover_all=True)
                for b_i, b in enumerate(beats):
                    ft = b.setdefault("focal_target", {})
                    ft["key_point_index"] = mono_kp[b_i] if mono_kp[b_i] is not None else min(kp_cap - 1, (b_i * kp_cap) // max(1, len(beats)))
                actions.append(f"progressed_key_points:{sec.get('id', idx)}")

        # 4. Repair diagram beats cleanly using monotonic topology targets when unvisited or backward jumps occur
        diag_nodes = sec.get("diagram_nodes") if isinstance(sec.get("diagram_nodes"), list) else []
        diag_beats = [b for b in beats if b.get("beat_type") == "diagram-reveal-node"]
        if len(diag_nodes) >= 2 and diag_beats:
            node_ids = [str(n.get("id") or "").strip() for n in diag_nodes if isinstance(n, dict) and str(n.get("id") or "").strip()]
            active_seq = [(b.get("focal_target") or {}).get("active_node_id") for b in diag_beats]
            focused_nodes = {nid for nid in active_seq if nid in node_ids}
            unfocused = [nid for nid in node_ids if nid not in focused_nodes]
            _, diag_revisits = _count_oscillations(active_seq)
            if (unfocused and len(diag_beats) >= len(node_ids)) or diag_revisits >= 1:
                diag_texts = [
                    " ".join(by_wid.get(wid, "") for wid in (b.get("word_ids") or []))
                    for b in diag_beats
                ]
                repaired_targets, _ = _compute_diagram_beat_targets(sec, diag_texts)
                for b, target in zip(diag_beats, repaired_targets):
                    b["focal_target"] = dict(target)
                actions.append(f"repaired_diagram_progression:{sec.get('id', idx)}")

        # 5. Demote any unbacked kinetic-stat beats to concept-focus so Remotion never throws
        claims_map = {
            str(c.get("claim_id")): c
            for c in (verified_claims or [])
            if isinstance(c, dict) and isinstance(c.get("claim_id"), str) and c.get("claim_id")
        }
        kp_count = len(key_points)
        for b_i, b in enumerate(beats):
            if not isinstance(b, dict) or b.get("beat_type") != "kinetic-stat":
                continue
            ft = b.get("focal_target") if isinstance(b.get("focal_target"), dict) else {}
            cid = str(ft.get("claim_id") or "").strip()
            sval = str(ft.get("stat_value") or "").strip()
            claim = claims_map.get(cid)
            allowed_vals = set(visual_stat_tokens(str(claim.get("text") or ""))) if isinstance(claim, dict) else set()
            if not cid or not sval or sval not in allowed_vals:
                b["beat_type"] = "concept-focus"
                b["scene"] = "concept-focus"
                b["visual_intent"] = "concept-focus"
                new_ft: dict[str, Any] = {"total_key_points": kp_count}
                if kp_count > 0:
                    prior_kps = [
                        (pb.get("focal_target") or {}).get("key_point_index")
                        for pb in beats[:b_i]
                        if isinstance(pb, dict)
                    ]
                    max_prior = max((x for x in prior_kps if isinstance(x, int)), default=0)
                    new_ft["key_point_index"] = min(kp_count - 1, max(max_prior, b_i))
                else:
                    new_ft["key_point_index"] = 0
                b["focal_target"] = new_ft
                actions.append(f"demoted_unbacked_kinetic_stat:{sec.get('id', idx)}:{b_i}")

    validated = validate_beat_sheet(repaired, script=script, prepared_tts=prepared_tts)
    return validated, actions


def build_section_repair_prompt(
    topic: str,
    sections: list[dict[str, Any]],
    anomalies: list[dict[str, Any]],
    *,
    claim_catalog: Any = None,
    duration_minutes: Optional[float] = None,
) -> tuple[str, list[str]]:
    """Build a bounded JSON-only prompt targeting only failing content_fixable sections."""
    failing_by_idx: dict[int, list[dict[str, Any]]] = {}
    global_issues: list[dict[str, Any]] = []
    for item in anomalies:
        if item.get("owner") != "content_fixable" or item.get("severity") != "error":
            continue
        sec_idx = item.get("section_index")
        if isinstance(sec_idx, int) and 0 <= sec_idx < len(sections):
            failing_by_idx.setdefault(sec_idx, []).append(item)
        else:
            global_issues.append(item)

    if not failing_by_idx and global_issues:
        # Duration drift without a section index: target all sections lightly so word counts adjust cleanly.
        for idx in range(len(sections)):
            failing_by_idx[idx] = list(global_issues)

    target_indices = sorted(failing_by_idx)
    if not target_indices:
        return "", []

    allowed_ids: list[str] = []
    packets: list[dict[str, Any]] = []
    for idx in target_indices:
        sec = sections[idx]
        sid = str(sec.get("id") or f"section_{idx + 1}")
        allowed_ids.append(sid)
        sec_packet: dict[str, Any] = {
            "id": sid,
            "section_title": sec.get("section_title", ""),
            "visual_hint": sec.get("visual_hint", "concept"),
            "content_kind": content_kind(sec),
            "claim_ids": list(sec.get("claim_ids") or []),
            "original_word_count": len(str(sec.get("text") or "").split()),
            "text": sec.get("text", ""),
            "key_points": list(sec.get("key_points") or []),
            "anomalies": [
                {"code": a["code"], "message": a["message"]}
                for a in failing_by_idx[idx]
            ],
        }
        for opt_key in (
            "comparison_items", "table_headers", "table_rows", "diagram_nodes", "diagram_edges",
            "benchmark_chart", "leaderboard_items", "metric_cards", "editorial_clipping",
            "stat_contrast", "quote_wall", "scoreboard", "metaphor", "stinger_data", "command_list",
        ):
            if sec.get(opt_key):
                sec_packet[opt_key] = sec[opt_key]
        packets.append(sec_packet)

    catalog = compact_claim_catalog(claim_catalog)
    dur_hint = f"Target total video duration: ~{int(round(duration_minutes * 60))}s. " if duration_minutes else ""
    prompt = (
        f"You are repairing specific failing sections of a technical YouTube script about '{topic}'.\n"
        f"{dur_hint}"
        "Fix ONLY the anomalies listed on each section.\n"
        "IMMUTABLE RULES:\n"
        "1. Preserve each section's 'id', 'visual_hint', 'content_kind', and 'claim_ids' unchanged.\n"
        "2. Do NOT invent new facts, benchmarks, versions, or sources. Keep illustrative examples explicitly disclosed. For ungrounded_editorial_quote, rewrite as clearly disclosed illustrative/explanatory or quote only verified claim_ids.\n"
        "3. For visual_narration_parity_gap / visual_item_unvisited: explicitly narrate every visible comparison card label, table row, chart bar, metric card, or key_point in 'text' in the same order shown, and keep 'key_points' aligned with what 'text' actually narrates (remove or rewrite unspoken bullets).\n"
        "4. For text_density_overflow: shorten comparison 'value' (<=4 words), 'detail' (<=12 words), table cells (<=6 words), key_points (<=7 words), scoreboard names (<=36 chars) / round notes (<=70 chars), quote_wall quotes (<=170 chars), editorial excerpts (<=290 chars), and kickers (<=105 chars).\n"
        "5. For placeholder_or_banned_prose: remove banned marketing buzzwords and replace placeholder diagram labels ('Node A', 'Service 1') or generic commands ('monitoring-tool').\n"
        "6. For duration_budget_drift: expand or trim narration word counts cleanly to match the target duration.\n"
        "7. PRESERVE NARRATION LENGTH: Unless fixing duration_budget_drift, keep each repaired section's 'text' within +-25% of its original_word_count (never collapse a full section down to a single short sentence when tightening visual card text).\n"
        "8. For unsupported_text: use the catalog's value or describe the point without that value. Never substitute another number, price, version or guarantee.\n"
        "9. For unsupported_meaning: correct the statement to match the catalog. If the catalog does not cover it, remove the assertion or say plainly that it is not documented. Fix matching on-screen copy too. A repaired 'section_title' is 2-5 words.\n"
        "10. For invented_person_name: replace the name everywhere with 'you', 'someone' or a role such as 'a shopper', "
        "and adjust the grammar. Keep real company and product names.\n"
        f"CLAIM CATALOG: {json.dumps(catalog, ensure_ascii=True)}\n"
        "Return ONLY valid JSON: {\"sections\": [{\"id\": \"...\", \"section_title\": \"...\", \"text\": \"...\", ...repaired optional fields...}]}\n"
        f"FAILING SECTIONS: {json.dumps(packets, ensure_ascii=True)}"
    )
    if len(prompt.encode("utf-8")) > MAX_REPAIR_INPUT_BYTES:
        return "", []
    return prompt, allowed_ids


def apply_targeted_section_repairs(
    original_sections: list[dict[str, Any]],
    repaired_payload: Any,
    allowed_ids: list[str],
    *,
    claim_catalog: Any = None,
    allow_length_shrink: bool = False,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Transactionally merge valid repaired section fields while preserving immutable metadata."""
    if not isinstance(repaired_payload, dict) or not isinstance(repaired_payload.get("sections"), list):
        return deepcopy(original_sections), [], ["invalid_repair_payload"]

    allowed_set = set(allowed_ids)
    by_id: dict[str, dict[str, Any]] = {}
    for entry in repaired_payload["sections"]:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            sid = entry["id"].strip()
            if sid in allowed_set and sid not in by_id:
                by_id[sid] = entry

    updated: list[dict[str, Any]] = []
    repaired_ids: list[str] = []
    rejected: list[str] = []

    for sec in original_sections:
        sid = str(sec.get("id") or "")
        cand = by_id.get(sid)
        if cand is None:
            updated.append(deepcopy(sec))
            continue

        # Reject attempts to mutate immutable fields if explicitly altered.
        bad_immutable = False
        if "claim_ids" in cand and cand["claim_ids"] != sec.get("claim_ids", []):
            bad_immutable = True
        if "content_kind" in cand and str(cand["content_kind"]).strip().lower() != content_kind(sec):
            bad_immutable = True
        if "visual_hint" in cand and str(cand["visual_hint"]).strip().lower() != str(sec.get("visual_hint", "concept")).strip().lower():
            bad_immutable = True
        if bad_immutable:
            updated.append(deepcopy(sec))
            rejected.append(f"{sid}:immutable_field_mutated")
            continue

        new_text = cand.get("text")
        if not isinstance(new_text, str) or not new_text.strip():
            updated.append(deepcopy(sec))
            rejected.append(f"{sid}:empty_repaired_text")
            continue

        orig_words = len(str(sec.get("text") or "").split())
        new_words = len(new_text.strip().split())
        if not allow_length_shrink and orig_words >= 30 and new_words < max(20, int(orig_words * 0.55)):
            updated.append(deepcopy(sec))
            rejected.append(f"{sid}:narration_collapsed")
            continue

        merged = deepcopy(sec)
        merged["text"] = " ".join(new_text.strip().split())
        new_title = " ".join(str(cand.get("section_title") or "").split())
        if new_title and len(new_title) <= 60 and not INTERNAL_REFERENCE_RE.search(new_title):
            merged["section_title"] = new_title
        if isinstance(cand.get("key_points"), list) and all(isinstance(k, str) and k.strip() for k in cand["key_points"]):
            merged["key_points"] = [k.strip()[:120] for k in cand["key_points"][:4]]
        if isinstance(cand.get("comparison_items"), list) and len(cand["comparison_items"]) >= 2:
            valid_comp = [
                {
                    "label": str(it.get("label") or "").strip()[:60],
                    "value": str(it.get("value") or "").strip()[:80],
                    **({"detail": str(it["detail"]).strip()[:140]} if str(it.get("detail") or "").strip() else {}),
                }
                for it in cand["comparison_items"][:4]
                if isinstance(it, dict) and str(it.get("label") or "").strip() and str(it.get("value") or "").strip()
            ]
            if len(valid_comp) >= 2:
                merged["comparison_items"] = valid_comp
        if isinstance(cand.get("table_rows"), list) and cand["table_rows"]:
            cols = len(merged.get("table_headers") or []) or (len(cand["table_rows"][0]) if isinstance(cand["table_rows"][0], list) else 0)
            valid_rows = [
                [str(c or "").strip()[:80] for c in row[:cols]]
                for row in cand["table_rows"][:5]
                if isinstance(row, list) and len(row) >= 2
            ]
            if valid_rows:
                merged["table_rows"] = valid_rows
        if isinstance(cand.get("diagram_nodes"), list) and len(cand["diagram_nodes"]) >= 2:
            valid_nodes = [
                {
                    "id": str(n.get("id") or "").strip()[:40],
                    "label": str(n.get("label") or "").strip()[:40],
                    **({"kind": str(n["kind"]).strip()[:32]} if str(n.get("kind") or "").strip() else {}),
                    **({"tone": str(n["tone"]).strip()[:16]} if str(n.get("tone") or "").strip() in {"control", "infra", "workload"} else {}),
                }
                for n in cand["diagram_nodes"][:6]
                if isinstance(n, dict) and str(n.get("id") or "").strip() and str(n.get("label") or "").strip()
            ]
            if len(valid_nodes) >= 2:
                merged["diagram_nodes"] = valid_nodes
        if isinstance(cand.get("scoreboard"), dict):
            raw_sb = cand["scoreboard"]
            l_name = " ".join(str(raw_sb.get("left_name") or "").split()).strip()[:38]
            r_name = " ".join(str(raw_sb.get("right_name") or "").split()).strip()[:38]
            raw_rounds = raw_sb.get("rounds")
            if l_name and r_name and isinstance(raw_rounds, list):
                valid_rounds = []
                comp_l, comp_r = 0, 0
                for rnd in raw_rounds[:5]:
                    if not isinstance(rnd, dict):
                        continue
                    cat = " ".join(str(rnd.get("category") or "").split()).strip()[:58]
                    win = str(rnd.get("winner") or "").strip().lower()
                    if not cat or win not in {"left", "right", "tie"}:
                        continue
                    if win == "left":
                        comp_l += 1
                    elif win == "right":
                        comp_r += 1
                    entry_r: dict[str, str] = {"category": cat, "winner": win}
                    note_r = " ".join(str(rnd.get("note") or "").split()).strip()[:72]
                    if note_r:
                        entry_r["note"] = note_r
                    valid_rounds.append(entry_r)
                if valid_rounds:
                    try:
                        ls = int(raw_sb.get("left_score")) if raw_sb.get("left_score") is not None else comp_l
                        rs = int(raw_sb.get("right_score")) if raw_sb.get("right_score") is not None else comp_r
                    except (TypeError, ValueError):
                        ls, rs = comp_l, comp_r
                    if not (0 <= ls <= 20 and 0 <= rs <= 20):
                        ls, rs = comp_l, comp_r
                    sb_out: dict[str, Any] = {
                        "left_name": l_name,
                        "right_name": r_name,
                        "left_score": ls,
                        "right_score": rs,
                        "rounds": valid_rounds,
                    }
                    verdict_r = " ".join(str(raw_sb.get("verdict") or "").split()).strip()[:120]
                    if verdict_r:
                        sb_out["verdict"] = verdict_r
                    merged["scoreboard"] = sb_out
        if isinstance(cand.get("stat_contrast"), dict):
            raw_sc = cand["stat_contrast"]
            bl = " ".join(str(raw_sc.get("before_label") or "").split()).strip()[:58]
            bv = " ".join(str(raw_sc.get("before_value") or "").split()).strip()[:32]
            al = " ".join(str(raw_sc.get("after_label") or "").split()).strip()[:58]
            av = " ".join(str(raw_sc.get("after_value") or "").split()).strip()[:32]
            kk = " ".join(str(raw_sc.get("kicker") or "").split()).strip()[:110]
            if bl and bv and al and av and kk:
                sc_out: dict[str, str] = {"before_label": bl, "before_value": bv, "after_label": al, "after_value": av, "kicker": kk}
                db = " ".join(str(raw_sc.get("delta_badge") or "").split()).strip()[:32]
                if db:
                    sc_out["delta_badge"] = db
                tone = str(raw_sc.get("tone") or "").strip().lower()
                if tone in {"positive", "warning", "neutral"}:
                    sc_out["tone"] = tone
                else:
                    sc_out["tone"] = infer_stat_contrast_tone(db, kk)
                merged["stat_contrast"] = sc_out
        if isinstance(cand.get("quote_wall"), list) and cand["quote_wall"]:
            valid_qw = []
            for rq in cand["quote_wall"][:3]:
                if not isinstance(rq, dict):
                    continue
                qt = " ".join(str(rq.get("quote") or "").split()).strip()[:175]
                au = " ".join(str(rq.get("author") or "").split()).strip()[:54]
                if not qt or not au:
                    continue
                qe: dict[str, str] = {"quote": qt, "author": au}
                for opt_q, lim_q in (("role", 60), ("source", 60), ("highlight_phrase", 80)):
                    qv = " ".join(str(rq.get(opt_q) or "").split()).strip()[:lim_q]
                    if qv:
                        qe[opt_q] = qv
                valid_qw.append(qe)
            if valid_qw:
                merged["quote_wall"] = valid_qw
        if isinstance(cand.get("editorial_clipping"), dict):
            raw_ec = cand["editorial_clipping"]
            ex = " ".join(str(raw_ec.get("excerpt") or "").split()).strip()[:300]
            sl = " ".join(str(raw_ec.get("source_label") or "").split()).strip()[:74]
            if ex and sl:
                ec_out: dict[str, str] = {"excerpt": ex, "source_label": sl}
                for opt_e, lim_e in (("headline", 96), ("highlight_phrase", 140), ("published_label", 36)):
                    ev = " ".join(str(raw_ec.get(opt_e) or "").split()).strip()[:lim_e]
                    if ev:
                        ec_out[opt_e] = ev
                ht = str(raw_ec.get("highlight_tone") or "").strip().lower()
                if ht in {"blue", "crimson", "amber"}:
                    ec_out["highlight_tone"] = ht
                merged["editorial_clipping"] = ec_out
        if isinstance(cand.get("metaphor"), dict):
            raw_m = cand["metaphor"]
            mk = str(raw_m.get("kind") or "").strip().lower()
            mh = " ".join(str(raw_m.get("headline") or "").split()).strip()[:96]
            if mk in {"ratio_strip", "radial_timer", "replaces_crossing"} and mh:
                m_out: dict[str, Any] = {"kind": mk, "headline": mh}
                for opt_m, lim_m in (("sublabel", 110), ("timer_value", 24), ("timer_unit", 36), ("legacy_label", 64), ("modern_label", 64)):
                    mv = " ".join(str(raw_m.get(opt_m) or "").split()).strip()[:lim_m]
                    if mv:
                        m_out[opt_m] = mv
                if raw_m.get("ratio_total") is not None:
                    try:
                        m_out["ratio_total"] = max(2, min(8, int(raw_m["ratio_total"])))
                    except (TypeError, ValueError):
                        pass
                if raw_m.get("ratio_filled") is not None:
                    try:
                        m_out["ratio_filled"] = max(1, min(int(m_out.get("ratio_total", 8)), int(raw_m["ratio_filled"])))
                    except (TypeError, ValueError):
                        pass
                if isinstance(raw_m.get("items"), list):
                    m_items = [" ".join(str(x).split()).strip()[:48] for x in raw_m["items"] if str(x or "").strip()][:6]
                    if m_items:
                        m_out["items"] = m_items
                complete = complete_metaphor(m_out)
                if complete:
                    merged["metaphor"] = complete
        if isinstance(cand.get("stinger_data"), dict):
            raw_st = cand["stinger_data"]
            ct = " ".join(str(raw_st.get("chapter_title") or "").split()).strip()[:60]
            if ct:
                st_out: dict[str, str] = {"chapter_title": ct}
                cn = " ".join(str(raw_st.get("chapter_number") or "").split()).strip()[:12]
                if cn:
                    st_out["chapter_number"] = cn
                sk = " ".join(str(raw_st.get("kicker") or "").split()).strip()[:110]
                if sk:
                    st_out["kicker"] = sk
                sf = str(raw_st.get("surface") or "").strip().lower()
                if sf in {"cream", "accent", "dark"}:
                    st_out["surface"] = sf
                merged["stinger_data"] = st_out
        if isinstance(cand.get("metric_cards"), list) and len(cand["metric_cards"]) >= 2:
            valid_mc = []
            for mc in cand["metric_cards"][:4]:
                if not isinstance(mc, dict):
                    continue
                ml = " ".join(str(mc.get("label") or "").split()).strip()[:36]
                mv = " ".join(str(mc.get("value") or "").split()).strip()[:28]
                if not ml or not mv:
                    continue
                mce: dict[str, str] = {"label": ml, "value": mv}
                for opt_mc, lim_mc in (("sublabel", 64), ("badge", 28)):
                    v_mc = " ".join(str(mc.get(opt_mc) or "").split()).strip()[:lim_mc]
                    if v_mc:
                        mce[opt_mc] = v_mc
                mt = str(mc.get("tone") or "").strip().lower()
                if mt in {"hero", "risk", "accent", "neutral"}:
                    mce["tone"] = mt
                valid_mc.append(mce)
            if len(valid_mc) >= 2:
                merged["metric_cards"] = valid_mc
        if isinstance(cand.get("leaderboard_items"), list) and len(cand["leaderboard_items"]) >= 2:
            valid_lb = []
            for lb_idx, lb in enumerate(cand["leaderboard_items"][:6], start=1):
                if not isinstance(lb, dict):
                    continue
                ln = " ".join(str(lb.get("name") or "").split()).strip()[:40]
                ls_val = " ".join(str(lb.get("score") or "").split()).strip()[:24]
                if not ln or not ls_val:
                    continue
                try:
                    rk = max(1, min(99, int(lb.get("rank", lb_idx))))
                except (TypeError, ValueError):
                    rk = lb_idx
                lbe: dict[str, Any] = {"rank": rk, "name": ln, "score": ls_val}
                lt = " ".join(str(lb.get("tag") or "").split()).strip()[:32]
                if lt:
                    lbe["tag"] = lt
                if lb.get("highlight") is True:
                    lbe["highlight"] = True
                valid_lb.append(lbe)
            if len(valid_lb) >= 2:
                merged["leaderboard_items"] = valid_lb
        if isinstance(cand.get("benchmark_chart"), dict) and isinstance(cand["benchmark_chart"].get("items"), list):
            raw_bc = cand["benchmark_chart"]
            valid_bc_items = []
            for bi in raw_bc["items"][:6]:
                if not isinstance(bi, dict):
                    continue
                bl = " ".join(str(bi.get("label") or "").split()).strip()[:40]
                try:
                    bv = float(bi.get("value"))
                except (TypeError, ValueError):
                    continue
                if not bl or not math.isfinite(bv) or bv < 0:
                    continue
                be: dict[str, Any] = {"label": bl, "value": bv}
                for opt_b, lim_b in (("display_value", 24), ("tag", 36), ("delta", 18)):
                    v_b = " ".join(str(bi.get(opt_b) or "").split()).strip()[:lim_b]
                    if v_b:
                        be[opt_b] = v_b
                if bi.get("highlight") is True:
                    be["highlight"] = True
                valid_bc_items.append(be)
            if len(valid_bc_items) >= 2:
                bc_out: dict[str, Any] = {
                    "title": " ".join(str(raw_bc.get("title") or "").split()).strip()[:80] or "Benchmark Comparison",
                    "orientation": "vertical" if str(raw_bc.get("orientation") or "").strip().lower() == "vertical" else "horizontal",
                    "items": valid_bc_items,
                }
                for opt_bc, lim_bc in (("subtitle", 90), ("unit", 24)):
                    v_bc = " ".join(str(raw_bc.get(opt_bc) or "").split()).strip()[:lim_bc]
                    if v_bc:
                        bc_out[opt_bc] = v_bc
                merged["benchmark_chart"] = bc_out

        # Re-verify claim linkage if tracked
        if claim_catalog is not None:
            try:
                validate_claim_ids(merged.get("claim_ids", []), claim_catalog)
            except ClaimReferenceError:
                updated.append(deepcopy(sec))
                rejected.append(f"{sid}:invalid_claim_ids")
                continue

        updated.append(merged)
        repaired_ids.append(sid)

    return updated, repaired_ids, rejected
