#!/usr/bin/env python3
"""Actual frozen-source, existing-image/network-none thumbnail preparation smoke.

No image build, install, provider, OAuth, delivery, production job or upload.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(ROOT / "tests"))
from test_attachments import attachment_fixture
from video_factory.stages import attachments as a
from video_factory.state import atomic_write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        parser.error("Existing immutable local image required")
    if shutil.disk_usage(ROOT).free < a.POLICY["minimum_free_bytes"]:
        parser.error("Insufficient free space")
    out = Path(tempfile.mkdtemp(prefix="thumbnail-preparation-check-", dir="/tmp/opencode"))
    source = out / "frozen-remotion"
    original = a.remotion_root()
    hashes = a.render_sources(original, time.monotonic() + 10)
    for name in hashes:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original / name, path)
        path.chmod(0o444)
    for path in [*sorted((p for p in source.rglob("*") if p.is_dir()), reverse=True), source]:
        path.chmod(0o555)
    job = out / "job_fixture"
    job.mkdir(mode=0o700)
    attachment_fixture(job)
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in job.iterdir()}
    report = a.prepare_attachments(job, image=args.image, source=source)
    assert a.validate_preparation(job, report, source=source)["preparation_status"] == "pass"
    png = job / report["thumbnail"]["path"]
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(png), "-f", "null", "-"],
        check=True, capture_output=True, timeout=20)
    assert before == {name: hashlib.sha256((job / name).read_bytes()).hexdigest() for name in before}
    assert hashes == report["bindings"]["render_sources"] == a.render_sources(original, time.monotonic() + 10)
    assert report["checks"] == {name: "not_run" for name in a.UNRUN}
    assert report["upload_eligible"] is False
    verification = {"status": "pass", "image": args.image, "network": "none", "rootfs": "read_only",
        "worker_uid": 1000, "host_writable_container_mounts": False, "frozen_sources": hashes,
        "preparer_sources": report["bindings"]["preparer_sources"], "browser": report["browser"],
        "png_full_ffmpeg_decode": True, "png": report["thumbnail"], "srt": report["srt"],
        "receipt": str(job / "attachments.json"), "source_bytes_preserved": True, "preparation_status": "pass",
        "overall_status": "unknown", "upload_eligible": False, "checks": report["checks"]}
    atomic_write_json(out / "verification.json", verification)
    print(json.dumps({"status": "pass", "report": str(out / "verification.json"), "png": str(png), "upload_eligible": False}))


if __name__ == "__main__":
    main()
