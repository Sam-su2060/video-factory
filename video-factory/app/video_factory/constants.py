"""Pure stdlib configuration constants, allowlists, and ValueError parsers."""

import os
import re


MAX_KEY_POINT_CHARS = 300
# Keep the visible gap between sections near 1s total: kept mp3 silence
# (~0.25s) + this cap + lead-in/tail padding (17 frames).
SECTION_MAX_TRAILING_SILENCE_SECONDS = 0.25
DEFAULT_AUTO_DURATION_MINUTES = 4


def _narration_wps_base() -> float:
    raw = os.environ.get("VIDEO_FACTORY_NARRATION_WPS", "2.0").strip()
    try:
        value = float(raw)
    except ValueError:
        value = 2.0
    return max(1.6, min(3.0, value))


NARRATION_WORDS_PER_SECOND = _narration_wps_base()


def tts_speed_multiplier() -> float:
    """Global narration pace multiplier applied over per-section pacing."""
    raw = os.environ.get("VIDEO_FACTORY_TTS_SPEED_MULTIPLIER", "1.1").strip()
    try:
        value = float(raw)
    except ValueError:
        value = 1.1
    return max(0.8, min(1.4, value))


def effective_narration_wps() -> float:
    """Words per second the TTS voice actually delivers at the configured pace."""
    return _narration_wps_base() * tts_speed_multiplier()


VALID_VISUAL_HINTS = {
    "code",
    "diagram",
    "architecture",
    "terminal",
    "concept",
    "motion",
    "comparison",
    "list",
    "demo",
    "workflow",
    "config",
    "timeline",
    "table",
    "benchmark",
    "leaderboard",
    "scorecard",
    "editorial",
    "stat_contrast",
    "quote_wall",
    "scoreboard",
    "metaphor",
    "stinger",
}

VISUAL_HINT_ALIASES = {
    "flow": "workflow",
    "flowchart": "workflow",
    "system": "architecture",
    "topology": "architecture",
    "cli": "terminal",
    "commands": "terminal",
    "yaml": "config",
    "json": "config",
    "manifest": "config",
    "chart": "benchmark",
    "metrics": "scorecard",
    "pricing": "scorecard",
    "specs": "scorecard",
    "ranking": "leaderboard",
    "rankings": "leaderboard",
    "clipping": "editorial",
    "document": "editorial",
    "evidence_split": "editorial",
    "before_after": "stat_contrast",
    "reactions": "quote_wall",
    "quotes": "quote_wall",
    "score": "scoreboard",
    "chapter": "stinger",
}

# 'diagram', 'architecture', and 'workflow' all render as a diagram panel, so
# diversity rules must operate on render families, not raw hint strings.
DIAGRAM_FAMILY_HINTS = {"diagram", "architecture", "workflow"}
SNIPPET_FAMILY_HINTS = {"code", "config"}

# Component kinds the LLM can tag diagram nodes with; each maps to a draw.io
# shape so rendered diagrams read as real infrastructure, not uniform boxes.
NODE_KIND_SHAPES = {
    "database": "cylinder",
    "storage": "cylinder",
    "cache": "cylinder",
    "queue": "hexagon",
    "broker": "hexagon",
    "stream": "hexagon",
    "scheduler": "hexagon",
    "cloud": "cloud",
    "external": "cloud",
    "saas": "cloud",
    "internet": "cloud",
    "user": "ellipse",
    "client": "ellipse",
    "team": "ellipse",
    "actor": "ellipse",
    "decision": "diamond",
    "gateway": "diamond",
    "service": "rounded",
    "api": "rounded",
    "app": "rounded",
    "model": "rounded",
    "monitor": "process",
    "security": "process",
    "control": "process",
}


def _visual_family(hint: str) -> str:
    value = str(hint or "concept").strip().lower()
    if value in DIAGRAM_FAMILY_HINTS:
        return "diagram"
    if value in SNIPPET_FAMILY_HINTS:
        return "snippet"
    if value == "terminal":
        return "terminal"
    if value == "table":
        return "table"
    if value == "comparison":
        return "comparison"
    if value == "motion":
        return "motion"
    return "concept"


SPINE_TEMPLATES = {
    "how_it_works": "problem, mechanism, worked example, limits, practical takeaway",
    "walkthrough": "goal and prerequisites, ordered steps, verification, rollback, takeaway",
    "comparison": "decision, evaluation criteria, supported evidence, trade-offs, recommendation",
    "release_explainer": "what changed, before and after, migration, limits, next action",
    "incident_analysis": "symptom, evidence, cause, remediation, prevention",
}

THEME_PALETTES = (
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

ALLOWED_SCRIPT_MODELS = (
    "openai/gpt-6.2-sol",
    "google/gemini-helium",
    "openai/gpt-6.1-terra",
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
_OPENROUTER_MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,40}/[a-z0-9][a-z0-9._:-]{0,80}$")
ALLOWED_REASONING_EFFORTS = (
    "none",
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
)
FRAME_COLORS = (
    "purple",
    "cyan",
    "emerald",
    "blue",
    "amber",
    "rose",
    "theme",
    "none",
)

VISUAL_FOCUS_GUIDANCE = {
    "diagrams": (
        "VISUAL FOCUS (diagrams): Favor sleek architecture and workflow diagrams where spatial structure "
        "teaches the concept (still respecting the non-adjacent diagram rule and keeping every diagram concrete "
        "with 3-5 real labeled nodes). "
    ),
    "code": (
        "VISUAL FOCUS (code): Favor syntax-highlighted code, config snippets, and terminal command "
        "walkthroughs whenever grounded in the topic. "
    ),
    "motion": (
        "VISUAL FOCUS (motion): Show changes in a system flow using visual_hint 'motion' "
        "or 'concept' with 3-4 sequential flow key_points (and NO code, config_snippet, command_list, or "
        "diagram_nodes on those sections) so kinetic 2D/3D motion architecture scenes trigger cleanly alongside "
        "crisp supporting visuals. "
    ),
    "tables": (
        "VISUAL FOCUS (tables): Favor structured comparison cards and decision tables for trade-offs, "
        "benchmarks, and criteria matrices. "
    ),
    "editorial": (
        "VISUAL FOCUS (editorial): Favor clean data journalism treatments — 'editorial' split-screen "
        "document clippings paired with 'benchmark' bar charts, 'leaderboard' rankings, and 'scorecard' "
        "metric/pricing cards anchored to verified source claims. "
    ),
}

ALLOWED_ASPECT_RATIOS = ("16:9", "9:16")
_TTS_VOICE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def parse_spine_template(value) -> str:
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or value.strip().lower() not in SPINE_TEMPLATES:
        raise ValueError("Invalid spine_template")
    return value.strip().lower()


def parse_aspect_ratio(value) -> str:
    if value is None or value == "":
        return "16:9"
    if not isinstance(value, str):
        raise ValueError("Invalid aspect_ratio")
    cleaned = value.strip().lower()
    if cleaned in {"", "auto", "default", "16:9"}:
        return "16:9"
    if cleaned == "9:16":
        return "9:16"
    raise ValueError("aspect_ratio must be '16:9' or '9:16'")


def parse_description_footer(value) -> str:
    if value is None or value == "":
        return ""
    if not isinstance(value, str):
        raise ValueError("Invalid description_footer")
    normalized = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    if len(normalized) > 600:
        raise ValueError("description_footer is too long (max 600 chars)")
    return normalized


def parse_visual_focus(value) -> str:
    if value is None or value == "":
        return ""
    if not isinstance(value, str):
        raise ValueError("Invalid visual_focus")
    cleaned = value.strip().lower()
    if cleaned in {"", "auto"}:
        return ""
    if cleaned not in VISUAL_FOCUS_GUIDANCE:
        raise ValueError("Invalid visual_focus")
    return cleaned


def _format_visual_focus(value) -> str:
    name = parse_visual_focus(value)
    return VISUAL_FOCUS_GUIDANCE[name] if name else ""


def _minutes_from_seconds(seconds: int):
    return seconds // 60 if seconds % 60 == 0 else seconds / 60


def _duration_label(minutes) -> str:
    seconds = int(round(float(minutes) * 60))
    return f"{seconds // 60}-minute" if seconds % 60 == 0 else f"{seconds}-second"


def _format_spine(value) -> str:
    name = parse_spine_template(value)
    return (f"NARRATIVE SPINE ({name}): {SPINE_TEMPLATES[name]}. "
            "Do not add unsupported facts to fill this template. ") if name else ""


_GENERAL_PUBLIC_AUDIENCE_RE = re.compile(
    r"\b(?:general public|everyday users?|normal users?|public users?|non[- ]?technical|beginners?|laypeople|layperson|mainstream|broad audience|everyone|regular users?|consumers?|plain english|no jargon|avoid code)\b",
    re.IGNORECASE,
)
_TECH_CURIOUS_AUDIENCE_RE = re.compile(
    r"\b(?:tech[- ]?curious|curious|enthusiasts?|creators?|founders?|executives?|business|managers?|product managers?|non[- ]?engineers?|accessible)\b",
    re.IGNORECASE,
)
_DEEP_TECH_AUDIENCE_RE = re.compile(
    r"\b(?:senior engineers?|technical specialists?|deep architecture|system internals|platform engineers?|devops|sre|kernel|ml researchers?|practitioners?|developers?)\b",
    re.IGNORECASE,
)


def _audience_profile(audience: str = "") -> str:
    """Classify an optional free-text audience string into general_public, tech_curious, or technical."""
    aud = str(audience or "").strip()
    if not aud:
        return "technical"
    if _GENERAL_PUBLIC_AUDIENCE_RE.search(aud) and not _DEEP_TECH_AUDIENCE_RE.search(aud):
        return "general_public"
    if _TECH_CURIOUS_AUDIENCE_RE.search(aud) and not _DEEP_TECH_AUDIENCE_RE.search(aud):
        return "tech_curious"
    return "technical"
