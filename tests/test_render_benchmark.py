"""G1a injected contracts only. Never starts Podman, Chromium or the render matrix."""
import base64
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_render_benchmark as b
import render_benchmark_worker as w


def isolated():
    return {"uid": 1000, "gid": 1000, "cpu_max": "300000 100000", "memory_max": str(4 * 1024**3),
            "swap_max": "0", "pids_max": "512", "root_readonly": True, "cap_eff": "0000000000000000",
            "no_new_privs": "1", "interfaces": ["lo"], "uid_map": "0 1000 1\n1 100000 65536"}


def packet(variant="P2"):
    request = {"protocol": w.PROTOCOL, "variant": variant, "sources": {"fixture": "a" * 64}}
    request_raw = b.json_bytes(request)
    media = b"synthetic media: not an MP4"
    response = {"protocol": w.PROTOCOL, "request_sha256": b.sha(request_raw),
        "sources": request["sources"], "isolation": isolated(),
        "node": {"browser": {"remotion": "4.0.424", "version": "144.0.7559.20",
            "path": "/app/remotion/node_modules/.remotion/synthetic-chrome", "binarySha256": "b" * 64},
            "options": b.expected_options(variant), "start": {"frameCount": 180, "resolvedConcurrency": int(variant[1])},
            "renderMediaSeconds": 2, "node": "v24.22.2", "remotion": "4.0.424", "bundleCacheEnabled": False,
             "components": w.COMPONENTS, "encoderDirectory": w.ENCODER_DIR,
             "encoderArgs": encoder_args(variant),
            "platform": {"os": "linux", "arch": "x64", "glibc": "2.36"}},
        "bundled_encoder": encoder_packet(),
        "color_probe": color_probe_packet(),
        "measurement": {"returncode": 0, "wall_seconds": 3, "max_rss_kib": 12345, "rss_scope": w.RSS_SCOPE},
        "tools": {name: {"version": "synthetic", "binary_sha256": "c" * 64,
                          "version_output_sha256": "d" * 64} for name in ("ffmpeg", "ffprobe")},
        "media_sha256": b.sha(media), "media_bytes": len(media), "mp4_base64": base64.b64encode(media).decode()}
    return request, request_raw, response


def encoder_packet():
    binaries = {name: {"bytes": 3, "sha256": b.sha(name.encode()),
                      **({"version": name + " version synthetic", "version_output_sha256": "c" * 64}
                         if name != "remotion" else {})} for name in ("ffmpeg", "ffprobe", "remotion")}
    return {"directory": w.ENCODER_DIR, "binaries": binaries,
            "libraries": {name: {"bytes": 3, "sha256": b.sha(name.encode())} for name in w.LIBRARIES}}


def encoder_args(variant="P2"):
    tags = ["-colorspace:v", "bt709", "-color_primaries:v", "bt709", "-color_trc:v", "bt709", "-color_range", "tv"]
    return [{"type": "pre-stitcher", "args": ["-r", "30", "-f", "image2pipe", "-s", "2560x1440", "-vcodec",
            "png" if variant.startswith("P") else "mjpeg", "-i", "-", "-c:v", "libx264", *tags,
            "-vf", w.COLOR_FILTER, "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "18", "-y",
            "-bsf:v", w.VUI_BSF, "/tmp/pre.mp4"]},
            {"type": "stitcher", "args": ["-i", "/tmp/pre.mp4", "-an", "-c:v", "copy", *tags,
            "-movflags", "faststart", "-map_metadata", "-1", "-y", "/tmp/benchmark.mp4"]}]


def ideal_patch_yuv():
    colors = list(w.PATCHES.values())
    raw = bytearray()
    for channel in range(3):
        factor = 1 if channel == 0 else 2
        for y in range(64 // factor):
            for x in range(128 // factor):
                rgb = colors[(y * factor // 32) * 4 + x * factor // 32]
                raw.append(round(w.limited_709(rgb)[channel]))
    return bytes(raw)


def color_probe_packet():
    return {"protocol": w.PROTOCOL, "status": "pass", "scope": "synthetic_conversion_not_icc_or_readability",
        "filter": w.COLOR_FILTER, "vui_bsf": w.VUI_BSF, "tags": w.COLOR_TAGS, "tolerance": 3, "size": [128, 64], "patch_size": 32,
        "interior": [8, 24], "directory": "/tmp/synthetic-color-probe", "commands": w.color_probe_commands("/tmp/synthetic-color-probe"),
        "tools": {key: value for key, value in encoder_packet()["binaries"].items() if key != "remotion"},
        "decoder": {"path": w.DIAGNOSTIC_DECODER, **encoder_packet()["binaries"]["ffmpeg"]},
        "jpeg_source_tags": w.JPEG_TAGS,
        "variants": {variant: {"source_sha256": b.sha(w.color_patch_png()) if variant == "png" else "a" * 64,
            "encoded_sha256": "a" * 64, "decoded_yuv_sha256": b.sha(ideal_patch_yuv()), "probe_sha256": "b" * 64,
            "direct_probe_sha256": "c" * 64, "direct_native_stream": native_color_stream(), "final_sha256": "d" * 64,
            "native_stream": native_color_stream(),
            "tags": w.COLOR_TAGS, "samples": w.color_patch_values(ideal_patch_yuv())} for variant in ("png", "jpeg")}}


def native_color_stream():
    return [{**w.COLOR_TAGS, "codec_name": "h264", "width": 128, "height": 64,
             "nb_read_frames": "1", "r_frame_rate": "30/1", "avg_frame_rate": "30/1"}]


def probe():
    return {"streams": [{"codec_name": "h264", "codec_type": "video", "width": 2560, "height": 1440,
                        **w.COLOR_TAGS, "r_frame_rate": "30/1", "avg_frame_rate": "30/1", "nb_read_frames": "180"}],
            "frames": [{"best_effort_timestamp_time": f"{index / 30:.6f}"} for index in range(180)]}


class BenchmarkContracts(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="benchmark-unit-", dir="/tmp/opencode"))
        self.root = Path(self.temp)

    def test_order_is_four_warmups_then_balanced_eight(self):
        self.assertEqual(b.ORDER, ("P2", "P3", "J2", "J3", "P2", "P3", "J2", "J3", "J3", "J2", "P3", "P2"))
        for variant in b.VARIANTS:
            self.assertEqual([i for i, value in enumerate(b.ORDER[4:]) if value == variant][0] +
                             [i for i, value in enumerate(b.ORDER[4:]) if value == variant][1], 7)

    def test_options_only_format_quality_and_concurrency_vary(self):
        baseline = b.expected_options("P2")
        for variant in b.VARIANTS:
            options = b.expected_options(variant)
            for key in baseline.keys() - {"imageFormat", "concurrency"}:
                self.assertEqual(options[key], baseline[key])
            self.assertEqual(options.get("jpegQuality"), 92 if variant.startswith("J") else None)
        self.assertEqual(baseline["frameRange"][1] - baseline["frameRange"][0] + 1, 180)
        with self.assertRaises(w.BenchmarkError):
            b.expected_options("J4")

    def test_sources_complete_and_fixture_unchanged(self):
        paths = b.source_paths()
        hashes = b.source_hashes(paths)
        self.assertEqual(hashes["baseline_script.json"], b.BASELINE_SHA256)
        self.assertIn("remotion/src/fonts/dm-sans-latin.woff2", hashes)
        self.assertIn("remotion/src/fonts/jetbrains-mono-latin.woff2", hashes)
        self.assertIn("remotion/remotion.config.ts", hashes)
        self.assertIn("helpers/render_benchmark_worker.py", hashes)
        self.assertTrue(all("remotion/" + str(p.relative_to(b.ROOT / "video-factory/remotion")) in hashes
                            for p in (b.ROOT / "video-factory/remotion/src").rglob("*") if p.is_file()))
        b.freeze(paths, self.root, hashes)
        w.verify_sources(self.root, hashes)
        (self.root / "baseline_script.json").write_bytes(b"changed")
        with self.assertRaisesRegex(w.BenchmarkError, "source_changed"):
            w.verify_sources(self.root, hashes)

    def test_freeze_detects_source_change(self):
        path = self.root / "source"
        path.write_bytes(b"old")
        hashes = b.source_hashes({"source": path})
        path.write_bytes(b"new")
        with self.assertRaisesRegex(w.BenchmarkError, "source_changed"):
            b.freeze({"source": path}, self.root / "frozen", hashes)

    def test_source_symlink_hardlink_and_limits(self):
        path = self.root / "source"
        path.write_bytes(b"safe")
        alias = self.root / "alias"
        alias.symlink_to(path)
        with self.assertRaises(w.BenchmarkError):
            b.source_hashes({"alias": alias})
        alias.unlink()
        os.link(path, alias)
        with self.assertRaises(w.BenchmarkError):
            b.read_file(path)
        with self.assertRaisesRegex(w.BenchmarkError, "source_count"):
            b.source_hashes({str(i): path for i in range(513)})
        with patch.object(b, "read_file", return_value=b"x" * 8), patch.dict(b.LIMITS, {"source_bytes": 7}):
            with self.assertRaisesRegex(w.BenchmarkError, "source_bytes"):
                b.source_hashes({"source": path})

    def test_worker_source_path_and_total_caps(self):
        path = self.root / "source"
        path.write_bytes(b"safe")
        with self.assertRaises(w.BenchmarkError):
            w.verify_sources(self.root, {"../source": b.sha(b"safe")})
        with patch.object(w, "MIB", 0):
            with self.assertRaisesRegex(w.BenchmarkError, "source_bytes"):
                w.verify_sources(self.root, {"source": b.sha(b"safe")})

    def test_free_space_initial_and_maintained(self):
        deadline = time.monotonic() + 10
        with patch.object(b.shutil, "disk_usage", return_value=Mock(free=6 * 1024**3)):
            b.guard(self.root, deadline)
            with self.assertRaisesRegex(w.BenchmarkError, "free_space_floor"):
                b.guard(self.root, deadline, initial=True)
        with patch.object(b.shutil, "disk_usage", return_value=Mock(free=4 * 1024**3)):
            with self.assertRaises(w.BenchmarkError):
                b.guard(self.root, deadline)

    def test_output_highwater_and_deadline(self):
        (self.root / "retained").write_bytes(b"12345")
        with patch.dict(b.LIMITS, {"output_bytes": 4}), patch.object(b.shutil, "disk_usage", return_value=Mock(free=8 * 1024**3)):
            with self.assertRaisesRegex(w.BenchmarkError, "output_budget"):
                b.guard(self.root, time.monotonic() + 10)
        self.assertEqual((self.root / "retained").read_bytes(), b"12345")
        with patch.dict(b.LIMITS, {"output_bytes": 8}), patch.object(b.shutil, "disk_usage", return_value=Mock(free=8 * 1024**3)):
            with self.assertRaisesRegex(w.BenchmarkError, "output_budget"):
                b.guard(self.root, time.monotonic() + 10, reserve=4)
        with self.assertRaisesRegex(w.BenchmarkError, "benchmark_deadline"):
            b.guard(self.root, time.monotonic() - 1)

    def test_isolation_refuses_relaxed_limits(self):
        w.validate_isolation(isolated())
        for key, value in {"uid": 0, "gid": 0, "cpu_max": "max 100000", "memory_max": str(5 * 1024**3),
            "swap_max": "1", "pids_max": "max", "root_readonly": False, "cap_eff": "1", "no_new_privs": "0",
            "interfaces": ["lo", "eth0"], "uid_map": "0 0 4294967295"}.items():
            with self.subTest(key=key), self.assertRaises(w.BenchmarkError):
                w.validate_isolation({**isolated(), key: value})

    def test_command_has_no_writable_host_mount_or_network(self):
        cmd = b.container_command("sha256:" + "a" * 64, self.root, self.root / "worker.cid")
        for value in ("--pull=never", "--remote=false", "--http-proxy=false", "--network=none", "--read-only",
                      "--read-only-tmpfs=false", "--userns=host", "--user=1000:1000", "--memory=4g",
                      "--memory-swap=4g", "--cpus=3", "--pids-limit=512", "--timeout=120"):
            self.assertIn(value, cmd)
        volumes = [cmd[i + 1] for i, value in enumerate(cmd) if value == "--volume"]
        self.assertTrue(all(value.endswith(":ro") for value in volumes))
        self.assertFalse(any(value.endswith(":/app/remotion:ro") for value in volumes))
        self.assertFalse(any("socket" in value or "data" in value or ":rw" in value for value in volumes))
        self.assertIn("/tmp:rw,nosuid,nodev,size=1g,mode=1777", cmd)
        with self.assertRaises(w.BenchmarkError):
            b.container_command("latest", self.root, self.root / "cid")

    def test_cleanup_only_engine_generated_owned_cid(self):
        cid = self.root / "worker.cid"
        with patch.object(b, "local") as local:
            b.cleanup_owned(cid)
            local.assert_not_called()
            cid.write_text("a" * 64 + "\n")
            b.cleanup_owned(cid)
            self.assertEqual(local.call_args.args[0], ["podman", "--remote=false", "rm", "--force", "--ignore", "a" * 64])
            cid.write_text("foreign-container")
            with self.assertRaisesRegex(w.BenchmarkError, "invalid_owned_cid"):
                b.cleanup_owned(cid)
            self.assertEqual(local.call_count, 1)

    def test_worker_timeout_still_cleans_only_its_cid(self):
        folder = self.root / "run"
        folder.mkdir()
        with patch.object(b, "local", side_effect=w.BenchmarkError("process_deadline")), patch.object(b, "cleanup_owned") as cleanup:
            with self.assertRaises(w.BenchmarkError):
                b.run_worker("sha256:" + "a" * 64, self.root, folder, {"sources": {}}, time.monotonic() + 10)
            cleanup.assert_called_once_with(folder / "worker.cid")

    def test_protocol_success_all_variants(self):
        for variant in b.VARIANTS:
            request, raw, response = packet(variant)
            parsed = b.parse_response(b.json_bytes(response), raw, request)
            self.assertEqual(b.sha(parsed["media"]), response["media_sha256"])
            self.assertNotIn("mp4_base64", parsed)

    def test_protocol_refuses_corruption(self):
        request, raw, response = packet()
        mutations = [lambda x: x.update(protocol="other"), lambda x: x.update(request_sha256="0" * 64),
            lambda x: x.update(sources={}), lambda x: x.update(media_bytes=0), lambda x: x.update(media_bytes=True),
            lambda x: x.update(mp4_base64="!"), lambda x: x.update(media_sha256="0" * 64),
            lambda x: x.update(extra="untrusted"), lambda x: x["node"]["options"].update(jpegQuality=92),
            lambda x: x["node"]["start"].update(frameCount=179),
            lambda x: x["node"]["start"].update(resolvedConcurrency=3),
            lambda x: x["node"]["browser"].update(version="wrong"),
            lambda x: x["node"].update(node="v22.0.0"),
            lambda x: x["node"].update(encoderDirectory="/arbitrary/encoder"),
            lambda x: x["node"]["platform"].update(glibc=""),
            lambda x: x["node"]["components"].update(compositor="wrong"),
            lambda x: x["bundled_encoder"].update(directory="/usr/bin"),
            lambda x: x["bundled_encoder"]["libraries"].pop("libavcodec.so"),
            lambda x: x["bundled_encoder"]["binaries"]["ffmpeg"].update(sha256="wrong"),
            lambda x: x["measurement"].update(max_rss_kib=0),
            lambda x: x["measurement"].update(rss_scope="aggregate tree"),
            lambda x: x["measurement"].update(wall_seconds=1),
            lambda x: x["node"].update(bundleCacheEnabled=True)]
        for mutation in mutations:
            altered = deepcopy(response)
            mutation(altered)
            with self.subTest(mutation=mutation), self.assertRaises(w.BenchmarkError):
                b.parse_response(b.json_bytes(altered), raw, request)

    def test_protocol_envelope_duplicate_and_nonfinite(self):
        request, raw, response = packet()
        with patch.dict(b.LIMITS, {"envelope_bytes": 1}), self.assertRaises(w.BenchmarkError):
            b.parse_response(b.json_bytes(response), raw, request)
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":Infinity}'):
            with self.assertRaises(w.BenchmarkError):
                b.strict_json(raw)

    def test_probe_every_pts_dimensions_frame_count_and_decode_shape(self):
        b.validate_probe(probe())
        for key, value in {"width": 1920, "nb_read_frames": "179", "avg_frame_rate": "60/1", "pix_fmt": "yuv444p"}.items():
            altered = probe()
            altered["streams"][0][key] = value
            with self.subTest(key=key), self.assertRaises(w.BenchmarkError):
                b.validate_probe(altered)
        for timestamp in ("1.3", "nan", "inf"):
            altered = probe()
            altered["frames"][130]["best_effort_timestamp_time"] = timestamp
            with self.assertRaises(w.BenchmarkError):
                b.validate_probe(altered)
        altered = probe()
        altered["streams"].append({"codec_type": "audio"})
        with self.assertRaises(w.BenchmarkError):
            b.validate_probe(altered)

    def test_incomplete_full_decode_refuses_before_samples(self):
        with patch.object(b, "local", side_effect=[{"stdout": b.json_bytes(probe())}, {"stdout": b"frame=180\nprogress=continue\n"}]) as local:
            with self.assertRaisesRegex(w.BenchmarkError, "incomplete_decode"):
                b.validate_media(self.root / "output.mp4", self.root, time.monotonic() + 10)
            self.assertEqual(local.call_count, 2)

    def test_ssim_requires_all_180_ordered_finite_frames(self):
        raw = "\n".join(f"n:{i} Y:1 U:1 V:1 All:0.9999 (40.0)" for i in range(1, 181)).encode()
        self.assertEqual(b.parse_ssim(raw)["frames"], 180)
        for bad in (raw.split(b"\n", 1)[1], raw.replace(b"n:2 ", b"n:1 "), raw.replace(b"0.9999", b"NaN"),
                    raw.replace(b"0.9999", b"1.0001")):
            with self.assertRaises(w.BenchmarkError):
                b.parse_ssim(bad)

    def test_rgb_difference_statistics_and_corruption(self):
        self.assertEqual(b.error_statistics(bytes([0, 3, 4]), 3), {"rgb_components": 3, "max_absolute_error": 4,
            "mean_absolute_error": 7 / 3, "root_mean_square_error": (25 / 3)**.5, "nonzero_components": 2})
        with self.assertRaises(w.BenchmarkError):
            b.error_statistics(b"short", 12)

    def test_comparison_media_and_sample_bindings(self):
        media = self.root / "output.mp4"
        media.write_bytes(b"media")
        item = {"worker": {"media_sha256": b.sha(b"media")}, "validation": {"samples": {}}}
        for index, frame in enumerate(b.SAMPLE_FRAMES):
            sample = {}
            for suffix, key in (("", "frame_sha256"), ("-header", "header_sha256"), ("-body", "body_sha256")):
                (self.root / f"sample-{index:02d}{suffix}.png").write_bytes(b"png")
                sample[key] = b.sha(b"png")
            item["validation"]["samples"][str(frame)] = sample
        b.validate_artifacts(self.root, item)
        (self.root / "sample-05-body.png").write_bytes(b"changed")
        with self.assertRaisesRegex(w.BenchmarkError, "comparison_sample_changed"):
            b.validate_artifacts(self.root, item)
        media.write_bytes(b"changed")
        with self.assertRaisesRegex(w.BenchmarkError, "comparison_media_changed"):
            b.validate_artifacts(self.root, item)

    def matrix(self, **overrides):
        calls, comparisons = [], []

        def worker(folder, request):
            calls.append(request["variant"])
            _, raw, response = packet(request["variant"])
            parsed = b.parse_response(b.json_bytes(response), raw, packet(request["variant"])[0])
            parsed["host_container_transport_seconds"] = 4
            return parsed

        def comparator(reference, candidate, folder, deadline):
            comparisons.append((reference.name, candidate.name))
            return {"synthetic_only": True}

        args = {"worker": worker, "validator": lambda *_: {"synthetic_only": True}, "comparator": comparator,
                "capacity": lambda *_: None, "deadline": time.monotonic() + 20, "artifact_check": lambda *_: None,
                "comparison_check": lambda *_: None}
        args.update(overrides)
        with patch.object(b, "guard"):
            return b.run_matrix(self.root, {}, **args), calls, comparisons

    def test_injected_matrix_order_references_warmups_summary_and_unknowns(self):
        report, calls, comparisons = self.matrix()
        self.assertEqual(tuple(calls), b.ORDER)
        self.assertEqual(len(report["runs"]), 12)
        self.assertEqual([entry["repeat"] for entry in report["runs"]], [None] * 4 + [0] * 4 + [1] * 4)
        self.assertEqual(comparisons[:4], [("run-04-P2", f"run-{i:02d}-{v}") for i, v in enumerate(b.VARIANTS, 4)])
        self.assertEqual(comparisons[4:8], [("run-11-P2", f"run-{i:02d}-{v}") for i, v in enumerate(reversed(b.VARIANTS), 8)])
        self.assertEqual(comparisons[-1], ("run-04-P2", "run-11-P2"))
        self.assertEqual(report["summaries"]["P2"]["node_child_max_rss_kib"]["values"], [12345, 12345])
        self.assertTrue(all(value == "not_run" for value in b.CHECKS.values()))

    def test_matrix_failure_stops_without_retry_or_report(self):
        worker = Mock(side_effect=w.BenchmarkError("worker_timeout"))
        with self.assertRaisesRegex(w.BenchmarkError, "worker_timeout"):
            self.matrix(worker=worker)
        self.assertEqual(worker.call_count, 1)
        self.assertFalse((self.root / "report.json").exists())

    def test_matrix_low_space_prevents_worker(self):
        worker = Mock()
        with self.assertRaisesRegex(w.BenchmarkError, "low_space"):
            self.matrix(worker=worker, capacity=Mock(side_effect=w.BenchmarkError("low_space")))
        worker.assert_not_called()

    def test_matrix_partial_or_invalid_summary_refuses(self):
        with self.assertRaisesRegex(w.BenchmarkError, "incomplete_matrix"):
            b.summarize([])
        report, _, _ = self.matrix()
        report["runs"][4]["node_child_max_rss_kib"] = float("nan")
        with self.assertRaisesRegex(w.BenchmarkError, "invalid_measurement"):
            b.summarize(report["runs"])

    def test_matrix_comparison_corruption_never_succeeds(self):
        with self.assertRaisesRegex(w.BenchmarkError, "corrupt_comparison"):
            self.matrix(comparator=Mock(side_effect=w.BenchmarkError("corrupt_comparison")))
        self.assertFalse((self.root / "report.json").exists())


class PublicationContracts(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="benchmark-publication-unit-", dir="/tmp/opencode"))
        self.root = Path(self.temp)
        self.source = self.root / "source.txt"
        self.source.write_bytes(b"tiny frozen source")
        self.expected = b.source_hashes({"source": self.source})
        self.report = {"diagnostic_status": "pass", "overall_status": "unknown", "upload_eligible": False}
        self.deadline = time.monotonic() + 10
        self.enterContext(patch.object(b.shutil, "disk_usage", return_value=Mock(free=8 * 1024**3)))

    def capacity(self, reserve=0):
        b.guard(self.root, self.deadline, reserve=reserve)
        if b.source_hashes({"source": self.source}) != self.expected:
            raise w.BenchmarkError("original_sources_changed")

    def assert_unpublished(self):
        self.assertFalse((self.root / "report.json").exists())
        self.assertTrue((self.root / "report.provisional.json").exists())

    def test_actual_tiny_file_published_atomically_last(self):
        replace = os.replace
        checks = []

        def capacity(reserve=0):
            self.assertFalse((self.root / "report.json").exists())
            checks.append(reserve)
            self.capacity(reserve)

        def commit(source, target):
            self.assertEqual(Path(source).read_bytes(), b.json_bytes(self.report))
            self.assertFalse(Path(target).exists())
            return replace(source, target)

        with patch.object(b.os, "replace", side_effect=commit) as rename:
            published = b.publish_report(self.root, self.report, capacity, self.deadline)
        self.assertEqual(published.read_bytes(), b.json_bytes(self.report))
        self.assertFalse((self.root / "report.provisional.json").exists())
        self.assertEqual(checks, [len(b.json_bytes(self.report)), 0])
        rename.assert_called_once()

    def test_actual_tiny_file_late_capacity_failure_preserves_provisional(self):
        def capacity(reserve=0):
            if (self.root / "report.provisional.json").exists():
                with patch.object(b.shutil, "disk_usage", return_value=Mock(free=4 * 1024**3)):
                    self.capacity(reserve)
            self.capacity(reserve)

        with self.assertRaisesRegex(w.BenchmarkError, "free_space_floor"):
            b.publish_report(self.root, self.report, capacity, self.deadline)
        self.assert_unpublished()
        self.assertEqual((self.root / "report.provisional.json").read_bytes(), b.json_bytes(self.report))

    def test_actual_tiny_file_late_source_failure_preserves_provisional(self):
        def capacity(reserve=0):
            if (self.root / "report.provisional.json").exists():
                self.source.write_bytes(b"changed source")
            self.capacity(reserve)

        with self.assertRaisesRegex(w.BenchmarkError, "original_sources_changed"):
            b.publish_report(self.root, self.report, capacity, self.deadline)
        self.assert_unpublished()
        self.assertEqual(self.source.read_bytes(), b"changed source")

    def test_actual_tiny_file_final_pre_rename_deadline_failure(self):
        clock = [0]

        def capacity(reserve=0):
            if (self.root / "report.provisional.json").exists():
                clock[0] = 11

        with patch.object(b.time, "monotonic", side_effect=lambda: clock[0]):
            with self.assertRaisesRegex(w.BenchmarkError, "benchmark_deadline"):
                b.publish_report(self.root, self.report, capacity, 10)
        self.assert_unpublished()

    def test_actual_tiny_file_changed_bytes_or_same_bytes_inode_substitution(self):
        for same_bytes in (False, True):
            folder = self.root / str(same_bytes)
            folder.mkdir()

            def capacity(reserve=0):
                provisional = folder / "report.provisional.json"
                if provisional.exists():
                    replacement = folder / "replacement.json"
                    replacement.write_bytes(provisional.read_bytes() if same_bytes else b'{"altered":true}')
                    replacement.replace(provisional)

            with self.subTest(same_bytes=same_bytes), self.assertRaisesRegex(w.BenchmarkError, "provisional_report_changed"):
                b.publish_report(folder, self.report, capacity, self.deadline)
            self.assertFalse((folder / "report.json").exists())
            self.assertTrue((folder / "report.provisional.json").exists())

    def test_slow_atomic_rename_ack_does_not_reject_published_snapshot(self):
        clock = [0]
        replace = os.replace

        def delayed_replace(source, target):
            replace(source, target)
            clock[0] = 11  # The syscall returns after deadline; not interruptible.

        with patch.object(b.time, "monotonic", side_effect=lambda: clock[0]), patch.object(b.os, "replace", side_effect=delayed_replace):
            result = b.publish_report(self.root, self.report, lambda *_: None, 10)
        self.assertEqual(result.read_bytes(), b.json_bytes(self.report))

    def test_existing_provisional_or_published_refuses_without_retry_or_delete(self):
        provisional = self.root / "report.provisional.json"
        provisional.write_bytes(b"previous failed attempt")
        with self.assertRaises(FileExistsError):
            b.publish_report(self.root, self.report, self.capacity, self.deadline)
        self.assertEqual(provisional.read_bytes(), b"previous failed attempt")
        published = self.root / "report.json"
        published.write_bytes(b"previous published snapshot")
        with self.assertRaisesRegex(w.BenchmarkError, "report_already_published"):
            b.publish_report(self.root, self.report, self.capacity, self.deadline)
        self.assertEqual(published.read_bytes(), b"previous published snapshot")

    def main_without_processes(self, fault=None):
        output = self.root / "main-output"
        output.mkdir()
        paths = {"baseline_script.json": self.source}
        real_guard = b.guard

        def guard(folder, deadline, **kwargs):
            self.assertFalse((output / "report.json").exists(), "post-publication guard is forbidden")
            real_guard(folder, deadline, **kwargs)
            if (output / "report.provisional.json").exists():
                if fault == "capacity":
                    raise w.BenchmarkError("late_capacity")
                if fault == "source":
                    self.source.write_bytes(b"changed source during final guard")
                if fault == "deadline":
                    clock[0] = b.LIMITS["shared_seconds"] + 1

        stdout = io.StringIO()
        clock = [0]
        with ExitStack() as stack:
            stack.enter_context(patch.object(sys, "argv", ["benchmark", "--image", "sha256:" + "a" * 64]))
            stack.enter_context(patch.object(b.os, "getuid", return_value=1000))
            stack.enter_context(patch.object(b.tempfile, "mkdtemp", return_value=str(output)))
            stack.enter_context(patch.object(b, "source_paths", return_value=paths))
            stack.enter_context(patch.object(b, "BASELINE_SHA256", b.sha(self.source.read_bytes())))
            local = stack.enter_context(patch.object(b, "local", return_value={"stdout": b"synthetic tool version\n"}))
            stack.enter_context(patch.object(b.shutil, "which", return_value=str(self.source)))
            matrix = stack.enter_context(patch.object(b, "run_matrix", return_value={"synthetic_matrix_stub": True}))
            stack.enter_context(patch.object(b, "bounded_run", side_effect=AssertionError("No processes allowed")))
            stack.enter_context(patch.object(b, "guard", side_effect=guard))
            if fault == "deadline":
                stack.enter_context(patch.object(b.time, "monotonic", side_effect=lambda: clock[0]))
            stack.enter_context(redirect_stdout(stdout))
            if fault:
                with self.assertRaises(w.BenchmarkError):
                    b.main()
            else:
                b.main()
            self.assertEqual(matrix.call_count, 1)
            self.assertEqual(local.call_count, 3)  # Mocked chgrp and two version probes only.
        return output, stdout.getvalue()

    def test_main_success_uses_atomic_helper_without_post_publish_guard(self):
        output, stdout = self.main_without_processes()
        self.assertEqual(json.loads(stdout)["report"], str(output / "report.json"))
        self.assertEqual(b.strict_json((output / "report.json").read_bytes())["diagnostic_status"], "pass")
        self.assertFalse((output / "report.provisional.json").exists())

    def test_main_late_capacity_failure_has_no_success_file_or_stdout(self):
        output, stdout = self.main_without_processes("capacity")
        self.assertEqual(stdout, "")
        self.assertFalse((output / "report.json").exists())
        self.assertTrue((output / "report.provisional.json").exists())

    def test_main_late_source_failure_has_no_success_file_or_stdout(self):
        output, stdout = self.main_without_processes("source")
        self.assertEqual(stdout, "")
        self.assertFalse((output / "report.json").exists())
        self.assertTrue((output / "report.provisional.json").exists())

    def test_main_late_deadline_failure_has_no_success_file_or_stdout(self):
        output, stdout = self.main_without_processes("deadline")
        self.assertEqual(stdout, "")
        self.assertFalse((output / "report.json").exists())
        self.assertTrue((output / "report.provisional.json").exists())


class EncoderAndFailureContracts(unittest.TestCase):
    def test_actual_tiny_installed_file_hashes_and_absolute_version_probe_paths(self):
        with tempfile.TemporaryDirectory(prefix="benchmark-encoder-unit-", dir="/tmp/opencode") as temp:
            directory = Path(temp)
            for name in ("ffmpeg", "ffprobe", "remotion", *w.LIBRARIES):
                (directory / name).write_bytes(name.encode())
            node = packet()[2]["node"]
            node["encoderDirectory"] = temp
            node["options"]["binariesDirectory"] = temp
            calls = []

            def probe(command, *_args, **kwargs):
                calls.append(command)
                self.assertEqual(set(kwargs["env"]), {"PATH", "LANG", "OMP_NUM_THREADS"})
                return {"returncode": 0, "stdout": (Path(command[0]).name + " version synthetic\n").encode()}

            with patch.object(w, "ENCODER_DIR", temp), patch.object(w, "bounded_run", side_effect=probe):
                report = w.encoder_provenance(node)
            self.assertEqual(calls, [[str(directory / name), "-version"] for name in ("ffmpeg", "ffprobe")])
            self.assertEqual(report["libraries"]["libavcodec.so"]["sha256"], b.sha(b"libavcodec.so"))
            self.assertEqual(report["binaries"]["remotion"]["sha256"], b.sha(b"remotion"))

    def test_arbitrary_encoder_directory_refuses_before_file_or_process_access(self):
        node = packet()[2]["node"]
        node["encoderDirectory"] = "/arbitrary/path"
        with patch.object(w, "installed_binding") as binding, patch.object(w, "bounded_run") as run:
            with self.assertRaisesRegex(w.BenchmarkError, "bundled_encoder_identity"):
                w.encoder_provenance(node)
            binding.assert_not_called()
            run.assert_not_called()

    def test_worker_encoder_provenance_runs_after_node_wait4_measurement(self):
        with tempfile.TemporaryDirectory(prefix="benchmark-worker-order-unit-", dir="/tmp/opencode") as temp:
            root = Path(temp)
            request, raw, response = packet()
            (root / "request.json").write_bytes(raw)
            (root / "media.mp4").write_bytes(b"tiny media")
            (root / "tool").write_bytes(b"tiny tool")
            order = []
            actual_path = Path

            def mapped_path(path):
                return {"/benchmark-handoff": root, "/tmp/benchmark.mp4": root / "media.mp4"}.get(str(path), actual_path(path))

            def run(command, *_args, **kwargs):
                if command[0] == "node":
                    self.assertEqual(set(kwargs["env"]), {"PATH", "HOME", "LANG"})
                    self.assertNotIn("OMP_NUM_THREADS", kwargs["env"])
                    self.assertNotIn("OMP_THREAD_LIMIT", kwargs["env"])
                    order.append("node_wait4_complete")
                    return {**response["measurement"], "stdout": b.json_bytes(response["node"]), "stderr": b""}
                self.assertEqual(order, ["node_wait4_complete", "encoder_provenance", "color_probe"])
                return {"returncode": 0, "stdout": b"synthetic system tool version\n"}

            def encoder(node):
                self.assertEqual(order, ["node_wait4_complete"])
                order.append("encoder_provenance")
                return response["bundled_encoder"]

            def color_probe():
                self.assertEqual(order, ["node_wait4_complete", "encoder_provenance"])
                order.append("color_probe")
                return response["color_probe"]

            output = io.BytesIO()
            with patch.object(w, "Path", side_effect=mapped_path), patch.object(w, "isolation", return_value=isolated()), \
                    patch.object(w, "verify_sources"), patch.object(w.os, "makedirs"), \
                    patch.object(w, "bounded_run", side_effect=run), patch.object(w, "encoder_provenance", side_effect=encoder), \
                    patch.object(w, "color_conversion_probe", side_effect=color_probe), \
                    patch.object(w.shutil, "which", return_value=str(root / "tool")), patch.object(w.sys, "stdout", SimpleNamespace(buffer=output)):
                w.main()
            value = b.strict_json(output.getvalue())
            self.assertEqual(value["measurement"], response["measurement"])
            self.assertEqual(value["bundled_encoder"], response["bundled_encoder"])
            self.assertEqual(value["color_probe"], response["color_probe"])

    def test_failed_run_retains_bounded_private_diagnostics_without_public_output(self):
        # Real tiny failing child; no engine/browser. The local environment is an
        # allowlist, so even a synthetic parent-only variable is absent.
        command = [sys.executable, "-S", "-c", "import os,sys; print(os.getenv('BENCHMARK_UNIT_SECRET','absent')); sys.stderr.write('private detail '+ 'x'*5000); sys.exit(7)"]
        with patch.dict(os.environ, {"BENCHMARK_UNIT_SECRET": "not-forwarded"}):
            with self.assertRaises(w.BenchmarkError) as caught:
                b.local(command, time.monotonic() + 3)
        self.assertEqual(caught.exception.diagnostics["returncode"], 7)
        self.assertEqual(caught.exception.diagnostics["stdout_prefix"], "absent\n")
        self.assertTrue(caught.exception.diagnostics["stderr_truncated"])
        with tempfile.TemporaryDirectory(prefix="benchmark-failure-unit-", dir="/tmp/opencode") as temp:
            root = Path(temp)
            folder = root / "run"
            folder.mkdir()
            request = packet()[0]
            output = io.StringIO()
            with patch.object(b, "local", side_effect=caught.exception), patch.object(b, "cleanup_owned"), \
                    patch.object(b, "guard"), redirect_stdout(output):
                with self.assertRaises(w.BenchmarkError):
                    b.run_worker("sha256:" + "a" * 64, root, folder, request, time.monotonic() + 3)
            failure = folder / "failure.json"
            value = b.strict_json(failure.read_bytes())
            self.assertEqual(value["diagnostic_status"], "failed")
            self.assertEqual(value["request_sha256"], b.sha(b.json_bytes(request)))
            self.assertEqual(value["sources_sha256"], b.sha(b.json_bytes(request["sources"])))
            self.assertEqual(value["process"]["returncode"], 7)
            self.assertEqual(failure.stat().st_mode & 0o777, 0o600)
            self.assertLessEqual(failure.stat().st_size, 65536)
            self.assertEqual(output.getvalue(), "")
            self.assertFalse((root / "report.json").exists())

    def test_private_node_failure_envelope_keeps_detail_and_source_binding(self):
        request, raw, _ = packet()
        output = io.BytesIO()
        diagnostic = w.process_diagnostics({"returncode": 1, "stdout": b"", "stderr": b"bounded node render error"})
        with patch.object(w.sys, "stdout", SimpleNamespace(buffer=output)):
            w.node_failure(raw, request, "node_worker_failed", diagnostic)
        value = b.strict_json(output.getvalue())
        self.assertEqual(value["request_sha256"], b.sha(raw))
        self.assertEqual(value["sources_sha256"], b.sha(b.json_bytes(request["sources"])))
        self.assertEqual(value["process"]["stderr_prefix"], "bounded node render error")
        self.assertEqual(value["diagnostic_status"], "failed")


class ColorConversionContracts(unittest.TestCase):
    def test_color_probe_commands_use_explicit_independent_decoder_only_for_decode(self):
        commands = w.color_probe_commands("/tmp/decoder-contract")
        self.assertEqual(commands["decoder_version"], ["/usr/bin/ffmpeg", "-version"])
        for name in ("source_jpeg", "encode_png", "encode_jpeg", "copy_png", "copy_jpeg"):
            self.assertEqual(commands[name][0], w.ENCODER_DIR + "/ffmpeg")
        for name in ("source_probe", "probe_direct_png", "probe_direct_jpeg", "probe_png", "probe_jpeg"):
            self.assertEqual(commands[name][0], w.ENCODER_DIR + "/ffprobe")
        for variant in ("png", "jpeg"):
            encode, copy = commands["encode_" + variant], commands["copy_" + variant]
            self.assertEqual(encode[-3:-1], ["-bsf:v", w.VUI_BSF])
            self.assertEqual(encode.count("-bsf:v"), 1)
            self.assertNotIn("-bsf:v", copy)
            self.assertNotIn("-vf", copy)
            self.assertEqual(commands["decode_" + variant][commands["decode_" + variant].index("-i") + 1], copy[-1])
        for name in ("decode_png", "decode_jpeg"):
            args = commands[name]
            self.assertEqual(args[0], "/usr/bin/ffmpeg")
            self.assertEqual(args[args.index("-pix_fmt") + 1], "yuv420p")
            self.assertEqual(args[args.index("-f") + 1], "rawvideo")
            self.assertFalse(any(arg.startswith(("-vf", "-filter", "-colorspace", "-color_range")) for arg in args))

    def stubbed_color_probe(self, folder, *, native_change=None, final_only=False, decoder_rc=0):
        calls = []
        raw = ideal_patch_yuv()

        def run(command, *_args, **_kwargs):
            calls.append(command)
            if command[-1] == "-version":
                return {"returncode": 0, "stdout": (Path(command[0]).name + " version synthetic\n").encode()}
            if command[0] == w.ENCODER_DIR + "/ffprobe":
                if command[-1].endswith(".jpg"):
                    return {"returncode": 0, "stdout": b.json_bytes({"streams": [w.JPEG_TAGS]})}
                streams = native_color_stream()
                if native_change and (not final_only or command[-1].endswith("-final.mp4")):
                    key, value = native_change
                    streams[0][key] = value
                return {"returncode": 0, "stdout": b.json_bytes({"streams": streams})}
            if command[-1] == "pipe:1":
                self.assertEqual(command[0], "/usr/bin/ffmpeg")
                self.assertIsNone(native_change, "native validation must precede diagnostic decode")
                return {"returncode": decoder_rc, "stdout": raw if decoder_rc == 0 else b"",
                        "stderr": b"" if decoder_rc == 0 else b"diagnostic rawvideo mux unavailable"}
            self.assertEqual(command[0], w.ENCODER_DIR + "/ffmpeg")
            Path(command[-1]).write_bytes(b"synthetic encoded artifact")
            return {"returncode": 0, "stdout": b""}

        with patch.object(w, "bounded_run", side_effect=run), \
                patch.object(w, "installed_binding", return_value={"bytes": 3, "sha256": "a" * 64}), \
                patch.object(w.shutil, "disk_usage", return_value=Mock(free=64 * w.MIB)):
            try:
                value = w.color_conversion_probe(folder)
            except w.BenchmarkError as error:
                return error, calls
        return value, calls

    def test_all_native_tags_geometry_count_and_rate_gate_decode(self):
        changes = {**{key: "wrong" for key in w.COLOR_TAGS}, "codec_name": "mjpeg", "width": 126,
                   "height": 62, "nb_read_frames": "2", "r_frame_rate": "60/1", "avg_frame_rate": "15/1"}
        with tempfile.TemporaryDirectory(prefix="native-color-gate-unit-", dir="/tmp/opencode") as temp:
            for index, change in enumerate(changes.items()):
                folder = Path(temp) / str(index)
                error, calls = self.stubbed_color_probe(folder, native_change=change)
                with self.subTest(field=change[0]):
                    self.assertIsInstance(error, w.BenchmarkError)
                    self.assertEqual(str(error), "color_probe_encoded_tags")
                    self.assertFalse(any(command[-1] == "pipe:1" for command in calls))
                    self.assertEqual(error.color_probe["failed_stage"], "native_direct_png")
                    self.assertEqual(error.color_probe["variants"]["png"]["direct_native_stream"][0][change[0]], change[1])
                    self.assertTrue((folder / "probe.failed.json").exists())

    def test_copy_preserves_native_gates_and_cannot_repair_old_missing_tags(self):
        with tempfile.TemporaryDirectory(prefix="copy-native-gate-unit-", dir="/tmp/opencode") as temp:
            for index, key in enumerate(w.COLOR_TAGS):
                error, calls = self.stubbed_color_probe(Path(temp) / str(index), native_change=(key, "unknown"), final_only=True)
                self.assertIsInstance(error, w.BenchmarkError)
                self.assertEqual(str(error), "color_probe_encoded_tags")
                self.assertEqual(error.color_probe["failed_stage"], "native_png")
                w.validate_native_color_stream(error.color_probe["variants"]["png"]["direct_native_stream"])
                self.assertFalse(any(command[-1] == "pipe:1" for command in calls))
                self.assertTrue(any(command[-1].endswith("png-final.mp4") and "copy" in command for command in calls))

    def test_decoder_failure_retains_private_proof_without_any_fallback_or_retry(self):
        with tempfile.TemporaryDirectory(prefix="decoder-no-fallback-unit-", dir="/tmp/opencode") as temp:
            folder = Path(temp) / "proof"
            error, calls = self.stubbed_color_probe(folder, decoder_rc=234)
            self.assertIsInstance(error, w.BenchmarkError)
            self.assertEqual(str(error), "color_probe_tool_failed")
            self.assertEqual(error.diagnostics["returncode"], 234)
            self.assertIn("rawvideo mux unavailable", error.diagnostics["stderr_prefix"])
            self.assertEqual(error.color_probe["failed_stage"], "decode_png")
            decodes = [command for command in calls if command[-1] == "pipe:1"]
            self.assertEqual(len(decodes), 1)
            self.assertEqual(decodes[0][0], "/usr/bin/ffmpeg")
            self.assertEqual(b.strict_json((folder / "probe.failed.json").read_bytes()), error.color_probe)
            self.assertFalse((folder / "jpeg.mp4").exists())
            self.assertEqual(error.color_probe["decoder"]["path"], "/usr/bin/ffmpeg")
            self.assertEqual(error.color_probe["decoder"]["bytes"], 3)

    def test_explicit_decoder_provenance_and_native_stream_are_required_by_protocol(self):
        with tempfile.TemporaryDirectory(prefix="decoder-binding-unit-", dir="/tmp/opencode") as temp:
            value, calls = self.stubbed_color_probe(Path(temp) / "proof")
            self.assertIsInstance(value, dict)
            w.validate_color_probe(value)
            self.assertEqual(value["decoder"]["path"], "/usr/bin/ffmpeg")
            self.assertTrue(value["decoder"]["version"].startswith("ffmpeg version "))
            self.assertEqual(len([command for command in calls if command[-1] == "pipe:1"]), 2)
            for mutation in (lambda v: v.pop("decoder"), lambda v: v["decoder"].update(path="/arbitrary/ffmpeg"),
                             lambda v: v["decoder"].update(bytes=0), lambda v: v["decoder"].update(sha256="broken"),
                             lambda v: v["variants"]["jpeg"]["native_stream"][0].update(color_range="pc")):
                altered = deepcopy(value)
                mutation(altered)
                with self.assertRaises(w.BenchmarkError):
                    w.validate_color_probe(altered)

    def test_host_rejects_unexpected_encoder_hooks_filters_recipe_and_tags(self):
        for variant in b.VARIANTS:
            b.validate_encoder_args(encoder_args(variant), variant)
        mutations = [lambda calls: calls.clear(), lambda calls: calls.append(deepcopy(calls[1])),
            lambda calls: calls[0].update(type="unexpected"),
            lambda calls: calls[0]["args"].extend(["-vf", w.COLOR_FILTER]),
            lambda calls: calls[0]["args"].remove("-vf"),
            lambda calls: calls[0]["args"].extend(["-filter:v", w.COLOR_FILTER]),
            lambda calls: calls[0]["args"].__setitem__(calls[0]["args"].index("-vf") + 1,
                                                       "zscale=matrix=709:matrixin=709:range=limited"),
            lambda calls: calls[0]["args"].__setitem__(calls[0]["args"].index("-crf") + 1, "20"),
            lambda calls: calls[0]["args"].__setitem__(calls[0]["args"].index("-bsf:v") + 1, "h264_metadata=video_full_range_flag=1"),
            lambda calls: calls[0]["args"].remove("-bsf:v"),
            lambda calls: calls[0]["args"].extend(["-bsf:v", w.VUI_BSF]),
            lambda calls: calls[0].update(args=["-bsf:v", w.VUI_BSF, *calls[0]["args"][:-3], calls[0]["args"][-1]]),
            lambda calls: calls[0]["args"].__setitem__(calls[0]["args"].index("-bsf:v"), "-vbsf"),
            lambda calls: calls[1]["args"].extend(["-bsf:v", w.VUI_BSF]),
            lambda calls: calls[1]["args"].extend(["-vf", w.COLOR_FILTER])]
        for mutation in mutations:
            calls = encoder_args()
            mutation(calls)
            with self.assertRaises(w.BenchmarkError):
                b.validate_encoder_args(calls, "P2")
        for key in w.COLOR_TAGS:
            altered = probe()
            altered["streams"][0].pop(key)
            with self.subTest(tag=key), self.assertRaises(w.BenchmarkError):
                b.validate_probe(altered)

    def test_protocol_v3_refuses_old_or_forged_color_proof(self):
        request, raw, response = packet()
        for field, value in (("protocol", "render-benchmark-v2"),):
            bad = deepcopy(response)
            bad[field] = value
            with self.assertRaises(w.BenchmarkError):
                b.parse_response(b.json_bytes(bad), raw, request)
        mutations = [lambda value: value.update(filter="format=yuv420p"),
            lambda value: value.update(vui_bsf="h264_metadata=video_full_range_flag=1"),
            lambda value: value.update(tolerance=4),
            lambda value: value["variants"]["jpeg"]["tags"].update(color_space="bt470bg"),
            lambda value: value["tools"]["ffmpeg"].update(sha256="a" * 64),
            lambda value: value["decoder"].update(path=w.ENCODER_DIR + "/ffmpeg"),
            lambda value: value["decoder"].update(bytes=0),
            lambda value: value["decoder"].update(sha256="not-a-hash"),
            lambda value: value["commands"]["decode_png"].__setitem__(0, w.ENCODER_DIR + "/ffmpeg"),
            lambda value: value["commands"]["copy_png"].extend(["-bsf:v", w.VUI_BSF]),
            lambda value: value["variants"]["jpeg"]["direct_native_stream"][0].update(color_transfer="unknown"),
            lambda value: value["variants"]["png"].update(source_sha256="a" * 64),
            lambda value: value["variants"]["jpeg"]["samples"]["red"]["maximum"].__setitem__(0, 70)]
        for mutation in mutations:
            bad = deepcopy(response)
            mutation(bad["color_probe"])
            with self.assertRaises(w.BenchmarkError):
                b.parse_response(b.json_bytes(bad), raw, request)
        bad = deepcopy(response)
        bad["node"]["options"]["colorSpace"] = "bt601"
        with self.assertRaises(w.BenchmarkError):
            b.parse_response(b.json_bytes(bad), raw, request)

    def test_probe_refuses_unbounded_timeout_or_existing_output(self):
        with patch.object(w, "bounded_run") as run:
            for timeout in (0, -1, 11):
                with self.assertRaisesRegex(w.BenchmarkError, "color_probe_timeout"):
                    w.color_conversion_probe(timeout=timeout)
            with tempfile.TemporaryDirectory(prefix="color-probe-existing-unit-", dir="/tmp/opencode") as temp:
                marker = Path(temp) / "retained"
                marker.write_bytes(b"not deleted")
                with self.assertRaises(FileExistsError):
                    w.color_conversion_probe(temp)
                self.assertEqual(marker.read_bytes(), b"not deleted")
            run.assert_not_called()

    def test_independent_709_math_and_bad_patch_refusal(self):
        self.assertEqual(w.limited_709((0, 0, 0)), [16, 128, 128])
        for actual, expected in zip(w.limited_709((255, 255, 255)), (235, 128, 128)):
            self.assertAlmostEqual(actual, expected)
        red = w.limited_709((255, 0, 0))
        self.assertAlmostEqual(red[0], 62.5594)
        self.assertAlmostEqual(red[2], 240)
        self.assertEqual(len(w.color_patch_values(ideal_patch_yuv())), 8)
        bad = bytearray(ideal_patch_yuv())
        bad[16 * 128 + 16] += 4
        with self.assertRaisesRegex(w.BenchmarkError, "color_probe_pixel_mismatch"):
            w.color_patch_values(bad)
        with self.assertRaisesRegex(w.BenchmarkError, "color_probe_decode_size"):
            w.color_patch_values(b"short")

    def test_real_host_png_jpeg_encode_decode_color_proof_and_wrong_matrix(self):
        # Real, tiny host FFmpeg proof; never a container or Remotion matrix.
        directory = Path(shutil.which("ffmpeg")).resolve().parent
        self.assertEqual(Path(shutil.which("ffprobe")).resolve().parent, directory)
        with tempfile.TemporaryDirectory(prefix="benchmark-color-unit-", dir="/tmp/opencode") as temp:
            root = Path(temp)
            with patch.object(w, "ENCODER_DIR", str(directory)):
                calls, actual_run = [], w.bounded_run

                def tracked_run(command, *args, **kwargs):
                    calls.append(command)
                    return actual_run(command, *args, **kwargs)

                with patch.object(w, "bounded_run", side_effect=tracked_run):
                    value = w.color_conversion_probe(root / "proof")
                    w.validate_color_probe(value)
                self.assertEqual(value["status"], "pass")
                self.assertEqual(value["vui_bsf"], w.VUI_BSF)
                self.assertEqual(value["jpeg_source_tags"], w.JPEG_TAGS)
                for variant in ("png", "jpeg"):
                    result = value["variants"][variant]
                    w.validate_native_color_stream(result["direct_native_stream"])
                    w.validate_native_color_stream(result["native_stream"])
                    self.assertEqual(len(result["samples"]), 8)
                    self.assertTrue(all(error <= 3 for sample in result["samples"].values() for error in sample["max_abs_error"]))
                    self.assertEqual(value["commands"]["encode_" + variant][-3:-1], ["-bsf:v", w.VUI_BSF])
                    self.assertNotIn("-bsf:v", value["commands"]["copy_" + variant])
                    self.assertLess(calls.index(value["commands"]["probe_" + variant]), calls.index(value["commands"]["decode_" + variant]))
                wrong = list(value["commands"]["encode_jpeg"])
                wrong[wrong.index("-vf") + 1] = w.COLOR_FILTER.replace("in_color_matrix=bt601", "in_color_matrix=bt709")
                wrong[-1] = str(root / "wrong.mp4")
                b.local(wrong, time.monotonic() + 5)
                wrong_direct = b.strict_json(b.local([*value["commands"]["probe_direct_jpeg"][:-1], wrong[-1]],
                                                       time.monotonic() + 5)["stdout"])["streams"]
                w.validate_native_color_stream(wrong_direct)
                copy = list(value["commands"]["copy_jpeg"])
                copy[copy.index("-i") + 1] = wrong[-1]
                copy[-1] = str(root / "wrong-final.mp4")
                b.local(copy, time.monotonic() + 5)
                wrong_stream = b.strict_json(b.local([*value["commands"]["probe_jpeg"][:-1], copy[-1]],
                                                       time.monotonic() + 5)["stdout"])["streams"]
                w.validate_native_color_stream(wrong_stream)
                decode = list(value["commands"]["decode_jpeg"])
                decode[decode.index("-i") + 1] = copy[-1]
                raw = b.local(decode, time.monotonic() + 5)["stdout"]
                with self.assertRaisesRegex(w.BenchmarkError, "color_probe_pixel_mismatch"):
                    w.color_patch_values(raw)
                self.assertLess(sum(path.stat().st_size for path in (root / "proof").iterdir()), 8 * w.MIB)


class SupervisorContracts(unittest.TestCase):
    def test_real_bounded_child_wait4_and_wall_scope(self):
        result = w.bounded_run([sys.executable, "-S", "-c", "print('bounded child')"], 3)
        self.assertEqual(result["returncode"], 0)
        self.assertEqual(result["stdout"], b"bounded child\n")
        self.assertGreater(result["max_rss_kib"], 0)
        self.assertGreater(result["wall_seconds"], 0)
        self.assertEqual(result["rss_scope"], w.RSS_SCOPE)

    def test_real_timeout_and_stdout_stderr_limits(self):
        for code, kwargs, message in (("import time; time.sleep(10)", {}, "process_deadline"),
             ("print('x'*10000)", {"stdout_limit": 32}, "process_output_limit"),
             ("import sys; sys.stderr.write('x'*10000)", {"stderr_limit": 32}, "process_output_limit")):
            with self.subTest(message=message), self.assertRaisesRegex(w.BenchmarkError, message):
                w.bounded_run([sys.executable, "-S", "-c", code], .15, **kwargs)

    def test_wait4_not_global_previous_children_highwater(self):
        # Inject an exact child rusage and poison the process-global API: this
        # contract cannot accidentally adopt earlier unrelated tool highwaters.
        real = os.wait4
        observed = []

        def wait4(pid, options):
            result = real(pid, options)
            if result[0]:
                observed.append(result[0])
                return result[0], result[1], Mock(ru_maxrss=2468)
            return result

        with patch.object(w.os, "wait4", side_effect=wait4), patch.object(resource, "getrusage", side_effect=AssertionError("global rusage forbidden")):
            result = w.bounded_run([sys.executable, "-S", "-c", "pass"], 3)
        self.assertEqual(len(observed), 1)
        self.assertEqual(result["max_rss_kib"], 2468)


class ComparisonHelperContracts(unittest.TestCase):
    """Tiny synthetic FFmpeg helpers only, never a Remotion/container benchmark."""
    def test_real_ssim_crop_diff_helper_and_corrupt_media(self):
        with tempfile.TemporaryDirectory(prefix="benchmark-ffmpeg-unit-", dir="/tmp/opencode") as temp:
            root = Path(temp)
            reference, candidate = root / "reference", root / "candidate"
            reference.mkdir()
            candidate.mkdir()
            deadline = time.monotonic() + 20
            b.local(b.ffmpeg("-f", "lavfi", "-i", "color=c=navy:s=32x16:r=30", "-frames:v", "180",
                "-c:v", "libx264", "-threads", "1", reference / "output.mp4"), deadline)
            shutil.copyfile(reference / "output.mp4", candidate / "output.mp4")
            with patch.object(b, "validate_probe"), patch.object(b, "CROPS", {"body": (0, 0, 32, 16)}), patch.object(b, "guard"):
                validation = b.validate_media(reference / "output.mp4", reference, deadline)
                self.assertTrue(validation["full_decode"])
                self.assertEqual(len(validation["samples"]), 6)
            # The tiny helper's first crop was already extracted above.
            shutil.copyfile(reference / "sample-00-body.png", candidate / "sample-00-body.png")
            with patch.object(b, "SAMPLE_FRAMES", (0,)), patch.object(b, "CROPS", {"body": (0, 0, 32, 16)}), patch.object(b, "guard"):
                report = b.compare_media(reference, candidate, root / "comparison", deadline)
                self.assertEqual(report["ssim"]["frames"], 180)
                self.assertEqual(report["ssim"]["minimum"], 1)
                self.assertEqual(report["crops"]["0:body"]["max_absolute_error"], 0)
                self.assertEqual(report["crops"]["0:body"]["rgb_components"], 32 * 16 * 3)
                b.validate_comparison_artifacts(root / "comparison", report)
                diff = root / "comparison/sample-00-body-absdiff.png"
                original = diff.read_bytes()
                diff.write_bytes(b"corrupted difference image")
                with self.assertRaisesRegex(w.BenchmarkError, "comparison_difference_changed"):
                    b.validate_comparison_artifacts(root / "comparison", report)
                diff.write_bytes(original)
                stats = root / "comparison/ssim.log"
                stats.write_bytes(stats.read_bytes().replace(b"All:1.000000", b"All:0.999999"))
                with self.assertRaisesRegex(w.BenchmarkError, "comparison_ssim_changed"):
                    b.validate_comparison_artifacts(root / "comparison", report)
                (candidate / "output.mp4").write_bytes(b"corrupt MP4")
                with self.assertRaisesRegex(w.BenchmarkError, "local_tool_failed"):
                    b.compare_media(reference, candidate, root / "corrupt-comparison", deadline)


NODE_CONTRACT = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const crypto = require('node:crypto');
const source = fs.readFileSync(process.argv[1], 'utf8');
const hash = raw => crypto.createHash('sha256').update(raw).digest('hex');
async function run(variant, fault) {
  const files = new Map();
  for (const name of ['package.json','package-lock.json']) {
    files.set('/benchmark-handoff/remotion/' + name, Buffer.from('manifest'));
    files.set('/app/remotion/' + name, Buffer.from(fault === 'manifest' ? 'changed' : 'manifest'));
  }
  const browser = {remotion:'4.0.424', version:'144.0.7559.20',
    path:'/app/remotion/node_modules/.remotion/chrome', binarySha256:hash('browser')};
  files.set(browser.path, Buffer.from(fault === 'browser' ? 'changed' : 'browser'));
  files.set('/app/remotion/browser.json', Buffer.from(JSON.stringify(browser)));
  files.set('/benchmark-handoff/request.json', Buffer.from(JSON.stringify({variant,protocol:'render-benchmark-v3'})));
  files.set('/benchmark-handoff/baseline_script.json', Buffer.from(JSON.stringify({sections:[]})));
  let closed = 0, bundled = 0, rendered = 0, output = '', clock = 0n;
  const renderer = {
    openBrowser: async (kind, opts) => {
      assert.equal(kind, 'chrome'); assert.equal(opts.chromiumOptions.gl, 'swiftshader');
      assert.equal(opts.browserExecutable, browser.path);
      if (fault === 'download') opts.onBrowserDownload();
      return {close:async () => {closed++;}};
    },
    selectComposition: async opts => {
      assert.equal(opts.id, 'AgentSkillsVideo'); assert.deepEqual(Array.from(opts.inputProps.sections), []);
      return {width:1920,height:1080,fps:fault === 'fps' ? 60 : 30,durationInFrames:566};
    },
    renderMedia: async opts => {
      rendered++;
      assert.equal(opts.codec,'h264'); assert.equal(opts.crf,18); assert.equal(opts.x264Preset,'medium');
      assert.equal(opts.scale,4/3); assert.equal(opts.pixelFormat,'yuv420p'); assert.equal(opts.muted,true);
      assert.equal(opts.colorSpace,'bt709');
      assert.deepEqual(Array.from(opts.frameRange),[120,299]);
      assert.equal(opts.imageFormat,variant[0] === 'P' ? 'png' : 'jpeg');
      assert.equal(opts.concurrency,Number(variant[1]));
      assert.equal(Object.hasOwn(opts,'jpegQuality'),variant[0] === 'J');
      if (variant[0] === 'J') assert.equal(opts.jpegQuality,92);
      const tags = ['-colorspace:v','bt709','-color_primaries:v','bt709','-color_trc:v','bt709','-color_range','tv'];
      const pre = ['-r','30','-f','image2pipe','-s','2560x1440','-vcodec',variant[0] === 'P' ? 'png' : 'mjpeg',
        '-i','-','-c:v','libx264',...tags,'-vf','zscale=matrix=709:matrixin=709:range=limited',
        '-pix_fmt','yuv420p','-preset','medium','-crf','18','-y','/tmp/pre.mp4'];
      const actual = opts.ffmpegOverride({type:'pre-stitcher',args:pre});
      assert.equal(actual[actual.indexOf('-vf')+1], 'scale=in_range=full:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p');
      assert.equal(pre[pre.indexOf('-vf')+1], 'zscale=matrix=709:matrixin=709:range=limited');
      assert.deepEqual(Array.from(actual.slice(-3,-1)), ['-bsf:v','h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:video_full_range_flag=0']);
      const copy = ['-i','/tmp/pre.mp4','-an','-c:v','copy',...tags,'-movflags','faststart','-map_metadata','-1','-y','/tmp/benchmark.mp4'];
      assert.deepEqual(Array.from(opts.ffmpegOverride({type:'stitcher',args:copy})),copy);
      if (fault !== 'missingStart') opts.onStart({frameCount:fault === 'count' ? 179 : 180,
        resolvedConcurrency:fault === 'concurrency' ? 1 : Number(variant[1])});
    }
  };
  const req = name => {
    if (name.endsWith('/package.json')) return {version:fault === 'pin' ? 'wrong' : '4.0.424'};
    if (name === '@remotion/compositor-linux-x64-gnu') return {dir:'/app/remotion/node_modules/@remotion/compositor-linux-x64-gnu'};
    if (name === '@remotion/renderer') return renderer;
    if (name === '@remotion/bundler') return {bundle:async opts => {
      bundled++; assert.equal(opts.entryPoint,'/app/remotion/src/index.ts');
      assert.equal(opts.outDir,'/tmp/benchmark-bundle'); assert.equal(opts.publicDir,null);
      assert.equal(opts.enableCaching,false); return 'local bundle';
    }};
    throw new Error('Unexpected module ' + name);
  };
  const requireStub = name => {
    if (name === 'node:crypto') return crypto;
    if (name === 'node:module') return {createRequire:path => {assert.equal(path,'/app/remotion/package.json');return req;}};
    if (name === 'node:fs') return {
      readFileSync:(path, encoding) => {assert(files.has(path),path);return encoding ? files.get(path).toString(encoding) : files.get(path);},
      writeFileSync:(path, value) => files.set(path,Buffer.from(value))
    };
    throw new Error('Unexpected require ' + name);
  };
  const context = {require:requireStub,module:{exports:{}},console,
    process:{version:'v24.22.2',platform:'linux',arch:'x64',report:{getReport:() => ({header:{glibcVersionRuntime:'2.36'}})},
      hrtime:{bigint:() => {clock += 1000000000n;return clock;}},
      stdout:{write:value => {output += value;}}}};
  vm.runInNewContext(source,context);
  if (fault) {
    await assert.rejects(context.module.exports.main());
    assert.equal(output,'');
    if (['fps','count','concurrency','missingStart'].includes(fault)) assert.equal(closed,1);
  } else {
    await context.module.exports.main();
    const result = JSON.parse(output);
    assert.equal(result.start.frameCount,180); assert.equal(result.start.resolvedConcurrency,Number(variant[1]));
    assert.equal(result.options.binariesDirectory,'/app/remotion/node_modules/@remotion/compositor-linux-x64-gnu');
    assert.equal(result.components.compositor,'4.0.424'); assert.equal(result.platform.glibc,'2.36');
    assert.equal(result.renderMediaSeconds,1); assert.equal(result.bundleCacheEnabled,false);
    assert.equal(result.encoderArgs.length,2); assert.equal(result.encoderArgs[1].type,'stitcher');
    assert.equal(closed,1); assert.equal(bundled,1); assert.equal(rendered,1);
  }
}
(async () => {
  for (const variant of ['P2','P3','J2','J3']) await run(variant);
  for (const fault of ['manifest','pin','browser','download','fps','count','concurrency','missingStart']) await run('P2',fault);
  console.log('four renderer variants and eight fail-closed stub contracts passed');
})().catch(error => {console.error(error);process.exitCode=1;});
"""


class NodeContracts(unittest.TestCase):
    def test_node_syntax(self):
        result = subprocess.run([shutil.which("node") or "node", "--check", str(b.ROOT / "tests/render_benchmark.cjs")],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_node_stubbed_renderer_contract(self):
        result = subprocess.run([shutil.which("node") or "node", "-e", NODE_CONTRACT, str(b.ROOT / "tests/render_benchmark.cjs")],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("eight fail-closed stub contracts passed", result.stdout)

    def test_public_override_exact_replacement_copy_and_fail_closed_hooks(self):
        contract = r"""
const assert = require('node:assert/strict');
const {colorOverride,NATIVE_FILTER,COLOR_FILTER,VUI_BSF} = require(process.argv[1]);
const tags = ['-colorspace:v','bt709','-color_primaries:v','bt709','-color_trc:v','bt709','-color_range','tv'];
const encode = ['-r','30','-f','image2pipe','-s','2560x1440','-vcodec','png','-i','-',
  '-c:v','libx264',...tags,'-vf',NATIVE_FILTER,'-pix_fmt','yuv420p','-preset','medium','-crf','18','-y','/tmp/pre.mp4'];
const copy = ['-i','/tmp/pre.mp4','-an','-c:v','copy',...tags,'-movflags','faststart','-y','/tmp/output.mp4'];
const override = colorOverride();
const original = [...encode];
const actual = override.callback({type:'pre-stitcher',args:encode});
assert.deepEqual(encode,original);
const expected = encode.map((value,index) => index === encode.indexOf('-vf')+1 ? COLOR_FILTER : value);
expected.splice(expected.length-1,0,'-bsf:v',VUI_BSF);
assert.deepEqual(actual,expected);
assert.equal(actual.filter(value => value === '-bsf:v').length,1);
assert.deepEqual(override.callback({type:'stitcher',args:copy}),copy);
assert.deepEqual(override.finish(),[{type:'pre-stitcher',args:actual},{type:'stitcher',args:copy}]);
assert.throws(() => override.finish());
assert.throws(() => override.callback({type:'stitcher',args:copy}));
const only = colorOverride(); only.callback({type:'stitcher',args:encode}); assert.equal(only.finish().length,1);
for (const mutate of [args => args.filter(value => value !== '-vf'),
  args => args.concat(['-vf',NATIVE_FILTER]), args => args.concat(['-filter_complex','null']),
  args => args.map(value => value === NATIVE_FILTER ? 'changed' : value),
  args => args.map(value => value === '-vf' ? '-filter:v' : value),
  args => args.map(value => value === 'libx264' ? 'copy' : value),
  args => args.map(value => value === 'yuv420p' ? 'yuvj420p' : value),
  args => args.concat(['-color_range','tv']),
  args => args.concat(['-bsf:v',VUI_BSF]), args => args.concat(['-bsf:v','h264_metadata=video_full_range_flag=1']),
  args => args.concat(['-bsf',VUI_BSF]), args => args.concat(['-vbsf',VUI_BSF]),
  args => args.concat(['-bsf:v',VUI_BSF,'-bsf:v',VUI_BSF])]) {
  assert.throws(() => colorOverride().callback({type:'pre-stitcher',args:mutate([...encode])}));
}
assert.throws(() => colorOverride().callback({type:'other',args:encode}));
assert.throws(() => colorOverride().callback({type:'stitcher',args:copy}));
assert.throws(() => colorOverride().finish());
const missing = colorOverride(); missing.callback({type:'pre-stitcher',args:encode}); assert.throws(() => missing.finish());
const duplicate = colorOverride(); duplicate.callback({type:'pre-stitcher',args:encode});
assert.throws(() => duplicate.callback({type:'pre-stitcher',args:encode}));
const filtered = colorOverride(); filtered.callback({type:'pre-stitcher',args:encode});
assert.throws(() => filtered.callback({type:'stitcher',args:copy.concat(['-vf',COLOR_FILTER])}));
for (const flag of ['-bsf:v','-bsf','-vbsf']) {
  const annotatedCopy = colorOverride(); annotatedCopy.callback({type:'pre-stitcher',args:encode});
  assert.throws(() => annotatedCopy.callback({type:'stitcher',args:copy.concat([flag,VUI_BSF])}));
}
console.log('exact override and fail-closed hook contracts passed');
"""
        result = subprocess.run([shutil.which("node") or "node", "-e", contract, str(b.ROOT / "tests/render_benchmark.cjs")],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("fail-closed hook contracts passed", result.stdout)


if __name__ == "__main__":
    unittest.main()
