"""Opt-in offline projection; privacy screening is not clearance or transmission."""
import json
import os
from pathlib import Path
import re
import uuid

from ..state import digest
from . import attachments as a
from . import review as r

VERSION = "offline-review-digest-v1"
POLICY = {"max_attempts": 128, "json_bytes": 16384, "deadline_seconds": 60,
          "title_characters": 100, "thumbnail_characters": 96, "comment_characters": 400,
          "text": "ascii_whole_value_withholding_v2", "transmission": "none"}
PRESENCE = {"sources": "research.json", "visual_qc": "quality.json", "upload_qc": "upload_qc.json",
            "audio_qc": "audio_qc.json", "media_qc": "media_qc.json", "semantic_qc": "semantic_review.json"}
SHA = r"[0-9a-f]{64}"
ATTEMPT = r"digest-[0-9a-f]{32}"
UNSAFE = re.compile(
    r"(?:password|passwd|secret|credential|authorization|bearer|cookie|session|oauth|token)|"
    r"\b(?:api[- ]?key|access[- ]?key|private[- ]?key|refresh|base64|encoded|rot13|hex|dot|localhost)\b|"
    r"\b(?:sk|ghp|github-pat|AKIA)[- ]|"
    r"[a-z0-9-]\s*\.\s*[a-z0-9-]|\.\.|\b[A-Za-z0-9'-]{24,}\b|"
    r"\b[0-9a-f]{8,}\b",
    re.IGNORECASE)
# Deliberately includes ordinary numbers/long words: ID shape is not semantic proof.
IDENTIFIER = re.compile(r"[0-9]|[A-Za-z0-9_-]{11,}")


class DigestError(ValueError):
    pass


def _fixed():
    return {"status": "unknown", "upload_eligible": False, "text_privacy_review": "not_run",
            "transmission_authorized": False, "checks": {key: "not_run" for key in a.UNRUN}}


def _screen(value, limit):
    if value is None or value == "":
        return {"availability": "missing", "text": None}
    if (not isinstance(value, str) or not 0 < len(value) <= limit or value != value.strip() or
            not re.fullmatch(r"[A-Za-z0-9 .,!?'()\-]+", value) or UNSAFE.search(value) or IDENTIFIER.search(value)):
        return {"availability": "withheld", "text": None}
    return {"availability": "available", "text": value}


def _expected(value):
    if not isinstance(value, str) or not re.fullmatch(SHA, value):
        raise DigestError("digest_expected_revision_required")


def _sources(deadline):
    package = Path(__file__).absolute().parents[1]
    base = package.parent.parent
    cli = next((p for p in (base / "helpers/prepare_review_digest.py", base.parent / "scripts/prepare_review_digest.py")
                if p.is_file()), None)
    if cli is None:
        raise DigestError("digest_cli_source_missing")
    return {"review_digest.py": a._read(Path(__file__), 1024**2, deadline)[0],
            "prepare_review_digest.py": a._read(cli, 1024**2, deadline)[0]}


def _bound_json(root, name, binding, deadline):
    actual, value = a._json(root / name, deadline)
    if actual != {k: binding[k] for k in ("sha256", "size_bytes")}:
        raise DigestError("digest_inputs_changed")
    return value


def _context(root, expected_revision, source, deadline):
    snapshot, _, pointer = r._current(root, source, deadline)
    if pointer["revision"] != expected_revision:
        raise DigestError("digest_stale_expected_revision")
    binding, current = a._json(root / "review.json", deadline)
    if current != pointer:
        raise DigestError("digest_review_changed")
    receipt = _bound_json(root, "attachments.json", snapshot["inputs"]["attachments"], deadline)
    files = receipt["bindings"]["files"]
    seo = _bound_json(root, "seo.json", files["seo.json"], deadline)
    props = _bound_json(root, receipt["props_name"], files[receipt["props_name"]], deadline)
    script_binding = snapshot["inputs"]["artifacts"]["script.json"]
    script = _bound_json(root, "script.json", script_binding, deadline) if script_binding["present"] else {}
    titles = []
    for value in (seo.get("youtube_title"), script.get("title")):
        screened = _screen(value, POLICY["title_characters"])
        if screened not in titles:
            titles.append(screened)
    disclosure = snapshot["inputs"]["disclosure"]
    projection = {"titles": titles, "thumbnail_text": _screen(seo.get("thumbnail_text"), POLICY["thumbnail_characters"]),
        "pinned_comment": _screen(seo.get("pinned_comment"), POLICY["comment_characters"]),
        "thumbnail": {"title": _screen(props.get("title"), 48), "subtitle": _screen(props.get("subtitle"), 64)},
        "disclosure": {k: disclosure[k] for k in ("decision", "realism")},
        "intent": {"state": pointer["state"], "authentication": "self_declared"},
        "evidence_presence": {key: "present_unassessed" if snapshot["inputs"]["artifacts"][name]["present"] else "missing_unassessed"
                              for key, name in PRESENCE.items()},
        "captions": {k: receipt["srt"][k] for k in ("cue_count", "end_ms", "timing", "reading_speed_exceeded", "timing_review")},
        **_fixed()}
    inputs = {"revision": expected_revision, "review_pointer": binding, "review_pointer_digest": pointer["record_digest"],
              "digest_version": VERSION, "policy_sha256": digest(POLICY), "sources": _sources(deadline)}
    _validate_projection(projection)
    return inputs, projection


def _validate_projection(value):
    fields = {"titles", "thumbnail_text", "pinned_comment", "thumbnail", "disclosure", "intent", "evidence_presence", "captions"} | set(_fixed())
    if not isinstance(value, dict) or set(value) != fields or any(value[k] != v for k, v in _fixed().items()):
        raise DigestError("digest_projection_schema")
    if value["upload_eligible"] is not False or value["transmission_authorized"] is not False:
        raise DigestError("digest_clearance_forbidden")
    titles, thumbnail = value["titles"], value["thumbnail"]
    if (not isinstance(titles, list) or not 1 <= len(titles) <= 2 or
            not isinstance(thumbnail, dict) or set(thumbnail) != {"title", "subtitle"}):
        raise DigestError("digest_text_schema")
    for item, limit in ([(v, 100) for v in titles] + [(value["thumbnail_text"], 96), (value["pinned_comment"], 400),
                                                    (thumbnail["title"], 48), (thumbnail["subtitle"], 64)]):
        if not isinstance(item, dict) or set(item) != {"availability", "text"}:
            raise DigestError("digest_text_schema")
        if item["availability"] == "available":
            if _screen(item["text"], limit) != item or item["text"] is None:
                raise DigestError("digest_unsafe_text")
        elif item["availability"] not in {"missing", "withheld"} or item["text"] is not None:
            raise DigestError("digest_availability_schema")
    if len(titles) == 2 and titles[0] == titles[1]:
        raise DigestError("digest_duplicate_title")
    if (value["disclosure"] not in [{"decision": d, "realism": v} for d in r.DISCLOSURES for v in r.REALISMS] or
            value["intent"] not in [{"state": s, "authentication": "self_declared"} for s in ("awaiting_review", "approved", "rejected")]):
        raise DigestError("digest_declaration_schema")
    presence = value["evidence_presence"]
    if (not isinstance(presence, dict) or set(presence) != set(PRESENCE) or
            any(v not in ("present_unassessed", "missing_unassessed") for v in presence.values())):
        raise DigestError("digest_presence_schema")
    captions = value["captions"]
    if (not isinstance(captions, dict) or set(captions) != {"cue_count", "end_ms", "timing", "reading_speed_exceeded", "timing_review"} or
            type(captions["cue_count"]) is not int or not 1 <= captions["cue_count"] <= 4096 or
            type(captions["end_ms"]) is not int or not 0 < captions["end_ms"] <= 660000 or
            captions["timing"] not in ("estimated", "word_aligned", "mixed") or
            type(captions["reading_speed_exceeded"]) is not bool or captions["timing_review"] != "not_run"):
        raise DigestError("digest_caption_schema")


def _json(path, deadline):
    r._private(path)
    if path.stat().st_size > POLICY["json_bytes"]:
        raise DigestError("digest_record_limit")
    binding, value = a._json(path, deadline)
    if binding["size_bytes"] > POLICY["json_bytes"]:
        raise DigestError("digest_record_limit")
    return value


def _create(path, value, deadline):
    a._deadline(deadline)
    if len(json.dumps(value, ensure_ascii=True, allow_nan=False).encode()) > POLICY["json_bytes"]:
        raise DigestError("digest_record_limit")
    r._create(path, value, deadline)


def _pointer(record):
    return {"schema_version": 1, "attempt": record["attempt"], "record_digest": record["record_digest"]}


def _history(root, deadline):
    parent, latest = a._safe(root / "review_digests"), a._safe(root / "review_digest.json")
    records = {}
    if parent.exists():
        r._private(parent, True)
        with os.scandir(parent) as entries:
            for entry in entries:
                a._deadline(deadline)
                if len(records) >= POLICY["max_attempts"] or not re.fullmatch(ATTEMPT, entry.name):
                    raise DigestError("digest_history_limit_or_orphan")
                directory = r._private(Path(entry.path), True)
                with os.scandir(directory) as children:
                    names = set()
                    for child in children:
                        a._deadline(deadline)
                        if child.name not in {"digest.json", "completed.json"}:
                            raise DigestError("digest_interrupted_or_orphan")
                        names.add(child.name)
                if names != {"digest.json", "completed.json"}:
                    raise DigestError("digest_interrupted_attempt")
                record = _json(directory / "digest.json", deadline)
                r._validate_record(record, {"schema_version", "attempt", "inputs", "projection"})
                if type(record["schema_version"]) is not int or record["schema_version"] != 1 or record["attempt"] != entry.name:
                    raise DigestError("digest_record_schema")
                inputs = record["inputs"]
                if not isinstance(inputs, dict) or set(inputs) != {"revision", "review_pointer", "review_pointer_digest", "digest_version", "policy_sha256", "sources"}:
                    raise DigestError("digest_input_schema")
                for key in ("revision", "review_pointer_digest", "policy_sha256"):
                    _expected(inputs[key])
                r._validate_binding(inputs["review_pointer"])
                if inputs["digest_version"] != VERSION or not isinstance(inputs["sources"], dict) or set(inputs["sources"]) != {"review_digest.py", "prepare_review_digest.py"}:
                    raise DigestError("digest_source_schema")
                for binding in inputs["sources"].values():
                    r._validate_binding(binding)
                _validate_projection(record["projection"])
                completed = _json(directory / "completed.json", deadline)
                if type(completed.get("schema_version")) is not int or completed != _pointer(record):
                    raise DigestError("digest_completion_schema")
                records[entry.name] = record
    pointer = _json(latest, deadline) if latest.exists() else None
    if pointer is None:
        if records:
            raise DigestError("digest_missing_pointer")
    elif (not isinstance(pointer.get("attempt"), str) or pointer["attempt"] not in records or
          type(pointer.get("schema_version")) is not int or pointer != _pointer(records[pointer["attempt"]])):
        raise DigestError("digest_pointer_inconsistent")
    return records, pointer


def _recheck(root, expected_revision, source, deadline, before):
    if _context(root, expected_revision, source, deadline) != before:
        raise DigestError("digest_inputs_changed")
    a._deadline(deadline)


def prepare_review_digest(job_dir, *, expected_revision, source=None, timeout=60):
    """Persist one unique local attempt. Partial attempts are retained, never repaired."""
    _expected(expected_revision)
    with r._lease(job_dir, timeout) as (root, deadline):
        source = source or a.remotion_root()
        before = _context(root, expected_revision, source, deadline)
        records, _ = _history(root, deadline)
        if len(records) >= POLICY["max_attempts"]:
            raise DigestError("digest_attempt_limit")
        _recheck(root, expected_revision, source, deadline, before)
        parent = a._safe(root / "review_digests")
        parent.mkdir(mode=0o700, exist_ok=True)
        r._private(parent, True)
        attempt = "digest-" + uuid.uuid4().hex
        directory = parent / attempt
        directory.mkdir(mode=0o700)
        r._sync(parent, deadline)
        record = r._sealed({"schema_version": 1, "attempt": attempt, "inputs": before[0], "projection": before[1]})
        _create(directory / "digest.json", record, deadline)
        _recheck(root, expected_revision, source, deadline, before)
        pointer = _pointer(record)
        # Stage inside the attempt: a killed pointer writer leaves a refused orphan.
        _create(directory / "latest.tmp", pointer, deadline)
        a._deadline(deadline)
        os.replace(a._safe(directory / "latest.tmp"), a._safe(root / "review_digest.json"))
        r._sync(root, deadline)
        _recheck(root, expected_revision, source, deadline, before)
        _create(directory / "completed.json", pointer, deadline)
        _recheck(root, expected_revision, source, deadline, before)
        _history(root, deadline)
        a._deadline(deadline)
        return before[1]


def show_review_digest(job_dir, *, expected_revision, source=None, timeout=60):
    """Return only the allowlisted projection, after current-byte revalidation."""
    _expected(expected_revision)
    with r._lease(job_dir, timeout) as (root, deadline):
        source = source or a.remotion_root()
        before = _context(root, expected_revision, source, deadline)
        records, pointer = _history(root, deadline)
        if pointer is None:
            raise DigestError("digest_latest_missing")
        record = records[pointer["attempt"]]
        if (record["inputs"], record["projection"]) != before:
            raise DigestError("digest_stale")
        _recheck(root, expected_revision, source, deadline, before)
        return record["projection"]
