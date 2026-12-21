"""G1c offline contracts: synthetic VM adapters only, no browser/container/network."""
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
import base64
import hashlib
import io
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
import run_render_bundle_cache as C
import render_bundle_cache_worker as W
import run_render_benchmark as B
import render_profile_worker as PW
from render_benchmark_worker import BenchmarkError, RSS_SCOPE, COMPONENTS


def snapshot(kills=0):
    return {"events_status": "known", "events": {"oom": 0, "oom_kill": kills},
            "peak_status": "known", "memory_peak_bytes": 12345}


def packet():
    sources = {"remotion/" + name: B.sha(name.encode()) for name in ("package.json", "package-lock.json", "src/index.ts")}
    sources.update({"bundler-evidence/" + name: B.sha(name.encode()) for name in W.EVIDENCE})
    sources.update({"renderer-evidence/" + name: B.sha(name.encode()) for name in W.RENDERER_EVIDENCE})
    source = [{"path": name[9:], "bytes": 10, "sha256": value} for name, value in sorted(sources.items()) if name.startswith("remotion/")]
    comment = deepcopy(source)
    comment[-1].update(bytes=10 + len(C.COMMENT), sha256=B.sha(b"synthetic source comment"))
    request = {"protocol": W.PROTOCOL, "sources": sources, "image": "sha256:" + "a" * 64,
               "source_inventory": {"base": source, "comment": comment}}
    identity = {"image": request["image"], "node": "v24.22.2", "components": COMPONENTS,
        "platform": {"os": "linux", "arch": "x64", "glibc": "2.36"},
        "browser": {"remotion": "4.0.550", "version": "158.0.8127.2", "binarySha256": "b" * 64,
                    "path": "/app/remotion/node_modules/.remotion/synthetic-chrome"},
        "packageSha256": sources["remotion/package.json"], "lockSha256": sources["remotion/package-lock.json"]}
    cases, entries, pngs = [], {}, {}
    for name, counts in zip(C.CASES, C.COUNTS):
        inputs = C.expected_inputs(request, identity, name)
        files = [{"path": "bundle.js", "bytes": 9, "sha256": B.sha(b"synthetic")}]
        files += [{**f, "path": "public/" + f["path"]} for f in inputs["stablePublic"]]
        manifest = {"protocol": W.PROTOCOL, "key": C.key_of(inputs), "inputs": inputs, "files": files}
        assets = [C.job_asset(name[-1])] if name in ("job-A", "job-B") else []
        frames = list(C.SAMPLES) if name in ("cold", "hit", "control") else [250] if assets else []
        hit = counts[0] == counts[1]
        cases.append({"name": name, "key": manifest["key"], "producer": manifest, "hit": hit,
            "bundle_calls_before": counts[0], "bundle_calls_after": counts[1], "compile_seconds": 0 if hit else .01,
            "lookup_validation_seconds": .001 if hit else 0, "view_copy_seconds": .001,
            "view": sorted([*files, *[{**a, "path": "public/" + a["path"]} for a in assets]], key=lambda f: f["path"]),
            "assets": assets, "samples": frames})
        if name != "control":
            entries[manifest["key"]] = manifest
        for frame in frames:
            png = f"synthetic undecoded PNG {frame} {name if assets else 'baseline'}".encode()
            pngs[f"{name}-{frame}"] = {"bytes": len(png), "sha256": B.sha(png), "base64": base64.b64encode(png).decode()}
    invalidations = {}
    for dimension in ("lock", "browser"):
        changed = deepcopy(cases[0]["producer"]["inputs"])
        if dimension == "lock":
            next(f for f in changed["source"] if f["path"] == "package-lock.json")["sha256"] = "0" * 64
        else:
            changed["identity"]["browser"]["binarySha256"] = "0" * 64
        invalidations[dimension] = {"key": C.key_of(changed), "refused": True, "bundle_calls": 5}
    response = {"protocol": W.PROTOCOL, "request_sha256": B.sha(B.json_bytes(request)), "sources": sources,
        "browser_binding": {"bytes": 205610048, "sha256": "b" * 64},
        "api_evidence": {**{name: {"bytes": len(name), "sha256": sources["bundler-evidence/" + name]} for name in W.EVIDENCE},
            **{"renderer/" + name: {"bytes": len(name), "sha256": sources["renderer-evidence/" + name]} for name in W.RENDERER_EVIDENCE}},
        "isolation": {"uid": 1000, "gid": 1000, "cpu_max": "300000 100000", "memory_max": str(4 * 1024**3),
            "swap_max": "0", "pids_max": "512", "root_readonly": True, "cap_eff": "0", "no_new_privs": "1",
            "interfaces": ["lo"], "uid_map": "0 1000 1\n1 100000 65536"},
        "memory": PW.memory_telemetry(snapshot(), snapshot()),
        "measurement": {"returncode": 0, "wall_seconds": 3, "max_rss_kib": 12345, "rss_scope": RSS_SCOPE},
        "node": {"identity": identity, "recipe": C.RECIPE, "bundleCacheEnabled": False, "cases": cases,
            "entries": list(entries.values()), "invalidations": invalidations, "stale_A_refused": True, "bundle_calls": 5,
            "pngs": pngs, "transport_bytes": sum(p["bytes"] for p in pngs.values()), "workspace_bytes": 768 * C.MIB}}
    # Serialize/decode severs shared mutable fixture references, like a real wire packet.
    return request, B.strict_json(B.json_bytes(response))


def parsed():
    request, response = packet()
    return C.parse_response(B.json_bytes(response), B.json_bytes(request), request)


class CacheContracts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="cache-unit-", dir="/tmp/opencode")))
        self.deadline = time.monotonic() + 30

    def parse(self, response):
        request = packet()[0]
        return C.parse_response(B.json_bytes(response), B.json_bytes(request), request)

    def test_strict_packet_preserves_producer_manifests_and_twenty_samples(self):
        value = parsed()
        self.assertEqual(len(value["pngs"]), 20)
        self.assertEqual(len(value["node"]["entries"]), 4)
        self.assertEqual([c["bundle_calls_after"] for c in value["node"]["cases"]], [1, 1, 2, 3, 4, 5, 5, 5])
        self.assertNotIn("base64", next(iter(value["node"]["pngs"].values())))

    def test_protocol_source_identity_isolation_evidence_and_measurement_refusals(self):
        changes = [lambda v: v.update(protocol="old"), lambda v: v.update(extra=True),
            lambda v: v.update(request_sha256="0" * 64), lambda v: v.update(sources={}),
            lambda v: v["isolation"].update(interfaces=["lo", "eth0"]),
            lambda v: v["api_evidence"].pop(W.EVIDENCE[0]),
            lambda v: v["api_evidence"][W.EVIDENCE[0]].update(sha256="0" * 64),
            lambda v: v["node"]["identity"].update(node="v22.1.0"),
            lambda v: v["node"]["identity"]["browser"].update(path="/tmp/chrome"),
            lambda v: v["node"]["identity"].update(lockSha256="0" * 64),
            lambda v: v["browser_binding"].update(bytes=256 * C.MIB + 1),
            lambda v: v["browser_binding"].update(bytes=True),
            lambda v: v["browser_binding"].update(sha256="0" * 64),
            lambda v: v["node"].update(bundleCacheEnabled=True), lambda v: v["node"].update(bundle_calls=6),
            lambda v: v["node"].update(stale_A_refused=False), lambda v: v["node"].update(workspace_bytes=1024**3),
            lambda v: v["measurement"].update(returncode=True), lambda v: v["measurement"].update(rss_scope="aggregate"),
            lambda v: v["measurement"].update(wall_seconds=0)]
        for change in changes:
            value = packet()[1]
            change(value)
            with self.subTest(change=change), self.assertRaises(BenchmarkError):
                self.parse(value)

    def test_key_inputs_are_domain_separated_order_independent_and_complete(self):
        request, value = packet()
        baseline = value["node"]["cases"][0]["producer"]["inputs"]
        key = C.key_of(baseline)
        self.assertEqual(key, C.key_of(dict(reversed(list(baseline.items())))))
        for name in baseline:
            changed = deepcopy(baseline)
            changed[name] = None
            self.assertNotEqual(key, C.key_of(changed), name)
        self.assertNotEqual(key, B.sha(B.json_bytes(baseline)))
        self.assertEqual(len(request["source_inventory"]), 2)

    def test_false_hit_counts_timing_producer_public_and_view_refuse(self):
        changes = [lambda n: n["cases"].pop(), lambda n: n["cases"][1].update(bundle_calls_after=2),
            lambda n: n["cases"][1].update(hit=False), lambda n: n["cases"][1].update(compile_seconds=.1),
            lambda n: n["cases"][0].update(compile_seconds=0), lambda n: n["cases"][0].update(lookup_validation_seconds=.1),
            lambda n: n["cases"][1].update(lookup_validation_seconds=0),
            lambda n: n["cases"][0].update(view_copy_seconds=-1),
            lambda n: n["cases"][0].update(compile_seconds=999),
            lambda n: n["cases"][1]["producer"]["files"][0].update(sha256="0" * 64),
            lambda n: n["cases"][4]["producer"]["inputs"].update(stablePublic=[]),
            lambda n: n["cases"][7].update(assets=[C.job_asset("A")]),
            lambda n: n["cases"][7]["view"].append({"path": "undeclared.svg", "bytes": 1, "sha256": "a" * 64}),
            lambda n: n["entries"].pop(), lambda n: n["invalidations"]["lock"].update(refused=False),
            lambda n: n["invalidations"]["lock"].update(refused=1),
            lambda n: n["recipe"].update(enableCaching=0),
            lambda n: n["invalidations"]["browser"].update(bundle_calls=6),
            lambda n: n["cases"][0]["samples"].append(299)]
        for change in changes:
            value = packet()[1]
            change(value["node"])
            with self.subTest(change=change), self.assertRaises(BenchmarkError):
                self.parse(value)

    def test_inventory_refuses_generated_unsafe_duplicates_order_depth_and_limits(self):
        for name in ("generated/job_A/trap.svg", "public/job_A.svg", "../escape", "/absolute", "a//b", "a/../b", "a?b", "/".join(["a"] * 18)):
            with self.subTest(name=name), self.assertRaises(BenchmarkError):
                C.inventory([{"path": name, "bytes": 1, "sha256": "a" * 64}])
        good = {"path": "bundle.js", "bytes": 1, "sha256": "a" * 64}
        for files in ([good, good], [{**good, "bytes": True}], [{**good, "bytes": 32 * C.MIB + 1}],
                      [{**good, "sha256": "bad"}], [good] * 4097):
            with self.assertRaises(BenchmarkError):
                C.inventory(files)

    def test_png_tamper_missing_extra_base64_parity_and_total_refuse(self):
        changes = [lambda n: n["pngs"].pop("cold-120"), lambda n: n["pngs"].update(extra={}),
            lambda n: n["pngs"]["cold-120"].update(base64="!"),
            lambda n: n["pngs"]["cold-120"].update(sha256="0" * 64),
            lambda n: n["pngs"]["cold-120"].update(bytes=8 * C.MIB + 1),
            lambda n: n.update(transport_bytes=1),
            lambda n: n["pngs"].update({"job-B-250": n["pngs"]["job-A-250"]}),
            lambda n: n["pngs"].update({"hit-120": n["pngs"]["cold-150"]})]
        for change in changes:
            value = packet()[1]
            change(value["node"])
            with self.subTest(change=change), self.assertRaises(BenchmarkError):
                self.parse(value)

    def test_duplicate_nonfinite_and_envelope_rejection(self):
        request = packet()[0]
        for raw in (b'{"a":1,"a":2}', b'{"x":NaN}', b'[]'):
            with self.assertRaises(BenchmarkError):
                C.parse_response(raw, B.json_bytes(request), request)
        with patch.object(C, "ENVELOPE_BYTES", 1), self.assertRaises(BenchmarkError):
            self.parse(packet()[1])

    def test_positive_oom_delta_refuses(self):
        value = packet()[1]
        value["memory"] = PW.memory_telemetry(snapshot(), snapshot(1))
        with self.assertRaisesRegex(BenchmarkError, "oom"):
            self.parse(value)

    def test_all_sources_fonts_frozen_helpers_and_pinned_public_hazards(self):
        paths = C.source_paths()
        sources = B.source_hashes(paths)
        self.assertEqual(sources["baseline_script.json"], B.BASELINE_SHA256)
        self.assertIn("remotion/src/fonts/dm-sans-latin.woff2", paths)
        self.assertIn("helpers/render_profile_worker.py", paths)
        self.assertNotIn("operations/bundle-cache.md", paths)  # Result documentation is not a compiler input.
        B.freeze(paths, self.root / "frozen", sources)
        W.verify_sources(self.root / "frozen", sources)
        inventory = C.source_inventory(paths)
        base = next(f for f in inventory["base"] if f["path"] == C.RECIPE["entry"])
        comment = next(f for f in inventory["comment"] if f["path"] == C.RECIPE["entry"])
        self.assertEqual(comment["bytes"], base["bytes"] + len(C.COMMENT))
        bundle = paths["bundler-evidence/bundle.js"].read_text()
        self.assertIn("node_path_1.default.join(resolvedRemotionRoot, 'public')", bundle)
        self.assertIn("options.publicDir)", bundle)
        self.assertIn("promises.symlink(realpath, destPath", paths["bundler-evidence/copy-dir.js"].read_text())  # 4.0.550 adds a Windows-only type argument
        (self.root / "frozen/bundler-evidence/bundle.js").write_bytes(b"tamper")
        with self.assertRaisesRegex(BenchmarkError, "source_changed"):
            W.verify_sources(self.root / "frozen", sources)

    def test_installed_evidence_must_match_and_is_not_overlaid(self):
        installed = self.root / "installed"
        installed.mkdir()
        paths = {}
        for name in W.EVIDENCE:
            file = installed / name
            file.write_bytes(name.encode())
            paths["bundler-evidence/" + name] = file
        sources = B.source_hashes(paths)
        B.freeze(paths, self.root / "frozen", sources)
        renderer = self.root / "renderer"
        renderer.mkdir()
        for name in W.RENDERER_EVIDENCE:
            (renderer / name).write_bytes(name.encode())
            sources["renderer-evidence/" + name] = B.sha(name.encode())
            target = self.root / "frozen/renderer-evidence" / name
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(name.encode())
        bindings = W.api_evidence(self.root / "frozen", sources, installed, renderer)
        self.assertEqual(set(bindings), set(W.EVIDENCE) | {"renderer/" + n for n in W.RENDERER_EVIDENCE})
        (installed / W.EVIDENCE[0]).write_bytes(b"tamper")
        with self.assertRaisesRegex(BenchmarkError, "installed_bundler"):
            W.api_evidence(self.root / "frozen", sources, installed, renderer)

    def test_command_replaces_exact_entry_only_and_never_mounts_dependencies(self):
        with patch.object(B.uuid, "uuid4", return_value=Mock(hex="fixed")):
            old = B.container_command(packet()[0]["image"], self.root, self.root / "cid")
            new = C.container_command(packet()[0]["image"], self.root, self.root / "cid")
        self.assertEqual(new[:-1], old[:-1])
        self.assertEqual(new[-1], "/benchmark-handoff/helpers/render_bundle_cache_worker.py")
        self.assertFalse(any("node_modules" in s for s in new if ":ro" in s))

    def test_worker_timeout_and_late_cleanup_refusal_release_owned_cid_once(self):
        for failure in ("process", "cleanup"):
            request, response = packet()
            result = {"stdout": B.json_bytes(response), "stderr": b"", "returncode": 0}
            with patch.object(B, "local", side_effect=BenchmarkError("deadline") if failure == "process" else None, return_value=result), \
                 patch.object(B, "cleanup_owned", side_effect=BenchmarkError("late_cleanup") if failure == "cleanup" else None) as cleanup:
                with self.assertRaises(BenchmarkError):
                    C.run_worker(request["image"], self.root, self.root, request, self.deadline)
            cleanup.assert_called_once_with(self.root / "worker.cid")

    def test_supervisor_uses_clean_bounded_wait4_and_rechecks_after_node(self):
        request, response = packet()
        events = []
        def evidence(*_):
            events.append("evidence")
            return response["api_evidence"]
        def run(command, timeout, **kwargs):
            events.append("wait4")
            self.assertEqual(command, ["node", str(self.root / "helpers/render_bundle_cache.cjs")])
            self.assertEqual(set(kwargs["env"]), {"PATH", "HOME", "LANG"})
            self.assertEqual(timeout, 110)
            self.assertEqual(kwargs["stdout_limit"], 96 * C.MIB)
            return {**response["measurement"], "stdout": B.json_bytes(response["node"]), "stderr": b""}
        with patch.object(W, "isolation", return_value=response["isolation"]), patch.object(W, "verify_sources"), \
             patch.object(W, "api_evidence", side_effect=evidence), patch.object(W.os, "makedirs"), \
             patch.object(W, "memory_snapshot", return_value=snapshot()), patch.object(W, "bounded_run", side_effect=run), \
             patch.object(Path, "read_bytes", return_value=B.json_bytes(response["node"]["identity"]["browser"])), \
             patch.object(W, "browser_binding", return_value=response["browser_binding"]):
            result = W.supervise(self.root, request)
        self.assertEqual(events, ["evidence", "wait4", "evidence"])
        self.assertEqual(result["memory"], response["memory"])
        self.assertEqual(result["browser_binding"], response["browser_binding"])

    def test_supervisor_timeout_nonzero_oom_and_post_identity_fail_closed(self):
        request, response = packet()
        for fault in ("timeout", "nonzero", "oom", "json", "browser"):
            with ExitStack() as stack:
                stack.enter_context(patch.object(W, "isolation"))
                stack.enter_context(patch.object(W, "verify_sources"))
                stack.enter_context(patch.object(W, "api_evidence"))
                stack.enter_context(patch.object(W.os, "makedirs"))
                stack.enter_context(patch.object(W, "memory_snapshot", side_effect=[snapshot(), snapshot(1 if fault == "oom" else 0)]))
                stack.enter_context(patch.object(W, "bounded_run", side_effect=BenchmarkError("process_deadline") if fault == "timeout" else None,
                    return_value={**response["measurement"], "returncode": 1 if fault == "nonzero" else 0,
                        "stdout": b"bad" if fault == "json" else B.json_bytes(response["node"]), "stderr": b""}))
                stack.enter_context(patch.object(Path, "read_bytes", return_value=b"{}"))
                with self.assertRaises((BenchmarkError, KeyError)) as caught:
                    W.supervise(self.root, request)
                self.assertIsNotNone(caught.exception.memory)

    def test_browser_input_streams_pinned_size_without_ordinary_binding_or_whole_file_read(self):
        path, size = self.root / "synthetic-browser", 205610048
        with path.open("wb") as handle:
            handle.truncate(size)  # Sparse input, not copied into any cache/output/workspace.
        digest, zero = hashlib.sha256(), bytes(W.BROWSER_CHUNK_BYTES)
        for _ in range(size // len(zero)):
            digest.update(zero)
        digest.update(zero[:size % len(zero)])
        reads, real_read = [], os.read
        def read(fd, count):
            self.assertTrue(0 < count <= 65536)
            chunk = real_read(fd, count)
            reads.append(len(chunk))
            return chunk
        with patch.object(W, "installed_binding", side_effect=AssertionError("ordinary 128-MiB helper forbidden")), \
             patch.object(Path, "read_bytes", side_effect=AssertionError("whole browser read forbidden")), \
             patch.object(W.os, "read", side_effect=read):
            binding = W.browser_binding(path, self.deadline)
        self.assertEqual(binding, {"bytes": size, "sha256": digest.hexdigest()})
        self.assertEqual(sum(reads), size)
        self.assertEqual(len(reads), (size + 65535) // 65536 + 1)
        self.assertEqual(C.LIMITS["entry_file_bytes"], 32 * C.MIB)
        self.assertEqual(C.LIMITS["entry_bytes"], 64 * C.MIB)
        self.assertEqual(C.LIMITS["transport_bytes"], 64 * C.MIB)
        self.assertEqual(C.LIMITS["browser_input_bytes"], 256 * C.MIB)

    def test_browser_oversize_zero_symlink_and_hardlink_refuse_before_reads(self):
        source = self.root / "browser"
        source.write_bytes(b"browser")
        linked = self.root / "linked"
        linked.symlink_to(source)
        huge = self.root / "huge"
        with huge.open("wb") as handle:
            handle.truncate(W.BROWSER_BYTES + 1)
        empty = self.root / "empty"
        empty.touch()
        for path in (linked, huge, empty):
            with patch.object(W.os, "open") as opened, self.assertRaisesRegex(BenchmarkError, "browser_input_file"):
                W.browser_binding(path, self.deadline)
            opened.assert_not_called()
        alias = self.root / "alias"
        os.link(source, alias)
        with patch.object(W.os, "read") as read, self.assertRaisesRegex(BenchmarkError, "browser_input_file"):
            W.browser_binding(source, self.deadline)
        read.assert_not_called()

    def test_browser_growth_path_replacement_metadata_change_and_late_deadline_close_fd(self):
        for fault in ("growth", "replace", "metadata", "deadline"):
            path = self.root / fault
            path.write_bytes(b"x" * 65539)
            path.chmod(0o600)
            clock, calls = [0], [0]
            real_read = os.read
            def read(fd, count):
                chunk = real_read(fd, count)
                calls[0] += 1
                if calls[0] == 1:
                    if fault == "growth":
                        with path.open("ab") as handle:
                            handle.write(b"y")
                    elif fault == "replace":
                        replacement = self.root / "replacement"
                        replacement.write_bytes(b"x" * 65539)
                        os.replace(replacement, path)
                    elif fault == "metadata":
                        path.chmod(0o644)
                    else:
                        clock[0] = 20
                return chunk
            reason = "browser_input_growth" if fault == "growth" else "browser_hash_deadline" if fault == "deadline" else "browser_input_changed"
            with patch.object(W.os, "read", side_effect=read), patch.object(W.os, "close", wraps=os.close) as closed, \
                 patch.object(W.time, "monotonic", side_effect=lambda: clock[0]), self.assertRaisesRegex(BenchmarkError, reason):
                W.browser_binding(path, 10)
            closed.assert_called_once()
            self.assertLessEqual(calls[0], 3)
        with self.assertRaisesRegex(BenchmarkError, "browser_input_io") as caught:
            W.browser_binding(self.root / "missing-private-name", self.deadline)
        self.assertNotIn("missing-private-name", str(caught.exception))

    def test_typed_node_refusal_projection_rejects_extra_unknown_raw_and_large_payloads(self):
        refusal = {"protocol": W.PROTOCOL, "diagnostic_status": "failed", "reason": "browser_input_file", "io": None}
        self.assertEqual(W.node_refusal(B.json_bytes(refusal)), refusal)
        self.assertEqual(W.node_refusal(B.json_bytes({**refusal, "reason": "cache_io_refused", "io": "ENOENT"}))["io"], "ENOENT")
        for value in ({**refusal, "extra": "private"}, {**refusal, "reason": "/private/secret"},
                      {**refusal, "io": "ENOENT"}, {**refusal, "reason": "cache_io_refused", "io": "private"},
                      {**refusal, "reason": ["browser_input_file"]}):
            self.assertIsNone(W.node_refusal(B.json_bytes(value)))
        for raw in (b"x" * 1025, b'{"reason":1,"reason":2}', b"raw API exception /private/secret"):
            self.assertIsNone(W.node_refusal(raw))
        success = {"returncode": 0, "stdout": B.json_bytes(packet()[1]), "stderr": b"private API exception"}
        safe = W.safe_process_diagnostics(success)
        self.assertEqual((safe["stdout_prefix"], safe["stderr_prefix"]), ("", ""))

    def test_supervisor_and_failure_receipt_preserve_only_typed_refusal_not_api_text_or_payload(self):
        request, response = packet()
        refusal = {"protocol": W.PROTOCOL, "diagnostic_status": "failed", "reason": "browser_hash_deadline", "io": None}
        for case in ("typed", "raw", "post-success", "guard"):
            result = {**response["measurement"], "returncode": 0 if case == "post-success" else 1,
                "stdout": B.json_bytes(refusal) if case == "typed" else B.json_bytes(response["node"]) if case == "post-success" else b"private-sentinel",
                "stderr": b"API exception /private-sentinel/credential"}
            guard_error = BenchmarkError("process_output_limit")
            guard_error.diagnostics = {"returncode": -9, "stdout_prefix": "private-sentinel", "stdout_truncated": False,
                                       "stderr_prefix": "private-sentinel"}
            with patch.object(W, "isolation", return_value=response["isolation"]), patch.object(W, "verify_sources"), \
                 patch.object(W, "api_evidence"), patch.object(W.os, "makedirs"), \
                 patch.object(W, "memory_snapshot", return_value=snapshot()), \
                 patch.object(W, "bounded_run", return_value=result, side_effect=guard_error if case == "guard" else None), \
                 patch.object(Path, "read_bytes", return_value=B.json_bytes(response["node"]["identity"]["browser"])), \
                 patch.object(W, "browser_binding", side_effect=BenchmarkError("browser_hash_deadline")):
                with self.assertRaises(BenchmarkError) as caught:
                    W.supervise(self.root, request)
            error = caught.exception
            self.assertNotIn("private-sentinel", B.json_bytes(error.diagnostics).decode())
            self.assertEqual(error.diagnostics["stdout_prefix"], B.json_bytes(refusal).decode() if case == "typed" else "")
            self.assertEqual(error.diagnostics["stderr_prefix"], "")
            self.assertNotIn("base64", B.json_bytes(error.diagnostics).decode())
            (self.root / "request.json").write_bytes(B.json_bytes(request))
            stdout = Mock(buffer=io.BytesIO())
            with patch.object(W, "Path", return_value=self.root), patch.object(W, "supervise", side_effect=error), \
                 patch.object(W.sys, "stdout", stdout), self.assertRaises(BenchmarkError):
                W.main()
            encoded = stdout.buffer.getvalue()
            failure = B.strict_json(encoded)
            self.assertEqual(failure["refusal"], refusal if case == "typed" else None)
            self.assertEqual(failure["reason"], "browser_hash_deadline" if case == "post-success" else
                             "process_output_limit" if case == "guard" else "cache_node_or_oom_refused")
            transport = BenchmarkError("local_tool_failed")
            transport.failure_stdout = encoded
            transport.diagnostics = {"returncode": 1, "stdout_prefix": "private-sentinel", "stdout_truncated": False,
                                     "stderr_prefix": "private-sentinel"}
            folder = self.root / case
            folder.mkdir()
            with patch.object(B, "guard"):
                C.save_failure(folder, request, transport, "worker_or_host_validation")
            saved = (folder / "failure.json").read_bytes()
            self.assertNotIn(b"private-sentinel", saved)
            self.assertNotIn(b"base64", saved)
            self.assertEqual(B.strict_json(saved)["worker_failure"]["refusal"], refusal if case == "typed" else None)

    def test_unknown_worker_api_error_and_foreign_failure_fields_are_not_forwarded(self):
        request = packet()[0]
        error = RuntimeError("API exception /private-sentinel/credential")
        self.assertEqual(W.worker_reason(error), "cache_worker_refused")
        self.assertEqual(W.worker_reason(OSError("/private-sentinel")), "cache_io_refused")
        refusal = {"protocol": W.PROTOCOL, "diagnostic_status": "failed", "reason": "private-sentinel", "io": None}
        failure = {"protocol": W.PROTOCOL, "diagnostic_status": "failed", "error": "private-sentinel",
            "request_sha256": B.sha(B.json_bytes(request)), "sources_sha256": B.sha(B.json_bytes(request["sources"])),
            "reason": "private-sentinel", "refusal": refusal, "extra": "private-sentinel",
            "memory": {"private-sentinel": "credential"},
            "process": {"returncode": 1, "stdout_prefix": "private-sentinel", "stdout_truncated": False,
                        "stderr_prefix": "private-sentinel"}}
        error.failure_stdout, error.diagnostics = B.json_bytes(failure), failure["process"]
        with patch.object(B, "guard"):
            C.save_failure(self.root, request, error, "worker_or_host_validation")
        raw = (self.root / "failure.json").read_bytes()
        self.assertNotIn(b"private-sentinel", raw)
        retained = B.strict_json(raw)["worker_failure"]
        self.assertEqual(retained["reason"], "cache_worker_refused")
        self.assertIsNone(retained["refusal"])
        self.assertIsNone(retained["memory"])

    def run_fixture(self, worker=None, validator=None, capacity=None, deadline=None):
        return C.run_trial(self.root, packet()[0], worker or (lambda *_: parsed()),
            validator or (lambda *_: {"full_decode": True}), capacity or (lambda *_: None), deadline or self.deadline)

    def test_three_sequential_workers_decode_twenty_each_and_exclude_warmup(self):
        events = []
        worker = Mock(side_effect=lambda *_: events.append("worker") or parsed())
        validator = Mock(side_effect=lambda *_: events.append("decode") or {"full_decode": True})
        result = self.run_fixture(worker, validator)
        self.assertEqual(worker.call_count, 3)
        self.assertEqual(validator.call_count, 60)
        self.assertEqual([i for i, e in enumerate(events) if e == "worker"], [0, 21, 42])
        self.assertEqual([r["phase"] for r in result["runs"]], ["warmup", "measured", "measured"])
        result["runs"][0]["worker"]["node"]["cases"][0]["compile_seconds"] = 99
        self.assertEqual(C.summarize(result["runs"])["cold"]["compile_seconds"]["values"], [.01, .01])

    def test_failed_worker_preserves_private_diagnostics_no_retry(self):
        worker = Mock(side_effect=BenchmarkError("deadline"))
        with patch.object(B, "guard"), self.assertRaises(BenchmarkError):
            self.run_fixture(worker)
        worker.assert_called_once()
        failure = self.root / "run-00/failure.json"
        self.assertEqual(failure.stat().st_mode & 0o777, 0o600)
        self.assertEqual(B.strict_json(failure.read_bytes())["protocol"], W.PROTOCOL)
        self.assertFalse((self.root / "report.json").exists())

    def test_late_decode_source_drift_and_deadline_never_publish_success(self):
        for fault in ("decode", "identity", "deadline"):
            folder = self.root / fault
            folder.mkdir()
            calls = [0]
            def worker(*_):
                calls[0] += 1
                value = parsed()
                if calls[0] == 2 and fault == "identity":
                    value["node"]["identity"]["node"] = "v24.0.1"
                return value
            validator = Mock(side_effect=BenchmarkError("decode_refused") if fault == "decode" else None, return_value={"full_decode": True})
            with patch.object(B, "guard"), self.assertRaises(BenchmarkError):
                C.run_trial(folder, packet()[0], worker, validator, lambda *_: None,
                            time.monotonic() - 1 if fault == "deadline" else self.deadline)
            self.assertFalse((folder / "report.json").exists())

    def test_saved_png_receipt_and_late_publication_tamper_refuse(self):
        result = self.run_fixture()
        C.validate_artifacts(self.root, result["runs"])
        file = self.root / "run-00/cold-120.png"
        original = file.read_bytes()
        file.write_bytes(b"tamper")
        with self.assertRaisesRegex(BenchmarkError, "saved_png"):
            C.validate_artifacts(self.root, result["runs"])
        file.write_bytes(original)
        def late(_reserve=0):
            if (self.root / "report.provisional.json").exists():
                (self.root / "run-02/receipt.json").write_bytes(b"{}")
            C.validate_artifacts(self.root, result["runs"])
        with self.assertRaisesRegex(BenchmarkError, "receipt"):
            B.publish_report(self.root, {"protocol": W.PROTOCOL, **result}, late, self.deadline)
        self.assertTrue((self.root / "report.provisional.json").exists())
        self.assertFalse((self.root / "report.json").exists())

    def test_main_success_and_late_source_capacity_deadline_refusals(self):
        for fault in (None, "source", "capacity", "deadline"):
            output = self.root / str(fault)
            output.mkdir()
            fixture = self.root / (str(fault) + ".json")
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
                        clock[0] = C.LIMITS["shared_seconds"] + 1
            with ExitStack() as stack:
                stack.enter_context(patch.object(sys, "argv", ["cache", "--image", packet()[0]["image"]]))
                stack.enter_context(patch.object(C.os, "getuid", return_value=1000))
                stack.enter_context(patch.object(C.tempfile, "mkdtemp", return_value=str(output)))
                # The real capacity floor is for benchmark runs; unit tests must not depend on host disk.
                stack.enter_context(patch.object(C.shutil, "disk_usage", return_value=Mock(free=C.LIMITS["initial_free_bytes"])))
                stack.enter_context(patch.object(C, "source_paths", return_value=paths))
                stack.enter_context(patch.object(B, "BASELINE_SHA256", B.sha(b"fixture")))
                stack.enter_context(patch.object(B, "local", return_value={"stdout": b"synthetic version\n"}))
                stack.enter_context(patch.object(B.shutil, "which", return_value=str(fixture)))
                stack.enter_context(patch.object(C, "run_trial", return_value={"runs": [], "summary": {}}))
                stack.enter_context(patch.object(B, "guard", side_effect=guard))
                stack.enter_context(patch.object(B.time, "monotonic", side_effect=lambda: clock[0]))
                stack.enter_context(patch.object(B, "bounded_run", side_effect=AssertionError("no processes")))
                stdout = stack.enter_context(redirect_stdout(io.StringIO()))
                if fault:
                    with self.assertRaises(BenchmarkError):
                        C.main()
                    self.assertTrue((output / "report.provisional.json").exists())
                    self.assertFalse((output / "report.json").exists())
                    self.assertEqual(stdout.getvalue(), "")
                else:
                    C.main()
                    report = B.strict_json((output / "report.json").read_bytes())
                    self.assertFalse(report["upload_eligible"])
                    self.assertEqual(report["overall_status"], "unknown")
                    self.assertIsNone(report["production_recommendation"])
                    self.assertEqual(set(report["checks"].values()), {"not_run"})


NODE_SETUP = r'''
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const {createRequire}=require('node:module'),{performance}=require('node:perf_hooks');
process.umask(0o077);
const root=process.argv[1],file=path.resolve('tests/render_bundle_cache.cjs'),m={exports:{}};
vm.runInNewContext(fs.readFileSync(file,'utf8'),{module:m,require:createRequire(file),process,Buffer,performance,
  setInterval,clearInterval,console},{timeout:1000});
const c=m.exports, end=performance.now()+20000;
let serial=0;
function setup() {
  const workspace=path.join(root,'case-'+serial++);fs.mkdirSync(workspace,{mode:0o700});
  const project=path.join(workspace,'project'),pub=path.join(workspace,'public');
  fs.mkdirSync(project,{mode:0o700});fs.mkdirSync(pub,{mode:0o700});
  c.write(path.join(project,'package.json'),'package');c.write(path.join(project,'package-lock.json'),'lock');
  c.write(path.join(project,'src/index.ts'),'registerRoot fixture');
  const identity={packageSha256:c.hash('package'),lockSha256:c.hash('lock'),browser:{binarySha256:'b'.repeat(64)}};
  const source=c.inventory(project,end), inputs={source,identity,recipe:c.RECIPE,adapterSources:{test:'a'.repeat(64)},stablePublic:[]};
  const store=c.newStore(workspace,end); let actualCalls=0;
  const bundle=async options => {
    actualCalls++;
    assert.equal(options.enableCaching,false);assert.equal(options.publicDir,pub);assert.ok(options.publicDir);
    c.write(path.join(options.outDir,'bundle.js'),'compiled fixture');
    for(const f of c.inventory(pub,end))c.write(path.join(options.outDir,'public',f.path),c.read(path.join(pub,f.path),end));
    return options.outDir;
  };
  const engine=c.cacheEngine(store,bundle,identity,end,()=>{});
  return {workspace,project,pub,identity,inputs,store,engine,get calls(){return actualCalls;}};
}
'''


class NodeCacheContracts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="cache-vm-", dir="/tmp/opencode")))

    def node(self, code):
        result = subprocess.run([shutil.which("node"), "-e", NODE_SETUP + "\n" + code, str(self.root)],
                                cwd=C.ROOT, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        return result.stdout

    def test_vm_browser_streaming_pinned_size_uses_only_64KiB_buffer_and_input_cap(self):
        self.node(r'''
const browser=path.join(root,'browser'),size=205610048;
fs.closeSync(fs.openSync(browser,'wx',0o600));fs.truncateSync(browser,size);
let reads=0,largest=0;
const streamingFs=new Proxy(fs,{get(target,name){
 if(name==='readFileSync')return p=>assert.fail('whole browser read');
 if(name==='readSync')return (fd,buffer,offset,length,...args)=>{
   reads++;largest=Math.max(largest,length);assert.ok(length<=65536);return fs.readSync(fd,buffer,offset,length,...args);};
 return target[name];
}});
const streamingBuffer=new Proxy(Buffer,{get(target,name){
 if(name==='alloc')return length=>{assert.ok(length<=65536,'whole browser allocation');return Buffer.alloc(length);};
 return target[name];
}});
const mod={exports:{}};
vm.runInNewContext(fs.readFileSync(file,'utf8'),{module:mod,require:name=>name==='node:fs'?streamingFs:createRequire(file)(name),
 process,Buffer:streamingBuffer,performance,setInterval,clearInterval,console},{timeout:1000});
const binding=mod.exports.browserBinding(browser,performance.now()+5000),zero=Buffer.alloc(65536);
const expected=require('node:crypto').createHash('sha256');
for(let left=size;left>0;left-=zero.length)expected.update(zero.subarray(0,Math.min(left,zero.length)));
assert.equal(binding.bytes,size);assert.equal(binding.sha256,expected.digest('hex'));
assert.equal(largest,65536);assert.equal(reads,Math.ceil(size/65536)+1);
assert.equal(mod.exports.BROWSER_BYTES,256*1024**2);assert.equal(mod.exports.BROWSER_HASH_SECONDS,5);
assert.throws(()=>mod.exports.read(browser,end,128*1024**2,false),/cache_file/);
assert.equal(mod.exports.LIMITS.file,32*1024**2);assert.equal(mod.exports.LIMITS.entry,64*1024**2);
''')

    def test_vm_browser_oversize_growth_replacement_and_deadline_fail_bounded_and_close(self):
        self.node(r'''
for(const fault of ['oversize','growth','replace','metadata','deadline']) {
 const browser=path.join(root,'browser-'+fault);fs.writeFileSync(browser,Buffer.alloc(65539),{mode:0o600});
 if(fault==='oversize')fs.truncateSync(browser,256*1024**2+1);
 let clock=0,reads=0,closes=0;
 const projected=new Proxy(fs,{get(target,name){
   if(name==='readSync')return (fd,buffer,offset,length,...args)=>{
     assert.ok(length<=65536);const count=fs.readSync(fd,buffer,offset,length,...args);reads++;
     if(reads===1) {
       if(fault==='growth')fs.appendFileSync(browser,'x');
       if(fault==='replace'){const replacement=browser+'-new';fs.writeFileSync(replacement,Buffer.alloc(65539));fs.renameSync(replacement,browser);}
       if(fault==='metadata')fs.chmodSync(browser,0o644);
       if(fault==='deadline')clock=20;
     }
     return count;
   };
   if(name==='closeSync')return fd=>{closes++;return fs.closeSync(fd);};
   return target[name];
 }});
 const mod={exports:{}};
 vm.runInNewContext(fs.readFileSync(file,'utf8'),{module:mod,require:name=>name==='node:fs'?projected:createRequire(file)(name),
   process,Buffer,performance:{now:()=>clock},setInterval,clearInterval,console},{timeout:1000});
 const reason=fault==='oversize'?'browser_input_file':fault==='growth'?'browser_input_growth':fault==='deadline'?'browser_hash_deadline':'browser_input_changed';
 assert.throws(()=>mod.exports.browserBinding(browser,10),new RegExp(reason));
 assert.equal(closes,fault==='oversize'?0:1);assert.ok(reads<=3);
}
''')

    def test_vm_typed_refusal_enums_match_worker_and_never_forward_raw_api_errors(self):
        raw = self.node(r'''
let failure;
try{c.browserBinding(path.join(root,'not-created'),end);}catch(error){failure=c.failurePacket(error);}
assert.equal(failure.reason,'cache_io_refused');assert.equal(failure.io,'ENOENT');
assert.ok(!JSON.stringify(failure).includes('not-created'));
for(const message of ['private-sentinel /private/credential','cache_file']) {
 const packet=c.failurePacket(new Error(message));assert.equal(packet.reason,'bundle_cache_refused');assert.equal(packet.io,null);
 assert.ok(!JSON.stringify(packet).includes(message));
}
try{c.browserBinding('unused',performance.now()-1);}catch(error){failure=c.failurePacket(error);}
assert.equal(failure.reason,'browser_hash_deadline');assert.equal(failure.io,null);
console.log(JSON.stringify({reasons:[...c.REFUSALS],io:[...c.IO_CODES],failure}));
''')
        value = B.strict_json(raw)
        self.assertEqual(set(value["reasons"]), W.NODE_REFUSALS)
        self.assertEqual(set(value["io"]), W.IO_CODES)
        self.assertEqual(W.refusal_projection(value["failure"]), value["failure"])

    def test_vm_real_engine_cold_hit_control_source_public_misses_and_identity_refusal(self):
        self.node(r'''
(async()=>{
 const s=setup(),e=s.engine;
 const cold=await e.obtain(s.project,s.pub,s.inputs),hit=await e.obtain(s.project,s.pub,s.inputs);
 assert.equal(s.calls,1);assert.equal(e.calls,1);assert.equal(hit.hit,true);assert.equal(hit.key,cold.key);
 await e.obtain(s.project,s.pub,s.inputs,{control:true});assert.equal(s.calls,2);
 fs.appendFileSync(path.join(s.project,'src/index.ts'),'\n// inert');
 const source={...s.inputs,source:c.inventory(s.project,end)};
 const miss=await e.obtain(s.project,s.pub,source);assert.notEqual(miss.key,cold.key);assert.equal(s.calls,3);
 for(const kind of ['A','B']) {
   const values=c.declarations(kind);
   if(kind==='B')fs.unlinkSync(path.join(s.pub,'cache-fixture.txt'));
   for(const [name,raw] of Object.entries(values))c.write(path.join(s.pub,name),raw);
   const input={...source,stablePublic:c.admitPublic(s.pub,kind,end)};
   await e.obtain(s.project,s.pub,input);
 }
 assert.equal(s.calls,5);assert.equal(e.calls,5);
 for(const kind of ['lock','browser']) {
   const changed=JSON.parse(c.canonical(source));
   if(kind==='lock')changed.source.find(f=>f.path==='package-lock.json').sha256='0'.repeat(64);
   else changed.identity.browser.binarySha256='0'.repeat(64);
   assert.notEqual(c.keyOf(changed),c.keyOf(source));
   await assert.rejects(e.obtain(s.project,s.pub,changed),/installed_identity_refused/);
   assert.equal(s.calls,5);assert.equal(e.calls,5);
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
''')

    def test_vm_tampered_completed_output_and_manifest_fail_without_recompile(self):
        self.node(r'''
(async()=>{
 for(const target of ['output','manifest']) {
   const s=setup(),result=await s.engine.obtain(s.project,s.pub,s.inputs);
    const file=target==='output'?path.join(result.entry,'output/bundle.js'):path.join(result.entry,'complete.json');
    fs.chmodSync(file,0o600);fs.writeFileSync(file,target==='output'?'tamper':'{}');
    fs.chmodSync(file,0o400);
    await assert.rejects(s.engine.obtain(s.project,s.pub,s.inputs),/cache_manifest_/);
   assert.equal(s.calls,1);assert.equal(s.engine.calls,1);
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
''')

    def test_vm_duplicate_manifest_keys_are_not_canonical_completed_entries(self):
        self.node(r'''
(async()=>{
 const s=setup(),done=await s.engine.obtain(s.project,s.pub,s.inputs),file=path.join(done.entry,'complete.json');
  fs.chmodSync(file,0o600);const raw=fs.readFileSync(file,'utf8');
  fs.writeFileSync(file,raw.replace('"protocol":','"protocol":"render-bundle-cache-v1","protocol":'));
  fs.chmodSync(file,0o400);
 await assert.rejects(s.engine.obtain(s.project,s.pub,s.inputs),/cache_manifest_encoding/);assert.equal(s.calls,1);
})().catch(e=>{console.error(e);process.exitCode=1;});
''')

    def test_vm_foreign_partial_symlink_hardlink_and_generated_entries_refuse(self):
        self.node(r'''
(async()=>{
 for(const kind of ['foreign','pending','partial','symlink','hardlink','generated']) {
   const s=setup();
   if(kind==='foreign')fs.mkdirSync(path.join(s.store,'foreign'),{mode:0o700});
   if(kind==='pending')fs.mkdirSync(path.join(s.store,'.pending'),{mode:0o700});
   if(kind==='partial')fs.mkdirSync(path.join(s.store,c.keyOf(s.inputs)),{mode:0o700});
   if(['symlink','hardlink','generated'].includes(kind)) {
     const done=await s.engine.obtain(s.project,s.pub,s.inputs),out=path.join(done.entry,'output');
     fs.chmodSync(out,0o700);
     if(kind==='symlink')fs.symlinkSync('/etc/passwd',path.join(out,'bad'));
     if(kind==='hardlink')fs.linkSync(path.join(out,'bundle.js'),path.join(out,'alias'));
     if(kind==='generated')c.write(path.join(out,'public/generated/job_A/trap.svg'),'trap');
   }
   const before=s.calls;
   await assert.rejects(s.engine.obtain(s.project,s.pub,s.inputs));assert.equal(s.calls,before);
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
''')

    def test_vm_unrelated_validhex_entries_must_be_complete_and_valid_before_hit_or_miss(self):
        self.node(r'''
(async()=>{
 for(const request of ['hit','miss'])for(const damage of ['empty','partial','json','content','key','schema','encoding','input-schema','identity','recipe']) {
   const s=setup(),cold=await s.engine.obtain(s.project,s.pub,s.inputs);
   const otherInputs={...s.inputs,adapterSources:{test:'c'.repeat(64)}};
   if(damage==='input-schema')otherInputs.source=[{}];
   if(damage==='identity')otherInputs.identity={};
   if(damage==='recipe')otherInputs.recipe={...c.RECIPE,enableCaching:true};
   const otherKey=c.keyOf(otherInputs);
   const entry=path.join(s.store,otherKey),output=path.join(entry,'output'),marker=path.join(entry,'complete.json');
   fs.mkdirSync(entry,{mode:0o700});
   if(damage!=='empty')fs.mkdirSync(output,{mode:0o700});
   if(!['empty','partial'].includes(damage)) {
     c.write(path.join(output,'bundle.js'),'compiled fixture');
     const manifest={protocol:c.PROTOCOL,key:otherKey,inputs:otherInputs,files:c.inventory(output,end)};
     if(damage==='key')manifest.inputs=s.inputs; // Valid manifest bytes, wrong directory/key(inputs).
     if(damage==='schema')manifest.extra=true;
     const raw=damage==='json'?'{}':c.canonical(manifest)+(damage==='encoding'?'\n':'');
     c.write(marker,raw);fs.chmodSync(marker,0o400);
     if(damage==='content')fs.writeFileSync(path.join(output,'bundle.js'),'tampered content');
     fs.chmodSync(path.join(output,'bundle.js'),0o400);
   }
   if(damage!=='empty')fs.chmodSync(output,0o500);
   fs.chmodSync(entry,0o500);
   let inputs=s.inputs;
   if(request==='miss') {
     fs.appendFileSync(path.join(s.project,'src/index.ts'),'\n// another source');
     inputs={...s.inputs,source:c.inventory(s.project,end)};
   }
   const before=c.canonical(c.inventory(s.store,end,{budget:256*1024**2}));
   const names=fs.readdirSync(s.store).sort(),calls=s.calls;
   await assert.rejects(s.engine.obtain(s.project,s.pub,inputs),undefined,`${request}/${damage}`);
   assert.equal(s.calls,calls);assert.equal(s.engine.calls,calls);
   assert.equal(c.canonical(c.inventory(s.store,end,{budget:256*1024**2})),before);
   assert.deepEqual(fs.readdirSync(s.store).sort(),names); // No repair/overwrite/pending creation.
   assert.equal(fs.readFileSync(path.join(cold.entry,'output/bundle.js'),'utf8'),'compiled fixture');
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
''')

    def test_vm_permission_only_published_tampering_refuses_without_repair_or_bundle_calls(self):
        self.node(r'''
(async()=>{
 for(const request of ['hit','miss'])for(const location of ['selected','unrelated']) {
   for(const target of ['entry','output','public','bundle','asset','marker']) {
     const s=setup();
     for(const [name,raw]of Object.entries(c.declarations('A')))c.write(path.join(s.pub,name),raw);
     const inputs={...s.inputs,stablePublic:c.admitPublic(s.pub,'A',end)};
     const selected=await s.engine.obtain(s.project,s.pub,inputs);
     const done=location==='selected'?selected:await s.engine.obtain(s.project,s.pub,
       {...inputs,adapterSources:{test:'c'.repeat(64)}});
     const paths={entry:done.entry,output:path.join(done.entry,'output'),public:path.join(done.entry,'output/public'),
       bundle:path.join(done.entry,'output/bundle.js'),asset:path.join(done.entry,'output/public/cache-fixture.txt'),
       marker:path.join(done.entry,'complete.json')};
     const file=paths[target],isDirectory=fs.lstatSync(file).isDirectory(),mode=isDirectory?0o700:0o600;
     assert.equal(fs.lstatSync(file).mode & 0o7777,isDirectory?0o500:0o400);
     fs.chmodSync(file,mode); // Only permissions change; every manifest/content byte remains valid.
     const before=c.canonical(c.inventory(s.store,end,{budget:256*1024**2})),names=fs.readdirSync(s.store).sort(),calls=s.calls;
     let requested=inputs;
     if(request==='miss') {
       fs.appendFileSync(path.join(s.project,'src/index.ts'),'\n// another source');
       requested={...inputs,source:c.inventory(s.project,end)};
     }
     await assert.rejects(s.engine.obtain(s.project,s.pub,requested),undefined,`${request}/${location}/${target}`);
     assert.equal(s.calls,calls);assert.equal(s.engine.calls,calls);
     assert.equal(fs.lstatSync(file).mode & 0o7777,mode); // Must not silently re-seal.
     assert.equal(c.canonical(c.inventory(s.store,end,{budget:256*1024**2})),before);
     assert.deepEqual(fs.readdirSync(s.store).sort(),names);
   }
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
''')

    def test_vm_undeclared_public_source_tamper_and_no_null_fallback(self):
        self.node(r'''
(async()=>{
 for(const kind of ['asset','source','publiclink']) {
   const s=setup();
   if(kind==='asset')c.write(path.join(s.pub,'undeclared.svg'),'trap');
   if(kind==='source')fs.appendFileSync(path.join(s.project,'src/index.ts'),'tamper');
   if(kind==='publiclink')fs.symlinkSync('/etc/passwd',path.join(s.pub,'bad'));
   await assert.rejects(s.engine.obtain(s.project,s.pub,s.inputs));assert.equal(s.calls,0);
 }
 const s=setup();await assert.rejects(s.engine.obtain(s.project,null,s.inputs));assert.equal(s.calls,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
''')

    def test_vm_fresh_views_do_not_alias_or_leak_A_and_props_allowlist_is_exact(self):
        self.node(r'''
(async()=>{
 const s=setup(),done=await s.engine.obtain(s.project,s.pub,s.inputs);
 const a=c.viewOf(done,s.workspace,'A','A',end),b=c.viewOf(done,s.workspace,'B','B',end);
 assert.notEqual(fs.statSync(path.join(a.target,'bundle.js')).ino,fs.statSync(path.join(done.entry,'output/bundle.js')).ino);
 assert.ok(!fs.existsSync(path.join(b.target,'public',c.asset('A').path)));
 c.viewCheck(a,end);c.viewCheck(b,end);c.completed(s.store,done.key,s.inputs,end);
 const baseline=JSON.parse(fs.readFileSync('tests/fixtures/video_factory/baseline_script.json'));
 c.admitProps(baseline,baseline);c.admitProps(c.propsFor(baseline,'B'),baseline,'B');
 assert.throws(()=>c.admitProps(c.propsFor(baseline,'A'),baseline,'B'));
 for(const field of ['audio_path','diagram_asset_path','evidence_shot','url','staticFile']) {
   const bad=JSON.parse(JSON.stringify(baseline));bad.sections[1][field]='https://bad.example/asset';
   assert.throws(()=>c.admitProps(bad,baseline));
 }
 fs.appendFileSync(path.join(b.target,'bundle.js'),'tamper');assert.throws(()=>c.viewCheck(b,end));
 c.completed(s.store,done.key,s.inputs,end);assert.equal(s.calls,1);
})().catch(e=>{console.error(e);process.exitCode=1;});
''')

    def test_vm_file_count_depth_size_and_deadline_bounds(self):
        self.node(r'''
const s=setup();
const sparse=path.join(s.pub,'huge');fs.closeSync(fs.openSync(sparse,'wx',0o600));fs.truncateSync(sparse,32*1024**2+1);
assert.throws(()=>c.inventory(s.pub,end),/cache_file/);fs.unlinkSync(sparse);
for(let i=0;i<4097;i++)c.write(path.join(s.pub,'file'+i),'');
assert.throws(()=>c.inventory(s.pub,end),/cache_count/);
assert.throws(()=>c.inventory(s.project,performance.now()-1),/deadline/);
const d=setup();c.write(path.join(d.pub,...Array(18).fill('deep'),'file'),'x');
assert.throws(()=>c.inventory(d.pub,end),/cache_depth/);
''')

    def test_vm_entry_cache_and_workspace_budgets_use_metadata_before_reading(self):
        self.node(r'''
function sparse(file) {
 fs.mkdirSync(path.dirname(file),{recursive:true,mode:0o700});
 fs.closeSync(fs.openSync(file,'wx',0o600));fs.truncateSync(file,32*1024**2);
}
const a=setup();for(let i=0;i<3;i++)sparse(path.join(a.pub,'file'+i));
assert.throws(()=>c.inventory(a.pub,end,{content:false}),/cache_bytes/);
const b=setup();for(let i=0;i<9;i++)sparse(path.join(b.store,String(i%5).repeat(64),'file'+i));
assert.throws(()=>c.storeCheck(b.store,end),/cache_bytes/);
const d=setup();for(let i=0;i<25;i++)sparse(path.join(d.workspace,'file'+i));
assert.throws(()=>c.workspaceGuard(d.workspace,[],end),/workspace_bytes/);
''')

    def test_pinned_copy_helper_permissions_are_sealed_only_for_new_compiler_output(self):
        self.node(r'''
(async()=>{
 const s=setup(),source=path.join(s.workspace,'installed-public');fs.mkdirSync(source,{mode:0o700});
 c.write(path.join(source,'favicon.ico'),'synthetic installed icon');fs.chmodSync(path.join(source,'favicon.ico'),0o644);
 const {copyDir}=require('./video-factory/remotion/node_modules/@remotion/bundler/dist/copy-dir.js');
 const output=path.join(s.workspace,'fresh-output');
 await copyDir({src:source,dest:output,onSymlinkDetected:()=>assert.fail('unexpected link'),onProgress:()=>{}});
 assert.equal(fs.statSync(path.join(output,'favicon.ico')).mode & 0o777,0o644);
 assert.throws(()=>c.inventory(output,end),/cache_file/);
 const files=c.inventory(output,end,{sealPermissions:true});assert.equal(files.length,1);
 assert.equal(fs.statSync(path.join(output,'favicon.ico')).mode & 0o777,0o600);
 c.inventory(output,end);
 const linked=path.join(s.workspace,'linked-output');fs.mkdirSync(linked,{mode:0o700});
 fs.symlinkSync(path.join(source,'favicon.ico'),path.join(linked,'favicon.ico'));
 assert.throws(()=>c.inventory(linked,end,{sealPermissions:true}),/cache_file/);
 assert.equal(fs.statSync(path.join(source,'favicon.ico')).mode & 0o777,0o644);
})().catch(e=>{console.error(e);process.exitCode=1;});
''')

    def test_vm_late_deadline_or_guard_preserves_pending_without_publication(self):
        self.node(r'''
(async()=>{
 for(const kind of ['guard','deadline','bundle']) {
   const s=setup();let calls=0,expired=false;
   const limit=performance.now()+1000;
   const engine=c.cacheEngine(s.store,async options=>{
     calls++;c.write(path.join(options.outDir,'bundle.js'),'compiled');expired=true;
     if(kind==='bundle')throw new Error('compile_failed');
     if(kind==='deadline')await new Promise(resolve=>setTimeout(resolve,1100));
     return options.outDir;
   },s.identity,limit,()=>{if(expired&&kind==='guard')throw new Error('late_guard');});
   await assert.rejects(engine.obtain(s.project,s.pub,s.inputs));
   assert.equal(calls,1);assert.equal(engine.calls,1);
   assert.ok(fs.existsSync(path.join(s.store,'.pending')));assert.ok(!fs.existsSync(path.join(s.store,c.keyOf(s.inputs))));
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
''')

    def test_vm_full_main_counts_real_injected_bundle_calls_fresh_browsers_and_trap_exclusion(self):
        self.node(r'''
(async()=>{
 // Synthetic installed tree + filesystem projection: never reads /app or real job/public data.
 const installed=path.join(root,'installed'),handoff=path.join(root,'handoff');
 fs.mkdirSync(installed,{mode:0o700});fs.mkdirSync(handoff,{mode:0o700});
 const files={'package.json':Buffer.from('package'),'package-lock.json':Buffer.from('lock'),
   'src/index.ts':Buffer.from('registerRoot fixture')};
 const sources={};
 for(const [name,bytes] of Object.entries(files)) {
   c.write(path.join(handoff,'remotion',name),bytes);sources['remotion/'+name]=c.hash(bytes);
   if(!name.startsWith('src/'))c.write(path.join(installed,name),bytes);
 }
 for(const name of c.EVIDENCE) {
   c.write(path.join(installed,'node_modules/@remotion/bundler/dist',name),name);sources['bundler-evidence/'+name]=c.hash(name);
 }
 for(const name of c.RENDERER_EVIDENCE) {
   c.write(path.join(installed,'node_modules/@remotion/renderer/dist',name),name);sources['renderer-evidence/'+name]=c.hash(name);
 }
 const browser={remotion:'4.0.550',version:'158.0.8127.2',path:'/app/remotion/node_modules/.remotion/chrome',binarySha256:c.hash('browser')};
 c.write(path.join(installed,'browser.json'),JSON.stringify(browser));c.write(path.join(installed,'node_modules/.remotion/chrome'),'browser');
 const baseline=fs.readFileSync('tests/fixtures/video_factory/baseline_script.json');
 c.write(path.join(handoff,'baseline_script.json'),baseline);
 const base=Object.keys(files).sort().map(name=>({path:name,bytes:files[name].length,sha256:c.hash(files[name])}));
 const comment=base.map(f=>f.path==='src/index.ts'?{...f,bytes:f.bytes+Buffer.byteLength('\n// G1c inert source-comment miss\n'),
   sha256:c.hash(Buffer.concat([files[f.path],Buffer.from('\n// G1c inert source-comment miss\n')]))}:f);
 c.write(path.join(handoff,'request.json'),JSON.stringify({protocol:c.PROTOCOL,image:'sha256:'+'a'.repeat(64),sources,
   source_inventory:{base,comment}}));
 const map=p=>typeof p==='string'?p.replace(/^\/app\/remotion(?=\/|$)/,installed).replace(/^\/benchmark-handoff(?=\/|$)/,handoff):p;
  let browserReads=0,browserFd=null;
  const projected=new Proxy(fs,{get(target,name){
   if(name==='statfsSync')return ()=>({type:0x01021994,bsize:4096,blocks:262144,bavail:200000});
   if(name==='mkdtempSync')return p=>fs.mkdtempSync(path.join(root,'work-'));
   if(name==='realpathSync')return p=>p.endsWith('/node_modules')?'/app/remotion/node_modules':fs.realpathSync(map(p));
    if(name==='readFileSync')return (p,...args)=>{assert.notEqual(p,browser.path,'whole browser read forbidden');return fs.readFileSync(map(p),...args);};
    if(name==='openSync')return (p,...args)=>{const fd=fs.openSync(map(p),...args);if(p===browser.path)browserFd=fd;return fd;};
    if(name==='readSync')return (fd,buffer,offset,length,...args)=>{
      if(fd===browserFd){browserReads++;assert.ok(length<=65536);}return fs.readSync(fd,buffer,offset,length,...args);};
    if(name==='lstatSync')return (p,...args)=>fs.lstatSync(map(p),...args);
   return target[name];
 }});
 let bundleCalls=0,browsers=0,closed=0,stills=0;const browserIds=[];
 const bundle=async o=>{
   bundleCalls++;assert.equal(o.enableCaching,false);assert.ok(o.publicDir);assert.notEqual(o.publicDir,path.join(o.rootDir,'public'));
   assert.ok(fs.existsSync(path.join(o.rootDir,'public',c.asset('A').path)));
   assert.ok(fs.existsSync(path.join(o.rootDir,'public',c.asset('B').path)));
   c.write(path.join(o.outDir,'bundle.js'),'compiled fixture');
   for(const f of c.inventory(o.publicDir,end))c.write(path.join(o.outDir,'public',f.path),c.read(path.join(o.publicDir,f.path),end));
   return o.outDir;
 };
 const renderer={openBrowser:async()=>{const id=++browsers;return {id,close:async()=>{closed++;}};},
   makeCancelSignal:()=>({cancel:()=>{},cancelSignal:{}}),
   selectComposition:async o=>{browserIds.push(o.puppeteerInstance.id);return {width:1920,height:1080,fps:30,durationInFrames:500};},
   renderStill:async o=>{stills++;c.write(o.output,`synthetic PNG ${o.frame} ${o.inputProps.sections[1].diagram_asset_path||'baseline'}`);}};
 const fakeRequire=name=>name==='@remotion/bundler'?{bundle}:name==='@remotion/renderer'?renderer:
   name.endsWith('/package.json')?{version:'4.0.550'}:assert.fail('unexpected dependency');
 const proc=Object.create(process);Object.defineProperty(proc,'version',{value:'v24.22.2'});
 Object.defineProperty(proc,'report',{value:{getReport:()=>({header:{glibcVersionRuntime:'2.36'}})}});
 const mod={exports:{}};
 vm.runInNewContext(fs.readFileSync(file,'utf8'),{module:mod,require:name=>name==='node:fs'?projected:
   name==='node:module'?{createRequire:()=>fakeRequire}:createRequire(file)(name),process:proc,Buffer,performance,setInterval,clearInterval,console},{timeout:1000});
  const result=await mod.exports.main();
  assert.ok(browserReads>=2);
 assert.equal(bundleCalls,5);assert.equal(result.bundle_calls,bundleCalls);
 assert.deepEqual(Array.from(result.cases,r=>r.bundle_calls_after),[1,1,2,3,4,5,5,5]);
 assert.equal(browsers,5);assert.equal(closed,5);assert.equal(new Set(browserIds).size,5);assert.equal(stills,20);
 assert.equal(result.stale_A_refused,true);
 for(const entry of result.entries)assert.ok(entry.files.every(f=>!f.path.includes('generated')));
 assert.notEqual(result.cases[0].key,result.invalidations.lock.key);assert.notEqual(result.cases[0].key,result.invalidations.browser.key);
})().catch(e=>{console.error(e);process.exitCode=1;});
''')


if __name__ == "__main__":
    unittest.main()
