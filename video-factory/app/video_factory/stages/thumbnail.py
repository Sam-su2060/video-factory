"""Topic-tailored hybrid thumbnail generation (stdlib-only HTTP/FFmpeg orchestration).

Generates a text-free 16:9 topic visual via OpenRouter's multimodal image endpoint
(e.g. ``google/gemini-3.1-flash-image``), normalizes it to 1280x720 PNG, and
provides size-enforcement helpers to keep final composited thumbnails strictly
under YouTube's 2 MiB custom thumbnail limit.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any, Callable
import urllib.error
import urllib.request

from .creative_history import choose_novel_thumbnail_layout
from .chart_scale import stated_maximum
from .demonstration import SUBJECTS

THUMBNAIL_MODES = (
    "auto",
    "remotion_data",
    "metric_contrast",
    "blueprint_schematic",
    "editorial_poster",
    "ai_hybrid",
    "bold_banner",
    "split_vs",
    "remotion_template",
)
THUMBNAIL_LAYOUTS = (
    "demonstration",
    "demo_detail",
    "data_hero",
    "metric_contrast",
    "blueprint_schematic",
    "editorial_poster",
    "ai_hybrid",
    "bold_banner",
    "split_vs",
)
DEFAULT_THUMBNAIL_MODE = "remotion_data"
DEFAULT_THUMBNAIL_IMAGE_MODEL = "google/gemini-3.1-flash-image"
OPENROUTER_MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,40}/[a-z0-9][a-z0-9._:-]{0,80}$")

GENERIC_THUMBNAIL_HOOKS = frozenset({
    "SYSTEMS BREAKDOWN",
    "SYSTEM BREAKDOWN",
    "DEEP DIVE",
    "SYSTEMS DEEP DIVE",
    "TECH OVERVIEW",
    "TECHNICAL GUIDE",
    "TECHNICAL OVERVIEW",
    "ENGINEERING REVIEW",
    "ENGINEERING BREAKDOWN",
    "FULL ANALYSIS",
    "FULL BREAKDOWN",
    "COMPLETE GUIDE",
    "SYSTEM OVERVIEW",
    "ARCHITECTURE GUIDE",
    "ARCHITECTURE BREAKDOWN",
    "OVERVIEW",
    "EXPLAINED",
    "VIDEO SUMMARY",
})

TRAILING_CONNECTOR_WORDS = frozenset({
    "and",
    "or",
    "of",
    "the",
    "for",
    "to",
    "with",
    "in",
    "on",
    "at",
    "by",
    "vs",
    "from",
    "a",
    "an",
    "&",
    "as",
    "into",
    "about",
    "via",
})

_LEADIN_TOPIC_RE = re.compile(
    r"^(?:deep\s+dive\s+(?:into|on)|complete\s+guide\s+to|guide\s+to|overview\s+of|"
    r"explaining|understanding|how\s+does|how\s+do|how\s+to|what\s+is|what\s+are|"
    r"why\s+is|why\s+are|comparing|compare|inside)\s+",
    re.IGNORECASE,
)
_VS_PAIR_RE = re.compile(
    r"([A-Za-z0-9][A-Za-z0-9.+/_ -]{1,36}?)\s+(?:vs\.?|versus)\s+([A-Za-z0-9][A-Za-z0-9.+/_ -]{1,36})",
    re.IGNORECASE,
)

THUMBNAIL_WIDTH = 1280
THUMBNAIL_HEIGHT = 720
MAX_YOUTUBE_THUMBNAIL_BYTES = 2 * 1024 * 1024
SAFE_YOUTUBE_PNG_TARGET_BYTES = 1_950_000
MAX_RAW_IMAGE_BYTES = 16 * 1024 * 1024
MAX_CUSTOM_PROMPT_CHARS = 600

_PALETTE_MOODS: dict[str, str] = {
    "midnight-cyan": "deep midnight navy background with glowing electric cyan and cobalt highlights",
    "teal-frost": "dark slate-teal obsidian atmosphere with crisp frost-cyan and aquamarine highlights",
    "indigo-violet": "deep indigo-black studio lighting with luminous violet and electric purple energy accents",
    "emerald-ops": "dark obsidian operations-center backdrop with luminous emerald green and teal telemetry accents",
    "purple-neon": "deep dark obsidian background with vivid electric purple and magenta-cyan studio rim lighting",
    "amber-incident": "dark charcoal slate lighting with warm glowing amber-gold and subtle coral highlights",
    "rose-pulse": "deep dark obsidian studio lighting with vibrant rose-crimson and electric violet highlights",
    "editorial-obsidian": "matte dark obsidian editorial studio lighting with crisp silver-white and subtle cyan-violet accents",
}

_FRAME_MOODS: dict[str, str] = {
    "purple": "electric purple and cyan studio accent lighting",
    "cyan": "neon cyan and deep cobalt studio accent lighting",
    "emerald": "luminous emerald and dark teal studio accent lighting",
    "blue": "crisp sapphire blue and ice-cyan studio accent lighting",
    "amber": "warm amber gold and obsidian studio accent lighting",
    "rose": "vivid rose-pink and violet studio accent lighting",
}

# Looks for picture thumbnails. Each names a backdrop for the image model and the
# text colours that stay readable on it, so neighbouring videos differ at a glance.
THUMBNAIL_ART_STYLES: dict[str, dict[str, str]] = {
    "cobalt": {"backdrop": "a saturated cobalt-blue seamless studio backdrop with bright, even product lighting",
               "scrim": "#0a2fb0", "accent": "#ffe14a"},
    "daylight": {"backdrop": "a believable everyday setting in natural window light, its background softly blurred",
                 "scrim": "#0b0f17", "accent": "#ffd23f"},
    "crimson": {"backdrop": "a saturated crimson-red seamless studio backdrop with bright, even product lighting",
                "scrim": "#8f0d1f", "accent": "#ffe14a"},
    "emerald": {"backdrop": "a saturated emerald-green seamless studio backdrop with bright, even product lighting",
                "scrim": "#04583a", "accent": "#ffe14a"},
    "dramatic": {"backdrop": "a near-black studio with one hard spotlight and vivid coloured rim light",
                 "scrim": "#05070d", "accent": "#ffd23f"},
    "sunset": {"backdrop": "a saturated warm orange seamless studio backdrop with bright, even product lighting",
               "scrim": "#a83408", "accent": "#fff0a6"},
    "violet": {"backdrop": "a saturated violet seamless studio backdrop with bright, even product lighting",
               "scrim": "#43188f", "accent": "#7df9ff"},
}
PICTURE_LAYOUTS = frozenset({"ai_hybrid", "bold_banner", "split_vs"})


def choose_art_style(subject: str, recent_styles: list[str] | None = None) -> str:
    """Pick a stable look for this subject that the last few thumbnails did not use."""
    names = list(THUMBNAIL_ART_STYLES)
    start = int(hashlib.sha256(subject.strip().lower().encode("utf-8")).hexdigest(), 16) % len(names)
    recent = set((recent_styles or [])[:4])
    return next(name for name in names[start:] + names[:start] if name not in recent)


_DATA_URI_RE = re.compile(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", re.DOTALL)


def normalize_thumbnail_mode(value: Any, *, default: str = "") -> str:
    """Validate thumbnail generation mode; empty/default returns ``default``."""
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValueError("thumbnail_mode must be a string")
    cleaned = value.strip().lower()
    if cleaned in {"", "default"}:
        return default
    if cleaned not in THUMBNAIL_MODES:
        raise ValueError(f"Invalid thumbnail_mode: {value!r}")
    return cleaned


def normalize_thumbnail_model(value: Any, *, default: str = DEFAULT_THUMBNAIL_IMAGE_MODEL) -> str:
    """Validate an OpenRouter provider/model slug for thumbnail art generation."""
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValueError("thumbnail_model must be a string")
    cleaned = value.strip()
    if cleaned.lower() in {"", "auto", "default"}:
        return default
    if len(cleaned) > 120 or ".." in cleaned or OPENROUTER_MODEL_RE.fullmatch(cleaned) is None:
        raise ValueError(f"Invalid thumbnail_model: {value!r}")
    return cleaned


def resolve_effective_thumbnail_mode(requested_mode: str, *, env_default: str, has_api_key: bool) -> str:
    """Resolve ``auto``/empty mode into a concrete thumbnail pipeline mode."""
    req = normalize_thumbnail_mode(requested_mode, default="")
    env_resolved = normalize_thumbnail_mode(env_default, default=DEFAULT_THUMBNAIL_MODE)
    mode = env_resolved if req in {"", "auto"} else req
    if mode == "auto":
        # A picture of the subject when one can be made, the drawn layouts otherwise.
        return "auto" if has_api_key else DEFAULT_THUMBNAIL_MODE
    if mode == "":
        mode = DEFAULT_THUMBNAIL_MODE
    if mode in {
        "remotion_data",
        "metric_contrast",
        "blueprint_schematic",
        "editorial_poster",
        "remotion_template",
        "bold_banner",
        "split_vs",
    }:
        return mode
    if not has_api_key:
        return "remotion_template"
    return "ai_hybrid"


def resolve_thumbnail_layout(
    effective_mode: str,
    *,
    requested_mode: str = "",
    request_category: str = "",
    entities: list[str] | None = None,
    banner_text: str = "",
    audience_profile: str = "",
    hero_data: dict[str, Any] | None = None,
    recent_layouts: list[str] | None = None,
    preferred_layouts: list[str] | None = None,
) -> str:
    """Resolve which TopicThumbnailStill layout archetype to render, rotating via recent_layouts."""
    eff = (effective_mode or "").strip().lower()
    if eff in {"metric_contrast", "blueprint_schematic", "editorial_poster", "bold_banner", "split_vs"}:
        return eff
    cat = (request_category or "").strip().lower()
    clean_entities = [str(e).strip() for e in (entities or []) if str(e).strip()]
    if eff == "auto":
        hero = hero_data or {}
        options = ["ai_hybrid", "bold_banner"]
        if cat == "head_to_head_comparison" and hero.get("left_label") and hero.get("right_label"):
            options.insert(0, "split_vs")
        elif hero.get("kind") in {"bars", "metric_contrast"}:
            # A measured result is a stronger hook than a picture of the product.
            options.insert(0, "data_hero" if hero["kind"] == "bars" else "metric_contrast")
        return choose_novel_thumbnail_layout(options, options[0], recent_layouts=recent_layouts)[0]
    if eff == "remotion_data":
        if (hero_data or {}).get("demonstration"):
            # Guidance can rotate relevant alternatives, never replace the
            # central example with an unrelated benchmark or excerpt.
            return choose_novel_thumbnail_layout(
                ["demonstration", "demo_detail"], "demonstration", recent_layouts=recent_layouts,
            )[0]
        hero_kind = str((hero_data or {}).get("kind") or "").strip().lower()
        if hero_kind == "bars":
            natural_layout = "data_hero"
        elif hero_kind == "metric_contrast":
            natural_layout = "metric_contrast"
        elif cat == "head_to_head_comparison" and (len(clean_entities) >= 2 or hero_kind == "vs"):
            natural_layout = "split_vs"
        else:
            natural_layout = "data_hero"
        eligible: list[str] = [natural_layout]
        raw_avail = (hero_data or {}).get("available_layouts")
        if isinstance(raw_avail, list):
            for cand in raw_avail:
                c = str(cand or "").strip().lower()
                if c in THUMBNAIL_LAYOUTS and c not in ("ai_hybrid", "demonstration", "demo_detail") and c not in eligible:
                    eligible.append(c)
        for universal in ("editorial_poster", "bold_banner"):
            if universal not in eligible:
                eligible.append(universal)
        clean_prefs = [
            str(p or "").strip().lower()
            for p in (preferred_layouts or [])
            if str(p or "").strip().lower() in eligible
        ]
        if clean_prefs:
            # Reorder eligible candidates so approved style playbook layouts are favored first,
            # while still honoring creative_history anti-repetition rotation below.
            eligible = [*dict.fromkeys(clean_prefs), *[x for x in eligible if x not in clean_prefs]]
            natural_layout = eligible[0]
        if not recent_layouts:
            return natural_layout
        chosen, _ = choose_novel_thumbnail_layout(eligible, natural_layout, recent_layouts=recent_layouts)
        return chosen
    req = (requested_mode or "").strip().lower()
    if req == "ai_hybrid":
        return "ai_hybrid"
    if req in {"", "auto", "default"}:
        if cat == "head_to_head_comparison" and len(clean_entities) >= 2:
            return "split_vs"
        if (banner_text or "").strip() or (audience_profile or "").strip().lower() in {
            "general_public",
            "tech_curious",
        }:
            return "bold_banner"
    return "ai_hybrid"


def _ascii_clean_label(value: Any, max_len: int) -> str:
    raw = str(value or "")
    raw = re.sub(r"==([^=\n]+)==", r"\1", raw)
    raw = re.sub(r"\*([^*\n]+)\*", r"\1", raw)
    ascii_text = raw.encode("ascii", errors="ignore").decode("ascii")
    cleaned = " ".join(ascii_text.split()).strip()
    if len(cleaned) <= max_len:
        return cleaned
    words = cleaned.split()
    kept: list[str] = []
    for word in words:
        candidate = " ".join([*kept, word])
        if len(candidate) <= max_len:
            kept.append(word)
        else:
            break
    if kept:
        return clean_trailing_connectors(" ".join(kept)) or " ".join(kept)
    return cleaned[:max_len].strip()


_ADVERSE_THUMBNAIL_METRIC_RE = re.compile(
    r"\b(?:loss|penalty|latency|overhead|error|errors|failure|failures|crash|refusal|"
    r"breach|vulnerability|downtime|outage|risk|tax|abort|dropped|killed|cost\s+tax)\b",
    re.IGNORECASE,
)


def _scan_thumbnail_candidates(secs: list[dict[str, Any]]) -> dict[str, Any]:
    first_bench: tuple[dict[str, Any], dict[str, Any]] | None = None
    first_leader: tuple[dict[str, Any], list[dict[str, Any]]] | None = None
    first_contrast: tuple[dict[str, Any], dict[str, Any]] | None = None
    first_board: tuple[dict[str, Any], dict[str, Any]] | None = None
    first_comp: tuple[dict[str, Any], list[dict[str, Any]]] | None = None
    first_cards: tuple[dict[str, Any], list[dict[str, Any]]] | None = None
    first_diagram: dict[str, Any] | None = None
    first_editorial: tuple[dict[str, Any], dict[str, Any]] | None = None

    for sec in secs:
        bench = sec.get("benchmark_chart")
        if first_bench is None and isinstance(bench, dict) and isinstance(bench.get("items"), list) and len(bench["items"]) >= 2:
            first_bench = (sec, bench)
        leaders = sec.get("leaderboard_items")
        if first_leader is None and isinstance(leaders, list) and len(leaders) >= 2:
            first_leader = (sec, leaders)
        sc = sec.get("stat_contrast")
        if (
            first_contrast is None
            and isinstance(sc, dict)
            and str(sc.get("before_value") or "").strip()
            and str(sc.get("after_value") or "").strip()
        ):
            first_contrast = (sec, sc)
        sb = sec.get("scoreboard")
        if first_board is None and isinstance(sb, dict) and isinstance(sb.get("rounds"), list) and len(sb["rounds"]) >= 1:
            first_board = (sec, sb)
        comp = sec.get("comparison_items")
        if first_comp is None and isinstance(comp, list) and len(comp) >= 2:
            first_comp = (sec, comp)
        mcards = sec.get("metric_cards")
        if first_cards is None and isinstance(mcards, list) and len(mcards) >= 2:
            first_cards = (sec, mcards)
        dnodes = sec.get("diagram_nodes")
        if first_diagram is None and isinstance(dnodes, list) and len(dnodes) >= 2:
            first_diagram = sec
        ed = sec.get("editorial_clipping")
        if first_editorial is None and isinstance(ed, dict) and str(ed.get("excerpt") or "").strip():
            first_editorial = (sec, ed)

    return {
        "bench": first_bench,
        "leader": first_leader,
        "contrast": first_contrast,
        "board": first_board,
        "comp": first_comp,
        "cards": first_cards,
        "diagram": first_diagram,
        "editorial": first_editorial,
    }


def _demonstration(sections: list[dict[str, Any]], subject: str, category: str) -> dict[str, str] | None:
    """Show the object the video opens on. It can outrank incidental numbers in later chapters."""
    if category not in {"technical_explainer", "tool_or_framework", "model_release"} or not sections:
        return None
    if re.search(r"\b(benchmarks?|rankings?|leaderboard|scores?|pricing|costs?|vs|versus|comparison)\b", subject, re.I):
        return None
    shown = sections[0].get("device_demo")
    if isinstance(shown, dict) and shown.get("icon"):
        return {"subject": shown["icon"], "context": "camera" if shown.get("surface") == "phone" else "detail"}
    opening = sections[:2]
    if category == "model_release" or any(
            s.get("benchmark_chart") or s.get("stat_contrast") or s.get("leaderboard_items") for s in opening):
        return None
    narration = " ".join(str(s.get("text") or "") for s in opening)
    # Prefer nouns the author chose to show. Never introduce an object from a
    # search brief, an illustration, or a keyword mentioned only in the SEO.
    labels = " ".join(str(point) for s in opening for point in s.get("key_points") or [])
    for source in (labels, subject):
        # Follow the narration's order, so a later aside cannot become the subject.
        spoken = sorted((match.start(), name) for name, pattern in SUBJECTS.items()
                        if re.search(r"\b(?:" + pattern + r")\b", source, re.I)
                        and (match := re.search(r"\b(?:" + pattern + r")\b", narration, re.I)))
        # The device is the frame. Name the object inside it when there is one.
        objects = [name for _, name in spoken if name not in {"camera", "audio"}] or [name for _, name in spoken]
        if objects:
            camera = re.search(r"\b(camera|webcam|live video)\b", narration, re.I)
            return {"subject": objects[0], "context": "camera" if camera else "detail"}
    return None


def extract_thumbnail_hero_data(
    sections: list[dict[str, Any]] | None,
    *,
    topic: str = "",
    title: str = "",
    entities: list[str] | None = None,
    banner_text: str = "",
    request_category: str = "",
) -> dict[str, Any]:
    """Extract structured hero metrics/bars/schematics/editorial takeaways for Remotion thumbnails.

    Strictly prefers factual/explanatory sections over ``illustrative`` sections so unverified or
    illustrative charts never hijack the primary thumbnail ahead of real factual metrics.
    """
    secs = [s for s in (sections or []) if isinstance(s, dict)]
    non_illustrative_secs = [
        s for s in secs if str(s.get("content_kind") or "").strip().lower() != "illustrative"
    ]
    ni = _scan_thumbnail_candidates(non_illustrative_secs)
    all_cand = _scan_thumbnail_candidates(secs)

    first_board = ni["board"] or all_cand["board"]
    first_diagram = ni["diagram"] or all_cand["diagram"]
    first_editorial = ni["editorial"] or all_cand["editorial"]
    contrast_aux = ni["contrast"] or all_cand["contrast"]

    collected_points: list[dict[str, str]] = []
    spec_pills: list[str] = []
    for pool in (non_illustrative_secs, secs):
        for sec in pool:
            for kp in sec.get("key_points") or []:
                lbl = _ascii_clean_label(kp, 46)
                if lbl and len(collected_points) < 4 and all(p["label"].lower() != lbl.lower() for p in collected_points):
                    collected_points.append({"label": lbl, "display_value": "", "ratio": 0.0, "highlight": len(collected_points) == 0})
                pill = _ascii_clean_label(kp, 34)
                if pill and len(spec_pills) < 3 and all(p.lower() != pill.lower() for p in spec_pills):
                    spec_pills.append(pill)

    schematic_nodes: list[dict[str, str]] = []
    schematic_edges: list[dict[str, Any]] = []
    if first_diagram is not None:
        raw_nodes = [n for n in (first_diagram.get("diagram_nodes") or []) if isinstance(n, dict)][:4]
        id_to_idx: dict[str, int] = {}
        for idx, n in enumerate(raw_nodes):
            nid = str(n.get("id") or f"n{idx + 1}")
            id_to_idx[nid] = idx
            schematic_nodes.append({
                "label": _ascii_clean_label(n.get("label") or nid, 22),
                "kind": _ascii_clean_label(n.get("kind") or n.get("tone") or "node", 14).lower(),
            })
        for e in first_diagram.get("diagram_edges") or []:
            if not isinstance(e, dict):
                continue
            fi = id_to_idx.get(str(e.get("from") or ""))
            ti = id_to_idx.get(str(e.get("to") or ""))
            if fi is not None and ti is not None and fi != ti:
                schematic_edges.append({
                    "from_idx": fi,
                    "to_idx": ti,
                    "label": _ascii_clean_label(e.get("label") or "", 18),
                })
            if len(schematic_edges) >= 3:
                break

    editorial_quote = ""
    editorial_source = ""
    if first_editorial is not None:
        _ed_sec, ed = first_editorial
        editorial_quote = _ascii_clean_label(ed.get("excerpt") or "", 120)
        editorial_source = _ascii_clean_label(ed.get("source_label") or ed.get("headline") or "", 40)

    cat_lower = str(request_category or "").strip().lower()
    demo = _demonstration(non_illustrative_secs, f"{title} {topic}", cat_lower)
    auto_banner = sanitize_thumbnail_banner(banner_text, max_chars=24)
    if not demo and not auto_banner and contrast_aux is not None:
        auto_banner = sanitize_thumbnail_banner(contrast_aux[1].get("delta_badge", ""), max_chars=24)

    footer_label = ""
    footer_value = ""
    if first_board is not None:
        _sb_sec, sb = first_board
        rounds = [r for r in (sb.get("rounds") or []) if isinstance(r, dict)]
        comp_l = sum(1 for r in rounds if str(r.get("winner", "")).strip().lower() == "left")
        comp_r = sum(1 for r in rounds if str(r.get("winner", "")).strip().lower() == "right")
        l_score = sb.get("left_score")
        r_score = sb.get("right_score")
        if not (isinstance(l_score, int) and isinstance(r_score, int) and 0 <= l_score <= len(rounds) and 0 <= r_score <= len(rounds)):
            l_score, r_score = comp_l, comp_r
        l_name = _ascii_clean_label(sb.get("left_name") or "", 18)
        footer_label = "Scoreboard"
        footer_value = f"{l_score} - {r_score}" + (f" ({l_name})" if l_name and l_score >= r_score else "")
        footer_value = footer_value[:24]

    is_incident_cat = str(request_category or "").strip().lower() == "incident_analysis"
    clean_entities = [str(e).strip() for e in (entities or []) if str(e).strip()]

    aux_before_label = _ascii_clean_label(contrast_aux[1].get("before_label") or "Before", 24).upper() if contrast_aux else ""
    aux_before_value = _ascii_clean_label(contrast_aux[1].get("before_value") or "", 16) if contrast_aux else ""
    aux_after_label = _ascii_clean_label(contrast_aux[1].get("after_label") or "After", 24).upper() if contrast_aux else ""
    aux_after_value = _ascii_clean_label(contrast_aux[1].get("after_value") or "", 16) if contrast_aux else ""
    aux_delta = sanitize_thumbnail_banner(contrast_aux[1].get("delta_badge") or "", max_chars=20) if contrast_aux else ""

    vs_left = ""
    vs_right = ""
    vs_left_stat = ""
    vs_right_stat = ""
    if cat_lower == "head_to_head_comparison" and (len(clean_entities) >= 2 or first_board is not None):
        vs_left, vs_right = derive_vs_labels(topic or title, entities)
        if first_board is not None:
            _sb_sec2, sb2 = first_board
            rounds2 = [r for r in (sb2.get("rounds") or []) if isinstance(r, dict)]
            cl = sum(1 for r in rounds2 if str(r.get("winner", "")).strip().lower() == "left")
            cr = sum(1 for r in rounds2 if str(r.get("winner", "")).strip().lower() == "right")
            vs_left_stat = f"{cl} WINS" if cl + cr > 0 else ""
            vs_right_stat = f"{cr} WINS" if cl + cr > 0 else ""

    avail_layouts: list[str] = []
    if demo:
        avail_layouts.extend(["demonstration", "demo_detail"])
    if contrast_aux is not None:
        avail_layouts.append("metric_contrast")
    if len(schematic_nodes) >= 2:
        avail_layouts.append("blueprint_schematic")
    if (ni["bench"] or ni["leader"] or ni["cards"] or ni["comp"] or all_cand["bench"] or all_cand["leader"] or collected_points):
        avail_layouts.append("data_hero")
    if vs_left and vs_right:
        avail_layouts.append("split_vs")
    avail_layouts.append("editorial_poster")
    if auto_banner:
        avail_layouts.append("bold_banner")

    hero: dict[str, Any] = {
        "kind": "points",
        "kicker": _ascii_clean_label(title or topic or "KEY BENCHMARKS", 34).upper(),
        "items": [],
        "before_label": aux_before_label,
        "before_value": aux_before_value,
        "after_label": aux_after_label,
        "after_value": aux_after_value,
        "delta_badge": aux_delta,
        "tone": "warning" if is_incident_cat else "positive",
        "footer_label": footer_label,
        "footer_value": footer_value,
        "left_label": vs_left,
        "right_label": vs_right,
        "left_stat": vs_left_stat,
        "right_stat": vs_right_stat,
        "auto_banner": auto_banner,
        "schematic_title": _ascii_clean_label((first_diagram or {}).get("section_title") or "", 28).upper(),
        "schematic_nodes": schematic_nodes,
        "schematic_edges": schematic_edges,
        "editorial_quote": editorial_quote,
        "editorial_source": editorial_source,
        "spec_pills": spec_pills,
        "available_layouts": avail_layouts,
    }

    if demo:
        hero["demonstration"] = demo
        hero["items"] = collected_points
        return hero

    # Evaluate non-illustrative sections first; only fall back to illustrative sections if no factual candidate exists.
    has_non_illustrative_primary = any(
        ni[k] is not None for k in ("bench", "leader", "contrast", "cards", "comp")
    ) or (cat_lower == "head_to_head_comparison" and (len(clean_entities) >= 2 or ni["board"] is not None))
    primary_pool = ni if has_non_illustrative_primary else all_cand

    first_bench = primary_pool["bench"]
    first_leader = primary_pool["leader"]
    first_contrast = primary_pool["contrast"]
    first_cards = primary_pool["cards"]
    first_comp = primary_pool["comp"]

    if first_bench is not None:
        b_sec, bench = first_bench
        raw_items = [it for it in bench.get("items", []) if isinstance(it, dict)][:3]
        vals = []
        for it in raw_items:
            try:
                vals.append(max(0.0, float(it.get("value") or 0.0)))
            except (TypeError, ValueError):
                vals.append(0.0)
        max_v = max(vals) if vals and max(vals) > 0 else 1.0
        stated = stated_maximum(bench, b_sec.get("text"))
        items_out = []
        for idx, (it, val) in enumerate(zip(raw_items, vals)):
            lbl = _ascii_clean_label(it.get("label") or f"Model {idx + 1}", 24)
            disp = _ascii_clean_label(it.get("display_value") or f"{val:g}", 20)
            ratio = round(max(0.24, min(0.96, val / stated if stated else (val / max_v) * 0.94)), 3)
            items_out.append({
                "label": lbl,
                "display_value": disp,
                "ratio": ratio,
                "highlight": bool(it.get("highlight", idx == 0)),
            })
        if len(items_out) >= 2:
            hero["kind"] = "bars"
            hero["kicker"] = _ascii_clean_label(bench.get("title") or b_sec.get("section_title") or "BENCHMARK RESULTS", 34).upper()
            hero["items"] = items_out
            return hero

    if first_leader is not None:
        l_sec, leaders = first_leader
        raw_items = [it for it in leaders if isinstance(it, dict)][:3]
        parsed_vals = []
        for idx, it in enumerate(raw_items):
            score_str = str(it.get("score") or "")
            m = re.search(r"(\d+(?:\.\d+)?)", score_str)
            parsed_vals.append(float(m.group(1)) if m else float(max(1, 3 - idx)))
        max_v = max(parsed_vals) if parsed_vals and max(parsed_vals) > 0 else 1.0
        items_out = []
        for idx, (it, val) in enumerate(zip(raw_items, parsed_vals)):
            lbl = _ascii_clean_label(it.get("name") or f"#{idx + 1}", 24)
            disp = _ascii_clean_label(it.get("score") or "", 20)
            ratio = round(max(0.28, min(0.96, (val / max_v) * 0.94)), 3)
            items_out.append({
                "label": lbl,
                "display_value": disp,
                "ratio": ratio,
                "highlight": bool(it.get("highlight", idx == 0)),
            })
        if len(items_out) >= 2:
            hero["kind"] = "bars"
            hero["kicker"] = _ascii_clean_label(l_sec.get("section_title") or "LEADERBOARD", 34).upper()
            hero["items"] = items_out
            return hero

    if first_contrast is not None:
        c_sec, sc = first_contrast
        hero["kind"] = "metric_contrast"
        hero["kicker"] = _ascii_clean_label(sc.get("kicker") or c_sec.get("section_title") or "KEY CONTRAST", 34).upper()
        tone = str(sc.get("tone") or "").strip().lower()
        hero["tone"] = tone if tone in {"positive", "warning", "neutral"} else ("warning" if is_incident_cat else "positive")
        return hero

    if cat_lower == "head_to_head_comparison" and (len(clean_entities) >= 2 or first_board is not None):
        hero["kind"] = "vs"
        return hero

    if first_cards is not None:
        mc_sec, mcards = first_cards
        hero["kicker"] = _ascii_clean_label(mc_sec.get("section_title") or "KEY METRICS", 34).upper()
        hero["items"] = [
            {
                "label": _ascii_clean_label(it.get("label") or "", 28),
                "display_value": _ascii_clean_label(it.get("value") or "", 18),
                "ratio": 0.0,
                "highlight": idx == 0 or str(it.get("tone") or "") == "hero",
            }
            for idx, it in enumerate(mcards[:3])
            if isinstance(it, dict)
        ]
        # Adverse/risk metric cards (e.g. "Context Loss Penalty: 100%") must render with warning tone, never positive green.
        adverse_cards = any(
            str(it.get("tone") or "").strip().lower() == "risk"
            or bool(_ADVERSE_THUMBNAIL_METRIC_RE.search(f"{it.get('label', '')} {it.get('badge', '')}"))
            for it in mcards[:3]
            if isinstance(it, dict)
        )
        if adverse_cards or is_incident_cat:
            hero["tone"] = "warning"
        if hero["items"]:
            return hero

    if first_comp is not None:
        cp_sec, comp = first_comp
        hero["kicker"] = _ascii_clean_label(cp_sec.get("section_title") or "HEAD TO HEAD", 34).upper()
        hero["items"] = [
            {
                "label": _ascii_clean_label(it.get("label") or "", 28),
                "display_value": _ascii_clean_label(it.get("value") or "", 20),
                "ratio": 0.0,
                "highlight": idx == 0,
            }
            for idx, it in enumerate(comp[:3])
            if isinstance(it, dict)
        ]
        if hero["items"]:
            return hero

    hero["items"] = collected_points[:3]
    return hero


def is_generic_thumbnail_hook(text: str) -> bool:
    """Return True if thumbnail copy is a banned generic filler label."""
    raw = str(text or "").encode("ascii", errors="ignore").decode("ascii").upper()
    cleaned = re.sub(r"[^A-Z0-9\s]", " ", raw)
    cleaned = " ".join(cleaned.split()).strip()
    return bool(cleaned) and cleaned in GENERIC_THUMBNAIL_HOOKS


def clean_trailing_connectors(text: str) -> str:
    """Remove dangling trailing connectors or half-clause punctuation after truncation."""
    raw = " ".join(str(text or "").split()).strip()
    if not raw:
        return ""
    raw = raw.rstrip(" ,;:-/|(").strip()
    words = raw.split()
    while len(words) > 1:
        tail_norm = words[-1].strip(".,:;!?-/()").lower()
        if not tail_norm or tail_norm in TRAILING_CONNECTOR_WORDS:
            words.pop()
            if words:
                words[-1] = words[-1].rstrip(" ,;:-/|(")
                if not words[-1]:
                    words.pop()
        else:
            break
    return " ".join(words).rstrip(" ,;:-/|(").strip()


def sanitize_thumbnail_banner(value: Any, *, max_chars: int = 24) -> str:
    """Sanitize a short uppercase impact banner or VS pill label."""
    if not isinstance(value, str):
        return ""
    ascii_text = value.encode("ascii", errors="ignore").decode("ascii")
    cleaned = " ".join(ascii_text.split()).strip().rstrip(".,;:-/|")
    if not cleaned:
        return ""
    if len(cleaned) > max_chars:
        words = cleaned.split()
        kept: list[str] = []
        for word in words:
            candidate = " ".join([*kept, word])
            if len(candidate) <= max_chars:
                kept.append(word)
            else:
                break
        cleaned = " ".join(kept) if kept else cleaned[:max_chars]
        cleaned = clean_trailing_connectors(cleaned) or cleaned
    return cleaned.upper()[:max_chars].strip()


def derive_subject_thumbnail_hook(topic: str, youtube_title: str = "") -> str:
    """Synthesize a crisp subject-anchored 2-4 word ASCII hook when LLM emits generic filler."""
    candidates: list[str] = []
    for raw_src in (youtube_title, topic):
        src = str(raw_src or "").encode("ascii", errors="ignore").decode("ascii")
        src = " ".join(src.split()).strip()
        if not src:
            continue
        head = re.split(r"[:|]|(?:\s+[-—]\s+)", src, maxsplit=1)[0].strip()
        head = _LEADIN_TOPIC_RE.sub("", head).strip()
        head = head.split(",", 1)[0].strip()
        if head:
            candidates.append(head)
        candidates.append(src)

    for cand in candidates:
        words = [w.strip(".,;:\"'()[]{}") for w in cand.split() if w.strip(".,;:\"'()[]{}")]
        if not words:
            continue
        picked: list[str] = []
        for word in words[:4]:
            proposal = " ".join([*picked, word])
            if len(proposal) <= 32:
                picked.append(word)
            else:
                break
        hook = clean_trailing_connectors(" ".join(picked)).upper()
        if hook and not is_generic_thumbnail_hook(hook):
            return hook
    return "INSIDE THE TECH"


def derive_vs_labels(topic: str, entities: list[str] | None = None) -> tuple[str, str]:
    """Derive short uppercase LEFT vs RIGHT labels for ``split_vs`` thumbnails."""
    clean_entities: list[str] = []
    for item in entities or []:
        lbl = sanitize_thumbnail_banner(str(item or ""), max_chars=18)
        if lbl and lbl not in clean_entities:
            clean_entities.append(lbl)
        if len(clean_entities) >= 2:
            return clean_entities[0], clean_entities[1]

    raw_topic = str(topic or "").encode("ascii", errors="ignore").decode("ascii")
    match = _VS_PAIR_RE.search(raw_topic)
    if match:
        left_raw = _LEADIN_TOPIC_RE.sub("", match.group(1).strip()).strip()
        right_raw = re.split(r"[:|,;]|(?:\s+[-—]\s+)", match.group(2).strip(), maxsplit=1)[0].strip()
        left_words = left_raw.split()[-3:]
        right_words = right_raw.split()[:3]
        left_lbl = sanitize_thumbnail_banner(" ".join(left_words), max_chars=18)
        right_lbl = sanitize_thumbnail_banner(" ".join(right_words), max_chars=18)
        if left_lbl and right_lbl:
            return left_lbl, right_lbl

    return "CONTENDER A", "CONTENDER B"


def sanitize_visual_prompt(value: Any, *, max_chars: int = MAX_CUSTOM_PROMPT_CHARS) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = re.sub(r"==([^=\n]+)==", r"\1", value)
    cleaned = re.sub(r"\*([^*\n]+)\*", r"\1", cleaned)
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned[:max_chars]


def build_thumbnail_visual_prompt(
    *,
    topic: str,
    title: str = "",
    subtitle: str = "",
    theme_palette: str = "",
    frame_color: str = "",
    sections: list[dict[str, Any]] | None = None,
    llm_visual_prompt: str = "",
    custom_prompt: str = "",
    layout: str = "ai_hybrid",
    art_style: str = "",
    left_label: str = "",
    right_label: str = "",
) -> str:
    """Compose a text-free 16:9 YouTube thumbnail artwork prompt tailored to the topic."""
    subject_override = sanitize_visual_prompt(custom_prompt) or sanitize_visual_prompt(llm_visual_prompt)
    clean_topic = sanitize_visual_prompt(topic or title, max_chars=240) or "modern software architecture"
    clean_sub = sanitize_visual_prompt(subtitle, max_chars=160)
    clean_layout = (layout or "ai_hybrid").strip().lower()

    section_cues: list[str] = []
    if isinstance(sections, list):
        for sec in sections[:4]:
            if isinstance(sec, dict):
                sec_title = sanitize_visual_prompt(sec.get("section_title") or "", max_chars=60)
                if sec_title:
                    section_cues.append(sec_title)

    mood = (
        _PALETTE_MOODS.get((theme_palette or "").strip().lower())
        or _FRAME_MOODS.get((frame_color or "").strip().lower())
        or _PALETTE_MOODS["editorial-obsidian"]
    )

    if subject_override:
        scene_core = subject_override
    else:
        cue_str = f" incorporating recognizable visual motifs inspired by {', '.join(section_cues)}" if section_cues else ""
        sub_str = f" ({clean_sub})" if clean_sub and clean_sub.lower() != clean_topic.lower() else ""
        scene_core = (
            f"A dramatic, tactile editorial tech photograph or photoreal 3D hero visual depicting concrete, "
            f"recognizable real-world objects and metaphors for '{clean_topic}'{sub_str}{cue_str}, "
            f"with dramatic studio key lighting, crisp depth of field, and zero generic glowing crystal cubes or cliché floating neon brains"
        )

    style = THUMBNAIL_ART_STYLES.get(art_style)
    if style:
        light = f"Setting and light: {style['backdrop']}. "
        if clean_layout == "bold_banner":
            space = ("Place the subject in the upper two thirds, right of centre. The bottom third shows only the plain "
                     "backdrop, because a large headline covers it.")
        elif clean_layout == "split_vs":
            if not custom_prompt and left_label and right_label:
                # A single-object brief would put a stand-in on one side, such as a phone opposite a router.
                scene_core = (f"The two things compared in \u201c{clean_topic}\u201d, side by side: {left_label} on the left and "
                              f"{right_label} on the right. If both are the same kind of product, show that product twice as two "
                              "visibly different models, never an accessory or an unrelated device")
            light = "Setting and light: bright, even product lighting. "
            space = ("Two clearly different objects face each other, one centred in each half of the frame. The left half has a "
                     "saturated blue seamless backdrop, the right half a saturated orange one. "
                     "The top quarter and bottom quarter show only the plain backdrop.")
        else:
            space = ("Place the subject in the right half of the frame, filling most of its height. The left half shows only "
                     "the plain backdrop, because a large headline covers it.")
        return (
            "Create exactly one photographic picture for a 16:9 YouTube thumbnail, with no drafts or variations. A viewer sees it two centimetres wide, so it must "
            "read in half a second. "
            f"Picture: {scene_core}. {light}Composition: {space} "
            "Show one dominant subject, with at most one supporting object, large and sharp, with strong separation from the "
            "background. Every object must look the way the real one does: correct shape, parts, ports and proportions. "
            "Hands may appear when the action needs them, and no faces. Photorealistic, natural colours, crisp detail. "
            "STRICT REQUIREMENT: Absolutely NO text, NO letters, NO numbers, NO words, NO logos, NO icons, NO watermarks, "
            "and NO borders or frames. Any screen is blank or shows simple unlabelled shapes."
        )

    if clean_layout == "bold_banner":
        composition_rules = (
            "Composition rules: Place the dramatic, unmistakable hero subject in the UPPER-RIGHT and center-back depth, "
            "keeping the LOWER-LEFT and LOWER-CENTER darker and uncluttered so massive bold headline typography and a vivid impact banner pop cleanly."
        )
    elif clean_layout == "split_vs":
        composition_rules = (
            "Composition rules: Symmetrical dual-side showdown backdrop — crisp cool cobalt-and-emerald rim lighting on the LEFT half "
            "facing bold warm crimson-and-amber studio lighting on the RIGHT half, separated by a dark vertical center channel."
        )
    else:
        composition_rules = (
            "Composition rules: Place the main focal subject clearly on the RIGHT 55% of the frame, "
            "and keep the LEFT 45% dark, clean, uncluttered negative space suitable for large headline text overlay."
        )

    return (
        f"Create a high-impact 16:9 widescreen YouTube thumbnail background illustration. "
        f"Visual scene: {scene_core}. "
        f"Lighting and palette: {mood}. "
        f"{composition_rules} "
        f"Ultra-clean modern editorial tech aesthetic, high contrast, sharp studio rendering. "
        f"Avoid cliché glowing crystal cubes, generic floating wireframes, or cluttered sci-fi grids. "
        f"STRICT REQUIREMENT: Absolutely NO text, NO letters, NO numbers, NO words, NO typography, "
        f"NO watermarks, NO UI screenshots with readable labels, and NO borders or frames."
    )


def _sniff_image_format(data: bytes) -> str | None:
    if len(data) < 12:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _decode_data_uri(uri: str) -> tuple[bytes, str] | None:
    match = _DATA_URI_RE.match(uri.strip())
    if not match:
        return None
    b64_payload = re.sub(r"\s+", "", match.group(2))
    if len(b64_payload) > (MAX_RAW_IMAGE_BYTES * 4) // 3 + 16:
        raise ValueError("generated image exceeds maximum size limit")
    try:
        raw = base64.b64decode(b64_payload, validate=True)
    except Exception as exc:
        raise ValueError("invalid base64 image data URI") from exc
    if not 0 < len(raw) <= MAX_RAW_IMAGE_BYTES:
        raise ValueError("generated image size out of bounds")
    fmt = _sniff_image_format(raw)
    if fmt is None:
        raise ValueError("unsupported generated image binary format")
    return raw, fmt


def extract_openrouter_image_bytes(payload: dict[str, Any]) -> tuple[bytes, str]:
    """Extract raw PNG/JPEG/WebP bytes from OpenRouter chat-completions or images responses."""
    if not isinstance(payload, dict):
        raise ValueError("image response payload must be a JSON object")

    # 1. Chat Completions multimodal format: choices[0].message.images[*].image_url.url
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0] if isinstance(choices[0], dict) else {}
        message = first.get("message") if isinstance(first.get("message"), dict) else {}

        images = message.get("images")
        if isinstance(images, list):
            for item in images:
                if isinstance(item, dict):
                    img_url = item.get("image_url")
                    url_val = img_url.get("url") if isinstance(img_url, dict) else (img_url if isinstance(img_url, str) else item.get("url"))
                    if isinstance(url_val, str) and url_val.strip().startswith("data:image/"):
                        decoded = _decode_data_uri(url_val)
                        if decoded is not None:
                            return decoded
                    b64_direct = item.get("b64_json") or item.get("data")
                    if isinstance(b64_direct, str) and b64_direct.strip():
                        raw = base64.b64decode(re.sub(r"\s+", "", b64_direct), validate=True)
                        fmt = _sniff_image_format(raw)
                        if fmt is not None and len(raw) <= MAX_RAW_IMAGE_BYTES:
                            return raw, fmt
                elif isinstance(item, str) and item.strip().startswith("data:image/"):
                    decoded = _decode_data_uri(item)
                    if decoded is not None:
                        return decoded

        # Some multimodal providers return content parts with image_url data URIs.
        content = message.get("content")
        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                img_url = part.get("image_url")
                url_val = img_url.get("url") if isinstance(img_url, dict) else (img_url if isinstance(img_url, str) else None)
                if isinstance(url_val, str) and url_val.strip().startswith("data:image/"):
                    decoded = _decode_data_uri(url_val)
                    if decoded is not None:
                        return decoded
                inline = part.get("inline_data")
                if isinstance(inline, dict) and isinstance(inline.get("data"), str):
                    raw = base64.b64decode(re.sub(r"\s+", "", inline["data"]), validate=True)
                    fmt = _sniff_image_format(raw)
                    if fmt is not None and len(raw) <= MAX_RAW_IMAGE_BYTES:
                        return raw, fmt

    # 2. Dedicated Images API format: data[0].b64_json
    data_list = payload.get("data")
    if isinstance(data_list, list):
        for entry in data_list:
            if not isinstance(entry, dict):
                continue
            b64_val = entry.get("b64_json")
            if isinstance(b64_val, str) and b64_val.strip():
                if len(b64_val) > (MAX_RAW_IMAGE_BYTES * 4) // 3 + 16:
                    raise ValueError("generated image exceeds maximum size limit")
                raw = base64.b64decode(re.sub(r"\s+", "", b64_val), validate=True)
                fmt = _sniff_image_format(raw)
                if fmt is not None and 0 < len(raw) <= MAX_RAW_IMAGE_BYTES:
                    return raw, fmt
            url_val = entry.get("url")
            if isinstance(url_val, str) and url_val.strip().startswith("data:image/"):
                decoded = _decode_data_uri(url_val)
                if decoded is not None:
                    return decoded

    raise ValueError("no valid inline image returned by provider")


def request_openrouter_thumbnail_art(
    prompt: str,
    *,
    api_key: str,
    model: str = DEFAULT_THUMBNAIL_IMAGE_MODEL,
    base_url: str = "https://openrouter.ai/api/v1",
    timeout: float = 90.0,
    urlopen_fn: Callable[..., Any] | None = None,
) -> tuple[bytes, str, dict[str, Any]]:
    """Request a 16:9 topic illustration from OpenRouter and return ``(raw_bytes, ext, usage)``."""
    key = (api_key or "").strip()
    if not key:
        raise ValueError("OPENROUTER_API_KEY is required for AI thumbnail artwork")
    validated_model = normalize_thumbnail_model(model)
    endpoint = f"{base_url.rstrip('/')}/chat/completions"
    body = json.dumps(
        {
            "model": validated_model,
            "modalities": ["image", "text"],
            "messages": [{"role": "user", "content": prompt}],
            "image_config": {"aspect_ratio": "16:9"},
        },
        ensure_ascii=True,
    ).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://video-factory.local",
            "X-Title": "Video Factory Thumbnail Generator",
        },
    )
    opener = urlopen_fn or urllib.request.urlopen
    try:
        with opener(req, timeout=timeout) as resp:
            raw_text = resp.read(MAX_RAW_IMAGE_BYTES * 2).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        raise RuntimeError(f"openrouter_image_http_{code}") from None
    except Exception:
        raise RuntimeError("openrouter_image_request_failed") from None

    try:
        parsed = json.loads(raw_text)
    except ValueError:
        raise RuntimeError("openrouter_image_invalid_json") from None

    img_bytes, img_fmt = extract_openrouter_image_bytes(parsed)
    usage = parsed.get("usage") if isinstance(parsed.get("usage"), dict) else {}
    return img_bytes, img_fmt, usage


def normalize_background_to_png(
    raw_bytes: bytes,
    raw_ext: str,
    dest_png: Path,
    *,
    run_subprocess_fn: Callable[..., Any],
    timeout_secs: int = 60,
) -> Path:
    """Convert raw AI image bytes into a clean 1280x720 cover-cropped PNG atomically."""
    if not raw_bytes or raw_ext not in {"png", "jpg", "webp"}:
        raise ValueError("invalid raw thumbnail background bytes")
    dest_png = Path(dest_png)
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vf-thumb-bg-", dir=str(dest_png.parent)) as tmp_dir:
        tmp_root = Path(tmp_dir)
        src = tmp_root / f"source.{raw_ext}"
        out = tmp_root / "normalized.png"
        src.write_bytes(raw_bytes)
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(src),
            "-vf",
            f"scale={THUMBNAIL_WIDTH}:{THUMBNAIL_HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={THUMBNAIL_WIDTH}:{THUMBNAIL_HEIGHT},format=rgb24",
            "-frames:v",
            "1",
            "-compression_level",
            "9",
            str(out),
        ]
        res = run_subprocess_fn(cmd, timeout_secs)
        if getattr(res, "returncode", 1) != 0 or not out.exists() or out.stat().st_size <= 0:
            raise RuntimeError("ffmpeg_thumbnail_normalize_failed")
        os.replace(out, dest_png)
        try:
            os.chmod(dest_png, 0o600)
        except OSError:
            pass
    return dest_png


def ensure_youtube_png_size_limit(
    png_path: Path,
    *,
    run_subprocess_fn: Callable[..., Any],
    max_bytes: int = SAFE_YOUTUBE_PNG_TARGET_BYTES,
    timeout_secs: int = 60,
) -> dict[str, Any]:
    """Ensure a 1280x720 PNG thumbnail stays strictly under YouTube's 2 MiB ceiling.

    If the raw PNG exceeds ``max_bytes``, re-encodes with high-compression RGB PNG first,
    then applies two-pass FFmpeg palette quantization (preserving valid 1280x720 PNG format)
    so the file stays sharp and strictly compliant with YouTube's 2 MiB limit.
    """
    png_path = Path(png_path)
    if not png_path.is_file():
        raise FileNotFoundError(f"Thumbnail PNG not found: {png_path}")
    initial_size = png_path.stat().st_size
    if initial_size <= max_bytes:
        return {
            "optimized": False,
            "initial_size_bytes": initial_size,
            "final_size_bytes": initial_size,
            "sha256": hashlib.sha256(png_path.read_bytes()).hexdigest(),
        }

    with tempfile.TemporaryDirectory(prefix="vf-thumb-opt-", dir=str(png_path.parent)) as tmp_dir:
        tmp_root = Path(tmp_dir)
        # Pass 1: lossless high-compression PNG re-encode.
        recompressed = tmp_root / "recompressed.png"
        res1 = run_subprocess_fn(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(png_path),
                "-frames:v",
                "1",
                "-compression_level",
                "9",
                str(recompressed),
            ],
            timeout_secs,
        )
        if getattr(res1, "returncode", 1) == 0 and recompressed.is_file() and 0 < recompressed.stat().st_size <= max_bytes:
            os.replace(recompressed, png_path)
            return {
                "optimized": True,
                "strategy": "png_compression_9",
                "initial_size_bytes": initial_size,
                "final_size_bytes": png_path.stat().st_size,
                "sha256": hashlib.sha256(png_path.read_bytes()).hexdigest(),
            }

        # Pass 2: high-quality palette-quantized PNG (stays valid 1280x720 PNG, typically 350-750 KB).
        for max_colors in (256, 192, 128):
            quantized = tmp_root / f"quantized_{max_colors}.png"
            vf = (
                f"split[s0][s1];"
                f"[s0]palettegen=max_colors={max_colors}:stats_mode=full:reserve_transparent=0[p];"
                f"[s1][p]paletteuse=dither=sierra2_4a"
            )
            res2 = run_subprocess_fn(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(png_path),
                    "-filter_complex",
                    vf,
                    "-frames:v",
                    "1",
                    "-compression_level",
                    "9",
                    str(quantized),
                ],
                timeout_secs,
            )
            if getattr(res2, "returncode", 1) == 0 and quantized.is_file() and 0 < quantized.stat().st_size <= max_bytes:
                os.replace(quantized, png_path)
                return {
                    "optimized": True,
                    "strategy": f"palette_{max_colors}",
                    "initial_size_bytes": initial_size,
                    "final_size_bytes": png_path.stat().st_size,
                    "sha256": hashlib.sha256(png_path.read_bytes()).hexdigest(),
                }

    final_size = png_path.stat().st_size
    return {
        "optimized": False,
        "strategy": "limit_exceeded",
        "initial_size_bytes": initial_size,
        "final_size_bytes": final_size,
        "within_limit": final_size <= MAX_YOUTUBE_THUMBNAIL_BYTES,
        "sha256": hashlib.sha256(png_path.read_bytes()).hexdigest(),
    }


def stage_background_for_remotion(src_png: Path, remotion_dir: Path, job_id: str) -> tuple[Path, str]:
    """Copy a local normalized background PNG into Remotion public/generated/<job_id>/."""
    safe_job = re.sub(r"[^A-Za-z0-9_-]", "", job_id or "thumb") or "thumb"
    stage_dir = Path(remotion_dir) / "public" / "generated" / f"{safe_job}_thumb"
    stage_dir.mkdir(parents=True, exist_ok=True)
    staged = stage_dir / "thumb_bg.png"
    shutil.copyfile(src_png, staged)
    return stage_dir, f"generated/{safe_job}_thumb/thumb_bg.png"
