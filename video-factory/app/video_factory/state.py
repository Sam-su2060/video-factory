"""Single-host state protocol shared by API, host uploader and retention.

Canonical package source. No provider/framework imports.
Writers run as the same service account and use the same mounted data directory.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import uuid


MAX_BOUNDED_JSON_DEPTH = 64


class StateError(RuntimeError):
    pass


class StateConflict(StateError):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path, default=None):
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise StateError("State symlinks are not allowed")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {} if default is None else default
    except (OSError, ValueError) as exc:
        raise StateError("State is unreadable or malformed; operator reconciliation required") from exc
    if not isinstance(value, dict):
        raise StateError("State must be a JSON object")
    return value


def parse_bounded_json(raw, *, max_depth=MAX_BOUNDED_JSON_DEPTH, progress_fn=None, depth_error=None):
    """Strictly decode UTF-8 JSON and enforce a nesting cap before recursive parsing."""
    text = bytes(raw).decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw
    if not isinstance(text, str):
        raise TypeError("json_input_must_be_utf8_bytes_or_str")
    if text.startswith("\ufeff"):
        raise ValueError("unexpected_utf8_bom")
    depth, quoted, escaped = 0, False, False
    for offset, char in enumerate(text):
        if progress_fn is not None and offset % 4096 == 0:
            progress_fn()
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > max_depth:
                raise (depth_error() if depth_error else ValueError("json_depth_limit"))
        elif char in "]}":
            depth -= 1
            if depth < 0:
                raise ValueError("unbalanced_json_closing_delimiter")
    if progress_fn is not None:
        progress_fn()
    return json.loads(text)


def atomic_write_json(path, value):
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise StateError("State symlinks are not allowed")
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=True, sort_keys=True, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def file_lock(path, *, blocking=True, create=True):
    path = Path(path)
    if path.parent.is_symlink():
        raise StateError("Lock directory symlinks are not allowed")
    if create:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        fd = os.open(path, os.O_NOFOLLOW | (os.O_CREAT | os.O_RDWR if create else os.O_RDONLY), 0o600)
    except FileNotFoundError:
        if create:
            raise
        yield  # Read-only dry-run of a legacy job: no lock exists to acquire.
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        yield
    finally:
        os.close(fd)


def admission_lock(root):
    return file_lock(Path(root) / ".locks" / "admission.lock")


def job_lock(job_dir, *, blocking=True, create=True):
    job_dir = Path(job_dir)
    if job_dir.is_symlink():
        raise StateError("Job directory symlinks are not allowed")
    return file_lock(job_dir.parent / ".locks" / f"{job_dir.name}.lock", blocking=blocking, create=create)


def status_lock(job_dir):
    job_dir = Path(job_dir)
    return file_lock(job_dir.parent / ".locks" / f"{job_dir.name}.status.lock")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _validate_submission(record, key_hash):
    if (record.get("schema_version") != 1 or record.get("key_hash") != key_hash or not re.fullmatch(r"job_[0-9a-f]{8}", str(record.get("job_id", "")))
            or not re.fullmatch(r"[0-9a-f]{64}", str(record.get("request_hash", "")))
            or record.get("phase") not in {"reserved", "ready"}):
        raise StateError("Invalid submission record; operator reconciliation required")
    return record


def lookup_submission(root, key):
    """Caller holds admission_lock; missing indexes can be recovered from jobs."""
    root = Path(root)
    key_hash = digest(key)
    index = root / ".idempotency" / f"{key_hash}.json"
    if index.exists() or index.is_symlink():
        return _validate_submission(read_json(index), key_hash)
    matches = []
    for path in root.glob("job_*/submission.json"):
        if path.parent.is_symlink():
            raise StateError("Submission directory symlinks are not allowed")
        record = read_json(path)
        if record.get("key_hash") == key_hash:
            if record.get("job_id") != path.parent.name:
                raise StateError("Submission directory does not match its job identity")
            matches.append(_validate_submission(record, key_hash))
    if len(matches) > 1:
        raise StateError("Multiple jobs have this identity; operator reconciliation required")
    if matches:
        index.parent.mkdir(exist_ok=True, mode=0o700)
        atomic_write_json(index, matches[0])
        return matches[0]
    return None


def reserve_submission(root, key, request_hash):
    """Persist identity before creating a queue-visible job. Caller holds admission_lock."""
    root = Path(root)
    record = lookup_submission(root, key)
    if record:
        if record["request_hash"] != request_hash:
            raise StateConflict("Idempotency key already belongs to a different request")
        return record
    job_id = f"job_{uuid.uuid4().hex[:8]}"
    while (root / job_id).exists():
        job_id = f"job_{uuid.uuid4().hex[:8]}"
    record = {"schema_version": 1, "key_hash": digest(key), "request_hash": request_hash,
              "job_id": job_id, "phase": "reserved"}
    index = root / ".idempotency" / f"{record['key_hash']}.json"
    index.parent.mkdir(exist_ok=True, mode=0o700)
    atomic_write_json(index, record)
    job = root / job_id
    job.mkdir(mode=0o700)
    atomic_write_json(job / "submission.json", record)
    return record


def complete_submission(root, record):
    record = {**record, "phase": "ready"}
    root = Path(root)
    atomic_write_json(root / record["job_id"] / "submission.json", record)
    atomic_write_json(root / ".idempotency" / f"{record['key_hash']}.json", record)


def set_draining(root, enabled, owner):
    root = Path(root)
    with admission_lock(root):
        path = root / ".draining"
        if enabled:
            if path.exists():
                raise StateConflict("Admission is already drained")
            atomic_write_json(path, {"owner": owner, "created_at": utc_now()})
        elif path.exists():
            if read_json(path).get("owner") != owner:
                raise StateConflict("Drain belongs to another operator")
            path.unlink()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Video-factory maintenance drain (run as the service account)")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--drain", choices=["on", "off"], required=True)
    parser.add_argument("--owner", required=True)
    args = parser.parse_args()
    set_draining(args.data_dir, args.drain == "on", args.owner)
