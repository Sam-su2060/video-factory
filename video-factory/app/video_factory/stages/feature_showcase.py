"""Curated storyboard for an explicit, synthetic feature-coverage run."""
from __future__ import annotations

from typing import Any

from ..claims import CLAIM_SCHEMA_VERSION
from .terminal_capture import APPROVED_TERMINAL_FIXTURES

SHOWCASE_PRESET = "lease-showcase-v1"
_LEASE_FIXTURE_ID = "vf-lease-verify-v1"


def build_showcase_script() -> dict[str, Any]:
    """Return a fresh canonical script; no generation, capture, or provider calls."""
    # 48s of section content leaves about 12s for the canonical intro, outro,
    # and section padding. Actual runtime still depends on measured speech.
    sections = [
        {
            "id": "request",
            "section_title": "Follow a request",
            "text": (
                "In this synthetic service, a gateway queues work for later. "
                "A worker can publish only while it owns the lease."
            ),
            "duration_seconds": 7.0,
            "visual_hint": "concept",
            "visual_icon": "workflow",
            "motion_scene": "motion-request-flow",
            "key_points": ["Gateway", "Lease Check", "Worker", "Result Store"],
        },
        {
            "id": "shiki",
            "section_title": "Guard the write",
            "text": (
                "In this illustrative code, commit checks the lease token atomically. "
                "Release runs even if the write fails."
            ),
            "duration_seconds": 8.0,
            "visual_hint": "code",
            "visual_icon": "code",
            "code_language": "typescript",
            "code": (
                "async function publish(job: Job) {\n"
                "  const lease = await leases.claim(job.id);\n"
                "  if (!lease) return;\n"
                "  try {\n"
                "    await results.commit(job, lease.token);\n"
                "  } finally {\n"
                "    await leases.release(job.id, lease.token);\n"
                "  }\n"
                "}"
            ),
            "key_points": ["Check token on commit", "Release in finally"],
        },
        {
            "id": "elk",
            "section_title": "Trace the lease handoff",
            "text": (
                "In this synthetic route, the queue hands off work. "
                "The worker asks the lease store for ownership."
            ),
            "duration_seconds": 8.0,
            "visual_hint": "diagram",
            "visual_icon": "workflow",
            "diagram_mode": "animated_graph",
            "diagram_nodes": [
                {"id": "queue", "label": "Job Queue", "kind": "queue", "tone": "infra"},
                {"id": "worker", "label": "Worker", "kind": "service", "tone": "workload"},
                {"id": "lease", "label": "Lease Store", "kind": "database", "tone": "control"},
            ],
            "diagram_edges": [
                {"from": "queue", "to": "worker", "label": "Deliver"},
                {"from": "worker", "to": "lease", "label": "Claim"},
            ],
        },
        {
            "id": "terminal",
            "section_title": "Replay the lease checks",
            "text": (
                "This synthetic replay shows a successful atomic claim and refusal to reclaim a stale lease. "
                "No live command runs."
            ),
            "duration_seconds": 7.0,
            "visual_hint": "terminal",
            "visual_icon": "terminal",
            "approved_terminal_fixtures": [_LEASE_FIXTURE_ID],
            "command_list": [APPROVED_TERMINAL_FIXTURES[_LEASE_FIXTURE_ID]["command"]],
            "key_points": ["Approved fixture replay", "Not a live run"],
        },
        {
            "id": "scale",
            "section_title": "Split work across workers",
            "text": "Suppose requests pile up. Parallel workers can claim different jobs from the queue.",
            "duration_seconds": 6.0,
            "visual_hint": "concept",
            "visual_icon": "layers",
            "motion_scene": "motion-worker-scale",
            "key_points": ["Worker A", "Worker B", "Worker C"],
        },
        {
            "id": "recovery",
            "section_title": "Recover with a fresh lease",
            "text": "Suppose a worker fails. The standby waits for a fresh lease before resuming.",
            "duration_seconds": 6.0,
            "visual_hint": "concept",
            "visual_icon": "shield-check",
            "motion_scene": "motion-failure-recovery",
            "key_points": ["Primary Worker", "Lease Check", "Standby Worker", "Resume Work"],
        },
        {
            "id": "three",
            "section_title": "See the path in depth",
            "text": "Imagine the same path in depth: intake, lease check, execution, and a guarded write.",
            "duration_seconds": 6.0,
            "visual_hint": "concept",
            "visual_icon": "boxes",
            "motion_scene": "motion-three-architecture",
            "key_points": ["Gateway", "Lease Check", "Worker", "Result Store"],
        },
    ]
    for section in sections:
        section.update(content_kind="illustrative", claim_ids=[])
    return {
        "title": "One Request. Built to Recover.",
        "subtitle": "A synthetic service with leased workers",
        "claim_schema_version": CLAIM_SCHEMA_VERSION,
        "claim_catalog": [],
        "sections": sections,
    }
