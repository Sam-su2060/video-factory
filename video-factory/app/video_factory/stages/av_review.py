"""Review render instructions, then compare decoded programme audio to the exact takes."""
import math
import re
import subprocess

from .beats import cable_demo_frames
from .demonstration import device_demo_frames
from .speech_cues import narration_cues
from .timeline import timeline_subtitles, validate_timeline, TimelineContractError


def review_picture(timeline, props):
    """Block contradictory clocks. A missing unambiguous label match is legitimate."""
    report = {"version": 1, "status": "pass", "errors": [], "sections": [], "audio": "pending"}
    errors = report["errors"]
    try:
        validate_timeline(timeline)
    except TimelineContractError as exc:
        report.update(status="fail", errors=[str(exc)])
        return report
    timing = props.get("render_timing") or {}
    entries = timeline["sections"]
    sections = props.get("sections", [])
    ranges = timing.get("sections", [])
    if (len(entries) != len(sections) or len(entries) != len(ranges)
            or any(timing.get(k) != timeline.get(k) for k in ("fps", "intro", "outro", "stinger", "total_duration_frames"))):
        errors.append("render_clock")
    for i, (entry, section, bounds) in enumerate(zip(entries, sections, ranges)):
        sid = entry["id"]
        cues = entry.get("narration_cues", [])
        findings = []
        if section.get("id") != sid or any(bounds.get(k) != entry[k] for k in (
                "id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")):
            findings.append("section_clock")
        if section.get("beats", []) != entry["beat_anchors"]:
            findings.append("beat_projection")
        if section.get("narration_cues", []) != cues or cues != narration_cues(
                section, entry["words"], sections[i - 1] if i else None):
            findings.append("action_target_or_timing")
        if section.get("cable_demo") != cable_demo_frames(section, entry["words"]):
            findings.append("cable_timing")
        if section.get("device_demo") and section["device_demo"] != device_demo_frames(section, entry["words"]):
            findings.append("demonstration_timing")
        if props.get("aspect_ratio") != "9:16" and any(
            beat.get("scene") in {"kinetic-stat", "quote-card"}
            and any(beat["start_frame"] <= frame < beat["end_frame"] for cue in cues
                    for frame in (cue["frame"], cue.get("action", {}).get("frame", cue["frame"])))
            for beat in entry["beat_anchors"]
        ):
            findings.append("cue_obscured")
        if " ".join(section.get("text", "").split()) != " ".join(entry["display_text"].split()):
            findings.append("script_changed")
        errors.extend(f"{sid}/{code}" for code in findings)
        report["sections"].append(dict(id=sid, timing=entry["timing_mode"], cues=len(cues),
                                       errors=findings, audio="pending"))
    if props.get("captions_enabled"):
        expected = timeline_subtitles(timeline)[1]["cues"]
        if props.get("caption_cues") != expected or not expected:
            errors.append("caption_text_or_timing")
    if errors:
        report["status"] = "fail"
    return report


# 50 ms mono windows. Compare envelopes, which survive AAC and gain adjustment.
_FILTER = ("aformat=sample_rates=8000:channel_layouts=mono,asetnsamples=n=400:p=0,"
           "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=RMS_level,"
           "ametadata=mode=print:key=lavfi.astats.Overall.RMS_level:file=-")


def _envelope(path, runner, timeout):
    try:
        proc = runner(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
                       "-map", "0:a:0", "-vn", "-af", _FILTER, "-f", "null", "-"], timeout)
        if proc.returncode or not isinstance(proc.stdout, str):
            return []
        values = [float(line.split("=", 1)[1]) for line in proc.stdout.splitlines()
                  if line.startswith("lavfi.astats.Overall.RMS_level=")]
        if any(math.isnan(v) or v > 12 for v in values):
            return []
        return [max(-55, v) for v in values]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def compare_envelopes(master, source, start):
    if len(source) < 10 or not master or max(source) < -45:
        return {"audio": "unmeasured"}

    def window(offset):
        return [master[i] if 0 <= i < len(master) else -55
                for i in range(start + offset, start + offset + len(source))]

    def center(values):
        mean = sum(values) / len(values)
        diff = [v - mean for v in values]
        scale = math.sqrt(sum(v*v for v in diff))
        return [v / scale for v in diff] if scale else [0] * len(values)

    if max(window(0)) < -45:
        return {"audio": "silent_window"}
    reference = center(source)
    scores = {offset: sum(a*b for a, b in zip(reference, center(window(offset)))) for offset in range(-12, 13)}
    best = max(scores, key=lambda d: (scores[d], -abs(d)))
    result = "pass"
    if scores[best] < .60:
        result = "weak_match"
    elif abs(best) >= 3 and scores[best] - scores[0] > .15:
        result = "possible_shift"
    return {"audio": result, "offset_ms": best * 50, "correlation": round(scores[best], 3)}


# Narration averages about 1.5 syllables a word. Sections of short words read more words a
# minute at the same speaking speed, so a section is judged by syllables, not words.
SYLLABLES_PER_WORD = 1.5


def _syllables(word):
    letters = re.sub(r"[^a-z]", "", word.casefold())
    if not letters:
        return 2 if re.search(r"\d", word) else 0
    count = len(re.findall(r"[aeiouy]+", letters))
    if letters.endswith("e") and not letters.endswith(("le", "ee")) and count > 1:
        count -= 1
    return max(1, count)


def narration_review(timeline, master, target_seconds=None):
    """Measure delivered takes, excluding visual padding from the speech rate."""
    counts = [(s["id"], len(s["spoken_text"].split()), s["audio_duration_seconds"])
              for s in timeline["sections"] if s.get("audio_duration_seconds", 0) > 0]
    seconds = sum(seconds for _, _, seconds in counts)
    wpm = round(60 * sum(n for _, n, _ in counts) / seconds, 1) if seconds else None
    rates = {sid: round(60 * n / duration, 1) for sid, n, duration in counts}
    syllables = {s["id"]: sum(map(_syllables, s["spoken_text"].split())) for s in timeline["sections"]}
    pace = {sid: round(60 * syllables[sid] / SYLLABLES_PER_WORD / duration, 1) for sid, _, duration in counts}
    fast = [sid for sid, rate in pace.items() if rate > 175]
    # Report silence only when we found audible material in the encoded master.
    tail = next((i / 20 for i, db in enumerate(reversed(master)) if db >= -36), None)
    duration = timeline.get("total_duration_seconds")
    off_target = bool(target_seconds and duration and abs(duration - target_seconds) > target_seconds * .1)
    return {"words_per_minute": wpm, "section_wpm": rates, "section_pace": pace, "fast_sections": fast,
            "target_seconds": target_seconds, "duration_seconds": duration, "outside_target": off_target,
            "trailing_silence_seconds": tail,
            "status": "review" if off_target or fast or tail is None or tail > 2 or wpm is None or not 145 <= wpm <= 165
                      else "within_target"}


def review_master(report, timeline, master_path, audio_dir, runner, *, synthetic=False):
    """Acoustic measurements are advisory. An uncertain match never certifies delivery."""
    master = [] if synthetic else _envelope(master_path, runner, 90)
    report["narration"] = narration_review(timeline, master, report.get("target_seconds"))
    for i, (result, entry) in enumerate(zip(report["sections"], timeline["sections"])):
        result.pop("offset_ms", None)
        result.pop("correlation", None)
        source = _envelope(audio_dir / f"section_{i}.mp3", runner, 15) if master else []
        start = round(entry["audio_start_frame"] * 20 / timeline["fps"])
        result.update(compare_envelopes(master, source, start))
    statuses = {s["audio"] for s in report["sections"]}
    report["audio"] = ("pass" if statuses == {"pass"} else
                       "unmeasured" if statuses == {"unmeasured"} else "warning")
    if not report["errors"]:
        probe = report.get("cue_review", {})
        complete = (probe.get("ssr_status", "pass") == "pass" and not probe.get("cues_unmeasured")
                    and not probe.get("blank_visuals"))
        delivery_ok = report["narration"]["status"] == "within_target"
        speech_ok = report.get("speech_check_status") not in ("review", "unmeasured")
        report["status"] = "pass" if report["audio"] == "pass" and complete and delivery_ok and speech_ok else "review"
    return report
