"""Build one trusted, silent insert. No script strings, URLs or job paths enter the HTML."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def clock(props):
    timing = props["render_timing"]
    matches = [(i, s) for i, s in enumerate(props["sections"]) if s.get("stat_contrast")]
    if len(matches) != 1 or timing["fps"] != 30:
        raise ValueError("requires a single 30 fps count example")
    i, section = matches[0]
    span = timing["sections"][i]
    stat = section["stat_contrast"]
    a, b = section["narration_cues"]
    if (span["id"] != section["id"] or (stat["before_value"], stat["after_value"]) != ("24", "1")
            or [a["index"], b["index"]] != [0, 1] or a["field"] != b["field"] or a["field"] != "focus_index"
            or b["action"]["kind"] != "reduce" or b["action"]["frame"] != b["frame"]):
        raise ValueError("requires a timed 24 to 1 reduction")
    start, stop = span["start_frame"], span["end_frame"]
    if (not all(type(t) is int for t in (start, stop, a["frame"], b["frame"]))
            or not 0 <= start <= a["frame"] <= b["frame"] - 12 <= stop - 30 or stop - start > 900):
        raise ValueError("invalid insert timing")
    return a["frame"] - start, b["frame"] - start, stop - start


def prepare(props, tools, destination, chrome):
    first, second, frames = clock(props)
    if not chrome.is_file() or not destination.is_dir():
        raise ValueError("missing local browser or public directory")
    output = destination / "pages-pilot.mp4"
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    html = Path(__file__).with_name("index.html").read_text()
    for name, at in [("FIRST", first), ("SECOND", second), ("DURATION", frames)]:
        html = html.replace(f"@{name}@", str(at / 30))
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        root = Path(scratch)
        project = root / "project"
        project.mkdir()
        (project / "index.html").write_text(html)
        shutil.copyfile(tools / "gsap/dist/gsap.min.js", project / "gsap.min.js")
        clip = root / "silent.mp4"
        env = dict(os.environ, HYPERFRAMES_NO_TELEMETRY="1", HYPERFRAMES_BROWSER_PATH=str(chrome))
        subprocess.run([tools / ".bin/hyperframes", "render", project, "--fps", "30", "--workers", "2",
                        "--output", clip, "--crf", "16", "--quiet", "--refuse-outside-files"],
                       cwd=root, env=env, check=True, timeout=180)
        probe = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", clip], timeout=10)
        video, = json.loads(probe)["streams"]
        if (video["width"], video["height"], video["r_frame_rate"], int(video["nb_frames"])) != (672, 448, "30/1", frames):
            raise ValueError("unexpected insert dimensions or clock")
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", clip, "-f", "null", "-"], check=True, timeout=30)
        os.link(clip, output)
    print(f"Verified {frames} frames. Local cues {first} and {second}.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for key in ("props", "tools", "public", "chrome"):
        cli.add_argument(key, type=lambda path: Path(path).resolve())
    args = cli.parse_args()
    prepare(json.loads(args.props.read_text()), args.tools, args.public, args.chrome)
