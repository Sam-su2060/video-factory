#!/usr/bin/env python3
"""Local synthetic selection: init, context, reserve, show. No live actions."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

sys.dont_write_bytecode = True
_root = Path(__file__).resolve().parents[1]
for _app in (_root / "video-factory/app", _root / "app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break
from video_factory.topic_selection import fixed, init_store, selection_context, reserve_topic, show_reservation


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, json.dumps({**fixed(), "error": "offline_topic_arguments_refused"}) + "\n")


def main():
    parser = PrivateParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=PrivateParser)
    for command in ("init", "context", "reserve", "show"):
        child = sub.add_parser(command)
        child.add_argument("--ledger", required=True, type=Path)
        child.add_argument("--reservations", required=True, type=Path)
        child.add_argument("--namespace", required=True)
        if command in ("context", "reserve"):
            child.add_argument("--as-of", required=True)
        if command == "reserve":
            child.add_argument("--fixture", required=True, type=Path)
        if command == "show":
            child.add_argument("--attempt-id", required=True)
    args = parser.parse_args()
    kwargs = {"namespace": args.namespace}
    try:
        if args.command == "init":
            result = init_store(args.ledger, args.reservations, **kwargs)
        elif args.command == "context":
            result = selection_context(args.ledger, args.reservations, as_of=args.as_of, **kwargs)
        elif args.command == "reserve":
            result = reserve_topic(args.ledger, args.reservations, as_of=args.as_of, fixture=args.fixture, **kwargs)
        else:
            result = show_reservation(args.ledger, args.reservations, attempt_id=args.attempt_id, **kwargs)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError, RecursionError, OverflowError):
        print(json.dumps({**fixed(), "error": "offline_topic_selection_refused"}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
