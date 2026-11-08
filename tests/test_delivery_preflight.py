"""Synthetic protocol contracts only: no network, delivery writes or qualification."""
from copy import deepcopy
import itertools
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.stages import delivery_preflight as d, review as r, attachments as a
from video_factory.state import atomic_write_json, digest
from test_attachments import attachment_fixture, fake_renderer, runner, IMAGE, SOURCE

CLI = ROOT / "scripts/preflight_video_delivery.py"
FIXTURE = ROOT / "tests/fixtures/video_factory/delivery_preflight_synthetic.json"


class DeliveryPreflightTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix="preflight-shared-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.shared.cleanup)
        root = Path(cls.shared.name)
        attachment_fixture(root)
        seo = {"youtube_title": "PRIVATE TITLE", "youtube_description": "PRIVATE DESCRIPTION",
               "youtube_tags": ["PRIVATE TAG"], "pinned_comment": "PRIVATE COMMENT"}
        atomic_write_json(root / "seo.json", seo)
        atomic_write_json(root / "script.json", {"title": "PRIVATE SCRIPT"})
        atomic_write_json(root / "quality.json", {"notes": "PRIVATE QC"})
        a.prepare_attachments(root, image=IMAGE, source=SOURCE, runner=runner, renderer=fake_renderer)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="preflight-test-", dir="/tmp/opencode"))
        self.root = Path(self.temp) / "job_fixture"
        shutil.copytree(self.shared.name, self.root)
        self.revision = self.open()["review"]["revision"]
        self.context = self.get_context()
        self.packet = json.loads(FIXTURE.read_text())
        self.packet["context_sha256"] = self.context["context_sha256"]
        for key in ("media_sha256", "metadata_sha256"):
            self.packet["video"][key] = self.context["hashes"][key]
        for kind in ("thumbnail", "caption"):
            attempt = self.packet[kind + "_attempts"][0]
            attempt["artifact_sha256"] = self.context["hashes"][kind + "_sha256"]
            observation = {**self.packet["video"], "artifact_sha256": attempt["artifact_sha256"]}
            if kind == "caption":
                observation["track_id"] = "fixture-track-alpha"
            attempt["reconciliation"]["observations"] = [observation]

    def open(self, **kwargs):
        return r.open_review(self.root, disclosure=kwargs.pop("disclosure", "not_required"),
            reason=kwargs.pop("reason", "PRIVATE REASON"), realism=kwargs.pop("realism", "non_realistic"),
            actor="PRIVATE ACTOR", notes="PRIVATE NOTES", **kwargs)

    def get_context(self, **kwargs):
        return d.delivery_context(self.root, expected_revision=kwargs.pop("expected_revision", self.revision), **kwargs)

    def evaluate(self, packet=None, **kwargs):
        return d.evaluate_delivery(self.root, expected_revision=kwargs.pop("expected_revision", self.revision),
                                   packet=self.packet if packet is None else packet, **kwargs)

    def cli(self, command, *args):
        return subprocess.run([sys.executable, "-S", str(CLI), command, "--job-dir", str(self.root), *args],
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=20)

    def assert_fixed(self, value):
        for key, fixed in d._fixed().items():
            self.assertEqual(fixed, value[key])

    def projection(self, packet):
        return d._evaluate(d._packet(packet), self.context, time.monotonic() + 5)

    def history(self, kind="caption", state="uncertain"):
        earlier = deepcopy(self.packet[kind + "_attempts"][0])
        earlier["attempt_id"] = "fixture-attempt-earlier"
        earlier["events"] = [{"sequence": i, "state": v} for i, v in enumerate(
            ["pending"] if state == "pending" else ["pending", "in_progress"] if state == "in_progress" else
            ["pending", "in_progress", state], 1)]
        self.packet[kind + "_attempts"].insert(0, earlier)
        return earlier

    def test_context_allowlist_and_simulated_all_pass_never_qualify(self):
        result = self.evaluate()
        self.assertEqual("synthetic_simulation", result["mode"])
        self.assertEqual("simulated_pass", result["simulation_status"])
        self.assertEqual("blocked", result["shared_upload_qc"]["status"])
        self.assertEqual("offline_context", self.context["mode"])
        self.assertEqual(set(d._fixed()) | {"mode", "context_sha256", "hashes", "shared_upload_qc", "review_intent", "disclosure"}, set(self.context))
        self.assertEqual(set(d._fixed()) | {"mode", "simulation_status", "context_sha256", "packet_sha256", "gates", "attachments", "shared_upload_qc"}, set(result))
        self.assertEqual(8, len(result["live_checks"]))
        for value in (self.context, result):
            self.assert_fixed(value)
            raw = json.dumps(value)
            for text in ("PRIVATE", "fixture-video", "fixture-channel", "fixture-track", str(self.root), "reason", "actor", "notes"):
                self.assertNotIn(text, raw)
        self.assertEqual(set(d.GATES), set(result["gates"]))

    def test_read_only_preserves_originals_and_all_supplied_histories(self):
        self.history(state="uncertain")
        saved_packet = deepcopy(self.packet)
        before = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        for _ in range(2):
            result = self.evaluate()
            self.assertEqual("simulated_ambiguous", result["attachments"]["caption"]["result"])
        self.assertEqual(saved_packet, self.packet)
        self.assertEqual(before, {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_every_gate_all_nine_declared_simulated_cases(self):
        expected = {("yes", "pass"): "simulated_pass", ("yes", "fail"): "simulated_conflict",
            ("yes", "unknown"): "simulated_unknown", ("no", "pass"): "simulated_conflict",
            ("no", "fail"): "simulated_fail", ("no", "unknown"): "simulated_fail",
            ("unknown", "pass"): "simulated_unknown", ("unknown", "fail"): "simulated_fail",
            ("unknown", "unknown"): "simulated_unknown"}
        for gate, (declared, simulated) in itertools.product(d.GATES, expected):
            packet = deepcopy(self.packet)
            packet["declared_gates"][gate], packet["simulated_gates"][gate] = declared, simulated
            result = self.projection(packet)
            with self.subTest(gate=gate, declared=declared, simulated=simulated):
                self.assertEqual(expected[(declared, simulated)], result["gates"][gate])
                self.assertEqual("simulated_pass" if (declared, simulated) == ("yes", "pass") else "simulated_unresolved", result["simulation_status"])
                self.assert_fixed(result)

    def test_missing_or_extra_or_invalid_gate_refuses(self):
        for name in ("declared_gates", "simulated_gates"):
            for gate in d.GATES:
                for bad in (None, True, "approved", 1, [], {}):
                    packet = deepcopy(self.packet)
                    packet[name][gate] = bad
                    with self.subTest(name=name, gate=gate, bad=bad), self.assertRaises(ValueError):
                        self.projection(packet)
                packet = deepcopy(self.packet)
                del packet[name][gate]
                with self.assertRaises(ValueError):
                    self.projection(packet)
            packet = deepcopy(self.packet)
            packet[name]["extra"] = "unknown"
            with self.assertRaises(ValueError):
                self.projection(packet)

    def test_attempt_states_and_absence_never_mean_attachment_success(self):
        for kind, state in itertools.product(("thumbnail", "caption"), d.STATES):
            packet = deepcopy(self.packet)
            attempt = packet[kind + "_attempts"][0]
            attempt["events"] = [{"sequence": i, "state": v} for i, v in enumerate(
                ["pending"] if state == "pending" else ["pending", "in_progress"] if state == "in_progress" else
                ["pending", "in_progress", state], 1)]
            attempt["reconciliation"] = {"outcome": "absent", "observations": []}
            result = self.projection(packet)
            self.assertEqual("simulated_unresolved", result["attachments"][kind]["result"])
            self.assertEqual(state, result["attachments"][kind]["history"][0]["state"])
            self.assert_fixed(result)

    def test_earlier_pending_active_uncertain_and_acknowledged_not_hidden(self):
        for kind, state in itertools.product(("thumbnail", "caption"), ("pending", "in_progress", "uncertain", "acknowledged")):
            packet = deepcopy(self.packet)
            self.history(kind, state)
            result = self.evaluate()
            self.assertEqual("simulated_ambiguous", result["attachments"][kind]["result"])
            self.assertEqual(state, result["attachments"][kind]["history"][0]["state"])
            self.assertEqual("acknowledged", result["attachments"][kind]["history"][1]["state"])
            self.assertEqual("simulated_unresolved", result["simulation_status"])
            self.assert_fixed(result)
            self.packet = packet

    def test_multiple_active_attempts_explicitly_ambiguous(self):
        self.history(state="pending")
        self.packet["caption_attempts"][1]["events"] = [{"sequence": 1, "state": "pending"}]
        self.assertEqual("simulated_ambiguous", self.evaluate()["attachments"]["caption"]["result"])

    def test_failed_absent_history_retained_but_never_authorizes_retry(self):
        earlier = self.history(state="failed")
        earlier["reconciliation"] = {"outcome": "absent", "observations": []}
        result = self.evaluate()
        self.assertEqual("simulated_acknowledged", result["attachments"]["caption"]["result"])
        self.assertEqual("failed", result["attachments"]["caption"]["history"][0]["state"])
        self.assert_fixed(result)

    def test_caption_conflicting_tracks_across_history_never_last_wins(self):
        earlier = self.history(state="failed")
        earlier["reconciliation"]["outcome"] = "absent"
        earlier["reconciliation"]["observations"][0]["track_id"] = "fixture-track-other"
        result = self.evaluate()
        self.assertEqual("simulated_ambiguous", result["attachments"]["caption"]["result"])
        # Conflict remains even when earlier claimed absence has no otherwise exact channel/metadata.
        earlier["reconciliation"]["observations"][0]["channel_id"] = "fixture-channel-other"
        self.assertEqual("simulated_ambiguous", self.evaluate()["attachments"]["caption"]["result"])

    def test_caption_requires_one_unique_fixture_track(self):
        for observations in ([], [None], ["fixture-track-alpha", "fixture-track-alpha"], ["fixture-track-alpha", "fixture-track-other"]):
            packet = deepcopy(self.packet)
            original = packet["caption_attempts"][0]["reconciliation"]["observations"][0]
            packet["caption_attempts"][0]["reconciliation"]["observations"] = [{**original, "track_id": track} for track in observations]
            self.assertNotEqual("simulated_acknowledged", self.projection(packet)["attachments"]["caption"]["result"])
        packet = deepcopy(self.packet)
        del packet["caption_attempts"][0]["reconciliation"]["observations"][0]["track_id"]
        with self.assertRaises(ValueError):
            self.projection(packet)

    def test_matching_absent_ambiguous_and_missing_observations(self):
        for kind, outcome, count in itertools.product(("thumbnail", "caption"), ("match", "absent", "ambiguous"), (0, 1, 2)):
            packet = deepcopy(self.packet)
            rec = packet[kind + "_attempts"][0]["reconciliation"]
            rec["outcome"], rec["observations"] = outcome, rec["observations"] * count
            result = self.projection(packet)
            self.assertEqual("simulated_acknowledged" if outcome == "match" and count == 1 else "simulated_unresolved", result["attachments"][kind]["result"])

    def test_each_observation_binding_mismatch_remains_unresolved(self):
        for kind, field in itertools.product(("thumbnail", "caption"), ("video_id", "channel_id", "media_sha256", "metadata_sha256", "artifact_sha256")):
            packet = deepcopy(self.packet)
            packet[kind + "_attempts"][0]["reconciliation"]["observations"][0][field] = (
                "fixture-video-other" if field == "video_id" else "fixture-channel-other" if field == "channel_id" else "f" * 64)
            self.assertEqual("simulated_unresolved", self.projection(packet)["attachments"][kind]["result"])

    def test_mismatched_attempt_artifact_cannot_succeed(self):
        for kind in ("thumbnail", "caption"):
            packet = deepcopy(self.packet)
            packet[kind + "_attempts"][0]["artifact_sha256"] = "f" * 64
            self.assertEqual("simulated_unresolved", self.projection(packet)["attachments"][kind]["result"])

    def test_mismatched_earlier_artifact_cannot_be_hidden_by_failed_absent(self):
        earlier = self.history(state="failed")
        earlier["artifact_sha256"] = "f" * 64
        earlier["reconciliation"] = {"outcome": "absent", "observations": []}
        self.assertEqual("simulated_ambiguous", self.evaluate()["attachments"]["caption"]["result"])

    def test_uncertain_with_exact_match_is_still_unresolved_never_retry(self):
        for kind in ("thumbnail", "caption"):
            self.packet[kind + "_attempts"][0]["events"][-1]["state"] = "uncertain"
        result = self.evaluate()
        for value in result["attachments"].values():
            self.assertEqual("simulated_unresolved", value["result"])
            self.assertEqual("uncertain", value["history"][0]["state"])
        self.assert_fixed(result)

    def test_missing_attempts_are_independent_not_inferred_from_video(self):
        for kind in ("thumbnail", "caption"):
            packet = deepcopy(self.packet)
            packet[kind + "_attempts"] = []
            result = self.projection(packet)
            self.assertEqual("simulated_not_attempted", result["attachments"][kind]["result"])
            self.assertEqual("simulated_unresolved", result["simulation_status"])

    def test_duplicate_attempt_ids_cross_kind_or_history_refuse(self):
        packet = deepcopy(self.packet)
        packet["caption_attempts"][0]["attempt_id"] = packet["thumbnail_attempts"][0]["attempt_id"]
        with self.assertRaisesRegex(ValueError, "duplicate_attempt"):
            self.projection(packet)
        packet = deepcopy(self.packet)
        packet["caption_attempts"] *= 2
        with self.assertRaisesRegex(ValueError, "duplicate_attempt"):
            self.projection(packet)

    def test_event_replays_reordering_skips_and_post_terminal_events_refuse(self):
        cases = [[], ["in_progress"], ["acknowledged"], ["pending", "acknowledged"], ["pending", "pending"],
                 ["pending", "in_progress", "in_progress"], ["pending", "in_progress", "pending"],
                 ["pending", "in_progress", "uncertain", "acknowledged"]]
        for states in cases:
            packet = deepcopy(self.packet)
            packet["caption_attempts"][0]["events"] = [{"sequence": i, "state": s} for i, s in enumerate(states, 1)]
            with self.subTest(states=states), self.assertRaises(ValueError):
                self.projection(packet)
        for sequence in (True, 0, 2, "1"):
            packet = deepcopy(self.packet)
            packet["caption_attempts"][0]["events"][0]["sequence"] = sequence
            with self.assertRaises(ValueError):
                self.projection(packet)

    def test_schema_version_provenance_unknown_keys_and_nonfixture_ids_refuse(self):
        for field, value in (("schema_version", True), ("schema_version", 2), ("provenance", "live"),
                             ("context_sha256", "f" * 64), ("actor", "PRIVATE"), ("retry_authorized", True)):
            packet = deepcopy(self.packet)
            packet[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.projection(packet)
        for key in self.packet:
            packet = deepcopy(self.packet)
            del packet[key]
            with self.assertRaises(ValueError):
                self.projection(packet)
        for field in ("video_id", "channel_id"):
            for value in ("dQw4w9WgXcQ", "UC" + "a" * 22, "https://example.invalid", "fixture-video-../secret", "fixture-video-" + "a" * 33):
                packet = deepcopy(self.packet)
                packet["video"][field] = value
                with self.assertRaises(ValueError):
                    self.projection(packet)

    def test_nested_unknown_keys_types_track_ids_and_target_hashes_refuse(self):
        for mutate in (lambda p: p["video"].update(metadata_sha256="f" * 64),
                       lambda p: p["video"].update(media_sha256="f" * 64),
                       lambda p: p["video"].update(notes="PRIVATE"),
                       lambda p: p["caption_attempts"][0].update(notes="PRIVATE"),
                       lambda p: p["caption_attempts"][0]["events"][0].update(notes="PRIVATE"),
                       lambda p: p["caption_attempts"][0]["reconciliation"].update(notes="PRIVATE"),
                       lambda p: p["caption_attempts"][0]["reconciliation"]["observations"][0].update(track_id="real-track"),
                       lambda p: p["caption_attempts"][0]["reconciliation"]["observations"][0].update(notes="PRIVATE")):
            packet = deepcopy(self.packet)
            mutate(packet)
            with self.assertRaises(ValueError):
                self.projection(packet)

    def test_packet_attempt_observation_bounds(self):
        with self.assertRaises(ValueError):
            d._packet({"x": "x" * d.POLICY["json_bytes"]})
        with self.assertRaises(ValueError):
            d._packet({"x": float("nan")})
        for name, count in (("thumbnail_attempts", d.POLICY["max_attempts"] + 1), ("caption_attempts", d.POLICY["max_attempts"] + 1)):
            packet = deepcopy(self.packet)
            packet[name] *= count
            with self.assertRaises(ValueError):
                self.projection(packet)
        packet = deepcopy(self.packet)
        packet["caption_attempts"][0]["reconciliation"]["observations"] *= d.POLICY["max_observations"] + 1
        with self.assertRaises(ValueError):
            self.projection(packet)

    def test_in_memory_limits_refuse_before_full_serialization(self):
        deep = None
        for _ in range(1000):
            deep = [deep]
        cyclic = []
        cyclic.append(cyclic)
        cases = ["x" * 1000000, [None] * 100000, {str(i): None for i in range(1000)}, deep, cyclic,
                 [[None] * 64] * 64, ["\u0800" * 256] * 64, [["x" * 256] * 64] * 2, 1 << 100000]
        for index, value in enumerate(cases):
            with self.subTest(case=index), patch.object(d.json, "dumps", side_effect=AssertionError("full serialization forbidden")) as dumps, patch.object(d.json.JSONEncoder, "iterencode", side_effect=AssertionError("encoder forbidden")) as encoder:
                with self.assertRaises(ValueError):
                    d._packet(value, time.monotonic() + 5)
                dumps.assert_not_called()
                encoder.assert_not_called()

    def test_in_memory_size_accounting_handles_escaped_unicode_and_scalars(self):
        value = {"chars": ["".join(map(chr, range(256))), "\u00e9\U0001f600\ud800"],
                 "values": [None, True, False, 0, -1, (1 << 64) - 1]}
        self.assertEqual(value, d._packet(value))
        size = len(json.dumps(value, ensure_ascii=True, allow_nan=False).encode())
        with patch.dict(d.POLICY, {"json_bytes": size}):
            self.assertEqual(value, d._packet(value))
        with patch.dict(d.POLICY, {"json_bytes": size - 1}), patch.object(d.json, "dumps", side_effect=AssertionError("full serialization forbidden")):
            with self.assertRaisesRegex(ValueError, "packet_limit"):
                d._packet(value)

    def test_in_memory_traversal_and_encoding_observe_shared_deadline(self):
        with patch.object(d.time, "monotonic", side_effect=[0, 0, 2]), patch.object(d.json, "dumps", side_effect=AssertionError("full serialization forbidden")) as dumps:
            with self.assertRaisesRegex(ValueError, "deadline"):
                d._packet([None, None], deadline=1)
            dumps.assert_not_called()
        clock, original = [0], d.json.dumps
        def delayed(*args, **kwargs):
            raw = original(*args, **kwargs)
            clock[0] = 2
            return raw
        with patch.object(d.time, "monotonic", side_effect=lambda: clock[0]), patch.object(d.json, "dumps", side_effect=delayed):
            with self.assertRaisesRegex(ValueError, "deadline"):
                d._packet([None], deadline=1)
        with patch.object(d, "_packet", wraps=d._packet) as bounded:
            self.evaluate()
        self.assertEqual(1, bounded.call_count)
        self.assertIsNotNone(bounded.call_args.args[1])

    def test_exact_expected_revision_both_commands(self):
        for revision in (None, True, "", "a" * 63, "A" * 64, "f" * 64):
            for method in (self.get_context, self.evaluate):
                with self.subTest(revision=revision, method=method.__name__), self.assertRaises(ValueError):
                    method(expected_revision=revision)

    def test_all_current_bound_artifacts_mutations_refuse_without_writes(self):
        receipt = json.loads((self.root / "attachments.json").read_text())
        names = {"review.json", "attachments.json", "output.mp4", "seo.json", "thumbnail_props.json", "props.json", "timeline.json", "subtitles.srt", receipt["thumbnail"]["path"], *r.ARTIFACTS, *r.IDENTITY_FILES}
        for name in names:
            path = self.root / name
            raw = path.read_bytes() if path.exists() else None
            path.write_bytes((raw or b"{}") + b" ")
            for method in (self.get_context, self.evaluate):
                if name == "review.json" and method == self.get_context:
                    # Fresh contexts bind current pointer bytes; only the old packet is stale.
                    self.assertNotEqual(self.context["context_sha256"], method()["context_sha256"])
                    continue
                with self.subTest(name=name, method=method.__name__), self.assertRaises(ValueError):
                    method()
            if raw is None:
                path.unlink()
            else:
                path.write_bytes(raw)
        self.assertEqual(self.context, self.get_context())

    def test_same_revision_decision_pointer_invalidates_packet(self):
        r.decide_review(self.root, expected_revision=self.revision, decision="approved", actor="PRIVATE DECIDER")
        current = self.get_context()
        self.assertEqual(self.revision, current["hashes"]["review_revision"])
        self.assertNotEqual(self.context["context_sha256"], current["context_sha256"])
        with self.assertRaisesRegex(ValueError, "stale_context"):
            self.evaluate()

    def test_disclosure_changes_hash_without_exposing_reason(self):
        self.revision = self.open(reason="PRIVATE OTHER REASON")["review"]["revision"]
        current = self.get_context()
        self.assertNotEqual(self.context["hashes"]["review_revision"], current["hashes"]["review_revision"])
        self.assertNotEqual(self.context["context_sha256"], current["context_sha256"])
        for value in (self.context, current):
            self.assertEqual({"review_revision", "review_pointer_sha256", "attachment_sha256", "media_sha256",
                "metadata_sha256", "thumbnail_sha256", "caption_sha256", "policy_sha256",
                "delivery_preflight.py", "preflight_video_delivery.py"}, set(value["hashes"]))
            self.assertEqual({"decision": "not_required", "realism": "non_realistic"}, value["disclosure"])
        self.assertNotIn("PRIVATE", json.dumps(current))

    def test_policy_module_cli_and_registry_bind_context(self):
        sources = d._sources(time.monotonic() + 5)
        for key in sources:
            with patch.object(d, "_sources", return_value={**sources, key: "f" * 64}):
                self.assertNotEqual(self.context["context_sha256"], self.get_context()["context_sha256"])
                with self.assertRaisesRegex(ValueError, "stale_context"):
                    self.evaluate()
        with patch.dict(d.POLICY, {"actions": "changed"}):
            with self.assertRaisesRegex(ValueError, "stale_context"):
                self.evaluate()
        with patch.dict(d.q.QUALIFIED_PROFILES, {"synthetic-test-only": {}}):
            with self.assertRaisesRegex(ValueError, "stale_context"):
                self.evaluate()
        with patch.object(r, "_sources", return_value={}):
            with self.assertRaises(ValueError):
                self.get_context()

    def test_shared_qc_observation_is_separate_and_called_with_canonical_inputs(self):
        original = d.q.require_upload_qc
        with patch.object(d.q, "require_upload_qc", wraps=original) as observed:
            result = self.evaluate()
        self.assertEqual(2, observed.call_count)
        for call in observed.call_args_list:
            self.assertEqual(self.root, call.args[0])
            self.assertEqual(self.root / "output.mp4", call.args[1])
            self.assertEqual(self.context["hashes"]["metadata_sha256"], digest(call.args[2]))
        self.assertEqual("simulated_pass", result["gates"]["qc"])
        self.assertEqual("blocked", result["shared_upload_qc"]["status"])
        # Exercise the projection of a real-gate return without creating a profile/pass sidecar.
        with patch.object(d.q, "require_upload_qc", return_value={"binding_digest": "b" * 64}):
            context = self.get_context()
        self.assertEqual("observed_pass", context["shared_upload_qc"]["status"])
        self.assert_fixed(context)
        self.assertFalse((self.root / "upload_qc.json").exists())

    def test_recheck_mutation_at_return_refuses_context_and_evaluate(self):
        original = d._context
        for method in (self.get_context, self.evaluate):
            calls = [0]
            def mutate(*args):
                value = original(*args)
                calls[0] += 1
                if calls[0] == 1:
                    atomic_write_json(self.root / "audio_qc.json", {"PRIVATE": "changed"})
                return value
            with patch.object(d, "_context", side_effect=mutate), self.assertRaises(ValueError):
                method()
            (self.root / "audio_qc.json").unlink()

    def test_one_lease_no_nested_public_validation(self):
        with patch.object(r, "show_review", side_effect=AssertionError("nested lease")), patch.object(a, "validate_preparation", side_effect=AssertionError("nested lease")), patch.object(r, "_current", wraps=r._current) as current:
            self.get_context()
            self.evaluate()
        self.assertEqual(4, current.call_count)

    def test_deadline_invalid_timeouts_and_late_result_refuse(self):
        for timeout in (0, -1, True, float("nan"), float("inf")):
            for method in (self.get_context, self.evaluate):
                with self.assertRaises(ValueError):
                    method(timeout=timeout)
        original, clock = d._context, [0]
        def late(*args):
            value = original(*args)
            clock[0] = 61
            return value
        for method in (self.get_context, self.evaluate):
            clock[0] = 0
            with patch.object(r.time, "monotonic", side_effect=lambda: clock[0]), patch.object(d, "_context", side_effect=late):
                with self.assertRaisesRegex(ValueError, "deadline"):
                    method()

    def test_symlink_traversal_and_nonregular_job_and_packet_paths_refuse(self):
        alias = Path(self.temp) / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        for path in (alias, self.root / ".." / self.root.name):
            with self.assertRaises(ValueError):
                d.delivery_context(path, expected_revision=self.revision)
        packet = Path(self.temp) / "packet.json"
        packet.write_text(json.dumps(self.packet))
        symlink = self.root / "packet-link.json"
        symlink.symlink_to(packet)
        fifo = self.root / "packet-fifo.json"
        os.mkfifo(fifo)
        for path in (symlink, fifo, self.root, self.root / ".." / "packet.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                d.evaluate_delivery(self.root, expected_revision=self.revision, packet_path=path)

    def test_strict_packet_json_limits_and_mutation_before_return(self):
        path = Path(self.temp) / "packet.json"
        for raw in (b"{", b"[]", b'{"x":1,"x":1}', b'{"x":NaN}', b'{"x":Infinity}', b" " * (d.POLICY["json_bytes"] + 1)):
            path.write_bytes(raw)
            with self.subTest(raw=raw[:30]), self.assertRaises(ValueError):
                d.evaluate_delivery(self.root, expected_revision=self.revision, packet_path=path)
        path.write_text(json.dumps(self.packet))
        original = d._evaluate
        def mutate(*args):
            value = original(*args)
            path.write_text("{}")
            return value
        with patch.object(d, "_evaluate", side_effect=mutate), self.assertRaisesRegex(ValueError, "packet_changed"):
            d.evaluate_delivery(self.root, expected_revision=self.revision, packet_path=path)

    def test_delivery_file_cannot_be_explicitly_selected_as_packet(self):
        path = self.root / "delivery.json"
        path.write_text(json.dumps(self.packet))
        original = a._read
        def refuse_delivery(path, *args, **kwargs):
            self.assertNotEqual("delivery.json", Path(path).name)
            return original(path, *args, **kwargs)
        with patch.object(a, "_read", side_effect=refuse_delivery), self.assertRaisesRegex(ValueError, "packet_path"):
            d.evaluate_delivery(self.root, expected_revision=self.revision, packet_path=path)

    def test_hardlinked_delivery_alias_refuses_before_any_content_read_or_open(self):
        ledger = self.root / "delivery.json"
        ledger.write_text(json.dumps(self.packet))
        alias = Path(self.temp) / "innocent-packet.json"
        os.link(ledger, alias)
        info = ledger.stat()
        identity = (info.st_dev, info.st_ino)
        original = a._read
        def forbid_ledger(path, *args, **kwargs):
            info = Path(path).stat()
            self.assertNotEqual(identity, (info.st_dev, info.st_ino), "ledger content must not reach _read")
            return original(path, *args, **kwargs)
        with patch.object(a, "_read", side_effect=forbid_ledger), self.assertRaisesRegex(ValueError, "single_link_regular_required"):
            d.evaluate_delivery(self.root, expected_revision=self.revision, packet_path=alias)
        code = """
import os,sys,runpy
info = os.stat(sys.argv[1])
identity = (info.st_dev, info.st_ino)
def deny(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes)):
        try:
            info = os.stat(args[0])
        except OSError:
            return
        if (info.st_dev, info.st_ino) == identity:
            raise AssertionError('ledger inode must never be opened')
sys.addaudithook(deny)
sys.argv = sys.argv[2:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        result = subprocess.run([sys.executable, "-S", "-c", code, str(ledger), str(CLI), "evaluate",
            "--job-dir", str(self.root), "--expected-revision", self.revision, "--packet", str(alias)],
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=20)
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertEqual("offline_preflight_refused", json.loads(result.stdout)["error"])
        self.assertNotIn("PRIVATE", result.stdout + result.stderr)

    def test_all_multiply_linked_packets_refuse_and_link_count_is_rechecked(self):
        packet = Path(self.temp) / "packet.json"
        packet.write_text(json.dumps(self.packet))
        alias = Path(self.temp) / "alias.json"
        os.link(packet, alias)
        with patch.object(a, "_read", side_effect=AssertionError("content read forbidden")), self.assertRaisesRegex(ValueError, "single_link_regular_required"):
            d._packet_file(alias, time.monotonic() + 5, True)
        alias.unlink()
        original = d._evaluate
        def link_after_evaluate(*args):
            result = original(*args)
            os.link(packet, alias)
            return result
        with patch.object(d, "_evaluate", side_effect=link_after_evaluate), self.assertRaisesRegex(ValueError, "single_link_regular_required"):
            d.evaluate_delivery(self.root, expected_revision=self.revision, packet_path=packet)

    def test_actual_process_lease_contention_refuses_both_commands(self):
        code = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from video_factory.state import job_lock
with job_lock(Path(sys.argv[2])):
    print('ready', flush=True)
    sys.stdin.readline()
"""
        holder = subprocess.Popen([sys.executable, "-S", "-c", code, str(ROOT / "video-factory/app"), str(self.root)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: holder.kill() if holder.poll() is None else None)
        self.assertEqual("ready", holder.stdout.readline().strip())
        path = Path(self.temp) / "packet.json"
        path.write_text(json.dumps(self.packet))
        for command in ("context", "evaluate"):
            args = ["--packet", str(path)] if command == "evaluate" else []
            result = self.cli(command, "--expected-revision", self.revision, *args)
            self.assertEqual(2, result.returncode, result.stderr)
        holder.communicate("release\n", timeout=5)
        self.assertEqual(0, holder.returncode)
        self.evaluate()

    def test_actual_stdlib_cli_no_network_subprocess_or_delivery_fifo_read(self):
        os.mkfifo(self.root / "delivery.json")
        packet = Path(self.temp) / "packet.json"
        packet.write_text(json.dumps(self.packet))
        code = """
import sys,runpy
def deny(event, args):
    if event.startswith(('socket.', 'subprocess.', 'os.system', 'os.posix_spawn')):
        raise AssertionError('network/process forbidden')
    if event == 'open' and str(args[0]).endswith('delivery.json'):
        raise AssertionError('delivery read forbidden')
sys.addaudithook(deny)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        for command in ("context", "evaluate"):
            args = ["--packet", str(packet)] if command == "evaluate" else []
            result = subprocess.run([sys.executable, "-S", "-c", code, str(CLI), command, "--job-dir", str(self.root),
                "--expected-revision", self.revision, *args], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                capture_output=True, text=True, timeout=20)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assert_fixed(json.loads(result.stdout))
            self.assertNotIn("PRIVATE", result.stdout + result.stderr)
        with patch.object(socket, "socket", side_effect=AssertionError("network forbidden")), patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS forbidden")), patch.object(subprocess, "Popen", side_effect=AssertionError("process forbidden")):
            self.get_context()
            self.evaluate()
        self.assertTrue((self.root / "delivery.json").exists())

    def test_cli_errors_are_fixed_private_and_cannot_request_actions(self):
        for command, args in (("context", []), ("context", ["--expected-revision", "PRIVATE INVALID"]),
                              ("evaluate", ["--expected-revision", self.revision]),
                              ("context", ["--expected-revision", self.revision, "--publish", "PRIVATE"]),
                              ("context", ["--expected-revision", self.revision, "--timeout", "PRIVATE"])):
            result = self.cli(command, *args)
            self.assertEqual(2, result.returncode)
            self.assertNotIn("PRIVATE", result.stdout + result.stderr)
        code = """
import sys,runpy
runpy.run_path(sys.argv[1], run_name='import_only')
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','google.auth'))
"""
        result = subprocess.run([sys.executable, "-S", "-c", code, str(CLI)], capture_output=True, text=True, timeout=10)
        self.assertEqual(0, result.returncode, result.stderr)


if __name__ == "__main__":
    unittest.main()
