"""The object a video opens on, taken only from what the opening narration says (stdlib only)."""
import math
import re

from ..timing import FPS

# Names match remotion/src/demoSubjects.ts.
SUBJECTS = {
    "espresso": r"espresso(?: machine| maker)?|coffee (?:machine|maker)",
    "coffee": r"coffee|kettle",
    "router": r"routers?|modem",
    "furniture": r"chairs?|furniture|desks?|shel(?:f|ves)|sofa|cabinet",
    "appliance": r"dishwasher|washing machine|washer|fridge|refrigerator|oven|boiler|thermostat",
    "vehicle": r"cars?|engine|dashboard light|tyres?|tires?|bikes?",
    "plant": r"plants?|lea(?:f|ves)|garden",
    "sign": r"signs?|menus?",
    "printer": r"printers?",
    "laptop": r"laptops?|computers?|keyboard",
    "terminal": r"terminal|shell|cli|commands?",
    "qr": r"qr(?:[- ]codes?)?",
    "code": r"(?<!qr )(?<!qr-)code|scripts?|functions?|debugger",
    "document": r"documents?|forms?|pdfs?|invoices?|receipts?",
    "files": r"files?|folders?|backups?",
    "database": r"databases?|sql|postgres(?:ql)?",
    "server": r"servers?|containers?|clusters?",
    "lock": r"passwords?|authentication|permissions?",
    "audio": r"voices?|audio|microphone|speech",
    "camera": r"cameras?|webcams?|live video",
}
OTHER_SUBJECT = "object"
_DETERMINER = r"(?:a|an|the|your|his|her|their|my|our|this|that)\s+"
_OBJECT = (r"\s+(?:" + _DETERMINER + r")?(?P<subject>(?:[\w'’-]+\s+){0,3}?[\w'’-]+)"
           r"(?=[.,;:!?]|\s+(?:and|while|so|to|as|in|on|for|with|that|which|you|you're|until|when)\b|\s*$)")
_DEVICE = r"(?:camera|phone|webcam|smartphone|iphone)"
_POINTED = (
    re.compile(r"\b" + _DEVICE + r"\b[^.!?]{0,30}?\b(?:aimed|aiming|pointed|pointing|looking|looks|held up)\s+(?:at|to)" + _OBJECT, re.I),
    re.compile(r"\b(?:point|points|pointing|aim|aims|aiming|hold|holds)\s+" + _DETERMINER + r"(?:\w+\s+)?" + _DEVICE + r"\s+(?:at|up to)" + _OBJECT, re.I),
)
_NEGATED = re.compile(r"\b(?:not|never|no|without|avoid|can't|cannot|won't|don't|doesn't)\b", re.I)
_VOICE = re.compile(r"\b(?:ask|asks|asked|say|says|speak|speaks|speaking|listen|listens|listening|talk|talks|answers?|replies|voice)\b", re.I)
# These explain themselves. A phone in front of them would hide the lesson.
_OWN_VISUAL = ("diagram_nodes", "code", "config_snippet", "command_list", "table_rows", "comparison_items",
               "benchmark_chart", "leaderboard_items", "metric_cards", "stat_contrast", "quote_wall", "scoreboard",
               "editorial_clipping", "stinger_data", "approved_terminal_fixtures")


def subject_icon(phrase):
    """Use the last named object, which is usually the head noun."""
    found = [(m.end(), name) for name, pattern in SUBJECTS.items()
             for m in re.finditer(r"\b(?:" + pattern + r")\b", phrase, re.I)]
    return max(found, key=lambda item: item[0])[1] if found else OTHER_SUBJECT


def _spoken(phrase, text):
    return re.search(r"(?<!\w)" + r"\s+".join(map(re.escape, phrase.split())) + r"(?!\w)", text, re.I)


def opening_demonstration(section):
    """Return {surface, subject, icon} when the narration itself puts an object in view, else None."""
    text = " ".join(str(section.get("text") or "").split())
    if not text or any(section.get(key) for key in _OWN_VISUAL):
        return None
    proposed = section.get("device_demo")
    options = []
    if isinstance(proposed, dict):
        subject = " ".join(str(proposed.get("subject") or "").split())
        surface = proposed.get("surface") if proposed.get("surface") in ("phone", "screen") else "phone"
        match = _spoken(subject, text) if 0 < len(subject) <= 40 else None
        if match:
            options.append((surface, match))
    for pattern in _POINTED:
        options.extend(("phone", match) for match in pattern.finditer(text) if subject_icon(match["subject"]) != OTHER_SUBJECT)
    for surface, match in options:
        subject = match["subject"] if "subject" in match.re.groupindex else match[0]
        start = match.start("subject") if "subject" in match.re.groupindex else match.start()
        sentence = text[max(text.rfind(mark, 0, start) for mark in ".!?") + 1:start]
        if not _NEGATED.search(sentence) and len(subject) <= 40:
            return {"surface": surface, "subject": subject[0].upper() + subject[1:], "icon": subject_icon(subject)}
    return None


def attach_opening_demonstration(sections):
    """Set or clear the demonstration on the first section. Safe to repeat after the text changes."""
    if not sections:
        return
    first = sections[0]
    demo = opening_demonstration(first)
    first.pop("device_demo", None)
    if demo:
        first["device_demo"] = demo
        first["visual_hint"] = "demo"
        # A card or generic flow would replace the object the viewer came to see.
        for key in ("metaphor", "motion_scene"):
            first.pop(key, None)


def device_demo_frames(section, words):
    """Add the spoken cue frames. The object itself is visible from the first frame."""
    demo = section.get("device_demo")
    if not demo or not words:
        return None
    tokens = [re.sub(r"[^\w'’-]", "", w["text"]).casefold() for w in words]
    wanted = demo["subject"].casefold().split()
    at = next((i for i in range(len(tokens)) if tokens[i:i + len(wanted)] == wanted), 0)
    voice = next((i for i, token in enumerate(tokens) if i > at and _VOICE.fullmatch(token)), None)

    def frame(index):
        return math.floor(words[index]["timeline_start_seconds"] * FPS + .5)

    return {**{key: demo[key] for key in ("surface", "subject", "icon")}, "subject_frame": frame(at),
            **({"voice_frame": frame(voice)} if voice is not None else {})}
