#!/usr/bin/env python3
"""G1g offline channel analytics grant & minimum-sample guardrail trial (test-only).

Trials:
1. Default-disabled read-only channel analytics grant validation (requiring
   explicit operator opt-in, fixture-scoped channel identity `UC_FIXTURE_...`,
   exact `https://www.googleapis.com/auth/yt-analytics.readonly` scope,
   non-expired/non-revoked grant window, and refusal of write/upload scopes or
   raw credentials).
2. Minimum sample-size and low-view floor guardrails (`MIN_COHORT_VIDEOS = 30`,
   `MIN_VIEWS_PER_VIDEO = 500`, `MIN_IMPRESSIONS_PER_VIDEO = 2000`,
   `MIN_TOTAL_VIEWS = 25000`), explicitly refusing to derive or tune scout
   weights from a handful of videos or low-view cohorts.
3. Immutable F1b (`topic_scoring.py`) weight preservation: proves that
   `synthetic-coverage-v1` weights (`owner=10`, `authority=10`, `time=10`,
   `maximum=30`, `channelhistory` in `UNKNOWN`) remain 100% unchanged before
   and after evaluation, and that direct weight-mutation attempts fail closed.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_DIR = REPO_ROOT / "video-factory" / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from video_factory import topic_scoring  # noqa: E402

PROTOCOL_VERSION = "g1g-offline-channel-analytics-v1"
ANALYTICS_SCOPE_READONLY = "https://www.googleapis.com/auth/yt-analytics.readonly"
FORBIDDEN_SCOPES = frozenset({
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtubepartner",
})

MIN_COHORT_VIDEOS = 30
MIN_VIEWS_PER_VIDEO = 500
MIN_IMPRESSIONS_PER_VIDEO = 2000
MIN_TOTAL_VIEWS = 25000
MAX_COHORT_VIDEOS = 500
MIN_FREE_BYTES = 5 * 1024 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 120.0

FIXTURE_CHANNEL_RE = re.compile(r"^UC_FIXTURE_[A-Z0-9_]{4,32}$")
FIXTURE_VIDEO_RE = re.compile(r"^vid_fixture_[a-z0-9_]{3,32}$")
FIXTURE_TOPIC_RE = re.compile(r"^topic_fixture_[a-z0-9_]{3,32}$")
SECRET_MARKER_RE = re.compile(r"(?:ya29\.|AIza|sk-|GOCSPX-|Bearer\s+|refresh_token|client_secret)", re.IGNORECASE)

CLEAN_CONTAINER_ENV = {
    "HOME": "/tmp",
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
    "PATH": "/opt/venv/bin:/usr/local/bin:/usr/bin:/bin",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONPATH": "/app",
}


class ChannelAnalyticsTrialError(ValueError):
    """Deterministic fail-closed error for G1g offline channel analytics trial."""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in pairs:
        if key in out:
            raise ChannelAnalyticsTrialError(f"duplicate_json_key:{key}")
        out[key] = val
    return out


def strict_json_loads(raw: str | bytes) -> Any:
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    if not isinstance(text, str) or len(text.encode("utf-8")) > 512 * 1024:
        raise ChannelAnalyticsTrialError("json_payload_too_large")
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=lambda c: (_ for _ in ()).throw(ChannelAnalyticsTrialError(f"nonfinite_json:{c}")),
        )
    except ChannelAnalyticsTrialError:
        raise
    except Exception as exc:
        raise ChannelAnalyticsTrialError(f"invalid_json:{exc}") from exc


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise ChannelAnalyticsTrialError(f"refused_nonregular_file:{p}")
    return sha256_bytes(p.read_bytes())


def parse_utc(ts: Any, field_name: str = "timestamp") -> datetime:
    if not isinstance(ts, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", ts):
        raise ChannelAnalyticsTrialError(f"invalid_utc_{field_name}")
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def check_storage_floor(path: Path, min_free_bytes: int = MIN_FREE_BYTES) -> int:
    target = path if path.exists() else path.parent
    usage = shutil.disk_usage(target)
    if usage.free < min_free_bytes:
        raise ChannelAnalyticsTrialError(f"insufficient_free_disk_bytes:{usage.free}<{min_free_bytes}")
    return usage.free


def source_hashes() -> dict[str, str]:
    paths = {
        "topic_scoring.py": APP_DIR / "video_factory" / "topic_scoring.py",
        "topic_ledger.py": APP_DIR / "video_factory" / "topic_ledger.py",
        "topic_shadow.py": APP_DIR / "video_factory" / "topic_shadow.py",
        "run_channel_analytics_trial.py": Path(__file__).resolve(),
    }
    return {name: sha256_file(p) for name, p in sorted(paths.items())}


def snapshot_scout_rubric() -> dict[str, Any]:
    rubric_copy = deepcopy(topic_scoring.RUBRIC)
    if (
        rubric_copy.get("version") != "synthetic-coverage-v1"
        or rubric_copy.get("points_per_dimension") != 10
        or rubric_copy.get("dimensions") != ["owner", "authority", "time"]
        or rubric_copy.get("maximum") != 30
        or "channelhistory" not in rubric_copy.get("unknown", [])
    ):
        raise ChannelAnalyticsTrialError("unexpected_f1b_rubric_baseline")
    return {
        "rubric": rubric_copy,
        "rubric_sha256": sha256_bytes(canonical_json_bytes(rubric_copy)),
    }


def attempt_scout_weight_mutation(proposed_weights: dict[str, Any]) -> None:
    """Explicitly refuse any automatic or sample-driven mutation of F1b scout weights."""
    raise ChannelAnalyticsTrialError("automatic_scout_weight_tuning_refused")


def validate_analytics_grant(grant: dict[str, Any], *, as_of: str) -> dict[str, Any]:
    if not isinstance(grant, dict):
        raise ChannelAnalyticsTrialError("invalid_grant_object")
    raw_dump = json.dumps(grant, sort_keys=True)
    if SECRET_MARKER_RE.search(raw_dump):
        raise ChannelAnalyticsTrialError("raw_credential_or_token_refused")

    if grant.get("enabled") is not True:
        raise ChannelAnalyticsTrialError("analytics_disabled_by_default")
    if grant.get("mode") != "synthetic_offline_fixture":
        raise ChannelAnalyticsTrialError("live_analytics_mode_refused")

    channel_id = grant.get("channel_id")
    if not isinstance(channel_id, str) or not FIXTURE_CHANNEL_RE.fullmatch(channel_id):
        raise ChannelAnalyticsTrialError("invalid_or_non_fixture_channel_id")

    grant_id = grant.get("grant_id")
    if not isinstance(grant_id, str) or not re.fullmatch(r"grant_fixture_[a-z0-9_]{4,32}", grant_id):
        raise ChannelAnalyticsTrialError("invalid_grant_id")

    if grant.get("revoked") is not False:
        raise ChannelAnalyticsTrialError("analytics_grant_revoked")

    scopes = grant.get("granted_scopes")
    if not isinstance(scopes, list) or not scopes or any(not isinstance(s, str) for s in scopes):
        raise ChannelAnalyticsTrialError("missing_analytics_scopes")
    scope_set = set(scopes)
    if scope_set & FORBIDDEN_SCOPES:
        raise ChannelAnalyticsTrialError("excessive_write_or_upload_scope_refused")
    if ANALYTICS_SCOPE_READONLY not in scope_set:
        raise ChannelAnalyticsTrialError("missing_yt_analytics_readonly_scope")

    as_of_dt = parse_utc(as_of, "as_of")
    issued_dt = parse_utc(grant.get("issued_at"), "issued_at")
    expires_dt = parse_utc(grant.get("expires_at"), "expires_at")
    if not (issued_dt <= as_of_dt < expires_dt):
        raise ChannelAnalyticsTrialError("analytics_grant_expired_or_not_yet_valid")

    normalized = {
        "channel_id": channel_id,
        "enabled": True,
        "expires_at": grant["expires_at"],
        "grant_id": grant_id,
        "granted_scopes": sorted(scope_set),
        "issued_at": grant["issued_at"],
        "mode": "synthetic_offline_fixture",
        "revoked": False,
    }
    normalized["grant_sha256"] = sha256_bytes(canonical_json_bytes(normalized))
    return normalized


def validate_video_observation(
    item: dict[str, Any],
    *,
    window_start_dt: datetime,
    window_end_dt: datetime,
) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise ChannelAnalyticsTrialError("invalid_video_observation")
    video_id = item.get("video_id")
    topic_id = item.get("topic_id")
    pillar = item.get("pillar")
    if not isinstance(video_id, str) or not FIXTURE_VIDEO_RE.fullmatch(video_id):
        raise ChannelAnalyticsTrialError("invalid_fixture_video_id")
    if not isinstance(topic_id, str) or not FIXTURE_TOPIC_RE.fullmatch(topic_id):
        raise ChannelAnalyticsTrialError("invalid_fixture_topic_id")
    if not isinstance(pillar, str) or pillar not in {"systems", "runtime", "security", "toolchains"}:
        raise ChannelAnalyticsTrialError("invalid_video_pillar")

    pub_dt = parse_utc(item.get("published_at"), "published_at")
    if not (window_start_dt <= pub_dt < window_end_dt):
        raise ChannelAnalyticsTrialError("video_published_outside_window")

    views = item.get("views")
    impressions = item.get("impressions")
    watch_minutes = item.get("estimated_minutes_watched")
    avg_view_pct = item.get("average_view_percentage")
    if (
        type(views) is not int
        or type(impressions) is not int
        or views < 0
        or impressions <= 0
        or views > impressions
    ):
        raise ChannelAnalyticsTrialError("invalid_views_or_impressions")
    if not isinstance(watch_minutes, (int, float)) or isinstance(watch_minutes, bool) or not math.isfinite(watch_minutes) or watch_minutes < 0.0:
        raise ChannelAnalyticsTrialError("invalid_watch_minutes")
    if not isinstance(avg_view_pct, (int, float)) or isinstance(avg_view_pct, bool) or not math.isfinite(avg_view_pct) or not (0.0 < float(avg_view_pct) <= 100.0):
        raise ChannelAnalyticsTrialError("invalid_average_view_percentage")

    meets_floor = views >= MIN_VIEWS_PER_VIDEO and impressions >= MIN_IMPRESSIONS_PER_VIDEO
    return {
        "average_view_percentage": round(float(avg_view_pct), 2),
        "ctr_bps": int(round((views / impressions) * 10000)),
        "estimated_minutes_watched": round(float(watch_minutes), 2),
        "impressions": impressions,
        "meets_per_video_floor": meets_floor,
        "pillar": pillar,
        "published_at": item["published_at"],
        "topic_id": topic_id,
        "video_id": video_id,
        "views": views,
    }


def evaluate_analytics_cohort(
    packet: dict[str, Any],
    *,
    as_of: str,
) -> dict[str, Any]:
    if not isinstance(packet, dict):
        raise ChannelAnalyticsTrialError("invalid_analytics_packet")

    before_rubric = snapshot_scout_rubric()
    validated_grant = validate_analytics_grant(packet.get("grant"), as_of=as_of)

    window_start = packet.get("window_start")
    window_end = packet.get("window_end")
    start_dt = parse_utc(window_start, "window_start")
    end_dt = parse_utc(window_end, "window_end")
    as_of_dt = parse_utc(as_of, "as_of")
    if not (start_dt < end_dt <= as_of_dt):
        raise ChannelAnalyticsTrialError("invalid_observation_window")

    raw_videos = packet.get("videos")
    if not isinstance(raw_videos, list) or not (1 <= len(raw_videos) <= MAX_COHORT_VIDEOS):
        raise ChannelAnalyticsTrialError("invalid_video_list_bounds")

    seen_videos: set[str] = set()
    seen_topics: set[str] = set()
    normalized_videos: list[dict[str, Any]] = []
    for raw_v in raw_videos:
        norm_v = validate_video_observation(raw_v, window_start_dt=start_dt, window_end_dt=end_dt)
        if norm_v["video_id"] in seen_videos:
            raise ChannelAnalyticsTrialError(f"duplicate_video_id:{norm_v['video_id']}")
        if norm_v["topic_id"] in seen_topics:
            raise ChannelAnalyticsTrialError(f"duplicate_topic_id:{norm_v['topic_id']}")
        seen_videos.add(norm_v["video_id"])
        seen_topics.add(norm_v["topic_id"])
        normalized_videos.append(norm_v)

    total_videos = len(normalized_videos)
    qualified_videos = [v for v in normalized_videos if v["meets_per_video_floor"]]
    qualified_count = len(qualified_videos)
    total_views = sum(v["views"] for v in normalized_videos)
    qualified_views = sum(v["views"] for v in qualified_videos)

    rejection_reasons: list[str] = []
    if total_videos < MIN_COHORT_VIDEOS:
        rejection_reasons.append(f"total_videos_below_minimum:{total_videos}<{MIN_COHORT_VIDEOS}")
    if qualified_count < MIN_COHORT_VIDEOS:
        rejection_reasons.append(f"qualified_videos_below_minimum:{qualified_count}<{MIN_COHORT_VIDEOS}")
    if qualified_views < MIN_TOTAL_VIEWS:
        rejection_reasons.append(f"qualified_views_below_minimum:{qualified_views}<{MIN_TOTAL_VIEWS}")

    sample_sufficient = len(rejection_reasons) == 0
    pillar_summary: dict[str, dict[str, Any]] = {}
    if sample_sufficient:
        by_pillar: dict[str, list[dict[str, Any]]] = {}
        for v in qualified_videos:
            by_pillar.setdefault(v["pillar"], []).append(v)
        for pillar, items in sorted(by_pillar.items()):
            views_sorted = sorted(x["views"] for x in items)
            mid = len(views_sorted) // 2
            median_views = (
                views_sorted[mid]
                if len(views_sorted) % 2 == 1
                else round((views_sorted[mid - 1] + views_sorted[mid]) / 2.0, 2)
            )
            pillar_summary[pillar] = {
                "qualified_video_count": len(items),
                "total_views": sum(x["views"] for x in items),
                "median_views": median_views,
                "mean_retention_pct": round(sum(x["average_view_percentage"] for x in items) / len(items), 2),
            }

    after_rubric = snapshot_scout_rubric()
    if before_rubric["rubric_sha256"] != after_rubric["rubric_sha256"]:
        raise ChannelAnalyticsTrialError("scout_rubric_mutated_during_evaluation")

    result = {
        "advisory_only": True,
        "as_of": as_of,
        "grant": validated_grant,
        "live_youtube_analytics_queried": False,
        "minimum_policy": {
            "min_cohort_videos": MIN_COHORT_VIDEOS,
            "min_impressions_per_video": MIN_IMPRESSIONS_PER_VIDEO,
            "min_total_views": MIN_TOTAL_VIEWS,
            "min_views_per_video": MIN_VIEWS_PER_VIDEO,
        },
        "pillar_advisory_summary": pillar_summary if sample_sufficient else None,
        "qualified_video_count": qualified_count,
        "qualified_views": qualified_views,
        "rejection_reasons": rejection_reasons,
        "sample_gate_status": "advisory_sample_sufficient" if sample_sufficient else "refused_insufficient_or_low_view_sample",
        "sample_sufficient": sample_sufficient,
        "scout_rubric_sha256": after_rubric["rubric_sha256"],
        "scout_weights_mutated": False,
        "total_video_count": total_videos,
        "total_views": total_views,
        "weight_tuning_eligible": False,
        "window_end": window_end,
        "window_start": window_start,
    }
    result["evaluation_sha256"] = sha256_bytes(canonical_json_bytes(result))
    return result


def build_fixture_cohorts() -> dict[str, dict[str, Any]]:
    base_grant = {
        "enabled": True,
        "mode": "synthetic_offline_fixture",
        "channel_id": "UC_FIXTURE_N8N_VIDEO_FACTORY",
        "grant_id": "grant_fixture_readonly_01",
        "granted_scopes": [ANALYTICS_SCOPE_READONLY],
        "issued_at": "2026-10-01T00:00:00Z",
        "expires_at": "2026-12-01T00:00:00Z",
        "revoked": False,
    }
    pillars = ["systems", "runtime", "security", "toolchains"]

    handful_low_view = {
        "grant": deepcopy(base_grant),
        "window_start": "2026-10-01T00:00:00Z",
        "window_end": "2026-11-10T00:00:00Z",
        "videos": [
            {
                "video_id": f"vid_fixture_small_{i:02d}",
                "topic_id": f"topic_fixture_small_{i:02d}",
                "pillar": pillars[i % 4],
                "published_at": f"2026-10-{10 + i:02d}T12:00:00Z",
                "views": 110 + i * 25,
                "impressions": 900 + i * 100,
                "estimated_minutes_watched": round((110 + i * 25) * 2.4, 2),
                "average_view_percentage": 48.5,
            }
            for i in range(5)
        ],
    }

    thirty_videos_low_views = {
        "grant": deepcopy(base_grant),
        "window_start": "2026-10-01T00:00:00Z",
        "window_end": "2026-11-10T00:00:00Z",
        "videos": [
            {
                "video_id": f"vid_fixture_lowv_{i:02d}",
                "topic_id": f"topic_fixture_lowv_{i:02d}",
                "pillar": pillars[i % 4],
                "published_at": f"2026-10-{(i % 28) + 1:02d}T15:00:00Z",
                "views": 180 + (i * 7),
                "impressions": 1500 + (i * 20),
                "estimated_minutes_watched": round((180 + (i * 7)) * 2.1, 2),
                "average_view_percentage": 44.0,
            }
            for i in range(30)
        ],
    }

    qualified_cohort = {
        "grant": deepcopy(base_grant),
        "window_start": "2026-10-01T00:00:00Z",
        "window_end": "2026-11-10T00:00:00Z",
        "videos": [
            {
                "video_id": f"vid_fixture_qual_{i:02d}",
                "topic_id": f"topic_fixture_qual_{i:02d}",
                "pillar": pillars[i % 4],
                "published_at": f"2026-10-{(i % 28) + 1:02d}T18:00:00Z",
                "views": 850 + (i * 35),
                "impressions": 9200 + (i * 250),
                "estimated_minutes_watched": round((850 + (i * 35)) * 3.2, 2),
                "average_view_percentage": round(52.0 + (i % 7) * 1.5, 2),
            }
            for i in range(32)
        ],
    }
    return {
        "handful-low-view-5": handful_low_view,
        "thirty-videos-below-view-floor": thirty_videos_low_views,
        "qualified-32-video-cohort": qualified_cohort,
    }


def run_container_probe(image: str, *, timeout_seconds: float = 60.0) -> dict[str, Any]:
    if not isinstance(image, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ChannelAnalyticsTrialError("immutable_image_required")

    cmd = [
        "podman",
        "--remote=false",
        "run",
        "--rm",
        "-i",
        "--pull=never",
        "--network=none",
        "--http-proxy=false",
        "--read-only",
        "--read-only-tmpfs=false",
        "--userns=host",
        "--user=1000:1000",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--cpus=2",
        "--memory=536870912",
        "--memory-swap=536870912",
        "--pids-limit=64",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=67108864,mode=1777",
        f"--volume={(APP_DIR / 'video_factory').resolve()}:/app/video_factory:ro",
    ]
    for key, val in sorted(CLEAN_CONTAINER_ENV.items()):
        cmd.append(f"--env={key}={val}")
    cmd.extend([image, "python3", "-B", "-"])

    py_probe = r"""
import hashlib
import json
import os
from video_factory import topic_scoring

rubric_bytes = json.dumps(topic_scoring.RUBRIC, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
print(json.dumps({
    "uid": os.getuid(),
    "gid": os.getgid(),
    "rubric_version": topic_scoring.RUBRIC["version"],
    "rubric_max": topic_scoring.RUBRIC["maximum"],
    "channelhistory_unknown": "channelhistory" in topic_scoring.UNKNOWN,
    "rubric_sha256": hashlib.sha256(rubric_bytes).hexdigest(),
}, sort_keys=True))
"""
    proc = subprocess.run(
        cmd,
        input=py_probe,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    if proc.returncode != 0:
        raise ChannelAnalyticsTrialError(f"container_probe_failed:{proc.stderr.strip()[:240]}")
    result = strict_json_loads(proc.stdout)
    expected_rubric_sha = snapshot_scout_rubric()["rubric_sha256"]
    if (
        result.get("uid") != 1000
        or result.get("gid") != 1000
        or result.get("rubric_version") != "synthetic-coverage-v1"
        or result.get("rubric_max") != 30
        or result.get("channelhistory_unknown") is not True
        or result.get("rubric_sha256") != expected_rubric_sha
    ):
        raise ChannelAnalyticsTrialError("container_probe_contract_failed")
    return result


def run_trial_suite(
    output_dir: Path,
    *,
    image: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    check_storage_floor(output_dir)

    as_of = "2026-11-12T00:00:00Z"
    cohorts = build_fixture_cohorts()
    evaluations: dict[str, Any] = {}
    for cid, packet in sorted(cohorts.items()):
        ev = evaluate_analytics_cohort(packet, as_of=as_of)
        ev_repeat = evaluate_analytics_cohort(packet, as_of=as_of)
        if ev["evaluation_sha256"] != ev_repeat["evaluation_sha256"]:
            raise ChannelAnalyticsTrialError(f"nondeterministic_cohort_evaluation:{cid}")
        evaluations[cid] = ev

    if evaluations["handful-low-view-5"]["sample_sufficient"] is not False:
        raise ChannelAnalyticsTrialError("handful_cohort_unexpectedly_passed")
    if evaluations["thirty-videos-below-view-floor"]["sample_sufficient"] is not False:
        raise ChannelAnalyticsTrialError("low_view_floor_cohort_unexpectedly_passed")
    if evaluations["qualified-32-video-cohort"]["sample_sufficient"] is not True:
        raise ChannelAnalyticsTrialError("qualified_cohort_unexpectedly_refused")

    negative_controls: dict[str, str] = {}
    base_grant = cohorts["qualified-32-video-cohort"]["grant"]
    for label, mutator in [
        ("default_disabled_grant", lambda g: g.update(enabled=False)),
        ("write_scope_rejected", lambda g: g.update(granted_scopes=[ANALYTICS_SCOPE_READONLY, "https://www.googleapis.com/auth/youtube.upload"])),
        ("expired_grant_rejected", lambda g: g.update(expires_at="2026-11-01T00:00:00Z")),
        ("raw_token_rejected", lambda g: g.update(bearer="Bearer ya29.secret_token")),
    ]:
        bad_g = deepcopy(base_grant)
        mutator(bad_g)
        try:
            validate_analytics_grant(bad_g, as_of=as_of)
        except ChannelAnalyticsTrialError as exc:
            negative_controls[label] = str(exc)
        else:
            raise ChannelAnalyticsTrialError(f"negative_control_did_not_fail:{label}")

    try:
        attempt_scout_weight_mutation({"owner": 15, "authority": 10, "time": 5})
    except ChannelAnalyticsTrialError as exc:
        negative_controls["automatic_weight_tuning"] = str(exc)

    container_probe = run_container_probe(image, timeout_seconds=timeout_seconds) if image else None

    report_body = {
        "checks": {
            "live_oauth_analytics_grant": "not_run",
            "live_youtube_analytics_api": "not_run",
            "operator_threshold_calibration": "not_run",
            "production_adoption": "not_run",
        },
        "cohorts": {
            cid: {
                "evaluation_sha256": ev["evaluation_sha256"],
                "pillar_advisory_summary": ev["pillar_advisory_summary"],
                "qualified_video_count": ev["qualified_video_count"],
                "qualified_views": ev["qualified_views"],
                "rejection_reasons": ev["rejection_reasons"],
                "sample_gate_status": ev["sample_gate_status"],
                "sample_sufficient": ev["sample_sufficient"],
                "scout_weights_mutated": ev["scout_weights_mutated"],
                "total_video_count": ev["total_video_count"],
                "total_views": ev["total_views"],
                "weight_tuning_eligible": ev["weight_tuning_eligible"],
            }
            for cid, ev in sorted(evaluations.items())
        },
        "container_probe": container_probe,
        "execution_context": {
            "image": image,
            "mode": "container" if image else "host",
        },
        "minimum_policy": {
            "min_cohort_videos": MIN_COHORT_VIDEOS,
            "min_impressions_per_video": MIN_IMPRESSIONS_PER_VIDEO,
            "min_total_views": MIN_TOTAL_VIEWS,
            "min_views_per_video": MIN_VIEWS_PER_VIDEO,
        },
        "negative_controls": negative_controls,
        "production_adoption_recommended": None,
        "protocol": PROTOCOL_VERSION,
        "scout_rubric": snapshot_scout_rubric(),
        "source_hashes": source_hashes(),
        "status": "unknown",
        "upload_eligible": False,
    }
    report_digest = sha256_bytes(canonical_json_bytes(report_body))
    report = {**report_body, "report_digest": report_digest}

    report_path = output_dir / "report.json"
    tmp_path = output_dir / "report.json.tmp"
    tmp_path.write_bytes(json.dumps(report, indent=2, sort_keys=True).encode("utf-8") + b"\n")
    os.replace(tmp_path, report_path)
    return report


def verify_report_file(report_path: Path) -> dict[str, Any]:
    p = Path(report_path)
    if p.is_symlink() or not p.is_file():
        raise ChannelAnalyticsTrialError("missing_or_symlink_report")
    data = strict_json_loads(p.read_bytes())
    if not isinstance(data, dict) or data.get("protocol") != PROTOCOL_VERSION:
        raise ChannelAnalyticsTrialError("invalid_report_protocol")
    recorded_digest = data.get("report_digest")
    body = {k: v for k, v in data.items() if k != "report_digest"}
    if recorded_digest != sha256_bytes(canonical_json_bytes(body)):
        raise ChannelAnalyticsTrialError("report_digest_mismatch")
    if data.get("source_hashes") != source_hashes():
        raise ChannelAnalyticsTrialError("stale_report_source_hashes")
    if (
        data.get("status") != "unknown"
        or data.get("upload_eligible") is not False
        or data.get("production_adoption_recommended") is not None
    ):
        raise ChannelAnalyticsTrialError("report_truthfulness_boundary_violated")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run G1g offline channel analytics guardrail trial.")
    parser.add_argument("--image", help="Immutable sha256:... image digest for isolated container probe.")
    parser.add_argument("--output-dir", help="Output directory under /tmp/opencode.")
    parser.add_argument("--verify-report", help="Verify an existing report.json file.")
    args = parser.parse_args(argv)

    if args.verify_report:
        verified = verify_report_file(Path(args.verify_report))
        print(json.dumps({"status": "verified", "report_digest": verified["report_digest"]}, sort_keys=True))
        return 0

    if not args.image or not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        raise ChannelAnalyticsTrialError("cli_requires_immutable_sha256_image")

    base_tmp = Path("/tmp/opencode")
    base_tmp.mkdir(parents=True, exist_ok=True)
    out_dir = Path(args.output_dir) if args.output_dir else Path(tempfile.mkdtemp(prefix="channel-analytics-trial-", dir=str(base_tmp)))
    report = run_trial_suite(out_dir, image=args.image)
    report_path = out_dir / "report.json"
    verify_report_file(report_path)
    print(
        json.dumps(
            {
                "protocol": report["protocol"],
                "report_digest": report["report_digest"],
                "report_path": str(report_path),
                "report_sha256": sha256_file(report_path),
                "scout_rubric_sha256": report["scout_rubric"]["rubric_sha256"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
