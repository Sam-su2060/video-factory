"""Pure stdlib section normalization, visual balancing, and duration budget helpers."""

import re
from typing import Optional

from .claims import (
    ClaimReferenceError,
    INTERNAL_REFERENCE_RE,
    compact_claim_catalog,
    content_kind,
    validate_claim_ids,
    validate_sections,
)
from .constants import (
    VALID_VISUAL_HINTS,
    VISUAL_HINT_ALIASES,
    _visual_family,
    effective_narration_wps,
)
from .sanitizers import (
    _extract_inline_commands,
    _sanitize_benchmark_chart,
    _sanitize_code_callouts,
    _sanitize_command_list,
    _sanitize_comparison_items,
    _sanitize_diagram_edges,
    _sanitize_diagram_nodes,
    _sanitize_editorial_clipping,
    _sanitize_key_points,
    _sanitize_leaderboard_items,
    _sanitize_metaphor,
    _sanitize_metric_cards,
    _sanitize_quote_wall,
    _sanitize_scoreboard,
    _sanitize_source_citation,
    _sanitize_stat_contrast,
    _sanitize_stinger_data,
    _sanitize_table_headers,
    _sanitize_table_rows,
    _sanitize_tts_text,
)
from .stages.beats import (
    validate_diagram_topology,
    validate_logo_badges,
)
from .stages.narration import fit_narration, narration_seconds, sentence_prefix


def _clear_visual_payload(section: dict) -> None:
    for key in (
        "command_list",
        "code",
        "config_snippet",
        "diagram_nodes",
        "diagram_edges",
        "table_headers",
        "table_rows",
        "comparison_items",
        "benchmark_chart",
        "leaderboard_items",
        "metric_cards",
        "editorial_clipping",
        "stat_contrast",
        "quote_wall",
        "scoreboard",
        "metaphor",
        "stinger_data",
        "code_callouts",
    ):
        section.pop(key, None)


def _convert_diagram_section(section: dict) -> None:
    """Re-home an over-quota diagram section onto its best non-diagram payload."""
    if section.get("stinger_data"):
        hint, icon = "stinger", "bookmark"
    elif section.get("stat_contrast"):
        hint, icon = "stat_contrast", "trending-up"
    elif section.get("quote_wall"):
        hint, icon = "quote_wall", "message-square"
    elif section.get("scoreboard"):
        hint, icon = "scoreboard", "award"
    elif section.get("metaphor"):
        hint, icon = "metaphor", "layers"
    elif section.get("editorial_clipping"):
        hint, icon = "editorial", "file-text"
    elif section.get("benchmark_chart"):
        hint, icon = "benchmark", "bar-chart-2"
    elif section.get("leaderboard_items"):
        hint, icon = "leaderboard", "award"
    elif section.get("metric_cards"):
        hint, icon = "scorecard", "layers"
    elif section.get("config_snippet"):
        hint, icon = "config", "settings"
    elif section.get("code"):
        hint, icon = "code", "code"
    elif section.get("command_list"):
        hint, icon = "terminal", "terminal"
    elif section.get("table_headers") and section.get("table_rows"):
        hint, icon = "table", "table"
    elif section.get("comparison_items"):
        hint, icon = "comparison", "git-compare"
    else:
        hint, icon = "concept", section.get("visual_icon", "layers") or "layers"
    section["visual_hint"] = hint
    section["visual_icon"] = icon
    # The composition renders a diagram whenever nodes are present, regardless
    # of hint, so the payload must go too.
    section.pop("diagram_nodes", None)
    section.pop("diagram_edges", None)


def _enforce_visual_family_diversity(sections: list[dict]) -> list[dict]:
    """Hard server-side cap: diagram-family sections ≤ 40% and never adjacent."""
    if len(sections) < 4:
        return sections
    cap = max(1, int(len(sections) * 0.4 + 0.5))
    kept = 0
    prev_family = ""
    for section in sections:
        family = _visual_family(section.get("visual_hint", "concept"))
        if family == "diagram":
            if kept >= cap or prev_family == "diagram":
                _convert_diagram_section(section)
                family = _visual_family(section["visual_hint"])
            else:
                kept += 1
        prev_family = family
    return sections


def _illustrate_requested_flow(sections: list[dict], topic: str) -> None:
    """Use a narrated sequence for an explicit diagram request, without adding new labels."""
    if not re.search(r"\b(?:show|include|draw|add|use|create)\b[^.!?\n]{0,60}\bdiagram\b", topic or "", re.I):
        return
    if any(_visual_family(section.get("visual_hint", "")) == "diagram" for section in sections):
        return
    for section in sections:
        labels = section.get("key_points") or []
        if section.get("visual_hint") != "concept" or not 3 <= len(labels) <= 5:
            continue
        text = str(section.get("text", "")).lower()
        if not re.search(r"\b(pass(?:es)?|flows?|moves?|through|then|followed by)\b", text):
            continue
        # Require each stage's head noun in spoken order. An unordered list of
        # talking points does not establish a flow between its items.
        spoken = iter(re.findall(r"\w+", text))
        if not all(str(label).lower().split()[-1] in spoken for label in labels if str(label).strip()):
            continue
        nodes = _sanitize_diagram_nodes([{"id": f"step{i}", "label": label} for i, label in enumerate(labels)])
        if len(nodes) != len(labels):
            continue
        edges = [{"from": a["id"], "to": b["id"]} for a, b in zip(nodes, nodes[1:])]
        candidate = dict(section, visual_hint="architecture", visual_icon="network", diagram_nodes=nodes, diagram_edges=edges)
        if validate_diagram_topology(candidate, topic=topic)["status"] == "pass":
            section.update(candidate)
            return


def _apply_professional_visual_balance(
    sections: list[dict],
    topic: str,
    *,
    visual_focus: str = "",
    three_pilot_enabled: bool = False,
    motion_enabled: Optional[bool] = None,
    diagram_engine: str = "",
    audience: str = "",
) -> list[dict]:
    for section in sections:
        hint = str(section.get("visual_hint", "concept"))
        if hint == "motion":
            if motion_enabled is False:
                section["visual_hint"] = "comparison" if len(section.get("comparison_items", [])) >= 2 else (
                    "table" if (section.get("table_headers") and section.get("table_rows")) else "concept"
                )
                hint = str(section["visual_hint"])
            else:
                _clear_visual_payload(section)
                continue
        if diagram_engine == "off" and hint in {"diagram", "architecture", "workflow"}:
            _convert_diagram_section(section)
            hint = str(section.get("visual_hint", "concept"))
        if hint in {"diagram", "architecture", "workflow"} and (
            len(section.get("diagram_nodes", [])) < 3
            or validate_diagram_topology(section, topic=topic)["status"] == "fail"
        ):
            _convert_diagram_section(section)
            hint = str(section.get("visual_hint", "concept"))
        elif _visual_family(hint) != "diagram" and section.get("diagram_nodes"):
            # The composition renders a diagram whenever nodes exist, so stray
            # nodes on a non-diagram section would override the planned visual.
            section.pop("diagram_nodes", None)
            section.pop("diagram_edges", None)
        if hint == "config" and not section.get("config_snippet") and not section.get("code"):
            section["visual_hint"] = "concept"
        if hint == "code" and not section.get("code"):
            section["visual_hint"] = "concept"
        if hint == "table" and (not section.get("table_headers") or not section.get("table_rows")):
            section["visual_hint"] = "concept"
        if hint == "comparison" and len(section.get("comparison_items", [])) < 2:
            section["visual_hint"] = "concept"
        if hint == "benchmark" and not section.get("benchmark_chart"):
            section["visual_hint"] = "concept"
        if hint == "leaderboard" and len(section.get("leaderboard_items", [])) < 2:
            section["visual_hint"] = "concept"
        if hint == "scorecard" and len(section.get("metric_cards", [])) < 2:
            section["visual_hint"] = "concept"
        if hint == "editorial" and not section.get("editorial_clipping"):
            section["visual_hint"] = "benchmark" if section.get("benchmark_chart") else "concept"
        if hint == "stat_contrast" and not section.get("stat_contrast"):
            section["visual_hint"] = "concept"
        if hint == "quote_wall" and not section.get("quote_wall"):
            section["visual_hint"] = "concept"
        if hint == "scoreboard" and not section.get("scoreboard"):
            section["visual_hint"] = "concept"
        if hint == "metaphor" and not section.get("metaphor"):
            section["visual_hint"] = "concept"
        if hint == "stinger" and not section.get("stinger_data"):
            section["visual_hint"] = "concept"

    if diagram_engine != "off" and visual_focus in {"", "diagrams"}:
        _illustrate_requested_flow(sections, topic)
    # Keep the authored example intact. A missing payload cannot be repaired
    # by inventing a generic command, a comparison or a set of numbers.
    return _enforce_visual_family_diversity(sections)


def _target_section_count(target_minutes: float) -> int:
    return max(4, min(14, int(float(target_minutes) * 2)))


def _editorial_section_range(target_minutes: float) -> tuple[int, int]:
    """Return (min_sections, max_sections) aiming for brisk ~20-28s editorial chapters."""
    base = _target_section_count(target_minutes)
    d = float(target_minutes)
    low = max(4, base - 1) if d < 3.0 else base
    high = min(16, max(base, int(round(d * 2.5))))
    return low, high


def _target_narration_seconds(target_minutes: float) -> int:
    return narration_seconds(int(round(float(target_minutes) * 60)))


def _max_words_for_section(section_seconds: float) -> int:
    return max(24, int(section_seconds * effective_narration_wps()))


def _trim_text_to_word_budget(text: str, max_words: int) -> str:
    return sentence_prefix(text, max_words)[0]


def _fit_sections_to_duration_budget(sections: list[dict], target_minutes: float, *, fit_history=None,
                                     phase="normalization", words_per_second=None) -> list[dict]:
    if not sections:
        return sections

    target_seconds = _target_narration_seconds(target_minutes)
    wps = words_per_second or effective_narration_wps()
    fitted, fit_report = fit_narration(sections, target_seconds, wps)
    if fit_history is not None:
        fit_history.append({"phase": phase, **fit_report})
    section_budget = target_seconds / max(1, len(fitted))

    for section in fitted:
        text = str(section.get("text", ""))
        # The LLM routinely lowballs duration_seconds; sizing from the actual
        # narration keeps a short claimed duration from truncating real content.
        spoken_seconds = len(text.split()) / max(0.1, wps)
        duration = float(section.get("duration_seconds", section_budget))
        duration = max(8.0, min(max(duration, spoken_seconds), section_budget))
        section["duration_seconds"] = duration

    return fitted


def _normalize_snippet_text(value: str) -> str:
    """Fix double-escaped whitespace from LLM JSON so snippets render multi-line."""
    text = value.replace("\r\n", "\n")
    if "\\n" in text:
        text = text.replace("\\n", "\n")
    if "\\t" in text:
        text = text.replace("\\t", "  ")
    return text.strip("\n")


def normalize_sections(
    raw_sections: list[dict],
    target_minutes: float,
    topic: str = "",
    *,
    claim_catalog=None,
    fit_history=None,
    words_per_second=None,
    visual_focus: str = "",
    three_pilot_enabled: bool = False,
    motion_enabled: Optional[bool] = None,
    diagram_engine: str = "",
    audience: str = "",
) -> list[dict]:
    catalog = compact_claim_catalog(claim_catalog) if claim_catalog is not None else None
    sections = []
    for idx, section in enumerate(raw_sections):
        if not isinstance(section, dict):
            raise ClaimReferenceError("Invalid script section")
        if catalog is not None and "claim_ids" not in section:
            raise ClaimReferenceError("Missing explicit claim_ids field")
        references = validate_claim_ids(section.get("claim_ids", []), catalog)
        text = str(section.get("text", "")).strip()
        if INTERNAL_REFERENCE_RE.search(text):
            raise ClaimReferenceError("Claim references must be metadata, not narration")
        if not text:
            continue
        duration = section.get("duration_seconds", 12)
        try:
            duration = float(duration)
        except Exception:
            duration = 12.0
        duration = max(3.0, min(120.0, duration))
        raw_hint = str(section.get("visual_hint", "concept")).strip().lower()
        visual_hint = VISUAL_HINT_ALIASES.get(raw_hint, raw_hint)
        if visual_hint not in VALID_VISUAL_HINTS:
            visual_hint = "concept"
        text = _sanitize_tts_text(text)
        sec_data = {
            "id": str(section.get("id") or f"section_{idx+1}").strip() or f"section_{idx+1}",
            "text": text,
            "duration_seconds": duration,
            "section_title": str(section.get("section_title", "")).strip() or f"Part {idx+1}",
            "visual_hint": visual_hint,
            "visual_icon": str(section.get("visual_icon", "zap")).strip(),
        }
        if section.get("layout_variant") in ("split-signals", "spotlight-grid", "step-timeline"):
            sec_data["layout_variant"] = section["layout_variant"]
        if "claim_ids" in section or catalog is not None:
            sec_data["claim_ids"] = references
        sec_data["content_kind"] = content_kind(section)
        if "logo_row" in section:
            sec_data["logo_row"] = validate_logo_badges(section["logo_row"])
        key_points = _sanitize_key_points(section.get("key_points"))
        if key_points:
            sec_data["key_points"] = key_points
        if "code" in section and section["code"]:
            sec_data["code"] = _normalize_snippet_text(str(section["code"]))
        if "config_snippet" in section and section["config_snippet"]:
            sec_data["config_snippet"] = _normalize_snippet_text(str(section["config_snippet"]))

        table_headers = _sanitize_table_headers(section.get("table_headers"))
        table_rows = _sanitize_table_rows(section.get("table_rows"), len(table_headers))
        if table_headers and table_rows:
            sec_data["table_headers"] = table_headers
            sec_data["table_rows"] = table_rows

        comparison_items = _sanitize_comparison_items(section.get("comparison_items"))
        if comparison_items:
            sec_data["comparison_items"] = comparison_items

        benchmark_chart = _sanitize_benchmark_chart(section.get("benchmark_chart"))
        if benchmark_chart:
            sec_data["benchmark_chart"] = benchmark_chart
        leaderboard_items = _sanitize_leaderboard_items(section.get("leaderboard_items"))
        if leaderboard_items:
            sec_data["leaderboard_items"] = leaderboard_items
        metric_cards = _sanitize_metric_cards(section.get("metric_cards"))
        if metric_cards:
            sec_data["metric_cards"] = metric_cards
        editorial_clipping = _sanitize_editorial_clipping(section.get("editorial_clipping"))
        if editorial_clipping:
            sec_data["editorial_clipping"] = editorial_clipping
        stat_contrast = _sanitize_stat_contrast(section.get("stat_contrast"))
        if stat_contrast:
            sec_data["stat_contrast"] = stat_contrast
        quote_wall = _sanitize_quote_wall(section.get("quote_wall"))
        if quote_wall:
            sec_data["quote_wall"] = quote_wall
        scoreboard = _sanitize_scoreboard(section.get("scoreboard"))
        if scoreboard:
            sec_data["scoreboard"] = scoreboard
        metaphor = _sanitize_metaphor(section.get("metaphor"))
        if metaphor:
            sec_data["metaphor"] = metaphor
        if isinstance(section.get("device_demo"), dict):
            sec_data["device_demo"] = section["device_demo"]  # Checked against the final narration later.
        stinger_data = _sanitize_stinger_data(section.get("stinger_data"))
        if stinger_data:
            sec_data["stinger_data"] = stinger_data
        snippet_text = sec_data.get("config_snippet") or sec_data.get("code") or ""
        if snippet_text and "code_callouts" in section:
            code_callouts = _sanitize_code_callouts(section.get("code_callouts"), len(snippet_text.splitlines()))
            if code_callouts:
                sec_data["code_callouts"] = code_callouts
        source_citation = _sanitize_source_citation(section.get("source_citation"))
        if source_citation:
            sec_data["source_citation"] = source_citation

        command_list = _sanitize_command_list(section.get("command_list"))
        if not command_list and visual_hint == "terminal":
            source_text = f"{text}\n{_normalize_snippet_text(str(section.get('code', '')))}"
            command_list = _extract_inline_commands(source_text)
        if command_list:
            sec_data["command_list"] = command_list
        elif visual_hint == "terminal" and not sec_data.get("code"):
            sec_data["visual_hint"] = "concept"

        diagram_nodes = _sanitize_diagram_nodes(section.get("diagram_nodes"))
        if diagram_nodes:
            sec_data["diagram_nodes"] = diagram_nodes
            node_ids = {n["id"] for n in diagram_nodes}
            diagram_edges = _sanitize_diagram_edges(section.get("diagram_edges"), node_ids)
            if diagram_edges:
                sec_data["diagram_edges"] = diagram_edges
        elif (
            visual_hint in {"diagram", "architecture", "workflow", "comparison", "list", "timeline"}
            and not command_list
            and not sec_data.get("config_snippet")
            and not sec_data.get("code")
            and not sec_data.get("comparison_items")
            and not sec_data.get("benchmark_chart")
            and not sec_data.get("leaderboard_items")
            and not sec_data.get("metric_cards")
            and not sec_data.get("editorial_clipping")
            and not sec_data.get("stat_contrast")
            and not sec_data.get("quote_wall")
            and not sec_data.get("scoreboard")
            and not sec_data.get("metaphor")
            and not sec_data.get("stinger_data")
        ):
            sec_data["visual_hint"] = "concept"

        sections.append(sec_data)
    if not sections:
        if catalog is not None:
            raise ClaimReferenceError("Tracked script has no usable sections")
        sections = [
            {
                "id": "intro",
                "text": f"Welcome! Today we explore {target_minutes} minutes of insights on the requested topic.",
                "duration_seconds": 8.0,
                "section_title": "Introduction",
                "visual_hint": "concept",
                "visual_icon": "rocket",
            }
        ]

    sections = _fit_sections_to_duration_budget(sections, target_minutes, fit_history=fit_history,
                                                words_per_second=words_per_second)
    sections = _apply_professional_visual_balance(
        sections,
        topic,
        visual_focus=visual_focus,
        three_pilot_enabled=three_pilot_enabled,
        motion_enabled=motion_enabled,
        diagram_engine=diagram_engine,
        audience=audience,
    )
    validate_sections(sections, catalog, require_fields=catalog is not None)
    return sections
