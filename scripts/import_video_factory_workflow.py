#!/usr/bin/env python3
"""Render an API-safe, token-injected copy of an n8n workflow template.

This helper does NOT call the n8n API. It replaces the __N8N_BRIDGE_TOKEN__
placeholder and strips template-only top-level fields (pinData, versionId,
meta, id, active, tags) that n8n 2.11.2 rejects on workflow create/update, so
the output can be pushed verbatim via PUT/POST /api/v1/workflows.

The rendered file contains the live bridge token: it must never be written
into the repository. Outputs inside the repo are refused unless --force.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


PLACEHOLDER = "__N8N_BRIDGE_TOKEN__"
API_SAFE_FIELDS = ("name", "nodes", "connections", "settings")
REPO_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--force"]
    force = "--force" in sys.argv[1:]
    if len(args) != 2:
        print("usage: import_video_factory_workflow.py INPUT OUTPUT [--force]", file=sys.stderr)
        print("OUTPUT should live outside the repo (e.g. /tmp); it contains the live token.", file=sys.stderr)
        return 2

    input_path = Path(args[0])
    output_path = Path(args[1])
    token = os.environ.get("N8N_BRIDGE_TOKEN", "").strip()
    if not token:
        print("N8N_BRIDGE_TOKEN is required", file=sys.stderr)
        return 3

    try:
        output_resolved = output_path.resolve()
        if output_resolved.is_relative_to(REPO_ROOT) and not force:
            print(f"refusing to write token-bearing JSON inside the repo ({output_resolved}); use --force to override", file=sys.stderr)
            return 7
    except OSError as exc:
        print(f"cannot resolve output path: {exc}", file=sys.stderr)
        return 7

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

    api_safe = {key: validated[key] for key in API_SAFE_FIELDS if key in validated}
    if "nodes" not in api_safe or "connections" not in api_safe:
        print("workflow template is missing nodes/connections", file=sys.stderr)
        return 6

    output_path.write_text(json.dumps(api_safe, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    try:
        output_path.chmod(0o600)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
