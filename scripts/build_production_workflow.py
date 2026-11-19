#!/usr/bin/env python3
"""Render the inactive hardened production export: python3 scripts/build_production_workflow.py > workflows/video-factory-production.json."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5


NAMESPACE = uuid5(NAMESPACE_URL, "video-factory/production/v1")
STAGES_JS = (
    "['queue','research','architect','script','polish','text_checks','audio',"
    "'diagram','render','compress','enhance','mix_diagnostics','visual_qc','finalize']"
)
JOB_ID_JS = (
    "typeof $node[\"Check Status\"].json.job_id === 'string' "
    "&& $node[\"Check Status\"].json.job_id.length === 12 "
    "&& /^job_[0-9a-f]{8}$/.test($node[\"Check Status\"].json.job_id) "
    "? $node[\"Check Status\"].json.job_id : ''"
)


def _uid(key: str) -> str:
    return str(uuid5(NAMESPACE, key))


def _assignment(node_name: str, field_name: str, field_type: str, value) -> dict:
    return {
        "id": _uid(f"{node_name}/{field_name}"),
        "name": field_name,
        "type": field_type,
        "value": value,
    }


def _http_options(*, timeout: int, response_format: str | None = None) -> dict:
    response = {"neverError": False}
    if response_format == "file":
        response = {"responseFormat": "file", "outputPropertyName": "data", "neverError": False}
    return {
        "timeout": timeout,
        "allowUnauthorizedCerts": False,
        "redirect": {"redirect": {"followRedirects": False}},
        "response": {"response": response},
    }


def build_workflow() -> dict:
    inputs_assignments = [
        _assignment(
            "Production Inputs",
            "topic",
            "string",
            "AI Agents in Production: From Demo Magic to Reliable Systems",
        ),
        _assignment("Production Inputs", "target_duration_seconds", "number", 60),
        _assignment("Production Inputs", "duration_minutes", "number", 0),
        _assignment("Production Inputs", "spine_template", "string", ""),
        _assignment("Production Inputs", "audience", "string", ""),
        _assignment("Production Inputs", "key_points", "array", []),
        _assignment("Production Inputs", "tone", "string", ""),
        _assignment("Production Inputs", "tts_voice", "string", "am_liam"),
        _assignment("Production Inputs", "tts_speed", "number", 1.1),
        _assignment("Production Inputs", "tts_provider", "string", ""),
        _assignment("Production Inputs", "call_to_action", "string", ""),
        _assignment("Production Inputs", "seed_sources", "array", []),
        _assignment("Production Inputs", "draft", "boolean", False),
        _assignment("Production Inputs", "background_music", "boolean", False),
        _assignment("Production Inputs", "captions_enabled", "boolean", True),
        _assignment("Production Inputs", "three_pilot_enabled", "boolean", False),
        _assignment("Production Inputs", "render_drawio_diagrams", "boolean", False),
        _assignment("Production Inputs", "delivery_targets", "array", []),
        _assignment("Production Inputs", "telegram_chat_id", "string", ""),
        _assignment("Production Inputs", "download_mp4", "boolean", True),
        _assignment("Production Inputs", "upload_to_youtube", "boolean", False),
        _assignment("Production Inputs", "upload_thumbnail", "boolean", True),
        _assignment("Production Inputs", "upload_captions", "boolean", True),
        _assignment("Production Inputs", "youtube_privacy_status", "string", "private"),
        _assignment("Production Inputs", "youtube_made_for_kids", "boolean", False),
        _assignment("Production Inputs", "youtube_dry_run", "boolean", False),
        _assignment("Production Inputs", "poll_started_at_ms", "number", "={{ Date.now() }}"),
    ]

    start_body = """={{ JSON.stringify($execution?.id && $workflow?.id ? {
    topic: $json.topic,
    duration_minutes: $json.duration_minutes,
    target_duration_seconds: $json.target_duration_seconds,
    spine_template: $json.spine_template,
    audience: $json.audience,
    key_points: $json.key_points,
    tone: $json.tone,
    ...($json.tts_voice && String($json.tts_voice).trim() ? { tts_voice: String($json.tts_voice).trim() } : {}),
    ...(typeof $json.tts_speed === 'number' && Number.isFinite($json.tts_speed) && $json.tts_speed > 0 ? { tts_speed: $json.tts_speed } : {}),
    ...($json.tts_provider && String($json.tts_provider).trim() ? { tts_provider: String($json.tts_provider).trim().toLowerCase() } : {}),
    ...($json.call_to_action && String($json.call_to_action).trim() ? { call_to_action: String($json.call_to_action).trim() } : {}),
    seed_sources: $json.seed_sources,
    draft: $json.draft === true,
    background_music: $json.background_music === true,
    captions_enabled: $json.captions_enabled === true,
    three_pilot_enabled: $json.three_pilot_enabled === true,
    render_drawio_diagrams: $json.render_drawio_diagrams === true,
    delivery_targets: $json.delivery_targets,
    telegram_chat_id: $json.telegram_chat_id,
    n8n_execution_id: String($execution.id),
    n8n_workflow_id: $workflow.id
  } : {}) }}"""

    upload_body = """={{ JSON.stringify({
    job_id: $json.job_id,
    privacy_status: "private",
    made_for_kids: $node["Production Inputs"].json["youtube_made_for_kids"] === true,
    dry_run: $node["Production Inputs"].json["youtube_dry_run"] === true,
    upload_thumbnail: $node["Production Inputs"].json["upload_thumbnail"] === true,
    upload_captions: $node["Production Inputs"].json["upload_captions"] === true,
    timeout: 600
  }) }}"""

    summary_assignments = [
        _assignment("Production Summary", "preview_ready", "boolean", "={{ !!$binary?.data }}"),
        _assignment("Production Summary", "job_id", "string", f"={{{{ {JOB_ID_JS} }}}}"),
        _assignment(
            "Production Summary",
            "render_status",
            "string",
            "={{ ['queued','processing','running','completed','failed'].includes($node[\"Check Status\"].json.status) ? $node[\"Check Status\"].json.status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "stage",
            "string",
            f"={{{{ {STAGES_JS}.includes($node[\"Check Status\"].json.stage) ? $node[\"Check Status\"].json.stage : 'unknown' }}}}",
        ),
        _assignment(
            "Production Summary",
            "outcome",
            "string",
            "={{ ['in_progress','completed','failed','expired'].includes($node[\"Check Status\"].json.outcome) ? $node[\"Check Status\"].json.outcome : 'unknown' }}",
        ),
        _assignment("Production Summary", "qc_assessment", "string", "reported_unverified"),
        _assignment(
            "Production Summary",
            "upload_qc_status",
            "string",
            "={{ ['blocked','pass','unknown'].includes($node[\"Check Status\"].json.qc?.upload_qc_status) ? $node[\"Check Status\"].json.qc.upload_qc_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "quality_status",
            "string",
            "={{ ['pass','fail','unknown','not_run'].includes($node[\"Check Status\"].json.qc?.quality_status) ? $node[\"Check Status\"].json.qc.quality_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "quality_diagnostic_status",
            "string",
            "={{ ['pass','fail','unknown','not_run'].includes($node[\"Check Status\"].json.qc?.quality_diagnostic_status) ? $node[\"Check Status\"].json.qc.quality_diagnostic_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "mix_diagnostic_status",
            "string",
            "={{ ['pass','fail','unknown','not_run'].includes($node[\"Check Status\"].json.qc?.mix_diagnostic_status) ? $node[\"Check Status\"].json.qc.mix_diagnostic_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "final_text_check_status",
            "string",
            "={{ ['pass','fail','unknown','not_run'].includes($node[\"Check Status\"].json.qc?.final_text_check_status) ? $node[\"Check Status\"].json.qc.final_text_check_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "thumbnail_status",
            "string",
            "={{ ['reported_present','reported_absent','unknown'].includes($node[\"Check Status\"].json.thumbnail_status) ? $node[\"Check Status\"].json.thumbnail_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "requested_duration_seconds",
            "number",
            "={{ typeof $node[\"Check Status\"].json.requested_duration_seconds === 'number' && Number.isFinite($node[\"Check Status\"].json.requested_duration_seconds) && $node[\"Check Status\"].json.requested_duration_seconds > 0 && $node[\"Check Status\"].json.requested_duration_seconds <= 3600 ? $node[\"Check Status\"].json.requested_duration_seconds : null }}",
        ),
        _assignment(
            "Production Summary",
            "measured_duration_seconds",
            "number",
            "={{ typeof $node[\"Check Status\"].json.measured_duration_seconds === 'number' && Number.isFinite($node[\"Check Status\"].json.measured_duration_seconds) && $node[\"Check Status\"].json.measured_duration_seconds > 0 && $node[\"Check Status\"].json.measured_duration_seconds <= 3600 ? $node[\"Check Status\"].json.measured_duration_seconds : null }}",
        ),
        _assignment(
            "Production Summary",
            "render_seconds",
            "number",
            "={{ typeof $node[\"Check Status\"].json.timing?.render_seconds === 'number' && Number.isFinite($node[\"Check Status\"].json.timing.render_seconds) && $node[\"Check Status\"].json.timing.render_seconds >= 0 && $node[\"Check Status\"].json.timing.render_seconds <= 86400 ? $node[\"Check Status\"].json.timing.render_seconds : null }}",
        ),
        _assignment(
            "Production Summary",
            "total_elapsed_seconds",
            "number",
            "={{ typeof $node[\"Check Status\"].json.timing?.total_elapsed_seconds === 'number' && Number.isFinite($node[\"Check Status\"].json.timing.total_elapsed_seconds) && $node[\"Check Status\"].json.timing.total_elapsed_seconds >= 0 && $node[\"Check Status\"].json.timing.total_elapsed_seconds <= 86400 ? $node[\"Check Status\"].json.timing.total_elapsed_seconds : null }}",
        ),
        _assignment(
            "Production Summary",
            "duration_assessment",
            "string",
            "Reported timeline estimate only; not media-probed, billed or certified",
        ),
        _assignment("Production Summary", "seo_assessment", "string", "unassessed"),
        _assignment(
            "Production Summary",
            "title_present",
            "boolean",
            "={{ $node[\"Check Status\"].json.seo?.title_present === true }}",
        ),
        _assignment(
            "Production Summary",
            "thumbnail_text_present",
            "boolean",
            "={{ $node[\"Check Status\"].json.seo?.thumbnail_text_present === true }}",
        ),
        _assignment(
            "Production Summary",
            "pinned_comment_present",
            "boolean",
            "={{ $node[\"Check Status\"].json.seo?.pinned_comment_present === true }}",
        ),
        _assignment(
            "Production Summary",
            "download_path",
            "string",
            "={{ typeof $node[\"Check Status\"].json.job_id === 'string' && $node[\"Check Status\"].json.job_id.length === 12 && /^job_[0-9a-f]{8}$/.test($node[\"Check Status\"].json.job_id) && $node[\"Check Status\"].json.status === 'completed' && $node[\"Check Status\"].json.download?.header_auth_required === true && $node[\"Check Status\"].json.download?.path === '/videojob/download/' + $node[\"Check Status\"].json.job_id ? '/videojob/download/' + $node[\"Check Status\"].json.job_id : '' }}",
        ),
        _assignment(
            "Production Summary",
            "thumbnail_download_path",
            "string",
            "={{ typeof $node[\"Check Status\"].json.job_id === 'string' && $node[\"Check Status\"].json.job_id.length === 12 && /^job_[0-9a-f]{8}$/.test($node[\"Check Status\"].json.job_id) && $node[\"Check Status\"].json.status === 'completed' && $node[\"Check Status\"].json.artifacts?.header_auth_required === true && $node[\"Check Status\"].json.artifacts?.thumbnail_path === '/videojob/thumbnail/' + $node[\"Check Status\"].json.job_id ? $node[\"Check Status\"].json.artifacts.thumbnail_path : '' }}",
        ),
        _assignment(
            "Production Summary",
            "subtitles_download_path",
            "string",
            "={{ typeof $node[\"Check Status\"].json.job_id === 'string' && $node[\"Check Status\"].json.job_id.length === 12 && /^job_[0-9a-f]{8}$/.test($node[\"Check Status\"].json.job_id) && $node[\"Check Status\"].json.status === 'completed' && $node[\"Check Status\"].json.artifacts?.header_auth_required === true && $node[\"Check Status\"].json.artifacts?.subtitles_path === '/videojob/subtitles/' + $node[\"Check Status\"].json.job_id ? $node[\"Check Status\"].json.artifacts.subtitles_path : '' }}",
        ),
        _assignment("Production Summary", "upload_eligible", "boolean", False),
    ]

    failed_assignments = [
        _assignment("Job Failed", "job_id", "string", f"={{{{ {JOB_ID_JS} }}}}"),
        _assignment(
            "Job Failed",
            "render_status",
            "string",
            "={{ ['queued','processing','running'].includes($json.status) || $json.status === 'failed' ? $json.status : 'unknown' }}",
        ),
        _assignment(
            "Job Failed",
            "stage",
            "string",
            f"={{{{ {STAGES_JS}.includes($json.stage) ? $json.stage : 'unknown' }}}}",
        ),
        _assignment(
            "Job Failed",
            "outcome",
            "string",
            "={{ ['in_progress','completed','failed','expired'].includes($json.outcome) ? $json.outcome : 'unknown' }}",
        ),
        _assignment(
            "Job Failed",
            "error_message",
            "string",
            "={{ ['queued','processing','running'].includes($json.status) ? 'production_poll_limit_reached_or_unavailable' : 'production_job_not_completed' }}",
        ),
        _assignment("Job Failed", "upload_eligible", "boolean", False),
    ]

    bridge_headers = {"parameters": [{"name": "X-N8N-Bridge-Token", "value": "__N8N_BRIDGE_TOKEN__"}]}
    nodes = [
        {
            "parameters": {},
            "id": _uid("Manual Trigger"),
            "name": "Manual Trigger",
            "type": "n8n-nodes-base.manualTrigger",
            "typeVersion": 1,
            "position": [240, 300],
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": inputs_assignments}},
            "id": _uid("Production Inputs"),
            "name": "Production Inputs",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [520, 300],
            "notes": (
                "Hardened production workflow (inactive by default; upload_to_youtube defaults false, private-only, bounded 85m poll limit, no dead SEO overrides). "
                "Voice Gallery: https://clawsrv.tail6629b1.ts.net:50493/ | "
                "Popular voices: am_liam, am_michael, af_heart, bm_george, bf_emma | "
                "tts_speed: 0.75-1.35 (0=server default) | "
                "spine_template: how_it_works, walkthrough, comparison, release_explainer, incident_analysis. "
                "Run manually and unpinned."
            ),
            "notesInFlow": True,
        },
        {
            "parameters": {
                "method": "POST",
                "url": "http://10.0.2.2:50092/videojob/start",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": start_body,
                "options": _http_options(timeout=30000),
            },
            "id": _uid("Start Video Job"),
            "name": "Start Video Job",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [820, 300],
            "retryOnFail": False,
        },
        {
            "parameters": {"amount": 90, "unit": "seconds"},
            "id": _uid("Wait"),
            "name": "Wait",
            "type": "n8n-nodes-base.wait",
            "typeVersion": 1,
            "position": [1080, 300],
        },
        {
            "parameters": {
                "method": "GET",
                "url": '=http://10.0.2.2:50092/videojob/status/{{$node["Start Video Job"].json["job_id"]}}?view=preview',
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "options": _http_options(timeout=30000),
            },
            "id": _uid("Check Status"),
            "name": "Check Status",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [1340, 300],
            "retryOnFail": True,
            "maxTries": 2,
            "waitBetweenTries": 2000,
        },
        {
            "parameters": {
                "conditions": {
                    "string": [{"value1": "={{ $json.status }}", "value2": "completed"}],
                },
            },
            "id": _uid("Is Done?"),
            "name": "Is Done?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [1600, 300],
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [{
                        "value1": "={{ ['queued', 'processing', 'running'].includes($json.status) && Number.isFinite($node[\"Production Inputs\"].json.poll_started_at_ms) && Date.now() - $node[\"Production Inputs\"].json.poll_started_at_ms < 5100000 && $runIndex < 55 }}",
                        "value2": True,
                    }],
                },
            },
            "id": _uid("Should Continue?"),
            "name": "Should Continue?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [1880, 500],
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": failed_assignments}},
            "id": _uid("Job Failed"),
            "name": "Job Failed",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [2160, 500],
        },
        {
            "parameters": {
                "errorMessage": "Video Factory production job did not complete. Check job_id, stage, and outcome in Job Failed.",
            },
            "id": _uid("Stop Failed Production"),
            "name": "Stop Failed Production",
            "type": "n8n-nodes-base.stopAndError",
            "typeVersion": 1,
            "position": [2400, 500],
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [{
                        "value1": '={{ $node["Production Inputs"].json["download_mp4"] === true }}',
                        "value2": True,
                    }],
                },
            },
            "id": _uid("Should Download MP4?"),
            "name": "Should Download MP4?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [1740, 180],
        },
        {
            "parameters": {
                "url": '=http://10.0.2.2:50092/videojob/download/{{$node["Start Video Job"].json["job_id"]}}',
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "options": _http_options(timeout=600000, response_format="file"),
            },
            "id": _uid("Download MP4"),
            "name": "Download MP4",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [1880, 300],
            "retryOnFail": True,
            "maxTries": 3,
            "waitBetweenTries": 2000,
        },
        {
            "parameters": {
                "options": {"stripBinary": False},
                "assignments": {"assignments": summary_assignments},
                "includeOtherFields": True,
                "include": "selected",
                "includeFields": "",
            },
            "id": _uid("Production Summary"),
            "name": "Production Summary",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [2160, 300],
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [{
                        "value1": '={{ $node["Production Inputs"].json["upload_to_youtube"] === true }}',
                        "value2": True,
                    }],
                },
            },
            "id": _uid("Should Upload to YouTube?"),
            "name": "Should Upload to YouTube?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [2440, 300],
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
                "options": _http_options(timeout=900000),
            },
            "id": _uid("Upload to YouTube"),
            "name": "Upload to YouTube",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [2720, 220],
            "retryOnFail": False,
            "credentials": {
                "youTubeOAuth2Api": {
                    "id": "uM1kJq7q9N4HB3yG",
                    "name": "YouTube account",
                }
            },
        },
        {
            "parameters": {
                "options": {},
                "assignments": {
                    "assignments": [
                        _assignment("Upload Summary", "youtube_upload_attempted", "boolean", True),
                        _assignment("Upload Summary", "youtube_upload_result", "string", "reported_unverified"),
                        _assignment("Upload Summary", "job_id", "string", '={{ $node["Production Summary"].json.job_id }}'),
                        _assignment("Upload Summary", "youtube_privacy_status", "string", "private"),
                    ]
                },
            },
            "id": _uid("Upload Summary"),
            "name": "Upload Summary",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [3000, 220],
        },
    ]

    connections = {
        "Manual Trigger": {"main": [[{"node": "Production Inputs", "type": "main", "index": 0}]]},
        "Production Inputs": {"main": [[{"node": "Start Video Job", "type": "main", "index": 0}]]},
        "Start Video Job": {"main": [[{"node": "Wait", "type": "main", "index": 0}]]},
        "Wait": {"main": [[{"node": "Check Status", "type": "main", "index": 0}]]},
        "Check Status": {"main": [[{"node": "Is Done?", "type": "main", "index": 0}]]},
        "Is Done?": {
            "main": [
                [{"node": "Should Download MP4?", "type": "main", "index": 0}],
                [{"node": "Should Continue?", "type": "main", "index": 0}],
            ]
        },
        "Should Continue?": {
            "main": [
                [{"node": "Wait", "type": "main", "index": 0}],
                [{"node": "Job Failed", "type": "main", "index": 0}],
            ]
        },
        "Job Failed": {"main": [[{"node": "Stop Failed Production", "type": "main", "index": 0}]]},
        "Should Download MP4?": {
            "main": [
                [{"node": "Download MP4", "type": "main", "index": 0}],
                [{"node": "Production Summary", "type": "main", "index": 0}],
            ]
        },
        "Download MP4": {"main": [[{"node": "Production Summary", "type": "main", "index": 0}]]},
        "Production Summary": {"main": [[{"node": "Should Upload to YouTube?", "type": "main", "index": 0}]]},
        "Should Upload to YouTube?": {"main": [[{"node": "Upload to YouTube", "type": "main", "index": 0}], []]},
        "Upload to YouTube": {"main": [[{"node": "Upload Summary", "type": "main", "index": 0}]]},
    }

    return {
        "id": str(NAMESPACE),
        "name": "Video Factory - Production",
        "nodes": nodes,
        "pinData": {},
        "connections": connections,
        "active": False,
        "settings": {
            "executionTimeout": 5400,
            "saveExecutionProgress": True,
            "saveManualExecutions": True,
            "callerPolicy": "workflowsFromSameOwner",
        },
    }


if __name__ == "__main__":
    print(json.dumps(build_workflow(), indent=2, ensure_ascii=True))
