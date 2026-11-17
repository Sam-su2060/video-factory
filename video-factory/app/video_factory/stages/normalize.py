"""Opt-in offline two-pass candidate generation. Never selects a delivery file."""
from copy import deepcopy
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

from ..providers.tts import SpeechContractError, file_artifact
from ..state import StateError, atomic_write_json, digest, read_json
from . import mix
from .timeline import TimelineContractError, verify_rendered_media

VERSION = "offline-normalization-v1"
MAX_MEDIA_BYTES = 2 * 1024**3
DELIVERABLE_FILENAMES = ("output.mp4", "output_with_music.mp4", "output_compressed.mp4", "output_youtube.mp4")
VOLATILE_MUXER_TAGS = frozenset({"major_brand", "minor_version", "compatible_brands", "encoder"})
POLICY = {"scope": "offline_candidate_only", "target_lufs": -14, "normalizer_true_peak_dbtp": -3,
          "encoded_true_peak_dbtp_max": -1, "target_lra_lu": 11, "offset_db": 0,
          "sample_rate_hz": 48000, "audio_codec": "aac", "audio_bitrate": "192k",
          "requested_linear": True, "allow_recorded_dynamic_fallback": True, "encode_attempts": 1,
          "minimum_free_bytes": 5 * 1024**3}
TECHNICAL_CHECKS = ("source_binding", "tools", "video_manifest", "first_pass", "second_pass",
                    "video_continuity", "encoded_decode", "encoded_audio_targets", "container_metadata", "current_bindings")


class NormalizationError(ValueError):
    def __init__(self, code, status="fail"):
        super().__init__(code)
        self.status = status if status in {"fail", "unknown", "not_run"} else "fail"


def _artifact(path):
    data = file_artifact(path)
    return {key: data[key] for key in ("sha256", "size_bytes")}


def _run(command, runner, timeout, limit=256 * 1024):
    result = runner(command, timeout)
    if result.returncode != 0:
        raise NormalizationError(command[0] + "_failed")
    if (not isinstance(result.stdout, str) or not isinstance(result.stderr, str) or
            len((result.stdout + result.stderr).encode()) > limit):
        raise NormalizationError("normalization_output_limit")
    return result


def second_pass_filter(first):
    """Only current finite full-programme INPUT measurements enter the filter."""
    for code in ("audio_stream", "full_audio_decode", "input_statistics", "programme_applicability", "current_binding"):
        rows = [item for item in first.get("checks", []) if item.get("code") == code]
        if len(rows) != 1 or rows[0].get("status") != "pass":
            raise NormalizationError("first_pass_not_applicable", "fail" if any(row.get("status") == "fail" for row in rows) else "unknown")
    stream = next(item["evidence"] for item in first["checks"] if item["code"] == "audio_stream")
    if stream["channels"] not in {1, 2}:
        raise NormalizationError("normalization_channel_policy_unqualified", "unknown")
    measurements = first.get("measurements") or {}
    if measurements.get("method") != "ffmpeg_loudnorm_input_stats" or measurements.get("filter") != mix.FILTER:
        raise NormalizationError("unbound_first_pass_measurement")
    params = {}
    for key, name, low, high in (("measured_I", "integrated_lufs", -99, 0), ("measured_TP", "true_peak_dbtp", -99, 99),
                                ("measured_LRA", "loudness_range_lu", 0, 99), ("measured_thresh", "relative_threshold_lufs", -99, 0)):
        metric = measurements["metrics"][name]
        value = metric.get("value")
        if metric.get("status") != "pass" or type(value) not in {int, float} or not math.isfinite(value) or not low <= value <= high:
            raise NormalizationError("first_pass_outside_normalizer_bounds", "unknown")
        params[key] = format(value, ".6f")
    return "loudnorm=I=-14:TP=-3:LRA=11:offset=0:linear=true:dual_mono=false:print_format=json:" + ":".join(f"{key}={value}" for key, value in params.items())


def video_manifest(path, runner, timeout):
    result = _run(["ffprobe", "-protocol_whitelist", "file,pipe", "-f", "mov", "-v", "error", "-select_streams", "v", "-show_packets", "-show_data_hash", "sha256",
        "-read_intervals", "%+#19801", "-show_entries",
        "stream=codec_name,width,height,time_base,nb_frames,r_frame_rate,duration:packet=pts,dts,duration,data_hash", "-of", "json", str(path)],
        runner, timeout, limit=8 * 1024 * 1024)
    data = json.loads(result.stdout)
    streams, packets = data.get("streams", []), data.get("packets", [])
    if len(streams) != 1:
        raise NormalizationError("ambiguous_or_missing_video")
    stream = streams[0]
    frames, width, height = int(stream["nb_frames"]), int(stream["width"]), int(stream["height"])
    duration = float(stream["duration"])
    if (stream["codec_name"] != "h264" or Fraction(stream["r_frame_rate"]) != 30 or not 1 <= frames <= 19800 or
            len(packets) != frames or not 1 <= width <= 3840 or not 1 <= height <= 2160 or
            not math.isfinite(duration) or not 0 < duration <= 660):
        raise NormalizationError("unsupported_video_manifest")
    time_base = Fraction(stream["time_base"])
    normalized = []
    for packet in packets:
        times = {key: Fraction(int(packet[key])) * time_base for key in ("pts", "dts", "duration")}
        if (not 0 <= times["pts"] <= 660 or not -1 <= times["dts"] <= 660 or not 0 <= times["duration"] <= 1 or
                not re.fullmatch(r"SHA256:[0-9a-fA-F]{64}", packet["data_hash"])):
            raise NormalizationError("invalid_video_packet")
        normalized.append({**{key: str(value) for key, value in times.items()}, "sha256": packet["data_hash"].lower()})
    return {"codec": "h264", "width": width, "height": height, "fps": 30, "frames": frames,
            "duration_seconds": duration, "packet_payload_and_timing_sha256": digest(normalized)}


def inspect_mp4_faststart(path):
    """Walk top-level ISO BMFF boxes and require moov to precede mdat."""
    target = Path(path)
    if target.is_symlink() or not target.is_file():
        raise NormalizationError("unsafe_mp4_faststart_target")
    total_size = target.stat().st_size
    if total_size < 16 or total_size > MAX_MEDIA_BYTES:
        raise NormalizationError("invalid_mp4_container_size")
    atoms, offset = [], 0
    with target.open("rb") as stream:
        while offset < total_size:
            if total_size - offset < 8:
                raise NormalizationError("truncated_mp4_box_header")
            header = stream.read(8)
            size32, raw_type = struct.unpack(">I4s", header)
            try:
                box_type = raw_type.decode("ascii")
            except UnicodeDecodeError as exc:
                raise NormalizationError("invalid_mp4_box_type") from exc
            if not re.fullmatch(r"[A-Za-z0-9 ]{4}", box_type):
                raise NormalizationError("invalid_mp4_box_type")
            header_size = 8
            if size32 == 1:
                if total_size - offset < 16:
                    raise NormalizationError("truncated_mp4_largesize_header")
                box_size = struct.unpack(">Q", stream.read(8))[0]
                header_size = 16
            elif size32 == 0:
                box_size = total_size - offset
            else:
                box_size = size32
            if box_size < header_size or offset + box_size > total_size:
                raise NormalizationError("corrupt_mp4_box_bounds")
            atoms.append({"type": box_type, "offset": offset, "size": box_size})
            offset += box_size
            stream.seek(offset)
            if len(atoms) > 64:
                raise NormalizationError("excessive_top_level_mp4_boxes")
    if offset != total_size or not atoms or atoms[0]["type"] != "ftyp":
        raise NormalizationError("missing_ftyp_header")
    moov = [atom["offset"] for atom in atoms if atom["type"] == "moov"]
    mdat = [atom["offset"] for atom in atoms if atom["type"] == "mdat"]
    if len(moov) != 1 or len(mdat) != 1:
        raise NormalizationError("ambiguous_or_missing_moov_mdat")
    if moov[0] >= mdat[0]:
        raise NormalizationError("candidate_missing_faststart_moov")
    return {"order": [atom["type"] for atom in atoms], "moov_offset": moov[0], "mdat_offset": mdat[0], "faststart": True}


def probe_metadata_and_chapters(path, runner, timeout):
    """Extract normalized format tags (excluding volatile muxer tags) and chapters."""
    result = _run(["ffprobe", "-protocol_whitelist", "file,pipe", "-f", "mov", "-v", "error",
        "-show_entries", "format_tags:chapter=start_time,end_time:chapter_tags", "-of", "json", str(path)], runner, timeout)
    payload = json.loads(result.stdout or "{}")
    raw_tags = (payload.get("format") or {}).get("tags") or {}
    tags = {str(key): str(value) for key, value in sorted(raw_tags.items()) if str(key) not in VOLATILE_MUXER_TAGS}
    chapters = []
    for item in payload.get("chapters") or []:
        chapter_tags = {str(key): str(value) for key, value in sorted(((item.get("tags") or {}).items()))}
        chapters.append({"start_ms": int(round(float(item["start_time"]) * 1000)),
                         "end_ms": int(round(float(item["end_time"]) * 1000)), "tags": chapter_tags})
    return {"tags": tags, "chapters": chapters}


def normalize_final_mix(job_dir, source_path, *, run_subprocess_fn, probe_timeout=120, media_timeout=180):
    """Caller holds the job lease. Original/default outputs are never overwritten.

    One encode only; failed/uncertain candidates remain unadvertised. Reports and
    older accepted attempts survive. No server flags, production graders or asset
    rights are enabled by this local candidate-generation contract.
    """
    raw_root = Path(job_dir)
    if raw_root.is_symlink() or not raw_root.is_dir():
        raise NormalizationError("unsafe_normalization_job")
    root, source = raw_root.resolve(), Path(source_path)
    checks, tools = [], {}
    report = {"schema_version": 1, "normalizer_version": VERSION, "policy": deepcopy(POLICY),
              "advisory_only": True, "status": "unknown", "normalization_status": "not_run", "upload_eligible": False,
              "candidate_usable": False, "candidate": None, "source": None, "first_pass": None, "second_pass": None,
              "remeasurement": None, "checks": checks, "tools": tools}
    parent = root / "normalizations"
    if parent.is_symlink():
        raise NormalizationError("unsafe_normalization_directory")
    parent.mkdir(mode=0o700, exist_ok=True)
    attempt = Path(tempfile.mkdtemp(prefix="mix-", dir=parent))
    report["attempt"] = str(attempt.relative_to(root))
    partial, final = attempt / "candidate.part.mp4", attempt / "normalized.mp4"

    def check(code, status, **evidence):
        checks.append({"code": code, "status": status, "evidence": evidence})

    active = "source_binding"
    try:
        if (source.is_symlink() or source.resolve().parent != root or
                not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4", source.name) or source.stat().st_size > MAX_MEDIA_BYTES):
            raise NormalizationError("unsafe_or_oversized_normalization_source")
        binding = _artifact(source)
        report["source"] = {"name": source.name, **binding}
        if shutil.disk_usage(root).free < max(POLICY["minimum_free_bytes"], binding["size_bytes"] + 128 * 1024**2):
            raise NormalizationError("normalization_storage_floor")
        check(active, "pass", **binding)
        active = "tools"
        for tool in ("ffmpeg", "ffprobe"):
            tools[tool] = _run([tool, "-version"], run_subprocess_fn, 10).stdout.splitlines()[0][:300]
        check(active, "pass", **tools)
        active = "video_manifest"
        source_video = video_manifest(source, run_subprocess_fn, probe_timeout)
        report["source_video"] = source_video
        check(active, "pass", **source_video)
        active = "first_pass"
        first = mix.measure_encoded_mix(source, run_subprocess_fn=run_subprocess_fn, probe_timeout=probe_timeout, audio_timeout=media_timeout)
        report["first_pass"] = first
        if first["binding"] != binding or _artifact(source) != binding:
            raise NormalizationError("normalization_source_changed")
        audio_filter = second_pass_filter(first)
        check(active, "pass", measurement_digest=digest(first), source_sha256=binding["sha256"])
        active = "second_pass"
        output_limit = binding["size_bytes"] + 32 * 1024**2
        result = _run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-v", "info", "-xerror", "-err_detect", "explode",
            "-protocol_whitelist", "file,pipe", "-f", "mov", "-i", str(source), "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-af", audio_filter,
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-map_metadata", "0", "-map_chapters", "0",
            "-movflags", "+faststart", "-fs", str(output_limit), "-progress", "pipe:1", "-n", str(partial)], run_subprocess_fn, media_timeout)
        completed = mix.completed_audio_seconds(result.stdout)
        if abs(completed - source_video["duration_seconds"]) > .1:
            raise NormalizationError("normalization_encode_incomplete")
        summary = mix.parse_loudnorm_record(result.stderr)
        report["second_pass"] = {"filter": audio_filter, "actual_mode": summary["normalization_type"], "requested_linear": True,
            "normalizer_summary_sha256": digest(summary), "output_statistics_used_for_acceptance": False, "completed_seconds": completed,
            "first_pass_sha256": digest(first), "source_sha256": binding["sha256"], "encode_attempts": 1}
        if _artifact(partial)["size_bytes"] > output_limit:
            raise NormalizationError("normalization_output_size_limit")
        check(active, "pass", actual_mode=summary["normalization_type"], completed_seconds=completed)
        active = "video_continuity"
        output_video = video_manifest(partial, run_subprocess_fn, probe_timeout)
        if output_video != source_video:
            raise NormalizationError("video_packets_or_timing_changed")
        check(active, "pass", **output_video)
        active = "encoded_decode"
        decoded = verify_rendered_media(partial, run_subprocess_fn=run_subprocess_fn,
            expected_width=source_video["width"], expected_height=source_video["height"],
            expected_duration_seconds=source_video["duration_seconds"], duration_tolerance_seconds=.1,
            ffprobe_timeout=probe_timeout, ffmpeg_timeout=media_timeout)
        if decoded.get("status") != "pass" or decoded.get("full_decode") is not True or decoded.get("ffprobe_verified") is not True:
            raise NormalizationError("encoded_decode_not_verified")
        report["encoded_verification"] = {key: value for key, value in decoded.items() if key != "path"}
        check(active, "pass", full_video_audio_decode=True, sha256=decoded["sha256"])
        active = "encoded_audio_targets"
        after = mix.measure_encoded_mix(partial, run_subprocess_fn=run_subprocess_fn, probe_timeout=probe_timeout, audio_timeout=media_timeout)
        report["remeasurement"] = after
        if after["status"] != "pass":
            raise NormalizationError("encoded_normalization_target_not_pass", after["status"])
        check(active, "pass", measurement_digest=digest(after), targets=deepcopy(mix.POLICY))
        active = "container_metadata"
        faststart_info = inspect_mp4_faststart(partial)
        source_metadata = probe_metadata_and_chapters(source, run_subprocess_fn, probe_timeout)
        output_metadata = probe_metadata_and_chapters(partial, run_subprocess_fn, probe_timeout)
        if output_metadata != source_metadata:
            raise NormalizationError("metadata_or_chapters_changed")
        report["container_metadata"] = {**output_metadata, "faststart": faststart_info}
        check(active, "pass", faststart=True, tag_count=len(output_metadata["tags"]), chapter_count=len(output_metadata["chapters"]))
        active = "current_bindings"
        output_binding = _artifact(partial)
        if _artifact(source) != binding or output_binding != after["binding"] or output_binding["sha256"] != decoded["sha256"]:
            raise NormalizationError("normalization_source_or_candidate_changed")
        check(active, "pass", source_sha256=binding["sha256"], output_sha256=output_binding["sha256"])
        partial.rename(final)
        final.chmod(0o600)
        report["candidate"] = {"path": str(final.relative_to(root)), **output_binding}
        report["candidate_usable"] = True
    except (NormalizationError, mix.MixDiagnosticError, SpeechContractError, TimelineContractError, OSError, StateError,
            subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError, IndexError, ZeroDivisionError) as exc:
        reason = str(exc) if isinstance(exc, (NormalizationError, mix.MixDiagnosticError)) else "normalization_failed_or_inputs_invalid"
        check(active, exc.status if isinstance(exc, (NormalizationError, mix.MixDiagnosticError)) else "fail", reason=reason)
        partial.unlink(missing_ok=True)  # Only this unique attempt's incomplete candidate.
    seen = {item["code"] for item in checks}
    for code in TECHNICAL_CHECKS:
        if code not in seen:
            check(code, "not_run", reason="prerequisite_not_pass")
    report["normalization_status"] = mix._status([item["status"] for item in checks])
    report["status"] = "fail" if report["normalization_status"] == "fail" else "unknown"
    for code in ("production_audio_qualification", "speech_fidelity", "rights_clearance", "listener_review", "ocr_phone_operator_review", "normalization_effects_review"):
        check(code, "not_run", reason="technical_candidate_is_not_qualification")
    report["report_digest"] = digest(report)
    atomic_write_json(attempt / "report.json", report)
    atomic_write_json(root / "normalization.json", report)
    return report


def validated_candidate(job_dir, report):
    """Current technical usability only; never publishing/qualification admission."""
    root = Path(job_dir).resolve()
    if (report.get("normalizer_version") != VERSION or report.get("policy") != POLICY or report.get("candidate_usable") is not True or
            report.get("normalization_status") != "pass" or report.get("advisory_only") is not True or report.get("upload_eligible") is not False or
            report.get("status") != "unknown" or report.get("report_digest") != digest({key: value for key, value in report.items() if key != "report_digest"})):
        raise NormalizationError("normalization_candidate_not_usable")
    for code in TECHNICAL_CHECKS:
        rows = [item for item in report["checks"] if item["code"] == code]
        if len(rows) != 1 or rows[0]["status"] != "pass":
            raise NormalizationError("normalization_candidate_not_usable")
    source = report["source"]
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4", source["name"]):
        raise NormalizationError("unsafe_normalization_source")
    output = report["candidate"]
    if not re.fullmatch(r"normalizations/mix-[A-Za-z0-9_-]+/normalized\.mp4", output["path"]):
        raise NormalizationError("unsafe_normalization_candidate")
    for path, binding in ((root / source["name"], source), (root / output["path"], output)):
        if not path.resolve().is_relative_to(root) or _artifact(path) != {key: binding[key] for key in ("sha256", "size_bytes")}:
            raise NormalizationError("stale_normalization_candidate")
    return root / output["path"]


def discover_intended_deliverables(job_dir, expected_names=None):
    """Resolve every intended job-local MP4 deliverable without following symlinks."""
    raw_root = Path(job_dir)
    if raw_root.is_symlink() or not raw_root.is_dir():
        raise NormalizationError("unsafe_normalization_job")
    root = raw_root.resolve()
    ordered = []
    if expected_names is not None:
        ordered = [str(name) for name in expected_names]
    else:
        for name in DELIVERABLE_FILENAMES:
            candidate = root / name
            if candidate.is_symlink():
                raise NormalizationError("unsafe_deliverable_symlink")
            if candidate.exists():
                ordered.append(name)
        status = read_json(root / "status.json")
        if status:
            declared = []
            for key in ("output_path", "compressed_output_path", "youtube_output_path"):
                raw_val = status.get(key)
                if isinstance(raw_val, str) and raw_val.strip():
                    declared.append(Path(raw_val.strip()).name)
            if status.get("youtube_exported") is True:
                declared.append("output_youtube.mp4")
            for name in declared:
                if name not in ordered:
                    ordered.append(name)
    if not ordered or len(ordered) > len(DELIVERABLE_FILENAMES) or len(set(ordered)) != len(ordered):
        raise NormalizationError("invalid_or_empty_deliverable_set")
    paths = []
    for name in ordered:
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4", name):
            raise NormalizationError("unsafe_or_oversized_normalization_source")
        target = root / name
        if target.is_symlink() or not target.is_file() or target.resolve().parent != root:
            raise NormalizationError("missing_or_unsafe_deliverable")
        paths.append(target)
    return paths


def normalize_intended_deliverables(job_dir, *, sources=None, run_subprocess_fn, probe_timeout=120, media_timeout=180):
    """Produce independent offline normalized candidates for every intended deliverable."""
    raw_root = Path(job_dir)
    if raw_root.is_symlink() or not raw_root.is_dir():
        raise NormalizationError("unsafe_normalization_job")
    root = raw_root.resolve()
    deliverable_reports = {}
    candidate_bindings = {}
    errors = []
    try:
        targets = [Path(p) for p in sources] if sources is not None else discover_intended_deliverables(root)
        if not targets or len(targets) > len(DELIVERABLE_FILENAMES):
            raise NormalizationError("invalid_or_empty_deliverable_set")
        for target in targets:
            report = normalize_final_mix(root, target, run_subprocess_fn=run_subprocess_fn,
                probe_timeout=probe_timeout, media_timeout=media_timeout)
            deliverable_reports[target.name] = {
                "attempt": report["attempt"],
                "normalization_status": report["normalization_status"],
                "candidate_usable": report["candidate_usable"],
                "source": report["source"],
                "candidate": report["candidate"],
                "second_pass": report["second_pass"],
                "remeasurement": report["remeasurement"],
                "container_metadata": report.get("container_metadata"),
                "report_digest": report["report_digest"],
            }
            if report["candidate_usable"]:
                candidate_path = validated_candidate(root, report)
                candidate_bindings[target.name] = _artifact(candidate_path)
    except (NormalizationError, mix.MixDiagnosticError, OSError, StateError, ValueError, KeyError, TypeError) as exc:
        errors.append(str(exc) if isinstance(exc, (NormalizationError, mix.MixDiagnosticError)) else "deliverable_discovery_failed")
    statuses = [item["normalization_status"] for item in deliverable_reports.values()]
    if errors or not deliverable_reports:
        overall_norm = "fail"
    else:
        overall_norm = mix._status(statuses)
    all_usable = bool(deliverable_reports) and not errors and overall_norm == "pass" and all(
        item["candidate_usable"] for item in deliverable_reports.values())
    summary = {
        "schema_version": 1,
        "normalizer_version": VERSION,
        "policy": deepcopy(POLICY),
        "advisory_only": True,
        "status": "fail" if overall_norm == "fail" else "unknown",
        "normalization_status": overall_norm,
        "upload_eligible": False,
        "listener_review": "not_run",
        "all_deliverables_usable": all_usable,
        "errors": errors,
        "deliverables": deliverable_reports,
        "candidate_bindings": candidate_bindings,
    }
    summary["report_digest"] = digest(summary)
    atomic_write_json(root / "normalization_deliverables.json", summary)
    return summary


def validated_deliverable_candidates(job_dir, summary):
    """Verify every intended deliverable has a fresh usable offline candidate."""
    root = Path(job_dir).resolve()
    if (summary.get("normalizer_version") != VERSION or summary.get("policy") != POLICY or
            summary.get("all_deliverables_usable") is not True or summary.get("normalization_status") != "pass" or
            summary.get("advisory_only") is not True or summary.get("upload_eligible") is not False or
            summary.get("status") != "unknown" or summary.get("listener_review") != "not_run" or
            summary.get("report_digest") != digest({k: v for k, v in summary.items() if k != "report_digest"})):
        raise NormalizationError("deliverable_normalization_not_usable")
    deliverables = summary.get("deliverables") or {}
    if not deliverables:
        raise NormalizationError("deliverable_normalization_not_usable")
    verified = {}
    for name, item in deliverables.items():
        attempt_report = read_json(root / item["attempt"] / "report.json")
        if attempt_report.get("report_digest") != item.get("report_digest"):
            raise NormalizationError("stale_deliverable_normalization_report")
        candidate = validated_candidate(root, attempt_report)
        if _artifact(candidate) != (summary.get("candidate_bindings") or {}).get(name):
            raise NormalizationError("stale_deliverable_candidate_binding")
        verified[name] = candidate
    return verified
