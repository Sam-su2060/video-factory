"""House style lint, diagram honesty checks, and token-range visual beat planning (stdlib only).

Exact source quotations and code/CLI identifiers are protected from banned-prose
flagging and automatic rewriting. Visual beats bind to stable 0-based token/word
index ranges in prepared_tts rather than ambiguous substring cues.
"""
from copy import deepcopy
import hashlib
import json
import math
import re
import statistics
from typing import Any, Optional
from urllib.parse import urlsplit

from ..claims import ClaimReferenceError, content_kind, validate_claim_ids
from ..providers.tts import (
    COMMAND_PRONUNCIATIONS,
    SpeechContractError,
    prepare_spoken_section,
    validate_prepared_spoken_section,
)
from .critic import EXAMPLE_CUE, SMALL_NUMBERS, numeric_tokens
from .speech_cues import spoken_label_ranges
from ..timing import FPS

BEATS_SCHEMA_VERSION = 1
BEATS_PLANNER_VERSION = "beats-v1"
BEATS_SYNC_MODE = "semantic-v1"
HOUSE_STYLE_VERSION = "house-style-v1"

MIN_BEAT_SECONDS = 3.0
MAX_BEAT_SECONDS = 8.0
MAX_BEAT_HOLD_SECONDS = MAX_BEAT_SECONDS
TARGET_BEAT_SECONDS = 5.0
MAX_MEDIAN_BEAT_SECONDS = 6.0
MAX_CODE_HOLD_SECONDS = 10.0
COLD_OPEN_MAX_SECONDS = 8.0
MAX_STINGER_SECONDS = 1.0
MAX_CAMERA_SCALE = 1.04

THREE_PILOT_SCENE = "motion-three-architecture"
MAX_AUTO_THREE_PILOT_SECONDS = 11.0
VALID_MOTION_SCENES = (
    "motion-request-flow",
    "motion-worker-scale",
    "motion-failure-recovery",
    THREE_PILOT_SCENE,
)

VALID_BEAT_TYPES = {
    "cold-open-hook",
    "evidence-shot",
    "editorial-split",
    "benchmark-bar",
    "leaderboard-row",
    "metric-card",
    "stat-contrast",
    "quote-wall",
    "scoreboard-round",
    "visual-metaphor",
    "chapter-stinger",
    "code-line-focus",
    "terminal-step",
    "diagram-reveal-node",
    "kinetic-stat",
    "quote-card",
    "compare-row",
    "concept-focus",
    *VALID_MOTION_SCENES,
}

NARRATIVE_SPINE_SPECS: dict[str, dict[str, Any]] = {
    "how_it_works": {
        "stages": ["problem_payoff_hook", "mechanism", "worked_example", "limits", "practical_takeaway"],
        "cold_open_style": "payoff_or_surprising_mechanism",
        "preferred_beats": ["cold-open-hook", "diagram-reveal-node", "code-line-focus", "kinetic-stat", "concept-focus"],
    },
    "walkthrough": {
        "stages": ["goal_and_prerequisites", "ordered_steps", "verification", "rollback", "takeaway"],
        "cold_open_style": "end_state_payoff_first",
        "preferred_beats": ["cold-open-hook", "terminal-step", "code-line-focus", "compare-row", "concept-focus"],
    },
    "comparison": {
        "stages": ["decision_hook", "evaluation_criteria", "supported_evidence", "trade_offs", "recommendation"],
        "cold_open_style": "decision_stakes_and_winner_preview",
        "preferred_beats": ["cold-open-hook", "compare-row", "kinetic-stat", "quote-card", "concept-focus"],
    },
    "release_explainer": {
        "stages": ["what_changed_hook", "before_and_after", "migration_steps", "limits", "next_action"],
        "cold_open_style": "concrete_release_change_in_8s",
        "preferred_beats": ["cold-open-hook", "evidence-shot", "compare-row", "code-line-focus", "concept-focus"],
    },
    "incident_analysis": {
        "stages": ["symptom_and_impact_hook", "evidence_timeline", "root_cause", "remediation", "prevention"],
        "cold_open_style": "failure_symptom_and_blast_radius",
        "preferred_beats": ["cold-open-hook", "evidence-shot", "kinetic-stat", "terminal-step", "quote-card"],
    },
}

# Banned marketing prose -> plain engineering replacements for bounded non-protected rewrites.
BANNED_PROSE_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("in today's fast-paced world", "in production systems"),
    ("fast-paced world", "production environment"),
    ("significantly reducing human error", "reducing manual steps"),
    ("accelerates the time-to-market", "shortens delivery cycles"),
    ("accelerate time-to-market", "shorten delivery cycles"),
    ("drive growth and innovation", "improve system reliability"),
    ("drive growth", "scale capacity"),
    ("drive innovation", "ship changes"),
    ("paradigm shift", "architectural change"),
    ("game-changer", "major change"),
    ("game-changing", "significant"),
    ("cutting-edge", "modern"),
    ("revolutionizes", "changes"),
    ("revolutionize", "change"),
    ("revolutionizing", "changing"),
    ("revolutionary", "new"),
    ("seamlessly", "directly"),
    ("seamless", "direct"),
    ("robustly", "reliably"),
    ("robust", "reliable"),
    ("leverages", "uses"),
    ("leveraging", "using"),
    ("leverage", "use"),
    ("empowers", "enables"),
    ("empowering", "enabling"),
    ("empower", "enable"),
    ("unlocks", "enables"),
    ("unlocking", "enabling"),
    ("unlock", "enable"),
    ("delves into", "examines"),
    ("delve into", "examine"),
    ("delving into", "examining"),
    ("delves", "examines"),
    ("delving", "examining"),
    ("delve", "examine"),
    ("synergistic", "combined"),
    ("synergy", "integration"),
)

BANNED_PROSE_RE = re.compile(
    r"\b(?:"
    + "|".join(re.escape(phrase) for phrase, _ in sorted(BANNED_PROSE_REPLACEMENTS, key=lambda item: -len(item[0])))
    + r")\b",
    re.IGNORECASE,
)

# Quoted spans and inline code backticks are protected from banned-prose rewriting.
QUOTED_OR_BACKTICK_SPAN_RE = re.compile(
    r"`[^`\n]+`"
    r'|"(?:[^"\\\n]|\\.)+"'
    r"|“[^”\n]+”"
    r"|(?<!\w)'(?:[^'\\\n]|\\.)+'(?!\w)"
)

# Code/CLI identifiers: --flag-names, /paths/to/files, snake_case, camelCase, ENV_VARS, pkg.method
CODE_IDENTIFIER_SPAN_RE = re.compile(
    r"(?<![\w-])(?:--[A-Za-z0-9][A-Za-z0-9_-]*|-[A-Za-z0-9])\b"
    r"|(?<![\w/])(?:/[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)+)"
    r"|\b(?:[A-Za-z0-9]+_[A-Za-z0-9_]+)\b"
    r"|\b(?:[a-z]+(?:[A-Z][a-z0-9]+)+)\b"
    r"|\b(?:[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+)\b"
    r"|\b(?:[A-Z]{2,}(?:_[A-Z0-9]+)+)\b"
    r"|\b(?:[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_.]*)\b"
)

PLACEHOLDER_DIAGRAM_LABEL_RE = re.compile(
    r"^(?:"
    r"(?:node|service|component|box|step|item|system|module|layer|element|stage|entity)\s*(?:[a-z]|\d+)"
    r"|placeholder|tbd|todo|n/a|unknown|monitoring\s+hub|hub|generic\s+\w+"
    r"|key\s+detail|practical\s+outcome"
    r")$",
    re.IGNORECASE,
)

NON_SYSTEM_DIAGRAM_TOPIC_RE = re.compile(
    r"\b(?:"
    r"learning\s+path|study\s+guide|career\s+roadmap|certification\s+prep"
    r"|reading\s+list|curriculum|course\s+syllabus|interview\s+tips"
    r")\b",
    re.IGNORECASE,
)

SUBSTANTIVE_MECHANISM_RE = re.compile(
    r"\b(?:"
    r"because|therefore|instead\s+of|trade-?off|versus|compared\s+to|unlike"
    r"|latency|throughput|timeout|memory|cpu|disk|quorum|replica|consensus"
    r"|retry|backoff|deadlock|race\s+condition|rollback|failover|idempoten\w*"
    r"|packet|socket|process|thread|container|pod|kernel|syscall|index|query"
    r"|header|payload|token|hash|signature|certificate|tls|dns|http|grpc"
    r")\b",
    re.IGNORECASE,
)


class BeatContractError(ValueError):
    """Raised when house-style, cold-open, or beat-sheet contracts are violated."""


def visual_stat_tokens(text: str) -> list[str]:
    """Only promote measured quantities or named counts. Keep the full numeric audit separate."""
    counts = set(re.findall(
        r"(?<![\w.\-‑])(\d+(?:,\d{3})*)\s+(?:users?|voices?|languages?|tokens?|requests?|"
        r"workers?|files?|devices?|models?|nodes?|cores?|samples?|tests?|tasks?|parameters?)\b",
        text, re.I,
    ))
    counts = {value.replace(",", "") for value in counts}
    return [value for value in numeric_tokens(text)
            if value in counts or (" " in value and not value.startswith("v") and value.count(".") < 2)]


def visual_claims_for_sections(verified_claims, sections):
    """Keep the complete ledger for review. Only expose relevant excerpts to the renderer."""
    linked = {cid for section in sections for cid in section.get("claim_ids") or []}
    result = []
    for claim in verified_claims:
        if claim["claim_id"] not in linked:
            continue
        numbers = set(numeric_tokens(claim["text"]))
        supports = [s for s in claim.get("supports", []) if set(numeric_tokens(s["excerpt"])) <= numbers]
        if supports:
            result.append({**claim, "supports": supports})
    return result


def cable_demo_frames(section, words):
    """Animate a network repair only when the take explicitly names all three states."""
    if (section.get("visual_hint") not in ("diagram", "workflow", "architecture")
            or not section.get("diagram_nodes") or not section.get("diagram_edges")
            or section.get("diagram_mode") == "static_asset" or section.get("motion_scene")):
        return None
    text = " ".join(w["text"].casefold() for w in words)
    if re.search(r"\?|\b(?:not|never|no|without|avoid|if|unless|might|could|won't|can't|don't)\b|n[’']t\b", text):
        return None
    phrases = {
        "loose": r"\bloose (?:wan |ethernet |network )(?:patch )?cable\b",
        "connect": r"\b(?:snap (?:it|the cable) back into place|plug (?:it|the cable) back in|reconnect the cable)\b",
        "green": r"\b(?:connection|status light|link light|indicator) turns (green)\b",
    }
    frames = {}
    for state, pattern in phrases.items():
        matches = list(re.finditer(pattern, text))
        if len(matches) != 1:
            return None
        match = matches[0]
        index = text.count(" ", 0, match.start(1 if state == "green" else 0))
        frames[state] = math.floor(words[index]["timeline_start_seconds"] * FPS + .5)
    if frames["loose"] + 10 <= frames["connect"] and frames["connect"] + 16 <= frames["green"]:
        return frames
    return None


def section_attribution(claim_ids, evidence, documents):
    """Choose a readable credit from the section's validated evidence only."""
    primary = {d.get("source_id") for d in documents or [] if isinstance(d, dict) and d.get("tier") == "primary"}
    linked = [row for row in evidence if row["claim_id"] in claim_ids]
    for row in sorted(linked, key=lambda r: (r["source_id"] not in primary, claim_ids.index(r["claim_id"]))):
        host = urlsplit(row["source_url"]).hostname
        if host:
            return host.removeprefix("www.")
    return None


def build_visual_evidence(verified_claims, documents):
    """Bound native cards to exact current excerpts; never a truth/rights badge."""
    by_id = {d["source_id"]: d for d in documents if isinstance(d, dict) and isinstance(d.get("source_id"), str)} if isinstance(documents, list) else {}
    rows = []
    for claim in verified_claims:
        for support in claim.get("supports", []):
            source = by_id.get(support.get("source_id"))
            if not source or not isinstance(source.get("text"), str):
                continue
            content_hash = hashlib.sha256(source["text"].encode()).hexdigest()
            start, end = support.get("start"), support.get("end")
            if (content_hash != source.get("content_sha256") or content_hash != support.get("content_sha256") or
                    type(start) is not int or type(end) is not int or not 0 <= start < end <= len(source["text"]) or
                    source["text"][start:end] != support.get("excerpt")):
                continue
            supported = set(numeric_tokens(support["excerpt"]))
            rows.append({"claim_id": claim["claim_id"], "source_id": support["source_id"],
                         "source_title": source.get("title") or "Source document", "source_url": source.get("final_url") or source["url"],
                         "content_sha256": content_hash, "excerpt": support["excerpt"],
                         "stat_values": [v for v in visual_stat_tokens(claim["text"]) if v in supported],
                         "rights_status": "review_required"})
    if len(rows) > 64:
        raise BeatContractError("visual_evidence_catalog_too_large")
    return rows


def validate_logo_badges(value):
    if value is None:
        return []
    keys = {"name", "asset_kind", "trademark_notice", "attribution"}
    if (not isinstance(value, list) or len(value) > 3 or any(not isinstance(item, dict) or set(item) != keys or
            item.get("asset_kind") != "text_badge" or any(not isinstance(item.get(key), str) or not item[key].strip() or len(item[key]) > 200
            for key in ("name", "trademark_notice", "attribution")) for item in value)):
        raise BeatContractError("invalid_logo_obligations")
    return deepcopy(value)


def _canonical_sha256(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _spans_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return max(a[0], b[0]) < min(a[1], b[1])


def collect_protected_spans(
    text: str,
    *,
    section: Optional[dict[str, Any]] = None,
    verified_claims: Optional[list[dict[str, Any]]] = None,
) -> list[dict[str, Any]]:
    """Identify character spans in `text` protected as exact source quotes or code identifiers."""
    if not isinstance(text, str) or not text:
        return []
    protected: list[dict[str, Any]] = []

    # 1. Explicit quoted text or inline backtick code spans
    for match in QUOTED_OR_BACKTICK_SPAN_RE.finditer(text):
        raw = match.group(0)
        reason = "code_identifier" if raw.startswith("`") else "exact_source_quotation"
        protected.append({"start": match.start(), "end": match.end(), "text": raw, "reason": reason})

    # 2. Structural code/CLI identifiers in prose (--robust-mode, robust_retry, /etc/robust)
    for match in CODE_IDENTIFIER_SPAN_RE.finditer(text):
        protected.append({
            "start": match.start(),
            "end": match.end(),
            "text": match.group(0),
            "reason": "code_identifier",
        })

    # 3. Identifiers present in section's literal code / config_snippet / command_list
    if isinstance(section, dict):
        code_blobs = []
        for field in ("code", "config_snippet"):
            val = section.get(field)
            if isinstance(val, str) and val.strip():
                code_blobs.append(val)
        cmd_list = section.get("command_list")
        if isinstance(cmd_list, list):
            code_blobs.extend(str(c) for c in cmd_list if isinstance(c, str) and c.strip())
        code_tokens = {
            tok
            for blob in code_blobs
            for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_-]{2,}", blob)
        }
        for tok in sorted(code_tokens, key=len, reverse=True):
            for match in re.finditer(rf"(?<![\w-]){re.escape(tok)}(?![\w-])", text):
                protected.append({
                    "start": match.start(),
                    "end": match.end(),
                    "text": match.group(0),
                    "reason": "code_identifier",
                })

    # 4. Exact substrings from verified source excerpts or claim texts
    if isinstance(verified_claims, list) and verified_claims:
        allowed_ids = set(section.get("claim_ids", [])) if isinstance(section, dict) and section.get("claim_ids") else None
        source_passages: list[str] = []
        for claim in verified_claims:
            if not isinstance(claim, dict):
                continue
            if allowed_ids is not None and claim.get("claim_id") not in allowed_ids:
                continue
            if isinstance(claim.get("text"), str) and claim["text"].strip():
                source_passages.append(claim["text"].strip())
            for sup in claim.get("supports", []) or []:
                if isinstance(sup, dict) and isinstance(sup.get("excerpt"), str) and sup["excerpt"].strip():
                    source_passages.append(sup["excerpt"].strip())

        lower_text = text.lower()
        for passage in source_passages:
            norm_passage = " ".join(passage.split())
            if len(norm_passage) < 8:
                continue
            idx = lower_text.find(norm_passage.lower())
            while idx != -1:
                end_idx = idx + len(norm_passage)
                protected.append({
                    "start": idx,
                    "end": end_idx,
                    "text": text[idx:end_idx],
                    "reason": "exact_source_quotation",
                })
                idx = lower_text.find(norm_passage.lower(), idx + 1)

    protected.sort(key=lambda item: (item["start"], -(item["end"] - item["start"])))
    return protected


def lint_banned_prose(
    text: str,
    *,
    section: Optional[dict[str, Any]] = None,
    verified_claims: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Run bounded banned-prose lint while exempting exact source quotes and code identifiers."""
    if not isinstance(text, str):
        return {"status": "pass", "hits": [], "exempted_hits": []}
    protected = collect_protected_spans(text, section=section, verified_claims=verified_claims)
    hits: list[dict[str, Any]] = []
    exempted_hits: list[dict[str, Any]] = []

    for match in BANNED_PROSE_RE.finditer(text):
        span = (match.start(), match.end())
        covering = next(
            (p for p in protected if p["start"] <= span[0] and span[1] <= p["end"]),
            None,
        )
        if covering is not None:
            exempted_hits.append({
                "phrase": match.group(0).lower(),
                "matched_text": match.group(0),
                "span": [span[0], span[1]],
                "reason": covering["reason"],
                "protected_text": covering["text"],
            })
        else:
            hits.append({
                "phrase": match.group(0).lower(),
                "matched_text": match.group(0),
                "span": [span[0], span[1]],
            })

    return {
        "status": "fail" if hits else "pass",
        "hits": hits,
        "exempted_hits": exempted_hits,
    }


def rewrite_banned_prose_bounded(
    text: str,
    *,
    section: Optional[dict[str, Any]] = None,
    verified_claims: Optional[list[dict[str, Any]]] = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Replace unprotected banned marketing prose while keeping quotes and code identifiers intact."""
    if not isinstance(text, str) or not text:
        return text, []
    protected = collect_protected_spans(text, section=section, verified_claims=verified_claims)
    replacements_map = {phrase.lower(): repl for phrase, repl in BANNED_PROSE_REPLACEMENTS}
    applied: list[dict[str, Any]] = []
    pieces: list[str] = []
    cursor = 0

    for match in BANNED_PROSE_RE.finditer(text):
        span = (match.start(), match.end())
        if any(_spans_overlap(span, (p["start"], p["end"])) for p in protected):
            continue
        raw = match.group(0)
        replacement = replacements_map.get(raw.lower(), raw)
        if raw[0].isupper() and replacement:
            replacement = replacement[0].upper() + replacement[1:]
        pieces.append(text[cursor : span[0]])
        pieces.append(replacement)
        applied.append({
            "before": raw,
            "after": replacement,
            "span": [span[0], span[1]],
        })
        cursor = span[1]

    if not applied:
        return text, []
    pieces.append(text[cursor:])
    return "".join(pieces), applied


def is_placeholder_diagram_label(label: str) -> bool:
    """Return True if a diagram node or edge label is a generic placeholder."""
    cleaned = " ".join(str(label or "").strip().split())
    if not cleaned:
        return True
    return bool(PLACEHOLDER_DIAGRAM_LABEL_RE.match(cleaned))


def validate_diagram_topology(
    section: dict[str, Any],
    *,
    topic: str = "",
) -> dict[str, Any]:
    """Validate that diagrams represent real system relationships without placeholder labels."""
    if not isinstance(section, dict):
        return {"status": "not_applicable", "reasons": [], "placeholder_labels": []}
    hint = str(section.get("visual_hint", "concept")).strip().lower()
    nodes = section.get("diagram_nodes")
    edges = section.get("diagram_edges")
    has_diagram = hint in {"diagram", "architecture", "workflow"} or bool(nodes)
    if not has_diagram:
        return {"status": "not_applicable", "reasons": [], "placeholder_labels": []}

    reasons: list[str] = []
    placeholder_labels: list[str] = []
    combined_context = f"{topic} {section.get('section_title', '')} {section.get('text', '')}"
    if NON_SYSTEM_DIAGRAM_TOPIC_RE.search(combined_context):
        reasons.append("non_system_topic_topology")

    if not isinstance(nodes, list) or len(nodes) < 2:
        reasons.append("insufficient_diagram_nodes")
        return {"status": "fail", "reasons": reasons, "placeholder_labels": placeholder_labels}

    seen_ids: set[str] = set()
    seen_labels: set[str] = set()
    for node in nodes:
        if not isinstance(node, dict):
            reasons.append("invalid_diagram_node")
            continue
        node_id = str(node.get("id", "")).strip()
        label = str(node.get("label", "")).strip()
        if not node_id or node_id in seen_ids:
            reasons.append("duplicate_or_empty_node_id")
        seen_ids.add(node_id)
        if is_placeholder_diagram_label(label):
            placeholder_labels.append(label or "<empty>")
        norm_label = label.lower()
        if norm_label in seen_labels:
            reasons.append("duplicate_node_label")
        if norm_label:
            seen_labels.add(norm_label)

    if placeholder_labels:
        reasons.append("placeholder_diagram_labels")

    if isinstance(edges, list) and edges:
        valid_edges = 0
        for edge in edges:
            if not isinstance(edge, dict):
                reasons.append("invalid_diagram_edge")
                continue
            src = str(edge.get("from", "")).strip()
            dst = str(edge.get("to", "")).strip()
            if src not in seen_ids or dst not in seen_ids or src == dst:
                reasons.append("invalid_or_self_referential_edge")
                continue
            edge_label = str(edge.get("label", "")).strip()
            if edge_label and is_placeholder_diagram_label(edge_label):
                placeholder_labels.append(edge_label)
                reasons.append("placeholder_edge_label")
            valid_edges += 1
        if valid_edges == 0:
            reasons.append("missing_valid_diagram_edges")

    status = "fail" if reasons else "pass"
    dedup_reasons = list(dict.fromkeys(reasons))
    return {
        "status": status,
        "reason": dedup_reasons[0] if dedup_reasons else "valid",
        "reasons": dedup_reasons,
        "placeholder_labels": placeholder_labels,
    }


def check_substantive_anchor(
    section: dict[str, Any],
    *,
    verified_claims: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Check that a section contains at least one concrete substantive anchor."""
    if not isinstance(section, dict):
        return {"status": "fail", "anchors": [], "primary_anchor": None}
    text = str(section.get("text", "")).strip()
    anchors: list[str] = []

    claim_ids = [cid for cid in (section.get("claim_ids") or []) if isinstance(cid, str) and cid.strip()]
    nums = numeric_tokens(text)
    if nums and claim_ids:
        anchors.append("sourced_number")
    elif nums:
        anchors.append("quantitative_detail")

    if isinstance(section.get("code"), str) and section["code"].strip():
        anchors.append("code_walkthrough")
    if isinstance(section.get("config_snippet"), str) and section["config_snippet"].strip():
        anchors.append("config_walkthrough")
    if isinstance(section.get("command_list"), list) and any(str(c).strip() for c in section["command_list"]):
        anchors.append("command_walkthrough")
    if isinstance(section.get("comparison_items"), list) and len(section["comparison_items"]) >= 2:
        anchors.append("comparison_tradeoff")
    if (
        isinstance(section.get("table_headers"), list)
        and section["table_headers"]
        and isinstance(section.get("table_rows"), list)
        and section["table_rows"]
    ):
        anchors.append("structured_table")
    if isinstance(section.get("diagram_nodes"), list) and len(section["diagram_nodes"]) >= 2:
        topo = validate_diagram_topology(section)
        if topo["status"] == "pass":
            anchors.append("system_topology")
    if claim_ids:
        anchors.append("verified_claim_reference")
    if content_kind(section) == "illustrative" and EXAMPLE_CUE.search(text):
        anchors.append("disclosed_illustrative_example")
    if SUBSTANTIVE_MECHANISM_RE.search(text) or CODE_IDENTIFIER_SPAN_RE.search(text):
        anchors.append("concrete_mechanism_or_tradeoff")

    deduped = list(dict.fromkeys(anchors))
    return {
        "status": "pass" if deduped else "fail",
        "anchors": deduped,
        "primary_anchor": deduped[0] if deduped else None,
    }


def validate_cold_open(
    sections: list[dict[str, Any]],
    *,
    stinger_duration_seconds: Optional[float] = None,
    cold_open_max_seconds: float = COLD_OPEN_MAX_SECONDS,
) -> dict[str, Any]:
    """Validate payoff-first cold open within the first 8 seconds and optional <=1s stinger."""
    if stinger_duration_seconds is not None:
        if (
            isinstance(stinger_duration_seconds, bool)
            or not isinstance(stinger_duration_seconds, (int, float))
            or not math.isfinite(stinger_duration_seconds)
            or stinger_duration_seconds < 0.0
            or stinger_duration_seconds > MAX_STINGER_SECONDS
        ):
            raise BeatContractError("stinger_exceeds_one_second")

    if not isinstance(sections, list) or not sections or not isinstance(sections[0], dict):
        raise BeatContractError("missing_cold_open_section")

    first = sections[0]
    text = str(first.get("text", "")).strip()
    if not text:
        raise BeatContractError("empty_cold_open_text")

    words = text.split()
    clauses = [
        s.strip()
        for s in re.split(
            r"(?<=[.!?,;:])\s+|\s+(?:whereas|while|because|when)\s+",
            text,
            flags=re.IGNORECASE,
        )
        if s.strip()
    ]
    first_clause_words = len(clauses[0].split()) if clauses else len(words)
    # At ~2.5 words/sec (150 WPM), the opening hook clause/sentence must land within 8.0s (<= 20 words).
    hook_estimated_seconds = round(min(len(words), first_clause_words) / 2.5, 3)
    anchor = check_substantive_anchor(first)
    prose = lint_banned_prose(text, section=first)

    within_window = hook_estimated_seconds <= cold_open_max_seconds
    issues: list[str] = []
    if not within_window:
        issues.append("payoff_exceeds_8s")
    if anchor["status"] != "pass":
        issues.append("missing_substantive_anchor")
    if prose["status"] != "pass":
        issues.append("banned_prose_in_cold_open")
    status = "pass" if not issues else "fail"
    return {
        "status": status,
        "hook_estimated_seconds": hook_estimated_seconds,
        "payoff_window_seconds": hook_estimated_seconds,
        "max_allowed_seconds": cold_open_max_seconds,
        "within_8s_window": within_window,
        "stinger_duration_seconds": round(float(stinger_duration_seconds), 4) if stinger_duration_seconds is not None else 0.0,
        "substantive_anchor": anchor["primary_anchor"],
        "banned_prose_hits": len(prose["hits"]),
        "issues": issues,
    }


def _choose_section_beat_count(duration_seconds: float, word_count: int, *, is_dense_code: bool = False) -> int:
    if word_count <= 1 or duration_seconds <= MAX_MEDIAN_BEAT_SECONDS:
        return 1
    if is_dense_code and duration_seconds <= MAX_CODE_HOLD_SECONDS:
        return 1
    # Target ~5.0s beats so every beat stays in [3.0s, 8.0s] and median <= 6.0s.
    ideal = max(2, int(round(duration_seconds / TARGET_BEAT_SECONDS)))
    min_beats = max(2, math.ceil(duration_seconds / MAX_MEDIAN_BEAT_SECONDS))
    max_beats = max(1, int(duration_seconds // MIN_BEAT_SECONDS))
    count = max(min_beats, min(max_beats, ideal)) if max_beats >= min_beats else max(1, max_beats)
    return min(count, word_count)


_BOILERPLATE_CODE_LINE_RE = re.compile(r"^\s*(?:[\]{}(),;]+|(?://|#)\s*)$")


def _is_substantive_code_line(line: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and not bool(_BOILERPLATE_CODE_LINE_RE.match(stripped))


_SYNC_STOPWORDS = frozenset({
    "the", "and", "that", "with", "this", "from", "into", "about", "your", "their",
    "there", "when", "where", "which", "while", "through", "using", "used", "will",
    "could", "should", "have", "has", "been", "more", "than", "also", "just", "over",
    "under", "then", "they", "them", "what", "how", "for", "are", "was", "were",
    "can", "each", "both", "such", "only", "very", "most", "some", "other", "all",
    "its", "but", "not", "you", "our", "via", "per", "across", "during", "while",
})

_SYNC_PHRASE_SYNONYMS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"\binter[- ]process\s+communication\b", re.IGNORECASE), ("ipc",)),
    (re.compile(r"\bremote\s+procedure\s+call\b", re.IGNORECASE), ("rpc",)),
    (re.compile(r"\bpseudo[- ]?terminal\b", re.IGNORECASE), ("pty",)),
    (re.compile(r"\bapplication\s+(?:programming\s+)?interfaces?\b", re.IGNORECASE), ("api", "apis")),
    (re.compile(r"\bcontinuous\s+integration\b", re.IGNORECASE), ("ci",)),
    (re.compile(r"\bcommand[- ]line\b", re.IGNORECASE), ("cli",)),
    (re.compile(r"\bsub[- ]?millisecond\b", re.IGNORECASE), ("sub-ms", "ms")),
)

_CLAUSE_PIVOT_RE = re.compile(
    r"^(?:first|second|third|fourth|finally|whereas|however|meanwhile|instead|conversely|next)\b",
    re.IGNORECASE,
)

_CONJUNCTION_SPLIT_RE = re.compile(
    r"^(?:and|while|which|because|where|whereas|however|instead|since|although)\b",
    re.IGNORECASE,
)

_NEGATION_CUES = frozenset({
    "not", "no", "never", "cannot", "can't", "cant", "doesn't", "doesnt",
    "don't", "dont", "didn't", "didnt", "won't", "wont", "isn't", "isnt",
    "aren't", "arent", "wasn't", "wasnt", "weren't", "werent",
    "without", "neither", "nor", "none",
})

_STRONG_CONCEPT_MOTION_CUES = (
    "failover",
    "recover",
    "recovery",
    "retry",
    "worker",
    "queue",
    "fan-out",
    "fanout",
    "scaling",
    "pipeline",
    "request flow",
    "orchestrat",
    "cascade",
    "escalation",
)


def _tokenize_for_sync(text: str) -> set[str]:
    """Extract normalized lexical, numeric, and acronym tokens for beat-to-visual matching."""
    raw = str(text or "").strip()
    if not raw:
        return set()
    tokens: set[str] = set()
    for pat, aliases in _SYNC_PHRASE_SYNONYMS:
        if pat.search(raw):
            tokens.update(aliases)

    lower = raw.lower()
    for word in re.findall(r"[a-z0-9][a-z0-9._+-]*", lower):
        norm = word.strip("._+-")
        if not norm:
            continue
        if norm in SMALL_NUMBERS:
            tokens.add(SMALL_NUMBERS[norm])
            continue
        if norm in _SYNC_STOPWORDS:
            continue
        if len(norm) >= 2:
            tokens.add(norm)
        if len(norm) >= 4 and norm.isalpha() and norm.endswith("s") and not norm.endswith("ss"):
            tokens.add(norm[:-1])
        if len(norm) >= 5 and norm.isalpha():
            tokens.add(norm[:5])
    for tok in numeric_tokens(raw):
        clean_num = tok.strip().lower()
        if clean_num:
            tokens.add(clean_num)
            first_part = clean_num.split()[0]
            if first_part:
                tokens.add(first_part)
    return tokens


def _extract_negated_tokens(text: str) -> tuple[bool, set[str]]:
    """Return whether text contains negation cues and tokens governed by a local negation window."""
    raw = str(text or "").strip().lower()
    if not raw:
        return False, set()
    tokens = re.findall(r"[a-z0-9][a-z0-9'._+-]*", raw)
    has_neg = False
    neg_tokens: set[str] = set()
    neg_window = 0
    for tok in tokens:
        clean = tok.strip("._+-")
        if not clean:
            continue
        if clean in _NEGATION_CUES:
            has_neg = True
            neg_window = 5
            continue
        if neg_window > 0:
            neg_tokens.update(_tokenize_for_sync(clean))
            neg_window -= 1
    return has_neg, neg_tokens


def _partition_words_into_beats(
    words: list[dict[str, Any]],
    section_duration: float,
    beat_count: int,
    *,
    max_beat_seconds: float,
) -> list[tuple[int, int]]:
    """Partition words across beat_count windows, preferring sentence/clause boundaries."""
    word_count = len(words)
    if beat_count <= 1 or word_count <= 1:
        return [(0, max(0, word_count - 1))]

    # Candidate split points `idx` mean Beat k ends at word `idx` and Beat k+1 starts at `idx + 1`.
    sentence_ends: list[int] = []
    clause_ends: list[int] = []
    conjunction_ends: list[int] = []
    for idx, word in enumerate(words[:-1]):
        disp = str(word.get("display_text") or word.get("text") or "").strip()
        if disp.endswith((".", "?", "!")):
            sentence_ends.append(idx)
        elif disp.endswith((";", ":")):
            clause_ends.append(idx)
        elif idx + 1 < word_count:
            nxt = str(words[idx + 1].get("display_text") or words[idx + 1].get("text") or "").strip()
            if disp.endswith(",") and _CLAUSE_PIVOT_RE.match(nxt):
                clause_ends.append(idx)
            elif disp.endswith(",") or _CONJUNCTION_SPLIT_RE.match(nxt):
                conjunction_ends.append(idx)

    if not sentence_ends and not clause_ends and not conjunction_ends:
        return [
            (
                (word_count * b_idx) // beat_count,
                word_count - 1 if b_idx == beat_count - 1 else max((word_count * b_idx) // beat_count, (word_count * (b_idx + 1)) // beat_count - 1),
            )
            for b_idx in range(beat_count)
        ]

    total_chars = [max(1, len(str(w.get("text") or w.get("display_text") or "x"))) for w in words]
    cum_chars: list[int] = []
    running = 0
    for ch in total_chars:
        running += ch
        cum_chars.append(running)
    char_sum = max(1, running)

    def _span_duration(start_w: int, end_w: int) -> float:
        prev_c = cum_chars[start_w - 1] if start_w > 0 else 0
        span_c = cum_chars[end_w] - prev_c
        return section_duration * (span_c / char_sum)

    # Fast path: if complete sentences already partition the section cleanly within beat bounds,
    # prefer 1 beat per sentence instead of splitting mid-sentence to chase a rounded beat_count.
    sentence_count = len(sentence_ends) + 1
    if sentence_ends and 2 <= sentence_count <= word_count and abs(sentence_count - beat_count) <= 1:
        sent_splits = [-1, *sentence_ends, word_count - 1]
        sent_ranges = [(sent_splits[k] + 1, max(sent_splits[k] + 1, sent_splits[k + 1])) for k in range(sentence_count)]
        sent_durs = [_span_duration(s, e) for s, e in sent_ranges]
        sent_min_floor = min(MIN_BEAT_SECONDS, 2.0)
        if (
            min(sent_durs) >= sent_min_floor
            and max(sent_durs) <= max_beat_seconds
            and statistics.median(sent_durs) <= MAX_MEDIAN_BEAT_SECONDS
        ):
            return sent_ranges

    splits: list[int] = [-1]
    min_floor = min(MIN_BEAT_SECONDS, max(1.8, (section_duration / beat_count) * 0.6))
    for k in range(1, beat_count):
        prev_end = splits[-1]
        remaining_beats = beat_count - k
        min_idx = prev_end + 1
        max_idx = word_count - 1 - remaining_beats
        if min_idx >= max_idx:
            splits.append(min_idx)
            continue
        target = (word_count * k) // beat_count - 1
        target = max(min_idx, min(max_idx, target))
        tolerance = max(3, int(round((word_count / beat_count) * 0.45)))

        def _valid_candidate(cand: int) -> bool:
            dur = _span_duration(prev_end + 1, cand)
            rem_dur = _span_duration(cand + 1, word_count - 1)
            avg_rem = rem_dur / remaining_beats
            return dur >= min_floor and dur <= max_beat_seconds and avg_rem >= min_floor * 0.9

        chosen: Optional[int] = None
        for pool in (sentence_ends, clause_ends, conjunction_ends):
            nearby = [c for c in pool if min_idx <= c <= max_idx and abs(c - target) <= tolerance and _valid_candidate(c)]
            if nearby:
                chosen = min(nearby, key=lambda c: (abs(c - target), c))
                break
        if chosen is None:
            # Ensure even fallback split satisfies duration limits when possible.
            if _valid_candidate(target):
                chosen = target
            else:
                feasible = [c for c in range(min_idx, max_idx + 1) if _valid_candidate(c)]
                chosen = min(feasible, key=lambda c: abs(c - target)) if feasible else target
        splits.append(chosen)
    splits.append(word_count - 1)

    ranges: list[tuple[int, int]] = []
    for k in range(beat_count):
        s_idx = splits[k] + 1
        e_idx = splits[k + 1]
        ranges.append((s_idx, max(s_idx, e_idx)))

    # Verify median duration respects MAX_MEDIAN_BEAT_SECONDS; fallback to uniform if skewed.
    durs = [_span_duration(s, e) for s, e in ranges]
    if durs and max(durs) <= max_beat_seconds and statistics.median(durs) <= MAX_MEDIAN_BEAT_SECONDS:
        return ranges

    uniform: list[tuple[int, int]] = []
    for b_idx in range(beat_count):
        w_start = (word_count * b_idx) // beat_count
        w_end = word_count - 1 if b_idx == beat_count - 1 else max(w_start, (word_count * (b_idx + 1)) // beat_count - 1)
        uniform.append((w_start, w_end))
    return uniform


def _score_beats_against_items(
    beat_texts: list[str],
    item_texts: list[str],
) -> tuple[list[list[float]], list[list[int]]]:
    """Compute negation-aware lexical similarity matrix between beat texts and visual items."""
    item_tokens = [_tokenize_for_sync(txt) for txt in item_texts]
    item_neg_info = [_extract_negated_tokens(txt) for txt in item_texts]
    doc_freq: dict[str, int] = {}
    for toks in item_tokens:
        for t in toks:
            doc_freq[t] = doc_freq.get(t, 0) + 1

    # Distinctive tokens (appear in only 1 item) carry 2.0 weight; shared tokens carry 0.75.
    # Negated narration tokens matching an affirmative item are down-weighted so "does not plan"
    # does not falsely ping-pong onto an affirmative "Appears to plan" card.
    scores: list[list[float]] = []
    overlap_counts: list[list[int]] = []
    for b_txt in beat_texts:
        b_toks = _tokenize_for_sync(b_txt)
        b_has_neg, b_neg_toks = _extract_negated_tokens(b_txt)
        row: list[float] = []
        cnt_row: list[int] = []
        for idx, i_toks in enumerate(item_tokens):
            overlap = b_toks & i_toks
            i_has_neg, _ = item_neg_info[idx]
            score = 0.0
            for t in overlap:
                weight = 2.0 if doc_freq.get(t, 1) == 1 else 0.75
                if t in b_neg_toks and not i_has_neg:
                    weight *= 0.2
                score += weight
            if b_has_neg and i_has_neg and overlap:
                score += 0.5
            row.append(score)
            cnt_row.append(len(overlap))
        scores.append(row)
        overlap_counts.append(cnt_row)
    return scores, overlap_counts


def _assign_monotonic_focus_sequence(
    scores: list[list[float]],
    *,
    allow_overview_beat0: bool = False,
    cover_all: bool = True,
) -> tuple[list[Optional[int]], dict[str, Any]]:
    """Align beats monotonically (0 -> 1 -> ... -> N-1) via DP without backward jumps or revisits."""
    n_beats = len(scores)
    n_items = len(scores[0]) if scores else 0
    if n_beats == 0 or n_items == 0:
        return [None] * n_beats, {"matched_beats": 0, "overview_beats": n_beats, "fallback_beats": 0}

    use_overview = False
    if allow_overview_beat0 and n_beats > n_items:
        row0 = scores[0]
        max0 = max(row0)
        strong0 = [idx for idx, sc in enumerate(row0) if sc >= 1.5]
        top2_close = len(row0) >= 2 and (max0 - sorted(row0, reverse=True)[1]) < 1.0
        if max0 < 1.5 or (len(strong0) >= min(n_items, 2) and top2_close):
            use_overview = True

    start_b = 1 if use_overview else 0
    b_eff = n_beats - start_b
    result: list[Optional[int]] = [None] * n_beats
    neg_inf = float("-inf")
    enforce_cover = bool(cover_all and b_eff >= n_items and n_items >= 1)

    dp: list[list[float]] = [[neg_inf] * n_items for _ in range(b_eff)]
    parent: list[list[int]] = [[-1] * n_items for _ in range(b_eff)]

    def _pacing_bias(step: int, idx: int) -> float:
        if b_eff <= 1 or n_items <= 1:
            return 0.0
        target_ratio = idx / float(n_items - 1)
        beat_ratio = step / float(b_eff - 1)
        return -0.04 * abs(beat_ratio - target_ratio)

    if enforce_cover:
        dp[0][0] = scores[start_b][0] + _pacing_bias(0, 0)
        for step in range(1, b_eff):
            row = scores[start_b + step]
            for i in range(n_items):
                if i > step or (n_items - 1 - i) > (b_eff - 1 - step):
                    continue
                best_val = neg_inf
                best_prev = -1
                for prev_i in (i, i - 1) if i > 0 else (i,):
                    if dp[step - 1][prev_i] == neg_inf:
                        continue
                    cand = dp[step - 1][prev_i] + row[i] + _pacing_bias(step, i)
                    if cand > best_val:
                        best_val = cand
                        best_prev = prev_i
                dp[step][i] = best_val
                parent[step][i] = best_prev
        cur = n_items - 1
    else:
        for i in range(n_items):
            dp[0][i] = scores[start_b][i] + _pacing_bias(0, i)
        for step in range(1, b_eff):
            row = scores[start_b + step]
            for i in range(n_items):
                best_val = neg_inf
                best_prev = -1
                for prev_i in range(0, i + 1):
                    if dp[step - 1][prev_i] == neg_inf:
                        continue
                    advance_bonus = 0.08 if prev_i < i else 0.0
                    cand = dp[step - 1][prev_i] + row[i] + advance_bonus + _pacing_bias(step, i)
                    if cand > best_val:
                        best_val = cand
                        best_prev = prev_i
                dp[step][i] = best_val
                parent[step][i] = best_prev
        cur = max(range(n_items), key=lambda i: (round(dp[b_eff - 1][i], 6), i))

    seq_eff: list[int] = [0] * b_eff
    for step in range(b_eff - 1, -1, -1):
        seq_eff[step] = max(0, min(n_items - 1, cur))
        cur = parent[step][cur] if parent[step][cur] >= 0 else 0

    matched_beats = 0
    overview_beats = 1 if use_overview else 0
    fallback_beats = 0
    for step, chosen in enumerate(seq_eff):
        b_idx = start_b + step
        result[b_idx] = chosen
        if scores[b_idx][chosen] >= 1.5:
            matched_beats += 1
        else:
            fallback_beats += 1

    return result, {
        "matched_beats": matched_beats,
        "overview_beats": overview_beats,
        "fallback_beats": fallback_beats,
    }


def _assign_section_focus_sequence(
    beat_texts: list[str],
    item_texts: list[str],
    *,
    allow_overview_beat0: bool = True,
    fallback_sequential: bool = False,
    anti_oscillate: bool = True,
    prefer_monotonic: bool = False,
    ensure_coverage: bool = False,
    strict_monotonic: bool = False,
) -> tuple[list[Optional[int]], dict[str, Any]]:
    """Assign each beat's focused item index cleanly without revisits (and strictly monotonically when configured)."""
    n_beats = len(beat_texts)
    n_items = len(item_texts)
    if n_beats == 0 or n_items == 0:
        return [None] * n_beats, {"matched_beats": 0, "overview_beats": n_beats, "fallback_beats": 0}

    scores, overlap_counts = _score_beats_against_items(beat_texts, item_texts)
    if strict_monotonic:
        return _assign_monotonic_focus_sequence(
            scores,
            allow_overview_beat0=allow_overview_beat0,
            cover_all=bool(ensure_coverage or fallback_sequential),
        )

    result: list[Optional[int]] = [None] * n_beats
    visited: set[int] = set()
    matched_beats = 0
    overview_beats = 0
    fallback_beats = 0
    prev_focus: Optional[int] = None
    transitions = 0

    for b_idx in range(n_beats):
        row = scores[b_idx]
        max_score = max(row) if row else 0.0
        # Check if Beat 0 is an introductory framing sentence (weak match or mentions many items equally).
        if b_idx == 0 and allow_overview_beat0 and n_beats > 1:
            strong_items = [idx for idx, sc in enumerate(row) if sc >= 1.5]
            if max_score < 1.5 or len(strong_items) >= min(n_items, 2) and (
                max(row) - sorted(row, reverse=True)[1] < 1.0 if len(row) >= 2 else False
            ):
                result[b_idx] = None
                overview_beats += 1
                continue

        if max_score >= 1.5:
            # Prefer unvisited item on close ties to follow narration progression cleanly.
            best_idx = max(
                range(n_items),
                key=lambda idx: (
                    round(row[idx], 3),
                    1 if idx not in visited else 0,
                    -idx,
                ),
            )
            chosen_idx = best_idx
            is_revisit = anti_oscillate and prev_focus is not None and best_idx != prev_focus and best_idx in visited
            if is_revisit:
                # Never revisit a previously left item; advance to another strongly matched unvisited item or hold current focus.
                unvisited_candidates = [idx for idx in range(n_items) if idx not in visited and row[idx] >= 1.5]
                if unvisited_candidates:
                    chosen_idx = max(unvisited_candidates, key=lambda idx: (round(row[idx], 3), -idx))
                else:
                    chosen_idx = prev_focus

            if prev_focus is not None and chosen_idx != prev_focus:
                transitions += 1
            result[b_idx] = chosen_idx
            visited.add(chosen_idx)
            prev_focus = chosen_idx
            matched_beats += 1
        elif fallback_sequential:
            seq_idx = min(n_items - 1, b_idx)
            if anti_oscillate and prev_focus is not None and seq_idx != prev_focus and seq_idx in visited:
                seq_idx = prev_focus
            if prev_focus is not None and seq_idx != prev_focus:
                transitions += 1
            result[b_idx] = seq_idx
            visited.add(seq_idx)
            prev_focus = seq_idx
            fallback_beats += 1
        else:
            # Bridge sentence with no explicit item match: hold previous matched focus if available.
            if prev_focus is not None:
                result[b_idx] = prev_focus
                fallback_beats += 1
            else:
                result[b_idx] = None
                overview_beats += 1

    # If the narration did not clearly trace >=2 distinct non-monotonic items by name, fall back to clean monotonic DP.
    if matched_beats < min(2, n_items):
        return _assign_monotonic_focus_sequence(
            scores,
            allow_overview_beat0=allow_overview_beat0,
            cover_all=bool(ensure_coverage or fallback_sequential),
        )

    if ensure_coverage and n_beats >= n_items and len(visited) < n_items:
        missing = [i for i in range(n_items) if i not in visited]
        for missing_idx in missing:
            # Never shove a higher index (e.g. item 2) into an empty Beat 0 ahead of earlier items (0, 1) —
            # that causes out-of-order reveals like [2, 0, 0, 1, 1, 1]. Only use a None slot if placing
            # missing_idx there preserves forward order relative to adjacent assigned beats.
            def _preserves_order(slot_idx: int, item_idx: int) -> bool:
                prev_vals = [v for v in result[:slot_idx] if v is not None]
                next_vals = [v for v in result[slot_idx + 1 :] if v is not None]
                if prev_vals and max(prev_vals) > item_idx:
                    return False
                if next_vals and min(next_vals) < item_idx:
                    return False
                return True

            candidates = [b_i for b_i, val in enumerate(result) if val is None and _preserves_order(b_i, missing_idx)]
            if not candidates:
                counts: dict[int, int] = {}
                for val in result:
                    if val is not None:
                        counts[val] = counts.get(val, 0) + 1
                # Pick a boundary slot whose neighbors won't turn it into an A->B->A sandwich or backward jump.
                ordered_boundary = [
                    b_i
                    for b_i, val in enumerate(result)
                    if val is not None
                    and counts.get(val, 0) >= 2
                    and scores[b_i][val] < 3.5
                    and (b_i == 0 or result[b_i - 1] != val or b_i == len(result) - 1 or result[b_i + 1] != val)
                    and _preserves_order(b_i, missing_idx)
                ]
                candidates = ordered_boundary or [
                    b_i
                    for b_i, val in enumerate(result)
                    if val is not None
                    and counts.get(val, 0) >= 2
                    and (b_i == 0 or result[b_i - 1] != val or b_i == len(result) - 1 or result[b_i + 1] != val)
                    and _preserves_order(b_i, missing_idx)
                ]
            if not candidates:
                continue
            target_b = max(
                candidates,
                key=lambda b_i: (round(scores[b_i][missing_idx], 3), b_i),
            )
            result[target_b] = missing_idx
            visited.add(missing_idx)

    return result, {
        "matched_beats": matched_beats,
        "overview_beats": overview_beats,
        "fallback_beats": fallback_beats,
    }


def _compute_diagram_beat_targets(
    section: dict[str, Any],
    beat_texts: list[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Compute strictly forward narration-ordered node reveals and active focus for diagram-reveal-node beats."""
    nodes = [n for n in (section.get("diagram_nodes") or []) if isinstance(n, dict) and str(n.get("id") or "").strip()]
    node_ids = [str(n["id"]).strip() for n in nodes]
    edges = section.get("diagram_edges") or []
    item_text_by_id: dict[str, str] = {}
    out_edges: dict[str, list[str]] = {nid: [] for nid in node_ids}
    in_deg: dict[str, int] = {nid: 0 for nid in node_ids}
    node_set = set(node_ids)

    for e in edges:
        if not isinstance(e, dict):
            continue
        src = str(e.get("from") or "").strip()
        dst = str(e.get("to") or "").strip()
        if src in node_set and dst in node_set and src != dst:
            out_edges[src].append(dst)
            in_deg[dst] += 1

    for node in nodes:
        nid = str(node["id"]).strip()
        edge_labels = [
            str(e.get("label") or "").strip()
            for e in edges
            if isinstance(e, dict) and (e.get("from") == nid or e.get("to") == nid) and str(e.get("label") or "").strip()
        ]
        item_text_by_id[nid] = f"{node.get('label', '')} {' '.join(edge_labels)}".strip()

    # Determine forward topology order: prefer in-degree-0 roots (or Beat-0 strongly spoken non-sink node).
    raw_scores, _ = _score_beats_against_items(beat_texts, [item_text_by_id[nid] for nid in node_ids]) if beat_texts and node_ids else ([], [])
    ordered_ids: list[str] = []
    if node_ids:
        start_nodes: list[str] = [nid for nid in node_ids if in_deg.get(nid, 0) == 0]
        if raw_scores:
            best0 = max(range(len(node_ids)), key=lambda i: (round(raw_scores[0][i], 3), -i))
            cand0 = node_ids[best0]
            if raw_scores[0][best0] >= 1.5 and (out_edges.get(cand0) or in_deg.get(cand0, 0) == 0):
                start_nodes = [cand0] + [nid for nid in start_nodes if nid != cand0]
        if not start_nodes:
            non_sinks = [nid for nid in node_ids if out_edges.get(nid)]
            start_nodes = [non_sinks[0] if non_sinks else node_ids[0]]

        id_to_orig_idx = {nid: idx for idx, nid in enumerate(node_ids)}

        def _branch_spoken_rank(nid: str, min_beat: int) -> tuple[float, int]:
            orig_i = id_to_orig_idx.get(nid, 0)
            if not raw_scores:
                return (float(orig_i), orig_i)
            start_b = max(0, min(len(raw_scores) - 1, min_beat))
            window = [(b_i, raw_scores[b_i][orig_i]) for b_i in range(start_b, len(raw_scores)) if orig_i < len(raw_scores[b_i])]
            # Find the peak beat in the post-parent window so introductory Beat-0 echoes don't drag sink nodes ahead.
            strong = [(b_i, sc) for b_i, sc in window if sc >= 1.5]
            if strong:
                peak_b, peak_sc = max(strong, key=lambda pair: (round(pair[1], 3), -pair[0]))
                return (float(peak_b) - min(0.25, peak_sc * 0.01), orig_i)
            if window:
                best_b, best_sc = max(window, key=lambda pair: (round(pair[1], 3), -pair[0]))
                if best_sc > 0:
                    return (float(best_b), orig_i)
            return (float(len(raw_scores) + orig_i), orig_i)

        queue = list(start_nodes)
        seen_q: set[str] = set()
        depth_by_id: dict[str, int] = {nid: 0 for nid in start_nodes}
        while queue:
            cur = queue.pop(0)
            if cur in seen_q:
                continue
            seen_q.add(cur)
            ordered_ids.append(cur)
            cur_depth = depth_by_id.get(cur, 0)
            children = [nxt for nxt in out_edges.get(cur, []) if nxt not in seen_q]
            if len(children) > 1 and raw_scores:
                min_child_beat = min(len(raw_scores) - 1, max(1, cur_depth))
                children.sort(key=lambda ch: _branch_spoken_rank(ch, min_child_beat))
            for nxt in children:
                depth_by_id.setdefault(nxt, cur_depth + 1)
                queue.append(nxt)
        for nid in node_ids:
            if nid not in seen_q:
                ordered_ids.append(nid)

    ordered_scores, _ = _score_beats_against_items(beat_texts, [item_text_by_id[nid] for nid in ordered_ids])
    pos_seq, stats = _assign_monotonic_focus_sequence(
        ordered_scores,
        allow_overview_beat0=False,
        cover_all=True,
    )

    n_beats = len(beat_texts)
    targets: list[dict[str, Any]] = []
    for b_idx in range(n_beats):
        pos = pos_seq[b_idx] if b_idx < len(pos_seq) and pos_seq[b_idx] is not None else min(len(ordered_ids) - 1, b_idx)
        pos = max(0, min(len(ordered_ids) - 1, int(pos)))
        active_id = ordered_ids[pos]
        if b_idx == n_beats - 1:
            revealed = list(ordered_ids)
        else:
            min_reveal = max(pos + 1, math.ceil(len(ordered_ids) * (b_idx + 1) / max(1, n_beats)))
            revealed = list(ordered_ids[:min_reveal])
        targets.append({
            "active_node_id": active_id,
            "revealed_node_ids": revealed,
            "total_nodes": len(ordered_ids),
        })
    return targets, stats


def _infer_2d_motion_variant(cue_text: str) -> str:
    """Pick the closest reviewed 2D motion template from section terminology."""
    lower = cue_text.lower()
    if any(
        tok in lower
        for tok in (
            "failover",
            "circuit breaker",
            "circuit-breaker",
            "fault",
            "outage",
            "recover",
            "recovery",
            "standby",
            "fail over",
        )
    ):
        return "motion-failure-recovery"
    if any(
        tok in lower
        for tok in (
            "worker pool",
            "worker queue",
            "worker node",
            "parallel lane",
            "task queue",
            "job queue",
            "message queue",
            "autoscale",
            "autoscaling",
            "horizontal scaling",
            "fan-out",
            "fanout",
            "concurren",
        )
    ):
        return "motion-worker-scale"
    return "motion-request-flow"


_CONCEPT_TITLE_MOTION_CUES = (
    "failover",
    "recovery",
    "worker pool",
    "request flow",
    "pipeline",
    "scaling",
    "circuit breaker",
    "queue",
)


def _resolve_motion_scene_for_section(
    section: dict[str, Any],
    *,
    section_index: int,
    beat_index: int,
    beat_count: int,
    three_enabled: bool,
    motion_enabled: Optional[bool] = None,
) -> Optional[str]:
    """Return an explicit or warranted motion scene name, keeping 3D strictly opt-in."""
    if motion_enabled is False or section.get("device_demo"):
        return None
    hint = str(section.get("visual_hint", "concept")).strip().lower()
    explicit = str(section.get("motion_scene") or "").strip().lower()
    if explicit in VALID_MOTION_SCENES:
        if explicit == THREE_PILOT_SCENE and not three_enabled:
            return "motion-request-flow"
        return explicit

    title_lower = str(section.get("section_title", "")).lower()
    kp_text = " ".join(str(k) for k in (section.get("key_points") or []) if isinstance(k, str))
    cue_text = f"{section.get('section_title', '')} {hint} {section.get('text', '')}"
    if hint in {"architecture", "motion"}:
        if three_enabled and beat_index == 0:
            return THREE_PILOT_SCENE
        return _infer_2d_motion_variant(cue_text)

    if hint == "concept" and section_index > 0 and beat_index >= 0 and beat_count >= 2:
        key_points = section.get("key_points") if isinstance(section.get("key_points"), list) else []
        lower = f"{cue_text} {kp_text}".lower()
        title_hit = any(tok in title_lower for tok in _CONCEPT_TITLE_MOTION_CUES)
        cue_hits = sum(1 for tok in _STRONG_CONCEPT_MOTION_CUES if tok in lower)
        # Only upgrade a planned 'concept' section into a 2D motion architecture scene when
        # the title itself names a flow/failover/scaling mechanism or >=2 strong flow cues align.
        if len(key_points) >= 2 and (title_hit or cue_hits >= 2):
            if three_enabled and beat_index == 0:
                return THREE_PILOT_SCENE
            return _infer_2d_motion_variant(cue_text)
    return None


def _item_text_for_sync(item: Any) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, list):
        return " ".join(str(cell) for cell in item if cell is not None)
    if isinstance(item, dict):
        parts = [
            str(item.get(k) or "").strip()
            for k in ("label", "name", "title", "value", "display_value", "detail", "tag", "delta", "score", "sublabel", "badge")
        ]
        return " ".join(p for p in parts if p)
    return str(item or "")


def _precompute_section_beat_sync(
    section: dict[str, Any],
    beat_texts: list[str],
    *,
    section_index: int,
    three_enabled: bool,
    motion_enabled: Optional[bool],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Precompute semantic beat-to-visual focus assignments for a whole section."""
    n_beats = len(beat_texts)
    sync_stats = {"matched_beats": 0, "overview_beats": 0, "fallback_beats": 0}
    sync_plan: dict[str, Any] = {}

    # Terminal commands / recording steps
    recording = section.get("terminal_recording")
    recording_steps = recording.get("steps") if isinstance(recording, dict) and isinstance(recording.get("steps"), list) else None
    commands = [str(c).strip() for c in (section.get("command_list") or []) if str(c).strip()]
    if recording_steps:
        step_texts = [str(s.get("command", "")) for s in recording_steps]
        seq, stats = _assign_section_focus_sequence(
            beat_texts, step_texts, allow_overview_beat0=False, fallback_sequential=True
        )
        sync_plan["terminal_indices"] = [0 if idx is None else idx for idx in seq]
        sync_stats = stats
    elif commands:
        seq, stats = _assign_section_focus_sequence(
            beat_texts, commands, allow_overview_beat0=False, fallback_sequential=True
        )
        sync_plan["terminal_indices"] = [0 if idx is None else idx for idx in seq]
        sync_stats = stats

    # Diagram reveal order
    nodes = section.get("diagram_nodes")
    if isinstance(nodes, list) and len(nodes) >= 2 and validate_diagram_topology(section)["status"] == "pass":
        diag_targets, diag_stats = _compute_diagram_beat_targets(section, beat_texts)
        sync_plan["diagram_targets"] = diag_targets
        if not sync_plan.get("terminal_indices"):
            sync_stats = diag_stats

    # Right-side / chart / leaderboard / scorecard / comparison / table focus
    editorial_clipping = section.get("editorial_clipping")
    structured_editorial_right = (
        (section.get("benchmark_chart") or {}).get("items")
        or section.get("leaderboard_items")
        or section.get("metric_cards")
    )
    has_editorial = isinstance(editorial_clipping, dict) and bool(str(editorial_clipping.get("excerpt", "")).strip())
    right_items = (
        list(structured_editorial_right)
        if isinstance(structured_editorial_right, list) and structured_editorial_right
        else (list(section.get("key_points")[:4]) if isinstance(section.get("key_points"), list) else [])
    )
    if has_editorial and right_items:
        seq, stats = _assign_section_focus_sequence(
            beat_texts,
            [_item_text_for_sync(x) for x in right_items],
            allow_overview_beat0=False,
            fallback_sequential=True,
            anti_oscillate=True,
            ensure_coverage=True,
            strict_monotonic=True,
        )
        sync_plan["focus_indices"] = seq
        sync_plan["focus_item_count"] = len(right_items)
        sync_stats = stats
    else:
        benchmark_chart = section.get("benchmark_chart")
        leaderboard_items = section.get("leaderboard_items")
        metric_cards = section.get("metric_cards")
        stat_contrast = section.get("stat_contrast")
        quote_wall = section.get("quote_wall")
        scoreboard = section.get("scoreboard")
        metaphor = section.get("metaphor")
        comparisons = section.get("comparison_items")
        table_rows = section.get("table_rows")
        focus_items: list[Any] = []
        strict_seq = False
        if isinstance(stat_contrast, dict) and str(stat_contrast.get("before_value", "")).strip() and str(stat_contrast.get("after_value", "")).strip():
            focus_items = [
                f"{stat_contrast.get('before_label') or 'Before'} {stat_contrast.get('before_value') or ''}".strip(),
                " ".join(
                    part
                    for part in (
                        str(stat_contrast.get("after_label") or "After").strip(),
                        str(stat_contrast.get("after_value") or "").strip(),
                        str(stat_contrast.get("delta_badge") or "").strip(),
                        str(stat_contrast.get("kicker") or "").strip(),
                    )
                    if part
                ),
            ]
            strict_seq = True
        elif isinstance(quote_wall, list) and len(quote_wall) >= 1:
            focus_items = [
                f"{q.get('author', '')} {q.get('quote', '')}".strip()
                for q in quote_wall[:3]
                if isinstance(q, dict)
            ]
            strict_seq = True
        elif isinstance(scoreboard, dict) and isinstance(scoreboard.get("rounds"), list) and scoreboard["rounds"]:
            focus_items = [
                f"{r.get('category', '')} {r.get('note', '')}".strip()
                for r in scoreboard["rounds"][:5]
                if isinstance(r, dict)
            ]
            strict_seq = True
        elif isinstance(metaphor, dict) and str(metaphor.get("headline", "")).strip():
            m_kind = str(metaphor.get("kind") or "").strip().lower()
            m_items = [str(x).strip() for x in (metaphor.get("items") or []) if str(x).strip()]
            if m_kind == "ratio_strip":
                total = max(2, min(8, int(metaphor.get("ratio_total") or len(m_items) or 5)))
                focus_items = [m_items[i] if i < len(m_items) else f"slot {i + 1}" for i in range(total)]
            elif m_kind == "replaces_crossing":
                focus_items = [
                    str(metaphor.get("legacy_label") or "Legacy").strip(),
                    str(metaphor.get("modern_label") or "Modern").strip(),
                ]
                strict_seq = True
            else:
                # radial_timer has a single focal dial -> stay at focus_index 0.
                sync_plan["focus_indices"] = [0] * n_beats
                sync_plan["focus_item_count"] = 1
        elif isinstance(benchmark_chart, dict) and isinstance(benchmark_chart.get("items"), list) and len(benchmark_chart["items"]) >= 2:
            focus_items = benchmark_chart["items"]
            strict_seq = True
        elif isinstance(leaderboard_items, list) and len(leaderboard_items) >= 2:
            focus_items = leaderboard_items
            strict_seq = True
        elif isinstance(metric_cards, list) and len(metric_cards) >= 2:
            focus_items = metric_cards
            strict_seq = True
        elif isinstance(comparisons, list) and len(comparisons) >= 2:
            focus_items = comparisons
            strict_seq = True
        elif isinstance(table_rows, list) and table_rows:
            focus_items = table_rows
        if focus_items:
            seq, stats = _assign_section_focus_sequence(
                beat_texts,
                [_item_text_for_sync(x) for x in focus_items],
                allow_overview_beat0=False if strict_seq else True,
                fallback_sequential=True if strict_seq else False,
                anti_oscillate=True,
                ensure_coverage=True,
                strict_monotonic=strict_seq,
            )
            sync_plan["focus_indices"] = seq
            sync_plan["focus_item_count"] = len(focus_items)
            sync_stats = stats

    # Key-points / motion stages
    key_points = section.get("key_points") if isinstance(section.get("key_points"), list) else []
    if key_points:
        has_motion = any(
            _resolve_motion_scene_for_section(
                section,
                section_index=section_index,
                beat_index=b_i,
                beat_count=n_beats,
                three_enabled=three_enabled,
                motion_enabled=motion_enabled,
            )
            is not None
            for b_i in range(n_beats)
        )
        has_primary_insight_panel = bool(
            (isinstance(section.get("comparison_items"), list) and len(section["comparison_items"]) >= 2)
            or (isinstance(section.get("table_rows"), list) and section["table_rows"])
            or (has_editorial and not structured_editorial_right)
            or str(section.get("code") or "").strip()
            or str(section.get("config_snippet") or "").strip()
            or commands
            or recording_steps
        )
        # Keep strictly monotonic 0->1->... progression across ALL sections' key_points & InsightList pills.
        seq, kp_stats = _assign_section_focus_sequence(
            beat_texts,
            [str(kp) for kp in key_points],
            allow_overview_beat0=(n_beats > len(key_points) and not has_motion and not has_primary_insight_panel),
            fallback_sequential=True,
            anti_oscillate=True,
            prefer_monotonic=True,
            ensure_coverage=True,
            strict_monotonic=True,
        )
        sync_plan["key_point_indices"] = seq
        if "focus_indices" not in sync_plan and "diagram_targets" not in sync_plan:
            sync_stats = kp_stats

    return sync_plan, sync_stats


def _fit_quote_excerpt(excerpt: str, *, max_chars: int = 240, max_lines: int = 6, columns: int = 63) -> str:
    """Return an exact prefix substring of `excerpt` fitting QuoteCard's char and line budgets."""
    quote = str(excerpt or "")
    if not quote.strip():
        return ""
    if len(quote) > max_chars:
        boundary = quote.rfind(" ", 0, max_chars + 1)
        quote = quote[:boundary].rstrip() if boundary > 0 else quote[:max_chars].rstrip()

    def _wrapped_lines(value: str) -> int:
        total = 0
        for line in value.split("\n"):
            units = sum(4.0 if ch == "\t" else (1.6 if ord(ch) > 0x2FFF else 1.0) for ch in line)
            total += max(1, math.ceil(units / max(1, columns)))
        return total

    while quote and _wrapped_lines(quote) > max_lines:
        if "\n" in quote:
            quote = quote.rsplit("\n", 1)[0].rstrip()
        else:
            cut = max(1, len(quote) - columns)
            boundary = quote.rfind(" ", 0, cut + 1)
            quote = quote[:boundary].rstrip() if boundary > 0 else quote[:cut].rstrip()
    return quote if quote.strip() else ""


def _select_beat_type_and_focus(
    section: dict[str, Any],
    *,
    section_index: int,
    beat_index: int,
    beat_count: int,
    beat_words: list[dict[str, Any]],
    verified_claims_by_id: dict[str, dict[str, Any]],
    evidence_by_claim_id: dict[str, dict[str, Any]],
    used_quotes: set[str],
    three_enabled: bool = False,
    motion_enabled: Optional[bool] = None,
    section_sync: Optional[dict[str, Any]] = None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    hint = str(section.get("visual_hint", "concept")).strip().lower()
    claim_ids = [cid for cid in (section.get("claim_ids") or []) if cid in verified_claims_by_id]
    beat_text = " ".join(w["display_text"] for w in beat_words)
    sync = section_sync or {}

    key_points = section.get("key_points") if isinstance(section.get("key_points"), list) else []
    kp_seq = sync.get("key_point_indices")
    matched_kp = kp_seq[beat_index] if isinstance(kp_seq, list) and beat_index < len(kp_seq) else None
    focus_seq = sync.get("focus_indices")
    matched_focus = focus_seq[beat_index] if isinstance(focus_seq, list) and beat_index < len(focus_seq) else None

    def _with_key_point_index(target: dict[str, Any]) -> dict[str, Any]:
        if key_points and matched_kp is not None:
            target["key_point_index"] = min(len(key_points) - 1, matched_kp)
        return target

    # 1. Validated screenshot receipt takes priority when available for this section's claim
    for cid in claim_ids:
        if cid in evidence_by_claim_id and beat_index == 0:
            ev = evidence_by_claim_id[cid]
            return (
                "evidence-shot",
                {"evidence_id": ev["evidence_id"], "claim_id": cid, "source_id": ev["source_id"]},
                {"mode": "push-in", "start_scale": 1.0, "end_scale": 1.28, "focus_box": {"x": 0.12, "y": 0.18, "width": 0.76, "height": 0.54}},
            )

    # 2. Payoff-first cold open hook on section 0 beat 0 when section has multiple beats
    if section_index == 0 and beat_index == 0 and beat_count > 1:
        cold_target: dict[str, Any] = {
            "headline": str(section.get("section_title", "")).strip() or "Key Takeaway",
            "key_point_index": min(len(key_points) - 1, matched_kp) if (key_points and matched_kp is not None) else 0,
        }
        focus_item_count = int(sync.get("focus_item_count") or 0)
        if matched_focus is not None and focus_item_count > 0:
            cold_target["focus_index"] = min(focus_item_count - 1, matched_focus)
        return (
            "cold-open-hook",
            cold_target,
            {"mode": "push-in", "start_scale": 1.0, "end_scale": 1.18, "focus_box": {"x": 0.1, "y": 0.18, "width": 0.8, "height": 0.64}},
        )

    # 3. Code / config line focus
    snippet = str(section.get("config_snippet") or section.get("code") or "")
    if snippet.strip() and (hint in {"code", "config"} or bool(section.get("code") or section.get("config_snippet"))):
        lines = snippet.split("\n")
        total_lines = len(lines)
        chunk = max(1, math.ceil(total_lines / max(1, beat_count)))
        start_line = min(total_lines, beat_index * chunk + 1)
        end_line = min(total_lines, start_line + chunk - 1)
        # Avoid focusing solely on closing braces or blank boilerplate when real code exists.
        if not any(_is_substantive_code_line(lines[idx]) for idx in range(start_line - 1, end_line)):
            substantive = [idx + 1 for idx, line in enumerate(lines[:end_line]) if _is_substantive_code_line(line)]
            if substantive:
                end_line = substantive[-1]
                start_line = max(1, min(start_line, end_line - min(chunk - 1, 3)))
        elif not _is_substantive_code_line(lines[start_line - 1]):
            for idx in range(start_line - 1, end_line):
                if _is_substantive_code_line(lines[idx]):
                    start_line = idx + 1
                    break
        return (
            "code-line-focus",
            _with_key_point_index({
                "source_field": "config_snippet" if section.get("config_snippet") else "code",
                "start_line": start_line, "end_line": end_line, "total_lines": total_lines,
            }),
            {
                "mode": "pan-focus" if beat_count > 1 else "push-in",
                "start_scale": 1.0,
                "end_scale": 1.18,
                "focus_box": {"x": 0.08, "y": round(0.15 + 0.55 * ((start_line - 1) / max(1, total_lines)), 3), "width": 0.84, "height": 0.32},
            },
        )

    # 3. Terminal step (maps step timestamps cleanly when a validated sandbox recording exists)
    recording = section.get("terminal_recording")
    recording_steps = recording.get("steps") if isinstance(recording, dict) and isinstance(recording.get("steps"), list) else None
    commands = [str(c).strip() for c in (section.get("command_list") or []) if str(c).strip()]
    term_indices = sync.get("terminal_indices")
    if recording_steps:
        step_idx = term_indices[beat_index] if isinstance(term_indices, list) and beat_index < len(term_indices) else min(len(recording_steps) - 1, beat_index)
        step_idx = min(len(recording_steps) - 1, max(0, step_idx))
        step = recording_steps[step_idx]
        target = _with_key_point_index({
            "command_index": step_idx,
            "recording_step_index": step_idx,
            "command": str(step.get("command", "")),
            "total_commands": len(recording_steps),
            "step_start_seconds": step.get("start_seconds"),
            "step_end_seconds": step.get("end_seconds"),
        })
        return (
            "terminal-step",
            target,
            {"mode": "push-in", "start_scale": 1.0, "end_scale": 1.16, "focus_box": {"x": 0.08, "y": 0.2, "width": 0.84, "height": 0.45}},
        )
    if commands and (hint == "terminal" or bool(commands)):
        cmd_idx = term_indices[beat_index] if isinstance(term_indices, list) and beat_index < len(term_indices) else min(len(commands) - 1, beat_index)
        cmd_idx = min(len(commands) - 1, max(0, cmd_idx))
        return (
            "terminal-step",
            _with_key_point_index({"command_index": cmd_idx, "command": commands[cmd_idx], "total_commands": len(commands)}),
            {"mode": "push-in", "start_scale": 1.0, "end_scale": 1.16, "focus_box": {"x": 0.08, "y": 0.2, "width": 0.84, "height": 0.45}},
        )

    # 4. Progressive diagram node reveal (only when topology is valid)
    nodes = section.get("diagram_nodes")
    if isinstance(nodes, list) and len(nodes) >= 2 and validate_diagram_topology(section)["status"] == "pass":
        diag_targets = sync.get("diagram_targets")
        if isinstance(diag_targets, list) and beat_index < len(diag_targets):
            diag_target = dict(diag_targets[beat_index])
        else:
            node_ids = [str(n.get("id", "")).strip() for n in nodes if isinstance(n, dict) and str(n.get("id", "")).strip()]
            reveal_count = max(1, math.ceil(len(node_ids) * (beat_index + 1) / max(1, beat_count)))
            revealed_nodes = node_ids[:reveal_count]
            active_node = revealed_nodes[-1] if revealed_nodes else node_ids[0]
            diag_target = {"active_node_id": active_node, "revealed_node_ids": revealed_nodes, "total_nodes": len(node_ids)}
        return (
            "diagram-reveal-node",
            diag_target,
            {"mode": "pan-focus", "start_scale": 1.0, "end_scale": 1.2, "focus_box": {"x": 0.1, "y": 0.15, "width": 0.8, "height": 0.7}},
        )

    # 5. Editorial split, benchmark chart, leaderboard, or metric scorecard
    editorial_clipping = section.get("editorial_clipping")
    if isinstance(editorial_clipping, dict) and str(editorial_clipping.get("excerpt", "")).strip():
        structured_right = (
            (section.get("benchmark_chart") or {}).get("items")
            or section.get("leaderboard_items")
            or section.get("metric_cards")
        )
        if isinstance(structured_right, list) and structured_right:
            right_items = structured_right
            using_kp_right = False
        else:
            right_items = key_points[:4] if key_points else []
            using_kp_right = bool(right_items)
        total_items = len(right_items) if isinstance(right_items, list) else 0
        target_payload: dict[str, Any] = {"total_items": total_items}
        if matched_focus is not None and total_items > 0:
            target_payload["focus_index"] = min(total_items - 1, matched_focus)
        elif not isinstance(focus_seq, list) and total_items > 0:
            target_payload["focus_index"] = min(total_items - 1, beat_index)
        if using_kp_right and key_points:
            if matched_kp is not None:
                target_payload["key_point_index"] = min(total_items - 1, matched_kp)
            elif "focus_index" in target_payload:
                target_payload["key_point_index"] = target_payload["focus_index"]
        return (
            "editorial-split",
            target_payload,
            {"mode": "pan-focus", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.08, "y": 0.16, "width": 0.84, "height": 0.68}},
        )

    def _build_focus_target(item_count: int) -> dict[str, Any]:
        payload: dict[str, Any] = {"total_items": item_count}
        if isinstance(focus_seq, list):
            if matched_focus is not None:
                payload["focus_index"] = min(item_count - 1, matched_focus)
        else:
            payload["focus_index"] = min(item_count - 1, beat_index)
        return payload

    stinger_data = section.get("stinger_data")
    if isinstance(stinger_data, dict) and str(stinger_data.get("chapter_title", "")).strip():
        return (
            "chapter-stinger",
            {"focus_index": 0, "total_items": 1},
            {"mode": "push-in", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.08, "y": 0.16, "width": 0.84, "height": 0.68}},
        )

    stat_contrast = section.get("stat_contrast")
    if isinstance(stat_contrast, dict) and str(stat_contrast.get("before_value", "")).strip() and str(stat_contrast.get("after_value", "")).strip():
        return (
            "stat-contrast",
            _build_focus_target(2),
            {"mode": "pan-focus", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.08, "y": 0.18, "width": 0.84, "height": 0.64}},
        )

    quote_wall = section.get("quote_wall")
    if isinstance(quote_wall, list) and len(quote_wall) >= 1:
        item_count = min(3, len(quote_wall))
        return (
            "quote-wall",
            _build_focus_target(item_count),
            {"mode": "pan-focus", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.08, "y": 0.18, "width": 0.84, "height": 0.64}},
        )

    scoreboard = section.get("scoreboard")
    if isinstance(scoreboard, dict) and isinstance(scoreboard.get("rounds"), list) and scoreboard["rounds"]:
        item_count = min(5, len(scoreboard["rounds"]))
        return (
            "scoreboard-round",
            _build_focus_target(item_count),
            {"mode": "pan-focus", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.08, "y": 0.16, "width": 0.84, "height": 0.68}},
        )

    metaphor = section.get("metaphor")
    if isinstance(metaphor, dict) and str(metaphor.get("headline", "")).strip():
        m_kind = str(metaphor.get("kind") or "").strip().lower()
        m_items = [str(x).strip() for x in (metaphor.get("items") or []) if str(x).strip()]
        if m_kind == "ratio_strip":
            metaphor_count = max(2, min(8, int(metaphor.get("ratio_total") or len(m_items) or 5)))
        elif m_kind == "replaces_crossing":
            metaphor_count = 2
        else:
            metaphor_count = 1
        return (
            "visual-metaphor",
            _build_focus_target(metaphor_count),
            {"mode": "push-in", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.1, "y": 0.18, "width": 0.8, "height": 0.64}},
        )

    benchmark_chart = section.get("benchmark_chart")
    if isinstance(benchmark_chart, dict) and isinstance(benchmark_chart.get("items"), list) and len(benchmark_chart["items"]) >= 2:
        item_count = len(benchmark_chart["items"])
        return (
            "benchmark-bar",
            _build_focus_target(item_count),
            {"mode": "pan-focus", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.1, "y": 0.18, "width": 0.8, "height": 0.64}},
        )

    leaderboard_items = section.get("leaderboard_items")
    if isinstance(leaderboard_items, list) and len(leaderboard_items) >= 2:
        item_count = len(leaderboard_items)
        return (
            "leaderboard-row",
            _build_focus_target(item_count),
            {"mode": "pan-focus", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.1, "y": 0.18, "width": 0.8, "height": 0.64}},
        )

    metric_cards = section.get("metric_cards")
    if isinstance(metric_cards, list) and len(metric_cards) >= 2:
        item_count = len(metric_cards)
        return (
            "metric-card",
            _build_focus_target(item_count),
            {"mode": "pan-focus", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.1, "y": 0.18, "width": 0.8, "height": 0.64}},
        )

    # 5b. Comparison or table row focus
    comparisons = section.get("comparison_items")
    table_rows = section.get("table_rows")
    if (isinstance(comparisons, list) and len(comparisons) >= 2) or (isinstance(table_rows, list) and table_rows):
        item_count = len(comparisons) if isinstance(comparisons, list) and comparisons else len(table_rows)
        return (
            "compare-row",
            _with_key_point_index(_build_focus_target(item_count)),
            {"mode": "pan-focus", "start_scale": 1.0, "end_scale": 1.15, "focus_box": {"x": 0.1, "y": 0.2, "width": 0.8, "height": 0.5}},
        )

    # A full-screen card would replace the very objects the narration is introducing.
    motion_scene = _resolve_motion_scene_for_section(
        section, section_index=section_index, beat_index=beat_index, beat_count=beat_count,
        three_enabled=three_enabled, motion_enabled=motion_enabled,
    )
    allow_card = not motion_scene and not sync.get("spoken_series") and not section.get("device_demo")
    beat_numbers = visual_stat_tokens(beat_text) if allow_card else []
    if beat_numbers and claim_ids:
        matched_stat: Optional[tuple[str, str]] = None
        for cid in claim_ids:
            claim = verified_claims_by_id.get(cid)
            if not isinstance(claim, dict):
                continue
            claim_numbers = set(visual_stat_tokens(str(claim.get("text") or "")))
            if "supports" in claim:
                claim_numbers.intersection_update(
                    tok for s in claim.get("supports") or [] if isinstance(s, dict)
                    for tok in numeric_tokens(str(s.get("excerpt") or ""))
                )
            backed = [tok for tok in beat_numbers if tok in claim_numbers]
            if backed:
                chosen = next((tok for tok in backed if " " in tok), backed[0])
                matched_stat = (cid, chosen)
                break
        if matched_stat is not None:
            matched_cid, matched_val = matched_stat
            return (
                "kinetic-stat",
                {"stat_value": matched_val, "claim_id": matched_cid},
                {"mode": "push-in", "start_scale": 1.0, "end_scale": 1.22, "focus_box": {"x": 0.15, "y": 0.22, "width": 0.7, "height": 0.56}},
            )

    # Only feature a passage actually spoken here. Retain the original evidence bytes.
    if allow_card and beat_index == beat_count - 1 and beat_count > 1:
        spoken = " ".join(beat_text.casefold().split())
        for cid in claim_ids:
            for support in verified_claims_by_id[cid].get("supports") or []:
                if not isinstance(support, dict) or not support.get("source_id"):
                    continue
                quote = _fit_quote_excerpt(str(support.get("excerpt") or ""))
                plain = " ".join(quote.replace("**", "").casefold().split())
                if len(plain.split()) < 4 or plain in used_quotes or plain not in spoken:
                    continue
                used_quotes.add(plain)
                return (
                    "quote-card",
                    {"quote_text": quote, "source_id": support["source_id"], "claim_id": cid},
                    {"mode": "push-in", "start_scale": 1.0, "end_scale": 1.14, "focus_box": {"x": 0.12, "y": 0.2, "width": 0.76, "height": 0.6}},
                )

    # 8. Cold open hook on section 0 beat 0
    if section_index == 0 and beat_index == 0:
        return (
            "cold-open-hook",
            {"headline": str(section.get("section_title", "")).strip() or "Key Takeaway", "key_point_index": 0},
            {"mode": "push-in", "start_scale": 1.0, "end_scale": 1.18, "focus_box": {"x": 0.1, "y": 0.18, "width": 0.8, "height": 0.64}},
        )

    # 8b. Reviewed 2D/2.5D motion-graphics or opt-in 3D architecture scene
    if motion_scene:
        motion_target: dict[str, Any] = {
            "motion_variant": motion_scene,
            "three_pilot_enabled": three_enabled and motion_scene == THREE_PILOT_SCENE,
            "total_key_points": len(key_points),
        }
        if matched_kp is not None and key_points:
            motion_target["key_point_index"] = min(len(key_points) - 1, matched_kp)
        elif key_points:
            motion_target["key_point_index"] = min(len(key_points) - 1, beat_index)
        else:
            motion_target["key_point_index"] = 0
        return (
            motion_scene,
            motion_target,
            {"mode": "push-in", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.08, "y": 0.14, "width": 0.84, "height": 0.72}},
        )

    # 9. Default concept focus with narration-synced or overview key_point_index
    concept_target: dict[str, Any] = {"total_key_points": len(key_points)}
    if isinstance(kp_seq, list):
        if matched_kp is not None and key_points:
            concept_target["key_point_index"] = min(len(key_points) - 1, matched_kp)
    elif key_points:
        concept_target["key_point_index"] = min(len(key_points) - 1, beat_index)
    else:
        concept_target["key_point_index"] = 0
    return (
        "concept-focus",
        concept_target,
        {"mode": "push-in", "start_scale": 1.0, "end_scale": MAX_CAMERA_SCALE, "focus_box": {"x": 0.1, "y": 0.16, "width": 0.8, "height": 0.68}},
    )


def _continuous_beat_camera(
    camera_motion: dict[str, Any],
    *,
    beat_index: int,
    beat_count: int,
) -> dict[str, Any]:
    """Spread subtle section push-in monotonically across beats so boundaries stay continuous."""
    count = max(1, int(beat_count))
    span = MAX_CAMERA_SCALE - 1.0
    result = dict(camera_motion)
    result["mode"] = "pan-focus" if str(camera_motion.get("mode") or "") == "pan-focus" else "push-in"
    result["start_scale"] = round(1.0 + span * (beat_index / count), 4)
    result["end_scale"] = round(1.0 + span * ((beat_index + 1) / count), 4)
    return result


def plan_beat_sheet(
    script: dict[str, Any],
    prepared_tts: Optional[dict[str, Any]] = None,
    *,
    verified_claims: Optional[list[dict[str, Any]]] = None,
    evidence_manifests: Optional[list[dict[str, Any]]] = None,
    draft: bool = False,
    spine_template: str = "",
    stinger_duration_seconds: Optional[float] = None,
    topic: str = "",
    three_pilot_enabled: bool = False,
    motion_enabled: Optional[bool] = None,
) -> dict[str, Any]:
    """Plan deterministic 3-8s visual beats bound to 0-based word/token index ranges."""
    if not isinstance(script, dict) or not isinstance(script.get("sections"), list) or not script["sections"]:
        raise BeatContractError("empty_script_sections")

    # Generated script and section fields cannot grant request permission.
    three_enabled = three_pilot_enabled is True
    spine = str(spine_template or script.get("spine_template") or "").strip().lower()
    if spine and spine not in NARRATIVE_SPINE_SPECS:
        raise BeatContractError("invalid_spine_template")

    stinger_sec = 0.0 if stinger_duration_seconds is None else float(stinger_duration_seconds)
    cold_open_report = validate_cold_open(script["sections"], stinger_duration_seconds=stinger_sec)

    claims_list = verified_claims if isinstance(verified_claims, list) else []
    claims_by_id = {
        str(c["claim_id"]): c
        for c in claims_list
        if isinstance(c, dict) and isinstance(c.get("claim_id"), str)
    }
    from .evidence import preview_receipt_matches
    evidence_by_claim: dict[str, dict[str, Any]] = {}
    for ev in evidence_manifests or []:
        if draft and isinstance(ev, dict) and preview_receipt_matches(ev, claims_by_id.get(ev.get("claim_id"))):
            evidence_by_claim[ev["claim_id"]] = ev

    prepared_sections = (
        prepared_tts.get("sections", [])
        if isinstance(prepared_tts, dict) and isinstance(prepared_tts.get("sections"), list)
        else []
    )

    section_plans: list[dict[str, Any]] = []
    used_quotes: set[str] = set()
    all_beat_durations: list[float] = []

    for sec_idx, section in enumerate(script["sections"]):
        if not isinstance(section, dict) or not isinstance(section.get("text"), str) or not section["text"].strip():
            raise BeatContractError("invalid_script_section")
        section_id = str(section.get("id") or f"section_{sec_idx + 1}").strip()
        display_text = section["text"].strip()

        prep_sec = None
        if sec_idx < len(prepared_sections) and isinstance(prepared_sections[sec_idx], dict) and prepared_sections[sec_idx].get("id") == section_id:
            prep_sec = prepared_sections[sec_idx]
        else:
            for candidate in prepared_sections:
                if isinstance(candidate, dict) and candidate.get("id") == section_id:
                    prep_sec = candidate
                    break

        if isinstance(prep_sec, dict) and "words" in prep_sec and "pronunciation_mappings" in prep_sec:
            try:
                validated_prep = validate_prepared_spoken_section(deepcopy(prep_sec), expected_display_text=display_text)
            except SpeechContractError as exc:
                raise BeatContractError(str(exc)) from None
        else:
            spoken_override = prep_sec.get("text") if isinstance(prep_sec, dict) and isinstance(prep_sec.get("text"), str) else None
            try:
                validated_prep = prepare_spoken_section(
                    section_id,
                    display_text,
                    prepared_text=spoken_override,
                    glossary=COMMAND_PRONUNCIATIONS,
                )
            except SpeechContractError as exc:
                raise BeatContractError(str(exc)) from None

        words = validated_prep["words"]
        word_count = len(words)
        if word_count < 1:
            raise BeatContractError("empty_section_words")

        raw_dur = section.get("duration_seconds", 8.0)
        if isinstance(raw_dur, bool) or not isinstance(raw_dur, (int, float)) or not math.isfinite(raw_dur) or raw_dur <= 0:
            raw_dur = 8.0
        section_duration = float(max(MIN_BEAT_SECONDS, raw_dur))

        explicit_hold_reason = str(section.get("hold_reason") or "").strip() or None
        has_dense_code = bool(
            (isinstance(section.get("code"), str) and len(section["code"].strip().splitlines()) >= 6)
            or (isinstance(section.get("config_snippet"), str) and len(section["config_snippet"].strip().splitlines()) >= 6)
        )
        beat_count = _choose_section_beat_count(
            section_duration,
            word_count,
            is_dense_code=bool(has_dense_code and explicit_hold_reason and section_duration <= MAX_CODE_HOLD_SECONDS),
        )

        section_claim_ids = [cid for cid in (section.get("claim_ids") or []) if isinstance(cid, str) and cid.strip()]
        is_dense_code_hold = bool(has_dense_code and explicit_hold_reason and section_duration <= MAX_CODE_HOLD_SECONDS)
        max_allowed = float(MAX_CODE_HOLD_SECONDS if is_dense_code_hold else MAX_BEAT_SECONDS)
        word_spans = _partition_words_into_beats(
            words,
            section_duration,
            beat_count,
            max_beat_seconds=max_allowed,
        )
        beat_count = len(word_spans)
        beat_texts = [
            " ".join(str(w.get("display_text") or w.get("text") or "") for w in words[ws : we + 1])
            for ws, we in word_spans
        ]
        section_sync, section_sync_stats = _precompute_section_beat_sync(
            section,
            beat_texts,
            section_index=sec_idx,
            three_enabled=three_enabled,
            motion_enabled=motion_enabled,
        )

        section_sync["spoken_series"] = bool(spoken_label_ranges(section.get("key_points") or [], words))

        # Allocate beat durations proportionally to spoken sentence lengths when splits fall on punctuation;
        # otherwise use even pacing across the section so single-sentence pacing stays uniform.
        split_at_punctuation = beat_count > 1 and any(
            str(words[we].get("display_text") or words[we].get("text") or "").strip().endswith((".", "?", "!", ";", ":"))
            for _, we in word_spans[:-1]
        )
        if split_at_punctuation:
            word_shares = [float(max(1, we - ws + 1)) / float(max(1, word_count)) for ws, we in word_spans]
            char_lengths = [float(max(1, len(bt.strip()))) for bt in beat_texts]
            total_chars = sum(char_lengths) or 1.0
            char_shares = [cl / total_chars for cl in char_lengths]
            beat_durs = [section_duration * (0.5 * ws_ + 0.5 * cs_) for ws_, cs_ in zip(word_shares, char_shares)]
        else:
            beat_durs = [section_duration / float(max(1, beat_count)) for _ in range(beat_count)]
        min_allowed = min(MIN_BEAT_SECONDS, section_duration / max(1, beat_count))
        for _ in range(beat_count + 2):
            excess = 0.0
            flex_indices: list[int] = []
            for idx, dur in enumerate(beat_durs):
                if dur > max_allowed:
                    excess += dur - max_allowed
                    beat_durs[idx] = max_allowed
                elif dur < min_allowed:
                    excess -= min_allowed - dur
                    beat_durs[idx] = min_allowed
                else:
                    flex_indices.append(idx)
            if abs(excess) <= 1e-6 or not flex_indices:
                break
            flex_total = sum(beat_durs[idx] for idx in flex_indices) or float(len(flex_indices))
            for idx in flex_indices:
                share = beat_durs[idx] / flex_total if flex_total > 0 else 1.0 / len(flex_indices)
                beat_durs[idx] += excess * share

        running_sec = 0.0
        beats: list[dict[str, Any]] = []
        for b_idx, (w_start, w_end) in enumerate(word_spans):
            beat_words = words[w_start : w_end + 1]
            word_ids = [w["word_id"] for w in beat_words]

            b_start_sec = round(running_sec, 6)
            if b_idx == beat_count - 1:
                b_end_sec = round(section_duration, 6)
            else:
                b_end_sec = round(min(section_duration, running_sec + beat_durs[b_idx]), 6)
            running_sec = float(b_end_sec)
            b_dur_sec = round(b_end_sec - b_start_sec, 6)

            beat_type, focal_target, camera_motion = _select_beat_type_and_focus(
                section,
                section_index=sec_idx,
                beat_index=b_idx,
                beat_count=beat_count,
                beat_words=beat_words,
                verified_claims_by_id=claims_by_id,
                evidence_by_claim_id=evidence_by_claim,
                used_quotes=used_quotes,
                three_enabled=three_enabled,
                motion_enabled=motion_enabled,
                section_sync=section_sync,
            )
            camera_motion = _continuous_beat_camera(
                camera_motion,
                beat_index=b_idx,
                beat_count=beat_count,
            )

            hold_reason = None
            requires_review_hold = False
            if b_dur_sec > MAX_BEAT_SECONDS:
                if b_dur_sec <= MAX_CODE_HOLD_SECONDS and (explicit_hold_reason or beat_type == "code-line-focus"):
                    hold_reason = explicit_hold_reason or "dense_code_reading_hold: multi-line snippet requires extended hold for legibility"
                    requires_review_hold = True
                else:
                    raise BeatContractError("beat_exceeds_max_hold_without_reason")

            all_beat_durations.append(b_dur_sec)
            beats.append({
                "beat_id": f"{section_id}_beat_{b_idx}",
                "section_id": section_id,
                "beat_index": b_idx,
                "beat_type": beat_type,
                "scene": beat_type,
                "visual_intent": beat_type,
                "word_start_index": w_start,
                "word_end_index": w_end,
                "start_word_id": words[w_start]["word_id"],
                "end_word_id": words[w_end]["word_id"],
                "word_ids": word_ids,
                "target_start_seconds": b_start_sec,
                "target_end_seconds": b_end_sec,
                "target_duration_seconds": b_dur_sec,
                "estimated_duration_seconds": b_dur_sec,
                "claim_ids": list(section_claim_ids),
                "focal_target": focal_target,
                "camera_motion": camera_motion,
                "requires_review_hold": requires_review_hold,
                "hold_reason": hold_reason,
            })

        section_hint = str(section.get("visual_hint", "concept")).strip().lower() or "concept"
        topology_report = validate_diagram_topology(section, topic=topic or str(script.get("title", "")))
        has_diagram_beats = any(b.get("beat_type") == "diagram-reveal-node" for b in beats)
        explicit_diagram_mode = str(section.get("diagram_mode", "")).strip().lower()
        diagram_mode = (
            explicit_diagram_mode if explicit_diagram_mode in {"animated_graph", "static_asset"}
            else ("animated_graph" if has_diagram_beats and topology_report["status"] == "pass" else None)
        )
        layout_variants = ("split-signals", "spotlight-grid", "step-timeline")
        cue = f"{section_hint} {section.get('section_title') or ''}".lower()
        if re.search(r"\b(recover\w*|sequence|timeline|workflow|stages?|steps?|process|phases?|rollout)\b", cue):
            preferred_layout = "step-timeline"
        elif (section.get("comparison_items") or len(section.get("key_points") or []) >= 4
              or re.search(r"\b(compar\w*|versus|vs|trade.offs?|architecture|options|alternatives|layers)\b", cue)):
            preferred_layout = "spotlight-grid"
        else:
            preferred_layout = "split-signals"
        explicit_layout = str(section.get("layout_variant", "")).strip().lower()
        layout_variant = explicit_layout if explicit_layout in layout_variants else preferred_layout
        planned_motion_scene = next(
            (b["beat_type"] for b in beats if b.get("beat_type") in VALID_MOTION_SCENES),
            None,
        )
        sec_three_flag = any(b["scene"] == THREE_PILOT_SCENE for b in beats)

        section_plans.append({
            "section_id": section_id,
            "section_index": sec_idx,
            "section_title": str(section.get("section_title") or f"Part {sec_idx + 1}").strip(),
            "visual_hint": section_hint,
            "layout_variant": layout_variant,
            **({"diagram_mode": diagram_mode} if diagram_mode else {}),
            **({"motion_scene": planned_motion_scene} if planned_motion_scene else {}),
            **({"three_pilot_enabled": True} if sec_three_flag else {}),
            "word_count": word_count,
            "target_duration_seconds": section_duration,
            "sync_mode": BEATS_SYNC_MODE,
            "visual_sync": section_sync_stats,
            "substantive_anchor": check_substantive_anchor(section, verified_claims=claims_list),
            "banned_prose_lint": lint_banned_prose(display_text, section=section, verified_claims=claims_list),
            "diagram_topology": topology_report,
            "beats": beats,
        })

    if three_enabled and motion_enabled is not False and not any(plan_sec.get("three_pilot_enabled") for plan_sec in section_plans):
        eligible_scenes = {"concept-focus", "motion-request-flow", "motion-worker-scale", "motion-failure-recovery"}
        candidates = [
            (
                0 if plan_sec.get("visual_hint") == "motion" else 1,
                0 if plan_sec.get("section_index", 0) > 0 else 1,
                plan_sec.get("section_index", 0),
                plan_sec,
            )
            for plan_sec in section_plans
            if (plan_sec.get("visual_hint") in {"architecture", "motion"}
                or re.search(r"\b(architecture|lifecycle|pipeline|network|routing|cluster|queue|queues|workers|nodes)\b",
                             " ".join([plan_sec.get("section_title", ""), *map(str, script["sections"][plan_sec["section_index"]].get("key_points") or [])]), re.I))
            and any(
                b.get("beat_type") in eligible_scenes
                and float(b.get("target_duration_seconds", 0.0)) + 0.35 <= MAX_AUTO_THREE_PILOT_SECONDS
                for b in plan_sec.get("beats", [])
            )
        ]
        if candidates:
            candidates.sort(key=lambda item: (item[0], item[1], item[2]))
            chosen = candidates[0][3]
            src_section = script["sections"][chosen["section_index"]]
            key_points = src_section.get("key_points") if isinstance(src_section.get("key_points"), list) else []
            for b in chosen["beats"]:
                if (
                    b.get("beat_type") in eligible_scenes
                    and float(b.get("target_duration_seconds", 0.0)) + 0.35 <= MAX_AUTO_THREE_PILOT_SECONDS
                ):
                    kp_idx = min(max(0, len(key_points) - 1), b.get("beat_index", 0)) if key_points else 0
                    b["beat_type"] = THREE_PILOT_SCENE
                    b["scene"] = THREE_PILOT_SCENE
                    b["visual_intent"] = THREE_PILOT_SCENE
                    b["focal_target"] = {
                        "motion_variant": THREE_PILOT_SCENE,
                        "three_pilot_enabled": True,
                        "key_point_index": kp_idx,
                        "total_key_points": len(key_points),
                    }
                    break
            chosen["three_pilot_enabled"] = True
            chosen["motion_scene"] = THREE_PILOT_SCENE

    if three_enabled:
        def _demote_auto_three_beat(sec_idx: int, beat: dict[str, Any]) -> None:
            src_sec = script["sections"][sec_idx]
            sec_hint = str(src_sec.get("visual_hint", "concept")).strip().lower()
            cue = f"{src_sec.get('section_title', '')} {sec_hint} {src_sec.get('text', '')}"
            fallback_2d = _infer_2d_motion_variant(cue)
            beat["beat_type"] = fallback_2d
            beat["scene"] = fallback_2d
            beat["visual_intent"] = fallback_2d
            target = beat.get("focal_target")
            if isinstance(target, dict):
                target.pop("three_pilot_enabled", None)
                target["motion_variant"] = fallback_2d

        def _reconcile_section_three_meta(plan_sec: dict[str, Any]) -> None:
            beats_list = plan_sec.get("beats", [])
            has_three = any(b.get("scene") == THREE_PILOT_SCENE for b in beats_list)
            first_motion = next(
                (b.get("beat_type") for b in beats_list if b.get("beat_type") in VALID_MOTION_SCENES),
                None,
            )
            if has_three:
                plan_sec["three_pilot_enabled"] = True
                plan_sec["motion_scene"] = THREE_PILOT_SCENE
            else:
                plan_sec.pop("three_pilot_enabled", None)
                if first_motion:
                    plan_sec["motion_scene"] = first_motion
                else:
                    plan_sec.pop("motion_scene", None)

        auto_candidates: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
        for plan_sec in section_plans:
            sec_idx = plan_sec["section_index"]
            explicit_sec_scene = str(script["sections"][sec_idx].get("motion_scene") or "").strip().lower()
            if explicit_sec_scene == THREE_PILOT_SCENE:
                continue
            for b in plan_sec.get("beats", []):
                if b.get("scene") == THREE_PILOT_SCENE:
                    auto_candidates.append((sec_idx, plan_sec, b))

        if auto_candidates:
            if len(auto_candidates) > 2:
                mid = len(auto_candidates) // 2
                ordered = [auto_candidates[0], auto_candidates[mid]] + [
                    item for idx, item in enumerate(auto_candidates) if idx not in (0, mid)
                ]
            else:
                ordered = list(auto_candidates)

            used_sec = 0.0
            kept_ids: set[str] = set()
            for sec_idx, plan_sec, b in ordered:
                beat_sec = float(b.get("target_duration_seconds", 0.0)) + 0.35
                if len(kept_ids) < 2 and used_sec + beat_sec <= MAX_AUTO_THREE_PILOT_SECONDS:
                    used_sec += beat_sec
                    kept_ids.add(b["beat_id"])
            touched: dict[int, dict[str, Any]] = {}
            for sec_idx, plan_sec, b in auto_candidates:
                if b["beat_id"] not in kept_ids:
                    _demote_auto_three_beat(sec_idx, b)
                    touched[sec_idx] = plan_sec
            for plan_sec in touched.values():
                _reconcile_section_three_meta(plan_sec)

    median_sec = round(float(statistics.median(all_beat_durations)), 6) if all_beat_durations else 0.0
    max_sec = round(max(all_beat_durations), 6) if all_beat_durations else 0.0
    min_sec = round(min(all_beat_durations), 6) if all_beat_durations else 0.0

    sheet = {
        "schema_version": BEATS_SCHEMA_VERSION,
        "planner_version": BEATS_PLANNER_VERSION,
        "beats_version": BEATS_PLANNER_VERSION,
        "house_style_version": HOUSE_STYLE_VERSION,
        "spine_template": spine or None,
        "sync_mode": BEATS_SYNC_MODE,
        "cold_open": cold_open_report,
        "stinger": {
            "enabled": stinger_sec > 0.0,
            "duration_seconds": round(stinger_sec, 4),
            "placement": "after_cold_open" if stinger_sec > 0.0 else "none",
        },
        "summary": {
            "total_sections": len(section_plans),
            "total_beats": len(all_beat_durations),
            "min_beat_seconds": min_sec,
            "median_beat_seconds": median_sec,
            "median_beat_duration_seconds": median_sec,
            "max_beat_seconds": max_sec,
            "sync_mode": BEATS_SYNC_MODE,
            "matched_beats": sum(int((s.get("visual_sync") or {}).get("matched_beats", 0)) for s in section_plans),
            "overview_beats": sum(int((s.get("visual_sync") or {}).get("overview_beats", 0)) for s in section_plans),
            "fallback_beats": sum(int((s.get("visual_sync") or {}).get("fallback_beats", 0)) for s in section_plans),
        },
        "script_sha256": _canonical_sha256(script),
        "prepared_tts_sha256": _canonical_sha256(prepared_tts) if isinstance(prepared_tts, dict) else None,
        "sections": section_plans,
    }
    return validate_beat_sheet(sheet, script=script, prepared_tts=prepared_tts)


def validate_beat_sheet(
    sheet: Any,
    *,
    script: Optional[dict[str, Any]] = None,
    prepared_tts: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Validate a beat sheet contract (word-range partition, claim refs, hold bounds, median <= 6s)."""
    if (
        not isinstance(sheet, dict)
        or type(sheet.get("schema_version")) is not int
        or sheet["schema_version"] != BEATS_SCHEMA_VERSION
        or sheet.get("planner_version") != BEATS_PLANNER_VERSION
        or sheet.get("house_style_version") != HOUSE_STYLE_VERSION
        or not isinstance(sheet.get("sections"), list)
        or not sheet["sections"]
    ):
        raise BeatContractError("invalid_beat_sheet_schema")

    spine = sheet.get("spine_template")
    if spine is not None and (not isinstance(spine, str) or spine not in NARRATIVE_SPINE_SPECS):
        raise BeatContractError("invalid_beat_sheet_spine")

    stinger = sheet.get("stinger")
    if not isinstance(stinger, dict):
        raise BeatContractError("invalid_beat_sheet_stinger")
    stinger_dur = stinger.get("duration_seconds", 0.0)
    if (
        isinstance(stinger_dur, bool)
        or not isinstance(stinger_dur, (int, float))
        or not math.isfinite(stinger_dur)
        or stinger_dur < 0.0
        or stinger_dur > MAX_STINGER_SECONDS
    ):
        raise BeatContractError("stinger_exceeds_one_second")

    script_sections = script.get("sections", []) if isinstance(script, dict) and isinstance(script.get("sections"), list) else None
    if script_sections is not None and len(script_sections) != len(sheet["sections"]):
        raise BeatContractError("beat_sheet_section_count_mismatch")

    prepared_sections = (
        prepared_tts.get("sections", [])
        if isinstance(prepared_tts, dict) and isinstance(prepared_tts.get("sections"), list)
        else None
    )

    durations: list[float] = []
    non_review_durations: list[float] = []

    for sec_idx, sec_plan in enumerate(sheet["sections"]):
        if not isinstance(sec_plan, dict) or sec_plan.get("section_index") != sec_idx:
            raise BeatContractError("invalid_beat_section_plan")
        sec_id = sec_plan.get("section_id")
        word_count = sec_plan.get("word_count")
        beats = sec_plan.get("beats")
        if (
            not isinstance(sec_id, str)
            or not sec_id
            or type(word_count) is not int
            or word_count < 1
            or not isinstance(beats, list)
            or not beats
        ):
            raise BeatContractError("invalid_beat_section_plan")

        allowed_claims: Optional[set[str]] = None
        if script_sections is not None:
            script_sec = script_sections[sec_idx]
            if script_sec.get("id") and script_sec.get("id") != sec_id:
                raise BeatContractError("beat_section_id_mismatch")
            allowed_claims = set(script_sec.get("claim_ids") or [])

        expected_words: Optional[list[dict[str, Any]]] = None
        if prepared_sections is not None and sec_idx < len(prepared_sections):
            prep_sec = prepared_sections[sec_idx]
            if isinstance(prep_sec, dict) and isinstance(prep_sec.get("words"), list):
                expected_words = prep_sec["words"]
                if len(expected_words) != word_count:
                    raise BeatContractError("beat_word_count_mismatch")

        w_cursor = 0
        for b_idx, beat in enumerate(beats):
            if not isinstance(beat, dict) or beat.get("beat_index") != b_idx or beat.get("section_id") != sec_id:
                raise BeatContractError("invalid_beat_entry")
            beat_type = beat.get("beat_type")
            if beat_type not in VALID_BEAT_TYPES:
                raise BeatContractError("invalid_beat_type")
            w_start = beat.get("word_start_index")
            w_end = beat.get("word_end_index")
            word_ids = beat.get("word_ids")
            if (
                type(w_start) is not int
                or type(w_end) is not int
                or w_start != w_cursor
                or w_end < w_start
                or w_end >= word_count
                or not isinstance(word_ids, list)
                or len(word_ids) != (w_end - w_start + 1)
                or beat.get("start_word_id") != word_ids[0]
                or beat.get("end_word_id") != word_ids[-1]
            ):
                raise BeatContractError("invalid_beat_word_range")

            if expected_words is not None:
                expected_slice_ids = [expected_words[i]["word_id"] for i in range(w_start, w_end + 1)]
                if word_ids != expected_slice_ids:
                    raise BeatContractError("beat_word_id_mismatch")

            claim_ids = beat.get("claim_ids")
            if not isinstance(claim_ids, list) or any(not isinstance(c, str) or not c for c in claim_ids):
                raise BeatContractError("invalid_beat_claim_ids")
            if allowed_claims is not None and not set(claim_ids).issubset(allowed_claims):
                raise BeatContractError("dangling_beat_claim_reference")

            dur = beat.get("estimated_duration_seconds") if "estimated_duration_seconds" in beat else beat.get("target_duration_seconds")
            if isinstance(dur, bool) or not isinstance(dur, (int, float)) or not math.isfinite(dur) or dur <= 0:
                raise BeatContractError("invalid_beat_duration")
            dur_f = float(dur)
            hold_reason = beat.get("hold_reason")
            requires_review_hold = beat.get("requires_review_hold") is True or bool(isinstance(hold_reason, str) and hold_reason.strip())
            if dur_f > MAX_BEAT_SECONDS:
                if (
                    dur_f > MAX_CODE_HOLD_SECONDS
                    or not requires_review_hold
                    or not isinstance(hold_reason, str)
                    or not hold_reason.strip()
                ):
                    raise BeatContractError("beat_exceeds_max_hold_without_reason")
            else:
                non_review_durations.append(dur_f)
            durations.append(dur_f)
            w_cursor = w_end + 1

        if w_cursor != word_count:
            raise BeatContractError("incomplete_beat_word_partition")

    if non_review_durations and statistics.median(non_review_durations) > MAX_MEDIAN_BEAT_SECONDS:
        raise BeatContractError("median_beat_duration_exceeds_limit")

    return sheet
