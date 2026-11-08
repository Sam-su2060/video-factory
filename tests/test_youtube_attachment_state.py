"""Host mock simulation contracts, never live attachment/QC qualification."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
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
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory import youtube_attachments as y
from video_factory.stages import attachments as a, review as r, delivery_preflight as d
from video_factory.state import atomic_write_json, digest, job_lock
from test_attachments import attachment_fixture, fake_renderer, runner, IMAGE, SOURCE
from test_youtube_delivery_state import load_uploader


class MockTransport:
    provenance = "synthetic_fixture"

    def __init__(self, test):
        self.test = test
        self.calls = []
        self.hook = lambda *_: None
        self.track = "fixture-track-alpha"

    def preflight(self, packet, *, deadline):
        self.calls.append("preflight")
        for kind in self.test.request["kinds"]:
            self.test.assertEqual(["pending"], self.test.state()["attempts"][kind]["events"])
        self.hook("preflight", packet)
        return packet

    def receipt(self, kind, target):
        observation = {k: v for k, v in target.items() if k not in {"provenance", "context_sha256"}}
        if kind == "caption":
            observation["track_id"] = self.track
        return {"provenance": "synthetic_fixture", "context_sha256": target["context_sha256"],
                "outcome": "match", "observations": [observation]}

    def mutate(self, kind, target):
        self.calls.append(kind)
        self.test.assertEqual(["pending", "in_progress"], self.test.state()["attempts"][kind]["events"])
        with self.test.assertRaises(BlockingIOError):
            with job_lock(self.test.root, blocking=False):
                pass
        self.hook(kind, target)
        return self.receipt(kind, target)

    def set_thumbnail(self, target, *, deadline):
        return self.mutate("thumbnail", target)

    def insert_caption(self, target, *, deadline):
        return self.mutate("caption", target)

    def reconcile(self, kind, target, *, deadline):
        self.calls.append("reconcile-" + kind)
        self.test.assertEqual("pending", self.test.state()["attempts"][kind]["reconciliations"][-1]["state"])
        self.hook("reconcile-" + kind, target)
        return self.receipt(kind, target)


class YoutubeAttachmentStateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix="attachment-state-shared-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.shared.cleanup)
        root = Path(cls.shared.name)
        attachment_fixture(root)
        a.prepare_attachments(root, image=IMAGE, source=SOURCE, runner=runner, renderer=fake_renderer)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="attachment-state-", dir="/tmp/opencode"))
        self.root = Path(self.temp) / "job_fixture"
        shutil.copytree(self.shared.name, self.root)
        self.video = self.root / "output.mp4"
        self.revision = r.open_review(self.root, disclosure="not_required", reason="PRIVATE REASON",
            realism="non_realistic", actor="PRIVATE ACTOR")["review"]["revision"]
        r.decide_review(self.root, expected_revision=self.revision, decision="approved", actor="PRIVATE DECIDER")
        self.context = d.delivery_context(self.root, expected_revision=self.revision)
        self.metadata = d.q.metadata_for_seo(json.loads((self.root / "seo.json").read_text()))
        self.ledger = {"schema_version": 1, "telegram": {"status": "sent", "message_id": 7}, "youtube": {
            "status": "uploaded", "video_id": "fixture-video-alpha", "channel_id": "fixture-channel-alpha",
            "media_sha256": self.context["hashes"]["media_sha256"],
            "metadata_sha256": self.context["hashes"]["metadata_sha256"],
            "size_bytes": self.video.stat().st_size, "privacy_status": "private"}}
        self.write_ledger()
        self.packet = {"schema_version": 1, "provenance": "synthetic_fixture",
            "context_sha256": self.context["context_sha256"], "declared_gates": {key: "yes" for key in d.GATES},
            "simulated_gates": {key: "pass" for key in d.GATES},
            "video": {key: self.ledger["youtube"][key] for key in ("video_id", "channel_id", "media_sha256", "metadata_sha256")},
            "thumbnail_attempts": [], "caption_attempts": []}
        self.request = {"schema_version": 1, "provenance": "synthetic_fixture", "operation": "simulate",
            "expected_revision": self.revision, "fixture_qc": "explicit_blocked_fixture", "kinds": list(y.KINDS),
            "packet": self.packet}
        self.transport = MockTransport(self)
        self.uploader = load_uploader()
        self.token = Mock(side_effect=AssertionError("token access forbidden"))
        self.enterContext(patch.object(self.uploader, "youtube_request", side_effect=AssertionError("video request forbidden")))
        self.enterContext(patch.object(self.uploader, "require_upload_qc", side_effect=AssertionError("video QC forbidden")))

    def write_ledger(self):
        atomic_write_json(self.root / "delivery.json", self.ledger)

    def state(self):
        return json.loads((self.root / y.NAME).read_text())

    def run_simulation(self, **kwargs):
        return self.uploader.upload_video(self.root, self.video, self.metadata, self.token,
            attachment_transport=kwargs.pop("attachment_transport", self.transport),
            attachment_request=kwargs.pop("attachment_request", self.request), **kwargs)

    def reconcile(self, kinds=None):
        self.request["operation"] = "reconcile"
        if kinds is not None:
            self.request["kinds"] = kinds
        return self.run_simulation()

    def assert_fixed(self, result):
        for key, value in d._fixed().items():
            self.assertEqual(value, result[key])
        raw = json.dumps(result)
        for private in ("PRIVATE", str(self.root), "fixture-video", "fixture-channel", "fixture-track", "session_uri"):
            self.assertNotIn(private, raw)
        self.token.assert_not_called()

    def assert_admission_refused_without_writes(self, job_dir, *, error=y.AttachmentSimulationError, **kwargs):
        def snapshot():
            return {str(path.relative_to(self.temp)): (
                path.lstat().st_mode, os.readlink(path) if path.is_symlink() else
                path.read_bytes() if path.is_file() else None)
                for path in Path(self.temp).rglob("*")}
        before = snapshot()
        injections = {"attachment_transport": self.transport, "attachment_request": self.request, **kwargs}
        with patch.object(Path, "mkdir", side_effect=AssertionError("mkdir forbidden")) as mkdir, \
                patch.object(self.uploader, "job_lock", side_effect=AssertionError("lease forbidden")) as lease, \
                patch.object(y, "_run", side_effect=AssertionError("simulation forbidden")) as simulation, \
                patch.object(y, "atomic_write_json", side_effect=AssertionError("sidecar write forbidden")) as sidecar, \
                patch.object(self.uploader, "atomic_write_json", side_effect=AssertionError("ledger write forbidden")) as ledger:
            with self.assertRaises(error):
                self.uploader.upload_video(job_dir, job_dir / "output.mp4", self.metadata, self.token, **injections)
            for operation in (mkdir, lease, simulation, sidecar, ledger):
                operation.assert_not_called()
        self.assertEqual(before, snapshot())
        self.assertEqual([], self.transport.calls)
        self.token.assert_not_called()
        self.uploader.youtube_request.assert_not_called()
        self.uploader.require_upload_qc.assert_not_called()

    def test_pending_in_progress_ack_durable_and_canonical_ledger_unchanged(self):
        original = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.run_simulation()
        self.assertEqual(["preflight", "thumbnail", "caption"], self.transport.calls)
        self.assert_fixed(result)
        state = self.state()
        self.assertEqual("synthetic_simulation", state["mode"])
        self.assertEqual("synthetic_fixture", state["provenance"])
        self.assertEqual(digest({k: v for k, v in state.items() if k != "record_digest"}), state["record_digest"])
        self.assertEqual(0o600, (self.root / y.NAME).stat().st_mode & 0o777)
        for kind in y.KINDS:
            self.assertEqual("simulated_acknowledged", result["attachments"][kind]["result"])
            self.assertEqual("acknowledged", state["attempts"][kind]["events"][-1])
        self.assertEqual("fixture-track-alpha", state["attempts"]["caption"]["acknowledgement"]["observations"][0]["track_id"])
        self.assertEqual(original, {name: (self.root / name).read_bytes() for name in original})
        self.assertEqual(set(original) | {y.NAME}, {str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file()})

    def test_default_existing_id_expired_discovery_does_not_import_or_touch_simulation(self):
        self.video.unlink()
        (self.root / "status.json").write_text('{"status":"completed","artifacts_expired":true}')
        with patch.object(y, "simulate_attachments_locked", side_effect=AssertionError("disabled seam")):
            result = self.uploader.upload_video(self.root, self.video, self.metadata, self.token)
        self.assertEqual("fixture-video-alpha", result["video_id"])
        self.token.assert_not_called()
        self.assertFalse((self.root / y.NAME).exists())

    def test_disabled_branch_ignores_corrupt_simulation_history(self):
        (self.root / y.NAME).write_bytes(b"{interrupted diagnostic")
        self.video.unlink()
        with patch.object(d.q, "require_upload_qc", side_effect=AssertionError("QC forbidden")):
            result = self.uploader.upload_video(self.root, self.video, self.metadata, self.token)
        self.assertEqual("fixture-video-alpha", result["video_id"])
        self.assertEqual(b"{interrupted diagnostic", (self.root / y.NAME).read_bytes())
        self.token.assert_not_called()

    def test_partial_injection_and_force_never_fall_through(self):
        for kwargs in ({"attachment_request": None}, {"attachment_transport": None}, {"force": True}):
            with self.subTest(kwargs=kwargs), patch.object(y, "validate_simulation_job_dir") as validate:
                for job_dir in (self.root, Path(self.temp) / "absent-parent" / "job_fixture"):
                    self.assert_admission_refused_without_writes(job_dir, error=self.uploader.UploadError, **kwargs)
                validate.assert_not_called()
        self.assertEqual([], self.transport.calls)
        self.assertFalse((self.root / y.NAME).exists())

    def test_injected_nonexistent_traversal_and_symlink_job_paths_refuse_before_setup(self):
        sandbox = Path(self.temp) / "admission"
        sandbox.mkdir()
        target = sandbox / "target"
        target.mkdir()
        ancestor = sandbox / "ancestor"
        ancestor.symlink_to(target, target_is_directory=True)
        existing_ancestor = sandbox / "existing-ancestor"
        existing_ancestor.symlink_to(self.root.parent, target_is_directory=True)
        alias = sandbox / "job_alias"
        alias.symlink_to(self.root, target_is_directory=True)
        invalid_name = sandbox / "invalid.name"
        invalid_name.mkdir()
        not_directory = sandbox / "job_file"
        not_directory.write_bytes(b"preserved")
        for job_dir in (sandbox / "missing-parent" / "job_fixture",
                sandbox / "new-parent" / ".." / "job_fixture", self.root / ".." / self.root.name,
                ancestor / "job_fixture", existing_ancestor / self.root.name, alias, invalid_name, not_directory):
            with self.subTest(job_dir=job_dir):
                self.assert_admission_refused_without_writes(job_dir)

    def test_injected_unsafe_lock_paths_refuse_before_setup(self):
        for kind in ("directory-symlink", "dangling-directory-symlink", "lock-symlink", "dangling-lock-symlink",
                     "directory-file", "lock-directory", "lock-fifo", "lock-hardlink"):
            with self.subTest(kind=kind):
                sandbox = Path(self.temp) / kind
                job_dir = sandbox / "data" / "job_fixture"
                job_dir.mkdir(parents=True)
                locks = job_dir.parent / ".locks"
                outside = sandbox / "outside"
                if kind in ("directory-symlink", "dangling-directory-symlink"):
                    if kind == "directory-symlink":
                        outside.mkdir()
                    locks.symlink_to(outside, target_is_directory=True)
                elif kind == "directory-file":
                    locks.write_bytes(b"preserved")
                else:
                    locks.mkdir()
                    lock = locks / (job_dir.name + ".lock")
                    if kind in ("lock-symlink", "dangling-lock-symlink"):
                        if kind == "lock-symlink":
                            outside.write_bytes(b"preserved")
                        lock.symlink_to(outside)
                    elif kind == "lock-directory":
                        lock.mkdir()
                    elif kind == "lock-fifo":
                        os.mkfifo(lock)
                    else:
                        outside.write_bytes(b"preserved")
                        os.link(outside, lock)
                self.assert_admission_refused_without_writes(job_dir)

    def test_shared_job_validator_and_locked_entry_are_read_only(self):
        job_dir = Path(self.temp) / "missing-parent" / "job_fixture"
        with patch.object(Path, "mkdir", side_effect=AssertionError("mkdir forbidden")) as mkdir:
            with self.assertRaises(y.AttachmentSimulationError):
                y.validate_simulation_job_dir(job_dir)
            with patch.object(y, "validate_simulation_job_dir", wraps=y.validate_simulation_job_dir) as validate, \
                    patch.object(y, "_run", side_effect=AssertionError("simulation forbidden")) as simulation:
                with self.assertRaises(y.AttachmentSimulationError):
                    y.simulate_attachments_locked(job_dir, job_dir / "output.mp4", self.metadata,
                        transport=self.transport, request=self.request)
                validate.assert_called_once_with(job_dir)
                simulation.assert_not_called()
            mkdir.assert_not_called()
        self.assertFalse(job_dir.parent.exists())

    def test_active_session_missing_or_nonfixture_identity_and_ledger_bindings_refuse(self):
        original = deepcopy(self.ledger)
        for field, value in (("session_uri", "PRIVATE SESSION"), ("video_id", None), ("video_id", "dQw4w9WgXcQ"),
                ("channel_id", "UC" + "a" * 22), ("media_sha256", "f" * 64), ("metadata_sha256", "f" * 64),
                ("size_bytes", True), ("size_bytes", 1), ("status", "resumable"), ("privacy_status", "public")):
            self.ledger = deepcopy(original)
            self.ledger["youtube"][field] = value
            self.write_ledger()
            with self.subTest(field=field, value=value), self.assertRaises(y.AttachmentSimulationError) as error:
                self.run_simulation()
            self.assertNotIn("PRIVATE", str(error.exception))
        self.assertEqual([], self.transport.calls)
        self.assertFalse((self.root / y.NAME).exists())

    def test_request_strict_schema_and_explicit_fixture_injection_required(self):
        original = deepcopy(self.request)
        for key, value in (("schema_version", True), ("schema_version", 2), ("provenance", "live"),
                ("fixture_qc", None), ("fixture_qc", "pass"), ("kinds", []), ("kinds", ["caption", "caption"]),
                ("kinds", ["video"]), ("operation", "retry"), ("expected_revision", "f" * 64), ("unknown", True)):
            self.request = {**deepcopy(original), key: value}
            with self.subTest(key=key, value=value), self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation()
        for key in original:
            self.request = deepcopy(original)
            del self.request[key]
            with self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation()
        self.request = original
        self.transport.provenance = "live"
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual([], self.transport.calls)

    def test_unbounded_request_refuses_before_encoder(self):
        for value in ("x" * 1000000, [None] * 100000, 1 << 100000):
            with patch.object(d.json, "dumps", side_effect=AssertionError("encoder forbidden")) as dumps:
                with self.assertRaises(y.AttachmentSimulationError):
                    self.run_simulation(attachment_request=value)
                dumps.assert_not_called()

    def test_unbounded_transport_responses_never_reach_encoder_or_persistence(self):
        self.request["kinds"] = ["caption"]
        with patch.object(self.transport, "insert_caption", return_value="x" * 1000000):
            result = self.run_simulation()
        self.assertEqual("uncertain", self.state()["attempts"]["caption"]["events"][-1])
        self.assert_fixed(result)
        self.assertLess((self.root / y.NAME).stat().st_size, y.POLICY["json_bytes"])

    def test_all_synthetic_gates_must_pass_before_mutation(self):
        for gate in d.GATES:
            with self.subTest(gate=gate):
                # Each case is an independent disposable job history, not a state reset/retry.
                with tempfile.TemporaryDirectory(dir="/tmp/opencode") as temp:
                    root = Path(temp) / self.root.name
                    shutil.copytree(self.root, root)
                    request = deepcopy(self.request)
                    request["packet"]["simulated_gates"][gate] = "unknown"
                    transport = Mock(provenance="synthetic_fixture")
                    transport.preflight.side_effect = lambda packet, **_: packet
                    result = self.uploader.upload_video(root, root / "output.mp4", self.metadata, self.token,
                        attachment_request=request, attachment_transport=transport)
                    transport.set_thumbnail.assert_not_called()
                    transport.insert_caption.assert_not_called()
                    self.assertEqual("simulated_unresolved", result["attachments"]["caption"]["result"])
                    with self.assertRaises(y.AttachmentSimulationError):
                        self.uploader.upload_video(root, root / "output.mp4", self.metadata, self.token,
                            attachment_request=request, attachment_transport=transport)
                    self.assertEqual(1, transport.preflight.call_count)

    def test_real_qc_pass_is_not_a_live_or_fixture_admission_path(self):
        with patch.object(d.q, "require_upload_qc", return_value={"binding_digest": "f" * 64}):
            with self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation()
        self.assertFalse((self.root / y.NAME).exists())
        self.assertEqual([], self.transport.calls)

    def test_shared_qc_observation_uses_canonical_inputs_without_video_qc_or_token(self):
        with patch.object(d.q, "require_upload_qc", wraps=d.q.require_upload_qc) as gate:
            result = self.run_simulation()
        self.assertGreater(gate.call_count, 2)
        for call in gate.call_args_list:
            self.assertEqual((self.root, self.video, self.metadata), call.args)
        self.assertEqual("blocked", result["shared_upload_qc"]["status"])
        self.assert_fixed(result)

    def test_unapproved_and_unknown_or_realistic_review_refuse(self):
        original = d._context
        for change in ({"review_intent": "awaiting_review"}, {"disclosure": {"decision": "unknown", "realism": "non_realistic"}},
                       {"disclosure": {"decision": "required", "realism": "realistic"}}):
            with patch.object(d, "_context", side_effect=lambda *args: {**original(*args), **change}):
                with self.assertRaises(y.AttachmentSimulationError):
                    self.run_simulation()
        self.assertEqual([], self.transport.calls)

    def test_independent_kinds_and_success_replay_never_mutate_twice(self):
        self.request["kinds"] = ["thumbnail"]
        first = self.run_simulation()
        self.assertEqual("simulated_not_attempted", first["attachments"]["caption"]["result"])
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.request["kinds"] = ["caption"]
        self.run_simulation()
        self.assertEqual(["preflight", "thumbnail", "preflight", "caption"], self.transport.calls)

    def test_concurrent_uploaders_serialize_one_attachment_attempt_per_kind(self):
        def run(_):
            try:
                return self.run_simulation()["status"]
            except y.AttachmentSimulationError:
                return "refused"
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(run, range(2)))
        self.assertCountEqual(["unknown", "refused"], results)
        self.assertEqual(["preflight", "thumbnail", "caption"], self.transport.calls)

    def test_preflight_exception_or_malformed_response_retains_pending_blocks_replay(self):
        with patch.object(self.transport, "preflight", side_effect=RuntimeError("PRIVATE ERROR SESSION")) as preflight:
            result = self.run_simulation()
            with self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation()
        self.assertEqual(1, preflight.call_count)
        for kind in y.KINDS:
            self.assertEqual(["pending"], self.state()["attempts"][kind]["events"])
        self.assert_fixed(result)
        self.assertNotIn("PRIVATE", (self.root / y.NAME).read_text())

    def test_mutation_exception_uncertain_does_not_prevent_independent_caption(self):
        with patch.object(self.transport, "set_thumbnail", side_effect=RuntimeError("PRIVATE ERROR")):
            result = self.run_simulation()
        self.assertEqual("simulated_unresolved", result["attachments"]["thumbnail"]["result"])
        self.assertEqual("simulated_acknowledged", result["attachments"]["caption"]["result"])
        self.assertEqual("uncertain", self.state()["attempts"]["thumbnail"]["events"][-1])
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assert_fixed(result)

    def test_missing_malformed_pending_and_mismatched_results_are_uncertain(self):
        for index, response in enumerate((None, {}, {"outcome": "pending"}, {"private": "PRIVATE ERROR"})):
            with tempfile.TemporaryDirectory(dir="/tmp/opencode") as temp:
                root = Path(temp) / self.root.name
                shutil.copytree(self.root, root)
                transport = Mock(provenance="synthetic_fixture")
                transport.preflight.side_effect = lambda packet, **_: packet
                transport.set_thumbnail.return_value = response
                request = {**self.request, "kinds": ["thumbnail"]}
                result = self.uploader.upload_video(root, root / "output.mp4", self.metadata, self.token,
                    attachment_transport=transport, attachment_request=request)
                self.assertEqual("uncertain", result["attachments"]["thumbnail"]["events"][-1])
                self.assertNotIn("PRIVATE", (root / y.NAME).read_text())

    def test_crash_keeps_in_progress_and_other_kind_pending_exact_reconcile_only(self):
        def crash(kind, _):
            if kind == "thumbnail":
                raise SystemExit("synthetic crash")
        self.transport.hook = crash
        with self.assertRaises(SystemExit):
            self.run_simulation()
        before = self.state()
        self.assertEqual(["pending", "in_progress"], before["attempts"]["thumbnail"]["events"])
        self.assertEqual(["pending"], before["attempts"]["caption"]["events"])
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.transport.hook = lambda *_: None
        result = self.reconcile()
        self.assertEqual(["preflight", "thumbnail", "reconcile-thumbnail", "reconcile-caption"], self.transport.calls)
        for kind in y.KINDS:
            self.assertEqual(before["attempts"][kind]["events"], self.state()["attempts"][kind]["events"])
            self.assertEqual("simulated_acknowledged", result["attachments"][kind]["result"])
        self.assert_fixed(result)

    def test_pending_save_failure_never_calls_any_transport(self):
        with patch.object(y, "atomic_write_json", side_effect=OSError("PRIVATE DISK ERROR")):
            with self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation()
        self.assertEqual([], self.transport.calls)
        self.assertFalse((self.root / y.NAME).exists())

    def test_ack_save_failure_keeps_in_progress_blocks_second_mutation(self):
        original = y.atomic_write_json
        def save(path, value):
            if value["attempts"]["thumbnail"]["events"][-1] == "acknowledged":
                raise OSError("PRIVATE DISK ERROR")
            original(path, value)
        with patch.object(y, "atomic_write_json", side_effect=save), self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual(["pending", "in_progress"], self.state()["attempts"]["thumbnail"]["events"])
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual(["preflight", "thumbnail"], self.transport.calls)

    def test_save_completed_but_ack_lost_is_not_replayed(self):
        original = y.atomic_write_json
        def save(path, value):
            original(path, value)
            if value["attempts"]["thumbnail"]["events"][-1] == "acknowledged":
                raise OSError("synthetic lost fsync acknowledgement")
        with patch.object(y, "atomic_write_json", side_effect=save), self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual("acknowledged", self.state()["attempts"]["thumbnail"]["events"][-1])
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()

    def test_reconciliation_retains_track_conflicts_no_last_wins_or_retry(self):
        self.run_simulation()
        before = deepcopy(self.state()["attempts"]["caption"])
        self.transport.track = "fixture-track-other"
        result = self.reconcile(["caption"])
        self.assertEqual("simulated_unresolved", result["attachments"]["caption"]["result"])
        self.transport.track = "fixture-track-alpha"
        result = self.reconcile()
        self.assertEqual("simulated_unresolved", result["attachments"]["caption"]["result"])
        attempt = self.state()["attempts"]["caption"]
        self.assertEqual(before["events"], attempt["events"])
        self.assertEqual(before["acknowledgement"], attempt["acknowledgement"])
        self.assertEqual(2, len(attempt["reconciliations"]))
        self.assertEqual(1, self.transport.calls.count("caption"))
        self.assert_fixed(result)

    def test_absent_conflicting_duplicate_or_wrong_binding_observations_unresolved(self):
        self.run_simulation()
        original = self.transport.reconcile
        for mode in ("absent", "wrong", "duplicate", "missing-track"):
            def observe(kind, target, *, deadline):
                receipt = original(kind, target, deadline=deadline)
                if mode == "absent":
                    receipt.update(outcome="absent", observations=[])
                elif mode == "wrong":
                    receipt["observations"][0]["metadata_sha256"] = "f" * 64
                elif mode == "duplicate":
                    receipt["observations"] *= 2
                else:
                    receipt["observations"][0]["track_id"] = None
                return receipt
            with patch.object(self.transport, "reconcile", side_effect=observe):
                result = self.reconcile(["caption"])
            self.assertEqual("simulated_unresolved", result["attachments"]["caption"]["result"])
        saved = (self.root / y.NAME).read_bytes()
        with self.assertRaises(y.AttachmentSimulationError):
            self.reconcile()
        self.assertEqual(saved, (self.root / y.NAME).read_bytes())

    def test_reconcile_without_history_refuses_and_exception_history_is_preserved(self):
        with self.assertRaises(y.AttachmentSimulationError):
            self.reconcile()
        self.request["operation"] = "simulate"
        self.run_simulation()
        with patch.object(self.transport, "reconcile", side_effect=RuntimeError("PRIVATE ERROR")):
            result = self.reconcile(["caption"])
        self.assertEqual("uncertain", self.state()["attempts"]["caption"]["reconciliations"][-1]["state"])
        self.assert_fixed(result)

    def test_corrupt_partial_or_forged_history_never_resets(self):
        self.run_simulation()
        original = self.state()
        for raw in (b"{", b"[]", b'{"schema_version":1,"schema_version":1}', b'{"x":NaN}', b" " * 32769):
            (self.root / y.NAME).write_bytes(raw)
            with self.assertRaises(y.AttachmentSimulationError):
                self.reconcile()
            self.assertEqual(raw, (self.root / y.NAME).read_bytes())
        for mutate in (lambda s: s.update(schema_version=True), lambda s: s.update(mode="live"),
                lambda s: s["attempts"]["caption"].update(events=["acknowledged"]),
                lambda s: s["attempts"]["caption"].update(acknowledgement=None),
                lambda s: s["attempts"]["caption"].update(reconciliations=[{"state": "observed", "receipt": None}])):
            state = deepcopy(original)
            mutate(state)
            state["record_digest"] = digest({k: v for k, v in state.items() if k != "record_digest"})
            atomic_write_json(self.root / y.NAME, state)
            saved = (self.root / y.NAME).read_bytes()
            with self.assertRaises(y.AttachmentSimulationError):
                self.reconcile()
            self.assertEqual(saved, (self.root / y.NAME).read_bytes())

    def test_changed_context_or_revision_cannot_reset_existing_attempts(self):
        self.run_simulation()
        saved = (self.root / y.NAME).read_bytes()
        original = d._context
        def changed(*args):
            context = original(*args)
            context["context_sha256"] = "f" * 64
            return context
        self.packet["context_sha256"] = "f" * 64
        with patch.object(d, "_context", side_effect=changed), self.assertRaises(y.AttachmentSimulationError):
            self.reconcile()
        self.assertEqual(saved, (self.root / y.NAME).read_bytes())
        self.assertEqual(["preflight", "thumbnail", "caption"], self.transport.calls)

    def test_every_current_artifact_path_metadata_and_source_binding_refuses(self):
        self.run_simulation()
        saved = (self.root / y.NAME).read_bytes()
        receipt = json.loads((self.root / "attachments.json").read_text())
        for name in ("review.json", "attachments.json", "seo.json", "props.json", "thumbnail_props.json",
                     "timeline.json", "subtitles.srt", "output.mp4", receipt["thumbnail"]["path"], "status.json"):
            path = self.root / name
            raw = path.read_bytes()
            path.write_bytes(raw + b" ")
            with self.subTest(name=name), self.assertRaises(y.AttachmentSimulationError):
                self.reconcile()
            path.write_bytes(raw)
        self.metadata["snippet"]["title"] = "changed"
        with self.assertRaises(y.AttachmentSimulationError):
            self.reconcile()
        self.metadata = d.q.metadata_for_seo(json.loads((self.root / "seo.json").read_text()))
        sources = y._sources(time.monotonic() + 5)
        for key in sources:
            with patch.object(y, "_sources", return_value={**sources, key: "f" * 64}), self.assertRaises(y.AttachmentSimulationError):
                self.reconcile()
        with patch.dict(y.POLICY, {"qc": "changed"}), self.assertRaises(y.AttachmentSimulationError):
            self.reconcile()
        self.assertEqual(saved, (self.root / y.NAME).read_bytes())

    def test_ledger_or_source_mutation_inside_callback_stops_before_next_action(self):
        def mutate(kind, _):
            if kind == "thumbnail":
                self.ledger["telegram"]["message_id"] = 8
                self.write_ledger()
        self.transport.hook = mutate
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual(["preflight", "thumbnail"], self.transport.calls)
        self.assertEqual(["pending", "in_progress"], self.state()["attempts"]["thumbnail"]["events"])
        with self.assertRaises(y.AttachmentSimulationError):
            self.reconcile()

    def test_ledger_rechecked_after_acknowledgement_persistence(self):
        original = y.atomic_write_json
        def save(path, value):
            original(path, value)
            if value["attempts"]["thumbnail"]["events"][-1] == "acknowledged":
                self.ledger["telegram"]["message_id"] = 8
                self.write_ledger()
        with patch.object(y, "atomic_write_json", side_effect=save), self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual("acknowledged", self.state()["attempts"]["thumbnail"]["events"][-1])
        self.assertEqual(["preflight", "thumbnail"], self.transport.calls)

    def test_sources_rechecked_after_preflight_mutation_and_ack_save(self):
        sources = y._sources(time.monotonic() + 5)
        for phase in ("preflight", "mutation", "ack-save"):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory(dir="/tmp/opencode") as temp:
                root = Path(temp) / self.root.name
                shutil.copytree(self.root, root)
                changed = [False]
                transport = Mock(provenance="synthetic_fixture")
                def preflight(packet, **_):
                    changed[0] = phase == "preflight"
                    return packet
                def mutate(target, **_):
                    changed[0] = phase == "mutation"
                    return self.transport.receipt("thumbnail", target)
                original_save = y.atomic_write_json
                def save(path, value):
                    original_save(path, value)
                    if value["attempts"]["thumbnail"]["events"][-1] == "acknowledged":
                        changed[0] = phase == "ack-save"
                transport.preflight.side_effect = preflight
                transport.set_thumbnail.side_effect = mutate
                with patch.object(y, "_sources", side_effect=lambda _: {**sources,
                        "youtube-upload": "f" * 64} if changed[0] else sources), \
                        patch.object(y, "atomic_write_json", side_effect=save), self.assertRaises(y.AttachmentSimulationError):
                    self.uploader.upload_video(root, root / "output.mp4", self.metadata, self.token,
                        attachment_transport=transport, attachment_request=self.request)
                transport.insert_caption.assert_not_called()
                self.assertEqual(0 if phase == "preflight" else 1, transport.set_thumbnail.call_count)
                self.assertEqual({"preflight": "pending", "mutation": "in_progress", "ack-save": "acknowledged"}[phase],
                    json.loads((root / y.NAME).read_text())["attempts"]["thumbnail"]["events"][-1])

    def test_sidecar_mutation_during_callback_is_never_overwritten(self):
        def mutate(kind, _):
            if kind == "thumbnail":
                (self.root / y.NAME).write_bytes(b"{synthetic interrupted state")
        self.transport.hook = mutate
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual(b"{synthetic interrupted state", (self.root / y.NAME).read_bytes())
        with self.assertRaises(y.AttachmentSimulationError):
            self.reconcile()
        self.assertEqual(["preflight", "thumbnail"], self.transport.calls)

    def test_deadline_invalid_timeout_and_late_mutation_leave_replay_blocked(self):
        for timeout in (0, -1, True, float("nan"), float("inf")):
            with self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation(timeout_secs=timeout)
        clock = [0]
        self.transport.hook = lambda kind, _: clock.__setitem__(0, 61) if kind == "thumbnail" else None
        with patch.object(y.time, "monotonic", side_effect=lambda: clock[0]), self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual(["pending", "in_progress"], self.state()["attempts"]["thumbnail"]["events"])
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual(["preflight", "thumbnail"], self.transport.calls)

    def test_no_nested_public_locks_or_network_process_calls(self):
        with patch.object(r, "_lease", side_effect=AssertionError("nested lease")), \
                patch.object(d, "delivery_context", side_effect=AssertionError("nested public context")), \
                patch.object(a, "validate_preparation", side_effect=AssertionError("nested public validation")), \
                patch.object(socket, "socket", side_effect=AssertionError("network forbidden")), \
                patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS forbidden")), \
                patch.object(subprocess, "Popen", side_effect=AssertionError("process forbidden")):
            self.assert_fixed(self.run_simulation())
            self.assert_fixed(self.reconcile())

    def test_sidecar_symlink_hardlink_fifo_permissions_and_ledger_alias_refuse_before_read(self):
        path = self.root / y.NAME
        ledger = self.root / "delivery.json"
        original = ledger.read_bytes()
        for mode in ("symlink", "hardlink", "fifo", "public", "directory"):
            if mode == "symlink":
                path.symlink_to(ledger)
            elif mode == "hardlink":
                os.link(ledger, path)
            elif mode == "fifo":
                os.mkfifo(path)
            elif mode == "directory":
                path.mkdir()
            else:
                path.write_text("{}")
                path.chmod(0o644)
            with patch.object(y, "_json", wraps=y._json) as read, self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation()
            self.assertEqual(original, ledger.read_bytes())
            path.rmdir() if path.is_dir() else path.unlink()
        self.assertEqual([], self.transport.calls)

    def test_job_video_traversal_and_ledger_unsafe_paths_refuse(self):
        alias = Path(self.temp) / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        for root, video in ((alias, alias / "output.mp4"), (self.root / ".." / self.root.name, self.video),
                            (self.root, self.root / ".." / self.root.name / "output.mp4"), (self.root, self.root / "other.mp4")):
            with self.assertRaises(self.uploader.StateError):
                self.uploader.upload_video(root, video, self.metadata, self.token,
                    attachment_transport=self.transport, attachment_request=self.request)
        ledger = self.root / "delivery.json"
        ledger.chmod(0o644)
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual([], self.transport.calls)

    def test_actual_stdlib_uploader_audit_forbids_network_processes(self):
        packet_path = Path(self.temp) / "request.json"
        packet_path.write_text(json.dumps(self.request))
        code = """
import sys,runpy,json
from pathlib import Path
def deny(event, args):
    if event.startswith(('socket.', 'subprocess.', 'os.system', 'os.posix_spawn')):
        raise AssertionError('network/process forbidden')
sys.addaudithook(deny)
u=runpy.run_path(sys.argv[1],run_name='import_only')
root=Path(sys.argv[2]); request=json.loads(Path(sys.argv[3]).read_text())
from video_factory.upload_qc import metadata_for_seo
class Fixture:
    provenance='synthetic_fixture'
    def preflight(self, packet, **kwargs): return packet
    def set_thumbnail(self, target, **kwargs): return None
    def insert_caption(self, target, **kwargs): return None
    def reconcile(self, kind, target, **kwargs): return None
def token(): raise AssertionError('token forbidden')
metadata=metadata_for_seo(json.loads((root/'seo.json').read_text()))
result=u['upload_video'](root,root/'output.mp4',metadata,token,attachment_transport=Fixture(),attachment_request=request)
assert result['status']=='unknown' and not result['upload_eligible']
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','google.auth'))
print('audited synthetic simulation only')
"""
        result = subprocess.run([sys.executable, "-S", "-c", code, str(ROOT / "scripts/youtube-upload"),
            str(self.root), str(packet_path)], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True, text=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("audited synthetic simulation only", result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
