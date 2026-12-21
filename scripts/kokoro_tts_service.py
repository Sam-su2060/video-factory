#!/usr/bin/env python3
"""Local authenticated HTTP TTS service backed by Kokoro-82M ONNX."""

from __future__ import annotations

import argparse
from array import array
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 50093
DEFAULT_MODEL_PATH = "/opt/kokoro-tts/models/kokoro-v1.0.onnx"
DEFAULT_VOICES_PATH = "/opt/kokoro-tts/models/voices-v1.0.bin"
DEFAULT_MODEL_ID = "kokoro-v1.0"
DEFAULT_VOICE = "am_michael"
DEFAULT_LANG = "en-us"

MAX_JSON_BODY_BYTES = 256 * 1024
MAX_TEXT_CHARS = 20000
GALLERY_MAX_TEXT_CHARS = 240
GALLERY_RATE_LIMIT = 12
GALLERY_RATE_WINDOW_SECONDS = 10.0
DEFAULT_PREVIEW_TEXT = (
    "Kubernetes pods restart automatically when a liveness probe fails, protecting production traffic."
)
FFMPEG_ENCODE_TIMEOUT = 60
LANG_RE = re.compile(r"^[a-z]{2}(?:-[a-z]{2})?$")
_VOICE_LANG_PREFIX = {
    "a": "en-us",
    "b": "en-gb",
    "e": "es",
    "f": "fr-fr",
    "h": "hi",
    "i": "it",
    "p": "pt-br",
}

GALLERY_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kokoro TTS Voice Gallery</title>
<style>
  :root {
    --bg: #050a18;
    --panel: rgba(11, 20, 40, 0.92);
    --card: rgba(15, 23, 42, 0.94);
    --border: rgba(56, 189, 248, 0.25);
    --text: #f8fafc;
    --muted: #94a3b8;
    --cyan: #38bdf8;
    --indigo: #818cf8;
    --emerald: #34d399;
    --amber: #f59e0b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: radial-gradient(circle at 18% 12%, #0f1f3d 0%, var(--bg) 58%);
    color: var(--text);
    min-height: 100vh;
  }
  .wrap { max-width: 1180px; margin: 0 auto; padding: 28px 20px 64px; }
  .header {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 16px;
    padding: 20px 24px; border-radius: 20px; background: var(--panel);
    border: 1px solid var(--border); box-shadow: 0 24px 60px rgba(0,0,0,0.45);
  }
  .title { font-size: 24px; font-weight: 800; letter-spacing: -0.02em; margin: 0; }
  .subtitle { color: var(--muted); font-size: 14px; margin-top: 4px; }
  .badge {
    padding: 6px 14px; border-radius: 999px; font-size: 12px; font-weight: 700;
    background: rgba(56,189,248,0.14); border: 1px solid rgba(56,189,248,0.45); color: #7dd3fc;
  }
  .controls {
    margin-top: 18px; padding: 18px 22px; border-radius: 18px; background: var(--panel);
    border: 1px solid rgba(148,163,184,0.18); display: grid; gap: 14px;
  }
  .row { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
  label { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }
  textarea, input[type="search"], select {
    background: #060d1f; color: var(--text); border: 1px solid rgba(148,163,184,0.28);
    border-radius: 12px; padding: 10px 14px; font-size: 14px; font-family: inherit;
  }
  textarea { width: 100%; resize: vertical; min-height: 60px; }
  input[type="search"] { flex: 1; min-width: 220px; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .chip {
    cursor: pointer; padding: 7px 14px; border-radius: 999px; font-size: 13px; font-weight: 600;
    background: rgba(15,23,42,0.9); color: #cbd5e1; border: 1px solid rgba(148,163,184,0.25);
  }
  .chip.active { background: rgba(56,189,248,0.2); border-color: var(--cyan); color: #f8fafc; }
  .player-bar {
    position: sticky; top: 12px; z-index: 20; margin-top: 16px;
    padding: 14px 20px; border-radius: 16px; background: rgba(7, 13, 28, 0.96);
    border: 1px solid rgba(56,189,248,0.38); box-shadow: 0 18px 40px rgba(0,0,0,0.55);
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 14px;
  }
  audio { height: 38px; flex: 1; min-width: 260px; }
  .grid {
    margin-top: 20px; display: grid; gap: 14px;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  }
  .card {
    background: var(--card); border-radius: 16px; padding: 16px;
    border: 1px solid rgba(148,163,184,0.2); display: flex; flex-direction: column; gap: 10px;
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
  }
  .card.is-default { border-color: rgba(52,211,153,0.55); }
  .card.playing { border-color: var(--cyan); box-shadow: 0 0 24px rgba(56,189,248,0.24); }
  .card-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .voice-id { font-family: ui-monospace, monospace; font-size: 15px; font-weight: 700; color: #f8fafc; }
  .pills { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .pill {
    font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 999px;
    background: rgba(129,140,248,0.16); color: #c7d2fe; border: 1px solid rgba(129,140,248,0.4);
  }
  .pill.def { background: rgba(52,211,153,0.18); color: #6ee7b7; border-color: rgba(52,211,153,0.5); }
  .env-hint {
    font-family: ui-monospace, monospace; font-size: 12px; color: var(--muted);
    background: rgba(5,10,24,0.85); padding: 6px 9px; border-radius: 8px; overflow-x: auto;
  }
  .btn {
    cursor: pointer; border: 1px solid rgba(56,189,248,0.5); border-radius: 10px;
    background: rgba(56,189,248,0.16); color: #e0f2fe; font-weight: 700; font-size: 13px;
    padding: 8px 14px;
  }
  .btn:hover { background: rgba(56,189,248,0.28); }
  .btn.secondary { border-color: rgba(148,163,184,0.3); background: rgba(30,41,59,0.7); color: #cbd5e1; }
  .card-actions { display: flex; gap: 8px; margin-top: auto; }
  #status { font-size: 13px; color: #7dd3fc; min-width: 220px; }
</style>
</head>
<body>
<div class="wrap">
  <div class="header">
    <div>
      <h1 class="title">Kokoro-82M Voice Gallery</h1>
      <div class="subtitle" id="meta">Loading voice catalog...</div>
    </div>
    <span class="badge" id="model-badge">kokoro-v1.0</span>
  </div>

  <div class="controls">
    <div>
      <label for="preview-text">Preview Narration (max 240 chars)</label>
      <textarea id="preview-text" maxlength="240"></textarea>
    </div>
    <div class="row">
      <input type="search" id="search" placeholder="Search voice ID (e.g. am_michael, af_heart, bm_george)...">
      <label for="speed">Speed</label>
      <select id="speed">
        <option value="0.85">0.85x</option>
        <option value="0.95">0.95x</option>
        <option value="1.0" selected>1.0x</option>
        <option value="1.05">1.05x</option>
        <option value="1.15">1.15x</option>
      </select>
    </div>
    <div class="chips" id="chips"></div>
  </div>

  <div class="player-bar">
    <div id="status">Select any voice card to audition</div>
    <audio id="player" controls preload="none"></audio>
  </div>

  <div class="grid" id="grid"></div>
</div>
<script>
const GROUPS = [
  { id: "all", label: "All Voices" },
  { id: "am_", label: "American Male (am_)" },
  { id: "af_", label: "American Female (af_)" },
  { id: "bm_", label: "British Male (bm_)" },
  { id: "bf_", label: "British Female (bf_)" },
  { id: "other", label: "Other Languages" }
];
const PREFIX_LABELS = {
  af_: "US Female", am_: "US Male", bf_: "UK Female", bm_: "UK Male",
  ef_: "ES Female", em_: "ES Male", ff_: "FR Female", hf_: "HI Female",
  hm_: "HI Male", if_: "IT Female", im_: "IT Male", jf_: "JA Female",
  jm_: "JA Male", pf_: "PT Female", pm_: "PT Male", zf_: "ZH Female", zm_: "ZH Male"
};
let catalog = { voices: [], default_voice: "am_michael", model: "kokoro-v1.0", default_text: "" };
let activeGroup = "all";
let activeVoice = "";

function voiceBadge(v) {
  return PREFIX_LABELS[v.slice(0, 3)] || v.slice(0, 2).toUpperCase();
}
function inGroup(v, g) {
  if (g === "all") return true;
  if (g === "other") return !["am_", "af_", "bm_", "bf_"].some(p => v.startsWith(p));
  return v.startsWith(g);
}
function renderChips() {
  const host = document.getElementById("chips");
  host.replaceChildren();
  for (const g of GROUPS) {
    const count = catalog.voices.filter(v => inGroup(v, g.id)).length;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip" + (activeGroup === g.id ? " active" : "");
    btn.textContent = `${g.label} (${count})`;
    btn.onclick = () => { activeGroup = g.id; renderChips(); renderGrid(); };
    host.appendChild(btn);
  }
}
function playVoice(voice) {
  const player = document.getElementById("player");
  const status = document.getElementById("status");
  const textEl = document.getElementById("preview-text");
  const speed = document.getElementById("speed").value || "1.0";
  const text = (textEl.value || catalog.default_text).trim().slice(0, 240);
  if (!text) { status.textContent = "Enter preview text first"; return; }
  activeVoice = voice;
  renderGrid();
  status.textContent = `Synthesizing ${voice} (${speed}x)...`;
  const url = `./preview?voice=${encodeURIComponent(voice)}&speed=${encodeURIComponent(speed)}&text=${encodeURIComponent(text)}`;
  player.src = url;
  player.oncanplay = () => { status.textContent = `Playing ${voice} (${speed}x)`; };
  player.onerror = () => { status.textContent = `Preview failed for ${voice}`; };
  player.play().catch(() => {});
}
function renderGrid() {
  const q = (document.getElementById("search").value || "").trim().toLowerCase();
  const grid = document.getElementById("grid");
  grid.replaceChildren();
  const visible = catalog.voices.filter(v => inGroup(v, activeGroup) && (!q || v.toLowerCase().includes(q)));
  for (const v of visible) {
    const card = document.createElement("div");
    card.className = "card" + (v === catalog.default_voice ? " is-default" : "") + (v === activeVoice ? " playing" : "");
    const top = document.createElement("div");
    top.className = "card-top";
    const idEl = document.createElement("div");
    idEl.className = "voice-id";
    idEl.textContent = v;
    const pills = document.createElement("div");
    pills.className = "pills";
    const b = document.createElement("span");
    b.className = "pill";
    b.textContent = voiceBadge(v);
    pills.appendChild(b);
    if (v === catalog.default_voice) {
      const d = document.createElement("span");
      d.className = "pill def";
      d.textContent = "DEFAULT";
      pills.appendChild(d);
    }
    top.append(idEl, pills);
    const envHint = document.createElement("div");
    envHint.className = "env-hint";
    envHint.textContent = `VIDEO_FACTORY_KOKORO_VOICE=${v}`;
    const actions = document.createElement("div");
    actions.className = "card-actions";
    const playBtn = document.createElement("button");
    playBtn.type = "button";
    playBtn.className = "btn";
    playBtn.textContent = v === activeVoice ? "Replay" : "Play";
    playBtn.onclick = () => playVoice(v);
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn secondary";
    copyBtn.textContent = "Copy Env";
    copyBtn.onclick = () => {
      if (navigator.clipboard) navigator.clipboard.writeText(`VIDEO_FACTORY_KOKORO_VOICE=${v}`);
      copyBtn.textContent = "Copied";
      setTimeout(() => { copyBtn.textContent = "Copy Env"; }, 1200);
    };
    actions.append(playBtn, copyBtn);
    card.append(top, envHint, actions);
    grid.appendChild(card);
  }
}
async function boot() {
  const resp = await fetch("./api/gallery");
  catalog = await resp.json();
  document.getElementById("preview-text").value = catalog.default_text || "";
  document.getElementById("model-badge").textContent = catalog.model || "kokoro-v1.0";
  document.getElementById("meta").textContent = `${catalog.voices.length} voices ready · current default: ${catalog.default_voice}`;
  renderChips();
  renderGrid();
}
document.getElementById("search").addEventListener("input", renderGrid);
boot().catch(() => { document.getElementById("meta").textContent = "Failed to load voices catalog"; });
</script>
</body>
</html>
"""


class RequestValidationError(Exception):
    """Structured HTTP validation error with safe status code and reason."""

    def __init__(self, status: HTTPStatus, reason: str) -> None:
        super().__init__(reason)
        self.status = int(status)
        self.reason = reason


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes"}


def _check_auth(provided: str, expected: str, *, allow_insecure: bool = False) -> bool:
    if not expected:
        return allow_insecure
    return hmac.compare_digest(provided, expected)


def _samples_to_f32le_bytes(samples: Any) -> bytes:
    """Convert float audio samples to little-endian 32-bit IEEE float PCM bytes."""
    if hasattr(samples, "astype") and hasattr(samples, "tobytes"):
        pcm = samples.astype("<f4").tobytes()
    else:
        buf = array("f", (float(item) for item in samples))
        if sys.byteorder != "little":
            buf.byteswap()
        pcm = buf.tobytes()
    if not pcm:
        raise RuntimeError("empty_pcm_samples")
    return pcm


def encode_pcm_f32_to_mp3(
    samples: Any,
    sample_rate: int,
    *,
    bitrate: str = "192k",
    timeout: int = FFMPEG_ENCODE_TIMEOUT,
) -> bytes:
    """Encode mono float32 PCM samples into an MP3 byte stream via ffmpeg."""
    if type(sample_rate) is not int or sample_rate <= 0:
        raise ValueError("invalid_sample_rate")
    pcm_bytes = _samples_to_f32le_bytes(samples)
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "f32le",
        "-ar",
        str(sample_rate),
        "-ac",
        "1",
        "-i",
        "pipe:0",
        "-codec:a",
        "libmp3lame",
        "-b:a",
        bitrate,
        "-f",
        "mp3",
        "pipe:1",
    ]
    result = subprocess.run(cmd, input=pcm_bytes, capture_output=True, timeout=timeout)
    if result.returncode != 0 or not result.stdout:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg_mp3_encode_failed:{result.returncode}:{stderr[:200]}")
    return result.stdout


class KokoroEngine:
    """Thread-safe lazy loader and synthesizer around kokoro_onnx.Kokoro."""

    def __init__(
        self,
        model_path: str | Path = DEFAULT_MODEL_PATH,
        voices_path: str | Path = DEFAULT_VOICES_PATH,
        *,
        model_id: str = DEFAULT_MODEL_ID,
        default_voice: str = DEFAULT_VOICE,
        default_lang: str = DEFAULT_LANG,
    ) -> None:
        self.model_path = Path(model_path)
        self.voices_path = Path(voices_path)
        self.model_id = model_id
        self.default_voice = default_voice
        self.default_lang = default_lang
        self._lock = threading.Lock()
        self._kokoro: Any = None
        self._voices: list[str] = []

    def load(self) -> None:
        with self._lock:
            if self._kokoro is not None:
                return
            from kokoro_onnx import Kokoro

            kokoro = Kokoro(str(self.model_path), str(self.voices_path))
            voices = sorted(str(v) for v in kokoro.get_voices())
            if not voices:
                raise RuntimeError("kokoro_no_voices_loaded")
            self._kokoro = kokoro
            self._voices = voices

    def voices(self) -> list[str]:
        if self._kokoro is None:
            self.load()
        return list(self._voices)

    def synthesize(
        self,
        text: str,
        *,
        voice: str,
        speed: float = 1.0,
        lang: str | None = None,
    ) -> tuple[bytes, int, float]:
        self.load()
        target_lang = lang or self.default_lang
        with self._lock:
            samples, sample_rate = self._kokoro.create(
                text,
                voice=voice,
                speed=float(speed),
                lang=target_lang,
            )
        if type(sample_rate) is not int or sample_rate <= 0:
            raise RuntimeError("invalid_kokoro_sample_rate")
        sample_count = len(samples)
        if sample_count <= 0:
            raise RuntimeError("empty_kokoro_audio")
        duration_seconds = round(sample_count / float(sample_rate), 6)
        mp3_bytes = encode_pcm_f32_to_mp3(samples, sample_rate)
        return mp3_bytes, sample_rate, duration_seconds


def parse_synthesize_payload(
    raw_body: bytes,
    *,
    available_voices: set[str],
    default_voice: str,
    default_lang: str,
) -> tuple[str, str, float, str]:
    """Validate and extract synthesis arguments from a JSON request body."""
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_json") from exc
    if not isinstance(payload, dict):
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "json_must_be_object")

    text = payload.get("text")
    if not isinstance(text, str) or not text.strip():
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "empty_text")
    if len(text) > MAX_TEXT_CHARS:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "text_too_long")

    voice = payload.get("voice", default_voice)
    if voice is None:
        voice = default_voice
    if not isinstance(voice, str) or not voice.strip() or voice not in available_voices:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_voice")

    speed = payload.get("speed", 1.0)
    if speed is None:
        speed = 1.0
    if type(speed) not in (int, float) or not math.isfinite(speed) or not 0.5 <= float(speed) <= 2.0:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_speed")

    lang = payload.get("lang", default_lang)
    if lang is None:
        lang = default_lang
    if not isinstance(lang, str) or not LANG_RE.fullmatch(lang):
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_lang")

    response_format = payload.get("response_format", "mp3")
    if response_format is None:
        response_format = "mp3"
    if response_format != "mp3":
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "unsupported_response_format")

    return text, voice, float(speed), lang


def _lang_for_voice(voice: str) -> str:
    return _VOICE_LANG_PREFIX.get((voice or "")[:1], "en-us")


def parse_preview_query(
    query: str,
    *,
    available_voices: set[str],
    default_text: str = DEFAULT_PREVIEW_TEXT,
) -> tuple[str, float, str]:
    """Validate GET /preview query parameters for bounded voice auditioning."""
    params = parse_qs(query, keep_blank_values=True)
    voice = (params.get("voice") or [""])[0].strip()
    if not voice or voice not in available_voices:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_voice")

    raw_speed = (params.get("speed") or ["1.0"])[0].strip() or "1.0"
    try:
        speed = float(raw_speed)
    except ValueError as exc:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_speed") from exc
    if not math.isfinite(speed) or not 0.5 <= speed <= 2.0:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_speed")

    raw_text = (params.get("text") or [default_text])[0]
    if not isinstance(raw_text, str):
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "empty_text")
    text = raw_text.strip()
    if not text:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "empty_text")
    if len(text) > GALLERY_MAX_TEXT_CHARS:
        raise RequestValidationError(HTTPStatus.BAD_REQUEST, "text_too_long")

    return voice, speed, text


class KokoroHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying Kokoro engine and auth configuration."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        *,
        engine: Any,
        bridge_token: str,
        allow_insecure: bool = False,
        gallery_enabled: bool = False,
    ) -> None:
        super().__init__(server_address, handler_cls)
        self.engine = engine
        self.bridge_token = bridge_token
        self.allow_insecure = allow_insecure
        self.gallery_enabled = bool(gallery_enabled)
        self._preview_lock = threading.Lock()
        self._preview_timestamps: list[float] = []

    def consume_preview_slot(self, now: float | None = None) -> int:
        ts = time.monotonic() if now is None else float(now)
        with self._preview_lock:
            cutoff = ts - GALLERY_RATE_WINDOW_SECONDS
            self._preview_timestamps = [t for t in self._preview_timestamps if t > cutoff]
            if len(self._preview_timestamps) >= GALLERY_RATE_LIMIT:
                return max(1, math.ceil(GALLERY_RATE_WINDOW_SECONDS - (ts - self._preview_timestamps[0])))
            self._preview_timestamps.append(ts)
            return 0


class KokoroHandler(BaseHTTPRequestHandler):
    """HTTP endpoints for health, voice listing, and MP3 speech synthesis."""

    protocol_version = "HTTP/1.1"
    # Longer than Caddy's two-minute idle keep-alive (see StudioHandler); frees stalled clients.
    timeout = 300

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, status: int | HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_mp3(
        self,
        mp3_bytes: bytes,
        *,
        model_id: str,
        voice: str,
        sample_rate: int,
        duration_seconds: float,
    ) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Content-Length", str(len(mp3_bytes)))
        self.send_header("X-Kokoro-Model", model_id)
        self.send_header("X-Kokoro-Voice", voice)
        self.send_header("X-Kokoro-Sample-Rate", str(sample_rate))
        self.send_header("X-Kokoro-Duration-Seconds", f"{duration_seconds:.6f}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(mp3_bytes)

    def _send_html(self, html_text: str) -> None:
        body = html_text.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        # The gallery is opened as a link, never embedded.
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _is_authorized(self) -> bool:
        server: KokoroHTTPServer = self.server  # type: ignore[assignment]
        provided = (self.headers.get("X-N8N-Bridge-Token") or "").strip()
        return _check_auth(provided, server.bridge_token, allow_insecure=server.allow_insecure)

    def _read_bounded_body(self) -> bytes:
        raw_len = (self.headers.get("Content-Length") or "").strip()
        if not raw_len:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "missing_content_length")
        try:
            length = int(raw_len)
        except ValueError as exc:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "invalid_content_length") from exc
        if length < 0:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "negative_content_length")
        if length > MAX_JSON_BODY_BYTES:
            raise RequestValidationError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "payload_too_large")
        body = self.rfile.read(length)
        if len(body) != length:
            raise RequestValidationError(HTTPStatus.BAD_REQUEST, "incomplete_request_body")
        return body

    def _handle_gallery_get(self, path: str, query: str) -> None:
        server: KokoroHTTPServer = self.server  # type: ignore[assignment]
        if path in {"/", "/index.html"}:
            self._send_html(GALLERY_HTML)
            return
        if path == "/api/gallery":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "service": "kokoro-tts",
                    "model": server.engine.model_id,
                    "default_voice": server.engine.default_voice,
                    "voices": server.engine.voices(),
                    "default_text": DEFAULT_PREVIEW_TEXT,
                },
            )
            return

        try:
            voice, speed, text = parse_preview_query(
                query,
                available_voices=set(server.engine.voices()),
                default_text=DEFAULT_PREVIEW_TEXT,
            )
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        retry_after = server.consume_preview_slot()
        if retry_after > 0:
            body = json.dumps({"ok": False, "error": "rate_limit_exceeded"}, separators=(",", ":")).encode("utf-8")
            self.send_response(HTTPStatus.TOO_MANY_REQUESTS)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Retry-After", str(retry_after))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        lang = _lang_for_voice(voice)
        try:
            try:
                mp3_bytes, sample_rate, duration_seconds = server.engine.synthesize(
                    text,
                    voice=voice,
                    speed=speed,
                    lang=lang,
                )
            except Exception:
                if lang == "en-us":
                    raise
                mp3_bytes, sample_rate, duration_seconds = server.engine.synthesize(
                    text,
                    voice=voice,
                    speed=speed,
                    lang="en-us",
                )
        except Exception:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "synthesis_failed"})
            return

        self._send_mp3(
            mp3_bytes,
            model_id=server.engine.model_id,
            voice=voice,
            sample_rate=sample_rate,
            duration_seconds=duration_seconds,
        )

    def do_GET(self) -> None:
        server: KokoroHTTPServer = self.server  # type: ignore[assignment]
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == "/health":
            voices = server.engine.voices()
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "service": "kokoro-tts",
                    "model": server.engine.model_id,
                    "default_voice": server.engine.default_voice,
                    "voices_count": len(voices),
                },
            )
            return

        if server.gallery_enabled and path in {"/", "/index.html", "/api/gallery", "/preview"}:
            self._handle_gallery_get(path, parsed.query)
            return

        if not self._is_authorized():
            self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
            return

        if path == "/voices":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "voices": server.engine.voices(),
                    "default_voice": server.engine.default_voice,
                },
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not_found"})

    def do_POST(self) -> None:
        server: KokoroHTTPServer = self.server  # type: ignore[assignment]
        path = urlsplit(self.path).path
        if not self._is_authorized():
            self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized"})
            return
        if path != "/synthesize":
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not_found"})
            return

        try:
            raw_body = self._read_bounded_body()
            voices = set(server.engine.voices())
            text, voice, speed, lang = parse_synthesize_payload(
                raw_body,
                available_voices=voices,
                default_voice=server.engine.default_voice,
                default_lang=server.engine.default_lang,
            )
        except RequestValidationError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.reason})
            return

        try:
            mp3_bytes, sample_rate, duration_seconds = server.engine.synthesize(
                text,
                voice=voice,
                speed=speed,
                lang=lang,
            )
        except Exception:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "synthesis_failed"})
            return

        self._send_mp3(
            mp3_bytes,
            model_id=server.engine.model_id,
            voice=voice,
            sample_rate=sample_rate,
            duration_seconds=duration_seconds,
        )


def create_server(
    host: str,
    port: int,
    *,
    engine: Any,
    bridge_token: str,
    allow_insecure: bool = False,
    gallery_enabled: bool = False,
) -> KokoroHTTPServer:
    """Create a configured Kokoro HTTP server instance."""
    return KokoroHTTPServer(
        (host, port),
        KokoroHandler,
        engine=engine,
        bridge_token=bridge_token,
        allow_insecure=allow_insecure,
        gallery_enabled=gallery_enabled,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("KOKORO_HOST", DEFAULT_HOST))
    parser.add_argument("--port", type=int, default=int(os.environ.get("KOKORO_PORT", str(DEFAULT_PORT))))
    parser.add_argument("--model-path", default=os.environ.get("KOKORO_MODEL_PATH", DEFAULT_MODEL_PATH))
    parser.add_argument("--voices-path", default=os.environ.get("KOKORO_VOICES_PATH", DEFAULT_VOICES_PATH))
    parser.add_argument("--model-id", default=os.environ.get("KOKORO_MODEL_ID", DEFAULT_MODEL_ID))
    parser.add_argument("--default-voice", default=os.environ.get("KOKORO_DEFAULT_VOICE", DEFAULT_VOICE))
    parser.add_argument("--default-lang", default=os.environ.get("KOKORO_DEFAULT_LANG", DEFAULT_LANG))
    args = parser.parse_args(argv)

    bridge_token = os.environ.get("N8N_BRIDGE_TOKEN", "").strip()
    allow_insecure = _truthy(os.environ.get("KOKORO_ALLOW_INSECURE"))
    gallery_enabled = _truthy(os.environ.get("KOKORO_GALLERY_ENABLED"))
    if not bridge_token and not allow_insecure:
        print("N8N_BRIDGE_TOKEN is required unless KOKORO_ALLOW_INSECURE is enabled", file=sys.stderr)
        return 2

    engine = KokoroEngine(
        args.model_path,
        args.voices_path,
        model_id=args.model_id,
        default_voice=args.default_voice,
        default_lang=args.default_lang,
    )
    t0 = time.monotonic()
    engine.load()
    voices = engine.voices()
    if args.default_voice not in voices:
        print(f"Configured default voice {args.default_voice!r} not in loaded Kokoro voices", file=sys.stderr)
        return 3
    load_seconds = time.monotonic() - t0
    print(
        f"kokoro-tts ready on http://{args.host}:{args.port} "
        f"(model={args.model_id}, voices={len(voices)}, default={args.default_voice}, "
        f"gallery={'on' if gallery_enabled else 'off'}, load={load_seconds:.2f}s)",
        flush=True,
    )
    server = create_server(
        args.host,
        args.port,
        engine=engine,
        bridge_token=bridge_token,
        allow_insecure=allow_insecure,
        gallery_enabled=gallery_enabled,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
