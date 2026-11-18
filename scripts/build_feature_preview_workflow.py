#!/usr/bin/env python3
"""Render the inactive showcase export: python3 scripts/build_feature_preview_workflow.py > workflows/video-factory-feature-preview.json."""

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "workflows" / "video-factory-run-and-preview.json"
NAMESPACE = uuid5(NAMESPACE_URL, "video-factory/feature-preview/lease-showcase-v1")
LOCAL_NODES = {
    "Manual Trigger", "Video Inputs", "Start Video Job", "Wait", "Check Status",
    "Is Done?", "Should Continue?", "Should Download MP4?", "Download MP4",
    "Preview Summary", "Job Failed", "Stop Failed Preview",
}
ACTIVE_STATUSES_JS = "['queued', 'processing', 'running'].includes($json.status)"
POLL_DEADLINE_MS = 3_300_000
MAX_POLLS = 36
BRIEF = [
    "1. Follow a request: ingress motion_scene motion-request-flow. Trace gateway intake and queueing to a lease-owning worker publishing a result.",
    "2. Guard the write: show Shiki TypeScript using code and code_language typescript. Claim a lease, commit under its fencing token, and release in finally.",
    "3. Trace the lease handoff: native ELK graph, diagram_mode animated_graph, with Job Queue → Worker → Lease Store in diagram_nodes and diagram_edges.",
    "4. Replay the lease checks: terminal approved_terminal_fixtures: [\"vf-lease-verify-v1\"]. Show only the approved fixture, not live shell output.",
    "5. Split work across workers: motion_scene motion-worker-scale. Parallel workers claim different jobs from the same queue.",
    "6. Recover with a fresh lease: failover motion_scene motion-failure-recovery. A standby waits for a fresh lease rather than reusing the old worker's token.",
    "7. See the path in depth: motion_scene motion-three-architecture, an eligible 3D architecture pilot with a 2D fallback. Show intake, lease check, execution and guarded write.",
    "Keep every shot explicitly illustrative. Request caption cues and a short, high-contrast thumbnail for One Request. Built to Recover. No metrics or real incident claims.",
]
START_BODY = """={{ JSON.stringify($execution?.id && $workflow?.id ? {
    topic: $json.topic, duration_minutes: 0, target_duration_seconds: 60,
    audience: $json.audience, key_points: $json.key_points, tone: $json.tone,
    visual_test_preset: 'lease-showcase-v1', captions_enabled: true, three_pilot_enabled: true,
    draft: false, background_music: false, render_drawio_diagrams: false, delivery_targets: [],
    n8n_execution_id: String($execution.id), n8n_workflow_id: $workflow.id
  } : {}) }}"""


def build_workflow():
    canonical = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    by_name = {node["name"]: node for node in canonical["nodes"]}
    nodes = {name: node for name, node in by_name.items() if name in LOCAL_NODES}
    if nodes.keys() != LOCAL_NODES:
        raise ValueError("Canonical preview nodes changed; review the showcase workflow")

    def assignments(name):
        return nodes[name]["parameters"]["assignments"]["assignments"]

    defaults = {
        "topic": "Synthetic Lease Queue: Retry Without Duplicate Work",
        "audience": "Platform engineers and SREs",
        "key_points": BRIEF,
        "tone": "Practical, concise, hypothesis clearly labeled; focus on stale-worker fencing",
        "download_mp4": True,
    }
    assignments("Video Inputs")[:] = [
        {**field, "value": defaults[field["name"]]}
        for field in assignments("Video Inputs")
        if field["name"] in defaults
    ] + [{"name": "preview_started_at_ms", "type": "number", "value": "={{ Date.now() }}"}]
    nodes["Video Inputs"]["notes"] = (
        "Fixed 60-second synthetic storyboard (lease-showcase-v1). The brief documents the preset; "
        "use the main Run And Preview workflow for custom topics. Use only with the matching preset-aware release. "
        "Run manually and unpinned. Live TTS can cost. No external delivery. 3D and visual coverage are not guaranteed."
    )
    nodes["Video Inputs"]["notesInFlow"] = True
    nodes["Start Video Job"]["parameters"]["jsonBody"] = START_BODY

    for name in ("Start Video Job", "Check Status", "Download MP4"):
        options = nodes[name]["parameters"]["options"]
        options["redirect"]["redirect"] = {"followRedirects": False}
    nodes["Download MP4"]["parameters"]["options"]["timeout"] = 300_000

    # Cap both the wait loop and its wall time; leave time for the binary download.
    started_at = '$node["Video Inputs"].json.preview_started_at_ms'
    pending = (
        f"{ACTIVE_STATUSES_JS} && Number.isFinite({started_at})"
        f" && Date.now() - {started_at} < {POLL_DEADLINE_MS} && $runIndex < {MAX_POLLS - 1}"
    )
    nodes["Should Continue?"]["parameters"] = {
        "conditions": {"boolean": [{"value1": "={{ " + pending + " }}", "value2": True}]}
    }
    for field in assignments("Job Failed"):
        if field["name"] == "render_status":
            field["value"] = "={{ " + ACTIVE_STATUSES_JS + " || $json.status === 'failed' ? $json.status : 'unknown' }}"
        if field["name"] == "error_message":
            field["value"] = (
                "={{ " + ACTIVE_STATUSES_JS
                + " ? 'preview_poll_limit_reached_or_unavailable' : 'preview_job_not_completed' }}"
            )

    assignments("Preview Summary").extend([
        {"name": "requested_visual_test_preset", "type": "string", "value": "lease-showcase-v1"},
        {"name": "showcase_inputs_status", "type": "string", "value": "={{ ['prepared','incomplete'].includes($node['Check Status'].json.showcase_inputs_status) ? $node['Check Status'].json.showcase_inputs_status : 'unknown' }}"},
        {"name": "visual_coverage_assessment", "type": "string",
         "value": "Not assessed by preview status. Check the job's showcase_coverage.json for prepared inputs and review playback for actual visuals and 3D fallback."},
    ])

    # Remap every retained ID so importing this export cannot collide with the
    # main template. Clone only known local nodes and their internal edges.
    for name, node in nodes.items():
        node["id"] = str(uuid5(NAMESPACE, name))
        for field in node["parameters"].get("assignments", {}).get("assignments", []):
            field["id"] = str(uuid5(NAMESPACE, f"{name}/{field['name']}"))
    connections = {}
    for name, outputs in canonical["connections"].items():
        if name in nodes:
            main = [[edge for edge in branch if edge["node"] in nodes] for branch in outputs["main"]]
            if any(main):
                connections[name] = {"main": main}

    return {
        "id": str(NAMESPACE),
        "name": "Video Factory - Fixed Lease Showcase Preview",
        "nodes": list(nodes.values()),
        "pinData": {},
        "connections": connections,
        "active": False,
        "settings": {**canonical["settings"], "executionTimeout": 3600},
    }


if __name__ == "__main__":
    print(json.dumps(build_workflow(), indent=2, ensure_ascii=True))
