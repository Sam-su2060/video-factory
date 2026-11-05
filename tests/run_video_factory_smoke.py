#!/usr/bin/env python3
"""Opt-in real Remotion smoke: synthetic audio/brief, no LLM/TTS/upload calls.

Requires the existing local browser and dependencies; never downloads Chromium.
Fonts are bundled locally; no external render resources are required.
"""

import argparse
import json
import resource
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from test_video_style_server import load_server_module

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
FIXTURE = Path(__file__).parent / "fixtures" / "video_factory" / "baseline_script.json"
DEFAULT_BROWSER = REMOTION / "node_modules/.remotion/chrome-headless-shell/linux64/chrome-headless-shell-linux64/chrome-headless-shell"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", type=Path, default=DEFAULT_BROWSER)
    parser.add_argument("--output-dir", type=Path, help="Must be a new directory; defaults to a temporary directory under /tmp/opencode")
    args = parser.parse_args()
    if not args.browser.is_file():
        parser.error("Existing browser not found; supply --browser (no automatic download)")
    for executable in ("node", "npx", "ffmpeg", "ffprobe"):
        if not shutil.which(executable):
            parser.error(f"{executable} is required")
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=False)
        output_dir = args.output_dir.resolve()
    else:
        output_dir = Path(tempfile.mkdtemp(prefix="video-factory-smoke-", dir="/tmp/opencode"))
    public = output_dir / "public"
    public.mkdir()
    props = json.loads(FIXTURE.read_text())
    for index, section in enumerate(props["sections"]):
        name = f"section_{index}.wav"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={330 + index * 110}:sample_rate=48000",
            "-t", str(section["audio_duration_seconds"]), str(public / name),
        ], check=True, timeout=15)
        section["audio_path"] = name
    server = load_server_module()
    frames = server.build_composition_timing(props["sections"])["total_duration_frames"]
    props["total_duration_seconds"] = frames / server.FPS
    props["total_duration_frames"] = frames
    props_path = output_dir / "props.json"
    props_path.write_text(json.dumps(props))
    server.generate_subtitles(props["sections"], output_dir)
    output = output_dir / "output.mp4"
    cmd = server.build_render_command(output, props_path, f"0-{frames - 1}", draft=False)
    cmd.extend(["--browser-executable", str(args.browser.resolve()), "--public-dir", str(public)])
    started = time.monotonic()
    result = server.run_subprocess(cmd, 300, cwd=REMOTION)
    with (output_dir / "render.log").open("w") as log:
        log.write((result.stdout or "") + (result.stderr or ""))
    if result.returncode:
        raise RuntimeError(f"Remotion failed; see {output_dir / 'render.log'}")
    render_seconds = time.monotonic() - started
    media = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(output),
    ], text=True, timeout=30))
    video = next(s for s in media["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (2560, 1440), video
    assert int(video["nb_frames"]) == frames, video
    assert any(s["codec_type"] == "audio" for s in media["streams"]), media
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"], check=True, timeout=30)
    subprocess.run([
        "ffmpeg", "-v", "error", "-i", str(output), "-vf", "fps=1/3,scale=640:360,tile=3x3",
        "-frames:v", "1", str(output_dir / "contact-sheet.png"),
    ], check=True, timeout=30)
    loudness = subprocess.run([
        "ffmpeg", "-hide_banner", "-i", str(output), "-af", "loudnorm=I=-14:TP=-1:print_format=json",
        "-f", "null", "-",
    ], check=True, capture_output=True, text=True, timeout=30)
    # FFmpeg can append its final progress line after the JSON block.
    loudness_metrics, _ = json.JSONDecoder().raw_decode(loudness.stderr[loudness.stderr.rfind("{"):])
    report = {
        "fixture": "synthetic tones, not approved speech or a publishable episode",
        "render_seconds": round(render_seconds, 3),
        "max_child_rss_kib": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        "width": video["width"], "height": video["height"], "frames": frames,
        "video_duration_seconds": float(video["duration"]),
        "format_duration_seconds": float(media["format"]["duration"]),
        "input_lufs": loudness_metrics["input_i"], "input_true_peak_dbtp": loudness_metrics["input_tp"],
        "font_network_dependency": None,
    }
    (output_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"output_dir": str(output_dir), **report}, indent=2))


if __name__ == "__main__":
    main()
