"""F1a: local synthetic observations, not a collector or generation authority.

Only cooperating same-UID writers are supported. No DNS, network, job, credential,
scoring, reservation, migration or recovery integration belongs in this module.
"""
from contextlib import contextmanager
from datetime import datetime
import fcntl
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
import uuid

MAX_BYTES = 256 * 1024
MAX_DB_BYTES = 64 * 1024 * 1024
MAX_DEPTH = 8
MAX_NODES = 4096
APP_ID = 0x544F5043
FILES = {"owner.json", ".lock", "topics.sqlite3"}
ID = re.compile(r"fixture-[a-z0-9][a-z0-9_-]{0,119}\Z")
UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
CREDENTIAL_KEY = re.compile(r"token|password|passwd|secret|credential|authorization|cookie|session|signature|apikey|accesskey|privatekey|oauth|bearer|^jwt$|^key$|^auth$|^sig$|^code$|^username$|^clientid$", re.I)
SCHEMA = (
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE batches (batch_id TEXT PRIMARY KEY, raw_sha256 TEXT NOT NULL, raw_json BLOB NOT NULL, producer_sha256 TEXT NOT NULL, observed_at TEXT NOT NULL, feed_count INTEGER NOT NULL, observation_count INTEGER NOT NULL, new_url_count INTEGER NOT NULL, new_topic_count INTEGER NOT NULL)",
    "CREATE TABLE urls (canonical_url TEXT PRIMARY KEY)",
    "CREATE TABLE topics (topic_id TEXT PRIMARY KEY, entity TEXT NOT NULL, version TEXT NOT NULL, label TEXT NOT NULL, declaration_sha256 TEXT NOT NULL, UNIQUE(entity, version))",
    "CREATE TABLE observations (batch_id TEXT NOT NULL REFERENCES batches(batch_id), feed_id TEXT NOT NULL, item_id TEXT NOT NULL, feed_url TEXT NOT NULL, canonical_url TEXT NOT NULL REFERENCES urls(canonical_url), topic_id TEXT NOT NULL REFERENCES topics(topic_id), original_url TEXT NOT NULL, declared_owner TEXT, declared_authority TEXT NOT NULL, published_at TEXT, item_sha256 TEXT NOT NULL, PRIMARY KEY(batch_id, feed_id, item_id))",
)
TABLES = ("meta", "batches", "urls", "topics", "observations")
EXPECTED_SCHEMA = {("table", name, name, sql) for name, sql in zip(TABLES, SCHEMA)} | {
    ("index", f"sqlite_autoindex_{name}_{index}", name, None)
    for name in TABLES for index in range(1, 3 if name == "topics" else 2)
}


class TopicLedgerError(ValueError):
    """Fixed, private refusal; never include supplied content or filesystem paths."""


def _refuse():
    raise TopicLedgerError("offline_topic_ledger_refused")


def fixed():
    return {"mode": "synthetic_fixture", "live_verified": False,
            "owner_verification": "not_run", "authority_verification": "not_run",
            "timestamp_verification": "not_run", **{name: False for name in (
                "live_collection", "generation", "upload", "transmission", "schedule", "publish")}}


def _check(deadline):
    if time.monotonic() >= deadline:
        _refuse()


def _deadline(timeout):
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 60:
        _refuse()
    return time.monotonic() + timeout


def _text(value, limit=2048):
    if type(value) is not str or not 1 <= len(value) <= limit:
        _refuse()
    if any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
        _refuse()
    return value


def _identifier(value):
    if type(value) is not str or not ID.fullmatch(value):
        _refuse()
    return value


def _timestamp(value):
    if type(value) is not str or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value, re.ASCII):
        _refuse()
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        _refuse()
    return value


def _keys(value, expected):
    if type(value) is not dict or set(value) != set(expected.split()):
        _refuse()


def _walk(value, deadline, depth=0, count=None):
    """Bound object APIs BEFORE JSON encoding; depth counts root as zero."""
    count = [0, 0] if count is None else count
    _check(deadline)
    count[0] += 1
    if depth > MAX_DEPTH or count[0] > MAX_NODES:
        _refuse()
    if type(value) is dict:
        if len(value) > MAX_NODES:
            _refuse()
        count[1] += 2 + max(0, len(value) - 1) + len(value)
        for key, child in value.items():
            _text(key, 128)
            count[1] += _string_size(key)
            _walk(child, deadline, depth + 1, count)
    elif type(value) is list:
        if len(value) > 256:
            _refuse()
        count[1] += 2 + max(0, len(value) - 1)
        for child in value:
            _walk(child, deadline, depth + 1, count)
    elif type(value) is str:
        _text(value)
        count[1] += _string_size(value)
    elif value is not None and type(value) not in (bool, int):
        _refuse()
    elif type(value) is int and not -(2**63) <= value < 2**63:
        _refuse()
    else:
        count[1] += 4 if value is None or value is True else 5 if value is False else len(str(value))
    if count[1] > MAX_BYTES:
        _refuse()


def _string_size(value):
    return 2 + sum(2 if c in '\\"' else 12 if ord(c) > 0xFFFF else 6 if ord(c) > 127 else 1 for c in value)


def _encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _refuse()
        result[key] = value
    return result


def _decode(raw, deadline):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        _refuse()
    # Refuse excessive nesting before the recursive JSON parser allocates objects.
    depth, quoted, escaped = 0, False, False
    for offset, byte in enumerate(raw):
        if offset % 4096 == 0:
            _check(deadline)
        if quoted:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                quoted = False
        elif byte == 34:
            quoted = True
        elif byte in (91, 123):
            depth += 1
            if depth > MAX_DEPTH + 1:
                _refuse()
        elif byte in (93, 125):
            depth -= 1
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                           parse_constant=lambda _: _refuse())
    except (ValueError, UnicodeError, RecursionError):
        _refuse()
    _walk(value, deadline)
    return value


def _percent(value):
    def replace(match):
        byte = int(match[0][1:], 16)
        if byte < 32 or byte == 127:
            _refuse()
        char = chr(byte)
        return char if char in UNRESERVED else f"%{byte:02X}"
    if re.search(r"%(?![0-9a-fA-F]{2})", value):
        _refuse()
    return re.sub(r"%[0-9a-fA-F]{2}", replace, value)


def normalize_url(value):
    """Structural identity only, NEVER DNS/redirect/SSRF or fetching assurance."""
    _text(value)
    if not value.isascii() or re.search(r"[\s\\]", value):
        _refuse()
    match = re.fullmatch(r"(?i)(https?)://([^/?#]+)([^?#]*)(\?[^#]*)?(#.*)?", value)
    if not match:
        _refuse()
    scheme, authority, path, query, fragment = match.groups()
    scheme = scheme.lower()
    if any(c in authority for c in "@%"):
        _refuse()
    if authority.startswith("["):
        hostmatch = re.fullmatch(r"\[([0-9a-fA-F:]+)\](?::([0-9]+))?", authority)
        if not hostmatch:
            _refuse()
        host, port = hostmatch.groups()
        try:
            address = ipaddress.IPv6Address(host)
        except ValueError:
            _refuse()
        if (not address.is_global or address.ipv4_mapped is not None or address.sixtofour is not None
                or address.teredo is not None or address in ipaddress.ip_network("64:ff9b::/96")
                or address in ipaddress.ip_network("64:ff9b:1::/48")):
            _refuse()
        host = "[" + host.lower() + "]"
    else:
        hostmatch = re.fullmatch(r"([A-Za-z0-9.-]+)(?::([0-9]+))?", authority)
        if not hostmatch:
            _refuse()
        host, port = hostmatch.groups()
        host = host.lower()
        try:
            address = ipaddress.IPv4Address(host)
        except ValueError:
            labels = host.split(".")
            if (len(host) > 253 or len(labels) < 2 or not re.fullmatch(r"[a-z][a-z0-9-]*", labels[-1])
                    or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)
                    or re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)", labels[-1])):
                _refuse()
        else:
            if not address.is_global:
                _refuse()
    if port is not None:
        if len(port) > 5 or not 1 <= int(port) <= 65535:
            _refuse()
        port = str(int(port))
    if not re.fullmatch(r"[A-Za-z0-9._~!$&'()*+,;=:@%/\-]*", path):
        _refuse()
    for part in (query, fragment):
        if part is not None and not re.fullmatch(r"[A-Za-z0-9._~!$&'()*+,;=:@%/?#\-]*", part[1:]):
            _refuse()
        if part is not None:
            _percent(part)
    path = _percent(path) or "/"
    query = _percent(query) if query is not None else ""
    for field in query[1:].split("&"):
        # Semicolon-separated credential keys are refused too, never rewritten.
        for component in field.split(";"):
            key = re.sub(r"[-_.+]", "", component.split("=", 1)[0])
            if CREDENTIAL_KEY.search(key):
                _refuse()
    suffix = "" if port is None or (scheme, port) in (("http", "80"), ("https", "443")) else ":" + port
    return f"{scheme}://{host}{suffix}{path}{query}"


def _fixture_url(value):
    canonical = normalize_url(value)
    authority = canonical.split("/", 3)[2].split(":", 1)[0]
    if not authority.endswith(".example"):
        _refuse()
    return canonical


def validate_batch(batch, *, deadline=None):
    deadline = _deadline(60) if deadline is None else deadline
    if type(batch) is bytes:
        raw, value = batch, _decode(batch, deadline)
    else:
        value = batch
        _walk(value, deadline)
        raw = None
    _keys(value, "schema_version mode batch_id observed_at feeds")
    if type(value["schema_version"]) is not int or value["schema_version"] != 1 or value["mode"] != "synthetic_fixture":
        _refuse()
    _identifier(value["batch_id"])
    _timestamp(value["observed_at"])
    feeds = value["feeds"]
    if type(feeds) is not list or not 1 <= len(feeds) <= 8:
        _refuse()
    feed_ids, rows, topics, items = set(), [], {}, []
    for feed in feeds:
        _keys(feed, "feed_id url items")
        feed_id = _identifier(feed["feed_id"])
        if feed_id in feed_ids:
            _refuse()
        feed_ids.add(feed_id)
        feed_url = _fixture_url(feed["url"])
        if type(feed["items"]) is not list or len(feed["items"]) > 64:
            _refuse()
        item_ids = set()
        for item in feed["items"]:
            _check(deadline)
            _keys(item, "item_id url topic declared_owner declared_authority published_at")
            item_id = _identifier(item["item_id"])
            if item_id in item_ids:
                _refuse()
            item_ids.add(item_id)
            canonical = _fixture_url(item["url"])
            topic = item["topic"]
            _keys(topic, "topic_id entity version label")
            topic_id = _identifier(topic["topic_id"])
            declaration = (_identifier(topic["entity"]), _text(topic["version"], 128), _text(topic["label"], 256))
            if topic_id in topics and topics[topic_id] != declaration:
                _refuse()
            topics[topic_id] = declaration
            owner = item["declared_owner"]
            if owner is not None:
                _identifier(owner)
            if item["declared_authority"] not in ("unknown", "claimed_primary", "claimed_secondary"):
                _refuse()
            if item["published_at"] is not None:
                _timestamp(item["published_at"])
            rows.append((value["batch_id"], feed_id, item_id, feed_url, canonical, topic_id,
                         item["url"], owner, item["declared_authority"], item["published_at"]))
            items.append(item)
            if len(rows) > 256:
                _refuse()
    # Only validated, string/node/depth-bounded objects reach the encoder.
    raw = _encode(value) if raw is None else raw
    if len(raw) > MAX_BYTES:
        _refuse()
    for topic_id, declaration in topics.items():
        document = {"topic_id": topic_id, "entity": declaration[0], "version": declaration[1], "label": declaration[2]}
        topics[topic_id] = (*declaration, hashlib.sha256(_encode(document)).hexdigest())
    rows = [(*row, hashlib.sha256(_encode(item)).hexdigest()) for row, item in zip(rows, items)]
    _check(deadline)
    return value, raw, topics, rows


def _ancestors(path):
    path = Path(os.path.abspath(path))
    for parent in reversed((path, *path.parents)):
        info = parent.lstat()
        shared_tmp = info.st_uid == 0 and bool(info.st_mode & stat.S_ISVTX)
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.getuid())
                or (info.st_mode & 0o022 and not shared_tmp)):
            _refuse()
    return path


def _file(path, limit, *, private=True):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit
            or private and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600)):
        _refuse()
    return info


def _read(path, limit, deadline, *, private=False):
    info = _file(path, limit, private=private)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            _refuse()
        chunks, size = [], 0
        while True:
            _check(deadline)
            chunk = os.read(fd, min(65536, limit + 1 - size))
            size += len(chunk)
            if size > limit:
                _refuse()
            if not chunk:
                break
            chunks.append(chunk)
        _check(deadline)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _create(path, raw=b""):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(fd)
    finally:
        os.close(fd)


def _sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _store_files(path):
    _ancestors(path)
    info = path.lstat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        _refuse()
    found = set()
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.name not in FILES:
                _refuse()
            found.add(entry.name)
    if found != FILES:
        _refuse()
    for name in FILES:
        _file(path / name, MAX_DB_BYTES if name == "topics.sqlite3" else 1024)
    if (path / ".lock").stat().st_size != 0:
        _refuse()


@contextmanager
def _locked(path, deadline):
    path = Path(os.path.abspath(path))
    _store_files(path)
    fd = os.open(path / ".lock", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _check(deadline)
        _store_files(path)
        yield path
    except (OSError, sqlite3.Error):
        _refuse()
    finally:
        os.close(fd)


def _connect(path, deadline, *, readonly):
    uri = (path / "topics.sqlite3").as_uri() + ("?mode=ro&immutable=1" if readonly else "?mode=rw")
    conn = sqlite3.connect(uri, uri=True, timeout=0, isolation_level=None)
    conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
    try:
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA temp_store=MEMORY")
        if conn.execute("PRAGMA foreign_keys").fetchone() != (1,):
            _refuse()
        if readonly:
            conn.execute("PRAGMA query_only=ON")
        else:
            if conn.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                _refuse()
            conn.execute("PRAGMA synchronous=EXTRA")
            if conn.execute("PRAGMA synchronous").fetchone() != (3,):
                _refuse()
            page_size = conn.execute("PRAGMA page_size").fetchone()[0]
            conn.execute(f"PRAGMA max_page_count={MAX_DB_BYTES // page_size}")
        _check(deadline)
        return conn
    except BaseException:
        conn.close()
        raise


def _validate_store(path, deadline, *, connection=None):
    owner = _decode(_read(path / "owner.json", 1024, deadline, private=True), deadline)
    _keys(owner, "schema_version store_uuid application_id")
    if (type(owner["schema_version"]) is not int or owner["schema_version"] != 1
            or type(owner["application_id"]) is not int or owner["application_id"] != APP_ID
            or type(owner["store_uuid"]) is not str):
        _refuse()
    try:
        if str(uuid.UUID(owner["store_uuid"], version=4)) != owner["store_uuid"]:
            _refuse()
    except ValueError:
        _refuse()
    # Reject WAL headers without asking SQLite to change modes or recover anything.
    fd = os.open(path / "topics.sqlite3", os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if os.read(fd, 20) != b"SQLite format 3\x00\x10\x00\x01\x01":
            _refuse()
    finally:
        os.close(fd)
    conn = _connect(path, deadline, readonly=True) if connection is None else connection
    try:
        # Bound schema/marker material before fetching it, including corrupt stores.
        if (conn.execute("SELECT count(*), coalesce(sum(length(CAST(type AS BLOB))+length(CAST(name AS BLOB))+length(CAST(tbl_name AS BLOB))+coalesce(length(CAST(sql AS BLOB)),0)),0) FROM sqlite_schema").fetchone()
                != (len(EXPECTED_SCHEMA), sum(len(value) for row in EXPECTED_SCHEMA for value in row if value is not None))):
            _refuse()
        if (conn.execute("PRAGMA application_id").fetchone() != (APP_ID,)
                or conn.execute("PRAGMA user_version").fetchone() != (1,)
                or set(conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema")) != EXPECTED_SCHEMA):
            _refuse()
        count, size = conn.execute("SELECT count(*), coalesce(max(length(CAST(key AS BLOB))+length(CAST(value AS BLOB))),0) FROM meta").fetchone()
        if count != 2 or size > 1024:
            _refuse()
        if dict(conn.execute("SELECT key,value FROM meta")) != {"store_uuid": owner["store_uuid"], "schema_version": "1"}:
            _refuse()
        if (conn.execute("PRAGMA quick_check(1)").fetchall() != [("ok",)]
                or conn.execute("PRAGMA foreign_key_check").fetchone() is not None):
            _refuse()
        _check(deadline)
    finally:
        if connection is None:
            conn.close()
    return owner["store_uuid"]


@contextmanager
def readonly_snapshot(store, *, deadline):
    """One existing-store lease/schema check/immutable connection; never repair."""
    try:
        _check(deadline)
        with _locked(store, deadline) as path:
            conn = _connect(path, deadline, readonly=True)
            try:
                _validate_store(path, deadline, connection=conn)
                yield conn
                _check(deadline)
            finally:
                conn.close()
    except (OSError, sqlite3.Error):
        _refuse()


def init_store(store, *, timeout=60):
    deadline = _deadline(timeout)
    path = Path(os.path.abspath(store))
    try:
        _ancestors(path.parent)
        path.mkdir(mode=0o700, exist_ok=False)
        path.chmod(0o700)
        store_uuid = str(uuid.uuid4())
        _create(path / ".lock")
        _create(path / "owner.json", _encode({"schema_version": 1, "store_uuid": store_uuid, "application_id": APP_ID}))
        _create(path / "topics.sqlite3")
        with _locked(path, deadline):
            conn = _connect(path, deadline, readonly=False)
            try:
                conn.execute("BEGIN IMMEDIATE")
                for sql in SCHEMA:
                    conn.execute(sql)
                conn.execute(f"PRAGMA application_id={APP_ID}")
                conn.execute("PRAGMA user_version=1")
                conn.executemany("INSERT INTO meta VALUES (?,?)", (("store_uuid", store_uuid), ("schema_version", "1")))
                _check(deadline)
                conn.execute("COMMIT")
            finally:
                try:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                finally:
                    conn.close()
            _sync_dir(path)
            _sync_dir(path.parent)
            _validate_store(path, deadline)
        return {**fixed(), "status": "initialized", "counts": dict.fromkeys(TABLES[1:], 0)}
    except (OSError, sqlite3.Error):
        _refuse()


def _producer(deadline):
    return hashlib.sha256(_read(Path(__file__), MAX_BYTES, deadline)).hexdigest()


def _batch_result(row, *, replay):
    if (any(type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value) for value in row[:2])
            or len(row) != 6 or any(type(value) is not int or not 0 <= value <= limit
                                   for value, limit in zip(row[2:], (8, 256, 256, 256)))):
        _refuse()
    return {**fixed(), "status": "replayed" if replay else "ingested", "batch_sha256": row[0],
            "producer_sha256": row[1], "counts": dict(zip(("feeds", "observations", "new_urls", "new_topics"), row[2:]))}


def ingest_batch(store, batch, *, timeout=60):
    deadline = _deadline(timeout)
    value, raw, topics, rows = validate_batch(batch, deadline=deadline)
    raw_hash = hashlib.sha256(raw).hexdigest()
    try:
        with _locked(store, deadline) as path:
            _validate_store(path, deadline)  # ALWAYS read-only before any writable open.
            conn = _connect(path, deadline, readonly=True)
            try:
                previous = conn.execute("SELECT raw_sha256,producer_sha256,feed_count,observation_count,new_url_count,new_topic_count,raw_json FROM batches WHERE batch_id=?", (value["batch_id"],)).fetchone()
                if previous is not None:
                    if previous[0] != raw_hash or previous[-1] != raw:
                        _refuse()
                    return _batch_result(previous[:-1], replay=True)
            finally:
                conn.close()
            producer = _producer(deadline)
            conn = _connect(path, deadline, readonly=False)
            try:
                conn.execute("BEGIN IMMEDIATE")
                new_topics, new_urls = 0, 0
                for topic_id, declaration in topics.items():
                    old = conn.execute("SELECT entity,version,label,declaration_sha256 FROM topics WHERE topic_id=?", (topic_id,)).fetchone()
                    if old is not None and old != declaration:
                        _refuse()
                    if old is None:
                        conn.execute("INSERT INTO topics VALUES (?,?,?,?,?)", (topic_id, *declaration))
                        new_topics += 1
                for canonical in dict.fromkeys(row[4] for row in rows):
                    new_urls += conn.execute("INSERT OR IGNORE INTO urls VALUES (?)", (canonical,)).rowcount
                result_row = (raw_hash, producer, len(value["feeds"]), len(rows), new_urls, new_topics)
                conn.execute("INSERT INTO batches VALUES (?,?,?,?,?,?,?,?,?)", (value["batch_id"], raw_hash, raw, producer, value["observed_at"], *result_row[2:]))
                conn.executemany("INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
                _check(deadline)
                conn.execute("COMMIT")
                _check(deadline)  # A late acknowledgement is uncertain, not permission to reset.
                return _batch_result(result_row, replay=False)
            finally:
                try:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                finally:
                    conn.close()
    except (OSError, sqlite3.Error):
        _refuse()


def ingest_fixture(store, fixture, *, timeout=60):
    deadline = _deadline(timeout)
    try:
        raw = _read(Path(fixture), MAX_BYTES, deadline)
        _check(deadline)
        return ingest_batch(store, raw, timeout=deadline - time.monotonic())
    except OSError:
        _refuse()


def show_store(store, *, timeout=60):
    deadline = _deadline(timeout)
    try:
        with _locked(store, deadline) as path:
            _validate_store(path, deadline)
            conn = _connect(path, deadline, readonly=True)
            try:
                counts = {name: conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in TABLES[1:]}
                _check(deadline)
                return {**fixed(), "status": "observed", "counts": counts}
            finally:
                conn.close()
    except (OSError, sqlite3.Error):
        _refuse()
