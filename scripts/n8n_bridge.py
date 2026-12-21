#!/usr/bin/env python3
"""Local HTTP bridge for n8n to reach host-side YouTube factory commands."""

from __future__ import annotations

import hmac
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

_source_root = Path(__file__).resolve().parents[1]
for _app in (_source_root / "video-factory/app", _source_root / "app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break
from video_factory.state import log_job_event, read_json as read_state_json
from video_factory.upload_qc import UploadQCError, require_upload_qc


HOST = os.environ.get("N8N_BRIDGE_HOST", "127.0.0.1").strip() or "127.0.0.1"
PORT = int(os.environ.get("N8N_BRIDGE_PORT", "50092"))
TOKEN = os.environ.get("N8N_BRIDGE_TOKEN", "").strip()
# Auth fails closed: without a configured token every non-health request is
# rejected unless this explicit development-only override is set.
ALLOW_INSECURE = os.environ.get("N8N_BRIDGE_ALLOW_INSECURE", "").strip().lower() in {"1", "true", "yes"}

VIDEOJOB_BIN = os.environ.get("VIDEOJOB_BIN", "/usr/local/bin/videojob").strip() or "/usr/local/bin/videojob"
YOUTUBE_UPLOAD_BIN = os.environ.get("YOUTUBE_UPLOAD_BIN", "/usr/local/bin/youtube-upload").strip() or "/usr/local/bin/youtube-upload"
DRAWIO_DIAGRAM_BIN = os.environ.get("DRAWIO_DIAGRAM_BIN", "/home/user3/n8n_srv/scripts/drawio_diagram.py").strip() or "/home/user3/n8n_srv/scripts/drawio_diagram.py"
DRAWIO_OUTPUT_ROOT = os.environ.get("DRAWIO_OUTPUT_ROOT", "/tmp/n8n-diagrams").strip() or "/tmp/n8n-diagrams"
VIDEO_FACTORY_DATA_ROOT = os.environ.get("VIDEO_FACTORY_DATA_ROOT", "/var/lib/video-factory/data").strip() or "/var/lib/video-factory/data"
VIDEO_FACTORY_BASE_URL = os.environ.get("VIDEO_FACTORY_BASE_URL", "http://127.0.0.1:50090").strip().rstrip("/") or "http://127.0.0.1:50090"
N8N_INSTANCE_ID = os.environ.get("N8N_INSTANCE_ID", "local").strip() or "local"
DEFAULT_POLL_INTERVAL = 15  # Match the videojob CLI default.
MAX_JSON_BODY_BYTES = 1024 * 1024


class BridgeRequestError(ValueError):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    raw_length = str(handler.headers.get("Content-Length", "0") or "0").strip()
    try:
        length = int(raw_length)
    except ValueError:
        raise BridgeRequestError("invalid Content-Length", HTTPStatus.BAD_REQUEST) from None
    if length < 0:
        raise BridgeRequestError("invalid Content-Length", HTTPStatus.BAD_REQUEST)
    if length > MAX_JSON_BODY_BYTES:
        raise BridgeRequestError("request body too large", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
    raw = handler.rfile.read(length) if length > 0 else b"{}"
    if not raw:
        return {}
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("JSON body must be an object")
    return payload


def _command_timeout(cmd: list[str]) -> int:
    if cmd[0] == YOUTUBE_UPLOAD_BIN:
        return 780  # Inside the workflow's 900-second upload request deadline.
    if "--wait-secs" in cmd:
        return max(1, min(int(cmd[cmd.index("--wait-secs") + 1]), 3600)) + 90
    return 120


def _run_json_command(cmd: list[str], extra_env: dict[str, str] | None = None, *, timeout: float | None = None) -> tuple[int, dict[str, Any]]:
    run_env = None
    if extra_env:
        run_env = {**os.environ, **extra_env}
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=run_env, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=_command_timeout(cmd) if timeout is None else timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        return 124, {"ok": False, "error": "helper timed out", "status_code": 504, "exit_code": 124}
    stdout = (stdout or "").strip()
    stderr = (stderr or "").strip()
    payload: dict[str, Any]

    if stdout:
        try:
            parsed = json.loads(stdout)
        except json.JSONDecodeError:
            parsed = {"ok": False, "error": "command returned non-JSON output", "stdout": stdout}
        if isinstance(parsed, dict):
            payload = parsed
        else:
            payload = {"ok": False, "error": "command returned non-object JSON", "stdout": stdout}
    else:
        payload = {"ok": process.returncode == 0}

    if stderr:
        payload.setdefault("stderr", stderr)
    payload.setdefault("exit_code", process.returncode)
    return process.returncode, payload


def _command_http_status(path: str, exit_code: int, payload: dict[str, Any]) -> HTTPStatus:
    if exit_code == 0:
        return HTTPStatus.OK
    if payload.get("status_code") in {400, 401, 403, 404, 409, 410, 422, 429, 503, 504, 507}:
        return HTTPStatus(payload["status_code"])
    return HTTPStatus.BAD_GATEWAY


PREVIEW_JOB_ID = re.compile(r"job_[0-9a-f]{8}")
PREVIEW_STATUSES = {"queued", "processing", "running", "completed", "failed"}
PREVIEW_DIAGNOSTIC_STATUSES = {"pass", "fail", "unknown", "not_run"}
PREVIEW_STAGES = {
    "queue", "decision", "research", "architect", "script", "polish", "verify", "text_checks",
    "audio", "diagram", "render", "compress", "enhance",
    "mix_diagnostics", "visual_qc", "finalize",
}
PREVIEW_OUTCOMES = {"in_progress", "completed", "failed", "expired", "unknown"}
PREVIEW_MAX_DURATION_SECONDS = 3600
PREVIEW_MAX_STAGE_SECONDS = 86400


def _preview_summary(job_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Project helper reports, not evidence of availability or QC approval."""
    if (payload.get("ok") is not True or payload.get("job_id") != job_id
            or not isinstance(payload.get("status"), str)
            or payload["status"] not in PREVIEW_STATUSES):
        raise ValueError("invalid preview report")
    seo = payload.get("seo")
    seo = seo if isinstance(seo, dict) else {}

    def present(name: str) -> bool:
        value = seo.get(name)
        return isinstance(value, str) and bool(value.strip())

    def reported(name: str, allowed: set[str]) -> str:
        value = payload.get(name)
        return value if isinstance(value, str) and value in allowed else "unknown"

    def duration(name: str) -> int | float | None:
        value = payload.get(name)
        # Status lengths describe the producer's timeline, not probed media.
        # Zero/absent auto targets and malformed or oversized reports are unknown.
        return value if (type(value) in (int, float)
                         and 0 < value <= PREVIEW_MAX_DURATION_SECONDS
                         and math.isfinite(value)) else None

    def section_count(name: str) -> int | None:
        value = payload.get(name)
        return value if type(value) is int and 0 <= value <= 64 else None

    location = None
    # Missing expiry is the legacy unexpired state; malformed flags fail closed.
    if TOKEN and payload["status"] == "completed" and payload.get("artifacts_expired", False) is False:
        location = {"path": f"/videojob/download/{job_id}", "header_auth_required": True}
    # Only recognize the producer's exact job-bound locations; never resolve,
    # probe or forward supplied paths. Presence is an unverified report, not QC.
    thumbnail_status = "unknown"
    thumbnail = payload.get("thumbnail_path")
    if "thumbnail_path" in payload and thumbnail is None:
        thumbnail_status = "reported_absent"
    elif (payload["status"] == "completed" and payload.get("artifacts_expired", False) is False
          and isinstance(thumbnail, str) and thumbnail in {
              f"/app/data/{job_id}/thumbnail.png",
              str(Path(VIDEO_FACTORY_DATA_ROOT) / job_id / "thumbnail.png"),
          }):
        thumbnail_status = "reported_present"
    showcase_status = reported("showcase_inputs_status", {"prepared", "incomplete"})
    stage = reported("stage", PREVIEW_STAGES)
    if payload.get("artifacts_expired") is True:
        outcome = "expired"
    elif payload["status"] == "completed":
        outcome = "completed"
    elif payload["status"] == "failed":
        outcome = "failed"
    elif payload["status"] in {"queued", "processing", "running"}:
        outcome = "in_progress"
    else:
        outcome = "unknown"
    sec_done = section_count("section_completed")
    sec_total = section_count("section_total")
    if sec_done is not None and sec_total is not None and sec_done > sec_total:
        sec_done = None
        sec_total = None
    raw_durations = payload.get("stage_durations_seconds")
    stage_durations: dict[str, float] = {}
    if isinstance(raw_durations, dict):
        for key in sorted(PREVIEW_STAGES):
            val = raw_durations.get(key)
            if type(val) in (int, float) and math.isfinite(val) and 0 <= val <= PREVIEW_MAX_STAGE_SECONDS:
                stage_durations[key] = round(float(val), 3)
    render_seconds = stage_durations.get("render")
    total_elapsed_seconds = round(sum(stage_durations.values()), 3) if stage_durations else None
    artifacts = None
    if location is not None:
        subtitle_val = payload.get("subtitle_path")
        has_subtitles = isinstance(subtitle_val, str) and subtitle_val in {
            f"/app/data/{job_id}/subtitles.srt",
            str(Path(VIDEO_FACTORY_DATA_ROOT) / job_id / "subtitles.srt"),
        }
        artifacts = {
            "download_path": f"/videojob/download/{job_id}",
            "thumbnail_path": f"/videojob/thumbnail/{job_id}" if thumbnail_status == "reported_present" else None,
            "subtitles_path": f"/videojob/subtitles/{job_id}" if has_subtitles else None,
            "header_auth_required": True,
        }
    return {
        "ok": True,
        "job_id": job_id,
        "status": payload["status"],
        "stage": stage,
        "outcome": outcome,
        "progress": {
            "section_completed": sec_done,
            "section_total": sec_total,
        },
        "timing": {
            "stage_durations_seconds": stage_durations,
            "render_seconds": render_seconds,
            "total_elapsed_seconds": total_elapsed_seconds,
        },
        "qc": {
            "assessment": "reported_unverified",
            "upload_qc_status": reported("upload_qc_status", {"blocked", "pass", "unknown"}),
            "quality_status": reported("quality_status", {"pass", "fail", "unknown", "not_run"}),
            "quality_diagnostic_status": reported("quality_diagnostic_status", PREVIEW_DIAGNOSTIC_STATUSES),
            "mix_diagnostic_status": reported("mix_diagnostic_status", PREVIEW_DIAGNOSTIC_STATUSES),
            "final_text_check_status": reported("final_text_check_status", PREVIEW_DIAGNOSTIC_STATUSES),
        },
        "seo": {
            "assessment": "unassessed",
            "title_present": present("youtube_title"),
            "thumbnail_text_present": present("thumbnail_text"),
            "pinned_comment_present": present("pinned_comment"),
        },
        "download": location,
        "artifacts": artifacts,
        "thumbnail_status": thumbnail_status,
        "requested_duration_seconds": duration("requested_duration_seconds"),
        "measured_duration_seconds": duration("measured_duration_seconds"),
        "duration_assessment": "Reported timeline estimate only; not media-probed, billed or certified",
        **({"showcase_inputs_status": showcase_status} if showcase_status != "unknown" else {}),
        "upload_eligible": False,
    }


def _preview_status(handler: BaseHTTPRequestHandler, path: str, query: str) -> None:
    job_id = path.removeprefix("/videojob/status/")
    if (query != "view=preview" or handler.path != path + "?view=preview"
            or PREVIEW_JOB_ID.fullmatch(job_id) is None):
        _json_response(handler, HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid_preview_request"})
        return
    try:
        exit_code, payload = _run_json_command([VIDEOJOB_BIN, "status", "--job-id", job_id])
        if exit_code != 0:
            code = HTTPStatus.GATEWAY_TIMEOUT if exit_code == 124 else HTTPStatus.BAD_GATEWAY
            _json_response(handler, code, {"ok": False, "error": "preview_status_unavailable"})
            return
        summary = _preview_summary(job_id, payload)
    except Exception:
        _json_response(handler, HTTPStatus.BAD_GATEWAY, {"ok": False, "error": "preview_status_unavailable"})
        return
    _json_response(handler, HTTPStatus.OK, summary)


def _stream_factory_asset(handler: BaseHTTPRequestHandler, job_id: str, factory_path_prefix: str, *, timeout: int = 600) -> None:
    """Proxy a rendered factory asset in chunks; multi-hundred-MB renders must not
    be buffered whole in bridge memory."""
    headers = {}
    if TOKEN:
        headers["X-N8N-Bridge-Token"] = TOKEN
    req = urllib.request.Request(f"{VIDEO_FACTORY_BASE_URL}{factory_path_prefix}/{job_id}", method="GET", headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        handler.send_response(HTTPStatus.OK)
        handler.send_header("Content-Type", resp.headers.get("Content-Type", "application/octet-stream") or "application/octet-stream")
        content_length = resp.headers.get("Content-Length")
        if content_length:
            handler.send_header("Content-Length", content_length)
        content_disposition = resp.headers.get("Content-Disposition")
        if content_disposition:
            handler.send_header("Content-Disposition", content_disposition)
        handler.end_headers()
        shutil.copyfileobj(resp, handler.wfile, length=1024 * 1024)


def _stream_video_download(handler: BaseHTTPRequestHandler, job_id: str) -> None:
    """Proxy the video download in chunks; multi-hundred-MB renders must not
    be buffered whole in bridge memory."""
    _stream_factory_asset(handler, job_id, "/download", timeout=600)


def _proxy_asset_get(handler: BaseHTTPRequestHandler, job_id: str, factory_path_prefix: str, label: str, *, timeout: int = 120) -> None:
    try:
        if factory_path_prefix == "/download":
            _stream_video_download(handler, job_id)
        else:
            _stream_factory_asset(handler, job_id, factory_path_prefix, timeout=timeout)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        http_status = HTTPStatus(exc.code) if 400 <= exc.code < 500 else HTTPStatus.BAD_GATEWAY
        _json_response(handler, http_status, {"ok": False, "error": f"{label} http {exc.code}", "detail": detail[:500]})
    except urllib.error.URLError as exc:
        _json_response(handler, HTTPStatus.BAD_GATEWAY, {"ok": False, "error": str(exc)})


def _proxy_factory_json(
    handler: BaseHTTPRequestHandler,
    method: str,
    factory_path: str,
    body: dict[str, Any] | None = None,
    *,
    timeout: int = 180,
) -> None:
    headers: dict[str, str] = {}
    if TOKEN:
        headers["X-N8N-Bridge-Token"] = TOKEN
    data: bytes | None = None
    if method == "POST":
        headers["Content-Type"] = "application/json"
        data = json.dumps(body or {}, ensure_ascii=True).encode("utf-8")
    req = urllib.request.Request(
        f"{VIDEO_FACTORY_BASE_URL}{factory_path}",
        data=data,
        method=method,
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            payload = json.loads(raw) if raw.strip() else {}
            if not isinstance(payload, dict):
                raise ValueError("invalid factory json response")
            _json_response(handler, HTTPStatus(resp.status), payload)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        exc.close()
        http_status = HTTPStatus(exc.code) if 400 <= exc.code < 500 else HTTPStatus.BAD_GATEWAY
        try:
            err_obj = json.loads(detail) if detail.strip() else {}
        except ValueError:
            err_obj = {}
        if isinstance(err_obj, dict) and err_obj.get("detail"):
            _json_response(handler, http_status, {"ok": False, "error": str(err_obj["detail"])[:300]})
        else:
            _json_response(handler, http_status, {"ok": False, "error": f"factory http {exc.code}", "detail": detail[:500]})
    except (urllib.error.URLError, ValueError, json.JSONDecodeError) as exc:
        _json_response(handler, HTTPStatus.BAD_GATEWAY, {"ok": False, "error": str(exc)})


def _requeue_video_job(handler: BaseHTTPRequestHandler, body: dict[str, Any]) -> None:
    job_id = str(body.get("job_id", "")).strip()
    if PREVIEW_JOB_ID.fullmatch(job_id) is None:
        _json_response(handler, HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid job_id"})
        return
    headers = {}
    if TOKEN:
        headers["X-N8N-Bridge-Token"] = TOKEN
    req = urllib.request.Request(f"{VIDEO_FACTORY_BASE_URL}/jobs/{job_id}/requeue", data=b"", method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            payload = json.loads(raw) if raw.strip() else {}
            if not isinstance(payload, dict):
                raise ValueError("invalid requeue response")
            log_job_event(None, job_id, "bridge_requeue_ok", level="INFO", stage="bridge", message="Requeued job via factory API", service="n8n-bridge")
            _json_response(handler, HTTPStatus.OK, payload)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        http_status = HTTPStatus(exc.code) if 400 <= exc.code < 500 else HTTPStatus.BAD_GATEWAY
        log_job_event(None, job_id, "bridge_requeue_error", level="ERROR", stage="bridge", message=f"requeue http {exc.code}: {detail[:300]}", service="n8n-bridge")
        _json_response(handler, http_status, {"ok": False, "error": f"requeue http {exc.code}", "detail": detail[:500]})
    except (urllib.error.URLError, ValueError, json.JSONDecodeError) as exc:
        log_job_event(None, job_id, "bridge_requeue_error", level="ERROR", stage="bridge", message=str(exc), service="n8n-bridge")
        _json_response(handler, HTTPStatus.BAD_GATEWAY, {"ok": False, "error": str(exc)})


def _require_auth(handler: BaseHTTPRequestHandler) -> bool:
    if not TOKEN:
        if ALLOW_INSECURE:
            return True
        _json_response(
            handler,
            HTTPStatus.SERVICE_UNAVAILABLE,
            {"ok": False, "error": "bridge token not configured; set N8N_BRIDGE_TOKEN"},
        )
        return False
    provided = handler.headers.get("X-N8N-Bridge-Token", "").strip()
    if hmac.compare_digest(provided, TOKEN):
        return True
    _json_response(handler, HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
    return False


def _append_generation_identity(cmd: list[str], body: dict[str, Any]) -> None:
    execution = str(body.get("n8n_execution_id") or "").strip()
    workflow = str(body.get("n8n_workflow_id") or "legacy").strip()
    key = body.get("idempotency_key")
    if key is not None and (not isinstance(key, str) or not key.strip() or len(key) > 240):
        raise ValueError("invalid idempotency_key")
    if execution:
        if len(execution) > 160 or len(workflow) > 80:
            raise ValueError("invalid execution/workflow identity")
        cmd.extend(["--n8n-execution-id", execution])
        key = key or f"n8n:{N8N_INSTANCE_ID}:{workflow}:{execution}"
    if key:
        if len(key) > 240:
            raise ValueError("idempotency_key is too long")
        cmd.extend(["--idempotency-key", key])


def _append_creative_brief(cmd: list[str], body: dict[str, Any]) -> None:
    # Allowlist creative fields; never copy credentials or request identity into
    # the brief. Membership, not truthiness, preserves explicit []/False/null.
    fields = (
        "audience", "key_points", "tone", "draft", "background_music",
        "captions_enabled", "three_pilot_enabled", "visual_test_preset",
        "delivery_targets", "seed_sources", "spine_template", "target_duration_seconds",
        "tts_voice", "tts_speed", "tts_provider", "call_to_action",
        "presenter", "description_footer", "theme_palette", "script_model",
        "reasoning_effort", "frame_color",
        "research_enabled", "research_recency_days", "visual_focus",
        "motion_mode", "three_d_mode", "diagram_engine", "thumbnail_mode",
        "aspect_ratio", "source_job_id",
    )
    brief = {name: body[name] for name in fields if name in body}
    for name in ("captions_enabled", "three_pilot_enabled"):
        if name in brief and type(brief[name]) is not bool:
            raise ValueError(f"invalid creative brief type for {name}")
    if brief.get("visual_test_preset", "") not in ("", "lease-showcase-v1"):
        raise ValueError("invalid visual_test_preset")
    for name in (
        "tts_voice", "tts_provider", "call_to_action", "presenter",
        "description_footer", "theme_palette", "script_model",
        "reasoning_effort", "frame_color", "visual_focus",
        "motion_mode", "three_d_mode", "diagram_engine", "thumbnail_mode",
        "aspect_ratio", "source_job_id",
    ):
        if name in brief and brief[name] is not None and not isinstance(brief[name], str):
            raise ValueError(f"invalid creative brief type for {name}")
    if "tts_voice" in brief and brief["tts_voice"]:
        voice = brief["tts_voice"].strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", voice):
            raise ValueError("invalid creative brief value for tts_voice")
    if "tts_provider" in brief and brief["tts_provider"]:
        if brief["tts_provider"].strip().lower() not in {"kokoro", "openai", "edge-tts"}:
            raise ValueError("invalid creative brief value for tts_provider")
    if "call_to_action" in brief and brief["call_to_action"] and len(" ".join(brief["call_to_action"].split())) > 120:
        raise ValueError("invalid creative brief value for call_to_action")
    if "presenter" in brief and brief["presenter"] and len(" ".join(brief["presenter"].split())) > 80:
        raise ValueError("invalid creative brief value for presenter")
    if "description_footer" in brief and brief["description_footer"]:
        cleaned_footer = re.sub(
            r"\n{3,}", "\n\n", brief["description_footer"].replace("\r\n", "\n").replace("\r", "\n").strip()
        )
        if len(cleaned_footer) > 600:
            raise ValueError("invalid creative brief value for description_footer")
    if "theme_palette" in brief and brief["theme_palette"]:
        if brief["theme_palette"].strip().lower() not in {
            "auto", "midnight-cyan", "teal-frost", "indigo-violet", "emerald-ops",
            "purple-neon", "amber-incident", "rose-pulse", "editorial-obsidian",
            "editorial-contrast", "studio-cobalt",
        }:
            raise ValueError("invalid creative brief value for theme_palette")
    if "script_model" in brief and brief["script_model"]:
        cleaned_model = brief["script_model"].strip()
        if cleaned_model.lower() not in {"auto", "default"} and (
            len(cleaned_model) > 120
            or ".." in cleaned_model
            or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,40}/[a-z0-9][a-z0-9._:-]{0,80}", cleaned_model)
        ):
            raise ValueError("invalid creative brief value for script_model")
    if "reasoning_effort" in brief and brief["reasoning_effort"]:
        if brief["reasoning_effort"].strip().lower() not in {
            "auto", "default", "none", "minimal", "low", "medium", "high", "xhigh",
        }:
            raise ValueError("invalid creative brief value for reasoning_effort")
    if "frame_color" in brief and brief["frame_color"]:
        if brief["frame_color"].strip().lower() not in {
            "auto", "default", "purple", "cyan", "emerald", "blue", "amber", "rose", "theme", "none",
        }:
            raise ValueError("invalid creative brief value for frame_color")
    if "research_enabled" in brief and brief["research_enabled"] is not None:
        re_val = brief["research_enabled"]
        if type(re_val) is not bool and not (isinstance(re_val, str) and re_val.strip().lower() in {"", "auto", "default"}):
            raise ValueError("invalid creative brief value for research_enabled")
    if "research_recency_days" in brief and brief["research_recency_days"] is not None:
        days_val = brief["research_recency_days"]
        if isinstance(days_val, bool) or type(days_val) is not int or (days_val != 0 and not 1 <= days_val <= 365):
            raise ValueError("invalid creative brief value for research_recency_days")
    if "visual_focus" in brief and brief["visual_focus"]:
        if brief["visual_focus"].strip().lower() not in {"auto", "diagrams", "code", "motion", "tables", "editorial"}:
            raise ValueError("invalid creative brief value for visual_focus")
    if "motion_mode" in brief and brief["motion_mode"]:
        if brief["motion_mode"].strip().lower() not in {"auto", "on", "off"}:
            raise ValueError("invalid creative brief value for motion_mode")
    if "three_d_mode" in brief and brief["three_d_mode"]:
        if brief["three_d_mode"].strip().lower() not in {"auto", "on", "off"}:
            raise ValueError("invalid creative brief value for three_d_mode")
    if "diagram_engine" in brief and brief["diagram_engine"]:
        if brief["diagram_engine"].strip().lower() not in {"auto", "remotion_elk", "drawio", "off"}:
            raise ValueError("invalid creative brief value for diagram_engine")
    if "thumbnail_mode" in brief and brief["thumbnail_mode"]:
        if brief["thumbnail_mode"].strip().lower() not in {"auto", "default", "remotion_data", "metric_contrast", "blueprint_schematic", "editorial_poster", "ai_hybrid", "bold_banner", "split_vs", "remotion_template"}:
            raise ValueError("invalid creative brief value for thumbnail_mode")
    if "aspect_ratio" in brief and brief["aspect_ratio"]:
        if brief["aspect_ratio"].strip().lower() not in {"auto", "default", "16:9", "9:16"}:
            raise ValueError("invalid creative brief value for aspect_ratio")
    if "source_job_id" in brief and brief["source_job_id"]:
        if not re.fullmatch(r"job_[0-9a-f]{8}", brief["source_job_id"].strip()):
            raise ValueError("invalid creative brief value for source_job_id")
    if "tts_speed" in brief and brief["tts_speed"] is not None:
        spd = brief["tts_speed"]
        if isinstance(spd, bool) or not isinstance(spd, (int, float)) or not math.isfinite(spd):
            raise ValueError("invalid creative brief type for tts_speed")
        if float(spd) != 0.0 and not 0.75 <= float(spd) <= 1.35:
            raise ValueError("invalid creative brief value for tts_speed")
    if brief:
        cmd.extend(["--brief-json", json.dumps(brief)])


def _build_videojob_start(body: dict[str, Any]) -> list[str]:
    topic = str(body.get("topic", "")).strip()
    if not topic:
        raise ValueError("topic is required")
    # 0 = auto: the server derives duration from the topic text or lets the
    # architect pass size the video for the material.
    duration = int(body.get("duration_minutes", body.get("duration", 0)))
    cmd = [VIDEOJOB_BIN, "start", "--topic", topic, "--duration", str(duration)]
    _append_generation_identity(cmd, body)
    _append_creative_brief(cmd, body)
    if bool(body.get("render_drawio_diagrams", False)):
        cmd.append("--drawio-diagrams")
    chat_id = str(body.get("telegram_chat_id", "")).strip()
    if chat_id:
        cmd.extend(["--telegram-chat-id", chat_id])
    return cmd


def _build_videojob_run(body: dict[str, Any]) -> list[str]:
    topic = str(body.get("topic", "")).strip()
    if not topic:
        raise ValueError("topic is required")
    # 0 = auto: the server derives duration from the topic text or lets the
    # architect pass size the video for the material.
    duration = int(body.get("duration_minutes", body.get("duration", 0)))
    wait_secs = int(body.get("wait_secs", 900))
    poll_interval = int(body.get("poll_interval", DEFAULT_POLL_INTERVAL))
    cmd = [
        VIDEOJOB_BIN,
        "run",
        "--topic",
        topic,
        "--duration",
        str(duration),
        "--wait-secs",
        str(wait_secs),
        "--poll-interval",
        str(poll_interval),
    ]
    _append_generation_identity(cmd, body)
    _append_creative_brief(cmd, body)
    if bool(body.get("render_drawio_diagrams", False)):
        cmd.append("--drawio-diagrams")
    chat_id = str(body.get("telegram_chat_id", "")).strip()
    if chat_id:
        cmd.extend(["--telegram-chat-id", chat_id])
    return cmd


def _build_videojob_wait(body: dict[str, Any]) -> list[str]:
    job_id = str(body.get("job_id", "")).strip()
    if not job_id:
        raise ValueError("job_id is required")
    wait_secs = int(body.get("wait_secs", 900))
    poll_interval = int(body.get("poll_interval", DEFAULT_POLL_INTERVAL))
    return [
        VIDEOJOB_BIN,
        "wait",
        "--job-id",
        job_id,
        "--wait-secs",
        str(wait_secs),
        "--poll-interval",
        str(poll_interval),
    ]


CONTAINER_DATA_PREFIX = "/app/data/"
JOB_UPLOAD_STATUS_FIELDS = ("youtube_output_path", "selected_output_path", "compressed_output_path")
JOB_UPLOAD_FALLBACK_NAMES = ("output_youtube.mp4", "output_compressed.mp4", "output.mp4")


def _job_dir_for(job_id: str) -> Path:
    if not job_id or not all(char.isalnum() or char in "_-" for char in job_id):
        raise ValueError("invalid job_id")
    data_root = Path(VIDEO_FACTORY_DATA_ROOT).resolve()
    if (data_root / job_id).is_symlink():
        raise ValueError("job directory symlinks are not allowed")
    job_dir = (data_root / job_id).resolve()
    if job_dir.parent != data_root:
        raise ValueError("invalid job_id")
    return job_dir


def _resolve_job_upload_file(job_id: str) -> tuple[Path, dict[str, Any]]:
    """Map a completed job's status to a validated host path for upload."""
    job_dir = _job_dir_for(job_id)
    status_path = job_dir / "status.json"
    if not status_path.exists():
        raise ValueError(f"unknown job_id {job_id}")
    status = read_state_json(status_path)
    if str(status.get("status", "")).strip() != "completed":
        raise ValueError(f"job {job_id} is not completed (status={status.get('status')})")
    delivery = read_state_json(job_dir / "delivery.json")
    youtube = delivery.get("youtube", {})
    if not isinstance(youtube, dict):
        raise ValueError("invalid delivery state")
    if youtube.get("video_id") and not (status.get("seo") or {}).get("youtube_title"):
        status = {**status, "seo": {**(status.get("seo") or {}), "youtube_title": "Previously uploaded video"}}
    if status.get("artifacts_expired"):
        if youtube.get("video_id"):
            return job_dir / "output_youtube.mp4", status  # CLI returns the durable ID without opening media.
        raise BridgeRequestError("Job artifacts have expired", 410)

    candidates: list[str] = []
    for field in JOB_UPLOAD_STATUS_FIELDS:
        value = str(status.get(field) or "").strip()
        if value:
            candidates.append(value)
    candidates.extend(JOB_UPLOAD_FALLBACK_NAMES)

    for raw in candidates:
        # Status paths may be container paths under /app/data or names
        # relative to the job dir; both reduce to a file inside job_dir.
        if raw.startswith(CONTAINER_DATA_PREFIX):
            raw = raw[len(CONTAINER_DATA_PREFIX):]
            raw = raw.split("/", 1)[1] if "/" in raw else raw
        elif raw.startswith("/"):
            continue
        candidate = (job_dir / raw).resolve()
        if candidate.is_file() and candidate.is_relative_to(job_dir):
            return candidate, status
    if youtube.get("video_id"):
        return job_dir / "output_youtube.mp4", status
    raise ValueError(f"no uploadable output found for job {job_id}")


CAPTION_LANGUAGE_RE = re.compile(r"^[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{2,8})?$")


def _resolve_job_attachment_file(job_dir: Path, filename: str) -> Path:
    raw_path = job_dir / filename
    if raw_path.is_symlink():
        raise BridgeRequestError(f"{filename} symlinks are not allowed", 400)
    resolved = raw_path.resolve()
    if not resolved.is_relative_to(job_dir) or not resolved.is_file():
        raise BridgeRequestError(f"{filename} not found for job", 404)
    return resolved


def _build_youtube_upload(body: dict[str, Any], *, access_token: str = "") -> tuple[list[str], dict[str, str]]:
    privacy = body.get("privacy_status", "private")
    if privacy != "private":
        raise ValueError("Generation uploads must be private; publish separately after operator review")
    operator_approved = body.get("operator_approved") is True
    job_id = str(body.get("job_id", "")).strip()
    if operator_approved and not job_id:
        raise BridgeRequestError("operator_approved requires a completed job_id", 400)
    file_path = str(body.get("file", body.get("path", ""))).strip()
    raw_title = body.get("title")
    if raw_title is not None and not isinstance(raw_title, str):
        raise BridgeRequestError("invalid title", 400)
    title = (raw_title or "").strip()
    if raw_title is not None and len(title) > 100:
        raise BridgeRequestError("title too long (max 100 chars)", 400)
    seo: dict[str, Any] = {}

    extra_env: dict[str, str] = {}
    if job_id:
        resolved, status = _resolve_job_upload_file(job_id)
        file_path = str(resolved)
        seo = status.get("seo") or {}
        # The bridge validated containment in the job dir, so extend the
        # uploader allowlist to the live data root for this invocation.
        extra_env["YOUTUBE_UPLOAD_ALLOWED_DIRS"] = f"/tmp:{Path(VIDEO_FACTORY_DATA_ROOT).resolve()}"
    if not title:
        title = str(seo.get("youtube_title") or "").strip()
    if not file_path:
        raise ValueError("job_id or file is required")
    if not title:
        raise ValueError("title is required")

    raw_description = body.get("description")
    if raw_description is not None and not isinstance(raw_description, str):
        raise BridgeRequestError("invalid description", 400)
    if raw_description is not None:
        description = raw_description.replace("\r\n", "\n").replace("\r", "\n")
        if len(description) > 5000:
            raise BridgeRequestError("description too long (max 5000 chars)", 400)
        if not description and not operator_approved:
            description = str(seo.get("youtube_description") or "")
    else:
        description = str(seo.get("youtube_description") or "")

    raw_category = body.get("category_id")
    category_id = "28" if raw_category in (None, "") else str(raw_category).strip()
    if isinstance(raw_category, bool) or not re.fullmatch(r"\d{1,2}", category_id) or not 1 <= int(category_id) <= 99:
        raise BridgeRequestError("invalid category_id", 400)

    cmd = [
        YOUTUBE_UPLOAD_BIN,
        "--file",
        file_path,
        "--title",
        title,
        "--description",
        description,
        "--privacy-status",
        privacy,
        "--category-id",
        category_id,
        "--timeout",
        str(body.get("timeout", 120)),
    ]
    if job_id:
        job_dir = _job_dir_for(job_id)
        cmd.extend(["--job-dir", str(job_dir)])
    elif body.get("upload_thumbnail") is True or body.get("upload_captions") is True:
        raise BridgeRequestError("job_id is required for attachment upload", 400)

    if body.get("upload_thumbnail") is True:
        thumb_file = _resolve_job_attachment_file(job_dir, "thumbnail.png")
        cmd.extend(["--thumbnail", str(thumb_file)])
    if body.get("upload_captions") is True:
        cap_file = _resolve_job_attachment_file(job_dir, "subtitles.srt")
        cap_lang = str(body.get("caption_language") or "en").strip()
        if not CAPTION_LANGUAGE_RE.fullmatch(cap_lang):
            raise BridgeRequestError("invalid caption_language", 400)
        cap_name = str(body.get("caption_name") or "English").strip()[:100] or "English"
        cmd.extend(["--captions", str(cap_file), "--caption-language", cap_lang, "--caption-name", cap_name])

    raw_tags = body.get("tags")
    if raw_tags is not None:
        if isinstance(raw_tags, list):
            tags = ",".join(str(tag).strip() for tag in raw_tags if isinstance(tag, str) and tag.strip())
        elif isinstance(raw_tags, str):
            tags = ",".join(tag.strip() for tag in raw_tags.split(",") if tag.strip())
        else:
            raise BridgeRequestError("invalid tags", 400)
        if len(tags) > 500:
            raise BridgeRequestError("tags too long (max 500 chars)", 400)
    else:
        seo_tags = seo.get("youtube_tags") or ""
        if isinstance(seo_tags, list):
            tags = ",".join(str(tag).strip() for tag in seo_tags if str(tag).strip())
        else:
            tags = str(seo_tags).strip()
    if str(tags).strip():
        cmd.extend(["--tags", str(tags)])
    if bool(body.get("made_for_kids", False)):
        cmd.append("--made-for-kids")
    if operator_approved:
        cmd.append("--operator-approved-private")
    if bool(body.get("dry_run", False)):
        cmd.append("--dry-run")

    if not bool(body.get("dry_run", False)) and not operator_approved:
        # An existing ID skips this QC: its lookup makes no network call, and an
        # attachment write on it is rechecked by the uploader under the job lease
        # (completed, unexpired job; open admission; checked bytes).
        qc_job = _job_dir_for(job_id) if job_id else Path(file_path).parent
        existing = read_state_json(qc_job / "delivery.json").get("youtube", {}) if job_id else {}
        if not (isinstance(existing, dict) and existing.get("video_id")):
            tag_values = [tag.strip() for tag in str(tags).split(",") if tag.strip()]
            snippet = {"title": title, "description": description,
                       "categoryId": category_id}
            if tag_values:
                snippet["tags"] = tag_values
            metadata = {"snippet": snippet, "status": {"privacyStatus": privacy,
                        "selfDeclaredMadeForKids": bool(body.get("made_for_kids", False))}}
            try:
                require_upload_qc(qc_job, Path(file_path), metadata)
            except UploadQCError as exc:
                raise BridgeRequestError(str(exc), 409) from None
            if not job_id:
                cmd.extend(["--job-dir", str(qc_job)])

    if access_token:
        extra_env["YOUTUBE_ACCESS_TOKEN"] = access_token
    return cmd, extra_env


def _safe_name(value: str, default: str) -> str:
    cleaned = "".join(char if char.isalnum() or char in "._-" else "-" for char in value.strip()).strip("-._")
    return cleaned or default


def _build_diagram_render(body: dict[str, Any]) -> list[str]:
    diagram_spec = body.get("diagram_spec")
    if not isinstance(diagram_spec, dict):
        raise ValueError("diagram_spec is required and must be an object")

    base_name = _safe_name(str(body.get("base_name", "diagram")).strip(), "diagram")
    job_id = _safe_name(str(body.get("job_id", "")).strip(), "")
    output_scope = str(body.get("output_scope", "default")).strip().lower()
    if output_scope == "video_factory_job":
        if not job_id:
            raise ValueError("job_id is required for output_scope=video_factory_job")
        output_dir = os.path.join(VIDEO_FACTORY_DATA_ROOT, job_id, "diagrams")
    else:
        output_bucket = job_id or f"request-{int(time.time())}"
        output_dir = os.path.join(DRAWIO_OUTPUT_ROOT, output_bucket)

    export_formats = body.get("export_formats", ["svg", "png"])
    if isinstance(export_formats, str):
        export_formats = [part.strip() for part in export_formats.split(",") if part.strip()]
    if not isinstance(export_formats, list):
        raise ValueError("export_formats must be an array or comma-separated string")

    payload = {
        "base_name": base_name,
        "output_dir": output_dir,
        "export_formats": export_formats,
        "spec": diagram_spec,
    }
    return [sys.executable, DRAWIO_DIAGRAM_BIN, "--payload-json", json.dumps(payload, ensure_ascii=True)]


class Handler(BaseHTTPRequestHandler):
    server_version = "n8n-bridge/1.0"
    # Per socket read/write, so a stalled client cannot hold a thread forever. A
    # long helper run does no socket I/O, and HTTP/1.0 keeps no idle connections.
    timeout = 30

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write("%s - - [%s] %s\n" % (self.address_string(), self.log_date_time_string(), format % args))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        # /health stays reachable without auth so service monitoring keeps
        # working even when the token is missing (everything else fails closed).
        if parsed.path == "/health":
            _json_response(
                self,
                HTTPStatus.OK,
                {
                    "ok": True,
                    "service": "n8n-bridge",
                    "videojob_bin": VIDEOJOB_BIN,
                    "youtube_upload_bin": YOUTUBE_UPLOAD_BIN,
                    "drawio_diagram_bin": DRAWIO_DIAGRAM_BIN,
                    "drawio_output_root": DRAWIO_OUTPUT_ROOT,
                    "video_factory_data_root": VIDEO_FACTORY_DATA_ROOT,
                    "video_factory_base_url": VIDEO_FACTORY_BASE_URL,
                },
            )
            return

        if not _require_auth(self):
            return

        if parsed.path == "/topics":
            try:
                qs = parse_qs(parsed.query, keep_blank_values=False)
                params: dict[str, str] = {}
                if "status" in qs and qs["status"]:
                    raw_status = str(qs["status"][0]).strip().lower()
                    if raw_status not in {"candidate", "covered", "dismissed", "all"}:
                        raise BridgeRequestError("invalid status filter", 400)
                    params["status"] = raw_status
                if "limit" in qs and qs["limit"]:
                    raw_limit = str(qs["limit"][0]).strip()
                    try:
                        limit_val = int(raw_limit)
                    except ValueError:
                        raise BridgeRequestError("invalid limit", 400) from None
                    if not 1 <= limit_val <= 200:
                        raise BridgeRequestError("limit must be between 1 and 200", 400)
                    params["limit"] = str(limit_val)
                target = f"/topics?{urlencode(params)}" if params else "/topics"
            except BridgeRequestError as exc:
                _json_response(self, HTTPStatus(exc.status_code), {"ok": False, "error": str(exc)})
                return
            _proxy_factory_json(self, "GET", target, timeout=30)
            return

        if parsed.path == "/style/playbook":
            try:
                qs = parse_qs(parsed.query, keep_blank_values=False)
                params = {}
                if "status" in qs and qs["status"]:
                    raw_status = str(qs["status"][0]).strip().lower()
                    if raw_status not in {"all", "candidate", "active", "pinned", "disabled", "enabled"}:
                        raise BridgeRequestError("invalid status filter", 400)
                    params["status"] = raw_status
                if "scope" in qs and qs["scope"]:
                    raw_scope = str(qs["scope"][0]).strip().lower()
                    if raw_scope not in {"all", "title", "hook", "pacing", "thumbnail", "design_system"}:
                        raise BridgeRequestError("invalid scope filter", 400)
                    params["scope"] = raw_scope
                if "limit" in qs and qs["limit"]:
                    try:
                        limit_val = int(str(qs["limit"][0]).strip())
                    except ValueError:
                        raise BridgeRequestError("invalid limit", 400) from None
                    if not 1 <= limit_val <= 200:
                        raise BridgeRequestError("limit must be between 1 and 200", 400)
                    params["limit"] = str(limit_val)
                target = f"/style/playbook?{urlencode(params)}" if params else "/style/playbook"
            except BridgeRequestError as exc:
                _json_response(self, HTTPStatus(exc.status_code), {"ok": False, "error": str(exc)})
                return
            _proxy_factory_json(self, "GET", target, timeout=30)
            return

        if parsed.path == "/style/watchlist":
            _proxy_factory_json(self, "GET", "/style/watchlist", timeout=30)
            return

        if parsed.path.startswith("/videojob/status/"):
            if parsed.query or "?" in self.path:
                _preview_status(self, parsed.path, parsed.query)
                return
            job_id = parsed.path.rsplit("/", 1)[-1].strip()
            if not job_id:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"ok": False, "error": "job_id is required"})
                return
            exit_code, payload = _run_json_command([VIDEOJOB_BIN, "status", "--job-id", job_id])
            http_status = _command_http_status(parsed.path, exit_code, payload)
            _json_response(self, http_status, payload)
            return

        if parsed.path.startswith("/videojob/download/"):
            job_id = parsed.path.rsplit("/", 1)[-1].strip()
            if not job_id:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"ok": False, "error": "job_id is required"})
                return
            _proxy_asset_get(self, job_id, "/download", "video download", timeout=600)
            return

        for route_prefix, factory_prefix, label in (
            ("/videojob/thumbnail/", "/thumbnail", "thumbnail download"),
            ("/videojob/subtitles/", "/subtitles", "subtitles download"),
            ("/videojob/youtube/", "/youtube", "youtube download"),
        ):
            if parsed.path.startswith(route_prefix):
                job_id = parsed.path.removeprefix(route_prefix)
                if PREVIEW_JOB_ID.fullmatch(job_id) is None:
                    _json_response(self, HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid job_id"})
                    return
                _proxy_asset_get(self, job_id, factory_prefix, label, timeout=600 if factory_prefix == "/youtube" else 120)
                return

        _json_response(self, HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:
        if not _require_auth(self):
            return

        try:
            body = _read_json_body(self)
        except Exception as exc:
            _json_response(self, getattr(exc, "status_code", HTTPStatus.BAD_REQUEST), {"ok": False, "error": str(exc)})
            return

        parsed = urlparse(self.path)
        if parsed.path == "/topics/scout":
            try:
                scout_body: dict[str, Any] = {}
                if "max_candidates" in body and body["max_candidates"] is not None:
                    val = body["max_candidates"]
                    if isinstance(val, bool) or type(val) is not int or not 1 <= val <= 10:
                        raise BridgeRequestError("max_candidates must be an integer between 1 and 10", 400)
                    scout_body["max_candidates"] = val
                for bool_key in ("use_tavily", "use_llm", "dry_run"):
                    if bool_key in body and body[bool_key] is not None:
                        if type(body[bool_key]) is not bool:
                            raise BridgeRequestError(f"{bool_key} must be a boolean", 400)
                        scout_body[bool_key] = body[bool_key]
            except BridgeRequestError as exc:
                _json_response(self, HTTPStatus(exc.status_code), {"ok": False, "error": str(exc)})
                return
            _proxy_factory_json(self, "POST", "/topics/scout", scout_body, timeout=180)
            return

        if parsed.path == "/style/scout":
            try:
                style_body: dict[str, Any] = {}
                for int_key, low, high in (
                    ("max_quota_units", 1, 600),
                    ("min_views", 100, 10_000_000),
                    ("max_outliers", 1, 25),
                ):
                    if int_key in body and body[int_key] is not None:
                        val = body[int_key]
                        if isinstance(val, bool) or type(val) is not int or not low <= val <= high:
                            raise BridgeRequestError(f"{int_key} must be an integer between {low} and {high}", 400)
                        style_body[int_key] = val
                for bool_key in ("allow_search", "use_llm", "dry_run", "auto_activate"):
                    if bool_key in body and body[bool_key] is not None:
                        if type(body[bool_key]) is not bool:
                            raise BridgeRequestError(f"{bool_key} must be a boolean", 400)
                        style_body[bool_key] = body[bool_key]
            except BridgeRequestError as exc:
                _json_response(self, HTTPStatus(exc.status_code), {"ok": False, "error": str(exc)})
                return
            _proxy_factory_json(self, "POST", "/style/scout", style_body, timeout=180)
            return

        if parsed.path == "/videojob/requeue":
            _requeue_video_job(self, body)
            return
        extra_env: dict[str, str] = {}
        try:
            if parsed.path == "/videojob/start":
                cmd = _build_videojob_start(body)
            elif parsed.path == "/videojob/run":
                cmd = _build_videojob_run(body)
            elif parsed.path == "/videojob/wait":
                cmd = _build_videojob_wait(body)
            elif parsed.path == "/youtube/upload":
                auth_header = self.headers.get("Authorization", "").strip()
                access_token = ""
                if auth_header.lower().startswith("bearer "):
                    access_token = auth_header[7:].strip()
                cmd, extra_env = _build_youtube_upload(body, access_token=access_token)
            elif parsed.path == "/diagram/render":
                cmd = _build_diagram_render(body)
            else:
                _json_response(self, HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})
                return
        except Exception as exc:
            _json_response(self, getattr(exc, "status_code", HTTPStatus.BAD_REQUEST), {"ok": False, "error": str(exc)})
            return

        exit_code, payload = _run_json_command(cmd, extra_env=extra_env or None)
        http_status = _command_http_status(parsed.path, exit_code, payload)
        log_jid = str((payload.get("job_id") if isinstance(payload, dict) else "") or body.get("job_id") or "").strip()
        if int(http_status) >= 400 or exit_code != 0:
            err_msg = str((payload.get("error") or payload.get("detail") or payload.get("stderr") or "") if isinstance(payload, dict) else "")
            log_job_event(
                None,
                log_jid or "bridge",
                "bridge_command_failed",
                level="ERROR",
                stage=parsed.path.lstrip("/"),
                message=f"http={int(http_status)} rc={exit_code} {err_msg}",
                service="n8n-bridge",
            )
        elif log_jid and parsed.path in {"/videojob/start", "/youtube/upload"}:
            log_job_event(
                None,
                log_jid,
                "bridge_command_ok",
                level="INFO",
                stage=parsed.path.lstrip("/"),
                message=f"http={int(http_status)}",
                service="n8n-bridge",
            )
        _json_response(self, http_status, payload)


def main() -> int:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
