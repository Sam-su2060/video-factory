#!/usr/bin/env python3
"""Stage/verify immutable source releases. Selection alone never restarts services.

Use deploy_video_factory_overrides.sh for guarded activation/rollback. Nothing
under the job data directory, credentials, node_modules or generated media ships.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ("app" if Path(__file__).resolve().parent.name == "helpers" else "video-factory/app")))
from video_factory.state import atomic_write_json, digest, file_lock, read_json


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def release_sources(repo):
    repo = Path(repo)
    sources = {}
    for path in (repo / "video-factory/app").rglob("*.py"):
        sources[str(path.relative_to(repo / "video-factory"))] = path
    for path in (repo / "video-factory/remotion/src").rglob("*"):
        relative = path.relative_to(repo / "video-factory/remotion/src")
        forbidden = (any(p.startswith(".env") or p in {"node_modules", "__pycache__", ".cache"} for p in relative.parts)
                     or path.suffix.lower() in {".mp4", ".mov", ".webm", ".mp3", ".wav", ".pyc"})
        if path.is_file() and not forbidden:
            sources[str(path.relative_to(repo / "video-factory"))] = path
    for name in ("package.json", "package-lock.json", "tsconfig.json", "remotion.config.ts", ".node-version"):
        sources[f"remotion/{name}"] = repo / "video-factory/remotion" / name
    sources["remotion/render-thumbnail.cjs"] = repo / "video-factory/remotion/render-thumbnail.cjs"
    sources["helpers/video_factory_release.py"] = repo / "scripts/video_factory_release.py"
    sources["remotion/scripts/precompute-shiki-tokens.mjs"] = repo / "video-factory/remotion/scripts/precompute-shiki-tokens.mjs"
    sources["remotion/scripts/precompute-elk-layout.mjs"] = repo / "video-factory/remotion/scripts/precompute-elk-layout.mjs"
    sources["remotion/scripts/verify-ssr-contract.mjs"] = repo / "video-factory/remotion/scripts/verify-ssr-contract.mjs"
    for name in ("requirements.in", "requirements.lock", "build/Dockerfile", "build/ensure-browser.cjs", "build/check-ffmpeg-security.py"):
        sources[name] = repo / "video-factory" / name
    for name in ("worker.cjs", "dom.cjs"):
        sources[f"capture/{name}"] = repo / "video-factory/capture" / name
    for name in ("videojob.py", "youtube-upload", "n8n_bridge.py", "kokoro_tts_service.py", "video_factory_studio.py", "check_preview_readiness.py", "assess_job_qc.py", "prune_video_factory_jobs.py", "drawio_diagram.py", "normalize_video_mix.py", "mix_video_assets.py", "prepare_video_attachments.py", "review_video_job.py", "prepare_review_digest.py", "preflight_video_delivery.py", "scout_topics.py", "select_topic.py"):
        sources[f"helpers/{name}"] = repo / "scripts" / name
    for name in ("index.html", "studio.css", "studio.js"):
        sources[f"helpers/studio_assets/{name}"] = repo / "scripts/studio_assets" / name
    for name in ("video-factory.service", "n8n-bridge.service", "kokoro-tts.service", "video-factory-studio.service", "video-factory-prune.service"):
        sources[f"systemd/{name}"] = repo / "systemd" / name
    for name in ("video-factory-start-render.json", "video-factory-run-and-preview.json", "video-factory-feature-preview.json", "video-factory-production.json", "video-factory-upload-approved.json", "video-factory-topic-scout.json", "video-factory-style-scout.json"):
        sources[f"workflows/{name}"] = repo / "workflows" / name
    if not sources or any(p.is_symlink() or any(parent.is_symlink() for parent in p.parents if parent != repo.parent)
                          for p in sources.values()):
        raise ValueError("Release inputs must be regular files, not symlinks")
    return sources


def verify_release(release):
    release = Path(release)
    if release.is_symlink():
        release = release.resolve()
    manifest = read_json(release / "manifest.json")
    files = manifest.get("files")
    if manifest.get("schema_version") != 1 or not isinstance(files, dict) or not files:
        raise ValueError("Invalid release manifest")
    actual = {str(p.relative_to(release)) for p in release.rglob("*") if p.is_file() and p != release / "manifest.json"}
    if actual != set(files):
        raise ValueError("Release file set differs from manifest")
    for relative, expected in files.items():
        path = release / relative
        if Path(relative).is_absolute() or ".." in Path(relative).parts or path.is_symlink() or any(p.is_symlink() for p in path.parents if p != release.parent):
            raise ValueError("Unsafe release path")
        if sha256(path) != expected:
            raise ValueError(f"Release hash mismatch: {relative}")
    if digest(files) != manifest.get("source_hash"):
        raise ValueError("Invalid release source hash")
    # The unit starts the image named in runtime.env; deploy checks the manifest's image.
    if "runtime.env" in files and (release / "runtime.env").read_text() != f"VIDEO_FACTORY_IMAGE={manifest.get('image')}\n":
        raise ValueError("Release runtime image differs from its manifest")
    dependencies = manifest.get("dependency_hashes")
    if dependencies is not None and (not isinstance(dependencies, dict)
                                     or any(files.get(name) != value for name, value in dependencies.items())):
        raise ValueError("Release dependency summary differs from its files")
    return manifest


def stage_release(repo, releases, image):
    if not re.fullmatch(r"(?:[A-Za-z0-9./:_-]+@)?sha256:[0-9a-f]{64}", image):
        raise ValueError("Use an immutable local image ID or repository@sha256 digest, never latest or a mutable tag")
    releases = Path(releases)
    releases.mkdir(parents=True, exist_ok=True)
    with file_lock(releases / ".stage.lock"):
        sources = release_sources(Path(repo).resolve())
        staging = Path(tempfile.mkdtemp(prefix=".stage-", dir=releases))
        try:
            for relative, source in sources.items():
                target = staging / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
            (staging / "runtime.env").write_text(f"VIDEO_FACTORY_IMAGE={image}\n")
            files = {str(p.relative_to(staging)): sha256(p) for p in staging.rglob("*") if p.is_file()}
            source_hash = digest(files)
            manifest = {"schema_version": 1, "source_hash": source_hash, "image": image, "files": files,
                        "dependency_hashes": {name: files[name] for name in ("requirements.lock", "remotion/package-lock.json")}}
            atomic_write_json(staging / "manifest.json", manifest)
            verify_release(staging)
            destination = releases / source_hash[:24]
            if destination.exists():
                verify_release(destination)
                return destination
            for path in staging.rglob("*"):
                if path.is_file():
                    path.chmod(0o555 if path.parent.name == "helpers" else 0o444)
            for path in sorted((p for p in staging.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
                path.chmod(0o555)
            staging.chmod(0o555)
            staging.rename(destination)
            return destination
        finally:
            if staging.exists():
                # Only our private staging directory; never remove an existing release.
                for path in staging.rglob("*"):
                    if path.is_dir():
                        path.chmod(0o755)
                staging.chmod(0o755)
                shutil.rmtree(staging)


def select_release(root, release):
    """Atomic source/image selection; caller must own drain and restart services."""
    root, release = Path(root).resolve(), Path(release).resolve()
    if release.parent != root / "releases":
        raise ValueError("Release must be a direct child of the managed releases directory")
    if release.name != verify_release(release)["source_hash"][:24]:
        raise ValueError("Release directory name differs from its source hash")
    with file_lock(root / ".selection.lock"):
        current = root / "current"
        for pointer in (current, root / "previous"):
            if pointer.exists() and not pointer.is_symlink():
                raise ValueError("Release pointers must be symlinks, not unrelated files/directories")
        old = current.resolve() if current.is_symlink() else None
        if old is not None:
            if old.parent != root / "releases":
                raise ValueError("Current release is outside managed storage")
            verify_release(old)
        if old == release:
            return old
        for name, target in (("previous", old), ("current", release)):
            if target is not None:
                temporary = root / f".{name}-{uuid.uuid4().hex}"
                temporary.symlink_to(target)
                os.replace(temporary, root / name)
        return old


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    stage = sub.add_parser("stage")
    stage.add_argument("--repo", type=Path, default=ROOT)
    stage.add_argument("--releases", type=Path, required=True)
    stage.add_argument("--image", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("release", type=Path)
    select = sub.add_parser("select", help="Selection only; use guarded deploy wrapper for activation")
    select.add_argument("--root", type=Path, required=True)
    select.add_argument("release", type=Path)
    args = parser.parse_args()
    if args.command == "stage":
        print(stage_release(args.repo, args.releases, args.image))
    elif args.command == "verify":
        print(json.dumps(verify_release(args.release), sort_keys=True))
    else:
        select_release(args.root, args.release)


if __name__ == "__main__":
    main()
