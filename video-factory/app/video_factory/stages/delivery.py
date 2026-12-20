"""One answer to "can I use this video?", with the reasons and where to look.

This is advice for the person watching. It never grants or changes upload approval.
"""
from .local_alignment import _numbers
from .takes import MAX_WPM, MIN_WPM

MAX_REASONS = 12
LENGTH_TOLERANCE = 0.05


def _clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def delivery_review(*, timeline, av_review, alignment, verification, text_findings, claim_gaps, seo_review, claims_checked, media_ok,
                    pace_requested=False, probe_expected=False):
    """Return {"state": "ready"|"needs_review", "reasons": [{code, message, seconds}]}."""
    entries = timeline["sections"]
    fps = timeline["fps"]
    reasons = []

    def add(code, message, seconds=None):
        at = f" ({_clock(seconds)})" if seconds is not None else ""
        reasons.append({"code": code, "message": message + at, "seconds": None if seconds is None else round(seconds, 1)})

    def start(index):
        return entries[index]["audio_start_frame"] / fps

    def word_time(index, values):
        """The first spoken word holding one of the values, or the start of the section."""
        words = entries[index].get("words") or []
        for word in words:
            if set(_numbers(str(word.get("text") or ""))) & set(values):
                return float(word["timeline_start_seconds"])
        return start(index)

    if not media_ok:
        add("media", "The finished file could not be fully checked")

    # Facts
    if not claims_checked:
        add("facts_not_checked", "No verified sources were available to check the facts")
    for finding in text_findings:
        place = "title" if finding["path"] == "section_title" else "text"
        add("unsupported_text", f"Section {finding['section_index'] + 1} {place} says “{', '.join(finding['values'])}”, "
            "which the sources do not support", start(finding["section_index"]))
    if claim_gaps:
        values = {value for gap in claim_gaps for value in gap}
        values = sorted(v for v in values if not any(v != other and v in other for other in values))
        add("claim_source_gap", f"{len(claim_gaps)} source claim{'s' if len(claim_gaps) > 1 else ''} in the script "
            f"mention{'' if len(claim_gaps) > 1 else 's'} {', '.join(values[:4])}, but the quoted source text does not")
    anomalies = ((verification or {}).get("final_report") or {}).get("anomalies") or []
    open_errors = [a for a in anomalies if isinstance(a, dict) and a.get("severity") == "error"]
    ids = [entry["id"] for entry in entries]
    for anomaly in open_errors:
        if anomaly.get("code") == "unsupported_meaning" and anomaly.get("section_id") in ids:
            index = ids.index(anomaly["section_id"])
            add("unsupported_meaning", f"Section {index + 1} may say more than its source does", start(index))
    others = sorted({str(a.get("code")) for a in open_errors} - {"unsupported_meaning", "unsupported_text"})
    if others:
        add("plan_errors", "Script checks left unresolved: " + ", ".join(code.replace("_", " ") for code in others[:4]))
    if claims_checked:
        if ((verification or {}).get("meaning_review") or {}).get("status") != "reviewed":
            add("meaning_not_reviewed", "The script's meaning was not compared with its sources")
        if (seo_review or {}).get("status") not in ("reviewed", "not_needed"):
            add("metadata_not_reviewed", "The title and description were not compared with the sources")

    # Voice
    checks = (alignment or {}).get("sections") or []
    unheard = 0
    for index, entry in enumerate(entries):
        check = checks[index] if index < len(checks) else {}
        number = check.get("number_check") or {}
        if number.get("status") == "listen":
            values = number.get("first_take") or []
            add("listen_to_number", "Listen to the number " + ", ".join(values), word_time(index, values))
        elif _numbers(entry.get("spoken_text") or "") and (check.get("speech_check") or {}).get("status", "unmeasured") == "unmeasured":
            unheard += 1
    if unheard:
        add("numbers_not_checked", f"Spoken numbers were not checked in {unheard} section{'s' if unheard > 1 else ''}")
    for index, section in enumerate(av_review.get("sections") or []):
        if section.get("audio") not in ("pass", "pending"):
            add("audio_match", f"The voice in section {index + 1} may be missing, late or hard to hear", start(index))
    narration = av_review.get("narration") or {}
    pace = narration.get("words_per_minute")
    if pace is None or (not pace_requested and not MIN_WPM <= pace <= MAX_WPM):
        add("pace", f"The voice averages {pace:g} words/min, outside {MIN_WPM} to {MAX_WPM}" if pace else "The speaking pace could not be measured")
    for sid in [] if pace_requested else narration.get("fast_sections") or []:
        index = ids.index(sid)
        rate = (narration.get("section_pace") or narration["section_wpm"]).get(sid, narration["section_wpm"][sid])
        add("fast_section", f"Section {index + 1} is fast, about {rate:g} words/min", start(index))
    target, duration = narration.get("target_seconds"), narration.get("duration_seconds")
    if target and duration and abs(duration - target) > target * LENGTH_TOLERANCE:
        add("length", f"The video is {_clock(round(duration))} long, not {_clock(target)}")
    tail = narration.get("trailing_silence_seconds")
    if tail is not None and tail > 2:
        add("silent_ending", f"The video ends with {tail:g}s of silence")

    # Picture
    probe = av_review.get("cue_review") or {}
    if probe.get("ssr_status", "missing" if probe_expected else "pass") != "pass":
        add("picture_not_checked", "The scenes could not be fully checked")
    for blank in probe.get("blank_visuals") or []:
        seconds = (blank["end_frame"] - blank["start_frame"]) / fps
        add("blank_scene", f"The main visual is empty for {seconds:.1f}s", blank["start_frame"] / fps)

    return {"version": 1, "state": "needs_review" if reasons else "ready", "reason_count": len(reasons),
            "reasons": reasons[:MAX_REASONS]}
