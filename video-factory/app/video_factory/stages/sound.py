"""Offline declared-asset mixing. A valid manifest is NOT rights clearance."""
from copy import deepcopy
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from ..providers.tts import SpeechContractError, file_artifact
from ..state import StateError, atomic_write_json, digest
from . import mix
from .normalize import NormalizationError, video_manifest
from .timeline import TimelineContractError, verify_rendered_media

VERSION = "offline-sound-mix-v1"
MANIFEST_VERSION = "sound-assets-v1"
ACCENT_VERSION = "sound-accents-v1"
MAX_MANIFEST = 64 * 1024
POLICY = {"scope": "offline_declared_assets_only", "sample_rate_hz": 48000, "channels": 2,
          "max_assets": 5, "max_sfx_cues": 8, "max_sfx_samples": 96000, "implicit_looping": False,
          "dry_narration_gain_db": 0, "music_gain_db_range": [-42, -12], "sfx_gain_db_range": [-36, -12],
          "threshold": .03, "ratio": 8, "attack_ms": 15, "release_ms": 250, "makeup": 1,
          "amix_normalize": False, "processing_block_samples": 1024, "minimum_free_bytes": 5 * 1024**3}
RENDER_CHECKS = ("manifest_validation", "tools", "narration_decode", "asset_decode", "mix_encode",
                 "video_continuity", "encoded_decode", "current_bindings")
QUALIFICATION_CHECKS = ("rights_clearance", "attribution_delivery", "narration_content_review", "ducking_calibration",
                        "listener_review", "speech_fidelity", "production_qualification", "short_sfx_suitability")


class SoundMixError(ValueError):
    pass


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SoundMixError("duplicate_manifest_keys")
        result[key] = value
    return result


def _invalid_number(value):
    raise SoundMixError("invalid_manifest_number")


def _artifact(path, limit):
    if path.stat().st_size > limit:
        raise SoundMixError("sound_input_size_limit")
    item = file_artifact(path)
    return {key: item[key] for key in ("sha256", "size_bytes")}


def _local(root, relative, pattern):
    if not isinstance(relative, str) or not re.fullmatch(pattern, relative):
        raise SoundMixError("unsafe_sound_path")
    path = root / relative
    if path.is_symlink() or path.parent.is_symlink() or not path.resolve().is_relative_to(root):
        raise SoundMixError("unsafe_sound_path")
    return path


def _gain(value, low, high):
    if type(value) not in {int, float} or not math.isfinite(value) or not low <= value <= high:
        raise SoundMixError("sound_gain_out_of_bounds")


def read_asset_manifest(job_dir, manifest_path):
    """Validate structure, explicit use and bytes only; never interpret legal grants."""
    root = Path(job_dir).resolve()
    path = Path(manifest_path)
    if path.resolve().parent != root:
        raise SoundMixError("unsafe_sound_manifest")
    path = _local(root, path.name, r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.json")
    bindings = {path.name: _artifact(path, MAX_MANIFEST)}
    with path.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST + 1)
    if len(raw) > MAX_MANIFEST:
        raise SoundMixError("sound_manifest_size_limit")
    manifest = json.loads(raw, object_pairs_hook=_object, parse_constant=_invalid_number)
    if (not isinstance(manifest, dict) or set(manifest) != {"schema_version", "manifest_version", "mode", "narration", "assets", "music", "sfx"} or
            type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1 or manifest["manifest_version"] not in (MANIFEST_VERSION, ACCENT_VERSION) or
            manifest["mode"] not in {"offline_fixture", "operator_supplied"}):
        raise SoundMixError("invalid_sound_manifest")
    narration = manifest["narration"]
    if (not isinstance(narration, dict) or set(narration) != {"path", "sha256", "content_declaration", "total_frames"} or
            narration["content_declaration"] != "narration_only" or type(narration["total_frames"]) is not int or
            not 90 <= narration["total_frames"] <= 19800):
        raise SoundMixError("narration_declaration_required")
    source = _local(root, narration["path"], r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4")
    bindings[narration["path"]] = _artifact(source, 2 * 1024**3)
    if narration["sha256"] != bindings[narration["path"]]["sha256"]:
        raise SoundMixError("stale_narration_bytes")
    assets = manifest["assets"]
    if not isinstance(assets, list) or not 1 <= len(assets) <= POLICY["max_assets"]:
        raise SoundMixError("invalid_sound_asset_count")
    ids, paths = {}, set()
    for asset in assets:
        if (not isinstance(asset, dict) or set(asset) != {"id", "role", "path", "sha256", "origin", "rights"} or
                not isinstance(asset["id"], str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", asset["id"]) or asset["id"] in ids or
                asset["role"] not in {"music", "sfx"} or asset["origin"] != ("synthetic_fixture" if manifest["mode"] == "offline_fixture" else "operator_supplied")):
            raise SoundMixError("invalid_sound_asset")
        audio = _local(root, asset["path"], r"assets/[A-Za-z0-9_-][A-Za-z0-9_.-]*\.wav")
        if asset["path"] in paths:
            raise SoundMixError("duplicate_sound_asset_path")
        paths.add(asset["path"])
        bindings[asset["path"]] = _artifact(audio, 128 * 1024**2)
        if asset["sha256"] != bindings[asset["path"]]["sha256"]:
            raise SoundMixError("stale_sound_asset_bytes")
        rights = asset["rights"]
        if (not isinstance(rights, dict) or set(rights) != {"license_id", "license_path", "license_sha256", "rightsholder", "attribution", "usage_declaration", "review_status"} or
                rights["review_status"] != "not_run" or not isinstance(rights["license_id"], str) or
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", rights["license_id"])):
            raise SoundMixError("license_declaration_required_not_clearance")
        for key in ("rightsholder", "attribution", "usage_declaration"):
            if not isinstance(rights[key], str) or not 1 <= len(rights[key].strip()) <= 800 or re.search(r"[\x00-\x1f\x7f]", rights[key]):
                raise SoundMixError("missing_license_or_attribution_declaration")
        license_path = _local(root, rights["license_path"], r"licenses/[A-Za-z0-9_-][A-Za-z0-9_.-]*\.txt")
        bindings[rights["license_path"]] = _artifact(license_path, 64 * 1024)
        if rights["license_sha256"] != bindings[rights["license_path"]]["sha256"]:
            raise SoundMixError("stale_license_snapshot")
        with license_path.open("rb") as stream:
            legal_text = stream.read(64 * 1024 + 1)
        if len(legal_text) > 64 * 1024 or not legal_text.decode("utf-8").strip():
            raise SoundMixError("empty_license_snapshot")
        ids[asset["id"]] = asset
    music, cues = manifest["music"], manifest["sfx"]
    if not isinstance(cues, list) or len(cues) > POLICY["max_sfx_cues"]:
        raise SoundMixError("explicit_music_and_sfx_required")
    used, windows = set(), []
    if manifest["manifest_version"] == ACCENT_VERSION:
        if music is not None or not cues or manifest["mode"] != "offline_fixture":
            raise SoundMixError("invalid_synthetic_accents")
    else:
        if (not isinstance(music, dict) or set(music) != {"asset_id", "gain_db"} or music["asset_id"] not in ids or
                ids[music["asset_id"]]["role"] != "music" or sum(asset["role"] == "music" for asset in assets) != 1):
            raise SoundMixError("explicit_music_and_sfx_required")
        _gain(music["gain_db"], *POLICY["music_gain_db_range"])
        used.add(music["asset_id"])
    total_samples = narration["total_frames"] * 1600
    for cue in cues:
        if (not isinstance(cue, dict) or set(cue) != {"asset_id", "start_frame", "source_start_sample", "duration_samples", "gain_db"} or
                cue["asset_id"] not in ids or ids[cue["asset_id"]]["role"] != "sfx" or
                any(type(cue[key]) is not int for key in ("start_frame", "source_start_sample", "duration_samples")) or
                cue["start_frame"] < 0 or cue["source_start_sample"] < 0 or not 480 <= cue["duration_samples"] <= POLICY["max_sfx_samples"]):
            raise SoundMixError("invalid_sfx_cue")
        start, end = cue["start_frame"] * 1600, cue["start_frame"] * 1600 + cue["duration_samples"]
        if end > total_samples:
            raise SoundMixError("sfx_cue_outside_programme")
        _gain(cue["gain_db"], *POLICY["sfx_gain_db_range"])
        windows.append((start, end))
        used.add(cue["asset_id"])
    if used != set(ids) or any(left[1] > right[0] for left, right in zip(sorted(windows), sorted(windows)[1:])):
        raise SoundMixError("unreferenced_asset_or_overlapping_sfx")
    for name, binding in bindings.items():
        if _artifact(root / name, 2 * 1024**3) != binding:
            raise SoundMixError("sound_inputs_changed_during_validation")
    return {"manifest": manifest, "manifest_name": path.name, "bindings": bindings,
            "manifest_digest": digest(manifest), "plan_digest": digest({"manifest": manifest, "bindings": bindings})}


def _run(command, runner, timeout):
    result = runner(command, timeout)
    if result.returncode or not isinstance(result.stdout, str) or not isinstance(result.stderr, str) or len((result.stdout + result.stderr).encode()) > 256 * 1024:
        raise SoundMixError("sound_tool_failed_or_output_limit")
    return result


def _wav_info(path, role, runner, probe_timeout, media_timeout):
    result = _run(["ffprobe", "-protocol_whitelist", "file,pipe", "-f", "wav", "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,sample_rate,channels,duration_ts,time_base", "-of", "json", str(path)], runner, probe_timeout)
    streams = json.loads(result.stdout).get("streams", [])
    if len(streams) != 1:
        raise SoundMixError("ambiguous_sound_asset_streams")
    stream = streams[0]
    if stream["codec_type"] != "audio" or stream["codec_name"] != "pcm_s16le" or int(stream["sample_rate"]) != 48000 or stream["channels"] != 2:
        raise SoundMixError("unsupported_sound_asset_format")
    samples = int(stream["duration_ts"]) * Fraction(stream["time_base"]) * 48000
    if samples.denominator != 1 or not 1 <= samples <= 48000 * (660 if role == "music" else 10):
        raise SoundMixError("sound_asset_duration_out_of_bounds")
    decoded = _run(["ffmpeg", "-v", "error", "-nostdin", "-nostats", "-xerror", "-err_detect", "explode", "-protocol_whitelist", "file,pipe",
        "-f", "wav", "-i", str(path), "-map", "0:a:0", "-progress", "pipe:1", "-f", "null", "-"], runner, media_timeout)
    if abs(mix.completed_audio_seconds(decoded.stdout) - float(samples / 48000)) > .001:
        raise SoundMixError("incomplete_sound_asset_decode")
    return {"samples": int(samples), "sample_rate_hz": 48000, "channels": 2, "codec": "pcm_s16le", "full_decode": True}


def build_audio_filter(plan, asset_info):
    """Only validated integer/finite gain values, never paths or declarations."""
    manifest = plan["manifest"]
    total = manifest["narration"]["total_frames"] * 1600
    if manifest["music"] and asset_info[manifest["music"]["asset_id"]]["samples"] < total:
        raise SoundMixError("music_bed_short_no_implicit_loop")
    # Equal fixed blocks avoid framesync/EOF dependence on different AAC/WAV
    # packet sizes. Only padding beyond the final programme sample is discarded.
    dry = f"[0:a:0]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,apad=whole_len={total},atrim=end_sample={total},asetpts=PTS-STARTPTS,asetnsamples=n=1024:p=1"
    graph, labels = [dry + "[narr]"], ["[narr]"]
    if manifest["music"]:
        graph = [dry + ",asplit=2[narr][sc]",
            f"[1:a:0]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,atrim=end_sample={total},asetpts=PTS-STARTPTS,asetnsamples=n=1024:p=1,volume={manifest['music']['gain_db']:.6f}dB[bed]",
            "[bed][sc]sidechaincompress=threshold=0.03:ratio=8:attack=15:release=250:makeup=1:link=maximum:detection=rms:mix=1[ducked]"]
        labels.append("[ducked]")
    first_fx = len(labels)
    for index, cue in enumerate(manifest["sfx"]):
        end = cue["source_start_sample"] + cue["duration_samples"]
        if end > asset_info[cue["asset_id"]]["samples"]:
            raise SoundMixError("sfx_source_window_outside_asset")
        graph.append(f"[{index + first_fx}:a:0]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,atrim=start_sample={cue['source_start_sample']}:end_sample={end},asetpts=PTS-STARTPTS,volume={cue['gain_db']:.6f}dB,adelay=delays={cue['start_frame'] * 1600}S:all=1[fx{index}]")
        labels.append(f"[fx{index}]")
    graph.append("".join(labels) + f"amix=inputs={len(labels)}:duration=first:normalize=0:dropout_transition=0,atrim=end_sample={total}[out]")
    return ";".join(graph)


def mix_sound_assets(job_dir, manifest_path, *, run_subprocess_fn, probe_timeout=120, media_timeout=180):
    """Caller holds artifact lease; never chooses a runtime/delivery output."""
    raw_root = Path(job_dir)
    if raw_root.is_symlink() or not raw_root.is_dir():
        raise SoundMixError("unsafe_sound_job")
    root = raw_root.resolve()
    parent = root / "sound_mixes"
    if parent.is_symlink():
        raise SoundMixError("unsafe_sound_output_directory")
    parent.mkdir(mode=0o700, exist_ok=True)
    attempt = Path(tempfile.mkdtemp(prefix="sound-", dir=parent))
    partial, final = attempt / "candidate.part.mp4", attempt / "mixed.mp4"
    checks, tools = [], {}
    report = {"schema_version": 1, "mixer_version": VERSION, "policy": deepcopy(POLICY), "advisory_only": True,
        "status": "unknown", "rendering_status": "not_run", "encoded_target_status": "not_run", "candidate_usable": False,
        "upload_eligible": False, "mixed_artifact": None, "attempt": str(attempt.relative_to(root)), "asset_plan": None,
        "checks": checks, "tools": tools, "encoded_measurement": None}
    def check(code, status, **evidence):
        checks.append({"code": code, "status": status, "evidence": evidence})
    active = "manifest_validation"
    try:
        plan = read_asset_manifest(root, manifest_path)
        report["asset_plan"] = plan
        manifest, bindings = plan["manifest"], plan["bindings"]
        source = root / manifest["narration"]["path"]
        if shutil.disk_usage(root).free < POLICY["minimum_free_bytes"]:
            raise SoundMixError("sound_mix_storage_floor")
        check(active, "pass", plan_digest=plan["plan_digest"], rights_clearance="not_run")
        active = "tools"
        for tool in ("ffmpeg", "ffprobe"):
            tools[tool] = _run([tool, "-version"], run_subprocess_fn, 10).stdout.splitlines()[0][:300]
        check(active, "pass", **tools)
        active = "narration_decode"
        video = video_manifest(source, run_subprocess_fn, probe_timeout)
        if video["frames"] != manifest["narration"]["total_frames"]:
            raise SoundMixError("narration_frame_binding_mismatch")
        narration = mix.measure_encoded_mix(source, run_subprocess_fn=run_subprocess_fn, probe_timeout=probe_timeout, audio_timeout=media_timeout)
        for code in ("audio_stream", "full_audio_decode", "input_statistics", "programme_applicability", "current_binding"):
            if not any(row["code"] == code and row["status"] == "pass" for row in narration["checks"]):
                raise SoundMixError("narration_not_a_complete_finite_programme")
        stream = next(row["evidence"] for row in narration["checks"] if row["code"] == "audio_stream")
        if stream["sample_rate_hz"] != 48000 or stream["channels"] != 2:
            raise SoundMixError("unsupported_narration_audio_format")
        report["narration_measurement"] = narration
        check(active, "pass", narration_content_review="not_run", source_video=video)
        active = "asset_decode"
        info = {asset["id"]: _wav_info(root / asset["path"], asset["role"], run_subprocess_fn, probe_timeout, media_timeout) for asset in manifest["assets"]}
        audio_filter = build_audio_filter(plan, info)
        report["asset_info"], report["audio_filter"] = info, audio_filter
        check(active, "pass", full_asset_decode=True)
        active = "mix_encode"
        by_id = {asset["id"]: asset for asset in manifest["assets"]}
        command = ["ffmpeg", "-v", "error", "-nostdin", "-nostats", "-xerror", "-err_detect", "explode", "-protocol_whitelist", "file,pipe", "-f", "mov", "-i", str(source)]
        for item in [manifest["music"], *manifest["sfx"]]:
            if item is None:
                continue
            command += ["-protocol_whitelist", "file,pipe", "-f", "wav", "-i", str(root / by_id[item["asset_id"]]["path"])]
        output_limit = bindings[manifest["narration"]["path"]]["size_bytes"] + 32 * 1024**2
        command += ["-filter_complex_threads", "1", "-filter_complex", audio_filter, "-map", "0:v:0", "-map", "[out]", "-c:v", "copy", "-c:a", "aac", "-threads", "1", "-b:a", "192k", "-ar", "48000",
            "-map_metadata", "0", "-map_chapters", "0", "-movflags", "+faststart", "-fs", str(output_limit), "-progress", "pipe:1", "-n", str(partial)]
        encoded = _run(command, run_subprocess_fn, media_timeout)
        if abs(mix.completed_audio_seconds(encoded.stdout) - video["duration_seconds"]) > .1 or _artifact(partial, output_limit)["size_bytes"] > output_limit:
            raise SoundMixError("incomplete_sound_mix_encode")
        check(active, "pass", dry_narration_gain_db=0, amix_normalize=False, sidechain_execution="configured_not_calibrated")
        active = "video_continuity"
        if video_manifest(partial, run_subprocess_fn, probe_timeout) != video:
            raise SoundMixError("sound_mix_video_changed")
        check(active, "pass", **video)
        active = "encoded_decode"
        decoded = verify_rendered_media(partial, run_subprocess_fn=run_subprocess_fn, expected_width=video["width"], expected_height=video["height"],
            expected_duration_seconds=video["duration_seconds"], duration_tolerance_seconds=.1, ffprobe_timeout=probe_timeout, ffmpeg_timeout=media_timeout)
        if decoded.get("status") != "pass" or decoded.get("full_decode") is not True or decoded.get("ffprobe_verified") is not True:
            raise SoundMixError("sound_mix_decode_not_verified")
        check(active, "pass", full_video_audio_decode=True)
        measured = mix.measure_encoded_mix(partial, run_subprocess_fn=run_subprocess_fn, probe_timeout=probe_timeout, audio_timeout=media_timeout)
        report["encoded_measurement"], report["encoded_target_status"] = measured, measured["status"]
        active = "current_bindings"
        for name, binding in bindings.items():
            if _artifact(root / name, 2 * 1024**3) != binding:
                raise SoundMixError("sound_inputs_changed_during_mix")
        output_binding = _artifact(partial, output_limit)
        if output_binding != measured["binding"] or output_binding["sha256"] != decoded["sha256"]:
            raise SoundMixError("sound_mix_output_changed")
        check(active, "pass", **output_binding)
        partial.rename(final)
        final.chmod(0o600)
        report["mixed_artifact"] = {"path": str(final.relative_to(root)), **output_binding}
    except (SoundMixError, NormalizationError, mix.MixDiagnosticError, SpeechContractError, TimelineContractError, StateError, OSError,
            subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError, IndexError, ZeroDivisionError) as exc:
        check(active, "fail", reason=str(exc) if isinstance(exc, (SoundMixError, NormalizationError, mix.MixDiagnosticError)) else "sound_mix_failed_or_invalid")
        partial.unlink(missing_ok=True)
    seen = {row["code"] for row in checks}
    for code in RENDER_CHECKS:
        if code not in seen:
            check(code, "not_run", reason="prerequisite_not_pass")
    report["rendering_status"] = mix._status([row["status"] for row in checks])
    report["candidate_usable"] = report["rendering_status"] == "pass" and report["encoded_target_status"] == "pass"
    report["status"] = "fail" if "fail" in {report["rendering_status"], report["encoded_target_status"]} else "unknown"
    for code in QUALIFICATION_CHECKS:
        check(code, "not_run", reason="declared_manifest_and_technical_mix_are_not_qualification")
    report["report_digest"] = digest(report)
    atomic_write_json(attempt / "report.json", report)
    atomic_write_json(root / "sound_mix.json", report)
    return report


def validated_sound_artifact(job_dir, report, *, require_targets=True):
    """Current offline artifact only. Rights and production remain unapproved."""
    root = Path(job_dir).resolve()
    if (type(report.get("schema_version")) is not int or report["schema_version"] != 1 or report.get("mixer_version") != VERSION or
            report.get("policy") != POLICY or report.get("advisory_only") is not True or report.get("status") not in {"unknown", "fail"} or
            report.get("upload_eligible") is not False or report.get("rendering_status") != "pass" or
            report.get("report_digest") != digest({key: value for key, value in report.items() if key != "report_digest"}) or
            (require_targets and (report.get("candidate_usable") is not True or report.get("encoded_target_status") != "pass"))):
        raise SoundMixError("sound_candidate_not_usable")
    for code in RENDER_CHECKS:
        rows = [row for row in report["checks"] if row["code"] == code]
        if len(rows) != 1 or rows[0]["status"] != "pass":
            raise SoundMixError("sound_candidate_not_usable")
    for code in QUALIFICATION_CHECKS:
        rows = [row for row in report["checks"] if row["code"] == code]
        if len(rows) != 1 or rows[0]["status"] != "not_run":
            raise SoundMixError("sound_qualification_not_established")
    plan = report["asset_plan"]
    current = read_asset_manifest(root, root / plan["manifest_name"])
    if current != plan:
        raise SoundMixError("stale_sound_asset_plan")
    artifact = report["mixed_artifact"]
    path = _local(root, artifact["path"], r"sound_mixes/sound-[A-Za-z0-9_-]+/mixed\.mp4")
    if _artifact(path, 2 * 1024**3 + 32 * 1024**2) != {key: artifact[key] for key in ("sha256", "size_bytes")}:
        raise SoundMixError("stale_sound_mix_output")
    return path
