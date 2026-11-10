"""F1e: disabled Python-only synthetic accounting, never a runtime/billing gate.

Stable paths, cooperating same-UID writers and trusted fixture callbacks only.
Interrupted/pending bytes are preserved, never repaired, adopted or refunded.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import hashlib
import os
from pathlib import Path
import re
import stat
import time
import uuid

from . import topic_ledger as ledger, topic_selection as selection

FILES = {"owner.json", ".lock", "admissions.json"}
MAX_ENTRIES = 32
MAX_EPOCH = 253402300799
PROTOCOL = {"version": "synthetic-admission-v1", "daily_count": 1,
            "accounting": "estimated_microusd_no_refunds", "identity": "existing_reservation_key",
            "snapshot": "current_acquired_not_frozen_through_replace"}


@dataclass(frozen=True)
class FixturePolicy:
    mode: str
    enabled: bool
    valid_from: int
    valid_until: int
    daily_ceiling_microusd: int
    disk_floor_bytes: int
    daily_count: int = 1


class TopicAdmissionError(ValueError):
    """Fixed private refusal, including uncertain acknowledgement."""


def _refuse():
    raise TopicAdmissionError("synthetic_topic_admission_refused") from None


def fixed():
    return {**selection.fixed(), "admission_activation": False,
            "real_billing_verified": False, "pricing_qualification": "not_run"}


def _integer(value, minimum=0, maximum=2**63 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        _refuse()
    return value


def _policy(value, deadline):
    ledger._walk(value, deadline)
    ledger._keys(value, "mode enabled valid_from valid_until daily_ceiling_microusd disk_floor_bytes daily_count")
    if value["mode"] != "synthetic_fixture" or type(value["enabled"]) is not bool:
        _refuse()
    _integer(value["valid_from"], maximum=MAX_EPOCH)
    _integer(value["valid_until"], maximum=MAX_EPOCH + 1)
    _integer(value["daily_ceiling_microusd"], 1)
    _integer(value["disk_floor_bytes"], 1)
    if value["valid_from"] >= value["valid_until"] or type(value["daily_count"]) is not int or value["daily_count"] != 1:
        _refuse()
    return value


def _hash(value, deadline):
    return selection._hash(value, deadline)


def _epoch(text):
    ledger._timestamp(text)
    parsed = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    # Integer arithmetic only; no local timezone or floating-point timestamps.
    delta = parsed - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return _integer(delta.days * 86400 + delta.seconds, maximum=MAX_EPOCH)


def _paths(store, reservations, admissions, namespace):
    store, reservations = selection._paths(store, reservations, namespace)
    admissions = Path(os.path.abspath(admissions))
    for upstream in (store, reservations):
        if admissions == upstream or admissions in upstream.parents or upstream in admissions.parents:
            _refuse()
    return store, reservations, admissions


def _upstream(store, reservations, namespace, deadline):
    identity = selection._identity(store, reservations, namespace, deadline)
    with selection._locked(reservations, deadline):
        owner = selection._owner(reservations, identity, deadline)
    return {**identity, "reservations_uuid": owner["store_uuid"],
            "reservations_context_sha256": _hash(owner, deadline)}


def _sources(deadline):
    return {**selection._sources(deadline), "topic_admission.py": hashlib.sha256(
        ledger._read(Path(__file__), ledger.MAX_BYTES, deadline)).hexdigest()}


def _files(path, *, pending=False):
    ledger._ancestors(path)
    info = path.lstat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        _refuse()
    expected = FILES | ({"admissions.pending"} if pending else set())
    found = set()
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.name not in expected:
                _refuse()
            found.add(entry.name)
    if found != expected:
        _refuse()
    for name in expected:
        ledger._file(path / name, ledger.MAX_BYTES)
    if (path / ".lock").stat().st_size:
        _refuse()


@contextmanager
def _locked(path, deadline):
    _files(path)
    fd = os.open(path / ".lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ledger._check(deadline)
        _files(path)
        yield
    finally:
        os.close(fd)
    ledger._check(deadline)  # Includes late close on historical early returns.


def _owner(path, identity, deadline):
    raw = ledger._read(path / "owner.json", ledger.MAX_BYTES, deadline, private=True)
    owner = ledger._decode(raw, deadline)
    ledger._keys(owner, "namespace ledger_uuid ledger_path_sha256 reservations_path_sha256 reservations_uuid reservations_context_sha256 admissions_path_sha256 store_uuid schema_version policy protocol sources")
    if (any(owner[k] != v for k, v in identity.items())
            or type(owner["schema_version"]) is not int or owner["schema_version"] != 1):
        _refuse()
    for key in ("ledger_uuid", "reservations_uuid", "store_uuid"):
        if type(owner[key]) is not str or str(uuid.UUID(owner[key], version=4)) != owner[key]:
            _refuse()
    _policy(owner["policy"], deadline)
    # Historical protocol/source claims are reconstructed, never reattested.
    protocol = owner["protocol"]
    ledger._keys(protocol, "version daily_count accounting identity snapshot")
    if (protocol["version"] != "synthetic-admission-v1" or type(protocol["daily_count"]) is not int
            or protocol["daily_count"] != 1 or protocol["accounting"] != "estimated_microusd_no_refunds"
            or protocol["identity"] != "existing_reservation_key"
            or protocol["snapshot"] != "current_acquired_not_frozen_through_replace"):
        _refuse()
    if type(owner["sources"]) is not dict or set(owner["sources"]) != selection.SOURCE_NAMES | {"topic_admission.py"}:
        _refuse()
    for digest in owner["sources"].values():
        selection._digest(digest)
    if ledger._encode(owner) != raw:
        _refuse()
    return owner, raw


def _request(request, deadline):
    value = ledger._decode(request, deadline) if type(request) is bytes else request
    ledger._walk(value, deadline)
    ledger._keys(value, "selection_packet as_of reservation_receipt_sha256 estimated_cost_microusd")
    _epoch(value["as_of"])
    packet, _ = selection._packet(value["selection_packet"], deadline, value["as_of"])
    _epoch(packet["declared_at"])
    selection._digest(value["reservation_receipt_sha256"])
    _integer(value["estimated_cost_microusd"], 1)
    raw = ledger._encode(value)
    # Detach caller-owned dictionaries before invoking any trusted callbacks.
    return ledger._decode(raw, deadline), raw, selection._key(packet, deadline)


def _receipt(request, key, observed, owner, deadline):
    result = {**fixed(), "status": "admitted_synthetic", "reservation_key": key,
              "request_sha256": _hash(request, deadline),
              "reservation_receipt_sha256": request["reservation_receipt_sha256"],
              "estimated_cost_microusd": request["estimated_cost_microusd"],
              "utc_day": observed // 86400, "observed_epoch": observed,
              "store_context_sha256": _hash(owner, deadline),
              "policy_sha256": _hash(owner["policy"], deadline),
              "protocol_sha256": _hash(owner["protocol"], deadline), "sources": owner["sources"]}
    result["receipt_sha256"] = _hash(result, deadline)
    return result


def _history(path, owner, deadline):
    raw = ledger._read(path / "admissions.json", ledger.MAX_BYTES, deadline, private=True)
    document = ledger._decode(raw, deadline)
    ledger._keys(document, "schema_version store_context_sha256 entries")
    if (type(document["schema_version"]) is not int or document["schema_version"] != 1
            or document["store_context_sha256"] != _hash(owner, deadline)
            or type(document["entries"]) is not list or len(document["entries"]) > MAX_ENTRIES):
        _refuse()
    history, totals, last = {}, {}, 0
    for entry in document["entries"]:
        ledger._keys(entry, "request observed_epoch receipt")
        request, canonical, key = _request(entry["request"], deadline)
        observed = _integer(entry["observed_epoch"], last, MAX_EPOCH)
        day = observed // 86400
        if (not owner["policy"]["enabled"] or not owner["policy"]["valid_from"] <= observed < owner["policy"]["valid_until"]
                or not _epoch(request["as_of"]) <= _epoch(request["selection_packet"]["declared_at"]) <= observed
                or any(_epoch(text) // 86400 != day for text in (request["as_of"], request["selection_packet"]["declared_at"]))
                or request["selection_packet"]["binding"]["store_context_sha256"] != owner["reservations_context_sha256"]
                or request["selection_packet"]["binding"]["sources"] != {k: v for k, v in owner["sources"].items() if k != "topic_admission.py"}
                or request["reservation_receipt_sha256"] != selection._receipt(request["selection_packet"], deadline)["receipt_sha256"]
                or key in history):
            _refuse()
        count, cost = totals.get(day, (0, 0))
        count, cost = count + 1, cost + request["estimated_cost_microusd"]
        if count > 1 or cost > owner["policy"]["daily_ceiling_microusd"]:
            _refuse()
        receipt = _receipt(request, key, observed, owner, deadline)
        if ledger._encode(entry["receipt"]) != ledger._encode(receipt):
            _refuse()
        history[key] = (canonical, receipt)
        totals[day], last = (count, cost), observed
    if ledger._encode(document) != raw:
        _refuse()
    ledger._check(deadline)
    return document, raw, history, totals, last


class SyntheticTopicAdmission:
    def __init__(self, *, fixture_policy=None, clock=None, capacity=None, killswitch=None):
        self.fixture_policy = fixture_policy
        self.clock, self.capacity, self.killswitch = clock, capacity, killswitch

    def _injections(self, deadline):
        # Presence/type/schema only: historical reads do NOT evaluate current guards.
        if type(self.fixture_policy) is not FixturePolicy or not all(callable(c) for c in (self.clock, self.capacity, self.killswitch)):
            _refuse()
        return _policy(dict(vars(self.fixture_policy)), deadline)

    def _guard(self, policy, deadline, minimum=0, day=None):
        ledger._check(deadline)
        if not policy["enabled"]:
            _refuse()
        try:
            first = _integer(self.clock(), minimum, MAX_EPOCH)
            switch = self.killswitch()
            capacity = self.capacity()
            observed = _integer(self.clock(), first, MAX_EPOCH)
        except Exception:
            _refuse()
        if day is None:
            day = first // 86400
        if switch is not False:
            _refuse()
        ledger._keys(capacity, "free_bytes slots")
        _integer(capacity["free_bytes"])
        _integer(capacity["slots"])
        if capacity["free_bytes"] < policy["disk_floor_bytes"] or capacity["slots"] < 1:
            _refuse()
        if any(t // 86400 != day or not policy["valid_from"] <= t < policy["valid_until"] for t in (first, observed)):
            _refuse()
        ledger._check(deadline)
        return observed

    def init(self, store, reservations, admissions, *, namespace, timeout=60):
        try:
            deadline = ledger._deadline(timeout)
            policy = self._injections(deadline)
            store, reservations, path = _paths(store, reservations, admissions, namespace)
            observed = self._guard(policy, deadline)
            identity = _upstream(store, reservations, namespace, deadline)
            ledger._ancestors(path.parent)
            owner = {**identity, "admissions_path_sha256": hashlib.sha256(os.fsencode(path)).hexdigest(),
                     "store_uuid": str(uuid.uuid4()), "schema_version": 1, "policy": policy,
                     "protocol": dict(PROTOCOL), "sources": _sources(deadline)}
            owner_raw = ledger._encode(owner)
            document = {"schema_version": 1, "store_context_sha256": _hash(owner, deadline), "entries": []}
            raw = ledger._encode(document)
            observed = self._guard(policy, deadline, observed, observed // 86400)
            path.mkdir(mode=0o700, exist_ok=False)
            path.chmod(0o700)
            ledger._create(path / ".lock")
            ledger._create(path / "owner.json", owner_raw)
            ledger._create(path / "admissions.json", raw)
            ledger._sync_dir(path)
            ledger._sync_dir(path.parent)
            with _locked(path, deadline):
                if (ledger._read(path / "owner.json", ledger.MAX_BYTES, deadline, private=True) != owner_raw
                        or ledger._read(path / "admissions.json", ledger.MAX_BYTES, deadline, private=True) != raw):
                    _refuse()
            self._guard(policy, deadline, observed, observed // 86400)
            return {**fixed(), "status": "initialized", "store_context_sha256": _hash(owner, deadline)}
        except (OSError, ValueError):
            _refuse()

    def _operate(self, store, reservations, admissions, namespace, deadline, policy, *, request=None, key=None):
        store, reservations, path = _paths(store, reservations, admissions, namespace)
        value = canonical = None
        if request is not None:
            value, canonical, key = _request(request, deadline)
        elif type(key) is not str or not re.fullmatch(r"fixture-topic-attempt-v1:[0-9a-f]{64}", key):
            _refuse()
        final_observed = None
        with _locked(path, deadline):
            identity = {**_upstream(store, reservations, namespace, deadline),
                        "admissions_path_sha256": hashlib.sha256(os.fsencode(path)).hexdigest()}
            owner, owner_raw = _owner(path, identity, deadline)
            document, old_raw, history, totals, last = _history(path, owner, deadline)
            if key in history:
                if value is not None and canonical != history[key][0]:
                    _refuse()
                result = history[key][1]  # No current guard/policy/source/rank comparison.
            else:
                if value is None or policy != owner["policy"] or PROTOCOL != owner["protocol"]:
                    _refuse()
                observed = self._guard(policy, deadline, max(last, _epoch(value["selection_packet"]["declared_at"])))
                day = observed // 86400
                if _epoch(value["as_of"]) // 86400 != day or _epoch(value["selection_packet"]["declared_at"]) // 86400 != day:
                    _refuse()
                count, cost = totals.get(day, (0, 0))
                if len(history) >= MAX_ENTRIES or count >= 1 or cost + value["estimated_cost_microusd"] > policy["daily_ceiling_microusd"]:
                    _refuse()
                # Validate EXISTING reservation read-only; never reserve/create upstream.
                receipt = selection.show_reservation(store, reservations, namespace=namespace,
                    attempt_id=value["selection_packet"]["attempt_id"], timeout=deadline - time.monotonic())
                if (receipt != selection._receipt(value["selection_packet"], deadline)
                        or receipt["receipt_sha256"] != value["reservation_receipt_sha256"]
                        or receipt["payload_sha256"] != _hash(value["selection_packet"], deadline)):
                    _refuse()
                context = selection.selection_context(store, reservations, namespace=namespace,
                    as_of=value["as_of"], timeout=deadline - time.monotonic())
                if value["selection_packet"]["binding"] != context["binding"] or _sources(deadline) != owner["sources"]:
                    _refuse()
                observed = self._guard(policy, deadline, observed, day)
                result = _receipt(value, key, observed, owner, deadline)
                document["entries"].append({"request": value, "observed_epoch": observed, "receipt": result})
                ledger._walk(document, deadline)
                expected = ledger._encode(document)  # Precompute once; NEVER adopt readback bytes.
                final_observed = self._guard(policy, deadline, observed, day)
                ledger._create(path / "admissions.pending", expected)
                ledger._sync_dir(path)
                _files(path, pending=True)
                final_observed = self._guard(policy, deadline, final_observed, day)
                if (ledger._read(path / "owner.json", ledger.MAX_BYTES, deadline, private=True) != owner_raw
                        or ledger._read(path / "admissions.json", ledger.MAX_BYTES, deadline, private=True) != old_raw
                        or ledger._read(path / "admissions.pending", ledger.MAX_BYTES, deadline, private=True) != expected):
                    _refuse()
                os.replace(path / "admissions.pending", path / "admissions.json")
                ledger._sync_dir(path)
                _files(path)
                if (ledger._read(path / "admissions.json", ledger.MAX_BYTES, deadline, private=True) != expected
                        or ledger._read(path / "owner.json", ledger.MAX_BYTES, deadline, private=True) != owner_raw):
                    _refuse()
                final_observed = self._guard(policy, deadline, final_observed, day)
        if final_observed is not None:
            self._guard(policy, deadline, final_observed, final_observed // 86400)
        ledger._check(deadline)
        return result

    def admit(self, store, reservations, admissions, *, namespace, request=None, timeout=60):
        try:
            deadline = ledger._deadline(timeout)
            policy = self._injections(deadline)
            if request is None:
                _refuse()
            return self._operate(store, reservations, admissions, namespace, deadline, policy, request=request)
        except (OSError, ValueError):
            _refuse()

    def show(self, store, reservations, admissions, *, namespace, reservation_key=None, timeout=60):
        try:
            deadline = ledger._deadline(timeout)
            policy = self._injections(deadline)
            return self._operate(store, reservations, admissions, namespace, deadline, policy, key=reservation_key)
        except (OSError, ValueError):
            _refuse()
