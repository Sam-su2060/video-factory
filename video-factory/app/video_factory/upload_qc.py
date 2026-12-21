"""Fail-closed upload admission, shared by host bridge/uploader (stdlib only).

Hashes bind artifacts, not truth. Only separately reviewed release-owned profiles
can qualify grader contracts. Job flags, manifests and model opinions cannot add
a profile. No production profile is approved by this implementation checkpoint.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat

from .state import atomic_write_json, digest
from .claims import compact_claim_catalog, script_claims, validate_script_claims
from .stages.research import validated_claims
from .stages.critic import CHECKER_VERSION, build_final_text_report
from .stages.narration import narration_policy, narration_seconds
from .stages.semantic import prepare_semantic_plan, validate_semantic_plan_responses, PROMPT_VERSION

POLICY_VERSION = "upload-qc-v1"
QUALIFIED_PROFILES = {}  # Real model/audio/media qualification needs independent approval.
ARTIFACTS = ("request.json", "script.json", "research.json", "prepared_tts.json", "props.json", "seo.json",
             "narration_fit.json", "final_text_checks.json", "semantic_input.json", "semantic_review.json",
             "audio_qc.json", "media_qc.json")
MAX_JSON_BYTES = 2 * 1024 * 1024


class UploadQCError(ValueError):
    status_code = 409

    def __init__(self, code):
        self.code = code
        super().__init__("Upload QC blocked: " + code)


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise UploadQCError("duplicate_artifact_keys")
        result[key] = value
    return result


def _invalid_constant(value):
    raise UploadQCError("invalid_numeric_artifact")


def _file(root, name):
    path = root / name
    if any(part in {"", ".", ".."} for part in name.split("/")):
        raise UploadQCError("invalid_artifact_path")
    if path.is_symlink() or path.parent.is_symlink() or not path.resolve().is_relative_to(root):
        raise UploadQCError("unsafe_artifact_path")
    if path.exists() and not path.is_file():
        raise UploadQCError("invalid_artifact_file")
    return path


def _read(root, name, *, as_json=False):
    path = _file(root, name)
    if not path.exists():
        return None, None
    value = hashlib.sha256()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise UploadQCError("invalid_artifact_file")
        if as_json:
            raw = stream.read(MAX_JSON_BYTES + 1)
            if len(raw) > MAX_JSON_BYTES:
                raise UploadQCError("artifact_size_limit")
            value.update(raw)
        else:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                value.update(chunk)
        after = os.fstat(stream.fileno())
        current = path.stat()
    identity = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    if identity(before) != identity(after) or identity(after) != identity(current):
        raise UploadQCError("artifact_changed_during_check")
    data = json.loads(raw, object_pairs_hook=_strict_object, parse_constant=_invalid_constant) if as_json else None
    if as_json and not isinstance(data, dict):
        raise UploadQCError("invalid_artifact_json")
    return {"sha256": value.hexdigest(), "size_bytes": after.st_size}, data


def metadata_for_seo(seo):
    tags = seo.get("youtube_tags", [])
    if isinstance(tags, list):
        tags = ",".join(str(tag).strip() for tag in tags if str(tag).strip())
    tags = [tag.strip() for tag in str(tags).split(",") if tag.strip()]
    snippet = {"title": str(seo.get("youtube_title", "")).strip(),
               "description": str(seo.get("youtube_description", "")), "categoryId": "28"}
    if tags:
        snippet["tags"] = tags
    return {"snippet": snippet, "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}}


def _snapshot(root, media_names, metadata):
    if (not isinstance(media_names, list) or not 1 <= len(media_names) <= 4 or len(set(media_names)) != len(media_names) or
            any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4", name) for name in media_names)):
        raise UploadQCError("invalid_media_manifest")
    files, data = {}, {}
    for name in ARTIFACTS:
        files[name], data[name] = _read(root, name, as_json=True)
    sections = (data["script.json"] or {}).get("sections", [])
    if not isinstance(sections, list) or len(sections) > 64:
        raise UploadQCError("invalid_qc_sections")
    audio = {f"section_{i}.mp3": _read(root, f"audio/section_{i}.mp3")[0] for i in range(len(sections))}
    review = data["semantic_review.json"] or {}
    attempt = review.get("attempt_id")
    if isinstance(attempt, str) and re.fullmatch(r"[0-9a-f]{64}", attempt):
        files["semantic_attempt"], data["semantic_attempt"] = _read(root, f"semantic_reviews/{attempt}.json", as_json=True)
    else:
        files["semantic_attempt"], data["semantic_attempt"] = None, None
    media = {name: _read(root, name)[0] for name in media_names}
    return {"artifacts": files, "audio": audio, "media": media, "metadata_sha256": digest(metadata)}, data


def _assess(root, record, metadata, video_path=None):
    if (type(record.get("schema_version")) is not int or record["schema_version"] != 1 or
            record.get("policy_version") != POLICY_VERSION or record.get("job_id") != root.name):
        raise UploadQCError("unsupported_qc_record")
    profile = QUALIFIED_PROFILES.get(record.get("qualification_id"))
    if not isinstance(profile, dict):
        raise UploadQCError("qualification_not_approved")
    current, data = _snapshot(root, record.get("media_names"), metadata)
    if current != record.get("bindings") or record.get("binding_digest") != digest(current):
        raise UploadQCError("stale_artifact_media_or_metadata_binding")
    if any(value is None for value in current["artifacts"].values()) or not current["audio"] or any(not v or v["size_bytes"] <= 0 for v in current["audio"].values()):
        raise UploadQCError("required_qc_artifact_missing")
    if any(not v or v["size_bytes"] <= 0 for v in current["media"].values()):
        raise UploadQCError("required_media_missing")
    if video_path is not None:
        video_path = Path(video_path)
        if video_path.is_symlink() or video_path.resolve().parent != root or video_path.name not in current["media"]:
            raise UploadQCError("selected_media_not_bound")
    if metadata != metadata_for_seo(data["seo.json"]):
        raise UploadQCError("metadata_override_requires_new_review")
    policy = profile["research_policy"]
    if record.get("research_policy") != policy:
        raise UploadQCError("research_policy_not_qualified")
    claims = script_claims(validated_claims(data["research.json"], **policy), data["script.json"])
    if not claims:
        raise UploadQCError("research_not_verified")
    catalog, linkage = validate_script_claims(data["script.json"], compact_claim_catalog(claims))
    if linkage != "tracked" or not catalog:
        raise UploadQCError("untracked_script")
    request = data["request.json"]
    seconds = request.get("target_duration_seconds")
    minutes = request.get("duration_minutes")
    # The same bounds the factory accepts: Shorts run 45-90 seconds.
    low, high = (45, 90) if request.get("aspect_ratio") == "9:16" else (60, 600)
    if (type(seconds) is not int or not low <= seconds <= high or type(minutes) not in {int, float} or
            not math.isfinite(minutes) or abs(minutes * 60 - seconds) > .000001):
        raise UploadQCError("duration_target_not_bound")
    if request.get("draft") is not None and request["draft"] is not False:
        raise UploadQCError("draft_request_not_uploadable")
    # Videos made before December 2026 set aside a fixed ten seconds.
    fit = data["narration_fit.json"]
    earlier = isinstance(fit, dict) and fit.get("target_narration_seconds") == seconds - 10
    fit_target = seconds - 10 if earlier else narration_seconds(seconds)
    fit_policy = narration_policy(data["script.json"]["sections"], fit_target, profile["narration_words_per_second"], fit)
    if fit_policy["fit_history_status"] != "tracked":
        raise UploadQCError("sentence_fit_not_current")
    fresh = build_final_text_report(data["script.json"], data["prepared_tts.json"], claims,
                                   composition=data["props.json"], seo=data["seo.json"], narration_policy=fit_policy)
    saved = data["final_text_checks.json"]
    if (type(saved.get("schema_version")) is not int or saved["schema_version"] != 1 or
            saved.get("checker_version") != CHECKER_VERSION or saved.get("input_hashes") != fresh["input_hashes"] or saved.get("input_digest") != fresh["input_digest"]):
        raise UploadQCError("final_text_checks_not_current")
    if saved.get("status") not in {"unknown", "pass"} or any(c["status"] == "fail" for c in fresh["checks"]):
        raise UploadQCError("final_text_check_failed")
    if any(s.get("content_kind", "unknown") == "unknown" for s in data["script.json"]["sections"]):
        raise UploadQCError("unknown_content_classification")
    semantic_input, batches = prepare_semantic_plan(
        data["script.json"], data["prepared_tts.json"], claims, fresh,
        composition=data["props.json"], seo=data["seo.json"],
    )
    review = data["semantic_review.json"]
    batch_responses = review.get("batch_responses") if len(batches) > 1 else [review.get("response")]
    if (data["semantic_input.json"] != semantic_input or data["semantic_attempt"] != review or
            review.get("model") != profile["critic_model"] or review.get("prompt_version") != PROMPT_VERSION or
            semantic_input.get("prompt_sha256") != profile["semantic_prompt_sha256"] or
            review.get("attempt_id") != digest({"packet_digest": semantic_input["packet_digest"], "model": review["model"]}) or
            review.get("attempted") is not True or review.get("status") != "reviewed" or saved.get("semantic_status") != "reviewed" or
            validate_semantic_plan_responses(semantic_input, batches, batch_responses, expected_merged=review.get("response"))[0] != "reviewed"):
        raise UploadQCError("semantic_review_not_qualified_or_complete")
    audio = data["audio_qc.json"]
    if (type(audio.get("schema_version")) is not int or audio["schema_version"] != 1 or audio.get("status") != "pass" or audio.get("policy_id") != profile["audio_policy_id"] or
            audio.get("prepared_tts_sha256") != current["artifacts"]["prepared_tts.json"]["sha256"] or
            audio.get("files") != current["audio"] or audio.get("speech_fidelity") != "pass" or audio.get("voice_consistency") != "pass"):
        raise UploadQCError("audio_qc_not_current_or_passed")
    media = data["media_qc.json"]
    if (type(media.get("schema_version")) is not int or media["schema_version"] != 1 or media.get("status") != "pass" or media.get("policy_id") != profile["media_policy_id"] or
            media.get("files") != current["media"] or media.get("full_decode") is not True or media.get("quality_checks") != "pass"):
        raise UploadQCError("media_qc_not_current_or_passed")
    if (media.get("props_sha256") != current["artifacts"]["props.json"]["sha256"] or
            media.get("audio_qc_sha256") != current["artifacts"]["audio_qc.json"]["sha256"] or
            media.get("final_text_input_digest") != fresh["input_digest"]):
        raise UploadQCError("render_inputs_not_bound_to_media_qc")
    duration = media.get("duration_seconds")
    if (type(duration) not in {int, float} or not math.isfinite(duration) or
            abs(duration - seconds) > profile["duration_tolerance_seconds"]):
        raise UploadQCError("measured_duration_not_qualified")
    return {"binding_digest": digest(current), "metadata_sha256": digest(metadata),
            "media_sha256": current["media"][video_path.name]["sha256"] if video_path is not None else None}


def require_upload_qc(job_dir, video_path, metadata):
    """Recompute, never trust flags; real uploading callers hold the job lease.

    Bridge/dry-run preflight is advisory until the uploader repeats this check
    under its lease immediately before remote admission and media requests.
    """
    try:
        if Path(job_dir).is_symlink():
            raise UploadQCError("unsafe_job_path")
        root = Path(job_dir).resolve()
        _, record = _read(root, "upload_qc.json", as_json=True)
        if record is None:
            raise UploadQCError("qc_record_missing")
        if record.get("status") != "pass" or record.get("upload_eligible") is not True:
            raise UploadQCError("qc_record_not_passed")
        _, lifecycle = _read(root, "status.json", as_json=True)
        if not lifecycle or lifecycle.get("status") != "completed" or lifecycle.get("artifacts_expired") or lifecycle.get("draft") is not False:
            raise UploadQCError("job_not_production_complete")
        return _assess(root, record, metadata, video_path)
    except UploadQCError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise UploadQCError("qc_artifact_invalid_or_unavailable") from None


def write_upload_qc(job_dir, media_paths, metadata, research_policy, qualification_id=None):
    """Draft snapshots do not create qualification; today's registry is empty."""
    root = Path(job_dir).resolve()
    record = {"schema_version": 1, "policy_version": POLICY_VERSION, "job_id": root.name,
              "qualification_id": qualification_id, "research_policy": research_policy,
              "media_names": sorted({Path(p).name for p in media_paths}), "status": "blocked", "upload_eligible": False}
    try:
        record["bindings"], _ = _snapshot(root, record["media_names"], metadata)
        record["binding_digest"] = digest(record["bindings"])
        _assess(root, record, metadata)
        record.update(status="pass", upload_eligible=True, reason="qualified_current_artifacts")
    except UploadQCError as exc:
        record["reason"] = exc.code
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        record["reason"] = "qc_artifact_invalid_or_unavailable"
    atomic_write_json(root / "upload_qc.json", record)
    return record
