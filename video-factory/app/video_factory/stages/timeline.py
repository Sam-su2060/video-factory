"""Authoritative composition timeline, high-resolution word timing, and measured audio transforms.

Stdlib-only module. Frame boundaries use exclusive end_frame values and one
rounding rule (`math.floor(seconds * FPS + 0.5)`). Word and caption timings
retain high-resolution floating-point seconds relative to section audio start
and timeline start without frame-quantization loss. Trim/speed transforms are
never inferred from an FFmpeg filter string.
"""
from copy import deepcopy
import hashlib
import json
import math
import re
import textwrap
from typing import Any, Optional

from ..providers.tts import (
    COMMAND_PRONUNCIATIONS,
    SpeechContractError,
    build_aligned_subtitle_cues,
    prepare_spoken_section,
    prepare_tts_text,
    text_sha256,
    validate_normalized_alignment,
    validate_prepared_spoken_section,
)
from ..timing import (
    FPS,
    INTRO_SECONDS,
    OUTRO_SECONDS,
    SECTION_AUDIO_LEAD_IN_FRAMES,
    SECTION_VISUAL_TAIL_FRAMES,
    _frame_from_seconds,
)

TIMELINE_SCHEMA_VERSION = 1
TIMELINE_VERSION = "timeline-v1"
ROUNDING_RULE = "half_up_frame_floor_plus_0_5"
END_FRAME_CONVENTION = "exclusive"
SAMPLE_RATE_HZ = 48000
SAMPLES_PER_FRAME = SAMPLE_RATE_HZ // FPS


class TimelineContractError(ValueError):
    """Raised when timeline, word-timing, or transform bindings are invalid."""


def _canonical_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _finite_nonnegative(value: Any, code: str = "invalid_timeline_duration") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise TimelineContractError(code)
    return float(value)


def _finite_positive(value: Any, code: str = "invalid_timeline_duration") -> float:
    num = _finite_nonnegative(value, code=code)
    if num <= 0:
        raise TimelineContractError(code)
    return num


def seconds_to_frames(seconds: float) -> int:
    """Convert positive duration in seconds to integer frames using the canonical rounding rule."""
    val = _finite_positive(seconds)
    return _frame_from_seconds(val)


def boundary_seconds_to_frame(seconds: float) -> int:
    """Convert a non-negative boundary timestamp in seconds to its nearest integer frame."""
    val = _finite_nonnegative(seconds)
    return max(0, math.floor(val * FPS + 0.5))


def frames_to_seconds(frames: int) -> float:
    if isinstance(frames, bool) or not isinstance(frames, int) or frames < 0:
        raise TimelineContractError("invalid_timeline_frame")
    return round(frames / FPS, 6)


def seconds_to_samples(seconds: float, sample_rate_hz: int = SAMPLE_RATE_HZ) -> int:
    val = _finite_nonnegative(seconds)
    if isinstance(sample_rate_hz, bool) or not isinstance(sample_rate_hz, int) or sample_rate_hz <= 0:
        raise TimelineContractError("invalid_sample_rate")
    return max(0, math.floor(val * sample_rate_hz + 0.5))


def frames_to_samples(frames: int, sample_rate_hz: int = SAMPLE_RATE_HZ) -> int:
    if isinstance(frames, bool) or not isinstance(frames, int) or frames < 0:
        raise TimelineContractError("invalid_timeline_frame")
    if isinstance(sample_rate_hz, bool) or not isinstance(sample_rate_hz, int) or sample_rate_hz <= 0 or sample_rate_hz % FPS != 0:
        raise TimelineContractError("invalid_sample_rate")
    return frames * (sample_rate_hz // FPS)


def samples_to_seconds(samples: int, sample_rate_hz: int = SAMPLE_RATE_HZ) -> float:
    if isinstance(samples, bool) or not isinstance(samples, int) or samples < 0:
        raise TimelineContractError("invalid_sample_count")
    if isinstance(sample_rate_hz, bool) or not isinstance(sample_rate_hz, int) or sample_rate_hz <= 0:
        raise TimelineContractError("invalid_sample_rate")
    return round(samples / sample_rate_hz, 6)


def build_timing_transform(
    *,
    raw_duration_seconds: Optional[float] = None,
    processed_duration_seconds: Optional[float] = None,
    requested_speed: float = 1.0,
    normalization_outcome: str = "unknown",
    lead_trim_seconds: Optional[float] = None,
    tail_trim_seconds: Optional[float] = None,
    filter_string: Optional[str] = None,
) -> dict[str, Any]:
    """Build a measured timing transform record without inferring trim from filter_string."""
    _ = filter_string  # Explicitly never parsed to guess trim amounts.
    speed = _finite_positive(requested_speed, code="invalid_timing_transform_speed")
    if normalization_outcome not in {"applied_unmeasured", "applied_measured", "failed", "identity", "unknown"}:
        raise TimelineContractError("invalid_normalization_outcome")

    raw_dur = (
        round(_finite_positive(raw_duration_seconds, code="invalid_timing_transform_duration"), 6)
        if raw_duration_seconds is not None
        else None
    )
    proc_dur = (
        round(_finite_positive(processed_duration_seconds, code="invalid_timing_transform_duration"), 6)
        if processed_duration_seconds is not None
        else None
    )
    delta = round(raw_dur - proc_dur, 6) if (raw_dur is not None and proc_dur is not None) else None

    if normalization_outcome in {"failed", "identity"} and raw_dur is not None and proc_dur is not None and abs(raw_dur - proc_dur) <= 1e-6:
        transform = {
            "schema_version": 1,
            "status": "identity_verified",
            "requested_speed": round(speed, 4),
            "raw_duration_seconds": raw_dur,
            "processed_duration_seconds": proc_dur,
            "duration_delta_seconds": 0.0,
            "lead_trim_seconds": 0.0,
            "tail_trim_seconds": 0.0,
            "scale_factor": 1.0,
            "inferred_from_filter": False,
        }
        return validate_timing_transform(transform)

    if lead_trim_seconds is not None or tail_trim_seconds is not None:
        if lead_trim_seconds is None or tail_trim_seconds is None or raw_dur is None or proc_dur is None:
            raise TimelineContractError("incomplete_measured_trim_transform")
        lead = round(_finite_nonnegative(lead_trim_seconds, code="invalid_timing_transform_trim"), 6)
        tail = round(_finite_nonnegative(tail_trim_seconds, code="invalid_timing_transform_trim"), 6)
        expected_proc = raw_dur - lead - tail
        if expected_proc <= 0 or abs(expected_proc - proc_dur) > 0.02:
            raise TimelineContractError("measured_trim_duration_mismatch")
        transform = {
            "schema_version": 1,
            "status": "measured_trim_verified",
            "requested_speed": round(speed, 4),
            "raw_duration_seconds": raw_dur,
            "processed_duration_seconds": proc_dur,
            "duration_delta_seconds": delta,
            "lead_trim_seconds": lead,
            "tail_trim_seconds": tail,
            "scale_factor": 1.0,
            "inferred_from_filter": False,
        }
        return validate_timing_transform(transform)

    transform = {
        "schema_version": 1,
        "status": "unmeasured_postprocess",
        "requested_speed": round(speed, 4),
        "raw_duration_seconds": raw_dur,
        "processed_duration_seconds": proc_dur,
        "duration_delta_seconds": delta,
        "lead_trim_seconds": None,
        "tail_trim_seconds": None,
        "scale_factor": None,
        "inferred_from_filter": False,
    }
    return validate_timing_transform(transform)


def validate_timing_transform(transform: Any) -> dict[str, Any]:
    required = {
        "schema_version",
        "status",
        "requested_speed",
        "raw_duration_seconds",
        "processed_duration_seconds",
        "duration_delta_seconds",
        "lead_trim_seconds",
        "tail_trim_seconds",
        "scale_factor",
        "inferred_from_filter",
    }
    if (
        not isinstance(transform, dict)
        or set(transform) != required
        or type(transform.get("schema_version")) is not int
        or transform["schema_version"] != 1
        or transform["inferred_from_filter"] is not False
    ):
        raise TimelineContractError("invalid_timing_transform")
    _finite_positive(transform["requested_speed"], code="invalid_timing_transform_speed")
    raw_dur = transform["raw_duration_seconds"]
    proc_dur = transform["processed_duration_seconds"]
    if raw_dur is not None:
        _finite_positive(raw_dur, code="invalid_timing_transform_duration")
    if proc_dur is not None:
        _finite_positive(proc_dur, code="invalid_timing_transform_duration")
    status = transform["status"]
    if status == "identity_verified":
        if (
            raw_dur is None
            or proc_dur is None
            or abs(raw_dur - proc_dur) > 1e-6
            or transform["lead_trim_seconds"] != 0.0
            or transform["tail_trim_seconds"] != 0.0
            or transform["scale_factor"] != 1.0
        ):
            raise TimelineContractError("invalid_timing_transform")
    elif status == "measured_trim_verified":
        if raw_dur is None or proc_dur is None:
            raise TimelineContractError("invalid_timing_transform")
        lead = _finite_nonnegative(transform["lead_trim_seconds"], code="invalid_timing_transform_trim")
        tail = _finite_nonnegative(transform["tail_trim_seconds"], code="invalid_timing_transform_trim")
        if abs((raw_dur - lead - tail) - proc_dur) > 0.02 or transform["scale_factor"] != 1.0:
            raise TimelineContractError("measured_trim_duration_mismatch")
    elif status == "unmeasured_postprocess":
        if (
            transform["lead_trim_seconds"] is not None
            or transform["tail_trim_seconds"] is not None
            or transform["scale_factor"] is not None
        ):
            raise TimelineContractError("unmeasured_transform_cannot_claim_trim_offsets")
    else:
        raise TimelineContractError("invalid_timing_transform")
    return transform


def resolve_processed_word_alignment(
    normalized_alignment: dict[str, Any],
    prepared_section: dict[str, Any],
    *,
    processed_duration_seconds: float,
    alignment_source: str = "processed_audio",
    timing_transform: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Validate or transform word alignment onto final processed narration."""
    proc_dur = _finite_positive(processed_duration_seconds)
    prepared = validate_prepared_spoken_section(deepcopy(prepared_section))
    if alignment_source == "processed_audio":
        try:
            return validate_normalized_alignment(
                deepcopy(normalized_alignment),
                prepared,
                section_id=prepared["id"],
                max_duration_seconds=proc_dur,
            )
        except SpeechContractError as exc:
            raise TimelineContractError(str(exc)) from None

    if alignment_source != "raw_audio":
        raise TimelineContractError("invalid_alignment_source")
    if timing_transform is None:
        raise TimelineContractError("missing_timing_transform_for_raw_alignment")
    validated_tx = validate_timing_transform(timing_transform)
    if validated_tx["status"] not in {"identity_verified", "measured_trim_verified"}:
        raise TimelineContractError("unverified_trim_transform_for_raw_alignment")
    raw_dur = validated_tx["raw_duration_seconds"]
    try:
        raw_aligned = validate_normalized_alignment(
            deepcopy(normalized_alignment),
            prepared,
            section_id=prepared["id"],
            max_duration_seconds=raw_dur,
        )
    except SpeechContractError as exc:
        raise TimelineContractError(str(exc)) from None

    lead_trim = float(validated_tx["lead_trim_seconds"] or 0.0)
    scale = float(validated_tx["scale_factor"] or 1.0)
    transformed_words = []
    for word in raw_aligned["words"]:
        new_start = round((word["start_seconds"] - lead_trim) * scale, 6)
        new_end = round((word["end_seconds"] - lead_trim) * scale, 6)
        if new_start < 0 or new_end <= new_start or new_end > proc_dur + 1e-6:
            raise TimelineContractError("invalid_postprocessed_word_alignment")
        transformed_words.append({
            **deepcopy(word),
            "start_seconds": new_start,
            "end_seconds": min(round(proc_dur, 6), new_end),
        })
    transformed = {
        **deepcopy(raw_aligned),
        "start_seconds": transformed_words[0]["start_seconds"],
        "end_seconds": transformed_words[-1]["end_seconds"],
        "words": transformed_words,
    }
    try:
        return validate_normalized_alignment(
            transformed,
            prepared,
            section_id=prepared["id"],
            max_duration_seconds=proc_dur,
        )
    except SpeechContractError as exc:
        raise TimelineContractError(str(exc)) from None


def _estimate_word_timings(
    prepared_section: dict[str, Any],
    audio_duration_seconds: float,
    audio_start_seconds: float,
) -> list[dict[str, Any]]:
    words = prepared_section["words"]
    weights = [max(1, len(w["text"])) for w in words]
    total_weight = sum(weights)
    cursor = 0
    out = []
    for word, weight in zip(words, weights):
        rel_start = round(audio_duration_seconds * cursor / total_weight, 6)
        cursor += weight
        rel_end = round(audio_duration_seconds * cursor / total_weight, 6)
        if rel_end <= rel_start:
            rel_end = round(rel_start + 1e-4, 6)
        out.append({
            "word_id": word["word_id"],
            "index": word["index"],
            "text": word["text"],
            "spoken_span": list(word["spoken_span"]),
            "display_span": list(word["display_span"]),
            "display_text": word["display_text"],
            "mapping_id": deepcopy(word["mapping_id"]),
            "start_seconds": rel_start,
            "end_seconds": rel_end,
            "timeline_start_seconds": round(audio_start_seconds + rel_start, 6),
            "timeline_end_seconds": round(audio_start_seconds + rel_end, 6),
            "timing_source": "estimated",
        })
    return out


def _aligned_word_timings(
    normalized_alignment: dict[str, Any],
    audio_start_seconds: float,
) -> list[dict[str, Any]]:
    out = []
    for word in normalized_alignment["words"]:
        rel_start = round(float(word["start_seconds"]), 6)
        rel_end = round(float(word["end_seconds"]), 6)
        out.append({
            "word_id": word["word_id"],
            "index": word["index"],
            "text": word["text"],
            "spoken_span": list(word["spoken_span"]),
            "display_span": list(word["display_span"]),
            "display_text": word["display_text"],
            "mapping_id": deepcopy(word["mapping_id"]),
            "start_seconds": rel_start,
            "end_seconds": rel_end,
            "timeline_start_seconds": round(audio_start_seconds + rel_start, 6),
            "timeline_end_seconds": round(audio_start_seconds + rel_end, 6),
            "timing_source": "word_aligned",
        })
    return out


def _build_section_beat_anchors(
    section_id: str,
    start_frame: int,
    end_frame: int,
    words: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build deterministic beat anchors covering [start_frame, end_frame) in 3-8s windows."""
    total_frames = end_frame - start_frame
    if total_frames <= 0 or not words:
        raise TimelineContractError("invalid_section_beat_bounds")
    target_beat_frames = 150  # 5.0s target beat window (within 3-8s range)
    beat_count = max(1, total_frames // target_beat_frames)
    if beat_count > 1 and total_frames / beat_count < 90:
        beat_count = max(1, total_frames // 90)
    anchors = []
    word_count = len(words)
    for b_idx in range(beat_count):
        b_start = start_frame + (total_frames * b_idx) // beat_count
        b_end = end_frame if b_idx == beat_count - 1 else start_frame + (total_frames * (b_idx + 1)) // beat_count
        w_start = (word_count * b_idx) // beat_count
        w_end = word_count - 1 if b_idx == beat_count - 1 else max(w_start, (word_count * (b_idx + 1)) // beat_count - 1)
        anchors.append({
            "anchor_id": f"{section_id}_beat_{b_idx}",
            "section_id": section_id,
            "beat_index": b_idx,
            "start_frame": b_start,
            "end_frame": b_end,
            "duration_frames": b_end - b_start,
            "start_seconds": frames_to_seconds(b_start),
            "end_seconds": frames_to_seconds(b_end),
            "word_start_index": w_start,
            "word_end_index": w_end,
            "start_word_id": words[w_start]["word_id"],
            "end_word_id": words[w_end]["word_id"],
        })
    return anchors


def _format_chapter_time(seconds: int) -> str:
    hours, remainder = divmod(max(0, int(seconds)), 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def timeline_chapters(timeline_or_timing: dict[str, Any]) -> list[str]:
    """Compute YouTube chapters from authoritative section start frames and total_duration_frames."""
    sections = timeline_or_timing.get("sections", []) if isinstance(timeline_or_timing, dict) else []
    total_frames = int(timeline_or_timing.get("total_duration_frames", 0)) if isinstance(timeline_or_timing, dict) else 0
    chapters: list[tuple[int, str]] = []
    for index, entry in enumerate(sections):
        section = entry.get("section", entry) if isinstance(entry, dict) else {}
        start_frame = int(entry.get("start_frame", 0)) if isinstance(entry, dict) else 0
        seconds = 0 if index == 0 else start_frame // FPS
        title = str(
            entry.get("section_title")
            or section.get("section_title")
            or entry.get("id")
            or section.get("id")
            or f"Part {index + 1}"
        ).strip()
        if not chapters or seconds - chapters[-1][0] >= 10:
            chapters.append((seconds, title))
    end_seconds = total_frames // FPS
    while chapters and end_seconds - chapters[-1][0] < 10:
        chapters.pop()
    if len(chapters) < 3:
        return []
    return [f"{_format_chapter_time(seconds)} {title}" for seconds, title in chapters]


def format_srt_timestamp(seconds: float) -> str:
    total_ms = max(0, math.floor(seconds * 1000 + 0.5))
    total_seconds, ms = divmod(total_ms, 1000)
    h, remainder = divmod(total_seconds, 3600)
    m, s = divmod(remainder, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _subtitle_chunks(text: str, duration: float) -> list[str]:
    text = " ".join(text.split())
    width = max(12, min(83, int(len(text) * 5 / duration)))
    chunks = []
    for phrase in textwrap.wrap(text, width=width, break_on_hyphens=False):
        lines = textwrap.wrap(phrase, width=42, break_on_hyphens=False)
        chunks.extend("\n".join(lines[i : i + 2]) for i in range(0, len(lines), 2))
    return chunks


def timeline_subtitles(
    timeline: dict[str, Any],
    *,
    max_chars_per_second: float = 21.0,
) -> tuple[str, dict[str, Any]]:
    """Generate SRT text and subtitles.json payload from an authoritative timeline."""
    validate_timeline(timeline)
    srt_lines: list[str] = []
    cues: list[dict[str, Any]] = []
    timing_modes: list[str] = []

    for entry in timeline["sections"]:
        start = entry["audio_start_frame"] / FPS
        duration = min(entry["audio_duration_seconds"], entry["end_frame"] / FPS - start)
        if entry["timing_mode"] == "word_aligned" and entry.get("normalized_alignment") is not None:
            section_cues = build_aligned_subtitle_cues(
                entry["normalized_alignment"],
                audio_start_seconds=start,
            )
            timing_modes.append("word_aligned")
            for cue in section_cues:
                cues.append(cue)
                srt_lines.extend([
                    str(len(cues)),
                    f"{format_srt_timestamp(cue['start_seconds'])} --> {format_srt_timestamp(cue['end_seconds'])}",
                    cue["text"],
                    "",
                ])
            continue

        timing_modes.append("estimated")
        spoken_text = entry["spoken_text"]
        chunks = _subtitle_chunks(spoken_text, duration)
        weights = [len(chunk.replace("\n", " ")) for chunk in chunks]
        total_weight = sum(weights)
        cursor = 0
        for chunk, weight in zip(chunks, weights):
            cue_start = start + duration * cursor / total_weight
            cursor += weight
            cue_end = min(start + duration * cursor / total_weight, cue_start + 6)
            cps = weight / (cue_end - cue_start)
            cues.append({
                "text": chunk,
                "start_seconds": cue_start,
                "end_seconds": cue_end,
                "chars_per_second": cps,
            })
            srt_lines.extend([
                str(len(cues)),
                f"{format_srt_timestamp(cue_start)} --> {format_srt_timestamp(cue_end)}",
                chunk,
                "",
            ])

    timing_label = (
        "word_aligned"
        if timing_modes and all(mode == "word_aligned" for mode in timing_modes)
        else "mixed"
        if "word_aligned" in timing_modes
        else "estimated"
    )
    payload = {
        "schema_version": 1,
        "timeline_version": timeline["timeline_version"],
        "timing": timing_label,
        "max_chars_per_second": max_chars_per_second,
        "reading_speed_exceeded": any(c["chars_per_second"] > max_chars_per_second for c in cues),
        "cues": cues,
    }
    return "\n".join(srt_lines), payload


def build_timeline(
    sections: list[dict[str, Any]],
    *,
    prepared_tts: Optional[dict[str, Any]] = None,
    speech_provenance: Optional[dict[str, Any]] = None,
    prepare_fn=None,
) -> dict[str, Any]:
    """Build and validate the authoritative timeline.json structure."""
    visible = [s for s in sections if isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"].strip()]
    if not visible:
        visible = [{"id": "fallback_0", "text": "No script sections were provided.", "duration_seconds": 6, "section_title": "No Content"}]

    prepared_sections = (
        prepared_tts.get("sections", [])
        if isinstance(prepared_tts, dict) and isinstance(prepared_tts.get("sections"), list)
        else []
    )
    prepared_tts_hash = _canonical_sha256(prepared_tts) if isinstance(prepared_tts, dict) else None
    speech_provenance_hash = _canonical_sha256(speech_provenance) if isinstance(speech_provenance, dict) else None

    intro_frames = _frame_from_seconds(INTRO_SECONDS)
    intro = {
        "start_frame": 0,
        "end_frame": intro_frames,
        "duration_frames": intro_frames,
        "start_seconds": 0.0,
        "end_seconds": frames_to_seconds(intro_frames),
        "start_sample": 0,
        "end_sample": frames_to_samples(intro_frames),
    }

    cursor = intro_frames
    section_entries: list[dict[str, Any]] = []
    timing_modes: list[str] = []

    for idx, section in enumerate(visible):
        section_id = str(section.get("id") or f"section_{idx}").strip() or f"section_{idx}"
        display_text = str(section.get("text", "")).strip()

        prepared_sec = None
        if idx < len(prepared_sections) and isinstance(prepared_sections[idx], dict) and prepared_sections[idx].get("id") == section.get("id"):
            prepared_sec = prepared_sections[idx]
        else:
            for candidate in prepared_sections:
                if isinstance(candidate, dict) and candidate.get("id") == section.get("id"):
                    prepared_sec = candidate
                    break

        if isinstance(prepared_sec, dict) and "words" in prepared_sec and "pronunciation_mappings" in prepared_sec:
            try:
                validated_prep = validate_prepared_spoken_section(deepcopy(prepared_sec), expected_display_text=display_text)
            except SpeechContractError as exc:
                raise TimelineContractError(str(exc)) from None
        else:
            spoken_override = None
            if isinstance(prepared_sec, dict) and isinstance(prepared_sec.get("text"), str) and prepared_sec["text"].strip():
                spoken_override = prepared_sec["text"].strip()
            elif prepare_fn is not None:
                spoken_override = prepare_fn(display_text)
            else:
                spoken_override = prepare_tts_text(display_text, glossary=COMMAND_PRONUNCIATIONS)
            try:
                validated_prep = prepare_spoken_section(
                    section_id,
                    display_text,
                    prepared_text=spoken_override,
                    glossary=COMMAND_PRONUNCIATIONS,
                )
            except SpeechContractError as exc:
                raise TimelineContractError(str(exc)) from None

        duration = section.get("duration_seconds", 8)
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration):
            duration = 8
        duration = float(max(3, duration))

        content_frames = _frame_from_seconds(duration)
        start_frame = cursor
        audio_start_frame = cursor + SECTION_AUDIO_LEAD_IN_FRAMES
        audio_end_frame = audio_start_frame + content_frames
        end_frame = audio_end_frame + SECTION_VISUAL_TAIL_FRAMES
        cursor = end_frame

        audio_start_sec = audio_start_frame / FPS
        max_speech_window_sec = end_frame / FPS - audio_start_sec
        raw_audio_dur = section.get("audio_duration_seconds", duration)
        if isinstance(raw_audio_dur, bool) or not isinstance(raw_audio_dur, (int, float)) or not math.isfinite(raw_audio_dur) or raw_audio_dur <= 0:
            raw_audio_dur = duration
        audio_duration_sec = float(min(float(raw_audio_dur), max_speech_window_sec))

        tx_input = section.get("timing_transform")
        if tx_input is not None:
            timing_tx = validate_timing_transform(deepcopy(tx_input))
        else:
            timing_tx = build_timing_transform(
                raw_duration_seconds=section.get("raw_audio_duration_seconds"),
                processed_duration_seconds=audio_duration_sec,
                requested_speed=float(section.get("tts_speed", 1.0) or 1.0),
                normalization_outcome=str(section.get("normalization_outcome", "unknown")),
            )

        norm_alignment = section.get("normalized_alignment")
        if norm_alignment is None and isinstance(prepared_sec, dict):
            norm_alignment = prepared_sec.get("normalized_alignment")

        if norm_alignment is not None:
            alignment_source = str(section.get("alignment_source", "processed_audio"))
            resolved_alignment = resolve_processed_word_alignment(
                norm_alignment,
                validated_prep,
                processed_duration_seconds=audio_duration_sec,
                alignment_source=alignment_source,
                timing_transform=timing_tx,
            )
            words = _aligned_word_timings(resolved_alignment, audio_start_sec)
            timing_mode = "word_aligned"
        else:
            resolved_alignment = None
            words = _estimate_word_timings(validated_prep, audio_duration_sec, audio_start_sec)
            timing_mode = "estimated"

        timing_modes.append(timing_mode)
        audio_start_sample = frames_to_samples(audio_start_frame)
        audio_end_sample = audio_start_sample + seconds_to_samples(audio_duration_sec)
        audio_path = section.get("audio_path")

        beat_anchors = _build_section_beat_anchors(section_id, start_frame, end_frame, words)

        section_entries.append({
            "section_index": idx,
            "id": section_id,
            "section_title": str(section.get("section_title") or section_id or f"Part {idx + 1}").strip(),
            "visual_hint": str(section.get("visual_hint", "concept")).strip() or "concept",
            "start_frame": start_frame,
            "audio_start_frame": audio_start_frame,
            "audio_end_frame": audio_end_frame,
            "end_frame": end_frame,
            "lead_in_frames": SECTION_AUDIO_LEAD_IN_FRAMES,
            "content_frames": content_frames,
            "visual_tail_frames": SECTION_VISUAL_TAIL_FRAMES,
            "duration_frames": end_frame - start_frame,
            "start_seconds": frames_to_seconds(start_frame),
            "audio_start_seconds": frames_to_seconds(audio_start_frame),
            "audio_end_seconds": round(audio_start_sec + audio_duration_sec, 6),
            "end_seconds": frames_to_seconds(end_frame),
            "duration_seconds": duration,
            "audio_duration_seconds": audio_duration_sec,
            "start_sample": frames_to_samples(start_frame),
            "audio_start_sample": audio_start_sample,
            "audio_end_sample": audio_end_sample,
            "end_sample": frames_to_samples(end_frame),
            "audio_placement": {
                "audio_path": str(audio_path) if audio_path else None,
                "start_frame": audio_start_frame,
                "end_frame": audio_end_frame,
                "start_seconds": frames_to_seconds(audio_start_frame),
                "duration_seconds": audio_duration_sec,
                "start_sample": audio_start_sample,
                "end_sample": audio_end_sample,
            },
            "display_text": validated_prep["display_text"],
            "spoken_text": validated_prep["text"],
            "display_text_sha256": validated_prep["display_text_sha256"],
            "spoken_text_sha256": validated_prep["spoken_text_sha256"],
            "glossary_version": validated_prep["glossary_version"],
            "glossary_sha256": validated_prep["glossary_sha256"],
            "pronunciation_mappings": deepcopy(validated_prep["pronunciation_mappings"]),
            "timing_transform": timing_tx,
            "timing_mode": timing_mode,
            "normalized_alignment": resolved_alignment,
            "words": words,
            "beat_anchors": beat_anchors,
        })

    outro_frames = _frame_from_seconds(OUTRO_SECONDS)
    outro_start = cursor
    total_frames = outro_start + outro_frames
    outro = {
        "start_frame": outro_start,
        "end_frame": total_frames,
        "duration_frames": outro_frames,
        "start_seconds": frames_to_seconds(outro_start),
        "end_seconds": frames_to_seconds(total_frames),
        "start_sample": frames_to_samples(outro_start),
        "end_sample": frames_to_samples(total_frames),
    }

    overall_timing_mode = (
        "word_aligned"
        if timing_modes and all(m == "word_aligned" for m in timing_modes)
        else "mixed"
        if "word_aligned" in timing_modes
        else "estimated"
    )
    timeline = {
        "schema_version": TIMELINE_SCHEMA_VERSION,
        "timeline_version": TIMELINE_VERSION,
        "fps": FPS,
        "sample_rate_hz": SAMPLE_RATE_HZ,
        "samples_per_frame": SAMPLES_PER_FRAME,
        "rounding_rule": ROUNDING_RULE,
        "end_frame_convention": END_FRAME_CONVENTION,
        "timing_mode": overall_timing_mode,
        "prepared_tts_sha256": prepared_tts_hash,
        "speech_provenance_sha256": speech_provenance_hash,
        "intro": intro,
        "sections": section_entries,
        "outro": outro,
        "total_duration_frames": total_frames,
        "total_duration_seconds": total_frames / FPS,
        "total_duration_samples": frames_to_samples(total_frames),
        "render_frame_range": f"0-{max(1, total_frames - 1)}",
        "chapters": [],
    }
    timeline["chapters"] = timeline_chapters(timeline)
    return validate_timeline(timeline)


def validate_timeline(timeline: Any) -> dict[str, Any]:
    required_top = {
        "schema_version",
        "timeline_version",
        "fps",
        "sample_rate_hz",
        "samples_per_frame",
        "rounding_rule",
        "end_frame_convention",
        "timing_mode",
        "prepared_tts_sha256",
        "speech_provenance_sha256",
        "intro",
        "sections",
        "outro",
        "total_duration_frames",
        "total_duration_seconds",
        "total_duration_samples",
        "render_frame_range",
        "chapters",
    }
    if (
        not isinstance(timeline, dict)
        or set(timeline) != required_top
        or type(timeline.get("schema_version")) is not int
        or timeline["schema_version"] != TIMELINE_SCHEMA_VERSION
        or timeline["timeline_version"] != TIMELINE_VERSION
        or timeline["fps"] != FPS
        or timeline["sample_rate_hz"] != SAMPLE_RATE_HZ
        or timeline["samples_per_frame"] != SAMPLES_PER_FRAME
        or timeline["rounding_rule"] != ROUNDING_RULE
        or timeline["end_frame_convention"] != END_FRAME_CONVENTION
        or timeline["timing_mode"] not in {"estimated", "word_aligned", "mixed"}
    ):
        raise TimelineContractError("invalid_timeline_schema")

    intro = timeline["intro"]
    expected_intro_frames = _frame_from_seconds(INTRO_SECONDS)
    if (
        not isinstance(intro, dict)
        or intro.get("start_frame") != 0
        or intro.get("end_frame") != expected_intro_frames
        or intro.get("duration_frames") != expected_intro_frames
        or intro.get("start_sample") != 0
        or intro.get("end_sample") != frames_to_samples(expected_intro_frames)
    ):
        raise TimelineContractError("invalid_timeline_intro")

    sections = timeline["sections"]
    if not isinstance(sections, list) or not sections:
        raise TimelineContractError("empty_timeline_sections")

    cursor = expected_intro_frames
    for idx, entry in enumerate(sections):
        if not isinstance(entry, dict) or entry.get("section_index") != idx:
            raise TimelineContractError("invalid_timeline_section")
        start_f = entry.get("start_frame")
        audio_start_f = entry.get("audio_start_frame")
        audio_end_f = entry.get("audio_end_frame")
        end_f = entry.get("end_frame")
        content_f = entry.get("content_frames")
        if (
            any(type(v) is not int for v in (start_f, audio_start_f, audio_end_f, end_f, content_f))
            or start_f != cursor
            or audio_start_f != start_f + SECTION_AUDIO_LEAD_IN_FRAMES
            or content_f != _frame_from_seconds(entry.get("duration_seconds", 0))
            or audio_end_f != audio_start_f + content_f
            or end_f != audio_end_f + SECTION_VISUAL_TAIL_FRAMES
            or entry.get("duration_frames") != end_f - start_f
            or entry.get("start_sample") != frames_to_samples(start_f)
            or entry.get("audio_start_sample") != frames_to_samples(audio_start_f)
            or entry.get("end_sample") != frames_to_samples(end_f)
        ):
            raise TimelineContractError("invalid_timeline_section_frames")
        validate_timing_transform(entry.get("timing_transform"))
        words = entry.get("words")
        if not isinstance(words, list) or not words:
            raise TimelineContractError("invalid_timeline_words")
        prev_rel_end = 0.0
        audio_start_sec = audio_start_f / FPS
        for w_idx, word in enumerate(words):
            if not isinstance(word, dict) or word.get("index") != w_idx:
                raise TimelineContractError("invalid_timeline_words")
            rel_s = _finite_nonnegative(word.get("start_seconds"), code="invalid_timeline_words")
            rel_e = _finite_positive(word.get("end_seconds"), code="invalid_timeline_words")
            tl_s = _finite_nonnegative(word.get("timeline_start_seconds"), code="invalid_timeline_words")
            tl_e = _finite_positive(word.get("timeline_end_seconds"), code="invalid_timeline_words")
            if (
                rel_e <= rel_s
                or rel_s < prev_rel_end - 1e-6
                or abs(tl_s - round(audio_start_sec + rel_s, 6)) > 1e-6
                or abs(tl_e - round(audio_start_sec + rel_e, 6)) > 1e-6
            ):
                raise TimelineContractError("invalid_timeline_word_timing")
            prev_rel_end = rel_e

        anchors = entry.get("beat_anchors")
        if (
            not isinstance(anchors, list)
            or not anchors
            or anchors[0].get("start_frame") != start_f
            or anchors[-1].get("end_frame") != end_f
        ):
            raise TimelineContractError("invalid_timeline_beat_anchors")
        b_cursor = start_f
        for anchor in anchors:
            if (
                not isinstance(anchor, dict)
                or type(anchor.get("start_frame")) is not int
                or type(anchor.get("end_frame")) is not int
                or anchor["start_frame"] != b_cursor
                or anchor["end_frame"] <= anchor["start_frame"]
                or not (0 <= anchor.get("word_start_index", -1) <= anchor.get("word_end_index", -1) < len(words))
            ):
                raise TimelineContractError("invalid_timeline_beat_anchors")
            b_cursor = anchor["end_frame"]
        if b_cursor != end_f:
            raise TimelineContractError("invalid_timeline_beat_anchors")
        cursor = end_f

    outro = timeline["outro"]
    expected_outro_frames = _frame_from_seconds(OUTRO_SECONDS)
    expected_total_frames = cursor + expected_outro_frames
    if (
        not isinstance(outro, dict)
        or outro.get("start_frame") != cursor
        or outro.get("end_frame") != expected_total_frames
        or outro.get("duration_frames") != expected_outro_frames
        or timeline.get("total_duration_frames") != expected_total_frames
        or abs(timeline.get("total_duration_seconds", 0.0) - (expected_total_frames / FPS)) > 1e-9
        or timeline.get("total_duration_samples") != frames_to_samples(expected_total_frames)
        or timeline.get("render_frame_range") != f"0-{max(1, expected_total_frames - 1)}"
        or timeline.get("chapters") != timeline_chapters(timeline)
    ):
        raise TimelineContractError("invalid_timeline_totals")
    return timeline
