"""Find the full scale a chart states, so 4 out of 5 fills four fifths of its track."""
import re

_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())} | {"twenty": 20, "hundred": 100}
_NUMBER = r"(\d+(?:\.\d+)?|" + "|".join(_WORDS) + ")"
_SHARE = re.compile(r"(?<![\w.$/])" + _NUMBER + r"\s*(?:out of|of|/)\s*(?:the\s+|one\s+)?" + _NUMBER + r"(?![\w/]|\.\d)", re.I)
_SCALE = re.compile(r"\bout of\s+(?:the\s+|one\s+)?" + _NUMBER + r"(?![\w/]|\.\d)", re.I)


def _value(text):
    return float(_WORDS.get(text.lower(), text) if text.lower() in _WORDS else text)


def stated_maximum(chart, narration=""):
    """One maximum shared by every bar, or None to keep the largest value as the scale."""
    items = [i for i in (chart or {}).get("items") or [] if isinstance(i, dict)]
    try:
        values = [float(item["value"]) for item in items]
    except (KeyError, TypeError, ValueError):
        return None
    if not values:
        return None
    heading = " ".join(str(chart.get(k) or "") for k in ("title", "subtitle", "unit"))
    spoken = [tuple(map(_value, m.groups())) for m in _SHARE.finditer(str(narration or "")) if "/" not in m.group()]
    scales = {_value(m.group(1)) for m in _SCALE.finditer(heading)}
    found = set()
    for item, value in zip(items, values):
        shown = {_value(m.group(2)) for m in _SHARE.finditer(str(item.get("display_value") or ""))
                 if _value(m.group(1)) == value}
        stated = shown or scales or {total for part, total in spoken if part == value}
        if len(stated) != 1:
            return None
        found |= stated
    total = found.pop() if len(found) == 1 else 0
    return total if total and total >= max(values) else None
