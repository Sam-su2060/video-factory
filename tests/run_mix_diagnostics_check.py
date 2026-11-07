#!/usr/bin/env python3
"""Opt-in synthetic D3b audio check in an existing immutable network-none image.

No image build, real voices/assets, provider, production mounts, audio rewriting
or qualification. Outputs and a frozen source copy remain in /tmp/opencode.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile


def inside(image):
    from test_mix_diagnostics import create_fixtures, runner, quality_fixture
    from video_factory.stages.mix import write_mix_diagnostics, attach_mix_summary
    from video_factory.state import atomic_write_json
    out = Path("/qualification-output")
    folder = out / "fixtures"
    folder.mkdir(mode=0o700)
    fixtures = create_fixtures(folder)
    before = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in fixtures.items()}
    expected = {"target": "pass", "quiet": "fail", "hot_peak": "fail", "silence": "unknown", "short": "unknown",
                "no_audio": "fail", "ambiguous": "unknown", "intersample": "fail"}
    cases = {}
    for name in [key for key in fixtures if key != "target"] + ["target"]:
        report = write_mix_diagnostics(folder, [fixtures[name]], run_subprocess_fn=runner)
        assert report["diagnostic_status"] == expected[name], (name, report)
        assert report["status"] != "pass" and report["upload_eligible"] is False
        atomic_write_json(out / (name + ".json"), report)
        item = report["files"][0]
        cases[name] = {"diagnostic_status": report["diagnostic_status"], "overall_status": report["status"],
            "metrics": item["measurements"]["metrics"] if item["measurements"] else None,
            "checks": {check["code"]: check["status"] for check in item["checks"]}}
    # The last report is the actual target programme. Attach to an explicitly
    # unrun visual fixture, never manufacture visual/OCR/human qualification.
    quality = quality_fixture()
    quality["diagnostic_status"] = "not_run"
    quality = attach_mix_summary(folder, quality, report)
    assert quality["mix_diagnostic_status"] == "pass" and quality["status"] == "unknown" and not quality["upload_eligible"]
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(fixtures["intersample"]), "-map", "0:a:0", "-vn",
        "-f", "f32le", "-acodec", "pcm_f32le", "-"], timeout=20)
    sample_peak = 20 * math.log10(max(abs(value[0]) for value in struct.iter_unpack("<f", raw)))
    true_peak = cases["intersample"]["metrics"]["true_peak_dbtp"]["value"]
    assert sample_peak < -3.5 and true_peak > -1
    after = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in fixtures.items()}
    assert before == after
    result = {"status": "pass", "image": image, "fixture_kind": "original synthetic tones, no speech/assets/production qualification",
        "tools": report["tools"], "cases": cases, "fixture_sha256": after, "source_bytes_unchanged": True,
        "sample_peak_dbfs": sample_peak, "true_peak_dbtp": true_peak, "overall_quality": quality["status"],
        "upload_eligible": False, "speech_fidelity": "not_run", "rights_review": "not_run", "listener_review": "not_run",
        "source_sha256": hashlib.sha256(Path("/app/video_factory/stages/mix.py").read_bytes()).hexdigest()}
    atomic_write_json(out / "report.json", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        parser.error("Immutable existing development image required")
    if args.inside:
        inside(args.image)
        return
    root = Path(__file__).resolve().parents[1]
    out = Path(tempfile.mkdtemp(prefix="mix-diagnostics-check-", dir="/tmp/opencode"))
    package = root / "video-factory/app/video_factory"
    for path in package.rglob("*.py"):
        relative = path.relative_to(package)
        if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
            continue
        target = out / "source" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    (out / "harness").mkdir()
    for name in ("run_mix_diagnostics_check.py", "test_mix_diagnostics.py"):
        shutil.copyfile(root / "tests" / name, out / "harness" / name)
    command = ["podman", "run", "--rm", "--pull=never", "--network=none", "--http-proxy=false", "--read-only", "--read-only-tmpfs=false",
        "--cap-drop=ALL", "--security-opt=no-new-privileges", "--memory=1g", "--cpus=2", "--pids-limit=128", "--timeout=120", "--stop-timeout=2",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777", "--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "PYTHONPATH=/app",
        "--volume", f"{out / 'source'}:/app/video_factory:ro", "--volume", f"{out / 'harness'}:/qualification:ro",
        "--volume", f"{out}:/qualification-output:rw", "--workdir=/app", "--entrypoint=/opt/venv/bin/python", args.image,
        "/qualification/run_mix_diagnostics_check.py", "--inside", "--image", args.image]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=150)
    (out / "check.log").write_text(completed.stdout + completed.stderr)
    if completed.returncode:
        raise RuntimeError(f"Offline audio check failed; inspect {out / 'check.log'}")
    report = json.loads((out / "report.json").read_text())
    assert report["source_sha256"] == hashlib.sha256((root / "video-factory/app/video_factory/stages/mix.py").read_bytes()).hexdigest()
    print(json.dumps({"report": str(out / "report.json"), "status": report["status"], "cases": len(report["cases"]),
        "sample_peak_dbfs": report["sample_peak_dbfs"], "true_peak_dbtp": report["true_peak_dbtp"],
        "source_bytes_unchanged": report["source_bytes_unchanged"], "overall_quality": report["overall_quality"], "tools": report["tools"]}, indent=2))


if __name__ == "__main__":
    main()
