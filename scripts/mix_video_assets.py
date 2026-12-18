#!/usr/bin/env python3
"""Opt-in offline sound candidates. Manifest validity never clears asset rights."""
import argparse
import json
from pathlib import Path
import sys

_source_root = Path(__file__).resolve().parents[1]
for _app in (_source_root / "video-factory/app", _source_root / "app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break
from normalize_video_mix import run_tool
from video_factory.state import StateError, job_lock, read_json
from video_factory.stages.sound import SoundMixError, mix_sound_assets, validated_sound_artifact
from video_factory.stages.accents import prepare_accents


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-dir", required=True, type=Path, help="Inactive offline/copied job; never default delivery selection")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--manifest", help="Job-local declared asset manifest basename")
    inputs.add_argument("--accents-for-narration", metavar="MASTER.mp4",
                        help="Generate quiet accents for this job-local narration-only master using timeline.json and props.json")
    args = parser.parse_args()
    root = args.job_dir
    try:
        if root.is_symlink() or not root.is_dir():
            raise SoundMixError("unsafe_sound_job")
        with job_lock(root, blocking=False):
            status = read_json(root / "status.json")
            if status and status.get("status") not in {"completed", "failed"}:
                raise SoundMixError("offline_sound_mix_requires_inactive_job")
            manifest = (prepare_accents(root, args.accents_for_narration, run_tool)
                        if args.accents_for_narration else root / args.manifest)
            report = mix_sound_assets(root, manifest, run_subprocess_fn=run_tool)
            candidate = validated_sound_artifact(root, report) if report["candidate_usable"] else None
        print(json.dumps({"rendering_status": report["rendering_status"], "encoded_target_status": report["encoded_target_status"],
            "status": report["status"], "candidate_usable": candidate is not None, "candidate": str(candidate) if candidate else None,
            "mixed_artifact": report["mixed_artifact"], "report": str(root / "sound_mix.json"), "rights_clearance": "not_run",
            "advisory_only": True, "upload_eligible": False}))
        return 0 if candidate is not None else 1
    except BlockingIOError:
        print(json.dumps({"error": "sound_mix_job_busy", "upload_eligible": False}))
        return 2
    except (SoundMixError, StateError, OSError, ValueError, KeyError, TypeError):
        print(json.dumps({"error": "offline_sound_mix_refused", "upload_eligible": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
