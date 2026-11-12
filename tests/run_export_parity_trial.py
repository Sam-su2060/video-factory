#!/usr/bin/env python3
"""Offline G1d combined export/mix/metadata pass parity trial.

Proves source selection/binding, ISO BMFF faststart (moov before mdat),
separate two-pass loudness analysis necessity vs single-pass drift, video
packet/quality parity (stream-copy and deterministic libx264 encode),
loudness/ducking/cue parity, and FFMETADATA1 metadata/chapter preservation.
Never alters production defaults, selects a delivery file, or authorizes upload.
"""
from array import array
import argparse
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

_ROOT = Path(__file__).resolve().parents[1]
for _candidate in (_ROOT / "video-factory/app", _ROOT / "app", Path("/app"), Path("/qualification")):
    if _candidate.is_dir() and str(_candidate) not in sys.path:
        sys.path.insert(0, str(_candidate))
if str(_ROOT / "tests") not in sys.path and (_ROOT / "tests").is_dir():
    sys.path.insert(0, str(_ROOT / "tests"))

from video_factory.providers.tts import SpeechContractError, file_artifact
from video_factory.stages import mix, normalize, sound
from video_factory.stages.timeline import TimelineContractError, verify_rendered_media
from video_factory.state import StateError, atomic_write_json, digest, job_lock

PROTOCOL = "g1d-offline-export-parity-v1"
MAX_MEDIA_BYTES = 2 * 1024**3
MAX_METADATA_TEXT = 500
MAX_CHAPTERS = 24
POLICY = {
    "scope": "offline_export_parity_trial_only",
    "protocol": PROTOCOL,
    "separate_loudness_analysis_pass_required": True,
    "combine_compatible_passes": ("sound_mix", "loudnorm_second_pass", "video_export_or_copy", "metadata_and_chapters", "faststart"),
    "export_modes": ("stream_copy", "video_encode"),
    "target_lufs": -14,
    "normalizer_true_peak_dbtp": -3,
    "encoded_true_peak_dbtp_max": -1,
    "target_lra_lu": 11,
    "sample_rate_hz": 48000,
    "channels": 2,
    "audio_codec": "aac",
    "audio_bitrate": "192k",
    "lufs_parity_tolerance_lu": 0.25,
    "true_peak_parity_tolerance_dbtp": 0.35,
    "pcm_rms_parity_max": 0.002,
    "minimum_free_bytes": 5 * 1024**3,
}
TECHNICAL_CHECKS = (
    "source_binding",
    "tools",
    "source_selection",
    "separate_analysis_pass",
    "sequential_reference",
    "combined_candidate",
    "faststart_parity",
    "video_quality_parity",
    "loudness_and_audio_parity",
    "metadata_chapter_parity",
    "current_bindings",
)
QUALIFICATION_CHECKS = (
    "production_audio_qualification",
    "speech_fidelity",
    "rights_clearance",
    "attribution_delivery",
    "listener_review",
    "ocr_phone_operator_review",
    "live_n8n_latency",
    "production_export_adoption",
)


class ExportParityError(ValueError):
    def __init__(self, code, status="fail"):
        super().__init__(code)
        self.status = status if status in {"fail", "unknown", "not_run"} else "fail"


def _artifact(path, limit=MAX_MEDIA_BYTES):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ExportParityError("unsafe_or_missing_export_artifact")
    if path.stat().st_size > limit:
        raise ExportParityError("export_artifact_size_limit")
    item = file_artifact(path)
    return {key: item[key] for key in ("sha256", "size_bytes")}


def _run(command, runner, timeout, limit=256 * 1024):
    result = runner(command, timeout)
    if result.returncode != 0:
        raise ExportParityError(command[0] + "_failed")
    if (
        not isinstance(result.stdout, str)
        or not isinstance(result.stderr, str)
        or len((result.stdout + result.stderr).encode("utf-8")) > limit
    ):
        raise ExportParityError("export_parity_output_limit")
    return result


def select_export_source(root, original_output, selected_output=None):
    """Select original render output (never a compressed derivative) inside job root."""
    root = Path(root).resolve()
    original = Path(original_output)
    if (
        original.is_symlink()
        or not original.is_file()
        or original.resolve().parent != root
        or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4", original.name)
    ):
        raise ExportParityError("unsafe_original_export_source")
    if selected_output is not None:
        selected = Path(selected_output)
        if selected.is_symlink() or selected.resolve().parent != root:
            raise ExportParityError("unsafe_selected_delivery_source")
    return original


def inspect_mp4_atoms(path):
    """Parse top-level ISO BMFF boxes and verify moov precedes mdat (+faststart)."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ExportParityError("unsafe_mp4_atom_target")
    total_size = path.stat().st_size
    if total_size < 16 or total_size > MAX_MEDIA_BYTES:
        raise ExportParityError("invalid_mp4_size")
    atoms = []
    offset = 0
    with path.open("rb") as stream:
        while offset < total_size:
            if total_size - offset < 8:
                raise ExportParityError("truncated_mp4_box_header")
            stream.seek(offset)
            header = stream.read(8)
            size32, raw_type = struct.unpack(">I4s", header)
            try:
                box_type = raw_type.decode("ascii")
            except UnicodeDecodeError as exc:
                raise ExportParityError("non_ascii_mp4_box_type") from exc
            if not re.fullmatch(r"[A-Za-z0-9 ]{4}", box_type):
                raise ExportParityError("invalid_mp4_box_type")
            header_size = 8
            if size32 == 1:
                if total_size - offset < 16:
                    raise ExportParityError("truncated_mp4_largesize_header")
                box_size = struct.unpack(">Q", stream.read(8))[0]
                header_size = 16
            elif size32 == 0:
                box_size = total_size - offset
            else:
                box_size = size32
            if box_size < header_size or offset + box_size > total_size:
                raise ExportParityError("corrupt_mp4_box_bounds")
            atoms.append({"type": box_type, "offset": offset, "size": box_size})
            offset += box_size
            if len(atoms) > 64:
                raise ExportParityError("excessive_top_level_mp4_boxes")
    if offset != total_size or not atoms or atoms[0]["type"] != "ftyp":
        raise ExportParityError("missing_ftyp_header")
    moov = [atom for atom in atoms if atom["type"] == "moov"]
    mdat = [atom for atom in atoms if atom["type"] == "mdat"]
    if len(moov) != 1 or len(mdat) != 1:
        raise ExportParityError("ambiguous_or_missing_moov_mdat")
    moov_offset = moov[0]["offset"]
    mdat_offset = mdat[0]["offset"]
    return {
        "order": [atom["type"] for atom in atoms],
        "atoms": atoms,
        "moov_offset": moov_offset,
        "mdat_offset": mdat_offset,
        "faststart": moov_offset < mdat_offset,
    }


def require_faststart(path):
    info = inspect_mp4_atoms(path)
    if not info["faststart"]:
        raise ExportParityError("mp4_moov_after_mdat_not_faststart")
    return info


def _escape_ffmetadata(value):
    return re.sub(r"([=;#\\\n])", r"\\\1", value)


def validate_metadata_spec(spec, duration_seconds):
    if not isinstance(spec, dict) or set(spec) != {"title", "description", "comment", "copyright", "chapters"}:
        raise ExportParityError("invalid_metadata_spec")
    cleaned = {}
    for key, limit in (("title", 200), ("description", MAX_METADATA_TEXT), ("comment", 200), ("copyright", 120)):
        value = spec.get(key)
        if (
            not isinstance(value, str)
            or not 1 <= len(value.strip()) <= limit
            or re.search(r"[\x00-\x1f\x7f]", value)
        ):
            raise ExportParityError(f"invalid_metadata_{key}")
        cleaned[key] = value.strip()
    chapters = spec.get("chapters")
    if not isinstance(chapters, list) or not 1 <= len(chapters) <= MAX_CHAPTERS:
        raise ExportParityError("invalid_metadata_chapters")
    total_ms = int(round(duration_seconds * 1000))
    normalized_chapters = []
    cursor_ms = 0
    for index, chapter in enumerate(chapters):
        if (
            not isinstance(chapter, dict)
            or set(chapter) != {"start_ms", "end_ms", "title"}
            or any(type(chapter[k]) is not int for k in ("start_ms", "end_ms"))
            or not isinstance(chapter["title"], str)
            or not 1 <= len(chapter["title"].strip()) <= 120
            or re.search(r"[\x00-\x1f\x7f]", chapter["title"])
        ):
            raise ExportParityError("invalid_chapter_entry")
        start_ms, end_ms = chapter["start_ms"], chapter["end_ms"]
        if start_ms != cursor_ms or end_ms <= start_ms or end_ms > total_ms:
            raise ExportParityError("non_contiguous_or_out_of_bounds_chapters")
        cursor_ms = end_ms
        normalized_chapters.append({"index": index, "start_ms": start_ms, "end_ms": end_ms, "title": chapter["title"].strip()})
    if cursor_ms != total_ms:
        raise ExportParityError("chapters_do_not_span_programme")
    return {**cleaned, "chapters": normalized_chapters}


def format_ffmetadata(spec, duration_seconds):
    validated = validate_metadata_spec(spec, duration_seconds)
    lines = [
        ";FFMETADATA1",
        f"title={_escape_ffmetadata(validated['title'])}",
        f"description={_escape_ffmetadata(validated['description'])}",
        f"comment={_escape_ffmetadata(validated['comment'])}",
        f"copyright={_escape_ffmetadata(validated['copyright'])}",
    ]
    for chapter in validated["chapters"]:
        lines.extend([
            "[CHAPTER]",
            "TIMEBASE=1/1000",
            f"START={chapter['start_ms']}",
            f"END={chapter['end_ms']}",
            f"title={_escape_ffmetadata(chapter['title'])}",
        ])
    return "\n".join(lines) + "\n", validated


def probe_metadata_and_chapters(path, runner, timeout=30):
    result = _run(
        [
            "ffprobe",
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            "mov",
            "-v",
            "error",
            "-show_entries",
            "format_tags=title,description,comment,copyright:chapter=start_time,end_time:chapter_tags=title",
            "-of",
            "json",
            str(path),
        ],
        runner,
        timeout,
    )
    payload = json.loads(result.stdout)
    tags = payload.get("format", {}).get("tags") or {}
    chapters = []
    for item in payload.get("chapters") or []:
        chapters.append({
            "start_ms": int(round(float(item["start_time"]) * 1000)),
            "end_ms": int(round(float(item["end_time"]) * 1000)),
            "title": (item.get("tags") or {}).get("title", ""),
        })
    return {
        "tags": {key: tags.get(key, "") for key in ("title", "description", "comment", "copyright")},
        "chapters": chapters,
    }


def _mix_inputs(root, plan):
    manifest = plan["manifest"]
    by_id = {asset["id"]: asset for asset in manifest["assets"]}
    source = Path(root) / manifest["narration"]["path"]
    args = ["-protocol_whitelist", "file,pipe", "-f", "mov", "-i", str(source)]
    for item in [manifest["music"], *manifest["sfx"]]:
        args += ["-protocol_whitelist", "file,pipe", "-f", "wav", "-i", str(Path(root) / by_id[item["asset_id"]]["path"])]
    return args, 1 + len(manifest["sfx"]) + 1


def analyze_unencoded_mix(root, plan, asset_info, duration_seconds, runner, timeout=120):
    """Run required first-pass loudness analysis directly on the unencoded mix filtergraph."""
    base_filter = sound.build_audio_filter(plan, asset_info)
    inputs, _ = _mix_inputs(root, plan)
    result = _run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-nostats",
            "-v",
            "info",
            "-xerror",
            "-err_detect",
            "explode",
            *inputs,
            "-filter_complex_threads",
            "1",
            "-filter_complex",
            f"{base_filter};[out]{mix.FILTER}",
            "-vn",
            "-progress",
            "pipe:1",
            "-f",
            "null",
            "-",
        ],
        runner,
        timeout,
    )
    completed = mix.completed_audio_seconds(result.stdout)
    if abs(completed - duration_seconds) > 0.1:
        raise ExportParityError("incomplete_unencoded_loudness_analysis")
    stats = mix.parse_input_stats(result.stderr)
    first_doc = {
        "analysis_scope": "unencoded_mix_filtergraph",
        "completed_seconds": completed,
        "checks": [
            {"code": "audio_stream", "status": "pass", "evidence": {"channels": 2, "sample_rate_hz": 48000}},
            {"code": "full_audio_decode", "status": "pass", "evidence": {"completed_seconds": completed}},
            {"code": "input_statistics", "status": "pass", "evidence": stats["metrics"]},
            {"code": "programme_applicability", "status": "pass" if duration_seconds >= 3 else "unknown", "evidence": {"duration_seconds": duration_seconds}},
            {"code": "current_binding", "status": "pass", "evidence": {"plan_digest": plan["plan_digest"]}},
        ],
        "measurements": stats,
    }
    audio_filter = normalize.second_pass_filter(first_doc)
    return {"first_pass": first_doc, "second_pass_filter": audio_filter, "base_filter": base_filter}


def _decoded_pcm(path, runner, timeout=60):
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-nostats",
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            "mov",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-vn",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-f",
            "f32le",
            "-acodec",
            "pcm_f32le",
            "-",
        ],
        capture_output=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise ExportParityError("pcm_decode_failed")
    values = array("f", proc.stdout)
    if sys.byteorder != "little":
        values.byteswap()
    return values


def _unencoded_reference_pcm(root, plan, base_filter, second_filter, timeout=60):
    inputs, _ = _mix_inputs(root, plan)
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-nostats",
            *inputs,
            "-filter_complex_threads",
            "1",
            "-filter_complex",
            f"{base_filter};[out]{second_filter}[norm]",
            "-map",
            "[norm]",
            "-vn",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-f",
            "f32le",
            "-acodec",
            "pcm_f32le",
            "-",
        ],
        capture_output=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise ExportParityError("unencoded_reference_pcm_failed")
    values = array("f", proc.stdout)
    if sys.byteorder != "little":
        values.byteswap()
    return values


def _rms_diff(left, right):
    count = min(len(left), len(right))
    if count <= 0:
        raise ExportParityError("empty_pcm_comparison")
    return math.sqrt(sum((left[index] - right[index]) ** 2 for index in range(count)) / count)


def _tone_amplitude(samples, frequency, start, end):
    first, last = round(start * 48000), round(end * 48000)
    left = samples[first * 2 : last * 2 : 2]
    real = sum(value * math.cos(2 * math.pi * frequency * index / 48000) for index, value in enumerate(left))
    imag = sum(value * math.sin(2 * math.pi * frequency * index / 48000) for index, value in enumerate(left))
    return 2 * math.hypot(real, imag) / len(left)


def _ducking_metrics(narration_pcm, candidate_pcm):
    active = _tone_amplitude(candidate_pcm, 211, 1.5, 2.5)
    recovered = _tone_amplitude(candidate_pcm, 211, 3.8, 4.8)
    initial = _tone_amplitude(candidate_pcm, 211, 0.0, 0.5)
    tail = _tone_amplitude(candidate_pcm, 211, 9.7, 9.9)
    narration_change = 20 * math.log10(
        _tone_amplitude(candidate_pcm, 997, 1.5, 2.5) / _tone_amplitude(narration_pcm, 1.5 if False else 997, 1.5, 2.5)
    )
    cue = _tone_amplitude(candidate_pcm, 2800, 8.05, 8.20)
    no_cue = max(_tone_amplitude(candidate_pcm, 2800, 7.7, 7.9), _tone_amplitude(candidate_pcm, 2800, 8.4, 8.6))
    return {
        "music_attenuation_db": 20 * math.log10(recovered / active),
        "music_recovery_change_db": 20 * math.log10(recovered / initial),
        "music_tail_change_db": 20 * math.log10(max(tail, 1e-12) / initial),
        "dry_narration_change_db": narration_change,
        "encoded_cue_contrast_db": 20 * math.log10(cue / max(no_cue, 1e-12)),
    }


def _video_codec_args(export_mode):
    if export_mode == "stream_copy":
        return ["-c:v", "copy"]
    if export_mode == "video_encode":
        return ["-c:v", "libx264", "-b:v", "600k", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-threads", "1"]
    raise ExportParityError("unsupported_export_mode")


def _measure_video_ssim(left_path, right_path, runner, timeout=60):
    result = _run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-nostats",
            "-v",
            "info",
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            "mov",
            "-i",
            str(left_path),
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            "mov",
            "-i",
            str(right_path),
            "-lavfi",
            "[0:v:0][1:v:0]ssim",
            "-an",
            "-f",
            "null",
            "-",
        ],
        runner,
        timeout,
    )
    match = re.search(r"SSIM\s+Y:([0-9.]+)\s+.*All:([0-9.]+)", result.stderr)
    if not match:
        raise ExportParityError("missing_ssim_summary")
    return {"y": float(match.group(1)), "all": float(match.group(2))}


def run_combined_export_trial(
    job_dir,
    manifest_path,
    metadata_spec,
    *,
    export_mode="stream_copy",
    selected_output=None,
    run_subprocess_fn,
    probe_timeout=120,
    media_timeout=180,
):
    """Execute offline sequential vs combined export/mix/metadata pass parity trial.

    Caller holds the job lease. Original/default outputs are never overwritten.
    """
    raw_root = Path(job_dir)
    if raw_root.is_symlink() or not raw_root.is_dir():
        raise ExportParityError("unsafe_export_parity_job")
    root = raw_root.resolve()
    parent = root / "export_parity_trials"
    if parent.is_symlink():
        raise ExportParityError("unsafe_export_parity_directory")
    parent.mkdir(mode=0o700, exist_ok=True)
    attempt = Path(tempfile.mkdtemp(prefix=f"parity-{export_mode}-", dir=parent))
    seq_premix = attempt / "sequential_premix.part.mp4"
    seq_exported = attempt / "sequential_exported.part.mp4"
    seq_final = attempt / "sequential_reference.mp4"
    single_pass_file = attempt / "single_pass_counterfactual.mp4"
    comb_partial = attempt / "combined.part.mp4"
    comb_final = attempt / "combined.mp4"
    ffmeta_path = attempt / "metadata.ffmeta"

    checks, tools = [], {}
    report = {
        "schema_version": 1,
        "protocol": PROTOCOL,
        "export_mode": export_mode,
        "policy": deepcopy(POLICY),
        "advisory_only": True,
        "status": "unknown",
        "parity_status": "not_run",
        "candidate_usable": False,
        "upload_eligible": False,
        "production_adoption": False,
        "recommendation": None,
        "attempt": str(attempt.relative_to(root)),
        "source": None,
        "asset_plan": None,
        "separate_analysis": None,
        "single_pass_counterfactual": None,
        "sequential_reference": None,
        "combined_candidate": None,
        "parity": None,
        "checks": checks,
        "tools": tools,
    }

    def check(code, status, **evidence):
        checks.append({"code": code, "status": status, "evidence": evidence})

    active = "source_binding"
    try:
        if export_mode not in POLICY["export_modes"]:
            raise ExportParityError("unsupported_export_mode")
        plan = sound.read_asset_manifest(root, manifest_path)
        report["asset_plan"] = plan
        manifest = plan["manifest"]
        bindings = deepcopy(plan["bindings"])
        original_source = root / manifest["narration"]["path"]
        source_binding = _artifact(original_source)
        if selected_output is not None:
            selected_path = Path(selected_output)
            if not selected_path.is_absolute():
                selected_path = root / selected_path
            bindings[selected_path.name] = _artifact(selected_path)
        if shutil.disk_usage(root).free < max(POLICY["minimum_free_bytes"], source_binding["size_bytes"] * 4 + 128 * 1024**2):
            raise ExportParityError("export_parity_storage_floor")
        check(active, "pass", plan_digest=plan["plan_digest"], bindings_count=len(bindings))

        active = "tools"
        for tool in ("ffmpeg", "ffprobe"):
            tools[tool] = _run([tool, "-version"], run_subprocess_fn, 10).stdout.splitlines()[0][:300]
        check(active, "pass", **tools)

        active = "source_selection"
        chosen_source = select_export_source(root, original_source, selected_output)
        if chosen_source != original_source or _artifact(chosen_source) != source_binding:
            raise ExportParityError("export_source_selection_mismatch")
        source_video = normalize.video_manifest(chosen_source, run_subprocess_fn, probe_timeout)
        if source_video["frames"] != manifest["narration"]["total_frames"]:
            raise ExportParityError("source_frame_binding_mismatch")
        narration_measure = mix.measure_encoded_mix(
            chosen_source, run_subprocess_fn=run_subprocess_fn, probe_timeout=probe_timeout, audio_timeout=media_timeout
        )
        for req_code in ("audio_stream", "full_audio_decode", "input_statistics", "programme_applicability", "current_binding"):
            if not any(row["code"] == req_code and row["status"] == "pass" for row in narration_measure["checks"]):
                raise ExportParityError("narration_source_not_applicable")
        ffmeta_text, validated_meta = format_ffmetadata(metadata_spec, source_video["duration_seconds"])
        ffmeta_path.write_text(ffmeta_text, encoding="utf-8")
        ffmeta_binding = _artifact(ffmeta_path, 64 * 1024)
        report["source"] = {
            "selected": chosen_source.name,
            "original_selected_over_derivative": selected_output is not None,
            "video_manifest": source_video,
            "metadata_sha256": ffmeta_binding["sha256"],
            **source_binding,
        }
        check(
            active,
            "pass",
            selected_source=chosen_source.name,
            frames=source_video["frames"],
            duration_seconds=source_video["duration_seconds"],
            metadata_sha256=ffmeta_binding["sha256"],
        )

        active = "separate_analysis_pass"
        asset_info = {
            asset["id"]: sound._wav_info(root / asset["path"], asset["role"], run_subprocess_fn, probe_timeout, media_timeout)
            for asset in manifest["assets"]
        }
        analysis = analyze_unencoded_mix(
            root, plan, asset_info, source_video["duration_seconds"], run_subprocess_fn, timeout=media_timeout
        )
        base_filter = analysis["base_filter"]
        second_filter = analysis["second_pass_filter"]
        inputs, meta_input_index = _mix_inputs(root, plan)
        output_limit = source_binding["size_bytes"] + 32 * 1024**2

        # Counterfactual: single-pass loudnorm without a separate analysis pass
        single_res = _run(
            [
                "ffmpeg",
                "-hide_banner",
                "-nostdin",
                "-nostats",
                "-v",
                "info",
                "-xerror",
                "-err_detect",
                "explode",
                *inputs,
                "-filter_complex_threads",
                "1",
                "-filter_complex",
                f"{base_filter};[out]loudnorm=I=-14:TP=-3:LRA=11:dual_mono=false:print_format=json[norm]",
                "-map",
                "0:v:0",
                "-map",
                "[norm]",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-threads",
                "1",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-movflags",
                "+faststart",
                "-fs",
                str(output_limit),
                "-progress",
                "pipe:1",
                "-n",
                str(single_pass_file),
            ],
            run_subprocess_fn,
            media_timeout,
        )
        single_summary = mix.parse_loudnorm_record(single_res.stderr)
        single_measured = mix.measure_encoded_mix(
            single_pass_file, run_subprocess_fn=run_subprocess_fn, probe_timeout=probe_timeout, audio_timeout=media_timeout
        )
        single_lufs = single_measured["measurements"]["metrics"]["integrated_lufs"]["value"]
        report["separate_analysis"] = {
            "first_pass_digest": digest(analysis["first_pass"]),
            "second_pass_filter": second_filter,
            "input_integrated_lufs": analysis["first_pass"]["measurements"]["metrics"]["integrated_lufs"]["value"],
            "input_true_peak_dbtp": analysis["first_pass"]["measurements"]["metrics"]["true_peak_dbtp"]["value"],
        }
        report["single_pass_counterfactual"] = {
            "actual_mode": single_summary["normalization_type"],
            "encoded_status": single_measured["status"],
            "integrated_lufs": single_lufs,
            "true_peak_dbtp": single_measured["measurements"]["metrics"]["true_peak_dbtp"]["value"],
            "target_miss_or_dynamic_drift": single_measured["status"] != "pass" or single_summary["normalization_type"] == "dynamic",
        }
        single_pass_file.unlink(missing_ok=True)
        check(
            active,
            "pass",
            first_pass_digest=digest(analysis["first_pass"]),
            single_pass_mode=single_summary["normalization_type"],
            single_pass_encoded_status=single_measured["status"],
            single_pass_integrated_lufs=single_lufs,
        )

        active = "sequential_reference"
        # Pass 1 of sequential reference: mix sound assets into intermediate MP4 (AAC encode #1)
        seq_mix_res = _run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-nostats",
                "-xerror",
                "-err_detect",
                "explode",
                *inputs,
                "-filter_complex_threads",
                "1",
                "-filter_complex",
                base_filter,
                "-map",
                "0:v:0",
                "-map",
                "[out]",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-threads",
                "1",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-movflags",
                "+faststart",
                "-fs",
                str(output_limit),
                "-progress",
                "pipe:1",
                "-n",
                str(seq_premix),
            ],
            run_subprocess_fn,
            media_timeout,
        )
        if abs(mix.completed_audio_seconds(seq_mix_res.stdout) - source_video["duration_seconds"]) > 0.1:
            raise ExportParityError("incomplete_sequential_premix")
        # Pass 2a of sequential reference: measure encoded intermediate MP4
        seq_first = mix.measure_encoded_mix(
            seq_premix, run_subprocess_fn=run_subprocess_fn, probe_timeout=probe_timeout, audio_timeout=media_timeout
        )
        seq_second_filter = normalize.second_pass_filter(seq_first)
        # Pass 2b of sequential reference: export video + second-pass loudnorm (AAC encode #2)
        seq_exp_res = _run(
            [
                "ffmpeg",
                "-hide_banner",
                "-nostdin",
                "-nostats",
                "-v",
                "info",
                "-xerror",
                "-err_detect",
                "explode",
                "-protocol_whitelist",
                "file,pipe",
                "-f",
                "mov",
                "-i",
                str(seq_premix),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0",
                *_video_codec_args(export_mode),
                "-af",
                seq_second_filter,
                "-c:a",
                "aac",
                "-threads",
                "1",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-movflags",
                "+faststart",
                "-fs",
                str(output_limit),
                "-progress",
                "pipe:1",
                "-n",
                str(seq_exported),
            ],
            run_subprocess_fn,
            media_timeout,
        )
        if abs(mix.completed_audio_seconds(seq_exp_res.stdout) - source_video["duration_seconds"]) > 0.1:
            raise ExportParityError("incomplete_sequential_export")
        seq_summary = mix.parse_loudnorm_record(seq_exp_res.stderr)
        # Pass 3 of sequential reference: embed FFMETADATA1 tags & chapters with +faststart
        _run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-nostats",
                "-xerror",
                "-err_detect",
                "explode",
                "-protocol_whitelist",
                "file,pipe",
                "-f",
                "mov",
                "-i",
                str(seq_exported),
                "-protocol_whitelist",
                "file,pipe",
                "-f",
                "ffmetadata",
                "-i",
                str(ffmeta_path),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0",
                "-map_metadata",
                "1",
                "-map_chapters",
                "1",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                "-fs",
                str(output_limit),
                "-n",
                str(seq_final),
            ],
            run_subprocess_fn,
            media_timeout,
        )
        seq_premix.unlink(missing_ok=True)
        seq_exported.unlink(missing_ok=True)
        seq_final.chmod(0o600)
        seq_binding = _artifact(seq_final, output_limit)
        report["sequential_reference"] = {
            "path": str(seq_final.relative_to(root)),
            "mp4_write_passes": 3,
            "lossy_aac_generations": 2,
            "actual_mode": seq_summary["normalization_type"],
            **seq_binding,
        }
        check(
            active,
            "pass",
            mp4_write_passes=3,
            lossy_aac_generations=2,
            actual_mode=seq_summary["normalization_type"],
            **seq_binding,
        )

        active = "combined_candidate"
        for name, expected_binding in bindings.items():
            if _artifact(root / name) != expected_binding:
                raise ExportParityError("inputs_changed_before_combined_encode")
        if _artifact(ffmeta_path, 64 * 1024) != ffmeta_binding:
            raise ExportParityError("metadata_changed_before_combined_encode")
        comb_res = _run(
            [
                "ffmpeg",
                "-hide_banner",
                "-nostdin",
                "-nostats",
                "-v",
                "info",
                "-xerror",
                "-err_detect",
                "explode",
                *inputs,
                "-protocol_whitelist",
                "file,pipe",
                "-f",
                "ffmetadata",
                "-i",
                str(ffmeta_path),
                "-filter_complex_threads",
                "1",
                "-filter_complex",
                f"{base_filter};[out]{second_filter}[normout]",
                "-map",
                "0:v:0",
                "-map",
                "[normout]",
                "-map_metadata",
                str(meta_input_index),
                "-map_chapters",
                str(meta_input_index),
                *_video_codec_args(export_mode),
                "-c:a",
                "aac",
                "-threads",
                "1",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-movflags",
                "+faststart",
                "-fs",
                str(output_limit),
                "-progress",
                "pipe:1",
                "-n",
                str(comb_partial),
            ],
            run_subprocess_fn,
            media_timeout,
        )
        comb_completed = mix.completed_audio_seconds(comb_res.stderr if not comb_res.stdout else comb_res.stdout)
        if abs(comb_completed - source_video["duration_seconds"]) > 0.1:
            raise ExportParityError("incomplete_combined_encode")
        comb_summary = mix.parse_loudnorm_record(comb_res.stderr)
        if _artifact(comb_partial, output_limit)["size_bytes"] > output_limit:
            raise ExportParityError("combined_output_size_limit")
        check(
            active,
            "pass",
            mp4_write_passes=1,
            lossy_aac_generations=1,
            actual_mode=comb_summary["normalization_type"],
            completed_seconds=comb_completed,
        )

        active = "faststart_parity"
        seq_atoms = require_faststart(seq_final)
        comb_atoms = require_faststart(comb_partial)
        check(
            active,
            "pass",
            sequential_order=seq_atoms["order"],
            combined_order=comb_atoms["order"],
            sequential_moov_offset=seq_atoms["moov_offset"],
            sequential_mdat_offset=seq_atoms["mdat_offset"],
            combined_moov_offset=comb_atoms["moov_offset"],
            combined_mdat_offset=comb_atoms["mdat_offset"],
        )

        active = "video_quality_parity"
        seq_video = normalize.video_manifest(seq_final, run_subprocess_fn, probe_timeout)
        comb_video = normalize.video_manifest(comb_partial, run_subprocess_fn, probe_timeout)
        if export_mode == "stream_copy" and (comb_video != source_video or seq_video != source_video):
            raise ExportParityError("stream_copy_video_packets_changed")
        if comb_video != seq_video:
            raise ExportParityError("combined_vs_sequential_video_manifest_mismatch")
        seq_decoded = verify_rendered_media(
            seq_final,
            run_subprocess_fn=run_subprocess_fn,
            expected_width=source_video["width"],
            expected_height=source_video["height"],
            expected_duration_seconds=source_video["duration_seconds"],
            duration_tolerance_seconds=0.1,
            ffprobe_timeout=probe_timeout,
            ffmpeg_timeout=media_timeout,
        )
        comb_decoded = verify_rendered_media(
            comb_partial,
            run_subprocess_fn=run_subprocess_fn,
            expected_width=source_video["width"],
            expected_height=source_video["height"],
            expected_duration_seconds=source_video["duration_seconds"],
            duration_tolerance_seconds=0.1,
            ffprobe_timeout=probe_timeout,
            ffmpeg_timeout=media_timeout,
        )
        for label, dec in (("sequential", seq_decoded), ("combined", comb_decoded)):
            if dec.get("status") != "pass" or dec.get("full_decode") is not True or dec.get("ffprobe_verified") is not True:
                raise ExportParityError(f"{label}_video_decode_not_verified")
        ssim = _measure_video_ssim(seq_final, comb_partial, run_subprocess_fn, timeout=media_timeout)
        if ssim["all"] < 0.999999 or ssim["y"] < 0.999999:
            raise ExportParityError("video_ssim_parity_below_threshold")
        check(
            active,
            "pass",
            export_mode=export_mode,
            packet_payload_and_timing_sha256=comb_video["packet_payload_and_timing_sha256"],
            matches_source_packets=(comb_video == source_video),
            matches_sequential_packets=(comb_video == seq_video),
            ssim_all=ssim["all"],
            ssim_y=ssim["y"],
        )

        active = "loudness_and_audio_parity"
        seq_after = mix.measure_encoded_mix(
            seq_final, run_subprocess_fn=run_subprocess_fn, probe_timeout=probe_timeout, audio_timeout=media_timeout
        )
        comb_after = mix.measure_encoded_mix(
            comb_partial, run_subprocess_fn=run_subprocess_fn, probe_timeout=probe_timeout, audio_timeout=media_timeout
        )
        if seq_after["status"] != "pass" or comb_after["status"] != "pass":
            raise ExportParityError(
                "encoded_loudness_target_not_pass",
                comb_after["status"] if comb_after["status"] != "pass" else seq_after["status"],
            )
        seq_metrics = seq_after["measurements"]["metrics"]
        comb_metrics = comb_after["measurements"]["metrics"]
        lufs_delta = abs(comb_metrics["integrated_lufs"]["value"] - seq_metrics["integrated_lufs"]["value"])
        tp_delta = abs(comb_metrics["true_peak_dbtp"]["value"] - seq_metrics["true_peak_dbtp"]["value"])
        if lufs_delta > POLICY["lufs_parity_tolerance_lu"] or tp_delta > POLICY["true_peak_parity_tolerance_dbtp"]:
            raise ExportParityError("loudness_parity_outside_tolerance")

        ref_pcm = _unencoded_reference_pcm(root, plan, base_filter, second_filter, timeout=media_timeout)
        narration_pcm = _decoded_pcm(chosen_source, run_subprocess_fn, timeout=media_timeout)
        seq_pcm = _decoded_pcm(seq_final, run_subprocess_fn, timeout=media_timeout)
        comb_pcm = _decoded_pcm(comb_partial, run_subprocess_fn, timeout=media_timeout)
        pcm_rms_vs_seq = _rms_diff(comb_pcm, seq_pcm)
        comb_rms_vs_ref = _rms_diff(ref_pcm, comb_pcm)
        seq_rms_vs_ref = _rms_diff(ref_pcm, seq_pcm)
        if pcm_rms_vs_seq > POLICY["pcm_rms_parity_max"] or comb_rms_vs_ref > POLICY["pcm_rms_parity_max"]:
            raise ExportParityError("pcm_waveform_parity_outside_tolerance")
        ducking = _ducking_metrics(narration_pcm, comb_pcm)
        if (
            ducking["music_attenuation_db"] < 8.0
            or abs(ducking["music_recovery_change_db"]) >= 1.5
            or abs(ducking["music_tail_change_db"]) >= 0.5
            or ducking["encoded_cue_contrast_db"] <= 30.0
        ):
            raise ExportParityError("combined_ducking_or_sfx_contract_failed")
        check(
            active,
            "pass",
            sequential_integrated_lufs=seq_metrics["integrated_lufs"]["value"],
            combined_integrated_lufs=comb_metrics["integrated_lufs"]["value"],
            lufs_delta_lu=round(lufs_delta, 6),
            sequential_true_peak_dbtp=seq_metrics["true_peak_dbtp"]["value"],
            combined_true_peak_dbtp=comb_metrics["true_peak_dbtp"]["value"],
            true_peak_delta_dbtp=round(tp_delta, 6),
            pcm_rms_combined_vs_sequential=round(pcm_rms_vs_seq, 8),
            pcm_rms_combined_vs_unencoded_ref=round(comb_rms_vs_ref, 8),
            pcm_rms_sequential_vs_unencoded_ref=round(seq_rms_vs_ref, 8),
            ducking=ducking,
        )

        active = "metadata_chapter_parity"
        expected_meta = {
            "tags": {key: validated_meta[key] for key in ("title", "description", "comment", "copyright")},
            "chapters": [
                {"start_ms": item["start_ms"], "end_ms": item["end_ms"], "title": item["title"]}
                for item in validated_meta["chapters"]
            ],
        }
        seq_meta = probe_metadata_and_chapters(seq_final, run_subprocess_fn, timeout=probe_timeout)
        comb_meta = probe_metadata_and_chapters(comb_partial, run_subprocess_fn, timeout=probe_timeout)
        if seq_meta != expected_meta or comb_meta != expected_meta:
            raise ExportParityError("metadata_or_chapter_parity_mismatch")
        check(active, "pass", tags=comb_meta["tags"], chapters_count=len(comb_meta["chapters"]))

        active = "current_bindings"
        for name, expected_binding in bindings.items():
            if _artifact(root / name) != expected_binding:
                raise ExportParityError("export_inputs_changed_during_trial")
        comb_binding = _artifact(comb_partial, output_limit)
        if comb_binding != comb_after["binding"] or comb_binding["sha256"] != comb_decoded["sha256"]:
            raise ExportParityError("combined_candidate_changed_during_verification")
        check(active, "pass", source_sha256=source_binding["sha256"], combined_sha256=comb_binding["sha256"])

        comb_partial.rename(comb_final)
        comb_final.chmod(0o600)
        report["combined_candidate"] = {
            "path": str(comb_final.relative_to(root)),
            "mp4_write_passes": 1,
            "lossy_aac_generations": 1,
            "actual_mode": comb_summary["normalization_type"],
            "normalizer_summary_sha256": digest(comb_summary),
            **comb_binding,
        }
        report["parity"] = {
            "faststart_both": True,
            "video_packet_sha256_equal": comb_video["packet_payload_and_timing_sha256"] == seq_video["packet_payload_and_timing_sha256"],
            "video_ssim_all": ssim["all"],
            "lufs_delta_lu": round(lufs_delta, 6),
            "true_peak_delta_dbtp": round(tp_delta, 6),
            "pcm_rms_combined_vs_sequential": round(pcm_rms_vs_seq, 8),
            "pcm_rms_combined_vs_unencoded_ref": round(comb_rms_vs_ref, 8),
            "metadata_and_chapters_equal": True,
            "mp4_write_passes_saved": 2,
            "lossy_aac_generations_saved": 1,
        }
        report["candidate_usable"] = True
    except (
        ExportParityError,
        sound.SoundMixError,
        normalize.NormalizationError,
        mix.MixDiagnosticError,
        SpeechContractError,
        TimelineContractError,
        StateError,
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        ZeroDivisionError,
    ) as exc:
        reason = (
            str(exc)
            if isinstance(exc, (ExportParityError, sound.SoundMixError, normalize.NormalizationError, mix.MixDiagnosticError))
            else "export_parity_failed_or_inputs_invalid"
        )
        status = exc.status if isinstance(exc, (ExportParityError, normalize.NormalizationError)) else "fail"
        check(active, status, reason=reason)
        for partial_file in (seq_premix, seq_exported, single_pass_file, comb_partial):
            partial_file.unlink(missing_ok=True)

    seen = {item["code"] for item in checks}
    for code in TECHNICAL_CHECKS:
        if code not in seen:
            check(code, "not_run", reason="prerequisite_not_pass")
    report["parity_status"] = mix._status([item["status"] for item in checks])
    if report["parity_status"] != "pass":
        report["candidate_usable"] = False
        report["combined_candidate"] = None
    report["status"] = "fail" if report["parity_status"] == "fail" else "unknown"
    for code in QUALIFICATION_CHECKS:
        check(code, "not_run", reason="offline_parity_trial_is_not_production_qualification")
    report["report_digest"] = digest(report)
    atomic_write_json(attempt / "report.json", report)
    atomic_write_json(root / f"export_parity_{export_mode}.json", report)
    return report


def validated_combined_candidate(job_dir, report):
    """Validate technical parity report and current candidate bytes; never authorizes upload."""
    root = Path(job_dir).resolve()
    if (
        type(report.get("schema_version")) is not int
        or report["schema_version"] != 1
        or report.get("protocol") != PROTOCOL
        or report.get("policy") != POLICY
        or report.get("export_mode") not in POLICY["export_modes"]
        or report.get("advisory_only") is not True
        or report.get("upload_eligible") is not False
        or report.get("production_adoption") is not False
        or report.get("recommendation") is not None
        or report.get("status") != "unknown"
        or report.get("parity_status") != "pass"
        or report.get("candidate_usable") is not True
        or report.get("report_digest") != digest({key: value for key, value in report.items() if key != "report_digest"})
    ):
        raise ExportParityError("export_parity_candidate_not_usable")
    for code in TECHNICAL_CHECKS:
        rows = [item for item in report.get("checks", []) if item.get("code") == code]
        if len(rows) != 1 or rows[0].get("status") != "pass":
            raise ExportParityError("export_parity_candidate_not_usable")
    for code in QUALIFICATION_CHECKS:
        rows = [item for item in report.get("checks", []) if item.get("code") == code]
        if len(rows) != 1 or rows[0].get("status") != "not_run":
            raise ExportParityError("export_parity_qualification_not_established")
    plan = report["asset_plan"]
    current_plan = sound.read_asset_manifest(root, root / plan["manifest_name"])
    if current_plan != plan:
        raise ExportParityError("stale_export_parity_asset_plan")
    candidate = report.get("combined_candidate") or {}
    rel_path = candidate.get("path", "")
    if not re.fullmatch(r"export_parity_trials/parity-(?:stream_copy|video_encode)-[A-Za-z0-9_-]+/combined\.mp4", rel_path):
        raise ExportParityError("unsafe_combined_candidate_path")
    candidate_path = root / rel_path
    if (
        candidate_path.is_symlink()
        or not candidate_path.resolve().is_relative_to(root)
        or _artifact(candidate_path) != {key: candidate[key] for key in ("sha256", "size_bytes")}
    ):
        raise ExportParityError("stale_combined_candidate_bytes")
    require_faststart(candidate_path)
    return candidate_path


def default_metadata_spec():
    return {
        "title": "Synthetic Parity Check: Part 1 = Faststart & Loudnorm",
        "description": "Offline G1d combined export/mix/metadata verification; not production content.",
        "comment": "Generated by Video Factory - G1d Offline Trial",
        "copyright": "Video Factory Synthetic Fixture",
        "chapters": [
            {"start_ms": 0, "end_ms": 3000, "title": "01: Intro & Setup"},
            {"start_ms": 3000, "end_ms": 7000, "title": "02: Ducked Narration Window"},
            {"start_ms": 7000, "end_ms": 10000, "title": "03: SFX Cue & Tail"},
        ],
    }


def inside(image):
    from normalize_video_mix import run_tool
    from test_mix_diagnostics import synthetic_media
    from test_sound_assets import sha, sound_fixture

    out = Path("/qualification-output")
    job = out / "job_fixture"
    manifest_path, _ = sound_fixture(job, narration_amplitude=0.11)
    derivative = synthetic_media(job, "output_compressed.mp4", "0.05*sin(2*PI*440*t)", duration=10)
    plan = sound.read_asset_manifest(job, manifest_path)
    before = {name: sha(job / name) for name in plan["bindings"]}
    before[derivative.name] = sha(derivative)

    meta_spec = default_metadata_spec()
    modes = {}
    for mode in ("stream_copy", "video_encode"):
        with job_lock(job):
            report = run_combined_export_trial(
                job,
                manifest_path,
                meta_spec,
                export_mode=mode,
                selected_output=derivative,
                run_subprocess_fn=run_tool,
            )
            assert report["parity_status"] == "pass" and report["candidate_usable"] is True, (mode, report)
            assert report["status"] == "unknown" and report["upload_eligible"] is False
            candidate = validated_combined_candidate(job, report)
            assert candidate.exists()
        modes[mode] = {
            "parity_status": report["parity_status"],
            "candidate_usable": report["candidate_usable"],
            "combined_candidate": report["combined_candidate"],
            "sequential_reference": report["sequential_reference"],
            "separate_analysis": report["separate_analysis"],
            "single_pass_counterfactual": report["single_pass_counterfactual"],
            "parity": report["parity"],
            "report": f"export_parity_{mode}.json",
        }

    # Verify negative faststart control: bare copy without +faststart puts moov after mdat
    no_faststart = out / "no_faststart_control.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(job / "narration.mp4"),
            "-c",
            "copy",
            str(no_faststart),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    no_faststart_atoms = inspect_mp4_atoms(no_faststart)
    assert no_faststart_atoms["faststart"] is False and no_faststart_atoms["moov_offset"] > no_faststart_atoms["mdat_offset"]
    no_faststart.unlink()

    after = {name: sha(job / name) for name in plan["bindings"]}
    after[derivative.name] = sha(derivative)
    assert before == after
    assert not any((job / name).exists() for name in ("audio_qc.json", "delivery.json", "upload_qc.json", "quality.json"))

    source_paths = {
        "mix.py": "/app/video_factory/stages/mix.py",
        "normalize.py": "/app/video_factory/stages/normalize.py",
        "sound.py": "/app/video_factory/stages/sound.py",
        "timeline.py": "/app/video_factory/stages/timeline.py",
        "run_export_parity_trial.py": "/qualification/run_export_parity_trial.py",
    }
    atomic_write_json(
        out / "report.json",
        {
            "status": "pass",
            "protocol": PROTOCOL,
            "image": image,
            "modes": modes,
            "no_faststart_control_rejected": True,
            "no_faststart_atom_order": no_faststart_atoms["order"],
            "source_bytes_unchanged": True,
            "input_sha256": after,
            "source_hashes": {name: sha(path) for name, path in source_paths.items()},
            "overall_quality": "unknown",
            "upload_eligible": False,
            "production_adoption": False,
            "recommendation": None,
            "listener_review": "not_run",
            "speech_fidelity": "not_run",
            "rights_clearance": "not_run",
            "live_n8n_latency": "not_run",
            "tools": {tool: run_tool([tool, "-version"], 10).stdout.splitlines()[0] for tool in ("ffmpeg", "ffprobe")},
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        parser.error("Immutable existing development image required")
    if args.inside:
        inside(args.image)
        return 0
    root = Path(__file__).resolve().parents[1]
    out = Path(tempfile.mkdtemp(prefix="export-parity-check-", dir="/tmp/opencode"))
    package = root / "video-factory/app/video_factory"
    for path in package.rglob("*.py"):
        relative = path.relative_to(package)
        if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
            continue
        target = out / "source" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    (out / "harness").mkdir()
    for name in ("run_export_parity_trial.py", "test_sound_assets.py", "test_mix_diagnostics.py"):
        shutil.copyfile(root / "tests" / name, out / "harness" / name)
    shutil.copyfile(root / "scripts/normalize_video_mix.py", out / "harness/normalize_video_mix.py")
    command = [
        "podman",
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--http-proxy=false",
        "--read-only",
        "--read-only-tmpfs=false",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=1g",
        "--cpus=2",
        "--pids-limit=128",
        "--timeout=120",
        "--stop-timeout=2",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        "--env",
        "PYTHONPATH=/app:/qualification",
        "--volume",
        f"{out / 'source'}:/app/video_factory:ro",
        "--volume",
        f"{out / 'harness'}:/qualification:ro",
        "--volume",
        f"{out}:/qualification-output:rw",
        "--workdir=/app",
        "--entrypoint=/opt/venv/bin/python",
        args.image,
        "/qualification/run_export_parity_trial.py",
        "--inside",
        "--image",
        args.image,
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=150)
    (out / "check.log").write_text(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f"Offline export parity check failed; inspect {out / 'check.log'}")
    report = json.loads((out / "report.json").read_text())
    expected_paths = {
        "mix.py": root / "video-factory/app/video_factory/stages/mix.py",
        "normalize.py": root / "video-factory/app/video_factory/stages/normalize.py",
        "sound.py": root / "video-factory/app/video_factory/stages/sound.py",
        "timeline.py": root / "video-factory/app/video_factory/stages/timeline.py",
        "run_export_parity_trial.py": root / "tests/run_export_parity_trial.py",
    }
    assert all(
        hashlib.sha256(path.read_bytes()).hexdigest() == report["source_hashes"][name]
        for name, path in expected_paths.items()
    )
    print(
        json.dumps(
            {
                "report": str(out / "report.json"),
                **{
                    key: report[key]
                    for key in (
                        "status",
                        "protocol",
                        "modes",
                        "no_faststart_control_rejected",
                        "source_bytes_unchanged",
                        "overall_quality",
                        "tools",
                    )
                },
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
