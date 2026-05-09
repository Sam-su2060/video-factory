#!/usr/bin/env python3
"""Inject runtime bridge token into n8n workflow JSON before import."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


PLACEHOLDER = "__N8N_BRIDGE_TOKEN__"


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: import_video_factory_workflow.py INPUT OUTPUT", file=sys.stderr)
        return 2

    input_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2])
    token = os.environ.get("N8N_BRIDGE_TOKEN", "").strip()
    if not token:
        print("N8N_BRIDGE_TOKEN is required", file=sys.stderr)
        return 3

    payload = json.loads(input_path.read_text(encoding="utf-8"))
    text = json.dumps(payload, ensure_ascii=True)
    if PLACEHOLDER not in text:
        print(f"placeholder {PLACEHOLDER!r} not found", file=sys.stderr)
        return 4

    rendered = text.replace(PLACEHOLDER, token)
    if PLACEHOLDER in rendered:
        print("placeholder still present after replacement", file=sys.stderr)
        return 5

    try:
        validated = json.loads(rendered)
    except json.JSONDecodeError as exc:
        print(f"resulting JSON is invalid: {exc}", file=sys.stderr)
        return 6

    output_path.write_text(json.dumps(validated, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
