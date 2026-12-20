"""Measured corrections to narration takes: overall pace and misread numbers (stdlib only)."""
import re

from .local_alignment import easily_confused

NORMAL_WPM = 155
NORMAL_WPS = round(NORMAL_WPM / 60, 4)
MIN_WPM, MAX_WPM = 145, 165
LENGTH_TOLERANCE = .05
MAX_PACE_CORRECTIONS = 2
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
    if in_band and (not target_seconds or abs(total_seconds - target_seconds) <= LENGTH_TOLERANCE * target_seconds):
        return None
    desired = NORMAL_WPM
    if target_seconds:
        # Pace may help the length only inside the natural range.
        speech = max(1.0, target_seconds - (total_seconds - spoken_seconds))
        desired = max(MIN_WPM + 3, min(MAX_WPM - 3, 60 * words / speech))
    if len(samples) > MAX_PACE_CORRECTIONS or (in_band and abs(desired - wpm) < 3):
        return None
    other = samples[-2] if len(samples) > 1 else None
    if other and abs(other[1] - wpm) > 1 and (other[0] - factor) * (other[1] - wpm) > 0:
        following = factor + (desired - wpm) * (other[0] - factor) / (other[1] - wpm)
    else:
        following = factor * (desired / wpm) ** 1.3  # Measured on four Kokoro voices.
    following = round(max(.7, min(1.35, following)), 3)
    return following if abs(following - factor) >= .01 else None
