#!/usr/bin/env python3
"""Existing-image offline manifest/ducking proof with original synthetic signals."""
from copy import deepcopy
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def inside(image):
    from test_sound_assets import sound_fixture, ducking_metrics, filter_pcm, decoded_pcm, sha
    from normalize_video_mix import run_tool
    from video_factory.stages.sound import mix_sound_assets, validated_sound_artifact
    from video_factory.state import atomic_write_json, job_lock
    out = Path("/qualification-output")
    job = out / "job_fixture"
    manifest_path, _ = sound_fixture(job)
    with job_lock(job):
        report = mix_sound_assets(job, manifest_path, run_subprocess_fn=run_tool)
        assert report["rendering_status"] == "pass" and report["encoded_target_status"] == "pass", report
        candidate = validated_sound_artifact(job, report)
    plan, info = report["asset_plan"], report["asset_info"]
    metrics = ducking_metrics(job / "narration.mp4", candidate)
    assert metrics["music_attenuation_db"] >= 8 and abs(metrics["music_recovery_change_db"]) < 1.5
    assert abs(metrics["music_tail_change_db"]) < .5 and abs(metrics["dry_narration_change_db"]) < .5
    assert metrics["encoded_cue_contrast_db"] > 30
    full = filter_pcm(job, plan, info)
    assert full == filter_pcm(job, plan, info)
    baseline_plan = deepcopy(plan)
    baseline_plan["manifest"]["sfx"] = []
    baseline_plan["manifest"]["assets"] = baseline_plan["manifest"]["assets"][:1]
    baseline = filter_pcm(job, baseline_plan, info)
    start, end = 240 * 1600 * 2, (240 * 1600 + 12000) * 2
    assert len(full) == len(baseline) == 48000 * 10 * 2
    outside = max(max(abs(full[i] - baseline[i]) for i in range(start)), max(abs(full[i] - baseline[i]) for i in range(end, len(full))))
    cue = decoded_pcm(job / "assets/cue.wav")
    timing_error = max(abs(full[start + i] - baseline[start + i] - cue[i] * 10 ** (-18 / 20)) for i in range(end - start))
    assert outside < 2e-6 and timing_error < 2e-6
    for name, binding in plan["bindings"].items():
        assert sha(job / name) == binding["sha256"], name
    assert report["status"] == "unknown" and report["upload_eligible"] is False
    assert all(row["status"] == "not_run" for row in report["checks"] if row["code"] not in {"manifest_validation", "tools", "narration_decode", "asset_decode", "mix_encode", "video_continuity", "encoded_decode", "current_bindings"})
    # Declarations cannot self-approve rights; rejection creates no usable output.
    bad = deepcopy(plan["manifest"])
    bad["assets"][0]["rights"]["review_status"] = "approved"
    bad_path = job / "self-approved.json"
    atomic_write_json(bad_path, bad)
    with job_lock(job):
        refused = mix_sound_assets(job, bad_path, run_subprocess_fn=run_tool)
    assert refused["rendering_status"] == "fail" and not refused["candidate_usable"]
    assert candidate.exists()
    source_paths = {"sound.py": "/app/video_factory/stages/sound.py", "mix.py": "/app/video_factory/stages/mix.py",
        "normalize.py": "/app/video_factory/stages/normalize.py", "mix_video_assets.py": "/qualification/mix_video_assets.py",
        "normalize_video_mix.py": "/qualification/normalize_video_mix.py"}
    atomic_write_json(out / "report.json", {"status": "pass", "image": image, "fixture": "original synthetic tones only",
        "metrics": metrics, "pcm_outside_cue_max_error": outside, "pcm_cue_max_error": timing_error, "pcm_repeat_identical": True,
        "input_bytes_unchanged": True, "input_bindings": plan["bindings"], "mixed_artifact": report["mixed_artifact"],
        "mix_report": report["attempt"] + "/report.json", "encoded_metrics": report["encoded_measurement"]["measurements"]["metrics"],
        "tools": report["tools"], "self_approved_rights_refused": True, "rights_clearance": "not_run", "attribution_delivery": "not_run",
        "listener_review": "not_run", "production_qualification": "not_run", "overall_quality": "unknown", "upload_eligible": False,
        "source_hashes": {name: sha(path) for name, path in source_paths.items()}})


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
    out = Path(tempfile.mkdtemp(prefix="sound-assets-check-", dir="/tmp/opencode"))
    package = root / "video-factory/app/video_factory"
    for path in package.rglob("*.py"):
        relative = path.relative_to(package)
        if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
            continue
        target = out / "source" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    (out / "harness").mkdir()
    for name in ("run_sound_assets_check.py", "test_sound_assets.py", "test_mix_diagnostics.py"):
        shutil.copyfile(root / "tests" / name, out / "harness" / name)
    for name in ("mix_video_assets.py", "normalize_video_mix.py"):
        shutil.copyfile(root / "scripts" / name, out / "harness" / name)
    command = ["podman", "run", "--rm", "--pull=never", "--network=none", "--http-proxy=false", "--read-only", "--read-only-tmpfs=false",
        "--cap-drop=ALL", "--security-opt=no-new-privileges", "--memory=1g", "--cpus=2", "--pids-limit=128", "--timeout=120", "--stop-timeout=2",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777", "--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "PYTHONPATH=/app",
        "--volume", f"{out / 'source'}:/app/video_factory:ro", "--volume", f"{out / 'harness'}:/qualification:ro",
        "--volume", f"{out}:/qualification-output:rw", "--workdir=/app", "--entrypoint=/opt/venv/bin/python", args.image,
        "/qualification/run_sound_assets_check.py", "--inside", "--image", args.image]
    result = subprocess.run(command, capture_output=True, text=True, timeout=150)
    (out / "check.log").write_text(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f"Offline sound check failed; inspect {out / 'check.log'}")
    report = json.loads((out / "report.json").read_text())
    files = {name: root / "video-factory/app/video_factory/stages" / name for name in ("sound.py", "mix.py", "normalize.py")}
    files.update({name: root / "scripts" / name for name in ("mix_video_assets.py", "normalize_video_mix.py")})
    assert all(hashlib.sha256(path.read_bytes()).hexdigest() == report["source_hashes"][name] for name, path in files.items())
    print(json.dumps({"report": str(out / "report.json"), **{key: report[key] for key in ("status", "metrics", "pcm_cue_max_error", "pcm_repeat_identical", "input_bytes_unchanged", "overall_quality", "tools")}}, indent=2))


if __name__ == "__main__":
    main()
