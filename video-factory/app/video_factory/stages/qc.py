"""Bounded offline visual diagnostics, not truth or production approval."""
from fractions import Fraction
import html
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import unicodedata

from ..providers.tts import SpeechContractError, file_artifact
from ..state import MAX_BOUNDED_JSON_DEPTH, atomic_write_json, digest, parse_bounded_json
from .timeline import TimelineContractError, validate_timeline

VERSION = "visual-diagnostics-v1"
PHONE_SIZE = (640, 360)
GRID = (2, 3)
GAP = 12
MAX_SAMPLES = 240
MAX_FRAMES = 30 * 660
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_JSON_DEPTH = MAX_BOUNDED_JSON_DEPTH
MAX_OUTPUT_BYTES = 192 * 1024 * 1024
TEXT_FIELDS = ("section_title", "key_points", "command_list", "table_headers", "table_rows",
               "comparison_items", "diagram_nodes", "diagram_edges", "logo_row")
TECHNICAL_CHECKS = ("input_binding", "sampling_coverage", "tool_versions", "encoded_frame_timing", "phone_frame_extraction", "contact_sheets")


class VisualQCError(ValueError):
    pass


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for key in ("label", "value", "detail", "name", "trademark_notice", "attribution"):
            yield from _strings(value.get(key))


def _text_load(section, beat):
    """Conservative static source estimate; not the actual rendered pixel layout."""
    values = [text for key in TEXT_FIELDS for text in _strings(section.get(key))]
    target = beat.get("focal_target") or {}
    if not isinstance(target, dict):
        raise VisualQCError("invalid_text_focus_window")
    source = target.get("source_field")
    if source in {"code", "config_snippet"}:
        lines = str(section.get(source) or "").split("\n")
        start = target.get("start_line", 1)
        end = target.get("end_line", start)
        if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(lines):
            raise VisualQCError("invalid_text_focus_window")
        # Include neighbors because the renderer shows a context window too.
        values.extend(lines[max(0, start - 3):max(end, start + 5)])
    else:
        values.extend(str(section.get(key) or "") for key in ("code", "config_snippet"))
    values.extend(str(target.get(key) or "") for key in ("quote_text", "stat_value", "headline"))
    lines = [line.expandtabs(4) for value in values for line in value.split("\n")]
    widths = [sum(2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1 for char in line) for line in lines]
    return {"max_line_columns": max(widths, default=0), "total_columns": sum(widths), "line_count": len(lines),
            "text_sha256": digest(values), "basis": "static_source_estimate_not_pixel_measurement"}


def _spread(values, count):
    if count <= 0:
        return []
    if count >= len(values):
        return values
    if count == 1:
        return [values[len(values) // 2]]
    return [values[i * (len(values) - 1) // (count - 1)] for i in range(count)]


def plan_visual_samples(timeline, composition, *, max_samples=MAX_SAMPLES):
    validate_timeline(timeline)
    total = timeline["total_duration_frames"]
    if (not 1 <= total <= MAX_FRAMES or type(max_samples) is not int or not 2 <= max_samples <= MAX_SAMPLES or
            not isinstance(composition, dict) or not isinstance(composition.get("sections"), list) or
            not 1 <= len(composition["sections"]) <= 64):
        raise VisualQCError("visual_sampling_bounds_exceeded")
    expected = {"version": timeline["timeline_version"], "fps": timeline["fps"], "total_duration_frames": total,
                **{key: timeline.get(key) for key in ("intro", "outro", "stinger")}, "sections": [
                    {key: entry[key] for key in ("id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")}
                    for entry in timeline["sections"]]}
    if composition.get("render_timing") != expected or len(composition["sections"]) != len(timeline["sections"]):
        raise VisualQCError("composition_timeline_mismatch")
    candidates, holds = {}, []

    def add(frame, kind, section_id=None, anchor_id=None):
        if 0 <= frame < total:
            reason = {"kind": kind, "section_id": section_id, "anchor_id": anchor_id}
            reasons = candidates.setdefault(frame, [])
            if reason not in reasons:
                reasons.append(reason)

    def interval(start, end, kind, section_id=None, anchor_id=None):
        if end <= start:
            return
        add(start - 1, kind + "_before", section_id, anchor_id)
        add(start, kind + "_start", section_id, anchor_id)
        add(end - 1, kind + "_last", section_id, anchor_id)
        add(end, kind + "_after", section_id, anchor_id)
        add(start + (end - start - 1) // 2, kind + "_midpoint", section_id, anchor_id)

    add(0, "video_start")
    add(total - 1, "video_last")
    for name in ("intro", "stinger", "outro"):
        entry = timeline.get(name)
        if entry:
            interval(entry["start_frame"], entry["end_frame"], "scene_" + name)
    beat_count, anchor_ids, section_ids = 0, set(), set()
    for section, entry in zip(composition["sections"], timeline["sections"]):
        if section.get("id") != entry["id"] or section.get("beats") != entry["beat_anchors"]:
            raise VisualQCError("composition_beat_mismatch")
        sid = entry["id"]
        if not isinstance(sid, str) or not sid or sid in section_ids:
            raise VisualQCError("invalid_visual_section_identity")
        section_ids.add(sid)
        interval(entry["start_frame"], entry["end_frame"], "scene", sid)
        section_holds = []
        for beat in entry["beat_anchors"]:
            beat_count += 1
            if beat_count > 1024:
                raise VisualQCError("visual_sampling_bounds_exceeded")
            start, end = beat["start_frame"], beat["end_frame"]
            aid = beat.get("anchor_id")
            if not isinstance(aid, str) or not aid or aid in anchor_ids or beat.get("section_id") != sid:
                raise VisualQCError("invalid_visual_anchor_identity")
            anchor_ids.add(aid)
            interval(start, end, "beat", sid, aid)
            section_holds.append({"section_id": sid, "anchor_id": aid, "duration_frames": end - start,
                                  "frame": start + (end - start - 1) // 2, "text_load": _text_load(section, beat)})
        longest = max(section_holds, key=lambda hold: hold["duration_frames"])
        worst = max(section_holds, key=lambda hold: (hold["text_load"]["max_line_columns"], hold["text_load"]["total_columns"]))
        for kind, hold in (("longest_hold", longest), ("worst_text_estimate", worst)):
            add(hold["frame"], kind, sid, hold["anchor_id"])
        holds.extend(section_holds)
    ordered = sorted(candidates)
    pinned = [frame for frame in ordered if any(r["kind"] in {"video_start", "video_last", "longest_hold", "worst_text_estimate"} or
              r["kind"].startswith("scene") for r in candidates[frame])]
    selected = set(_spread(pinned, max_samples))
    selected.update(_spread([frame for frame in ordered if frame not in selected], max_samples - len(selected)))
    samples = [{"frame": frame, "seconds": round(frame / timeline["fps"], 6), "reasons": candidates[frame]} for frame in ordered if frame in selected]
    return {"version": VERSION, "fps": timeline["fps"], "total_frames": total, "phone_size": list(PHONE_SIZE),
            "max_samples": max_samples, "candidate_count": len(ordered), "sample_count": len(samples),
            "coverage_status": "pass" if len(samples) == len(ordered) else "unknown", "samples": samples,
            "omitted_frames": [frame for frame in ordered if frame not in selected], "holds": holds,
            "limitations": ["Text load is a static estimate, not OCR or an exhaustive pixel/worst-frame search",
                            "Boundary/midpoint sampling cannot certify every frame or phone readability"]}


def _artifact(path):
    record = file_artifact(path)
    return {key: record[key] for key in ("sha256", "size_bytes")}


def _run(command, runner, timeout):
    result = runner(command, timeout)
    if result.returncode != 0:
        raise VisualQCError(command[0] + "_failed")
    return result.stdout or ""


def _frame_selection_expression(frames):
    """Keep the expression tree shallow enough for the pinned FFmpeg parser."""
    if (not 1 <= len(frames) <= MAX_SAMPLES or
            any(type(frame) is not int or not 0 <= frame < MAX_FRAMES for frame in frames) or
            list(frames) != sorted(set(frames))):
        raise VisualQCError("invalid_frame_selection")
    terms = [f"eq(n\\,{frame})" for frame in frames]
    # A flat 200-term sum fails in FFmpeg 5.1; pairing retains every exact index
    # while bounding expression depth to ceil(log2(MAX_SAMPLES)) + 1.
    while len(terms) > 1:
        terms = [f"({terms[i]}+{terms[i + 1]})" if i + 1 < len(terms) else terms[i]
                 for i in range(0, len(terms), 2)]
    return terms[0]


def _probe_frames(video, plan, runner, timeout):
    raw = _run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals", f"%+#{plan['total_frames'] + 1}",
                "-show_frames", "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,nb_frames:frame=best_effort_timestamp_time",
                "-of", "json", str(video)], runner, timeout)
    if len(raw) > 4 * 1024 * 1024:
        raise VisualQCError("frame_probe_output_limit")
    probe = json.loads(raw)
    streams, frames = probe.get("streams", []), probe.get("frames", [])
    if len(streams) != 1 or len(frames) != plan["total_frames"]:
        raise VisualQCError("encoded_frame_count_mismatch")
    stream = streams[0]
    if (Fraction(stream["avg_frame_rate"]) != plan["fps"] or Fraction(stream["r_frame_rate"]) != plan["fps"] or
            int(stream["nb_frames"]) != plan["total_frames"] or
            not 1 <= int(stream["width"]) <= 3840 or not 1 <= int(stream["height"]) <= 2160):
        raise VisualQCError("encoded_frame_metadata_mismatch")
    for index, frame in enumerate(frames):
        pts = float(frame["best_effort_timestamp_time"])
        if not math.isfinite(pts) or abs(pts - index / plan["fps"]) > .00001:
            raise VisualQCError("encoded_frame_timestamp_mismatch")
    return {"width": int(stream["width"]), "height": int(stream["height"]), "frames": len(frames), "fps": plan["fps"],
            "timestamp_policy": "every_decoded_video_frame_equals_index_over_fps", "timestamp_tolerance_seconds": .00001}


def _image(path, size):
    artifact = _artifact(path)
    with path.open("rb") as stream:
        header = stream.read(24)
    if (len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR" or
            struct.unpack(">II", header[16:24]) != size or artifact["size_bytes"] > size[0] * size[1] * 5 + 65536):
        raise VisualQCError("diagnostic_image_invalid")
    return {**artifact, "width": size[0], "height": size[1]}


def write_quality_report(job_dir, video_path, *, run_subprocess_fn, media_verification=None, probe_timeout=120, media_timeout=180, max_samples=MAX_SAMPLES, ocr_enabled=None):
    """Always write fresh advisory state, never borrow a stored quality pass.

    Run under the job lease. Expected diagnostic errors leave generation/download
    available but fail/leave unknown checks. No quality.json is an upload grader.
    Only our unique temporary work area is removed on failure, never old reviews.
    """
    root, video = Path(job_dir).resolve(), Path(video_path)
    checks, bindings, tools, artifacts = [], {}, {}, {}
    report = {"schema_version": 1, "checker_version": VERSION, "advisory_only": True, "upload_eligible": False,
              "status": "unknown", "diagnostic_status": "not_run", "bindings": bindings, "tools": tools,
              "checks": checks, "artifacts": artifacts, "sampling_plan": None}

    def check(code, status, **evidence):
        checks.append({"code": code, "status": status, "evidence": evidence})

    active = "input_binding"
    try:
        if video.is_symlink() or video.resolve().parent != root or video.suffix != ".mp4":
            raise VisualQCError("unsafe_diagnostic_video")
        bindings[video.name] = _artifact(video)
        data = {}
        for name in ("timeline.json", "props.json"):
            path = root / name
            bindings[name] = _artifact(path)
            if bindings[name]["size_bytes"] > MAX_JSON_BYTES:
                raise VisualQCError("diagnostic_json_size_limit")
            with path.open("rb") as stream:
                raw = stream.read(MAX_JSON_BYTES + 1)
            if len(raw) > MAX_JSON_BYTES:
                raise VisualQCError("diagnostic_json_size_limit")
            data[name] = parse_bounded_json(raw, max_depth=MAX_JSON_DEPTH, depth_error=lambda: VisualQCError("diagnostic_json_depth_limit"))
            if _artifact(path) != bindings[name]:
                raise VisualQCError("diagnostic_inputs_changed")
        plan = plan_visual_samples(data["timeline.json"], data["props.json"], max_samples=max_samples)
        report["sampling_plan"] = plan
        report["sampling_plan_sha256"] = digest(plan)
        check(active, "pass", binding_digest=digest(bindings))
        check("sampling_coverage", plan["coverage_status"], candidates=plan["candidate_count"], selected=plan["sample_count"], omitted=len(plan["omitted_frames"]))
        if media_verification is not None and media_verification.get("status") != "pass":
            check("encoded_frame_timing", "not_run", reason="source_media_verification_not_pass")
        else:
            for tool in ("ffmpeg", "ffprobe"):
                active = "tool_versions"
                tools[tool] = _run([tool, "-version"], run_subprocess_fn, 10).splitlines()[0][:300]
            check(active, "pass", **tools)
            active = "encoded_frame_timing"
            video_info = _probe_frames(video, plan, run_subprocess_fn, probe_timeout)
            check(active, "pass", **video_info)
            active = "phone_frame_extraction"
            quality_dir = root / "quality"
            if quality_dir.is_symlink():
                raise VisualQCError("unsafe_diagnostic_directory")
            quality_dir.mkdir(mode=0o700, exist_ok=True)
            if shutil.disk_usage(root).free < 512 * 1024 * 1024:
                raise VisualQCError("diagnostic_storage_floor")
            with tempfile.TemporaryDirectory(prefix="visual-", dir=quality_dir) as temp:
                work = Path(temp)
                # All filter values are validated integer frame indices/constants.
                # No titles, source text, paths or user strings enter a filter.
                expression = _frame_selection_expression([sample["frame"] for sample in plan["samples"]])
                _run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(video), "-map", "0:v:0", "-an", "-vf",
                      f"select={expression},scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1",
                      "-vsync", "0", "-map_metadata", "-1", "-threads", "1", "-frames:v", str(plan["sample_count"]), str(work / "sample-%04d.png")], run_subprocess_fn, media_timeout)
                images = sorted(work.glob("sample-*.png"))
                if [path.name for path in images] != [f"sample-{index:04d}.png" for index in range(1, plan["sample_count"] + 1)]:
                    raise VisualQCError("missing_sampled_frames")
                image_records = [_image(path, PHONE_SIZE) for path in images]
                # Decode every generated frame, not merely its PNG header.
                _run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(work / "sample-%04d.png"), "-f", "null", "-"], run_subprocess_fn, media_timeout)
                check(active, "pass", count=len(images), size=list(PHONE_SIZE), full_png_decode=True, resampling=False)
                active = "contact_sheets"
                page_count = (len(images) + 5) // 6
                _run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-framerate", "1", "-i", str(work / "sample-%04d.png"), "-vf",
                      "tile=2x3:padding=12:margin=12:color=0x111827", "-vsync", "0", "-map_metadata", "-1", "-threads", "1", "-frames:v", str(page_count),
                      str(work / "sheet-%03d.png")], run_subprocess_fn, media_timeout)
                sheets = sorted(work.glob("sheet-*.png"))
                if [path.name for path in sheets] != [f"sheet-{index:03d}.png" for index in range(1, page_count + 1)]:
                    raise VisualQCError("missing_contact_sheets")
                sheet_size = (PHONE_SIZE[0] * 2 + GAP * 3, PHONE_SIZE[1] * 3 + GAP * 4)
                sheet_records = [_image(path, sheet_size) for path in sheets]
                _run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(work / "sheet-%03d.png"), "-f", "null", "-"], run_subprocess_fn, media_timeout)
                if sum(record["size_bytes"] for record in image_records + sheet_records) > MAX_OUTPUT_BYTES:
                    raise VisualQCError("diagnostic_output_size_limit")
                for name, before in bindings.items():
                    if _artifact(root / name) != before:
                        raise VisualQCError("diagnostic_inputs_changed")
                prefix = str(work.relative_to(root))
                artifacts["samples"] = [{**sample, **record, "path": f"{prefix}/{image.name}", "page": index // 6 + 1,
                    "row": index % 6 // 2 + 1, "column": index % 2 + 1} for index, (sample, image, record) in enumerate(zip(plan["samples"], images, image_records))]
                artifacts["sheets"] = [{**record, "path": f"{prefix}/{sheet.name}", "page": index + 1,
                    "sample_count": min(6, len(images) - index * 6), "grid": list(GRID)} for index, (sheet, record) in enumerate(zip(sheets, sheet_records))]
                gallery = ["<!doctype html><meta charset='utf-8'><title>Offline visual diagnostics</title>",
                    "<h1>Advisory phone samples — not readability or production approval</h1>",
                    "<p>Each tile is 640×360. Open individual samples at native size; the index maps rows/columns to exact encoded frames. Optional OCR execution is recorded separately; human readability review has not run.</p>"]
                for index, sheet in enumerate(sheets):
                    gallery.append(f"<h2>Page {index + 1}</h2><img src='{sheet.name}' alt='Contact sheet page {index + 1}'><ol>")
                    for item in artifacts["samples"][index * 6:(index + 1) * 6]:
                        kinds = ", ".join(sorted({reason["kind"] for reason in item["reasons"]}))
                        gallery.append(f"<li>row {item['row']} / column {item['column']}: <a href='{Path(item['path']).name}'>frame {item['frame']} · {item['seconds']:.6f}s</a> · {html.escape(kinds)}</li>")
                    gallery.append("</ol>")
                index_path = work / "index.html"
                index_path.write_text("\n".join(gallery), encoding="utf-8")
                artifacts["index"] = {**_artifact(index_path), "path": f"{prefix}/index.html"}
                check(active, "pass", pages=page_count, full_png_decode=True, cell_index=True)
                # Preserve only our successful attempt; never overwrite a prior
                # review directory. The temporary area's cleanup sees no path.
                retained = work.with_name(work.name + "-complete")
                work.rename(retained)
                old_prefix = prefix
                for item in [*artifacts["samples"], *artifacts["sheets"], artifacts["index"]]:
                    item["path"] = str(retained.relative_to(root)) + item["path"][len(old_prefix):]
    except (VisualQCError, TimelineContractError, SpeechContractError, OSError, subprocess.SubprocessError,
            ValueError, KeyError, TypeError, AttributeError, IndexError, ZeroDivisionError, RecursionError) as exc:
        # Do not persist raw tool output, titles, paths or provider/source text.
        reason = str(exc) if isinstance(exc, VisualQCError) and re.fullmatch(r"[a-z0-9_]{1,80}", str(exc)) else "diagnostic_failed_or_inputs_invalid"
        check(active, "fail", reason=reason)
        artifacts.clear()
    seen = {item["code"] for item in checks}
    for code in TECHNICAL_CHECKS:
        if code not in seen:
            check(code, "not_run", reason="prerequisite_not_pass")
    for code, status, reason in (("phone_legibility", "unknown", "sample_generation_and_ocr_are_not_readability_verification"),
            ("operator_review", "not_run", "requires_explicit_human_review"),
            ("semantic_visual_review", "not_run", "no_calibrated_reviewer"),
            ("final_audio_mix", "not_run", "not_measured_by_visual_diagnostics")):
        check(code, status, reason=reason)
    technical = [item["status"] for item in checks if item["code"] in TECHNICAL_CHECKS]
    report["diagnostic_status"] = "fail" if "fail" in technical else "unknown" if "unknown" in technical else "not_run" if "not_run" in technical else "pass"
    report["status"] = "fail" if report["diagnostic_status"] == "fail" else "unknown"
    report["binding_digest"] = digest(bindings)
    from .ocr import write_ocr_diagnostics
    ocr = write_ocr_diagnostics(root, report, enabled=os.environ.get("VIDEO_FACTORY_LOCAL_OCR") == "1" if ocr_enabled is None else ocr_enabled)
    report["ocr_diagnostics"] = {"path": "ocr_diagnostics.json", **_artifact(root / "ocr_diagnostics.json"),
                                 "diagnostic_status": ocr["diagnostic_status"], "advisory_only": True}
    check("local_ocr", ocr["diagnostic_status"], reason=ocr["reason"], report_sha256=report["ocr_diagnostics"]["sha256"],
          readability_verified=False, calibration="not_run")
    if ocr["diagnostic_status"] == "fail":
        report["status"] = "fail"
    atomic_write_json(root / "quality.json", report)
    return report
