"""Optional local OCR execution and uncalibrated statistics, never readability QC."""
import hashlib
import math
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import stat
import statistics
import struct
import subprocess
import time
import zlib

from ..state import MAX_BOUNDED_JSON_DEPTH, atomic_write_json, digest, parse_bounded_json

VERSION = "offline-ocr-v1"
HEADER = "level page_num block_num par_num line_num word_num left top width height conf text".split()
MAX_TSV_BYTES = 256 * 1024
MAX_ROWS = 4096
MAX_SAMPLES = 24
DEADLINE_SECONDS = 60
SAMPLE_SECONDS = 3
PNG_BYTES = 640 * 360 * 5 + 65536
JSON_BYTES = 2 * 1024 * 1024
MAX_JSON_DEPTH = MAX_BOUNDED_JSON_DEPTH
MASTER_BYTES = 4 * 1024 * 1024 * 1024
ENGINE_BYTES = 128 * 1024 * 1024
IO_CHUNK_BYTES = 64 * 1024
POLICY = {"language": "eng", "psm": 6, "threads": 1, "max_samples": MAX_SAMPLES,
          "deadline_seconds": DEADLINE_SECONDS, "sample_seconds": SAMPLE_SECONDS,
          "max_output_bytes": MAX_TSV_BYTES, "max_tsv_rows": MAX_ROWS, "max_png_bytes": PNG_BYTES,
          "max_json_bytes": JSON_BYTES, "max_master_bytes": MASTER_BYTES, "max_engine_bytes": ENGINE_BYTES,
          "io_chunk_bytes": IO_CHUNK_BYTES, "local_deadline_policy": "checked_between_bounded_io_and_validation_steps_not_disk_interrupt",
          "small_word_height_px": 10, "low_confidence": 60,
          "thresholds_calibrated": False, "scope": "sampled_640x360_pixels_not_all_frames"}


class OCRDiagnosticError(ValueError):
    pass


def _check_deadline(deadline):
    if deadline is not None and time.monotonic() >= deadline:
        raise OCRDiagnosticError("ocr_deadline_exceeded")


def _read_local(path, *, limit, deadline=None, collect=False):
    """Size-capped regular files; check time around every <=64 KiB read/hash.

    A blocked kernel IO cannot be interrupted here. Its result is rejected on
    return if overdue, before parsing, engine execution or accepting statistics.
    """
    _check_deadline(deadline)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        _check_deadline(deadline)
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:
            raise OCRDiagnosticError("ocr_input_limit_or_not_regular")
        value, size, chunks = hashlib.sha256(), 0, []
        while True:
            _check_deadline(deadline)
            chunk = os.read(fd, min(IO_CHUNK_BYTES, limit - size + 1))
            _check_deadline(deadline)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                raise OCRDiagnosticError("ocr_input_limit")
            value.update(chunk)
            if collect:
                chunks.append(chunk)
            _check_deadline(deadline)
        after, current = os.fstat(fd), Path(path).stat()
        identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
        if identity(before) != identity(after) or identity(after) != identity(current) or size != after.st_size:
            raise OCRDiagnosticError("ocr_input_changed_during_read")
        result = {"sha256": value.hexdigest(), "size_bytes": size}, b"".join(chunks) if collect else None
        _check_deadline(deadline)
        return result
    finally:
        os.close(fd)


def _artifact(path, *, limit=MASTER_BYTES, deadline=None):
    return _read_local(path, limit=limit, deadline=deadline)[0]


def parse_tsv(raw):
    """Strict official TSV subset for one bounded PNG; discard all recognized text."""
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_TSV_BYTES:
        raise OCRDiagnosticError("ocr_output_limit")
    rows = raw.splitlines()
    if not rows or rows[0].split("\t") != HEADER or not 1 <= len(rows) - 1 <= MAX_ROWS:
        raise OCRDiagnosticError("invalid_tsv_schema_or_row_count")
    identities, confidences, heights, lines = set(), [], [], set()
    for row in rows[1:]:
        fields = row.split("\t")
        if len(fields) != 12 or any(not re.fullmatch(r"\d{1,6}", value) for value in fields[:10]):
            raise OCRDiagnosticError("invalid_tsv_columns_or_integer")
        level, page, block, paragraph, line, word, left, top, width, height = map(int, fields[:10])
        if not 1 <= level <= 5 or page != 1:
            raise OCRDiagnosticError("invalid_tsv_hierarchy")
        identity = (page, block, paragraph, line, word)
        numbers = identity[1:]
        if (any(value <= 0 for value in numbers[:level - 1]) or any(numbers[level - 1:]) or
                identity in identities or (level > 1 and (*identity[:level - 1], *([0] * (6 - level))) not in identities)):
            raise OCRDiagnosticError("invalid_tsv_hierarchy")
        identities.add(identity)
        if left + width > 640 or top + height > 360 or (level == 5 and (width == 0 or height == 0)):
            raise OCRDiagnosticError("invalid_tsv_geometry")
        if not re.fullmatch(r"-?\d{1,3}(?:\.\d{1,6})?", fields[10]):
            raise OCRDiagnosticError("invalid_tsv_confidence")
        confidence = float(fields[10])
        if not math.isfinite(confidence) or (level == 5 and not 0 <= confidence <= 100) or (level != 5 and confidence != -1):
            raise OCRDiagnosticError("invalid_tsv_confidence")
        text = fields[11]
        if (len(text) > 256 or any(ord(char) < 32 or ord(char) == 127 for char in text) or
                (not text.strip() if level == 5 else bool(text))):
            raise OCRDiagnosticError("invalid_tsv_text")
        if level == 5:
            confidences.append(confidence)
            heights.append(height)
            lines.add(identity[:4])
    concerns = []
    if not confidences:
        concerns.append("no_words_detected_not_proof_of_blankness")
    if any(height < POLICY["small_word_height_px"] for height in heights):
        concerns.append("small_word_boxes")
    if any(value < POLICY["low_confidence"] for value in confidences):
        concerns.append("low_engine_confidence")
    return {"word_count": len(confidences), "line_count": len(lines),
            "mean_confidence": statistics.mean(confidences) if confidences else None,
            "minimum_confidence": min(confidences, default=None), "minimum_word_height_px": min(heights, default=None),
            "median_word_height_px": statistics.median(heights) if heights else None,
            "small_word_count": sum(height < POLICY["small_word_height_px"] for height in heights),
            "low_confidence_word_count": sum(value < POLICY["low_confidence"] for value in confidences), "concerns": concerns}


def _run(command, timeout):
    """Bound both pipes while reading; no shell, inherited credentials or retries."""
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "HOME": "/nonexistent",
           "OMP_THREAD_LIMIT": "1", "OMP_NUM_THREADS": "1"}
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               env=env, cwd="/", start_new_session=True)
    buffers = [bytearray(), bytearray()]
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            for index, stream in enumerate((process.stdout, process.stderr)):
                selector.register(stream, selectors.EVENT_READ, index)
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise OCRDiagnosticError("ocr_deadline_exceeded")
                for key, _ in selector.select(min(remaining, .1)):
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                    else:
                        buffers[key.data].extend(chunk)
                        if sum(map(len, buffers)) > MAX_TSV_BYTES:
                            raise OCRDiagnosticError("ocr_output_limit")
            result = process.wait(timeout=max(.001, deadline - time.monotonic()))
        if result != 0:
            raise OCRDiagnosticError("ocr_process_failed")
        return bytes(buffers[0]).decode("utf-8", errors="strict")
    finally:
        # Also kill descendants which closed their pipes but outlived the engine.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()
        process.stdout.close()
        process.stderr.close()


def _safe_path(root, name, *, sample=False):
    if not isinstance(name, str) or not name or len(name) > 240:
        raise OCRDiagnosticError("unsafe_ocr_path")
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts or str(relative) != name:
        raise OCRDiagnosticError("unsafe_ocr_path")
    if sample and not re.fullmatch(r"quality/visual-[A-Za-z0-9_-]+-complete/sample-\d{4}\.png", name):
        raise OCRDiagnosticError("unsafe_ocr_sample_path")
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise OCRDiagnosticError("unsafe_ocr_path")
    if not path.is_file() or not path.resolve().is_relative_to(root):
        raise OCRDiagnosticError("unsafe_ocr_path")
    return path


def _png(path, *, deadline=None):
    """CRC + bounded complete RGB/RGBA PNG decode, including FFmpeg pHYs."""
    _check_deadline(deadline)
    _, data = _read_local(path, limit=PNG_BYTES, deadline=deadline, collect=True)
    if len(data) > PNG_BYTES or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise OCRDiagnosticError("invalid_ocr_png")
    offset, chunks, compressed = 8, [], bytearray()
    while offset < len(data):
        _check_deadline(deadline)
        if offset + 12 > len(data):
            raise OCRDiagnosticError("invalid_ocr_png")
        size = struct.unpack(">I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        end = offset + size + 12
        if (end > len(data) or kind not in {b"IHDR", b"pHYs", b"sRGB", b"IDAT", b"IEND"} or
                zlib.crc32(data[offset + 4:end - 4]) != struct.unpack(">I", data[end - 4:end])[0]):
            raise OCRDiagnosticError("invalid_ocr_png")
        chunks.append(kind)
        if kind == b"IDAT":
            compressed.extend(data[offset + 8:end - 4])
        if ((kind == b"IHDR" and size != 13) or (kind == b"IEND" and size != 0) or
                (kind == b"pHYs" and (size != 9 or data[offset + 16] > 1)) or
                (kind == b"sRGB" and (size != 1 or data[offset + 8] > 3))):
            raise OCRDiagnosticError("invalid_ocr_png")
        offset = end
        _check_deadline(deadline)
    if (chunks[:1] != [b"IHDR"] or chunks[-1:] != [b"IEND"] or chunks.count(b"IHDR") != 1 or
            chunks.count(b"IEND") != 1 or b"IDAT" not in chunks or chunks.count(b"pHYs") > 1 or chunks.count(b"sRGB") > 1):
        raise OCRDiagnosticError("invalid_ocr_png")
    first, last = chunks.index(b"IDAT"), len(chunks) - 1 - chunks[::-1].index(b"IDAT")
    if any(kind != b"IDAT" for kind in chunks[first:last + 1]) or any(kind in chunks[last:] for kind in (b"pHYs", b"sRGB")):
        raise OCRDiagnosticError("invalid_ocr_png")
    width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", data[16:29])
    if (width, height) != (640, 360) or depth != 8 or color not in {2, 6} or (compression, filtering, interlace) != (0, 0, 0):
        raise OCRDiagnosticError("unsupported_ocr_png")
    stride = 640 * (3 if color == 2 else 4) + 1
    decoder = zlib.decompressobj()
    _check_deadline(deadline)
    decoded = decoder.decompress(compressed, stride * 360 + 1)
    _check_deadline(deadline)
    if (len(decoded) != stride * 360 or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail or
            any(decoded[row * stride] > 4 for row in range(360))):
        raise OCRDiagnosticError("invalid_ocr_png_decode")
    _check_deadline(deadline)


def _parse_json_bounded(raw, *, max_depth=MAX_JSON_DEPTH, deadline=None):
    """Reject deeply nested or non-UTF-8 JSON before C/Python parser or digest recursion."""
    return parse_bounded_json(
        raw,
        max_depth=max_depth,
        progress_fn=lambda: _check_deadline(deadline),
        depth_error=lambda: OCRDiagnosticError("ocr_json_depth_limit"),
    )


def _inputs(root, quality, *, deadline):
    # Local import avoids a module cycle with the visual writer integration.
    from .qc import VERSION as VISUAL_VERSION, TECHNICAL_CHECKS, plan_visual_samples
    from . import mix
    _check_deadline(deadline)
    if (quality.get("checker_version") != VISUAL_VERSION or quality.get("advisory_only") is not True or
            quality.get("upload_eligible") is not False):
        raise OCRDiagnosticError("invalid_visual_diagnostic_contract")
    for code in TECHNICAL_CHECKS:
        matches = [item for item in quality["checks"] if item["code"] == code]
        if len(matches) != 1 or matches[0]["status"] not in ({"pass", "unknown"} if code == "sampling_coverage" else {"pass"}):
            raise OCRDiagnosticError("visual_prerequisite_not_pass")
    bindings = quality["bindings"]
    videos = [name for name in bindings if re.fullmatch(r"[A-Za-z0-9_-]+\.mp4", name)]
    if (len(videos) != 1 or set(bindings) not in ({"timeline.json", "props.json", videos[0]},
            {"timeline.json", "props.json", videos[0], "mix_diagnostics.json"}) or quality.get("binding_digest") != digest(bindings)):
        raise OCRDiagnosticError("invalid_ocr_source_bindings")
    data = {}
    for name, binding in bindings.items():
        _check_deadline(deadline)
        path = _safe_path(root, name)
        is_json = name.endswith(".json")
        limit = min(JSON_BYTES, mix.MAX_LOG_BYTES) if name == "mix_diagnostics.json" else JSON_BYTES if is_json else MASTER_BYTES
        actual, raw = _read_local(path, limit=limit, deadline=deadline, collect=is_json)
        if actual != binding:
            raise OCRDiagnosticError("stale_ocr_source")
        if is_json:
            _check_deadline(deadline)
            data[name] = _parse_json_bounded(raw, deadline=deadline)
        _check_deadline(deadline)
    if "mix_diagnostics.json" in data:
        report = data["mix_diagnostics.json"]
        if (not isinstance(report, dict) or type(report.get("schema_version")) is not int or report.get("schema_version") != 1 or
                report.get("checker_version") != mix.VERSION or
                report.get("policy") != mix.POLICY or report.get("advisory_only") is not True or report.get("upload_eligible") is not False or
                report.get("diagnostic_status") not in {"pass", "fail", "unknown", "not_run"} or
                report.get("report_digest") != digest({key: value for key, value in report.items() if key != "report_digest"}) or
                not isinstance(report.get("bindings"), dict) or not 1 <= len(report["bindings"]) <= 4 or
                report.get("binding_digest") != digest(report["bindings"]) or report["bindings"].get(videos[0]) != bindings[videos[0]]):
            raise OCRDiagnosticError("invalid_ocr_mix_report")
        _check_deadline(deadline)
        for name, binding in report["bindings"].items():
            _check_deadline(deadline)
            if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4", name):
                raise OCRDiagnosticError("invalid_ocr_mix_report")
            if _artifact(_safe_path(root, name), limit=MASTER_BYTES, deadline=deadline) != binding:
                raise OCRDiagnosticError("stale_ocr_source")
        _check_deadline(deadline)
    plan = quality["sampling_plan"]
    _check_deadline(deadline)
    plan_hash = digest(plan)
    _check_deadline(deadline)
    current_plan = plan_visual_samples(data["timeline.json"], data["props.json"], max_samples=plan["max_samples"])
    _check_deadline(deadline)
    if quality["sampling_plan_sha256"] != plan_hash or plan != current_plan:
        raise OCRDiagnosticError("stale_ocr_sampling_plan")
    samples = quality["artifacts"]["samples"]
    if len(samples) != plan["sample_count"]:
        raise OCRDiagnosticError("incomplete_ocr_samples")
    paths = set()
    for sample, expected in zip(samples, plan["samples"]):
        _check_deadline(deadline)
        if any(sample.get(key) != value for key, value in expected.items()) or (sample["width"], sample["height"]) != (640, 360):
            raise OCRDiagnosticError("invalid_ocr_sample_identity")
        path = _safe_path(root, sample["path"], sample=True)
        if type(sample["size_bytes"]) is not int or not 1 <= sample["size_bytes"] <= PNG_BYTES or path.stat().st_size > PNG_BYTES:
            raise OCRDiagnosticError("ocr_input_limit")
        if path in paths or _artifact(path, limit=PNG_BYTES, deadline=deadline) != {key: sample[key] for key in ("sha256", "size_bytes")}:
            raise OCRDiagnosticError("stale_or_duplicate_ocr_sample")
        paths.add(path)
        _png(path, deadline=deadline)
        _check_deadline(deadline)
    result = digest({"bindings": bindings, "plan": plan, "samples": samples})
    _check_deadline(deadline)
    return result


def write_ocr_diagnostics(job_dir, quality, *, enabled=False, run_fn=None):
    """Run under the job lease. No engine/data acquisition, provider calls or cache trust."""
    root = Path(job_dir).resolve()
    report = {"schema_version": 1, "checker_version": VERSION, "advisory_only": True, "upload_eligible": False,
              "status": "unknown", "diagnostic_status": "not_run", "reason": "local_ocr_disabled",
              "policy": dict(POLICY), "policy_sha256": digest(POLICY), "samples": [], "input_sha256": None,
              "phone_legibility": "unknown", "calibration": "not_run", "operator_review": "not_run",
              "rights_review": "not_run", "production_qualification": "not_run"}
    if enabled:
        runner = run_fn or _run
        deadline = time.monotonic() + DEADLINE_SECONDS

        def run(command, cap):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OCRDiagnosticError("ocr_deadline_exceeded")
            raw = runner(command, min(cap, remaining))
            if time.monotonic() > deadline:
                raise OCRDiagnosticError("ocr_deadline_exceeded")
            if not isinstance(raw, str) or len(raw.encode()) > MAX_TSV_BYTES:
                raise OCRDiagnosticError("ocr_output_limit")
            return raw

        try:
            _check_deadline(deadline)
            engine = shutil.which("tesseract")
            _check_deadline(deadline)
            if not engine:
                report["reason"] = "local_ocr_engine_missing"
            else:
                report["input_sha256"] = _inputs(root, quality, deadline=deadline)
                engine = Path(engine).resolve()
                engine_binding = _artifact(engine, limit=ENGINE_BYTES, deadline=deadline)
                version = run([str(engine), "--version"], SAMPLE_SECONDS)
                numeric_version = re.match(r"tesseract ([0-9]{1,3}(?:\.[0-9]{1,3}){1,3})(?=[^0-9.]|$)", version)
                if not numeric_version:
                    raise OCRDiagnosticError("unsupported_ocr_engine")
                languages = run([str(engine), "--list-langs"], SAMPLE_SECONDS)
                report["engine"] = {"binary": engine_binding, "version": numeric_version.group(1)}
                if "eng" not in languages.splitlines()[1:]:
                    report["reason"] = "local_ocr_language_missing"
                else:
                    samples = quality["artifacts"]["samples"]
                    for sample in samples[:MAX_SAMPLES]:
                        _check_deadline(deadline)
                        path = _safe_path(root, sample["path"], sample=True)
                        if _artifact(path, limit=PNG_BYTES, deadline=deadline) != {key: sample[key] for key in ("sha256", "size_bytes")}:
                            raise OCRDiagnosticError("stale_or_duplicate_ocr_sample")
                        raw = run([str(engine), str(path), "stdout", "-l", "eng", "--psm", "6", "tsv"], SAMPLE_SECONDS)
                        try:
                            stats = parse_tsv(raw)
                        finally:
                            del raw
                        _check_deadline(deadline)
                        report["samples"].append({"frame": sample["frame"], "sample_sha256": sample["sha256"],
                                                  "statistics": stats})
                    if (report["input_sha256"] != _inputs(root, quality, deadline=deadline) or
                            engine_binding != _artifact(engine, limit=ENGINE_BYTES, deadline=deadline)):
                        raise OCRDiagnosticError("ocr_inputs_changed")
                    _check_deadline(deadline)
                    complete = len(samples) <= MAX_SAMPLES and quality["sampling_plan"]["coverage_status"] == "pass"
                    report.update(diagnostic_status="pass" if complete else "unknown",
                                  reason="sampled_ocr_executed_not_readability" if complete else "partial_sample_coverage")
                    report["coverage"] = {"executed": len(report["samples"]), "available": len(samples),
                                          "candidate_count": quality["sampling_plan"]["candidate_count"], "complete_sample_plan": complete,
                                          "all_video_frames_verified": False}
        except (OCRDiagnosticError, OSError, subprocess.SubprocessError, ValueError, KeyError,
                TypeError, AttributeError, IndexError, struct.error, zlib.error, RecursionError) as exc:
            # Only bounded checker reason codes persist, never raw tool output.
            reason = str(exc) if isinstance(exc, OCRDiagnosticError) and re.fullmatch(r"[a-z0-9_]{1,80}", str(exc)) else "ocr_failed_or_inputs_invalid"
            report.update(diagnostic_status="fail", status="fail", reason=reason)
            report["samples"] = []
    atomic_write_json(root / "ocr_diagnostics.json", report)
    return report
