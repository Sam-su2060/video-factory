#!/usr/bin/env python3
"""Explicit G1b capture-only fixture profile; never builds/pulls or changes runtime."""
import argparse
import base64
import binascii
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import tempfile
import time

import run_render_benchmark as B
from render_benchmark_worker import (BenchmarkError, MIB, RSS_SCOPE, COMPONENTS,
                                     validate_isolation, verify_sources, process_diagnostics)
from render_profile_worker import (PROTOCOL, EVIDENCE, ENVELOPE_BYTES, SPOOL_BYTES,
                                   memory_telemetry, positive_oom_kill)

ROOT = B.ROOT
SAMPLES = (120, 150, 180, 220, 250, 280)
ROUNDING_TOLERANCE_MS = 1
LIMITS = {**B.LIMITS, "workers": 4, "warmups": 1, "measured": 3,
          "envelope_bytes": ENVELOPE_BYTES, "frame_bytes": 8 * MIB,
          "spool_bytes": SPOOL_BYTES, "saved_pngs": 6, "watch_interval_ms": 50,
          "tmpfs_minimum_free_bytes": 16 * MIB}
LIMITS.pop("mp4_bytes")
SECTIONS = [{"id": "code", "start_frame": 90, "end_frame": 198, "sampled_frames": 78},
            {"id": "diagram", "start_frame": 198, "end_frame": 307, "sampled_frames": 102}]
SCOPE = ("successful_attempt_elapsed_wall_includes_seek_capture_native_png_write_and_asset_bookkeeping;"
         "not_cpu_encoding_streaming_throughput_additive_parallel_time_or_full_retry_history")


def source_paths(root=ROOT):
    paths = B.source_paths(root)
    for name in ("run_render_profile.py", "render_profile.cjs", "render_profile_worker.py", "test_render_profile.py"):
        paths["helpers/" + name] = root / "tests" / name
    for name in EVIDENCE:
        paths["api-evidence/" + name] = root / "video-factory/remotion/node_modules/@remotion/renderer/dist" / name
    return paths


def expected_options():
    base = B.expected_options("P2")
    return {**{key: base[key] for key in ("frameRange", "scale", "muted", "timeoutInMilliseconds",
                                       "binariesDirectory", "imageFormat", "concurrency")},
            "outputDir": "/tmp/profile-capture", "imageSequencePattern": "source-[frame].[ext]", "everyNthFrame": 1}


def finite(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def validate_records(records, wall, total):
    if (not B.positive(wall) or not isinstance(records, list) or len(records) != 180 or
            type(total) is not int or not 0 < total <= LIMITS["spool_bytes"]):
        raise BenchmarkError("profile_capture_count_or_limit")
    ordinals, size = set(), 0
    for index, item in enumerate(records):
        if (not isinstance(item, dict) or set(item) != {"source_frame", "output_index", "completion_ordinal",
                "successful_attempt_wall_ms", "png_bytes", "png_sha256"} or
                type(item["source_frame"]) is not int or item["source_frame"] != 120 + index or
                type(item["output_index"]) is not int or item["output_index"] != index or
                type(item["completion_ordinal"]) is not int or not 1 <= item["completion_ordinal"] <= 180 or
                item["completion_ordinal"] in ordinals or not finite(item["successful_attempt_wall_ms"]) or
                item["successful_attempt_wall_ms"] > wall * 1000 + ROUNDING_TOLERANCE_MS or
                type(item["png_bytes"]) is not int or not 0 < item["png_bytes"] <= LIMITS["frame_bytes"] or
                not digest(item["png_sha256"])):
            raise BenchmarkError("profile_record")
        ordinals.add(item["completion_ordinal"])
        size += item["png_bytes"]
    if size != total:
        raise BenchmarkError("profile_spool_total")


def validate_memory(value):
    if not isinstance(value, dict) or set(value) != {"before", "after", "delta_status", "events_delta"}:
        raise BenchmarkError("profile_memory_protocol")
    for snapshot in (value["before"], value["after"]):
        if (not isinstance(snapshot, dict) or set(snapshot) != {"events_status", "events", "peak_status", "memory_peak_bytes"} or
                snapshot["events_status"] not in ("known", "unknown") or snapshot["peak_status"] not in ("known", "unknown")):
            raise BenchmarkError("profile_memory_snapshot")
        events = snapshot["events"]
        if snapshot["events_status"] == "known":
            if (not isinstance(events, dict) or not 2 <= len(events) <= 32 or not {"oom", "oom_kill"} <= events.keys() or
                    any(not isinstance(key, str) or not re.fullmatch(r"[a-z_]{1,64}", key) or type(count) is not int or
                        not 0 <= count < 2**67 for key, count in events.items())):
                raise BenchmarkError("profile_memory_events")
        elif events is not None:
            raise BenchmarkError("profile_memory_events")
        peak = snapshot["memory_peak_bytes"]
        if (snapshot["peak_status"] == "known" and (type(peak) is not int or not 0 <= peak < 2**67) or
                snapshot["peak_status"] == "unknown" and peak is not None):
            raise BenchmarkError("profile_memory_peak")
    if B.json_bytes(value) != B.json_bytes(memory_telemetry(value["before"], value["after"])):
        raise BenchmarkError("profile_memory_delta")
    if positive_oom_kill(value):
        raise BenchmarkError("profile_cgroup_oom_kill_observed")


def parse_response(raw, request_raw, request):
    if len(raw) > ENVELOPE_BYTES:
        raise BenchmarkError("profile_envelope_limit")
    value = B.strict_json(raw)
    if (not isinstance(value, dict) or set(value) != {"protocol", "request_sha256", "sources", "isolation",
            "node", "measurement", "api_evidence", "memory"} or value["protocol"] != PROTOCOL or
            value["request_sha256"] != B.sha(request_raw) or value["sources"] != request["sources"]):
        raise BenchmarkError("profile_protocol")
    validate_isolation(value["isolation"])
    validate_memory(value["memory"])
    evidence = value["api_evidence"]
    if not isinstance(evidence, dict) or set(evidence) != set(EVIDENCE):
        raise BenchmarkError("profile_api_evidence")
    for name, binding in evidence.items():
        if (not isinstance(binding, dict) or set(binding) != {"bytes", "sha256"} or
                type(binding["bytes"]) is not int or not 0 < binding["bytes"] <= 8 * MIB or
                not digest(binding["sha256"]) or binding["sha256"] != request["sources"].get("api-evidence/" + name)):
            raise BenchmarkError("profile_api_evidence")
    node, measurement = value["node"], value["measurement"]
    if (not isinstance(node, dict) or set(node) != {"browser", "options", "start", "captureSeconds", "records",
            "samples", "total_spool_bytes", "spool", "sections", "node", "remotion", "components", "encoderDirectory",
            "bundleCacheEnabled", "platform"} or not isinstance(measurement, dict) or
            set(measurement) != {"returncode", "wall_seconds", "max_rss_kib", "rss_scope"}):
        raise BenchmarkError("profile_node_protocol")
    browser = node["browser"]
    if (not isinstance(browser, dict) or set(browser) != {"remotion", "version", "path", "binarySha256"} or
            browser["remotion"] != "4.0.424" or browser["version"] != "144.0.7559.20" or
            not isinstance(browser["path"], str) or not browser["path"].startswith("/app/remotion/node_modules/.remotion/") or
            ".." in Path(browser["path"]).parts or not digest(browser["binarySha256"]) or
            node["options"] != expected_options() or node["start"] != {
                "frameCount": 180, "resolvedConcurrency": 2, "parallelEncoding": False} or
            node["start"]["parallelEncoding"] is not False or node["bundleCacheEnabled"] is not False or
            node["sections"] != SECTIONS or not isinstance(node["node"], str) or
            not re.fullmatch(r"v24\.\d+\.\d+", node["node"]) or node["remotion"] != "4.0.424" or
            node["components"] != COMPONENTS or node["encoderDirectory"] != expected_options()["binariesDirectory"] or
            not isinstance(node["platform"], dict) or set(node["platform"]) != {"os", "arch", "glibc"} or
            node["platform"]["os"] != "linux" or node["platform"]["arch"] != "x64" or
            not isinstance(node["platform"]["glibc"], str) or not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", node["platform"]["glibc"]) or
            type(measurement["returncode"]) is not int or measurement["returncode"] != 0 or measurement["rss_scope"] != RSS_SCOPE or
            not B.positive(measurement["wall_seconds"]) or not B.positive(node["captureSeconds"]) or
            measurement["wall_seconds"] < node["captureSeconds"] or type(measurement["max_rss_kib"]) is not int or
            not 0 < measurement["max_rss_kib"] <= LIMITS["memory_bytes"] // 1024):
        raise BenchmarkError("profile_identity_or_measurement")
    validate_records(node["records"], node["captureSeconds"], node["total_spool_bytes"])
    spool = node["spool"]
    if (not isinstance(spool, dict) or set(spool) != {"file_count", "physical_bytes", "tmpfs_bytes", "watch_interval_ms", "minimum_free_bytes"} or
            type(spool["file_count"]) is not int or spool["file_count"] != 180 or
            type(spool["physical_bytes"]) is not int or not 0 < spool["physical_bytes"] <= SPOOL_BYTES or
            type(spool["tmpfs_bytes"]) is not int or not 0 < spool["tmpfs_bytes"] <= LIMITS["tmpfs_bytes"] or
            spool["watch_interval_ms"] != LIMITS["watch_interval_ms"] or
            spool["minimum_free_bytes"] != LIMITS["tmpfs_minimum_free_bytes"]):
        raise BenchmarkError("profile_spool_protocol")
    if not isinstance(node["samples"], dict) or set(node["samples"]) != set(map(str, SAMPLES)):
        raise BenchmarkError("profile_samples")
    decoded = {}
    for frame in SAMPLES:
        text, record = node["samples"][str(frame)], node["records"][frame - 120]
        if not isinstance(text, str) or len(text) > 4 * ((LIMITS["frame_bytes"] + 2) // 3):
            raise BenchmarkError("profile_sample_limit")
        try:
            png = base64.b64decode(text, validate=True)
        except (ValueError, binascii.Error) as error:
            raise BenchmarkError("profile_sample_base64") from error
        if len(png) != record["png_bytes"] or B.sha(png) != record["png_sha256"]:
            raise BenchmarkError("profile_sample_binding")
        decoded[str(frame)] = png
    node.pop("samples")
    value["pngs"] = decoded
    return value


def container_command(image, handoff, cidfile):
    command = B.container_command(image, handoff, cidfile)
    if command[-1] != "/benchmark-handoff/helpers/render_benchmark_worker.py":
        raise BenchmarkError("base_worker_entry_changed")
    return [*command[:-1], "/benchmark-handoff/helpers/render_profile_worker.py"]


def save_failure(folder, request, error, stage):
    cause = error if hasattr(error, "diagnostics") else error.__context__
    code = str(error) if isinstance(error, BenchmarkError) else "profile_io_or_protocol_failed"
    value = {"protocol": PROTOCOL, "diagnostic_status": "failed", "stage": stage,
             "error": code if re.fullmatch(r"[a-z0-9_]+", code) else "profile_failed",
             "request_sha256": B.sha(B.json_bytes(request)), "sources_sha256": B.sha(B.json_bytes(request["sources"])),
             "process": getattr(cause, "diagnostics", {"returncode": None})}
    try:
        worker = B.strict_json(getattr(cause, "failure_stdout", b"null"))
        if (isinstance(worker, dict) and worker.get("protocol") == PROTOCOL and
                worker.get("diagnostic_status") == "failed" and worker.get("request_sha256") == value["request_sha256"] and
                worker.get("sources_sha256") == value["sources_sha256"]):
            value["worker_failure"] = worker
    except BenchmarkError:
        pass
    raw = B.json_bytes(value)
    if len(raw) > 65536:
        raise BenchmarkError("profile_failure_limit")
    B.guard(folder.parent, time.monotonic() + LIMITS["cleanup_seconds"], reserve=len(raw))
    fd = os.open(folder / "failure.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(raw)


def run_worker(image, handoff, folder, request, deadline):
    raw = B.json_bytes(request)
    (handoff / "request.json").write_bytes(raw)
    (handoff / "request.json").chmod(0o640)
    cidfile, result = folder / "worker.cid", None
    started = time.monotonic()
    try:
        try:
            result = B.local(container_command(image, handoff, cidfile), deadline,
                             timeout=LIMITS["worker_seconds"], stdout_limit=ENVELOPE_BYTES)
            response = parse_response(result["stdout"], raw, request)
            response["host_container_transport_seconds"] = time.monotonic() - started
            return response
        finally:
            B.cleanup_owned(cidfile)
    except Exception as error:
        if result is not None and not hasattr(error, "diagnostics") and not hasattr(error.__context__, "diagnostics"):
            error.diagnostics = process_diagnostics({**result, "stdout": b""})
            error.diagnostics["stdout_omitted"] = "successful_response_not_duplicated"
        raise


def validate_png(path, deadline):
    raw = B.local(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height",
                   "-of", "json", str(path)], deadline)["stdout"]
    if B.strict_json(raw).get("streams") != [{"codec_name": "png", "width": 2560, "height": 1440}]:
        raise BenchmarkError("profile_png_geometry")
    result = B.local(B.ffmpeg("-i", path, "-map", "0:v:0", "-progress", "pipe:1", "-f", "null", "-"), deadline)
    if b"progress=end" not in result["stdout"] or not re.search(rb"(?m)^frame=1\r?$", result["stdout"]):
        raise BenchmarkError("profile_png_decode")
    return {"full_decode": True, "width": 2560, "height": 1440, "probe_sha256": B.sha(raw)}


def top_ten(records):
    return sorted(records, key=lambda item: (-item["successful_attempt_wall_ms"], item["source_frame"]))[:10]


def section(frame):
    return next(item["id"] for item in SECTIONS if item["start_frame"] <= frame < item["end_frame"])


def summarize(runs):
    if len(runs) != 4 or [item["phase"] for item in runs] != ["warmup", "measured", "measured", "measured"]:
        raise BenchmarkError("profile_run_order")
    tops = [top_ten(item["worker"]["node"]["records"]) for item in runs[1:]]
    frames = sorted({record["source_frame"] for records in tops for record in records})
    per_frame = []
    for frame in range(120, 300):
        values = [item["worker"]["node"]["records"][frame - 120]["successful_attempt_wall_ms"] for item in runs[1:]]
        per_frame.append({"source_frame": frame, "output_index": frame - 120, "section_id": section(frame),
                          "successful_attempt_wall_ms": {"values": values, "median": statistics.median(values),
                                                        "minimum": min(values), "maximum": max(values)}})
    return {"per_frame": per_frame,
            "section_top_ten_memberships": [{**entry, "measured_top_ten_counts": [sum(
                section(record["source_frame"]) == entry["id"] for record in records) for records in tops]}
                for entry in SECTIONS],
            "measured_top_ten": [[{**record, "section_id": section(record["source_frame"])} for record in records]
                                 for records in tops],
            "repeat_membership": [{"source_frame": frame, "output_index": frame - 120, "section_id": section(frame),
                "occurrences": sum(any(record["source_frame"] == frame for record in records) for records in tops),
                "out_of": 3} for frame in frames]}


def validate_artifacts(output, runs):
    for item in runs:
        folder = output / f"run-{item['index']:02d}"
        if B.read_file(folder / "receipt.json", 4 * MIB) != B.json_bytes(item):
            raise BenchmarkError("profile_receipt_changed")
        for frame in SAMPLES:
            record = item["worker"]["node"]["records"][frame - 120]
            raw = B.read_file(folder / f"source-{frame}.png")
            if len(raw) != record["png_bytes"] or B.sha(raw) != record["png_sha256"]:
                raise BenchmarkError("profile_saved_png_changed")


def run_profile(output, sources, worker, validator, capacity, deadline):
    runs = []
    request = {"protocol": PROTOCOL, "sources": sources}
    for index in range(4):
        capacity(65536)
        folder = output / f"run-{index:02d}"
        folder.mkdir()
        try:
            response = worker(folder, request)
            capacity()
            B.deadline_check(deadline)
            if runs:
                first = runs[0]["worker"]
                if any(response[key] != first[key] for key in ("sources", "isolation", "api_evidence")) or any(
                        response["node"][key] != first["node"][key] for key in ("browser", "node", "remotion", "components",
                            "encoderDirectory", "platform", "options", "sections")):
                    raise BenchmarkError("profile_identity_drift")
            pngs = response.pop("pngs")
            validation = {}
            for frame in SAMPLES:
                raw = pngs[str(frame)]
                record = response["node"]["records"][frame - 120]
                if len(raw) != record["png_bytes"] or B.sha(raw) != record["png_sha256"]:
                    raise BenchmarkError("profile_sample_binding")
                capacity(len(raw))
                path = folder / f"source-{frame}.png"
                path.write_bytes(raw)
                validation[str(frame)] = validator(path, deadline)
                capacity()
            del pngs
            item = {"index": index, "phase": "warmup" if index == 0 else "measured", "worker": response,
                    "validation": validation}
            receipt = B.json_bytes(item)
            capacity(len(receipt))
            (folder / "receipt.json").write_bytes(receipt)
            runs.append(item)
            validate_artifacts(output, runs)
            capacity()
        except Exception as error:
            save_failure(folder, request, error, "capture_or_host_validation")
            raise
    return {"runs": runs, "summary": summarize(runs)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Existing immutable local sha256 image ID")
    args = parser.parse_args()
    if os.getuid() == 0 or not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        parser.error("Rootless existing immutable local image required")
    deadline = time.monotonic() + LIMITS["shared_seconds"]
    if shutil.disk_usage("/tmp/opencode").free < LIMITS["initial_free_bytes"]:
        parser.error("Initial 7 GiB free required; no automatic cleanup")
    output = Path(tempfile.mkdtemp(prefix="render-profile-", dir="/tmp/opencode"))
    output.chmod(0o700)
    handoff = output / "handoff"
    handoff.mkdir()
    paths = source_paths()
    sources = B.source_hashes(paths)
    if sources["baseline_script.json"] != B.BASELINE_SHA256:
        raise BenchmarkError("baseline_fixture_changed")
    B.freeze(paths, handoff, sources)
    (handoff / "request.json").write_bytes(b"{}")
    entries = [handoff, *handoff.rglob("*")]
    B.local(["podman", "--remote=false", "unshare", "chgrp", "1000", *map(str, entries)], deadline, timeout=10)
    for path in entries:
        path.chmod(0o750 if path.is_dir() else 0o640)

    def capacity(reserve=0):
        B.guard(output, deadline, reserve=reserve)
        verify_sources(handoff, sources)
        if B.source_hashes(source_paths()) != sources:
            raise BenchmarkError("original_sources_changed")

    result = run_profile(output, sources, lambda folder, request: run_worker(
        args.image, handoff, folder, request, deadline), validate_png, capacity, deadline)
    tools = {name: {"version": B.local([name, "-version"], deadline)["stdout"].decode().splitlines()[0],
                    "binary_sha256": B.sha(B.read_file(Path(shutil.which(name)), 128 * MIB))}
             for name in ("ffmpeg", "ffprobe")}
    report = {"protocol": PROTOCOL, "diagnostic_status": "pass", "overall_status": "unknown", "image": args.image,
              "sources": sources, "sources_sha256": B.sha(B.json_bytes(sources)), "limits": LIMITS,
              "rounding_tolerance_ms": ROUNDING_TOLERANCE_MS, "callback_scope": SCOPE, "sections": SECTIONS,
              "sample_source_frames": SAMPLES, "decoded_frames_per_run": 6, "host_tools": tools,
              "rss_scope": RSS_SCOPE, "checks": B.CHECKS, "upload_eligible": False, "production_recommendation": None,
              "publication_scope": "pre_rename_validated_snapshot_not_post_return_attestation",
              "scope": "offline_synthetic_capture_only_fresh_workers_os_page_cache_not_flushed", **result}

    def final_capacity(reserve=0):
        capacity(reserve)
        validate_artifacts(output, result["runs"])
        for name, binding in tools.items():
            if B.sha(B.read_file(Path(shutil.which(name)), 128 * MIB)) != binding["binary_sha256"]:
                raise BenchmarkError("profile_decoder_changed")

    published = B.publish_report(output, report, final_capacity, deadline)
    print(json.dumps({"report": str(published), "diagnostic_status": "pass", "upload_eligible": False}))


if __name__ == "__main__":
    main()
