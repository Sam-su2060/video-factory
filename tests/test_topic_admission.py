"""F1e injected fixture accounting: no runtime, price feed or upstream mutation."""
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory import topic_admission as admission, topic_ledger as ledger, topic_selection as selection

FIXTURES = ROOT / "tests/fixtures/video_factory"
AS_OF = "2026-11-09T12:00:00Z"
NAMESPACE = "fixture-admission"
NOW = 1794225600


class TopicAdmissionTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="topic-admission-", dir="/tmp")))
        self.store, self.reservations, self.admissions = (self.root / n for n in ("ledger", "reservations", "admissions"))
        ledger.init_store(self.store)
        ledger.ingest_fixture(self.store, FIXTURES / "topic_scoring_synthetic.json")
        selection.init_store(self.store, self.reservations, namespace=NAMESPACE)
        self.policy = admission.FixturePolicy(**json.loads((FIXTURES / "topic_admission_synthetic.json").read_bytes()))
        self.now, self.space, self.switch = [NOW], {"free_bytes": 4096, "slots": 1}, [False]
        self.clock = Mock(side_effect=lambda: self.now[0])
        self.capacity = Mock(side_effect=lambda: dict(self.space))
        self.kill = Mock(side_effect=lambda: self.switch[0])
        self.api = self.client()
        self.api.init(*self.paths(), namespace=NAMESPACE)

    def client(self, **kwargs):
        return admission.SyntheticTopicAdmission(**dict(
            fixture_policy=self.policy, clock=self.clock, capacity=self.capacity, killswitch=self.kill, **kwargs))

    def paths(self):
        return self.store, self.reservations, self.admissions

    def packet(self, index=0, attempt="fixture-admission-attempt", as_of=AS_OF):
        binding = selection.selection_context(self.store, self.reservations, namespace=NAMESPACE, as_of=as_of)["binding"]
        return {"schema_version": 1, "mode": "synthetic_fixture", "binding": binding,
                **binding["orderedslate"][index], "attempt_id": attempt, "intent": "select", "declared_at": as_of}

    def request(self, index=0, attempt="fixture-admission-attempt", as_of=AS_OF, estimate=1000000):
        packet = self.packet(index, attempt, as_of)
        receipt = selection.reserve_topic(self.store, self.reservations, namespace=NAMESPACE, as_of=as_of, packet=packet)
        return {"selection_packet": packet, "as_of": as_of,
                "reservation_receipt_sha256": receipt["receipt_sha256"], "estimated_cost_microusd": estimate}

    def admit(self, request, api=None, **kwargs):
        return (api or self.api).admit(*self.paths(), namespace=NAMESPACE, request=request, **kwargs)

    def show(self, request, api=None, **kwargs):
        key = selection._key(request["selection_packet"], float("inf"))
        return (api or self.api).show(*self.paths(), namespace=NAMESPACE, reservation_key=key, **kwargs)

    def snapshot(self, path=None):
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in (path or self.admissions).iterdir()}

    def document(self):
        return json.loads((self.admissions / "admissions.json").read_bytes())

    def write_document(self, doc):
        (self.admissions / "admissions.json").write_bytes(ledger._encode(doc))

    def test_default_and_every_missing_or_spoof_injection_refuse_before_io_callbacks(self):
        full = {"fixture_policy": self.policy, "clock": self.clock, "capacity": self.capacity, "killswitch": self.kill}
        invalid = [{}, *({k: v for k, v in full.items() if k != missing} for missing in full)]
        invalid += [dict(full, fixture_policy=vars(self.policy)), dict(full, clock=NOW),
                    dict(full, capacity={"free_bytes": 4096, "slots": 1}), dict(full, killswitch=False)]
        for kwargs in invalid:
            api = admission.SyntheticTopicAdmission(**kwargs)
            for operation in (api.init, api.admit, api.show):
                for callback in (self.clock, self.capacity, self.kill):
                    callback.reset_mock()
                with patch.object(os, "open", side_effect=AssertionError("IO")), \
                        patch.object(Path, "lstat", side_effect=AssertionError("IO")), \
                        self.assertRaises(admission.TopicAdmissionError):
                    operation(self.root / "a", self.root / "b", self.root / "c", namespace=NAMESPACE)
                for callback in (self.clock, self.capacity, self.kill):
                    callback.assert_not_called()
        class Spoof(admission.FixturePolicy):
            pass
        full["fixture_policy"] = Spoof(**vars(self.policy))
        with self.assertRaises(admission.TopicAdmissionError):
            admission.SyntheticTopicAdmission(**full).init(*self.paths(), namespace=NAMESPACE)

    def test_private_exclusive_store_fixed_receipt_upstream_unchanged(self):
        self.assertEqual(admission.FILES, set(self.snapshot()))
        self.assertEqual(0o700, self.admissions.stat().st_mode & 0o777)
        for p in self.admissions.iterdir():
            self.assertEqual(0o600, p.stat().st_mode & 0o777)
        with self.assertRaises(FrozenInstanceError):
            self.policy.enabled = False
        request = self.request()
        before = [self.snapshot(p) for p in (self.store, self.reservations)]
        receipt = self.admit(request)
        self.assertEqual("admitted_synthetic", receipt["status"])
        self.assertEqual(NOW // 86400, receipt["utc_day"])
        self.assertEqual(1000000, receipt["estimated_cost_microusd"])
        for key, value in admission.fixed().items():
            self.assertEqual(value, receipt[key])
        self.assertEqual(before, [self.snapshot(p) for p in (self.store, self.reservations)])
        with self.assertRaises(admission.TopicAdmissionError):
            self.api.init(*self.paths(), namespace=NAMESPACE)

    def test_replay_show_before_all_current_guards_policy_protocol_source_and_rank(self):
        request = self.request()
        receipt = self.admit(request)
        before = self.snapshot()
        other_policy = replace(self.policy, enabled=False, valid_from=0, valid_until=1,
                               daily_ceiling_microusd=1, disk_floor_bytes=2**63-1)
        api = admission.SyntheticTopicAdmission(fixture_policy=other_policy,
            clock=Mock(side_effect=AssertionError("clock")), capacity=Mock(side_effect=AssertionError("capacity")),
            killswitch=Mock(side_effect=AssertionError("kill")))
        with patch.object(admission, "_sources", side_effect=AssertionError("sources")), \
                patch.object(selection, "show_reservation", side_effect=AssertionError("upstream show")), \
                patch.object(selection, "selection_context", side_effect=AssertionError("rank")), \
                patch.dict(admission.PROTOCOL, version="current-changed"), \
                patch.object(selection, "_sources", side_effect=AssertionError("selection source")):
            self.assertEqual(receipt, self.admit(json.dumps(request, indent=2).encode(), api))
            self.assertEqual(receipt, self.show(request, api))
        self.assertEqual(before, self.snapshot())
        receipt["generation"] = True
        self.assertFalse(self.show(request)["generation"])

    def test_existing_key_sole_identity_changed_request_conflicts(self):
        request = self.request()
        receipt = self.admit(request)
        before = self.snapshot()
        changes = [dict(request, estimated_cost_microusd=999999),
                   dict(request, reservation_receipt_sha256="a" * 64),
                   dict(request, as_of="2026-11-09T12:00:01Z")]
        changed = deepcopy(request)
        changed["selection_packet"]["declared_at"] = "2026-11-09T12:00:01Z"
        changes.append(changed)
        for value in changes:
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(value)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(receipt, self.show(request))

    def test_policy_closed_types_ranges_fixed_count_and_disabled_before_callbacks(self):
        for field, values in {
            "mode": ["live", None, True], "enabled": [1, None, "true"],
            "valid_from": [True, -1, NOW + 86400 * 10, 1.5],
            "valid_until": [False, 0, 253402300801, "future"],
            "daily_ceiling_microusd": [True, None, 0, -1, 2**63, 1.5, "1000000"],
            "disk_floor_bytes": [True, 0, -1, 2**63, 1.5], "daily_count": [True, 0, 2, None],
        }.items():
            for value in values:
                api = admission.SyntheticTopicAdmission(fixture_policy=replace(self.policy, **{field: value}),
                    clock=Mock(side_effect=AssertionError("clock")), capacity=self.capacity, killswitch=self.kill)
                with self.subTest(field=field, value=value), patch.object(os, "open", side_effect=AssertionError("IO")), self.assertRaises(admission.TopicAdmissionError):
                    api.init(*self.paths(), namespace=NAMESPACE)
        api = admission.SyntheticTopicAdmission(fixture_policy=replace(self.policy, enabled=False),
            clock=Mock(side_effect=AssertionError("clock")), capacity=self.capacity, killswitch=self.kill)
        with self.assertRaises(admission.TopicAdmissionError):
            api.init(*self.paths(), namespace=NAMESPACE)

    def test_money_known_positive_int64_exact_ceiling_overflow_and_spoof_fields(self):
        request = self.request()
        for amount in (None, True, 0, -1, 2**63, 0.5, "1000000", "unknown", 1000001):
            with self.subTest(amount=amount), self.assertRaises(admission.TopicAdmissionError):
                self.admit(dict(request, estimated_cost_microusd=amount))
        for field in ("daily_count", "free_bytes", "slots", "kill", "observed_epoch", "enabled", "actor", "price"):
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(dict(request, **{field: 1}))
        self.assertEqual(1000000, self.admit(request)["estimated_cost_microusd"])

    def test_clock_exact_epoch_utc_chronology_policy_halfopen_and_same_day(self):
        request = self.request()
        before = self.snapshot()
        for observed in (True, None, 1.5, str(NOW), -1, 253402300800, NOW - 1,
                         (NOW // 86400 + 1) * 86400, self.policy.valid_until):
            self.now[0] = observed
            with self.subTest(observed=observed), self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
        self.now[0] = NOW
        for text in ("2026-11-09T12:00:00+00:00", "2026-11-09T12:00:00.0Z", "2026-02-30T00:00:00Z", None):
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(dict(request, as_of=text))
        bad = deepcopy(request)
        bad["selection_packet"]["declared_at"] = "2026-11-09T12:00:01Z"
        with self.assertRaises(admission.TopicAdmissionError):
            self.admit(bad)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(NOW, self.admit(request)["observed_epoch"])
        # Exact lower validity boundary is admitted, upper boundary is refused.
        self.admissions = self.root / "boundary"
        self.policy = replace(self.policy, valid_from=NOW, valid_until=NOW + 1)
        self.api = self.client()
        self.api.init(*self.paths(), namespace=NAMESPACE)
        self.assertEqual(NOW, self.admit(request)["observed_epoch"])

    def test_capacity_integer_floor_slots_and_literal_false_killswitch(self):
        request = self.request()
        before = self.snapshot()
        for free, slots in ((4095, 1), (4096, 0), (True, 1), (4096, True),
                            (4096.0, 1), (4096, -1), (None, 1), (4096, "1")):
            self.space.update(free_bytes=free, slots=slots)
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
        self.space.update(free_bytes=4096, slots=1)
        for value in (True, None, 0, "false", [], {}):
            self.switch[0] = value
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
        self.switch[0] = False
        for value in ({}, {"free_bytes": 4096, "slots": 1, "extra": 1}, [4096, 1]):
            with patch.object(self.api, "capacity", return_value=value), self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
        self.assertEqual(before, self.snapshot())
        self.admit(request)

    def test_new_policy_cannot_loosen_or_reset_and_old_receipt_remains_historical(self):
        first, second = self.request(estimate=1), self.request(1, "fixture-second", estimate=1)
        receipt = self.admit(first)
        for policy in (replace(self.policy, daily_ceiling_microusd=2**63-1),
                       replace(self.policy, disk_floor_bytes=1), replace(self.policy, valid_until=MAX_TIME)):
            api = admission.SyntheticTopicAdmission(fixture_policy=policy, clock=self.clock, capacity=self.capacity, killswitch=self.kill)
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(second, api)
            self.assertEqual(receipt, self.admit(first, api))
        with self.assertRaises(admission.TopicAdmissionError):
            self.admit(second)
        self.assertEqual(1, len(self.document()["entries"]))

    def test_new_source_change_refuses_no_relabel_but_history_replays(self):
        first = self.request()
        original = admission._sources(float("inf"))
        for name in original:
            with patch.object(admission, "_sources", return_value=dict(original, **{name: "a" * 64})), self.assertRaises(admission.TopicAdmissionError):
                self.admit(first)
        receipt = self.admit(first)
        with patch.object(admission, "_sources", side_effect=AssertionError("reattest")):
            self.assertEqual(receipt, self.show(first))

    def test_new_requires_exact_existing_readonly_reservation_then_fresh_binding_never_reserves(self):
        packet = self.packet()
        request = {"selection_packet": packet, "as_of": AS_OF, "reservation_receipt_sha256": "a" * 64, "estimated_cost_microusd": 1}
        with patch.object(selection, "reserve_topic", side_effect=AssertionError("reserve forbidden")), self.assertRaises(admission.TopicAdmissionError):
            self.admit(request)
        request = self.request()
        before = self.snapshot(self.reservations)
        for mutation in ("receipt", "payload", "context"):
            bad = deepcopy(request)
            if mutation == "receipt":
                bad["reservation_receipt_sha256"] = "a" * 64
            elif mutation == "payload":
                bad["selection_packet"]["declared_at"] = "2026-11-09T12:00:01Z"
                self.now[0] = NOW + 1
            else:
                batch = json.loads((FIXTURES / "topic_scoring_synthetic.json").read_bytes())
                batch["batch_id"] = "fixture-new-history"
                ledger.ingest_batch(self.store, batch)
            with patch.object(selection, "reserve_topic", side_effect=AssertionError("reserve forbidden")), self.assertRaises(admission.TopicAdmissionError):
                self.admit(bad)
        self.assertEqual(before, self.snapshot(self.reservations))

    def test_atomic_count_derived_daily_reset_without_release_or_refunds(self):
        first, second = self.request(estimate=1), self.request(1, "fixture-second", estimate=1)
        self.admit(first)
        with self.assertRaises(admission.TopicAdmissionError):
            self.admit(second)
        tomorrow = "2026-11-10T00:00:00Z"
        self.now[0] = (NOW // 86400 + 1) * 86400
        third = self.request(2, "fixture-third", as_of=tomorrow, estimate=1)
        self.admit(third)
        self.assertEqual(2, len(self.document()["entries"]))
        self.assertFalse(hasattr(self.api, "release"))
        self.assertFalse(hasattr(self.api, "reset"))

    def test_nonrollback_against_all_history_and_day_stability_through_callbacks(self):
        request = self.request()
        before = self.snapshot()
        readings = iter([NOW, NOW - 1])
        with patch.object(self.api, "clock", side_effect=lambda: next(readings)), self.assertRaises(admission.TopicAdmissionError):
            self.admit(request)
        def cross_midnight():
            self.now[0] = (NOW // 86400 + 1) * 86400
            return dict(self.space)
        with patch.object(self.api, "capacity", side_effect=cross_midnight), self.assertRaises(admission.TopicAdmissionError):
            self.admit(request)
        self.assertEqual(before, self.snapshot())
        self.now[0] = NOW
        self.admit(request)
        tomorrow = "2026-11-10T00:00:00Z"
        other = self.request(1, "fixture-tomorrow", as_of=tomorrow, estimate=1)
        self.now[0] = admission._epoch(tomorrow)
        self.admit(other)
        new = self.request(2, "fixture-third", estimate=1)
        self.now[0] = NOW
        with self.assertRaises(admission.TopicAdmissionError):
            self.admit(new)

    def test_each_final_guard_clock_capacity_kill_rechecked_and_uncertainty_not_refunded(self):
        request = self.request()
        original_replace = os.replace
        replaced = [False]
        def replace_then(*args):
            original_replace(*args)
            replaced[0] = True
            self.switch[0] = True
        with patch.object(os, "replace", side_effect=replace_then), self.assertRaises(admission.TopicAdmissionError):
            self.admit(request)
        self.assertTrue(replaced[0])
        self.assertEqual(1, len(self.document()["entries"]))
        self.assertEqual(self.show(request), self.admit(request))  # No switch call on replay.
        self.assertTrue(self.switch[0])

    def test_all_history_reconstructs_receipts_times_policy_counters_and_fixed_flags(self):
        first = self.request()
        self.admit(first)
        tomorrow = "2026-11-10T00:00:00Z"
        self.now[0] = admission._epoch(tomorrow)
        second = self.request(1, "fixture-second", as_of=tomorrow)
        self.admit(second)
        original = deepcopy(self.document())
        mutations = []
        for key, value in (("observed_epoch", NOW - 1), ("receipt", {}), ("request", {})):
            bad = deepcopy(original)
            bad["entries"][1][key] = value
            mutations.append(bad)
        for flag in (True, 1):
            bad = deepcopy(original)
            receipt = bad["entries"][1]["receipt"]
            receipt["generation"] = flag
            receipt["receipt_sha256"] = admission._hash({k: v for k, v in receipt.items() if k != "receipt_sha256"}, float("inf"))
            mutations.append(bad)
        bad = deepcopy(original)
        bad["entries"].append(deepcopy(bad["entries"][0]))
        mutations.append(bad)
        bad = deepcopy(original)
        bad["day_totals"] = {}
        mutations.append(bad)
        for bad in mutations:
            self.write_document(bad)
            before = self.snapshot()
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(first)
            with self.assertRaises(admission.TopicAdmissionError):
                self.show(first)
            self.assertEqual(before, self.snapshot())
        self.write_document(original)
        self.assertEqual("admitted_synthetic", self.show(first)["status"])

    def test_closed_bounded_json_duplicate_keys_nodes_depth_bytes_and_entries(self):
        request = self.request()
        for bad in (dict(request, extra="x" * 2049), dict(request, extra=[0] * 257),
                    dict(request, extra=[[0] * 255 for _ in range(17)]),
                    dict(request, extra=2**63), b" " * (ledger.MAX_BYTES + 1),
                    b"[" * 10 + b"]" * 10, b'{"x":NaN}', b"\xff"):
            with patch.object(ledger, "_encode", side_effect=AssertionError("encode")), self.assertRaises(admission.TopicAdmissionError):
                self.admit(bad)
        raw = ledger._encode(request)
        field = b'"estimated_cost_microusd":1000000'
        with self.assertRaises(admission.TopicAdmissionError):
            self.admit(raw.replace(field, field + b"," + field))
        with patch.object(admission, "MAX_ENTRIES", 0), self.assertRaises(admission.TopicAdmissionError):
            self.admit(request)
        self.admit(request)
        original = (self.admissions / "admissions.json").read_bytes()
        for raw in (b"{" + b" " * ledger.MAX_BYTES, b"{}", b"{", ledger._encode(dict(self.document(), entries=[{}] * 33))):
            (self.admissions / "admissions.json").write_bytes(raw)
            with self.assertRaises(admission.TopicAdmissionError):
                self.show(request)
        (self.admissions / "admissions.json").write_bytes(original)

    def test_disjoint_equal_nested_upstream_paths_refuse_before_mkdir(self):
        for upstream in (self.store, self.reservations):
            for path in (upstream, upstream / "nested", upstream.parent):
                with patch.object(Path, "mkdir", side_effect=AssertionError("mkdir")), self.assertRaises(admission.TopicAdmissionError):
                    self.api.init(self.store, self.reservations, path, namespace=NAMESPACE)

    def test_owner_namespace_paths_uuid_policy_and_copy_move_refuse(self):
        request = self.request()
        self.admit(request)
        original = self.admissions
        copied = self.root / "copy"
        shutil.copytree(original, copied)
        self.admissions = copied
        with self.assertRaises(admission.TopicAdmissionError):
            self.show(request)
        self.admissions = original
        with self.assertRaises(admission.TopicAdmissionError):
            self.api.show(*self.paths(), namespace="fixture-other", reservation_key=selection._key(request["selection_packet"], float("inf")))
        owner_path = original / "owner.json"
        raw = owner_path.read_bytes()
        for field, value in (("store_uuid", "bad"), ("ledger_uuid", "bad"),
                             ("reservations_context_sha256", "a" * 64), ("policy", {}), ("extra", 1)):
            owner_path.write_bytes(ledger._encode(dict(json.loads(raw), **{field: value})))
            with self.assertRaises(admission.TopicAdmissionError):
                self.show(request)
        owner_path.write_bytes(raw)
        moved = self.root / "moved"
        original.rename(moved)
        self.admissions = moved
        with self.assertRaises(admission.TopicAdmissionError):
            self.show(request)

    def test_partial_pending_foreign_links_modes_preserved_without_cleanup(self):
        request = self.request()
        for name in ("admissions.pending", "foreign", "admissions.json-journal"):
            path = self.admissions / name
            path.write_bytes(b"preserve")
            before = self.snapshot()
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
            self.assertEqual(before, self.snapshot())
            path.unlink()
        for name in admission.FILES:
            p = self.admissions / name
            p.chmod(0o644)
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
            p.chmod(0o600)
            alias = self.root / "alias"
            os.link(p, alias)
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
            alias.unlink()
            saved = self.root / "saved"
            p.rename(saved)
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
            p.symlink_to(saved)
            with self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
            p.unlink()
            saved.rename(p)
        self.admissions.chmod(0o755)
        with self.assertRaises(admission.TopicAdmissionError):
            self.admit(request)

    def test_pending_exclusive_fsync_directory_order_old_bytes_and_readback(self):
        request = self.request()
        original_create, original_sync, original_replace = ledger._create, ledger._sync_dir, os.replace
        events = []
        def create(path, raw=b""):
            events.append("create")
            self.assertEqual("admissions.pending", path.name)
            original_create(path, raw)
        def sync(path):
            events.append("sync")
            original_sync(path)
        def replace_file(src, dst):
            events.append("replace")
            original_replace(src, dst)
        with patch.object(ledger, "_create", side_effect=create), patch.object(ledger, "_sync_dir", side_effect=sync), patch.object(os, "replace", side_effect=replace_file):
            self.admit(request)
        self.assertEqual(["create", "sync", "replace", "sync"], events)

    def test_fsync_failures_pending_preserved_or_postreplace_replayable(self):
        request = self.request()
        original_fsync = os.fsync
        for boundary in (1, 2, 3):
            self.admissions = self.root / ("fsync-" + str(boundary))
            self.api.init(*self.paths(), namespace=NAMESPACE)
            count = [0]
            def fail(fd):
                count[0] += 1
                if count[0] == boundary:
                    raise OSError("synthetic fsync failure")
                original_fsync(fd)
            with patch.object(os, "fsync", side_effect=fail), self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
            before = self.snapshot()
            if boundary < 3:
                self.assertIn("admissions.pending", before)
                with self.assertRaises(admission.TopicAdmissionError):
                    self.admit(request)
            else:
                self.assertEqual(self.show(request), self.admit(request))
            self.assertEqual(before, self.snapshot())

    def test_old_bytes_pending_and_postreplace_foreign_substitution_not_adopted(self):
        request = self.request()
        for target in ("admissions.json", "owner.json", "admissions.pending"):
            self.admissions = self.root / target.replace(".", "-")
            self.api.init(*self.paths(), namespace=NAMESPACE)
            old = (self.admissions / "admissions.json").read_bytes()
            original = ledger._sync_dir
            def substitute(path):
                original(path)
                (path / target).write_bytes(b"{}")
            with patch.object(ledger, "_sync_dir", side_effect=substitute), patch.object(os, "replace", side_effect=AssertionError("lost update")), self.assertRaises(admission.TopicAdmissionError):
                self.admit(request)
            self.assertTrue((self.admissions / "admissions.pending").exists())
            if target != "admissions.json":
                self.assertEqual(old, (self.admissions / "admissions.json").read_bytes())
        self.admissions = self.root / "post-substitution"
        self.api.init(*self.paths(), namespace=NAMESPACE)
        original = os.replace
        def substitute(src, dst):
            original(src, dst)
            dst.write_bytes(b"{}")
        with patch.object(os, "replace", side_effect=substitute), self.assertRaises(admission.TopicAdmissionError):
            self.admit(request)
        self.assertEqual(b"{}", (self.admissions / "admissions.json").read_bytes())
        with self.assertRaises(admission.TopicAdmissionError):
            self.admit(request)

    def test_readback_error_and_late_close_deadline_refuse_ack_preserve_history(self):
        request = self.request()
        original_replace, original_read = os.replace, ledger._read
        replaced = [False]
        def replaced_file(src, dst):
            original_replace(src, dst)
            replaced[0] = True
        def readback_error(path, *args, **kwargs):
            if replaced[0] and path == self.admissions / "admissions.json":
                raise OSError("synthetic readback failure")
            return original_read(path, *args, **kwargs)
        with patch.object(os, "replace", side_effect=replaced_file), patch.object(ledger, "_read", side_effect=readback_error), self.assertRaises(admission.TopicAdmissionError):
            self.admit(request)
        self.assertTrue(replaced[0])
        self.assertEqual(1, len(self.document()["entries"]))
        before = self.snapshot()
        original_close = os.close
        lock_inode = (self.admissions / ".lock").stat().st_ino
        for operation in (lambda: self.admit(request, timeout=30), lambda: self.show(request, timeout=30)):
            monotonic = [100.0]
            closed = []
            def late(fd):
                is_lock = os.fstat(fd).st_ino == lock_inode
                original_close(fd)
                if is_lock:
                    closed.append(True)
                    monotonic[0] = 200.0
            with patch.object(time, "monotonic", side_effect=lambda: monotonic[0]), patch.object(os, "close", side_effect=late), self.assertRaises(admission.TopicAdmissionError):
                operation()
            self.assertEqual([True], closed)
            self.assertEqual(before, self.snapshot())
        self.assertEqual(self.show(request), self.admit(request))

    def test_postreplace_deadline_and_new_admission_late_close_are_uncertain_not_refunds(self):
        request = self.request()
        original_replace, original_close = os.replace, os.close
        for boundary in ("replace", "close"):
            self.admissions = self.root / ("late-" + boundary)
            self.api.init(*self.paths(), namespace=NAMESPACE)
            lock_inode = (self.admissions / ".lock").stat().st_ino
            monotonic = [100.0]
            def late_replace(src, dst):
                original_replace(src, dst)
                if boundary == "replace":
                    monotonic[0] = 200.0
            def late_close(fd):
                is_lock = os.fstat(fd).st_ino == lock_inode
                original_close(fd)
                if boundary == "close" and is_lock:
                    monotonic[0] = 200.0
            with patch.object(time, "monotonic", side_effect=lambda: monotonic[0]), \
                    patch.object(os, "replace", side_effect=late_replace), patch.object(os, "close", side_effect=late_close), self.assertRaises(admission.TopicAdmissionError):
                self.admit(request, timeout=30)
            self.assertEqual(1, len(self.document()["entries"]))
            before = self.snapshot()
            self.assertEqual(self.show(request), self.admit(request))
            self.assertEqual(before, self.snapshot())

    def test_final_prewrite_prereplace_postreplace_and_ack_guards_time_capacity_switch(self):
        request = self.request()
        original_guard = self.api._guard
        for field in ("clock", "capacity", "switch"):
            # Six guard rounds: initial, post-context, pre-write, pre-replace,
            # post-readback, post-lock-close acknowledgement.
            for round_number in range(2, 7):
                self.now[0], self.space["slots"], self.switch[0] = NOW, 1, False
                self.admissions = self.root / (field + str(round_number))
                self.api.init(*self.paths(), namespace=NAMESPACE)
                count = [0]
                def changed(*args, **kwargs):
                    count[0] += 1
                    if count[0] == round_number:
                        if field == "clock":
                            self.now[0] = (NOW // 86400 + 1) * 86400
                        elif field == "capacity":
                            self.space["slots"] = 0
                        else:
                            self.switch[0] = True
                    return original_guard(*args, **kwargs)
                with patch.object(self.api, "_guard", side_effect=changed), self.assertRaises(admission.TopicAdmissionError):
                    self.admit(request)
                before = self.snapshot()
                if round_number == 4:
                    self.assertIn("admissions.pending", before)
                    with self.assertRaises(admission.TopicAdmissionError):
                        self.admit(request)
                elif round_number >= 5:
                    self.assertEqual(1, len(self.document()["entries"]))
                    self.assertEqual(self.show(request), self.admit(request))
                else:
                    self.assertEqual([], self.document()["entries"])
                self.assertEqual(before, self.snapshot())

    def child(self, script, *args):
        child = subprocess.Popen([sys.executable, "-S", "-c", script, str(ROOT / "video-factory/app"), *map(str, args)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={"PYTHONDONTWRITEBYTECODE": "1"})
        def cleanup():
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=10)
        self.addCleanup(cleanup)
        return child

    def ready(self, child):
        readable, _, _ = select.select([child.stdout], [], [], 10)
        self.assertTrue(readable, "child timeout")
        self.assertEqual("READY\n", child.stdout.readline())

    def child_request(self, request, name="request.json"):
        path = self.root / name
        path.write_bytes(ledger._encode(request))
        return path

    def test_actual_owned_child_prepost_replace_sigkill_preserves_or_replays(self):
        request = self.request()
        packet = self.child_request(request)
        for boundary in ("before", "after"):
            self.admissions = self.root / boundary
            self.api.init(*self.paths(), namespace=NAMESPACE)
            child = self.child(CHILD + """
original=os.replace
def boundary(src,dst):
    if sys.argv[7]=='before': print('READY',flush=True); sys.stdin.readline()
    original(src,dst)
    if sys.argv[7]=='after': print('READY',flush=True); sys.stdin.readline()
os.replace=boundary
api.admit(*paths,namespace='fixture-admission',request=request)
""", *self.paths(), packet, FIXTURES / "topic_admission_synthetic.json", boundary)
            self.ready(child)
            child.kill()
            child.communicate(timeout=10)
            self.assertEqual(-9, child.returncode)
            before = self.snapshot()
            if boundary == "before":
                self.assertIn("admissions.pending", before)
                self.assertEqual([], self.document()["entries"])
                with self.assertRaises(admission.TopicAdmissionError):
                    self.admit(request)
                with self.assertRaises(admission.TopicAdmissionError):
                    self.show(request)
            else:
                self.assertNotIn("admissions.pending", before)
                self.assertEqual(1, len(self.document()["entries"]))
                self.assertEqual(self.show(request), self.admit(request))
            self.assertEqual(before, self.snapshot())

    def test_actual_competing_writers_same_key_and_daily_count_one_winner(self):
        first, second = self.request(estimate=600000), self.request(1, "fixture-other", estimate=600000)
        for case in ("same-key", "daily-count"):
            self.admissions = self.root / case
            self.api.init(*self.paths(), namespace=NAMESPACE)
            requests = [first, first if case == "same-key" else second]
            children = [self.child(CHILD + """
print('READY',flush=True)
sys.stdin.readline()
try: print(json.dumps(api.admit(*paths,namespace='fixture-admission',request=request)),flush=True)
except ValueError: print('REFUSED',flush=True)
""", *self.paths(), self.child_request(r, case + str(i)), FIXTURES / "topic_admission_synthetic.json") for i, r in enumerate(requests)]
            for child in children:
                self.ready(child)
            for child in children:
                child.stdin.write("go\n")
                child.stdin.flush()
            results = [c.communicate(timeout=15)[0].strip() for c in children]
            self.assertTrue(any(r != "REFUSED" for r in results))
            self.assertEqual(1, len(self.document()["entries"]))
            if case == "daily-count":
                self.assertEqual(1, sum(r != "REFUSED" for r in results))
            winner = requests[next(i for i, r in enumerate(results) if r != "REFUSED")]
            self.assertEqual(self.show(winner), self.admit(winner))

    def test_actual_nonblocking_lock_contention_refuses_without_changes(self):
        request = self.request()
        child = self.child("""
import sys,fcntl
fd=open(sys.argv[2]+'/.lock','r')
fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
print('READY',flush=True)
sys.stdin.readline()
""", self.admissions)
        self.ready(child)
        before = self.snapshot()
        with self.assertRaises(admission.TopicAdmissionError):
            self.admit(request)
        self.assertEqual(before, self.snapshot())
        child.communicate("done\n", timeout=10)

    def test_audited_site_disabled_new_and_replay_upstream_readonly_no_runtime_network(self):
        request = self.request()
        packet = self.child_request(request)
        before = [self.snapshot(p) for p in (self.store, self.reservations)]
        script = CHILD + """
root=Path(paths[2])
replay=sys.argv[7]=='replay'
def audit(event,args):
    if event.startswith(('socket.','subprocess.','os.exec','os.spawn')) or event in ('os.system','os.fork','os.posix_spawn','os.remove','os.link','os.symlink'):
        raise AssertionError('external mutation')
    if event in ('open','os.listdir','os.scandir') and isinstance(args[0],(str,bytes,os.PathLike)):
        value=os.fsdecode(args[0])
        assert not any(s in value for s in ('/data/','/jobs/','/etc/n8n','/run/video-factory','credentials','delivery.json','.env','database.sqlite'))
        if event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|os.O_WRONLY|os.O_RDWR):
            if Path(value).name=='.lock':
                assert Path(value).parent in (Path(paths[0]),Path(paths[1])) and args[2] & os.O_RDWR
                assert not args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND)
            else:
                assert not replay and Path(value).parent==root and Path(value).name=='admissions.pending'
    if event=='os.rename':
        assert not replay and Path(args[0])==root/'admissions.pending' and Path(args[1])==root/'admissions.json'
    if event=='sqlite3.connect': assert 'mode=ro&immutable=1' in str(args[0])
sys.addaudithook(audit)
s.reserve_topic=lambda *a,**k: (_ for _ in ()).throw(AssertionError('reserve'))
if replay:
    api.clock=api.capacity=api.killswitch=lambda: (_ for _ in ()).throw(AssertionError('guards'))
    s.selection_context=s.show_reservation=lambda *a,**k: (_ for _ in ()).throw(AssertionError('current upstream'))
result=api.admit(*paths,namespace='fixture-admission',request=request)
assert api.show(*paths,namespace='fixture-admission',reservation_key=result['reservation_key'])==result
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','video_factory.server','video_factory.state'))
print(json.dumps(result),flush=True)
"""
        outputs = []
        for mode in ("new", "replay"):
            child = self.child(script, *self.paths(), packet, FIXTURES / "topic_admission_synthetic.json", mode)
            out, err = child.communicate(timeout=15)
            self.assertEqual(0, child.returncode, err)
            outputs.append(json.loads(out))
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(before, [self.snapshot(p) for p in (self.store, self.reservations)])


MAX_TIME = 253402300800
CHILD = """
import sys,json,os
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from video_factory import topic_admission as a,topic_selection as s
paths=sys.argv[2:5]
request=json.loads(Path(sys.argv[5]).read_bytes())
policy=a.FixturePolicy(**json.loads(Path(sys.argv[6]).read_bytes()))
api=a.SyntheticTopicAdmission(fixture_policy=policy,clock=lambda:1794225600,
    capacity=lambda:{'free_bytes':4096,'slots':1},killswitch=lambda:False)
"""


if __name__ == "__main__":
    unittest.main()
