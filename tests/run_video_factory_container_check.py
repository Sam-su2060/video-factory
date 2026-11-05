#!/usr/bin/env python3
"""Opt-in image-only vs canonical mounted-source qualification, network disabled.

Uses temporary jobs/synthetic tones only; no credentials, host service/port, or
production image tag is accepted. Builds are a separate explicit operation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def inside(output):
    from video_factory import server
    output.mkdir(parents=True, exist_ok=True)
    public = output / "public"
    public.mkdir()
    props = json.loads((Path(__file__).parent / "fixtures/video_factory/baseline_script.json").read_text())
    for index, section in enumerate(props["sections"]):
        name = f"section_{index}.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={330 + index * 110}:sample_rate=48000",
                        "-t", str(section["audio_duration_seconds"]), str(public / name)], check=True, timeout=15)
        section["audio_path"] = name
    frames = server.build_composition_timing(props["sections"])["total_duration_frames"]
    props["total_duration_frames"] = frames
    props_path = output / "props.json"
    props_path.write_text(json.dumps(props))
    cmd = server.build_render_command(output / "output.mp4", props_path, f"0-{frames - 1}")
    cmd += ["--public-dir", str(public)]
    started = time.monotonic()
    result = server.run_subprocess(cmd, 300, cwd=server.REMOTION_DIR)
    render_seconds = round(time.monotonic() - started, 3)
    (output / "render.log").write_text((result.stdout or "") + (result.stderr or ""))
    if result.returncode:
        raise RuntimeError("Offline render failed; inspect temporary render.log")
    media = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(output / "output.mp4")], text=True))
    video = next(s for s in media["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"], int(video["nb_frames"])) == (2560, 1440, frames)
    assert any(s["codec_type"] == "audio" for s in media["streams"])
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(output / "output.mp4"), "-f", "null", "-"], check=True, timeout=30)
    decoded = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(output / "output.mp4"), "-map", "0:v", "-f", "framemd5", "-"], timeout=60)
    stills = {}
    for frame in (93, 120, 250, 350, 500):
        path = output / f"frame-{frame}.png"
        result = server.run_subprocess(["npx", "remotion", "still", "AgentSkillsVideo", str(path),
            f"--frame={frame}", "--scale=1.3333333333333333", "--gl=swiftshader", f"--props={props_path}",
            f"--public-dir={public}"], 60, cwd=server.REMOTION_DIR)
        if result.returncode:
            raise RuntimeError(f"Lossless frame {frame} failed")
        stills[str(frame)] = hashlib.sha256(path.read_bytes()).hexdigest()
    sources = {str(path.relative_to('/app')): hashlib.sha256(path.read_bytes()).hexdigest()
               for base in (Path('/app/video_factory'), Path('/app/remotion/src'))
               for path in base.rglob('*') if path.is_file() and '__pycache__' not in path.parts}
    report = {"width": video["width"], "height": video["height"], "frames": frames,
              "video_duration_seconds": float(video["duration"]), "decoded_video_sha256": hashlib.sha256(decoded).hexdigest(),
              "render_seconds": render_seconds, "lossless_stills": stills,
              "source_hash": hashlib.sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest(),
              "node": subprocess.check_output(["node", "--version"], text=True).strip(),
              "python": sys.version.split()[0], "network": "none", "browser": json.loads(Path("/app/remotion/browser.json").read_text())}
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", help="Immutable local sha256 image ID")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.inside:
        inside(Path("/qualification-output"))
        return
    if not args.image or not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        parser.error("Supply an immutable local sha256 image ID; mutable/latest tags are refused")
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=False)
        output = args.output_dir.resolve()
    else:
        output = Path(tempfile.mkdtemp(prefix="video-factory-container-", dir="/tmp/opencode"))
    reports = {}
    for mode in ("image", "mounted"):
        folder = output / mode
        folder.mkdir()
        cmd = ["podman", "run", "--rm", "--pull=never", "--network=none", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--memory=3g", "--cpus=2", "--pids-limit=512", "--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "PYTHONPATH=/app",
               "--volume", f"{ROOT / 'tests'}:/qualification:ro", "--volume", f"{folder}:/qualification-output:rw"]
        if mode == "mounted":
            cmd += ["--volume", f"{ROOT / 'video-factory/app/video_factory'}:/app/video_factory:ro",
                    "--volume", f"{ROOT / 'video-factory/remotion/src'}:/app/remotion/src:ro"]
        subprocess.run([*cmd, "--entrypoint", "python", args.image, "/qualification/run_video_factory_container_check.py", "--inside"], check=True, timeout=420)
        reports[mode] = json.loads((folder / "report.json").read_text())
    for key in ("width", "height", "frames", "video_duration_seconds", "source_hash", "lossless_stills", "browser"):
        if reports["image"][key] != reports["mounted"][key]:
            raise AssertionError(f"Image/mounted fixture mismatch: {key}")
    # Chromium/H.264 is not guaranteed bit-identical across separate render
    # sessions. Exact source + lossless stills remain mandatory; bound lossy
    # variation over every decoded frame, not just a favorable average.
    stats = output / "ssim-frames.log"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(output / "image/output.mp4"),
                    "-i", str(output / "mounted/output.mp4"), "-filter_complex_threads", "1",
                    "-lavfi", f"ssim=stats_file={stats}", "-an", "-f", "null", "-"], check=True, timeout=90)
    values = [float(re.search(r"All:([0-9.]+)", line).group(1)) for line in stats.read_text().splitlines()]
    minimum, mean = min(values), sum(values) / len(values)
    if len(values) != reports["image"]["frames"] or minimum < 0.995 or mean < 0.9999:
        raise AssertionError(f"Image/mounted lossy parity outside bounds: minimum={minimum}, mean={mean}")
    result = {"output_dir": str(output), "image_id": args.image, "reports": reports,
              "minimum_frame_ssim": minimum, "mean_frame_ssim": mean}
    (output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
