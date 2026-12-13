#!/usr/bin/env python3
"""Render the inactive Studio-approved private YouTube upload workflow: python3 scripts/build_upload_workflow.py > workflows/video-factory-upload-approved.json."""

from __future__ import annotations

import json
from uuid import NAMESPACE_URL, uuid5


NAMESPACE = uuid5(NAMESPACE_URL, "video-factory/upload-approved/v1")


def _uid(key: str) -> str:
    return str(uuid5(NAMESPACE, key))


def _assignment(node_name: str, field_name: str, field_type: str, value) -> dict:
    return {
        "id": _uid(f"{node_name}/{field_name}"),
        "name": field_name,
        "type": field_type,
        "value": value,
    }


def build_workflow() -> dict:
    bridge_headers = {"parameters": [{"name": "X-N8N-Bridge-Token", "value": "__N8N_BRIDGE_TOKEN__"}]}

    validate_assignments = [
        _assignment(
            "Validate Upload Request",
            "job_id",
            "string",
            "={{ (() => { const raw = String(($json.body ?? $json).job_id ?? '').trim(); return /^job_[0-9a-f]{8}$/.test(raw) ? raw : ''; })() }}",
        ),
        _assignment(
            "Validate Upload Request",
            "confirm",
            "boolean",
            "={{ ($json.body ?? $json).confirm === true }}",
        ),
        _assignment(
            "Validate Upload Request",
            "operator_approved",
            "boolean",
            "={{ ($json.body ?? $json).operator_approved === true && ($json.body ?? $json).confirm === true }}",
        ),
        _assignment(
            "Validate Upload Request",
            "valid",
            "boolean",
            "={{ (() => { const raw = String(($json.body ?? $json).job_id ?? '').trim(); const bodyOk = /^job_[0-9a-f]{8}$/.test(raw) && ($json.body ?? $json).confirm === true; const h = $json.headers || {}; const studioHdr = String(h['x-video-factory-studio'] ?? '').trim() === '1'; const ctOk = String(h['content-type'] ?? '').toLowerCase().startsWith('application/json'); const noOrigin = !h['origin']; const sfs = String(h['sec-fetch-site'] ?? '').trim().toLowerCase(); const sfsOk = sfs === '' || sfs === 'none'; return bodyOk && studioHdr && ctOk && noOrigin && sfsOk; })() }}",
        ),
        _assignment(
            "Validate Upload Request",
            "privacy_status",
            "string",
            "private",
        ),
        _assignment(
            "Validate Upload Request",
            "title",
            "string",
            "={{ typeof ($json.body ?? $json).title === 'string' ? ($json.body ?? $json).title.trim().slice(0, 100) : '' }}",
        ),
        _assignment(
            "Validate Upload Request",
            "has_description",
            "boolean",
            "={{ typeof ($json.body ?? $json).description === 'string' }}",
        ),
        _assignment(
            "Validate Upload Request",
            "description",
            "string",
            "={{ typeof ($json.body ?? $json).description === 'string' ? ($json.body ?? $json).description.replace(/\\r\\n/g, '\\n').replace(/\\r/g, '\\n').slice(0, 5000) : '' }}",
        ),
        _assignment(
            "Validate Upload Request",
            "has_tags",
            "boolean",
            "={{ Array.isArray(($json.body ?? $json).tags) || typeof ($json.body ?? $json).tags === 'string' }}",
        ),
        _assignment(
            "Validate Upload Request",
            "tags",
            "string",
            "={{ (() => { const raw = ($json.body ?? $json).tags; if (Array.isArray(raw)) return raw.map(t => String(t ?? '').trim()).filter(Boolean).join(',').slice(0, 500); if (typeof raw === 'string') return raw.split(',').map(t => t.trim()).filter(Boolean).join(',').slice(0, 500); return ''; })() }}",
        ),
        _assignment(
            "Validate Upload Request",
            "made_for_kids",
            "boolean",
            "={{ ($json.body ?? $json).made_for_kids === true }}",
        ),
        _assignment(
            "Validate Upload Request",
            "category_id",
            "string",
            "={{ (() => { const raw = String(($json.body ?? $json).category_id ?? '').trim(); return /^\\d{1,2}$/.test(raw) && Number(raw) >= 1 && Number(raw) <= 99 ? String(Number(raw)) : '28'; })() }}",
        ),
        _assignment(
            "Validate Upload Request",
            "caption_language",
            "string",
            "={{ (() => { const raw = String(($json.body ?? $json).caption_language ?? '').trim(); return /^[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{2,8})?$/.test(raw) ? raw : 'en'; })() }}",
        ),
        _assignment(
            "Validate Upload Request",
            "caption_name",
            "string",
            "={{ String(($json.body ?? $json).caption_name ?? '').trim().slice(0, 100) || 'English' }}",
        ),
        _assignment(
            "Validate Upload Request",
            "upload_thumbnail",
            "boolean",
            "={{ ($json.body ?? $json).upload_thumbnail !== false }}",
        ),
        _assignment(
            "Validate Upload Request",
            "upload_captions",
            "boolean",
            "={{ ($json.body ?? $json).upload_captions !== false }}",
        ),
        _assignment(
            "Validate Upload Request",
            "dry_run",
            "boolean",
            "={{ ($json.body ?? $json).dry_run === true }}",
        ),
    ]

    upload_body = """={{ JSON.stringify({
    job_id: $json.job_id,
    privacy_status: "private",
    operator_approved: $json.operator_approved === true,
    ...($json.title ? { title: $json.title } : {}),
    ...($json.has_description === true ? { description: $json.description } : {}),
    ...($json.has_tags === true ? { tags: $json.tags } : {}),
    category_id: $json.category_id,
    caption_language: $json.caption_language,
    caption_name: $json.caption_name,
    made_for_kids: $json.made_for_kids === true,
    dry_run: $json.dry_run === true,
    upload_thumbnail: $json.upload_thumbnail === true,
    upload_captions: $json.upload_captions === true,
    timeout: 600
  }) }}"""

    respond_upload_body = r"""={{ JSON.stringify((() => {
    const raw = $json.body;
    if (raw && typeof raw === 'object' && !Array.isArray(raw)) return raw;
    if (typeof raw === 'string') {
      try {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) return parsed;
      } catch {}
    }
    if ($json.error) {
      const msg = String(typeof $json.error === 'string' ? $json.error : ($json.error.message || '')).toLowerCase();
      if (/invalid_grant|authorization grant|refresh token|oauth|access token|unauthorized|\b401\b/.test(msg)) {
        return {
          ok: false,
          statusCode: 401,
          error_code: 'youtube_oauth_expired',
          error: 'YouTube OAuth token expired or revoked. Reconnect "YouTube account" in n8n Credentials and retry.'
        };
      }
      if (/timed out|timeout|etimedout/.test(msg)) {
        return {
          ok: false,
          statusCode: 504,
          error_code: 'upload_timeout',
          error: 'Upload request timed out before completion; inspect the n8n execution before retrying.'
        };
      }
      if (/econnrefused|enotfound|econnreset|socket hang up|network/.test(msg)) {
        return {
          ok: false,
          statusCode: 502,
          error_code: 'upload_bridge_unreachable',
          error: 'Upload bridge was unreachable from n8n; check n8n-bridge service status.'
        };
      }
      return {
        ok: false,
        statusCode: 502,
        error_code: 'upload_node_error',
        error: 'n8n upload node failed before receiving a bridge response; check the latest Upload Approved execution in n8n.'
      };
    }
    const code = typeof $json.statusCode === 'number' ? $json.statusCode : 502;
    return { ok: code >= 200 && code < 300, statusCode: code };
  })()) }}"""

    respond_upload_code = r"""={{ (() => {
    if (typeof $json.statusCode === 'number' && $json.statusCode >= 200 && $json.statusCode < 600) return $json.statusCode;
    if ($json.error) {
      const msg = String(typeof $json.error === 'string' ? $json.error : ($json.error.message || '')).toLowerCase();
      if (/invalid_grant|authorization grant|refresh token|oauth|access token|unauthorized|\b401\b/.test(msg)) return 401;
      if (/timed out|timeout|etimedout/.test(msg)) return 504;
    }
    return 502;
  })() }}"""

    nodes = [
        {
            "parameters": {
                "httpMethod": "POST",
                "path": "video-factory-upload",
                "responseMode": "responseNode",
                "options": {},
            },
            "id": _uid("Upload Webhook"),
            "name": "Upload Webhook",
            "type": "n8n-nodes-base.webhook",
            "typeVersion": 2,
            "position": [220, 300],
            "webhookId": _uid("Upload Webhook/webhook"),
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": validate_assignments}},
            "id": _uid("Validate Upload Request"),
            "name": "Validate Upload Request",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [460, 300],
            "notes": (
                "Decoupled private-only upload workflow triggered by Video Factory Studio after operator preview. "
                "Requires valid job_id and confirm=true; privacy_status is locked to private and bridge/uploader enforce upload QC."
            ),
            "notesInFlow": True,
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [{
                        "value1": "={{ $json.valid === true }}",
                        "value2": True,
                    }],
                },
            },
            "id": _uid("Is Valid Upload Request?"),
            "name": "Is Valid Upload Request?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [700, 300],
        },
        {
            "parameters": {
                "respondWith": "json",
                "responseBody": '={{ JSON.stringify({ ok: false, error: "invalid_upload_request" }) }}',
                "options": {"responseCode": 400},
            },
            "id": _uid("Respond Invalid Request"),
            "name": "Respond Invalid Request",
            "type": "n8n-nodes-base.respondToWebhook",
            "typeVersion": 1.1,
            "position": [960, 460],
        },
        {
            "parameters": {
                "method": "POST",
                "url": "http://10.0.2.2:50092/youtube/upload",
                "authentication": "predefinedCredentialType",
                "nodeCredentialType": "youTubeOAuth2Api",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": upload_body,
                "options": {
                    "timeout": 900000,
                    "allowUnauthorizedCerts": False,
                    "redirect": {"redirect": {"followRedirects": False}},
                    "response": {"response": {"fullResponse": True, "neverError": True}},
                },
            },
            "id": _uid("Upload to YouTube"),
            "name": "Upload to YouTube",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [960, 200],
            "retryOnFail": False,
            "onError": "continueRegularOutput",
            "credentials": {
                "youTubeOAuth2Api": {
                    "id": "uM1kJq7q9N4HB3yG",
                    "name": "YouTube account",
                }
            },
        },
        {
            "parameters": {
                "respondWith": "json",
                "responseBody": respond_upload_body,
                "options": {
                    "responseCode": respond_upload_code,
                },
            },
            "id": _uid("Respond Upload Result"),
            "name": "Respond Upload Result",
            "type": "n8n-nodes-base.respondToWebhook",
            "typeVersion": 1.1,
            "position": [1220, 200],
        },
    ]

    connections = {
        "Upload Webhook": {"main": [[{"node": "Validate Upload Request", "type": "main", "index": 0}]]},
        "Validate Upload Request": {"main": [[{"node": "Is Valid Upload Request?", "type": "main", "index": 0}]]},
        "Is Valid Upload Request?": {
            "main": [
                [{"node": "Upload to YouTube", "type": "main", "index": 0}],
                [{"node": "Respond Invalid Request", "type": "main", "index": 0}],
            ]
        },
        "Upload to YouTube": {"main": [[{"node": "Respond Upload Result", "type": "main", "index": 0}]]},
    }

    return {
        "id": str(NAMESPACE),
        "name": "Video Factory - Upload Approved",
        "nodes": nodes,
        "pinData": {},
        "connections": connections,
        "active": False,
        "settings": {
            "executionTimeout": 1200,
            "saveExecutionProgress": True,
            "saveManualExecutions": True,
            "callerPolicy": "workflowsFromSameOwner",
        },
    }


if __name__ == "__main__":
    print(json.dumps(build_workflow(), indent=2, ensure_ascii=True))
