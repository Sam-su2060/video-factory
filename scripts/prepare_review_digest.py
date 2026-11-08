#!/usr/bin/env python3
"""Prepare/show an opt-in local sanitized digest. Never transmit or authorize."""
import argparse
import json
from pathlib import Path
import sys

_root = Path(__file__).resolve().parents[1]
for _app in (_root / "video-factory/app", _root / "app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break
from video_factory.stages.review_digest import prepare_review_digest, show_review_digest


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, json.dumps({"error": "offline_digest_arguments_refused", "transmission_authorized": False}) + "\n")


def main():
    parser = PrivateParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "show"):
        child = sub.add_parser(command)
        child.add_argument("--job-dir", required=True, type=Path, help="Inactive offline job copy")
        child.add_argument("--expected-revision", required=True, help="Exact current local review revision")
    args = vars(parser.parse_args())
    command, job_dir = args.pop("command"), args.pop("job_dir")
    try:
        projection = {"prepare": prepare_review_digest, "show": show_review_digest}[command](job_dir, **args)
        print(json.dumps(projection, ensure_ascii=True, allow_nan=False))
        return 0
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, RecursionError):
        print(json.dumps({"error": "offline_digest_refused", "transmission_authorized": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
