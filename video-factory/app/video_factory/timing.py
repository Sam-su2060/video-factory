"""Frame-based compatibility layout. No provider or HTTP dependencies."""
import math
from typing import Any

FPS = 30
INTRO_SECONDS = 0.5
OUTRO_SECONDS = 5.0
SECTION_AUDIO_LEAD_IN_FRAMES = 7
SECTION_VISUAL_TAIL_FRAMES = 10
SECTION_AUDIO_LEAD_IN_SECONDS = SECTION_AUDIO_LEAD_IN_FRAMES / FPS
SECTION_VISUAL_TAIL_SECONDS = SECTION_VISUAL_TAIL_FRAMES / FPS


def _frame_from_seconds(seconds: float) -> int:
    # Match JavaScript Math.round for nonnegative composition durations.
    return max(1, math.floor(seconds * FPS + 0.5))


def build_composition_timing(sections: list[dict[str, Any]]) -> dict[str, Any]:
    """Mirror Remotion rounding/padding; C3 will add authoritative word timing."""
    visible = [s for s in sections if isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"].strip()]
    if not visible:
        visible = [{"text": "No script sections were provided.", "duration_seconds": 6, "section_title": "No Content"}]
    cursor = _frame_from_seconds(INTRO_SECONDS)
    entries = []
    for section in visible:
        duration = section.get("duration_seconds", 8)
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration):
            duration = 8
        duration = max(3, duration)
        content_frames = _frame_from_seconds(duration)
        end_frame = cursor + SECTION_AUDIO_LEAD_IN_FRAMES + content_frames + SECTION_VISUAL_TAIL_FRAMES
        entries.append({
            "section": section, "duration_seconds": duration, "start_frame": cursor,
            "audio_start_frame": cursor + SECTION_AUDIO_LEAD_IN_FRAMES, "end_frame": end_frame,
        })
        cursor = end_frame
    return {"sections": entries, "total_duration_frames": cursor + _frame_from_seconds(OUTRO_SECONDS)}
