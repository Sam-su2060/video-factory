#!/usr/bin/env python3
"""Read-only, preliminary preview-trial checks (exit 0 passed, 1 blocked).

Pass requires an explicit expected release, known-idle jobs and --check-health.
No prior artifact is required to try a new preview. Artifact ordering uses
declared completed_at values; partial scans cannot establish the latest.
Job counts are lower bounds when job_scan_complete is false.
Selection is NOT proof of the running release. Health is NOT authenticated
workflow/browser access. A local completed artifact is NOT proof of download,
decodability, playback, content quality or upload approval. This is a racy
snapshot, not a deployment/admission lock; never use it to authorize a restart.
No credentials, state writes, permission changes or subprocesses are used.
Networking is opt-in: fixed loopback health GETs only, without proxies/redirects.
The Linux CLI has a single 10-second deadline across all checks.
"""
import argparse
from datetime import datetime
import http.client
import json
import os
from pathlib import Path
import re
import signal
import stat
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_factory_release import verify_release
from video_factory.state import StateError, job_lock, parse_bounded_json

RELEASE_ID = re.compile(r"[0-9a-f]{24}")
JOB_ID = re.compile(r"job_[0-9a-f]{8}")
MAX_JSON = 1024 * 1024
MAX_ENTRIES = 4096
DEADLINE_SECONDS = 10
# Canonical host storage in systemd/video-factory.service and the deploy wrapper.
# Immutable releases contain code, never a release-relative data directory.
DEFAULT_DATA_DIR = Path("/home/user3/n8n_srv/video-factory/data")
HEALTH_ENDPOINTS = {
    "factory": (50090, "/health"),
    "bridge": (50092, "/health"),
    "n8n": (5678, "/healthz"),
}


class ReadinessDeadline(Exception):
    pass


def deadline_expired(signum, frame):
    raise ReadinessDeadline()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def parse_object(raw):
    # Retain the shared UTF-8/depth policy; its decoder has no pairs hook.
    parse_bounded_json(raw)
    value = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(value, dict):
        raise ValueError("not_object")
    return value


def read_object(path):
    """Bounded regular-file read; never follow a state/artifact symlink."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("not_regular")
        raw = stream.read(MAX_JSON + 1)
    if len(raw) > MAX_JSON:
        raise ValueError("too_large")
    return parse_object(raw)


def release_status(path):
    try:
        # The shared verifier does not expose its JSON reader. Reject duplicate
        # keys/oversize/deep input before delegating all release integrity checks.
        read_object(path / "manifest.json")
        manifest = verify_release(path)
        if manifest["source_hash"][:24] != path.name:
            return "invalid"
        return "verified"
    except FileNotFoundError:
        return "missing"
    except PermissionError:
        return "unreadable"
    except (OSError, StateError, ValueError, TypeError, KeyError, RecursionError):
        return "invalid_or_unreadable"


def inspect_releases(root, expected):
    result = {"selected_release": None, "selected_release_status": "unknown",
              "expected_release": expected, "expected_release_status": "not_specified",
              "release_match": False}
    try:
        root = root.resolve(strict=True)
        current = root / "current"
        if not stat.S_ISLNK(current.lstat().st_mode):
            raise ValueError("not_pointer")
        selected = current.resolve(strict=True)
        if selected.parent != root / "releases" or not RELEASE_ID.fullmatch(selected.name):
            raise ValueError("not_managed")
        result["selected_release"] = selected.name
        result["selected_release_status"] = release_status(selected)
    except FileNotFoundError:
        result["selected_release_status"] = "missing"
    except PermissionError:
        result["selected_release_status"] = "unreadable"
    except (OSError, ValueError, RuntimeError):
        result["selected_release_status"] = "invalid_or_unreadable"
    if expected is not None:
        result["expected_release_status"] = (
            result["selected_release_status"] if result["selected_release"] == expected
            else release_status(root / "releases" / expected))
    result["release_match"] = (
        expected is not None and result["selected_release"] == expected
        and result["selected_release_status"] == result["expected_release_status"] == "verified")
    return result


def inspect_jobs(data_dir):
    result = {"jobs": "unknown", "active_jobs": 0, "unknown_jobs": 0, "job_scan_complete": False,
              "drain": "unknown", "latest_completed_artifact_job": None,
              "latest_completed_artifact_bytes": None, "artifact_scan": "unknown"}
    latest = None
    try:
        if data_dir.is_symlink() or not stat.S_ISDIR(data_dir.stat().st_mode):
            raise ValueError("unsafe_root")
        try:
            (data_dir / ".draining").lstat()
            result["drain"] = "on"
        except FileNotFoundError:
            result["drain"] = "off"
        with os.scandir(data_dir) as entries:
            for count, entry in enumerate(entries, 1):
                if count > MAX_ENTRIES:
                    raise ValueError("scan_limit")
                if not entry.name.startswith("job_"):
                    continue
                job = data_dir / entry.name
                try:
                    if (not JOB_ID.fullmatch(entry.name) or entry.is_symlink()
                            or not entry.is_dir(follow_symlinks=False)):
                        raise ValueError("unsafe_job")
                    # Same read-only lease/legacy behavior as the deploy/prune checks.
                    with job_lock(job, blocking=False, create=False):
                        record = read_object(job / "status.json")
                        lifecycle = record.get("status")
                        if lifecycle in ("queued", "processing", "running"):
                            result["active_jobs"] += 1
                        elif lifecycle not in ("completed", "failed"):
                            result["unknown_jobs"] += 1
                        elif lifecycle == "completed":
                            expired = record.get("artifacts_expired", False)
                            if expired is True:
                                continue
                            if expired is not False:
                                result["artifact_scan"] = "partial"
                                continue
                            try:
                                completed = datetime.fromisoformat(record["completed_at"])
                                if completed.utcoffset() is None:
                                    raise ValueError("naive_time")
                                artifact = job / "output.mp4"
                                fd = os.open(artifact, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                                with os.fdopen(fd, "rb") as stream:
                                    info = os.fstat(stream.fileno())
                                    if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
                                        raise ValueError("invalid_artifact")
                                candidate = (completed, job.name, info.st_size)
                                if latest is None or candidate > latest:
                                    latest = candidate
                            except FileNotFoundError:
                                pass  # Completed metadata may survive media retention.
                            except (OSError, ValueError, TypeError, KeyError):
                                result["artifact_scan"] = "partial"
                except (OSError, StateError, ValueError, TypeError, RecursionError):
                    result["unknown_jobs"] += 1
        result["job_scan_complete"] = True
        result["jobs"] = ("active" if result["active_jobs"] else
                          "unknown" if result["unknown_jobs"] else "idle")
        if result["artifact_scan"] != "partial":
            result["artifact_scan"] = "complete" if not result["unknown_jobs"] else "partial"
    except (OSError, ValueError):
        result["artifact_scan"] = "partial"
        return result
    if latest and result["artifact_scan"] == "complete":
        result["latest_completed_artifact_job"] = latest[1]
        result["latest_completed_artifact_bytes"] = latest[2]
    return result


def check_health(service):
    port, path = HEALTH_ENDPOINTS[service]
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        raw = response.read(16385)
        if response.status != 200 or len(raw) > 16384:
            return "failed"
        value = parse_object(raw)
        if service == "factory":
            okay = (value.get("status") == "ok" and value.get("worker_alive") is True
                    and value.get("drain_supported") is True and value.get("draining") is False)
        else:
            okay = value.get("ok") is True if service == "bridge" else value.get("status") == "ok"
        return "healthy" if okay else "unknown"
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        return "unknown"
    finally:
        connection.close()


def readiness(release_root, data_dir, expected=None, *, health=False):
    result = {**inspect_releases(release_root, expected), **inspect_jobs(data_dir)}
    for service in HEALTH_ENDPOINTS:
        result[service + "_health"] = check_health(service) if health else "not_run"
    result["preliminary_checks_passed"] = (
        result["release_match"] and result["jobs"] == "idle" and result["drain"] == "off"
        and result["artifact_scan"] == "complete"
        and all(result[service + "_health"] == "healthy" for service in HEALTH_ENDPOINTS))
    result.update(running_release_verified=False, download_verified=False,
                  playback_verified=False, upload_approved=False)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-root", type=Path, default=Path("/var/lib/video-factory"))
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR,
                        help="host job storage (default: canonical service data directory)")
    parser.add_argument("--expected-release", help="explicit staged release ID (24 lowercase hex digits)")
    parser.add_argument("--check-health", action="store_true", help="GET the three fixed loopback health endpoints")
    args = parser.parse_args(argv)
    if args.expected_release is not None and not RELEASE_ID.fullmatch(args.expected_release):
        # Never echo arbitrary supplied values/paths in error output.
        print('{"error": "invalid_expected_release"}')
        return 1
    previous_handler = signal.signal(signal.SIGALRM, deadline_expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, DEADLINE_SECONDS)
        result = readiness(args.release_root, args.data_dir, args.expected_release, health=args.check_health)
    except ReadinessDeadline:
        result = {"preliminary_checks_passed": False, "error": "deadline_exceeded"}
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["preliminary_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
