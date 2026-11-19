#!/usr/bin/env python3
"""Opt-in stdlib-only local QC assessment CLI (dry-run by default)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

_root = Path(__file__).resolve().parents[1]
for _app in (_root / "app", _root / "video-factory/app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break

from video_factory.stages.qc_assessment import (  # noqa: E402
    DEFAULT_POLICY_ID,
    QCAssessmentError,
    assess_job_qc,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-dir", type=Path, required=True)
    parser.add_argument("--policy-id", default=DEFAULT_POLICY_ID)
    parser.add_argument("--write", action="store_true", help="Atomically write audio_qc.json and media_qc.json (0600)")
    args = parser.parse_args(argv)
    try:
        result = assess_job_qc(args.job_dir, policy_id=args.policy_id, write=args.write)
    except QCAssessmentError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
