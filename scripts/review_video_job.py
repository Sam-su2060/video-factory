#!/usr/bin/env python3
"""Opt-in offline self-declared review intent; never authentication/upload/publish."""
import argparse
import json
from pathlib import Path
import sys

_root = Path(__file__).resolve().parents[1]
for _app in (_root / "video-factory/app", _root / "app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break
from video_factory.stages.review import DISCLOSURES, REALISMS, open_review, show_review, decide_review


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes invalid values/unrecognized arguments.
        self.exit(2, json.dumps({"error": "offline_review_arguments_refused", "upload_eligible": False}) + "\n")


def main():
    parser = PrivateParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("open", "show", "decide"):
        child = sub.add_parser(command)
        child.add_argument("--job-dir", required=True, type=Path, help="Inactive offline/copied job")
        if command != "show":
            child.add_argument("--actor", required=True, help="Self-declared label, not authenticated identity")
            child.add_argument("--notes", default="", help="Private bounded notes; required for rejection; no secrets")
        if command == "open":
            child.add_argument("--disclosure", required=True, choices=DISCLOSURES)
            child.add_argument("--reason", required=True, help="Explicit private rationale; no secrets")
            child.add_argument("--realism", required=True, choices=REALISMS)
        if command == "decide":
            child.add_argument("--expected-revision", required=True)
            child.add_argument("--decision", required=True, choices=("approved", "rejected"))
    args = vars(parser.parse_args())
    command, job_dir = args.pop("command"), args.pop("job_dir")
    try:
        report = {"open": open_review, "show": show_review, "decide": decide_review}[command](job_dir, **args)
        # Never print actor, notes, rationale, artifact content or paths, even on show.
        print(json.dumps({key: report["review"][key] for key in
                          ("revision", "state", "status", "upload_eligible", "checks")}))
        return 0
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, RecursionError):
        print(json.dumps({"error": "offline_review_refused", "upload_eligible": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
