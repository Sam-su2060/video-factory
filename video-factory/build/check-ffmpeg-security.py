#!/usr/bin/env python3
"""Read-only CVE-2026-8461 release-floor check, not a complete security audit."""
import json
import os
import re
import subprocess
import sys

CVE = "CVE-2026-8461"
# Branch-specific upstream fixes; never compare unrelated release branches.
FIXED_RELEASES = {(5, 1): 10, (7, 1): 5, (8, 0): 3, (8, 1): 2, (9, 0): 0}
SOURCES = [
    "https://ffmpeg.org/security.html",
    "https://security-tracker.debian.org/tracker/CVE-2026-8461",
]


def assess_version(line):
    report = {"cve": CVE, "status": "unknown", "version": None,
              "scope": "known_upstream_release_floor_only",
              "build_provenance_verified": False, "sources": SOURCES}
    if not isinstance(line, str) or len(line) > 4096:
        return report
    match = re.match(r"^ffmpeg version (\d+)\.(\d+)(?:\.(\d+))?((?:-[A-Za-z0-9.+~_-]+)?) ", line)
    if not match:
        return report
    if re.search(r"(?:rc|alpha|beta|git|dev|~)", match[4], re.I):
        return report
    major, minor, patch = (int(value or 0) for value in match.groups()[:3])
    report["version"] = f"{major}.{minor}.{patch}"
    floor = FIXED_RELEASES.get((major, minor))
    if floor is None:
        return report
    report["required_release"] = f"{major}.{minor}.{floor}"
    report["status"] = "version_floor_met" if patch >= floor else "blocked"
    return report


def main():
    # No caller-supplied executable, shell, media input, download, or mutation.
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C", "LC_ALL": "C"}
    try:
        result = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True,
                                timeout=10, env=env, check=True)
        report = assess_version(result.stdout.splitlines()[0] if result.stdout else "")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        report = assess_version(None)
    print(json.dumps(report, sort_keys=True))
    return 0 if report["status"] == "version_floor_met" else 1


if __name__ == "__main__":
    sys.exit(main())
