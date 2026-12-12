#!/usr/bin/env python3
"""Render the inactive scheduled Trending AI Topic Scout workflow: python3 scripts/build_topic_scout_workflow.py > workflows/video-factory-topic-scout.json."""

from __future__ import annotations

import json
from uuid import NAMESPACE_URL, uuid5


NAMESPACE = uuid5(NAMESPACE_URL, "video-factory/topic-scout/v1")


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

    scout_body = '={{ JSON.stringify({ max_candidates: 5, use_tavily: true, use_llm: true }) }}'
    digest_body = """={{ JSON.stringify({
    event: "topic_digest",
    run_id: $node["Scout Trending AI Topics"].json.run_id || "",
    fetched_count: Number($node["Scout Trending AI Topics"].json.fetched_count || 0),
    deduped_count: Number($node["Scout Trending AI Topics"].json.deduped_count || 0),
    saved_count: Number($node["Scout Trending AI Topics"].json.saved_count || 0),
    candidates: Array.isArray($node["Scout Trending AI Topics"].json.candidates) ? $node["Scout Trending AI Topics"].json.candidates : []
  }) }}"""

    summary_assignments = [
        _assignment("Scout Summary", "run_id", "string", '={{ String($node["Scout Trending AI Topics"].json.run_id || "") }}'),
        _assignment("Scout Summary", "fetched_count", "number", '={{ Number($node["Scout Trending AI Topics"].json.fetched_count || 0) }}'),
        _assignment("Scout Summary", "deduped_count", "number", '={{ Number($node["Scout Trending AI Topics"].json.deduped_count || 0) }}'),
        _assignment("Scout Summary", "saved_count", "number", '={{ Number($node["Scout Trending AI Topics"].json.saved_count || 0) }}'),
        _assignment("Scout Summary", "telegram_sent", "boolean", '={{ $json.sent === true }}'),
    ]

    nodes = [
        {
            "parameters": {
                "rule": {
                    "interval": [
                        {
                            "field": "cronExpression",
                            "expression": "0 9 * * *",
                        }
                    ]
                }
            },
            "id": _uid("Daily AI Topic Schedule"),
            "name": "Daily AI Topic Schedule",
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
                "url": "http://10.0.2.2:50092/topics/scout",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": scout_body,
                "options": _http_options(timeout=180000, never_error=False),
            },
            "id": _uid("Scout Trending AI Topics"),
            "name": "Scout Trending AI Topics",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [420, 280],
            "retryOnFail": False,
            "notes": (
                "Fetches HN AI, Hugging Face Daily Papers, curated AI lab/OSS RSS feeds, and optional Tavily news; "
                "deduplicates in 3 layers against topics.sqlite and existing video-factory jobs; "
                "stores top novel candidates for review in Video Factory Studio."
            ),
            "notesInFlow": True,
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [
                        {
                            "value1": "={{ Array.isArray($json.candidates) && $json.candidates.length > 0 }}",
                            "value2": True,
                        }
                    ]
                }
            },
            "id": _uid("Has New Candidates?"),
            "name": "Has New Candidates?",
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
            "id": _uid("Send Telegram Topic Digest"),
            "name": "Send Telegram Topic Digest",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [940, 180],
            "retryOnFail": False,
            "onError": "continueRegularOutput",
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": summary_assignments}},
            "id": _uid("Scout Summary"),
            "name": "Scout Summary",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [1200, 280],
        },
    ]

    connections = {
        "Daily AI Topic Schedule": {
            "main": [[{"node": "Scout Trending AI Topics", "type": "main", "index": 0}]],
        },
        "Manual Trigger": {
            "main": [[{"node": "Scout Trending AI Topics", "type": "main", "index": 0}]],
        },
        "Scout Trending AI Topics": {
            "main": [[{"node": "Has New Candidates?", "type": "main", "index": 0}]],
        },
        "Has New Candidates?": {
            "main": [
                [{"node": "Send Telegram Topic Digest", "type": "main", "index": 0}],
                [{"node": "Scout Summary", "type": "main", "index": 0}],
            ],
        },
        "Send Telegram Topic Digest": {
            "main": [[{"node": "Scout Summary", "type": "main", "index": 0}]],
        },
    }

    return {
        "id": str(NAMESPACE),
        "name": "Video Factory - AI Topic Scout",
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
