"""Opt-in stdlib-only local QC assessment assembler (advisory, never qualifies uploads).

Builds truthful ``audio_qc.json`` and ``media_qc.json`` records matching
``upload_qc.py`` bindings without fabricating speech fidelity, human visual
review, or ``QUALIFIED_PROFILES`` approval.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat

from ..state import StateError, atomic_write_json, job_lock, parse_bounded_json

DEFAULT_POLICY_ID = "unqualified-local-diagnostic-v1"
DELIVERABLE_NAMES = ("output.mp4", "output_compressed.mp4", "output_youtube.mp4", "output_with_music.mp4")
MAX_JSON_BYTES = 2 * 1024 * 1024
POLICY_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


class QCAssessmentError(ValueError):
    pass


def _safe_file(root: Path, relative: str) -> Path:
    parts = relative.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise QCAssessmentError("unsafe_artifact_path")
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise QCAssessmentError("unsafe_artifact_symlink")
    resolved = current.resolve()
    if not resolved.is_relative_to(root):
        raise QCAssessmentError("unsafe_artifact_path")
    return resolved


def _read_regular_hash(root: Path, relative: str, *, required: bool = True, as_json: bool = False):
    path = _safe_file(root, relative)
    if not path.exists():
        if required:
            raise QCAssessmentError(f"missing_artifact:{relative}")
        return None, None
    digest = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise QCAssessmentError(f"invalid_artifact_file:{relative}")
        if as_json:
            raw = stream.read(MAX_JSON_BYTES + 1)
            if len(raw) > MAX_JSON_BYTES:
                raise QCAssessmentError(f"artifact_size_limit:{relative}")
            digest.update(raw)
        else:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    meta = {"sha256": digest.hexdigest(), "size_bytes": info.st_size}
    if not as_json:
        return meta, None
    try:
        data = parse_bounded_json(raw)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise QCAssessmentError(f"invalid_artifact_json:{relative}") from exc
    if not isinstance(data, dict):
        raise QCAssessmentError(f"invalid_artifact_json:{relative}")
    return meta, data


def _canonical_json_sha256(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def assess_job_qc(
    job_dir: Path | str,
    *,
    policy_id: str = DEFAULT_POLICY_ID,
    write: bool = False,
) -> dict:
    """Assemble ``audio_qc`` and ``media_qc`` for a completed job under its lease."""
    if not isinstance(policy_id, str) or POLICY_ID_RE.fullmatch(policy_id) is None:
        raise QCAssessmentError("invalid_policy_id")
    candidate = Path(job_dir)
    if candidate.is_symlink() or candidate.parent.is_symlink():
        raise QCAssessmentError("unsafe_job_path")
    if not candidate.is_dir():
        raise QCAssessmentError("missing_job_dir")
    root = candidate.resolve()

    import sys

    lock = job_lock(root, blocking=False, create=write)
    try:
        lock.__enter__()
    except (OSError, StateError) as exc:
        raise QCAssessmentError("qc_job_busy") from exc
    try:
        return _assess_job_qc_locked(root, policy_id=policy_id, write=write)
    except BaseException:
        if not lock.__exit__(*sys.exc_info()):
            raise
    else:
        lock.__exit__(None, None, None)


def _assess_job_qc_locked(root: Path, *, policy_id: str, write: bool) -> dict:
    _, status = _read_regular_hash(root, "status.json", required=True, as_json=True)
    lifecycle = status.get("status")
    if lifecycle in {"queued", "processing", "running"}:
        raise QCAssessmentError("job_active")
    if lifecycle != "completed":
        raise QCAssessmentError("job_not_completed")
    if status.get("artifacts_expired") is True:
        raise QCAssessmentError("job_artifacts_expired")

    prep_meta, prep_data = _read_regular_hash(root, "prepared_tts.json", required=True, as_json=True)
    _, speech_prov = _read_regular_hash(root, "speech_provenance.json", required=True, as_json=True)
    _, mix_diag = _read_regular_hash(root, "mix_diagnostics.json", required=True, as_json=True)
    _, media_ver = _read_regular_hash(root, "media_verification.json", required=True, as_json=True)
    _, quality = _read_regular_hash(root, "quality.json", required=True, as_json=True)
    props_meta, _ = _read_regular_hash(root, "props.json", required=True, as_json=True)
    _, final_text = _read_regular_hash(root, "final_text_checks.json", required=True, as_json=True)
    _, script_data = _read_regular_hash(root, "script.json", required=False, as_json=True)
    _, timeline_data = _read_regular_hash(root, "timeline.json", required=False, as_json=True)

    sections = (script_data or {}).get("sections") or prep_data.get("sections") or []
    if not isinstance(sections, list) or not 1 <= len(sections) <= 64:
        raise QCAssessmentError("invalid_qc_sections")

    audio_files = {}
    missing_audio = False
    for idx in range(len(sections)):
        rel = f"audio/section_{idx}.mp3"
        meta, _ = _read_regular_hash(root, rel, required=False, as_json=False)
        if meta is None or meta["size_bytes"] <= 0:
            missing_audio = True
        else:
            audio_files[f"section_{idx}.mp3"] = meta

    voice_ok = (
        speech_prov.get("voice_consistent") is True
        and speech_prov.get("provenance_status") == "byte_bound"
    )
    voice_consistency = "pass" if voice_ok else "fail"
    mix_status = mix_diag.get("diagnostic_status")
    if mix_status not in {"pass", "fail", "unknown", "not_run"}:
        mix_status = "unknown"

    audio_failed = missing_audio or not voice_ok or mix_status == "fail"
    audio_qc = {
        "schema_version": 1,
        "policy_id": policy_id,
        "status": "fail" if audio_failed else "unknown",
        "prepared_tts_sha256": prep_meta["sha256"],
        "files": audio_files,
        "voice_consistency": voice_consistency,
        "speech_fidelity": "not_run",
        "mix_diagnostic_status": mix_status,
        "advisory_only": True,
        "upload_eligible": False,
    }
    audio_qc_sha256 = _canonical_json_sha256(audio_qc)

    media_files = {}
    for name in DELIVERABLE_NAMES:
        meta, _ = _read_regular_hash(root, name, required=False, as_json=False)
        if meta is not None:
            media_files[name] = meta
    if not media_files:
        raise QCAssessmentError("missing_media_deliverables")

    full_decode = media_ver.get("full_decode") is True
    media_ver_ok = media_ver.get("status") == "pass" and full_decode
    duration_seconds = media_ver.get("duration_seconds")
    if type(duration_seconds) not in (int, float) or not math.isfinite(duration_seconds):
        duration_seconds = (timeline_data or {}).get("total_duration_seconds")
    if type(duration_seconds) not in (int, float) or not math.isfinite(duration_seconds):
        duration_seconds = None

    visual_diag_status = quality.get("diagnostic_status")
    if visual_diag_status not in {"pass", "fail", "unknown", "not_run"}:
        visual_diag_status = "unknown"

    media_failed = (not media_ver_ok) or visual_diag_status == "fail" or audio_failed
    media_qc = {
        "schema_version": 1,
        "policy_id": policy_id,
        "status": "fail" if media_failed else "unknown",
        "files": media_files,
        "full_decode": full_decode,
        "duration_seconds": duration_seconds,
        "props_sha256": props_meta["sha256"],
        "audio_qc_sha256": audio_qc_sha256,
        "final_text_input_digest": final_text.get("input_digest"),
        "visual_diagnostic_status": visual_diag_status,
        "quality_checks": "unknown",
        "advisory_only": True,
        "upload_eligible": False,
    }

    if write:
        audio_path = _safe_file(root, "audio_qc.json")
        media_path = _safe_file(root, "media_qc.json")
        atomic_write_json(audio_path, audio_qc)
        os.chmod(audio_path, 0o600)
        written_audio_meta, _ = _read_regular_hash(root, "audio_qc.json", required=True, as_json=True)
        media_qc["audio_qc_sha256"] = written_audio_meta["sha256"]
        atomic_write_json(media_path, media_qc)
        os.chmod(media_path, 0o600)

    return {
        "ok": True,
        "job_id": root.name,
        "written": bool(write),
        "audio_qc": audio_qc,
        "media_qc": media_qc,
    }
