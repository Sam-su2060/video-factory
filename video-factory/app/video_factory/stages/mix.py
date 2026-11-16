"""Read-only final encoded mix diagnostics, never an audio qualification grader."""
from copy import deepcopy
from decimal import Decimal
import json
import math
from pathlib import Path
import re
import subprocess

from ..providers.tts import SpeechContractError, file_artifact
from ..state import MAX_BOUNDED_JSON_DEPTH, atomic_write_json, digest, parse_bounded_json

VERSION = "mix-diagnostics-v1"
FILTER = "loudnorm=I=-14:TP=-1:LRA=11:linear=false:dual_mono=false:print_format=json"
POLICY = {"scope": "final_encoded_programme_mix", "integrated_lufs_min": -15, "integrated_lufs_max": -13,
          "true_peak_dbtp_max": -1, "minimum_programme_seconds": 3, "maximum_programme_seconds": 660,
          "channel_policy": "encoded_channels_without_dual_mono_or_platform_gain",
          "boundary_policy": "entire_reported_rounding_interval_must_satisfy_target"}
STAT_KEYS = {"input_i", "input_tp", "input_lra", "input_thresh", "output_i", "output_tp", "output_lra",
             "output_thresh", "normalization_type", "target_offset"}
FILE_CHECKS = ("audio_stream", "full_audio_decode", "input_statistics", "programme_applicability", "integrated_loudness", "true_peak", "current_binding")
MAX_LOG_BYTES = 256 * 1024


class MixDiagnosticError(ValueError):
    def __init__(self, code, status="fail"):
        super().__init__(code)
        self.status = status


def _artifact(path):
    item = file_artifact(path)
    return {key: item[key] for key in ("sha256", "size_bytes")}


def _status(values):
    for state in ("fail", "unknown", "not_run"):
        if state in values:
            return state
    return "pass" if values else "unknown"


def _check(checks, code, status, **evidence):
    checks.append({"code": code, "status": status, "evidence": evidence})


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise MixDiagnosticError("duplicate_measurement_keys")
        result[key] = value
    return result


def parse_loudnorm_record(log):
    """Validate the one complete summary; never choose among ambiguous records."""
    if not isinstance(log, str) or len(log.encode()) > MAX_LOG_BYTES:
        raise MixDiagnosticError("measurement_output_limit")
    candidates = []
    for block in re.findall(r"\{[^{}]*\}", log, re.DOTALL):
        if not any('"' + key + '"' in block for key in STAT_KEYS):
            continue
        candidates.append(json.loads(block, object_pairs_hook=_strict_object))
    if len(candidates) != 1 or not isinstance(candidates[0], dict) or set(candidates[0]) != STAT_KEYS:
        raise MixDiagnosticError("missing_or_ambiguous_input_measurement")
    record = candidates[0]
    if any(not isinstance(value, str) or not 1 <= len(value) <= 80 for value in record.values()):
        raise MixDiagnosticError("invalid_measurement_value")
    if record["normalization_type"] not in {"linear", "dynamic"}:
        raise MixDiagnosticError("unsupported_measurement_format")
    return record


def parse_input_stats(log):
    """Only loudnorm INPUT measurements can satisfy the diagnostic targets."""
    record = parse_loudnorm_record(log)
    metrics = {}
    for key, name in (("input_i", "integrated_lufs"), ("input_tp", "true_peak_dbtp"),
                      ("input_lra", "loudness_range_lu"), ("input_thresh", "relative_threshold_lufs")):
        raw = record[key]
        if raw == "-inf":
            metrics[name] = {"value": None, "rounding_interval": None, "status": "unknown", "reason": "nonfinite_input_measurement"}
            continue
        if not re.fullmatch(r"-?\d{1,3}(?:\.\d{1,6})?", raw):
            raise MixDiagnosticError("invalid_measurement_value")
        number = Decimal(raw)
        if not -160 <= number <= 100 or (key == "input_lra" and number < 0):
            raise MixDiagnosticError("invalid_measurement_range")
        half_unit = Decimal(10) ** number.as_tuple().exponent / 2
        metrics[name] = {"value": float(number), "rounding_interval": [float(number - half_unit), float(number + half_unit)],
                         "status": "pass", "reason": "finite_reported_input_statistic"}
    return {"method": "ffmpeg_loudnorm_input_stats", "filter": FILTER, "input_stats_sha256": digest(record),
            "output_statistics_ignored": True, "analysis_only": True, "metrics": metrics,
            "limitations": ["Rounding intervals describe printed precision, not calibrated measurement uncertainty",
                            "Loudness/true peak do not verify speech, intelligibility, rights or short-SFX suitability"]}


def target_status(metric, minimum=None, maximum=None):
    interval = metric.get("rounding_interval")
    if not interval:
        return "unknown"
    low, high = interval
    if (minimum is None or low >= minimum) and (maximum is None or high <= maximum):
        return "pass"
    if (minimum is not None and high < minimum) or (maximum is not None and low > maximum):
        return "fail"
    return "unknown"


def _run(command, runner, timeout):
    result = runner(command, timeout)
    if result.returncode != 0:
        raise MixDiagnosticError(command[0] + "_failed")
    if not isinstance(result.stdout, str) or not isinstance(result.stderr, str) or len((result.stdout + result.stderr).encode()) > MAX_LOG_BYTES:
        raise MixDiagnosticError("measurement_output_limit")
    return result


def _audio_stream(path, runner, timeout):
    result = _run(["ffprobe", "-protocol_whitelist", "file,pipe", "-f", "mov", "-v", "error", "-select_streams", "a", "-show_entries",
        "stream=index,codec_name,sample_rate,channels,start_time,duration:format=duration", "-of", "json", str(path)], runner, timeout)
    probe = json.loads(result.stdout, object_pairs_hook=_strict_object)
    streams = probe.get("streams", [])
    if not streams:
        raise MixDiagnosticError("missing_audio_stream")
    if len(streams) != 1:
        raise MixDiagnosticError("ambiguous_audio_streams", "unknown")
    stream = streams[0]
    duration, start = float(stream["duration"]), float(stream["start_time"])
    programme_duration = float(probe["format"]["duration"])
    rate, channels = int(stream["sample_rate"]), int(stream["channels"])
    if (not all(math.isfinite(value) for value in (duration, start, programme_duration)) or
            not 0 < duration <= 660 or not 0 < programme_duration <= 660 or not 8000 <= rate <= 192000 or not 1 <= channels <= 8):
        raise MixDiagnosticError("audio_probe_bounds_exceeded")
    if abs(start) > .05 or abs(programme_duration - duration) > .1:
        raise MixDiagnosticError("audio_programme_coverage_unknown", "unknown")
    return {"stream_index": int(stream["index"]), "codec": stream["codec_name"], "sample_rate_hz": rate, "channels": channels,
            "audio_duration_seconds": duration, "programme_duration_seconds": programme_duration, "start_seconds": start}


def completed_audio_seconds(progress):
    """Require a complete machine-progress record, not headers or a zero exit."""
    current, records = {}, []
    for line in progress.splitlines():
        key, separator, value = line.partition("=")
        if not separator or key in current:
            raise MixDiagnosticError("invalid_audio_completion_record")
        current[key] = value
        if key == "progress":
            if value not in {"continue", "end"}:
                raise MixDiagnosticError("invalid_audio_completion_record")
            records.append(current)
            current = {}
    if current or not records or records[-1].get("progress") != "end" or any(record.get("progress") == "end" for record in records[:-1]):
        raise MixDiagnosticError("incomplete_audio_decode")
    raw = records[-1].get("out_time_us", "")
    if not re.fullmatch(r"\d{1,12}", raw) or not 0 < int(raw) <= 661000000:
        raise MixDiagnosticError("invalid_audio_completion_record")
    return int(raw) / 1000000


def measure_encoded_mix(path, *, run_subprocess_fn, probe_timeout=120, audio_timeout=180):
    """Read-only, current single-file measurement shared with offline normalization."""
    path = Path(path)
    binding = _artifact(path)
    runner = run_subprocess_fn
    checks = []
    item = {"name": path.name, "binding": binding, "status": "not_run", "checks": checks, "measurements": None}
    active = "audio_stream"
    try:
        stream = _audio_stream(path, runner, probe_timeout)
        _check(checks, active, "pass", **stream)
        active = "full_audio_decode"
        result = _run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-v", "info", "-xerror", "-err_detect", "explode",
            "-protocol_whitelist", "file,pipe", "-f", "mov", "-i", str(path), "-map", "0:a:0", "-vn", "-af", FILTER, "-progress", "pipe:1", "-f", "null", "-"], runner, audio_timeout)
        decoded_seconds = completed_audio_seconds(result.stdout)
        if abs(decoded_seconds - stream["audio_duration_seconds"]) > .1:
            raise MixDiagnosticError("decoded_audio_duration_mismatch")
        _check(checks, active, "pass", complete_audio_stream=True, no_trim_or_output_file=True,
               completed_seconds=decoded_seconds, duration_tolerance_seconds=.1, machine_progress_end=True)
        active = "input_statistics"
        measurements = parse_input_stats(result.stderr)
        item["measurements"] = measurements
        _check(checks, active, _status([metric["status"] for metric in measurements["metrics"].values()]), method=measurements["method"])
        applicable = stream["programme_duration_seconds"] >= POLICY["minimum_programme_seconds"]
        _check(checks, "programme_applicability", "pass" if applicable else "unknown",
               reason="full_programme_target" if applicable else "short_clip_requires_separate_sfx_review")
        for code, name, minimum, maximum in (("integrated_loudness", "integrated_lufs", -15, -13), ("true_peak", "true_peak_dbtp", None, -1)):
            metric = measurements["metrics"][name]
            status = target_status(metric, minimum, maximum) if applicable or code == "true_peak" else "unknown"
            _check(checks, code, status, measurement=metric, minimum=minimum, maximum=maximum,
                   reason="reported_rounding_interval" if applicable or code == "true_peak" else "programme_target_not_applied_to_short_clip")
        active = "current_binding"
        if _artifact(path) != binding:
            raise MixDiagnosticError("encoded_mix_changed_during_measurement")
        _check(checks, active, "pass", **binding)
    except (MixDiagnosticError, SpeechContractError, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError) as exc:
        reason = str(exc) if isinstance(exc, MixDiagnosticError) else "audio_diagnostic_failed_or_invalid"
        _check(checks, active, exc.status if isinstance(exc, MixDiagnosticError) else "fail", reason=reason)
        item["measurements"] = None
    seen = {check["code"] for check in checks}
    for code in FILE_CHECKS:
        if code not in seen:
            _check(checks, code, "not_run", reason="prerequisite_not_pass")
    item["status"] = _status([check["status"] for check in checks])
    return item


def write_mix_diagnostics(job_dir, media_paths, *, run_subprocess_fn, source_verification=None, probe_timeout=120, audio_timeout=180):
    """Under the job lease, inspect all requested encoded variants without rewriting.

    This is not audio_qc.json and cannot satisfy a qualified uploader contract.
    Expected failures persist explicit fresh diagnostics while drafts can finish.
    """
    root = Path(job_dir).resolve()
    checks, bindings, tools, files = [], {}, {}, []
    report = {"schema_version": 1, "checker_version": VERSION, "advisory_only": True, "upload_eligible": False,
              "status": "unknown", "diagnostic_status": "not_run", "policy": deepcopy(POLICY), "bindings": bindings,
              "tools": tools, "files": files, "checks": checks}
    active = "input_binding"
    try:
        if not isinstance(media_paths, list) or not 1 <= len(media_paths) <= 4:
            raise MixDiagnosticError("invalid_encoded_mix_manifest")
        paths = [Path(path) for path in media_paths]
        if len({path.name for path in paths}) != len(paths):
            raise MixDiagnosticError("duplicate_encoded_mix_names")
        for path in paths:
            if path.is_symlink() or path.resolve().parent != root or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4", path.name):
                raise MixDiagnosticError("unsafe_encoded_mix_path")
            bindings[path.name] = _artifact(path)
        _check(checks, active, "pass", media_names=list(bindings))
        if source_verification is not None and source_verification.get("status") != "pass":
            _check(checks, "audio_measurement", "not_run", reason="source_media_verification_not_pass")
        else:
            active = "tool_versions"
            for tool in ("ffmpeg", "ffprobe"):
                tools[tool] = _run([tool, "-version"], run_subprocess_fn, 10).stdout.splitlines()[0][:300]
            _check(checks, active, "pass", **tools)
            for path in paths:
                files.append(measure_encoded_mix(path, run_subprocess_fn=run_subprocess_fn,
                    probe_timeout=probe_timeout, audio_timeout=audio_timeout))
            _check(checks, "audio_measurement", _status([item["status"] for item in files]), measured_variants=len(files))
        active = "current_bindings"
        if any(_artifact(root / name) != binding for name, binding in bindings.items()):
            for item in files:
                item["measurements"] = None
                item["status"] = "fail"
            raise MixDiagnosticError("encoded_mix_changed_during_measurement")
        _check(checks, active, "pass")
    except (MixDiagnosticError, SpeechContractError, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        _check(checks, active, "fail", reason=str(exc) if isinstance(exc, MixDiagnosticError) else "audio_diagnostic_failed_or_invalid")
    seen = {check["code"] for check in checks}
    for code in ("input_binding", "tool_versions", "audio_measurement", "current_bindings"):
        if code not in seen:
            _check(checks, code, "not_run", reason="prerequisite_not_pass")
    report["diagnostic_status"] = _status([check["status"] for check in checks])
    for code, status, reason in (("production_audio_qualification", "not_run", "no_qualified_audio_profile"),
            ("speech_fidelity", "not_run", "loudness_does_not_verify_spoken_content"),
            ("rights_clearance", "not_run", "no_asset_rights_review"), ("listener_review", "not_run", "requires_human_listening"),
            ("short_sfx_suitability", "unknown", "programme_lufs_is_not_a_short_sfx_quality_test")):
        _check(checks, code, status, reason=reason)
    report["status"] = "fail" if report["diagnostic_status"] == "fail" else "unknown"
    report["binding_digest"] = digest(bindings)
    report["report_digest"] = digest(report)
    atomic_write_json(root / "mix_diagnostics.json", report)
    return report


def attach_mix_summary(job_dir, quality, mix_report):
    """Attach only the freshly written, current advisory report, never job flags."""
    root = Path(job_dir).resolve()
    quality["bindings"].pop("mix_diagnostics.json", None)
    status, evidence = "fail", {"reason": "mix_report_missing_invalid_or_stale"}
    try:
        path = root / "mix_diagnostics.json"
        if (mix_report.get("schema_version") != 1 or mix_report.get("checker_version") != VERSION or
                mix_report.get("policy") != POLICY or mix_report.get("advisory_only") is not True or mix_report.get("upload_eligible") is not False or
                mix_report.get("report_digest") != digest({key: value for key, value in mix_report.items() if key != "report_digest"}) or
                mix_report.get("diagnostic_status") not in {"pass", "fail", "unknown", "not_run"} or path.is_symlink() or path.stat().st_size > MAX_LOG_BYTES):
            raise MixDiagnosticError("invalid_mix_report")
        with path.open("rb") as stream:
            saved = parse_bounded_json(stream.read(MAX_LOG_BYTES + 1), max_depth=MAX_BOUNDED_JSON_DEPTH,
                                       depth_error=lambda: MixDiagnosticError("invalid_mix_report"))
        if saved != mix_report or mix_report.get("binding_digest") != digest(mix_report["bindings"]):
            raise MixDiagnosticError("stale_mix_report")
        for name, binding in mix_report["bindings"].items():
            if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4", name) or _artifact(root / name) != binding:
                raise MixDiagnosticError("stale_mix_report")
        status = mix_report["diagnostic_status"]
        evidence = {"report": "mix_diagnostics.json", "report_artifact": _artifact(path), "binding_digest": mix_report["binding_digest"],
                    "media_names": list(mix_report["bindings"]), "qualification": "not_run", "scope": POLICY["scope"]}
        quality["bindings"]["mix_diagnostics.json"] = evidence["report_artifact"]
    except (MixDiagnosticError, SpeechContractError, OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    own_checks = {"final_audio_mix", "production_audio_qualification", "mix_speech_fidelity", "mix_rights_clearance", "mix_listener_review", "short_sfx_suitability"}
    quality["checks"] = [check for check in quality["checks"] if check["code"] not in own_checks]
    _check(quality["checks"], "final_audio_mix", status, **evidence)
    _check(quality["checks"], "production_audio_qualification", "not_run", reason="engineering_diagnostics_are_not_audio_qualification")
    for code, qualification_status, reason in (("mix_speech_fidelity", "not_run", "loudness_does_not_verify_spoken_content"),
            ("mix_rights_clearance", "not_run", "requires_separate_asset_review"), ("mix_listener_review", "not_run", "requires_human_listening"),
            ("short_sfx_suitability", "unknown", "programme_lufs_is_not_a_short_sfx_quality_test")):
        _check(quality["checks"], code, qualification_status, reason=reason)
    quality["mix_diagnostic_status"] = status
    quality["advisory_only"], quality["upload_eligible"] = True, False
    quality["status"] = "fail" if "fail" in {check["status"] for check in quality["checks"]} else "unknown"
    quality["binding_digest"] = digest(quality["bindings"])
    atomic_write_json(root / "quality.json", quality)
    return quality
