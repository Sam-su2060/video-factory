#!/usr/bin/env python3
"""Validate the OpenCode memory setup described in the project plan."""

from __future__ import annotations

import argparse
import re
from collections.abc import Iterable
from pathlib import Path
from typing import cast


REQUIRED_FILES = ["AGENTS.md", "PROJECT_MEMORY.md", "HANDOFF.md"]
AGENTS_REQUIRED_REFERENCES = ["`PROJECT_MEMORY.md`", "`HANDOFF.md`"]
AGENTS_FORBIDDEN_MARKERS = ["SESSION_SUMMARY.md", "session.2026-03-15"]
PROJECT_MEMORY_HEADINGS = [
    "Project Purpose",
    "Live Access",
    "Important Files",
    "Workflow IDs",
    "Operational Caveats",
]
HANDOFF_HEADINGS = [
    "Current Focus",
    "Current Status",
    "Active Files",
    "Open Risks",
    "Next Actions",
    "Verification Shortcuts",
]
DEPRECATED_SUMMARIES = ["SESSION_SUMMARY.md", "session.2026-03-15"]
BANNED_PATTERNS = [
    re.compile(r"__N8N_BRIDGE_TOKEN__"),
    re.compile(r"N8N_BRIDGE_TOKEN"),
    re.compile(r"job_[a-f0-9]{8}"),
    re.compile(r"sk-[A-Za-z0-9]{8,}"),
    re.compile(r"token:\[(?!redacted\])[^\]]+\]"),
]


def _print_result(ok: bool, message: str) -> None:
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {message}")


def _heading_pattern(heading: str) -> re.Pattern[str]:
    return re.compile(rf"(?m)^##[ \t]+{re.escape(heading)}(?:[ \t]+#+)?[ \t]*$")


def _banned_pattern_targets(root: Path) -> list[Path]:
    targets = [root / name for name in REQUIRED_FILES]
    archive_dir = root / "memory" / "archive"
    if archive_dir.is_dir():
        targets.extend(sorted(path for path in archive_dir.glob("*.md") if path.is_file()))
    return targets


def check_required_files(root: Path) -> bool:
    missing: list[str] = [name for name in REQUIRED_FILES if not (root / name).is_file()]
    if missing:
        _print_result(False, f"Missing required files: {', '.join(missing)}")
        return False
    _print_result(True, f"All required files exist: {', '.join(REQUIRED_FILES)}")
    return True


def check_agents_contract(root: Path) -> bool:
    path = root / "AGENTS.md"
    if not path.is_file():
        _print_result(False, "AGENTS.md is missing")
        return False

    text = path.read_text(encoding="utf-8", errors="ignore")
    missing_refs = [ref for ref in AGENTS_REQUIRED_REFERENCES if ref not in text]
    forbidden_markers = [marker for marker in AGENTS_FORBIDDEN_MARKERS if marker in text]

    if missing_refs or forbidden_markers:
        details: list[str] = []
        if missing_refs:
            details.append(f"missing references: {', '.join(missing_refs)}")
        if forbidden_markers:
            details.append(f"historical markers present: {', '.join(forbidden_markers)}")
        _print_result(False, f"AGENTS.md contract check failed ({'; '.join(details)})")
        return False

    _print_result(True, "AGENTS.md references required memory files and avoids legacy summary markers")
    return True


def check_headings(root: Path, file_name: str, headings: Iterable[str]) -> bool:
    path = root / file_name
    if not path.is_file():
        _print_result(False, f"{file_name} is missing")
        return False
    text = path.read_text(encoding="utf-8", errors="ignore")
    missing: list[str] = []
    for heading in headings:
        pattern = _heading_pattern(heading)
        if not pattern.search(text):
            missing.append("## " + heading)
    if missing:
        _print_result(False, f"{file_name} is missing headings: {', '.join(missing)}")
        return False
    _print_result(True, f"{file_name} includes all required headings")
    return True


def check_archive(root: Path) -> bool:
    archive_dir = root / "memory" / "archive"
    if not archive_dir.is_dir():
        _print_result(False, "memory/archive/ does not exist")
        return False
    _print_result(True, "memory/archive/ exists")
    return True


def check_banned_patterns(root: Path) -> bool:
    failures: list[str] = []
    for path in _banned_pattern_targets(root):
        rel_path = path.relative_to(root)
        if not path.is_file():
            failures.append(f"{rel_path}: file missing")
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in BANNED_PATTERNS:
            if pattern.search(text):
                failures.append(f"{rel_path}: {pattern.pattern}")
    if failures:
        _print_result(False, f"Banned patterns found: {', '.join(failures)}")
        return False
    _print_result(True, "No banned patterns detected in required memory files or archive markdown")
    return True


def check_deprecated_summaries(root: Path) -> bool:
    present = [str(root / name) for name in DEPRECATED_SUMMARIES if (root / name).exists()]
    if present:
        _print_result(False, f"Deprecated root summaries still exist: {', '.join(present)}")
        return False
    _print_result(True, "Deprecated root session summaries are absent")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate OpenCode memory setup files and headings.")
    _ = parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Root directory that contains the memory files (default: current working directory)",
    )
    args = parser.parse_args()
    root_arg = cast(Path, args.root)
    root = root_arg.expanduser().resolve()

    print(f"Validating memory setup under {root}")
    results: list[bool] = []
    results.append(check_required_files(root))
    results.append(check_agents_contract(root))
    results.append(check_archive(root))
    results.append(check_headings(root, "PROJECT_MEMORY.md", PROJECT_MEMORY_HEADINGS))
    results.append(check_headings(root, "HANDOFF.md", HANDOFF_HEADINGS))
    results.append(check_banned_patterns(root))
    results.append(check_deprecated_summaries(root))

    all_passed = all(results)
    if all_passed:
        print("Validator complete: all checks passed.")
        return 0
    print("Validator failed: one or more checks did not pass.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
