#!/usr/bin/env python3
"""G1b supervisor: unchanged G1a bounded wait4/isolation/source primitives."""
import os
from pathlib import Path
import sys
import time

from render_benchmark_worker import (BenchmarkError, MIB, bounded_run, isolation,
                                     verify_sources, installed_binding, process_diagnostics)

PROTOCOL = "render-capture-profile-v2"
EVIDENCE = ("render-frames.d.ts", "render-frames.js", "render-frame-with-option-to-reject.js",
            "render-frame-and-retry-target-close.js", "get-frame-padded-index.js", "screenshot-task.js")
ENVELOPE_BYTES = 72 * MIB
SPOOL_BYTES = 768 * MIB
REFUSALS = {"timing_source", "timing_duplicate", "timing_callback", "timing_incomplete", "spool_directory",
            "spool_tmpfs", "spool_file_count", "spool_name", "spool_file_type", "spool_frame_bytes",
            "spool_total_bytes", "spool_timing_join", "spool_file_changed", "spool_changed", "capture_start",
            "node_io_or_render_failed"}


def memory_snapshot(directory=Path("/sys/fs/cgroup")):
    """Bounded cgroup counters, not attribution of an OOM victim or Node-only RSS."""
    def text(name):
        with (directory / name).open("rb") as handle:
            raw = handle.read(4097)
        if len(raw) > 4096:
            raise ValueError("memory_counter_limit")
        return raw.decode("ascii").strip()

    value = {"events_status": "unknown", "events": None, "peak_status": "unknown", "memory_peak_bytes": None}
    try:
        events = {}
        for line in text("memory.events").splitlines():
            key, count = line.split()
            if key in events or not key.replace("_", "").isalpha() or not count.isdecimal() or len(count) > 20:
                raise ValueError("memory_counter")
            events[key] = int(count)
        if not {"oom", "oom_kill"} <= events.keys() or len(events) > 32:
            raise ValueError("memory_counter")
        value.update(events_status="known", events=events)
    except (OSError, ValueError, UnicodeError):
        pass
    try:
        peak = text("memory.peak")
        if not peak.isdecimal() or len(peak) > 20:
            raise ValueError("memory_peak")
        value.update(peak_status="known", memory_peak_bytes=int(peak))
    except (OSError, ValueError, UnicodeError):
        pass
    return value


def memory_telemetry(before, after):
    delta = None
    if (before["events_status"] == after["events_status"] == "known" and
            before["events"].keys() == after["events"].keys() and
            all(after["events"][key] >= count for key, count in before["events"].items())):
        delta = {key: after["events"][key] - count for key, count in before["events"].items()}
    return {"before": before, "after": after, "delta_status": "known" if delta is not None else "unknown",
            "events_delta": delta}


def positive_oom_kill(memory):
    # Missing/reset counters cannot exonerate a positive observed kill count.
    # With a known delta, unchanged historical counters do not invent a new kill.
    counts = memory["events_delta"]
    if counts is None:
        counts = memory["after"]["events"] or {}
    return any(count > 0 for key, count in counts.items() if key in ("oom_kill", "oom_group_kill"))


def node_refusal(raw):
    from run_render_benchmark import strict_json
    if len(raw) > 32768:
        return None
    try:
        value = strict_json(raw)
        refusal = value["refusal"]
        if (set(value) != {"protocol", "diagnostic_status", "watchguard", "refusal"} or
                value["protocol"] != PROTOCOL or value["diagnostic_status"] != "failed" or
                type(value["watchguard"]) is not bool or not isinstance(refusal, dict) or
                set(refusal) != {"reason", "frame", "count", "bytes"} or refusal["reason"] not in REFUSALS or
                any(item is not None and (type(item) is not int or not 0 <= item <= 2**53 - 1)
                    for key, item in refusal.items() if key != "reason")):
            return None
        return value
    except (BenchmarkError, TypeError, KeyError):
        return None


def api_evidence(handoff, sources, installed=Path("/app/remotion/node_modules/@remotion/renderer/dist")):
    deadline = time.monotonic() + 5
    bindings = {}
    for name in EVIDENCE:
        binding = installed_binding(installed / name, deadline)
        if binding["sha256"] != sources.get("api-evidence/" + name):
            raise BenchmarkError("installed_api_evidence_changed")
        bindings[name] = binding
    verify_sources(handoff, sources)
    return bindings


def supervise(handoff, request):
    if set(request) != {"protocol", "sources"} or request["protocol"] != PROTOCOL:
        raise BenchmarkError("profile_request")
    observed = isolation()
    verify_sources(handoff, request["sources"])
    evidence = api_evidence(handoff, request["sources"])
    os.makedirs("/tmp/benchmark-home", exist_ok=True)
    before, result, failure = memory_snapshot(), None, None
    try:
        result = bounded_run(["node", str(handoff / "helpers/render_profile.cjs")], 110,
            stdout_limit=ENVELOPE_BYTES,
            env={"PATH": os.environ["PATH"], "HOME": "/tmp/benchmark-home", "LANG": "C.UTF-8"})
    except Exception as error:
        failure = error
    finally:
        memory = memory_telemetry(before, memory_snapshot())
    if failure is not None:
        failure.memory = memory
        failure.kill_reason = {"process_deadline": "bounded_deadline_guard", "process_output_limit":
                               "bounded_output_guard"}.get(str(failure), "supervisor_failure_unknown")
        failure.refusal = None
        raise failure
    if result["returncode"]:
        error = BenchmarkError("profile_node_failed")
        error.diagnostics = process_diagnostics(result)
        error.memory = memory
        error.refusal = node_refusal(result["stdout"])
        error.kill_reason = ("spool_watchguard" if error.refusal and error.refusal["watchguard"] else
                             "node_refusal" if error.refusal else
                             "unknown_sigkill" if result["returncode"] == -9 else "node_nonzero_exit")
        raise error
    if positive_oom_kill(memory):
        error = BenchmarkError("profile_cgroup_oom_kill_observed")
        error.memory, error.kill_reason, error.refusal = memory, "cgroup_oom_kill_observed_victim_unknown", None
        error.diagnostics = process_diagnostics({**result, "stdout": b""})
        raise error
    # Node wait4 wall/RSS are final before rechecking any installed evidence.
    try:
        if api_evidence(handoff, request["sources"]) != evidence:
            raise BenchmarkError("installed_api_evidence_changed")
        from run_render_benchmark import strict_json
        node = strict_json(result.pop("stdout"))
        result.pop("stderr")
    except Exception as error:
        error.memory, error.kill_reason, error.refusal = memory, "post_node_validation_failure", None
        raise
    return {"sources": request["sources"], "isolation": observed, "api_evidence": evidence,
            "node": node, "measurement": result, "memory": memory}


def main():
    # This imports only test helpers, never app/runtime/provider modules.
    from run_render_benchmark import read_file, strict_json, sha, json_bytes
    handoff = Path("/benchmark-handoff")
    raw = read_file(handoff / "request.json", MIB)
    request = strict_json(raw)
    try:
        response = {"protocol": PROTOCOL, "request_sha256": sha(raw), **supervise(handoff, request)}
        encoded = json_bytes(response)
        if len(encoded) > ENVELOPE_BYTES:
            raise BenchmarkError("profile_envelope_limit")
    except Exception as error:
        failure = {"protocol": PROTOCOL, "diagnostic_status": "failed", "error": "profile_worker_refused",
                   "request_sha256": sha(raw), "sources_sha256": sha(json_bytes(request.get("sources", {}))),
                   "process": getattr(error, "diagnostics", {"returncode": None}),
                   "memory": getattr(error, "memory", None), "kill_reason": getattr(error, "kill_reason", "preflight_or_protocol_failure"),
                   "refusal": getattr(error, "refusal", None)}
        encoded = json_bytes(failure)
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
        os.write(2, b"offline_render_profile_refused\n")
        raise SystemExit(1)
