#!/usr/bin/env python3
"""Opt-in D1b still/motion check using an existing image, never a live service.

No pulls/downloads, provider calls, host credentials or generated job-data mounts.
All source/props/outputs are copied to a new /tmp/opencode directory for review.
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

from test_phone_first_visuals import evidence_fixture
from video_factory.claims import compact_claim_catalog

ROOT = Path(__file__).resolve().parents[1]


def preview_cases():
    claims, _, evidence = evidence_fixture()
    cid = claims[0]["claim_id"]
    base = {"id": "s1", "text": "Imagine a synthetic lease protecting a write.", "content_kind": "illustrative",
            "claim_ids": [cid], "audio_path": "", "duration_seconds": 6, "visual_icon": "terminal", "section_title": "Inspect the lease"}

    def beat(start, end, scene, target):
        return {"anchor_id": f"b{start}", "section_id": "s1", "start_frame": start, "end_frame": end,
                "scene": scene, "claim_ids": [cid], "focal_target": target,
                "camera_motion": {"mode": "push-in", "start_scale": 1, "end_scale": 1.04}}

    cases = []
    values = [
        ("code", {"visual_hint": "code", "code": "\n".join(f'const lease_{i} = "--keep_exact";' for i in range(1, 21)),
                  "key_points": ["Exact source", "No live commands"], "beats": [
                      beat(0, 90, "code-line-focus", {"source_field": "code", "start_line": 1, "end_line": 2}),
                      beat(90, 180, "code-line-focus", {"source_field": "code", "start_line": 17, "end_line": 18})]}),
        ("diagram", {"visual_hint": "diagram", "diagram_nodes": [{"id": "proxy", "label": "Fixture Proxy"},
                     {"id": "lease", "label": "Lease Store"}, {"id": "worker", "label": "Fixture Worker"}],
                     "diagram_edges": [{"from": "proxy", "to": "lease", "label": "lease"}, {"from": "lease", "to": "worker", "label": "epoch"}],
                     "beats": [beat(0, 180, "diagram-reveal-node", {"active_node_id": "lease", "revealed_node_ids": ["proxy", "lease"]})]}),
        ("quote", {"visual_hint": "concept", "section_title": "Read the exact excerpt", "beats": [beat(0, 180, "quote-card", {
                   "claim_id": cid, "source_id": evidence[0]["source_id"], "quote_text": evidence[0]["excerpt"]})]}),
        ("stat", {"visual_hint": "concept", "section_title": "Lease timeout", "beats": [beat(0, 180, "kinetic-stat", {
                  "claim_id": cid, "stat_value": "5 seconds"})]}),
        ("logos", {"visual_hint": "concept", "key_points": ["Synthetic badge obligations", "No brand assets downloaded"],
                   "logo_row": [{"name": "Fixture technology", "asset_kind": "text_badge", "trademark_notice": "Review pending.",
                                 "attribution": "Text badge only."}], "beats": [beat(0, 180, "concept-focus", {"key_point_index": 0})]}),
        ("comparison", {"visual_hint": "comparison", "section_title": "Compare the review steps", "comparison_items": [
                         {"label": "Inspect", "value": "Read", "detail": "Inspect the state"},
                         {"label": "Plan", "value": "Decide", "detail": "Choose the next step"},
                         {"label": "Check", "value": "Verify", "detail": "Check the result"},
                         {"label": "Review", "value": "Hold", "detail": "Await operator review"}],
                         "beats": [beat(0, 180, "compare-row", {"focus_index": 2})]}),
        ("table", {"visual_hint": "table", "section_title": "Follow the review state", "table_headers": ["Stage", "Input", "Outcome"],
                   "table_rows": [["Inspect", "State", "Read"], ["Plan", "Policy", "Decide"], ["Check", "Token", "Verify"],
                                  ["Review", "Evidence", "Hold"], ["Record", "Decision", "Save"]],
                   "beats": [beat(0, 180, "compare-row", {"focus_index": 2})]}),
    ]
    for name, fields in values:
        section = {**deepcopy(base), **fields}
        props = {"title": "Synthetic visual fixture", "claim_schema_version": 1, "claim_catalog": compact_claim_catalog(claims),
                 "visual_evidence": evidence, "sections": [section], "render_timing": {
                     "version": "timeline-v1", "fps": 30, "total_duration_frames": 330,
                     "intro": {"start_frame": 0, "end_frame": 0}, "outro": {"start_frame": 180, "end_frame": 330},
                     "sections": [{"id": "s1", "start_frame": 0, "end_frame": 180, "audio_start_frame": 0, "audio_end_frame": 180}]}}
        cases.append({"name": name, "props": props, "frame": 140 if name == "code" else 60})
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Existing immutable development image SHA-256; never latest")
    args = parser.parse_args()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        parser.error("Immutable local image ID required")
    if shutil.disk_usage(ROOT).free < 5 * 1024**3:
        parser.error("Insufficient free space for isolated render")
    out = Path(tempfile.mkdtemp(prefix="phone-first-preview-", dir="/tmp/opencode"))
    shutil.copytree(ROOT / "video-factory/remotion/src", out / "src")
    hashes = {str(p.relative_to(out / "src")): hashlib.sha256(p.read_bytes()).hexdigest() for p in (out / "src").rglob("*") if p.is_file()}
    (out / "cases.json").write_text(json.dumps(preview_cases()))
    command = ["podman", "run", "--rm", "--pull=never", "--network=none", "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--memory=3g", "--cpus=2", "--pids-limit=512", "--workdir=/app/remotion",
        "--volume", f"{out / 'src'}:/app/remotion/src:ro", "--volume", f"{ROOT / 'tests'}:/qualification:ro",
        "--volume", f"{out}:/qualification-output:rw", "--entrypoint=node", args.image, "/qualification/render_phone_first_preview.cjs"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=360)
    (out / "render.log").write_text(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f"Offline render failed; inspect {out / 'render.log'}")
    for name in (case["name"] for case in preview_cases()):
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(out / f"{name}.png"), "-vf", "scale=640:360", str(out / f"{name}-phone.png")], check=True, timeout=20)
    media = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out / "motion.mp4")], text=True, timeout=20))
    video = next(s for s in media["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"], int(video["nb_frames"])) == (2560, 1440, 180)
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(out / "motion.mp4"), "-f", "null", "-"], check=True, timeout=30)
    report = {**json.loads((out / "browser-report.json").read_text()), "image": args.image, "width": 2560, "height": 1440,
              "frames": 180, "full_decode": True, "source_hashes": hashes, "phone_size": [640, 360],
              "operator_visual_approval": "not_run", "output_dir": str(out)}
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({key: value for key, value in report.items() if key != "source_hashes"}, indent=2))


if __name__ == "__main__":
    main()
