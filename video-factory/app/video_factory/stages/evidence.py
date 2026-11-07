"""Offline HTML snapshot receipts. No live crawler or production qualification.

The browser sees only a bounded read-only handoff, with all network denied.
DOM/byte matching is not OCR, legal/privacy review or proof of a live website.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import struct
import subprocess
import tempfile
import time
import zlib

from ..state import StateError, atomic_write_json, digest, read_json
from .research import validated_claims

CAPTURE_VERSION = "offline-receipt-v1"
NETWORK_POLICY = "offline-deny-all-v1"
ALLOWED_SOURCE_URLS = {"https://docs.python.org/3.11/library/asyncio-task.html"}
MAX_HTML_BYTES = 512 * 1024
MAX_PNG_BYTES = 8 * 1024 * 1024
VIEWPORT = {"width": 1280, "height": 960, "device_scale_factor": 2}
WHITESPACE_RE = re.compile(r"[ \t\r\n\f\v\u00a0]+")
SENSITIVE_RE = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b|\b(?:sk-|ghp_)[A-Za-z0-9_-]{20,}")


class CaptureError(ValueError):
    pass


def normalize_excerpt(text):
    return WHITESPACE_RE.sub(" ", text).strip()


def text_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_capture_request(ledger, claim_id, source_id, html, *, research_policy, mode="offline_snapshot"):
    claims = validated_claims(ledger, **research_policy)
    claim = next((c for c in claims if c["claim_id"] == claim_id), None)
    source = next((d for d in ledger.get("documents", []) if d.get("source_id") == source_id), None)
    support = next((s for s in claim["supports"] if s["source_id"] == source_id), None) if claim else None
    if (not source or not support or source.get("retrieval_method") != "public_http_text" or
            source.get("network_policy") != "public-pinned-v1" or source.get("source_content_type") != "text/html" or
            source.get("body_sha256") != text_hash(html)):
        raise CaptureError("controlled_html_snapshot_required")
    request = {"schema_version": 1, "capture_version": CAPTURE_VERSION, "mode": mode,
               "source": {"claim_id": claim_id, "source_id": source_id, "source_title": source.get("title") or "Source document",
                   "source_url": source.get("final_url") or source["url"], "content_sha256": source["content_sha256"],
                   "html_sha256": source["body_sha256"], "excerpt": support["excerpt"], "excerpt_sha256": text_hash(support["excerpt"])},
               "html": html, "viewport": dict(VIEWPORT)}
    request["request_digest"] = digest(request)
    return validate_capture_request(request)


def validate_capture_request(request):
    keys = {"schema_version", "capture_version", "mode", "source", "html", "viewport", "request_digest"}
    if (not isinstance(request, dict) or set(request) != keys or type(request.get("schema_version")) is not int or request["schema_version"] != 1 or
            request.get("capture_version") != CAPTURE_VERSION or request.get("mode") not in {"offline_snapshot", "offline_fixture"}):
        raise CaptureError("invalid_capture_request")
    source = request["source"]
    if (not isinstance(source, dict) or set(source) != {"claim_id", "source_id", "source_title", "source_url", "content_sha256", "html_sha256", "excerpt", "excerpt_sha256"} or
            not isinstance(source.get("claim_id"), str) or not re.fullmatch(r"claim_[0-9a-f]{24}", source["claim_id"]) or
            not isinstance(source.get("source_id"), str) or not re.fullmatch(r"src_[0-9a-f]{24}", source["source_id"]) or
            source.get("source_url") not in ALLOWED_SOURCE_URLS or not isinstance(source.get("source_title"), str) or not 1 <= len(source["source_title"]) <= 300 or SENSITIVE_RE.search(source["source_title"]) or
            not isinstance(source.get("excerpt"), str) or not 20 <= len(source["excerpt"]) <= 1200 or SENSITIVE_RE.search(source["excerpt"])):
        raise CaptureError("unapproved_capture_source_or_excerpt")
    if (not isinstance(request["html"], str) or not 1 <= len(request["html"].encode()) <= MAX_HTML_BYTES or request["viewport"] != VIEWPORT or
            source["html_sha256"] != text_hash(request["html"]) or source["excerpt_sha256"] != text_hash(source["excerpt"]) or
            not isinstance(source["content_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", source["content_sha256"]) or
            request["request_digest"] != digest({k: v for k, v in request.items() if k != "request_digest"})):
        raise CaptureError("capture_input_binding_mismatch")
    return request


def png_dimensions(png):
    """Strict Chrome screenshot subset: CRCs and bounded complete scanline decode.

    Only 8-bit non-interlaced RGB/RGBA is supported, not arbitrary uploaded PNGs.
    This validates the bitstream, not the pictured text, privacy or rights.
    """
    if not 57 <= len(png) <= MAX_PNG_BYTES or png[:8] != b"\x89PNG\r\n\x1a\n":
        raise CaptureError("invalid_capture_png")
    offset, chunks, compressed = 8, [], bytearray()
    while offset < len(png):
        if offset + 12 > len(png):
            raise CaptureError("truncated_capture_png")
        size = struct.unpack(">I", png[offset:offset + 4])[0]
        kind = png[offset + 4:offset + 8]
        end = offset + 12 + size
        if end > len(png) or zlib.crc32(png[offset + 4:end - 4]) != struct.unpack(">I", png[end - 4:end])[0]:
            raise CaptureError("invalid_capture_png_crc")
        if kind not in {b"IHDR", b"IDAT", b"IEND", b"sRGB"}:
            raise CaptureError("unsupported_capture_png_chunk")
        if (kind == b"IEND" and size != 0) or (kind == b"sRGB" and (size != 1 or png[offset + 8] > 3)):
            raise CaptureError("invalid_capture_png_structure")
        chunks.append(kind)
        if kind == b"IDAT":
            compressed.extend(png[offset + 8:end - 4])
        offset = end
    if (chunks[:1] != [b"IHDR"] or chunks[-1:] != [b"IEND"] or chunks.count(b"IHDR") != 1 or
            chunks.count(b"IEND") != 1 or b"IDAT" not in chunks or png[8:12] != struct.pack(">I", 13) or
            png[-12:-8] != bytes(4) or chunks.count(b"sRGB") > 1):
        raise CaptureError("invalid_capture_png_structure")
    # IDAT chunks must be consecutive, and sRGB can only precede them.
    first, last = chunks.index(b"IDAT"), len(chunks) - 1 - chunks[::-1].index(b"IDAT")
    if any(kind != b"IDAT" for kind in chunks[first:last + 1]) or b"sRGB" in chunks[last:]:
        raise CaptureError("invalid_capture_png_structure")
    width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", png[16:29])
    if not 1 <= width <= 2560 or not 1 <= height <= 1920:
        raise CaptureError("capture_png_dimensions_exceeded")
    if depth != 8 or color not in {2, 6} or (compression, filtering, interlace) != (0, 0, 0):
        raise CaptureError("unsupported_capture_png_format")
    stride = width * (3 if color == 2 else 4) + 1
    expected = stride * height
    decoder = zlib.decompressobj()
    try:
        decoded = decoder.decompress(compressed, expected + 1)
    except zlib.error:
        raise CaptureError("invalid_capture_png_bitstream") from None
    if (len(decoded) != expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail or
            any(decoded[row * stride] > 4 for row in range(height))):
        raise CaptureError("invalid_capture_png_scanlines")
    return width, height


def capture_worker_dir(package_file=__file__):
    # repo video-factory/app/video_factory/stages, release app/video_factory/stages,
    # or image /app/video_factory/stages with worker sources in /app/capture.
    package_root = Path(package_file).resolve().parents[2]
    candidates = (package_root.parent / "capture", package_root / "capture")
    for candidate in candidates:
        if all((candidate / name).is_file() for name in ("worker.cjs", "dom.cjs")):
            return candidate
    raise CaptureError("capture_worker_sources_missing")


def capture_command(image_id, handoff):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id) or os.getuid() == 0:
        raise CaptureError("rootless_immutable_image_required")
    # Only this fresh bounded handoff is mounted, never a repository, home or job
    # directory. PNG data returns over stdout; no host writable mount is exposed.
    name = "offline-receipt-" + text_hash(str(Path(handoff).resolve()))[:20]
    return ["podman", "--remote=false", "run", "--rm", "--name", name, "--pull=never", "--network=none", "--http-proxy=false", "--read-only", "--read-only-tmpfs=false",
            "--userns=host", "--user", "1000:1000", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--memory=1g", "--cpus=1", "--pids-limit=256", "--timeout=35", "--stop-timeout=2", "--ulimit=fsize=16777216:16777216",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=128m,mode=1777", "--env", "HOME=/tmp/capture-home",
            "--volume", f"{Path(handoff).resolve()}:/capture-handoff:ro", "--entrypoint=node", image_id, "/capture-handoff/worker.cjs"]


def _worker_output(command):
    """Bound both pipes/startup and container lifetime; clean only our unique worker."""
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    selector = selectors.DefaultSelector()
    deadline = time.monotonic() + 45
    try:
        selector.register(process.stdout, selectors.EVENT_READ, "stdout")
        selector.register(process.stderr, selectors.EVENT_READ, "stderr")
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                stages = re.findall(rb"^capture_stage_([a-z_]+)$", buffers["stderr"], re.MULTILINE)
                raise CaptureError("capture_worker_deadline_" + (stages[-1].decode() if stages else "startup"))
            for key, _ in selector.select(min(1, remaining)):
                chunk = os.read(key.fileobj.fileno(), 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                buffers[key.data].extend(chunk)
                if len(buffers[key.data]) > (12 * 1024 * 1024 if key.data == "stdout" else 64 * 1024):
                    raise CaptureError("capture_worker_output_limit")
        process.wait(timeout=max(.1, deadline - time.monotonic()))
        return subprocess.CompletedProcess(command, process.returncode, bytes(buffers["stdout"]), bytes(buffers["stderr"]))
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=3)
        selector.close()
        process.stdout.close()
        process.stderr.close()
        name = command[command.index("--name") + 1]
        # This name is derived from our newly created temporary handoff, never a
        # user-supplied existing container or a broad cleanup target.
        subprocess.run(["podman", "--remote=false", "rm", "--force", "--ignore", name],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)


def run_offline_capture(request, image_id, output_dir, *, worker_dir=None):
    """Local opt-in command, not an API. Hard container lifetime + outer deadline."""
    import base64
    validate_capture_request(request)
    if os.getuid() == 0 or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise CaptureError("rootless_immutable_image_required")
    workers = Path(worker_dir) if worker_dir else capture_worker_dir()
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    with tempfile.TemporaryDirectory(prefix="capture-handoff-", dir="/tmp/opencode") as temp:
        handoff = Path(temp)
        for name in ("worker.cjs", "dom.cjs"):
            shutil.copyfile(workers / name, handoff / name)
        atomic_write_json(handoff / "request.json", request)
        # Reuse the rootless engine mapping (no expensive image UID-shift copy),
        # but run the browser as its non-root UID 1000. Grant only that mapped
        # group read access to this fresh handoff; its host owner stays unchanged.
        paths = [handoff, *(handoff / name for name in ("worker.cjs", "dom.cjs", "request.json"))]
        try:
            subprocess.run(["podman", "--remote=false", "unshare", "chgrp", "1000", *(str(p) for p in paths)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            handoff.chmod(0o750)
            for path in paths[1:]:
                path.chmod(0o640)
            result = _worker_output(capture_command(image_id, handoff))
        except (OSError, subprocess.SubprocessError):
            raise CaptureError("capture_worker_deadline_or_launch_failure") from None
        try:
            response = json.loads(result.stdout)
            if response.get("request_digest") != request["request_digest"] or response.get("network_policy") != NETWORK_POLICY:
                raise ValueError("Unbound worker output")
            if response.get("status") != "captured":
                code = response.get("error", "capture_worker_blocked")
                if not isinstance(code, str) or not re.fullmatch(r"[a-z_]{1,80}", code):
                    code = "capture_worker_blocked"
                raise CaptureError(code)
            if result.returncode:
                raise CaptureError("capture_worker_failed")
            png = base64.b64decode(response.pop("png_base64"), validate=True)
            width, height = png_dimensions(png)
            if response["png"] != {"sha256": hashlib.sha256(png).hexdigest(), "width": width, "height": height, "size_bytes": len(png)}:
                raise ValueError("PNG binding mismatch")
        except CaptureError:
            raise
        except (ValueError, KeyError, TypeError, AttributeError):
            raise CaptureError("invalid_capture_worker_response") from None
    evidence_id = "ev_" + request["request_digest"][:24]
    record = {"schema_version": 1, "capture_version": CAPTURE_VERSION, "evidence_id": evidence_id,
              "request_digest": request["request_digest"], "mode": request["mode"], "source": deepcopy(request["source"]),
              "viewport": dict(VIEWPORT), "captured_at": datetime.now(timezone.utc).isoformat(), "image": response["png"],
              "layout": response["layout"], "isolation": response["isolation"], "browser": response["browser"],
              "network_policy": NETWORK_POLICY, "image_id": image_id, "live_site_verified": False,
              "match_policy": "unique_case_sensitive_html_whitespace", "byte_dom_status": "pass",
              "ocr": {"status": "not_run", "reason": "local_ocr_not_configured"},
              "privacy_review": "not_run", "rights_review": "not_run", "preview_only": True}
    record["receipt_digest"] = digest(record)
    path = output / (evidence_id + ".png")
    path.write_bytes(png)
    path.chmod(0o600)
    validate_receipt(record, request["source"], path)
    atomic_write_json(output / (evidence_id + ".json"), record)
    return record


def validate_receipt(record, source, png_path):
    if (not isinstance(record, dict) or type(record.get("schema_version")) is not int or record["schema_version"] != 1 or
            record.get("capture_version") != CAPTURE_VERSION or record.get("source") != source or
            record.get("mode") not in {"offline_snapshot", "offline_fixture"} or record.get("preview_only") is not True or
            record.get("live_site_verified") is not False or record.get("network_policy") != NETWORK_POLICY or record.get("byte_dom_status") != "pass" or
            not isinstance(record.get("request_digest"), str) or not re.fullmatch(r"[0-9a-f]{64}", record["request_digest"]) or
            record.get("evidence_id") != "ev_" + record["request_digest"][:24] or
            record.get("receipt_digest") != digest({k: v for k, v in record.items() if k != "receipt_digest"}) or
            record.get("match_policy") != "unique_case_sensitive_html_whitespace" or
            source.get("source_url") not in ALLOWED_SOURCE_URLS or source.get("excerpt_sha256") != text_hash(source["excerpt"]) or
            SENSITIVE_RE.search(source["excerpt"]) or SENSITIVE_RE.search(source["source_title"]) or
            record.get("ocr") != {"status": "not_run", "reason": "local_ocr_not_configured"} or
            record.get("privacy_review") != "not_run" or record.get("rights_review") != "not_run"):
        raise CaptureError("invalid_or_unbound_receipt")
    captured_at = record.get("captured_at")
    browser = record.get("browser", {})
    if (not isinstance(record.get("image_id"), str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", record["image_id"]) or
            not isinstance(captured_at, str) or datetime.fromisoformat(captured_at).utcoffset() is None or
            browser.get("remotion") != "4.0.424" or browser.get("version") != "144.0.7559.20" or
            not isinstance(browser.get("binarySha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", browser["binarySha256"])):
        raise CaptureError("receipt_runtime_provenance_missing")
    path = Path(png_path)
    if path.name != record["evidence_id"] + ".png" or path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > MAX_PNG_BYTES:
        raise CaptureError("unsafe_receipt_image")
    png = path.read_bytes()
    width, height = png_dimensions(png)
    if record["image"] != {"sha256": hashlib.sha256(png).hexdigest(), "width": width, "height": height, "size_bytes": len(png)}:
        raise CaptureError("stale_receipt_image")
    isolation = record["isolation"]
    if (type(isolation.get("uid")) is not int or isolation["uid"] <= 0 or isolation.get("rootfs_read_only") is not True or
            isolation.get("rootless_uid_map") is not True or isolation.get("capabilities_dropped") is not True or
            isolation.get("network_none_observed") is not True or isolation.get("handoff_read_only") is not True or
            isolation.get("page_scripts_disabled") is not True or isolation.get("credential_environment_present") is not False or
            isolation.get("observed_document_url") != "about:blank" or isolation.get("host_writable_mounts") != 0 or
            isolation.get("cosmetic_cleanup") != []):
        raise CaptureError("receipt_isolation_not_verified")
    if record["viewport"] != VIEWPORT:
        raise CaptureError("receipt_viewport_mismatch")
    layout = record["layout"]
    crop = layout["crop_css"]
    if (not isinstance(crop, dict) or set(crop) != {"x", "y", "width", "height"} or
            any(type(v) not in {int, float} or not math.isfinite(v) for v in crop.values()) or
            min(crop.values()) < 0 or crop["width"] <= 0 or crop["height"] <= 0 or
            crop["width"] > VIEWPORT["width"] or crop["height"] > VIEWPORT["height"]):
        raise CaptureError("receipt_invalid_crop")
    if (layout.get("match_sha256") != text_hash(normalize_excerpt(source["excerpt"])) or layout.get("match_count") != 1 or
            not isinstance(layout.get("rects_pixels"), list) or not 1 <= len(layout["rects_pixels"]) <= 64 or
            abs(crop["width"] * 2 - width) > 1 or abs(crop["height"] * 2 - height) > 1):
        raise CaptureError("receipt_geometry_or_match_mismatch")
    for rect in layout["rects_pixels"]:
        if (set(rect) != {"x", "y", "width", "height"} or any(type(v) not in {int, float} or not math.isfinite(v) for v in rect.values()) or
                rect["x"] < 0 or rect["y"] < 0 or rect["width"] <= 0 or rect["height"] <= 0 or
                rect["x"] + rect["width"] > width + 1 or rect["y"] + rect["height"] > height + 1):
            raise CaptureError("receipt_highlight_outside_image")
    return record


def load_preview_receipts(job_dir, verified_claims, documents, public_dir, *, draft):
    """Only diagnostic draft receipts in this version; never production assets."""
    if not draft:
        return [], []
    sources = {d["source_id"]: d for d in documents if isinstance(d, dict) and isinstance(d.get("source_id"), str)}
    rendered, warnings = [], []
    folder = Path(job_dir) / "evidence"
    if folder.is_symlink():
        return [], ["receipt_invalid_or_stale"]
    if not folder.exists():
        return rendered, warnings
    for path in sorted(folder.glob("ev_*.json"))[:8]:
        try:
            if path.is_symlink() or path.stat().st_size > 64 * 1024:
                raise CaptureError("receipt_manifest_too_large")
            record = read_json(path)
            src = record["source"]
            claim = next((c for c in verified_claims if c["claim_id"] == src["claim_id"]), None)
            doc = sources.get(src["source_id"])
            support = next((s for s in claim["supports"] if s["source_id"] == src["source_id"] and s["excerpt"] == src["excerpt"]), None) if claim else None
            expected = {"claim_id": claim["claim_id"], "source_id": doc["source_id"], "source_title": doc.get("title") or "Source document",
                        "source_url": doc.get("final_url") or doc["url"], "content_sha256": doc["content_sha256"],
                        "html_sha256": doc.get("body_sha256"), "excerpt": support["excerpt"], "excerpt_sha256": text_hash(support["excerpt"])} if claim and doc and support else None
            if (not expected or src != expected or doc.get("network_policy") != "public-pinned-v1" or
                    doc.get("retrieval_method") != "public_http_text" or doc.get("source_content_type") != "text/html" or
                    text_hash(doc["text"]) != doc["content_sha256"] or src["source_url"] not in ALLOWED_SOURCE_URLS):
                raise CaptureError("receipt_source_no_longer_current")
            png_path = path.with_suffix(".png")
            validate_receipt(record, src, png_path)
            Path(public_dir).mkdir(parents=True, exist_ok=True)
            target = Path(public_dir) / png_path.name
            shutil.copyfile(png_path, target)
            if hashlib.sha256(target.read_bytes()).hexdigest() != record["image"]["sha256"]:
                raise CaptureError("receipt_changed_during_stage")
            rendered.append({"evidence_id": record["evidence_id"], "claim_id": src["claim_id"], "source_id": src["source_id"],
                "source_url": src["source_url"], "source_title": src["source_title"], "excerpt": src["excerpt"],
                "content_sha256": src["content_sha256"],
                "image_path": f"generated/{Path(job_dir).name}/evidence/{png_path.name}", "image": record["image"],
                "rects_pixels": record["layout"]["rects_pixels"], "byte_dom_status": "pass", "preview_only": True,
                "capture_mode": record["mode"], "ocr_status": "not_run", "rights_review": "not_run", "live_site_verified": False,
                "receipt_digest": record["receipt_digest"], "validation": CAPTURE_VERSION, "network_policy": NETWORK_POLICY})
        except (OSError, ValueError, KeyError, TypeError, AttributeError, StateError):
            warnings.append("receipt_invalid_or_stale")
    return rendered, warnings


def preview_receipt_matches(receipt, claim):
    """Planner guard for broker-validated draft props, never a production pass.

    The loader checks current files; this guard also checks explicit protocol and
    support linkage. A missing/self-declared status='pass' is not sufficient.
    """
    if not isinstance(receipt, dict) or not isinstance(claim, dict):
        return False
    return (receipt.get("validation") == CAPTURE_VERSION and receipt.get("preview_only") is True and
            receipt.get("live_site_verified") is False and receipt.get("network_policy") == NETWORK_POLICY and
            receipt.get("byte_dom_status") == "pass" and receipt.get("ocr_status") == "not_run" and
            receipt.get("rights_review") == "not_run" and receipt.get("capture_mode") in {"offline_fixture", "offline_snapshot"} and
            isinstance(receipt.get("evidence_id"), str) and re.fullmatch(r"ev_[0-9a-f]{24}", receipt["evidence_id"]) is not None and
            isinstance(receipt.get("receipt_digest"), str) and re.fullmatch(r"[0-9a-f]{64}", receipt["receipt_digest"]) is not None and
            receipt.get("claim_id") == claim.get("claim_id") and any(
                support.get("source_id") == receipt.get("source_id") and support.get("excerpt") == receipt.get("excerpt")
                for support in claim.get("supports", []) if isinstance(support, dict)))
