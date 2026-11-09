"""Offline F1a contracts, real SQLite children and owned-child SIGKILL only."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import selectors
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory import topic_ledger as t

FIXTURE = ROOT / "tests/fixtures/video_factory/topic_feed_synthetic.json"
CLI = ROOT / "scripts/scout_topics.py"


def packet():
    return json.loads(FIXTURE.read_bytes())


def expanded(feeds=4, items=64):
    value = packet()
    feed = value["feeds"][0]
    value["feeds"] = []
    for f in range(feeds):
        current = deepcopy(feed)
        current["feed_id"] = f"fixture-feed-{f}"
        current["items"] = []
        for i in range(items):
            item = deepcopy(feed["items"][0])
            item["item_id"] = f"fixture-item-{i}"
            current["items"].append(item)
        value["feeds"].append(current)
    return value


class TopicLedgerTest(unittest.TestCase):
    def setUp(self):
        # /tmp/opencode is group-writable on the host. Never weaken the store's
        # safe-ancestor rule for a test; root-owned sticky /tmp is permitted.
        directory = self.enterContext(tempfile.TemporaryDirectory(prefix="topic-ledger-", dir="/tmp"))
        self.root = Path(directory)
        self.store = self.root / "store"

    def init(self):
        return t.init_store(self.store)

    def ingest(self, value=None):
        return t.ingest_batch(self.store, packet() if value is None else value)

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

    def cli(self, command, *extra):
        return subprocess.run([sys.executable, "-S", str(CLI), command, "--store", str(self.store), *extra],
            capture_output=True, text=True, timeout=15, env={"PYTHONDONTWRITEBYTECODE": "1"})

    def child(self, script, *args):
        child = subprocess.Popen([sys.executable, "-S", "-u", "-c", script, str(ROOT), str(self.store), *args],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={"PYTHONDONTWRITEBYTECODE": "1"})
        self.addCleanup(self.stop, child)
        return child

    @staticmethod
    def stop(child):
        if child.poll() is None:
            child.kill()
        child.communicate(timeout=10)

    def ready(self, child, expected="ready"):
        with selectors.DefaultSelector() as selector:
            selector.register(child.stdout, selectors.EVENT_READ)
            self.assertTrue(selector.select(10), "child readiness deadline")
        self.assertEqual(expected, child.stdout.readline().strip())

    def test_normalization_equivalences(self):
        for original, canonical in (
            ("HTTPS://Feed.Example:443", "https://feed.example/"),
            ("HTTP://Feed.Example:80/#anchor", "http://feed.example/"),
            ("https://feed.example:8443/A%7eb%41%2f%3a?b=%7e%2b#x", "https://feed.example:8443/A~bA%2F%3A?b=~%2B"),
            ("https://feed.example/%2e/%2e%2E/a", "https://feed.example/./../a"),
            ("https://8.8.8.8:443", "https://8.8.8.8/"),
            ("https://[2606:4700:4700::1111]/", "https://[2606:4700:4700::1111]/"),
        ):
            with self.subTest(original=original):
                self.assertEqual(canonical, t.normalize_url(original))
                self.assertEqual(canonical, t.normalize_url(canonical))

    def test_semantic_differences_are_not_erased(self):
        base = "https://feed.example"
        pairs = (("/A", "/a"), ("/a//b", "/a/b"), ("/a/../b", "/b"),
                 ("/a/./b", "/a/b"), ("/", "/?"), ("/?a=1&b=2", "/?b=2&a=1"),
                 ("/?a=1&a=2", "/?a=2&a=1"), ("/?a=1&a=1", "/?a=1"),
                 ("/?q=a+b", "/?q=a%20b"), ("/a%2Fb", "/a/b"),
                 ("/?a=%26b", "/?a=&b"), ("/?q=%2B", "/?q=+"),
                 ("/?utm_source=fixture", "/"), ("/a", "/a/"))
        for left, right in pairs:
            with self.subTest(left=left, right=right):
                self.assertNotEqual(t.normalize_url(base + left), t.normalize_url(base + right))

    def test_url_refusals(self):
        urls = ["file:///a", "//feed.example/a", "https:feed.example", "https:///feed.example", "https://feed.example\\evil/a",
            "https://user:pass@feed.example/", "https://user@feed.example/", "https://feed.example@evil.example/",
            "https://feed.example:/", "https://feed.example:0/", "https://feed.example:65536/", "https://feed.example:123456/",
            "https://feed.example./", "https://-bad.example/", "https://bad_.example/", "https://feed..example/",
            "https://localhost/", "https://127.0.0.1/", "https://10.0.0.1/", "https://169.254.169.254/", "https://100.64.0.1/",
            "https://2130706433/", "https://127.1/", "https://0177.0.0.1/", "https://0x7f000001/", "https://1.2.3.0x7f/",
            "https://[::1]/", "https://[fc00::1]/", "https://[fe80::1%25eth0]/", "https://[::ffff:8.8.8.8]/",
            "https://[2002:0808:0808::1]/", "https://[2001:0000:4136:e378:8000:63bf:3fff:fdd2]/",
            "https://[64:ff9b::808:808]/", "https://[64:ff9b:1::808:808]/", "https://[not-ip]/",
            "https://f\u00e9ed.example/", "https://feed.example/\n", "https://feed.example/\x7f", "https://feed.example/ a",
            "https://feed.example/%", "https://feed.example/%0z", "https://feed.example/%00", "https://feed.example/%0a",
            "https://feed.example/?x=%7f", "https://feed.example/#%0d", "https://feed.example/a<bad>",
            "https://feed.example/%2", "https://feed%2eexample/", "https://feed.example/?%61ccess%5Ftoken=hidden",
            "https://feed.example/?x=1;api-key=hidden", "https://feed.example/?X-Amz-Credential=hidden",
            "https://feed.example/?password=hidden", "https://feed.example/?session=hidden", "https://feed.example/?key=hidden"]
        for value in urls:
            with self.subTest(value=value), self.assertRaises(t.TopicLedgerError):
                t.normalize_url(value)

    def test_fixture_schema_closed_and_typed(self):
        valid = packet()
        for target in (valid, valid["feeds"][0], valid["feeds"][0]["items"][0], valid["feeds"][0]["items"][0]["topic"]):
            for key in tuple(target):
                original = target.pop(key)
                with self.subTest(missing=key), self.assertRaises(t.TopicLedgerError):
                    t.validate_batch(valid)
                target[key] = original
            target["unexpected"] = True
            with self.assertRaises(t.TopicLedgerError):
                t.validate_batch(valid)
            del target["unexpected"]
        for key, value in (("schema_version", True), ("schema_version", 2), ("mode", "live"),
                           ("batch_id", "live-batch"), ("observed_at", "2026-02-30T12:00:00Z"), ("feeds", {})):
            invalid = packet()
            invalid[key] = value
            with self.subTest(key=key), self.assertRaises(t.TopicLedgerError):
                t.validate_batch(invalid)

    def test_all_fixture_ids_and_urls_are_restricted(self):
        for location, key in (((), "batch_id"), (("feeds", 0), "feed_id"), (("feeds", 0, "items", 0), "item_id"),
                (("feeds", 0, "items", 0), "declared_owner"), (("feeds", 0, "items", 0, "topic"), "topic_id"),
                (("feeds", 0, "items", 0, "topic"), "entity")):
            for value in ("real-id", "fixture-", "fixture-UPPER", "fixture-" + "a" * 121):
                invalid = packet()
                target = invalid
                for segment in location:
                    target = target[segment]
                target[key] = value
                with self.subTest(key=key, value=value), self.assertRaises(t.TopicLedgerError):
                    t.validate_batch(invalid)
        for item_url in (False, True):
            for url in ("https://public.invalid/a", "https://8.8.8.8/a", "https://example/a", "https://feed.example.evil/a"):
                invalid = packet()
                target = invalid["feeds"][0]
                if item_url:
                    target = target["items"][0]
                target["url"] = url
                with self.subTest(item=item_url, url=url), self.assertRaises(t.TopicLedgerError):
                    t.validate_batch(invalid)

    def test_limits_feed_item_total_and_positive_boundary(self):
        t.validate_batch(expanded())  # exactly 256 observations
        t.validate_batch(expanded(8, 32))
        for value in (expanded(9, 0), expanded(1, 65), expanded(5, 64)):
            with self.assertRaises(t.TopicLedgerError):
                t.validate_batch(value)
        value = packet()
        value["feeds"] = []
        with self.assertRaises(t.TopicLedgerError):
            t.validate_batch(value)
        t.validate_batch(expanded(8, 0))

    def test_depth_nodes_strings_and_bytes_are_bounded_before_encoder(self):
        nested = "fixture-leaf"
        for _ in range(9):
            nested = [nested]
        too_many = [[0] * 256 for _ in range(16)]
        for value in ({"bad": nested}, {"bad": too_many}, {"bad": "x" * 2049},
                      {"bad": "x\x00"}, {"bad": "\ud800"}, {"bad": 2**64}, {"bad": 1.5},
                      {"bad": ["x" * 2048] * 128}):
            with self.subTest(value_type=type(value)), patch.object(t, "_encode", side_effect=AssertionError("encoder reached")):
                with self.assertRaises(t.TopicLedgerError):
                    t.validate_batch(value)
        for raw in (b" " * (t.MAX_BYTES + 1), b"[" * 1000 + b"]" * 1000, b'{"schema_version":1,"schema_version":1}',
                    b'{"x":NaN}', b'\xff', b'{', b''):
            with self.assertRaises(t.TopicLedgerError):
                t.validate_batch(raw)

    def test_field_specific_string_limits_before_encoder(self):
        for key, maximum in (("version", 128), ("label", 256)):
            invalid = packet()
            invalid["feeds"][0]["items"][0]["topic"][key] = "x" * (maximum + 1)
            with patch.object(t, "_encode", side_effect=AssertionError("encoder reached")), self.assertRaises(t.TopicLedgerError):
                t.validate_batch(invalid)
        invalid = packet()
        invalid["feeds"][-1]["items"][0]["declared_owner"] = "fixture-" + "x" * 121
        with patch.object(t, "_encode", side_effect=AssertionError("encoder reached")), self.assertRaises(t.TopicLedgerError):
            t.validate_batch(invalid)

    def test_exact_byte_node_depth_and_field_boundaries(self):
        raw = FIXTURE.read_bytes()
        t.validate_batch(raw + b" " * (t.MAX_BYTES - len(raw)))
        with self.assertRaises(t.TopicLedgerError):
            t.validate_batch(raw + b" " * (t.MAX_BYTES + 1 - len(raw)))
        exact_nodes = [[0] * 256 for _ in range(15)] + [[0] * 239]
        t._walk(exact_nodes, time.monotonic() + 5)
        exact_nodes[-1].append(0)
        with self.assertRaises(t.TopicLedgerError):
            t._walk(exact_nodes, time.monotonic() + 5)
        nested = 0
        for _ in range(8):
            nested = [nested]
        t._walk(nested, time.monotonic() + 5)
        with self.assertRaises(t.TopicLedgerError):
            t._walk([nested], time.monotonic() + 5)
        value = expanded(1, 1)
        item = value["feeds"][0]["items"][0]
        item["topic"]["label"] = "x" * 256
        item["topic"]["version"] = "x" * 128
        item["topic"]["entity"] = "fixture-" + "x" * 120
        item["declared_owner"] = "fixture-" + "x" * 120
        item["url"] = "https://feed.example/" + "a" * (2048 - len("https://feed.example/"))
        t.validate_batch(value)
        item["url"] += "a"
        with self.assertRaises(t.TopicLedgerError):
            t.validate_batch(value)
        # ASCII serialization expansion is included before encoding, not merely
        # raw Unicode codepoint length or unescaped UTF-8 byte length.
        with patch.object(t, "_encode", side_effect=AssertionError("encoder reached")), self.assertRaises(t.TopicLedgerError):
            t.validate_batch({"bad": ["\U0001f600" * 2048] * 16})

    def test_duplicate_identifiers_and_invalid_declarations(self):
        invalids = []
        value = packet()
        value["feeds"][1]["feed_id"] = value["feeds"][0]["feed_id"]
        invalids.append(value)
        value = packet()
        value["feeds"][0]["items"] *= 2
        invalids.append(value)
        value = packet()
        value["feeds"][1]["items"][0]["topic"]["label"] = "different"
        invalids.append(value)
        for key, bad in (("declared_authority", "verified"), ("published_at", "yesterday"), ("declared_owner", True)):
            value = packet()
            value["feeds"][0]["items"][0][key] = bad
            invalids.append(value)
        for value in invalids:
            with self.assertRaises(t.TopicLedgerError):
                t.validate_batch(value)

    def test_exclusive_private_initialization_and_no_adoption(self):
        result = self.init()
        self.assertEqual("initialized", result["status"])
        self.assertEqual(0o700, self.store.stat().st_mode & 0o777)
        self.assertEqual(t.FILES, {p.name for p in self.store.iterdir()})
        for path in self.store.iterdir():
            self.assertEqual(0o600, path.stat().st_mode & 0o777)
            self.assertEqual(os.getuid(), path.stat().st_uid)
            self.assertEqual(1, path.stat().st_nlink)
        saved = self.snapshot()
        with self.assertRaises(t.TopicLedgerError):
            self.init()
        self.assertEqual(saved, self.snapshot())
        empty = self.root / "existing-empty"
        empty.mkdir()
        with self.assertRaises(t.TopicLedgerError):
            t.init_store(empty)
        self.assertEqual([], list(empty.iterdir()))

    def test_replay_is_exact_raw_bytes_and_no_writable_open(self):
        self.init()
        raw = FIXTURE.read_bytes()
        result = t.ingest_batch(self.store, raw)
        self.assertEqual({"feeds": 2, "observations": 2, "new_urls": 1, "new_topics": 1}, result["counts"])
        self.assertEqual(hashlib.sha256(raw).hexdigest(), result["batch_sha256"])
        saved = self.snapshot()
        original = t._connect
        def readonly(*args, **kwargs):
            self.assertTrue(kwargs["readonly"])
            return original(*args, **kwargs)
        with patch.object(t, "_connect", side_effect=readonly):
            replay = t.ingest_batch(self.store, raw)
            t.show_store(self.store)
        self.assertEqual({**result, "status": "replayed"}, replay)
        self.assertEqual(saved, self.snapshot())
        with self.assertRaises(t.TopicLedgerError):
            t.ingest_batch(self.store, raw + b"\n")
        self.assertEqual(saved, self.snapshot())
        self.assertEqual(raw, self.sql("SELECT raw_json FROM batches")[0][0])

    def test_corrupt_recorded_projection_never_echoes_private_values(self):
        self.init()
        self.ingest()
        self.sql("UPDATE batches SET producer_sha256='PRIVATE-SENTINEL'")
        result = self.cli("ingest", "--fixture", str(FIXTURE))
        # A dict API's canonical bytes differ from the fixture file bytes, so
        # exercise the stored-projection validator with the exact original API.
        with self.assertRaises(t.TopicLedgerError):
            self.ingest()
        self.assertNotIn("PRIVATE-SENTINEL", result.stdout + result.stderr)
        self.sql("UPDATE batches SET producer_sha256=?,observation_count='PRIVATE-SENTINEL'", ("a" * 64,))
        with self.assertRaises(t.TopicLedgerError):
            self.ingest()

    def test_disagreements_are_immutable_observations_not_last_wins(self):
        self.init()
        self.ingest()
        value = packet()
        value["batch_id"] = "fixture-batch-beta"
        value["observed_at"] = "2026-11-01T12:00:00Z"  # declaration, not trusted freshness
        value["feeds"][0]["items"][0]["declared_owner"] = None
        value["feeds"][0]["items"][0]["published_at"] = "2020-01-01T00:00:00Z"
        result = self.ingest(value)
        self.assertEqual(0, result["counts"]["new_urls"])
        self.assertEqual(0, result["counts"]["new_topics"])
        self.assertEqual({"batches": 2, "urls": 1, "topics": 1, "observations": 4}, t.show_store(self.store)["counts"])
        self.assertEqual(4, len(self.sql("SELECT batch_id,declared_owner,declared_authority,published_at,original_url,item_sha256 FROM observations")))
        self.assertEqual("fixture-owner-alpha", self.sql("SELECT declared_owner FROM observations WHERE batch_id='fixture-batch-alpha' AND feed_id='fixture-feed-alpha'")[0][0])
        self.assertEqual(None, self.sql("SELECT declared_owner FROM observations WHERE batch_id='fixture-batch-beta' AND feed_id='fixture-feed-alpha'")[0][0])
        item = packet()["feeds"][0]["items"][0]
        observed = self.sql("SELECT original_url,item_sha256 FROM observations WHERE batch_id='fixture-batch-alpha' AND feed_id='fixture-feed-alpha'")[0]
        self.assertEqual((item["url"], hashlib.sha256(t._encode(item)).hexdigest()), observed)

    def test_full_256_item_batch_is_one_atomic_ingestion(self):
        self.init()
        value = expanded()
        result = self.ingest(value)
        self.assertEqual(256, result["counts"]["observations"])
        self.assertEqual({"batches": 1, "urls": 1, "topics": 1, "observations": 256}, t.show_store(self.store)["counts"])
        self.assertEqual("replayed", self.ingest(value)["status"])

    def test_topic_conflict_rolls_back_new_topics_urls_and_batch(self):
        self.init()
        self.ingest()
        before = t.show_store(self.store)
        for key, bad in (("entity", "fixture-other"), ("version", "2.0"), ("label", "changed")):
            value = packet()
            value["batch_id"] = "fixture-batch-conflict"
            new = deepcopy(value["feeds"][0]["items"][0])
            new["item_id"] = "fixture-item-new"
            new["url"] = "https://new.example/new"
            new["topic"]["topic_id"] = "fixture-topic-new"
            new["topic"]["entity"] = "fixture-entity-new"
            value["feeds"][0]["items"].insert(0, new)
            for feed in value["feeds"]:
                for item in feed["items"]:
                    if item["topic"]["topic_id"] == "fixture-topic-alpha":
                        item["topic"][key] = bad
            with self.subTest(key=key), self.assertRaises(t.TopicLedgerError):
                self.ingest(value)
            self.assertEqual(before, t.show_store(self.store))
            self.assertEqual([], self.sql("SELECT * FROM topics WHERE topic_id='fixture-topic-new'"))
        value = packet()
        value["batch_id"] = "fixture-batch-alias"
        for feed in value["feeds"]:
            feed["items"][0]["topic"]["topic_id"] = "fixture-topic-alias"
        with self.assertRaises(t.TopicLedgerError):
            self.ingest(value)
        self.assertEqual(before, t.show_store(self.store))

    def test_whole_input_validated_before_any_store_open(self):
        value = packet()
        value["feeds"][-1]["items"][-1]["url"] = "https://127.0.0.1/"
        with patch.object(t, "_locked", side_effect=AssertionError("store reached")), self.assertRaises(t.TopicLedgerError):
            self.ingest(value)
        self.assertFalse(self.store.exists())

    def test_wrong_uuid_app_id_version_schema_trigger_view_refuse_readonly(self):
        changes = ("PRAGMA application_id=1", "PRAGMA user_version=2", "UPDATE meta SET value='wrong' WHERE key='store_uuid'",
                   "CREATE TABLE foreign_table(x)", "CREATE VIEW foreign_view AS SELECT * FROM meta",
                   "CREATE TRIGGER foreign_trigger AFTER INSERT ON batches BEGIN DELETE FROM topics; END",
                   "CREATE INDEX foreign_index ON batches(observed_at)", "ALTER TABLE urls ADD COLUMN surprise TEXT")
        for i, sql in enumerate(changes):
            self.store = self.root / f"store-{i}"
            self.init()
            self.sql(sql)
            before = self.snapshot()
            original = t._connect
            def readonly(*args, **kwargs):
                self.assertTrue(kwargs["readonly"])
                return original(*args, **kwargs)
            with self.subTest(sql=sql), patch.object(t, "_connect", side_effect=readonly), self.assertRaises(t.TopicLedgerError):
                self.ingest()
            self.assertEqual(before, self.snapshot())

    def test_foreign_database_is_never_adopted_or_modified(self):
        self.init()
        db = self.store / "topics.sqlite3"
        # Replace only our disposable test database with a foreign n8n-like schema.
        foreign = self.root / "foreign.sqlite3"
        conn = sqlite3.connect(foreign)
        conn.execute("CREATE TABLE credentials_entity(secret TEXT)")
        conn.commit()
        conn.close()
        foreign.chmod(0o600)
        os.replace(foreign, db)
        before = self.snapshot()
        with self.assertRaises(t.TopicLedgerError):
            self.ingest()
        self.assertEqual(before, self.snapshot())

    def test_unknown_files_and_all_sqlite_sidecars_refuse_without_repair(self):
        self.init()
        for name in ("unknown", "topics.sqlite3-wal", "topics.sqlite3-shm", "topics.sqlite3-journal"):
            path = self.store / name
            path.write_bytes(b"synthetic-survivor")
            before = self.snapshot()
            with self.subTest(name=name), patch.object(t, "_connect", side_effect=AssertionError("DB reached")), self.assertRaises(t.TopicLedgerError):
                t.show_store(self.store)
            self.assertEqual(before, self.snapshot())
            path.unlink()  # only our disposable synthetic intrusion

    def test_permissions_links_owner_and_ancestors(self):
        self.init()
        for name in t.FILES:
            path = self.store / name
            path.chmod(0o644)
            with self.subTest(name=name), self.assertRaises(t.TopicLedgerError):
                t.show_store(self.store)
            path.chmod(0o600)
            alias = self.root / "hardlink"
            os.link(path, alias)
            with self.assertRaises(t.TopicLedgerError):
                t.show_store(self.store)
            alias.unlink()
        self.store.chmod(0o755)
        with self.assertRaises(t.TopicLedgerError):
            t.show_store(self.store)
        self.store.chmod(0o700)
        alias = self.root / "alias"
        alias.symlink_to(self.store, target_is_directory=True)
        with self.assertRaises(t.TopicLedgerError):
            t.show_store(alias)
        parent_alias = self.root / "parent-alias"
        parent_alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(t.TopicLedgerError):
            t.show_store(parent_alias / "store")
        self.root.chmod(0o770)
        with self.assertRaises(t.TopicLedgerError):
            t.show_store(self.store)
        self.root.chmod(0o700)
        with patch.object(t.os, "getuid", return_value=os.getuid() + 1), self.assertRaises(t.TopicLedgerError):
            t.show_store(self.store)

    def test_file_symlinks_and_missing_markers(self):
        self.init()
        for name in t.FILES:
            original = self.store / name
            moved = self.root / ("saved-" + name)
            original.rename(moved)
            with self.assertRaises(t.TopicLedgerError):
                t.show_store(self.store)
            original.symlink_to(moved)
            with self.assertRaises(t.TopicLedgerError):
                t.show_store(self.store)
            original.unlink()
            moved.rename(original)

    def test_file_owner_check_and_interrupted_initialization(self):
        self.init()
        for name in t.FILES:
            with patch.object(t.os, "getuid", return_value=os.getuid() + 1), self.assertRaises(t.TopicLedgerError):
                t._file(self.store / name, t.MAX_DB_BYTES)
        self.store = self.root / "interrupted-init"
        with patch.object(t, "_connect", side_effect=sqlite3.OperationalError("synthetic private detail")), self.assertRaises(t.TopicLedgerError):
            self.init()
        before = self.snapshot()
        with self.assertRaises(t.TopicLedgerError):
            self.init()
        with self.assertRaises(t.TopicLedgerError):
            t.show_store(self.store)
        self.assertEqual(before, self.snapshot())

    def test_owner_json_closed_and_corruption_refusals(self):
        self.init()
        marker = self.store / "owner.json"
        original = marker.read_bytes()
        for value in (b"{}", b"{", b'{"schema_version":1,"application_id":1414484035,"store_uuid":"not-a-uuid"}'):
            marker.write_bytes(value)
            with self.assertRaises(t.TopicLedgerError):
                t.show_store(self.store)
        marker.write_bytes(original)
        db = self.store / "topics.sqlite3"
        original_db = db.read_bytes()
        db.write_bytes(b"not-a-database")
        with self.assertRaises(t.TopicLedgerError):
            t.show_store(self.store)
        db.write_bytes(original_db)
        with db.open("r+b") as stream:
            stream.seek(18)
            stream.write(b"\x02\x02")
        before = self.snapshot()
        with self.assertRaises(t.TopicLedgerError):
            t.show_store(self.store)
        self.assertEqual(before, self.snapshot())

    def test_database_cap_and_sqlite_growth_limit(self):
        self.init()
        db = self.store / "topics.sqlite3"
        with db.open("r+b") as stream:
            stream.truncate(t.MAX_DB_BYTES + 1)
        with patch.object(t, "_connect", side_effect=AssertionError("DB reached")), self.assertRaises(t.TopicLedgerError):
            t.show_store(self.store)
        self.store = self.root / "growth-store"
        self.init()
        before = t.show_store(self.store)
        size = (self.store / "topics.sqlite3").stat().st_size
        with patch.object(t, "MAX_DB_BYTES", size), self.assertRaises(t.TopicLedgerError):
            self.ingest(expanded())
        self.assertEqual(before, t.show_store(self.store))

    def test_deadlines_and_transaction_rollback(self):
        self.init()
        for timeout in (0, -1, 61, float("nan"), float("inf"), True, "60"):
            with self.subTest(timeout=timeout), self.assertRaises(t.TopicLedgerError):
                t.show_store(self.store, timeout=timeout)
        before = t.show_store(self.store)
        original = t._connect
        class ExpireBeforeCommit:
            def __init__(self, conn):
                self.conn = conn
            def __getattr__(self, name):
                return getattr(self.conn, name)
            def executemany(self, sql, rows):
                result = self.conn.executemany(sql, rows)
                if sql.startswith("INSERT INTO observations"):
                    t._check(0)
                return result
        def connect(*args, **kwargs):
            conn = original(*args, **kwargs)
            return conn if kwargs["readonly"] else ExpireBeforeCommit(conn)
        with patch.object(t, "_connect", side_effect=connect), self.assertRaises(t.TopicLedgerError):
            self.ingest()
        self.assertEqual(before, t.show_store(self.store))
        with self.assertRaises(t.TopicLedgerError):
            original(self.store, time.monotonic() - 1, readonly=True)
        with patch.object(t.time, "monotonic", return_value=100), self.assertRaises(t.TopicLedgerError):
            t.validate_batch(packet(), deadline=99)

    def test_explicit_transaction_foreign_keys_and_extra_delete_mode(self):
        self.init()
        statements, original = [], t._connect
        def connect(*args, **kwargs):
            conn = original(*args, **kwargs)
            if not kwargs["readonly"]:
                self.assertIsNone(conn.isolation_level)
                self.assertEqual((1,), conn.execute("PRAGMA foreign_keys").fetchone())
                self.assertEqual((3,), conn.execute("PRAGMA synchronous").fetchone())
                self.assertEqual(("delete",), conn.execute("PRAGMA journal_mode").fetchone())
                self.assertEqual(t.MAX_DB_BYTES, conn.execute("PRAGMA max_page_count").fetchone()[0] * conn.execute("PRAGMA page_size").fetchone()[0])
                conn.set_trace_callback(statements.append)
            return conn
        with patch.object(t, "_connect", side_effect=connect):
            self.ingest()
        self.assertEqual(1, statements.count("BEGIN IMMEDIATE"))
        self.assertEqual(1, statements.count("COMMIT"))
        self.assertNotIn("ROLLBACK", statements)

    def test_rollback_failure_still_closes_connection_and_releases_transaction(self):
        original = t._connect
        for operation in ("init", "ingest"):
            with self.subTest(operation=operation):
                store = self.root / (operation + "-rollback-failure")
                if operation == "ingest":
                    t.init_store(store)
                    before = t.show_store(store)
                opened, closed, rolled_back = [], [], []

                class FailingRollback:
                    def __init__(self, connection):
                        self.connection = connection
                        opened.append(connection)

                    def __getattr__(self, name):
                        return getattr(self.connection, name)

                    def execute(self, sql, *parameters):
                        if sql == "ROLLBACK":
                            rolled_back.append(True)
                            raise sqlite3.OperationalError("synthetic rollback failure")
                        result = self.connection.execute(sql, *parameters)
                        if sql.startswith("CREATE TABLE meta") or sql.startswith("INSERT INTO topics"):
                            raise sqlite3.OperationalError("synthetic write failure")
                        return result

                    def close(self):
                        closed.append(True)
                        self.connection.close()

                def connect(*args, **kwargs):
                    connection = original(*args, **kwargs)
                    return connection if kwargs["readonly"] else FailingRollback(connection)

                try:
                    with patch.object(t, "_connect", side_effect=connect), self.assertRaises(t.TopicLedgerError):
                        if operation == "init":
                            t.init_store(store)
                        else:
                            t.ingest_batch(store, packet())
                    self.assertEqual(1, len(opened))
                    self.assertEqual([True], rolled_back)
                    self.assertEqual([True], closed)
                finally:
                    for connection in opened:
                        connection.close()  # Keep the regression's failing implementation isolated too.
                if operation == "ingest":
                    self.assertEqual(before, t.show_store(store))
                    self.assertEqual("ingested", t.ingest_batch(store, packet())["status"])

    def test_sqlite_progress_deadline_and_commit_acknowledgement_uncertainty(self):
        self.init()
        deadline = time.monotonic() + 60
        conn = t._connect(self.store, deadline, readonly=True)
        try:
            with patch.object(t.time, "monotonic", return_value=deadline + 1), self.assertRaisesRegex(sqlite3.OperationalError, "interrupted"):
                conn.execute("WITH RECURSIVE n(x) AS (VALUES(0) UNION ALL SELECT x+1 FROM n WHERE x<1000000) SELECT sum(x) FROM n").fetchone()
        finally:
            conn.close()
        original_connect, original_check = t._connect, t._check
        committed = [False]
        class LostAcknowledgement:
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
            conn = original_connect(*args, **kwargs)
            return conn if kwargs["readonly"] else LostAcknowledgement(conn)
        def check(deadline):
            original_check(0 if committed[0] else deadline)
        with patch.object(t, "_connect", side_effect=connect), patch.object(t, "_check", side_effect=check), self.assertRaises(t.TopicLedgerError):
            self.ingest()
        self.assertTrue(committed[0])
        self.assertEqual(2, t.show_store(self.store)["counts"]["observations"])
        self.assertEqual("replayed", self.ingest()["status"])

    def test_fixture_reader_refuses_symlink_hardlink_fifo_and_size_before_read(self):
        self.init()
        value = self.root / "fixture.json"
        value.write_bytes(FIXTURE.read_bytes())
        alias = self.root / "alias.json"
        alias.symlink_to(value)
        with self.assertRaises(t.TopicLedgerError):
            t.ingest_fixture(self.store, alias)
        alias.unlink()
        os.link(value, alias)
        with self.assertRaises(t.TopicLedgerError):
            t.ingest_fixture(self.store, value)
        alias.unlink()
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        with self.assertRaises(t.TopicLedgerError):
            t.ingest_fixture(self.store, fifo)
        value.write_bytes(b"x" * (t.MAX_BYTES + 1))
        with patch.object(t.os, "open", side_effect=AssertionError("read reached")), self.assertRaises(t.TopicLedgerError):
            t.ingest_fixture(self.store, value)

    def test_actual_concurrent_child_lock_is_nonblocking(self):
        self.init()
        child = self.child("""
import sys,time
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1])/'video-factory/app'))
from video_factory import topic_ledger as t
with t._locked(Path(sys.argv[2]),time.monotonic()+30):
    print('ready',flush=True)
    sys.stdin.readline()
""")
        self.ready(child)
        start = time.monotonic()
        result = self.cli("ingest", "--fixture", str(FIXTURE))
        self.assertEqual(2, result.returncode)
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual("offline_topic_ledger_refused", json.loads(result.stdout)["error"])
        child.communicate("release\n", timeout=10)
        self.assertEqual(0, child.returncode)
        self.assertEqual(0, self.cli("ingest", "--fixture", str(FIXTURE)).returncode)

    def test_actual_concurrent_children_same_batch_one_insert_other_replay_or_refusal(self):
        self.init()
        script = """
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1])/'video-factory/app'))
from video_factory import topic_ledger as t
print('ready',flush=True)
sys.stdin.readline()
try:
    print(json.dumps(t.ingest_fixture(Path(sys.argv[2]),Path(sys.argv[1])/'tests/fixtures/video_factory/topic_feed_synthetic.json')))
except ValueError:
    print(json.dumps({'status':'refused'}))
"""
        children = [self.child(script) for _ in range(2)]
        for child in children:
            self.ready(child)
        for child in children:
            child.stdin.write("go\n")
            child.stdin.flush()
        outputs = [json.loads(child.communicate(timeout=10)[0]) for child in children]
        self.assertEqual(1, sum(value["status"] == "ingested" for value in outputs))
        self.assertTrue(all(value["status"] in ("ingested", "replayed", "refused") for value in outputs))
        self.assertEqual({"batches": 1, "urls": 1, "topics": 1, "observations": 2}, t.show_store(self.store)["counts"])

    def test_actual_sigkill_before_and_after_commit_never_repairs_or_duplicates(self):
        script = """
import sys
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1])/'video-factory/app'))
from video_factory import topic_ledger as t
original=t._connect
class Boundary:
    def __init__(self,conn): self.conn=conn
    def __getattr__(self,name): return getattr(self.conn,name)
    def execute(self,sql,*args):
        if sql=='COMMIT' and sys.argv[3]=='before':
            print('ready',flush=True); sys.stdin.readline()
        result=self.conn.execute(sql,*args)
        if sql=='COMMIT' and sys.argv[3]=='after':
            print('ready',flush=True); sys.stdin.readline()
        return result
def connect(*args,**kwargs):
    conn=original(*args,**kwargs)
    return conn if kwargs['readonly'] else Boundary(conn)
t._connect=connect
t.ingest_fixture(Path(sys.argv[2]),Path(sys.argv[1])/'tests/fixtures/video_factory/topic_feed_synthetic.json')
"""
        for phase in ("before", "after"):
            self.store = self.root / phase
            self.init()
            child = self.child(script, phase)
            self.ready(child)
            os.kill(child.pid, signal.SIGKILL)
            child.communicate(timeout=10)
            self.assertEqual(-signal.SIGKILL, child.returncode)
            if phase == "before":
                self.assertTrue((self.store / "topics.sqlite3-journal").exists())
                before = self.snapshot()
                with self.assertRaises(t.TopicLedgerError):
                    t.show_store(self.store)
                with self.assertRaises(t.TopicLedgerError):
                    t.ingest_fixture(self.store, FIXTURE)
                self.assertEqual(before, self.snapshot())
                # Immutable inspection cannot perform hot-journal rollback.
                conn = sqlite3.connect((self.store / "topics.sqlite3").as_uri() + "?mode=ro&immutable=1", uri=True)
                try:
                    self.assertEqual((0,), conn.execute("SELECT count(*) FROM batches").fetchone())
                finally:
                    conn.close()
            else:
                before = self.snapshot()
                self.assertEqual("replayed", t.ingest_fixture(self.store, FIXTURE)["status"])
                self.assertEqual(before, self.snapshot())
                self.assertEqual(2, t.show_store(self.store)["counts"]["observations"])

    def test_cli_surface_fixed_private_outputs_and_all_actions_false(self):
        for command, args in (("init", ()), ("ingest", ("--fixture", str(FIXTURE))), ("show", ())):
            result = self.cli(command, *args)
            self.assertEqual(0, result.returncode, result.stderr)
            output = json.loads(result.stdout)
            for key, expected in t.fixed().items():
                self.assertEqual(expected, output[key])
            for excluded in (str(self.store), "fixture-owner", "publisher.example", "Synthetic release", "fixture-batch"):
                self.assertNotIn(excluded, result.stdout)
        for command, args in (("collect", ()), ("generate", ()), ("publish", ()), ("ingest", ()),
                              ("show", ("--token", "PRIVATE-SENTINEL")), ("show", ("--timeout", "61"))):
            result = self.cli(command, *args)
            self.assertEqual(2, result.returncode)
            self.assertNotIn("PRIVATE-SENTINEL", result.stdout + result.stderr)
            self.assertNotIn(str(self.store), result.stdout + result.stderr)
        result = self.cli("ingest", "--fixture", str(self.root / "PRIVATE-SENTINEL"))
        self.assertEqual(2, result.returncode)
        self.assertEqual("offline_topic_ledger_refused", json.loads(result.stdout)["error"])
        self.assertEqual("", result.stderr)

    def test_audited_stdlib_cli_has_no_network_process_jobs_credentials_access(self):
        script = """
import sys,runpy,json,os
from pathlib import Path
root,store=Path(sys.argv[1]),Path(sys.argv[2])
def audit(event,args):
    if event.startswith(('socket.','subprocess.','os.exec','os.spawn')) or event in ('os.system','os.fork','os.posix_spawn'):
        raise AssertionError('forbidden external activity')
    if event in ('open','os.listdir','os.scandir') and isinstance(args[0],(str,bytes,os.PathLike)):
        value=os.fsdecode(args[0])
        if any(part in value for part in ('/data/','/jobs/','/etc/n8n','/run/video-factory','credentials','delivery.json','.env','database.sqlite')):
            raise AssertionError('forbidden private access')
sys.addaudithook(audit)
cli=root/'scripts/scout_topics.py'
for command,extra in [('init',[]),('ingest',['--fixture',str(root/'tests/fixtures/video_factory/topic_feed_synthetic.json')]),('show',[])]:
    sys.argv=[str(cli),command,'--store',str(store),*extra]
    try: runpy.run_path(str(cli),run_name='__main__')
    except SystemExit as exc: assert exc.code==0
assert not any(name in sys.modules for name in ('fastapi','pydantic','openai','httpx','video_factory.server','video_factory.state','video_factory.stages.research'))
"""
        child = self.child(script)
        out, err = child.communicate(timeout=15)
        self.assertEqual(0, child.returncode, err)
        self.assertEqual(3, len(out.splitlines()))
        self.assertEqual(t.FILES, {p.name for p in self.store.iterdir()})


if __name__ == "__main__":
    unittest.main()
