#!/usr/bin/env python3
"""Opt-in network-none D2a capture/security check; no live fetch or image build.

Run with the existing immutable development image ID. Artifacts stay in a fresh
/tmp/opencode directory; no production job, runtime or credentials are mounted.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from test_source_receipts import ROOT, capture_fixture
from video_factory.stages import evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    output = Path(tempfile.mkdtemp(prefix="source-receipt-check-", dir="/tmp/opencode"))
    request, _, _ = capture_fixture()
    record = evidence.run_offline_capture(request, args.image, output / "capture")
    png = output / "capture" / (record["evidence_id"] + ".png")
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(png), "-f", "null", "-"], check=True, capture_output=True, timeout=20)
    with tempfile.TemporaryDirectory(prefix="capture-security-", dir="/tmp/opencode") as temp:
        handoff = Path(temp)
        for name in ("worker.cjs", "dom.cjs"):
            shutil.copyfile(evidence.capture_worker_dir() / name, handoff / name)
        shutil.copyfile(ROOT / "tests/source_receipt_security.cjs", handoff / "check.cjs")
        evidence.atomic_write_json(handoff / "request.json", request)
        paths = [handoff, *handoff.iterdir()]
        subprocess.run(["podman", "--remote=false", "unshare", "chgrp", "1000", *(str(p) for p in paths)], check=True, capture_output=True, timeout=10)
        handoff.chmod(0o750)
        for path in paths[1:]:
            path.chmod(0o640)
        command = evidence.capture_command(args.image, handoff)
        command[-1] = "/capture-handoff/check.cjs"
        result = evidence._worker_output(command)
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf-8", errors="replace")[:4000])
        security = json.loads(result.stdout)
        if security.get("status") != "pass":
            raise RuntimeError("Security harness did not pass")
    report = {"status": "pass", "image_id": args.image, "png": record["image"], "png_full_ffmpeg_decode": "pass",
              "receipt": str(png.with_suffix(".json")), "security": security,
              "worker_sources": {name: evidence.text_hash((evidence.capture_worker_dir() / name).read_text()) for name in ("worker.cjs", "dom.cjs")}}
    evidence.atomic_write_json(output / "report.json", report)
    print(json.dumps({"report": str(output / "report.json"), "status": report["status"], "png": report["png"],
                      "security_checks": len(security["checks"]), "png_full_ffmpeg_decode": "pass"}))


if __name__ == "__main__":
    main()
