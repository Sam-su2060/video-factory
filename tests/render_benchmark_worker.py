#!/usr/bin/env python3
"""G1a container supervisor. wait4 measures Node BEFORE any host media validation.

ru_maxrss is Linux's largest accounted individual process/terminated-and-waited
descendant highwater, NOT simultaneous tree RSS or a cgroup memory peak.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import zlib

MIB = 1024**2
RSS_SCOPE = "linux_wait4_node_child_largest_accounted_individual_not_aggregate_tree"
PROTOCOL = "render-benchmark-v3"
ENCODER_DIR = "/app/remotion/node_modules/@remotion/compositor-linux-x64-gnu"
DIAGNOSTIC_DECODER = "/usr/bin/ffmpeg"
COMPONENTS = {name: "4.0.424" for name in ("remotion", "renderer", "bundler", "compositor")}
LIBRARIES = ("libavcodec.so", "libavdevice.so", "libavfilter.so", "libavformat.so", "libavutil.so",
             "libswresample.so", "libswscale.so")
COLOR_FILTER = "scale=in_range=full:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p"
VUI_BSF = "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:video_full_range_flag=0"
COLOR_TAGS = {"pix_fmt": "yuv420p", "color_range": "tv", "color_space": "bt709",
              "color_primaries": "bt709", "color_transfer": "bt709"}
JPEG_TAGS = {"pix_fmt": "yuvj420p", "color_range": "pc", "color_space": "bt470bg"}
PATCHES = {"black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0), "green": (0, 255, 0),
           "blue": (0, 0, 255), "cyan": (0, 255, 255), "magenta": (255, 0, 255), "yellow": (255, 255, 0)}


class BenchmarkError(ValueError):
    pass


def process_diagnostics(result):
    value = {"returncode": result.get("returncode")}
    for stream in ("stdout", "stderr"):
        raw = result.get(stream, b"")
        value[stream + "_prefix"] = raw[:2048].decode("utf-8", errors="replace")
        value[stream + "_truncated"] = len(raw) > 2048
    return value


def bounded_run(command, timeout, *, stdout_limit=65536, stderr_limit=65536, env=None):
    """Drain capped pipes; reap exactly this child via wait4, never RUSAGE_CHILDREN.

    No shell. Deadlines kill only the process group we created. Even a successful
    exit with a pipe-holding descendant must complete inside the same deadline.
    """
    if timeout <= 0:
        raise BenchmarkError("process_deadline")
    started = time.monotonic()
    deadline = started + timeout
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    limits = {"stdout": stdout_limit, "stderr": stderr_limit}
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True, env=env)
    selector = selectors.DefaultSelector()
    status = usage = failure = None
    try:
        selector.register(process.stdout, selectors.EVENT_READ, "stdout")
        selector.register(process.stderr, selectors.EVENT_READ, "stderr")
        while selector.get_map() or status is None:
            if time.monotonic() >= deadline:
                raise BenchmarkError("process_deadline")
            for key, _ in selector.select(min(.05, max(0, deadline - time.monotonic()))):
                chunk = os.read(key.fileobj.fileno(), min(65536, limits[key.data] + 1))
                if not chunk:
                    selector.unregister(key.fileobj)
                else:
                    buffers[key.data].extend(chunk)
                    if len(buffers[key.data]) > limits[key.data]:
                        raise BenchmarkError("process_output_limit")
            if status is None:
                pid, value, info = os.wait4(process.pid, os.WNOHANG)
                if pid:
                    status, usage = value, info
                    process.returncode = os.waitstatus_to_exitcode(status)
        return {"returncode": process.returncode, "stdout": bytes(buffers["stdout"]),
                "stderr": bytes(buffers["stderr"]), "wall_seconds": time.monotonic() - started,
                "max_rss_kib": usage.ru_maxrss, "rss_scope": RSS_SCOPE}
    except BenchmarkError as error:
        failure = error
        raise
    finally:
        selector.close()
        # The group may still contain descendants after the leader was reaped.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        if status is None:
            _, status, _ = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(status)
        if failure is not None:
            failure.diagnostics = process_diagnostics({"returncode": process.returncode, **buffers})
        process.stdout.close()
        process.stderr.close()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def isolation():
    def text(path):
        return Path(path).read_text().strip()

    root_mounts = [line.split() for line in text("/proc/self/mountinfo").splitlines()]
    status = dict(line.split(":", 1) for line in text("/proc/self/status").splitlines() if ":" in line)
    observed = {"uid": os.getuid(), "gid": os.getgid(),
                "cpu_max": text("/sys/fs/cgroup/cpu.max"),
                "memory_max": text("/sys/fs/cgroup/memory.max"),
                "swap_max": text("/sys/fs/cgroup/memory.swap.max"),
                "pids_max": text("/sys/fs/cgroup/pids.max"),
                "root_readonly": any(row[4] == "/" and "ro" in row[5].split(",") for row in root_mounts),
                "cap_eff": status["CapEff"].strip(), "no_new_privs": status["NoNewPrivs"].strip(),
                "interfaces": sorted(p.name for p in Path("/sys/class/net").iterdir()),
                "uid_map": text("/proc/self/uid_map")}
    validate_isolation(observed)
    return observed


def validate_isolation(value):
    cpu = value["cpu_max"].split()
    mapping = [list(map(int, line.split())) for line in value["uid_map"].splitlines()]
    if (value["uid"] != 1000 or value["gid"] != 1000 or len(cpu) != 2 or
            cpu[0] == "max" or int(cpu[0]) != 3 * int(cpu[1]) or
            value["memory_max"] != str(4 * 1024**3) or value["swap_max"] != "0" or
            value["pids_max"] != "512" or value["root_readonly"] is not True or
            int(value["cap_eff"], 16) != 0 or value["no_new_privs"] != "1" or
            value["interfaces"] != ["lo"] or not mapping or
            any(host == 0 and count > 0 for _, host, count in mapping)):
        raise BenchmarkError("worker_isolation")


def verify_sources(handoff, expected):
    if not isinstance(expected, dict) or not 1 <= len(expected) <= 512:
        raise BenchmarkError("source_count")
    total = 0
    for name, binding in expected.items():
        path = handoff / name
        if (not isinstance(name, str) or Path(name).is_absolute() or ".." in Path(name).parts or
                any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file()):
            raise BenchmarkError("source_path")
        size = path.stat().st_size
        total += size
        if size > 8 * MIB or total > 64 * MIB:
            raise BenchmarkError("source_bytes")
        raw = path.read_bytes()
        if len(raw) != size or sha(raw) != binding:
            raise BenchmarkError("source_changed")


def validate_encoder_node(node):
    if (node.get("encoderDirectory") != ENCODER_DIR or node.get("components") != COMPONENTS or
            node.get("platform", {}).get("os") != "linux" or node["platform"].get("arch") != "x64" or
            not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", node["platform"].get("glibc", "")) or
            node.get("options", {}).get("binariesDirectory") != ENCODER_DIR):
        raise BenchmarkError("bundled_encoder_identity")


def installed_binding(path, deadline):
    if (any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file() or
            not 0 < path.stat().st_size <= 128 * MIB):
        raise BenchmarkError("bundled_encoder_file")
    size, digest = 0, hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            if time.monotonic() >= deadline:
                raise BenchmarkError("encoder_provenance_deadline")
            chunk = handle.read(65536)
            if not chunk:
                break
            size += len(chunk)
            if size > 128 * MIB:
                raise BenchmarkError("bundled_encoder_file")
            digest.update(chunk)
    if time.monotonic() >= deadline:
        raise BenchmarkError("encoder_provenance_deadline")
    return {"bytes": size, "sha256": digest.hexdigest()}


def encoder_provenance(node):
    """Known pinned package files only; caller has already reaped Node via wait4."""
    validate_encoder_node(node)
    deadline = time.monotonic() + 5
    directory = Path(ENCODER_DIR)
    binaries, libraries, total = {}, {}, 0
    for name in ("ffmpeg", "ffprobe", "remotion", *LIBRARIES):
        total += (directory / name).stat().st_size
        if total > 512 * MIB:
            raise BenchmarkError("bundled_encoder_total")
        binding = installed_binding(directory / name, deadline)
        if name in LIBRARIES:
            libraries[name] = binding
        else:
            binaries[name] = binding
    if sum(value["bytes"] for value in (*binaries.values(), *libraries.values())) > 512 * MIB:
        raise BenchmarkError("bundled_encoder_total")
    for name in ("ffmpeg", "ffprobe"):
        result = bounded_run([str(directory / name), "-version"], min(2, deadline - time.monotonic()),
                             env={"PATH": os.environ["PATH"], "LANG": "C.UTF-8", "OMP_NUM_THREADS": "1"})
        if result["returncode"]:
            error = BenchmarkError("bundled_encoder_version")
            error.diagnostics = process_diagnostics(result)
            raise error
        binaries[name].update(version=result["stdout"].decode().splitlines()[0],
                              version_output_sha256=sha(result["stdout"]))
    return {"directory": ENCODER_DIR, "binaries": binaries, "libraries": libraries}


def limited_709(rgb):
    """Independent normalized R'G'B' -> studio-range 8-bit BT.709 equations."""
    red, green, blue = (value / 255 for value in rgb)
    luma = .2126 * red + .7152 * green + .0722 * blue
    return [16 + 219 * luma, 128 + 224 * (blue - luma) / (2 * (1 - .0722)),
            128 + 224 * (red - luma) / (2 * (1 - .2126))]


def color_patch_png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    pixels = list(PATCHES.values())
    scanlines = b"".join(b"\0" + b"".join(bytes(pixels[(y // 32) * 4 + x // 32]) for x in range(128)) for y in range(64))
    # One stored DEFLATE block: identical source bytes across host/image zlib
    # versions, rather than relying on compressor bit reproducibility.
    stored = (b"\x78\x01\x01" + struct.pack("<HH", len(scanlines), 0xffff ^ len(scanlines)) + scanlines +
              struct.pack(">I", zlib.adler32(scanlines)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 128, 64, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", stored) + chunk(b"IEND", b""))


def color_patch_values(raw, *, enforce=True):
    if len(raw) != 128 * 64 * 3 // 2:
        raise BenchmarkError("color_probe_decode_size")
    samples = {}
    for index, (name, rgb) in enumerate(PATCHES.items()):
        expected, values = limited_709(rgb), []
        for channel in range(3):
            factor, offset = (1, 0) if channel == 0 else (2, 128 * 64 + (channel - 1) * 64 * 32)
            width = 128 // factor
            xs = range(((index % 4) * 32 + 8) // factor, ((index % 4) * 32 + 24) // factor)
            ys = range(((index // 4) * 32 + 8) // factor, ((index // 4) * 32 + 24) // factor)
            values.append([raw[offset + y * width + x] for y in ys for x in xs])
        minimum, maximum = [min(v) for v in values], [max(v) for v in values]
        errors = [max(abs(lo - ref), abs(hi - ref)) for lo, hi, ref in zip(minimum, maximum, expected)]
        samples[name] = {"expected_yuv": expected, "minimum": minimum, "maximum": maximum,
                         "mean": [sum(v) / len(v) for v in values], "max_abs_error": errors}
    if enforce and any(error > 3 for sample in samples.values() for error in sample["max_abs_error"]):
        raise BenchmarkError("color_probe_pixel_mismatch")
    return samples


def color_probe_commands(directory):
    """Fixed fixture commands, never commands or binary paths supplied by metadata."""
    folder, encoder = Path(directory), Path(ENCODER_DIR)
    base = [str(encoder / "ffmpeg"), "-nostdin", "-v", "error", "-xerror", "-threads", "1"]
    decode_base = [DIAGNOSTIC_DECODER, "-nostdin", "-v", "error", "-xerror", "-threads", "1"]
    commands = {name + "_version": [str(encoder / name), "-version"] for name in ("ffmpeg", "ffprobe")}
    commands["decoder_version"] = [DIAGNOSTIC_DECODER, "-version"]
    commands["source_jpeg"] = [*base, "-i", str(folder / "patches.png"), "-frames:v", "1", "-vf",
        "scale=in_range=full:out_range=full:out_color_matrix=bt601,format=yuvj420p", "-c:v", "mjpeg",
        "-q:v", "2", "-colorspace:v", "bt470bg", "-color_range", "pc", "-threads", "1", str(folder / "patches.jpg")]
    commands["source_probe"] = [str(encoder / "ffprobe"), "-v", "error", "-show_entries",
        "stream=pix_fmt,color_range,color_space", "-of", "json", str(folder / "patches.jpg")]
    for variant, suffix in (("png", "png"), ("jpeg", "jpg")):
        output = str(folder / (variant + ".mp4"))
        final = str(folder / (variant + "-final.mp4"))
        commands["encode_" + variant] = [*base, "-framerate", "30", "-i", str(folder / ("patches." + suffix)),
            "-frames:v", "1", "-an", "-c:v", "libx264", "-vf", COLOR_FILTER,
            "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium", "-colorspace:v", "bt709",
            "-color_primaries:v", "bt709", "-color_trc:v", "bt709", "-color_range", "tv", "-threads", "1",
            "-bsf:v", VUI_BSF, output]
        commands["copy_" + variant] = [*base, "-i", output, "-an", "-c:v", "copy", "-colorspace:v", "bt709",
            "-color_primaries:v", "bt709", "-color_trc:v", "bt709", "-color_range", "tv",
            "-movflags", "faststart", "-map_metadata", "-1", "-y", final]
        commands["probe_direct_" + variant] = [str(encoder / "ffprobe"), "-v", "error", "-count_frames", "-show_entries",
            "stream=codec_name,width,height,pix_fmt,color_range,color_space,color_primaries,color_transfer,nb_read_frames,r_frame_rate,avg_frame_rate",
            "-of", "json", output]
        commands["probe_" + variant] = [*commands["probe_direct_" + variant][:-1], final]
        commands["decode_" + variant] = [*decode_base, "-i", final, "-map", "0:v:0", "-frames:v", "1",
            "-pix_fmt", "yuv420p", "-threads", "1", "-f", "rawvideo", "pipe:1"]
    return commands


def validate_native_color_stream(streams):
    """Admission before diagnostic decode: no conversion can repair native tags."""
    expected = {**COLOR_TAGS, "codec_name": "h264", "width": 128, "height": 64, "nb_read_frames": "1",
                "r_frame_rate": "30/1", "avg_frame_rate": "30/1"}
    if (not isinstance(streams, list) or len(streams) != 1 or not isinstance(streams[0], dict) or
            any(streams[0].get(key) != value for key, value in expected.items())):
        raise BenchmarkError("color_probe_encoded_tags")


def validate_color_probe(value, bundled_encoder=None):
    fields = {"protocol", "status", "scope", "filter", "vui_bsf", "tags", "tolerance", "size", "patch_size", "interior",
              "directory", "commands", "tools", "decoder", "jpeg_source_tags", "variants"}
    if (not isinstance(value, dict) or set(value) != fields or value["protocol"] != PROTOCOL or
            value["status"] != "pass" or value["scope"] != "synthetic_conversion_not_icc_or_readability" or
            value["filter"] != COLOR_FILTER or value["vui_bsf"] != VUI_BSF or value["tags"] != COLOR_TAGS or value["tolerance"] != 3 or
            value["size"] != [128, 64] or value["patch_size"] != 32 or value["interior"] != [8, 24] or
            not isinstance(value["directory"], str) or not value["directory"].startswith("/tmp/") or
            ".." in Path(value["directory"]).parts or len(value["directory"]) > 512 or
            value["commands"] != color_probe_commands(value["directory"]) or value["jpeg_source_tags"] != JPEG_TAGS or
            set(value["variants"]) != {"png", "jpeg"} or set(value["tools"]) != {"ffmpeg", "ffprobe"}):
        raise BenchmarkError("color_probe_protocol")
    decoder = value["decoder"]
    if (not isinstance(decoder, dict) or set(decoder) != {"path", "bytes", "sha256", "version", "version_output_sha256"} or
            decoder["path"] != DIAGNOSTIC_DECODER or type(decoder["bytes"]) is not int or not 0 < decoder["bytes"] <= 128 * MIB or
            not isinstance(decoder["version"], str) or not decoder["version"].startswith("ffmpeg version ") or
            any(not re.fullmatch(r"[a-f0-9]{64}", decoder[key]) for key in ("sha256", "version_output_sha256"))):
        raise BenchmarkError("color_probe_decoder_binding")
    for name, tool in value["tools"].items():
        if (set(tool) != {"bytes", "sha256", "version", "version_output_sha256"} or
                type(tool["bytes"]) is not int or not 0 < tool["bytes"] <= 128 * MIB or
                not isinstance(tool["version"], str) or not tool["version"].startswith(name + " version ") or
                any(not re.fullmatch(r"[a-f0-9]{64}", tool[key]) for key in ("sha256", "version_output_sha256")) or
                bundled_encoder is not None and tool != bundled_encoder["binaries"][name]):
            raise BenchmarkError("color_probe_encoder_binding")
    for variant, result in value["variants"].items():
        validate_native_color_stream(result.get("direct_native_stream"))
        validate_native_color_stream(result.get("native_stream"))
        if result.get("tags") != COLOR_TAGS:
            raise BenchmarkError("color_probe_encoded_tags")
        if (set(result) != {"source_sha256", "encoded_sha256", "direct_probe_sha256", "direct_native_stream",
                "final_sha256", "decoded_yuv_sha256", "probe_sha256", "tags", "native_stream", "samples"} or
                set(result["samples"]) != set(PATCHES) or
                any(not re.fullmatch(r"[a-f0-9]{64}", result[key]) for key in
                    ("source_sha256", "encoded_sha256", "direct_probe_sha256", "final_sha256", "decoded_yuv_sha256", "probe_sha256")) or
                variant == "png" and result["source_sha256"] != sha(color_patch_png())):
            raise BenchmarkError("color_probe_variant")
        for name, sample in result["samples"].items():
            expected = limited_709(PATCHES[name])
            if (set(sample) != {"expected_yuv", "minimum", "maximum", "mean", "max_abs_error"} or
                    sample["expected_yuv"] != expected or any(len(sample[key]) != 3 for key in sample)):
                raise BenchmarkError("color_probe_sample")
            for channel, reference in enumerate(expected):
                lo, hi, mean, error = (sample[key][channel] for key in ("minimum", "maximum", "mean", "max_abs_error"))
                if (type(lo) is not int or type(hi) is not int or not 0 <= lo <= mean <= hi <= 255 or
                        error != max(abs(lo - reference), abs(hi - reference)) or not 0 <= error <= 3):
                    raise BenchmarkError("color_probe_pixel_mismatch")


def color_conversion_probe(output_dir=None, *, timeout=10):
    """Tiny PNG/RGB and JPEG/full601 -> limited709 proof, AFTER Node wait4.

    Parent may call this standalone inside its pinned image, before any matrix.
    Bundled source generation/encoding/probing; fixed independent diagnostic
    decoder, never a fallback or normalization of the benchmark's media.
    Files remain on failure. Tests explicitly substitute the host tool directory.
    """
    if not 0 < timeout <= 10:
        raise BenchmarkError("color_probe_timeout")
    deadline = time.monotonic() + timeout
    if output_dir is None:
        folder = Path(tempfile.mkdtemp(prefix="render-benchmark-color-", dir="/tmp"))
    else:
        folder = Path(output_dir)
        if any(path.is_symlink() for path in (folder, *folder.parents)):
            raise BenchmarkError("color_probe_path")
        folder.mkdir(mode=0o700)
    commands, tools = color_probe_commands(folder), {}
    value = {"protocol": PROTOCOL, "status": "pass", "scope": "synthetic_conversion_not_icc_or_readability",
        "filter": COLOR_FILTER, "vui_bsf": VUI_BSF, "tags": COLOR_TAGS, "tolerance": 3, "size": [128, 64], "patch_size": 32,
        "interior": [8, 24], "directory": str(folder), "commands": commands, "tools": tools, "decoder": {},
        "jpeg_source_tags": {}, "variants": {}}
    stage = "preflight"

    def guard_probe():
        if time.monotonic() >= deadline:
            raise BenchmarkError("color_probe_deadline")
        sizes = [path.stat().st_size for path in folder.iterdir() if path.is_file()]
        if any(size > MIB for size in sizes) or sum(sizes) + MIB > 8 * MIB or shutil.disk_usage(folder).free < 16 * MIB:
            raise BenchmarkError("color_probe_storage")

    def run(name):
        nonlocal stage
        stage = name
        guard_probe()
        result = bounded_run(commands[name], min(2, deadline - time.monotonic()),
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8", "OMP_NUM_THREADS": "1"})
        if result["returncode"]:
            error = BenchmarkError("color_probe_tool_failed")
            error.diagnostics = process_diagnostics(result)
            raise error
        guard_probe()
        return result["stdout"]

    try:
        guard_probe()
        (folder / "patches.png").write_bytes(color_patch_png())
        for name in ("ffmpeg", "ffprobe"):
            binding = installed_binding(Path(ENCODER_DIR) / name, deadline)
            version = run(name + "_version")
            tools[name] = {**binding, "version": version.decode().splitlines()[0], "version_output_sha256": sha(version)}
        stage = "decoder_binding"
        decoder_binding = installed_binding(Path(DIAGNOSTIC_DECODER), deadline)
        version = run("decoder_version")
        value["decoder"] = {"path": DIAGNOSTIC_DECODER, **decoder_binding,
                            "version": version.decode().splitlines()[0], "version_output_sha256": sha(version)}
        run("source_jpeg")
        source = json.loads(run("source_probe"))["streams"]
        if len(source) != 1 or source[0] != JPEG_TAGS:
            raise BenchmarkError("color_probe_jpeg_source")
        value["jpeg_source_tags"] = source[0]
        for variant, suffix in (("png", "png"), ("jpeg", "jpg")):
            run("encode_" + variant)
            direct_probe_raw = run("probe_direct_" + variant)
            direct_streams = json.loads(direct_probe_raw)["streams"]
            result = {"source_sha256": sha((folder / ("patches." + suffix)).read_bytes()),
                "encoded_sha256": sha((folder / (variant + ".mp4")).read_bytes()),
                "direct_probe_sha256": sha(direct_probe_raw), "direct_native_stream": direct_streams}
            value["variants"][variant] = result
            stage = "native_direct_" + variant
            validate_native_color_stream(direct_streams)
            run("copy_" + variant)  # Same native copy flags as Remotion; no BSF or pixel filtering.
            probe_raw = run("probe_" + variant)
            streams = json.loads(probe_raw)["streams"]
            result.update(final_sha256=sha((folder / (variant + "-final.mp4")).read_bytes()),
                          probe_sha256=sha(probe_raw), native_stream=streams)
            stage = "native_" + variant
            validate_native_color_stream(streams)  # All native tags/geometry/count/rates BEFORE decode.
            result["tags"] = {key: streams[0][key] for key in COLOR_TAGS}
            decoded = run("decode_" + variant)  # Already yuv420p/tv/709; no color/range/matrix filter.
            result.update(decoded_yuv_sha256=sha(decoded), samples=color_patch_values(decoded, enforce=False))
        stage = "validation"
        validate_color_probe(value)
    except (BenchmarkError, OSError, ValueError, KeyError, IndexError) as original:
        error = original if isinstance(original, BenchmarkError) else BenchmarkError("color_probe_io_or_protocol_failed")
        value.update(status="failed", failure=str(error), failed_stage=stage)
        encoded = json.dumps(value, allow_nan=False).encode()
        if len(encoded) > 32768:
            raise BenchmarkError("color_probe_report_limit") from error
        error.color_probe = value
        try:
            guard_probe()
            (folder / "probe.failed.json").write_bytes(encoded)
        except (BenchmarkError, OSError):
            pass  # Envelope still retains failure; never bypass storage/deadline admission.
        if error is original:
            raise
        raise error from original
    guard_probe()
    return value


def node_failure(request_raw, request, error, diagnostics, *, color_probe=None):
    # Only bounded process output from the credential-free child, never its env.
    value = {"protocol": PROTOCOL, "diagnostic_status": "failed", "error": error,
             "request_sha256": sha(request_raw),
             "sources_sha256": sha(json.dumps(request["sources"], sort_keys=True, separators=(",", ":")).encode()),
              "process": diagnostics}
    if color_probe is not None:
        value["color_probe"] = color_probe
    encoded = json.dumps(value, allow_nan=False).encode()
    if len(encoded) > 32768:
        raise BenchmarkError("worker_failure_envelope_limit")
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


def main():
    handoff = Path("/benchmark-handoff")
    request_raw = (handoff / "request.json").read_bytes()
    if len(request_raw) > MIB:
        raise BenchmarkError("request_limit")
    request = json.loads(request_raw)
    if request.get("protocol") != PROTOCOL:
        raise BenchmarkError("worker_protocol")
    observed = isolation()
    verify_sources(handoff, request["sources"])
    os.makedirs("/tmp/benchmark-home", exist_ok=True)
    try:
        result = bounded_run(["node", str(handoff / "helpers/render_benchmark.cjs")], 115,
            # Remotion 4.0.424 uses nproc, which honors OpenMP thread variables.
            # Do not constrain its detected CPU count; cgroups cap actual CPUs.
            env={"PATH": os.environ["PATH"], "HOME": "/tmp/benchmark-home", "LANG": "C.UTF-8"})
    except BenchmarkError as error:
        node_failure(request_raw, request, "node_worker_limit", getattr(error, "diagnostics", {}))
        raise
    # Node's wall/RSS are now final. Tool-version probes below cannot inflate them.
    if result["returncode"]:
        node_failure(request_raw, request, "node_worker_failed", process_diagnostics(result))
        raise BenchmarkError("node_worker_failed")
    try:
        node = json.loads(result["stdout"])
    except (ValueError, TypeError) as error:
        node_failure(request_raw, request, "node_protocol_failed", process_diagnostics(result))
        raise BenchmarkError("node_protocol_failed") from error
    result.pop("stdout")
    result.pop("stderr")
    try:
        bundled_encoder = encoder_provenance(node)
        color_probe = color_conversion_probe()
    except BenchmarkError as error:
        node_failure(request_raw, request, "encoder_or_color_probe_failed", getattr(error, "diagnostics", {}),
                     color_probe=getattr(error, "color_probe", None))
        raise
    output = Path("/tmp/benchmark.mp4")
    if not 0 < output.stat().st_size <= 64 * MIB:
        raise BenchmarkError("media_size")
    raw = output.read_bytes()
    verify_sources(handoff, request["sources"])
    tools = {}
    for name in ("ffmpeg", "ffprobe"):
        probe = bounded_run([name, "-version"], 2)
        if probe["returncode"]:
            raise BenchmarkError("tool_version")
        tools[name] = {"version": probe["stdout"].decode().splitlines()[0],
                       "version_output_sha256": sha(probe["stdout"]),
                       "binary_sha256": sha(Path(shutil.which(name)).read_bytes())}
    response = {"protocol": PROTOCOL, "request_sha256": sha(request_raw), "bundled_encoder": bundled_encoder,
                 "color_probe": color_probe,
                "sources": request["sources"], "isolation": observed, "node": node,
                "measurement": result, "tools": tools, "media_sha256": sha(raw),
                "media_bytes": len(raw), "mp4_base64": base64.b64encode(raw).decode("ascii")}
    encoded = json.dumps(response, allow_nan=False).encode()
    if len(encoded) > 96 * MIB:
        raise BenchmarkError("envelope_limit")
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Never forward uncontrolled renderer logs, paths or environment data.
        os.write(2, b"offline_render_benchmark_refused\n")
        raise SystemExit(1)
