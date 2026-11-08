#!/usr/bin/env python3
"""Opt-in offline context/evaluate only. No transmission, grants, upload or retry."""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
_root = Path(__file__).resolve().parents[1]
for _app in (_root / "video-factory/app", _root / "app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break
from video_factory.stages.delivery_preflight import delivery_context, evaluate_delivery, _fixed


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, json.dumps({"error": "offline_preflight_arguments_refused", **_fixed()}) + "\n")


def main():
    parser = PrivateParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("context", "evaluate"):
        child = sub.add_parser(command)
        child.add_argument("--job-dir", required=True, type=Path, help="Inactive offline job copy")
        child.add_argument("--expected-revision", required=True, help="Exact current E1b review revision")
        child.add_argument("--timeout", type=float, default=60, help="Cooperative deadline, at most 60 seconds")
        if command == "evaluate":
            child.add_argument("--packet", dest="packet_path", required=True, type=Path, help="Bounded synthetic fixture JSON")
    args = vars(parser.parse_args())
    command, job_dir = args.pop("command"), args.pop("job_dir")
    try:
        result = {"context": delivery_context, "evaluate": evaluate_delivery}[command](job_dir, **args)
        print(json.dumps(result, ensure_ascii=True, allow_nan=False))
        return 0
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, RecursionError, AttributeError):
        print(json.dumps({"error": "offline_preflight_refused", **_fixed()}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
