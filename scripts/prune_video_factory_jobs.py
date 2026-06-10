#!/usr/bin/env python3
import argparse
import os
import sys
import time
from pathlib import Path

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


def prune_jobs(data_dir: Path, max_age_days: int = 14, dry_run: bool = True) -> dict:
    files_deleted = 0
    files_to_delete = 0
    jobs_pruned = 0
    dirs_to_check_cleanup = []

    for entry in sorted(data_dir.iterdir()):
        if not entry.is_dir():
            continue
        if not entry.name.startswith("job_"):
            continue

        age = _job_age_days(entry)
        if age <= max_age_days:
            continue

        jobs_pruned += 1
        for root, dirs, files in os.walk(entry):
            root_path = Path(root)
            for fname in files:
                fpath = root_path / fname
                if _is_prunable_file(fpath):
                    files_to_delete += 1
                    if not dry_run:
                        fpath.unlink()
                        files_deleted += 1
            if not dry_run:
                dirs_to_check_cleanup.append(root_path)

        if not dry_run:
            for d in sorted(dirs_to_check_cleanup, reverse=True):
                try:
                    if d != entry and d.exists() and not any(d.iterdir()):
                        d.rmdir()
                except OSError:
                    pass
            dirs_to_check_cleanup.clear()

    return {
        "files_to_delete": files_to_delete,
        "files_deleted": files_deleted,
        "jobs_pruned": jobs_pruned,
    }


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
    if dry_run:
        print(f"  files_to_delete={result['files_to_delete']}")
    else:
        print(f"  files_deleted={result['files_deleted']}")


if __name__ == "__main__":
    main()
