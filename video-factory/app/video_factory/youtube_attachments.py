"""Injected host protocol simulation only. Caller owns the existing job lease.

There is deliberately no transport implementation, credential access or CLI flag.
Hashes/seals detect stale/corrupt cooperating-writer state, not privileged forgery.
"""
import hashlib
import json
import math
from pathlib import Path
import re
import stat
import time

from .state import StateError, atomic_write_json, digest, utc_now
from .stages import attachments as a, delivery_preflight as d, review as r

VERSION = "youtube-attachment-simulation-v1"
NAME = "youtube_attachment_simulation.json"
CANONICAL_VERSION = "youtube-canonical-fixture-ledger-v1"
KINDS = ("thumbnail", "caption")
POLICY = {"deadline_seconds": 60, "max_reconciliations": 4, "mutations_per_kind": 1,
          "json_bytes": 32768, "qc": "explicit_blocked_fixture_only"}


class AttachmentSimulationError(StateError):
    pass


class CanonicalFixtureLedger:
    """Explicit Python-only marker; no live adapter or configurable storage path."""
    __slots__ = ()


def _refuse():
    raise AttachmentSimulationError("Attachment simulation refused; preserve state for explicit reconciliation") from None


def validate_simulation_job_dir(job_dir):
    """Read-only admission before the uploader creates/acquires its job lease."""
    try:
        if ".." in Path(job_dir).parts:
            _refuse()
        root = a._safe(job_dir)
        if not root.is_dir() or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", root.name):
            _refuse()
        locks = a._safe(root.parent / ".locks")
        if locks.exists() and not locks.is_dir():
            _refuse()
        lock = a._safe(locks / (root.name + ".lock"))
        if lock.exists():
            info = lock.stat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                _refuse()
        return root
    except Exception:
        _refuse()


def _file(path, deadline, *, private=True, collect=False):
    path = a._safe(path)
    info = path.stat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
            (private and stat.S_IMODE(info.st_mode) != 0o600)):
        _refuse()
    return a._read(path, POLICY["json_bytes"], deadline, collect)


def _json(path, deadline):
    binding, raw = _file(path, deadline, collect=True)
    return binding, d._packet(d._strict_json(raw), deadline)


class _FixtureStorage:
    """Storage only: both backends share the E1f engine and E1e reducer."""
    def __init__(self, root, backend, deadline):
        self.root, self.deadline = root, deadline
        self.canonical = backend is not None
        self.path = root / ("delivery.json" if self.canonical else NAME)
        self.expected = None
        if self.canonical:
            self.expected, _ = self.ledger()

    def ledger(self):
        raw, ledger = _json(self.root / "delivery.json", self.deadline)
        youtube = ledger.get("youtube")
        if not isinstance(youtube, dict):
            _refuse()
        if self.canonical:
            if a._safe(self.root / NAME).exists() or (self.expected is not None and raw != self.expected):
                _refuse()
            if "attachments" in youtube:
                d._object(youtube["attachments"], {"synthetic_fixture"})
                envelope = youtube["attachments"]["synthetic_fixture"]
                d._object(envelope, {"schema_version", "version", "mode", "provenance", "live_verified", "record"})
                if (type(envelope["schema_version"]) is not int or envelope["schema_version"] != 1 or
                        envelope["version"] != CANONICAL_VERSION or envelope["mode"] != "synthetic_fixture" or
                        envelope["provenance"] != "synthetic_fixture" or envelope["live_verified"] is not False or
                        not isinstance(envelope["record"], dict)):
                    _refuse()
        elif "attachments" in youtube:
            # No competing attachment authority, even an empty/legacy container.
            _refuse()
        return raw, ledger

    def context_ledger(self):
        raw, ledger = self.ledger()
        if not self.canonical:
            return raw, ledger
        protected = {**ledger, "youtube": dict(ledger["youtube"])}
        if "attachments" in protected["youtube"]:
            remaining = {k: v for k, v in protected["youtube"]["attachments"].items() if k != "synthetic_fixture"}
            if remaining:
                protected["youtube"]["attachments"] = remaining
            else:
                del protected["youtube"]["attachments"]
        # Only our namespace is omitted; its now-empty container is pruned.
        return {"domain": CANONICAL_VERSION, "protected_sha256": digest({
            "domain": CANONICAL_VERSION + ":protected-ledger", "ledger": protected})}, ledger

    def load(self):
        if self.canonical:
            _, ledger = self.ledger()
            return ledger["youtube"].get("attachments", {}).get("synthetic_fixture", {}).get("record")
        path = a._safe(self.path)
        if path.exists():
            self.expected, record = _json(path, self.deadline)
            if not isinstance(record, dict):
                _refuse()
            return record
        return None

    def check(self):
        if self.canonical:
            self.ledger()
        elif self.expected is None:
            if a._safe(self.path).exists():
                _refuse()
        elif _file(self.path, self.deadline)[0] != self.expected:
            _refuse()

    def save(self, record):
        self.check()
        if self.canonical:
            # Reread immediately before merging: never overwrite another writer's bytes.
            _, merged = self.ledger()
            merged["youtube"]["attachments"] = {"synthetic_fixture": {
                "schema_version": 1, "version": CANONICAL_VERSION, "mode": "synthetic_fixture",
                "provenance": "synthetic_fixture", "live_verified": False, "record": record}}
        else:
            merged = record
        bounded = d._packet(merged, self.deadline)  # Bound the ENTIRE ledger before encoding/writing.
        raw = json.dumps(bounded, ensure_ascii=True, sort_keys=True, allow_nan=False).encode("utf-8")
        expected = {"sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw)}
        self.check()
        atomic_write_json(self.path, bounded)
        actual, saved = _json(self.path, self.deadline)  # Private, strict, single-link readback.
        if actual != expected or saved != bounded:
            _refuse()
        self.expected = expected  # Adopt only our exact serialized bytes, never a writer's substitution.


def _sources(deadline):
    package = Path(__file__).absolute().parent
    base = package.parent.parent
    uploader = next((p for p in (base / "helpers/youtube-upload", base.parent / "scripts/youtube-upload")
                     if p.is_file()), None)
    if uploader is None:
        _refuse()
    return {"youtube_attachments.py": a._read(Path(__file__), 1024**2, deadline)[0]["sha256"],
            "youtube-upload": a._read(uploader, 1024**2, deadline)[0]["sha256"],
            "upload_qc.py": a._read(package / "upload_qc.py", 1024**2, deadline)[0]["sha256"]}


def _context(root, video_path, metadata, request, deadline, storage):
    ledger_binding, ledger = storage.context_ledger()
    youtube = ledger.get("youtube")
    if (type(ledger.get("schema_version")) is not int or ledger["schema_version"] != 1 or
            not isinstance(youtube, dict) or youtube.get("session_uri") or youtube.get("status") != "uploaded"):
        _refuse()
    for key, kind in (("video_id", "video"), ("channel_id", "channel")):
        d._id(youtube.get(key), kind)
    before = d._context(root, request["expected_revision"], a.remotion_root(), deadline)
    if (before["review_intent"] != "approved" or before["disclosure"]["decision"] == "unknown" or
            before["disclosure"]["realism"] != "non_realistic" or
            before["shared_upload_qc"]["status"] != "blocked"):
        _refuse()
    _, receipt = a._json(root / "attachments.json", deadline)
    if ".." in Path(video_path).parts or a._safe(video_path) != root / receipt["media_name"]:
        _refuse()
    size = (root / receipt["media_name"]).stat().st_size
    if (type(youtube.get("size_bytes")) is not int or youtube["size_bytes"] != size or
            digest(d._packet(metadata, deadline)) != before["hashes"]["metadata_sha256"] or
            any(youtube.get(key) != before["hashes"][key] for key in ("media_sha256", "metadata_sha256")) or
            youtube.get("privacy_status") != "private" or (root.parent / ".draining").exists()):
        _refuse()
    packet = request["packet"]
    d._evaluate(packet, before, deadline)
    if any(packet[kind + "_attempts"] for kind in KINDS):
        _refuse()
    if any(packet["video"][key] != youtube[key] for key in ("video_id", "channel_id", "media_sha256", "metadata_sha256")):
        _refuse()
    binding = {"ledger": ledger_binding, "context_sha256": before["context_sha256"],
               "packet_sha256": digest(packet), "sources": _sources(deadline),
               "policy_sha256": digest({"version": VERSION, "policy": POLICY}),
               "size_bytes": size}
    # Never retain/copy the ledger, session, errors or private review prose.
    return binding, before


def _receipt(value, kind, packet, context, deadline):
    value = d._packet(value, deadline)
    d._object(value, {"provenance", "context_sha256", "outcome", "observations"})
    if value["provenance"] != "synthetic_fixture" or value["context_sha256"] != context["context_sha256"]:
        _refuse()
    reconciliation = {key: value[key] for key in ("outcome", "observations")}
    # Reuse E1e's strict identity/binding/observation schema, including track IDs.
    attempt = {"attempt_id": "fixture-attempt-" + kind,
               "artifact_sha256": context["hashes"][kind + "_sha256"],
               "events": [{"sequence": i, "state": state} for i, state in enumerate(
                   ("pending", "in_progress", "acknowledged"), 1)], "reconciliation": reconciliation}
    result = d._attempts([attempt], kind, packet["video"], attempt["artifact_sha256"], set(), deadline)
    return reconciliation, result["result"] == "simulated_acknowledged"


def _validate(record, binding, packet, context, deadline):
    d._object(record, {"schema_version", "version", "mode", "provenance", "binding", "attempts", "record_digest"} | set(d._fixed()))
    if (type(record["schema_version"]) is not int or record["schema_version"] != 1 or
            record["version"] != VERSION or record["mode"] != "synthetic_simulation" or
            record["provenance"] != "synthetic_fixture" or digest(record["binding"]) != digest(binding) or
            digest({k: record[k] for k in d._fixed()}) != digest(d._fixed()) or
            record["record_digest"] != digest({k: v for k, v in record.items() if k != "record_digest"})):
        _refuse()
    d._object(record["attempts"], KINDS)
    for kind, attempt in record["attempts"].items():
        if attempt is None:
            continue
        d._object(attempt, {"attempt_id", "artifact_sha256", "at", "events", "acknowledgement", "reconciliations"})
        if (attempt["attempt_id"] != "fixture-attempt-" + kind or
                attempt["artifact_sha256"] != context["hashes"][kind + "_sha256"]):
            _refuse()
        r._validate_time(attempt["at"])
        if attempt["events"] not in (["pending"], ["pending", "in_progress"],
                ["pending", "in_progress", "acknowledged"], ["pending", "in_progress", "uncertain"]):
            _refuse()
        ack = attempt["acknowledgement"]
        if ack is not None:
            _, matched = _receipt(ack, kind, packet, context, deadline)
            if attempt["events"][-1] != ("acknowledged" if matched else "uncertain"):
                _refuse()
        elif attempt["events"][-1] == "acknowledged":
            _refuse()
        recs = attempt["reconciliations"]
        if not isinstance(recs, list) or len(recs) > POLICY["max_reconciliations"]:
            _refuse()
        for rec in recs:
            d._object(rec, {"state", "receipt"})
            if rec["state"] not in ("pending", "observed", "uncertain"):
                _refuse()
            if rec["state"] == "observed":
                _receipt(rec["receipt"], kind, packet, context, deadline)
            elif rec["receipt"] is not None:
                _refuse()


def _summary(record, packet, context, deadline):
    results = {}
    for kind, attempt in record["attempts"].items():
        if attempt is None:
            results[kind] = {"result": "simulated_not_attempted", "events": [], "reconciliations": 0}
            continue
        receipts = ([attempt["acknowledgement"]] if attempt["acknowledgement"] else [])
        receipts += [rec["receipt"] for rec in attempt["reconciliations"] if rec["state"] == "observed"]
        exact = bool(receipts) and all(_receipt(item, kind, packet, context, deadline)[1] for item in receipts)
        tracks = {obs["track_id"] for item in receipts for obs in item["observations"]} if kind == "caption" else set()
        unresolved = any(rec["state"] != "observed" for rec in attempt["reconciliations"])
        results[kind] = {"result": "simulated_acknowledged" if exact and len(tracks) <= 1 and not unresolved else "simulated_unresolved",
                         "events": list(attempt["events"]), "reconciliations": len(attempt["reconciliations"])}
    return {"mode": "synthetic_simulation", "provenance": "synthetic_fixture", "attachments": results,
            "binding_sha256": digest(record["binding"]), "shared_upload_qc": context["shared_upload_qc"], **d._fixed()}


def _run(root, video_path, metadata, transport, request, deadline, backend=None):
    request = d._packet(request, deadline)
    d._object(request, {"schema_version", "provenance", "operation", "expected_revision", "fixture_qc", "kinds", "packet"})
    if (type(request["schema_version"]) is not int or request["schema_version"] != 1 or
            request["provenance"] != "synthetic_fixture" or request["fixture_qc"] != "explicit_blocked_fixture" or
            getattr(transport, "provenance", None) != "synthetic_fixture" or
            request["operation"] not in ("simulate", "reconcile") or not isinstance(request["kinds"], list) or
            not request["kinds"] or any(kind not in KINDS for kind in request["kinds"]) or
            len(set(request["kinds"])) != len(request["kinds"])):
        _refuse()
    d._sha(request["expected_revision"])
    storage = _FixtureStorage(root, backend, deadline)
    binding, context = _context(root, video_path, metadata, request, deadline, storage)
    packet = request["packet"]
    record = storage.load()
    if record is not None:
        _validate(record, binding, packet, context, deadline)
    else:
        record = {"schema_version": 1, "version": VERSION, "mode": "synthetic_simulation",
                  "provenance": "synthetic_fixture", "binding": binding,
                  "attempts": {kind: None for kind in KINDS}, **d._fixed()}

    def check():
        if _context(root, video_path, metadata, request, deadline, storage) != (binding, context):
            _refuse()
        storage.check()
        a._deadline(deadline)

    def save():
        check()
        record["record_digest"] = digest({k: v for k, v in record.items() if k != "record_digest"})
        storage.save(record)
        check()  # Includes current ledger/source bytes AFTER durable acknowledgement.

    kinds = request["kinds"]
    if request["operation"] == "simulate":
        if any(record["attempts"][kind] is not None for kind in kinds):
            _refuse()
        for kind in kinds:
            record["attempts"][kind] = {"attempt_id": "fixture-attempt-" + kind,
                "artifact_sha256": context["hashes"][kind + "_sha256"], "at": utc_now(),
                "events": ["pending"], "acknowledgement": None, "reconciliations": []}
        save()  # Every requested kind pending BEFORE even transport.preflight.
        try:
            check()
            observed = d._packet(transport.preflight(d._packet(packet, deadline), deadline=deadline), deadline)
            check()
            result = d._evaluate(observed, context, deadline)
            if (observed != packet or any(value != "simulated_pass" for value in result["gates"].values())):
                _refuse()
        except Exception:
            check()
            return _summary(record, packet, context, deadline)
        for kind in kinds:
            attempt = record["attempts"][kind]
            attempt["events"].append("in_progress")
            save()
            acknowledgement = None
            matched = False
            try:
                check()
                method = transport.set_thumbnail if kind == "thumbnail" else transport.insert_caption
                acknowledgement = d._packet(method({**packet["video"], "provenance": "synthetic_fixture",
                    "context_sha256": context["context_sha256"],
                    "artifact_sha256": context["hashes"][kind + "_sha256"]}, deadline=deadline), deadline)
                check()
                _, matched = _receipt(acknowledgement, kind, packet, context, deadline)
            except Exception:
                check()
                acknowledgement = None
                matched = False
            attempt["acknowledgement"] = acknowledgement
            attempt["events"].append("acknowledged" if matched else "uncertain")
            save()  # Never acknowledge a mock result before fsync + current-byte recheck.
    else:
        if any(record["attempts"][kind] is None or len(record["attempts"][kind]["reconciliations"]) >= POLICY["max_reconciliations"] for kind in kinds):
            _refuse()
        for kind in kinds:
            rec = {"state": "pending", "receipt": None}
            record["attempts"][kind]["reconciliations"].append(rec)
            save()
            try:
                check()
                receipt = d._packet(transport.reconcile(kind, {**packet["video"], "provenance": "synthetic_fixture",
                    "context_sha256": context["context_sha256"],
                    "artifact_sha256": context["hashes"][kind + "_sha256"]}, deadline=deadline), deadline)
                check()
                _receipt(receipt, kind, packet, context, deadline)
            except Exception:
                check()
                rec.update(state="uncertain", receipt=None)
            else:
                rec.update(state="observed", receipt=receipt)
            save()
    check()
    return _summary(record, packet, context, deadline)


def simulate_attachments_locked(job_dir, video_path, metadata, *, transport, request, backend=None, timeout=60):
    """Only for explicit mock injection while the host uploader owns job_lock.

    The transport is trusted test code, not sandboxed. No bytes/paths/credentials
    are supplied to it. Blocking Python callbacks/kernel IO cannot be preempted;
    cooperative before/after deadline checks refuse late acknowledgement.
    """
    try:
        validate_fixture_backend(backend, transport=transport, request=request)
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or
                not math.isfinite(timeout) or timeout <= 0):
            _refuse()
        root = validate_simulation_job_dir(job_dir)
        return _run(root, video_path, metadata, transport, request,
                    time.monotonic() + min(timeout, POLICY["deadline_seconds"]), backend)
    except Exception:
        _refuse()


def validate_fixture_backend(backend, *, transport, request):
    """No IO: an explicit backend cannot fall through to ordinary video upload."""
    if backend is not None and (type(backend) is not CanonicalFixtureLedger or
            getattr(transport, "provenance", None) != "synthetic_fixture" or
            type(request) is not dict or request.get("provenance") != "synthetic_fixture"):
        _refuse()
