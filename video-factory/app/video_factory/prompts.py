"""Pure stdlib Architect and Script LLM prompt builders and blueprint sanitizers."""

import json
import math
from typing import Any, Optional

from .claims import compact_claim_catalog
from .constants import (
    DEFAULT_AUTO_DURATION_MINUTES,
    VALID_VISUAL_HINTS,
    VISUAL_HINT_ALIASES,
    _audience_profile,
    _duration_label,
    _format_spine,
    _format_visual_focus,
    _visual_family,
    effective_narration_wps,
    parse_aspect_ratio,
)
from .sanitizers import normalize_key_points
from .section_normalization import (
    _editorial_section_range,
    _target_narration_seconds,
    _target_section_count,
)
from .stages.creative_history import (
    build_creative_constraints,
    format_creative_history_for_prompt,
)
from .stages.lesson_memory import format_lessons_for_prompt
from .stages.youtube_style_scout import format_style_playbook_for_prompt


def _format_brief(audience: str = "", key_points: Any = None, tone: str = "") -> str:
    """Render the optional creative brief into a prompt fragment (empty if none).

    This steers content/scope; it deliberately does NOT restate structure or format,
    which build_prompt already mandates.
    """
    parts: list[str] = []
    aud = str(audience or "").strip()
    if aud:
        profile = _audience_profile(aud)
        if profile == "general_public":
            parts.append(
                f"TARGET AUDIENCE: {aud}. "
                "AUDIENCE ADAPTATION (MANDATORY): Write for everyday, non-technical viewers in plain, engaging English. "
                "Translate any technical terminology in the topic or must-cover points into relatable real-world impact and everyday analogies. "
                "Do NOT assume coding, math, or engineering background; avoid raw code blocks, CLI commands, config files, and unexplained acronyms "
                "(if a technical term must appear, explain it simply in one sentence first)."
            )
        elif profile == "tech_curious":
            parts.append(
                f"TARGET AUDIENCE: {aud}. "
                "AUDIENCE ADAPTATION: Write for curious general tech viewers. Emphasize big-picture ideas, practical takeaways, "
                "and clear comparisons; explain technical terms simply when introduced and avoid dense code or CLI boilerplate."
            )
        else:
            parts.append(f"TARGET AUDIENCE: {aud}. Pitch depth, vocabulary, and examples for this audience.")
    kp = normalize_key_points(key_points)
    if kp:
        parts.append(
            "MUST-COVER POINTS (weave these into the narrative naturally, do not just list them, and do not invent scope beyond the topic): "
            + "; ".join(kp)
            + "."
        )
    tn = str(tone or "").strip()
    if tn:
        parts.append(f"TONE/BRAND: {tn} — while still obeying the tone rules above.")
    return (" ".join(parts) + " ") if parts else ""


def _format_three_pilot_guidance(three_pilot_enabled: bool) -> str:
    if not three_pilot_enabled:
        return ""
    return (
        "3D ARCHITECTURE PILOT ENABLED: Include at least one system-flow section using visual_hint 'motion' "
        "(with 3-4 sequential architectural stage key_points and NO code, config_snippet, command_list, or "
        "diagram_nodes) so the 3D architecture scene renders cleanly. "
    )


def _section_word_range(words_per_section: int) -> tuple[int, int]:
    """Align prompt word targets with fit_narration() so normal prose is not truncated."""
    max_words = max(24, int(words_per_section))
    min_words = max(20, min(max_words - 4, int(math.ceil(max_words * 0.86))))
    return min_words, max_words


def _creative_history_prompt_block(
    recent_creative_history: Optional[list[dict[str, Any]]],
    *,
    request_category: str = "",
    topic: str = "",
    target: str = "architect",
) -> str:
    if not recent_creative_history:
        return ""
    try:
        creative_constraints = build_creative_constraints(
            recent_creative_history,
            request_category=request_category,
            topic=topic,
        )
        block = format_creative_history_for_prompt(creative_constraints, target=target)
        return (block + " ") if block and not block.endswith(" ") else block
    except Exception:
        return ""


_STORYBOARD_ARCHETYPE_GUIDANCE = {
    "incident_analysis": "Incident / Failure Investigation — Which observation changes our understanding of the failure? Separate the verified timeline from open questions.",
    "head_to_head_comparison": "Head-to-Head Showdown — Which decision would change for this audience? Use the same task and criteria across contenders. Only compare measurements on a common basis.",
    "model_release": "Editorial Release Briefing — Which documented change matters in a real task, and what remains unproven?",
    "tool_or_framework": "Practitioner Walkthrough — What does the viewer need to accomplish? Follow that task and show how to recognize success.",
    "technical_explainer": "Mechanism Deep-Dive — What changes inside the example, and what can the viewer now predict?",
}


def _direction(intake_plan: Optional[dict[str, Any]], spine_template: str) -> str:
    plan = intake_plan or {}
    spine = _format_spine(spine_template)
    if spine and plan.get("spine_explicit") is False:
        spine = f"Suggested narrative approach ({spine_template}). Choose the order and emphasis from the evidence. "
    demonstration = plan.get("visual_demonstration")
    if demonstration:
        spine += f"Proposed demonstration, subject to the evidence and visual settings: {demonstration} "
    return spine


def _short_section_range(minutes: Optional[float]) -> tuple[int, int]:
    seconds = (minutes or 1) * 60
    return (4, 4) if seconds < 55 else (5, 6) if seconds > 75 else (4, 5)


# Viewers took invented names such as "Maya" for real people.
NO_NAMES = (
    "PEOPLE IN EXAMPLES: Never give a person a name. Say 'you', 'someone', 'one' or a role such as 'a shopper' "
    "or 'the cashier'. Real companies, products and named sources stay as they are. "
)

# A vertical video has no room for a story about an invented place or a tour of study figures.
SHORT_VOICE = (
    "SHORT VIDEO VOICE: Talk to the viewer as 'you' about the situation they will be in. Never name an invented "
    "place or company. For advice, give each section one thing the viewer can do, in the order they would do it, and end "
    "on what to do when still unsure. Use a study or product figure only if it changes what the viewer does. "
)


def build_architect_prompt(
    topic: str,
    duration_minutes: Optional[float],
    audience: str = "",
    key_points: Any = None,
    tone: str = "",
    spine_template: str = "",
    visual_focus: str = "",
    three_pilot_enabled: bool = False,
    intake_plan: Optional[dict[str, Any]] = None,
    evidence_brief: str = "",
    motion_enabled: Optional[bool] = None,
    diagram_engine: str = "",
    learned_lessons: Optional[list[dict[str, Any]]] = None,
    aspect_ratio: str = "16:9",
    recent_creative_history: Optional[list[dict[str, Any]]] = None,
    style_playbook: Optional[dict[str, Any]] = None,
) -> str:
    """Storyboard/design pass: a director plans structure and visuals before any narration is written."""
    motion_guidance = ""
    if motion_enabled is False:
        motion_guidance = (
            "MOTION POLICY: Motion scenes are OFF for this video — never choose visual_hint='motion'; "
            "use clear comparison, table, benchmark, terminal, config, code, diagram, editorial, metaphor, or concept visuals. "
        )
    if diagram_engine == "off":
        motion_guidance += (
            "DIAGRAM POLICY: Diagrams are OFF for this non-system topic — never choose diagram/architecture/workflow. "
        )
    shorts_guidance = ""
    is_short = parse_aspect_ratio(aspect_ratio) == "9:16"
    if is_short:
        shorts_guidance = (
            "VERTICAL SHORTS FORMAT (9:16, 45-90s): Plan brisk, high-contrast beats within the target duration. "
            "Open with the strongest contrast or hook in the first 2 seconds. Favor 'stat_contrast', 'metaphor', "
            "'scoreboard', 'quote_wall', 'scorecard', 'benchmark', and 'comparison' — avoid wide multi-column tables "
            "or dense multi-node architecture diagrams. "
            + SHORT_VOICE
        )
    category_key = ""
    if isinstance(intake_plan, dict) and intake_plan.get("request_category"):
        category_key = str(intake_plan["request_category"]).strip().lower()
    elif spine_template:
        _spine_to_cat = {
            "incident_analysis": "incident_analysis",
            "comparison": "head_to_head_comparison",
            "release_explainer": "model_release",
            "walkthrough": "tool_or_framework",
            "how_it_works": "technical_explainer",
        }
        category_key = _spine_to_cat.get(str(spine_template).strip().lower(), "")
    archetype_guidance = _STORYBOARD_ARCHETYPE_GUIDANCE.get(category_key, "")
    creative_history_block = _creative_history_prompt_block(
        recent_creative_history,
        request_category=category_key,
        topic=topic,
        target="architect",
    )
    style_playbook_block = format_style_playbook_for_prompt(style_playbook, target="architect")
    if style_playbook_block:
        style_playbook_block += " "
    brief = (
        _format_brief(audience, key_points, tone)
        + _direction(intake_plan, spine_template)
        + _format_visual_focus(visual_focus)
        + _format_three_pilot_guidance(three_pilot_enabled)
        + archetype_guidance + " "
        + creative_history_block
        + style_playbook_block
        + motion_guidance
        + shorts_guidance
        + format_lessons_for_prompt(learned_lessons)
    )
    if evidence_brief:
        brief += f"{evidence_brief} "
    elif isinstance(intake_plan, dict) and intake_plan.get("request_category"):
        brief += (
            f"REQUEST CATEGORY: {intake_plan['request_category']}. "
            f"EDITORIAL ANGLE: {intake_plan.get('editorial_angle', '')} "
        )
    if is_short:
        min_sections, max_sections = _short_section_range(duration_minutes)
    else:
        min_sections, max_sections = _editorial_section_range(duration_minutes or DEFAULT_AUTO_DURATION_MINUTES)
    max_diagrams = 0 if diagram_engine == "off" else max(1, int(max_sections * 0.4 + 0.5))
    if duration_minutes:
        duration_clause = f"planning a {_duration_label(duration_minutes)} "
        duration_field = ""
    else:
        duration_clause = "planning a "
        duration_field = (
            "No target duration was requested: choose one yourself. Decide how many minutes (2-8) this topic "
            "and its material genuinely deserve — enough to teach it properly, never padded — and return it as "
            "a top-level integer field \"target_duration_minutes\". "
        )
    aud_profile = _audience_profile(audience)
    if aud_profile == "general_public":
        director_role = f"You are a senior video director and information designer {duration_clause}accessible, mainstream YouTube explainer about '{topic}'. "
        visual_pref = (
            "Because this video is for a general public audience, NEVER choose 'terminal', 'config', or 'code' visuals; "
            "prefer clear 'comparison', 'scorecard', 'table', 'benchmark', 'editorial', 'metaphor', 'quote_wall', 'concept', and simple high-level 'diagram' visuals "
            "that explain real-world impact without jargon; "
        )
    elif aud_profile == "tech_curious":
        director_role = f"You are a senior video director and information designer {duration_clause}engaging, accessible tech YouTube explainer about '{topic}'. "
        visual_pref = (
            "For tech-curious general viewers, prefer clear 'comparison', 'scorecard', 'benchmark', 'editorial', 'metaphor', 'table', 'concept', and clean 'diagram' visuals "
            "over dense 'terminal'/'config'/'code' panels unless strictly essential; "
        )
    else:
        director_role = f"You are a senior video director and information designer {duration_clause}technical YouTube explainer about '{topic}'. "
        visual_pref = "For technical software/AI topics prefer concrete visuals matched to the topic archetype ('diagram', 'code', 'config', 'terminal', 'editorial', 'benchmark', 'scoreboard', 'metaphor', 'scorecard') when supported; "
    caveat_clause = (
        "CAVEAT & LIMITS BEAT (MANDATORY for releases, tools, and comparisons): Include one dedicated section explicitly covering "
        "'Where it doesn't win / Real limits' (pricing ceilings, weak spots, latency, or gaps vs rivals) so the video feels like balanced journalism rather than a press release "
        "(invent a fresh, topic-specific section_title — never reuse the literal phrase 'Where It Doesn't Win' across videos). "
        if category_key not in {"incident_analysis"}
        else "ROOT CAUSE & REMEDIATION BEAT (MANDATORY for incidents): Dedicate clear sections to the verified root cause mechanism and concrete engineering remediation/prevention rather than a generic marketing comparison. "
    )
    return (
        director_role
        + "Design the storyboard ONLY — no narration text. "
        + NO_NAMES
        + "Follow one concrete example through the whole explanation. Carry the same named objects from a problem "
        + "into its mechanism and outcome. Choose one readable visual action per spoken idea. State what changes "
        + "and why in each objective. Keep labels and units stable when an object returns. "
        + f"{brief}"
        + f"{duration_field}"
        + "Think like a bespoke editorial studio — NOT a fixed template factory. Every video's section count, narrative rhythm, "
        + "and visual sequence MUST emerge organically from THIS topic's material so two different topics never share a cookie-cutter section pattern. "
        + "EVIDENCE FIRST: This storyboard is a plan, not factual evidence. Do not invent incidents, measurements "
        + "or observed command output. Select a concrete example that answers this audience’s question and "
        + "use a clearly made-up scenario, introduced with a natural lead-in such as 'Imagine…', 'Suppose…', 'Picture this:' or 'Say you…' (never the stiff noun 'this hypothetical', and never a key point that only says 'hypothetical'), when no documented incident is supplied. "
        + "COLD OPEN (FIRST 15 SECONDS): Start with concrete human tension, recent backstory/conflict, or direct viewer stakes — "
        + "NEVER textbook or whitepaper openers like 'Production engineering teams often assume...' or 'Rigorous evaluation across standardized benchmarks...'. "
        + caveat_clause
        + "EVERYDAY METRIC TRANSLATION: Whenever planning a pricing, speed, or benchmark section, translate raw API/token numbers into everyday user terms (e.g. cost per real task/video, subscription limits, or time saved). "
        + "VISUAL-NARRATION SYNC (MANDATORY): For each section, design objective and visual_hint so the spoken narration walks through "
        + "the exact on-screen entities/rows/metrics/points in the exact same order. Never plan a visual showing numbers or rivals that belong to a different section's narration. "
        + "Plan tool-specific examples only where supported; otherwise use disclosed non-executable pseudocode "
        + "or a conceptual visual, never invented monitoring-tool/dashboard commands. "
        + f"Return ONLY valid JSON: {{\"title\":\"...\",\"subtitle\":\"...\",\"narrative_arc\":\"one-sentence story spine\","
        + "\"sections\":[{\"section_title\":\"2-5 words (wrap key emphasis word in ==phrase== for serif italic contrast)\",\"objective\":\"one sentence: what the viewer learns\","
        + "\"visual_hint\":\"diagram|architecture|workflow|terminal|config|code|table|comparison|benchmark|leaderboard|scorecard|editorial|stat_contrast|quote_wall|scoreboard|metaphor|stinger|motion|concept\","
        + "\"visual_reason\":\"why this visual teaches this section best\","
        + "\"diagram_archetype\":\"layered-architecture|request-flow|pipeline|feedback-loop|hub-and-spoke\"}]}. "
        + f"Plan {min_sections}-{max_sections} crisp sections (let the time required to illustrate each idea determine its length within the total budget). "
        + "VISUAL SELECTION RULES (MANDATORY): "
        + "'diagram', 'architecture', and 'workflow' all render as a diagram on screen — treat them as ONE visual family. "
        + f"At most {max_diagrams} sections may be diagram-family, and no two consecutive sections may both be diagram-family. "
        + "Use a diagram ONLY where spatial structure (components, data flow, feedback) is the lesson itself. "
        + "Use 'benchmark' for quantitative model/tool score comparisons, 'leaderboard' for ranked evaluations, "
        + "'scorecard' for pricing/latency/safety metrics, 'editorial' for official doc/model-card excerpts paired with data, "
        + "'stat_contrast' for bold big-number before/after leaps with a clear 'Impact:' takeaway (ONLY when that exact section narrates both numbers!), "
        + "'quote_wall' for 1-3 real sourced investor/founder/developer reaction cards, "
        + "'scoreboard' for head-to-head Model A vs Model B category rounds, "
        + "'metaphor' for visual explanations using ratio strips, countdown timers, or crossed-out legacy workflows, "
        + "'stinger' for crisp full-card chapter dividers (1 max per video), "
        + "'table' for criteria/feature/option matrices, 'comparison' for before/after or trade-off contrasts, "
        + "'terminal' for hands-on command walkthroughs (actual commands only, never error logs), 'config' or 'code' for files/traces a practitioner would inspect or write, "
        + "'concept' for big-idea framing with key bullets. "
        + visual_pref
        + "evidence and disclosure take priority over visual quotas. "
        + "Include 'diagram_archetype' only for diagram-family sections, and vary archetypes across the video. "
        + "Keep a useful visual across related sections when the same example evolves. Switch treatments when the viewer needs a different kind of evidence."
    )


def _sanitize_blueprint(data: Any, duration_minutes: Optional[float], *, aspect_ratio: str = "16:9") -> Optional[dict[str, Any]]:
    if not isinstance(data, dict):
        return None
    raw_sections = data.get("sections")
    if not isinstance(raw_sections, list):
        return None
    architect_minutes: Optional[int] = None
    if duration_minutes is None:
        try:
            raw_minutes = int(data.get("target_duration_minutes", 0))
        except Exception:
            raw_minutes = 0
        if 1 <= raw_minutes <= 10:
            architect_minutes = raw_minutes
    _, max_sections = _editorial_section_range(duration_minutes or architect_minutes or DEFAULT_AUTO_DURATION_MINUTES)
    if aspect_ratio == "9:16":
        _, max_sections = _short_section_range(duration_minutes)
    plan: list[dict[str, str]] = []
    for idx, sec in enumerate(raw_sections[:max_sections]):
        if not isinstance(sec, dict):
            continue
        hint = str(sec.get("visual_hint", "concept")).strip().lower()
        hint = VISUAL_HINT_ALIASES.get(hint, hint)
        if hint not in VALID_VISUAL_HINTS:
            hint = "concept"
        entry: dict[str, str] = {
            "section_title": str(sec.get("section_title", "")).strip()[:60] or f"Part {idx + 1}",
            "visual_hint": hint,
            "objective": str(sec.get("objective", "")).strip()[:240],
        }
        archetype = str(sec.get("diagram_archetype", "")).strip().lower()[:40]
        if archetype and _visual_family(hint) == "diagram":
            entry["diagram_archetype"] = archetype
        plan.append(entry)
    if len(plan) < 3:
        return None
    _enforce_plan_visual_diversity(plan)
    blueprint: dict[str, Any] = {
        "title": str(data.get("title", "")).strip()[:120],
        "subtitle": str(data.get("subtitle", "")).strip()[:160],
        "narrative_arc": str(data.get("narrative_arc", "")).strip()[:400],
        "sections": plan,
    }
    if architect_minutes is not None:
        blueprint["target_duration_minutes"] = architect_minutes
    return blueprint


def _enforce_plan_visual_diversity(plan: list[dict[str, str]]) -> None:
    """Cap diagram-family sections at 40% and forbid adjacent diagram-family pairs."""
    cap = max(1, int(len(plan) * 0.4 + 0.5))
    kept = 0
    prev_family = ""
    for entry in plan:
        family = _visual_family(entry.get("visual_hint", "concept"))
        if family == "diagram":
            if kept >= cap or prev_family == "diagram":
                entry["visual_hint"] = "concept"
                entry.pop("diagram_archetype", None)
                family = _visual_family(entry["visual_hint"])
            else:
                kept += 1
        prev_family = family


def _format_blueprint_plan(
    blueprint: Optional[dict[str, Any]],
    min_section_words: int = 0,
    max_section_words: int = 0,
) -> str:
    if not blueprint or not blueprint.get("sections"):
        return ""
    words_note = (
        f" — write {min_section_words}-{max_section_words} narration words" if min_section_words else ""
    )
    lines = []
    for idx, entry in enumerate(blueprint["sections"], start=1):
        line = f"Section {idx}: '{entry['section_title']}' — visual_hint '{entry['visual_hint']}'"
        if entry.get("diagram_archetype"):
            line += f" (diagram archetype: {entry['diagram_archetype']})"
        if entry.get("objective"):
            line += f" — objective: {entry['objective']}"
        line += words_note
        lines.append(line)
    arc = str(blueprint.get("narrative_arc", "")).strip()
    arc_text = f" Narrative arc: {arc}." if arc else ""
    return (
        "STORYBOARD (MANDATORY): A video director has already designed this video's structure."
        + arc_text
        + " Produce EXACTLY these sections in this order, with these section_title and visual_hint values, "
        "and supply the matching visual payload fields for each: "
        + " | ".join(lines)
        + ". Do not add, drop, merge, or reorder sections, and do not change any visual_hint. "
    )


def build_prompt(
    topic: str,
    duration_minutes: float,
    audience: str = "",
    key_points: Any = None,
    tone: str = "",
    blueprint: Optional[dict[str, Any]] = None,
    spine_template: str = "",
    claim_catalog=None,
    visual_focus: str = "",
    three_pilot_enabled: bool = False,
    intake_plan: Optional[dict[str, Any]] = None,
    motion_enabled: Optional[bool] = None,
    diagram_engine: str = "",
    learned_lessons: Optional[list[dict[str, Any]]] = None,
    aspect_ratio: str = "16:9",
    recent_creative_history: Optional[list[dict[str, Any]]] = None,
    style_playbook: Optional[dict[str, Any]] = None,
    words_per_second: Optional[float] = None,
    chars_per_second: Optional[float] = None,
) -> str:
    catalog = compact_claim_catalog(claim_catalog)
    is_short = parse_aspect_ratio(aspect_ratio) == "9:16"
    planned_sections = len(blueprint["sections"]) if blueprint and blueprint.get("sections") else 0
    section_count = planned_sections or (_short_section_range(duration_minutes)[1] if is_short else _target_section_count(duration_minutes))
    target_seconds = _target_narration_seconds(duration_minutes)
    target_words = int(target_seconds * (words_per_second or effective_narration_wps()))
    words_per_section = max(18 if is_short else 24, target_words // max(1, section_count))
    min_section_words, max_section_words = _section_word_range(words_per_section)
    if is_short and words_per_section < max_section_words:
        min_section_words, max_section_words = int(words_per_section * 0.86), words_per_section
    length_guidance = (
        f"Target narration words: about {target_words} words total. "
        f"NARRATION LENGTH (MANDATORY): each section's 'text' must contain {min_section_words}-{max_section_words} words of narration. "
    )
    if chars_per_second:
        chars = round(target_seconds * chars_per_second / section_count)
        min_section_words = round(0.8 * words_per_section)
        max_section_words = round(1.25 * words_per_section)
        length_guidance = (
            f"NARRATION LENGTH: at the selected voice speed, aim for {chars} characters including spaces "
            f"in each section's spoken text, about {words_per_section} words. Use more words for short, plain language "
            "and fewer for longer technical terms. Fill the time with a concrete action, its result and why it matters. "
        )
    section_seconds = max(8, target_seconds // max(1, section_count))
    section_range = f"exactly {section_count} sections" if planned_sections or is_short else f"{max(4, section_count - 1)}-{section_count} sections"
    intake_brief = ""
    if isinstance(intake_plan, dict) and intake_plan.get("request_category"):
        intake_brief = (
            f"REQUEST CATEGORY: {intake_plan['request_category']}. "
            f"EDITORIAL ANGLE: {intake_plan.get('editorial_angle', '')} "
        )
    policy_guidance = ""
    if motion_enabled is False:
        policy_guidance += (
            "MOTION POLICY: Motion graphics are OFF — NEVER set visual_hint to 'motion' or 'motion-three-architecture'. "
        )
    if diagram_engine == "off":
        policy_guidance += (
            "DIAGRAM POLICY: Diagrams are OFF — NEVER set visual_hint to 'diagram', 'architecture', or 'workflow'. "
        )
    if is_short:
        policy_guidance += (
            "VERTICAL SHORTS MODE (9:16): Keep every section punchy (8-14s), hook the viewer in the first 2 seconds, "
            "and use mobile-friendly vertical scenes ('stat_contrast', 'metaphor', 'scoreboard', 'quote_wall', "
            "'scorecard', 'benchmark', 'comparison', or crisp 'concept' cards). Avoid wide multi-column tables or dense diagrams. "
            + SHORT_VOICE
            + "Write whole, natural sentences the way a person speaks, never clipped notes. "
        )
    single_pass_history = ""
    if not planned_sections and recent_creative_history:
        cat_k = str((intake_plan or {}).get("request_category") or "")
        single_pass_history = _creative_history_prompt_block(
            recent_creative_history,
            request_category=cat_k,
            topic=topic,
            target="architect",
        )
    single_pass_style = format_style_playbook_for_prompt(style_playbook, target="architect")
    if single_pass_style:
        single_pass_style += " "
    brief = (
        _format_brief(audience, key_points, tone)
        + _direction(intake_plan, spine_template)
        + _format_visual_focus(visual_focus)
        + _format_three_pilot_guidance(three_pilot_enabled)
        + single_pass_history
        + single_pass_style
        + policy_guidance
        + format_lessons_for_prompt(learned_lessons)
        + intake_brief
        + _format_blueprint_plan(blueprint, min_section_words, max_section_words)
    )
    brief += (
        f"CLAIM CATALOG (immutable reference metadata): {json.dumps(catalog, ensure_ascii=True)}. "
        "Every section MUST include claim_ids: a list of supplied claim_id values used by that section, "
        "or [] when none apply. Never invent, rename or duplicate IDs. User briefs and storyboards are not "
        "factual evidence. Claim IDs belong only in metadata, never narration or visible labels. "
        "A reference identifies provenance; it does not prove a paraphrase is supported. "
        "Every section must declare content_kind: factual, explanatory, illustrative or unknown. "
        "Use factual for real-world assertions (including mixed sections), explanatory for mechanisms, "
        "illustrative only for explicitly hypothetical/fictional examples, and unknown when uncertain. "
        "Disclose illustrative examples in spoken text with a natural lead-in such as 'Imagine…', 'Suppose…', 'Picture this:' or 'Say you…' (never the stiff noun 'this hypothetical', and never a key point that only says 'hypothetical'); do not label real-world allegations "
        "illustrative to avoid evidence. Labels never waive evidence or semantic review. "
        "EVIDENCE FIRST: Link substantive factual assertions to applicable catalog claims. If none apply, "
        "keep claim_ids empty and leave that fact out, or explain the general mechanism without figures. "
        "Do not imply verification or observed results. The viewer never sees this research: never mention sources, claims, "
        "data or measurements that were supplied, missing or unavailable to you, in narration, title, subtitle or labels. "
        "An empty catalog does not authorize invented facts, sources, commands or benchmarks. "
        "Grounding and honest disclosure take priority over storyboard, word-count and visual-density demands. "
    )
    aud_profile = _audience_profile(audience)
    if aud_profile == "general_public":
        script_opener = (
            f"Write a polished, clear, engaging mainstream YouTube script for a {_duration_label(duration_minutes)} video about '{topic}'. "
            "Write like a sharp, relatable science-and-tech storyteller explaining an important development to everyday viewers: clear, plain-English, and grounded. "
        )
        visual_depth_rule = (
            "For this general public audience, omit 'code', 'config_snippet', and 'command_list' and avoid 'terminal', 'config', and 'code' visual_hint values; "
            "use clear comparisons, scorecards, tables, simple conceptual visuals, and everyday real-world examples instead. "
        )
        concrete_example_rule = (
            "Include concrete, relatable everyday examples and clear 'what this means for normal users' takeaways rather than developer commands, configs, or deep implementation jargon. "
        )
    elif aud_profile == "tech_curious":
        script_opener = (
            f"Write a polished, accessible tech YouTube script for a {_duration_label(duration_minutes)} video about '{topic}'. "
            "Write like an insightful tech explainer speaking to curious general viewers: crisp, accessible, and practical, explaining any technical terms in plain English. "
        )
        visual_depth_rule = (
            "Keep visuals approachable: prefer comparisons, scorecards, tables, benchmarks, and clear conceptual explanations over dense 'terminal', 'config', or 'code' panels. "
        )
        concrete_example_rule = (
            "Include concrete practical examples and clear real-world implications that any tech-curious viewer can immediately follow. "
        )
    else:
        script_opener = (
            f"Write a polished, authoritative technical YouTube script for a {_duration_label(duration_minutes)} video about '{topic}'. "
            "Write like a senior engineer briefing an informed audience: confident, precise, and high-signal. "
        )
        visual_depth_rule = (
            "For technical topics, use 'terminal', 'config', or 'code' only when the viewer needs to inspect a supported example. "
        )
        concrete_example_rule = (
            "For technical topics, include at least one genuinely concrete section using real examples: commands, config, code, or architecture details that practitioners would recognize. "
        )
    return (
        script_opener
        + "Sound natural and engaging, but never hyped, salesy, or theatrical. Avoid rhetorical padding, exaggerated reactions, and empty enthusiasm. "
        + NO_NAMES
        + "Explain it to one person beside you. Ask a concrete question, show the step that answers it, and explain the consequence. "
        + "Use contractions and vary sentence length. Give a new number or surprising result a brief sentence of its own. "
        + "Keep one example alive across sections and use the same names for the same things. Avoid reading bullets verbatim. "
        + "TONE (ZERO TOLERANCE): NEVER start any section with conversational filler or affirmation words. "
        + "Banned openers include: 'Exactly', 'Absolutely', 'Sure', 'Alright', 'Well', 'Great', 'Right', 'So', 'Now', 'Next', 'Then', 'Finally', 'Furthermore', 'Moreover', 'Ultimately', 'OK', 'Okay', 'Indeed', 'Certainly', 'Of course', 'Definitely'. "
        + "Begin with a direct observation, action, or specific question grounded in the current visual. "
        + "SECTION OPENER VARIETY (MANDATORY): No two sections may start with the same word or phrase. Vary your openers across the entire script. Do NOT start multiple sections with the topic keyword (e.g. if the topic is 'AI', do NOT start sections with 'AI' repeatedly). Use diverse entry points: action, observation, contrast, question, statistic, scenario, mechanism, consequence. "
        + "TRANSITIONS: Each section should flow naturally into the next. Use subtle connective tissue (adversatives like 'but', 'however', 'yet'; additions like 'beyond that', 'additionally'; progressions like 'once X is in place', 'with that handled') — but NEVER start with banned filler words. "
        + "WHOLE-SCRIPT COHERENCE: Follow one question through the evidence and show how the answer changes what the viewer would do. Explain 'number + so what?' whenever citing metrics or pricing, and steelman both strengths and caveats. "
        + "ANTI-WHITEPAPER STORYTELLING (MANDATORY): Sound like a crisp, human editorial storyteller — NEVER like a corporate whitepaper or academic abstract. "
        + "Banned whitepaper openers include: 'Production engineering teams often assume...', 'Rigorous evaluation across...', 'Architectural decisions inevitably involve...', 'Modern software organizations increasingly...', 'In today\\'s rapidly evolving landscape...'. "
        + "EVERYDAY METRIC TRANSLATION: Whenever you cite raw API rates, token counts, or abstract benchmark scores, immediately translate what they mean in everyday life (e.g. cost per real task or video, subscription tier impact, or minutes saved). "
        + "GROUNDED COMPARISONS & CAVEATS: Include a clear caveat on where the subject does NOT win or what still breaks. NEVER invent placeholder or unverified rival models (e.g. 'Model A', 'Competitor X', 'Sovereign-70B') in charts or tables — only chart entities grounded in the topic or CLAIM CATALOG, and always include at least 2 real items in any 'benchmark', 'leaderboard', or 'comparison' visual (or use 'scorecard'/'concept' when only one subject has numbers). "
        + "COLD OPEN: Begin with a specific counter-intuitive finding, recent backstory/tension, failure, or direct viewer stake in the first 15 seconds and the concrete lesson the viewer will learn. "
        + "Use a documented incident only with applicable evidence; otherwise make clear the scenario is made up with a natural lead-in such as 'Imagine…', 'Suppose…', 'Picture this:' or 'Say you…' (never the stiff noun 'this hypothetical', and never a key point that only says 'hypothetical'). "
        + "TEXT FIELD RULES: The 'text' field is narration read aloud by TTS. Write it in natural, readable English prose. "
        + "Do NOT phoneticize or space-separate acronyms. Write 'HTTP', 'HTTPS', 'IP', 'TCP', 'UDP', 'DNS', 'TLS', 'SSL', 'SSH', 'API', 'CPU', 'GPU', 'SQL', 'CLI', 'VPN', 'URL', 'VIP' as normal uppercase acronyms — the TTS engine handles them correctly. "
        + "Do NOT write 'soo doo' for sudo, 'w get' for wget, 'ch mod' for chmod, or 'slash etsy' for /etc. Write command names normally (sudo, wget, chmod, /etc) — the TTS voice pronounces them fine. "
        + "Do NOT use raw code symbols (!, -, --, /, :, =) in the text field. Instead, describe them in words if needed: 'the dash r f flag', 'the /etc directory'. "
        + "FIELD SEPARATION: Keep code, config_snippet and command_list literal, never phoneticized. These are displayed, not spoken. "
        + "Use identified real tools and supported syntax, not generic monitoring-tool or dashboard commands. "
        + "Never claim generated commands were executed or outputs observed. If executable syntax is unsupported, "
        + "omit command_list and use clearly labeled non-executable pseudocode in code or a conceptual visual. "
        + "Disclose illustrative payloads in spoken text and visible section_title/key_points; explain placeholder "
        + "identifiers, example domains, versions and numeric values rather than presenting them as deployable defaults. "
        + "Deepen supported mechanisms and trade-offs, not invented facts or unsupported advanced tips. "
        + f"{brief}"
        + "Return ONLY valid JSON with schema: "
        + "{\"title\":\"...\",\"subtitle\":\"...\",\"sections\":[{\"id\":\"s1\",\"text\":\"...\",\"content_kind\":\"unknown\",\"claim_ids\":[],\"code\":\"...\",\"config_snippet\":\"...\",\"command_list\":[\"...\"],\"key_points\":[\"...\"],\"table_headers\":[\"Area\",\"Before\",\"After\"],\"table_rows\":[[\"Triage\",\"Manual\",\"AI-assisted\"]],\"comparison_items\":[{\"label\":\"Before\",\"value\":\"Manual\",\"detail\":\"Raw alert review\"}],\"benchmark_chart\":{\"title\":\"...\",\"orientation\":\"horizontal\",\"items\":[{\"label\":\"Model A\",\"value\":61,\"display_value\":\"61\",\"tag\":\"thinking: xhigh\",\"highlight\":true}]},\"leaderboard_items\":[{\"rank\":1,\"name\":\"Model A\",\"score\":\"1,453\",\"highlight\":true}],\"metric_cards\":[{\"label\":\"Input Price\",\"value\":\"$3\",\"sublabel\":\"per 1M tokens\",\"badge\":\"Launch\",\"tone\":\"hero\"}],\"editorial_clipping\":{\"headline\":\"...\",\"excerpt\":\"...\",\"highlight_phrase\":\"...\",\"highlight_tone\":\"blue\",\"source_label\":\"Official Blog\"},\"stat_contrast\":{\"before_label\":\"Previous\",\"before_value\":\"$6.00\",\"after_label\":\"New\",\"after_value\":\"$2.00\",\"delta_badge\":\"-67%\",\"kicker\":\"Cuts daily run cost\",\"tone\":\"positive\"},\"quote_wall\":[{\"quote\":\"...\",\"author\":\"...\",\"role\":\"...\",\"source\":\"...\",\"highlight_phrase\":\"...\"}],\"scoreboard\":{\"left_name\":\"Model A\",\"right_name\":\"Model B\",\"left_score\":3,\"right_score\":2,\"rounds\":[{\"category\":\"Coding\",\"winner\":\"left\",\"note\":\"...\"}],\"verdict\":\"...\"},\"metaphor\":{\"kind\":\"ratio_strip\",\"headline\":\"...\",\"ratio_filled\":4,\"ratio_total\":5,\"items\":[\"Step 1\"]},\"stinger_data\":{\"chapter_number\":\"02\",\"chapter_title\":\"Why ==Cost== Matters\",\"kicker\":\"...\",\"surface\":\"cream\"},\"code_callouts\":[{\"line\":3,\"label\":\"Key check\",\"tone\":\"risk\"}],\"source_citation\":\"Official Docs · Nov 2026\",\"diagram_nodes\":[{\"id\":\"n1\",\"label\":\"...\",\"kind\":\"service\",\"tone\":\"control\"}],\"diagram_edges\":[{\"from\":\"n1\",\"to\":\"n2\",\"label\":\"...\"}],\"visual_hint\":\"code\",\"visual_icon\":\"terminal\",\"section_title\":\"Short ==Title==\",\"duration_seconds\":15}]}. "
        + f"Use {section_range}. Hard duration budget: total narration must fit within {target_seconds} seconds, leaving room for transitions and outro. "
        + length_guidance
        + f"Set each section's 'duration_seconds' to approximately {section_seconds} seconds — the narration words above genuinely fill that time; do NOT lowball it. "
        + "Too-short narration leaves silent dead air on screen, which is unacceptable; fill each section's duration with substantive spoken content. "
        + "The 'code' field is optional. If the topic involves programming, scripts, or technical tutorials, include a 'code' field with the relevant code snippet to display alongside the narration text. "
        + "If the topic is non-technical, omit the 'code' field. Do not force code snippets if they aren't relevant. "
        + "VISUAL FIELDS (REQUIRED for every section): "
        + "- 'section_title': A short 2-5 word title for this section (optional: wrap 1-2 emphasis words in ==phrase== for serif italic contrast). "
        + "- 'visual_hint': One of: 'code', 'diagram', 'architecture', 'terminal', 'concept', 'motion', 'comparison', 'benchmark', 'leaderboard', 'scorecard', 'editorial', 'stat_contrast', 'quote_wall', 'scoreboard', 'metaphor', 'stinger', 'list', 'demo', 'workflow', 'config', 'timeline', 'table'. "
        + "  For conceptual scenes you can specify layout_variant as step-timeline for a sequence, spotlight-grid for distinct alternatives, or split-signals for a focused explanation. "
        + "  Use 'benchmark' for quantitative score bars, 'leaderboard' for ranked results, 'scorecard' for metric/pricing cards, 'editorial' for official clipping + data split-screen, 'stat_contrast' for before/after hero metric leaps, 'quote_wall' for sourced reaction quotes, 'scoreboard' for round-by-round head-to-head comparisons, 'metaphor' for ratio strips / timers / replaces crossing cards, 'stinger' for chapter dividers, 'architecture' or 'diagram' when explaining systems/components, 'workflow' for step-by-step flows, 'terminal' for commands, 'config' for YAML/JSON/TOML snippets. "
        + "Choose each visual for the spoken explanation. Never invent data or commands to meet a visual quota. "
        + "'diagram', 'architecture', and 'workflow' ALL render as a diagram on screen — they count as ONE visual family. "
        + "No more than 40% of sections may be diagram-family in total, and no two consecutive sections may both be diagram-family. "
        + "Reserve diagrams for sections where spatial structure (components, data flow, feedback) is itself the lesson; "
        + "elsewhere prefer benchmarks, editorial split-screens, stat_contrast, quote_wall, scoreboard, metaphor, scorecards, leaderboards, tables, comparisons, terminal walkthroughs, config/code files, or concept bullets. "
        + visual_depth_rule
        + "Never make every section a diagram. "
        + "If visual_hint is 'table', provide table_headers with 2-4 headers and table_rows with 2-5 rows. "
        + "If visual_hint is 'comparison', provide comparison_items with 2-4 objects containing label, value, and detail (never invent unverified dollar costs, percentages, or latency seconds — use CLAIM CATALOG figures or qualitative contrasts). "
        + "If visual_hint is 'benchmark', provide benchmark_chart (ONLY with numeric values supported by catalog claims or explicitly disclosed illustrative numbers). "
        + "If visual_hint is 'leaderboard', provide leaderboard_items (2-6 ranked rows). If visual_hint is 'scorecard', provide metric_cards (2-4 cards). If visual_hint is 'editorial', provide editorial_clipping with an exact/faithful short excerpt derived from verified research claims (NEVER fabricate official System Card or blog quotes without linked claim_ids) and highlight_phrase, optionally paired with benchmark_chart/metric_cards/leaderboard_items. "
        + "If visual_hint is 'stat_contrast', provide stat_contrast with before_label, before_value, after_label, after_value, optional delta_badge, kicker, and tone ('positive'|'warning'|'neutral' — always set tone='warning' when the delta represents higher cost, higher latency, or a regression, and NEVER invent unverified comparison dollar figures or percentages). "
        + "If visual_hint is 'quote_wall', provide quote_wall (1-3 sourced cards with quote, author, optional role/source/highlight_phrase). "
        + "If visual_hint is 'scoreboard', provide scoreboard (left_name, right_name, left_score, right_score, 1-5 rounds with category/winner/note). "
        + "If visual_hint is 'metaphor', provide metaphor with headline, kind and every field for that kind. 'replaces_crossing' needs legacy_label and modern_label. 'ratio_strip' needs ratio_filled, ratio_total and one item per slot. 'radial_timer' needs timer_value and timer_unit. An incomplete card is removed. "
        + "OPENING DEMONSTRATION: When the topic involves pointing a phone at something, or working on a screen, show that in section one. "
        + "Name the real object in the first or second sentence, use visual_hint 'demo', and add device_demo={'surface':'phone'|'screen','subject':'the exact words you say for the object'}. "
        + "Do not add a metaphor or chart to that section. Omit device_demo when the topic has no physical or on-screen action. "
        + "If visual_hint is 'stinger', provide stinger_data (chapter_number, chapter_title, optional kicker, surface='cream'|'accent'|'dark'). "
        + "DIAGRAM QUALITY: Never use only 2 nodes. Diagram, architecture, and workflow sections should have 4-5 concrete nodes (minimum 3). "
        + "- 'visual_icon': A single keyword for the section's icon (e.g. 'server', 'database', 'lock', 'code', 'terminal', 'cloud', 'cpu', 'network', 'file', 'shield', 'rocket', 'settings', 'layers', 'zap', 'globe', 'git-branch'). Must be a valid lucide icon name. "
        + "- 'key_points': 2-4 short on-screen bullets (2-6 words each) that make the scene clearer and more concrete. "
        + "TOPIC ALIGNMENT (MANDATORY): every section's visuals must match that exact section's topic and narrative. "
        + "SPOKEN CUES: Give each visual item a short, distinctive noun phrase. Say that exact phrase once, naturally, "
        + "where the item should appear. Name the first visible object in the opening sentence. "
        + "Use a fresh sentence for each step. Explain what changed and why before moving on. "
        + "Avoid announcing slide titles, colors, camera moves or a list of upcoming points. "
        + "VOICE DIRECTION: Speak to one listener. Use a genuine question only when the next line answers it. "
        + "Give that answer a short sentence of its own. Use a concrete subject followed by its action, "
        + "then explain the consequence in a longer phrase. Let punctuation create natural breathing room. "
        + "Write the action first, then derive each short label from words already spoken. "
        + "Do not make a heading the subject of a sentence. Prefer 'Point the camera at the loose cable' "
        + "over 'Fixing Hardware uses your camera'. Keep a single factual idea per sentence. "
        + "Separate easily confused quantities, especially teens and tens. Put the count next to its noun "
        + "and give a new total a sentence of its own. Preserve the exact value, unit and qualifier. "
        + "Emphasize one important result by placing it at the end of a clause. Keep commands and values exact. "
        + "Never put acting notes, SSML, all-caps emphasis or pause markers into narration. "
        + "VISUAL-NARRATION SYNC (MANDATORY): for EVERY section, walk through key_points, comparison_items, table_rows, "
        + "benchmark_chart.items, leaderboard_items, metric_cards, stat_contrast before/after figures, and command_list in the exact same order as they are "
        + "spoken in 'text'. EVERY specific dollar figure, percentage, multiplier, or named contender shown in stat_contrast, metric_cards, benchmark_chart, or table_rows "
        + "MUST be explicitly spoken in THAT SAME section's 'text' — never put another section's numbers on screen, never leave a displayed card/row/number unspoken, "
        + "and never silently replace comparison/table sections with generic motion bars. "
        + "If content_kind is 'illustrative', open the example in 'text' with 'Imagine', 'Suppose', 'Picture this' or 'Say you' (never 'In this hypothetical'). "
        + "Do NOT use Kubernetes, Docker, SQL, or any other domain defaults unless the section explicitly discusses them. "
        + "If visual_hint is 'terminal', provide 'command_list' with supported executable commands ONLY (never put stderr/log output lines inside command_list — use 'code' for error traces or logs) and explain their prerequisites; do not pad to a command count or promise copy-paste safety. "
        + "If visual_hint is 'config' or 'code', provide 'config_snippet' (or 'code') tailored to the section topic. "
        + "SNIPPET DEPTH: Prefer 6-14 meaningful lines when supported, using real JSON newline escapes (never a literal backslash-n sequence). "
        + "Never invent keys, versions, AMIs or numeric defaults to fill a panel; illustrative literals remain subject to numeric/evidence checks. "
        + "If visual_hint is 'diagram'/'architecture'/'workflow', provide 'diagram_nodes' (4-5 items preferred, minimum 3) and 'diagram_edges' (2-8 items). Keep diagrams readable and concrete. "
        + "DIAGRAM TOPOLOGY: vary diagram shapes across the video — include at least one branching, fan-in, or feedback edge where the system allows. Do NOT default every diagram to a linear three-box chain. "
        + "Each diagram node must include id, label, a 'kind', and optional tone ('control'|'infra'|'workload'). "
        + "NODE KINDS (MANDATORY for diagram nodes): set 'kind' to the real component type so the renderer draws true "
        + "infrastructure shapes: 'service'|'api'|'app'|'model' (services), 'database'|'storage'|'cache' (data stores), "
        + "'queue'|'broker'|'stream'|'scheduler' (async/messaging), 'gateway'|'decision' (routing), 'cloud'|'external'|'saas' "
        + "(third-party/cloud), 'user'|'client'|'team' (actors), 'monitor'|'security'|'control' (cross-cutting). "
        + "A realistic infra diagram mixes kinds — e.g. client -> gateway -> service -> database with a queue branch — "
        + "never five identical generic boxes. "
        + "Each diagram edge must include from, to, and optional label. Node ids in edges must exist in diagram_nodes. "
        + "DIAGRAM LABELS: Write diagram node labels and edge labels using normal acronyms (HTTP, API, DNS, etc.), not spaced-out letters. Node labels max 2-3 words (<= 22 chars); edge labels max 1-2 short words (<= 18 chars). "
        + "SHOT STRUCTURE: Keep the same object in view while explaining a change. Reveal each detail on its spoken cue. Change the layout only when the explanation needs it. "
        + concrete_example_rule
        + "Sections should be 10-45 seconds, and shorter videos must prefer fewer, denser sections over long lists."
    )
