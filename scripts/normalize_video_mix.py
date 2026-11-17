#!/usr/bin/env python3
"""Opt-in offline candidate only; never rewrites/selects/uploads a delivery file."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

_source_root = Path(__file__).resolve().parents[1]
for _app in (_source_root / "video-factory/app", _source_root / "app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break
from video_factory.state import StateError, job_lock, read_json
from video_factory.stages.normalize import (
    NormalizationError,
    normalize_final_mix,
    normalize_intended_deliverables,
    validated_candidate,
    validated_deliverable_candidates,
)


def run_tool(command, timeout):
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            return subprocess.CompletedProcess(command, 124, "", "normalization_subprocess_deadline")
    if len((stdout + stderr).encode()) > 8 * 1024 * 1024:
        return subprocess.CompletedProcess(command, 125, "", "normalization_subprocess_output_limit")
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-dir", type=Path, required=True, help="Offline/copied job directory; candidate/report only")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--source", help="Existing job-local MP4 basename, never overwritten")
    group.add_argument("--all-deliverables", action="store_true", help="Normalize every intended deliverable separately")
    args = parser.parse_args()
    root = args.job_dir
    try:
        if root.is_symlink() or not root.is_dir():
            raise NormalizationError("unsafe_normalization_job")
        with job_lock(root, blocking=False):
            status = read_json(root / "status.json")
            if status and status.get("status") not in {"completed", "failed"}:
                raise NormalizationError("offline_normalization_requires_inactive_job")
            if args.all_deliverables:
                report = normalize_intended_deliverables(root, run_subprocess_fn=run_tool)
                candidates = validated_deliverable_candidates(root, report) if report["all_deliverables_usable"] else {}
                print(json.dumps({"normalization_status": report["normalization_status"], "status": report["status"],
                    "all_deliverables_usable": bool(candidates),
                    "candidates": {name: str(path) for name, path in candidates.items()},
                    "report": str(root / "normalization_deliverables.json"), "advisory_only": True, "upload_eligible": False}))
                return 0 if candidates else 1
            report = normalize_final_mix(root, root / args.source, run_subprocess_fn=run_tool)
            candidate = validated_candidate(root, report) if report["candidate_usable"] else None
        print(json.dumps({"normalization_status": report["normalization_status"], "status": report["status"],
            "candidate_usable": candidate is not None, "candidate": str(candidate) if candidate else None,
            "report": str(root / "normalization.json"), "advisory_only": True, "upload_eligible": False}))
        return 0 if candidate is not None else 1
    except BlockingIOError:
        print(json.dumps({"error": "normalization_job_busy", "upload_eligible": False}))
        return 2
    except (NormalizationError, StateError, OSError, ValueError, KeyError, TypeError):
        print(json.dumps({"error": "offline_normalization_refused", "upload_eligible": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
