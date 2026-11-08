"""Disabled, injected synthetic E1g contracts. No endpoint, adapter or CLI.

Trusted test callbacks are not sandboxed. Nothing here qualifies live identity,
browser/session/CSRF security, disclosure, QC, delivery or production operation.
"""
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat

from .state import digest
from .stages import attachments as a, review as r

VERSION = "synthetic-e1g-v1"
DOMAIN = b"video-factory/review-action/synthetic-e1g-v1\x00"
POLICY = {"max_history": 128, "max_ttl": 300, "token_bytes": 8192, "claims_bytes": 4096,
          "record_bytes": 16384, "allowlist_entries": 64, "principal_characters": 48,
          "scope": "synthetic_offline_only"}
NAME = "review_actions"
STATES = {"approve": "approved", "reject": "rejected"}
CLAIMS = {"namespace", "principal", "job_identity_sha256", "path_sha256", "revision",
          "review_pointer_sha256", "snapshot_sha256", "action", "notes_sha256", "iat", "exp",
          "nonce", "policy_sha256", "allowlist_sha256", "module_sha256"}


class ReviewActionError(ValueError):
    pass


def _refuse():
    raise ReviewActionError("synthetic_review_action_refused") from None


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _hex(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def _strict(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                _refuse()
            result[key] = value
        return result
    def invalid(_):
        _refuse()
    value = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
    if type(value) is not dict:
        _refuse()
    return value


def _principal(value):
    if type(value) is not dict or set(value) != {"issuer", "subject"}:
        _refuse()
    for text in value.values():
        if type(text) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,47}", text):
            _refuse()
    return dict(value)


def _epoch(value):
    if type(value) is not int or not 0 <= value <= 253402300799:
        _refuse()
    return value


def _fixed():
    return {**r._fixed(), "transmission_allowed": False, "publish_allowed": False, "schedule_allowed": False}


def _actor(principal):
    return VERSION + ":" + digest(principal)


def _file(path, deadline, *, private=False, limit=None):
    path = a._safe(path)
    info = path.stat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
            (private and stat.S_IMODE(info.st_mode) != 0o600)):
        _refuse()
    return a._read(path, limit or POLICY["record_bytes"], deadline, True)


def _json(path, deadline):
    _, raw = _file(path, deadline, private=True)
    return _strict(raw)


def _directory(path):
    return r._private(path, True)


def _job_path(job_dir):
    # Admission must precede the lease's creation/open of a possibly aliased lock.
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


def _review_files(root, deadline):
    """Reject stable hardlink aliases before E1b reads any review/input JSON."""
    for name in (*r.ARTIFACTS, *r.IDENTITY_FILES, "attachments.json", "review.json"):
        path = a._safe(root / name)
        if path.exists():
            _file(path, deadline, limit=r.POLICY["json_bytes"])
    # E1a reads these declared local files internally. Check stable aliases first,
    # without following arbitrary receipt paths or scanning the job directory.
    attachment = _strict(_file(root / "attachments.json", deadline, limit=r.POLICY["json_bytes"])[1])
    for key, suffix in (("props_name", "json"), ("media_name", "mp4")):
        name = attachment.get(key)
        if type(name) is not str or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,120}\." + suffix, name):
            _refuse()
    names = ("status.json", "seo.json", "timeline.json", "props.json", attachment["props_name"],
             attachment["media_name"], "subtitles.srt")
    thumbnail = attachment.get("thumbnail")
    if (type(thumbnail) is not dict or type(thumbnail.get("path")) is not str or
            not re.fullmatch(r"attachments/prepare-[A-Za-z0-9_-]{1,128}/thumbnail\.png", thumbnail["path"])):
        _refuse()
    for name in (*names, thumbnail["path"]):
        info = a._safe(root / name).stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            _refuse()
    parent = a._safe(root / "reviews")
    if parent.exists():
        _directory(parent)
        with os.scandir(parent) as entries:
            for index, entry in enumerate(entries):
                a._deadline(deadline)
                if index >= r.POLICY["max_revisions"] or not _hex(entry.name):
                    _refuse()
                directory = _directory(Path(entry.path))
                with os.scandir(directory) as children:
                    for index, child in enumerate(children):
                        if index >= 4 or child.name not in {"snapshot.json", "opened.json", "decision.json", "decided.json"}:
                            _refuse()
                        _file(Path(child.path), deadline, private=True, limit=r.POLICY["json_bytes"])


def _context(root, revision, source, deadline):
    _review_files(root, deadline)
    snapshot, prior, pointer = r._current(root, source, deadline)
    if pointer["revision"] != revision or prior is not None or pointer["state"] != "awaiting_review":
        _refuse()
    directory = root / "reviews" / revision
    return {"job_identity_sha256": digest(snapshot["inputs"]["job_identity"]),
            "path_sha256": _sha(os.fsencode(root.resolve())), "revision": revision,
            "review_pointer_sha256": _file(root / "review.json", deadline, private=True)[0]["sha256"],
            "snapshot_sha256": _file(directory / "snapshot.json", deadline, private=True,
                                     limit=r.POLICY["json_bytes"])[0]["sha256"]}


def _history(root, deadline):
    """No last-wins state, repair, cleanup or inference from incomplete records."""
    _review_files(root, deadline)
    reviews, _ = r._history(root, deadline)
    parent = a._safe(root / NAME)
    records, highwater, revisions = {}, 0, set()
    if not parent.exists():
        return records, highwater
    _directory(parent)
    with os.scandir(parent) as entries:
        for entry in entries:
            a._deadline(deadline)
            if len(records) >= POLICY["max_history"] or not _hex(entry.name):
                _refuse()
            directory = _directory(Path(entry.path))
            with os.scandir(directory) as children:
                names = set()
                for child in children:
                    if child.name not in {"consumed.json", "applied.json"}:
                        _refuse()
                    names.add(child.name)
            if names != {"consumed.json", "applied.json"}:
                _refuse()
            consumed = _json(directory / "consumed.json", deadline)
            fields = (CLAIMS - {"nonce"}) | {"nonce_sha256", "claims_sha256", "consumed_at"}
            r._validate_record(consumed, fields)
            if (consumed["namespace"] != VERSION or consumed["nonce_sha256"] != entry.name or
                    consumed["action"] not in STATES):
                _refuse()
            principal = _principal(consumed["principal"])
            for key in fields - {"namespace", "principal", "action", "iat", "exp", "consumed_at"}:
                if not _hex(consumed[key]):
                    _refuse()
            iat, exp, at = (_epoch(consumed[key]) for key in ("iat", "exp", "consumed_at"))
            if not iat <= at < exp or not 0 < exp - iat <= POLICY["max_ttl"]:
                _refuse()
            if consumed["revision"] not in reviews or consumed["revision"] in revisions:
                _refuse()
            snapshot, decision = reviews[consumed["revision"]]
            if (decision is None or decision["state"] != STATES[consumed["action"]] or
                    decision["actor"] != _actor(principal) or _sha(decision["notes"].encode()) != consumed["notes_sha256"] or
                    digest(snapshot["inputs"]["job_identity"]) != consumed["job_identity_sha256"] or
                    _file(root / "reviews" / consumed["revision"] / "snapshot.json", deadline, private=True,
                          limit=r.POLICY["json_bytes"])[0]["sha256"] != consumed["snapshot_sha256"] or
                    consumed["path_sha256"] != _sha(os.fsencode(root.resolve()))):
                _refuse()
            applied = _json(directory / "applied.json", deadline)
            expected = {"namespace": VERSION, "revision": consumed["revision"],
                        "consumed_digest": consumed["record_digest"], "decision_digest": decision["record_digest"],
                        "decided_digest": r._completion(snapshot, decision)["record_digest"], "applied_at": applied.get("applied_at")}
            r._validate_record(applied, expected)
            if applied != r._sealed(expected) or not at <= _epoch(applied["applied_at"]) < exp:
                _refuse()
            records[entry.name] = consumed
            revisions.add(consumed["revision"])
            highwater = max(highwater, applied["applied_at"])
    return records, highwater


class SyntheticReviewActions:
    """All four injections are mandatory. Defaults refuse before IO/callbacks.

    Adapter(request) must return exactly namespace/issuer/subject/method plus
    literal-true session_valid and csrf_valid. This is a trusted synthetic
    attestation, not a production authentication implementation.
    """
    def __init__(self, *, principal_adapter=None, signing_key=None, clock=None, allowlist=None):
        self._adapter, self._key, self._clock, self._allowlist = principal_adapter, signing_key, clock, allowlist
        self._last_clock = None

    def _configuration(self):
        if any(value is None for value in (self._adapter, self._key, self._clock, self._allowlist)):
            _refuse()
        if not callable(self._adapter) or type(self._key) is not bytes or len(self._key) != 32 or not callable(self._clock):
            _refuse()
        if type(self._allowlist) not in (list, tuple) or not 1 <= len(self._allowlist) <= POLICY["allowlist_entries"]:
            _refuse()
        principals = []
        for pair in self._allowlist:
            if type(pair) is not tuple or len(pair) != 2:
                _refuse()
            principals.append(_principal(dict(zip(("issuer", "subject"), pair))))
        ordered = sorted(principals, key=lambda p: (p["issuer"], p["subject"]))
        if len({(p["issuer"], p["subject"]) for p in ordered}) != len(ordered):
            _refuse()
        return ordered

    def _guard(self, request, *, expected=None, floor=0, exp=None):
        allowed = self._configuration()
        attested = self._adapter(request)
        if (type(attested) is not dict or set(attested) != {"namespace", "issuer", "subject", "method", "session_valid", "csrf_valid"} or
                attested["namespace"] != VERSION or attested["method"] != "POST" or
                attested["session_valid"] is not True or attested["csrf_valid"] is not True):
            _refuse()
        principal = _principal({key: attested[key] for key in ("issuer", "subject")})
        if principal not in allowed or (expected is not None and principal != expected):
            _refuse()
        now = _epoch(self._clock())
        if (now < max(floor, self._last_clock or 0) or (exp is not None and now >= exp) or
                self._configuration() != allowed):
            _refuse()
        self._last_clock = now
        return principal, now, digest(allowed)

    def _body(self, body):
        if type(body) is not dict or set(body) != {"revision", "action", "notes", "confirmed"}:
            _refuse()
        if not _hex(body["revision"]) or type(body["action"]) is not str or body["action"] not in STATES or body["confirmed"] is not True:
            _refuse()
        if type(body["notes"]) is not str:
            _refuse()
        r._text(body["notes"], r.POLICY["notes_characters"], body["action"] == "reject")
        return dict(body)

    def _binding(self, deadline):
        return {"policy_sha256": digest({"version": VERSION, "policy": POLICY}),
                "module_sha256": _file(Path(__file__), deadline, limit=1024**2)[0]["sha256"]}

    def issue(self, job_dir, *, request=None, body=None, ttl=300, source=None, timeout=60):
        """Return a private token only. Never serialize/log it or put it in a URL."""
        try:
            return self._issue(job_dir, request, body, ttl, source, timeout)
        except Exception:
            _refuse()

    def _issue(self, job_dir, request, body, ttl, source, timeout):
        self._configuration()
        body = self._body(body)
        if type(ttl) is not int or not 1 <= ttl <= POLICY["max_ttl"]:
            _refuse()
        principal, now, allowed = self._guard(request)
        root = _job_path(job_dir)
        with r._lease(root, timeout) as (root, deadline):
            source = source or a.remotion_root()
            records, floor = _history(root, deadline)
            if len(records) >= POLICY["max_history"]:
                _refuse()
            context = _context(root, body["revision"], source, deadline)
            # E1b remains authoritative for disclosure restrictions, including issuance.
            snapshot, _, _ = r._current(root, source, deadline)
            if body["action"] == "approve":
                r._approvable(snapshot)
            principal, now, current_allowed = self._guard(request, expected=principal, floor=max(now, floor))
            if current_allowed != allowed or datetime.fromtimestamp(now, timezone.utc) < datetime.fromisoformat(snapshot["at"]):
                _refuse()
            claims = {"namespace": VERSION, "principal": principal, **context, **self._binding(deadline),
                      "action": body["action"], "notes_sha256": _sha(body["notes"].encode()),
                      "iat": now, "exp": _epoch(now + ttl), "nonce": secrets.token_bytes(32).hex(), "allowlist_sha256": allowed}
            raw = _canonical(claims)
            if len(raw) > POLICY["claims_bytes"] or not _hex(claims["nonce"]):
                _refuse()
            signature = hmac.new(self._key, DOMAIN + raw, hashlib.sha256).hexdigest()
            if _context(root, body["revision"], source, deadline) != context:
                _refuse()
            if (self._guard(request, expected=principal, floor=now, exp=claims["exp"])[2] != allowed or
                    self._binding(deadline) != {key: claims[key] for key in ("policy_sha256", "module_sha256")}):
                _refuse()
            a._deadline(deadline)
            return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") + "." + signature

    def _decode(self, token):
        if type(token) is not str or not 1 <= len(token) <= POLICY["token_bytes"]:
            _refuse()
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.[0-9a-f]{64}", token):
            _refuse()
        encoded, signature = token.split(".")
        raw = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
        if len(raw) > POLICY["claims_bytes"] or base64.urlsafe_b64encode(raw).rstrip(b"=").decode() != encoded:
            _refuse()
        expected = hmac.new(self._key, DOMAIN + raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            _refuse()
        claims = _strict(raw)
        if set(claims) != CLAIMS or _canonical(claims) != raw or claims["namespace"] != VERSION:
            _refuse()
        _principal(claims["principal"])
        for key in CLAIMS - {"namespace", "principal", "action", "iat", "exp"}:
            if not _hex(claims[key]):
                _refuse()
        iat, exp = _epoch(claims["iat"]), _epoch(claims["exp"])
        if not 0 < exp - iat <= POLICY["max_ttl"] or type(claims["action"]) is not str or claims["action"] not in STATES:
            _refuse()
        return claims, _sha(raw)

    def consume(self, job_dir, *, request=None, body=None, token=None, source=None, timeout=60):
        try:
            return self._consume(job_dir, request, body, token, source, timeout)
        except Exception:
            _refuse()

    def _consume(self, job_dir, request, body, token, source, timeout):
        self._configuration()
        body = self._body(body)
        principal, now, allowed = self._guard(request)
        claims, claims_digest = self._decode(token)
        if (principal != claims["principal"] or allowed != claims["allowlist_sha256"] or
                body["revision"] != claims["revision"] or body["action"] != claims["action"] or
                _sha(body["notes"].encode()) != claims["notes_sha256"]):
            _refuse()
        self._guard(request, expected=principal, floor=claims["iat"], exp=claims["exp"])
        root = _job_path(job_dir)
        with r._lease(root, timeout) as (root, deadline):
            source = source or a.remotion_root()
            records, floor = _history(root, deadline)
            nonce_digest = _sha(bytes.fromhex(claims["nonce"]))
            if nonce_digest in records or len(records) >= POLICY["max_history"]:
                _refuse()
            context = _context(root, body["revision"], source, deadline)
            expected = {**context, **self._binding(deadline)}
            if any(claims[key] != value for key, value in expected.items()):
                _refuse()

            def guard():
                _, at, current_allowed = self._guard(request, expected=principal, floor=max(floor, claims["iat"]), exp=claims["exp"])
                if (current_allowed != claims["allowlist_sha256"] or
                        self._binding(deadline) != {key: claims[key] for key in ("policy_sha256", "module_sha256")}):
                    _refuse()
                return at

            consumed = None
            directory = root / NAME / nonce_digest

            def before_write(snapshot, record, pointer):
                nonlocal consumed
                at = guard()
                if _context(root, body["revision"], source, deadline) != context:
                    _refuse()
                consumed = r._sealed({**{k: v for k, v in claims.items() if k != "nonce"},
                                      "nonce_sha256": nonce_digest, "claims_sha256": claims_digest, "consumed_at": at})
                parent = a._safe(root / NAME)
                parent.mkdir(mode=0o700, exist_ok=True)
                _directory(parent)
                r._sync(root, deadline)
                directory.mkdir(mode=0o700)
                r._sync(parent, deadline)
                r._create(directory / "consumed.json", consumed, deadline)
                guard()

            now = guard()
            result = r._decide_review_locked(root, deadline, expected_revision=body["revision"],
                        decision=STATES[body["action"]], actor=_actor(principal), notes=body["notes"], source=source,
                        at=datetime.fromtimestamp(now, timezone.utc).isoformat(), before_write=before_write)
            at = guard()
            _review_files(root, deadline)
            current = r._current(root, source, deadline)
            if current != (result["snapshot"], result["decision"], result["review"]):
                _refuse()
            applied = r._sealed({"namespace": VERSION, "revision": body["revision"],
                                 "consumed_digest": consumed["record_digest"], "decision_digest": result["decision"]["record_digest"],
                                 "decided_digest": r._completion(result["snapshot"], result["decision"])["record_digest"], "applied_at": at})
            r._create(directory / "applied.json", applied, deadline)
            _history(root, deadline)
            guard()
            a._deadline(deadline)
            return {"namespace": VERSION, "revision": body["revision"], "state": result["review"]["state"], **_fixed()}
