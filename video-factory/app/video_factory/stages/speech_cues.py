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


def narration_cues(section: dict, words: list[dict]) -> list[dict]:
    """Only supersede the semantic beat fallback for a complete, ordered spoken series."""
    field, labels = _labels(section)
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
    cues = []
    cursor = 0
    for index, label in enumerate(labels):
        phrase = _TOKEN.findall(str(label or "").casefold())
        if not phrase:
            return []
        hits = [i for i in range(len(tokens) - len(phrase) + 1) if spoken[i:i + len(phrase)] == phrase]
        if len(hits) != 1 or hits[0] < cursor:
            return []
        cursor = hits[0] + len(phrase)
        word_index = tokens[hits[0]][1]
        frame = math.floor(words[word_index]["timeline_start_seconds"] * FPS + 0.5)
        if cues and frame - cues[-1]["frame"] < 10:
            return []
        cues.append({"field": field, "index": index, "word_index": word_index, "frame": frame})
    return cues
