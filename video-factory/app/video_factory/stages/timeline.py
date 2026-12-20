"""Authoritative composition timeline, high-resolution word timing, and measured audio transforms.

Stdlib-only module. Frame boundaries use exclusive end_frame values and one
rounding rule (`math.floor(seconds * FPS + 0.5)`). Word and caption timings
retain high-resolution floating-point seconds relative to section audio start
and timeline start without frame-quantization loss. Trim/speed transforms are
never inferred from an FFmpeg filter string.
"""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
from pathlib import Path
import re
import textwrap
import time
from typing import Any, Optional

from .speech_cues import narration_cues, refine_estimates
from ..providers.tts import (
    COMMAND_PRONUNCIATIONS,
    PREPARATION_VERSION,
    SpeechContractError,
    build_aligned_subtitle_cues,
    file_artifact,
    inspect_speech_receipt,
    prepare_spoken_section,
    prepare_tts_text,
    text_sha256,
    validate_normalized_alignment,
    validate_prepared_spoken_section,
)
from ..state import atomic_write_json, read_json, utc_now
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
CHECKPOINT_SCHEMA_VERSION = 1
CHECKPOINT_CONTRACT_VERSION = "checkpoint-v1"
TELEMETRY_SCHEMA_VERSION = 1
PRICING_VERSION = "pricing-catalog-v1"
ROUNDING_RULE = "half_up_frame_floor_plus_0_5"
END_FRAME_CONVENTION = "exclusive"
SAMPLE_RATE_HZ = 48000
SAMPLES_PER_FRAME = SAMPLE_RATE_HZ // FPS

SYNTHETIC_AUDIO_FIXTURE_PREFIXES = (
    b"raw-provider-mp3-bytes",
    b"normalized-loudnorm-mp3-bytes",
    b"raw-openai-bytes",
    b"fixture-only",
    b"fixture-cache",
    b"fixture cache",
    b"synthetic-aligned-mp3",
    b"raw-0",
    b"raw-1",
    b"audio-",
)

SYNTHETIC_MEDIA_FIXTURE_PREFIXES = (
    b"fixture",
    b"render-stub-only",
)

STAGE_DOWNSTREAM_ARTIFACTS = {
    "script": (
        "prepared_tts.json",
        "beats.json",
        "final_text_checks.json",
        "semantic_input.json",
        "semantic_review.json",
        "speech_provenance.json",
        "local_alignment.json",
        "timeline.json",
        "diagram_assets.json",
        "props.json",
        "seo.json",
        "subtitles.srt",
        "subtitles.json",
        "output.mp4",
        "output_compressed.mp4",
        "output_with_music.mp4",
        "output_youtube.mp4",
        "thumbnail.png",
        "media_verification.json",
        "av_review.json",
        "quality.json",
        "ocr_diagnostics.json",
        "mix_diagnostics.json",
        "normalization.json",
        "normalization_deliverables.json",
        "sound_mix.json",
        "attachments.json",
        "review.json",
        "media_qc.json",
        "upload_qc.json",
    ),
    "audio": (
        "speech_provenance.json",
        "local_alignment.json",
        "timeline.json",
        "props.json",
        "seo.json",
        "final_text_checks.json",
        "semantic_input.json",
        "semantic_review.json",
        "subtitles.srt",
        "subtitles.json",
        "output.mp4",
        "output_compressed.mp4",
        "output_with_music.mp4",
        "output_youtube.mp4",
        "thumbnail.png",
        "media_verification.json",
        "av_review.json",
        "quality.json",
        "ocr_diagnostics.json",
        "mix_diagnostics.json",
        "normalization.json",
        "normalization_deliverables.json",
        "sound_mix.json",
        "attachments.json",
        "review.json",
        "media_qc.json",
        "upload_qc.json",
    ),
    "alignment": (
        "local_alignment.json",
        "timeline.json",
        "props.json",
        "seo.json",
        "subtitles.srt",
        "subtitles.json",
        "output.mp4",
        "output_compressed.mp4",
        "output_with_music.mp4",
        "output_youtube.mp4",
        "thumbnail.png",
        "media_verification.json",
        "av_review.json",
        "quality.json",
        "ocr_diagnostics.json",
        "mix_diagnostics.json",
        "normalization.json",
        "normalization_deliverables.json",
        "sound_mix.json",
        "attachments.json",
        "review.json",
        "media_qc.json",
        "upload_qc.json",
    ),
    "beats": (
        "props.json",
        "output.mp4",
        "output_compressed.mp4",
        "output_with_music.mp4",
        "output_youtube.mp4",
        "thumbnail.png",
        "media_verification.json",
        "av_review.json",
        "quality.json",
        "ocr_diagnostics.json",
        "mix_diagnostics.json",
        "normalization.json",
        "normalization_deliverables.json",
        "sound_mix.json",
        "attachments.json",
        "review.json",
        "media_qc.json",
        "upload_qc.json",
    ),
    "theme": (
        "props.json",
        "output.mp4",
        "output_compressed.mp4",
        "output_with_music.mp4",
        "output_youtube.mp4",
        "thumbnail.png",
        "media_verification.json",
        "av_review.json",
        "quality.json",
        "ocr_diagnostics.json",
        "mix_diagnostics.json",
        "normalization.json",
        "normalization_deliverables.json",
        "sound_mix.json",
        "attachments.json",
        "review.json",
        "media_qc.json",
        "upload_qc.json",
    ),
    "renderer": (
        "output.mp4",
        "output_compressed.mp4",
        "output_with_music.mp4",
        "output_youtube.mp4",
        "thumbnail.png",
        "media_verification.json",
        "av_review.json",
        "quality.json",
        "ocr_diagnostics.json",
        "mix_diagnostics.json",
        "normalization.json",
        "normalization_deliverables.json",
        "sound_mix.json",
        "attachments.json",
        "review.json",
        "media_qc.json",
        "upload_qc.json",
    ),
}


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
    *,
    planned_beats: Optional[list[dict[str, Any]]] = None,
) -> list[dict[str, Any]]:
    """Build deterministic beat anchors covering [start_frame, end_frame) in 3-8s windows."""
    total_frames = end_frame - start_frame
    if total_frames <= 0 or not words:
        raise TimelineContractError("invalid_section_beat_bounds")
    word_count = len(words)

    if isinstance(planned_beats, list) and planned_beats:
        beat_count = len(planned_beats)
        anchors = []
        cursor = start_frame
        for b_idx, beat in enumerate(planned_beats):
            if not isinstance(beat, dict):
                raise TimelineContractError("invalid_timeline_beat_anchors")
            w_start = beat.get("word_start_index")
            w_end = beat.get("word_end_index")
            if type(w_start) is not int or type(w_end) is not int or not (0 <= w_start <= w_end < word_count):
                raise TimelineContractError("invalid_timeline_beat_anchors")
            b_start = cursor
            if b_idx == beat_count - 1:
                b_end = end_frame
            else:
                remaining_beats = beat_count - b_idx - 1
                max_end = max(b_start + 1, end_frame - remaining_beats)
                # Hold the current visual through the pause before the next phrase.
                onset = words[w_end + 1]["timeline_start_seconds"] if w_end + 1 < word_count else words[w_end]["timeline_end_seconds"]
                candidate_end = _frame_from_seconds(onset)
                if candidate_end <= b_start:
                    candidate_end = start_frame + (total_frames * (b_idx + 1)) // beat_count
                b_end = max(b_start + 1, min(max_end, candidate_end))
            cursor = b_end
            anchor: dict[str, Any] = {
                "anchor_id": str(beat.get("beat_id") or f"{section_id}_beat_{b_idx}"),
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
            }
            for extra_key in ("beat_type", "scene", "visual_intent", "word_ids", "claim_ids", "focal_target", "camera_motion", "requires_review_hold", "hold_reason"):
                if extra_key in beat:
                    anchor[extra_key] = deepcopy(beat[extra_key])
            if "scene" not in anchor and "beat_type" in anchor:
                anchor["scene"] = anchor["beat_type"]
            anchors.append(anchor)
        return anchors

    target_beat_frames = 150  # 5.0s target beat window (within 3-8s range)
    beat_count = max(1, total_frames // target_beat_frames)
    if beat_count > 1 and total_frames / beat_count < 90:
        beat_count = max(1, total_frames // 90)
    anchors = []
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


_EDITORIAL_MARKUP_RE = re.compile(r"==([^\n=]{1,80})==|\*([^\n*]{1,80})\*")


def strip_editorial_markup(text: Any) -> str:
    """Strip balanced `==phrase==` and `*phrase*` editorial headline markers to plain text."""
    raw = str(text or "")
    if "==" not in raw and "*" not in raw:
        return raw

    def _replace(match: re.Match[str]) -> str:
        inner = match.group(1) if match.group(1) is not None else match.group(2)
        return inner if inner and inner.strip() else match.group(0)

    return _EDITORIAL_MARKUP_RE.sub(_replace, raw)


def timeline_chapters(timeline_or_timing: dict[str, Any]) -> list[str]:
    """Compute YouTube chapters from authoritative section start frames and total_duration_frames."""
    sections = timeline_or_timing.get("sections", []) if isinstance(timeline_or_timing, dict) else []
    total_frames = int(timeline_or_timing.get("total_duration_frames", 0)) if isinstance(timeline_or_timing, dict) else 0
    chapters: list[tuple[int, str]] = []
    for index, entry in enumerate(sections):
        section = entry.get("section", entry) if isinstance(entry, dict) else {}
        start_frame = int(entry.get("start_frame", 0)) if isinstance(entry, dict) else 0
        seconds = 0 if index == 0 else start_frame // FPS
        title = strip_editorial_markup(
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


def _balance_two_line_chunk(chunk: str, width: int = 42) -> str:
    """Rebalance 2-line cues so line 2 is never a lonely single-word orphan."""
    lines = chunk.splitlines()
    if len(lines) != 2:
        return chunk
    w1 = lines[0].split()
    w2 = lines[1].split()
    if len(w2) != 1 or len(w1) < 3:
        return chunk
    best_split: tuple[str, str] | None = None
    best_diff = 10**9
    for k in range(1, len(w1) - 1):
        cand1 = " ".join(w1[:-k])
        cand2 = " ".join([*w1[-k:], *w2])
        if len(cand1) <= width and len(cand2) <= width:
            diff = abs(len(cand1) - len(cand2))
            if diff < best_diff:
                best_diff = diff
                best_split = (cand1, cand2)
    return f"{best_split[0]}\n{best_split[1]}" if best_split else chunk


def _subtitle_chunks(text: str, duration: float) -> list[str]:
    text = " ".join(text.split())
    if not text:
        return []
    max_cue_chars = max(24, min(84, int(len(text) * 5.0 / max(float(duration), 0.5))))
    lines = textwrap.wrap(text, width=42, break_on_hyphens=False)
    chunks: list[str] = []
    idx = 0
    while idx < len(lines):
        if idx + 1 < len(lines) and (len(lines[idx]) + 1 + len(lines[idx + 1])) <= max_cue_chars:
            chunks.append(f"{lines[idx]}\n{lines[idx + 1]}")
            idx += 2
        else:
            chunks.append(lines[idx])
            idx += 1

    # Rebalance any trailing 1-word orphan cue so it never flashes briefly by itself.
    if len(chunks) >= 2 and len(chunks[-1].split()) == 1:
        orphan = chunks[-1].strip()
        prev = chunks[-2]
        if "\n" not in prev and (len(prev) + 1 + len(orphan)) <= max_cue_chars:
            chunks[-2] = f"{prev}\n{orphan}"
            chunks.pop()
        else:
            split_prev = prev.rsplit(None, 1)
            if len(split_prev) == 2 and len(split_prev[0].strip()) > 0:
                new_prev = split_prev[0].rstrip()
                moved_word = split_prev[1]
                joined = f"{moved_word} {orphan}"
                new_last = joined if len(joined) <= 42 else f"{moved_word}\n{orphan}"
                if (
                    len(new_prev.splitlines()) <= 2
                    and all(len(ln) <= 42 for ln in new_prev.splitlines())
                    and len(new_last.splitlines()) <= 2
                    and all(len(ln) <= 42 for ln in new_last.splitlines())
                ):
                    chunks[-2] = new_prev
                    chunks[-1] = new_last
    return [_balance_two_line_chunk(c, width=42) for c in chunks]


def timeline_subtitles(
    timeline: dict[str, Any],
    *,
    max_chars_per_second: Optional[float] = None,
) -> tuple[str, dict[str, Any]]:
    """Generate SRT text and subtitles.json payload from an authoritative timeline."""
    validate_timeline(timeline)
    # Saved timelines without this field must reproduce their original sidecars.
    reflow = "subtitle_max_chars_per_second" in timeline or max_chars_per_second is not None
    if max_chars_per_second is None:
        max_chars_per_second = timeline.get("subtitle_max_chars_per_second", 21.0)
    max_chars_per_second = _finite_positive(max_chars_per_second, "invalid_subtitle_rate")
    srt_lines: list[str] = []
    cues: list[dict[str, Any]] = []
    timing_modes: list[str] = []

    def finish_section(first_cue, limit):
        for i in range(first_cue, len(cues)):
            cue = cues[i]
            start = cue["start_seconds"]
            if reflow:
                # Use the pause only as needed. Keep both SRT millisecond rounding
                # and the full precision embedded cues within the reading limit.
                until = cues[i+1]["start_seconds"] if i+1 < len(cues) else limit
                needed = max(1.0, len(cue["text"]) / max_chars_per_second + .001)
                hold = min(until, start + min(6.0, needed))
                cue["end_seconds"] = max(cue["end_seconds"], hold)
                cue["chars_per_second"] = len(cue["text"]) / (cue["end_seconds"] - start)
            srt_lines.extend([
                str(i + 1),
                f"{format_srt_timestamp(start)} --> {format_srt_timestamp(cue['end_seconds'])}",
                cue["text"],
                "",
            ])

    for entry in timeline["sections"]:
        first_cue = len(cues)
        start = entry["audio_start_frame"] / FPS
        duration = min(entry["audio_duration_seconds"], entry["end_frame"] / FPS - start)
        if entry["timing_mode"] == "word_aligned" and entry.get("normalized_alignment") is not None:
            section_cues = build_aligned_subtitle_cues(
                entry["normalized_alignment"],
                audio_start_seconds=start,
                max_chars_per_second=max_chars_per_second if reflow else None,
            )
            timing_modes.append("word_aligned")
            word_starts = {w["word_id"]: w["timeline_start_seconds"] for w in entry["words"]}
            for cue in section_cues:
                cues.append({**cue, "timing": "word_aligned",
                             "word_starts": [word_starts[key] for key in cue["word_ids"]]})
            finish_section(first_cue, entry["end_frame"] / FPS)
            continue

        timing_modes.append("estimated")
        spoken_text = entry["spoken_text"]
        words = entry["words"]
        # Do not show the next sentence during a measured pause.
        chunks = []
        first = 0
        for i in range(1, len(words) + 1):
            if i == len(words) or words[i]["start_seconds"] - words[i-1]["end_seconds"] >= 0.14:
                phrase = " ".join(w["text"] for w in words[first:i])
                chunks.extend(_subtitle_chunks(phrase, words[i-1]["end_seconds"] - words[first]["start_seconds"]))
                first = i
        # Wrapping very long tokens can split a word. Keep the previous estimate in that case.
        exact_tokens = " ".join(chunks).split() == spoken_text.split()
        token_index = 0
        weights = [len(chunk.replace("\n", " ")) for chunk in chunks]
        total_weight = sum(weights)
        cursor = 0
        for chunk, weight in zip(chunks, weights):
            cue_start = start + duration * cursor / total_weight
            cursor += weight
            cue_end = min(start + duration * cursor / total_weight, cue_start + 6)
            starts = []
            if exact_tokens:
                stop = token_index + len(chunk.split())
                span = words[token_index:stop]
                token_index = stop
                cue_start = span[0]["timeline_start_seconds"]
                cue_end = min(span[-1]["timeline_end_seconds"], cue_start + 6)
                if span[-1]["timeline_start_seconds"] < cue_end:
                    starts = [w["timeline_start_seconds"] for w in span]
            cps = weight / (cue_end - cue_start)
            cues.append({
                "text": chunk,
                "timing": "estimated",
                **({"word_starts": starts} if starts else {}),
                "start_seconds": cue_start,
                "end_seconds": cue_end,
                "chars_per_second": cps,
            })
        finish_section(first_cue, start + duration)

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
    beat_sheet: Optional[dict[str, Any]] = None,
    stinger_duration_seconds: Optional[float] = None,
    cold_open: bool = False,
    compact_outro: bool = False,
    subtitle_max_chars_per_second: float = 21.0,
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

    if beat_sheet is not None:
        from .beats import BeatContractError, validate_beat_sheet
        try:
            validate_beat_sheet(beat_sheet, prepared_tts=prepared_tts)
        except BeatContractError as exc:
            raise TimelineContractError(str(exc)) from None
        if stinger_duration_seconds is None and isinstance(beat_sheet.get("stinger"), dict):
            stinger_duration_seconds = beat_sheet["stinger"].get("duration_seconds")

    stinger_frames = 0
    if stinger_duration_seconds is not None:
        if (
            isinstance(stinger_duration_seconds, bool)
            or not isinstance(stinger_duration_seconds, (int, float))
            or not math.isfinite(stinger_duration_seconds)
            or stinger_duration_seconds < 0.0
            or stinger_duration_seconds > 1.0
        ):
            raise TimelineContractError("invalid_timeline_stinger")
        stinger_frames = _frame_from_seconds(float(stinger_duration_seconds)) if stinger_duration_seconds > 0 else 0

    intro_frames = 0 if cold_open else _frame_from_seconds(INTRO_SECONDS)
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
    stinger_record: Optional[dict[str, Any]] = None
    if not cold_open and stinger_frames > 0:
        stinger_record = {
            "start_frame": cursor,
            "end_frame": cursor + stinger_frames,
            "duration_frames": stinger_frames,
            "start_seconds": frames_to_seconds(cursor),
            "end_seconds": frames_to_seconds(cursor + stinger_frames),
            "start_sample": frames_to_samples(cursor),
            "end_sample": frames_to_samples(cursor + stinger_frames),
            "placement": "after_intro",
        }
        cursor += stinger_frames

    section_entries: list[dict[str, Any]] = []
    timing_modes: list[str] = []
    beat_sections = beat_sheet.get("sections", []) if isinstance(beat_sheet, dict) and isinstance(beat_sheet.get("sections"), list) else []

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
            refine_estimates(words, section.get("speech_pauses") or [], audio_duration_sec, audio_start_sec)
            timing_mode = "estimated"

        timing_modes.append(timing_mode)
        audio_start_sample = frames_to_samples(audio_start_frame)
        audio_end_sample = audio_start_sample + seconds_to_samples(audio_duration_sec)
        audio_path = section.get("audio_path")

        planned_sec_beats = None
        if idx < len(beat_sections) and isinstance(beat_sections[idx], dict):
            planned_sec_beats = beat_sections[idx].get("beats")
        elif isinstance(section.get("beats"), list):
            planned_sec_beats = section.get("beats")

        beat_anchors = _build_section_beat_anchors(
            section_id,
            start_frame,
            end_frame,
            words,
            planned_beats=planned_sec_beats,
        )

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
            "narration_cues": narration_cues(section, words, visible[idx - 1] if idx else None),
        })

        if cold_open and idx == 0 and stinger_frames > 0:
            stinger_record = {
                "start_frame": cursor,
                "end_frame": cursor + stinger_frames,
                "duration_frames": stinger_frames,
                "start_seconds": frames_to_seconds(cursor),
                "end_seconds": frames_to_seconds(cursor + stinger_frames),
                "start_sample": frames_to_samples(cursor),
                "end_sample": frames_to_samples(cursor + stinger_frames),
                "placement": "after_cold_open",
            }
            cursor += stinger_frames

    outro_frames = FPS if compact_outro else _frame_from_seconds(OUTRO_SECONDS)
    outro_start = cursor
    total_frames = outro_start + outro_frames
    outro = {
        **({"compact": True} if compact_outro else {}),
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
    timeline: dict[str, Any] = {
        "schema_version": TIMELINE_SCHEMA_VERSION,
        "timeline_version": TIMELINE_VERSION,
        "fps": FPS,
        "sample_rate_hz": SAMPLE_RATE_HZ,
        "samples_per_frame": SAMPLES_PER_FRAME,
        "rounding_rule": ROUNDING_RULE,
        "end_frame_convention": END_FRAME_CONVENTION,
        "timing_mode": overall_timing_mode,
        "subtitle_max_chars_per_second": subtitle_max_chars_per_second,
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
    if stinger_record is not None or stinger_duration_seconds is not None or cold_open:
        timeline["stinger"] = stinger_record or {
            "start_frame": intro_frames,
            "end_frame": intro_frames,
            "duration_frames": 0,
            "start_seconds": frames_to_seconds(intro_frames),
            "end_seconds": frames_to_seconds(intro_frames),
            "start_sample": frames_to_samples(intro_frames),
            "end_sample": frames_to_samples(intro_frames),
            "placement": "none",
        }
    if beat_sheet is not None:
        timeline["beats_sha256"] = _canonical_sha256(beat_sheet)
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
    optional_top = {"stinger", "beats_sha256", "subtitle_max_chars_per_second"}
    if (
        not isinstance(timeline, dict)
        or not required_top.issubset(set(timeline))
        or not set(timeline).issubset(required_top | optional_top)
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

    if "subtitle_max_chars_per_second" in timeline:
        _finite_positive(timeline["subtitle_max_chars_per_second"], "invalid_subtitle_rate")
    stinger = timeline.get("stinger")
    has_cold_open_or_stinger = stinger is not None
    intro = timeline["intro"]
    expected_intro_frames = _frame_from_seconds(INTRO_SECONDS)
    if not isinstance(intro, dict):
        raise TimelineContractError("invalid_timeline_intro")
    intro_dur = intro.get("duration_frames")
    if (
        type(intro_dur) is not int
        or (not has_cold_open_or_stinger and intro_dur != expected_intro_frames)
        or (has_cold_open_or_stinger and intro_dur not in {0, expected_intro_frames})
        or intro.get("start_frame") != 0
        or intro.get("end_frame") != intro_dur
        or intro.get("start_sample") != 0
        or intro.get("end_sample") != frames_to_samples(intro_dur)
    ):
        raise TimelineContractError("invalid_timeline_intro")

    stinger_dur_frames = 0
    stinger_placement = "none"
    if stinger is not None:
        if not isinstance(stinger, dict):
            raise TimelineContractError("invalid_timeline_stinger")
        s_start = stinger.get("start_frame")
        s_end = stinger.get("end_frame")
        s_dur = stinger.get("duration_frames")
        stinger_placement = str(stinger.get("placement", "none"))
        if (
            any(type(v) is not int for v in (s_start, s_end, s_dur))
            or s_dur < 0
            or s_dur > FPS  # <= 1.0 second (30 frames at 30 fps)
            or s_end - s_start != s_dur
            or stinger_placement not in {"none", "after_intro", "after_cold_open"}
            or stinger.get("start_sample") != frames_to_samples(s_start)
            or stinger.get("end_sample") != frames_to_samples(s_end)
        ):
            raise TimelineContractError("invalid_timeline_stinger")
        stinger_dur_frames = s_dur

    sections = timeline["sections"]
    if not isinstance(sections, list) or not sections:
        raise TimelineContractError("empty_timeline_sections")

    cursor = intro_dur
    if stinger is not None and stinger_placement == "after_intro":
        if stinger.get("start_frame") != cursor:
            raise TimelineContractError("invalid_timeline_stinger")
        cursor += stinger_dur_frames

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

        cues = entry.get("narration_cues", [])
        if not isinstance(cues, list) or len(cues) > 6:
            raise TimelineContractError("invalid_narration_cues")
        for cue_index, cue in enumerate(cues):
            if (not isinstance(cue, dict) or cue.get("field") not in ("focus_index", "key_point_index", "node_index")
                    or cue["field"] != cues[0]["field"] or type(cue.get("index")) is not int or cue["index"] != cue_index
                    or type(cue.get("frame")) is not int or type(cue.get("word_index")) is not int
                    or not 0 <= cue["word_index"] < len(words) or not audio_start_f <= cue["frame"] < end_f
                    or cue["frame"] != boundary_seconds_to_frame(words[cue["word_index"]]["timeline_start_seconds"])
                    or (cue_index and cue["frame"] <= cues[cue_index - 1]["frame"])):
                raise TimelineContractError("invalid_narration_cues")
            action = cue.get("action")
            if action is not None:
                stop = cues[cue_index + 1].get("frame") if cue_index + 1 < len(cues) and isinstance(cues[cue_index + 1], dict) else end_f
                if (not isinstance(action, dict) or action.get("kind") not in (
                        "focus", "introduce", "revisit", "send", "store", "inspect", "request", "transfer", "reduce")
                        or type(action.get("word_index")) is not int or type(stop) is not int
                        or not cue["word_index"] <= action["word_index"] < len(words)
                        or type(action.get("frame")) is not int or not cue["frame"] <= action["frame"] < stop
                        or action["frame"] != boundary_seconds_to_frame(words[action["word_index"]]["timeline_start_seconds"])):
                    raise TimelineContractError("invalid_visual_action")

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
        if idx == 0 and stinger is not None and stinger_placement == "after_cold_open":
            if stinger.get("start_frame") != cursor:
                raise TimelineContractError("invalid_timeline_stinger")
            cursor += stinger_dur_frames

    outro = timeline["outro"]
    if not isinstance(outro, dict) or ("compact" in outro and outro["compact"] is not True):
        raise TimelineContractError("invalid_timeline_outro")
    expected_outro_frames = FPS if outro.get("compact") else _frame_from_seconds(OUTRO_SECONDS)
    expected_total_frames = cursor + expected_outro_frames
    if (
        outro.get("start_frame") != cursor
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


def _is_synthetic_audio_bytes(path: Path) -> bool:
    try:
        header = path.read_bytes()[:64]
    except OSError:
        return False
    return header.startswith(SYNTHETIC_AUDIO_FIXTURE_PREFIXES)


def _is_synthetic_media_bytes(path: Path) -> bool:
    try:
        header = path.read_bytes()[:64]
    except OSError:
        return False
    return header.startswith(SYNTHETIC_MEDIA_FIXTURE_PREFIXES)


def probe_and_decode_audio(
    audio_path: Path,
    *,
    run_subprocess_fn,
    ffprobe_timeout: int = 120,
    ffmpeg_timeout: int = 3600,
    allow_synthetic_fixture: bool = False,
) -> dict[str, Any]:
    """Verify audio stream metadata via ffprobe and perform a full FFmpeg decode pass."""
    audio_path = Path(audio_path)
    try:
        artifact = file_artifact(audio_path)
    except SpeechContractError as exc:
        return {
            "status": "fail",
            "ffprobe_verified": False,
            "full_decode": False,
            "codec_name": None,
            "sample_rate": None,
            "channels": None,
            "duration_seconds": None,
            "reason": str(exc),
        }

    if allow_synthetic_fixture and _is_synthetic_audio_bytes(audio_path):
        return {
            "status": "not_run",
            "ffprobe_verified": False,
            "full_decode": False,
            "codec_name": None,
            "sample_rate": None,
            "channels": None,
            "duration_seconds": None,
            "sha256": artifact["sha256"],
            "size_bytes": artifact["size_bytes"],
            "reason": "synthetic_fixture_audio",
        }

    probe_cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=index,codec_type,codec_name,sample_rate,channels,duration",
        "-of",
        "json",
        str(audio_path),
    ]
    probe_res = run_subprocess_fn(probe_cmd, ffprobe_timeout)
    if probe_res.returncode != 0:
        return {
            "status": "fail",
            "ffprobe_verified": False,
            "full_decode": False,
            "codec_name": None,
            "sample_rate": None,
            "channels": None,
            "duration_seconds": None,
            "reason": "ffprobe_failed",
        }

    try:
        probe_data = json.loads(probe_res.stdout or "{}")
        streams = probe_data.get("streams", [])
        audio_stream = next(
            (s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"),
            None,
        )
        if audio_stream is None:
            raise ValueError("missing_audio_stream")
        sample_rate = int(audio_stream.get("sample_rate") or 0)
        channels = int(audio_stream.get("channels") or 0)
        raw_dur = audio_stream.get("duration") or (probe_data.get("format") or {}).get("duration")
        duration_seconds = float(raw_dur)
        if sample_rate <= 0 or channels <= 0 or not math.isfinite(duration_seconds) or duration_seconds <= 0:
            raise ValueError("invalid_audio_stream_properties")
    except Exception:
        return {
            "status": "fail",
            "ffprobe_verified": False,
            "full_decode": False,
            "codec_name": None,
            "sample_rate": None,
            "channels": None,
            "duration_seconds": None,
            "reason": "invalid_audio_stream_or_duration",
        }

    decode_cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-i",
        str(audio_path),
        "-map",
        "0:a:0",
        "-f",
        "null",
        "-",
    ]
    decode_res = run_subprocess_fn(decode_cmd, ffmpeg_timeout)
    if decode_res.returncode != 0 or (decode_res.stderr or "").strip():
        return {
            "status": "fail",
            "ffprobe_verified": True,
            "full_decode": False,
            "codec_name": str(audio_stream.get("codec_name") or ""),
            "sample_rate": sample_rate,
            "channels": channels,
            "duration_seconds": round(duration_seconds, 6),
            "reason": "ffmpeg_audio_decode_failed",
        }

    return {
        "status": "pass",
        "ffprobe_verified": True,
        "full_decode": True,
        "codec_name": str(audio_stream.get("codec_name") or ""),
        "sample_rate": sample_rate,
        "channels": channels,
        "duration_seconds": round(duration_seconds, 6),
        "sha256": artifact["sha256"],
        "size_bytes": artifact["size_bytes"],
        "reason": "verified",
    }


def validate_cached_audio_section(
    job_dir: Path,
    section_index: int,
    prepared_section: dict[str, Any],
    *,
    expected_speed: float,
    processing_filter: str,
    run_subprocess_fn,
    locked_identity: Optional[tuple[str, Optional[str], str]] = None,
    expected_provider_identity: Optional[tuple[str, Optional[str], str]] = None,
    ffprobe_timeout: int = 120,
    ffmpeg_timeout: int = 3600,
    allow_synthetic_fixture: bool = False,
) -> dict[str, Any]:
    """Validate a cached section's receipt, input hashes, provider settings, stream/duration, and decode pass."""
    root = Path(job_dir)
    try:
        prepared = validate_prepared_spoken_section(deepcopy(prepared_section))
    except SpeechContractError as exc:
        return {"valid": False, "reason": str(exc), "section_index": section_index}

    inspected = inspect_speech_receipt(
        root,
        section_index,
        prepared["text"],
        processing_filter,
        expected_speed=expected_speed,
        expected_identity=expected_provider_identity,
    )
    if inspected["provenance_status"] != "byte_bound":
        return {
            "valid": False,
            "reason": inspected["provenance_status"],
            "section_index": section_index,
            "section_id": prepared["id"],
            "provenance": inspected,
        }

    identity = (inspected["provider"], inspected["model"], inspected["voice"])
    if locked_identity is not None and identity != tuple(locked_identity):
        return {
            "valid": False,
            "reason": "locked_voice_policy_mismatch",
            "section_index": section_index,
            "section_id": prepared["id"],
            "provenance": inspected,
        }

    norm_alignment = inspected.get("normalized_alignment")
    if norm_alignment is not None:
        try:
            validate_normalized_alignment(norm_alignment, prepared, section_id=prepared["id"])
        except SpeechContractError as exc:
            return {
                "valid": False,
                "reason": str(exc),
                "section_index": section_index,
                "section_id": prepared["id"],
                "provenance": inspected,
            }

    raw_path = root / "audio" / "raw" / f"section_{section_index}.mp3"
    processed_path = root / "audio" / f"section_{section_index}.mp3"

    raw_decode = probe_and_decode_audio(
        raw_path,
        run_subprocess_fn=run_subprocess_fn,
        ffprobe_timeout=ffprobe_timeout,
        ffmpeg_timeout=ffmpeg_timeout,
        allow_synthetic_fixture=allow_synthetic_fixture,
    )
    processed_decode = probe_and_decode_audio(
        processed_path,
        run_subprocess_fn=run_subprocess_fn,
        ffprobe_timeout=ffprobe_timeout,
        ffmpeg_timeout=ffmpeg_timeout,
        allow_synthetic_fixture=allow_synthetic_fixture,
    )
    if raw_decode["status"] == "fail" or processed_decode["status"] == "fail":
        return {
            "valid": False,
            "reason": "audio_stream_or_decode_failed",
            "section_index": section_index,
            "section_id": prepared["id"],
            "provenance": inspected,
            "raw_decode": raw_decode,
            "processed_decode": processed_decode,
        }

    decode_status = "pass" if (raw_decode["status"] == "pass" and processed_decode["status"] == "pass") else "not_run"
    if decode_status == "pass" and inspected.get("decode_status") != "pass":
        receipt_path = root / "audio" / f"section_{section_index}.speech.json"
        try:
            record = read_json(receipt_path)
            if isinstance(record, dict) and isinstance(record.get("verification"), dict):
                record["verification"]["decode"] = "pass"
                if norm_alignment is not None:
                    record["verification"]["alignment"] = "pass"
                atomic_write_json(receipt_path, record)
                inspected["decode_status"] = "pass"
                inspected["receipt_sha256"] = file_artifact(receipt_path)["sha256"]
        except Exception:
            pass

    return {
        "valid": True,
        "reason": "valid_cached_section",
        "section_index": section_index,
        "section_id": prepared["id"],
        "identity": identity,
        "provider": inspected["provider"],
        "model": inspected["model"],
        "voice": inspected["voice"],
        "settings": inspected["settings"],
        "timing_capability": inspected["timing_capability"],
        "normalized_alignment": norm_alignment,
        "normalization_outcome": inspected["normalization_outcome"],
        "timing_transform": inspected.get("timing_transform"),
        "decode_status": decode_status,
        "duration_seconds": processed_decode["duration_seconds"],
        "raw_duration_seconds": raw_decode["duration_seconds"],
        "receipt_sha256": inspected["receipt_sha256"],
        "raw_audio_sha256": inspected["raw_audio_sha256"],
        "processed_audio_sha256": inspected["processed_audio_sha256"],
    }


def verify_rendered_media(
    video_path: Path,
    *,
    run_subprocess_fn,
    expected_width: Optional[int] = None,
    expected_height: Optional[int] = None,
    expected_duration_seconds: Optional[float] = None,
    duration_tolerance_seconds: float = 2.0,
    ffprobe_timeout: int = 120,
    ffmpeg_timeout: int = 3600,
    allow_synthetic_fixture: bool = False,
    artifact_reader=None,
) -> dict[str, Any]:
    """Verify rendered MP4 streams/dimensions/duration via ffprobe AND run a full FFmpeg decode check.

    Metadata-only probing (ffprobe) only inspects container headers (moov) and does
    not detect corrupted media packets in mdat. Both ffprobe stream/dimension/duration
    verification and a full FFmpeg decode pass (-xerror) must succeed.
    Callers with a shared IO budget may supply a bounded artifact reader;
    reader failures propagate without falling back to an unbounded read.
    """
    video_path = Path(video_path)
    if allow_synthetic_fixture and not video_path.exists():
        return {
            "schema_version": 1,
            "path": video_path.name,
            "sha256": None,
            "size_bytes": 0,
            "status": "stubbed_fixture",
            "ffprobe_verified": False,
            "full_decode": False,
            "video_codec": None,
            "audio_codec": None,
            "width": None,
            "height": None,
            "duration_seconds": None,
            "reason": "missing_in_stubbed_render",
        }

    try:
        artifact = file_artifact(video_path) if artifact_reader is None else artifact_reader(video_path)
    except SpeechContractError as exc:
        raise TimelineContractError(f"media_file_invalid: {exc}") from None

    if allow_synthetic_fixture and _is_synthetic_media_bytes(video_path):
        return {
            "schema_version": 1,
            "path": video_path.name,
            "sha256": artifact["sha256"],
            "size_bytes": artifact["size_bytes"],
            "status": "stubbed_fixture",
            "ffprobe_verified": False,
            "full_decode": False,
            "video_codec": None,
            "audio_codec": None,
            "width": None,
            "height": None,
            "duration_seconds": None,
            "reason": "synthetic_fixture_media",
        }

    probe_cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=index,codec_type,codec_name,width,height,sample_rate,channels,duration",
        "-of",
        "json",
        str(video_path),
    ]
    probe_res = run_subprocess_fn(probe_cmd, ffprobe_timeout)
    if probe_res.returncode != 0:
        raise TimelineContractError(
            f"media_ffprobe_failed for {video_path.name}: {(probe_res.stderr or '').strip()[:240]}"
        )

    try:
        probe_data = json.loads(probe_res.stdout or "{}")
    except Exception as exc:
        raise TimelineContractError(f"media_ffprobe_invalid_json for {video_path.name}") from exc

    streams = probe_data.get("streams") if isinstance(probe_data, dict) else []
    if not isinstance(streams, list):
        streams = []
    video_stream = next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"), None)
    if video_stream is None:
        raise TimelineContractError(f"media_missing_video_stream in {video_path.name}")
    if audio_stream is None:
        raise TimelineContractError(f"media_missing_audio_stream in {video_path.name}")

    try:
        width = int(video_stream.get("width") or 0)
        height = int(video_stream.get("height") or 0)
    except Exception as exc:
        raise TimelineContractError(f"media_invalid_dimensions in {video_path.name}") from exc
    if width <= 0 or height <= 0:
        raise TimelineContractError(f"media_invalid_dimensions in {video_path.name}: {width}x{height}")
    if expected_width is not None and width != int(expected_width):
        raise TimelineContractError(
            f"media_dimensions_mismatch in {video_path.name}: expected width {expected_width}, got {width}"
        )
    if expected_height is not None and height != int(expected_height):
        raise TimelineContractError(
            f"media_dimensions_mismatch in {video_path.name}: expected height {expected_height}, got {height}"
        )

    raw_dur = (probe_data.get("format") or {}).get("duration") or video_stream.get("duration")
    try:
        duration_seconds = float(raw_dur)
    except Exception as exc:
        raise TimelineContractError(f"media_invalid_duration in {video_path.name}") from exc
    if not math.isfinite(duration_seconds) or duration_seconds <= 0:
        raise TimelineContractError(f"media_invalid_duration in {video_path.name}: {duration_seconds}")
    if expected_duration_seconds is not None:
        expected_dur = float(expected_duration_seconds)
        if abs(duration_seconds - expected_dur) > float(duration_tolerance_seconds):
            raise TimelineContractError(
                f"media_duration_mismatch in {video_path.name}: expected {expected_dur:.3f}s, got {duration_seconds:.3f}s"
            )

    decode_cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-i",
        str(video_path),
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-f",
        "null",
        "-",
    ]
    decode_res = run_subprocess_fn(decode_cmd, ffmpeg_timeout)
    if decode_res.returncode != 0 or (decode_res.stderr or "").strip():
        raise TimelineContractError(
            f"media_full_decode_failed for {video_path.name}: {(decode_res.stderr or '').strip()[:240]}"
        )

    return {
        "schema_version": 1,
        "path": video_path.name,
        "sha256": artifact["sha256"],
        "size_bytes": artifact["size_bytes"],
        "status": "pass",
        "ffprobe_verified": True,
        "full_decode": True,
        "video_codec": str(video_stream.get("codec_name") or ""),
        "audio_codec": str(audio_stream.get("codec_name") or ""),
        "width": width,
        "height": height,
        "duration_seconds": round(duration_seconds, 6),
        "reason": "verified",
    }


def compute_theme_fingerprint(
    remotion_dir: Optional[Path] = None,
    *,
    color_grade_enabled: bool = True,
    color_grade_filter: str = "",
    theme_version_override: Optional[str] = None,
) -> str:
    theme_override = (
        theme_version_override
        if theme_version_override is not None
        else os.environ.get("VIDEO_FACTORY_THEME_VERSION", "theme-v1")
    )
    payload: dict[str, Any] = {
        "theme_version": str(theme_override),
        "color_grade_enabled": bool(color_grade_enabled),
        "color_grade_filter": str(color_grade_filter or ""),
    }
    if remotion_dir is not None:
        src_dir = Path(remotion_dir) / "src"
        for rel in ("fonts.ts", "compositions/AgentSkillsVideo.tsx"):
            candidate = src_dir / rel
            if candidate.is_file() and not candidate.is_symlink():
                try:
                    payload[rel] = hashlib.sha256(candidate.read_bytes()).hexdigest()
                except OSError:
                    pass
    return _canonical_sha256(payload)


def compute_renderer_fingerprint(
    remotion_dir: Optional[Path] = None,
    *,
    render_scale: str = "1.0",
    gl_mode: str = "swiftshader",
    draft: bool = False,
    youtube_bitrate: str = "8M",
    renderer_version_override: Optional[str] = None,
) -> str:
    renderer_override = (
        renderer_version_override
        if renderer_version_override is not None
        else os.environ.get("VIDEO_FACTORY_RENDERER_VERSION", "renderer-v1")
    )
    payload: dict[str, Any] = {
        "renderer_version": str(renderer_override),
        "render_scale": str(render_scale),
        "gl_mode": str(gl_mode),
        "draft": bool(draft),
        "youtube_bitrate": str(youtube_bitrate),
    }
    if remotion_dir is not None:
        root = Path(remotion_dir)
        for rel in ("package.json", "src/Root.tsx", "src/claimReferences.ts", "src/compositions/AgentSkillsVideo.tsx"):
            candidate = root / rel
            if candidate.is_file() and not candidate.is_symlink():
                try:
                    payload[rel] = hashlib.sha256(candidate.read_bytes()).hexdigest()
                except OSError:
                    pass
    return _canonical_sha256(payload)


def compute_beats_fingerprint(timeline: Optional[dict[str, Any]], *, beats_version: Optional[str] = None) -> str:
    version = beats_version if beats_version is not None else os.environ.get("VIDEO_FACTORY_BEATS_VERSION", "beats-v1")
    anchors = []
    if isinstance(timeline, dict) and isinstance(timeline.get("sections"), list):
        for sec in timeline["sections"]:
            if isinstance(sec, dict):
                anchors.append({
                    "section_id": sec.get("id"),
                    "beat_anchors": sec.get("beat_anchors", []),
                    "narration_cues": sec.get("narration_cues", []),
                })
    return _canonical_sha256({"beats_version": str(version), "sections": anchors,
                              "outro": timeline.get("outro") if isinstance(timeline, dict) else None})


def compute_alignment_fingerprint(speech_provenance: Optional[dict[str, Any]], timeline: Optional[dict[str, Any]] = None) -> str:
    entries = []
    if isinstance(speech_provenance, dict) and isinstance(speech_provenance.get("sections"), list):
        for sec in speech_provenance["sections"]:
            if isinstance(sec, dict):
                entries.append({
                    "section_index": sec.get("section_index"),
                    "id": sec.get("id"),
                    "timing_capability": sec.get("timing_capability"),
                    "normalized_alignment": sec.get("normalized_alignment"),
                    "timing_transform": sec.get("timing_transform"),
                })
    elif isinstance(timeline, dict) and isinstance(timeline.get("sections"), list):
        for sec in timeline["sections"]:
            if isinstance(sec, dict):
                entries.append({
                    "section_index": sec.get("section_index"),
                    "id": sec.get("id"),
                    "timing_mode": sec.get("timing_mode"),
                    "normalized_alignment": sec.get("normalized_alignment"),
                    "timing_transform": sec.get("timing_transform"),
                })
    # A local worker can change cue or subtitle timing without changing a
    # provider receipt. Bind its processed clock even when receipts exist.
    if isinstance(timeline, dict):
        if "subtitle_max_chars_per_second" in timeline:
            entries.append({"subtitle_max_chars_per_second": timeline["subtitle_max_chars_per_second"]})
        for sec in timeline.get("sections", []):
            if isinstance(sec, dict) and sec.get("normalized_alignment"):
                entries.append({"processed_section": sec.get("id"), "alignment": sec["normalized_alignment"]})
    return _canonical_sha256(entries)


def compute_audio_fingerprint(speech_provenance: Optional[dict[str, Any]]) -> str:
    entries = []
    if isinstance(speech_provenance, dict) and isinstance(speech_provenance.get("sections"), list):
        for sec in speech_provenance["sections"]:
            if isinstance(sec, dict):
                entries.append({
                    "section_index": sec.get("section_index"),
                    "id": sec.get("id"),
                    "spoken_text_sha256": sec.get("spoken_text_sha256"),
                    "raw_audio_sha256": sec.get("raw_audio_sha256"),
                    "processed_audio_sha256": sec.get("processed_audio_sha256"),
                    "receipt_sha256": sec.get("receipt_sha256"),
                    "provider": sec.get("provider"),
                    "model": sec.get("model"),
                    "voice": sec.get("voice"),
                    "settings": sec.get("settings"),
                })
    return _canonical_sha256({
        "provenance_status": (speech_provenance or {}).get("provenance_status"),
        "sections": entries,
    })


def plan_transitive_invalidation(
    previous_fingerprints: Optional[dict[str, Any]],
    current_fingerprints: dict[str, Any],
) -> dict[str, list[str]]:
    """Determine which upstream triggers changed and which downstream artifacts must be invalidated."""
    if not isinstance(previous_fingerprints, dict) or not previous_fingerprints:
        return {}
    changed_triggers: list[str] = []
    mapping = (
        ("script", ("script_sha256", "prepared_tts_sha256")),
        ("audio", ("audio_fingerprint", "speech_provenance_sha256")),
        ("alignment", ("alignment_fingerprint",)),
        ("beats", ("beats_fingerprint",)),
        ("theme", ("theme_fingerprint",)),
        ("renderer", ("renderer_fingerprint",)),
    )
    for trigger, keys in mapping:
        for key in keys:
            if key in previous_fingerprints and key in current_fingerprints:
                if previous_fingerprints[key] is not None and current_fingerprints[key] is not None:
                    if previous_fingerprints[key] != current_fingerprints[key]:
                        changed_triggers.append(trigger)
                        break
    invalidated_by_trigger: dict[str, list[str]] = {}
    for trigger in changed_triggers:
        invalidated_by_trigger[trigger] = list(STAGE_DOWNSTREAM_ARTIFACTS[trigger])
    return invalidated_by_trigger


def apply_artifact_invalidation(
    job_dir: Path,
    invalidated_by_trigger: dict[str, list[str]],
    *,
    preserve_files: Optional[set[str]] = None,
) -> list[dict[str, Any]]:
    """Delete invalidated downstream artifacts on disk and return an audit trail."""
    root = Path(job_dir)
    preserved = set(preserve_files or ())
    records: list[dict[str, Any]] = []
    for trigger, artifact_names in invalidated_by_trigger.items():
        if trigger not in STAGE_DOWNSTREAM_ARTIFACTS:
            raise TimelineContractError(f"unknown_invalidation_trigger: {trigger}")
        removed: list[str] = []
        for name in artifact_names:
            if name in preserved:
                continue
            target = root / name
            if target.exists() or target.is_symlink():
                try:
                    target.unlink()
                    removed.append(name)
                except OSError:
                    pass
        records.append({
            "trigger": trigger,
            "invalidated_artifacts": list(artifact_names),
            "removed_artifacts": removed,
        })
    return records


def invalidate_downstream_for_change(
    job_dir: Path,
    trigger: str,
    *,
    preserve_files: Optional[set[str]] = None,
) -> list[dict[str, Any]]:
    """Invalidate and unlink all downstream artifacts for a single upstream change trigger."""
    if trigger not in STAGE_DOWNSTREAM_ARTIFACTS:
        raise TimelineContractError(f"unknown_invalidation_trigger: {trigger}")
    return apply_artifact_invalidation(
        job_dir,
        {trigger: list(STAGE_DOWNSTREAM_ARTIFACTS[trigger])},
        preserve_files=preserve_files,
    )


def _optional_file_sha256(path: Path) -> Optional[str]:
    try:
        return file_artifact(path)["sha256"]
    except SpeechContractError:
        return None


def build_checkpoint_manifest(
    job_dir: Path,
    *,
    fingerprints: dict[str, Any],
    audio_section_decisions: list[dict[str, Any]],
    invalidated_records: list[dict[str, Any]],
    media_verification: Optional[dict[str, Any]],
    legacy_preview_only: bool = False,
) -> dict[str, Any]:
    root = Path(job_dir)
    script_data = read_json(root / "script.json", default={})
    prepared_data = read_json(root / "prepared_tts.json", default={})
    provenance_data = read_json(root / "speech_provenance.json", default={})

    script_versioned = isinstance(script_data, dict) and script_data.get("claim_schema_version") == 1
    prepared_versioned = isinstance(prepared_data, dict) and prepared_data.get("preparation_version") == PREPARATION_VERSION
    audio_qualified = (
        isinstance(provenance_data, dict)
        and provenance_data.get("provenance_status") == "byte_bound"
        and isinstance(provenance_data.get("verification"), dict)
        and provenance_data["verification"].get("decode") == "pass"
        and provenance_data["verification"].get("cache_reuse_qualified") is True
        and bool(audio_section_decisions)
        and all(d.get("decode_status") == "pass" for d in audio_section_decisions)
    )
    media_qualified = (
        isinstance(media_verification, dict)
        and media_verification.get("status") == "pass"
        and media_verification.get("ffprobe_verified") is True
        and media_verification.get("full_decode") is True
    )
    contract_satisfied = bool(
        not legacy_preview_only
        and script_versioned
        and prepared_versioned
        and audio_qualified
        and media_qualified
    )

    updated_fingerprints = {
        **deepcopy(fingerprints),
        "script_sha256": _optional_file_sha256(root / "script.json"),
        "prepared_tts_sha256": _optional_file_sha256(root / "prepared_tts.json"),
        "speech_provenance_sha256": _optional_file_sha256(root / "speech_provenance.json"),
        "timeline_sha256": _optional_file_sha256(root / "timeline.json"),
        "props_sha256": _optional_file_sha256(root / "props.json"),
        "seo_sha256": _optional_file_sha256(root / "seo.json"),
        "subtitles_sha256": _optional_file_sha256(root / "subtitles.json"),
        "output_mp4_sha256": _optional_file_sha256(root / "output.mp4"),
    }
    manifest = {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "contract_version": CHECKPOINT_CONTRACT_VERSION,
        "checkpoint_contract_satisfied": contract_satisfied,
        "legacy_preview_only": bool(legacy_preview_only),
        "fingerprints": updated_fingerprints,
        "audio_section_decisions": deepcopy(audio_section_decisions),
        "invalidated_artifacts": deepcopy(invalidated_records),
        "media_verification": deepcopy(media_verification),
        "updated_at": utc_now(),
    }
    atomic_write_json(root / "checkpoint_manifest.json", manifest)
    return manifest


def satisfies_checkpoint_contract(job_dir: Path) -> bool:
    """Return True only when all job artifacts are versioned, hash-bound, and decode-verified.

    Unversioned legacy artifacts may be previewed in draft mode but never satisfy
    the checkpoint contract without validation/regeneration.
    """
    root = Path(job_dir)
    try:
        if root.is_symlink():
            return False
        manifest = read_json(root / "checkpoint_manifest.json", default=None)
        if (
            not isinstance(manifest, dict)
            or manifest.get("schema_version") != CHECKPOINT_SCHEMA_VERSION
            or manifest.get("contract_version") != CHECKPOINT_CONTRACT_VERSION
            or manifest.get("checkpoint_contract_satisfied") is not True
            or manifest.get("legacy_preview_only") is not False
        ):
            return False
        script = read_json(root / "script.json", default=None)
        prepared = read_json(root / "prepared_tts.json", default=None)
        provenance = read_json(root / "speech_provenance.json", default=None)
        timeline = read_json(root / "timeline.json", default=None)
        media_ver = read_json(root / "media_verification.json", default=None)
        if (
            not isinstance(script, dict)
            or script.get("claim_schema_version") != 1
            or not isinstance(prepared, dict)
            or prepared.get("preparation_version") != PREPARATION_VERSION
            or not isinstance(provenance, dict)
            or provenance.get("provenance_status") != "byte_bound"
            or not isinstance(provenance.get("verification"), dict)
            or provenance["verification"].get("decode") != "pass"
            or provenance["verification"].get("cache_reuse_qualified") is not True
        ):
            return False
        validate_timeline(timeline)
        if (
            not isinstance(media_ver, dict)
            or media_ver.get("status") != "pass"
            or media_ver.get("ffprobe_verified") is not True
            or media_ver.get("full_decode") is not True
        ):
            return False
        fp = manifest.get("fingerprints")
        if not isinstance(fp, dict):
            return False
        for key, filename in (
            ("script_sha256", "script.json"),
            ("prepared_tts_sha256", "prepared_tts.json"),
            ("speech_provenance_sha256", "speech_provenance.json"),
            ("timeline_sha256", "timeline.json"),
            ("props_sha256", "props.json"),
            ("seo_sha256", "seo.json"),
            ("output_mp4_sha256", "output.mp4"),
        ):
            actual = _optional_file_sha256(root / filename)
            if not actual or fp.get(key) != actual:
                return False
        if media_ver.get("sha256") != fp.get("output_mp4_sha256"):
            return False
        return True
    except Exception:
        return False


def _decimal_rate(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("invalid_price_rate")
    num = Decimal(str(value))
    if not num.is_finite() or num < 0 or num > Decimal("10000"):
        raise ValueError("invalid_price_rate")
    return num


def parse_pricing_catalog(raw_json: str = "{}", fallback_llm_json: str = "{}") -> dict[str, dict[str, Decimal]]:
    """Parse operator-supplied model/provider pricing rates; never invent default rates."""
    catalog: dict[str, dict[str, Decimal]] = {}
    for source in (fallback_llm_json, raw_json):
        if not isinstance(source, str) or not source.strip():
            continue
        try:
            parsed = json.loads(source)
        except Exception:
            continue
        if not isinstance(parsed, dict):
            continue
        for key, entry in parsed.items():
            if not isinstance(key, str) or not key.strip() or not isinstance(entry, dict):
                continue
            cleaned: dict[str, Decimal] = {}
            try:
                if "input_per_million" in entry and "output_per_million" in entry:
                    cleaned["input_per_million"] = _decimal_rate(entry["input_per_million"])
                    cleaned["output_per_million"] = _decimal_rate(entry["output_per_million"])
                if "per_million_chars" in entry:
                    cleaned["per_million_chars"] = _decimal_rate(entry["per_million_chars"])
                if "per_request" in entry:
                    cleaned["per_request"] = _decimal_rate(entry["per_request"])
            except ValueError:
                continue
            if cleaned:
                catalog[key.strip()] = cleaned
    return catalog


def estimate_provider_call_cost(
    call_record: dict[str, Any],
    pricing_catalog: dict[str, dict[str, Decimal]],
) -> tuple[str, str]:
    """Estimate cost for a single provider call. Mark unavailable costs 'unknown', never 0."""
    if not isinstance(call_record, dict) or not isinstance(pricing_catalog, dict):
        return "unknown", "unknown"
    kind = call_record.get("kind")
    provider = str(call_record.get("provider") or "").strip()
    model = str(call_record.get("model") or "").strip()
    lookup_keys = [k for k in (f"{provider}:{model}" if provider and model else "", model, provider) if k]

    rate_entry = None
    for key in lookup_keys:
        if key in pricing_catalog:
            rate_entry = pricing_catalog[key]
            break
    if rate_entry is None:
        return "unknown", "unknown"

    if kind == "llm":
        if call_record.get("usage_status") != "reported":
            return "unknown", "unknown"
        prompt_tokens = call_record.get("prompt_tokens")
        completion_tokens = call_record.get("completion_tokens")
        if (
            type(prompt_tokens) is not int
            or type(completion_tokens) is not int
            or prompt_tokens < 0
            or completion_tokens < 0
            or "input_per_million" not in rate_entry
            or "output_per_million" not in rate_entry
        ):
            return "unknown", "unknown"
        cost = (
            Decimal(prompt_tokens) * rate_entry["input_per_million"]
            + Decimal(completion_tokens) * rate_entry["output_per_million"]
        ) / Decimal(1_000_000)
        return str(cost.normalize() if cost != 0 else Decimal("0")), "estimated"

    if kind == "tts":
        chars = call_record.get("characters")
        if type(chars) is not int or chars <= 0 or "per_million_chars" not in rate_entry:
            return "unknown", "unknown"
        cost = (Decimal(chars) * rate_entry["per_million_chars"]) / Decimal(1_000_000)
        return str(cost.normalize() if cost != 0 else Decimal("0")), "estimated"

    if kind == "search":
        if "per_request" not in rate_entry:
            return "unknown", "unknown"
        cost = rate_entry["per_request"]
        return str(cost.normalize() if cost != 0 else Decimal("0")), "estimated"

    return "unknown", "unknown"


class JobTelemetry:
    """Track per-stage duration, provider usage, estimated cost with pricing version, and heartbeats."""

    def __init__(
        self,
        job_dir: Path,
        *,
        pricing_catalog_json: str = "{}",
        fallback_llm_prices_json: str = "{}",
        heartbeat_interval_seconds: float = 5.0,
    ) -> None:
        self.job_dir = Path(job_dir)
        self.path = self.job_dir / "telemetry.json"
        self.pricing_version = PRICING_VERSION
        self.pricing_catalog = parse_pricing_catalog(pricing_catalog_json, fallback_llm_prices_json)
        self.heartbeat_interval_seconds = float(heartbeat_interval_seconds)
        existing = read_json(self.path, default={}) if self.path.exists() else {}
        self.stage_durations_seconds: dict[str, float] = (
            dict(existing.get("stage_durations_seconds", {}))
            if isinstance(existing.get("stage_durations_seconds"), dict)
            else {}
        )
        self.stage_passes: list[dict[str, Any]] = (
            list(existing.get("stage_passes", []))
            if isinstance(existing.get("stage_passes"), list)
            else []
        )
        self.provider_usage: list[dict[str, Any]] = []
        self.heartbeat: dict[str, Any] = {
            "count": int((existing.get("heartbeat") or {}).get("count", 0))
            if isinstance(existing.get("heartbeat"), dict)
            else 0,
            "last_heartbeat_at": (existing.get("heartbeat") or {}).get("last_heartbeat_at")
            if isinstance(existing.get("heartbeat"), dict)
            else None,
            "last_stage": (existing.get("heartbeat") or {}).get("last_stage")
            if isinstance(existing.get("heartbeat"), dict)
            else None,
            "interval_seconds": self.heartbeat_interval_seconds,
        }
        self._active_stage: Optional[str] = None
        self._active_started_mono: Optional[float] = None
        self._active_started_utc: Optional[str] = None

    def start_stage(self, stage: str) -> None:
        now_mono = time.monotonic()
        now_utc = utc_now()
        if self._active_stage is not None and self._active_started_mono is not None:
            self._finish_active_stage(now_mono, now_utc)
        self._active_stage = stage
        self._active_started_mono = now_mono
        self._active_started_utc = now_utc

    def _finish_active_stage(self, now_mono: float, now_utc: str) -> None:
        if self._active_stage is None or self._active_started_mono is None:
            return
        elapsed = round(max(0.0, now_mono - self._active_started_mono), 6)
        stage = self._active_stage
        self.stage_durations_seconds[stage] = round(
            float(self.stage_durations_seconds.get(stage, 0.0)) + elapsed, 6
        )
        self.stage_passes.append({
            "stage": stage,
            "started_at": self._active_started_utc,
            "completed_at": now_utc,
            "duration_seconds": elapsed,
        })
        self._active_stage = None
        self._active_started_mono = None
        self._active_started_utc = None

    def finish_current_stage(self) -> None:
        self._finish_active_stage(time.monotonic(), utc_now())

    def record_llm_call(
        self,
        *,
        stage: str,
        provider: str,
        model: str,
        response: Any = None,
        prompt_text: str = "",
    ) -> dict[str, Any]:
        usage = getattr(response, "usage", None) if response is not None else None
        prompt_tokens = getattr(usage, "prompt_tokens", None) if usage is not None else None
        completion_tokens = getattr(usage, "completion_tokens", None) if usage is not None else None
        total_tokens = getattr(usage, "total_tokens", None) if usage is not None else None
        if isinstance(usage, dict):
            prompt_tokens = usage.get("prompt_tokens", prompt_tokens)
            completion_tokens = usage.get("completion_tokens", completion_tokens)
            total_tokens = usage.get("total_tokens", total_tokens)
        if type(prompt_tokens) is int and type(completion_tokens) is int and prompt_tokens >= 0 and completion_tokens >= 0:
            usage_status = "reported"
            if type(total_tokens) is not int:
                total_tokens = prompt_tokens + completion_tokens
        else:
            usage_status = "unknown"
            prompt_tokens = None
            completion_tokens = None
            total_tokens = None

        record: dict[str, Any] = {
            "stage": stage,
            "kind": "llm",
            "provider": provider,
            "model": model,
            "usage_status": usage_status,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "prompt_bytes": len((prompt_text or "").encode("utf-8")),
            "pricing_version": self.pricing_version,
        }
        cost_usd, cost_status = estimate_provider_call_cost(record, self.pricing_catalog)
        billed = usage.get("cost") if isinstance(usage, dict) else getattr(usage, "cost", None)
        if cost_status == "unknown" and type(billed) in (int, float) and 0 <= billed < 100:
            # No list price for this model (images), but the provider states what it charged.
            cost_usd, cost_status = str(Decimal(str(billed))), "estimated"
        record["estimated_cost_usd"] = cost_usd
        record["cost_status"] = cost_status
        self.provider_usage.append(record)
        return record

    def record_tts_call(
        self,
        *,
        stage: str,
        provider: str,
        model: Optional[str],
        voice: str,
        spoken_text: str,
        section_index: int,
    ) -> dict[str, Any]:
        record: dict[str, Any] = {
            "stage": stage,
            "kind": "tts",
            "provider": provider,
            "model": model,
            "voice": voice,
            "section_index": section_index,
            "usage_status": "reported",
            "characters": len(spoken_text or ""),
            "pricing_version": self.pricing_version,
        }
        cost_usd, cost_status = estimate_provider_call_cost(record, self.pricing_catalog)
        record["estimated_cost_usd"] = cost_usd
        record["cost_status"] = cost_status
        self.provider_usage.append(record)
        return record

    def record_heartbeat(self, stage: Optional[str] = None, timestamp: Optional[str] = None) -> dict[str, Any]:
        now = timestamp or utc_now()
        self.heartbeat["count"] = int(self.heartbeat.get("count", 0)) + 1
        self.heartbeat["last_heartbeat_at"] = now
        self.heartbeat["last_stage"] = stage or self._active_stage
        return dict(self.heartbeat)

    def cost_summary(self) -> dict[str, Any]:
        if not self.provider_usage:
            return {
                "pricing_version": self.pricing_version,
                "estimated_cost_usd": "unknown",
                "cost_status": "unknown",
                "known_partial_cost_usd": None,
            }
        known_costs: list[Decimal] = []
        any_unknown = False
        for item in self.provider_usage:
            if item.get("cost_status") == "estimated" and item.get("estimated_cost_usd") not in {None, "unknown"}:
                try:
                    known_costs.append(Decimal(str(item["estimated_cost_usd"])))
                except InvalidOperation:
                    any_unknown = True
            else:
                any_unknown = True
        partial_str = (
            str(sum(known_costs, Decimal(0)).normalize() if sum(known_costs, Decimal(0)) != 0 else Decimal("0"))
            if known_costs
            else None
        )
        if any_unknown or not known_costs:
            return {
                "pricing_version": self.pricing_version,
                "estimated_cost_usd": "unknown",
                "cost_status": "unknown",
                "known_partial_cost_usd": partial_str,
            }
        return {
            "pricing_version": self.pricing_version,
            "estimated_cost_usd": partial_str,
            "cost_status": "estimated",
            "known_partial_cost_usd": partial_str,
        }

    def to_dict(self) -> dict[str, Any]:
        cost = self.cost_summary()
        return {
            "schema_version": TELEMETRY_SCHEMA_VERSION,
            "pricing_version": self.pricing_version,
            "estimated_cost_usd": cost["estimated_cost_usd"],
            "cost_status": cost["cost_status"],
            "known_partial_cost_usd": cost["known_partial_cost_usd"],
            "stage_durations_seconds": dict(self.stage_durations_seconds),
            "stage_passes": list(self.stage_passes),
            "provider_usage": list(self.provider_usage),
            "heartbeat": dict(self.heartbeat),
            "updated_at": utc_now(),
        }

    def status_summary(self) -> dict[str, Any]:
        cost = self.cost_summary()
        return {
            "pricing_version": self.pricing_version,
            "estimated_cost_usd": cost["estimated_cost_usd"],
            "cost_status": cost["cost_status"],
            "stage_durations_seconds": dict(self.stage_durations_seconds),
            "provider_usage_count": len(self.provider_usage),
            "heartbeat_at": self.heartbeat.get("last_heartbeat_at"),
            "heartbeat_stage": self.heartbeat.get("last_stage"),
            "heartbeat_count": self.heartbeat.get("count", 0),
        }

    def save(self) -> dict[str, Any]:
        payload = self.to_dict()
        atomic_write_json(self.path, payload)
        return payload


VOICE_DEFAULT_WPM: dict[str, float] = {
    "kokoro": 150.0,
    "openai": 150.0,
    "elevenlabs": 145.0,
    "default": 150.0,
}


def build_duration_calibration(
    requested_seconds: Optional[float],
    measured_seconds: Optional[float],
    *,
    tolerance_pct: float = 5.0,
) -> dict[str, Any]:
    """Report requested vs measured duration deltas cleanly without mutating fitting rules."""
    measured = (
        round(float(measured_seconds), 6)
        if isinstance(measured_seconds, (int, float))
        and not isinstance(measured_seconds, bool)
        and math.isfinite(float(measured_seconds))
        and float(measured_seconds) >= 0
        else None
    )
    requested = (
        round(float(requested_seconds), 6)
        if isinstance(requested_seconds, (int, float))
        and not isinstance(requested_seconds, bool)
        and math.isfinite(float(requested_seconds))
        and float(requested_seconds) > 0
        else None
    )
    if requested is None or measured is None:
        return {
            "status": "no_request_target" if requested is None else "unmeasured",
            "requested_duration_seconds": requested,
            "measured_duration_seconds": measured,
            "duration_delta_seconds": None,
            "duration_delta_pct": None,
            "tolerance_pct": float(tolerance_pct),
            "within_tolerance": None,
        }
    delta = round(measured - requested, 6)
    delta_pct = round((delta / requested) * 100.0, 3)
    within = abs(delta_pct) <= float(tolerance_pct)
    return {
        "status": "measured",
        "requested_duration_seconds": requested,
        "measured_duration_seconds": measured,
        "duration_delta_seconds": delta,
        "duration_delta_pct": delta_pct,
        "tolerance_pct": float(tolerance_pct),
        "within_tolerance": within,
    }


def estimate_target_word_budget(
    target_duration_seconds: float,
    *,
    provider: str = "openai",
    voice: str = "onyx",
    words_per_minute: Optional[float] = None,
) -> dict[str, Any]:
    """Compute bounded voice-specific word target for pre-generation budgeting."""
    dur = float(target_duration_seconds)
    if not math.isfinite(dur) or dur <= 0:
        raise ValueError("target_duration_seconds must be positive")
    prov = (provider or "default").strip().lower()
    base_wpm = VOICE_DEFAULT_WPM.get(prov, VOICE_DEFAULT_WPM["default"])
    effective_wpm = float(words_per_minute) if words_per_minute and words_per_minute > 0 else base_wpm
    target_words = max(12, int(round((dur / 60.0) * effective_wpm)))
    return {
        "provider": prov,
        "voice": str(voice or "default"),
        "words_per_minute": round(effective_wpm, 2),
        "target_duration_seconds": round(dur, 3),
        "target_words": target_words,
        "min_words": max(10, int(math.floor(target_words * 0.9))),
        "max_words": int(math.ceil(target_words * 1.05)),
    }


def check_job_cost_ceiling(
    cost_summary: dict[str, Any],
    max_cost_usd: Optional[float],
) -> dict[str, Any]:
    """Evaluate telemetry cost against an optional operator ceiling without hiding unknown states."""
    if max_cost_usd is None or not math.isfinite(float(max_cost_usd)) or float(max_cost_usd) <= 0:
        return {"allowed": True, "reason": "no_ceiling_configured", "max_cost_usd": None, "evaluated_cost_usd": None}
    ceiling = Decimal(str(max_cost_usd))
    candidate = cost_summary.get("estimated_cost_usd")
    if candidate in {None, "unknown"}:
        candidate = cost_summary.get("known_partial_cost_usd")
    if candidate in {None, "unknown"}:
        return {"allowed": True, "reason": "cost_unknown", "max_cost_usd": str(ceiling), "evaluated_cost_usd": None}
    try:
        spent = Decimal(str(candidate))
    except InvalidOperation:
        return {"allowed": True, "reason": "cost_unparseable", "max_cost_usd": str(ceiling), "evaluated_cost_usd": None}
    if spent > ceiling:
        return {
            "allowed": False,
            "reason": "cost_ceiling_exceeded",
            "max_cost_usd": str(ceiling),
            "evaluated_cost_usd": str(spent),
        }
    return {
        "allowed": True,
        "reason": "within_ceiling",
        "max_cost_usd": str(ceiling),
        "evaluated_cost_usd": str(spent),
    }
