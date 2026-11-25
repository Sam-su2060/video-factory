"""Opt-in Remotion visual ranges with one uncut, canonical narration track."""
from __future__ import annotations

from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

from ..timing import FPS
from .beats import THREE_PILOT_SCENE
from .timeline import validate_timeline

MAX_PILOT_FRAMES = 12 * FPS


class RenderRange(NamedTuple):
    start: int
    end: int  # exclusive
    gl_mode: str

    @property
    def cli_frames(self) -> str:
        return f"{self.start}-{self.end - 1}"


def _beat_uses_pilot(beat, section) -> bool:
    scene = beat.get("scene")
    if scene is None:
        scene = beat.get("beat_type")
    target = beat.get("focal_target") or {}
    return bool(
        scene == THREE_PILOT_SCENE
        and (section.get("three_pilot_enabled") is True or target.get("three_pilot_enabled") is True)
    )


def plan_pilot_ranges(timeline, composition, *, enabled, gl_mode) -> tuple[RenderRange, ...]:
    """Return a complete, coalesced half-open plan, or no optional split."""
    if enabled is not True or gl_mode != "swiftshader":
        return ()
    try:
        sections = composition["sections"]
        if not 1 <= len(sections) <= 64 or len(sections) != len(timeline["sections"]):
            return ()
        validate_timeline(timeline)
        total = timeline["total_duration_frames"]
        if type(total) is not int or not 1 <= total <= 660 * FPS:
            return ()
        timing = {
            "version": timeline["timeline_version"], "fps": timeline["fps"],
            "total_duration_frames": total,
            **{key: timeline.get(key) for key in ("intro", "outro", "stinger")},
            "sections": [
                {key: row[key] for key in ("id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")}
                for row in timeline["sections"]
            ],
        }
        if composition.get("render_timing") != timing:
            return ()
        ids, spans = set(), []
        for section, row in zip(sections, timeline["sections"]):
            sid = section["id"]
            if (not isinstance(sid, str) or not sid or sid in ids or sid != row["id"]
                    or not section["text"].strip() or section["beats"] != row["beat_anchors"]):
                return ()
            ids.add(sid)
            cursor_b = row["start_frame"]
            for beat in section["beats"]:
                b_start, b_end = beat.get("start_frame"), beat.get("end_frame")
                if (type(b_start) is not int or type(b_end) is not int
                        or b_start != cursor_b or b_end <= b_start or b_end > row["end_frame"]):
                    return ()
                if _beat_uses_pilot(beat, section):
                    if spans and spans[-1][1] == b_start:
                        spans[-1] = (spans[-1][0], b_end)
                    else:
                        spans.append((b_start, b_end))
                cursor_b = b_end
            if cursor_b != row["end_frame"]:
                return ()
    except (AttributeError, KeyError, TypeError, ValueError):
        return ()
    if not spans:
        return ()
    if sum(end - start for start, end in spans) > MAX_PILOT_FRAMES:
        raise RuntimeError("3D pilot exceeds the bounded 12-second render budget")

    ranges = []

    def add(start, end, renderer):
        if start == end:
            return
        if ranges and ranges[-1].end == start and ranges[-1].gl_mode == renderer:
            start = ranges.pop().start
        ranges.append(RenderRange(start, end, renderer))

    cursor = 0
    for start, end in spans:
        add(cursor, start, gl_mode)
        add(start, end, "swangle")
        cursor = end
    add(cursor, total, gl_mode)
    return tuple(ranges)


def _track(probe, kind):
    stream, = (row for row in probe["streams"] if row["codec_type"] == kind)
    packets = [
        (row["pts"], row["dts"], row["duration"], row["data_hash"])
        for row in probe["packets"] if row["stream_index"] == stream["index"]
    ]
    return stream, packets


_VIDEO_COMPATIBILITY = (
    "codec_name", "width", "height", "pix_fmt", "color_range", "color_space",
    "color_transfer", "color_primaries", "extradata_hash", "time_base", "r_frame_rate",
)


def _video_track(probe, frames):
    stream, packets = _track(probe, "video")
    tick = 1 / (FPS * Fraction(stream["time_base"]))
    if (stream["codec_name"] != "h264" or stream["r_frame_rate"] != f"{FPS}/1"
            or tick.denominator != 1 or stream["start_pts"] != 0 or not stream["extradata_hash"]
            or stream["duration_ts"] != frames * tick or len(packets) != frames
            or sorted(pts for pts, _, _, _ in packets) != list(range(0, frames * int(tick), int(tick)))
            or any(dts != packets[0][1] + i * tick or duration != tick
                   for i, (_, dts, duration, _) in enumerate(packets))):
        raise RuntimeError("pilot render video frame timing mismatch")
    return tuple(stream.get(key) for key in _VIDEO_COMPATIBILITY), packets, int(tick)


def _audio_track(probe, frames):
    stream, packets = _track(probe, "audio")
    # Remotion's uncut ADTS mix has encoder priming and AAC block padding.
    # Preserve that stream verbatim, including the tail past the final video frame.
    if (stream["codec_name"] != "aac" or stream["time_base"] != "1/48000"
            or stream["start_pts"] != 0 or not stream["extradata_hash"] or not packets
            or any(pts != dts or pts != i * 1024 or duration != 1024
                   for i, (pts, dts, duration, _) in enumerate(packets))
            or stream["duration_ts"] != len(packets) * 1024
            or abs(stream["duration_ts"] - frames * (48000 // FPS)) > 3 * 1024):
        raise RuntimeError("pilot render canonical AAC timing mismatch")
    return stream["extradata_hash"], stream["channels"], stream["duration_ts"], packets


def render_pilot_ranges(
    output_mp4: Path, props_file: Path, timeline, composition, *, enabled, gl_mode,
    build_render_command, run_command, remotion_dir: Path, ffprobe_timeout: int,
    ffmpeg_timeout: int, draft: bool = False,
) -> bool:
    """Render and atomically publish a verified split; False leaves ordinary rendering to the caller."""
    ranges = plan_pilot_ranges(timeline, composition, enabled=enabled, gl_mode=gl_mode)
    if not ranges or not any(section.get("audio_path") for section in composition["sections"]):
        return False
    total = ranges[-1].end

    def checked(cmd, **kwargs):
        result = run_command(cmd, stage="render", **kwargs)
        if result.returncode or (kwargs.get("cwd") is None and (result.stderr or "").strip()):
            raise RuntimeError(f"pilot render {cmd[0]} failed (rc={result.returncode})")
        return result.stdout

    def probe(path):
        return json.loads(checked([
            "ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe", "-show_packets",
            "-show_data_hash", "sha256", "-show_entries",
            "stream=index,codec_type,start_pts,duration_ts,channels," + ",".join(_VIDEO_COMPATIBILITY)
            + ":packet=stream_index,pts,dts,duration,data_hash", "-of", "json", str(path),
        ], timeout=ffprobe_timeout))

    def ffmpeg(*args):
        return checked(["ffmpeg", "-nostdin", "-v", "error", "-xerror", *args], timeout=ffmpeg_timeout)

    output_mp4, props_file = output_mp4.absolute(), props_file.absolute()
    with TemporaryDirectory(prefix=".pilot-render-", dir=output_mp4.parent) as scratch:
        work = Path(scratch)
        aac = work / "narration.aac"
        # The pinned Remotion renderer uses the same full-range asset mixing
        # and AAC encoder for codec=aac and codec=h264, but skips screenshots.
        command = build_render_command(aac, props_file, timeline["render_frame_range"], draft=draft, gl_mode=gl_mode)
        command[command.index("--codec") + 1] = "aac"
        checked(command, cwd=remotion_dir)
        audio = work / "narration.m4a"
        ffmpeg("-i", str(aac), "-map", "0:a:0", "-c", "copy", str(audio))
        canonical_audio = _audio_track(probe(audio), total)

        concat = work / "segments.ffconcat"
        lines = ["ffconcat version 1.0"]
        expected_video = []
        video_format = None
        for index, span in enumerate(ranges):
            part = work / f"part-{index}.mp4"
            command = build_render_command(part, props_file, span.cli_frames, draft=draft, gl_mode=span.gl_mode)
            checked([*command, "--muted"], cwd=remotion_dir)
            media = probe(part)
            if len(media["streams"]) != 1:
                raise RuntimeError("pilot render range is not video-only")
            observed, packets, tick = _video_track(media, span.end - span.start)
            if video_format is not None and video_format != observed:
                raise RuntimeError("pilot render range video formats differ")
            video_format = observed
            offset = span.start * tick
            expected_video.extend((pts + offset, dts + offset, duration, digest)
                                  for pts, dts, duration, digest in packets)
            # Quantize absolute endpoints, not individual durations: the concat
            # demuxer sums integer microseconds before rescaling to video ticks.
            micros = span.end * 1_000_000 // FPS - span.start * 1_000_000 // FPS
            lines.extend((f"file {part.name}", f"duration {micros // 1_000_000}.{micros % 1_000_000:06d}"))
        concat.write_text("\n".join(lines) + "\n", encoding="ascii")
        candidate = work / "assembled.mp4"
        ffmpeg("-f", "concat", "-auto_convert", "0", "-i", str(concat), "-i", str(audio),
               "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart",
               "-video_track_timescale", str(Fraction(video_format[-2]).denominator), str(candidate))
        final = probe(candidate)
        if (len(final["streams"]) != 2
                or _video_track(final, total)[:2] != (video_format, expected_video)
                or _audio_track(final, total) != canonical_audio):
            raise RuntimeError("pilot render mux changed video packets, narration, or timing")
        progress = ffmpeg("-i", str(candidate), "-map", "0:v:0", "-map", "0:a:0",
                          "-fps_mode", "passthrough", "-progress", "pipe:1", "-f", "null", "-")
        fields = dict(line.split("=", 1) for line in progress.splitlines() if "=" in line)
        if fields.get("progress") != "end" or int(fields.get("frame", 0)) != total:
            raise RuntimeError("pilot render full decode frame count mismatch")
        candidate.replace(output_mp4)
    return True
