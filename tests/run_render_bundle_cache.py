#!/usr/bin/env python3
"""Explicit offline G1c completed-output cache trial; existing local immutable image only."""
import argparse
import base64
import binascii
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import tempfile
import time

import run_render_benchmark as B
import run_render_profile as P
from render_benchmark_worker import BenchmarkError, MIB, RSS_SCOPE, COMPONENTS, validate_isolation, verify_sources
from render_bundle_cache_worker import (PROTOCOL, EVIDENCE, RENDERER_EVIDENCE, ENVELOPE_BYTES, BROWSER_BYTES,
    BROWSER_CHUNK_BYTES, BROWSER_HASH_SECONDS, WORKER_REFUSALS, refusal_projection, safe_process_diagnostics)

ROOT = B.ROOT
SAMPLES = (120, 150, 180, 220, 250, 280)
COMMENT = b"\n// G1c inert source-comment miss\n"
RECIPE = {"entry": "src/index.ts", "enableCaching": False, "publicDir": "explicit_admitted_directory",
          "composition": "AgentSkillsVideo", "frames": list(SAMPLES), "scale": 4 / 3, "imageFormat": "png", "gl": "swiftshader"}
CASES = ("cold", "hit", "control", "source-miss", "public-A", "public-B", "job-A", "job-B")
COUNTS = ((0, 1), (1, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 5), (5, 5))
LIMITS = {**B.LIMITS, "workers": 3, "warmups": 1, "measured": 2, "frame_bytes": 8 * MIB,
          "entry_bytes": 64 * MIB, "entry_file_bytes": 32 * MIB, "cache_bytes": 256 * MIB,
          "workspace_bytes": 768 * MIB, "transport_bytes": 64 * MIB, "entry_files": 4096, "entry_depth": 16,
          "browser_input_bytes": BROWSER_BYTES, "browser_hash_chunk_bytes": BROWSER_CHUNK_BYTES,
          "browser_hash_seconds": BROWSER_HASH_SECONDS}
LIMITS.pop("mp4_bytes")


def source_paths(root=ROOT):
    paths = P.source_paths(root)
    for name in ("render_bundle_cache.cjs", "render_bundle_cache_worker.py", "run_render_bundle_cache.py", "test_render_bundle_cache.py"):
        paths["helpers/" + name] = root / "tests" / name
    for name in EVIDENCE:
        paths["bundler-evidence/" + name] = root / "video-factory/remotion/node_modules/@remotion/bundler/dist" / name
    for name in RENDERER_EVIDENCE:
        paths["renderer-evidence/" + name] = root / "video-factory/remotion/node_modules/@remotion/renderer/dist" / name
    return paths


def source_inventory(paths):
    base, comment = [], []
    for name, path in sorted(paths.items()):
        if name.startswith("remotion/"):
            raw = B.read_file(path)
            name = name[9:]
            base.append({"path": name, "bytes": len(raw), "sha256": B.sha(raw)})
            other = raw + COMMENT if name == RECIPE["entry"] else raw
            comment.append({"path": name, "bytes": len(other), "sha256": B.sha(other)})
    return {"base": base, "comment": comment}


def key_of(inputs):
    return B.sha(PROTOCOL.encode() + b"\0completed-output\0" + B.json_bytes(inputs))


def require(ok, reason):
    if not ok:
        raise BenchmarkError(reason)


def fields(value, names, reason="cache_protocol"):
    require(isinstance(value, dict) and set(value) == set(names.split()), reason)


def equivalent(left, right):
    # Python's True == 1 and 1 == 1.0 must not relax a canonical wire contract.
    return B.json_bytes(left) == B.json_bytes(right)


def inventory(files, *, generated=False, budget=64 * MIB):
    require(isinstance(files, list) and len(files) <= 4096, "cache_inventory_count")
    names, total, directories = [], 0, set()
    for item in files:
        fields(item, "path bytes sha256", "cache_inventory")
        name = item["path"]
        require(isinstance(name, str) and len(name) <= 2048 and 1 <= len(name.split("/")) <= 17 and
            all(re.fullmatch(r"[a-zA-Z0-9_.@+-]{1,128}", p) and p not in (".", "..") for p in name.split("/")), "cache_inventory_path")
        require(generated or not any(p == "generated" or re.match(r"job[_-]", p, re.I) for p in name.split("/")), "cache_generated_asset")
        require(type(item["bytes"]) is int and 0 <= item["bytes"] <= 32 * MIB and P.digest(item["sha256"]), "cache_inventory_binding")
        names.append(name)
        directories.update("/".join(name.split("/")[:i]) for i in range(1, len(name.split("/"))))
        total += item["bytes"]
    require(names == sorted(set(names)) and len(names) + len(directories) <= 4096 and total <= budget, "cache_inventory_order_or_bytes")
    return total


def public_files(kind):
    raw = f"synthetic stable public {kind}\n".encode()
    return [] if kind == "empty" else [{"path": "cache-fixture.txt", "bytes": len(raw), "sha256": B.sha(raw)}]


def job_asset(kind):
    color = "#cc2222" if kind == "A" else "#2255cc"
    raw = (f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="600"><rect width="1200" height="600" '
           f'fill="{color}"/><text x="150" y="350" font-size="120" fill="white">Synthetic {kind}</text></svg>').encode()
    return {"path": f"generated/job_fixture_{kind}/diagram.svg", "bytes": len(raw), "sha256": B.sha(raw)}


def expected_inputs(request, identity, name):
    kind = name[-1] if name in ("public-A", "public-B") else "empty"
    return {"source": request["source_inventory"]["comment" if name == "source-miss" else "base"],
            "identity": identity, "recipe": RECIPE, "adapterSources": request["sources"], "stablePublic": public_files(kind)}


def validate_identity(value, request):
    fields(value, "image node platform components browser packageSha256 lockSha256")
    fields(value["platform"], "os arch glibc")
    browser = value["browser"]
    fields(browser, "remotion version path binarySha256")
    require(value["image"] == request["image"] and isinstance(value["node"], str) and re.fullmatch(r"v24\.\d+\.\d+", value["node"]) and
        value["components"] == COMPONENTS and value["platform"]["os"] == "linux" and value["platform"]["arch"] == "x64" and
        isinstance(value["platform"]["glibc"], str) and re.fullmatch(r"\d+\.\d+(?:\.\d+)?", value["platform"]["glibc"]) and
        browser["remotion"] == "4.0.424" and browser["version"] == "144.0.7559.20" and
        isinstance(browser["path"], str) and browser["path"].startswith("/app/remotion/node_modules/.remotion/") and
        ".." not in Path(browser["path"]).parts and P.digest(browser["binarySha256"]) and
        value["packageSha256"] == request["sources"].get("remotion/package.json") and
        value["lockSha256"] == request["sources"].get("remotion/package-lock.json"), "cache_installed_identity")


def validate_manifest(value, inputs):
    fields(value, "protocol key inputs files", "cache_manifest")
    require(value["protocol"] == PROTOCOL and equivalent(value["inputs"], inputs) and value["key"] == key_of(inputs), "cache_key_or_producer")
    total = inventory(value["files"])
    require(total + len(B.json_bytes(value)) <= LIMITS["entry_bytes"], "cache_entry_bytes")
    require(value["files"] and [{**f, "path": f["path"][7:]} for f in value["files"] if f["path"].startswith("public/")] == inputs["stablePublic"],
            "cache_public_manifest")


def parse_response(raw, request_raw, request):
    require(len(raw) <= ENVELOPE_BYTES, "cache_envelope_limit")
    value = B.strict_json(raw)
    fields(value, "protocol request_sha256 sources isolation node measurement api_evidence memory browser_binding")
    require(value["protocol"] == PROTOCOL and value["request_sha256"] == B.sha(request_raw) and
            value["sources"] == request["sources"], "cache_response_binding")
    validate_isolation(value["isolation"])
    P.validate_memory(value["memory"])
    evidence = value["api_evidence"]
    require(isinstance(evidence, dict) and set(evidence) == set(EVIDENCE) | {"renderer/" + n for n in RENDERER_EVIDENCE}, "cache_api_evidence")
    for name, item in evidence.items():
        fields(item, "bytes sha256", "cache_api_evidence")
        require(type(item["bytes"]) is int and 0 < item["bytes"] <= 8 * MIB and
                item["sha256"] == request["sources"].get("renderer-evidence/" + name[9:] if name.startswith("renderer/") else
                    "bundler-evidence/" + name), "cache_api_binding")
    node, measurement = value["node"], value["measurement"]
    fields(node, "identity recipe bundleCacheEnabled cases entries invalidations stale_A_refused bundle_calls pngs transport_bytes workspace_bytes")
    fields(measurement, "returncode wall_seconds max_rss_kib rss_scope")
    require(type(measurement["returncode"]) is int and measurement["returncode"] == 0 and B.positive(measurement["wall_seconds"]) and
        type(measurement["max_rss_kib"]) is int and 0 < measurement["max_rss_kib"] <= LIMITS["memory_bytes"] // 1024 and
        measurement["rss_scope"] == RSS_SCOPE, "cache_measurement")
    validate_identity(node["identity"], request)
    fields(value["browser_binding"], "bytes sha256", "cache_browser_binding")
    require(type(value["browser_binding"]["bytes"]) is int and 0 < value["browser_binding"]["bytes"] <= BROWSER_BYTES and
        value["browser_binding"]["sha256"] == node["identity"]["browser"]["binarySha256"], "cache_browser_binding")
    require(equivalent(node["recipe"], RECIPE) and node["bundleCacheEnabled"] is False and type(node["bundle_calls"]) is int and
        node["bundle_calls"] == 5 and node["stale_A_refused"] is True and node["workspace_bytes"] == LIMITS["workspace_bytes"], "cache_recipe")
    require(isinstance(node["cases"], list) and len(node["cases"]) == len(CASES), "cache_case_count")
    manifests, expected_pngs, total_times = {}, set(), 0
    for case, name, counts in zip(node["cases"], CASES, COUNTS):
        fields(case, "name key producer hit bundle_calls_before bundle_calls_after compile_seconds lookup_validation_seconds view_copy_seconds view assets samples")
        inputs = expected_inputs(request, node["identity"], name)
        validate_manifest(case["producer"], inputs)
        hit = counts[0] == counts[1]
        require(case["name"] == name and case["key"] == key_of(inputs) and case["hit"] is hit and
            type(case["bundle_calls_before"]) is int and type(case["bundle_calls_after"]) is int and
            (case["bundle_calls_before"], case["bundle_calls_after"]) == counts, "cache_call_count_or_key")
        for timing in ("compile_seconds", "lookup_validation_seconds", "view_copy_seconds"):
            require(P.finite(case[timing]) and case[timing] <= measurement["wall_seconds"], "cache_case_timing")
            total_times += case[timing]
        require(case["compile_seconds"] == 0 if hit else B.positive(case["compile_seconds"]), "cache_compile_scope")
        require(B.positive(case["lookup_validation_seconds"]) if hit else case["lookup_validation_seconds"] == 0, "cache_lookup_scope")
        assets = [job_asset(name[-1])] if name in ("job-A", "job-B") else []
        require(case["assets"] == assets, "cache_asset_declarations")
        inventory(case["view"], generated=True)
        expected_view = sorted([*case["producer"]["files"], *[{**a, "path": "public/" + a["path"]} for a in assets]], key=lambda f: f["path"])
        require(case["view"] == expected_view, "cache_view_manifest")
        frames = list(SAMPLES) if name in ("cold", "hit", "control") else [250] if assets else []
        require(case["samples"] == frames, "cache_sample_coverage")
        expected_pngs.update(f"{name}-{frame}" for frame in frames)
        if name != "control":
            if case["key"] in manifests:
                require(case["producer"] == manifests[case["key"]], "cache_producer_changed")
            manifests[case["key"]] = case["producer"]
    require(total_times <= measurement["wall_seconds"] + .001, "cache_timing_sum")
    require(node["entries"] == list(manifests.values()) and len(manifests) == 4 and
            sum(sum(f["bytes"] for f in m["files"]) for m in manifests.values()) <= LIMITS["cache_bytes"], "cache_entries")
    fields(node["invalidations"], "lock browser")
    baseline = expected_inputs(request, node["identity"], "cold")
    for dimension, record in node["invalidations"].items():
        fields(record, "key refused bundle_calls", "cache_identity_invalidation")
        changed = B.strict_json(B.json_bytes(baseline))
        if dimension == "lock":
            next(f for f in changed["source"] if f["path"] == "package-lock.json")["sha256"] = "0" * 64
        else:
            changed["identity"]["browser"]["binarySha256"] = "0" * 64
        require(equivalent(record, {"key": key_of(changed), "refused": True, "bundle_calls": 5}) and
                record["key"] != key_of(baseline), "cache_identity_invalidation")
    require(isinstance(node["pngs"], dict) and set(node["pngs"]) == expected_pngs, "cache_png_coverage")
    decoded, transport = {}, 0
    for name, item in node["pngs"].items():
        fields(item, "bytes sha256 base64", "cache_png_protocol")
        require(type(item["bytes"]) is int and 0 < item["bytes"] <= LIMITS["frame_bytes"] and P.digest(item["sha256"]) and
            isinstance(item["base64"], str) and len(item["base64"]) <= 4 * ((LIMITS["frame_bytes"] + 2) // 3), "cache_png_limit")
        try:
            png = base64.b64decode(item.pop("base64"), validate=True)
        except (ValueError, binascii.Error) as error:
            raise BenchmarkError("cache_png_base64") from error
        require(len(png) == item["bytes"] and B.sha(png) == item["sha256"], "cache_png_binding")
        transport += len(png)
        require(transport <= LIMITS["transport_bytes"], "cache_transport_limit")
        decoded[name] = png
    require(type(node["transport_bytes"]) is int and node["transport_bytes"] == transport, "cache_transport_binding")
    for frame in SAMPLES:
        require(decoded[f"cold-{frame}"] == decoded[f"hit-{frame}"] == decoded[f"control-{frame}"], "cache_sample_parity")
    require(decoded["job-A-250"] != decoded["job-B-250"], "cache_asset_render_parity")
    value["pngs"] = decoded
    return value


def container_command(image, handoff, cidfile):
    command = B.container_command(image, handoff, cidfile)
    require(command[-1] == "/benchmark-handoff/helpers/render_benchmark_worker.py", "base_worker_entry_changed")
    return [*command[:-1], "/benchmark-handoff/helpers/render_bundle_cache_worker.py"]


def save_failure(folder, request, error, stage):
    # G1a's bounded diagnostics/publication lifecycle, with this protocol kept explicit.
    cause = error if hasattr(error, "diagnostics") else error.__context__
    value = {"protocol": PROTOCOL, "diagnostic_status": "failed", "stage": stage, "error": "cache_trial_refused",
             "request_sha256": B.sha(B.json_bytes(request)), "sources_sha256": B.sha(B.json_bytes(request["sources"])),
             "process": safe_process_diagnostics(getattr(cause, "diagnostics", {}))}
    worker = getattr(cause, "failure_stdout", b"null")
    if len(worker) <= 32768:
        try:
            failure = B.strict_json(worker)
            if (isinstance(failure, dict) and failure.get("protocol") == PROTOCOL and failure.get("diagnostic_status") == "failed" and
                failure.get("request_sha256") == value["request_sha256"] and failure.get("sources_sha256") == value["sources_sha256"]):
                memory = failure.get("memory")
                try:
                    P.validate_memory(memory)
                except BenchmarkError as error:
                    if str(error) != "profile_cgroup_oom_kill_observed":
                        memory = None
                reason = failure.get("reason")
                value["worker_failure"] = {"protocol": PROTOCOL, "diagnostic_status": "failed", "error": "cache_worker_refused",
                    "request_sha256": value["request_sha256"], "sources_sha256": value["sources_sha256"],
                    "reason": reason if isinstance(reason, str) and reason in WORKER_REFUSALS else "cache_worker_refused",
                    "refusal": refusal_projection(failure.get("refusal")),
                    "process": safe_process_diagnostics(failure.get("process")), "memory": memory}
        except BenchmarkError:
            pass
    raw = B.json_bytes(value)
    require(len(raw) <= 65536, "cache_failure_limit")
    B.guard(folder.parent, time.monotonic() + LIMITS["cleanup_seconds"], reserve=len(raw))
    fd = os.open(folder / "failure.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(raw)


def run_worker(image, handoff, folder, request, deadline):
    raw = B.json_bytes(request)
    (handoff / "request.json").write_bytes(raw)
    (handoff / "request.json").chmod(0o640)
    cidfile, result, started = folder / "worker.cid", None, time.monotonic()
    try:
        try:
            result = B.local(container_command(image, handoff, cidfile), deadline, timeout=LIMITS["worker_seconds"], stdout_limit=ENVELOPE_BYTES)
            response = parse_response(result["stdout"], raw, request)
            response["host_container_transport_seconds"] = time.monotonic() - started
            return response
        finally:
            B.cleanup_owned(cidfile)
    except Exception as error:
        if result is not None and not hasattr(error, "diagnostics") and not hasattr(error.__context__, "diagnostics"):
            error.diagnostics = safe_process_diagnostics(result)
        raise


def validate_artifacts(output, runs):
    for item in runs:
        folder = output / f"run-{item['index']:02d}"
        require(B.read_file(folder / "receipt.json", 4 * MIB) == B.json_bytes(item), "cache_receipt_changed")
        for name, binding in item["worker"]["node"]["pngs"].items():
            raw = B.read_file(folder / (name + ".png"))
            require(len(raw) == binding["bytes"] and B.sha(raw) == binding["sha256"], "cache_saved_png_changed")


def summarize(runs):
    require([r["phase"] for r in runs] == ["warmup", "measured", "measured"], "cache_worker_order")
    summary = {}
    for name in CASES:
        summary[name] = {}
        for timing in ("compile_seconds", "lookup_validation_seconds", "view_copy_seconds"):
            values = [next(c for c in r["worker"]["node"]["cases"] if c["name"] == name)[timing] for r in runs[1:]]
            summary[name][timing] = {"values": values, "median": statistics.median(values), "minimum": min(values), "maximum": max(values)}
    return summary


def run_trial(output, request, worker, validator, capacity, deadline):
    runs = []
    for index in range(3):
        capacity(65536)
        folder = output / f"run-{index:02d}"
        folder.mkdir(mode=0o700)
        try:
            response = worker(folder, request)
            capacity()
            B.deadline_check(deadline)
            if runs:
                first = runs[0]["worker"]
                require(all(response[key] == first[key] for key in ("sources", "isolation", "api_evidence")) and
                    response["node"]["identity"] == first["node"]["identity"], "cache_identity_drift")
            validation = {}
            for name, raw in response.pop("pngs").items():
                binding = response["node"]["pngs"][name]
                require(len(raw) == binding["bytes"] and B.sha(raw) == binding["sha256"], "cache_png_binding")
                capacity(len(raw))
                path = folder / (name + ".png")
                path.write_bytes(raw)
                validation[name] = validator(path, deadline)
                capacity()
            item = {"index": index, "phase": "warmup" if index == 0 else "measured", "worker": response, "validation": validation}
            raw = B.json_bytes(item)
            capacity(len(raw))
            (folder / "receipt.json").write_bytes(raw)
            runs.append(item)
            validate_artifacts(output, runs)
            capacity()
        except Exception as error:
            save_failure(folder, request, error, "worker_or_host_validation")
            raise
    return {"runs": runs, "summary": summarize(runs)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Existing local immutable sha256 image ID")
    args = parser.parse_args()
    if os.getuid() == 0 or not re.fullmatch(r"sha256:[a-f0-9]{64}", args.image):
        parser.error("Rootless existing immutable local image required")
    deadline = time.monotonic() + LIMITS["shared_seconds"]
    if shutil.disk_usage("/tmp/opencode").free < LIMITS["initial_free_bytes"]:
        parser.error("Initial 7 GiB free required; no automatic cleanup")
    output = Path(tempfile.mkdtemp(prefix="render-bundle-cache-", dir="/tmp/opencode"))
    output.chmod(0o700)
    handoff = output / "handoff"
    handoff.mkdir()
    paths = source_paths()
    sources = B.source_hashes(paths)
    require(sources["baseline_script.json"] == B.BASELINE_SHA256, "baseline_fixture_changed")
    request = {"protocol": PROTOCOL, "sources": sources, "image": args.image, "source_inventory": source_inventory(paths)}
    B.freeze(paths, handoff, sources)
    (handoff / "request.json").write_bytes(b"{}")
    entries = [handoff, *handoff.rglob("*")]
    B.local(["podman", "--remote=false", "unshare", "chgrp", "1000", *map(str, entries)], deadline, timeout=10)
    for path in entries:
        path.chmod(0o750 if path.is_dir() else 0o640)

    def capacity(reserve=0):
        B.guard(output, deadline, reserve=reserve)
        verify_sources(handoff, sources)
        require(B.source_hashes(source_paths()) == sources, "original_sources_changed")

    result = run_trial(output, request, lambda folder, packet: run_worker(args.image, handoff, folder, packet, deadline), P.validate_png, capacity, deadline)
    tools = {name: {"version": B.local([name, "-version"], deadline)["stdout"].decode().splitlines()[0],
                    "binary_sha256": B.sha(B.read_file(Path(shutil.which(name)), 128 * MIB))} for name in ("ffmpeg", "ffprobe")}
    report = {"protocol": PROTOCOL, "diagnostic_status": "pass", "overall_status": "unknown", "image": args.image,
        "sources": sources, "sources_sha256": B.sha(B.json_bytes(sources)), "source_inventory": request["source_inventory"],
        "limits": LIMITS, "sample_source_frames": SAMPLES, "decoded_pngs_per_worker": 20, "host_tools": tools,
        "rss_scope": RSS_SCOPE, "checks": B.CHECKS, "upload_eligible": False, "production_recommendation": None,
        "publication_scope": "pre_rename_validated_snapshot_not_post_return_attestation",
        "scope": "offline_sampled_still_parity_only_not_180frame_encoded_parity_or_production_speedup", **result}

    def final_capacity(reserve=0):
        capacity(reserve)
        validate_artifacts(output, result["runs"])
        for name, binding in tools.items():
            require(B.sha(B.read_file(Path(shutil.which(name)), 128 * MIB)) == binding["binary_sha256"], "cache_decoder_changed")

    published = B.publish_report(output, report, final_capacity, deadline)
    print(json.dumps({"report": str(published), "diagnostic_status": "pass", "upload_eligible": False}))


if __name__ == "__main__":
    main()
