#!/usr/bin/env python3
"""Explicit G1a offline benchmark; existing immutable local image only.

Never builds/pulls/installs, visits services, executes fixture commands, changes
production defaults, or recommends a production configuration.
"""
import argparse
import base64
import binascii
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import tempfile
import time
import uuid

from render_benchmark_worker import (BenchmarkError, MIB, RSS_SCOPE, bounded_run,
                                     validate_isolation, verify_sources, PROTOCOL, ENCODER_DIR,
                                     LIBRARIES, validate_encoder_node, process_diagnostics,
                                     COLOR_FILTER, COLOR_TAGS, VUI_BSF, validate_color_probe)

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ("P2", "P3", "J2", "J3")
ORDER = (*VARIANTS, *VARIANTS, *reversed(VARIANTS))
SAMPLE_FRAMES = (0, 30, 60, 100, 130, 160)
CROPS = {"header": (128, 64, 2304, 256), "body": (128, 320, 2304, 1088)}
LIMITS = {"workers": 12, "warmups": 4, "measured": 8, "worker_seconds": 120,
          "shared_seconds": 1800, "cleanup_seconds": 10, "source_files": 512,
          "source_bytes": 64 * MIB, "log_stream_bytes": 65536, "mp4_bytes": 64 * MIB,
          "envelope_bytes": 96 * MIB, "initial_free_bytes": 7 * 1024**3,
          "minimum_free_bytes": 5 * 1024**3, "output_bytes": 1024**3,
          "cpus": 3, "memory_bytes": 4 * 1024**3, "pids": 512, "tmpfs_bytes": 1024**3}
CHECKS = {name: "not_run" for name in ("n8n_latency", "ocr", "human_phone_review", "production_qualification")}
BASELINE_SHA256 = "feffdcd2d22956c71eebbb451dfc967cbe449e4cbd2f2db5424ac1e4073f134c"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def deadline_check(deadline):
    if time.monotonic() >= deadline:
        raise BenchmarkError("benchmark_deadline")


def read_file(path, limit=8 * MIB):
    path = Path(path)
    if (any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file() or
            path.stat().st_nlink != 1 or path.stat().st_size > limit):
        raise BenchmarkError("unsafe_or_oversized_file")
    with path.open("rb") as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise BenchmarkError("file_growth_limit")
    return raw


def json_bytes(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def strict_json(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise BenchmarkError("duplicate_json_key")
            value[key] = item
        return value

    def nonfinite(_):
        raise BenchmarkError("nonfinite_json")
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite)
    except (ValueError, TypeError, RecursionError) as error:
        raise BenchmarkError("invalid_json") from error


def source_paths(root=ROOT):
    remotion = root / "video-factory/remotion"
    if (remotion / "src").is_symlink():
        raise BenchmarkError("source_symlink")
    paths = {"remotion/" + str(p.relative_to(remotion)): p for p in (remotion / "src").rglob("*")
             if not p.is_dir() or p.is_symlink()}
    for name in ("package.json", "package-lock.json", "tsconfig.json", "remotion.config.ts", "render-thumbnail.cjs"):
        paths["remotion/" + name] = remotion / name
    for name in ("run_render_benchmark.py", "render_benchmark.cjs", "render_benchmark_worker.py"):
        paths["helpers/" + name] = root / "tests" / name
    paths["baseline_script.json"] = root / "tests/fixtures/video_factory/baseline_script.json"
    return paths


def source_hashes(paths):
    if not 1 <= len(paths) <= LIMITS["source_files"]:
        raise BenchmarkError("source_count")
    result, total = {}, 0
    for name, path in sorted(paths.items()):
        raw = read_file(path)
        total += len(raw)
        if total > LIMITS["source_bytes"]:
            raise BenchmarkError("source_bytes")
        result[name] = sha(raw)
    return result


def freeze(paths, handoff, expected):
    for name, path in paths.items():
        raw = read_file(path)
        if sha(raw) != expected[name]:
            raise BenchmarkError("source_changed")
        target = handoff / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    verify_sources(handoff, expected)


def guard(output, deadline, *, initial=False, reserve=0):
    deadline_check(deadline)
    free = shutil.disk_usage(output).free
    if free < LIMITS["initial_free_bytes" if initial else "minimum_free_bytes"] + reserve:
        raise BenchmarkError("free_space_floor")
    total = 0
    for path in output.rglob("*"):
        if path.is_symlink():
            raise BenchmarkError("output_symlink")
        if path.is_file():
            total += path.stat().st_size
            if total + reserve > LIMITS["output_bytes"]:
                raise BenchmarkError("output_budget")
    if reserve > LIMITS["output_bytes"]:
        raise BenchmarkError("output_budget")
    deadline_check(deadline)


def local(command, deadline, *, timeout=120, stdout_limit=65536):
    deadline_check(deadline)
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp"),
           "LANG": "C.UTF-8", "OMP_NUM_THREADS": "1",
           "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")}
    result = bounded_run(command, min(timeout, deadline - time.monotonic()),
                         stdout_limit=stdout_limit, env=env)
    if result["returncode"]:
        error = BenchmarkError("local_tool_failed")
        error.diagnostics = process_diagnostics(result)
        # Retain a small worker error envelope only, never a successful media envelope.
        if len(result["stdout"]) <= 32768:
            error.failure_stdout = result["stdout"]
        raise error
    return result


def container_command(image, handoff, cidfile):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise BenchmarkError("immutable_image_required")
    return ["podman", "--remote=false", "run", "--pull=never", "--network=none", "--http-proxy=false",
            "--read-only", "--read-only-tmpfs=false", "--userns=host", "--user=1000:1000",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--memory=4g", "--memory-swap=4g",
            "--cpus=3", "--pids-limit=512", "--timeout=120", "--stop-timeout=2",
            "--ulimit=fsize=67108864:67108864", "--cidfile", str(cidfile),
            "--name", "offline-render-benchmark-" + uuid.uuid4().hex,
            "--tmpfs", "/tmp:rw,nosuid,nodev,size=1g,mode=1777", "--env", "HOME=/tmp/benchmark-home",
            "--env", "PYTHONDONTWRITEBYTECODE=1", "--volume", f"{handoff}:/benchmark-handoff:ro",
            "--volume", f"{handoff / 'remotion/src'}:/app/remotion/src:ro",
            "--volume", f"{handoff / 'remotion/tsconfig.json'}:/app/remotion/tsconfig.json:ro",
            "--volume", f"{handoff / 'remotion/remotion.config.ts'}:/app/remotion/remotion.config.ts:ro",
            "--workdir=/app/remotion", "--entrypoint=python3", image,
            "/benchmark-handoff/helpers/render_benchmark_worker.py"]


def cleanup_owned(cidfile):
    # A fresh exclusive run directory owns this engine-generated CID, not a name
    # lookup or a container listing. Never remove foreign containers/artifacts.
    if cidfile.exists():
        cid = read_file(cidfile, 128).decode().strip()
        if not re.fullmatch(r"[0-9a-f]{64}", cid):
            raise BenchmarkError("invalid_owned_cid")
        local(["podman", "--remote=false", "rm", "--force", "--ignore", cid],
              time.monotonic() + LIMITS["cleanup_seconds"], timeout=LIMITS["cleanup_seconds"])


def run_worker(image, handoff, folder, request, deadline):
    cidfile = folder / "worker.cid"
    request_raw = json_bytes(request)
    (handoff / "request.json").write_bytes(request_raw)
    (handoff / "request.json").chmod(0o640)
    started = time.monotonic()
    result = None
    try:
        try:
            result = local(container_command(image, handoff, cidfile), deadline,
                           timeout=LIMITS["worker_seconds"], stdout_limit=LIMITS["envelope_bytes"])
            response = parse_response(result["stdout"], request_raw, request)
            response["host_container_transport_seconds"] = time.monotonic() - started
            return response
        finally:
            cleanup_owned(cidfile)
    except Exception as error:
        if result is not None and not hasattr(error, "diagnostics") and not hasattr(error.__context__, "diagnostics"):
            # A successful transport can still fail protocol/cleanup validation.
            # Keep its exit status/stderr, not another copy of base64 media.
            error.diagnostics = process_diagnostics({**result, "stdout": b""})
            error.diagnostics["stdout_omitted"] = "successful_response_not_duplicated"
        save_worker_failure(folder, request_raw, request, error)
        raise


def save_worker_failure(folder, request_raw, request, error, *, stage="worker_or_cleanup"):
    cause = error if hasattr(error, "diagnostics") else error.__context__
    code = str(error) if isinstance(error, BenchmarkError) else "worker_protocol_or_io_failed"
    value = {"protocol": PROTOCOL, "diagnostic_status": "failed", "stage": stage,
             "error": code if re.fullmatch(r"[a-z0-9_]+", code) else "benchmark_failed",
             "request_sha256": sha(request_raw), "sources_sha256": sha(json_bytes(request["sources"])),
             "process": getattr(cause, "diagnostics", {"returncode": None})}
    try:
        worker = strict_json(getattr(cause, "failure_stdout", b"null"))
        if (isinstance(worker, dict) and worker.get("protocol") == PROTOCOL and
                worker.get("diagnostic_status") == "failed" and
                worker.get("request_sha256") == value["request_sha256"] and
                worker.get("sources_sha256") == value["sources_sha256"]):
            value["worker_failure"] = worker
    except BenchmarkError:
        pass
    encoded = json_bytes(value)
    if len(encoded) > 65536:
        raise BenchmarkError("failure_diagnostics_limit")
    # Failure-only cleanup allowance, not benchmark success/deadline admission.
    guard(folder.parent, time.monotonic() + LIMITS["cleanup_seconds"], reserve=len(encoded))
    fd = os.open(folder / "failure.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(encoded)


def expected_options(variant):
    if variant not in VARIANTS:
        raise BenchmarkError("variant")
    return {"codec": "h264", "crf": 18, "x264Preset": "medium", "pixelFormat": "yuv420p", "colorSpace": "bt709",
            "frameRange": [120, 299], "scale": 4 / 3, "muted": True, "timeoutInMilliseconds": 60000,
            "binariesDirectory": ENCODER_DIR,
            "imageFormat": "png" if variant[0] == "P" else "jpeg", "concurrency": int(variant[1]),
            **({"jpegQuality": 92} if variant[0] == "J" else {})}


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def parse_response(raw, request_raw, request):
    if len(raw) > LIMITS["envelope_bytes"]:
        raise BenchmarkError("envelope_limit")
    response = strict_json(raw)
    fields = {"protocol", "request_sha256", "sources", "isolation", "node", "measurement", "tools", "bundled_encoder", "color_probe",
              "media_sha256", "media_bytes", "mp4_base64"}
    if (not isinstance(response, dict) or set(response) != fields or response["protocol"] != PROTOCOL or
            response["request_sha256"] != sha(request_raw) or response["sources"] != request["sources"]):
        raise BenchmarkError("worker_protocol")
    validate_isolation(response["isolation"])
    node, measurement = response["node"], response["measurement"]
    if (not isinstance(node, dict) or set(node) != {"browser", "options", "start", "renderMediaSeconds", "node", "remotion",
            "components", "encoderDirectory", "platform", "bundleCacheEnabled", "encoderArgs"} or not isinstance(measurement, dict) or
            set(measurement) != {"returncode", "wall_seconds", "max_rss_kib", "rss_scope"}):
        raise BenchmarkError("worker_protocol")
    validate_encoder_node(node)
    validate_encoder_response(response["bundled_encoder"])
    validate_color_probe(response["color_probe"], response["bundled_encoder"])
    validate_encoder_args(node["encoderArgs"], request["variant"])
    browser = node["browser"]
    if (node.get("bundleCacheEnabled") is not False or node["options"] != expected_options(request["variant"]) or node["start"] != {
            "frameCount": 180, "resolvedConcurrency": int(request["variant"][1])} or
            not positive(node["renderMediaSeconds"]) or not re.fullmatch(r"v24\.\d+\.\d+", node["node"]) or
            node["remotion"] != "4.0.424" or browser["remotion"] != "4.0.424" or
            browser["version"] != "144.0.7559.20" or
            not re.fullmatch(r"[a-f0-9]{64}", browser["binarySha256"]) or
            not browser["path"].startswith("/app/remotion/node_modules/.remotion/") or
            ".." in Path(browser["path"]).parts or
            measurement["returncode"] != 0 or measurement["rss_scope"] != RSS_SCOPE or
            not positive(measurement["wall_seconds"]) or type(measurement["max_rss_kib"]) is not int or
            not 0 < measurement["max_rss_kib"] <= LIMITS["memory_bytes"] // 1024 or
            measurement["wall_seconds"] < node["renderMediaSeconds"]):
        raise BenchmarkError("worker_measurement_or_options")
    if (type(response["media_bytes"]) is not int or not 0 < response["media_bytes"] <= LIMITS["mp4_bytes"] or
            not isinstance(response["mp4_base64"], str) or
            len(response["mp4_base64"]) > 4 * ((LIMITS["mp4_bytes"] + 2) // 3)):
        raise BenchmarkError("media_size")
    try:
        media = base64.b64decode(response.pop("mp4_base64"), validate=True)
    except (ValueError, binascii.Error) as error:
        raise BenchmarkError("media_base64") from error
    if len(media) != response["media_bytes"] or sha(media) != response["media_sha256"]:
        raise BenchmarkError("media_binding")
    response["media"] = media
    return response


def validate_encoder_args(calls, variant):
    if (not isinstance(calls, list) or not 1 <= len(calls) <= 2 or
            [call.get("type") for call in calls] not in (["stitcher"], ["pre-stitcher", "stitcher"])):
        raise BenchmarkError("encoder_hook_sequence")
    for index, call in enumerate(calls):
        args = call.get("args")
        if (set(call) != {"type", "args"} or not isinstance(args, list) or not args or len(args) > 256 or
                any(type(value) not in (str, int, float) or type(value) is float and not math.isfinite(value) for value in args) or
                len(json_bytes(args)) > 16384):
            raise BenchmarkError("encoder_args_protocol")

        def option(flag, expected):
            positions = [i for i, value in enumerate(args) if value == flag]
            if len(positions) != 1 or positions[0] + 1 >= len(args) or str(args[positions[0] + 1]) != expected:
                raise BenchmarkError("encoder_actual_option")

        copy = len(calls) == 2 and index == 1
        option("-c:v", "copy" if copy else "libx264")
        for flag, value in (("-colorspace:v", "bt709"), ("-color_primaries:v", "bt709"),
                            ("-color_trc:v", "bt709"), ("-color_range", "tv")):
            option(flag, value)
        filters = [value for value in args if isinstance(value, str) and re.match(r"^-(vf|filter|lavfi)", value)]
        bsfs = [value for value in args if isinstance(value, str) and re.match(r"^-(bsf|[av]bsf)", value)]
        if copy:
            if filters or bsfs or any(value in args for value in ("-crf", "-preset", "-pix_fmt")):
                raise BenchmarkError("filtered_copy_stitcher")
        else:
            if filters != ["-vf"]:
                raise BenchmarkError("encoder_actual_filter")
            if bsfs != ["-bsf:v"] or args[-3:-1] != ["-bsf:v", VUI_BSF]:
                raise BenchmarkError("encoder_actual_vui_bsf")
            option("-bsf:v", VUI_BSF)
            for flag, value in (("-vf", COLOR_FILTER), ("-pix_fmt", "yuv420p"), ("-preset", "medium"),
                                ("-crf", "18"), ("-r", "30"), ("-s", "2560x1440")):
                option(flag, value)
            option("-f", "image2pipe" if call["type"] == "pre-stitcher" else "image2")
            if call["type"] == "pre-stitcher":
                option("-vcodec", "png" if variant.startswith("P") else "mjpeg")


def validate_encoder_response(value):
    if (not isinstance(value, dict) or set(value) != {"directory", "binaries", "libraries"} or
            value["directory"] != ENCODER_DIR or set(value["binaries"]) != {"ffmpeg", "ffprobe", "remotion"} or
            set(value["libraries"]) != set(LIBRARIES)):
        raise BenchmarkError("bundled_encoder_protocol")
    for name, binding in (*value["binaries"].items(), *value["libraries"].items()):
        fields = {"bytes", "sha256"} | ({"version", "version_output_sha256"} if name in ("ffmpeg", "ffprobe") else set())
        if (set(binding) != fields or type(binding["bytes"]) is not int or not 0 < binding["bytes"] <= 128 * MIB or
                not re.fullmatch(r"[0-9a-f]{64}", binding["sha256"])):
            raise BenchmarkError("bundled_encoder_binding")
        if name in ("ffmpeg", "ffprobe") and (not isinstance(binding["version"], str) or
                not binding["version"].startswith(name + " version ") or len(binding["version"]) > 1024 or
                not re.fullmatch(r"[0-9a-f]{64}", binding["version_output_sha256"])):
            raise BenchmarkError("bundled_encoder_version")
    if sum(binding["bytes"] for binding in (*value["binaries"].values(), *value["libraries"].values())) > 512 * MIB:
        raise BenchmarkError("bundled_encoder_total")


def ffmpeg(*args):
    return ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1", *map(str, args)]


def validate_probe(probe):
    streams, frames = probe.get("streams", []), probe.get("frames", [])
    if len(streams) != 1:
        raise BenchmarkError("media_streams")
    video = streams[0]
    if any(video.get(key) != value for key, value in {
            "codec_name": "h264", "codec_type": "video", "width": 2560, "height": 1440,
            **COLOR_TAGS, "r_frame_rate": "30/1", "avg_frame_rate": "30/1", "nb_read_frames": "180"}.items()):
        raise BenchmarkError("media_geometry_or_count")
    timestamps = [float(item["best_effort_timestamp_time"]) for item in frames]
    if len(frames) != 180 or any(not math.isfinite(value) or abs(value - index / 30) > .000002
                                 for index, value in enumerate(timestamps)):
        raise BenchmarkError("media_pts")


def validate_media(media, folder, deadline):
    probe = local(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_frames",
        "-show_entries", "stream=codec_name,codec_type,width,height,pix_fmt,color_range,color_space,color_primaries,color_transfer,r_frame_rate,avg_frame_rate,nb_read_frames:frame=best_effort_timestamp_time",
        "-of", "json", str(media)], deadline)["stdout"]
    validate_probe(strict_json(probe))
    decode = local(ffmpeg("-i", media, "-map", "0:v:0", "-progress", "pipe:1", "-f", "null", "-"), deadline)
    if b"progress=end" not in decode["stdout"] or not re.search(rb"(?m)^frame=180\r?$", decode["stdout"]):
        raise BenchmarkError("incomplete_decode")
    select = "+".join(f"eq(n\\,{frame})" for frame in SAMPLE_FRAMES)
    # Six bounded 1440p PNGs; reserve a conservative uncompressed envelope.
    guard(folder.parent, deadline, reserve=72 * MIB)
    local(ffmpeg("-i", media, "-vf", f"select='{select}'", "-fps_mode", "passthrough", "-start_number", "0",
                 "-threads", "1", folder / "sample-%02d.png"), deadline)
    samples = {}
    for index, frame in enumerate(SAMPLE_FRAMES):
        png = folder / f"sample-{index:02d}.png"
        samples[str(frame)] = {"frame_sha256": sha(read_file(png))}
        for name, (x, y, width, height) in CROPS.items():
            crop = folder / f"sample-{index:02d}-{name}.png"
            guard(folder.parent, deadline, reserve=8 * MIB)
            local(ffmpeg("-i", png, "-vf", f"crop={width}:{height}:{x}:{y}", "-threads", "1", crop), deadline)
            samples[str(frame)][name + "_sha256"] = sha(read_file(crop))
            guard(folder.parent, deadline)
    return {"full_decode": True, "frames": 180, "every_pts": True, "width": 2560, "height": 1440,
            "fps": 30, "codec": "h264", "color_tags": COLOR_TAGS, "pixel_format": "yuv420p", "video_only": True,
            "samples": samples, "probe_sha256": sha(probe)}


def parse_ssim(raw):
    lines = raw.decode("ascii").splitlines()
    values = []
    for index, line in enumerate(lines, 1):
        match = re.fullmatch(r"n:(\d+) .*?All:([0-9.]+) \([^\n]+\)", line)
        if not match or int(match[1]) != index:
            raise BenchmarkError("ssim_protocol")
        value = float(match[2])
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise BenchmarkError("ssim_value")
        values.append(value)
    if len(values) != 180:
        raise BenchmarkError("ssim_count")
    return {"frames": 180, "per_frame": values, "minimum": min(values), "mean": statistics.mean(values)}


def error_statistics(raw, expected_size):
    if len(raw) != expected_size:
        raise BenchmarkError("difference_geometry")
    return {"rgb_components": len(raw), "max_absolute_error": max(raw),
            "mean_absolute_error": sum(raw) / len(raw),
            "root_mean_square_error": math.sqrt(sum(value * value for value in raw) / len(raw)),
            "nonzero_components": sum(value != 0 for value in raw)}


def compare_media(reference, candidate, folder, deadline):
    folder.mkdir()
    guard(folder.parent, deadline, reserve=65536)
    stats = folder / "ssim.log"
    local(ffmpeg("-i", reference / "output.mp4", "-i", candidate / "output.mp4", "-filter_complex_threads", "1",
                 "-lavfi", f"ssim=stats_file={stats}", "-an", "-f", "null", "-"), deadline)
    ssim_raw = read_file(stats, 65536)
    result = {"ssim": parse_ssim(ssim_raw), "ssim_log_sha256": sha(ssim_raw), "crops": {}}
    for index, frame in enumerate(SAMPLE_FRAMES):
        for name, (_, _, width, height) in CROPS.items():
            basename = f"sample-{index:02d}-{name}"
            a, b = reference / (basename + ".png"), candidate / (basename + ".png")
            side, diff = folder / (basename + "-side.png"), folder / (basename + "-absdiff.png")
            guard(folder.parent, deadline, reserve=24 * MIB)
            local(ffmpeg("-i", a, "-i", b, "-filter_complex_threads", "1", "-lavfi", "hstack=inputs=2",
                         "-threads", "1", side), deadline)
            raw = local(ffmpeg("-i", a, "-i", b, "-filter_complex_threads", "1", "-filter_complex",
                "[0:v]format=gbrp[a];[1:v]format=gbrp[b];[a][b]blend=all_mode=difference,split[d][r]",
                "-map", "[d]", "-threads", "1", diff, "-map", "[r]", "-pix_fmt", "rgb24", "-threads", "1",
                "-f", "rawvideo", "pipe:1"), deadline, stdout_limit=8 * MIB)["stdout"]
            result["crops"][f"{frame}:{name}"] = {**error_statistics(raw, width * height * 3),
                "side_by_side_sha256": sha(read_file(side, 16 * MIB)), "absdiff_sha256": sha(read_file(diff))}
            guard(folder.parent, deadline)
    return result


def validate_artifacts(folder, item):
    if sha(read_file(folder / "output.mp4", LIMITS["mp4_bytes"])) != item["worker"]["media_sha256"]:
        raise BenchmarkError("comparison_media_changed")
    for index, frame in enumerate(SAMPLE_FRAMES):
        sample = item["validation"]["samples"][str(frame)]
        for suffix, key in (("", "frame_sha256"), *(("-" + name, name + "_sha256") for name in CROPS)):
            if sha(read_file(folder / f"sample-{index:02d}{suffix}.png")) != sample[key]:
                raise BenchmarkError("comparison_sample_changed")


def validate_comparison_artifacts(folder, report):
    stats = read_file(folder / "ssim.log", 65536)
    if sha(stats) != report["ssim_log_sha256"] or parse_ssim(stats) != report["ssim"]:
        raise BenchmarkError("comparison_ssim_changed")
    if set(report["crops"]) != {f"{frame}:{name}" for frame in SAMPLE_FRAMES for name in CROPS}:
        raise BenchmarkError("comparison_coverage")
    for index, frame in enumerate(SAMPLE_FRAMES):
        for name in CROPS:
            value = report["crops"][f"{frame}:{name}"]
            for suffix, key in (("side", "side_by_side_sha256"), ("absdiff", "absdiff_sha256")):
                if sha(read_file(folder / f"sample-{index:02d}-{name}-{suffix}.png", 16 * MIB)) != value[key]:
                    raise BenchmarkError("comparison_difference_changed")


def summarize(runs):
    summaries = {}
    for variant in VARIANTS:
        measured = [item for item in runs if item["variant"] == variant and item["phase"] == "measured"]
        if len(measured) != 2:
            raise BenchmarkError("incomplete_matrix")
        summaries[variant] = {}
        for key in ("node_child_wall_seconds", "node_child_max_rss_kib", "render_media_seconds", "host_container_transport_seconds"):
            values = [item[key] for item in measured]
            if not all(positive(value) for value in values):
                raise BenchmarkError("invalid_measurement")
            summaries[variant][key] = {"values": values, "median": statistics.median(values),
                                       "minimum": min(values), "maximum": max(values)}
    return summaries


def run_matrix(output, sources, worker, validator, comparator, capacity, deadline,
               artifact_check=validate_artifacts, comparison_check=validate_comparison_artifacts):
    """Injection seams are Python-only tests, never CLI/env worker replacements."""
    runs, references = [], {}
    for index, variant in enumerate(ORDER):
        capacity(65536)  # Keep room for a private failure receipt before launching.
        deadline_check(deadline)
        folder = output / f"run-{index:02d}-{variant}"
        folder.mkdir()
        request = {"protocol": PROTOCOL, "variant": variant, "sources": sources}
        response = worker(folder, request)
        if runs and any(response[key] != runs[0]["worker"][key] for key in ("tools", "isolation", "bundled_encoder")):
            raise BenchmarkError("worker_identity_drift")
        if runs and any(response["node"][key] != runs[0]["worker"]["node"][key]
                        for key in ("browser", "node", "remotion", "components", "encoderDirectory", "platform")):
            raise BenchmarkError("renderer_identity_drift")
        capacity()
        deadline_check(deadline)
        media = response.pop("media")
        if not 0 < len(media) <= LIMITS["mp4_bytes"] or sha(media) != response["media_sha256"]:
            raise BenchmarkError("matrix_media_binding")
        capacity(len(media))
        (folder / "output.mp4").write_bytes(media)
        del media
        capacity()
        try:
            validated = validator(folder / "output.mp4", folder, deadline)
        except Exception as error:
            save_worker_failure(folder, json_bytes(request), request, error, stage="host_validation")
            raise
        phase = "warmup" if index < 4 else "measured"
        repeat = None if index < 4 else (index - 4) // 4
        item = {"index": index, "variant": variant, "phase": phase, "repeat": repeat,
                "node_child_wall_seconds": response["measurement"]["wall_seconds"],
                "node_child_max_rss_kib": response["measurement"]["max_rss_kib"],
                "rss_scope": RSS_SCOPE, "render_media_seconds": response["node"]["renderMediaSeconds"],
                "host_container_transport_seconds": response["host_container_transport_seconds"],
                "worker": response, "validation": validated}
        receipt = json_bytes(item)
        capacity(len(receipt))
        (folder / "receipt.json").write_bytes(receipt)
        runs.append(item)
        if variant == "P2" and phase == "measured":
            references[repeat] = folder
        capacity()
    # Reverse repeat's P2 is last: compare only after every measured output exists.
    comparisons = []
    def verify_all():
        for entry in runs:
            artifact_check(output / f"run-{entry['index']:02d}-{entry['variant']}", entry)
        capacity()

    for item in runs[4:]:
        candidate = output / f"run-{item['index']:02d}-{item['variant']}"
        verify_all()
        try:
            comparison = comparator(references[item["repeat"]], candidate,
                output / f"comparison-{item['index']:02d}", deadline)
        except Exception as error:
            request = {"protocol": PROTOCOL, "variant": item["variant"], "sources": sources}
            save_worker_failure(candidate, json_bytes(request), request, error, stage="host_comparison")
            raise
        comparisons.append({"index": item["index"], "reference_repeat": item["repeat"], **comparison})
        verify_all()
    try:
        baseline_variance = comparator(references[0], references[1], output / "baseline-variance", deadline)
    except Exception as error:
        request = {"protocol": PROTOCOL, "variant": "P2", "sources": sources}
        save_worker_failure(references[1], json_bytes(request), request, error, stage="baseline_comparison")
        raise
    for comparison in comparisons:
        comparison_check(output / f"comparison-{comparison['index']:02d}", comparison)
    comparison_check(output / "baseline-variance", baseline_variance)
    verify_all()
    deadline_check(deadline)
    return {"runs": runs, "summaries": summarize(runs), "comparisons": comparisons,
            "png2_repeat_variance": baseline_variance}


def publish_report(output, report, capacity, deadline):
    """Validate a provisional snapshot, then rename as the last commit step.

    No checks after rename: a slow/uncertain syscall return is an acknowledgement
    boundary, not grounds to reject an already-published success file. This is
    cooperating-writer snapshot publication, not hostile-filesystem CAS/durability.
    """
    encoded = json_bytes(report)
    if len(encoded) > 4 * MIB:
        raise BenchmarkError("report_limit")
    provisional, published = output / "report.provisional.json", output / "report.json"
    if published.exists() or published.is_symlink():
        raise BenchmarkError("report_already_published")
    capacity(len(encoded))
    with provisional.open("xb") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
        identity = os.fstat(handle.fileno())
    # Retain the provisional file on every failure. Revalidate sources/capacity
    # after writing, then exact bytes/inode and deadline immediately pre-rename.
    capacity()
    current = provisional.lstat()
    if ((current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns) !=
            (identity.st_dev, identity.st_ino, identity.st_size, identity.st_mtime_ns) or
            read_file(provisional, 4 * MIB) != encoded):
        raise BenchmarkError("provisional_report_changed")
    if published.exists() or published.is_symlink():
        raise BenchmarkError("report_already_published")
    deadline_check(deadline)
    os.replace(provisional, published)
    return published


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Existing local immutable sha256 image ID")
    args = parser.parse_args()
    if os.getuid() == 0 or not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        parser.error("Rootless existing immutable local image required")
    deadline = time.monotonic() + LIMITS["shared_seconds"]
    if shutil.disk_usage("/tmp/opencode").free < LIMITS["initial_free_bytes"]:
        parser.error("Initial 7 GiB free required; no automatic cleanup")
    output = Path(tempfile.mkdtemp(prefix="render-benchmark-", dir="/tmp/opencode"))
    handoff = output / "handoff"
    handoff.mkdir()
    paths = source_paths()
    sources = source_hashes(paths)
    if sources["baseline_script.json"] != BASELINE_SHA256:
        raise BenchmarkError("baseline_fixture_changed")
    freeze(paths, handoff, sources)
    (handoff / "request.json").write_bytes(b"{}")
    entries = [handoff, *handoff.rglob("*")]
    local(["podman", "--remote=false", "unshare", "chgrp", "1000", *map(str, entries)], deadline, timeout=10)
    for path in entries:
        path.chmod(0o750 if path.is_dir() else 0o640)

    def capacity(reserve=0):
        guard(output, deadline, reserve=reserve)
        verify_sources(handoff, sources)
        if source_hashes(source_paths()) != sources:
            raise BenchmarkError("original_sources_changed")

    def worker(folder, request):
        return run_worker(args.image, handoff, folder, request, deadline)

    result = run_matrix(output, sources, worker, validate_media, compare_media, capacity, deadline)
    versions = {name: local([name, "-version"], deadline)["stdout"].decode().splitlines()[0]
                for name in ("ffmpeg", "ffprobe")}
    binaries = {name: sha(read_file(Path(shutil.which(name)), 128 * MIB)) for name in ("ffmpeg", "ffprobe")}
    report = {"protocol": PROTOCOL, "diagnostic_status": "pass", "overall_status": "unknown",
        "image": args.image, "sources": sources, "sources_sha256": sha(json_bytes(sources)),
        "limits": LIMITS, "order": ORDER, "sample_frames": SAMPLE_FRAMES, "crops": CROPS,
        "composition": "AgentSkillsVideo", "browser_gl": "swiftshader",
        "color_recipe": {"colorSpace": "bt709", "filter": COLOR_FILTER, "vui_bsf": VUI_BSF, "tags": COLOR_TAGS},
        "rss_scope": RSS_SCOPE, "host_tools": versions, "host_tool_binary_sha256": binaries,
        "checks": CHECKS, "upload_eligible": False, "production_recommendation": None,
        "publication_scope": "pre_rename_validated_snapshot_not_post_return_attestation",
        "scope": "offline synthetic visual-only cold-worker diagnostic; OS page cache not flushed",
        **result}
    published = publish_report(output, report, capacity, deadline)
    print(json.dumps({"report": str(published), "diagnostic_status": "pass", "upload_eligible": False}))


if __name__ == "__main__":
    main()
