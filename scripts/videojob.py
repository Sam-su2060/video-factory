#!/usr/bin/env python3
"""Video Factory job helper for reliable agent workflows.

This CLI wraps the local video-factory API and prints JSON results so the
agent can follow a deterministic, low-iteration workflow.
"""

from __future__ import annotations

import argparse
from email.utils import mktime_tz, parsedate_tz
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid


BASE_URL = "http://127.0.0.1:50090"
STATE_FILE = os.path.join(tempfile.gettempdir(), f"videojob_last_job_{os.getuid()}.json")
MAX_WAIT_SECS = 3600
# Leave capacity for other requests under the factory's 10/minute limit.
DEFAULT_POLL_INTERVAL = 15
MIN_POLL_INTERVAL = 10
_TTS_VOICE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
THEME_PALETTES = {
    "midnight-cyan", "teal-frost", "indigo-violet", "emerald-ops",
    "purple-neon", "amber-incident", "rose-pulse", "editorial-obsidian",
    "editorial-contrast", "studio-cobalt",
}
_OPENROUTER_MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,40}/[a-z0-9][a-z0-9._:-]{0,80}$")
ALLOWED_SCRIPT_MODELS = {
    "openai/gpt-6.2-sol", "google/gemini-helium", "openai/gpt-6.1-terra",
    "google/gemini-3.8-flash", "google/gemini-4-hydrogen", "google/gemini-4-argon",
    "google/gemini-4-neon", "google/gemini-2.5-flash", "google/gemini-2.5-pro",
    "anthropic/claude-sonnet-4.5", "anthropic/claude-sonnet-4",
    "openai/gpt-4.1", "openai/gpt-4o", "openai/gpt-4o-mini",
    "deepseek/deepseek-chat",
}
ALLOWED_REASONING_EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh"}
FRAME_COLORS = {"purple", "cyan", "emerald", "blue", "amber", "rose", "theme", "none"}
VISUAL_FOCUS_VALUES = {"diagrams", "code", "motion", "tables", "editorial"}
ALLOWED_ASPECT_RATIOS = {"16:9", "9:16"}
_JOB_ID_RE = re.compile(r"^job_[0-9a-f]{8}$")
CREATIVE_BRIEF_FIELDS = {
    "audience", "key_points", "tone", "draft", "background_music",
    "captions_enabled", "three_pilot_enabled", "visual_test_preset",
    "delivery_targets", "seed_sources", "spine_template", "target_duration_seconds",
    "tts_voice", "tts_speed", "tts_provider", "call_to_action",
    "presenter", "description_footer", "theme_palette", "script_model",
    "reasoning_effort", "frame_color",
    "research_enabled", "research_recency_days", "visual_focus",
    "motion_mode", "three_d_mode", "diagram_engine", "thumbnail_mode",
    "aspect_ratio", "source_job_id",
}


def _is_valid_script_model(value: str) -> bool:
    cleaned = value.strip()
    if cleaned.lower() in {"", "auto", "default"}:
        return True
    return len(cleaned) <= 120 and ".." not in cleaned and bool(_OPENROUTER_MODEL_RE.fullmatch(cleaned))


def _build_request_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    token = os.environ.get("N8N_BRIDGE_TOKEN", "").strip()
    if token:
        headers["X-N8N-Bridge-Token"] = token
    return headers


def emit(payload: dict, code: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=True))
    return code


def _load_state() -> dict[str, object]:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:  # noqa: BLE001
        pass
    return {}


def _save_state(state: dict[str, object]) -> None:
    tmp = f"{STATE_FILE}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


def _to_int(value: object, default: int = 0) -> int:
    try:
        return int(str(value))
    except Exception:  # noqa: BLE001
        return default


def _bounded_wait_secs(value: int) -> int:
    return max(1, min(int(value), MAX_WAIT_SECS))


def _normalize_chat_id(value: object) -> str:
    return str(value or "").strip()


def _to_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _validated_brief(brief: dict[str, object] | None) -> dict[str, object]:
    if brief is None:
        return {}
    if not isinstance(brief, dict):
        raise ValueError("creative brief must be a JSON object")
    if set(brief) - CREATIVE_BRIEF_FIELDS:
        raise ValueError("unsupported creative brief field; credentials and request overrides are not allowed")
    brief_aspect_ratio = str(brief.get("aspect_ratio") or "").strip().lower()
    for name, value in brief.items():
        if name in {"captions_enabled", "three_pilot_enabled"}:
            if type(value) is not bool:
                raise ValueError(f"invalid creative brief type for {name}")
            continue
        if name == "visual_test_preset":
            if value not in ("", "lease-showcase-v1"):
                raise ValueError("invalid visual_test_preset")
            continue
        if value is None:
            continue
        if name in {"draft", "background_music"}:
            valid = isinstance(value, bool)
        elif name in {"audience", "tone", "spine_template"}:
            valid = isinstance(value, str)
        elif name == "tts_voice":
            valid = isinstance(value, str) and (value.strip() == "" or bool(_TTS_VOICE_RE.fullmatch(value.strip())))
        elif name == "tts_provider":
            valid = isinstance(value, str) and value.strip().lower() in {"", "kokoro", "openai", "edge-tts"}
        elif name == "call_to_action":
            valid = isinstance(value, str) and len(" ".join(value.split())) <= 120
        elif name == "presenter":
            valid = isinstance(value, str) and len(" ".join(value.split())) <= 80
        elif name == "description_footer":
            valid = isinstance(value, str) and len(
                re.sub(r"\n{3,}", "\n\n", value.replace("\r\n", "\n").replace("\r", "\n").strip())
            ) <= 600
        elif name == "theme_palette":
            valid = isinstance(value, str) and value.strip().lower() in {"", "auto", *THEME_PALETTES}
        elif name == "script_model":
            valid = isinstance(value, str) and _is_valid_script_model(value)
        elif name == "reasoning_effort":
            valid = isinstance(value, str) and value.strip().lower() in {"", "auto", "default", *ALLOWED_REASONING_EFFORTS}
        elif name == "frame_color":
            valid = isinstance(value, str) and value.strip().lower() in {"", "auto", "default", *FRAME_COLORS}
        elif name == "research_enabled":
            valid = type(value) is bool or (isinstance(value, str) and value.strip().lower() in {"", "auto", "default"})
        elif name == "research_recency_days":
            valid = type(value) is int and (value == 0 or 1 <= value <= 365)
        elif name == "visual_focus":
            valid = isinstance(value, str) and value.strip().lower() in {"", "auto", *VISUAL_FOCUS_VALUES}
        elif name == "motion_mode":
            valid = isinstance(value, str) and value.strip().lower() in {"", "auto", "on", "off"}
        elif name == "three_d_mode":
            valid = isinstance(value, str) and value.strip().lower() in {"", "auto", "on", "off"}
        elif name == "diagram_engine":
            valid = isinstance(value, str) and value.strip().lower() in {"", "auto", "remotion_elk", "drawio", "off"}
        elif name == "thumbnail_mode":
            valid = isinstance(value, str) and value.strip().lower() in {"", "auto", "default", "remotion_data", "metric_contrast", "blueprint_schematic", "editorial_poster", "ai_hybrid", "bold_banner", "split_vs", "remotion_template"}
        elif name == "aspect_ratio":
            valid = isinstance(value, str) and value.strip().lower() in {"", "auto", "default", *ALLOWED_ASPECT_RATIOS}
        elif name == "source_job_id":
            valid = isinstance(value, str) and (value.strip() == "" or bool(_JOB_ID_RE.fullmatch(value.strip())))
        elif name == "tts_speed":
            valid = (
                not isinstance(value, bool)
                and isinstance(value, (int, float))
                and math.isfinite(float(value))
                and (float(value) == 0.0 or 0.75 <= float(value) <= 1.35)
            )
        elif name == "target_duration_seconds":
            if brief_aspect_ratio == "9:16":
                valid = type(value) is int and (value == 0 or 45 <= value <= 90)
            else:
                valid = type(value) is int and (value == 0 or 60 <= value <= 600)
        else:
            valid = isinstance(value, list) and all(isinstance(item, str) for item in value)
            if name == "key_points" and isinstance(value, str):
                valid = True
        if not valid:
            raise ValueError(f"invalid creative brief type for {name}")
    return dict(brief)


def _brief_from_args(args: argparse.Namespace) -> dict[str, object]:
    try:
        brief = json.loads(getattr(args, "brief_json", "{}"))
    except (TypeError, ValueError) as exc:
        raise ValueError("brief-json must contain valid JSON") from exc
    if not isinstance(brief, dict):
        raise ValueError("creative brief must be a JSON object")
    return _validated_brief(brief)


def _chat_id_from_args(args: argparse.Namespace, brief: dict[str, object]) -> str:
    # A private showcase must not inherit a delivery destination from the host.
    fallback = "" if brief.get("visual_test_preset") else os.environ.get("ZEROCLAW_TELEGRAM_CHAT_ID", "")
    return _normalize_chat_id(args.telegram_chat_id or fallback)


def _canonical_reuse_brief(brief: dict[str, object] | None) -> dict[str, object]:
    normalized = _validated_brief(brief)
    merged: dict[str, object] = {
        "captions_enabled": False,
        "three_pilot_enabled": False,
        "visual_test_preset": "",
        "tts_voice": "",
        "tts_speed": None,
        "tts_provider": "",
        "call_to_action": "",
        "presenter": "",
        "description_footer": "",
        "theme_palette": "",
        "script_model": "",
        "reasoning_effort": "",
        "frame_color": "",
        "research_enabled": None,
        "research_recency_days": 0,
        "visual_focus": "",
        "motion_mode": "",
        "three_d_mode": "",
        "diagram_engine": "",
        "thumbnail_mode": "",
        "aspect_ratio": "",
        "source_job_id": "",
        **normalized,
    }
    merged["tts_voice"] = str(merged.get("tts_voice") or "").strip()
    merged["tts_provider"] = str(merged.get("tts_provider") or "").strip().lower()
    merged["call_to_action"] = " ".join(str(merged.get("call_to_action") or "").split())
    merged["presenter"] = " ".join(str(merged.get("presenter") or "").split())
    merged["description_footer"] = re.sub(
        r"\n{3,}", "\n\n", str(merged.get("description_footer") or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    )
    palette = str(merged.get("theme_palette") or "").strip().lower()
    merged["theme_palette"] = "" if palette in {"", "auto"} else palette
    model = str(merged.get("script_model") or "").strip()
    merged["script_model"] = "" if model.lower() in {"", "auto", "default"} else model
    effort = str(merged.get("reasoning_effort") or "").strip().lower()
    merged["reasoning_effort"] = "" if effort in {"", "auto", "default"} else effort
    f_color = str(merged.get("frame_color") or "").strip().lower()
    merged["frame_color"] = "" if f_color in {"", "auto", "default"} else f_color
    res_enabled = merged.get("research_enabled")
    merged["research_enabled"] = res_enabled if type(res_enabled) is bool else None
    res_days = merged.get("research_recency_days")
    merged["research_recency_days"] = int(res_days) if type(res_days) is int else 0
    v_focus = str(merged.get("visual_focus") or "").strip().lower()
    merged["visual_focus"] = "" if v_focus in {"", "auto"} else v_focus
    m_mode = str(merged.get("motion_mode") or "").strip().lower()
    merged["motion_mode"] = "" if m_mode in {"", "auto"} else m_mode
    td_mode = str(merged.get("three_d_mode") or "").strip().lower()
    merged["three_d_mode"] = "" if td_mode in {"", "auto"} else td_mode
    diag_eng = str(merged.get("diagram_engine") or "").strip().lower()
    merged["diagram_engine"] = "" if diag_eng in {"", "auto"} else diag_eng
    t_mode = str(merged.get("thumbnail_mode") or "").strip().lower()
    merged["thumbnail_mode"] = "" if t_mode in {"", "auto", "default"} else t_mode
    ar_val = str(merged.get("aspect_ratio") or "").strip().lower()
    merged["aspect_ratio"] = "9:16" if ar_val == "9:16" else ""
    src_jid = str(merged.get("source_job_id") or "").strip()
    merged["source_job_id"] = src_jid
    spd = merged.get("tts_speed")
    merged["tts_speed"] = None if spd is None or float(spd) == 0.0 else round(float(spd), 3)
    return merged


def _same_reuse_scope(
    state: dict[str, object],
    topic: str,
    duration: int,
    telegram_chat_id: str,
    render_drawio_diagrams: bool,
    n8n_execution_id: str,
    idempotency_key: str = "",
    brief: dict[str, object] | None = None,
) -> bool:
    return (
        state.get("topic") == topic
        and _to_int(state.get("duration", 0)) == duration
        and _normalize_chat_id(state.get("telegram_chat_id", "")) == telegram_chat_id
        and _to_bool(state.get("render_drawio_diagrams", False)) == render_drawio_diagrams
        and str(state.get("n8n_execution_id", "") or "").strip() == n8n_execution_id
        and (not idempotency_key or state.get("idempotency_key") == idempotency_key)
        # Default-off flags and empty overrides are equivalent to legacy omission.
        and isinstance(state.get("brief", {}), dict)
        and _canonical_reuse_brief(state.get("brief", {})) == _canonical_reuse_brief(brief)
    )


def request_json(
    method: str, path: str, body: dict[str, object] | None = None, timeout: int = 20
) -> dict[str, object]:
    data = None
    headers = _build_request_headers()
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8")
    return json.loads(text)


def start_job(
    topic: str,
    duration_minutes: int,
    api_key: str,
    telegram_chat_id: str = "",
    render_drawio_diagrams: bool = False,
    n8n_execution_id: str = "",
    idempotency_key: str = "",
    brief: dict[str, object] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "topic": topic,
        "duration_minutes": duration_minutes,
    }
    if api_key:
        payload["openai_api_key"] = api_key
    if render_drawio_diagrams:
        payload["render_drawio_diagrams"] = True
    if telegram_chat_id:
        payload["telegram_chat_id"] = telegram_chat_id
        payload["delivery_targets"] = ["telegram"]
    # Explicit []/False must override legacy chat delivery and server defaults.
    payload.update(_validated_brief(brief))
    if n8n_execution_id:
        payload["n8n_execution_id"] = n8n_execution_id
    if idempotency_key:
        payload["idempotency_key"] = idempotency_key
    return request_json(
        "POST",
        "/generate",
        payload,
        timeout=25,
    )


def start_job_with_retries(
    topic: str,
    duration_minutes: int,
    api_key: str,
    telegram_chat_id: str = "",
    render_drawio_diagrams: bool = False,
    n8n_execution_id: str = "",
    retries: int = 3,
    backoff_secs: float = 1.0,
    idempotency_key: str = "",
    brief: dict[str, object] | None = None,
) -> dict[str, object]:
    brief = _validated_brief(brief)
    idempotency_key = idempotency_key or (f"n8n:local:legacy:{n8n_execution_id}" if n8n_execution_id else f"cli:{uuid.uuid4().hex}")
    last_exc: Exception | None = None
    for attempt in range(max(1, retries)):
        try:
            return start_job(
                topic,
                duration_minutes,
                api_key,
                telegram_chat_id=telegram_chat_id,
                render_drawio_diagrams=render_drawio_diagrams,
                n8n_execution_id=n8n_execution_id,
                idempotency_key=idempotency_key,
                brief=brief,
            )
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code not in {408, 429, 500, 502, 503, 504}:
                raise
            last_exc = e
            if attempt + 1 < max(1, retries):
                time.sleep(backoff_secs * (2**attempt))
                continue
            raise
    raise RuntimeError(f"start request failed: {last_exc}")


def status_job(job_id: str, retries: int = 3, backoff_secs: float = 0.5) -> dict[str, object]:
    last_exc: Exception | None = None
    for attempt in range(max(1, retries)):
        try:
            return request_json("GET", f"/status/{job_id}", timeout=20)
        except Exception as e:  # noqa: BLE001
            if isinstance(e, urllib.error.HTTPError) and e.code == 429:
                raise  # Let the wait loop schedule the next attempt, not the short backoff.
            last_exc = e
            if attempt + 1 < max(1, retries):
                time.sleep(backoff_secs * (2**attempt))
                continue
            raise
    raise RuntimeError(f"status request failed: {last_exc}")


def download_job(job_id: str, out_path: str) -> str:
    headers = _build_request_headers()
    req = urllib.request.Request(f"{BASE_URL}/download/{job_id}", method="GET", headers=headers)
    # Stream to a private temp file beside the target and rename only a complete
    # copy: urllib returns a short body without error when the server hangs up.
    target = os.path.abspath(out_path)
    fd, tmp_path = tempfile.mkstemp(prefix=f".{os.path.basename(target)}.", suffix=".part", dir=os.path.dirname(target))
    try:
        with os.fdopen(fd, "wb") as f, urllib.request.urlopen(req, timeout=120) as resp:
            shutil.copyfileobj(resp, f, length=1024 * 1024)
            declared = resp.headers.get("Content-Length")
            received = f.tell()
        if declared is not None and (not declared.strip().isdigit() or int(declared) != received):
            raise OSError(f"incomplete download: received {received} of {declared} bytes")
        os.replace(tmp_path, out_path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except FileNotFoundError:
            pass
        raise
    return out_path


def _retry_after_secs(error: urllib.error.HTTPError) -> float:
    value = error.headers.get("Retry-After", "") if error.headers is not None else ""
    try:
        return max(0, int(value))
    except ValueError:
        try:
            date = parsedate_tz(value)
            if date is not None:
                return max(0, mktime_tz(date) - time.time())
        except (OverflowError, ValueError):
            pass
    return 0


def wait_for_job(
    job_id: str, wait_secs: int, poll_interval: int, *,
    reuse_checked: bool = False,
    reuse_check_error: Exception | None = None,
) -> dict[str, object]:
    deadline = time.monotonic() + max(1, wait_secs)
    interval = max(MIN_POLL_INTERVAL, poll_interval)
    last: dict[str, object] = {}
    last_error = ""
    # A reuse-path status check already polled this job; wait one interval before the next poll.
    delay = interval if reuse_checked or reuse_check_error is not None else 0
    if reuse_check_error is not None:
        last_error = str(reuse_check_error)
        if isinstance(reuse_check_error, urllib.error.HTTPError) and reuse_check_error.code == 429:
            delay = max(interval, _retry_after_secs(reuse_check_error))
    while (remaining := deadline - time.monotonic()) > 0:
        if delay:
            time.sleep(min(delay, remaining))
            if time.monotonic() >= deadline:
                break
        delay = interval
        try:
            last = status_job(job_id, retries=1)
            last_error = ""
        except Exception as e:  # noqa: BLE001
            last_error = str(e)
            if isinstance(e, urllib.error.HTTPError) and e.code == 429:
                delay = max(interval, _retry_after_secs(e))
            continue
        if str(last.get("status", "")) in ("completed", "failed"):
            return last
    if not last:
        last = {"status": "unknown"}
    if last_error:
        last["error"] = last.get("error") or last_error
    last["timed_out"] = True
    return last


def cmd_start(args: argparse.Namespace) -> int:
    execution_id = str(getattr(args, "n8n_execution_id", "") or "").strip()
    try:
        brief = _brief_from_args(args)
        started = start_job_with_retries(
            args.topic,
            args.duration,
            "",  # Script credentials belong to the factory service, not helper requests.
            telegram_chat_id=_chat_id_from_args(args, brief),
            render_drawio_diagrams=bool(args.drawio_diagrams),
            n8n_execution_id=execution_id,
            idempotency_key=str(getattr(args, "idempotency_key", "") or ""),
            brief=brief,
        )
        return emit({"ok": True, **started})
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        return emit({"ok": False, "error": f"http {e.code}", "status_code": e.code, "detail": detail}, 3)
    except ValueError as e:
        return emit({"ok": False, "error": str(e), "status_code": 400}, 3)
    except Exception as e:  # noqa: BLE001
        return emit({"ok": False, "error": str(e)}, 3)


def _emit_wait_result(job_id: str, status: dict) -> int:
    state = str(status.get("status", ""))
    stage = str(status.get("stage", ""))
    if state == "completed":
        out_path = f"/tmp/{job_id}.mp4"
        try:
            download_job(job_id, out_path)
            return emit(
                {
                    "ok": True,
                    "job_id": job_id,
                    "status": "completed",
                    "stage": stage or "finalize",
                    "path": out_path,
                    "output_size_bytes": status.get("output_size_bytes"),
                    "download_endpoint": status.get("download_endpoint"),
                    "n8n_execution_id": status.get("n8n_execution_id", ""),
                    "seo": status.get("seo", {}),
                }
            )
        except Exception as e:  # noqa: BLE001
            return emit(
                {
                    "ok": False,
                    "job_id": job_id,
                    "status": "download_failed",
                    "stage": stage or "finalize",
                    "error": str(e),
                },
                4,
            )

    if state == "failed":
        return emit(
            {
                "ok": False,
                "job_id": job_id,
                "status": "failed",
                "stage": stage or "unknown",
                "error": status.get("error", "unknown error"),
            },
            5,
        )

    timed_out = bool(status.get("timed_out", False))
    return emit(
        {
            "ok": False,
            "job_id": job_id,
            "status": state or "unknown",
            "stage": stage or "unknown",
            "timed_out": timed_out,
            "error": "job did not complete within wait time" if timed_out else (status.get("error") or "job incomplete"),
        },
        6,
    )


def cmd_wait(args: argparse.Namespace) -> int:
    try:
        wait_secs = _bounded_wait_secs(args.wait_secs)
        status = wait_for_job(args.job_id, wait_secs, args.poll_interval)
        return _emit_wait_result(args.job_id, status)
    except Exception as e:  # noqa: BLE001
        return emit({"ok": False, "job_id": args.job_id, "error": str(e)}, 6)


def cmd_run(args: argparse.Namespace) -> int:
    execution_id = str(getattr(args, "n8n_execution_id", "") or "").strip()
    candidate = ""
    try:
        brief = _brief_from_args(args)
        chat_id = _chat_id_from_args(args, brief)
        wait_secs = _bounded_wait_secs(args.wait_secs)
        job_id = ""
        candidate = ""
        reuse_checked = False
        reuse_check_error: Exception | None = None
        state = _load_state()
        same_topic = _same_reuse_scope(
            state,
            args.topic,
            args.duration,
            chat_id,
            bool(args.drawio_diagrams),
            execution_id,
            str(getattr(args, "idempotency_key", "") or ""),
            brief=brief,
        )
        if same_topic:
            candidate = str(state.get("job_id", ""))
            if candidate:
                try:
                    st = status_job(candidate, retries=2)
                    if str(st.get("status", "")) not in ("completed", "failed"):
                        job_id = candidate
                        reuse_checked = True
                    else:
                        # A finished job is never the answer to a new request, even if the new start times out.
                        candidate = ""
                except Exception as e:  # noqa: BLE001
                    # Under load, status endpoint may briefly fail; keep waiting on known job.
                    job_id = candidate
                    reuse_check_error = e

        if not job_id:
            started = start_job_with_retries(
                args.topic,
                args.duration,
                "",  # Prefer credentials configured in the factory service.
                telegram_chat_id=chat_id,
                render_drawio_diagrams=bool(args.drawio_diagrams),
                n8n_execution_id=execution_id,
                retries=3,
                idempotency_key=str(getattr(args, "idempotency_key", "") or ""),
                brief=brief,
            )
            job_id_obj = started.get("job_id")
            job_id = str(job_id_obj) if job_id_obj is not None else ""
            if not job_id:
                return emit({"ok": False, "error": "missing job_id", "response": started}, 3)
            _save_state(
                {
                    "job_id": job_id,
                    "topic": args.topic,
                    "duration": args.duration,
                    "telegram_chat_id": chat_id,
                    "render_drawio_diagrams": bool(args.drawio_diagrams),
                    "n8n_execution_id": execution_id,
                    "idempotency_key": str(getattr(args, "idempotency_key", "") or ""),
                    "brief": brief,
                    "created_at": int(time.time()),
                }
            )

        status = wait_for_job(
            job_id, wait_secs, args.poll_interval,
            reuse_checked=reuse_checked, reuse_check_error=reuse_check_error,
        )
        return _emit_wait_result(job_id, status)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        return emit({"ok": False, "error": f"http {e.code}", "status_code": e.code, "detail": detail}, 3)
    except ValueError as e:
        return emit({"ok": False, "error": str(e), "status_code": 400}, 3)
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if candidate and ("timed out" in msg.lower() or "timeout" in msg.lower()):
            try:
                status = wait_for_job(candidate, _bounded_wait_secs(args.wait_secs), args.poll_interval)
                return _emit_wait_result(candidate, status)
            except Exception:  # noqa: BLE001
                pass
        return emit({"ok": False, "error": str(e)}, 3)


def cmd_status(args: argparse.Namespace) -> int:
    try:
        status = status_job(args.job_id)
        return emit({"ok": True, "job_id": args.job_id, **status})
    except Exception as e:  # noqa: BLE001
        return emit({"ok": False, "job_id": args.job_id, "error": str(e)}, 6)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="videojob", description="Video Factory helper")
    sub = p.add_subparsers(dest="command", required=True)

    start = sub.add_parser("start", help="Start a new video job")
    start.add_argument("--topic", required=True)
    start.add_argument("--duration", type=int, default=0, help="minutes; 0 = auto (topic/architect decides)")
    start.add_argument("--telegram-chat-id", default="")
    start.add_argument("--drawio-diagrams", action="store_true")
    start.add_argument("--n8n-execution-id", default="")
    start.add_argument("--idempotency-key", default="", help="Stable retry identity; use a new key for an intentional new generation")
    start.add_argument("--brief-json", default="{}", help="Creative brief JSON: audience, key_points, tone, draft, background_music, captions_enabled (boolean; estimated captions, default false), three_pilot_enabled (boolean; default false), visual_test_preset (empty or lease-showcase-v1), delivery_targets, seed_sources, spine_template, target_duration_seconds, tts_voice, tts_speed, tts_provider, call_to_action")
    start.set_defaults(func=cmd_start)

    wait = sub.add_parser("wait", help="Wait for job completion")
    wait.add_argument("--job-id", required=True)
    wait.add_argument("--wait-secs", type=int, default=300)
    wait.add_argument("--poll-interval", type=int, default=DEFAULT_POLL_INTERVAL,
                      help=f"seconds between status polls (minimum {MIN_POLL_INTERVAL})")
    wait.set_defaults(func=cmd_wait)

    run = sub.add_parser("run", help="Start and wait for a job")
    run.add_argument("--topic", required=True)
    run.add_argument("--duration", type=int, default=0, help="minutes; 0 = auto (topic/architect decides)")
    run.add_argument("--wait-secs", type=int, default=600)
    run.add_argument("--poll-interval", type=int, default=DEFAULT_POLL_INTERVAL,
                     help=f"seconds between status polls (minimum {MIN_POLL_INTERVAL})")
    run.add_argument("--telegram-chat-id", default="")
    run.add_argument("--drawio-diagrams", action="store_true")
    run.add_argument("--n8n-execution-id", default="")
    run.add_argument("--idempotency-key", default="")
    run.add_argument("--brief-json", default="{}", help="Creative brief JSON (same fields as start)")
    run.set_defaults(func=cmd_run)

    status = sub.add_parser("status", help="Check current job status")
    status.add_argument("--job-id", required=True)
    status.set_defaults(func=cmd_status)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
