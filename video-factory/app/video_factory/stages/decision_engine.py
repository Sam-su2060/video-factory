"""Stage 0 Decision Engine: Hybrid Fast LLM Director Triage + Pure-Python Policy Arbiter (stdlib only).

Resolves effective pipeline options (``auto`` mode for web research, motion
graphics, 3D architecture scenes, diagram engine, visual focus, narrative
spine, theme palette, and target duration) before any research or script
generation runs, while unconditionally honoring explicit user overrides.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Callable, Optional

from .beats import NON_SYSTEM_DIAGRAM_TOPIC_RE
from .creative_history import (
    VALID_DESIGN_SYSTEMS,
    build_creative_constraints,
    choose_novel_design_system,
    choose_novel_palette,
    default_design_system_for_category,
    format_creative_history_for_prompt,
)
from .intake import REQUEST_CATEGORIES, classify_video_request, extract_clean_subject
from .youtube_style_scout import format_style_playbook_for_prompt

DECISION_SCHEMA_VERSION = 1
DECISION_ENGINE_VERSION = "decision-v1"

MOTION_MODES = ("auto", "on", "off")
THREE_D_MODES = ("auto", "on", "off")
DIAGRAM_ENGINES = ("auto", "remotion_elk", "drawio", "off")

VALID_SPINES = ("how_it_works", "walkthrough", "comparison", "release_explainer", "incident_analysis")
VALID_VISUAL_FOCUS = ("", "diagrams", "code", "motion", "tables", "editorial")
VALID_THEME_PALETTES = (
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

AUTO_THREE_D_MIN_SECONDS = 90
AUTO_THREE_D_SCORE_THRESHOLD = 0.72
AUTO_MOTION_SCORE_THRESHOLD = 0.45

_TYPO_REPAIRS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bmuliplexers\b", re.IGNORECASE), "multiplexers"),
    (re.compile(r"\bmuliplexer\b", re.IGNORECASE), "multiplexer"),
    (re.compile(r"\bkubernets\b", re.IGNORECASE), "kubernetes"),
    (re.compile(r"\barchitechture\b", re.IGNORECASE), "architecture"),
    (re.compile(r"\bcomparision\b", re.IGNORECASE), "comparison"),
)

_DYNAMIC_FLOW_RE = re.compile(
    r"\b(?:pipelines?|request\s+flows?|route[sd]?\s+requests?|workflows?|worker\s+pools?|queues?|concurren\w*|fan-?out|"
    r"failover|retry|backoff|circuit\s+breaker|orchestrat\w*|lifecycl\w*|stream\w*|routing|"
    r"scal(?:e|ing)|dispatch|scheduler|event\s+loop|daemon|broker)\b",
    re.IGNORECASE,
)

_SPATIAL_ARCH_RE = re.compile(
    r"\b(?:architecture|topology|distributed|cluster|mesh|gateway|ingress|hub-?and-?spoke|"
    r"control\s+plane|data\s+plane|microservices?|coordinator|replication|consensus|raft|"
    r"load\s+balanc\w*|kubernetes|service\s+mesh|multi-?region|event-?driven)\b",
    re.IGNORECASE,
)

_CODE_CLI_RE = re.compile(
    r"\b(?:cli|sdk|code|snippet|config\w*|yaml|toml|json|dockerfile|sql|bash|shell|"
    r"terraform|command\s*line|commands?|python|typescript|golang|rust|walkthrough|setup|install)\b",
    re.IGNORECASE,
)

_TIMELESS_ABSTRACT_RE = re.compile(
    r"\b(?:big-?o|time\s+complexity|binary\s+search|bubble\s+sort|linked\s+list|"
    r"hash\s+table\s+basics|object-?oriented|design\s+pattern|hypothetical\s+only|"
    r"fictional\s+example|explain\s+the\s+concept\s+of)\b",
    re.IGNORECASE,
)

_NAMED_TECH_ENTITY_RE = re.compile(
    r"\b(?:[a-z]+-\d+(?:\.\d+)?|v\d+\.\d+|202[4-9]|cve-\d{4}-\d+)\b",
    re.IGNORECASE,
)

_REQUESTS_STATIC_DRAWIO_RE = re.compile(
    r"\b(?:draw\.?io|drawio|static\s+diagrams?)\b",
    re.IGNORECASE,
)

_VS_SPLIT_RE = re.compile(r"\s+(?:vs\.?|versus|compared\s+to)\s+", re.IGNORECASE)
_STOP_ENTITY_WORDS = frozenset({
    "a", "an", "and", "or", "the", "with", "without", "for", "of", "in", "on", "to",
    "these", "those", "this", "their", "different", "features", "feature", "best", "fit",
    "comparison", "compare", "explain", "guide", "overview", "deep", "dive", "benchmark",
    "benchmarks", "pros", "cons", "when", "which", "use", "modern", "legacy",
})


# Decimals are captured (e.g. "2.5 minutes") so "2.5" is not misread as "5"; the value
# is rounded to the nearest supported integer minute.
_TOPIC_DURATION_RE = re.compile(
    r"\b(\d{1,2}(?:\.\d+)?)(?:\s*(?:-|–|—|\bto\b)\s*(\d{1,2}(?:\.\d+)?))?\s*(?:minutes?|mins?|min)\b",
    re.IGNORECASE,
)


def _duration_from_topic(topic: str) -> Optional[int]:
    """Parse an explicit duration request out of the topic prompt ("6 minute", "2.5 min", "4-8 min")."""
    match = _TOPIC_DURATION_RE.search(topic or "")
    if not match:
        return None
    low = float(match.group(1))
    high = float(match.group(2)) if match.group(2) else low
    if high < low:
        low, high = high, low
    minutes = int((low + high) / 2 + 0.5)  # round half up to the nearest minute
    return max(1, min(10, minutes))


def _repair_query_typos(text: str) -> str:
    cleaned = " ".join(str(text or "").split())
    for pattern, repl in _TYPO_REPAIRS:
        cleaned = pattern.sub(repl, cleaned)
    return cleaned


_VERSION_OR_MODEL_TOKEN_RE = re.compile(r"(?:\d|[A-Z])")
_SECURITY_INCIDENT_RE = re.compile(
    r"\b(?:cve-\d{4}-\d+|breach|vulnerability|zero-day|exploit|ransomware|compromise|attack|jailbreak)\b",
    re.IGNORECASE,
)
_OPS_INFRA_RE = re.compile(
    r"\b(?:kubernetes|k8s|docker|podman|terraform|ansible|devops|sre|systemd|nginx|haproxy|prometheus|observability)\b",
    re.IGNORECASE,
)
_AI_MODEL_COMPARISON_RE = re.compile(
    r"\b(?:gpt[- ]?\d|claude|gemini|llama|mistral|deepseek|qwen|grok|sonnet|opus|haiku|astra|fable|neon|llm|models?)\b",
    re.IGNORECASE,
)


def extract_comparison_entities(topic: str) -> list[str]:
    """Extract distinct contender names around 'vs'/'versus' expressions."""
    raw = str(topic or "").strip()
    if not raw or not _VS_SPLIT_RE.search(raw):
        return []
    # Focus on the clause containing vs/versus (e.g. after '...' or ':'),
    # without splitting decimal version numbers like "GPT-6.3" or "fable5.2".
    clauses = re.split(r"(?<!\d)\.(?!\d)|[!?;\n—–]+|\.{2,}|:", raw)
    target_clause = next((c for c in reversed(clauses) if _VS_SPLIT_RE.search(c)), raw)
    parts = _VS_SPLIT_RE.split(target_clause)
    entities: list[str] = []
    seen: set[str] = set()
    for idx, part in enumerate(parts):
        tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9._+-]*", part)
        filtered = [t for t in tokens if t.casefold() not in _STOP_ENTITY_WORDS]
        if not filtered:
            continue
        if idx == 0:
            # First contender sits immediately before the first "vs" (up to 3 tokens if versioned, e.g. "GPT-6.3 Astra").
            if len(filtered) >= 2 and (
                (filtered[-2][0].isupper() and filtered[-1][0].isupper())
                or any(ch.isdigit() for ch in filtered[-2])
                or any(ch.isdigit() for ch in filtered[-1])
            ):
                if len(filtered) >= 3 and filtered[-3][0].isupper() and any(ch.isdigit() for ch in filtered[-2]):
                    cand_tokens = filtered[-3:]
                else:
                    cand_tokens = filtered[-2:]
            else:
                cand_tokens = [filtered[-1]]
        elif idx == len(parts) - 1:
            # Final contender sits immediately after the last "vs" (e.g. "gemini 4 neon" or "Claude Fable 5.2").
            if len(filtered) >= 3 and (any(ch.isdigit() for ch in filtered[1]) or any(ch.isdigit() for ch in filtered[2])):
                cand_tokens = filtered[:3]
            elif len(filtered) >= 2 and (
                (filtered[0][0].isupper() and filtered[1][0].isupper())
                or any(ch.isdigit() for ch in filtered[0])
                or any(ch.isdigit() for ch in filtered[1])
            ):
                cand_tokens = filtered[:2]
            else:
                cand_tokens = [filtered[0]]
        else:
            # Middle contender between two "vs" delimiters: keep the full compact contender phrase (up to 3 tokens).
            if len(filtered) <= 3:
                cand_tokens = filtered
            elif all(_VERSION_OR_MODEL_TOKEN_RE.search(t) for t in filtered[:2]):
                cand_tokens = filtered[:2]
            else:
                cand_tokens = [filtered[0]]
        entity = " ".join(cand_tokens).strip()
        if entity and len(entity) <= 40 and entity.casefold() not in seen:
            seen.add(entity.casefold())
            entities.append(entity)
        if len(entities) >= 4:
            break
    return entities if len(entities) >= 2 else []


def _extract_domain_context(subject: str, entities: list[str]) -> str:
    cleaned = _repair_query_typos(subject)
    for ent in entities:
        cleaned = re.sub(rf"\b{re.escape(ent)}\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = _VS_SPLIT_RE.sub(" ", cleaned)
    words = [
        w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9._+-]*", cleaned)
        if w.casefold() not in _STOP_ENTITY_WORDS and len(w) >= 3
    ]
    return " ".join(words[:4])


def _build_decision_research_queries(
    category: str,
    subject: str,
    entities: list[str],
    base_queries: list[dict[str, str]],
) -> list[dict[str, str]]:
    repaired_subject = _repair_query_typos(subject)[:140] or "topic"
    domain_ctx = _extract_domain_context(subject, entities)
    specs: list[tuple[str, str]] = []

    if category == "head_to_head_comparison" and len(entities) >= 2:
        joined = " vs ".join(entities[:4])
        head_query = f"{joined} {domain_ctx} comparison features".strip()
        specs.append(("head_to_head", head_query))
        for ent in entities[:3]:
            q = f"{ent} {domain_ctx} documentation architecture".strip() if domain_ctx else f"{ent} official documentation features"
            specs.append((f"entity_{ent.lower().replace(' ', '_')[:24]}", q))
    else:
        for item in base_queries:
            specs.append((str(item.get("angle") or "primary"), _repair_query_typos(str(item.get("query") or ""))))

    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for angle, query in specs:
        q = " ".join(query.split()).strip()[:180]
        if q and q.casefold() not in seen:
            seen.add(q.casefold())
            out.append({"angle": angle[:48] or "primary", "query": q})
        if len(out) >= 4:
            break
    return out


def analyze_topic_signals(
    topic: str,
    *,
    audience: str = "",
    key_points: Any = None,
    tone: str = "",
) -> dict[str, Any]:
    """Deterministically analyze topic signals and baseline option recommendations."""
    intake = classify_video_request(topic, audience=audience, key_points=key_points, tone=tone)
    category = str(intake["request_category"])
    subject = str(intake["subject"])
    entities = extract_comparison_entities(topic)
    kp_text = " ".join(str(x) for x in key_points) if isinstance(key_points, list) else str(key_points or "")
    # Avoid double counting the cleaned subject or matching "avoid code" in audience presets.
    combined = " ".join(p for p in (topic, kp_text) if p).strip()

    flow_hits = len(_DYNAMIC_FLOW_RE.findall(combined))
    spatial_hits = len(_SPATIAL_ARCH_RE.findall(combined))
    code_hits = len(_CODE_CLI_RE.findall(combined))
    non_system = bool(NON_SYSTEM_DIAGRAM_TOPIC_RE.search(combined))

    # Research decision: enabled for releases, incidents, comparisons, tools, or named versioned tech.
    timeless = bool(_TIMELESS_ABSTRACT_RE.search(combined)) and not entities and not _NAMED_TECH_ENTITY_RE.search(combined)
    if category in {"model_release", "incident_analysis", "head_to_head_comparison", "tool_or_framework"}:
        needs_research = True
        research_score = 0.92
    elif entities or _NAMED_TECH_ENTITY_RE.search(combined):
        needs_research = True
        research_score = 0.85
    elif timeless:
        needs_research = False
        research_score = 0.18
    else:
        needs_research = True
        research_score = 0.62

    dynamic_flow_score = min(1.0, round(0.22 * flow_hits + (0.25 if category == "technical_explainer" else 0.0), 3))
    spatial_arch_score = min(1.0, round(0.28 * spatial_hits + (0.14 * flow_hits) - (0.25 if category == "head_to_head_comparison" else 0.0), 3))
    spatial_arch_score = max(0.0, spatial_arch_score)
    code_cli_score = min(1.0, round(0.28 * code_hits, 3))

    # Visual focus recommendation
    general_public_audience = bool(
        re.search(
            r"\b(?:general public|everyday users?|normal users?|public users?|non[- ]?technical|beginners?|laypeople|layperson|mainstream|broad audience|everyone|regular users?|consumers?|plain english|no jargon|avoid code)\b",
            str(audience or ""),
            re.IGNORECASE,
        )
        and not re.search(
            r"\b(?:senior engineers?|technical specialists?|deep architecture|system internals|platform engineers?|devops|sre|developers?)\b",
            str(audience or ""),
            re.IGNORECASE,
        )
    )
    rec_focus = str(intake.get("recommended_visual_focus") or "")
    if general_public_audience and rec_focus == "code":
        rec_focus = "editorial"
    if category in {"technical_explainer", "tool_or_framework"} or not rec_focus:
        if code_cli_score >= 0.5 and spatial_arch_score < 0.6 and not general_public_audience:
            rec_focus = "code"
        elif spatial_arch_score >= 0.65 and not general_public_audience:
            rec_focus = "diagrams"

    # Motion recommendation: enabled when dynamic flow is relevant and not a pure comparison/table/editorial brief.
    if category in {"head_to_head_comparison", "incident_analysis"} and dynamic_flow_score < 0.65:
        rec_motion = False
    elif rec_focus in {"tables", "editorial"} and dynamic_flow_score < 0.65:
        rec_motion = False
    else:
        rec_motion = dynamic_flow_score >= AUTO_MOTION_SCORE_THRESHOLD or rec_focus == "motion"

    if rec_motion and not rec_focus and flow_hits and not non_system:
        rec_focus = "motion"

    # 3D recommendation: only warranted for strong spatial architecture (never pure comparisons, general-public briefs, or non-system topics).
    rec_three_d = bool(
        rec_motion
        and not non_system
        and not general_public_audience
        and category not in {"head_to_head_comparison", "model_release"}
        and spatial_arch_score >= AUTO_THREE_D_SCORE_THRESHOLD
    )

    # Diagram engine recommendation
    if non_system:
        rec_diagram_engine = "off"
    elif _REQUESTS_STATIC_DRAWIO_RE.search(combined):
        rec_diagram_engine = "drawio"
    else:
        rec_diagram_engine = "remotion_elk"

    # Recommended duration (used when target_duration_seconds == 0)
    if category == "head_to_head_comparison":
        rec_duration = 240 if len(entities) >= 3 else 180
    elif category in {"tool_or_framework", "incident_analysis"}:
        rec_duration = 180
    elif category == "model_release":
        rec_duration = 180
    else:
        rec_duration = 120

    # Scope comes from the actual brief. A single idea and a multi-part walkthrough
    # should have different budgets even when the classifier gives them the same label.
    point_count = len({str(x).strip().lower() for x in key_points if str(x).strip()}) if isinstance(key_points, list) else 0
    in_depth = bool(re.search(r"\b(deep dive|in depth|in-depth|step.by.step|internals|comprehensive)\b", topic, re.I))
    concise = bool(re.search(r"\b(quick|briefly|in a nutshell|quickly|concise)\b", topic, re.I))
    if concise:
        rec_duration = 90
    else:
        rec_duration += min(4, max(0, point_count - 2)) * 30 + (90 if in_depth else 0)
    short_duration = 45 if concise else 75 if in_depth or point_count >= 3 or len(entities) >= 3 else 60

    # Theme palette recommendation: pick a distinct, topic-coherent dark palette per archetype
    # so unrelated topics do not reuse an identical fixed visual template.
    if category == "incident_analysis":
        rec_theme = "rose-pulse" if _SECURITY_INCIDENT_RE.search(combined) else "amber-incident"
    elif category == "head_to_head_comparison":
        rec_theme = "editorial-obsidian" if _AI_MODEL_COMPARISON_RE.search(combined) else "indigo-violet"
    elif category == "model_release":
        rec_theme = "editorial-obsidian"
    elif category == "tool_or_framework":
        rec_theme = "emerald-ops" if _OPS_INFRA_RE.search(combined) else "midnight-cyan"
    elif category == "technical_explainer":
        rec_theme = "purple-neon" if _AI_MODEL_COMPARISON_RE.search(combined) else "teal-frost"
    elif rec_focus in {"tables", "editorial"}:
        rec_theme = "editorial-obsidian"
    else:
        rec_theme = str(intake.get("recommended_theme_palette") or "midnight-cyan")

    queries = _build_decision_research_queries(
        category,
        subject,
        entities,
        list(intake.get("research_queries") or []),
    )

    rec_design_system = default_design_system_for_category(category, rec_focus)
    if rec_focus in {"code", "diagrams", "motion"} and category in {"technical_explainer", "tool_or_framework"}:
        rec_design_system = "systems_blueprint"

    return {
        **intake,
        "entities": entities,
        "needs_web_research": needs_research,
        "research_needed_score": research_score,
        "dynamic_flow_score": dynamic_flow_score,
        "spatial_architecture_score": spatial_arch_score,
        "code_cli_score": code_cli_score,
        "non_system_topic": non_system,
        "general_public_audience": general_public_audience,
        "recommended_visual_focus": rec_focus,
        "recommended_theme_palette": rec_theme,
        "recommended_design_system": rec_design_system,
        "recommended_motion_enabled": rec_motion,
        "recommended_three_d_enabled": rec_three_d,
        "recommended_diagram_engine": rec_diagram_engine,
        "recommended_duration_seconds": rec_duration,
        "short_duration_seconds": short_duration,
        "scope_reason": ("The brief asks for a quick explanation." if concise else
                         "The brief calls for a deeper walkthrough." if in_depth else
                         f"The brief covers {point_count} distinct points." if point_count >= 3 else
                         f"The comparison covers {len(entities)} options." if len(entities) >= 2 else
                         "The estimate uses the topic category and format."),
        "research_queries": queries,
    }


DECISION_TOKEN_LIMIT = 2048


class DecisionTruncated(ValueError):
    """The planner ran out of output tokens before completing its decision."""


def parse_decision_response(response: Any) -> Any:
    """Accept only a complete object. Keep provider bodies out of fallback diagnostics."""
    choices = getattr(response, "choices", None)
    if not choices:
        return None
    choice = choices[0]
    reason = str(getattr(choice, "finish_reason", "") or "").lower()
    if reason in {"length", "max_tokens", "max_output_tokens"}:
        raise DecisionTruncated()
    raw = getattr(getattr(choice, "message", None), "content", None)
    if isinstance(raw, str):
        fenced = re.fullmatch(r"\s*```(?:json)?\s*(\{.*\})\s*```\s*", raw, re.I | re.S)
        try:
            value = json.loads(fenced.group(1) if fenced else raw)
        except json.JSONDecodeError:
            pass
        else:
            return value if isinstance(value, dict) else None
    used = getattr(getattr(response, "usage", None), "completion_tokens", None)
    if isinstance(used, int) and used >= DECISION_TOKEN_LIMIT:
        raise DecisionTruncated()
    return None


def build_decision_triage_prompt(
    topic: str,
    signals: dict[str, Any],
    *,
    audience: str = "",
    key_points: Any = None,
    tone: str = "",
    requested_duration_seconds: int = 0,
    aspect_ratio: str = "16:9",
    overrides: Optional[dict[str, Any]] = None,
    recent_creative_history: Optional[list[dict[str, Any]]] = None,
    style_playbook: Optional[dict[str, Any]] = None,
    compact: bool = False,
) -> str:
    """Build a compact JSON-only Stage 0 Director Triage prompt for a fast LLM."""
    kp_list = key_points if isinstance(key_points, list) else ([str(key_points)] if key_points else [])
    context = {
        "topic": str(topic or "").strip()[:800],
        "audience": str(audience or "").strip()[:240],
        "tone": str(tone or "").strip()[:240],
        "key_points": [str(x).strip()[:160] for x in kp_list[:8] if str(x).strip()],
        "aspect_ratio": aspect_ratio,
        "requested_duration_seconds": int(requested_duration_seconds or 0),
        "fixed_settings": {
            key: value for key, value in (overrides or {}).items()
            if key in {"spine_template", "visual_focus", "motion_mode", "three_d_mode", "diagram_engine", "theme_palette", "research_enabled"}
            and value not in ("", "auto", None)
        },
        "baseline_signals": {
            "category": signals.get("request_category"),
            "subject": signals.get("subject"),
            "entities": signals.get("entities", []),
            "non_system_topic": bool(signals.get("non_system_topic")),
        },
    }
    history_block = ""
    if recent_creative_history:
        constraints = build_creative_constraints(
            recent_creative_history,
            request_category=str(signals.get("request_category") or ""),
            topic=topic,
        )
        formatted = format_creative_history_for_prompt(constraints, target="decision")
        if formatted:
            history_block = "\n" + formatted
    style_block = format_style_playbook_for_prompt(style_playbook, target="decision")
    if style_block:
        history_block += "\n" + style_block
    if compact:
        return (
            "Return one JSON object only. Keep the fixed settings. Give a concrete demonstration, "
            "a valid category and a duration in seconds. Do not add facts or rationale. "
            f"Categories: {', '.join(REQUEST_CATEGORIES)}. "
            f"Duration: {'45..90' if aspect_ratio == '9:16' else '60..600'}. "
            'Schema: {"request_category":"...", "recommended_duration_seconds":0, '
            '"visual_demonstration":"subject, action and result in 25 words"}\n'
            f"INPUT: {json.dumps(context, ensure_ascii=True)}{history_block}"
        )
    return (
        "You are the Stage 0 Decision Engine for a technical YouTube video pipeline. "
        "Analyze the user's request and decide the optimal production configuration BEFORE research and scripting.\n"
        f"INPUT: {json.dumps(context, ensure_ascii=True)}"
        f"{history_block}\n"
        "Keep the response compact. Use at most 12 words per rationale and 30 for visual_demonstration. "
        "Do not repeat the brief or include Markdown. Return ONLY valid JSON with this exact schema:\n"
        "{"
        "\"request_category\":\"model_release|tool_or_framework|head_to_head_comparison|incident_analysis|technical_explainer\","
        "\"subject\":\"clean subject (fix obvious typos in subject/queries, keep real product names intact)\","
        "\"entities\":[\"contender1\",\"contender2\"],"
        "\"editorial_angle\":\"1 concise sentence describing the investigative angle\","
        "\"needs_web_research\":true,"
        "\"recommended_recency_days\":0,"
        "\"research_queries\":[{\"angle\":\"short_tag\",\"query\":\"concrete search query\"}],"
        "\"recommended_spine\":\"how_it_works|walkthrough|comparison|release_explainer|incident_analysis\","
        "\"recommended_visual_focus\":\"|diagrams|code|motion|tables|editorial\","
        "\"recommended_theme_palette\":\"|midnight-cyan|teal-frost|indigo-violet|emerald-ops|purple-neon|amber-incident|rose-pulse|editorial-obsidian|editorial-contrast|studio-cobalt\","
        "\"recommended_design_system\":\"editorial_magazine|systems_blueprint|benchmark_lab|incident_dossier|clean_keynote\","
        "\"recommended_motion_enabled\":false,"
        "\"recommended_three_d_enabled\":false,"
        "\"spatial_architecture_score\":0.0,"
        "\"dynamic_flow_score\":0.0,"
        "\"recommended_diagram_engine\":\"remotion_elk|drawio|off\","
        "\"visual_demonstration\":\"Name the specific subject, spoken cue, visible change and what the viewer learns. No invented claims.\","
        "\"recommended_duration_seconds\":0,"
        "\"rationale\":{\"duration\":\"why this many seconds\",\"research\":\"...\",\"visual_focus\":\"...\",\"motion\":\"...\",\"three_d\":\"...\",\"diagram_engine\":\"...\"}"
        "}\n"
        "RULES:\nDesign the demonstration around the audience and fixed_settings. Only recommend choices compatible with them.\n"
        "1. Enable needs_web_research=true whenever named tools/products/models/releases/incidents/comparisons appear so facts are grounded (false ONLY for timeless abstract concepts or explicitly hypothetical prompts).\n"
        "2. Classify accurately by intent: stories about refusals, guardrails, shutdowns, outages, CVEs, bugs, or safety failures are 'incident_analysis' with spine='incident_analysis' (NEVER 'model_release' just because an AI model like Claude or GPT is named!).\n"
        "3. For multi-way comparisons (e.g. 'GPT-6.3 Astra vs Claude Fable 5.2 vs Gemini 4 Neon' or 'herdr vs orca vs rex'), extract full intact contender names into entities, emit 3-4 clean queries covering the comparison AND each individual contender, choose spine='comparison' and visual_focus='tables' (or 'editorial'), and keep recommended_three_d_enabled=false.\n"
        "4. VISUAL IDENTITY & PALETTE VARIETY: Pick a recommended_theme_palette AND recommended_design_system that authentically fit the topic's domain & mood instead of repeating one default across unrelated videos: "
        "'amber-incident' (outages/refusals/guardrails/postmortems), 'rose-pulse' (security breaches/exploits/CVEs), 'editorial-obsidian'/'editorial-contrast' (AI model releases & journalism), "
        "'indigo-violet'/'studio-cobalt' (comparisons & product benchmarks), 'midnight-cyan' (CLI/SDK/code walkthroughs), 'emerald-ops' (DevOps/SRE/infra pipelines), 'teal-frost' (systems & protocol explainers), 'purple-neon' (AI agent internals & architectures). "
        "Choose recommended_design_system from 'editorial_magazine' (journalism/model cards), 'systems_blueprint' (engineering grid & architecture schematics), 'benchmark_lab' (high-contrast benchmark & score comparisons), 'incident_dossier' (investigative incident timelines), or 'clean_keynote' (minimal uncluttered explainer).\n"
        "5. Set recommended_motion_enabled=true ONLY when animated system flows/queues/pipelines truly teach the mechanism; never force motion onto pure feature matrices, benchmark showdowns, or news recaps.\n"
        "6. Set recommended_three_d_enabled=true (with spatial_architecture_score >= 0.75) ONLY when the topic genuinely centers on spatial multi-node distributed/network architecture; keep false for comparisons, tables, code walkthroughs, general-public briefs, or abstract topics.\n"
        f"7. Provide 2-4 concise, typo-free research_queries and choose recommended_duration_seconds in {'45..90' if aspect_ratio == '9:16' else '60..600'} matched to the depth, audience and number of distinct ideas. Honor any explicit target.\n"
        "8. If audience targets general public, everyday users, beginners, or non-technical viewers, avoid visual_focus='code' and frame editorial_angle around clear, plain-English real-world impact rather than niche engineering internals."
    )


def _clamp_score(value: Any, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        return default
    return max(0.0, min(1.0, round(float(value), 3)))


def _clean_mode(value: Any, allowed: tuple[str, ...], default: str = "") -> str:
    if not isinstance(value, str):
        return default
    cleaned = value.strip().lower()
    return cleaned if cleaned in allowed else default


def validate_decision_plan(
    raw_llm: Any,
    deterministic_signals: dict[str, Any],
    *,
    overrides: Optional[dict[str, Any]] = None,
    constraints: Optional[dict[str, Any]] = None,
    recent_creative_history: Optional[list[dict[str, Any]]] = None,
    style_playbook: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Validate optional LLM triage output and enforce deterministic policy & override rules."""
    ovr = dict(overrides or {})
    con = dict(constraints or {})
    base = dict(deterministic_signals)
    used_llm = False

    category = str(base["request_category"])
    subject = str(base["subject"])
    entities = list(base.get("entities") or [])
    angle = str(base.get("editorial_angle") or "")
    rec_research = bool(base.get("needs_web_research", True))
    rec_recency = int(base.get("recommended_recency_days") or 0)
    rec_spine = str(base.get("recommended_spine") or "how_it_works")
    rec_focus = str(base.get("recommended_visual_focus") or "")
    rec_theme = str(base.get("recommended_theme_palette") or "")
    rec_design = str(
        base.get("recommended_design_system") or default_design_system_for_category(category, rec_focus)
    ).strip().lower()
    if rec_design not in VALID_DESIGN_SYSTEMS:
        rec_design = default_design_system_for_category(category, rec_focus)
    rec_motion = bool(base.get("recommended_motion_enabled", False))
    rec_three_d = bool(base.get("recommended_three_d_enabled", False))
    spatial_score = float(base.get("spatial_architecture_score", 0.0))
    dynamic_score = float(base.get("dynamic_flow_score", 0.0))
    rec_diagram = str(base.get("recommended_diagram_engine") or "remotion_elk")
    short = con.get("aspect_ratio") == "9:16"
    minimum, maximum = (45, 90) if short else (60, 600)
    rec_duration = int(base.get("short_duration_seconds") or 60) if short else int(base.get("recommended_duration_seconds") or 120)
    duration_source = "brief"
    demonstration = ""
    queries = list(base.get("research_queries") or [])
    llm_rationale: dict[str, str] = {}

    if isinstance(raw_llm, dict) and str(raw_llm.get("request_category", "")).strip().lower() in REQUEST_CATEGORIES:
        used_llm = True
        category = str(raw_llm["request_category"]).strip().lower()
        cat_spec = REQUEST_CATEGORIES[category]
        subject_cand = str(raw_llm.get("subject") or "").strip()[:200]
        if subject_cand:
            subject = subject_cand
        raw_entities = raw_llm.get("entities")
        if isinstance(raw_entities, list):
            parsed_entities = [str(e).strip()[:40] for e in raw_entities if isinstance(e, str) and str(e).strip()]
            if parsed_entities:
                entities = parsed_entities[:5]
        angle_cand = str(raw_llm.get("editorial_angle") or "").strip()[:400]
        if angle_cand:
            angle = angle_cand
        elif category != base["request_category"]:
            angle = cat_spec["angle_template"].format(subject=subject)
        if type(raw_llm.get("needs_web_research")) is bool:
            rec_research = raw_llm["needs_web_research"]
        raw_recency = raw_llm.get("recommended_recency_days")
        if type(raw_recency) is int and (raw_recency == 0 or 1 <= raw_recency <= 365):
            rec_recency = raw_recency
        spine_cand = str(raw_llm.get("recommended_spine") or "").strip().lower()
        if spine_cand in VALID_SPINES:
            rec_spine = spine_cand
        focus_cand = str(raw_llm.get("recommended_visual_focus") or "").strip().lower()
        if focus_cand in VALID_VISUAL_FOCUS:
            rec_focus = focus_cand
        theme_cand = str(raw_llm.get("recommended_theme_palette") or "").strip().lower()
        if theme_cand in VALID_THEME_PALETTES:
            rec_theme = theme_cand
        design_cand = str(raw_llm.get("recommended_design_system") or "").strip().lower()
        if design_cand in VALID_DESIGN_SYSTEMS:
            rec_design = design_cand
        elif category != base["request_category"]:
            rec_design = default_design_system_for_category(category, rec_focus)
        if type(raw_llm.get("recommended_motion_enabled")) is bool:
            rec_motion = raw_llm["recommended_motion_enabled"]
        if type(raw_llm.get("recommended_three_d_enabled")) is bool:
            rec_three_d = raw_llm["recommended_three_d_enabled"]
        spatial_score = _clamp_score(raw_llm.get("spatial_architecture_score"), spatial_score)
        dynamic_score = _clamp_score(raw_llm.get("dynamic_flow_score"), dynamic_score)
        diag_cand = str(raw_llm.get("recommended_diagram_engine") or "").strip().lower()
        if diag_cand in {"remotion_elk", "drawio", "off"}:
            rec_diagram = diag_cand
        dur_cand = raw_llm.get("recommended_duration_seconds")
        if type(dur_cand) is int and minimum <= dur_cand <= maximum:
            rec_duration = dur_cand
            duration_source = "ai"
        if isinstance(raw_llm.get("visual_demonstration"), str):
            demonstration = " ".join(raw_llm["visual_demonstration"].split())[:320]
        raw_queries = raw_llm.get("research_queries")
        if isinstance(raw_queries, list):
            parsed_queries: list[dict[str, str]] = []
            seen_q: set[str] = set()
            for item in raw_queries:
                if not isinstance(item, dict):
                    continue
                q = _repair_query_typos(str(item.get("query") or ""))[:180]
                a = str(item.get("angle") or "primary").strip()[:48] or "primary"
                if q and q.casefold() not in seen_q:
                    seen_q.add(q.casefold())
                    parsed_queries.append({"angle": a, "query": q})
                if len(parsed_queries) >= 4:
                    break
            if parsed_queries:
                queries = parsed_queries
        if isinstance(raw_llm.get("rationale"), dict):
            llm_rationale = {
                str(k)[:32]: str(v).strip()[:240]
                for k, v in raw_llm["rationale"].items()
                if isinstance(k, str) and isinstance(v, str) and v.strip()
            }

    # --- Deterministic Policy Arbiter (overrides & hard constraints) ---
    policy_notes: list[str] = []
    overridden: dict[str, bool] = {}

    draft = con.get("draft") is True
    non_system = bool(base.get("non_system_topic", False))
    seed_sources = con.get("seed_sources") or []
    default_research_enabled = bool(con.get("default_research_enabled", True))

    req_duration = ovr.get("target_duration_seconds")
    has_req_duration = type(req_duration) is int and minimum <= req_duration <= maximum
    eff_duration = int(req_duration) if has_req_duration else rec_duration
    overridden["target_duration_seconds"] = has_req_duration
    if has_req_duration:
        duration_source = "requested"

    exp_spine = str(ovr.get("spine_template") or "").strip().lower()
    eff_spine = exp_spine if exp_spine in VALID_SPINES else rec_spine
    overridden["spine_template"] = bool(exp_spine and exp_spine in VALID_SPINES)

    exp_focus = str(ovr.get("visual_focus") or "").strip().lower()
    eff_focus = exp_focus if exp_focus in VALID_VISUAL_FOCUS and exp_focus else rec_focus
    overridden["visual_focus"] = bool(exp_focus and exp_focus in VALID_VISUAL_FOCUS)

    exp_theme = str(ovr.get("theme_palette") or "").strip().lower()
    eff_theme = exp_theme if exp_theme in VALID_THEME_PALETTES and exp_theme else rec_theme
    overridden["theme_palette"] = bool(exp_theme and exp_theme in VALID_THEME_PALETTES)

    exp_design = str(ovr.get("design_system") or "").strip().lower()
    eff_design = exp_design if exp_design in VALID_DESIGN_SYSTEMS else rec_design
    overridden["design_system"] = bool(exp_design and exp_design in VALID_DESIGN_SYSTEMS)

    style_bias = (
        style_playbook.get("merged_bias")
        if isinstance(style_playbook, dict) and isinstance(style_playbook.get("merged_bias"), dict)
        else {}
    )
    has_active_style = bool(
        isinstance(style_playbook, dict)
        and isinstance(style_playbook.get("patterns"), list)
        and style_playbook["patterns"]
    )
    if style_bias and not used_llm:
        if not overridden["design_system"]:
            for pref_ds in style_bias.get("preferred_design_systems") or []:
                if pref_ds in VALID_DESIGN_SYSTEMS:
                    eff_design = pref_ds
                    policy_notes.append("style_playbook_design_bias")
                    break
        if not overridden["theme_palette"]:
            for pref_pal in style_bias.get("preferred_palettes") or []:
                if pref_pal in VALID_THEME_PALETTES and pref_pal:
                    eff_theme = pref_pal
                    policy_notes.append("style_playbook_palette_bias")
                    break

    # Keep automatic rotations in the dark explainer family. Explicit palettes
    # and approved style-playbook selections continue to take precedence.
    dark_variants = {"studio-cobalt": "indigo-violet", "editorial-contrast": "editorial-obsidian"}
    if (not overridden["theme_palette"] and eff_theme in dark_variants
            and not (has_active_style and eff_theme in (style_bias.get("preferred_palettes") or []))):
        eff_theme = dark_variants[eff_theme]
        policy_notes.append("dark_explainer_palette")

    palette_rotated = False
    design_rotated = False
    if recent_creative_history:
        eff_theme, palette_rotated = choose_novel_palette(
            eff_theme,
            category,
            recent_creative_history,
            explicit_override=overridden["theme_palette"],
            exclude=tuple(dark_variants),
        )
        eff_design, design_rotated = choose_novel_design_system(
            eff_design,
            category,
            recent_creative_history,
            explicit_override=overridden["design_system"],
        )
        if palette_rotated:
            policy_notes.append("palette_rotated_for_variety")
        if design_rotated:
            policy_notes.append("design_system_rotated_for_variety")

    # Research resolution
    exp_research = ovr.get("research_enabled")
    if type(exp_research) is bool:
        eff_research = exp_research
        overridden["research_enabled"] = True
    elif seed_sources:
        eff_research = True
        overridden["research_enabled"] = False
        policy_notes.append("seed_sources_require_research")
    elif not default_research_enabled:
        eff_research = False
        overridden["research_enabled"] = False
        policy_notes.append("research_globally_disabled")
    else:
        eff_research = rec_research
        overridden["research_enabled"] = False

    exp_recency = ovr.get("research_recency_days")
    if type(exp_recency) is int and exp_recency > 0:
        eff_recency = exp_recency
        overridden["research_recency_days"] = True
    else:
        eff_recency = rec_recency
        overridden["research_recency_days"] = False

    # Motion resolution
    exp_motion_mode = _clean_mode(ovr.get("motion_mode"), MOTION_MODES, default="")
    exp_three_d_mode = _clean_mode(ovr.get("three_d_mode"), THREE_D_MODES, default="")
    legacy_three_flag = ovr.get("three_pilot_enabled") is True

    if exp_motion_mode == "off":
        eff_motion = False
        overridden["motion_mode"] = True
    elif exp_motion_mode == "on":
        eff_motion = True
        overridden["motion_mode"] = True
    else:
        overridden["motion_mode"] = False
        if eff_focus == "motion" or legacy_three_flag or exp_three_d_mode == "on":
            eff_motion = True
        elif eff_focus in {"tables", "editorial"} and dynamic_score < 0.7:
            eff_motion = False
        else:
            eff_motion = rec_motion

    # 3D resolution (explicit legacy three_pilot_enabled=True or three_d_mode="on" wins;
    # "auto" gates 3D cleanly; omitted "" keeps legacy False default for direct API parity).
    if legacy_three_flag or exp_three_d_mode == "on":
        eff_three_d = True
        overridden["three_d_mode"] = True
        if not eff_motion:
            eff_motion = True
            policy_notes.append("explicit_3d_enabled_motion")
    elif exp_three_d_mode == "off":
        eff_three_d = False
        overridden["three_d_mode"] = True
    elif exp_three_d_mode == "auto":
        overridden["three_d_mode"] = False
        if draft:
            eff_three_d = False
            policy_notes.append("auto_3d_disabled_in_draft")
        elif short or eff_duration < AUTO_THREE_D_MIN_SECONDS:
            eff_three_d = False
            policy_notes.append("auto_3d_disabled_short_duration")
        elif not eff_motion:
            eff_three_d = False
            policy_notes.append("auto_3d_disabled_motion_off")
        elif non_system or base.get("general_public_audience") or category in {"head_to_head_comparison", "model_release"}:
            eff_three_d = False
            policy_notes.append("auto_3d_disabled_for_category")
        else:
            eff_three_d = bool(rec_three_d or spatial_score >= AUTO_THREE_D_SCORE_THRESHOLD)
    else:
        # Legacy callers omitting both three_pilot_enabled and three_d_mode preserve default False.
        eff_three_d = False
        overridden["three_d_mode"] = False

    # Diagram engine resolution
    exp_diagram_engine = _clean_mode(ovr.get("diagram_engine"), DIAGRAM_ENGINES, default="")
    legacy_drawio_flag = ovr.get("render_drawio_diagrams") is True
    if legacy_drawio_flag or exp_diagram_engine == "drawio":
        eff_diagram_engine = "drawio"
        overridden["diagram_engine"] = True
    elif exp_diagram_engine in {"remotion_elk", "off"}:
        eff_diagram_engine = exp_diagram_engine
        overridden["diagram_engine"] = True
    else:
        overridden["diagram_engine"] = False
        if non_system:
            eff_diagram_engine = "off"
            policy_notes.append("auto_diagrams_off_non_system")
        else:
            eff_diagram_engine = rec_diagram if rec_diagram in {"remotion_elk", "drawio", "off"} else "remotion_elk"

    if not overridden["visual_focus"] and (
        (eff_focus == "diagrams" and eff_diagram_engine == "off")
        or (eff_focus == "motion" and not eff_motion)
        or (eff_focus == "code" and base.get("general_public_audience"))
    ):
        eff_focus = "editorial"
        demonstration = ""
        policy_notes.append("focus_adjusted_for_constraints")
    if not demonstration or (overridden["visual_focus"] and eff_focus != rec_focus):
        demonstration = {
            "tables": "Keep the options side by side. Highlight only the criterion being discussed and explain when it matters.",
            "code": "Follow one example. Focus on the line being explained and show only a supported result.",
            "diagrams": "Keep the same components visible. Trace each connection as the narrator names it.",
            "motion": "Track one object through its state changes. Pause on the consequence.",
            "editorial": "Reveal the relevant phrase or detail as it is spoken, then explain its practical impact.",
        }.get(eff_focus, "Introduce one concrete example and update it as each new idea is explained.")
    duration_reason = base.get("scope_reason", "Estimated from the brief and format.")
    if duration_source == "requested":
        duration_reason = "The supplied target takes priority over the automatic estimate."
    elif duration_source == "ai":
        duration_reason = llm_rationale.get("duration") or "The AI director estimated the time needed for the brief."
    rationale = {"duration": duration_reason}
    if not overridden["research_enabled"]:
        if not default_research_enabled and not seed_sources:
            rationale["research"] = "Research is unavailable in this service configuration."
        elif seed_sources:
            rationale["research"] = "The supplied sources require research."
        else:
            rationale["research"] = llm_rationale.get("research") or (
                "Check named products, claims and current details against sources." if eff_research
                else "The brief can be explained without looking up current facts."
            )
    if not overridden["visual_focus"]:
        rationale["visual_focus"] = (llm_rationale.get("visual_focus") if eff_focus == rec_focus else None) or angle
    if not overridden["motion_mode"]:
        rationale["motion"] = (llm_rationale.get("motion") if rec_motion == eff_motion else None) or (
            "Motion can show how the example changes over time." if eff_motion
            else "The main comparison or explanation can be read without an animated flow."
        )
    if not overridden["three_d_mode"]:
        if draft or short or eff_duration < AUTO_THREE_D_MIN_SECONDS:
            rationale["three_d"] = "Drafts, Shorts and brief videos skip automatic 3D scenes."
        elif not eff_motion:
            rationale["three_d"] = "3D scenes require motion."
        else:
            rationale["three_d"] = (llm_rationale.get("three_d") if rec_three_d == eff_three_d else None) or (
                "A spatial view can clarify how the system components connect." if eff_three_d
                else "The topic does not need a spatial walkthrough."
            )
    if not overridden["diagram_engine"]:
        rationale["diagram_engine"] = (llm_rationale.get("diagram_engine") if eff_diagram_engine == rec_diagram else None) or (
            "Diagrams are available only for supported relationships." if eff_diagram_engine != "off"
            else "There is no system structure to map."
        )

    result = {
        "schema_version": DECISION_SCHEMA_VERSION,
        "engine_version": DECISION_ENGINE_VERSION,
        "classifier_version": base.get("classifier_version", "intake-v1"),
        "source": "llm_validated" if used_llm else "deterministic",
        "request_category": category,
        "subject": subject,
        "entities": entities,
        "reasons": list(base.get("reasons") or []),
        "editorial_angle": angle,
        "research_queries": queries,
        "scores": {
            "research_needed": float(base.get("research_needed_score", 0.5)),
            "dynamic_flow": dynamic_score,
            "spatial_architecture": spatial_score,
            "code_cli": float(base.get("code_cli_score", 0.0)),
        },
        "recommended_spine": rec_spine,
        "recommended_recency_days": rec_recency,
        "recommended_visual_focus": rec_focus,
        "recommended_theme_palette": rec_theme,
        "recommended_design_system": rec_design,
        "recommended_motion_enabled": rec_motion,
        "recommended_three_d_enabled": rec_three_d,
        "recommended_diagram_engine": rec_diagram,
        "recommended_duration_seconds": rec_duration,
        "effective_research_enabled": eff_research,
        "effective_recency_days": eff_recency,
        "effective_spine": eff_spine,
        "effective_visual_focus": eff_focus,
        "effective_theme_palette": eff_theme,
        "effective_design_system": eff_design,
        "effective_motion_enabled": eff_motion,
        "effective_three_pilot_enabled": eff_three_d,
        "effective_diagram_engine": eff_diagram_engine,
        "effective_duration_seconds": eff_duration,
        "duration_source": duration_source,
        "visual_demonstration": demonstration,
        "overridden_by_user": overridden,
        "policy_notes": policy_notes,
        "rationale": rationale,
    }
    if recent_creative_history:
        result["creative_variety_applied"] = bool(palette_rotated or design_rotated)
    if any(note.startswith("style_playbook_") for note in policy_notes):
        result["style_playbook_applied"] = True
    return result


def decide_video_plan(
    topic: str,
    *,
    audience: str = "",
    key_points: Any = None,
    tone: str = "",
    overrides: Optional[dict[str, Any]] = None,
    constraints: Optional[dict[str, Any]] = None,
    llm_caller: Optional[Callable[[str], Any]] = None,
    recent_creative_history: Optional[list[dict[str, Any]]] = None,
    style_playbook: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Run Stage 0 deterministic analysis, optional fast LLM triage, and policy validation."""
    signals = analyze_topic_signals(topic, audience=audience, key_points=key_points, tone=tone)
    raw_llm: Any = None
    enabled = (constraints or {}).get("director_enabled", True)
    triage_status = "unavailable" if enabled else "disabled"
    if enabled and llm_caller is not None:
        req_dur = (overrides or {}).get("target_duration_seconds") or 0
        prompt = build_decision_triage_prompt(
            topic,
            signals,
            audience=audience,
            key_points=key_points,
            tone=tone,
            aspect_ratio=(constraints or {}).get("aspect_ratio", "16:9"),
            overrides=overrides,
            requested_duration_seconds=int(req_dur) if isinstance(req_dur, int) else 0,
            recent_creative_history=recent_creative_history,
            style_playbook=style_playbook,
            compact=(constraints or {}).get("compact_prompt") is True,
        )
        try:
            raw_llm = llm_caller(prompt)
            triage_status = "invalid_response"
        except DecisionTruncated:
            triage_status = "truncated"
        except json.JSONDecodeError:
            triage_status = "invalid_response"
        except Exception as exc:
            # Keep SDK-specific exceptions and potentially sensitive response bodies private.
            code = getattr(exc, "status_code", None)
            if isinstance(exc, TimeoutError) or type(exc).__name__ == "APITimeoutError" or code in (408, 504):
                triage_status = "timeout"
            elif code == 429:
                triage_status = "rate_limited"
            else:
                triage_status = "provider_failed"
    result = validate_decision_plan(
        raw_llm,
        signals,
        overrides=overrides,
        constraints=constraints,
        recent_creative_history=recent_creative_history,
        style_playbook=style_playbook,
    )
    result["triage_status"] = "validated" if result["source"] == "llm_validated" else triage_status
    return result
