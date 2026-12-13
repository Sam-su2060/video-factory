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
import sys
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


_LOG_SECRET_PATTERNS = (
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}"), r"\1[redacted]"),
    (re.compile(r"\bsk-[A-Za-z0-9._-]{10,}"), "sk-[redacted]"),
    (re.compile(r"\bya29\.[A-Za-z0-9._-]{12,}"), "ya29.[redacted]"),
    (re.compile(r"\bbot\d{6,}:[A-Za-z0-9_-]{16,}"), "bot[redacted]"),
    (re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|bridge[_-]?token|token|password|secret|authorization|cookie)\s*([:=])\s*([^\s,;\"'&]+)"), r"\1\2[redacted]"),
    (re.compile(r"(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1[redacted]@"),
)
_LOG_TAG_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_VALID_LOG_LEVELS = {"INFO", "WARNING", "ERROR"}
JOB_EVENTS_FILENAME = "events.jsonl"
MAX_JOB_EVENTS_READ_BYTES = 256 * 1024


def redact_log_text(text, *, max_chars=800):
    raw = str(text or "")
    cleaned = " ".join(raw.replace("\r", " ").replace("\n", " ").split())
    for pattern, repl in _LOG_SECRET_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    if max_chars > 0 and len(cleaned) > max_chars:
        cleaned = cleaned[: max(1, max_chars - 3)].rstrip() + "..."
    return cleaned


def _sanitize_log_detail(detail):
    if not isinstance(detail, dict):
        return None
    out = {}
    for key, val in list(detail.items())[:12]:
        k = str(key or "").strip()[:48]
        if not k:
            continue
        if isinstance(val, (bool, int)):
            out[k] = val
        elif isinstance(val, float):
            out[k] = round(val, 4)
        elif isinstance(val, list):
            out[k] = [redact_log_text(item, max_chars=120) for item in val[:10]]
        elif val is not None:
            out[k] = redact_log_text(val, max_chars=240)
    return out or None


def log_job_event(
    job_dir,
    job_id,
    event,
    *,
    level="INFO",
    stage="",
    message="",
    detail=None,
    service="video-factory",
    emit_stderr=True,
):
    """Emit a secret-redacted, job_id-tagged log line to stderr (journald) and job_dir/events.jsonl."""
    tag = str(job_id or "").strip()
    if not _LOG_TAG_RE.fullmatch(tag):
        tag = "system"
    lvl = str(level or "INFO").strip().upper()
    if lvl not in _VALID_LOG_LEVELS:
        lvl = "INFO"
    svc = str(service or "video-factory").strip()[:32] or "video-factory"
    stg = str(stage or "").strip()[:48]
    evt = str(event or "event").strip()[:64] or "event"
    msg = redact_log_text(message, max_chars=800)
    clean_detail = _sanitize_log_detail(detail)

    record = {
        "ts": utc_now(),
        "job_id": tag,
        "service": svc,
        "level": lvl,
        "stage": stg,
        "event": evt,
        "message": msg,
    }
    if clean_detail:
        record["detail"] = clean_detail

    if emit_stderr:
        parts = [f"[{tag}]", f"[{svc}]", f"[{lvl}]"]
        if stg:
            parts.append(f"stage={stg}")
        parts.append(f"event={evt}")
        if msg:
            parts.append(msg)
        elif clean_detail:
            parts.append(json.dumps(clean_detail, sort_keys=True, ensure_ascii=True))
        try:
            sys.stderr.write(" ".join(parts) + "\n")
            sys.stderr.flush()
        except OSError:
            pass

    if job_dir is not None:
        try:
            base = Path(job_dir)
            if base.exists() and base.is_dir() and not base.is_symlink():
                events_path = base / JOB_EVENTS_FILENAME
                if not events_path.is_symlink():
                    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
                    fd = os.open(events_path, flags, 0o600)
                    try:
                        os.write(fd, (json.dumps(record, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8"))
                    finally:
                        os.close(fd)
        except OSError:
            pass

    return record


def read_job_events(job_dir, *, limit=80, max_bytes=MAX_JOB_EVENTS_READ_BYTES):
    """Read the last `limit` structured events from job_dir/events.jsonl safely (read-only)."""
    try:
        base = Path(job_dir)
        events_path = base / JOB_EVENTS_FILENAME
        if base.is_symlink() or events_path.is_symlink() or not events_path.is_file():
            return []
        size = events_path.stat().st_size
        with events_path.open("rb") as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
                fh.readline()
            raw = fh.read(max_bytes).decode("utf-8", errors="replace")
    except OSError:
        return []
    events = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except ValueError:
            continue
        if isinstance(parsed, dict) and parsed.get("event"):
            events.append(parsed)
    return events[-max(1, int(limit)) :]


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Video-factory maintenance drain (run as the service account)")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--drain", choices=["on", "off"], required=True)
    parser.add_argument("--owner", required=True)
    args = parser.parse_args()
    set_draining(args.data_dir, args.drain == "on", args.owner)
