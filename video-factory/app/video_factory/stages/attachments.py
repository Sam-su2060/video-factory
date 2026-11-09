"""Explicit local preparation only. No OAuth, remote identifiers or delivery writes."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import subprocess
import tempfile
import time

from ..state import atomic_write_json, digest, job_lock
from ..upload_qc import metadata_for_seo
from .evidence import png_dimensions
from .ocr import _read_local
from .timeline import timeline_subtitles, validate_timeline, verify_rendered_media

VERSION = "offline-attachments-v1"
POLICY = {"width": 1280, "height": 720, "title_columns": 16, "title_rows": 3,
          "subtitle_columns": 32, "subtitle_rows": 2, "text": "printable_ascii_literal",
          "deadline_seconds": 180, "minimum_free_bytes": 5 * 1024**3,
          "max_media_bytes": 2 * 1024**3, "network": "none", "prepare_only": True}
UNRUN = ("remote_thumbnail", "remote_captions", "oauth", "grants", "rights_clearance",
         "operator_review", "production_qualification", "speech_alignment_review")


class AttachmentError(ValueError):
    pass


def _deadline(deadline):
    if time.monotonic() >= deadline:
        raise AttachmentError("attachment_deadline")


def _safe(path):
    path = Path(os.path.abspath(path))
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise AttachmentError("attachment_symlink")
    return path


def _read(path, limit, deadline, collect=False):
    _safe(path)
    return _read_local(path, limit=limit, deadline=deadline, collect=collect)


def _json(path, deadline):
    binding, raw = _read(path, 2 * 1024**2, deadline, True)

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise AttachmentError("attachment_duplicate_json_key")
            result[key] = value
        return result

    def invalid(_):
        raise AttachmentError("attachment_nonfinite_json")

    data = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
    if not isinstance(data, dict):
        raise AttachmentError("attachment_json_object_required")
    return binding, data


def validate_thumbnail_props(props):
    if not isinstance(props, dict) or set(props) != {"title", "subtitle"}:
        raise AttachmentError("thumbnail_props_schema")
    for key, columns, rows in (("title", 16, 3), ("subtitle", 32, 2)):
        text = props[key]
        if (not isinstance(text, str) or not re.fullmatch(r"[\x20-\x7e]*", text) or text != text.strip() or
                "  " in text or len(text) > columns * rows or (key == "title" and not text)):
            raise AttachmentError("thumbnail_text_policy")
        lines = []
        for word in text.split(" ") if text else []:
            if len(word) > columns:
                raise AttachmentError("thumbnail_density_refused")
            if lines and len(lines[-1]) + len(word) + 1 <= columns:
                lines[-1] += " " + word
            else:
                lines.append(word)
        if len(lines) > rows:
            raise AttachmentError("thumbnail_density_refused")
    return props


def _validate_renderer_identity(image, browser):
    if (not isinstance(image, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image) or
            not isinstance(browser, dict) or set(browser) != {"remotion", "version", "path", "binarySha256"} or
            browser.get("remotion") != "4.0.424" or browser.get("version") != "144.0.7559.20" or
            not isinstance(browser.get("binarySha256"), str) or
            not re.fullmatch(r"[0-9a-f]{64}", browser["binarySha256"]) or
            not isinstance(browser.get("path"), str) or
            not browser["path"].startswith("/app/remotion/node_modules/.remotion/") or
            ".." in Path(browser["path"]).parts):
        raise AttachmentError("attachment_renderer_identity")


def validate_srt(raw, duration_seconds):
    """Strict UTF-8 SRT subset: contiguous indices, monotonic, positive bounded cues."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 1024**2:
        raise AttachmentError("srt_size")
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if any(ord(c) < 32 and c != "\n" or ord(c) == 127 for c in text):
        raise AttachmentError("srt_control")
    blocks = text.rstrip("\n").split("\n\n")
    if not 1 <= len(blocks) <= 4096:
        raise AttachmentError("srt_cue_count")
    previous, count = 0, 0
    stamp = r"(\d{2}):([0-5]\d):([0-5]\d),(\d{3})"
    for index, block in enumerate(blocks, 1):
        lines = block.split("\n")
        if not 3 <= len(lines) <= 4 or lines[0] != str(index):
            raise AttachmentError("srt_sequence_or_lines")
        match = re.fullmatch(stamp + " --> " + stamp, lines[1])
        if not match:
            raise AttachmentError("srt_timestamp")
        values = list(map(int, match.groups()))
        milliseconds = lambda v: ((v[0] * 60 + v[1]) * 60 + v[2]) * 1000 + v[3]
        start, end = milliseconds(values[:4]), milliseconds(values[4:])
        if not previous <= start < end <= int(duration_seconds * 1000 + .5):
            raise AttachmentError("srt_timing")
        if any(not line.strip() or len(line) > 42 or "-->" in line or "<" in line or ">" in line for line in lines[2:]):
            raise AttachmentError("srt_text_policy")
        previous, count = end, count + 1
    return {"cue_count": count, "end_ms": previous, "timing_review": "not_run"}


def remotion_root():
    package = Path(__file__).resolve().parents[2]
    for root in (package.parent / "remotion", package.parent.parent / "remotion"):
        if (root / "render-thumbnail.cjs").is_file():
            return root
    raise AttachmentError("thumbnail_sources_missing")


def render_sources(root, deadline):
    root = _safe(root)
    # Bind only dedicated still dependencies; unrelated video assets never enter the broker.
    names = ("src/Root.tsx", "src/thumbnail-index.tsx", "src/compositions/ThumbnailStill.tsx", "src/fonts.ts",
             "src/fonts/dm-sans-latin.woff2", "src/fonts/jetbrains-mono-latin.woff2",
             "render-thumbnail.cjs", "package.json", "package-lock.json", "tsconfig.json")
    return {name: _read(root / name, 4 * 1024**2, deadline)[0] for name in names}


def preparer_sources(deadline):
    package = Path(__file__).resolve().parents[1]
    names = ("stages/attachments.py", "stages/evidence.py", "stages/ocr.py", "stages/timeline.py",
             "providers/tts.py", "state.py", "upload_qc.py", "timing.py")
    return {name: _read(package / name, 1024**2, deadline)[0] for name in names}


def run_local(command, timeout):
    """Bound both output pipes while running; terminate only our own process group."""
    deadline = time.monotonic() + timeout
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp"),
           "LANG": "C.UTF-8", "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"),
           "OMP_NUM_THREADS": "1"}
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, env=env) as process:
        selector = selectors.DefaultSelector()
        try:
            selector.register(process.stdout, selectors.EVENT_READ, "stdout")
            selector.register(process.stderr, selectors.EVENT_READ, "stderr")
            while selector.get_map():
                _deadline(deadline)
                for key, _ in selector.select(min(.2, max(0, deadline - time.monotonic()))):
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                    else:
                        buffers[key.data].extend(chunk)
                        if len(buffers[key.data]) > (12 * 1024**2 if key.data == "stdout" else 64 * 1024):
                            raise AttachmentError("attachment_tool_output_limit")
            try:
                process.wait(timeout=max(.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                raise AttachmentError("attachment_tool_deadline") from None
            return subprocess.CompletedProcess(command, process.returncode,
                buffers["stdout"].decode("utf-8"), buffers["stderr"].decode("utf-8"))
        finally:
            selector.close()
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=3)


def render_thumbnail(props, image, sources, bindings, deadline):
    """Freeze exact supplied source bytes, no host-writable container mounts."""
    if os.getuid() == 0 or not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise AttachmentError("rootless_immutable_image_required")
    with tempfile.TemporaryDirectory(prefix="thumbnail-handoff-", dir="/tmp/opencode") as temp:
        handoff = Path(temp)
        for name in bindings:
            target = handoff / name
            target.parent.mkdir(parents=True, exist_ok=True)
            binding, raw = _read(sources / name, 4 * 1024**2, deadline, True)
            if binding != bindings[name]:
                raise AttachmentError("thumbnail_sources_changed")
            target.write_bytes(raw)
        atomic_write_json(handoff / "request.json", {"props": props})
        paths = [handoff, *handoff.rglob("*")]
        result = run_local(["podman", "--remote=false", "unshare", "chgrp", "1000", *map(str, paths)], min(10, deadline - time.monotonic()))
        if result.returncode:
            raise AttachmentError("thumbnail_handoff_permissions")
        for path in paths:
            path.chmod(0o750 if path.is_dir() else 0o640)
        name = "offline-thumbnail-" + hashlib.sha256(temp.encode()).hexdigest()[:20]
        command = ["podman", "--remote=false", "run", "--rm", "--name", name, "--pull=never", "--network=none",
            "--http-proxy=false", "--read-only", "--read-only-tmpfs=false", "--userns=host", "--user=1000:1000",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--memory=2g", "--cpus=2", "--pids-limit=512",
            "--timeout=120", "--stop-timeout=2", "--ulimit=fsize=16777216:16777216",
            "--tmpfs", "/tmp:rw,nosuid,nodev,size=512m,mode=1777", "--env", "HOME=/tmp/thumbnail-home",
            "--volume", f"{handoff}:/thumbnail-handoff:ro", "--volume", f"{handoff / 'src'}:/app/remotion/src:ro",
            "--volume", f"{handoff / 'tsconfig.json'}:/app/remotion/tsconfig.json:ro",
            "--workdir=/app/remotion", "--entrypoint=node", image, "/thumbnail-handoff/render-thumbnail.cjs"]
        try:
            result = run_local(command, min(125, deadline - time.monotonic()))
            if result.returncode:
                raise AttachmentError("thumbnail_worker_failed")
            response = json.loads(result.stdout)
            if response["request_sha256"] != hashlib.sha256((handoff / "request.json").read_bytes()).hexdigest():
                raise AttachmentError("thumbnail_worker_request_changed")
            png = base64.b64decode(response["png_base64"], validate=True)
            return png, response["browser"]
        finally:
            # Only our unique disposable worker; never an existing service/container.
            run_local(["podman", "--remote=false", "rm", "--force", "--ignore", name], 10)


def _snapshot(root, media_name, props_name, source, deadline):
    bindings, values = {}, {}
    for name in ("status.json", "seo.json", "timeline.json", "props.json", props_name):
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.json", name):
            raise AttachmentError("attachment_input_basename")
        bindings[name], values[name] = _json(root / name, deadline)
    status = values["status.json"]
    if status.get("status") not in {"completed", "failed"} or status.get("artifacts_expired"):
        raise AttachmentError("attachment_requires_inactive_unexpired_job")
    timeline = validate_timeline(values["timeline.json"])
    # validate_timeline returns the validated object; do not trust a caller's duration.
    duration = timeline["total_duration_frames"] / timeline["fps"]
    if not 0 < duration <= 660:
        raise AttachmentError("attachment_duration_limit")
    timing = values["props.json"].get("render_timing", {})
    expected_timing = {"version": timeline["timeline_version"], "fps": 30,
        "total_duration_frames": timeline["total_duration_frames"], **{k: timeline.get(k) for k in ("intro", "outro", "stinger")},
        "sections": [{k: entry[k] for k in ("id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")}
                     for entry in timeline["sections"]]}
    if not isinstance(timing, dict) or any(timing.get(key) != value for key, value in expected_timing.items()):
        raise AttachmentError("attachment_props_timeline_mismatch")
    validate_thumbnail_props(values[props_name])
    metadata = metadata_for_seo(values["seo.json"])
    if not metadata["snippet"]["title"]:
        raise AttachmentError("attachment_metadata_title_missing")
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4", media_name):
        raise AttachmentError("attachment_media_basename")
    bindings[media_name] = _read(root / media_name, POLICY["max_media_bytes"], deadline)[0]
    bindings["subtitles.srt"], srt = _read(root / "subtitles.srt", 1024**2, deadline, True)
    srt_info = validate_srt(srt, duration)
    expected, subtitle_info = timeline_subtitles(timeline)
    if srt.decode("utf-8").replace("\r\n", "\n") != expected:
        raise AttachmentError("srt_not_current_timeline")
    return {"files": bindings, "render_sources": render_sources(source, deadline),
            "preparer_sources": preparer_sources(deadline),
            "metadata_sha256": digest(metadata), "policy_sha256": digest(POLICY)}, values[props_name], duration, {
                **srt_info, "timing": subtitle_info["timing"], "reading_speed_exceeded": subtitle_info["reading_speed_exceeded"]}


def prepare_attachments(job_dir, *, media_name="output.mp4", props_name="thumbnail_props.json", image,
                        source=None, runner=run_local, renderer=render_thumbnail, timeout=180):
    """Acquire root job lease; preserve all source files and previous review attempts."""
    deadline = time.monotonic() + min(timeout, POLICY["deadline_seconds"])
    root = _safe(job_dir)
    if not root.is_dir() or not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise AttachmentError("attachment_job_or_image_invalid")
    source = _safe(source or remotion_root())
    with job_lock(root, blocking=False):
        before, props, duration, srt_info = _snapshot(root, media_name, props_name, source, deadline)
        _safe(root / "attachments.json")
        parent = _safe(root / "attachments")
        if parent.exists() and not parent.is_dir():
            raise AttachmentError("attachment_output_directory")
        if shutil.disk_usage(root).free < POLICY["minimum_free_bytes"]:
            raise AttachmentError("attachment_storage_floor")

        def media_runner(command, seconds):
            _deadline(deadline)
            # Force local MOV demuxing; do not allow external protocols/playlists.
            command = list(command)
            position = command.index("-i") if "-i" in command else len(command) - 1
            command[position:position] = ["-protocol_whitelist", "file,pipe", "-f", "mov"]
            return runner(command, min(seconds, max(.01, deadline - time.monotonic())))

        media = verify_rendered_media(root / media_name, run_subprocess_fn=media_runner,
            expected_duration_seconds=duration, duration_tolerance_seconds=.1, ffprobe_timeout=20, ffmpeg_timeout=60,
            artifact_reader=lambda path: _read(path, POLICY["max_media_bytes"], deadline)[0])
        _deadline(deadline)
        if media.get("status") != "pass" or media.get("full_decode") is not True or media["sha256"] != before["files"][media_name]["sha256"]:
            raise AttachmentError("attachment_media_decode_failed")
        png, browser = renderer(props, image, source, before["render_sources"], deadline)
        _deadline(deadline)
        _validate_renderer_identity(image, browser)
        if png_dimensions(png) != (1280, 720):
            raise AttachmentError("thumbnail_png_geometry")
        current, _, _, _ = _snapshot(root, media_name, props_name, source, deadline)
        if before != current:
            raise AttachmentError("attachment_inputs_changed")
        parent = _safe(parent)
        parent.mkdir(mode=0o700, exist_ok=True)
        attempt = Path(tempfile.mkdtemp(prefix="prepare-", dir=parent))
        path = attempt / "thumbnail.png"
        path.write_bytes(png)
        path.chmod(0o600)
        report = {"schema_version": 1, "attachment_version": VERSION, "policy": dict(POLICY), "image": image,
            "media_name": media_name, "props_name": props_name, "bindings": before, "browser": browser,
            "thumbnail": {"path": str(path.relative_to(root)), **_read(path, 8 * 1024**2, deadline)[0], "width": 1280, "height": 720},
            "srt": {"path": "subtitles.srt", **before["files"]["subtitles.srt"], **srt_info},
            "media_verification": {k: v for k, v in media.items() if k != "path"},
            "preparation_status": "pass", "status": "unknown", "upload_eligible": False, "prepare_only": True,
            "checks": {key: "not_run" for key in UNRUN}}
        report["report_digest"] = digest(report)
        _deadline(deadline)
        atomic_write_json(attempt / "receipt.json", report)
        atomic_write_json(_safe(root / "attachments.json"), report)
        return report


def validate_preparation(job_dir, report, *, source=None, timeout=60):
    """Read-only current-byte revalidation, never grants remote/production eligibility."""
    deadline = time.monotonic() + min(timeout, 60)
    root = _safe(job_dir)
    with job_lock(root, blocking=False):
        return _validate_preparation(root, report, source or remotion_root(), deadline)


def _validate_preparation(root, report, source, deadline):
    fields = {"schema_version", "attachment_version", "policy", "image", "media_name", "props_name", "bindings", "browser",
              "thumbnail", "srt", "media_verification", "preparation_status", "status", "upload_eligible", "prepare_only", "checks", "report_digest"}
    if (not isinstance(report, dict) or set(report) != fields or report.get("schema_version") != 1 or report.get("attachment_version") != VERSION or report.get("policy") != POLICY or
            report.get("preparation_status") != "pass" or report.get("status") != "unknown" or
            report.get("upload_eligible") is not False or report.get("prepare_only") is not True or
            report.get("checks") != {key: "not_run" for key in UNRUN} or
            report.get("report_digest") != digest({k: v for k, v in report.items() if k != "report_digest"})):
        raise AttachmentError("attachment_receipt_invalid")
    _validate_renderer_identity(report["image"], report["browser"])
    current, _, _, srt_info = _snapshot(root, report["media_name"], report["props_name"], source, deadline)
    if current != report["bindings"]:
        raise AttachmentError("attachment_receipt_stale")
    if report["srt"] != {"path": "subtitles.srt", **current["files"]["subtitles.srt"], **srt_info}:
        raise AttachmentError("attachment_srt_binding")
    media = report["media_verification"]
    if (not isinstance(media, dict) or media.get("status") != "pass" or media.get("full_decode") is not True or media.get("ffprobe_verified") is not True or
            any(media.get(k) != value for k, value in current["files"][report["media_name"]].items())):
        raise AttachmentError("attachment_media_binding")
    thumbnail = report["thumbnail"]
    if (not isinstance(thumbnail, dict) or set(thumbnail) != {"path", "sha256", "size_bytes", "width", "height"} or
            (thumbnail["width"], thumbnail["height"]) != (1280, 720) or
            not isinstance(thumbnail["path"], str) or
            not re.fullmatch(r"attachments/prepare-[A-Za-z0-9_-]+/thumbnail\.png", thumbnail["path"])):
        raise AttachmentError("attachment_thumbnail_path")
    binding, raw = _read(root / thumbnail["path"], 8 * 1024**2, deadline, True)
    if binding != {k: thumbnail[k] for k in ("sha256", "size_bytes")} or png_dimensions(raw) != (1280, 720):
        raise AttachmentError("attachment_thumbnail_stale")
    _deadline(deadline)
    return {"preparation_status": "pass", "status": "unknown", "upload_eligible": False}
