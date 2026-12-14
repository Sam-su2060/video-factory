"""Stage 0 request classification, multi-angle query planning, and architect evidence brief (stdlib only).

Deterministically classifies incoming video topics into editorial categories
(model release, tool/framework, comparison, incident analysis, or technical
explainer), derives default spine/recency/focus settings when the caller did
not explicitly override them, plans multi-angle web research queries, and
distills fetched research claims into a compact brief for the architect pass.
"""
from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import urlsplit

INTAKE_SCHEMA_VERSION = 1
INTAKE_CLASSIFIER_VERSION = "intake-v1"

REQUEST_CATEGORIES: dict[str, dict[str, Any]] = {
    "model_release": {
        "spine": "release_explainer",
        "recency_days": 30,
        "visual_focus": "editorial",
        "theme_palette": "editorial-obsidian",
        "angle_template": (
            "Contrast the official launch positioning for '{subject}' against actual benchmark scores, "
            "pricing/speed trade-offs, and model-card or safety-testing caveats."
        ),
    },
    "tool_or_framework": {
        "spine": "walkthrough",
        "recency_days": 90,
        "visual_focus": "",
        "theme_palette": "midnight-cyan",
        "angle_template": (
            "Show what '{subject}' changes in practitioner workflows, verified capabilities/commands, "
            "and concrete setup limits or failure modes."
        ),
    },
    "head_to_head_comparison": {
        "spine": "comparison",
        "recency_days": 60,
        "visual_focus": "tables",
        "theme_palette": "editorial-obsidian",
        "angle_template": (
            "Compare the contenders in '{subject}' across measurable benchmarks, cost/latency trade-offs, "
            "and when each choice actually wins."
        ),
    },
    "incident_analysis": {
        "spine": "incident_analysis",
        "recency_days": 30,
        "visual_focus": "editorial",
        "theme_palette": "amber-incident",
        "angle_template": (
            "Trace the timeline, verified blast radius, root cause, and concrete remediation for '{subject}'."
        ),
    },
    "technical_explainer": {
        "spine": "how_it_works",
        "recency_days": 0,
        "visual_focus": "",
        "theme_palette": "teal-frost",
        "angle_template": (
            "Explain the core mechanism of '{subject}' through one concrete problem, implementation path, "
            "failure mode, and practical remedy."
        ),
    },
}

_DIRECTIVE_PREFIX_RE = re.compile(
    r"^\s*(?:create|make|produce|generate|design|build|write|record|craft)\b.*?\b"
    r"(?:explainer|video|walkthrough|tutorial|guide|short|clip|reel)\b\s*"
    r"(?:titled|about|on|covering|for|:)?\s*",
    re.IGNORECASE,
)
_DURATION_RE = re.compile(
    r"\b(?:a\s+)?\d+(?:\.\d+)?\s*(?:min(?:ute)?s?|sec(?:ond)?s?)\b",
    re.IGNORECASE,
)

_INCIDENT_RE = re.compile(
    r"\b(?:cve-\d{4}-\d+|outage|breach|incident|postmortem|post-mortem|vulnerability|zero-day|"
    r"exploit|ransomware|compromise|downtime|root\s+cause|refus(?:ed|al|als|ing)|"
    r"shut\s+down|shutdown|guardrails?|kill[- ]?switch|false[- ]?positives?|"
    r"safety\s+(?:classifier|filter|tripwire|block)|aborted|crash(?:ed|ing))\b",
    re.IGNORECASE,
)
_COMPARISON_RE = re.compile(
    r"\b(?:vs\.?|versus|compared\s+to|comparison|head-to-head|alternative\s+to|better\s+than|"
    r"benchmarks?\s+against)\b",
    re.IGNORECASE,
)
_MODEL_RELEASE_RE = re.compile(
    r"\b(?:new\s+(?:model|release|version|weights)|model\s+card|model\s+release|launch(?:ed|es|ing)?|"
    r"announc(?:ed|es|ing)|gemini|claude|gpt-\d|llama|mistral|deepseek|qwen|grok|sonnet|opus|haiku|"
    r"o[134]-?(?:mini|pro)?|frontier\s+safety|reasoning\s+model|multimodal\s+model)\b",
    re.IGNORECASE,
)
_TOOL_FRAMEWORK_RE = re.compile(
    r"\b(?:cli|sdk|framework|library|package|plugin|mcp|server|agent\s+skill|tool|n8n|terraform|"
    r"ansible|kubernetes|docker|podman|remotion|langgraph|langchain|playwright|cursor|codex|claude\s+code|"
    r"openclaw|v\d+\.\d+)\b",
    re.IGNORECASE,
)


def extract_clean_subject(topic: str) -> str:
    """Strip production directives, durations, and trailing brief metadata from a topic string."""
    text = str(topic or "").strip()
    text = re.split(r"\b(?:audience|tone|brand|style|format|voice)\s*:", text, maxsplit=1, flags=re.IGNORECASE)[0].strip()
    match = re.search(r'titled\s*["“]([^"”]+)["”]', text, re.IGNORECASE) or re.search(
        r'["“]([^"”]{3,})["”]', text
    )
    if match:
        return match.group(1).strip()
    text = _DIRECTIVE_PREFIX_RE.sub("", text)
    text = _DURATION_RE.sub("", text)
    text = re.sub(r'^[\s"“”:.\-]+', "", text).strip()
    return text or str(topic or "").strip()


def _build_research_queries(category: str, subject: str) -> list[dict[str, str]]:
    clean = " ".join(subject.split())[:160] or "topic"
    if category == "model_release":
        specs = [
            ("official_announcement", f"{clean} official announcement model card"),
            ("benchmarks_and_pricing", f"{clean} benchmarks pricing tokens speed comparison"),
            ("independent_critique", f"{clean} safety evaluation review limitations"),
        ]
    elif category == "head_to_head_comparison":
        vs_parts = [
            p.strip()
            for p in re.split(r"\s+(?:vs\.?|versus|compared\s+to)\s+", clean, flags=re.IGNORECASE)
            if p.strip()
        ]
        if len(vs_parts) >= 2:
            contenders = [re.findall(r"[A-Za-z0-9][A-Za-z0-9._+-]*", p)[-1] for p in vs_parts[:3] if re.findall(r"[A-Za-z0-9][A-Za-z0-9._+-]*", p)]
            specs = [("benchmarks_and_specs", f"{clean} benchmark comparison performance pricing")]
            for contender in contenders:
                specs.append((f"contender_{contender.lower()[:24]}", f"{contender} official documentation features architecture"))
        else:
            specs = [
                ("benchmarks_and_specs", f"{clean} benchmark comparison performance pricing"),
                ("official_docs", f"{clean} official documentation release notes"),
                ("tradeoffs_and_reviews", f"{clean} trade offs real world production review"),
            ]
    elif category == "tool_or_framework":
        specs = [
            ("official_docs", f"{clean} official documentation features"),
            ("release_and_examples", f"{clean} latest release changelog examples"),
            ("comparison_and_limits", f"{clean} limitations comparison benchmark"),
        ]
    elif category == "incident_analysis":
        specs = [
            ("advisory_and_timeline", f"{clean} official advisory timeline root cause"),
            ("impact_and_remediation", f"{clean} impact mitigation fix"),
            ("independent_analysis", f"{clean} technical postmortem analysis"),
        ]
    else:
        specs = [
            ("primary_reference", f"{clean} official documentation specification"),
            ("architecture_and_limits", f"{clean} architecture trade offs failure modes"),
        ]
    seen: set[str] = set()
    queries: list[dict[str, str]] = []
    for angle, query in specs:
        q = " ".join(query.split()).strip()
        key = q.casefold()
        if q and key not in seen:
            seen.add(key)
            queries.append({"angle": angle, "query": q})
    return queries


def _normalize_key_points_text(key_points: Any) -> str:
    if isinstance(key_points, list):
        return " ".join(str(x) for x in key_points if x)
    if isinstance(key_points, str):
        return key_points
    return ""


def classify_video_request(
    topic: str,
    *,
    audience: str = "",
    key_points: Any = None,
    tone: str = "",
    explicit_spine: str = "",
    explicit_visual_focus: str = "",
    explicit_recency_days: Optional[int] = None,
) -> dict[str, Any]:
    """Deterministically classify a generation request into an editorial category and research plan."""
    subject = extract_clean_subject(topic)
    combined = " ".join(
        part.strip()
        for part in (subject, str(topic or ""), str(audience or ""), _normalize_key_points_text(key_points), str(tone or ""))
        if part and str(part).strip()
    )

    reasons: list[str] = []
    if _INCIDENT_RE.search(combined):
        category = "incident_analysis"
        reasons.append("matched_incident_or_cve_markers")
    elif _COMPARISON_RE.search(combined):
        category = "head_to_head_comparison"
        reasons.append("matched_comparison_markers")
    elif _MODEL_RELEASE_RE.search(combined):
        category = "model_release"
        reasons.append("matched_model_or_release_markers")
    elif _TOOL_FRAMEWORK_RE.search(combined):
        category = "tool_or_framework"
        reasons.append("matched_tool_or_framework_markers")
    else:
        category = "technical_explainer"
        reasons.append("default_technical_explainer")

    spec = REQUEST_CATEGORIES[category]
    rec_spine = str(spec["spine"])
    rec_recency = int(spec["recency_days"])
    rec_focus = str(spec["visual_focus"])
    rec_theme = str(spec["theme_palette"])

    eff_spine = explicit_spine.strip().lower() if isinstance(explicit_spine, str) and explicit_spine.strip() else rec_spine
    eff_focus = explicit_visual_focus.strip().lower() if isinstance(explicit_visual_focus, str) and explicit_visual_focus.strip() else rec_focus
    if isinstance(explicit_recency_days, int) and not isinstance(explicit_recency_days, bool) and explicit_recency_days > 0:
        eff_recency = explicit_recency_days
    else:
        eff_recency = rec_recency

    return {
        "schema_version": INTAKE_SCHEMA_VERSION,
        "classifier_version": INTAKE_CLASSIFIER_VERSION,
        "request_category": category,
        "subject": subject,
        "reasons": reasons,
        "recommended_spine": rec_spine,
        "recommended_recency_days": rec_recency,
        "recommended_visual_focus": rec_focus,
        "recommended_theme_palette": rec_theme,
        "effective_spine": eff_spine,
        "effective_visual_focus": eff_focus,
        "effective_recency_days": eff_recency,
        "editorial_angle": spec["angle_template"].format(subject=subject),
        "research_queries": _build_research_queries(category, subject),
    }


def validate_intake_plan(raw: Any, fallback: dict[str, Any]) -> dict[str, Any]:
    """Validate an optional LLM-refined intake plan against deterministic safety bounds."""
    if not isinstance(raw, dict):
        return dict(fallback)
    category = str(raw.get("request_category", "")).strip().lower()
    if category not in REQUEST_CATEGORIES:
        return dict(fallback)
    spec = REQUEST_CATEGORIES[category]
    subject = str(raw.get("subject") or fallback.get("subject") or "").strip()[:200]
    angle = str(raw.get("editorial_angle") or spec["angle_template"].format(subject=subject or "topic")).strip()[:400]
    queries: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw.get("research_queries", []) if isinstance(raw.get("research_queries"), list) else []:
        if not isinstance(item, dict):
            continue
        q = " ".join(str(item.get("query", "")).split()).strip()[:180]
        a = str(item.get("angle", "supplemental")).strip()[:48] or "supplemental"
        if q and q.casefold() not in seen:
            seen.add(q.casefold())
            queries.append({"angle": a, "query": q})
        if len(queries) >= 4:
            break
    if not queries:
        queries = list(fallback.get("research_queries") or [])
    return {
        **fallback,
        "request_category": category,
        "subject": subject or fallback.get("subject", ""),
        "editorial_angle": angle,
        "research_queries": queries,
    }


def format_architect_evidence_brief(
    research_ledger: Optional[dict[str, Any]],
    claim_catalog: Optional[list[dict[str, Any]]],
    intake_plan: Optional[dict[str, Any]] = None,
    *,
    max_chars: int = 2600,
) -> str:
    """Format grounded claims, source titles/domains, and short excerpts for the architect pass."""
    parts: list[str] = []
    if isinstance(intake_plan, dict) and intake_plan.get("request_category"):
        parts.append(
            f"REQUEST CATEGORY: {intake_plan['request_category']}. "
            f"EDITORIAL ANGLE: {intake_plan.get('editorial_angle', '')}"
        )

    docs = research_ledger.get("documents", []) if isinstance(research_ledger, dict) and isinstance(research_ledger.get("documents"), list) else []
    docs_by_id = {
        str(d["source_id"]): d
        for d in docs
        if isinstance(d, dict) and isinstance(d.get("source_id"), str)
    }
    claims = research_ledger.get("claims", []) if isinstance(research_ledger, dict) and isinstance(research_ledger.get("claims"), list) else []
    if not claims and isinstance(claim_catalog, list):
        claims = [c for c in claim_catalog if isinstance(c, dict) and isinstance(c.get("text"), str)]

    if claims:
        claim_lines: list[str] = []
        for idx, claim in enumerate(claims[:10], start=1):
            text = str(claim.get("text", "")).strip()
            if not text:
                continue
            supports = claim.get("supports") if isinstance(claim.get("supports"), list) else []
            src_domains: list[str] = []
            for sup in supports[:2]:
                if isinstance(sup, dict):
                    doc = docs_by_id.get(str(sup.get("source_id", "")))
                    if doc:
                        host = (urlsplit(str(doc.get("final_url") or doc.get("url") or "")).hostname or "").lower()
                        if host and host not in src_domains:
                            src_domains.append(host)
            tag = f" [{' / '.join(src_domains)}]" if src_domains else ""
            claim_lines.append(f"{idx}. {text}{tag}")
        if claim_lines:
            parts.append("VERIFIED RESEARCH CLAIMS (use to choose benchmark/editorial/comparison visuals): " + " | ".join(claim_lines))

    if docs:
        source_summaries: list[str] = []
        for doc in docs[:5]:
            host = (urlsplit(str(doc.get("final_url") or doc.get("url") or "")).hostname or "").lower()
            title = str(doc.get("title") or "").strip()[:90]
            tier = str(doc.get("tier") or "secondary")
            if host:
                source_summaries.append(f"{host} ({tier}: {title})" if title else f"{host} ({tier})")
        if source_summaries:
            parts.append("AVAILABLE SOURCES: " + "; ".join(source_summaries))

    rendered = " ".join(p for p in parts if p).strip()
    if len(rendered) > max_chars:
        rendered = rendered[: max_chars - 3].rstrip() + "..."
    return rendered
