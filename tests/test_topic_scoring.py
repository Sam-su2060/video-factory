"""Frozen F1b synthetic coverage: SQLite integrity, budgets and private CLI."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import selectors
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory import topic_ledger as ledger, topic_scoring as scoring

FIXTURE = ROOT / "tests/fixtures/video_factory/topic_scoring_synthetic.json"
CLI = ROOT / "scripts/scout_topics.py"
AS_OF = "2026-11-09T12:00:00Z"


def packet():
    return json.loads(FIXTURE.read_bytes())


def single():
    value = packet()
    value["feeds"][0]["items"] = value["feeds"][0]["items"][:1]
    return value


class TopicScoringTest(unittest.TestCase):
    def setUp(self):
        # Keep the existing safe-ancestor policy; shared scratch is group writable.
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="topic-scoring-", dir="/tmp")))
        self.store = self.root / "store"
        ledger.init_store(self.store)

    def ingest(self, value=None):
        return ledger.ingest_batch(self.store, packet() if value is None else value)

    def rank(self, **kwargs):
        return scoring.rank_topics(self.store, as_of=kwargs.pop("as_of", AS_OF), **kwargs)

    def snapshot(self):
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.store.iterdir()}

    def sql(self, sql, parameters=()):
        conn = sqlite3.connect(self.store / "topics.sqlite3")
        try:
            result = conn.execute(sql, parameters).fetchall()
            conn.commit()
            return result
        finally:
            conn.close()

    def cli(self, *extra):
        return subprocess.run([sys.executable, "-S", str(CLI), "rank", "--store", str(self.store), *extra],
                              capture_output=True, text=True, timeout=15, env={"PYTHONDONTWRITEBYTECODE": "1"})

    def test_frozen_fixture_top_five_ties_and_integer_scores(self):
        self.ingest()
        result = self.rank()
        self.assertEqual("synthetic-coverage-v1", result["rubric"])
        self.assertEqual(["fixture-topic-" + c for c in "abcde"], [p["topic_id"] for p in result["proposals"]])
        self.assertEqual([30, 30, 20, 10, 0], [p["score"] for p in result["proposals"]])
        self.assertTrue(all(type(p["score"]) is int for p in result["proposals"]))
        self.assertEqual(result, self.rank())

    def test_empty_and_future_only_topics_absent(self):
        self.assertEqual([], self.rank()["proposals"])
        self.ingest()
        result = self.rank(as_of="2026-11-09T11:59:59Z")
        self.assertEqual([], result["proposals"])

    def test_asof_is_required_strict_utc_before_io(self):
        for value in (None, 1, True, "", AS_OF + " ", "2026-02-30T00:00:00Z", "2026-11-09T12:00:00+00:00", "2026-11-09T12:00:00.0Z", "２０２６-11-09T12:00:00Z"):
            with self.subTest(value=value), patch.object(ledger, "readonly_snapshot", side_effect=AssertionError("IO")), self.assertRaises(ledger.TopicLedgerError):
                self.rank(as_of=value)
        with self.assertRaises(TypeError):
            scoring.rank_topics(self.store)

    def test_timeout_validation_before_io(self):
        for timeout in (0, -1, 61, True, "60", float("nan"), float("inf")):
            with patch.object(ledger, "readonly_snapshot", side_effect=AssertionError("IO")), self.assertRaises(ledger.TopicLedgerError):
                self.rank(timeout=timeout)

    def test_primary_and_secondary_are_equal_not_ordered_preferences(self):
        self.ingest()
        a, b = self.rank()["proposals"][:2]
        self.assertEqual(a["score"], b["score"])
        self.assertEqual(a["explanation"], b["explanation"])

    def test_duplicates_feeds_and_mirrors_have_no_bonus(self):
        value = single()
        self.ingest(value)
        original = self.rank()["proposals"][0]
        value["batch_id"] = "fixture-more"
        item = value["feeds"][0]["items"][0]
        for index in range(3):
            duplicate = deepcopy(item)
            duplicate["item_id"] = f"fixture-copy-{index}"
            if index == 2:
                duplicate["url"] = "https://mirror.example/a"
            value["feeds"][0]["items"].append(duplicate)
        other_feed = deepcopy(value["feeds"][0])
        other_feed["feed_id"] = "fixture-mirror-feed"
        value["feeds"].append(other_feed)
        self.ingest(value)
        current = self.rank()["proposals"][0]
        self.assertEqual(30, current["score"])
        self.assertEqual(original["explanation"], current["explanation"])
        self.assertNotEqual(original["evidence_sha256"], current["evidence_sha256"])

    def test_missing_values_never_disappear_by_deduplication(self):
        for key, missing, dimension in (("declared_owner", None, "owner"), ("declared_authority", "unknown", "authority"), ("published_at", None, "time")):
            with self.subTest(key=key):
                self.store = self.root / dimension
                ledger.init_store(self.store)
                value = single()
                self.ingest(value)
                value["batch_id"] = "fixture-missing"
                value["feeds"][0]["items"][0][key] = missing
                self.ingest(value)
                proposal = self.rank()["proposals"][0]
                self.assertEqual(20, proposal["score"])
                self.assertEqual("missing", proposal["explanation"][dimension])

    def test_conflicts_are_zero_not_latest_or_primary_wins(self):
        for key, conflict, dimension in (("declared_owner", "fixture-other-owner", "owner"), ("declared_authority", "claimed_secondary", "authority"), ("published_at", "2026-11-07T00:00:00Z", "time")):
            with self.subTest(key=key):
                self.store = self.root / dimension
                ledger.init_store(self.store)
                value = single()
                self.ingest(value)
                value["batch_id"] = "fixture-conflict"
                value["observed_at"] = "2026-11-09T11:59:59Z"
                value["feeds"][0]["items"][0][key] = conflict
                self.ingest(value)
                proposal = self.rank()["proposals"][0]
                self.assertEqual(20, proposal["score"])
                self.assertEqual("conflict", proposal["explanation"][dimension])

    def test_every_url_group_must_be_complete_not_best_group_wins(self):
        value = single()
        duplicate = deepcopy(value["feeds"][0]["items"][0])
        duplicate.update(item_id="fixture-mirror", url="https://mirror.example/a", declared_owner=None)
        value["feeds"][0]["items"].append(duplicate)
        self.ingest(value)
        self.assertEqual("missing", self.rank()["proposals"][0]["explanation"]["owner"])
        self.assertEqual(20, self.rank()["proposals"][0]["score"])

    def test_publication_order_and_exact_asof_boundary(self):
        value = single()
        value["feeds"][0]["items"][0]["published_at"] = AS_OF
        self.ingest(value)
        self.assertEqual(30, self.rank()["proposals"][0]["score"])
        self.store = self.root / "invalid-order"
        ledger.init_store(self.store)
        value["feeds"][0]["items"][0]["published_at"] = "2026-11-09T12:00:01Z"
        self.ingest(value)
        proposal = self.rank()["proposals"][0]
        self.assertEqual(20, proposal["score"])
        self.assertEqual("invalid_order", proposal["explanation"]["time"])

    def test_future_conflicts_do_not_affect_current_score_but_bind_history(self):
        value = single()
        self.ingest(value)
        before = self.rank()
        value["batch_id"] = "fixture-future"
        value["observed_at"] = "2026-11-10T00:00:00Z"
        value["feeds"][0]["items"][0]["declared_owner"] = None
        self.ingest(value)
        after = self.rank()
        self.assertEqual(30, after["proposals"][0]["score"])
        self.assertEqual(before["proposals"][0]["evidence_sha256"], after["proposals"][0]["evidence_sha256"])
        self.assertNotEqual(before["history_sha256"], after["history_sha256"])
        self.assertNotEqual(before["proposals"][0]["proposal_sha256"], after["proposals"][0]["proposal_sha256"])
        self.assertEqual(20, self.rank(as_of=value["observed_at"])["proposals"][0]["score"])

    def test_order_uuid_path_layout_and_replay_do_not_change_results(self):
        values = [single(), single()]
        values[1]["batch_id"] = "fixture-second"
        for value in values:
            self.ingest(value)
        first = self.rank()
        first_store = self.store
        self.store = self.root / "other-store"
        ledger.init_store(self.store)
        for value in reversed(values):
            self.ingest(value)
        self.sql("VACUUM")
        self.assertNotEqual((first_store / "owner.json").read_bytes(), (self.store / "owner.json").read_bytes())
        self.assertEqual(first, self.rank())
        before = self.snapshot()
        self.assertEqual("replayed", self.ingest(values[0])["status"])
        self.assertEqual(first, self.rank())
        self.assertEqual(before, self.snapshot())

    def test_logical_history_ignores_only_order_dependent_counters(self):
        self.ingest(single())
        before = self.rank()
        self.sql("UPDATE batches SET new_url_count=0,new_topic_count=0")
        self.assertEqual(before, self.rank())
        self.sql("UPDATE batches SET new_url_count=-1")
        with self.assertRaises(ledger.TopicLedgerError):
            self.rank()

    def test_historical_producer_is_retained_and_bound_not_relabelled(self):
        value = single()
        self.ingest(value)
        before = self.rank()
        self.sql("UPDATE batches SET producer_sha256=?", ("a" * 64,))
        self.assertNotEqual(before["history_sha256"], self.rank()["history_sha256"])
        self.assertEqual("a" * 64, self.ingest(value)["producer_sha256"])

    def test_asof_rubric_and_each_source_byte_hash_bind_proposals(self):
        self.ingest(single())
        before = self.rank()
        after = self.rank(as_of="2026-11-09T12:00:01Z")
        self.assertNotEqual(before["context_sha256"], after["context_sha256"])
        for name in before["sources"]:
            sources = dict(before["sources"], **{name: "a" * 64})
            with patch.object(scoring, "_sources", return_value=sources):
                self.assertNotEqual(before["proposals"][0]["proposal_sha256"], self.rank()["proposals"][0]["proposal_sha256"])
        with patch.dict(scoring.RUBRIC, version="synthetic-coverage-test"):
            self.assertNotEqual(before["rubric_sha256"], self.rank()["rubric_sha256"])
        for name, path in (("topic_scoring.py", Path(scoring.__file__)), ("topic_ledger.py", Path(ledger.__file__)), ("scout_topics.py", CLI)):
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before["sources"][name])

    def test_raw_hash_producer_format_and_raw_projection_integrity(self):
        changes = (("raw_sha256", "a" * 64), ("producer_sha256", "PRIVATE-SENTINEL"), ("raw_json", b"{}"),
                   ("observed_at", "2026-11-08T12:00:00Z"), ("feed_count", 2), ("observation_count", 2))
        for index, (field, value) in enumerate(changes):
            self.store = self.root / f"corruption-{index}"
            ledger.init_store(self.store)
            self.ingest(single())
            self.sql(f"UPDATE batches SET {field}=?", (value,))
            before = self.snapshot()
            with self.subTest(field=field), self.assertRaises(ledger.TopicLedgerError):
                self.rank()
            self.assertEqual(before, self.snapshot())

    def test_reconstructed_topic_item_and_url_sets_must_be_exact(self):
        statements = ("UPDATE topics SET label='PRIVATE-SENTINEL'", "UPDATE topics SET declaration_sha256='bad'",
                      "UPDATE observations SET item_sha256='bad'", "UPDATE observations SET declared_owner=NULL",
                      "UPDATE observations SET feed_url='https://other.example/'", "DELETE FROM observations",
                      "INSERT INTO urls VALUES ('https://orphan.example/')",
                      "INSERT INTO topics VALUES ('fixture-orphan','fixture-orphan','1','Orphan','bad')",
                      "DELETE FROM batches")
        for index, sql in enumerate(statements):
            self.store = self.root / f"rows-{index}"
            ledger.init_store(self.store)
            self.ingest(single())
            self.sql(sql)
            with self.subTest(sql=sql), self.assertRaises(ledger.TopicLedgerError):
                self.rank()

    def test_future_history_is_validated_not_filtered_before_integrity_check(self):
        self.ingest()
        self.sql("UPDATE observations SET item_sha256='bad'")
        with self.assertRaises(ledger.TopicLedgerError):
            self.rank(as_of="2020-01-01T00:00:00Z")

    def test_one_lease_one_schema_validation_one_readonly_connection_always_closes(self):
        self.ingest()
        original = ledger._connect
        connections, statements = [], []
        def connect(*args, **kwargs):
            self.assertTrue(kwargs["readonly"])
            conn = original(*args, **kwargs)
            connections.append(conn)
            conn.set_trace_callback(statements.append)
            return conn
        before = self.snapshot()
        with patch.object(ledger, "_connect", side_effect=connect), patch.object(ledger, "_locked", wraps=ledger._locked) as lock, patch.object(ledger, "_validate_store", wraps=ledger._validate_store) as validation:
            self.rank()
        self.assertEqual(1, lock.call_count)
        self.assertEqual(1, validation.call_count)
        self.assertEqual(1, len(connections))
        with self.assertRaises(sqlite3.ProgrammingError):
            connections[0].execute("SELECT 1")
        self.assertFalse(any(s.startswith(("INSERT", "UPDATE", "DELETE", "BEGIN", "COMMIT", "CREATE")) for s in statements))
        self.assertEqual(before, self.snapshot())

    def test_actual_child_held_store_lock_refuses_rank_without_waiting_or_writes(self):
        self.ingest()
        before = self.snapshot()
        script = """
import sys,time
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1])/'video-factory/app'))
from video_factory import topic_ledger as ledger
with ledger._locked(Path(sys.argv[2]),time.monotonic()+30):
    print('ready',flush=True)
    sys.stdin.readline()
"""
        child = subprocess.Popen([sys.executable, "-S", "-u", "-c", script, str(ROOT), str(self.store)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={"PYTHONDONTWRITEBYTECODE": "1"})
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                self.assertTrue(selector.select(10), "child lock readiness deadline")
            self.assertEqual("ready", child.stdout.readline().strip())
            start = time.monotonic()
            result = self.cli("--as-of", AS_OF)
            self.assertEqual(2, result.returncode, result.stderr)
            self.assertLess(time.monotonic() - start, 3)
            self.assertEqual("offline_topic_ledger_refused", json.loads(result.stdout)["error"])
            self.assertEqual(before, self.snapshot())
            child.communicate("release\n", timeout=10)
            self.assertEqual(0, child.returncode)
        finally:
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=10)
        self.assertEqual("ranked", self.rank()["status"])
        self.assertEqual(before, self.snapshot())

    def test_failure_and_deadline_close_connection_and_release_lease(self):
        self.ingest()
        original = ledger._connect
        for failure in (ledger.TopicLedgerError("offline_topic_ledger_refused"), sqlite3.OperationalError("private")):
            opened = []
            def connect(*args, **kwargs):
                conn = original(*args, **kwargs)
                opened.append(conn)
                return conn
            with patch.object(ledger, "_connect", side_effect=connect), patch.object(scoring, "_snapshot", side_effect=failure), self.assertRaises(ledger.TopicLedgerError):
                self.rank()
            with self.assertRaises(sqlite3.ProgrammingError):
                opened[0].execute("SELECT 1")
        before = self.snapshot()
        original_sources = scoring._sources
        def expired(deadline):
            result = original_sources(deadline)
            ledger._check(0)
            return result
        with patch.object(scoring, "_sources", side_effect=expired), self.assertRaises(ledger.TopicLedgerError):
            self.rank()
        self.assertEqual(before, self.snapshot())
        self.assertEqual("ranked", self.rank()["status"])

    def assert_no_large_fetch(self):
        original = ledger._connect
        class ScalarsOnly:
            def __init__(self, conn):
                self.conn = conn
            def __getattr__(self, name):
                return getattr(self.conn, name)
            def execute(self, sql, *args):
                if any(sql.startswith("SELECT " + ",".join(columns.split()) + " FROM " + table) for table, columns in scoring.COLUMNS.items()):
                    raise AssertionError("materialized before scalar refusal")
                return self.conn.execute(sql, *args)
        def connect(*args, **kwargs):
            return ScalarsOnly(original(*args, **kwargs))
        with patch.object(ledger, "_connect", side_effect=connect), patch.object(ledger, "_encode", side_effect=AssertionError("encoder reached")), self.assertRaises(ledger.TopicLedgerError):
            self.rank()

    def test_raw_blob_length_cap_is_checked_by_sql_before_fetch(self):
        self.ingest(single())
        self.sql("UPDATE batches SET raw_json=zeroblob(?)", (ledger.MAX_BYTES + 1,))
        self.assert_no_large_fetch()

    def test_total_byte_cap_is_checked_by_sql_before_long_value_fetch(self):
        self.ingest(single())
        self.sql("UPDATE topics SET label=?", ("x" * (scoring.MAX_BYTES // 6 + 1),))
        self.assert_no_large_fetch()

    def test_record_cap_across_tables_is_checked_before_fetch(self):
        self.ingest(single())
        self.sql("WITH RECURSIVE n(x) AS (VALUES(0) UNION ALL SELECT x+1 FROM n WHERE x<4092) INSERT INTO urls SELECT 'https://extra.example/'||x FROM n")
        self.assertEqual(4097, sum(self.sql(f"SELECT count(*) FROM {table}")[0][0] for table in scoring.COLUMNS))
        self.assert_no_large_fetch()

    def test_exact_preflight_record_and_byte_boundaries(self):
        self.ingest(single())
        count = sum(self.sql(f"SELECT count(*) FROM {table}")[0][0] for table in scoring.COLUMNS)
        size = 0
        for table, columns in scoring.COLUMNS.items():
            terms = [f"coalesce(length(CAST({column} AS BLOB)),0)*{1 if column == 'raw_json' else 6}+32" for column in columns.split()]
            size += self.sql(f"SELECT coalesce(sum({' + '.join(terms)}),0)+count(*)*2 FROM {table}")[0][0]
        self.assertEqual((4096, 8 * 1024 * 1024), (scoring.MAX_RECORDS, scoring.MAX_BYTES))
        with patch.object(scoring, "MAX_RECORDS", count), patch.object(scoring, "MAX_BYTES", size):
            self.assertEqual(30, self.rank()["proposals"][0]["score"])
        for name, bound in (("MAX_RECORDS", count - 1), ("MAX_BYTES", size - 1)):
            with patch.object(scoring, name, bound):
                self.assert_no_large_fetch()

    def test_schema_sidecars_and_unsafe_store_refuse_without_changes(self):
        for name in ("topics.sqlite3-journal", "topics.sqlite3-wal", "topics.sqlite3-shm", "unknown"):
            path = self.store / name
            path.write_bytes(b"synthetic")
            before = self.snapshot()
            with self.assertRaises(ledger.TopicLedgerError):
                self.rank()
            self.assertEqual(before, self.snapshot())
            path.unlink()  # Own disposable synthetic intrusion only.
        self.sql("CREATE TABLE foreign_table(x)")
        before = self.snapshot()
        with self.assertRaises(ledger.TopicLedgerError):
            self.rank()
        self.assertEqual(before, self.snapshot())

    def test_output_has_only_allowlisted_private_projection_and_unknown_enums(self):
        self.ingest()
        result = self.rank()
        for key, value in ledger.fixed().items():
            self.assertEqual(value, result[key])
        self.assertEqual(dict.fromkeys(scoring.UNKNOWN, "not_run"), result["unknowns"])
        self.assertEqual(("not_run", "advisory", "not_evaluated"), (result["qualification"], result["prediction"], result["autoeligibility"]))
        for proposal in result["proposals"]:
            self.assertEqual({"topic_id", "score", "explanation", "topic_sha256", "evidence_sha256", "proposal_sha256"}, set(proposal))
            self.assertTrue(set(proposal["explanation"].values()) <= {"complete", "missing", "conflict", "invalid_order"})
        output = json.dumps(result)
        for excluded in ("coverage.example", "fixture-owner", "Synthetic A", AS_OF, str(self.store), "fixture-coverage-feed", "fixture-entity"):
            self.assertNotIn(excluded, output)

    def test_site_disabled_cli_is_deterministic_and_requires_private_arguments(self):
        self.ingest()
        before = self.snapshot()
        result = self.cli("--as-of", AS_OF)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(self.rank(), json.loads(result.stdout))
        self.assertEqual(result.stdout, self.cli("--as-of", AS_OF).stdout)
        self.assertEqual(before, self.snapshot())
        for args in ((), ("--as-of", "PRIVATE-SENTINEL"), ("--as-of", AS_OF, "--publish")):
            result = self.cli(*args)
            self.assertEqual(2, result.returncode)
            self.assertNotIn("PRIVATE-SENTINEL", result.stdout + result.stderr)
            self.assertEqual(1, len((result.stdout + result.stderr).splitlines()))
            self.assertIn(json.loads(result.stdout + result.stderr)["error"],
                          ("offline_topic_arguments_refused", "offline_topic_ledger_refused"))

    def test_audited_site_disabled_cli_has_no_external_or_private_access_or_writes(self):
        self.ingest()
        before = self.snapshot()
        script = """
import sys,runpy,os
from pathlib import Path
cli=Path(sys.argv[1]); store=sys.argv[2]
def audit(event,args):
    if event.startswith(('socket.','subprocess.','os.exec','os.spawn')) or event in ('os.system','os.fork','os.posix_spawn','os.remove','os.rename','os.mkdir'):
        raise AssertionError('external activity or writes')
    if event in ('open','os.listdir','os.scandir') and isinstance(args[0],(str,bytes,os.PathLike)):
        value=os.fsdecode(args[0])
        if any(part in value for part in ('/data/','/jobs/','/etc/n8n','/run/video-factory','credentials','delivery.json','.env','database.sqlite')):
            raise AssertionError('private access')
        if event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|os.O_WRONLY):
            raise AssertionError('write open')
sys.addaudithook(audit)
sys.argv=[str(cli),'rank','--store',store,'--as-of','2026-11-09T12:00:00Z']
try: runpy.run_path(str(cli),run_name='__main__')
except SystemExit as exc: assert exc.code==0
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','video_factory.server','video_factory.state','video_factory.stages.research'))
"""
        result = subprocess.run([sys.executable, "-S", "-c", script, str(CLI), str(self.store)], capture_output=True,
                                text=True, timeout=15, env={"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("ranked", json.loads(result.stdout)["status"])
        self.assertEqual(before, self.snapshot())


if __name__ == "__main__":
    unittest.main()
