#!/usr/bin/env python3
"""G1c test supervisor; reuse bounded wait4, source and cgroup primitives unchanged."""
import hashlib
import math
import os
from pathlib import Path
import stat
import sys
import time

from render_benchmark_worker import (BenchmarkError, MIB, bounded_run, isolation,
                                     verify_sources, installed_binding, process_diagnostics)
from render_profile_worker import memory_snapshot, memory_telemetry, positive_oom_kill

PROTOCOL = "render-bundle-cache-v1"
EVIDENCE = ("bundle.d.ts", "bundle.js", "copy-dir.js", "webpack-config.js", "read-recursively.js")
RENDERER_EVIDENCE = ("render-still.d.ts", "render-still.js", "select-composition.d.ts", "select-composition.js",
                     "open-browser.d.ts", "open-browser.js", "make-cancel-signal.d.ts", "make-cancel-signal.js")
ENVELOPE_BYTES = 96 * MIB
BROWSER_BYTES = 256 * MIB
BROWSER_CHUNK_BYTES = 65536
BROWSER_HASH_SECONDS = 5
NODE_REFUSALS = frozenset("""
cache_deadline cache_directory cache_directory_mode cache_file cache_file_mode cache_file_changed
cache_depth cache_count cache_name cache_generated_asset cache_bytes cache_copy_changed
stable_public_kind undeclared_stable_asset installed_identity_refused foreign_or_partial_cache
cache_entry_count partial_cache_entry cache_manifest_encoding cache_manifest_inputs cache_manifest_changed
cache_entry_bytes source_changed bundle_symlink bundle_output_path empty_bundle bundle_public_leak
bundle_changed cache_already_published asset_kind undeclared_or_stale_props view_changed workspace_depth
workspace_count workspace_link workspace_file workspace_bytes workspace_tmpfs source_file dependency_link
request_protocol installed_api_changed installed_component installed_browser installed_platform
source_inventory_changed download_forbidden composition transport_bytes invalidation_key invalidation_reason
identity_refusal_compiled identity_not_refused stale_A_not_refused sample_parity job_assets_not_distinct
browser_input_file browser_input_changed browser_input_growth browser_hash_deadline
cache_io_refused bundle_cache_refused
""".split())
IO_CODES = frozenset("EACCES ENOENT EIO ENOSPC EFBIG EMFILE ENFILE ELOOP EPERM ENOTDIR EISDIR".split())
WORKER_REFUSALS = frozenset("""
cache_request installed_bundler_evidence_changed installed_renderer_evidence_changed cache_node_or_oom_refused
installed_browser_changed cache_envelope_limit browser_input_file browser_input_changed browser_input_growth
browser_hash_deadline browser_input_io process_deadline process_output_limit source_count source_path source_bytes
source_changed worker_isolation bundled_encoder_file encoder_provenance_deadline invalid_json duplicate_json_key
nonfinite_json cache_io_refused cache_worker_refused
""".split())


def browser_binding(path, deadline):
    """Installed input only: fixed 64-KiB reads, 256-MiB cap, no whole-browser allocation."""
    def timely():
        if not math.isfinite(deadline) or time.monotonic() >= deadline:
            raise BenchmarkError("browser_hash_deadline")

    def identity(value):
        return tuple(getattr(value, "st_" + name) for name in
                     ("dev", "ino", "size", "mode", "uid", "gid", "nlink", "mtime_ns", "ctime_ns"))

    timely()
    path = Path(path)
    try:
        before = path.lstat()
        if (any(p.is_symlink() for p in (path, *path.parents)) or not stat.S_ISREG(before.st_mode) or
                before.st_nlink != 1 or not 0 < before.st_size <= BROWSER_BYTES):
            raise BenchmarkError("browser_input_file")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            if identity(os.fstat(fd)) != identity(before):
                raise BenchmarkError("browser_input_changed")
            size, digest = 0, hashlib.sha256()
            while True:
                timely()
                chunk = os.read(fd, min(BROWSER_CHUNK_BYTES, before.st_size - size + 1, BROWSER_BYTES - size + 1))
                timely()
                if not chunk:
                    break
                size += len(chunk)
                if size > before.st_size or size > BROWSER_BYTES:
                    raise BenchmarkError("browser_input_growth")
                digest.update(chunk)
            if (size != before.st_size or identity(os.fstat(fd)) != identity(before) or
                    identity(path.lstat()) != identity(before)):
                raise BenchmarkError("browser_input_changed")
            timely()
            return {"bytes": size, "sha256": digest.hexdigest()}
        finally:
            os.close(fd)
    except OSError as error:
        raise BenchmarkError("browser_input_io") from error


def refusal_projection(value):
    if (not isinstance(value, dict) or set(value) != {"protocol", "diagnostic_status", "reason", "io"} or
            value["protocol"] != PROTOCOL or value["diagnostic_status"] != "failed" or
            not isinstance(value["reason"], str) or value["reason"] not in NODE_REFUSALS or
            (value["reason"] == "cache_io_refused" and (not isinstance(value["io"], str) or value["io"] not in IO_CODES)) or
            (value["reason"] != "cache_io_refused" and value["io"] is not None)):
        return None
    return {key: value[key] for key in ("protocol", "diagnostic_status", "reason", "io")}


def node_refusal(raw):
    """Only the tiny typed failure projection may survive, never raw API text/payloads."""
    from run_render_benchmark import strict_json
    if not isinstance(raw, bytes) or len(raw) > 1024:
        return None
    try:
        return refusal_projection(strict_json(raw))
    except BenchmarkError:
        return None


def safe_process_diagnostics(value):
    from run_render_benchmark import json_bytes
    value = value if isinstance(value, dict) else {}
    code = value.get("returncode")
    code = code if type(code) is int and -255 <= code <= 255 else None
    raw = value.get("stdout", b"")
    if not raw and value.get("stdout_truncated") is False and isinstance(value.get("stdout_prefix"), str):
        prefix = value["stdout_prefix"]
        raw = prefix.encode() if len(prefix) <= 1024 else b""
    refusal = node_refusal(raw)
    return process_diagnostics({"returncode": code, "stdout": json_bytes(refusal) if refusal else b"", "stderr": b""})


def worker_reason(error):
    if isinstance(error, BenchmarkError) and str(error) in WORKER_REFUSALS:
        return str(error)
    return "cache_io_refused" if isinstance(error, OSError) else "cache_worker_refused"


def api_evidence(handoff, sources, installed=Path("/app/remotion/node_modules/@remotion/bundler/dist"),
                 renderer=Path("/app/remotion/node_modules/@remotion/renderer/dist")):
    end = time.monotonic() + 5
    bindings = {name: installed_binding(installed / name, end) for name in EVIDENCE}
    if any(item["sha256"] != sources.get("bundler-evidence/" + name) for name, item in bindings.items()):
        raise BenchmarkError("installed_bundler_evidence_changed")
    for name in RENDERER_EVIDENCE:
        binding = installed_binding(renderer / name, end)
        if binding["sha256"] != sources.get("renderer-evidence/" + name):
            raise BenchmarkError("installed_renderer_evidence_changed")
        bindings["renderer/" + name] = binding
    verify_sources(handoff, sources)
    return bindings


def supervise(handoff, request):
    if (set(request) != {"protocol", "sources", "image", "source_inventory"} or request["protocol"] != PROTOCOL):
        raise BenchmarkError("cache_request")
    observed = isolation()
    verify_sources(handoff, request["sources"])
    evidence = api_evidence(handoff, request["sources"])
    os.makedirs("/tmp/benchmark-home", exist_ok=True)
    before = memory_snapshot()
    try:
        result = bounded_run(["node", str(handoff / "helpers/render_bundle_cache.cjs")], 110,
            stdout_limit=ENVELOPE_BYTES,
            env={"PATH": os.environ["PATH"], "HOME": "/tmp/benchmark-home", "LANG": "C.UTF-8"})
    except Exception as error:
        error.memory = memory_telemetry(before, memory_snapshot())
        error.diagnostics = safe_process_diagnostics(getattr(error, "diagnostics", {}))
        raise
    memory = memory_telemetry(before, memory_snapshot())
    try:
        if result["returncode"] or positive_oom_kill(memory):
            raise BenchmarkError("cache_node_or_oom_refused")
        from run_render_benchmark import strict_json
        node = strict_json(result["stdout"])
        if api_evidence(handoff, request["sources"]) != evidence:
            raise BenchmarkError("installed_bundler_evidence_changed")
        # Independent installed browser/manifest bindings, after Node's wait4 measurement.
        browser = node["identity"]["browser"]
        metadata = strict_json(Path("/app/remotion/browser.json").read_bytes())
        binding = browser_binding(Path(browser["path"]), time.monotonic() + BROWSER_HASH_SECONDS)
        if browser != metadata or binding["sha256"] != browser["binarySha256"]:
            raise BenchmarkError("installed_browser_changed")
    except Exception as error:
        error.memory, error.diagnostics = memory, safe_process_diagnostics(result)
        error.refusal = node_refusal(result["stdout"])
        raise
    result.pop("stdout")
    result.pop("stderr")
    return {"sources": request["sources"], "isolation": observed, "api_evidence": evidence,
            "node": node, "measurement": result, "memory": memory, "browser_binding": binding}


def main():
    from run_render_benchmark import read_file, strict_json, sha, json_bytes
    handoff = Path("/benchmark-handoff")
    raw = read_file(handoff / "request.json", MIB)
    request = strict_json(raw)
    try:
        encoded = json_bytes({"protocol": PROTOCOL, "request_sha256": sha(raw), **supervise(handoff, request)})
        if len(encoded) > ENVELOPE_BYTES:
            raise BenchmarkError("cache_envelope_limit")
    except Exception as error:
        encoded = json_bytes({"protocol": PROTOCOL, "diagnostic_status": "failed", "error": "cache_worker_refused",
            "reason": worker_reason(error), "refusal": refusal_projection(getattr(error, "refusal", None)),
            "request_sha256": sha(raw), "sources_sha256": sha(json_bytes(request.get("sources", {}))),
            "process": safe_process_diagnostics(getattr(error, "diagnostics", {})), "memory": getattr(error, "memory", None)})
        if len(encoded) <= 32768:
            sys.stdout.buffer.write(encoded)
            sys.stdout.buffer.flush()
        raise
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        os.write(2, b"offline_bundle_cache_refused\n")
        raise SystemExit(1)
