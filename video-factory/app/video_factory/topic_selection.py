"""F1d: isolated synthetic reservations, never generation or live authority."""
from contextlib import contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
import uuid

from . import topic_ledger as ledger, topic_scoring as scoring

APP_ID = 0x54525356
FILES = {"owner.json", ".lock", "reservations.sqlite3"}
MAX_RECORDS = 4096
MAX_BYTES = 8 * 1024 * 1024
SCHEMA = (
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE reservations (attempt_id TEXT PRIMARY KEY, topic_id TEXT NOT NULL UNIQUE, reservation_key TEXT NOT NULL UNIQUE, payload_sha256 TEXT NOT NULL, payload_json BLOB NOT NULL, receipt_sha256 TEXT NOT NULL, receipt_json BLOB NOT NULL, as_of TEXT NOT NULL)",
)
EXPECTED_SCHEMA = {("table", name, name, sql) for name, sql in zip(("meta", "reservations"), SCHEMA)} | {
    ("index", "sqlite_autoindex_meta_1", "meta", None),
    *(("index", f"sqlite_autoindex_reservations_{i}", "reservations", None) for i in range(1, 4)),
}
PROTOCOL = {
    "version": "synthetic-selection-v1", "state": "reserved_synthetic",
    "snapshot": "current_acquired_once_not_frozen_through_commit", "top": 5,
    "replay": "exact_canonical_packet_original_receipt_before_rerank",
    "conflicts": "attempt_payload_or_topic_forever_per_store",
    "key": "fixture-topic-attempt-v1", "intent_verification": "unauthenticated",
}
SOURCE_NAMES = {"topic_selection.py", "select_topic.py", "topic_ledger.py", "topic_scoring.py", "scout_topics.py"}


def fixed():
    return {**ledger.fixed(), "selection": False, "intent_verification": "unauthenticated",
            "qualification": "not_run", "autoeligibility": "not_evaluated",
            "receipt_scope": "historical_synthetic_not_current_eligibility",
            "job_creation": False, "callback": False, "release": False,
            "day_cap_activation": False, "budget_activation": False}


def _hash(value, deadline):
    ledger._walk(value, deadline)
    raw = ledger._encode(value)
    ledger._check(deadline)
    return hashlib.sha256(raw).hexdigest()


def _digest(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        ledger._refuse()
    return value


def _paths(store, reservations, namespace):
    ledger._identifier(namespace)
    store, reservations = (Path(os.path.abspath(p)) for p in (store, reservations))
    if store == reservations or store in reservations.parents or reservations in store.parents:
        ledger._refuse()
    return store, reservations


def _identity(store, reservations, namespace, deadline):
    with ledger._locked(store, deadline):
        ledger_uuid = ledger._validate_store(store, deadline)
    return {"namespace": namespace, "ledger_uuid": ledger_uuid,
            "ledger_path_sha256": hashlib.sha256(os.fsencode(store)).hexdigest(),
            "reservations_path_sha256": hashlib.sha256(os.fsencode(reservations)).hexdigest()}


def _files(path):
    ledger._ancestors(path)
    info = path.lstat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        ledger._refuse()
    found = set()
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.name not in FILES:
                ledger._refuse()
            found.add(entry.name)
    if found != FILES:
        ledger._refuse()
    for name in FILES:
        ledger._file(path / name, ledger.MAX_DB_BYTES if name == "reservations.sqlite3" else 4096)
    if (path / ".lock").stat().st_size:
        ledger._refuse()


@contextmanager
def _locked(path, deadline):
    _files(path)
    fd = os.open(path / ".lock", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ledger._check(deadline)
        _files(path)
        yield
        ledger._check(deadline)  # Includes late cleanup before historical early returns.
    finally:
        os.close(fd)


def _connect(path, deadline, *, readonly):
    uri = (path / "reservations.sqlite3").as_uri() + ("?mode=ro&immutable=1" if readonly else "?mode=rw")
    conn = sqlite3.connect(uri, uri=True, timeout=0, isolation_level=None)
    conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
    try:
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA temp_store=MEMORY")
        if conn.execute("PRAGMA foreign_keys").fetchone() != (1,):
            ledger._refuse()
        if readonly:
            conn.execute("PRAGMA query_only=ON")
        else:
            if conn.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                ledger._refuse()
            conn.execute("PRAGMA synchronous=EXTRA")
            if conn.execute("PRAGMA synchronous").fetchone() != (3,):
                ledger._refuse()
            page_size = conn.execute("PRAGMA page_size").fetchone()[0]
            conn.execute(f"PRAGMA max_page_count={ledger.MAX_DB_BYTES // page_size}")
        ledger._check(deadline)
        return conn
    except BaseException:
        conn.close()
        raise


def _close(conn):
    try:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
    finally:
        conn.close()


def _owner(path, identity, deadline):
    owner = ledger._decode(ledger._read(path / "owner.json", 4096, deadline, private=True), deadline)
    ledger._keys(owner, "namespace ledger_uuid ledger_path_sha256 reservations_path_sha256 store_uuid application_id schema_version")
    if (any(owner[k] != v for k, v in identity.items())
            or type(owner["application_id"]) is not int or owner["application_id"] != APP_ID
            or type(owner["schema_version"]) is not int or owner["schema_version"] != 1
            or type(owner["store_uuid"]) is not str):
        ledger._refuse()
    try:
        if str(uuid.UUID(owner["store_uuid"], version=4)) != owner["store_uuid"]:
            ledger._refuse()
    except ValueError:
        ledger._refuse()
    # No writable connection, mode switch or journal recovery before preflight.
    fd = os.open(path / "reservations.sqlite3", os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if os.read(fd, 20) != b"SQLite format 3\x00\x10\x00\x01\x01":
            ledger._refuse()
    finally:
        os.close(fd)
    return owner


def _packet(packet, deadline, as_of):
    value = ledger._decode(packet, deadline) if type(packet) is bytes else packet
    ledger._walk(value, deadline)
    ledger._keys(value, "schema_version mode binding attempt_id topic_id topic_sha256 proposal_sha256 intent declared_at")
    if type(value["schema_version"]) is not int or value["schema_version"] != 1 or value["mode"] != "synthetic_fixture" or value["intent"] != "select":
        ledger._refuse()
    ledger._identifier(value["attempt_id"])
    ledger._identifier(value["topic_id"])
    _digest(value["topic_sha256"])
    _digest(value["proposal_sha256"])
    binding = value["binding"]
    ledger._keys(binding, "store_context_sha256 as_of_sha256 rank_context_sha256 rank_result_sha256 orderedslate protocol_sha256 sources")
    for key in ("store_context_sha256", "as_of_sha256", "rank_context_sha256", "rank_result_sha256", "protocol_sha256"):
        _digest(binding[key])
    ledger._timestamp(as_of)
    if (binding["as_of_sha256"] != hashlib.sha256(as_of.encode("ascii")).hexdigest()
            or ledger._timestamp(value["declared_at"]) < as_of):
        ledger._refuse()
    sources = binding["sources"]
    if type(sources) is not dict or set(sources) != SOURCE_NAMES:
        ledger._refuse()
    for digest in sources.values():
        _digest(digest)
    slate = binding["orderedslate"]
    if type(slate) is not list or not 1 <= len(slate) <= 5:
        ledger._refuse()
    seen = set()
    for proposal in slate:
        ledger._keys(proposal, "topic_id topic_sha256 proposal_sha256")
        topic = ledger._identifier(proposal["topic_id"])
        if topic in seen:
            ledger._refuse()
        seen.add(topic)
        _digest(proposal["topic_sha256"])
        _digest(proposal["proposal_sha256"])
    if {k: value[k] for k in ("topic_id", "topic_sha256", "proposal_sha256")} not in slate:
        ledger._refuse()
    return value, ledger._encode(value)


def _key(value, deadline):
    return "fixture-topic-attempt-v1:" + _hash(["fixture-topic-attempt-v1", [
        value["binding"]["store_context_sha256"], value["topic_id"], value["attempt_id"]]], deadline)


def _receipt(value, deadline):
    result = {**fixed(), "status": "reserved_synthetic", "attempt_id": value["attempt_id"],
              "topic_id": value["topic_id"], "topic_sha256": value["topic_sha256"],
              "proposal_sha256": value["proposal_sha256"], "reservation_key": _key(value, deadline),
              "store_context_sha256": value["binding"]["store_context_sha256"],
              "sources": value["binding"]["sources"],
              "protocol_sha256": value["binding"]["protocol_sha256"],
              "as_of_sha256": value["binding"]["as_of_sha256"],
              "binding_sha256": _hash(value["binding"], deadline),
              "payload_sha256": _hash(value, deadline)}
    result["receipt_sha256"] = _hash(result, deadline)
    return result


def _history(conn, owner, deadline):
    # SQL scalars bound materialization BEFORE schema, metadata or BLOB fetches.
    expected_size = sum(len(v) for row in EXPECTED_SCHEMA for v in row if v is not None)
    if conn.execute("SELECT count(*),coalesce(sum(length(CAST(type AS BLOB))+length(CAST(name AS BLOB))+length(CAST(tbl_name AS BLOB))+coalesce(length(CAST(sql AS BLOB)),0)),0) FROM sqlite_schema").fetchone() != (len(EXPECTED_SCHEMA), expected_size):
        ledger._refuse()
    if (conn.execute("PRAGMA application_id").fetchone() != (APP_ID,)
            or conn.execute("PRAGMA user_version").fetchone() != (1,)
            or set(conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema")) != EXPECTED_SCHEMA):
        ledger._refuse()
    count, size = conn.execute("SELECT count(*),coalesce(sum(length(CAST(key AS BLOB))+length(CAST(value AS BLOB))),0) FROM meta").fetchone()
    if count != 2 or size > 4096:
        ledger._refuse()
    columns = "attempt_id topic_id reservation_key payload_sha256 payload_json receipt_sha256 receipt_json as_of".split()
    terms = [f"coalesce(length(CAST({c} AS BLOB)),0)*{1 if c.endswith('_json') else 6}+32" for c in columns]
    rows, bound = conn.execute(f"SELECT count(*),coalesce(sum({' + '.join(terms)}),0) FROM reservations").fetchone()
    if count + rows > MAX_RECORDS or size + bound > MAX_BYTES:
        ledger._refuse()
    context_hash = _hash(owner, deadline)
    if dict(conn.execute("SELECT key,value FROM meta")) != {"owner_json": ledger._encode(owner).decode("ascii"), "store_context_sha256": context_hash}:
        ledger._refuse()
    if conn.execute("SELECT 1 FROM reservations WHERE typeof(payload_json)!='blob' OR typeof(receipt_json)!='blob' OR length(payload_json)>? OR length(receipt_json)>? LIMIT 1", (ledger.MAX_BYTES, ledger.MAX_BYTES)).fetchone():
        ledger._refuse()
    if conn.execute("PRAGMA quick_check(1)").fetchall() != [("ok",)] or conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
        ledger._refuse()
    result, topics, keys = {}, set(), set()
    for row in conn.execute(f"SELECT {','.join(columns)} FROM reservations"):
        ledger._check(deadline)
        attempt, topic, key, payload_hash, payload_raw, receipt_hash, receipt_raw, as_of = row
        value, canonical = _packet(payload_raw, deadline, as_of)
        receipt = _receipt(value, deadline)  # Reconstruct fixed flags, never trust stored ones.
        if (canonical != payload_raw or value["binding"]["store_context_sha256"] != context_hash
                or attempt != value["attempt_id"] or topic != value["topic_id"]
                or key != receipt["reservation_key"] or payload_hash != receipt["payload_sha256"]
                or receipt_hash != receipt["receipt_sha256"] or ledger._encode(receipt) != receipt_raw
                or attempt in result or topic in topics or key in keys or len(result) >= rows):
            ledger._refuse()
        result[attempt] = (payload_raw, receipt)
        topics.add(topic)
        keys.add(key)
    ledger._check(deadline)
    return result, size + bound


def _sources(deadline):
    module = Path(__file__)
    cli = module.parents[2] / "helpers/select_topic.py"
    if not cli.is_file():
        cli = module.parents[3] / "scripts/select_topic.py"
    return {**scoring._sources(deadline), **{name: hashlib.sha256(ledger._read(path, ledger.MAX_BYTES, deadline)).hexdigest()
            for name, path in (("topic_selection.py", module), ("select_topic.py", cli))}}


def _context(store, owner, as_of, deadline):
    ledger._check(deadline)
    ranked = scoring.rank_topics(store, as_of=as_of, timeout=deadline - time.monotonic())
    binding = {"store_context_sha256": _hash(owner, deadline), "as_of_sha256": hashlib.sha256(as_of.encode("ascii")).hexdigest(),
               "rank_context_sha256": ranked["context_sha256"], "rank_result_sha256": ranked["result_sha256"],
               "orderedslate": [{k: p[k] for k in ("topic_id", "topic_sha256", "proposal_sha256")} for p in ranked["proposals"]],
               "protocol_sha256": _hash(PROTOCOL, deadline), "sources": _sources(deadline)}
    ledger._check(deadline)
    return {**fixed(), "status": "selection_context", "binding": binding}


def init_store(store, reservations, *, namespace, timeout=60):
    deadline = ledger._deadline(timeout)
    store, path = _paths(store, reservations, namespace)
    try:
        identity = _identity(store, path, namespace, deadline)
        ledger._ancestors(path.parent)
        path.mkdir(mode=0o700, exist_ok=False)
        path.chmod(0o700)
        owner = {**identity, "store_uuid": str(uuid.uuid4()), "application_id": APP_ID, "schema_version": 1}
        ledger._create(path / ".lock")
        ledger._create(path / "owner.json", ledger._encode(owner))
        ledger._create(path / "reservations.sqlite3")
        with _locked(path, deadline):
            conn = _connect(path, deadline, readonly=False)
            try:
                conn.execute("BEGIN IMMEDIATE")
                for sql in SCHEMA:
                    conn.execute(sql)
                conn.execute(f"PRAGMA application_id={APP_ID}")
                conn.execute("PRAGMA user_version=1")
                conn.executemany("INSERT INTO meta VALUES (?,?)", (("owner_json", ledger._encode(owner).decode("ascii")), ("store_context_sha256", _hash(owner, deadline))))
                ledger._check(deadline)
                conn.execute("COMMIT")
                ledger._check(deadline)
            finally:
                _close(conn)
            ledger._sync_dir(path)
            ledger._sync_dir(path.parent)
            owner = _owner(path, identity, deadline)
            conn = _connect(path, deadline, readonly=True)
            try:
                _history(conn, owner, deadline)
            finally:
                conn.close()
        return {**fixed(), "status": "initialized", "store_context_sha256": _hash(owner, deadline)}
    except (OSError, sqlite3.Error):
        ledger._refuse()


def _operate(store, reservations, namespace, deadline, *, as_of=None, value=None, raw=None, attempt_id=None):
    store, path = _paths(store, reservations, namespace)
    try:
        with _locked(path, deadline):
            identity = _identity(store, path, namespace, deadline)
            owner = _owner(path, identity, deadline)
            conn = _connect(path, deadline, readonly=True)
            try:
                history, bound = _history(conn, owner, deadline)
            finally:
                conn.close()
            if attempt_id is not None:
                if attempt_id not in history:
                    ledger._refuse()
                return history[attempt_id][1]
            if value is not None:
                previous = history.get(value["attempt_id"])
                if previous is not None:
                    if previous[0] != raw:
                        ledger._refuse()
                    return previous[1]  # BEFORE current source/protocol/history rank comparison.
                if any(receipt["topic_id"] == value["topic_id"] for _, receipt in history.values()):
                    ledger._refuse()
            context = _context(store, owner, as_of, deadline)
            if value is None:
                return context
            if value["binding"] != context["binding"]:
                ledger._refuse()
            receipt = _receipt(value, deadline)
            receipt_raw = ledger._encode(receipt)
            row = (value["attempt_id"], value["topic_id"], receipt["reservation_key"], receipt["payload_sha256"], raw, receipt["receipt_sha256"], receipt_raw, as_of)
            addition = sum(len(v) * (1 if i in (4, 6) else 6) + 32 for i, v in enumerate(row))
            if len(history) + 3 > MAX_RECORDS or bound + addition > MAX_BYTES:
                ledger._refuse()
            conn = _connect(path, deadline, readonly=False)
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("INSERT INTO reservations VALUES (?,?,?,?,?,?,?,?)", row)
                ledger._check(deadline)
                conn.execute("COMMIT")
                ledger._check(deadline)  # Uncertain acknowledgement: exact replay only, no reset.
                return receipt
            finally:
                _close(conn)
    except (OSError, sqlite3.Error):
        ledger._refuse()


def selection_context(store, reservations, *, namespace, as_of, timeout=60):
    ledger._timestamp(as_of)
    return _operate(store, reservations, namespace, ledger._deadline(timeout), as_of=as_of)


def reserve_topic(store, reservations, *, namespace, as_of, fixture=None, packet=None, timeout=60):
    ledger._timestamp(as_of)
    deadline = ledger._deadline(timeout)
    _paths(store, reservations, namespace)
    if (fixture is None) == (packet is None):
        ledger._refuse()
    try:
        if fixture is not None:
            packet = ledger._read(Path(fixture), ledger.MAX_BYTES, deadline)
        value, raw = _packet(packet, deadline, as_of)
        return _operate(store, reservations, namespace, deadline, as_of=as_of, value=value, raw=raw)
    except OSError:
        ledger._refuse()


def show_reservation(store, reservations, *, namespace, attempt_id, timeout=60):
    ledger._identifier(attempt_id)
    return _operate(store, reservations, namespace, ledger._deadline(timeout), attempt_id=attempt_id)
