#!/usr/bin/env python3
"""Render the inactive weekly YouTube Packaging & Style Scout workflow:
python3 scripts/build_style_scout_workflow.py > workflows/video-factory-style-scout.json
"""

from __future__ import annotations

import json
from uuid import NAMESPACE_URL, uuid5


NAMESPACE = uuid5(NAMESPACE_URL, "video-factory/style-scout/v1")


def _uid(key: str) -> str:
    return str(uuid5(NAMESPACE, key))


def _assignment(node_name: str, field_name: str, field_type: str, value) -> dict:
    return {
        "id": _uid(f"{node_name}/{field_name}"),
        "name": field_name,
        "type": field_type,
        "value": value,
    }


def _http_options(*, timeout: int, never_error: bool = False) -> dict:
    return {
        "timeout": timeout,
        "allowUnauthorizedCerts": False,
        "redirect": {"redirect": {"followRedirects": False}},
        "response": {"response": {"neverError": never_error}},
    }


def build_workflow() -> dict:
    bridge_headers = {"parameters": [{"name": "X-N8N-Bridge-Token", "value": "__N8N_BRIDGE_TOKEN__"}]}

    scout_body = '={{ JSON.stringify({ max_quota_units: 300, allow_search: true, use_llm: true }) }}'
    digest_body = """={{ JSON.stringify({
    event: "style_digest",
    run_id: $node["Scout YouTube Packaging Styles"].json.run_id || "",
    channels_checked: Number($node["Scout YouTube Packaging Styles"].json.channels_checked || 0),
    videos_analyzed: Number($node["Scout YouTube Packaging Styles"].json.videos_analyzed || 0),
    outliers_found: Number($node["Scout YouTube Packaging Styles"].json.outliers_found || 0),
    quota_units_used: Number($node["Scout YouTube Packaging Styles"].json.quota_units_used || 0),
    patterns: Array.isArray($node["Scout YouTube Packaging Styles"].json.patterns) ? $node["Scout YouTube Packaging Styles"].json.patterns : []
  }) }}"""

    summary_assignments = [
        _assignment("Style Scout Summary", "run_id", "string", '={{ String($node["Scout YouTube Packaging Styles"].json.run_id || "") }}'),
        _assignment("Style Scout Summary", "channels_checked", "number", '={{ Number($node["Scout YouTube Packaging Styles"].json.channels_checked || 0) }}'),
        _assignment("Style Scout Summary", "videos_analyzed", "number", '={{ Number($node["Scout YouTube Packaging Styles"].json.videos_analyzed || 0) }}'),
        _assignment("Style Scout Summary", "outliers_found", "number", '={{ Number($node["Scout YouTube Packaging Styles"].json.outliers_found || 0) }}'),
        _assignment("Style Scout Summary", "quota_units_used", "number", '={{ Number($node["Scout YouTube Packaging Styles"].json.quota_units_used || 0) }}'),
        _assignment("Style Scout Summary", "patterns_proposed", "number", '={{ Number($node["Scout YouTube Packaging Styles"].json.patterns_proposed || 0) }}'),
        _assignment("Style Scout Summary", "telegram_sent", "boolean", '={{ $json.sent === true }}'),
    ]

    nodes = [
        {
            "parameters": {
                "rule": {
                    "interval": [
                        {
                            "field": "cronExpression",
                            "expression": "0 6 * * 0",
                        }
                    ]
                }
            },
            "id": _uid("Weekly YouTube Style Schedule"),
            "name": "Weekly YouTube Style Schedule",
            "type": "n8n-nodes-base.scheduleTrigger",
            "typeVersion": 1.2,
            "position": [160, 200],
        },
        {
            "parameters": {},
            "id": _uid("Manual Trigger"),
            "name": "Manual Trigger",
            "type": "n8n-nodes-base.manualTrigger",
            "typeVersion": 1,
            "position": [160, 380],
        },
        {
            "parameters": {
                "method": "POST",
                "url": "http://10.0.2.2:50092/style/scout",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": scout_body,
                "options": _http_options(timeout=180000, never_error=False),
            },
            "id": _uid("Scout YouTube Packaging Styles"),
            "name": "Scout YouTube Packaging Styles",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [420, 280],
            "retryOnFail": False,
            "notes": (
                "Official YouTube Data API v3 packaging & style scout (zero yt-dlp, <=29-day raw observation TTL). "
                "Scores watchlist/search outlier videos, runs ephemeral local ffmpeg+tesseract thumbnail geometry analysis, "
                "and saves sanitized style patterns in _memory/style_playbook.sqlite for review in Studio."
            ),
            "notesInFlow": True,
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [
                        {
                            "value1": "={{ Array.isArray($json.patterns) && $json.patterns.length > 0 }}",
                            "value2": True,
                        }
                    ]
                }
            },
            "id": _uid("Has New Patterns?"),
            "name": "Has New Patterns?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [680, 280],
        },
        {
            "parameters": {
                "method": "POST",
                "url": "http://10.0.2.2:50094/internal/notify/telegram",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": digest_body,
                "options": _http_options(timeout=20000, never_error=True),
            },
            "id": _uid("Send Telegram Style Digest"),
            "name": "Send Telegram Style Digest",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [940, 180],
            "retryOnFail": False,
            "onError": "continueRegularOutput",
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": summary_assignments}},
            "id": _uid("Style Scout Summary"),
            "name": "Style Scout Summary",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [1200, 280],
        },
    ]

    connections = {
        "Weekly YouTube Style Schedule": {
            "main": [[{"node": "Scout YouTube Packaging Styles", "type": "main", "index": 0}]],
        },
        "Manual Trigger": {
            "main": [[{"node": "Scout YouTube Packaging Styles", "type": "main", "index": 0}]],
        },
        "Scout YouTube Packaging Styles": {
            "main": [[{"node": "Has New Patterns?", "type": "main", "index": 0}]],
        },
        "Has New Patterns?": {
            "main": [
                [{"node": "Send Telegram Style Digest", "type": "main", "index": 0}],
                [{"node": "Style Scout Summary", "type": "main", "index": 0}],
            ],
        },
        "Send Telegram Style Digest": {
            "main": [[{"node": "Style Scout Summary", "type": "main", "index": 0}]],
        },
    }

    return {
        "id": str(NAMESPACE),
        "name": "Video Factory - YouTube Style Scout",
        "nodes": nodes,
        "pinData": {},
        "connections": connections,
        "active": False,
        "settings": {
            "executionTimeout": 300,
            "saveExecutionProgress": True,
            "saveManualExecutions": True,
            "callerPolicy": "workflowsFromSameOwner",
        },
    }


if __name__ == "__main__":
    print(json.dumps(build_workflow(), indent=2, ensure_ascii=True))
