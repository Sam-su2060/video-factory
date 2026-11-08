"""Offline, self-declared review intent only; never authentication or upload QC."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import stat
import time

from ..state import atomic_write_json, digest, job_lock
from . import attachments as a

VERSION = "offline-review-v1"
POLICY = {"max_revisions": 128, "json_bytes": 2 * 1024**2, "deadline_seconds": 60,
          "actor_characters": 128, "reason_characters": 2048, "notes_characters": 4096,
          "authentication": "none_self_declared", "scope": "offline_intent_only"}
ARTIFACTS = ("script.json", "research.json", "prepared_tts.json", "quality.json", "upload_qc.json",
             "audio_qc.json", "media_qc.json", "semantic_review.json")
IDENTITY_FILES = ("request.json", "submission.json")
DISCLOSURES = ("required", "not_required", "unknown")
REALISMS = ("non_realistic", "realistic", "unknown")


class ReviewError(ValueError):
    pass


def _fixed():
    return {"status": "unknown", "upload_eligible": False,
            "checks": {key: "not_run" for key in a.UNRUN}}


def _text(value, limit, required=True):
    if (not isinstance(value, str) or len(value) > limit or (required and not value.strip()) or
            value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ReviewError("review_text_policy")
    return value


def _disclosure(decision, reason, realism):
    if decision not in DISCLOSURES or realism not in REALISMS:
        raise ReviewError("review_disclosure_schema")
    return {"decision": decision, "reason": _text(reason, POLICY["reason_characters"]), "realism": realism}


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def _validate_time(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ReviewError("review_time_schema")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ReviewError("review_time_schema") from None
    if parsed.tzinfo != timezone.utc or parsed.isoformat() != value:
        raise ReviewError("review_time_not_utc")


def _private(path, directory=False):
    path = a._safe(path)
    mode = path.stat().st_mode
    if (not (stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode)) or
            stat.S_IMODE(mode) != (0o700 if directory else 0o600)):
        raise ReviewError("review_private_regular_path_required")
    return path


def _json(path, deadline, private=False):
    if private:
        _private(path)
    return a._json(path, deadline)[1]


def _optional(root, name, deadline):
    path = a._safe(root / name)
    if not path.exists():
        return {"present": False, "sha256": None, "size_bytes": None}
    binding, _ = a._json(path, deadline)
    return {"present": True, **binding}


def _sources(deadline):
    package = Path(__file__).absolute().parents[1]
    base = package.parent.parent
    cli = next((p for p in (base / "helpers/review_video_job.py", base.parent / "scripts/review_video_job.py")
                if p.is_file()), None)
    if cli is None:
        raise ReviewError("review_cli_source_missing")
    return {"review.py": a._read(Path(__file__), 1024**2, deadline)[0],
            "state.py": a._read(package / "state.py", 1024**2, deadline)[0],
            "review_video_job.py": a._read(cli, 1024**2, deadline)[0]}


def _inputs(root, disclosure, source, deadline):
    binding, report = a._json(root / "attachments.json", deadline)
    # Do not call the public wrapper: we already own the one nonblocking job lease.
    a._validate_preparation(root, report, source, deadline)
    return {"job_identity": {"job_id": root.name,
                              "files": {name: _optional(root, name, deadline) for name in IDENTITY_FILES}},
            "attachments": binding, "artifacts": {name: _optional(root, name, deadline) for name in ARTIFACTS},
            "disclosure": disclosure, "review_version": VERSION, "policy": dict(POLICY),
            "source_version": _sources(deadline)}


@contextmanager
def _lease(job_dir, timeout):
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ReviewError("review_timeout_policy")
    if ".." in Path(job_dir).parts:
        raise ReviewError("review_unsafe_job_path")
    root = a._safe(job_dir)
    if not root.is_dir() or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", root.name):
        raise ReviewError("review_job_directory")
    a._safe(root.parent / ".locks" / (root.name + ".lock"))
    deadline = time.monotonic() + min(timeout, POLICY["deadline_seconds"])
    with job_lock(root, blocking=False):
        a._deadline(deadline)
        yield root, deadline


def _sealed(value):
    return {**value, "record_digest": digest(value)}


def _validate_record(value, fields):
    if (not isinstance(value, dict) or set(value) != set(fields) | {"record_digest"} or
            value.get("record_digest") != digest({k: v for k, v in value.items() if k != "record_digest"})):
        raise ReviewError("review_corrupt_record")


def _validate_binding(binding, optional=False):
    fields = {"sha256", "size_bytes"} | ({"present"} if optional else set())
    if not isinstance(binding, dict) or set(binding) != fields:
        raise ReviewError("review_binding_schema")
    if optional and binding.get("present") is False:
        if binding["sha256"] is not None or binding["size_bytes"] is not None:
            raise ReviewError("review_missing_binding")
        return
    if ((optional and binding.get("present") is not True) or not isinstance(binding["sha256"], str) or
            not re.fullmatch(r"[0-9a-f]{64}", binding["sha256"]) or type(binding["size_bytes"]) is not int or
            not 0 < binding["size_bytes"] <= POLICY["json_bytes"]):
        raise ReviewError("review_binding_schema")


def _validate_snapshot(snapshot, revision, job_id):
    _validate_record(snapshot, {"schema_version", "revision", "inputs", "actor", "at", "notes"} | set(_fixed()))
    if type(snapshot["schema_version"]) is not int or snapshot["schema_version"] != 1 or snapshot["revision"] != revision or digest(snapshot["inputs"]) != revision:
        raise ReviewError("review_snapshot_revision")
    if snapshot["upload_eligible"] is not False or any(snapshot[k] != v for k, v in _fixed().items()):
        raise ReviewError("review_eligibility_forbidden")
    _text(snapshot["actor"], POLICY["actor_characters"])
    _text(snapshot["notes"], POLICY["notes_characters"], False)
    _validate_time(snapshot["at"])
    inputs = snapshot["inputs"]
    if not isinstance(inputs, dict) or set(inputs) != {"job_identity", "attachments", "artifacts", "disclosure", "review_version", "policy", "source_version"}:
        raise ReviewError("review_input_schema")
    identity = inputs["job_identity"]
    if (not isinstance(identity, dict) or set(identity) != {"job_id", "files"} or identity["job_id"] != job_id or
            inputs["review_version"] != VERSION or not isinstance(inputs["policy"], dict) or set(inputs["policy"]) != set(POLICY)):
        raise ReviewError("review_identity_or_policy_schema")
    for bindings, names in ((identity["files"], IDENTITY_FILES), (inputs["artifacts"], ARTIFACTS),
                            (inputs["source_version"], ("review.py", "state.py", "review_video_job.py"))):
        if not isinstance(bindings, dict) or set(bindings) != set(names):
            raise ReviewError("review_artifact_schema")
        for binding in bindings.values():
            _validate_binding(binding, bindings is not inputs["source_version"])
    _validate_binding(inputs["attachments"])
    disclosure = inputs["disclosure"]
    if not isinstance(disclosure, dict) or set(disclosure) != {"decision", "reason", "realism"}:
        raise ReviewError("review_disclosure_schema")
    _disclosure(**disclosure)


def _validate_decision(decision, snapshot):
    _validate_record(decision, {"schema_version", "revision", "snapshot_digest", "from_state", "state", "actor", "at", "notes"} | set(_fixed()))
    if (type(decision["schema_version"]) is not int or decision["schema_version"] != 1 or decision["revision"] != snapshot["revision"] or
            decision["snapshot_digest"] != snapshot["record_digest"] or decision["from_state"] != "awaiting_review" or
            decision["state"] not in {"approved", "rejected"} or decision["upload_eligible"] is not False or
            any(decision[k] != v for k, v in _fixed().items())):
        raise ReviewError("review_decision_schema")
    _text(decision["actor"], POLICY["actor_characters"])
    _text(decision["notes"], POLICY["notes_characters"], decision["state"] == "rejected")
    _validate_time(decision["at"])
    if datetime.fromisoformat(decision["at"]) < datetime.fromisoformat(snapshot["at"]):
        raise ReviewError("review_decision_time")
    if decision["state"] == "approved":
        _approvable(snapshot)


def _approvable(snapshot):
    disclosure = snapshot["inputs"]["disclosure"]
    if disclosure["decision"] == "unknown" or disclosure["realism"] != "non_realistic":
        raise ReviewError("review_disclosure_unresolved")


def _pointer(snapshot, decision=None):
    return _sealed({"schema_version": 1, "revision": snapshot["revision"],
                    "snapshot_digest": snapshot["record_digest"],
                    "state": decision["state"] if decision else "awaiting_review",
                    "decision_digest": decision["record_digest"] if decision else None, **_fixed()})


def _completion(snapshot, decision):
    return _sealed({"schema_version": 1, "revision": snapshot["revision"],
                    "snapshot_digest": snapshot["record_digest"], "decision_digest": decision["record_digest"],
                    "pointer_digest": _pointer(snapshot, decision)["record_digest"]})


def _history(root, deadline):
    """Bounded strict history validation, including interrupted/orphan write refusal."""
    parent, latest = a._safe(root / "reviews"), a._safe(root / "review.json")
    records = {}
    if parent.exists():
        _private(parent, True)
        with os.scandir(parent) as entries:
            for entry in entries:
                a._deadline(deadline)
                if len(records) >= POLICY["max_revisions"] or not re.fullmatch(r"[0-9a-f]{64}", entry.name):
                    raise ReviewError("review_history_limit_or_orphan")
                directory = _private(Path(entry.path), True)
                with os.scandir(directory) as children:
                    names = set()
                    for child in children:
                        if child.name not in {"snapshot.json", "opened.json", "decision.json", "decided.json"}:
                            raise ReviewError("review_orphan_file")
                        names.add(child.name)
                if not {"snapshot.json", "opened.json"} <= names:
                    raise ReviewError("review_interrupted_open")
                snapshot = _json(directory / "snapshot.json", deadline, True)
                _validate_snapshot(snapshot, entry.name, root.name)
                opened = _json(directory / "opened.json", deadline, True)
                if opened != {"revision": entry.name, "snapshot_digest": snapshot["record_digest"]}:
                    raise ReviewError("review_open_marker")
                if ("decision.json" in names) != ("decided.json" in names):
                    raise ReviewError("review_interrupted_decision")
                decision = _json(directory / "decision.json", deadline, True) if "decision.json" in names else None
                if decision is not None:
                    _validate_decision(decision, snapshot)
                    completed = _json(directory / "decided.json", deadline, True)
                    _validate_record(completed, {"schema_version", "revision", "snapshot_digest", "decision_digest", "pointer_digest"})
                    if type(completed["schema_version"]) is not int or completed != _completion(snapshot, decision):
                        raise ReviewError("review_decision_completion_marker")
                records[entry.name] = (snapshot, decision)
    pointer = _json(latest, deadline, True) if latest.exists() else None
    if pointer is not None:
        if not isinstance(pointer.get("revision"), str) or pointer["revision"] not in records:
            raise ReviewError("review_orphan_pointer")
        if pointer != _pointer(*records[pointer["revision"]]):
            raise ReviewError("review_pointer_inconsistent")
    return records, pointer


def _sync(directory, deadline):
    a._deadline(deadline)
    fd = os.open(a._safe(directory), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        a._deadline(deadline)
        os.fsync(fd)
    finally:
        os.close(fd)
    a._deadline(deadline)


def _create(path, value, deadline):
    """Create once. A partial file is deliberately retained for reconciliation."""
    a._deadline(deadline)
    raw = json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False).encode()
    if len(raw) > POLICY["json_bytes"]:
        raise ReviewError("review_record_limit")
    a._deadline(deadline)
    fd = os.open(a._safe(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        a._deadline(deadline)
        stream.write(raw)
        a._deadline(deadline)
        stream.flush()
        a._deadline(deadline)
        os.fsync(stream.fileno())
        a._deadline(deadline)
    _sync(path.parent, deadline)
    a._deadline(deadline)


def _write_pointer(root, pointer, deadline):
    a._deadline(deadline)
    atomic_write_json(a._safe(root / "review.json"), pointer)
    a._deadline(deadline)


def _recheck(root, inputs, source, deadline):
    if _inputs(root, inputs["disclosure"], source, deadline) != inputs:
        raise ReviewError("review_inputs_changed")


def open_review(job_dir, *, disclosure, reason, realism, actor, notes="", source=None, timeout=60):
    declaration = _disclosure(disclosure, reason, realism)
    _text(actor, POLICY["actor_characters"])
    _text(notes, POLICY["notes_characters"], False)
    with _lease(job_dir, timeout) as (root, deadline):
        source = source or a.remotion_root()
        inputs = _inputs(root, declaration, source, deadline)
        records, _ = _history(root, deadline)
        revision = digest(inputs)
        if revision in records or len(records) >= POLICY["max_revisions"]:
            raise ReviewError("review_revision_replay_or_limit")
        snapshot = _sealed({"schema_version": 1, "revision": revision, "inputs": inputs,
                            "actor": actor, "at": _timestamp(), "notes": notes, **_fixed()})
        _recheck(root, inputs, source, deadline)
        parent = a._safe(root / "reviews")
        parent.mkdir(mode=0o700, exist_ok=True)
        _private(parent, True)
        directory = parent / revision
        directory.mkdir(mode=0o700)
        _sync(parent, deadline)
        _create(directory / "snapshot.json", snapshot, deadline)
        _recheck(root, inputs, source, deadline)
        pointer = _pointer(snapshot)
        _write_pointer(root, pointer, deadline)
        # Missing marker after interruption is never silently recovered/replayed.
        _recheck(root, inputs, source, deadline)
        _create(directory / "opened.json", {"revision": revision, "snapshot_digest": snapshot["record_digest"]}, deadline)
        a._deadline(deadline)
        return {"snapshot": snapshot, "decision": None, "review": pointer}


def _current(root, source, deadline):
    records, pointer = _history(root, deadline)
    if pointer is None:
        raise ReviewError("review_latest_missing")
    snapshot, decision = records[pointer["revision"]]
    _recheck(root, snapshot["inputs"], source, deadline)
    return snapshot, decision, pointer


def show_review(job_dir, *, source=None, timeout=60):
    with _lease(job_dir, timeout) as (root, deadline):
        snapshot, decision, pointer = _current(root, source or a.remotion_root(), deadline)
        return {"snapshot": snapshot, "decision": decision, "review": pointer}


def decide_review(job_dir, *, expected_revision, decision, actor, notes="", source=None, timeout=60):
    if not isinstance(expected_revision, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_revision):
        raise ReviewError("review_expected_revision_required")
    if decision not in {"approved", "rejected"}:
        raise ReviewError("review_transition_forbidden")
    _text(actor, POLICY["actor_characters"])
    _text(notes, POLICY["notes_characters"], decision == "rejected")
    with _lease(job_dir, timeout) as (root, deadline):
        return _decide_review_locked(root, deadline, expected_revision=expected_revision, decision=decision,
                                     actor=actor, notes=notes, source=source or a.remotion_root())


def _decide_review_locked(root, deadline, *, expected_revision, decision, actor, notes, source,
                          before_write=None, at=None):
    """Private seam: caller owns the one lease and has validated arguments.

    The optional hook runs only after E1b's full validation, before decision bytes.
    Public self-declared review semantics and persistence order remain unchanged.
    """
    snapshot, prior, pointer = _current(root, source, deadline)
    if pointer["revision"] != expected_revision:
        raise ReviewError("review_stale_expected_revision")
    if prior is not None or pointer["state"] != "awaiting_review":
        raise ReviewError("review_decision_replay")
    if decision == "approved":
        _approvable(snapshot)
    record = _sealed({"schema_version": 1, "revision": expected_revision,
                      "snapshot_digest": snapshot["record_digest"], "from_state": "awaiting_review",
                      "state": decision, "actor": actor, "at": _timestamp() if at is None else at,
                      "notes": notes, **_fixed()})
    _validate_decision(record, snapshot)
    _recheck(root, snapshot["inputs"], source, deadline)
    if before_write is not None:
        before_write(snapshot, record, pointer)
    directory = a._safe(root / "reviews" / expected_revision)
    _create(directory / "decision.json", record, deadline)
    _recheck(root, snapshot["inputs"], source, deadline)
    pointer = _pointer(snapshot, record)
    _write_pointer(root, pointer, deadline)
    # Completion survives latest-pointer invalidation; never infer it from decision.json alone.
    _recheck(root, snapshot["inputs"], source, deadline)
    _create(directory / "decided.json", _completion(snapshot, record), deadline)
    a._deadline(deadline)
    return {"snapshot": snapshot, "decision": record, "review": pointer}
