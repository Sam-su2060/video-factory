"""Measured corrections to narration takes: overall pace and misread numbers (stdlib only)."""
import re

from .local_alignment import easily_confused

# Kokoro slowed far below its own speed drags, so the floor sits close to normal.
NORMAL_WPM = 160
NORMAL_WPS = round(NORMAL_WPM / 60, 4)
MIN_WPM, MAX_WPM = 152, 172
# A take this close to the slow edge still sounds slow; keep correcting toward normal.
SETTLED_SLOWEST = NORMAL_WPM - 4
LENGTH_TOLERANCE = .05
MAX_PACE_CORRECTIONS = 3
START_FACTOR = 1.0
PART_PAUSE_SECONDS = .15


def own_take_parts(text, values):
    """Split out each sentence holding a misheard value. The joined parts are the same words."""
    sentences = re.split(r"(?<=[.!?])\s+(?=[\"“'A-Z0-9])", text)
    groups = []
    for sentence in sentences:
        alone = bool(set(values) & set(easily_confused(sentence)))
        if groups and not alone and not groups[-1][1]:
            groups[-1][0].append(sentence)
        else:
            groups.append(([sentence], alone))
    parts = [" ".join(group) for group, _ in groups]
    return parts if len(parts) > 1 and " ".join(parts) == text else []


def pace_decision(samples, words, spoken_seconds, total_seconds, target_seconds):
    """Return the next speed factor, or None when the pace is settled.

    samples holds (factor, words per minute) for every take so far, newest last.
    """
    factor, wpm = samples[-1]
    in_band = MIN_WPM <= wpm <= MAX_WPM
    if in_band and wpm >= SETTLED_SLOWEST and (not target_seconds or abs(total_seconds - target_seconds) <= LENGTH_TOLERANCE * target_seconds):
        return None
    desired = NORMAL_WPM
    if target_seconds:
        # Pace may help the length only inside the natural range, and never by slowing a short script down.
        speech = max(1.0, target_seconds - (total_seconds - spoken_seconds))
        desired = max(NORMAL_WPM, min(MAX_WPM - 3, 60 * words / speech))
    if len(samples) > MAX_PACE_CORRECTIONS or (in_band and abs(desired - wpm) < 3):
        return None
    # Interpolate between the nearest takes either side of the goal. Voices respond to speed
    # differently, so a straight extrapolation from two takes can overshoot.
    below = max((s for s in samples if s[1] < desired), key=lambda s: s[1], default=None)
    above = min((s for s in samples if s[1] > desired), key=lambda s: s[1], default=None)
    if below and above and above[1] - below[1] > 1:
        following = below[0] + (desired - below[1]) * (above[0] - below[0]) / (above[1] - below[1])
    else:
        following = factor * (desired / wpm)  # About proportional on the pilot takes.
    following = round(max(.7, min(1.35, following)), 3)
    return following if abs(following - factor) >= .01 else None
