#!/usr/bin/env python3
"""Opt-in offline EvidenceShot render from run_source_receipt_check.py output.

No image build, source fetch, credentials, production mounts or provider calls.
Uses the real receipt loader and actual Remotion composition in network-none.
"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from test_source_receipts import ROOT, capture_fixture
from video_factory.stages import evidence
from video_factory.stages.beats import build_visual_evidence, plan_beat_sheet
from video_factory.providers.tts import build_prepared_tts
from video_factory.claims import compact_claim_catalog
from video_factory.stages.research import validated_claims


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--receipt-report", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        parser.error("Immutable local image required")
    if shutil.disk_usage(ROOT).free < 5 * 1024**3:
        parser.error("Insufficient free space for isolated render")
    capture_report = json.loads(Path(args.receipt_report).read_text())
    if capture_report.get("status") != "pass" or capture_report["image_id"] != args.image:
        parser.error("Passing matching-image capture/security report required")
    for name, value in capture_report["worker_sources"].items():
        if name not in {"worker.cjs", "dom.cjs"} or evidence.text_hash((evidence.capture_worker_dir() / name).read_text()) != value:
            parser.error("Capture worker source changed; rerun capture check")
    out = Path(tempfile.mkdtemp(prefix="evidence-shot-preview-", dir="/tmp/opencode"))
    shutil.copytree(ROOT / "video-factory/remotion/src", out / "src")
    hashes = {str(p.relative_to(out / "src")): hashlib.sha256(p.read_bytes()).hexdigest() for p in (out / "src").rglob("*") if p.is_file()}
    job = out / "job_fixture"
    (job / "evidence").mkdir(parents=True)
    manifest = Path(capture_report["receipt"])
    for path in (manifest, manifest.with_suffix(".png")):
        shutil.copyfile(path, job / "evidence" / path.name)
    _, ledger, policy = capture_fixture()
    claims = validated_claims(ledger, **policy)
    public = out / "public/generated/job_fixture/evidence"
    receipts, warnings = evidence.load_preview_receipts(job, claims, ledger["documents"], public, draft=True)
    if warnings or len(receipts) != 1:
        raise ValueError("Receipt not valid for the current fixture source")
    cid = claims[0]["claim_id"]
    section = {"id": "s1", "text": claims[0]["text"], "content_kind": "factual", "claim_ids": [cid],
               "audio_path": "", "duration_seconds": 6, "visual_icon": "file", "section_title": "Read the captured excerpt", "visual_hint": "concept"}
    beat = plan_beat_sheet({"sections": [section]}, build_prepared_tts([section]), verified_claims=claims,
                          evidence_manifests=receipts, draft=True)["sections"][0]["beats"][0]
    section["beats"] = [{**beat, "anchor_id": beat["beat_id"], "start_frame": 0, "end_frame": 180, "scene": beat["beat_type"]}]
    props = {"title": "Offline source receipt", "claim_schema_version": 1, "claim_catalog": compact_claim_catalog(claims),
             "visual_evidence": build_visual_evidence(claims, ledger["documents"]), "evidence_shots": receipts, "sections": [section],
             "render_timing": {"version": "timeline-v1", "fps": 30, "total_duration_frames": 330,
                 "intro": {"start_frame": 0, "end_frame": 0}, "outro": {"start_frame": 180, "end_frame": 330},
                 "sections": [{"id": "s1", "start_frame": 0, "end_frame": 180, "audio_start_frame": 0, "audio_end_frame": 180}]}}
    fallback = {**deepcopy(props), "evidence_shots": []}
    cases = [{"name": "evidence-start", "props": props, "frame": 0},
             {"name": "evidence-mid", "props": props, "frame": 90, "render_motion": True},
             {"name": "evidence-end", "props": props, "frame": 179},
             {"name": "quote-fallback", "props": fallback, "frame": 90}]
    (out / "cases.json").write_text(json.dumps(cases))
    command = ["podman", "run", "--rm", "--pull=never", "--network=none", "--http-proxy=false", "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--memory=3g", "--cpus=2", "--pids-limit=512", "--workdir=/app/remotion",
        "--volume", f"{out / 'src'}:/app/remotion/src:ro", "--volume", f"{ROOT / 'tests'}:/qualification:ro",
        "--volume", f"{public}:/app/remotion/public/generated/job_fixture/evidence:ro",
        "--volume", f"{out}:/qualification-output:rw", "--entrypoint=node", args.image, "/qualification/render_phone_first_preview.cjs"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=360)
    (out / "render.log").write_text(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f"Offline render failed; inspect {out / 'render.log'}")
    for case in cases:
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(out / f"{case['name']}.png"), "-vf", "scale=640:360", str(out / f"{case['name']}-phone.png")], check=True, capture_output=True, timeout=20)
    streams = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out / "motion.mp4")], text=True, timeout=20))
    video = next(s for s in streams["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"], int(video["nb_frames"])) == (2560, 1440, 180)
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(out / "motion.mp4"), "-f", "null", "-"], check=True, capture_output=True, timeout=30)
    report = {**json.loads((out / "browser-report.json").read_text()), "image": args.image, "width": 2560, "height": 1440,
              "frames": 180, "full_decode": True, "source_hashes": hashes, "phone_size": [640, 360],
              "receipt_digest": receipts[0]["receipt_digest"], "capture_report": args.receipt_report,
              "operator_visual_approval": "not_run", "ocr_status": "not_run", "production_qualified": False}
    evidence.atomic_write_json(out / "report.json", report)
    print(json.dumps({"report": str(out / "report.json"), "stills": len(cases), "phone_size": report["phone_size"],
                      "width": report["width"], "height": report["height"], "frames": report["frames"], "full_decode": True}))


if __name__ == "__main__":
    main()
