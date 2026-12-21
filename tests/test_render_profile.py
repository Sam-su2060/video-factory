"""G1b offline injected/stub contracts. No Podman, browser, network or installs."""
import base64
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_render_profile as p
import render_profile_worker as w
import run_render_benchmark as b
from render_benchmark_worker import BenchmarkError, RSS_SCOPE, COMPONENTS


def memory_snapshot(oom_kill=0):
    return {"events_status": "known", "events": {"low": 0, "high": 0, "max": 0, "oom": 0,
            "oom_kill": oom_kill, "oom_group_kill": 0}, "peak_status": "known", "memory_peak_bytes": 12345}


def memory_packet():
    return w.memory_telemetry(memory_snapshot(), memory_snapshot())


def packet():
    sources = {"api-evidence/" + name: b.sha(name.encode()) for name in w.EVIDENCE}
    request = {"protocol": w.PROTOCOL, "sources": sources}
    png = b"synthetic PNG payload, NOT a decoded image"
    records = [{"source_frame": frame, "output_index": frame - 120, "completion_ordinal": frame - 119,
                "successful_attempt_wall_ms": frame % 10, "png_bytes": len(png), "png_sha256": b.sha(png)}
               for frame in range(120, 300)]
    response = {"protocol": w.PROTOCOL, "request_sha256": b.sha(b.json_bytes(request)), "sources": sources,
        "api_evidence": {name: {"bytes": len(name), "sha256": sources["api-evidence/" + name]} for name in w.EVIDENCE},
        "isolation": {"uid": 1000, "gid": 1000, "cpu_max": "300000 100000", "memory_max": str(4 * 1024**3),
            "swap_max": "0", "pids_max": "512", "root_readonly": True, "cap_eff": "0", "no_new_privs": "1",
            "interfaces": ["lo"], "uid_map": "0 1000 1\n1 100000 65536"},
        "measurement": {"returncode": 0, "wall_seconds": 3, "max_rss_kib": 12345, "rss_scope": RSS_SCOPE},
        "memory": memory_packet(),
        "node": {"browser": {"remotion": "4.0.550", "version": "158.0.8127.2",
            "path": "/app/remotion/node_modules/.remotion/synthetic-chrome", "binarySha256": "b" * 64},
            "options": p.expected_options(), "start": {"frameCount": 180, "resolvedConcurrency": 2, "parallelEncoding": False},
            "captureSeconds": 2, "node": "v24.22.2", "remotion": "4.0.550", "components": COMPONENTS,
            "encoderDirectory": p.expected_options()["binariesDirectory"], "bundleCacheEnabled": False,
            "platform": {"os": "linux", "arch": "x64", "glibc": "2.36"}, "sections": deepcopy(p.SECTIONS),
            "records": records, "total_spool_bytes": len(png) * 180,
            "spool": {"file_count": 180, "physical_bytes": 4096 * 180, "tmpfs_bytes": 1024**3,
                      "watch_interval_ms": 50, "minimum_free_bytes": 16 * p.MIB},
            "samples": {str(frame): base64.b64encode(png).decode() for frame in p.SAMPLES}}}
    return request, response


def parsed():
    request, response = packet()
    return p.parse_response(b.json_bytes(response), b.json_bytes(request), request)


class ProfileContracts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="profile-unit-", dir="/tmp/opencode")))
        self.deadline = time.monotonic() + 30

    def parse(self, response):
        request = packet()[0]
        return p.parse_response(b.json_bytes(response), b.json_bytes(request), request)

    def test_protocol_retains_all_records_and_only_six_payloads(self):
        result = parsed()
        self.assertEqual(len(result["node"]["records"]), 180)
        self.assertEqual(set(result["pngs"]), set(map(str, p.SAMPLES)))
        self.assertNotIn("samples", result["node"])
        self.assertNotIn("media", result)
        self.assertEqual(result["node"]["records"][0]["successful_attempt_wall_ms"], 0)

    def test_protocol_rejects_wrong_schema_source_pins_isolation_and_options(self):
        mutations = [lambda v: v.update(protocol="render-benchmark-v3"), lambda v: v.update(extra=1),
            lambda v: v.update(request_sha256="0" * 64), lambda v: v.update(sources={}),
            lambda v: v["isolation"].update(interfaces=["lo", "eth0"]),
            lambda v: v["api_evidence"].pop(w.EVIDENCE[0]),
            lambda v: v["api_evidence"][w.EVIDENCE[0]].update(sha256="0" * 64),
            lambda v: v["node"]["options"].update(codec="h264"),
            lambda v: v["node"]["options"].update(concurrency=3),
            lambda v: v["node"]["start"].pop("parallelEncoding"),
            lambda v: v["node"]["start"].update(parallelEncoding=0),
            lambda v: v["node"]["start"].update(frameCount=179),
            lambda v: v["node"]["browser"].update(binarySha256="bad"),
            lambda v: v["node"]["browser"].update(version="new"),
            lambda v: v["node"].update(node="v22.0.0"),
            lambda v: v["node"]["components"].update(renderer="new"),
            lambda v: v["node"].update(bundleCacheEnabled=True),
            lambda v: v["node"]["sections"][0].update(end_frame=199),
            lambda v: v["measurement"].update(wall_seconds=1),
            lambda v: v["measurement"].update(rss_scope="aggregate"),
            lambda v: v["node"].update(captureSeconds=0)]
        for mutation in mutations:
            value = deepcopy(packet()[1])
            mutation(value)
            with self.subTest(mutation=mutation), self.assertRaises(BenchmarkError):
                self.parse(value)

    def test_records_reject_missing_duplicate_misindexed_count_and_size(self):
        mutations = [lambda v: v["records"].pop(), lambda v: v["records"].append(v["records"][0]),
            lambda v: v["records"][1].update(source_frame=120),
            lambda v: v["records"][0].update(source_frame=119),
            lambda v: v["records"][-1].update(source_frame=300),
            lambda v: v["records"][0].update(output_index=1),
            lambda v: v["records"][1].update(completion_ordinal=1),
            lambda v: v["records"][0].update(completion_ordinal=0),
            lambda v: v["records"][0].update(completion_ordinal=True),
            lambda v: v["records"][0].update(png_bytes=8*p.MIB+1),
            lambda v: v["records"][0].update(png_sha256="bad"),
            lambda v: v.update(total_spool_bytes=768*p.MIB+1),
            lambda v: v.update(total_spool_bytes=v["total_spool_bytes"]+1)]
        for mutation in mutations:
            value = deepcopy(packet()[1])
            mutation(value["node"])
            with self.subTest(mutation=mutation), self.assertRaises(BenchmarkError):
                self.parse(value)

    def test_wall_bounds_zero_and_tolerance(self):
        value = packet()[1]
        for duration in (0, 2000, 2001):
            value["node"]["records"][0]["successful_attempt_wall_ms"] = duration
            self.parse(value)
        for duration in (-.001, 2001.001, True, "1"):
            value["node"]["records"][0]["successful_attempt_wall_ms"] = duration
            with self.assertRaises(BenchmarkError):
                self.parse(value)
        for duration in (float("nan"), float("inf"), -float("inf")):
            records = packet()[1]["node"]["records"]
            records[0]["successful_attempt_wall_ms"] = duration
            with self.assertRaises(BenchmarkError):
                p.validate_records(records, 2, sum(r["png_bytes"] for r in records))

    def test_samples_reject_missing_extra_corrupt_or_wrong_join(self):
        for mutation in (lambda v: v.pop("120"), lambda v: v.update({"121": "AA=="}),
                         lambda v: v.update({"120": "!"}), lambda v: v.update({"120": "AA=="})):
            value = packet()[1]
            mutation(value["node"]["samples"])
            with self.assertRaises(BenchmarkError):
                self.parse(value)

    def test_strict_json_and_envelope_limits(self):
        request = packet()[0]
        for raw in (b'{"a":1,"a":2}', b'{"x":NaN}'):
            with self.assertRaises(BenchmarkError):
                p.parse_response(raw, b.json_bytes(request), request)
        with patch.object(p, "ENVELOPE_BYTES", 1), self.assertRaisesRegex(BenchmarkError, "envelope"):
            self.parse(packet()[1])

    def test_true_top_ten_ties_and_source_sections(self):
        records = packet()[1]["node"]["records"]
        for record in records:
            record["successful_attempt_wall_ms"] = 1
        records[-1]["successful_attempt_wall_ms"] = 3
        self.assertEqual([r["source_frame"] for r in p.top_ten(records)], [299, *range(120, 129)])
        self.assertEqual([p.section(frame) for frame in (120, 197, 198, 299)], ["code", "code", "diagram", "diagram"])

    def test_repeat_membership_out_of_three_excludes_warmup(self):
        runs = [{"phase": "warmup" if i == 0 else "measured", "worker": parsed()} for i in range(4)]
        runs[0]["worker"]["node"]["records"][0]["successful_attempt_wall_ms"] = 999
        runs[3]["worker"]["node"]["records"][0]["successful_attempt_wall_ms"] = 999
        summary = p.summarize(runs)
        row = next(item for item in summary["repeat_membership"] if item["source_frame"] == 120)
        self.assertEqual((row["occurrences"], row["out_of"]), (1, 3))
        self.assertEqual(len(summary["measured_top_ten"]), 3)
        with self.assertRaises(BenchmarkError):
            p.summarize(runs[1:])

    def test_sources_include_unchanged_helpers_fonts_fixture_and_api_evidence(self):
        paths = p.source_paths()
        sources = b.source_hashes(paths)
        self.assertEqual(sources["baseline_script.json"], b.BASELINE_SHA256)
        self.assertIn("remotion/src/visualBeats.ts", sources)
        self.assertIn("remotion/src/fonts/dm-sans-latin.woff2", sources)
        self.assertTrue(all("helpers/"+name in sources for name in ("render_benchmark.cjs", "run_render_benchmark.py",
            "render_benchmark_worker.py", "render_profile.cjs", "run_render_profile.py", "render_profile_worker.py")))
        b.freeze(paths, self.root / "frozen", sources)
        w.verify_sources(self.root / "frozen", sources)
        target = self.root / "frozen/api-evidence" / w.EVIDENCE[0]
        target.write_bytes(b"changed")
        with self.assertRaisesRegex(BenchmarkError, "source_changed"):
            w.verify_sources(self.root / "frozen", sources)

    def test_installed_api_hashes_are_compared_not_overlaid(self):
        installed, handoff = self.root / "installed", self.root / "frozen"
        installed.mkdir()
        paths = {}
        for name in w.EVIDENCE:
            path = installed / name
            path.write_bytes(name.encode())
            paths["api-evidence/"+name] = path
        sources = b.source_hashes(paths)
        b.freeze(paths, handoff, sources)
        bindings = w.api_evidence(handoff, sources, installed)
        self.assertEqual(set(bindings), set(w.EVIDENCE))
        (installed / w.EVIDENCE[-1]).write_bytes(b"changed installed image")
        with self.assertRaisesRegex(BenchmarkError, "installed_api_evidence_changed"):
            w.api_evidence(handoff, sources, installed)
        self.assertEqual((handoff / "api-evidence" / w.EVIDENCE[-1]).read_bytes(), w.EVIDENCE[-1].encode())

    def test_pinned_evidence_proves_public_callback_and_successful_attempt_clock(self):
        paths = p.source_paths()
        declaration = paths["api-evidence/render-frames.d.ts"].read_text()
        self.assertIn("onFrameUpdate: (framesRendered: number, frameIndex: number, timeToRenderInMilliseconds: number) => void;", declaration)
        self.assertIn("outputDir: string | null;", declaration)
        implementation = paths["api-evidence/render-frame-with-option-to-reject.js"].read_text()
        self.assertIn("const startTime = performance.now();", implementation)
        self.assertIn("onFrameUpdate(framesRenderedObj.count, frame, performance.now() - startTime);", implementation)
        # The buffer callback still runs before the frame is counted. Remotion 4.0.550 awaits it, which is
        # harmless here: render_profile.cjs writes to outputDir and never passes a buffer callback.
        self.assertLess(implementation.index("onFrameBuffer(buffer, frame)"), implementation.index("framesRenderedObj.count++;"))
        self.assertIn("parallelEncodingEnabled: false,", paths["api-evidence/render-frames.js"].read_text())
        # 4.0.550 adds a multi-range branch (unused: the profile passes one frameRange); single ranges keep actual frames.
        frames_js = " ".join(paths["api-evidence/render-frames.js"].read_text().split())
        self.assertIn("const countType = outputFramesInSequence ? 'from-zero' : everyNthFrame === 1 ? 'actual-frames' : 'from-zero';", frames_js)
        self.assertIn("retriesLeft: retriesLeft - 1,", paths["api-evidence/render-frame-and-retry-target-close.js"].read_text())
        names = paths["api-evidence/get-frame-padded-index.js"].read_text()
        self.assertIn("String(frame).padStart(filePadLength, '0')", names)
        self.assertIn("return String(lastFrame).length;", names)
        screenshot = paths["api-evidence/screenshot-task.js"].read_text()
        self.assertIn("await node_fs_1.default.promises.writeFile(path, buffer);", screenshot)
        self.assertLess(screenshot.index("promises.writeFile(path, buffer)"), screenshot.index("return buffer;"))

    def test_command_changes_exact_worker_entry_only(self):
        with patch.object(b.uuid, "uuid4", return_value=Mock(hex="fixed")):
            original = b.container_command("sha256:"+"a"*64, self.root, self.root / "cid")
            actual = p.container_command("sha256:"+"a"*64, self.root, self.root / "cid")
        self.assertEqual(actual[:-1], original[:-1])
        self.assertEqual(actual[-1], "/benchmark-handoff/helpers/render_profile_worker.py")
        self.assertFalse(any("node_modules" in value for value in actual if ":ro" in value))

    def test_worker_timeout_cleans_only_owned_cid(self):
        folder = self.root / "run"
        folder.mkdir()
        with patch.object(b, "local", side_effect=BenchmarkError("process_deadline")), patch.object(b, "cleanup_owned") as cleanup:
            with self.assertRaises(BenchmarkError):
                p.run_worker("sha256:"+"a"*64, self.root, folder, packet()[0], self.deadline)
            cleanup.assert_called_once_with(folder / "worker.cid")

    def test_supervisor_clean_env_wait4_then_rechecks(self):
        request, response = packet()
        events = []

        def evidence(*_):
            events.append("evidence")
            return response["api_evidence"]

        def run(command, timeout, **kwargs):
            events.append("wait4")
            self.assertEqual(command, ["node", str(self.root / "helpers/render_profile.cjs")])
            self.assertEqual(set(kwargs["env"]), {"PATH", "HOME", "LANG"})
            self.assertEqual(kwargs["stdout_limit"], w.ENVELOPE_BYTES)
            return {**response["measurement"], "stdout": b.json_bytes(response["node"]), "stderr": b""}

        with patch.object(w, "isolation", return_value=response["isolation"]), patch.object(w, "verify_sources"), \
                patch.object(w, "api_evidence", side_effect=evidence), patch.object(w, "bounded_run", side_effect=run), \
                patch.object(w.os, "makedirs"), patch.object(w, "memory_snapshot", return_value=memory_snapshot()):
            value = w.supervise(self.root, request)
        self.assertEqual(events, ["evidence", "wait4", "evidence"])
        self.assertEqual(value["measurement"], response["measurement"])
        self.assertEqual(value["memory"], memory_packet())

    def test_supervisor_failure_preserves_capped_diagnostics(self):
        request, response = packet()
        with patch.object(w, "isolation"), patch.object(w, "verify_sources"), patch.object(w, "api_evidence"), \
                patch.object(w.os, "makedirs"), patch.object(w, "memory_snapshot", return_value=memory_snapshot()), \
                patch.object(w, "bounded_run", return_value={
                    "returncode": 1, "stdout": b"x"*6000, "stderr": b"y"*6000}):
            with self.assertRaises(BenchmarkError) as caught:
                w.supervise(self.root, request)
        self.assertTrue(caught.exception.diagnostics["stderr_truncated"])
        self.assertLess(len(caught.exception.diagnostics["stderr_prefix"]), 3000)

    def test_memory_probe_known_unknown_bounds_and_counter_reset(self):
        (self.root / "memory.events").write_text("oom 2\noom_kill 1\noom_group_kill 0\n")
        (self.root / "memory.peak").write_text("123456\n")
        snapshot = w.memory_snapshot(self.root)
        self.assertEqual(snapshot["events"]["oom_kill"], 1)
        self.assertEqual(snapshot["memory_peak_bytes"], 123456)
        self.assertEqual(w.memory_telemetry(memory_snapshot(2), memory_snapshot(1))["delta_status"], "unknown")
        (self.root / "memory.events").write_bytes(b"x" * 4097)
        (self.root / "memory.peak").write_text("max")
        unknown = w.memory_snapshot(self.root)
        self.assertEqual(unknown, {"events_status": "unknown", "events": None, "peak_status": "unknown", "memory_peak_bytes": None})
        self.assertEqual(w.memory_telemetry(snapshot, unknown)["events_delta"], None)
        self.assertTrue(w.positive_oom_kill(w.memory_telemetry(unknown, memory_snapshot(1))))
        self.assertFalse(w.positive_oom_kill(w.memory_telemetry(memory_snapshot(1), memory_snapshot(1))))
        for contents in ("oom 0\noom_kill -1\n", "oom 0\noom_kill 0\noom_kill 1\n", "oom 0\n"):
            (self.root / "memory.events").write_text(contents)
            self.assertEqual(w.memory_snapshot(self.root)["events_status"], "unknown")

    def test_protocol_reconstructs_memory_delta_refuses_oom_and_spool_limits(self):
        value = packet()[1]
        value["memory"] = w.memory_telemetry(memory_snapshot(), memory_snapshot(1))
        with self.assertRaisesRegex(BenchmarkError, "oom_kill"):
            self.parse(value)
        for mutation in (lambda v: v["memory"].update(events_delta={"oom_kill": 0}),
                         lambda v: v["memory"]["after"].update(events_status="unknown"),
                         lambda v: v["node"]["spool"].update(file_count=179),
                         lambda v: v["node"]["spool"].update(physical_bytes=768*p.MIB+1),
                         lambda v: v["node"]["spool"].update(tmpfs_bytes=2*1024**3),
                         lambda v: v["node"]["spool"].update(watch_interval_ms=100)):
            value = packet()[1]
            mutation(value)
            with self.assertRaises(BenchmarkError):
                self.parse(value)
        unknown = {"events_status": "unknown", "events": None, "peak_status": "unknown", "memory_peak_bytes": None}
        value = packet()[1]
        value["memory"] = w.memory_telemetry(unknown, unknown)
        self.parse(value)

    def test_supervisor_failure_classification_reads_counters_even_on_guard_or_sigkill(self):
        request = packet()[0]
        refusal = {"protocol": w.PROTOCOL, "diagnostic_status": "failed", "watchguard": True,
                   "refusal": {"reason": "spool_total_bytes", "frame": 250, "count": 131, "bytes": 768*p.MIB+1}}
        cases = [(BenchmarkError("process_deadline"), "bounded_deadline_guard"),
                 ({"returncode": -9, "stdout": b"", "stderr": b""}, "unknown_sigkill"),
                 ({"returncode": 1, "stdout": b.json_bytes(refusal), "stderr": b""}, "spool_watchguard"),
                 ({"returncode": 1, "stdout": b"", "stderr": b""}, "node_nonzero_exit")]
        for result, reason in cases:
            with patch.object(w, "isolation"), patch.object(w, "verify_sources"), patch.object(w, "api_evidence"), \
                    patch.object(w.os, "makedirs"), patch.object(w, "memory_snapshot", side_effect=[memory_snapshot(), memory_snapshot(1)]) as probe, \
                    patch.object(w, "bounded_run", side_effect=result if isinstance(result, Exception) else lambda *_a, **_k: result):
                with self.assertRaises(BenchmarkError) as caught:
                    w.supervise(self.root, request)
            self.assertEqual(probe.call_count, 2)
            self.assertEqual(caught.exception.kill_reason, reason)
            self.assertEqual(caught.exception.memory["events_delta"]["oom_kill"], 1)
            if reason == "spool_watchguard":
                self.assertEqual(caught.exception.refusal, refusal)

    def test_successful_node_with_positive_oom_kill_is_refused(self):
        request, response = packet()
        with patch.object(w, "isolation"), patch.object(w, "verify_sources"), patch.object(w, "api_evidence"), \
                patch.object(w.os, "makedirs"), patch.object(w, "memory_snapshot", side_effect=[memory_snapshot(), memory_snapshot(1)]), \
                patch.object(w, "bounded_run", return_value={**response["measurement"], "stdout": b.json_bytes(response["node"]), "stderr": b""}):
            with self.assertRaisesRegex(BenchmarkError, "oom_kill") as caught:
                w.supervise(self.root, request)
        self.assertEqual(caught.exception.kill_reason, "cgroup_oom_kill_observed_victim_unknown")

    def test_numeric_refusal_schema_rejects_paths_unbounded_and_wrong_protocol(self):
        value = {"protocol": w.PROTOCOL, "diagnostic_status": "failed", "watchguard": False,
                 "refusal": {"reason": "timing_duplicate", "frame": 120, "count": 1, "bytes": None}}
        self.assertEqual(w.node_refusal(b.json_bytes(value)), value)
        for key, entry in (("reason", "/private/path"), ("count", 2**54), ("frame", "120"), ("bytes", -1)):
            bad = deepcopy(value)
            bad["refusal"][key] = entry
            self.assertIsNone(w.node_refusal(b.json_bytes(bad)))
        value["protocol"] = "render-capture-profile-v1"
        self.assertIsNone(w.node_refusal(b.json_bytes(value)))

    def test_private_worker_failure_envelope_keeps_numeric_refusal_memory_and_reason(self):
        request = packet()[0]
        raw = b.json_bytes(request)
        (self.root / "request.json").write_bytes(raw)
        failure = BenchmarkError("profile_node_failed")
        failure.memory = memory_packet()
        failure.kill_reason = "spool_watchguard"
        failure.diagnostics = {"returncode": 1, "stderr_prefix": "offline_render_profile_refused"}
        failure.refusal = {"protocol": w.PROTOCOL, "diagnostic_status": "failed", "watchguard": True,
                           "refusal": {"reason": "spool_frame_bytes", "frame": 150, "count": 31, "bytes": 8*p.MIB+1}}
        stdout = Mock(buffer=io.BytesIO())
        with patch.object(w, "Path", return_value=self.root), patch.object(w, "supervise", side_effect=failure), \
                patch.object(w.sys, "stdout", stdout):
            with self.assertRaises(BenchmarkError):
                w.main()
        encoded = stdout.buffer.getvalue()
        self.assertLess(len(encoded), 32768)
        envelope = b.strict_json(encoded)
        self.assertEqual(envelope["kill_reason"], "spool_watchguard")
        self.assertEqual(envelope["memory"], failure.memory)
        self.assertEqual(envelope["refusal"], failure.refusal)
        parent_error = BenchmarkError("local_tool_failed")
        parent_error.failure_stdout = encoded
        parent_error.diagnostics = {"returncode": 1}
        folder = self.root / "failure"
        folder.mkdir()
        with patch.object(b, "guard"):
            p.save_failure(folder, request, parent_error, "worker")
        receipt = b.strict_json((folder / "failure.json").read_bytes())
        self.assertEqual(receipt["worker_failure"], envelope)
        self.assertEqual((folder / "failure.json").stat().st_mode & 0o777, 0o600)

    def test_post_node_protocol_failure_still_retains_before_after_memory(self):
        with patch.object(w, "isolation"), patch.object(w, "verify_sources"), patch.object(w, "api_evidence"), \
                patch.object(w.os, "makedirs"), patch.object(w, "memory_snapshot", return_value=memory_snapshot()) as probe, \
                patch.object(w, "bounded_run", return_value={"returncode": 0, "stdout": b"not json", "stderr": b""}):
            with self.assertRaises(BenchmarkError) as caught:
                w.supervise(self.root, packet()[0])
        self.assertEqual(probe.call_count, 2)
        self.assertEqual(caught.exception.memory, memory_packet())
        self.assertEqual(caught.exception.kill_reason, "post_node_validation_failure")

    def test_validator_only_checks_png_geometry_and_one_full_decode(self):
        probe = b.json_bytes({"streams": [{"codec_name": "png", "width": 2560, "height": 1440}]})
        with patch.object(b, "local", side_effect=[{"stdout": probe}, {"stdout": b"frame=1\nprogress=end\n"}]) as run:
            self.assertTrue(p.validate_png(self.root / "sample.png", self.deadline)["full_decode"])
        self.assertEqual(run.call_count, 2)
        self.assertNotIn("-vf", run.call_args.args[0])
        for raw in (b"frame=0\nprogress=end\n", b"frame=1\n"):
            with patch.object(b, "local", side_effect=[{"stdout": probe}, {"stdout": raw}]), self.assertRaises(BenchmarkError):
                p.validate_png(self.root / "sample.png", self.deadline)

    def run_fixture(self, worker=None, validator=None, capacity=None):
        return p.run_profile(self.root, packet()[0]["sources"], worker or (lambda *_: parsed()),
                             validator or (lambda *_: {"full_decode": True}), capacity or (lambda *_: None), self.deadline)

    def test_four_sequential_runs_save_and_decode_six_each_only(self):
        events = []
        validator = Mock(side_effect=lambda path, deadline: events.append(path.name) or {"full_decode": True})
        worker = Mock(side_effect=lambda *_: events.append("worker") or parsed())
        result = self.run_fixture(worker, validator)
        self.assertEqual(worker.call_count, 4)
        self.assertEqual(validator.call_count, 24)
        self.assertEqual([item["phase"] for item in result["runs"]], ["warmup", "measured", "measured", "measured"])
        self.assertEqual([i for i, event in enumerate(events) if event == "worker"], [0, 7, 14, 21])
        self.assertEqual(len(list(self.root.rglob("*.png"))), 24)
        p.validate_artifacts(self.root, result["runs"])

    def test_artifact_and_receipt_substitution_refuse(self):
        result = self.run_fixture()
        path = self.root / "run-00/source-120.png"
        original = path.read_bytes()
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(BenchmarkError, "saved_png_changed"):
            p.validate_artifacts(self.root, result["runs"])
        path.write_bytes(original)
        (self.root / "run-03/receipt.json").write_bytes(b"{}")
        with self.assertRaisesRegex(BenchmarkError, "receipt_changed"):
            p.validate_artifacts(self.root, result["runs"])

    def test_failure_has_profile_protocol_private_mode_no_retry_or_success(self):
        worker = Mock(side_effect=BenchmarkError("process_deadline"))
        with patch.object(b, "guard"), self.assertRaises(BenchmarkError):
            self.run_fixture(worker)
        worker.assert_called_once()
        path = self.root / "run-00/failure.json"
        value = b.strict_json(path.read_bytes())
        self.assertEqual(value["protocol"], w.PROTOCOL)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.root / "report.json").exists())

    def test_late_validation_failure_retains_previous_runs_and_new_png(self):
        calls = [0]

        def validate(*_):
            calls[0] += 1
            if calls[0] == 7:
                raise BenchmarkError("profile_png_decode")
            return {"full_decode": True}

        with patch.object(b, "guard"), self.assertRaises(BenchmarkError):
            self.run_fixture(validator=validate)
        self.assertTrue((self.root / "run-00/receipt.json").exists())
        self.assertTrue((self.root / "run-01/source-120.png").exists())
        self.assertTrue((self.root / "run-01/failure.json").exists())
        self.assertFalse((self.root / "run-02").exists())

    def test_final_atomic_publication_guards_preserve_provisional(self):
        result = self.run_fixture()
        report = {"protocol": w.PROTOCOL, **result}

        def late(_reserve=0):
            p.validate_artifacts(self.root, result["runs"])
            if (self.root / "report.provisional.json").exists():
                (self.root / "run-00/source-120.png").write_bytes(b"late change")
                p.validate_artifacts(self.root, result["runs"])

        with self.assertRaises(BenchmarkError):
            b.publish_report(self.root, report, late, self.deadline)
        self.assertTrue((self.root / "report.provisional.json").exists())
        self.assertFalse((self.root / "report.json").exists())

    def test_main_late_source_capacity_deadline_and_success(self):
        for fault in (None, "source", "capacity", "deadline", "receipt"):
            output = self.root / str(fault)
            output.mkdir()
            fixture = self.root / (str(fault)+".json")
            fixture.write_bytes(b"fixture")
            paths = {"baseline_script.json": fixture}
            clock = [0]

            def guard(*_args, **_kwargs):
                if (output / "report.provisional.json").exists():
                    if fault == "source":
                        fixture.write_bytes(b"changed")
                    elif fault == "capacity":
                        raise BenchmarkError("free_space_floor")
                    elif fault == "deadline":
                        clock[0] = p.LIMITS["shared_seconds"] + 1

            with ExitStack() as stack:
                stack.enter_context(patch.object(sys, "argv", ["profile", "--image", "sha256:"+"a"*64]))
                stack.enter_context(patch.object(p.os, "getuid", return_value=1000))
                stack.enter_context(patch.object(p.tempfile, "mkdtemp", return_value=str(output)))
                # The real capacity floor is for benchmark runs; unit tests must not depend on host disk.
                stack.enter_context(patch.object(p.shutil, "disk_usage", return_value=Mock(free=p.LIMITS["initial_free_bytes"])))
                stack.enter_context(patch.object(p, "source_paths", return_value=paths))
                stack.enter_context(patch.object(b, "BASELINE_SHA256", b.sha(b"fixture")))
                stack.enter_context(patch.object(b, "local", return_value={"stdout": b"synthetic version\n"}))
                stack.enter_context(patch.object(b.shutil, "which", return_value=str(fixture)))
                stack.enter_context(patch.object(p, "run_profile", return_value={"runs": [], "summary": {}}))
                stack.enter_context(patch.object(b, "guard", side_effect=guard))
                stack.enter_context(patch.object(b.time, "monotonic", side_effect=lambda: clock[0]))
                stack.enter_context(patch.object(b, "bounded_run", side_effect=AssertionError("no processes")))
                if fault == "receipt":
                    def artifacts(*_):
                        if (output / "report.provisional.json").exists():
                            raise BenchmarkError("profile_receipt_changed")
                    stack.enter_context(patch.object(p, "validate_artifacts", side_effect=artifacts))
                stdout = stack.enter_context(redirect_stdout(io.StringIO()))
                if fault:
                    with self.assertRaises(BenchmarkError):
                        p.main()
                    self.assertFalse((output / "report.json").exists())
                    self.assertTrue((output / "report.provisional.json").exists())
                    self.assertEqual(stdout.getvalue(), "")
                else:
                    p.main()
                    value = b.strict_json((output / "report.json").read_bytes())
                    self.assertEqual(value["protocol"], w.PROTOCOL)
                    self.assertFalse(value["upload_eligible"])
                    self.assertEqual(set(value["checks"].values()), {"not_run"})

    def test_audited_child_profile_writes_only_owned_output_no_network_or_subprocess(self):
        code = r'''
import sys, pathlib
sys.path.insert(0, sys.argv[1])
import test_render_profile as t
p,b=t.p,t.b
root=pathlib.Path(sys.argv[2])
def audit(event,args):
    if event.startswith(('socket.','subprocess.','os.system','os.exec','os.spawn')):
        raise AssertionError('external operation')
    if event=='open':
        name,mode,flags=args
        if isinstance(name,(str,bytes)):
            name=str(name)
            if any(part in name for part in ('/etc/n8n','/run/video-factory','/video-factory/data','delivery.json')):
                raise AssertionError('private/runtime read')
            if (isinstance(mode,str) and any(c in mode for c in 'wax+') or flags & 3) and not name.startswith(str(root)+'/'):
                raise AssertionError('foreign write')
sys.addaudithook(audit)
result=p.run_profile(root,t.packet()[0]['sources'],lambda *_:t.parsed(),lambda *_:{'full_decode':True},lambda *_:None,1e20)
p.validate_artifacts(root,result['runs'])
b.publish_report(root,{'protocol':p.PROTOCOL,**result},lambda *_:p.validate_artifacts(root,result['runs']),1e20)
assert len(list(root.rglob('*.png')))==24
'''
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code, str(p.ROOT / "tests"), str(self.root)],
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr.decode())


class NodeContracts(unittest.TestCase):
    def node(self, code):
        result = subprocess.run([shutil.which("node"), "-e", code], cwd=p.ROOT,
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        return result.stdout

    def test_real_ts_timing_normalizer_and_fixture_boundaries(self):
        self.node(r'''
const assert=require('node:assert/strict'),fs=require('node:fs');
const p=require('./tests/render_profile.cjs'),ts=require('./video-factory/remotion/node_modules/typescript');
const fixture=JSON.parse(fs.readFileSync('./tests/fixtures/video_factory/baseline_script.json'));
assert.deepEqual(p.timingProof(fixture,'./video-factory/remotion/src',ts),[
 {id:'code',start_frame:90,end_frame:198,sampled_frames:78},
 {id:'diagram',start_frame:198,end_frame:307,sampled_frames:102}]);
fixture.sections[0].duration_seconds=4;
assert.throws(()=>p.timingProof(fixture,'./video-factory/remotion/src',ts));
''')

    def test_pinned_native_pattern_produces_exact_180_source_names(self):
        self.node(r'''
const a=require('node:assert/strict');
const {getFrameOutputFileName,getFilePadLength}=require('./video-factory/remotion/node_modules/@remotion/renderer/dist/get-frame-padded-index.js');
a.equal(getFilePadLength({lastFrame:299,totalFrames:180,countType:'actual-frames'}),3);
for(let frame=120;frame<=299;frame++)a.equal(getFrameOutputFileName({index:frame-120,frame,imageFormat:'png',countType:'actual-frames',lastFrame:299,totalFrames:180,imageSequencePattern:'source-[frame].[ext]'}),`source-${frame}.png`);
''')

    def test_synchronous_timing_only_callbacks_exact_no_io_or_hashing(self):
        self.node(r'''
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const moduleStub={exports:{}};
vm.runInNewContext(fs.readFileSync('./tests/render_profile.cjs','utf8'),{module:moduleStub,require:name=>{
 if(name==='./render_benchmark.cjs')return require('./tests/render_benchmark.cjs');
 if(name==='node:crypto')return {createHash(){throw Error('hash in callback forbidden')}};
 if(name==='node:fs')return new Proxy({},{get(){throw Error('IO in callback forbidden')}});
 return require(name);
},Buffer,console});
const capture=moduleStub.exports.collector();
// Deliberately reversed source completion order, contiguous completion counts.
for(let ordinal=1;ordinal<=180;ordinal++){
 const frame=300-ordinal;
 assert.equal(capture.onFrameUpdate(ordinal,frame,0),undefined);
}
const records=capture.finish();assert.equal(records.length,180);
assert.equal(records[0].completion_ordinal,180);assert.equal(capture.onFrameBuffer,undefined);
assert.throws(()=>capture.finish());assert.throws(()=>capture.onFrameUpdate(181,120,0));
''')

    def test_invalid_missing_retry_duplicate_nonfinite_timing(self):
        self.node(r'''
const p=require('./tests/render_profile.cjs'),a=require('node:assert/strict');
for(const frame of [119,300,120.5,NaN])a.throws(()=>p.collector().onFrameUpdate(1,frame,1));
let c;
for(const ms of [-1,NaN,Infinity,'1',null]){
 c=p.collector();a.throws(()=>c.onFrameUpdate(1,120,ms));
}
c=p.collector();a.throws(()=>c.finish());a.throws(()=>c.onFrameUpdate(2,120,1));
c.onFrameUpdate(1,120,1);try{c.onFrameUpdate(2,120,1);a.fail();}catch(error){a.equal(error.refusal.reason,'timing_duplicate');a.equal(error.refusal.frame,120);}
a.throws(()=>c.finish());
const options=p.captureOptions();a.equal(options.imageFormat,'png');a.equal(options.concurrency,2);
a.equal(options.scale,4/3);a.ok(!('codec' in options));a.ok(!('colorSpace' in options));
a.equal(options.outputDir,'/tmp/profile-capture');a.equal(options.imageSequencePattern,'source-[frame].[ext]');a.equal(options.everyNthFrame,1);
''')

    def spool_node(self, code):
        self.node(r'''
const fs=require('node:fs'),vm=require('node:vm'),a=require('node:assert/strict');
const root=fs.mkdtempSync('/tmp/opencode/profile-spool-unit-');fs.chmodSync(root,0o700);
const fakefs=Object.create(fs);
fakefs.statfsSync=()=>({type:0x01021994,bsize:4096,blocks:262144,bavail:200000});
const moduleStub={exports:{}};
vm.runInNewContext(fs.readFileSync('./tests/render_profile.cjs','utf8'),{module:moduleStub,Buffer,console,
 require:name=>name==='node:fs'?fakefs:name==='./render_benchmark.cjs'?require('./tests/render_benchmark.cjs'):require(name),
 setInterval:callback=>{globalThis.tick=callback;return 123;},clearInterval:id=>a.equal(id,123)});
const p=moduleStub.exports;
const populate=()=>{for(let frame=120;frame<=299;frame++)fs.writeFileSync(`${root}/source-${frame}.png`,'png-'+frame,{mode:0o600});};
const timings=()=>Array.from({length:180},(_,index)=>({source_frame:120+index,output_index:index,completion_ordinal:index+1,successful_attempt_wall_ms:0}));
try {
''' + code + r'''
} finally {fs.rmSync(root,{recursive:true,force:true});}
''')

    def test_spool_real_files_metadata_join_hash_all_transport_six_only(self):
        self.spool_node(r'''
populate();let reads=0,active=0;
fakefs.openSync=(...args)=>{a.equal(active,0);active++;reads++;return fs.openSync(...args);};
fakefs.closeSync=fd=>{active--;return fs.closeSync(fd);};
const result=p.hashSpool(root,timings());
a.equal(reads,180);a.equal(active,0);a.equal(result.records.length,180);a.equal(Object.keys(result.samples).length,6);
a.equal(result.total_spool_bytes,180*7);a.equal(result.spool.file_count,180);
a.deepEqual(Object.keys(result.samples),['120','150','180','220','250','280']);
for(const frame of p.SAMPLES)a.equal(Buffer.from(result.samples[frame],'base64').toString(),'png-'+frame);
''')

    def test_spool_missing_extra_name_symlink_hardlink_directory_before_any_hash(self):
        self.spool_node(r'''
populate();fakefs.openSync=()=>{throw Error('hash before metadata admission')};
fs.unlinkSync(`${root}/source-299.png`);a.throws(()=>p.hashSpool(root,timings()),error=>error.refusal.reason==='spool_file_count');
fs.writeFileSync(`${root}/source-299.png`,'png',{mode:0o600});
fs.writeFileSync(`${root}/extra.png`,'png',{mode:0o600});a.throws(()=>p.hashSpool(root,timings()),error=>['spool_file_count','spool_name'].includes(error.refusal.reason));fs.unlinkSync(`${root}/extra.png`);
fs.renameSync(`${root}/source-120.png`,`${root}/source-0120.png`);a.throws(()=>p.hashSpool(root,timings()),error=>error.refusal.reason==='spool_name');fs.renameSync(`${root}/source-0120.png`,`${root}/source-120.png`);
fs.unlinkSync(`${root}/source-120.png`);fs.symlinkSync(`${root}/source-121.png`,`${root}/source-120.png`);a.throws(()=>p.hashSpool(root,timings()),error=>error.refusal.reason==='spool_file_type');fs.unlinkSync(`${root}/source-120.png`);
fs.linkSync(`${root}/source-121.png`,`${root}/source-120.png`);a.throws(()=>p.hashSpool(root,timings()),error=>error.refusal.reason==='spool_file_type');fs.unlinkSync(`${root}/source-120.png`);
fs.mkdirSync(`${root}/source-120.png`,0o700);a.throws(()=>p.hashSpool(root,timings()),error=>error.refusal.reason==='spool_file_type');
''')

    def test_spool_frame_total_physical_tmpfs_limits_and_timing_join_pre_hash(self):
        self.spool_node(r'''
populate();fakefs.openSync=()=>{throw Error('hash before all bounds')};
fs.truncateSync(`${root}/source-299.png`,8*1024**2+1);a.throws(()=>p.hashSpool(root,timings()),error=>error.refusal.reason==='spool_frame_bytes');
for(let frame=120;frame<=299;frame++)fs.truncateSync(`${root}/source-${frame}.png`,5*1024**2);
a.throws(()=>p.hashSpool(root,timings()),error=>error.refusal.reason==='spool_total_bytes');
for(let frame=120;frame<=299;frame++)fs.truncateSync(`${root}/source-${frame}.png`,1);
const lstat=fakefs.lstatSync;fakefs.lstatSync=path=>{const stat=Object.create(lstat(path));stat.blocks=2000000;return stat;};
a.throws(()=>p.hashSpool(root,timings()),error=>error.refusal.reason==='spool_total_bytes');fakefs.lstatSync=lstat;
for(const volume of [{type:123,bsize:4096,blocks:262144,bavail:200000},{type:0x01021994,bsize:4096,blocks:524288,bavail:200000},{type:0x01021994,bsize:4096,blocks:262144,bavail:1}]){
 fakefs.statfsSync=()=>volume;a.throws(()=>p.hashSpool(root,timings()),error=>error.refusal.reason==='spool_tmpfs');
}
fakefs.statfsSync=()=>({type:0x01021994,bsize:4096,blocks:262144,bavail:200000});
const bad=timings();bad[179].source_frame=120;a.throws(()=>p.hashSpool(root,bad),error=>error.refusal.reason==='spool_timing_join');
''')

    def test_spool_watchguard_cancels_native_capture_and_preserves_numeric_reason(self):
        self.spool_node(r'''
populate();let cancelled=0;const watch=p.watchSpool(root,()=>cancelled++);
globalThis.tick();a.equal(cancelled,0);fs.truncateSync(`${root}/source-150.png`,8*1024**2+1);globalThis.tick();a.equal(cancelled,1);
globalThis.tick();a.equal(cancelled,1);
a.throws(()=>watch.stop(),error=>error.watchguard===true&&error.refusal.reason==='spool_frame_bytes'&&error.refusal.frame===150&&error.refusal.bytes===8*1024**2+1);
a.ok(fs.existsSync(`${root}/source-150.png`));
''')

    def test_spool_growth_during_bounded_single_file_read_refuses(self):
        self.spool_node(r'''
populate();let calls=0;
fakefs.readSync=(fd,buffer,offset,length,position)=>{
 const read=fs.readSync(fd,buffer,offset,length,position);
 if(calls++===0)fs.appendFileSync(`${root}/source-120.png`,'more');
 a.ok(buffer.length<=8*1024**2+1);return read;
};
a.throws(()=>p.hashSpool(root,timings()),error=>error.refusal.reason==='spool_file_changed'&&error.refusal.frame===120);
''')

    def test_stub_main_public_api_timer_options_pins_and_close_order(self):
        # VM-only file and renderer stubs; real pure timing TS is evaluated.
        self.node(r'''
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto');
const ts=require('./video-factory/remotion/node_modules/typescript');
const source=fs.readFileSync('./tests/render_profile.cjs','utf8');
const fixture=fs.readFileSync('./tests/fixtures/video_factory/baseline_script.json');
const hash=x=>crypto.createHash('sha256').update(x).digest('hex');
async function test(fault){
 let clock=0n,capturing=false,post=false,closed=false,stdout='',rendered=false,downloads;
 const root=fs.mkdtempSync('/tmp/opencode/profile-main-stub-'),spool=root+'/capture';
 const browser={close:async()=>{assert.equal(post,false);closed=true;clock+=9000000000n;}};
 const info={remotion:'4.0.550',version:'158.0.8127.2',path:'/app/remotion/node_modules/.remotion/chrome',binarySha256:hash('browser')};
 const fakefs=Object.create(fs);
 const map=path=>typeof path==='string'?path.replace('/tmp/profile-capture',spool):path;
 for(const method of ['mkdirSync','lstatSync','opendirSync','openSync'])fakefs[method]=(...args)=>fs[method](map(args[0]),...args.slice(1));
 fakefs.statfsSync=()=>({type:0x01021994,bsize:4096,blocks:262144,bavail:200000});
 fakefs.readFileSync=function(path){
  if(path.endsWith('browser.json'))return JSON.stringify(info);
  if(path===info.path)return Buffer.from('browser');
  if(path.endsWith('request.json'))return JSON.stringify({protocol:'render-capture-profile-v2',sources:{}});
  if(path.endsWith('baseline_script.json'))return fixture;
  if(path.endsWith('visualBeats.ts')||path.endsWith('claimReferences.ts')||path.endsWith('AgentSkillsVideo.tsx'))return fs.readFileSync(path.replace('/app/remotion','./video-factory/remotion'),'utf8');
  if(fault==='evidence'&&path.includes('/node_modules/')&&path.endsWith('render-frames.js'))return 'drift';
  return 'frozen bytes';
 };
 const renderer={
  makeCancelSignal:()=>({cancel(){},cancelSignal(){}}),
  openBrowser:async(_kind,opts)=>{assert.equal(opts.chromiumOptions.gl,'swiftshader');downloads=opts.onBrowserDownload;return browser;},
  selectComposition:async()=>({width:1920,height:1080,fps:30,durationInFrames:567}),
  renderMedia:()=>{throw Error('MP4 forbidden')},
  renderFrames:async opts=>{
   rendered=true;capturing=true;assert.equal(opts.outputDir,'/tmp/profile-capture');assert.ok(!('onFrameBuffer' in opts));assert.ok(!('codec' in opts));assert.ok(!('ffmpegOverride' in opts));
   assert.equal(opts.concurrency,2);assert.equal(opts.imageFormat,'png');assert.equal(opts.scale,4/3);
   assert.equal(opts.imageSequencePattern,'source-[frame].[ext]');assert.equal(opts.everyNthFrame,1);
   if(fault!=='missingStart')opts.onStart({frameCount:180,resolvedConcurrency:2,parallelEncoding:fault==='parallel'});
   if(fault==='duplicateStart')opts.onStart({frameCount:180,resolvedConcurrency:2,parallelEncoding:false});
   for(let count=1;count<=180;count++){fs.writeFileSync(`${spool}/source-${119+count}.png`,'png',{mode:0o600});opts.onFrameUpdate(count,119+count,0);}
   clock=2000000000n;capturing=false;
  }
 };
 const req=name=>{
  if(name==='typescript')return ts;
  if(name.endsWith('/package.json'))return {version:'4.0.550'};
  if(name==='@remotion/compositor-linux-x64-gnu')return {dir:'/app/remotion/node_modules/@remotion/compositor-linux-x64-gnu'};
  if(name==='@remotion/renderer')return renderer;
  if(name==='@remotion/bundler')return {bundle:async opts=>{assert.equal(opts.enableCaching,false);assert.equal(opts.publicDir,null);return 'local-bundle';}};
  throw Error(name);
 };
 const moduleStub={exports:{}};
 const sandbox={module:moduleStub,Buffer,console,setInterval:()=>123,clearInterval:id=>assert.equal(id,123),process:{platform:'linux',arch:'x64',version:'v24.22.2',umask:mode=>assert.equal(mode,0o077),
  report:{getReport:()=>({header:{glibcVersionRuntime:'2.36'}})},hrtime:{bigint:()=>clock},stdout:{write:value=>{assert.ok(closed);stdout=value;}}},
  require:name=>{
   if(name==='node:fs')return fakefs;
   if(name==='node:module')return {createRequire:()=>req};
   if(name==='node:crypto')return {createHash(){assert.equal(capturing,false);if(rendered){assert.ok(closed);post=true;clock+=1000000000n;}return crypto.createHash('sha256')}};
   if(name==='./render_benchmark.cjs')return require('./tests/render_benchmark.cjs');
   return require(name);
  }};
 try {vm.runInNewContext(source,sandbox);
 if(fault){await assert.rejects(moduleStub.exports.main());assert.equal(stdout,'');return;}
 await moduleStub.exports.main();const result=JSON.parse(stdout);assert.equal(result.captureSeconds,2);
 assert.equal(result.start.parallelEncoding,false);assert.equal(result.records.length,180);
 assert.throws(downloads);assert.ok(closed);assert.equal(Object.keys(result.samples).length,6);
 }finally{fs.rmSync(root,{recursive:true,force:true});}
}
(async()=>{for(const fault of [null,'parallel','missingStart','duplicateStart','evidence'])await test(fault);})().catch(error=>{console.error(error);process.exitCode=1});
''')


if __name__ == "__main__":
    unittest.main()
