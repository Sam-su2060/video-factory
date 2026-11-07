#!/usr/bin/env python3
"""Opt-in D3a contact sheets for a full synthetic network-none Remotion export.

Uses an existing immutable development image only; no live job/provider/credentials,
image build or production qualification. All inputs/outputs are fresh private temp
artifacts. Local FFmpeg verifies actual encoded frames and sheet-cell pixels.
"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.stages.qc import write_quality_report
from video_factory.stages.beats import plan_beat_sheet
from video_factory.stages.timeline import build_timeline
from video_factory.providers.tts import build_prepared_tts
from video_factory.state import atomic_write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        parser.error("Immutable local development image required")
    if shutil.disk_usage(ROOT).free < 5 * 1024**3:
        parser.error("Insufficient free space for isolated render")
    out = Path(tempfile.mkdtemp(prefix="visual-diagnostics-check-", dir="/tmp/opencode"))
    job = out / "job_fixture"
    job.mkdir(mode=0o700)
    shutil.copytree(ROOT / "video-factory/remotion/src", out / "src")
    hashes = {str(p.relative_to(out / "src")): hashlib.sha256(p.read_bytes()).hexdigest() for p in (out / "src").rglob("*") if p.is_file()}
    base = {"content_kind": "illustrative", "claim_ids": [], "audio_path": "", "visual_icon": "terminal"}
    sections = [{**deepcopy(base), "id": "code", "section_title": "Inspect the exact window", "duration_seconds": 12,
        "text": ("Imagine a synthetic read with a bounded window. The fixture retains complete source lines for review. " * 5).strip(),
        "visual_hint": "code", "code": "\n".join(f'const limit_{index:02d} = "--keep_exact";' for index in range(1, 25)),
        "key_points": ["Exact source lines", "Synthetic fixture only"]},
        {**deepcopy(base), "id": "compare", "section_title": "Separate checks from approval", "duration_seconds": 4,
        "text": "Imagine a synthetic review. A decoded sample is not human approval.", "visual_hint": "comparison",
        "comparison_items": [{"label": "Machine check", "value": "Decode", "detail": "Inspect exact frame samples"},
                             {"label": "Operator review", "value": "Pending", "detail": "No readability certification"}]}]
    prepared = build_prepared_tts(sections)
    beat_sheet = plan_beat_sheet({"sections": sections}, prepared)
    timeline = build_timeline(sections, prepared_tts=prepared, beat_sheet=beat_sheet, stinger_duration_seconds=.8)
    for section, entry in zip(sections, timeline["sections"]):
        section["beats"] = entry["beat_anchors"]
    props = {"title": "Synthetic boundary diagnostics", "subtitle": "Offline samples, not production approval",
        "claim_schema_version": 1, "claim_catalog": [], "visual_evidence": [], "sections": sections, "render_timing": {
        "version": timeline["timeline_version"], "fps": 30, "total_duration_frames": timeline["total_duration_frames"],
        **{key: timeline.get(key) for key in ("intro", "outro", "stinger")}, "sections": [
            {key: entry[key] for key in ("id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")}
            for entry in timeline["sections"]]}}
    atomic_write_json(job / "timeline.json", timeline)
    atomic_write_json(job / "props.json", props)
    atomic_write_json(out / "cases.json", [{"name": "diagnostic", "props": props, "frame": timeline["sections"][0]["start_frame"] + 60,
        "render_motion": True, "motion_concurrency": 1, "motion_timeout_ms": 60000,
        "motion_frame_range": [0, timeline["total_duration_frames"] - 1]}])
    command = ["podman", "run", "--rm", "--pull=never", "--network=none", "--http-proxy=false", "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--memory=3g", "--cpus=2", "--pids-limit=512", "--workdir=/app/remotion", "--volume", f"{out / 'src'}:/app/remotion/src:ro",
        "--volume", f"{ROOT / 'tests'}:/qualification:ro", "--volume", f"{out}:/qualification-output:rw", "--entrypoint=node", args.image,
        "/qualification/render_phone_first_preview.cjs"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=480)
    (out / "render.log").write_text(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f"Offline render failed; inspect {out / 'render.log'}")
    video = job / "output.mp4"
    shutil.copyfile(out / "motion.mp4", video)
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(video), "-f", "null", "-"], check=True, capture_output=True, timeout=60)
    runner = lambda cmd, timeout: subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    quality = write_quality_report(job, video, run_subprocess_fn=runner)
    if quality["diagnostic_status"] != "pass" or quality["status"] != "unknown" or quality["upload_eligible"] is not False:
        raise RuntimeError(f"Unexpected diagnostic result; inspect {job / 'quality.json'}")
    samples = quality["artifacts"]["samples"]

    def rgb(path, vf):
        return subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-vf", vf, "-vsync", "0", "-threads", "1",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=60)

    verified = []
    for sample in (samples[0], samples[len(samples) // 2], samples[-1]):
        expected = rgb(video, f"select=eq(n\\,{sample['frame']}),scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1")
        actual = rgb(job / sample["path"], "null")
        sheet = job / quality["artifacts"]["sheets"][sample["page"] - 1]["path"]
        x, y = 12 + (sample["column"] - 1) * 652, 12 + (sample["row"] - 1) * 372
        assert actual == expected == rgb(sheet, f"crop=640:360:{x}:{y}"), "Encoded frame/sheet cell mismatch"
        verified.append({"frame": sample["frame"], "rgb_sha256": hashlib.sha256(actual).hexdigest()})
    report = {"status": "pass", "image": args.image, **json.loads((out / "browser-report.json").read_text()),
        "renderer_source_hashes": hashes, "qc_source_sha256": hashlib.sha256((ROOT / "video-factory/app/video_factory/stages/qc.py").read_bytes()).hexdigest(),
        "quality_path": str(job / "quality.json"), "total_frames": timeline["total_duration_frames"], "full_video_decode": True,
        "phone_samples": len(samples), "contact_sheets": len(quality["artifacts"]["sheets"]), "exact_frame_and_sheet_cell_checks": verified,
        "diagnostic_status": quality["diagnostic_status"], "overall_quality_status": quality["status"], "upload_eligible": False,
        "operator_approval": "not_run", "ocr_status": "not_run", "audio_mix_status": "not_run",
        "render_concurrency": 1, "render_readiness_timeout_ms": 60000}
    atomic_write_json(out / "report.json", report)
    print(json.dumps({key: report[key] for key in ("status", "total_frames", "phone_samples", "contact_sheets", "diagnostic_status", "overall_quality_status", "full_video_decode")}, indent=2))
    print(f"Report: {out / 'report.json'}")
    print(f"Contact-sheet index: {job / quality['artifacts']['index']['path']}")


if __name__ == "__main__":
    main()
