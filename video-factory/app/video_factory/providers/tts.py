"""Small speech-result/receipt contract, not speech fidelity or qualification.

Current MP3-only adapters collect no alignment. Null alignment slots are explicit
and cannot be relabeled as timed speech. Native alignment needs its own validated
extension. Provider/model/voice identify requested settings, not verified echoes.
"""
from copy import deepcopy
import hashlib
import math
import os
from pathlib import Path
import re
import stat

from ..state import read_json

SPEECH_SCHEMA_VERSION = 1
IDENTITY_BASIS = "requested_parameters_not_verified_echo"
MAX_RECEIPT_BYTES = 64 * 1024


class SpeechContractError(ValueError):
    """Only stable non-sensitive codes cross the adapter boundary."""


def text_sha256(text):
    if not isinstance(text, str) or not text.strip():
        raise SpeechContractError("empty_spoken_input")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_artifact(path):
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise SpeechContractError("unsafe_speech_artifact")
    value = hashlib.sha256()
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size <= 0:
                raise SpeechContractError("missing_or_empty_speech_artifact")
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                value.update(chunk)
            after = os.fstat(stream.fileno())
            current = path.stat()
        identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
        if identity(before) != identity(after) or identity(after) != identity(current):
            raise SpeechContractError("speech_artifact_changed_during_read")
    except OSError:
        raise SpeechContractError("speech_artifact_unavailable") from None
    return {"path": str(path.resolve()), "sha256": value.hexdigest(), "size_bytes": after.st_size}


def _identifier(value, *, nullable=False):
    if value is None and nullable:
        return
    if (not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,159}", value) or
            "sk-" in value.lower() or value.lower().startswith(("bearer:", "token:"))):
        raise SpeechContractError("invalid_speech_identity")


def validate_speed(speed):
    if type(speed) not in {int, float} or not math.isfinite(speed) or not .25 <= speed <= 4:
        raise SpeechContractError("invalid_speech_speed")


def edge_rate_from_speed(speed):
    validate_speed(speed)
    return f"{int(round((speed - 1) * 100)):+d}%"


def validate_speech_result(result, spoken_text, expected_audio_path):
    keys = {"schema_version", "provider", "model", "voice", "settings", "identity_basis", "spoken_text_sha256",
            "audio", "timing_capability", "raw_alignment", "normalized_alignment"}
    if not isinstance(result, dict) or set(result) != keys or type(result.get("schema_version")) is not int or result["schema_version"] != 1:
        raise SpeechContractError("invalid_speech_result_schema")
    _identifier(result["provider"])
    _identifier(result["model"], nullable=True)
    _identifier(result["voice"])
    if result["identity_basis"] != IDENTITY_BASIS or result["spoken_text_sha256"] != text_sha256(spoken_text):
        raise SpeechContractError("speech_input_or_identity_binding_mismatch")
    settings = result["settings"]
    if not isinstance(settings, dict) or set(settings) not in ({"response_format", "speed"}, {"response_format", "speed", "rate"}):
        raise SpeechContractError("invalid_speech_settings")
    validate_speed(settings["speed"])
    if settings["response_format"] != "mp3":
        raise SpeechContractError("unsupported_speech_format")
    if "rate" in settings and settings["rate"] != edge_rate_from_speed(settings["speed"]):
        raise SpeechContractError("inconsistent_speech_rate")
    if result["provider"] == "edge-tts" and (result["model"] is not None or "rate" not in settings):
        raise SpeechContractError("edge_model_is_unreported")
    if result["provider"] == "openai" and (result["model"] is None or "rate" in settings):
        raise SpeechContractError("invalid_openai_speech_settings")
    if result["timing_capability"] != "none" or result["raw_alignment"] is not None or result["normalized_alignment"] is not None:
        raise SpeechContractError("alignment_not_collected_by_mp3_adapter")
    expected = {**file_artifact(expected_audio_path), "format": "mp3", "stage": "provider_output"}
    if result["audio"] != expected:
        raise SpeechContractError("speech_audio_binding_mismatch")
    return result


def speech_result(spoken_text, audio_path, *, provider, model, voice, settings):
    result = {"schema_version": SPEECH_SCHEMA_VERSION, "provider": provider, "model": model, "voice": voice,
              "settings": deepcopy(settings), "identity_basis": IDENTITY_BASIS,
              "spoken_text_sha256": text_sha256(spoken_text),
              "audio": {**file_artifact(audio_path), "format": "mp3", "stage": "provider_output"},
              "timing_capability": "none", "raw_alignment": None, "normalized_alignment": None}
    return validate_speech_result(result, spoken_text, audio_path)


def speech_identity(result):
    # Section pacing is recorded in settings but intentionally varies per scene.
    return result["provider"], result["model"], result["voice"]


def _relative_artifact(artifact, job_dir):
    result = deepcopy(artifact)
    try:
        result["path"] = Path(artifact["path"]).resolve().relative_to(Path(job_dir).resolve()).as_posix()
    except ValueError:
        raise SpeechContractError("speech_artifact_outside_job") from None
    return result


def archive_provider_speech(result, spoken_text, source_path, raw_path):
    validate_speech_result(result, spoken_text, source_path)
    source_path, raw_path = Path(source_path), Path(raw_path)
    if raw_path.is_symlink() or raw_path.parent.is_symlink():
        raise SpeechContractError("unsafe_speech_artifact")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    if raw_path.is_symlink() or raw_path.parent.is_symlink():
        raise SpeechContractError("unsafe_speech_artifact")
    try:
        with os.fdopen(os.open(source_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as src:
            fd = os.open(raw_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as dst:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    dst.write(chunk)
                dst.flush()
                os.fsync(dst.fileno())
    except OSError:
        raise SpeechContractError("speech_artifact_unavailable") from None
    archived = deepcopy(result)
    archived["audio"] = {**file_artifact(raw_path), "format": "mp3", "stage": "provider_output"}
    if archived["audio"]["sha256"] != result["audio"]["sha256"] or archived["audio"]["size_bytes"] != result["audio"]["size_bytes"]:
        raise SpeechContractError("speech_artifact_changed_during_read")
    return validate_speech_result(archived, spoken_text, raw_path)


def speech_receipt(result, spoken_text, job_dir, *, processed_path=None, processing_filter=None, normalization_outcome=None):
    validate_speech_result(result, spoken_text, result["audio"]["path"])
    if normalization_outcome not in {"applied_unmeasured", "failed", "unknown"}:
        raise SpeechContractError("incomplete_speech_processing")
    saved = deepcopy(result)
    saved["audio"] = _relative_artifact(saved["audio"], job_dir)
    processed = _relative_artifact(file_artifact(processed_path), job_dir) if processed_path is not None else None
    return {"schema_version": 1, "speech": saved, "processed_audio": processed,
            "processing": {"requested_filter": processing_filter, "normalization_outcome": normalization_outcome,
                           "timing_transform": None},
            "verification": {"byte_binding": "pass", "decode": "not_run", "speech_fidelity": "not_run", "alignment": "not_run"}}


def inspect_speech_receipt(job_dir, section_index, spoken_text, processing_filter):
    """Diagnostic byte provenance only; not permission to reuse/qualify a cache."""
    root = Path(job_dir)
    path = root / "audio" / f"section_{section_index}.speech.json"
    unknown = {"provenance_status": "legacy_untracked", "receipt_path": None, "provider": None,
               "model": None, "voice": None, "timing_capability": "unknown"}
    if not path.is_symlink() and not path.exists():
        return unknown
    try:
        if root.is_symlink() or (root / "audio").is_symlink() or (root / "audio/raw").is_symlink():
            raise SpeechContractError("unsafe_speech_artifact")
        if path.stat().st_size > MAX_RECEIPT_BYTES:
            raise SpeechContractError("speech_receipt_too_large")
        record = read_json(path)
        if (type(record.get("schema_version")) is not int or record["schema_version"] != 1 or
                set(record) != {"schema_version", "speech", "processed_audio", "processing", "verification"}):
            raise SpeechContractError("invalid_speech_receipt")
        raw_path = root / "audio/raw" / f"section_{section_index}.mp3"
        processed_path = root / "audio" / f"section_{section_index}.mp3"
        saved = deepcopy(record["speech"])
        if saved["audio"]["path"] != raw_path.relative_to(root).as_posix():
            raise SpeechContractError("unexpected_provider_audio_path")
        saved["audio"]["path"] = str(raw_path.resolve())
        validate_speech_result(saved, spoken_text, raw_path)
        if record["processed_audio"] != _relative_artifact(file_artifact(processed_path), root):
            raise SpeechContractError("processed_speech_binding_mismatch")
        if record["processing"] != {"requested_filter": processing_filter, "normalization_outcome": record["processing"].get("normalization_outcome"), "timing_transform": None}:
            raise SpeechContractError("unknown_speech_transform")
        if record["processing"]["normalization_outcome"] not in {"applied_unmeasured", "failed", "unknown"}:
            raise SpeechContractError("incomplete_speech_processing")
        if record["verification"] != {"byte_binding": "pass", "decode": "not_run", "speech_fidelity": "not_run", "alignment": "not_run"}:
            raise SpeechContractError("unqualified_speech_verification")
        return {"provenance_status": "byte_bound", "receipt_path": path.relative_to(root).as_posix(),
                "receipt_sha256": file_artifact(path)["sha256"], "provider": saved["provider"], "model": saved["model"],
                "voice": saved["voice"], "timing_capability": saved["timing_capability"], "current_settings_match": "not_checked"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, RecursionError):
        return {**unknown, "provenance_status": "invalid_or_stale", "receipt_path": path.relative_to(root).as_posix()}


def summarize_speech_provenance(job_dir, prepared_sections, processing_filter, *, audio_cached=False):
    """Aggregate section receipts; restore cached identity only when all are valid and consistent."""
    if not isinstance(prepared_sections, list) or not prepared_sections:
        raise SpeechContractError("empty_spoken_input")
    sections = []
    for index, section in enumerate(prepared_sections):
        if not isinstance(section, dict) or not isinstance(section.get("id"), str) or not section["id"].strip():
            raise SpeechContractError("invalid_speech_section")
        text = section.get("text")
        entry = inspect_speech_receipt(job_dir, index, text, processing_filter)
        sections.append({"section_index": index, "id": section["id"],
                         "spoken_text_sha256": text_sha256(text), **entry})
    statuses = [item["provenance_status"] for item in sections]
    identities = {(item["provider"], item["model"], item["voice"]) for item in sections if item["provenance_status"] == "byte_bound"}
    if all(status == "byte_bound" for status in statuses) and len(identities) == 1:
        provider, model, voice = next(iter(identities))
        provenance_status = "byte_bound"
        voice_consistent = True
        timing_capability = sections[0]["timing_capability"]
        byte_binding = "pass"
    elif all(status == "legacy_untracked" for status in statuses):
        provider = model = voice = voice_consistent = None
        provenance_status = "legacy_untracked"
        timing_capability = "unknown"
        byte_binding = "unknown"
    else:
        provider = model = voice = None
        voice_consistent = False if all(status == "byte_bound" for status in statuses) and len(identities) > 1 else None
        provenance_status = "invalid_or_stale"
        timing_capability = "unknown"
        byte_binding = "fail"
    return {
        "schema_version": 1,
        "identity_basis": IDENTITY_BASIS,
        "audio_cached": bool(audio_cached),
        "provenance_status": provenance_status,
        "provider": provider,
        "model": model,
        "voice": voice,
        "voice_consistent": voice_consistent,
        "timing_capability": timing_capability,
        "processing_filter": processing_filter,
        "verification": {
            "byte_binding": byte_binding,
            "decode": "not_run",
            "speech_fidelity": "not_run",
            "alignment": "not_run",
            "cache_reuse_qualified": False,
            "upload_qualified": False,
        },
        "sections": sections,
    }
