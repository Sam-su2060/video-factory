#!/usr/bin/env python3
"""Existing-image, network-none synthetic check of opt-in two-pass candidates."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def inside(image):
    from test_mix_diagnostics import create_fixtures
    from normalize_video_mix import run_tool
    from video_factory.stages.normalize import normalize_final_mix, validated_candidate
    from video_factory.state import atomic_write_json, job_lock
    out = Path("/qualification-output")
    job = out / "job_fixture"
    job.mkdir(mode=0o700)
    fixtures = create_fixtures(job)
    before = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in fixtures.items()}
    expected = {"quiet": "pass", "target": "pass", "hot_peak": "pass", "silence": "unknown", "short": "unknown",
                "no_audio": "fail", "ambiguous": "unknown", "intersample": "unknown"}
    cases, accepted = {}, []
    for name in expected:
        with job_lock(job):
            report = normalize_final_mix(job, fixtures[name], run_subprocess_fn=run_tool)
            assert report["normalization_status"] == expected[name], (name, report)
            assert report["status"] != "pass" and report["upload_eligible"] is False
            if report["candidate_usable"]:
                candidate = validated_candidate(job, report)
                assert candidate.exists() and candidate != fixtures[name]
                assert report["remeasurement"]["status"] == "pass" and report["encoded_verification"]["full_decode"] is True
                accepted.append(candidate)
        cases[name] = {"normalization_status": report["normalization_status"], "candidate_usable": report["candidate_usable"],
            "mode": (report["second_pass"] or {}).get("actual_mode"), "candidate": report["candidate"], "report": report["attempt"] + "/report.json",
            "before": (report["first_pass"] or {}).get("measurements"), "after": (report["remeasurement"] or {}).get("measurements")}
    assert len(accepted) == 3 and all(path.exists() for path in accepted)
    after = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in fixtures.items()}
    assert before == after
    assert not any((job / name).exists() for name in ("audio_qc.json", "delivery.json", "upload_qc.json", "quality.json"))
    source_hashes = {name: hashlib.sha256(Path(path).read_bytes()).hexdigest() for name, path in {
        "mix.py": "/app/video_factory/stages/mix.py", "normalize.py": "/app/video_factory/stages/normalize.py",
        "normalize_video_mix.py": "/qualification/normalize_video_mix.py"}.items()}
    atomic_write_json(out / "report.json", {"status": "pass", "image": image, "cases": cases, "accepted_candidates": len(accepted),
        "source_bytes_unchanged": True, "fixture_sha256": after, "source_hashes": source_hashes, "overall_quality": "unknown",
        "upload_eligible": False, "listener_review": "not_run", "speech_fidelity": "not_run", "rights_clearance": "not_run",
        "tools": {tool: run_tool([tool, "-version"], 10).stdout.splitlines()[0] for tool in ("ffmpeg", "ffprobe")}})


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
    out = Path(tempfile.mkdtemp(prefix="normalization-check-", dir="/tmp/opencode"))
    package = root / "video-factory/app/video_factory"
    for path in package.rglob("*.py"):
        relative = path.relative_to(package)
        if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
            continue
        target = out / "source" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    (out / "harness").mkdir()
    for name in ("run_final_mix_normalization_check.py", "test_mix_diagnostics.py"):
        shutil.copyfile(root / "tests" / name, out / "harness" / name)
    shutil.copyfile(root / "scripts/normalize_video_mix.py", out / "harness/normalize_video_mix.py")
    command = ["podman", "run", "--rm", "--pull=never", "--network=none", "--http-proxy=false", "--read-only", "--read-only-tmpfs=false",
        "--cap-drop=ALL", "--security-opt=no-new-privileges", "--memory=1g", "--cpus=2", "--pids-limit=128", "--timeout=120", "--stop-timeout=2",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777", "--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "PYTHONPATH=/app",
        "--volume", f"{out / 'source'}:/app/video_factory:ro", "--volume", f"{out / 'harness'}:/qualification:ro",
        "--volume", f"{out}:/qualification-output:rw", "--workdir=/app", "--entrypoint=/opt/venv/bin/python", args.image,
        "/qualification/run_final_mix_normalization_check.py", "--inside", "--image", args.image]
    result = subprocess.run(command, capture_output=True, text=True, timeout=150)
    (out / "check.log").write_text(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f"Offline normalization check failed; inspect {out / 'check.log'}")
    report = json.loads((out / "report.json").read_text())
    paths = {"mix.py": root / "video-factory/app/video_factory/stages/mix.py", "normalize.py": root / "video-factory/app/video_factory/stages/normalize.py",
             "normalize_video_mix.py": root / "scripts/normalize_video_mix.py"}
    assert all(hashlib.sha256(path.read_bytes()).hexdigest() == report["source_hashes"][name] for name, path in paths.items())
    print(json.dumps({"report": str(out / "report.json"), **{key: report[key] for key in
        ("status", "accepted_candidates", "source_bytes_unchanged", "overall_quality", "tools")}}, indent=2))


if __name__ == "__main__":
    main()
