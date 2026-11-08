#!/usr/bin/env python3
"""Opt-in offline thumbnail/SRT preparation; never OAuth, upload or delivery."""
import argparse
import json
from pathlib import Path
import sys

_root = Path(__file__).resolve().parents[1]
for _app in (_root / "video-factory/app", _root / "app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break
from video_factory.stages.attachments import prepare_attachments


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-dir", required=True, type=Path, help="Inactive offline/copied job")
    parser.add_argument("--image", required=True, help="Existing immutable local sha256 image; never downloaded")
    parser.add_argument("--media", default="output.mp4", help="Job-local MP4 basename")
    parser.add_argument("--props", default="thumbnail_props.json", help="Job-local literal title/subtitle JSON basename")
    args = parser.parse_args()
    try:
        report = prepare_attachments(args.job_dir, media_name=args.media, props_name=args.props, image=args.image)
        print(json.dumps({"preparation_status": report["preparation_status"], "report": str(args.job_dir / "attachments.json"),
            "status": "unknown", "prepare_only": True, "upload_eligible": False}))
        return 0
    except (ValueError, OSError, KeyError, TypeError, RuntimeError):
        # No raw media/tool output, credentials or remote identifiers in diagnostics.
        print(json.dumps({"error": "offline_attachment_preparation_refused", "upload_eligible": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
