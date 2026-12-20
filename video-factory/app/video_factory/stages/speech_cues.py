"""Conservative pause estimates and label onsets, relative to the final spoken take."""
from __future__ import annotations

import math
import re

from ..timing import FPS

_SILENCE = re.compile(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)")
_SENTENCE = re.compile(r"""[.!?;:]["'”’)]*$""")
# Keep signs, attached units and language suffixes significant. A bare "10"
# cannot cue a "-10%" result, and "C" cannot cue "C++".
_TOKEN = re.compile(r"(?<!\w)[+-]?(?:[$€£])?[^\W_]+(?:\.\d+)?(?:%|\+\+|#)?", re.UNICODE)


def speech_pauses(log: str) -> list[tuple[float, float]]:
    """Read only complete intervals from the processed-audio silencedetect pass."""
    pauses = []
    for end, length in _SILENCE.findall(log):
        try:
            stop, duration = float(end), float(length)
        except ValueError:
            continue
        start = round(stop - duration, 6)
        if (not math.isfinite(stop) or not 0.14 <= duration <= 1.5
                or start < 0.05 or (pauses and start < pauses[-1][1])):
            continue
        pauses.append((start, stop))
    return pauses


def refine_estimates(words: list[dict], pauses: list, duration: float, offset: float) -> None:
    """Fit clause-sized spans to nearby pauses. Silence alone never identifies a word."""
    if not pauses or len(words) < 2:
        return
    last = 0
    left = 0.0
    bounds = []
    for i, word in enumerate(words[:-1]):
        if not _SENTENCE.search(word["text"]):
            continue
        expected = word["end_seconds"]
        candidates = [(abs((a + b) / 2 - expected), a, b) for a, b in pauses
                      if a - left >= 0.08 * (i + 1 - last) and duration - b >= 0.08 * (len(words) - i - 1)]
        if not candidates:
            continue
        distance, start, stop = min(candidates)
        if distance > min(0.85, duration * 0.14):
            continue
        bounds.append((last, i + 1, left, start))
        last, left = i + 1, stop
    if not bounds:
        return
    bounds.append((last, len(words), left, duration))
    for lo, hi, start, end in bounds:
        span = words[lo:hi]
        weights = [max(1, len(w["text"])) for w in span]
        scale = (end - start) / sum(weights)
        cursor = 0
        for word, weight in zip(span, weights):
            for key, count in (("start_seconds", cursor), ("end_seconds", cursor + weight)):
                word[key] = round(start + count * scale, 6)
                word["timeline_" + key] = round(offset + word[key], 6)
            cursor += weight


def _labels(section: dict) -> tuple[str, list]:
    """Use the rendered entity labels, never explanatory copy or unrelated metadata."""
    stat = section.get("stat_contrast")
    if stat:
        return "focus_index", [stat.get("before_value"), stat.get("after_value")]
    for items, key in (
        (section.get("quote_wall"), "author"),
        ((section.get("scoreboard") or {}).get("rounds"), "category"),
        ((section.get("benchmark_chart") or {}).get("items"), "label"),
        (section.get("leaderboard_items"), "name"),
        (section.get("metric_cards"), "label"),
        (section.get("comparison_items"), "label"),
    ):
        if items:
            return "focus_index", [item.get(key) for item in items if isinstance(item, dict)]
    if section.get("table_rows"):
        return "focus_index", [row[0] for row in section["table_rows"] if row]
    nodes = section.get("diagram_nodes") or []
    if (2 <= len(nodes) <= 5 and section.get("diagram_edges")
            and section.get("diagram_mode") != "static_asset"
            and all(isinstance(node, dict) and node.get("id") for node in nodes)):
        return "node_index", [node.get("label") for node in nodes]
    return "key_point_index", section.get("key_points") or []


def _figures(section: dict) -> list:
    """The number drawn for each entry, for narration that says the figure and not the label."""
    for items, key in (((section.get("benchmark_chart") or {}).get("items"), "display_value"),
                       (section.get("leaderboard_items"), "score"), (section.get("metric_cards"), "value")):
        if items:
            return [item.get(key) for item in items if isinstance(item, dict)]
    return []


_VERBS = {"asks": "request", "requests": "request", "sends": "send", "returns": "send",
          "checks": "inspect", "scans": "inspect", "saves": "store", "stores": "store"}


def _action(section, previous, field, index, label, words, first, last):
    # Only animate a direct subject + verb. Never infer a destination from prose.
    kind = "focus"
    at = first
    if field == "key_point_index" and len(section.get("key_points", [])) <= 4:
        known = {str(x).casefold().strip() for x in (previous or {}).get("key_points") or []}
        kind = "revisit" if label.casefold().strip() in known else "introduce"
        if last + 1 < len(words) and not _SENTENCE.search(words[last]["text"]):
            verb = words[last + 1]["text"].casefold()
            if verb in _VERBS:
                kind, at = _VERBS[verb], last + 1
    elif field == "node_index" and index:
        nodes = section["diagram_nodes"]
        src, dest = nodes[index - 1]["id"], nodes[index]["id"]
        links = [e for e in section["diagram_edges"] if isinstance(e, dict)
                 and e.get("from") == src and e.get("to") == dest]
        if len(links) == 1 and len({n["id"] for n in nodes}) == len(nodes):
            kind = "transfer"
    elif field == "focus_index" and section.get("stat_contrast") and index == 1:
        stat = section["stat_contrast"]
        a, b = [str(stat.get(k, "")) for k in ("before_value", "after_value")]
        if (all(re.fullmatch(r"(?:[1-9][0-9]?|100)", v) for v in (a, b)) and int(a) > int(b)
                and all(len(str(stat.get(k, ""))) <= 20 for k in ("before_label", "after_label"))
                and len(str(stat.get("kicker", ""))) <= 42 and len(str(stat.get("delta_badge") or "")) <= 12):
            kind = "reduce"
    result = {"kind": kind, "word_index": at,
              "frame": math.floor(words[at]["timeline_start_seconds"] * FPS + 0.5)}
    if kind == "transfer":
        result["from_id"] = src
    return result


def spoken_label_ranges(labels: list, words: list[dict]) -> list[tuple[int, int]]:
    """Match the same complete series before synthesis and on the processed clock."""
    if not 2 <= len(labels) <= 6:
        return []
    # Display spans survive pronunciation expansion (e.g. one acronym → several words).
    tokens = []
    previous_span = None
    for word in words:
        span = word.get("display_span")
        if span is not None and span == previous_span:
            continue
        previous_span = span
        tokens.extend((token, word["index"]) for token in _TOKEN.findall(
            (word.get("display_text") or word["text"]).casefold()))
    spoken = [t for t, _ in tokens]
    ranges = []
    cursor = 0
    for label in labels:
        phrase = _TOKEN.findall(str(label or "").casefold())
        if not phrase:
            return []
        hits = [i for i in range(len(tokens) - len(phrase) + 1) if spoken[i:i + len(phrase)] == phrase]
        if len(hits) != 1 or hits[0] < cursor:
            return []
        cursor = hits[0] + len(phrase)
        ranges.append((tokens[hits[0]][1], tokens[cursor - 1][1]))
    return ranges


def narration_cues(section: dict, words: list[dict], previous: dict | None = None) -> list[dict]:
    """Only supersede the semantic beat fallback for a complete, ordered spoken series."""
    field, labels = _labels(section)
    cues = []
    ranges = spoken_label_ranges(labels, words)
    if not ranges and field == "focus_index" and not any(section.get(k) for k in ("stat_contrast", "quote_wall", "scoreboard")):
        labels = _figures(section)
        ranges = spoken_label_ranges(labels, words)
    for index, (word_index, last) in enumerate(ranges):
        frame = math.floor(words[word_index]["timeline_start_seconds"] * FPS + 0.5)
        if cues and frame - cues[-1]["frame"] < 10:
            return []
        action = _action(section, previous, field, index, str(labels[index]), words, word_index, last)
        cues.append({"field": field, "index": index, "word_index": word_index, "frame": frame, "action": action})
    for cue, following in zip(cues, cues[1:]):
        if cue["action"]["frame"] >= following["frame"]:
            cue.pop("action")
    return cues
