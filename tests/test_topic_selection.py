"""F1d isolated synthetic reservations, including real child crash boundaries."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory import topic_ledger as ledger, topic_scoring as scoring, topic_selection as selection

FIXTURES = ROOT / "tests/fixtures/video_factory"
CLI = ROOT / "scripts/select_topic.py"
AS_OF = "2026-11-09T12:00:00Z"
NAMESPACE = "fixture-selection"


class TopicSelectionTest(unittest.TestCase):
    def setUp(self):
        # /tmp/opencode may be group-writable; owned stores require safe ancestors.
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="topic-selection-", dir="/tmp")))
        self.store, self.reservations = self.root / "ledger", self.root / "reservations"
        ledger.init_store(self.store)
        ledger.ingest_fixture(self.store, FIXTURES / "topic_scoring_synthetic.json")
        self.init()

    def init(self, **kwargs):
        return selection.init_store(self.store, self.reservations, namespace=NAMESPACE, **kwargs)

    def context(self, **kwargs):
        return selection.selection_context(self.store, self.reservations, namespace=NAMESPACE,
            as_of=kwargs.pop("as_of", AS_OF), **kwargs)

    def packet(self, index=0, attempt="fixture-selection-attempt"):
        value = json.loads((FIXTURES / "topic_selection_synthetic.json").read_bytes())
        value["binding"] = self.context()["binding"]
        value.update(value["binding"]["orderedslate"][index], attempt_id=attempt)
        return value

    def reserve(self, value=None, **kwargs):
        return selection.reserve_topic(self.store, self.reservations, namespace=NAMESPACE,
            as_of=kwargs.pop("as_of", AS_OF), packet=self.packet() if value is None else value, **kwargs)

    def show(self, attempt="fixture-selection-attempt"):
        return selection.show_reservation(self.store, self.reservations, namespace=NAMESPACE, attempt_id=attempt)

    def snapshot(self, path=None):
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in (path or self.reservations).iterdir()}

    def sql(self, statement, values=()):
        conn = sqlite3.connect(self.reservations / "reservations.sqlite3")
        try:
            rows = conn.execute(statement, values).fetchall()
            conn.commit()
            return rows
        finally:
            conn.close()

    def args(self, command, *extra):
        return [str(CLI), command, "--ledger", str(self.store), "--reservations", str(self.reservations),
                "--namespace", NAMESPACE, *extra]

    def cli(self, command, *extra):
        return subprocess.run([sys.executable, "-S", *self.args(command, *extra)], capture_output=True,
            text=True, timeout=15, env={"PYTHONDONTWRITEBYTECODE": "1"})

    def fixture(self, value):
        path = self.root / "packet.json"
        path.write_bytes(ledger._encode(value))
        return path

    def test_private_exclusive_store_fixed_receipt_and_readonly_replay(self):
        self.assertEqual(selection.FILES, set(self.snapshot()))
        self.assertEqual(0o700, self.reservations.stat().st_mode & 0o777)
        for p in self.reservations.iterdir():
            self.assertEqual(0o600, p.stat().st_mode & 0o777)
        before_ledger = self.snapshot(self.store)
        value = self.packet()
        receipt = self.reserve(value)
        self.assertEqual("reserved_synthetic", receipt["status"])
        for k, v in selection.fixed().items():
            self.assertEqual(v, receipt[k])
        self.assertEqual("fixture-topic-attempt-v1:" + selection._hash(["fixture-topic-attempt-v1", [
            value["binding"]["store_context_sha256"], value["topic_id"], value["attempt_id"]]], float("inf")), receipt["reservation_key"])
        before = self.snapshot()
        original = selection._connect
        def readonly(*args, **kwargs):
            self.assertTrue(kwargs["readonly"])
            return original(*args, **kwargs)
        with patch.object(selection, "_connect", side_effect=readonly), patch.object(scoring, "rank_topics", side_effect=AssertionError("rerank")), patch.object(selection, "_sources", side_effect=AssertionError("current sources")):
            self.assertEqual(receipt, self.reserve(json.dumps(value, indent=2).encode()))
            self.assertEqual(receipt, self.show())
        self.assertEqual(before, self.snapshot())
        self.assertEqual(before_ledger, self.snapshot(self.store))
        with self.assertRaises(ledger.TopicLedgerError):
            self.init()

    def test_same_attempt_changed_payload_or_alternate_topic_conflicts_forever(self):
        value, alternate = self.packet(), self.packet(1)
        self.reserve(value)
        before = self.snapshot()
        for changed in (dict(value, declared_at="2026-11-09T12:00:01Z"), alternate,
                        dict(value, attempt_id="fixture-second-attempt")):
            with self.assertRaises(ledger.TopicLedgerError):
                self.reserve(changed)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(selection._key(value, float("inf")), selection._key(dict(value, declared_at="2026-11-10T00:00:00Z"), float("inf")))
        other = self.packet(1, "fixture-second-attempt")
        self.reserve(other)
        self.assertEqual([(2,)], self.sql("SELECT count(*) FROM reservations"))

    def test_replay_preserves_historical_sources_after_rank_protocol_and_source_changes(self):
        value = self.packet()
        receipt = self.reserve(value)
        batch = json.loads((FIXTURES / "topic_scoring_synthetic.json").read_bytes())
        batch.update(batch_id="fixture-future", observed_at="2026-11-24T00:00:00Z")
        ledger.ingest_batch(self.store, batch)
        before = self.snapshot()
        with patch.dict(selection.PROTOCOL, version="new-protocol"), patch.object(selection, "_sources", side_effect=AssertionError("reattest")), patch.object(scoring, "rank_topics", side_effect=AssertionError("rerank")):
            self.assertEqual(receipt, self.reserve(value))
            self.assertEqual(receipt, self.show())
        self.assertEqual(before, self.snapshot())
        with self.assertRaises(ledger.TopicLedgerError):
            self.reserve(value, as_of="2026-11-10T12:00:00Z")
        old = self.packet(1, "fixture-new")
        batch["batch_id"] = "fixture-later-history"
        ledger.ingest_batch(self.store, batch)
        with self.assertRaises(ledger.TopicLedgerError):
            self.reserve(old)

    def test_binding_exact_fresh_top_five_and_each_field(self):
        value = self.packet()
        ranked = scoring.rank_topics(self.store, as_of=AS_OF)
        self.assertEqual([{k: p[k] for k in ("topic_id", "topic_sha256", "proposal_sha256")} for p in ranked["proposals"]], value["binding"]["orderedslate"])
        for key in value["binding"]:
            bad = deepcopy(value)
            if key == "orderedslate":
                bad["binding"][key].reverse()
            elif key == "sources":
                bad["binding"][key]["topic_selection.py"] = "a" * 64
            else:
                bad["binding"][key] = "a" * 64
            with self.subTest(key=key), self.assertRaises(ledger.TopicLedgerError):
                self.reserve(bad)
        for key in ("topic_id", "topic_sha256", "proposal_sha256"):
            bad = dict(value, **{key: "fixture-topic-f" if key == "topic_id" else "a" * 64})
            with self.assertRaises(ledger.TopicLedgerError):
                self.reserve(bad)
        with patch.dict(selection.PROTOCOL, version="changed"), self.assertRaises(ledger.TopicLedgerError):
            self.reserve(value)

    def test_current_source_changes_invalidate_new_attempt_not_replay(self):
        value = self.packet()
        sources = selection._sources(float("inf"))
        for name in sources:
            with patch.object(selection, "_sources", return_value=dict(sources, **{name: "a" * 64})), self.assertRaises(ledger.TopicLedgerError):
                self.reserve(value)
        receipt = self.reserve(value)
        for name in sources:
            with patch.object(selection, "_sources", return_value=dict(sources, **{name: "a" * 64})):
                self.assertEqual(receipt, self.reserve(value))

    def test_declared_time_and_required_argument_validation_before_io(self):
        value = self.packet()
        for bad in (None, True, AS_OF + " ", "2026-02-30T00:00:00Z", "2026-11-09T12:00:00+00:00"):
            with patch.object(selection, "_locked", side_effect=AssertionError("IO")), self.assertRaises(ledger.TopicLedgerError):
                self.context(as_of=bad)
            with self.assertRaises(ledger.TopicLedgerError):
                self.reserve(dict(value, declared_at=bad))
        with self.assertRaises(ledger.TopicLedgerError):
            self.reserve(dict(value, declared_at="2026-11-09T11:59:59Z"))
        for timeout in (0, -1, 61, True, "60", float("nan"), float("inf")):
            with patch.object(selection, "_locked", side_effect=AssertionError("IO")), self.assertRaises(ledger.TopicLedgerError):
                self.context(timeout=timeout)
        with self.assertRaises(TypeError):
            selection.selection_context(self.store, self.reservations, namespace=NAMESPACE)

    def test_packet_closed_fields_types_and_duplicate_keys(self):
        value = self.packet()
        for level in ("root", "binding", "proposal", "sources"):
            target = value if level == "root" else value["binding"]["orderedslate"][0] if level == "proposal" else value["binding"]["sources"] if level == "sources" else value["binding"]
            for key in [*target, "private_extra"]:
                bad = deepcopy(value)
                dest = bad if level == "root" else bad["binding"]["orderedslate"][0] if level == "proposal" else bad["binding"]["sources"] if level == "sources" else bad["binding"]
                if key in dest:
                    del dest[key]
                else:
                    dest[key] = "PRIVATE-SENTINEL"
                with self.subTest(level=level, key=key), self.assertRaises(ledger.TopicLedgerError):
                    self.reserve(bad)
        for key, bad in (("schema_version", True), ("mode", "live"), ("intent", "approve"), ("attempt_id", "real-attempt"), ("binding", [])):
            with self.assertRaises(ledger.TopicLedgerError):
                self.reserve(dict(value, **{key: bad}))
        raw = ledger._encode(value)
        for field in (b'"intent":"select"', b'"schema_version":1', b'"topic_id":"fixture-topic-a"'):
            with self.assertRaises(ledger.TopicLedgerError):
                self.reserve(raw.replace(field, field + b"," + field, 1))
        for bad in (b"\xff", b"{}", b"[" * 10 + b"]" * 10, b'{"x":NaN}'):
            with self.assertRaises(ledger.TopicLedgerError):
                self.reserve(bad)

    def test_object_and_fixture_bounds_before_encoder_or_rank(self):
        value = self.packet()
        with patch.object(ledger, "_encode", side_effect=AssertionError("encoder")), patch.object(scoring, "rank_topics", side_effect=AssertionError("rank")):
            for bad in (dict(value, extra="x" * 2049), dict(value, extra=[0] * 257),
                        dict(value, extra=2**63), b" " * (ledger.MAX_BYTES + 1)):
                with self.assertRaises(ledger.TopicLedgerError):
                    self.reserve(bad)
        fixture = self.fixture(value)
        fifo, symlink, alias = (self.root / name for name in ("fifo", "symlink", "alias"))
        os.mkfifo(fifo)
        symlink.symlink_to(fixture)
        os.link(fixture, alias)
        for path in (fifo, symlink, alias, fixture, self.store):
            with patch.object(os, "open", side_effect=AssertionError("unsafe open")), self.assertRaises(ledger.TopicLedgerError):
                selection.reserve_topic(self.store, self.reservations, namespace=NAMESPACE, as_of=AS_OF, fixture=path)
        for kwargs in ({}, {"fixture": fixture, "packet": value}):
            with self.assertRaises(ledger.TopicLedgerError):
                selection.reserve_topic(self.store, self.reservations, namespace=NAMESPACE, as_of=AS_OF, **kwargs)

    def test_all_stored_history_validated_including_nonrequested_rows_and_forged_flags(self):
        value, other = self.packet(), self.packet(1, "fixture-other")
        self.reserve(value)
        self.reserve(other)
        original_db = (self.reservations / "reservations.sqlite3").read_bytes()
        mutations = [("UPDATE reservations SET payload_sha256='bad' WHERE attempt_id=?", (other["attempt_id"],)),
            ("UPDATE reservations SET topic_id='fixture-forged' WHERE attempt_id=?", (other["attempt_id"],)),
            ("UPDATE reservations SET reservation_key='bad' WHERE attempt_id=?", (other["attempt_id"],)),
            ("UPDATE reservations SET as_of='2026-11-10T00:00:00Z' WHERE attempt_id=?", (other["attempt_id"],)),
            ("UPDATE reservations SET receipt_json=? WHERE attempt_id=?", (b'{"live_verified":true}', other["attempt_id"]))]
        for statement, args in mutations:
            self.sql(statement, args)
            before = self.snapshot()
            with self.assertRaises(ledger.TopicLedgerError):
                self.reserve(value)
            with self.assertRaises(ledger.TopicLedgerError):
                self.show()
            self.assertEqual(before, self.snapshot())
            (self.reservations / "reservations.sqlite3").write_bytes(original_db)
        receipt = self.show("fixture-other")
        receipt["live_verified"] = True
        receipt["generation"] = True
        receipt["receipt_sha256"] = selection._hash({k: v for k, v in receipt.items() if k != "receipt_sha256"}, float("inf"))
        self.sql("UPDATE reservations SET receipt_sha256=?, receipt_json=? WHERE attempt_id=?", (receipt["receipt_sha256"], ledger._encode(receipt), "fixture-other"))
        with self.assertRaises(ledger.TopicLedgerError):
            self.show()

    def test_sql_first_row_and_byte_limits_before_blob_fetch_encoding(self):
        self.reserve()
        owner = json.loads((self.reservations / "owner.json").read_bytes())
        conn = selection._connect(self.reservations, time.monotonic() + 10, readonly=True)
        try:
            for constant, limit in (("MAX_RECORDS", 2), ("MAX_BYTES", 1)):
                with patch.object(selection, constant, limit), patch.object(ledger, "_encode", side_effect=AssertionError("encoder")), self.assertRaises(ledger.TopicLedgerError):
                    selection._history(conn, owner, time.monotonic() + 10)
        finally:
            conn.close()
        next_packet = self.packet(1, "fixture-other")
        with patch.object(selection, "MAX_RECORDS", 3), self.assertRaises(ledger.TopicLedgerError):
            self.reserve(next_packet)
        self.sql("UPDATE reservations SET payload_json=zeroblob(?)", (ledger.MAX_BYTES + 1,))
        with self.assertRaises(ledger.TopicLedgerError):
            self.show()

    def test_database_size_and_growth_caps(self):
        size = (self.reservations / "reservations.sqlite3").stat().st_size
        conn = selection._connect(self.reservations, time.monotonic() + 10, readonly=False)
        try:
            self.assertEqual(ledger.MAX_DB_BYTES, conn.execute("PRAGMA max_page_count").fetchone()[0] * conn.execute("PRAGMA page_size").fetchone()[0])
            self.assertGreaterEqual(ledger.MAX_DB_BYTES, size)
        finally:
            conn.close()
        with (self.reservations / "reservations.sqlite3").open("r+b") as stream:
            stream.truncate(ledger.MAX_DB_BYTES + 1)
        with patch.object(selection, "_connect", side_effect=AssertionError("DB opened")), self.assertRaises(ledger.TopicLedgerError):
            self.context()

    def test_actual_row_and_materialization_byte_bounds_refuse_before_encoding(self):
        owner = json.loads((self.reservations / "owner.json").read_bytes())
        original_db = (self.reservations / "reservations.sqlite3").read_bytes()
        self.sql("WITH RECURSIVE n(x) AS (VALUES(1) UNION ALL SELECT x+1 FROM n WHERE x<4095) INSERT INTO reservations SELECT 'fixture-a-'||x,'fixture-t-'||x,'fixture-k-'||x,'bad',x'00','bad',x'00','bad' FROM n")
        conn = selection._connect(self.reservations, time.monotonic() + 10, readonly=True)
        try:
            with patch.object(ledger, "_encode", side_effect=AssertionError("encoder")), self.assertRaises(ledger.TopicLedgerError):
                selection._history(conn, owner, time.monotonic() + 10)
        finally:
            conn.close()
        (self.reservations / "reservations.sqlite3").write_bytes(original_db)
        self.sql("INSERT INTO reservations VALUES ('fixture-a','fixture-t','fixture-k','bad',zeroblob(?),'bad',x'00','bad')", (selection.MAX_BYTES + 1,))
        conn = selection._connect(self.reservations, time.monotonic() + 10, readonly=True)
        try:
            with patch.object(ledger, "_encode", side_effect=AssertionError("encoder")), self.assertRaises(ledger.TopicLedgerError):
                selection._history(conn, owner, time.monotonic() + 10)
        finally:
            conn.close()

    def test_disjoint_paths_refuse_before_creation(self):
        before = self.snapshot(self.store)
        for store, reservations in ((self.store, self.store), (self.store, self.store / "nested"), (self.store / "nested", self.store), (self.root / "new", self.root / "new" / "child")):
            with patch.object(ledger, "_create", side_effect=AssertionError("created")), self.assertRaises(ledger.TopicLedgerError):
                selection.init_store(store, reservations, namespace=NAMESPACE)
        self.assertEqual(before, self.snapshot(self.store))
        self.assertFalse((self.root / "new").exists())

    def test_copied_moved_store_wrong_namespace_ledger_path_and_uuid_refuse(self):
        value = self.packet()
        self.reserve(value)
        original = self.reservations
        copied = self.root / "copied"
        shutil.copytree(original, copied)
        self.reservations = copied
        with self.assertRaises(ledger.TopicLedgerError):
            self.reserve(value)
        self.reservations = original
        for namespace in ("fixture-other", "real-namespace"):
            with self.assertRaises(ledger.TopicLedgerError):
                selection.show_reservation(self.store, original, namespace=namespace, attempt_id=value["attempt_id"])
        moved = self.root / "moved"
        original.rename(moved)
        self.reservations = moved
        with self.assertRaises(ledger.TopicLedgerError):
            self.show()
        moved.rename(original)
        self.reservations = original
        ledger_copy = self.root / "ledger-copy"
        shutil.copytree(self.store, ledger_copy)
        with self.assertRaises(ledger.TopicLedgerError):
            selection.show_reservation(ledger_copy, original, namespace=NAMESPACE, attempt_id=value["attempt_id"])
        saved = self.root / "saved-ledger"
        self.store.rename(saved)
        ledger.init_store(self.store)
        with self.assertRaises(ledger.TopicLedgerError):
            self.show()

    def test_unsafe_files_links_modes_ancestors_and_missing_files(self):
        for name in selection.FILES:
            p = self.reservations / name
            p.chmod(0o644)
            with self.assertRaises(ledger.TopicLedgerError):
                self.context()
            p.chmod(0o600)
            alias = self.root / "alias"
            os.link(p, alias)
            with self.assertRaises(ledger.TopicLedgerError):
                self.context()
            alias.unlink()
            saved = self.root / "saved"
            p.rename(saved)
            with self.assertRaises(ledger.TopicLedgerError):
                self.context()
            p.symlink_to(saved)
            with self.assertRaises(ledger.TopicLedgerError):
                self.context()
            p.unlink()
            saved.rename(p)
        self.reservations.chmod(0o755)
        with self.assertRaises(ledger.TopicLedgerError):
            self.context()
        self.reservations.chmod(0o700)
        self.root.chmod(0o770)
        with self.assertRaises(ledger.TopicLedgerError):
            self.context()
        self.root.chmod(0o700)
        with patch.object(os, "getuid", return_value=os.getuid() + 1), self.assertRaises(ledger.TopicLedgerError):
            self.context()

    def test_extra_journal_wal_shm_and_wal_header_refuse_without_recovery(self):
        for name in ("extra", "reservations.sqlite3-journal", "reservations.sqlite3-wal", "reservations.sqlite3-shm"):
            path = self.reservations / name
            path.write_bytes(b"preserved synthetic survivor")
            before = self.snapshot()
            with patch.object(selection, "_connect", side_effect=AssertionError("DB reached")), self.assertRaises(ledger.TopicLedgerError):
                self.context()
            self.assertEqual(before, self.snapshot())
            path.unlink()
        with (self.reservations / "reservations.sqlite3").open("r+b") as stream:
            stream.seek(18)
            stream.write(b"\x02\x02")
        with patch.object(selection, "_connect", side_effect=AssertionError("DB reached")), self.assertRaises(ledger.TopicLedgerError):
            self.context()

    def test_foreign_schemas_meta_owner_and_db_refuse_readonly(self):
        original_db = (self.reservations / "reservations.sqlite3").read_bytes()
        for sql in ("PRAGMA application_id=1", "PRAGMA user_version=2", "UPDATE meta SET value='wrong'",
                    "CREATE TABLE foreign_table(x)", "CREATE VIEW v AS SELECT * FROM meta",
                    "CREATE INDEX idx ON reservations(payload_sha256)",
                    "CREATE TRIGGER t AFTER INSERT ON reservations BEGIN DELETE FROM meta; END"):
            self.sql(sql)
            before = self.snapshot()
            original = selection._connect
            def readonly(*args, **kwargs):
                self.assertTrue(kwargs["readonly"])
                return original(*args, **kwargs)
            with patch.object(selection, "_connect", side_effect=readonly), self.assertRaises(ledger.TopicLedgerError):
                self.context()
            self.assertEqual(before, self.snapshot())
            (self.reservations / "reservations.sqlite3").write_bytes(original_db)
        marker = self.reservations / "owner.json"
        original = marker.read_bytes()
        for raw in (b"{}", b"{", ledger._encode(dict(json.loads(original), store_uuid="bad"))):
            marker.write_bytes(raw)
            with self.assertRaises(ledger.TopicLedgerError):
                self.context()
        marker.write_bytes(original)

    def test_ledger_corruption_refuses_new_reservation_but_not_historical_replay(self):
        value, new = self.packet(), self.packet(1, "fixture-new")
        receipt = self.reserve(value)
        conn = sqlite3.connect(self.store / "topics.sqlite3")
        conn.execute("UPDATE observations SET item_sha256='bad'")
        conn.commit()
        conn.close()
        self.assertEqual(receipt, self.reserve(value))
        with self.assertRaises(ledger.TopicLedgerError):
            self.reserve(new)

    def test_no_write_transaction_during_ranking_and_explicit_extra_delete(self):
        value = self.packet()
        opened, statements = [], []
        original_connect, original_rank = selection._connect, scoring.rank_topics
        def connect(*args, **kwargs):
            conn = original_connect(*args, **kwargs)
            if not kwargs["readonly"]:
                self.assertEqual(("delete",), conn.execute("PRAGMA journal_mode").fetchone())
                self.assertEqual((3,), conn.execute("PRAGMA synchronous").fetchone())
                self.assertEqual((1,), conn.execute("PRAGMA foreign_keys").fetchone())
                self.assertIsNone(conn.isolation_level)
            conn.set_trace_callback(statements.append)
            opened.append(conn)
            return conn
        def rank(*args, **kwargs):
            self.assertNotIn("BEGIN IMMEDIATE", statements)
            return original_rank(*args, **kwargs)
        with patch.object(selection, "_connect", side_effect=connect), patch.object(scoring, "rank_topics", side_effect=rank):
            self.reserve(value)
        self.assertEqual(1, statements.count("BEGIN IMMEDIATE"))
        self.assertEqual(1, statements.count("COMMIT"))
        for conn in opened:
            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")

    def test_rollback_failure_always_closes_init_and_reserve_connections(self):
        value, original = self.packet(), selection._connect
        for operation in ("init", "reserve"):
            closed, opened = [], []
            class Failing:
                def __init__(self, conn):
                    self.conn = conn
                    opened.append(conn)
                def __getattr__(self, name):
                    return getattr(self.conn, name)
                def execute(self, sql, *args):
                    if sql == "ROLLBACK":
                        raise sqlite3.OperationalError("rollback")
                    result = self.conn.execute(sql, *args)
                    if sql.startswith(("CREATE TABLE meta", "INSERT INTO reservations")):
                        raise sqlite3.OperationalError("write")
                    return result
                def close(self):
                    closed.append(True)
                    self.conn.close()
            def connect(*args, **kwargs):
                conn = original(*args, **kwargs)
                return conn if kwargs["readonly"] else Failing(conn)
            with patch.object(selection, "_connect", side_effect=connect), self.assertRaises(ledger.TopicLedgerError):
                if operation == "init":
                    selection.init_store(self.store, self.root / "interrupted", namespace=NAMESPACE)
                else:
                    self.reserve(value)
            self.assertEqual([True], closed)
            for conn in opened:
                with self.assertRaises(sqlite3.ProgrammingError):
                    conn.execute("SELECT 1")
        self.assertEqual("reserved_synthetic", self.reserve(value)["status"])
        with self.assertRaises(ledger.TopicLedgerError):
            selection.init_store(self.store, self.root / "interrupted", namespace=NAMESPACE)

    def test_shared_deadline_remaining_rank_and_uncertain_commit_exact_replay(self):
        value = self.packet()
        clock = [100.0]
        original_packet = selection._packet
        def parse(*args):
            result = original_packet(*args)
            clock[0] += 10
            return result
        with patch.object(time, "monotonic", side_effect=lambda: clock[0]), patch.object(selection, "_packet", side_effect=parse), patch.object(scoring, "rank_topics", wraps=scoring.rank_topics) as rank:
            self.reserve(value, timeout=30)
        self.assertEqual(20, rank.call_args.kwargs["timeout"])
        other = self.packet(1, "fixture-other")
        original, committed = selection._connect, [False]
        class Late:
            def __init__(self, conn):
                self.conn = conn
            def __getattr__(self, name):
                return getattr(self.conn, name)
            def execute(self, sql, *args):
                result = self.conn.execute(sql, *args)
                if sql == "COMMIT":
                    committed[0] = True
                return result
        def connect(*args, **kwargs):
            conn = original(*args, **kwargs)
            return conn if kwargs["readonly"] else Late(conn)
        check = ledger._check
        def expire(deadline):
            check(0 if committed[0] else deadline)
        with patch.object(selection, "_connect", side_effect=connect), patch.object(ledger, "_check", side_effect=expire), self.assertRaises(ledger.TopicLedgerError):
            self.reserve(other)
        self.assertTrue(committed[0])
        self.assertEqual(self.show("fixture-other"), self.reserve(other))

    def test_late_readonly_connection_close_refuses_replay_and_show_without_writes(self):
        value = self.packet()
        self.reserve(value)
        before, ledger_before = self.snapshot(), self.snapshot(self.store)
        original = selection._connect
        for operation in (lambda: self.reserve(value, timeout=30), self.show):
            clock, closed = [100.0], []

            class LateClose:
                def __init__(self, conn):
                    self.conn = conn

                def __getattr__(self, name):
                    return getattr(self.conn, name)

                def close(self):
                    self.conn.close()
                    closed.append(True)
                    clock[0] = 200.0

            def connect(*args, **kwargs):
                self.assertTrue(kwargs["readonly"])
                return LateClose(original(*args, **kwargs))

            with patch.object(time, "monotonic", side_effect=lambda: clock[0]), \
                    patch.object(selection, "_connect", side_effect=connect), \
                    patch.object(scoring, "rank_topics", side_effect=AssertionError("historical rerank forbidden")), \
                    self.assertRaises(ledger.TopicLedgerError):
                operation()
            self.assertEqual([True], closed)
            self.assertEqual(before, self.snapshot())
            self.assertEqual(ledger_before, self.snapshot(self.store))
        self.assertEqual("reserved_synthetic", self.reserve(value)["status"])

    def test_expiry_in_parse_preflight_rank_sources_and_hash_preserves_store(self):
        value = self.packet()
        before = self.snapshot()
        for owner, name in ((selection, "_packet"), (selection, "_owner"), (selection, "_history"),
                            (scoring, "rank_topics"), (selection, "_sources"), (selection, "_receipt")):
            clock = [100.0]
            original = getattr(owner, name)
            def expired(*args, **kwargs):
                result = original(*args, **kwargs)
                clock[0] = 200.0
                return result
            with self.subTest(step=name), patch.object(time, "monotonic", side_effect=lambda: clock[0]), patch.object(owner, name, side_effect=expired), self.assertRaises(ledger.TopicLedgerError):
                self.reserve(value, timeout=30)
            self.assertEqual(before, self.snapshot())
        self.assertEqual("reserved_synthetic", self.reserve(value)["status"])

    def test_snapshot_current_at_acquisition_not_frozen_through_commit(self):
        value = self.packet()
        original = scoring.rank_topics
        def rank_then_ingest(*args, **kwargs):
            result = original(*args, **kwargs)
            batch = json.loads((FIXTURES / "topic_scoring_synthetic.json").read_bytes())
            batch["batch_id"] = "fixture-after-snapshot"
            ledger.ingest_batch(self.store, batch)
            return result
        with patch.object(scoring, "rank_topics", side_effect=rank_then_ingest):
            receipt = self.reserve(value)
        self.assertEqual(receipt, self.reserve(value))
        self.assertEqual("current_acquired_once_not_frozen_through_commit", selection.PROTOCOL["snapshot"])

    def test_output_only_fixture_ids_hashes_fixed_enums_no_timestamps_prose_paths(self):
        value = self.packet()
        output = json.dumps([self.context(), self.reserve(value), self.show()])
        for private in (AS_OF, "declared_at", str(self.root), "Synthetic A", "coverage.example", "fixture-owner", json.dumps(NAMESPACE), "ledger_uuid", "store_uuid"):
            self.assertNotIn(private, output)
        self.assertNotIn("binding", self.show())

    def test_site_disabled_cli_all_commands_and_private_errors(self):
        value = self.packet()
        path = self.fixture(value)
        extra = ("--as-of", AS_OF, "--fixture", str(path))
        context = self.cli("context", "--as-of", AS_OF)
        self.assertEqual(0, context.returncode, context.stderr)
        self.assertEqual(self.context(), json.loads(context.stdout))
        result = self.cli("reserve", *extra)
        self.assertEqual(0, result.returncode, result.stderr)
        before = self.snapshot()
        self.assertEqual(result.stdout, self.cli("reserve", *extra).stdout)
        self.assertEqual(result.stdout, self.cli("show", "--attempt-id", value["attempt_id"]).stdout)
        self.assertEqual(before, self.snapshot())
        for command, args in (("context", ()), ("reserve", ("--as-of", "PRIVATE-SENTINEL", "--fixture", str(path))),
                              ("reserve", (*extra, "--publish")), ("show", ("--attempt-id", "PRIVATE-SENTINEL"))):
            result = self.cli(command, *args)
            self.assertEqual(2, result.returncode)
            self.assertNotIn("PRIVATE-SENTINEL", result.stdout + result.stderr)
            self.assertEqual(1, len((result.stdout + result.stderr).splitlines()))

    def child(self, script, *args):
        process = subprocess.Popen([sys.executable, "-S", "-c", script, str(ROOT / "video-factory/app"), *map(str, args)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={"PYTHONDONTWRITEBYTECODE": "1"})
        def cleanup():
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=10)
        self.addCleanup(cleanup)
        return process

    def ready(self, process):
        readable, _, _ = select.select([process.stdout], [], [], 10)
        self.assertTrue(readable, "child readiness timeout")
        self.assertEqual("READY\n", process.stdout.readline())

    def test_real_nonblocking_reservation_and_ledger_lock_contention(self):
        script = """
import sys,fcntl
from pathlib import Path
fd=open(Path(sys.argv[2])/'.lock','r+')
fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
print('READY',flush=True)
sys.stdin.readline()
"""
        value = self.packet()
        for store in (self.reservations, self.store):
            process = self.child(script, store)
            self.ready(process)
            before = self.snapshot()
            start = time.monotonic()
            with self.assertRaises(ledger.TopicLedgerError):
                self.reserve(value)
            self.assertLess(time.monotonic() - start, 2)
            self.assertEqual(before, self.snapshot())
            process.communicate("release\n", timeout=10)

    def test_real_concurrent_same_attempt_and_alternate_topic_attempt_one_row(self):
        script = """
import sys,json
sys.path.insert(0,sys.argv[1])
from video_factory import topic_selection as s
print('READY',flush=True)
sys.stdin.readline()
try:
    result=s.reserve_topic(sys.argv[2],sys.argv[3],namespace='fixture-selection',as_of='2026-11-09T12:00:00Z',fixture=sys.argv[4])
    print(json.dumps(result),flush=True)
except ValueError: print('REFUSED',flush=True)
"""
        value = self.packet()
        path = self.fixture(value)
        children = [self.child(script, self.store, self.reservations, path) for _ in range(2)]
        for child in children:
            self.ready(child)
        for child in children:
            child.stdin.write("go\n")
            child.stdin.flush()
        outputs = [child.communicate(timeout=15)[0].strip() for child in children]
        self.assertTrue(any(output != "REFUSED" for output in outputs))
        self.assertEqual([(1,)], self.sql("SELECT count(*) FROM reservations"))
        self.assertEqual(self.show(), self.reserve(value))
        alternate = self.packet(1)
        path = self.fixture(alternate)
        child = self.child(script, self.store, self.reservations, path)
        self.ready(child)
        self.assertEqual("REFUSED", child.communicate("go\n", timeout=15)[0].strip())
        self.assertEqual([(1,)], self.sql("SELECT count(*) FROM reservations"))

    def test_competing_same_attempt_different_topics_and_same_topic_different_attempts(self):
        script = """
import sys,json
sys.path.insert(0,sys.argv[1])
from video_factory import topic_selection as s
print('READY',flush=True)
sys.stdin.readline()
try:
    print(json.dumps(s.reserve_topic(sys.argv[2],sys.argv[3],namespace='fixture-selection',as_of='2026-11-09T12:00:00Z',fixture=sys.argv[4])),flush=True)
except ValueError: print('REFUSED',flush=True)
"""
        for case in ("different-topic", "different-attempt"):
            self.reservations = self.root / case
            self.init()
            first = self.packet()
            second = self.packet(1) if case == "different-topic" else dict(first, attempt_id="fixture-other")
            paths = [self.root / (case + str(i) + ".json") for i in range(2)]
            for path, value in zip(paths, (first, second)):
                path.write_bytes(ledger._encode(value))
            children = [self.child(script, self.store, self.reservations, path) for path in paths]
            for child in children:
                self.ready(child)
            for child in children:
                child.stdin.write("go\n")
                child.stdin.flush()
            outputs = [child.communicate(timeout=15)[0].strip() for child in children]
            self.assertEqual(1, sum(output != "REFUSED" for output in outputs))
            self.assertEqual([(1,)], self.sql("SELECT count(*) FROM reservations"))
            winner = first if outputs[0] != "REFUSED" else second
            loser = second if outputs[0] != "REFUSED" else first
            self.assertEqual(json.loads(next(o for o in outputs if o != "REFUSED")), self.reserve(winner))
            with self.assertRaises(ledger.TopicLedgerError):
                self.reserve(loser)

    def test_actual_owned_child_sigkill_precommit_preserves_journal_postcommit_replays(self):
        script = """
import sys
sys.path.insert(0,sys.argv[1])
from video_factory import topic_selection as s
original=s._connect
class Boundary:
    def __init__(self,conn): self.conn=conn
    def __getattr__(self,n): return getattr(self.conn,n)
    def execute(self,sql,*args):
        if sql=='COMMIT' and sys.argv[5]=='before':
            print('READY',flush=True); sys.stdin.readline()
        result=self.conn.execute(sql,*args)
        if sql=='COMMIT' and sys.argv[5]=='after':
            print('READY',flush=True); sys.stdin.readline()
        return result
def connect(*args,**kwargs):
    conn=original(*args,**kwargs)
    return conn if kwargs['readonly'] else Boundary(conn)
s._connect=connect
s.reserve_topic(sys.argv[2],sys.argv[3],namespace='fixture-selection',as_of='2026-11-09T12:00:00Z',fixture=sys.argv[4])
"""
        value = self.packet()
        for boundary in ("before", "after"):
            if boundary == "after":
                self.reservations = self.root / "after-store"
                self.init()
                value = self.packet()
            path = self.fixture(value)
            child = self.child(script, self.store, self.reservations, path, boundary)
            self.ready(child)
            child.kill()
            child.communicate(timeout=10)
            self.assertEqual(-9, child.returncode)
            before = self.snapshot()
            if boundary == "before":
                self.assertIn("reservations.sqlite3-journal", before)
                with self.assertRaises(ledger.TopicLedgerError):
                    self.reserve(value)
                with self.assertRaises(ledger.TopicLedgerError):
                    self.show()
            else:
                self.assertNotIn("reservations.sqlite3-journal", before)
                self.assertEqual(self.show(), self.reserve(value))
                self.assertEqual([(1,)], self.sql("SELECT count(*) FROM reservations"))
            self.assertEqual(before, self.snapshot())

    def test_audited_site_disabled_replay_has_no_writable_sqlite_or_external_access(self):
        value = self.packet()
        self.reserve(value)
        path = self.fixture(value)
        before, ledger_before = self.snapshot(), self.snapshot(self.store)
        script = """
import sys,os,runpy
cli,store,reservations,packet=sys.argv[1:]
def audit(event,args):
    if event.startswith(('socket.','subprocess.','os.exec','os.spawn')) or event in ('os.system','os.fork','os.posix_spawn','os.remove','os.rename','os.mkdir','os.link','os.symlink'):
        raise AssertionError('external activity or mutation')
    if event in ('open','os.listdir','os.scandir') and isinstance(args[0],(str,bytes,os.PathLike)):
        value=os.fsdecode(args[0])
        if any(s in value for s in ('/data/','/jobs/','/etc/n8n','/run/video-factory','credentials','delivery.json','.env','database.sqlite')):
            raise AssertionError('private access')
        if event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|os.O_WRONLY):
            raise AssertionError('write open')
    if event=='sqlite3.connect': assert 'mode=ro&immutable=1' in str(args[0])
sys.addaudithook(audit)
sys.argv=[cli,'reserve','--ledger',store,'--reservations',reservations,'--namespace','fixture-selection','--as-of','2026-11-09T12:00:00Z','--fixture',packet]
try: runpy.run_path(cli,run_name='__main__')
except SystemExit as exc: assert exc.code==0
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','video_factory.server','video_factory.state','video_factory.stages.research'))
"""
        result = subprocess.run([sys.executable, "-S", "-c", script, str(CLI), str(self.store), str(self.reservations), str(path)],
            capture_output=True, text=True, timeout=15, env={"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(self.show(), json.loads(result.stdout))
        self.assertEqual(before, self.snapshot())
        self.assertEqual(ledger_before, self.snapshot(self.store))

    def test_audited_site_disabled_init_context_reserve_show_write_only_owned_store(self):
        self.reservations = self.root / "audited-store"
        script = """
import sys,os,runpy
from pathlib import Path
cli,store,reservations,command,*extra=sys.argv[1:]
root=Path(reservations)
def audit(event,args):
    if event.startswith(('socket.','subprocess.','os.exec','os.spawn')) or event in ('os.system','os.fork','os.posix_spawn','os.remove','os.rename','os.link','os.symlink'):
        raise AssertionError('external activity')
    if event=='os.mkdir': assert Path(args[0])==root
    if event in ('open','os.listdir','os.scandir') and isinstance(args[0],(str,bytes,os.PathLike)):
        value=os.fsdecode(args[0])
        assert not any(s in value for s in ('/data/','/jobs/','/etc/n8n','/run/video-factory','credentials','delivery.json','.env','database.sqlite'))
        if event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|os.O_WRONLY):
            assert Path(value).parent==root and Path(value).name in ('owner.json','.lock','reservations.sqlite3')
    if event=='sqlite3.connect':
        uri=str(args[0])
        assert ('mode=ro&immutable=1' in uri or uri==(root/'reservations.sqlite3').as_uri()+'?mode=rw')
sys.addaudithook(audit)
sys.argv=[cli,command,'--ledger',store,'--reservations',reservations,'--namespace','fixture-selection',*extra]
try: runpy.run_path(cli,run_name='__main__')
except SystemExit as exc: assert exc.code==0
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','video_factory.server','video_factory.state','video_factory.stages.research'))
"""
        def audited(command, *extra):
            result = subprocess.run([sys.executable, "-S", "-c", script, str(CLI), str(self.store), str(self.reservations), command, *extra],
                capture_output=True, text=True, timeout=15, env={"PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(0, result.returncode, result.stderr)
            return json.loads(result.stdout)
        ledger_before = self.snapshot(self.store)
        self.assertEqual("initialized", audited("init")["status"])
        context = audited("context", "--as-of", AS_OF)
        value = json.loads((FIXTURES / "topic_selection_synthetic.json").read_bytes())
        value.update(binding=context["binding"], **context["binding"]["orderedslate"][0])
        path = self.fixture(value)
        receipt = audited("reserve", "--as-of", AS_OF, "--fixture", str(path))
        self.assertEqual("reserved_synthetic", receipt["status"])
        self.assertEqual(receipt, audited("show", "--attempt-id", value["attempt_id"]))
        self.assertEqual(ledger_before, self.snapshot(self.store))


if __name__ == "__main__":
    unittest.main()
