"""F1c synthetic intent metrics, source binding and read-only CLI boundary."""
from copy import deepcopy
import hashlib
import itertools
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory import topic_ledger as ledger, topic_scoring as scoring, topic_shadow as shadow

FIXTURES = ROOT / "tests/fixtures/video_factory"
CLI = ROOT / "scripts/scout_topics.py"
AS_OF = "2026-11-09T12:00:00Z"
END = "2026-11-23T12:00:00Z"


class TopicShadowTest(unittest.TestCase):
    def setUp(self):
        # Ledger's safe-ancestor contract excludes group-writable shared scratch.
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="topic-shadow-", dir="/tmp")))
        self.store = self.root / "store"
        ledger.init_store(self.store)
        self.batch = json.loads((FIXTURES / "topic_scoring_synthetic.json").read_bytes())
        ledger.ingest_batch(self.store, self.batch)

    def context(self, **kwargs):
        return shadow.shadow_context(self.store, as_of=kwargs.pop("as_of", AS_OF), **kwargs)

    def packet(self):
        value = json.loads((FIXTURES / "topic_shadow_synthetic.json").read_bytes())
        value["binding"] = self.context()["binding"]
        members = {p["topic_id"]: p["proposal_sha256"] for p in value["binding"]["slate"]}
        for decision in value["decisions"]:
            decision["proposal_sha256"] = members[decision["topic_id"]]
        return value

    def evaluate(self, packet=None, **kwargs):
        return shadow.evaluate_shadow(self.store, as_of=kwargs.pop("as_of", AS_OF),
            evaluation_as_of=kwargs.pop("evaluation_as_of", END), packet=self.packet() if packet is None else packet, **kwargs)

    def snapshot(self):
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.store.iterdir()}

    def cli(self, command, *extra):
        return subprocess.run([sys.executable, "-S", str(CLI), command, "--store", str(self.store), *extra],
            capture_output=True, text=True, timeout=15, env={"PYTHONDONTWRITEBYTECODE": "1"})

    def metric(self, result, name, numerator, denominator):
        self.assertEqual({"numerator": numerator, "denominator": denominator,
                          "status": "known" if denominator else "unknown"}, result["metrics"][name])

    def test_golden_metrics_integer_counts_and_fixed_unknowns(self):
        result = self.evaluate()
        self.assertEqual({"N": 5, "A": 2, "R": 1, "B": 1, "V": 4, "U": 1}, result["counts"])
        for name, pair in {"top1_agreement": (1, 1), "top1_review": (1, 1), "top5_review": (4, 5),
                           "decisive": (3, 5), "rejection": (1, 3), "abstention": (1, 4), "unreviewed": (1, 5)}.items():
            self.metric(result, name, *pair)
        self.assertTrue(all(type(v) is int for v in result["counts"].values()))
        for key, value in ledger.fixed().items():
            self.assertEqual(value, result[key])
        self.assertFalse(result["selection"])
        for key in ("autoeligibility", "corpus_recall", "costs"):
            self.assertEqual("not_evaluated", result[key])
        self.assertEqual(("not_run", "not_run", "unauthenticated", "advisory_not_accuracy"),
            tuple(result[k] for k in ("qualification", "qualification_14_day", "intent_verification", "top1_reference")))

    def test_empty_slate_all_denominators_unknown(self):
        self.store = self.root / "empty"
        ledger.init_store(self.store)
        value = json.loads((FIXTURES / "topic_shadow_synthetic.json").read_bytes())
        value.update(binding=self.context()["binding"], decisions=[])
        result = self.evaluate(value)
        self.assertEqual(dict.fromkeys("NARBVU", 0), result["counts"])
        for name in shadow.PROTOCOL["metrics"]:
            self.metric(result, name, 0, 0)

    def test_zero_decisions_are_unreviewed_not_rejected(self):
        value = self.packet()
        value["decisions"] = []
        result = self.evaluate(value)
        for name in ("top1_agreement", "rejection", "abstention"):
            self.metric(result, name, 0, 0)
        self.metric(result, "top1_review", 0, 1)
        self.metric(result, "top5_review", 0, 5)
        self.metric(result, "decisive", 0, 5)
        self.metric(result, "unreviewed", 5, 5)

    def test_all_reject_all_abstain_and_no_top1_review(self):
        for intent in ("reject", "abstain"):
            value = self.packet()
            value["decisions"] = [dict(window_id=value["window"]["fixtureID"], intent=intent, decided_at=AS_OF, **p)
                                  for p in value["binding"]["slate"]]
            result = self.evaluate(value)
            self.assertEqual(5, result["counts"]["V"])
            self.metric(result, "top1_agreement", 0, 1 if intent == "reject" else 0)
            self.metric(result, "rejection", 5 if intent == "reject" else 0, 5 if intent == "reject" else 0)
            self.metric(result, "abstention", 5 if intent == "abstain" else 0, 5)
        value["decisions"] = value["decisions"][1:]
        result = self.evaluate(value)
        self.metric(result, "top1_review", 0, 1)
        self.metric(result, "top1_agreement", 0, 0)

    def test_single_zero_score_slate_still_has_exact_review_denominator(self):
        self.store = self.root / "zero-score"
        ledger.init_store(self.store)
        ledger.ingest_fixture(self.store, FIXTURES / "topic_feed_synthetic.json")
        value = self.packet_template()
        value["decisions"] = [dict(window_id=value["window"]["fixtureID"], intent="accept", decided_at=AS_OF,
                                   **value["binding"]["slate"][0])]
        result = self.evaluate(value)
        self.metric(result, "top5_review", 1, 1)
        self.metric(result, "decisive", 1, 1)

    def packet_template(self):
        value = json.loads((FIXTURES / "topic_shadow_synthetic.json").read_bytes())
        value.update(binding=self.context()["binding"], decisions=[])
        return value

    def test_packet_permutations_and_whitespace_are_order_invariant_idempotent(self):
        value = self.packet()
        before = self.snapshot()
        expected = self.evaluate(value)
        for decisions in itertools.permutations(value["decisions"]):
            other = dict(value, decisions=list(decisions))
            self.assertEqual(expected, self.evaluate(other))
        self.assertEqual(expected, self.evaluate(json.dumps(value, indent=2).encode()))
        self.assertEqual(before, self.snapshot())

    def test_duplicates_within_packet_refuse_even_identical(self):
        for changed in (False, True):
            value = self.packet()
            duplicate = dict(value["decisions"][0])
            if changed:
                duplicate["intent"] = "reject"
            value["decisions"].append(duplicate)
            with self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(value)

    def test_strict_schema_missing_and_extra_fields_at_every_level(self):
        for level in ("root", "window", "decision", "binding"):
            base = self.packet()
            target = base if level == "root" else base["decisions"][0] if level == "decision" else base[level]
            for key in list(target) + ["actor", "reason"]:
                value = deepcopy(base)
                dest = value if level == "root" else value["decisions"][0] if level == "decision" else value[level]
                if key in dest:
                    del dest[key]
                else:
                    dest[key] = "PRIVATE-SENTINEL"
                with self.subTest(level=level, key=key), self.assertRaises(ledger.TopicLedgerError):
                    self.evaluate(value)

    def test_nonfixture_schema_types_and_intents_refuse(self):
        for key, bad in (("schema_version", True), ("schema_version", 2), ("mode", "live"),
                         ("decisions", {}), ("binding", [])):
            value = self.packet()
            value[key] = bad
            with self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(value)
        for key, bad in (("window_id", "real-window"), ("window_id", "fixture-other"),
                         ("topic_id", "real-topic"), ("topic_id", "fixture-topic-f"),
                         ("intent", "approve"), ("intent", None), ("proposal_sha256", "a" * 64)):
            value = self.packet()
            value["decisions"][0][key] = bad
            with self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(value)

    def test_required_exact_utc_cutoffs_and_timeout_refuse_before_io(self):
        value = self.packet()
        invalid = (None, True, 1, "", "2026-02-30T00:00:00Z", AS_OF + " ",
                   "2026-11-09T12:00:00+00:00", "2026-11-09T12:00:00.0Z", "２０２６-11-09T12:00:00Z")
        with patch.object(ledger, "_read", side_effect=AssertionError("IO")), patch.object(scoring, "rank_topics", side_effect=AssertionError("rank")):
            for bad in invalid:
                with self.assertRaises(ledger.TopicLedgerError):
                    self.context(as_of=bad)
                for key in ("as_of", "evaluation_as_of"):
                    with self.assertRaises(ledger.TopicLedgerError):
                        self.evaluate(value, **{key: bad})
            for timeout in (0, -1, 61, True, "60", float("nan"), float("inf")):
                with self.assertRaises(ledger.TopicLedgerError):
                    self.context(timeout=timeout)
                with self.assertRaises(ledger.TopicLedgerError):
                    self.evaluate(value, timeout=timeout)
        with self.assertRaises(TypeError):
            shadow.shadow_context(self.store)
        with self.assertRaises(TypeError):
            shadow.evaluate_shadow(self.store, as_of=AS_OF, packet=value)

    def test_window_bounds_and_decision_half_open_bounds(self):
        for key, bad in (("start", "2026-11-09T11:59:59Z"), ("end", AS_OF),
                         ("end", "2026-11-23T12:00:01Z"), ("fixtureID", "real-window"), ("end", None)):
            value = self.packet()
            value["window"][key] = bad
            with self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(value)
        for bad in ("2026-11-09T11:59:59Z", END, "2026-11-24T00:00:00Z", None):
            value = self.packet()
            value["decisions"][0]["decided_at"] = bad
            with self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(value)
        value = self.packet()
        for valid in (AS_OF, "2026-11-23T11:59:59Z"):
            value["decisions"][0]["decided_at"] = valid
            self.assertEqual("shadow_evaluated", self.evaluate(value)["status"])
        for cutoff in (AS_OF, "2026-11-08T00:00:00Z"):
            with patch.object(ledger, "_read", side_effect=AssertionError("IO")), self.assertRaises(ledger.TopicLedgerError):
                shadow.evaluate_shadow(self.store, as_of=AS_OF, evaluation_as_of=cutoff, fixture=self.root / "absent")

    def test_fixture_and_packet_are_exclusive_required_before_io(self):
        with patch.object(ledger, "_read", side_effect=AssertionError("IO")), patch.object(scoring, "rank_topics", side_effect=AssertionError("rank")):
            for kwargs in ({}, {"packet": {}, "fixture": self.root / "absent"}):
                with self.assertRaises(ledger.TopicLedgerError):
                    shadow.evaluate_shadow(self.store, as_of=AS_OF, evaluation_as_of=END, **kwargs)

    def test_fresh_rank_result_context_ordered_slate_and_each_binding_field(self):
        context = self.context()
        ranked = scoring.rank_topics(self.store, as_of=AS_OF)
        binding = context["binding"]
        self.assertEqual(ranked["context_sha256"], binding["rank_context_sha256"])
        self.assertEqual(ranked["result_sha256"], binding["rank_result_sha256"])
        self.assertEqual([{k: p[k] for k in ("topic_id", "proposal_sha256")} for p in ranked["proposals"]], binding["slate"])
        for key in binding:
            value = self.packet()
            if key == "slate":
                value["binding"][key].reverse()
            elif key == "sources":
                value["binding"][key]["topic_shadow.py"] = "a" * 64
            else:
                value["binding"][key] = "a" * 64
            with self.subTest(key=key), self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(value)

    def test_evaluator_cli_protocol_and_rank_source_changes_invalidate_old_packets(self):
        value = self.packet()
        sources = shadow._sources(float("inf"))
        for name, path in (("topic_shadow.py", Path(shadow.__file__)), ("scout_topics.py", CLI)):
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), sources[name])
            with patch.object(shadow, "_sources", return_value=dict(sources, **{name: "a" * 64})), self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(value)
        with patch.dict(shadow.PROTOCOL, version="synthetic-shadow-test"), self.assertRaises(ledger.TopicLedgerError):
            self.evaluate(value)
        rank_sources = scoring._sources(float("inf"))
        for name in rank_sources:
            with patch.object(scoring, "_sources", return_value=dict(rank_sources, **{name: "b" * 64})), self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(value)

    def test_future_history_is_bound_even_when_not_visible_no_relabel(self):
        value = self.packet()
        old_rank = scoring.rank_topics(self.store, as_of=AS_OF)
        self.batch.update(batch_id="fixture-future", observed_at="2026-11-24T00:00:00Z")
        self.batch["feeds"][0]["items"][0]["declared_owner"] = None
        ledger.ingest_batch(self.store, self.batch)
        new_rank = scoring.rank_topics(self.store, as_of=AS_OF)
        self.assertEqual([p["score"] for p in old_rank["proposals"]], [p["score"] for p in new_rank["proposals"]])
        self.assertNotEqual(old_rank["history_sha256"], new_rank["history_sha256"])
        before = self.snapshot()
        with self.assertRaises(ledger.TopicLedgerError):
            self.evaluate(value)
        self.assertEqual(before, self.snapshot())

    def test_changed_cutoffs_decision_time_and_window_bind_output(self):
        value = self.packet()
        expected = self.evaluate(value)
        later = self.evaluate(value, evaluation_as_of="2026-11-24T00:00:00Z")
        self.assertNotEqual(expected["result_sha256"], later["result_sha256"])
        value["decisions"][0]["decided_at"] = "2026-11-09T12:00:01Z"
        self.assertNotEqual(expected["decisions_sha256"], self.evaluate(value)["decisions_sha256"])
        with self.assertRaises(ledger.TopicLedgerError):
            self.evaluate(value, as_of="2026-11-09T12:00:01Z")

    def test_corrupt_future_history_and_snapshot_limits_refuse_readonly(self):
        value = self.packet()
        with patch.object(scoring, "MAX_RECORDS", 1), patch.object(ledger, "_encode", side_effect=AssertionError("encoder")), self.assertRaises(ledger.TopicLedgerError):
            self.evaluate(value)
        self.batch.update(batch_id="fixture-future", observed_at="2026-11-24T00:00:00Z")
        ledger.ingest_batch(self.store, self.batch)
        conn = sqlite3.connect(self.store / "topics.sqlite3")
        try:
            conn.execute("UPDATE observations SET item_sha256='bad' WHERE batch_id='fixture-future'")
            conn.commit()
        finally:
            conn.close()
        before = self.snapshot()
        with patch.object(shadow, "_counts", side_effect=AssertionError("metrics")), self.assertRaises(ledger.TopicLedgerError):
            self.evaluate(value)
        self.assertEqual(before, self.snapshot())

    def test_duplicate_json_at_each_level_and_nonfinite_refuse(self):
        raw = ledger._encode(self.packet())
        for field in (b'"schema_version":1', b'"start":"' + AS_OF.encode() + b'"',
                      b'"intent":"accept"', b'"rank_result_sha256":"' + self.packet()["binding"]["rank_result_sha256"].encode() + b'"'):
            duplicate = raw.replace(field, field + b"," + field, 1)
            with self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(duplicate)
        for raw in (b'{"schema_version":NaN}', b"\xff", b"{}", b"[" * 10 + b"]" * 10):
            with self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(raw)

    def test_object_limits_refuse_before_encoder_or_rank(self):
        value = self.packet()
        oversized = [dict(value, decisions=value["decisions"] * 2), dict(value, extra="x" * 2049),
                     dict(value, extra=[0] * 257), dict(value, extra=2**63), dict(value, extra=float("nan"))]
        nested = None
        for _ in range(10):
            nested = [nested]
        oversized.append(dict(value, extra=nested))
        with patch.object(ledger, "_encode", side_effect=AssertionError("encoder")), patch.object(scoring, "rank_topics", side_effect=AssertionError("rank")):
            for bad in oversized:
                with self.assertRaises(ledger.TopicLedgerError):
                    self.evaluate(bad)
            with self.assertRaises(ledger.TopicLedgerError):
                self.evaluate(b" " * (ledger.MAX_BYTES + 1))
        with patch.object(ledger, "MAX_NODES", 10), patch.object(ledger, "_encode", side_effect=AssertionError("encoder")), self.assertRaises(ledger.TopicLedgerError):
            self.evaluate(value)
        with patch.object(ledger, "MAX_BYTES", 100), patch.object(ledger, "_encode", side_effect=AssertionError("encoder")), self.assertRaises(ledger.TopicLedgerError):
            self.evaluate(value)

    def test_fixture_read_size_fifo_symlink_and_hardlinks_refuse_before_open(self):
        regular = self.root / "regular.json"
        regular.write_bytes(ledger._encode(self.packet()))
        fifo, symlink, hardlink = (self.root / name for name in ("fifo", "symlink", "hardlink"))
        os.mkfifo(fifo)
        symlink.symlink_to(regular)
        os.link(regular, hardlink)
        large = self.root / "large"
        with large.open("wb") as stream:
            stream.truncate(ledger.MAX_BYTES + 1)
        for path in (fifo, symlink, hardlink, regular, large, self.store):
            with self.subTest(path=path.name), patch.object(os, "open", side_effect=AssertionError("unsafe file opened")), self.assertRaises(ledger.TopicLedgerError):
                shadow.evaluate_shadow(self.store, as_of=AS_OF, evaluation_as_of=END, fixture=path)
        alias = self.root / "db-alias"
        os.link(self.store / "topics.sqlite3", alias)
        with patch.object(os, "open", side_effect=AssertionError("database alias opened")), self.assertRaises(ledger.TopicLedgerError):
            shadow.evaluate_shadow(self.store, as_of=AS_OF, evaluation_as_of=END, fixture=alias)

    def test_shared_deadline_passes_only_remaining_time_to_single_rank(self):
        value = self.packet()
        clock = [100.0]
        original = shadow._packet
        def parse(*args):
            result = original(*args)
            clock[0] += 10
            return result
        with patch.object(shadow.time, "monotonic", side_effect=lambda: clock[0]), patch.object(shadow, "_packet", side_effect=parse), patch.object(scoring, "rank_topics", wraps=scoring.rank_topics) as rank:
            self.evaluate(value, timeout=30)
        self.assertEqual(1, rank.call_count)
        self.assertEqual(20, rank.call_args.kwargs["timeout"])

    def test_expiry_in_fixture_read_parse_rank_metric_or_hash_refuses(self):
        value = self.packet()
        path = self.root / "packet.json"
        path.write_bytes(ledger._encode(value))
        for owner, name in ((ledger, "_read"), (shadow, "_packet"), (scoring, "rank_topics"),
                            (shadow, "_counts"), (shadow, "_fraction"), (ledger, "_encode")):
            clock = [100.0]
            original = getattr(owner, name)
            def expired(*args, **kwargs):
                result = original(*args, **kwargs)
                clock[0] = 200.0
                return result
            with self.subTest(step=name), patch.object(shadow.time, "monotonic", side_effect=lambda: clock[0]), patch.object(owner, name, side_effect=expired), self.assertRaises(ledger.TopicLedgerError):
                shadow.evaluate_shadow(self.store, as_of=AS_OF, evaluation_as_of=END, fixture=path, timeout=30)
        self.assertEqual("shadow_evaluated", self.evaluate(value)["status"])

    def test_one_readonly_snapshot_and_connection_closes_no_write_statements(self):
        value = self.packet()
        before = self.snapshot()
        original = ledger._connect
        opened, statements = [], []
        def connect(*args, **kwargs):
            self.assertTrue(kwargs["readonly"])
            conn = original(*args, **kwargs)
            conn.set_trace_callback(statements.append)
            opened.append(conn)
            return conn
        with patch.object(ledger, "readonly_snapshot", wraps=ledger.readonly_snapshot) as snapshot, patch.object(ledger, "_connect", side_effect=connect):
            self.evaluate(value)
        self.assertEqual((1, 1), (snapshot.call_count, len(opened)))
        with self.assertRaises(sqlite3.ProgrammingError):
            opened[0].execute("SELECT 1")
        self.assertFalse(any(s.startswith(("INSERT", "UPDATE", "DELETE", "BEGIN", "COMMIT", "CREATE")) for s in statements))
        self.assertEqual(before, self.snapshot())

    def test_snapshot_is_not_claimed_frozen_until_evaluation_return(self):
        value = self.packet()
        original = scoring.rank_topics
        def rank_then_ingest(*args, **kwargs):
            result = original(*args, **kwargs)
            self.batch["batch_id"] = "fixture-after-snapshot"
            ledger.ingest_batch(self.store, self.batch)
            return result
        with patch.object(scoring, "rank_topics", side_effect=rank_then_ingest):
            result = self.evaluate(value)
        self.assertEqual("current_acquired_once_not_historical_replay", result["snapshot"])
        with self.assertRaises(ledger.TopicLedgerError):
            self.evaluate(value)

    def test_output_excludes_all_raw_timestamps_prose_and_private_inputs(self):
        result = self.evaluate()
        text = json.dumps(result)
        for excluded in (AS_OF, END, "2026-11-10", "Synthetic A", "fixture-owner", "coverage.example",
                         "decided_at", "actor", "reason", "fixture-coverage-feed", str(self.store)):
            self.assertNotIn(excluded, text)
        self.assertEqual({"schema_version", "mode", "binding", "window", "decisions"}, set(self.packet()))

    def test_site_disabled_cli_context_evaluate_and_private_errors(self):
        value = self.packet()
        path = self.root / "packet.json"
        path.write_bytes(ledger._encode(value))
        before = self.snapshot()
        result = self.cli("shadow-context", "--as-of", AS_OF)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(self.context(), json.loads(result.stdout))
        extra = ("--as-of", AS_OF, "--evaluation-as-of", END, "--fixture", str(path))
        result = self.cli("shadow-evaluate", *extra)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(self.evaluate(value), json.loads(result.stdout))
        self.assertEqual(result.stdout, self.cli("shadow-evaluate", *extra).stdout)
        self.assertEqual(before, self.snapshot())
        for command, args in (("shadow-context", ()), ("shadow-context", ("--as-of", "PRIVATE-SENTINEL")),
                              ("shadow-evaluate", ("--as-of", AS_OF, "--fixture", str(path))),
                              ("shadow-evaluate", (*extra, "--publish"))):
            result = self.cli(command, *args)
            self.assertEqual(2, result.returncode)
            self.assertNotIn("PRIVATE-SENTINEL", result.stdout + result.stderr)
            self.assertEqual(1, len((result.stdout + result.stderr).splitlines()))
            self.assertIn(json.loads(result.stdout + result.stderr)["error"],
                          ("offline_topic_arguments_refused", "offline_topic_ledger_refused"))

    def test_audited_site_disabled_evaluation_no_network_private_access_or_writes(self):
        path = self.root / "packet.json"
        path.write_bytes(ledger._encode(self.packet()))
        before = self.snapshot()
        script = """
import sys,runpy,os
from pathlib import Path
cli,store,packet=sys.argv[1:]
def audit(event,args):
    if event.startswith(('socket.','subprocess.','os.exec','os.spawn')) or event in ('os.system','os.fork','os.posix_spawn','os.remove','os.rename','os.mkdir','os.link','os.symlink'):
        raise AssertionError('external activity or writes')
    if event in ('open','os.listdir','os.scandir') and isinstance(args[0],(str,bytes,os.PathLike)):
        value=os.fsdecode(args[0])
        if any(part in value for part in ('/data/','/jobs/','/etc/n8n','/run/video-factory','credentials','delivery.json','.env','database.sqlite')):
            raise AssertionError('private access')
        if event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|os.O_WRONLY):
            raise AssertionError('write open')
    if event=='sqlite3.connect':
        assert 'mode=ro&immutable=1' in str(args[0])
sys.addaudithook(audit)
sys.argv=[cli,'shadow-evaluate','--store',store,'--as-of','2026-11-09T12:00:00Z','--evaluation-as-of','2026-11-23T12:00:00Z','--fixture',packet]
try: runpy.run_path(cli,run_name='__main__')
except SystemExit as exc: assert exc.code==0
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','video_factory.server','video_factory.state','video_factory.stages.research'))
"""
        result = subprocess.run([sys.executable, "-S", "-c", script, str(CLI), str(self.store), str(path)],
            capture_output=True, text=True, timeout=15, env={"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("shadow_evaluated", json.loads(result.stdout)["status"])
        self.assertEqual(before, self.snapshot())


if __name__ == "__main__":
    unittest.main()
