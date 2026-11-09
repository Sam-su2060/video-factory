"""E1h disposable canonical fixtures, never a live ledger/transport qualification."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import test_youtube_attachment_state as e1f
from video_factory import youtube_attachments as y
from video_factory.state import atomic_write_json, digest


class CanonicalAttachmentLedgerTest(unittest.TestCase):
    setUpClass = classmethod(e1f.YoutubeAttachmentStateTest.setUpClass.__func__)
    setUp = e1f.YoutubeAttachmentStateTest.setUp
    write_ledger = e1f.YoutubeAttachmentStateTest.write_ledger
    reconcile = e1f.YoutubeAttachmentStateTest.reconcile
    assert_fixed = e1f.YoutubeAttachmentStateTest.assert_fixed

    def state(self):
        return self.disk()["youtube"]["attachments"]["synthetic_fixture"]["record"]

    def disk(self):
        return json.loads((self.root / "delivery.json").read_text())

    def run_simulation(self, **kwargs):
        return self.uploader.upload_video(self.root, self.video, self.metadata, self.token,
            attachment_transport=kwargs.pop("attachment_transport", self.transport),
            attachment_request=kwargs.pop("attachment_request", self.request),
            attachment_backend=kwargs.pop("attachment_backend", y.CanonicalFixtureLedger()), **kwargs)

    # The exact same engine/reducer contracts on actual canonical writes.
    test_independent_kinds_and_success_replay_never_mutate_twice = e1f.YoutubeAttachmentStateTest.test_independent_kinds_and_success_replay_never_mutate_twice
    test_concurrent_uploaders_serialize_one_attachment_attempt_per_kind = e1f.YoutubeAttachmentStateTest.test_concurrent_uploaders_serialize_one_attachment_attempt_per_kind
    test_mutation_exception_uncertain_does_not_prevent_independent_caption = e1f.YoutubeAttachmentStateTest.test_mutation_exception_uncertain_does_not_prevent_independent_caption
    test_crash_keeps_in_progress_and_other_kind_pending_exact_reconcile_only = e1f.YoutubeAttachmentStateTest.test_crash_keeps_in_progress_and_other_kind_pending_exact_reconcile_only
    test_reconciliation_retains_track_conflicts_no_last_wins_or_retry = e1f.YoutubeAttachmentStateTest.test_reconciliation_retains_track_conflicts_no_last_wins_or_retry
    test_reconcile_without_history_refuses_and_exception_history_is_preserved = e1f.YoutubeAttachmentStateTest.test_reconcile_without_history_refuses_and_exception_history_is_preserved
    test_deadline_invalid_timeout_and_late_mutation_leave_replay_blocked = e1f.YoutubeAttachmentStateTest.test_deadline_invalid_timeout_and_late_mutation_leave_replay_blocked
    test_no_nested_public_locks_or_network_process_calls = e1f.YoutubeAttachmentStateTest.test_no_nested_public_locks_or_network_process_calls

    def test_actual_canonical_writes_preserve_protected_values_no_sidecar(self):
        self.ledger.update(extra={"null": None, "empty": [], "nested": {"keep": True}}, history=[{"old": 7}])
        self.ledger["youtube"].update(session_uri=None, history=[{"session_uri": "synthetic-history"}],
            last_error="PRIVATE ERROR", bytes_confirmed=42, review_state="awaiting_review", enabled=False)
        self.write_ledger()
        originals = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.run_simulation()
        self.assert_fixed(result)
        self.assertEqual(["preflight", "thumbnail", "caption"], self.transport.calls)
        saved = self.disk()
        envelope = saved["youtube"].pop("attachments")["synthetic_fixture"]
        self.assertEqual(self.ledger, saved)
        self.assertEqual({"schema_version", "version", "mode", "provenance", "live_verified", "record"}, set(envelope))
        self.assertEqual(1, envelope["schema_version"])
        self.assertEqual(y.CANONICAL_VERSION, envelope["version"])
        self.assertEqual("synthetic_fixture", envelope["mode"])
        self.assertEqual("synthetic_fixture", envelope["provenance"])
        self.assertIs(False, envelope["live_verified"])
        state = envelope["record"]
        self.assertEqual(digest({k: v for k, v in state.items() if k != "record_digest"}), state["record_digest"])
        self.assertEqual(y.CANONICAL_VERSION, state["binding"]["ledger"]["domain"])
        self.assertNotIn("PRIVATE", json.dumps(state))
        for kind in y.KINDS:
            self.assertEqual("acknowledged", state["attempts"][kind]["events"][-1])
        self.assertEqual(0o600, (self.root / "delivery.json").stat().st_mode & 0o777)
        self.assertFalse((self.root / y.NAME).exists())
        self.assertEqual(set(originals), {str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file()})
        for name, raw in originals.items():
            if name != "delivery.json":
                self.assertEqual(raw, (self.root / name).read_bytes(), name)

    def test_default_none_is_sidecar_and_ordinary_expired_id_discovery_ignores_canonical(self):
        self.run_simulation(attachment_backend=None)
        self.assertTrue((self.root / y.NAME).exists())
        self.assertEqual(self.ledger, self.disk())
        # Discovery also tolerates foreign/corrupt canonical diagnostic state; it is not activated.
        self.ledger["youtube"]["attachments"] = {"synthetic_fixture": None}
        self.write_ledger()
        self.video.unlink()
        (self.root / "status.json").write_text('{"status":"completed","artifacts_expired":true}')
        before = (self.root / "delivery.json").read_bytes()
        with patch.object(y, "simulate_attachments_locked", side_effect=AssertionError("disabled")):
            result = self.uploader.upload_video(self.root, self.video, self.metadata, self.token,
                attachment_transport=None, attachment_request=None, attachment_backend=None)
        self.assertEqual("fixture-video-alpha", result["video_id"])
        self.assertEqual(before, (self.root / "delivery.json").read_bytes())
        self.token.assert_not_called()

    def test_backend_only_partial_unsupported_force_nonfixture_refuse_before_io(self):
        marker = y.CanonicalFixtureLedger()
        for injection in ({"attachment_backend": marker},
                {"attachment_backend": marker, "attachment_transport": self.transport},
                {"attachment_backend": marker, "attachment_request": self.request},
                {"attachment_backend": object(), "attachment_transport": self.transport, "attachment_request": self.request},
                {"attachment_backend": "canonical", "attachment_transport": self.transport, "attachment_request": self.request},
                {"attachment_backend": marker, "attachment_transport": self.transport, "attachment_request": self.request, "force": True},
                {"attachment_backend": marker, "attachment_transport": object(), "attachment_request": self.request},
                {"attachment_backend": marker, "attachment_transport": self.transport, "attachment_request": {}}):
            with self.subTest(injection=list(injection)), \
                    patch.object(Path, "mkdir", side_effect=AssertionError("mkdir forbidden")) as mkdir, \
                    patch.object(self.uploader, "job_lock", side_effect=AssertionError("lock forbidden")) as lock, \
                    patch.object(y, "validate_simulation_job_dir", side_effect=AssertionError("path IO forbidden")) as validate, \
                    patch.object(y, "_json", side_effect=AssertionError("read forbidden")) as read:
                with self.assertRaises((self.uploader.UploadError, y.AttachmentSimulationError)):
                    self.uploader.upload_video(self.root, self.video, self.metadata, self.token, **injection)
                for mock in (mkdir, lock, validate, read):
                    mock.assert_not_called()
        self.assertEqual([], self.transport.calls)

    def test_foreign_null_empty_legacy_and_partial_attachment_shapes_refuse_without_repair(self):
        for value in (None, {}, [], {"thumbnail": {}}, {"synthetic_fixture": None}, {"synthetic_fixture": {}},
                {"synthetic_fixture": {}, "foreign": {}}, {"schema_version": 1}):
            self.ledger["youtube"]["attachments"] = value
            self.write_ledger()
            raw = (self.root / "delivery.json").read_bytes()
            with self.subTest(value=value), self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation()
            self.assertEqual(raw, (self.root / "delivery.json").read_bytes())
        self.assertEqual([], self.transport.calls)
        self.assertFalse((self.root / y.NAME).exists())

    def test_mixed_authority_refuses_both_backends(self):
        self.run_simulation()
        raw = (self.root / "delivery.json").read_bytes()
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation(attachment_backend=None)
        self.assertFalse((self.root / y.NAME).exists())
        (self.root / y.NAME).write_bytes(b"preserve partial authority")
        with self.assertRaises(y.AttachmentSimulationError):
            self.reconcile()
        self.assertEqual(raw, (self.root / "delivery.json").read_bytes())
        self.assertEqual(b"preserve partial authority", (self.root / y.NAME).read_bytes())

    def test_existing_sidecar_even_without_canonical_namespace_refuses(self):
        (self.root / y.NAME).write_bytes(b"partial sidecar")
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual(self.ledger, self.disk())
        self.assertEqual([], self.transport.calls)

    def test_preflight_exception_keeps_canonical_pending_and_blocks_replay(self):
        with patch.object(self.transport, "preflight", side_effect=RuntimeError("PRIVATE ERROR")) as preflight:
            self.assert_fixed(self.run_simulation())
            with self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation()
        self.assertEqual(1, preflight.call_count)
        for kind in y.KINDS:
            self.assertEqual(["pending"], self.state()["attempts"][kind]["events"])
        self.assertNotIn("PRIVATE ERROR", json.dumps(self.state()))

    def test_envelope_and_sealed_record_tampering_refuses_without_reset(self):
        self.run_simulation()
        original = self.disk()
        changes = [(key, value) for key, value in (("schema_version", True), ("version", "legacy"),
            ("mode", "live"), ("provenance", "live"), ("live_verified", True), ("record", None), ("extra", 1))]
        for key, value in changes:
            changed = deepcopy(original)
            changed["youtube"]["attachments"]["synthetic_fixture"][key] = value
            atomic_write_json(self.root / "delivery.json", changed)
            raw = (self.root / "delivery.json").read_bytes()
            with self.subTest(key=key), self.assertRaises(y.AttachmentSimulationError):
                self.reconcile()
            self.assertEqual(raw, (self.root / "delivery.json").read_bytes())
        for change in (lambda s: s.update(record_digest="f" * 64),
                lambda s: s["attempts"]["caption"].update(events=["acknowledged"]),
                lambda s: s["binding"]["ledger"].update(protected_sha256="f" * 64)):
            changed = deepcopy(original)
            change(changed["youtube"]["attachments"]["synthetic_fixture"]["record"])
            atomic_write_json(self.root / "delivery.json", changed)
            with self.assertRaises(y.AttachmentSimulationError):
                self.reconcile()
        self.assertEqual(["preflight", "thumbnail", "caption"], self.transport.calls)

    def test_protected_root_telegram_youtube_fields_changed_between_calls_refuse(self):
        self.run_simulation()
        original = self.disk()
        for change in (lambda s: s.update(extra={"preserve": True}),
                lambda s: s["telegram"].update(message_id=8),
                lambda s: s["youtube"].update(history=[{"old": 1}]),
                lambda s: s["youtube"].update(session_uri=None),
                lambda s: s["youtube"].update(status="pending"),
                lambda s: s["youtube"].update(video_id="fixture-video-other")):
            changed = deepcopy(original)
            change(changed)
            atomic_write_json(self.root / "delivery.json", changed)
            raw = (self.root / "delivery.json").read_bytes()
            with self.assertRaises(y.AttachmentSimulationError):
                self.reconcile()
            self.assertEqual(raw, (self.root / "delivery.json").read_bytes())

    def test_callback_field_raw_and_namespace_updates_are_preserved_not_overwritten(self):
        original = (self.root / "delivery.json").read_bytes()
        for mode in ("field", "raw", "namespace"):
            # Separate disposable history per subcase; no runtime repair/reset.
            with self.subTest(mode=mode):
                (self.root / "delivery.json").write_bytes(original)
                captured = []
                def mutate(kind, _):
                    if kind != "thumbnail":
                        return
                    changed = self.disk()
                    if mode == "field":
                        changed["telegram"]["message_id"] = 8
                    elif mode == "namespace":
                        changed["youtube"]["attachments"]["synthetic_fixture"]["record"]["attempts"]["caption"]["events"] = ["pending", "in_progress"]
                    atomic_write_json(self.root / "delivery.json", changed)
                    if mode == "raw":
                        with (self.root / "delivery.json").open("ab") as stream:
                            stream.write(b" ")
                    captured.append((self.root / "delivery.json").read_bytes())
                self.transport.hook = mutate
                with self.assertRaises(y.AttachmentSimulationError):
                    self.run_simulation()
                self.assertEqual(captured[0], (self.root / "delivery.json").read_bytes())
        self.assertEqual(3, self.transport.calls.count("thumbnail"))
        self.assertNotIn("caption", self.transport.calls)

    def test_atomic_failures_before_pending_before_ack_and_after_durable_ack(self):
        original = (self.root / "delivery.json").read_bytes()
        real_save = y.atomic_write_json
        for phase in ("pending", "before-ack", "lost-ack"):
            with self.subTest(phase=phase):
                (self.root / "delivery.json").write_bytes(original)
                self.transport.calls.clear()
                def save(path, value):
                    state = value["youtube"]["attachments"]["synthetic_fixture"]["record"]
                    ack = state["attempts"]["thumbnail"]["events"][-1] == "acknowledged"
                    if phase == "pending" or (phase == "before-ack" and ack):
                        raise OSError("synthetic failure")
                    real_save(path, value)
                    if phase == "lost-ack" and ack:
                        raise OSError("synthetic lost acknowledgement")
                with patch.object(y, "atomic_write_json", side_effect=save), self.assertRaises(y.AttachmentSimulationError):
                    self.run_simulation()
                if phase == "pending":
                    self.assertEqual(original, (self.root / "delivery.json").read_bytes())
                    self.assertEqual([], self.transport.calls)
                else:
                    self.assertEqual("in_progress" if phase == "before-ack" else "acknowledged",
                        self.state()["attempts"]["thumbnail"]["events"][-1])
                    with self.assertRaises(y.AttachmentSimulationError):
                        self.run_simulation()
                    self.assertEqual(["preflight", "thumbnail"], self.transport.calls)

    def test_readback_exact_raw_bytes_not_just_parsed_equality(self):
        real_save = y.atomic_write_json
        def save(path, value):
            real_save(path, value)
            with Path(path).open("ab") as stream:
                stream.write(b" ")
        with patch.object(y, "atomic_write_json", side_effect=save), self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual([], self.transport.calls)
        self.assertEqual(["pending"], self.state()["attempts"]["thumbnail"]["events"])
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()

    def test_ack_readback_substitution_cannot_be_adopted_or_advance_caption(self):
        real_save = y.atomic_write_json
        def save(path, value):
            real_save(path, value)
            state = value["youtube"]["attachments"]["synthetic_fixture"]["record"]
            if state["attempts"]["thumbnail"]["events"][-1] == "acknowledged":
                with Path(path).open("ab") as stream:
                    stream.write(b" ")
        with patch.object(y, "atomic_write_json", side_effect=save), self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual(["preflight", "thumbnail"], self.transport.calls)
        self.assertEqual("acknowledged", self.state()["attempts"]["thumbnail"]["events"][-1])
        with self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.reconcile()
        self.assertEqual(1, self.transport.calls.count("thumbnail"))
        self.assertNotIn("caption", self.transport.calls)

    def test_writer_change_during_merge_bounding_refuses_before_write(self):
        original_packet = e1f.d._packet
        captured = []
        def bound(value, deadline=None):
            result = original_packet(value, deadline)
            if isinstance(value, dict) and "telegram" in value and "attachments" in value.get("youtube", {}):
                changed = self.disk()
                changed["telegram"]["message_id"] = 8
                atomic_write_json(self.root / "delivery.json", changed)
                captured.append((self.root / "delivery.json").read_bytes())
            return result
        with patch.object(e1f.d, "_packet", side_effect=bound), \
                patch.object(y, "atomic_write_json", side_effect=AssertionError("lost write forbidden")) as save, \
                self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        save.assert_not_called()
        self.assertEqual(captured[-1], (self.root / "delivery.json").read_bytes())
        self.assertEqual([], self.transport.calls)

    def test_max_reconciliation_history_retains_conflicts_without_fifth_query(self):
        self.run_simulation()
        first = deepcopy(self.state()["attempts"]["caption"])
        for track in ("fixture-track-other", "fixture-track-alpha", "fixture-track-alpha", "fixture-track-alpha"):
            self.transport.track = track
            result = self.reconcile(["caption"])
            self.assertEqual("simulated_unresolved", result["attachments"]["caption"]["result"])
        state = self.state()["attempts"]["caption"]
        self.assertEqual(first["acknowledgement"], state["acknowledgement"])
        self.assertEqual(first["events"], state["events"])
        self.assertEqual(4, len(state["reconciliations"]))
        raw = (self.root / "delivery.json").read_bytes()
        with self.assertRaises(y.AttachmentSimulationError):
            self.reconcile(["caption"])
        self.assertEqual(raw, (self.root / "delivery.json").read_bytes())
        self.assertEqual(1, self.transport.calls.count("caption"))

    def test_readback_replacement_field_namespace_and_lost_write_refuse(self):
        original = (self.root / "delivery.json").read_bytes()
        real_save = y.atomic_write_json
        for mode in ("field", "namespace", "lost-write", "public"):
            (self.root / "delivery.json").write_bytes(original)
            (self.root / "delivery.json").chmod(0o600)
            def save(path, value):
                changed = deepcopy(value)
                if mode == "field":
                    changed["telegram"]["message_id"] = 8
                elif mode == "namespace":
                    changed["youtube"]["attachments"]["synthetic_fixture"]["record"]["record_digest"] = "f" * 64
                elif mode == "lost-write":
                    return
                real_save(path, changed)
                if mode == "public":
                    Path(path).chmod(0o644)
            with self.subTest(mode=mode), patch.object(y, "atomic_write_json", side_effect=save), self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation()
        self.assertEqual([], self.transport.calls)

    def test_entire_merged_ledger_is_bounded_before_atomic_write(self):
        # Original ledger is bounded, but cannot accommodate the pending record.
        self.ledger["extra"] = [["x" * 256] * 59, ["x" * 256] * 59]
        self.write_ledger()
        raw = (self.root / "delivery.json").read_bytes()
        with patch.object(y, "atomic_write_json", side_effect=AssertionError("write forbidden")) as save:
            with self.assertRaises(y.AttachmentSimulationError):
                self.run_simulation()
            save.assert_not_called()
        self.assertEqual(raw, (self.root / "delivery.json").read_bytes())
        self.assertEqual([], self.transport.calls)

    def test_source_context_and_policy_changes_refuse_not_reset(self):
        self.run_simulation()
        raw = (self.root / "delivery.json").read_bytes()
        sources = y._sources(y.time.monotonic() + 10)
        for key in sources:
            with patch.object(y, "_sources", return_value={**sources, key: "f" * 64}), self.assertRaises(y.AttachmentSimulationError):
                self.reconcile()
        context = e1f.d._context
        def changed(*args):
            return {**context(*args), "context_sha256": "f" * 64}
        self.packet["context_sha256"] = "f" * 64
        with patch.object(e1f.d, "_context", side_effect=changed), self.assertRaises(y.AttachmentSimulationError):
            self.reconcile()
        self.packet["context_sha256"] = self.context["context_sha256"]
        with patch.dict(y.POLICY, {"qc": "changed"}), self.assertRaises(y.AttachmentSimulationError):
            self.reconcile()
        self.assertEqual(raw, (self.root / "delivery.json").read_bytes())

    def test_sources_changed_after_durable_ack_refuse_before_next_kind(self):
        sources = y._sources(y.time.monotonic() + 10)
        changed = [False]
        real_save = y.atomic_write_json
        def save(path, value):
            real_save(path, value)
            state = value["youtube"]["attachments"]["synthetic_fixture"]["record"]
            if state["attempts"]["thumbnail"]["events"][-1] == "acknowledged":
                changed[0] = True
        with patch.object(y, "_sources", side_effect=lambda _: {**sources, "youtube-upload": "f" * 64} if changed[0] else sources), \
                patch.object(y, "atomic_write_json", side_effect=save), self.assertRaises(y.AttachmentSimulationError):
            self.run_simulation()
        self.assertEqual(["preflight", "thumbnail"], self.transport.calls)
        self.assertEqual("acknowledged", self.state()["attempts"]["thumbnail"]["events"][-1])

    def test_actual_sigkill_canonical_boundaries_preserve_ids_and_block_mutation_replay(self):
        code = '''
import sys,runpy,json,os,signal
from pathlib import Path
def deny(event,args):
    if event.startswith(('socket.','subprocess.','os.system','os.posix_spawn')):
        raise AssertionError('network/process forbidden')
    if event=='open' and isinstance(args[0],str) and (args[0].startswith(('/etc/','/run/')) or '.env' in args[0]):
        raise AssertionError('credential read forbidden')
sys.addaudithook(deny)
u=runpy.run_path(sys.argv[1],run_name='import_only')
from video_factory import youtube_attachments as y
from video_factory.upload_qc import metadata_for_seo
root=Path(sys.argv[2]); request=json.loads(Path(sys.argv[3]).read_text()); phase=sys.argv[4]
class Fixture:
    provenance='synthetic_fixture'
    def preflight(self,packet,**kwargs): return packet
    def receipt(self,kind,target):
        observation={k:v for k,v in target.items() if k not in ('provenance','context_sha256')}
        if kind=='caption': observation['track_id']='fixture-track-alpha'
        return {'provenance':'synthetic_fixture','context_sha256':target['context_sha256'],
                'outcome':'match','observations':[observation]}
    def set_thumbnail(self,target,**kwargs): return self.receipt('thumbnail',target)
    def insert_caption(self,target,**kwargs): return self.receipt('caption',target)
    def reconcile(self,kind,target,**kwargs): return self.receipt(kind,target)
def forbidden(*args,**kwargs): raise AssertionError('video/token path forbidden')
upload=u['upload_video']; upload.__globals__['youtube_request']=forbidden
metadata=metadata_for_seo(json.loads((root/'seo.json').read_text()))
real_save=y.atomic_write_json
def interrupt(path,value):
    real_save(path,value)
    attempt=value['youtube']['attachments']['synthetic_fixture']['record']['attempts']['thumbnail']
    events=attempt['events']; recs=attempt['reconciliations']
    stop=(phase=='pending' and events==['pending'] or
          phase=='in-progress' and events==['pending','in_progress'] or
          phase=='acknowledged' and events[-1]=='acknowledged' or
          phase=='reconcile-pending' and recs and recs[-1]['state']=='pending')
    if stop: os.kill(os.getpid(),signal.SIGKILL)
y.atomic_write_json=interrupt
def invoke():
    return upload(root,root/'output.mp4',metadata,forbidden,attachment_transport=Fixture(),
                  attachment_request=request,attachment_backend=y.CanonicalFixtureLedger())
invoke()
if phase=='reconcile-pending':
    request['operation']='reconcile'
    invoke()
raise AssertionError('kill boundary not reached')
'''
        for phase in ("pending", "in-progress", "acknowledged", "reconcile-pending"):
            with self.subTest(phase=phase):
                root = Path(self.temp) / phase / self.root.name
                shutil.copytree(self.root, root)
                request_path = root.parent / "request.json"
                atomic_write_json(request_path, self.request)
                child = subprocess.run([sys.executable, "-S", "-c", code,
                    str(e1f.ROOT / "scripts/youtube-upload"), str(root), str(request_path), phase],
                    env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONDONTWRITEBYTECODE": "1"},
                    capture_output=True, text=True, timeout=30)
                self.assertEqual(-signal.SIGKILL, child.returncode, child.stderr)
                ledger = root / "delivery.json"
                saved = json.loads(ledger.read_text())
                protected = deepcopy(saved)
                envelope = protected["youtube"].pop("attachments")["synthetic_fixture"]
                self.assertEqual(self.ledger, protected)
                self.assertIs(False, envelope["live_verified"])
                before = ledger.read_bytes()
                attempt = envelope["record"]["attempts"]["thumbnail"]
                expected = {"pending": ["pending"], "in-progress": ["pending", "in_progress"],
                            "acknowledged": ["pending", "in_progress", "acknowledged"],
                            "reconcile-pending": ["pending", "in_progress", "acknowledged"]}[phase]
                self.assertEqual(expected, attempt["events"])
                transport = Mock(provenance="synthetic_fixture")
                with self.assertRaises(y.AttachmentSimulationError):
                    self.uploader.upload_video(root, root / "output.mp4", self.metadata, self.token,
                        attachment_transport=transport, attachment_request=self.request,
                        attachment_backend=y.CanonicalFixtureLedger())
                self.assertEqual([], transport.mock_calls)
                self.assertEqual(before, ledger.read_bytes())
                transport.reconcile.side_effect = lambda kind, target, **_: self.transport.receipt(kind, target)
                result = self.uploader.upload_video(root, root / "output.mp4", self.metadata, self.token,
                    attachment_transport=transport,
                    attachment_request={**self.request, "operation": "reconcile", "kinds": ["thumbnail"]},
                    attachment_backend=y.CanonicalFixtureLedger())
                transport.preflight.assert_not_called()
                transport.set_thumbnail.assert_not_called()
                transport.insert_caption.assert_not_called()
                transport.reconcile.assert_called_once()
                self.assert_fixed(result)
                after = json.loads(ledger.read_text())
                current = after["youtube"].pop("attachments")["synthetic_fixture"]["record"]["attempts"]["thumbnail"]
                self.assertEqual(expected, current["events"])
                self.assertEqual(self.ledger, after)
                if phase == "reconcile-pending":
                    self.assertEqual("pending", current["reconciliations"][0]["state"])
                    self.assertEqual("simulated_unresolved", result["attachments"]["thumbnail"]["result"])
                self.assertFalse((root / y.NAME).exists())

    def test_actual_stdlib_audit_canonical_writes_no_network_credentials_or_processes(self):
        request = Path(self.temp) / "request.json"
        request.write_text(json.dumps(self.request))
        code = '''
import sys,runpy,json,os
from pathlib import Path
def deny(event,args):
    if event.startswith(('socket.','subprocess.','os.system','os.posix_spawn')):
        raise AssertionError('network/process forbidden')
    if event=='open' and isinstance(args[0],str) and (args[0].startswith(('/etc/','/run/')) or '.env' in args[0]):
        raise AssertionError('credential read forbidden')
sys.addaudithook(deny)
u=runpy.run_path(sys.argv[1],run_name='import_only')
from video_factory.youtube_attachments import CanonicalFixtureLedger,NAME
from video_factory.upload_qc import metadata_for_seo
root=Path(sys.argv[2]); request=json.loads(Path(sys.argv[3]).read_text())
class Fixture:
    provenance='synthetic_fixture'
    def preflight(self,packet,**kwargs): return packet
    def set_thumbnail(self,target,**kwargs): return None
    def insert_caption(self,target,**kwargs): return None
    def reconcile(self,kind,target,**kwargs): return None
def token(): raise AssertionError('credentials forbidden')
metadata=metadata_for_seo(json.loads((root/'seo.json').read_text()))
result=u['upload_video'](root,root/'output.mp4',metadata,token,attachment_transport=Fixture(),attachment_request=request,attachment_backend=CanonicalFixtureLedger())
assert result['status']=='unknown' and not result['upload_eligible']
assert not (root/NAME).exists()
assert json.loads((root/'delivery.json').read_text())['youtube']['attachments']['synthetic_fixture']['live_verified'] is False
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','google.auth'))
print('audited canonical fixture only')
'''
        result = subprocess.run([sys.executable, "-S", "-c", code, str(e1f.ROOT / "scripts/youtube-upload"),
            str(self.root), str(request)], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True, text=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("audited canonical fixture only", result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
