#!/usr/bin/env python3
"""Offline synthetic topics: init, ingest, show, rank, shadow-context/evaluate."""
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
from video_factory.topic_ledger import fixed, init_store, ingest_fixture, show_store
from video_factory.topic_scoring import rank_topics
from video_factory.topic_shadow import shadow_context, evaluate_shadow


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, json.dumps({**fixed(), "error": "offline_topic_arguments_refused"}) + "\n")


def main():
    parser = PrivateParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=PrivateParser)
    for command in ("init", "ingest", "show", "rank", "shadow-context", "shadow-evaluate"):
        child = sub.add_parser(command)
        child.add_argument("--store", required=True, type=Path)
        if command in ("ingest", "shadow-evaluate"):
            child.add_argument("--fixture", required=True, type=Path)
        if command in ("rank", "shadow-context", "shadow-evaluate"):
            child.add_argument("--as-of", required=True)
        if command == "shadow-evaluate":
            child.add_argument("--evaluation-as-of", required=True)
    args = parser.parse_args()
    try:
        if args.command == "init":
            result = init_store(args.store)
        elif args.command == "ingest":
            result = ingest_fixture(args.store, args.fixture)
        elif args.command == "rank":
            result = rank_topics(args.store, as_of=args.as_of)
        elif args.command == "shadow-context":
            result = shadow_context(args.store, as_of=args.as_of)
        elif args.command == "shadow-evaluate":
            result = evaluate_shadow(args.store, as_of=args.as_of,
                                     evaluation_as_of=args.evaluation_as_of, fixture=args.fixture)
        else:
            result = show_store(args.store)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError, RecursionError, OverflowError):
        print(json.dumps({**fixed(), "error": "offline_topic_ledger_refused"}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
