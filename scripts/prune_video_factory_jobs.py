#!/usr/bin/env python3
import argparse
from datetime import datetime
import sys
import time
from pathlib import Path

_source_root = Path(__file__).resolve().parents[1]
for _app in (_source_root / "video-factory/app", _source_root / "app"):
    if _app.is_dir():
        sys.path.insert(0, str(_app))
        break
from video_factory.state import StateError, atomic_write_json, job_lock, read_json, status_lock, utc_now

PRUNE_EXTENSIONS = {
    ".mp4", ".mp3", ".png", ".jpg", ".jpeg",
    ".log", ".mbtree", ".svg",
}

KEEP_FILES = {
    "status.json", "seo.json", "script.json",
    "request.json", "delivery.json", "props.json",
    "diagram_assets.json",
}

KEEP_PREFIXES = ("subtitles",)


def _is_prunable_file(path: Path) -> bool:
    name = path.name
    if name in KEEP_FILES:
        return False
    for prefix in KEEP_PREFIXES:
        if name.startswith(prefix):
            return False
    return path.suffix.lower() in PRUNE_EXTENSIONS


def _job_age_days(job_dir: Path) -> float:
    mtime = job_dir.stat().st_mtime
    return (time.time() - mtime) / 86400


def _prune_candidates(job, max_age_days, safety_seconds):
    if job.is_symlink() or not job.is_dir():
        return [], "unsafe_directory"
    status = read_json(job / "status.json")
    lifecycle = status.get("status")
    if status.get("pinned") or (job / ".keep").exists() or (job / ".keep").is_symlink():
        return [], "pinned"
    if not isinstance(lifecycle, str):
        return [], "unknown_status"
    if lifecycle in {"queued", "running", "processing"}:
        return [], "active"
    if lifecycle not in {"completed", "failed"}:
        return [], "unknown_status"
    delivery = read_json(job / "delivery.json")
    youtube = delivery.get("youtube", {})
    if not isinstance(youtube, dict):
        return [], "unknown_delivery"
    upload_state = youtube.get("status")
    if youtube.get("session_uri") or upload_state in ("initializing", "uploading", "resumable", "needs_reconciliation"):
        return [], "upload_pending"
    if upload_state not in (None, "disabled", "pending", "uploaded", "failed"):
        return [], "unknown_delivery"
    review_states = (youtube.get("review_state"), status.get("review_state"))
    if any(value not in (None, "awaiting_review", "approved", "scheduled", "rejected", "published") for value in review_states):
        return [], "unknown_review"
    if any(value in ("awaiting_review", "approved", "scheduled") for value in review_states):
        return [], "review_pending"
    # Studio's recommendation. Jobs from before it existed keep the rules above.
    if "delivery_review" in status:
        review = status["delivery_review"]
        state = review.get("state") if isinstance(review, dict) else None
        if state not in ("ready", "needs_review"):
            return [], "unknown_review"
        released = (job / ".review-released").is_file() and not (job / ".review-released").is_symlink()
        if state == "needs_review" and not released:
            return [], "review_pending"
    latest = (job / "status.json").stat().st_mtime
    if (job / "delivery.json").exists():
        latest = max(latest, (job / "delivery.json").stat().st_mtime)
    if status.get("updated_at"):
        try:
            latest = max(latest, datetime.fromisoformat(status["updated_at"]).timestamp())
        except (TypeError, ValueError):
            return [], "invalid_timestamp"
    if time.time() - latest < safety_seconds or _job_age_days(job) <= max_age_days:
        return [], "recent"
    paths = list(job.rglob("*"))
    if any(p.is_symlink() for p in paths):
        return [], "unsafe_symlink"
    return [p for p in paths if p.is_file() and _is_prunable_file(p)], None


def prune_jobs(data_dir: Path, max_age_days: int = 14, dry_run: bool = True, safety_seconds: int = 3600) -> dict:
    if max_age_days < 0 or safety_seconds < 0:
        raise ValueError("Retention age and safety window must be nonnegative")
    data_dir = Path(data_dir).resolve()
    result = {"files_to_delete": 0, "files_deleted": 0, "jobs_pruned": 0,
              "bytes_to_delete": 0, "bytes_deleted": 0, "skipped": [], "errors": []}
    for job in sorted(data_dir.iterdir()):
        if not job.name.startswith("job_"):
            continue
        try:
            # Dry-run never creates a lock or modifies state. Execute always
            # takes the same lease as worker/requeue/uploader and rechecks state.
            with job_lock(job, blocking=False, create=not dry_run):
                paths, reason = _prune_candidates(job, max_age_days, safety_seconds)
                if reason:
                    result["skipped"].append({"job_id": job.name, "reason": reason})
                    continue
                if not paths:
                    continue
                result["jobs_pruned"] += 1
                result["files_to_delete"] += len(paths)
                result["bytes_to_delete"] += sum(p.stat().st_size for p in paths)
                if dry_run:
                    continue
                # Mark before deleting: even a partial/crashed prune must never
                # advertise its stale master as a valid completed artifact.
                with status_lock(job):
                    status = read_json(job / "status.json")
                    status.update(artifacts_expired=True, artifacts_expired_at=utc_now(),
                                  expired_artifacts=[str(p.relative_to(job)) for p in paths], output_size_bytes=0)
                    for key in ("output_path", "selected_output_path", "compressed_output_path", "youtube_output_path", "thumbnail_path"):
                        status[key] = None
                    atomic_write_json(job / "status.json", status)
                for path in paths:
                    size = path.stat().st_size
                    path.unlink()
                    result["files_deleted"] += 1
                    result["bytes_deleted"] += size
                for directory in sorted((p for p in job.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
                    if not any(directory.iterdir()):
                        directory.rmdir()
        except BlockingIOError:
            result["skipped"].append({"job_id": job.name, "reason": "locked"})
        except (StateError, OSError):
            result["errors"].append({"job_id": job.name, "reason": "unsafe_or_unreadable_state"})
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Prune large artifacts from old video-factory jobs."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "video-factory" / "data",
        help="Path to the job data directory.",
    )
    parser.add_argument(
        "--max-age-days",
        type=int,
        default=14,
        help="Delete artifacts from jobs older than this many days (default: 14).",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        default=False,
        help="Actually delete files (default is dry-run).",
    )
    args = parser.parse_args()

    dry_run = not args.execute
    result = prune_jobs(args.data_dir, args.max_age_days, dry_run=dry_run)

    mode = "DRY RUN" if dry_run else "EXECUTED"
    print(f"[{mode}] data_dir={args.data_dir}  max_age_days={args.max_age_days}")
    print(f"  jobs_pruned={result['jobs_pruned']}")
    print(f"  bytes_to_delete={result['bytes_to_delete']}  bytes_deleted={result['bytes_deleted']}")
    print(f"  skipped_jobs={len(result['skipped'])}  errors={len(result['errors'])}")
    for item in result["skipped"]:
        print(f"  skipped: {item['job_id']} ({item['reason']})")
    for item in result["errors"]:
        print(f"  error: {item['job_id']} ({item['reason']})")
    if dry_run:
        print(f"  files_to_delete={result['files_to_delete']}")
    else:
        print(f"  files_deleted={result['files_deleted']}")
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
