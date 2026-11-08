"""Offline intent is never authenticated approval or qualification evidence."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.stages import review as r
from video_factory.stages import attachments as a
from video_factory.stages.timeline import STAGE_DOWNSTREAM_ARTIFACTS, invalidate_downstream_for_change
from video_factory.state import atomic_write_json, digest
from test_attachments import attachment_fixture, fake_renderer, runner, IMAGE, SOURCE

CLI = ROOT / "scripts/review_video_job.py"
CHILD = """
import sys
sys.path.insert(0, sys.argv[1])
from video_factory.stages import review as r
from video_factory.state import job_lock
from pathlib import Path
root = Path(sys.argv[2])
"""


class OfflineReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix="review-shared-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.shared.cleanup)
        attachment_fixture(cls.shared.name)
        a.prepare_attachments(cls.shared.name, image=IMAGE, source=SOURCE, runner=runner, renderer=fake_renderer)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="review-test-", dir="/tmp/opencode"))
        self.root = Path(self.temp) / "job_fixture"
        shutil.copytree(self.shared.name, self.root)

    def open(self, **kwargs):
        args = {"disclosure": "not_required", "reason": "Non-realistic diagrams", "realism": "non_realistic",
                "actor": "self-declared-editor", "notes": "private draft notes"}
        args.update(kwargs)
        return r.open_review(self.root, **args)

    def decide(self, opened, **kwargs):
        args = {"expected_revision": opened["review"]["revision"], "decision": "approved", "actor": "local-reviewer"}
        args.update(kwargs)
        return r.decide_review(self.root, **args)

    def rebuild_after_renderer_invalidation(self):
        invalidate_downstream_for_change(self.root, "renderer")
        self.assertFalse((self.root / "review.json").exists())
        # Restore invalidated synthetic media; create a genuinely fresh attachment attempt.
        shutil.copyfile(Path(self.shared.name) / "output.mp4", self.root / "output.mp4")
        return a.prepare_attachments(self.root, image=IMAGE, source=SOURCE, runner=runner, renderer=fake_renderer)

    def cli(self, command, *args):
        return subprocess.run([sys.executable, "-S", str(CLI), command, "--job-dir", str(self.root), *args],
                              capture_output=True, text=True, timeout=20)

    def child(self, code, *args):
        process = subprocess.Popen([sys.executable, "-S", "-c", CHILD + code, str(ROOT / "video-factory/app"), str(self.root), *args],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        return process

    def test_private_create_once_intent_preserves_inputs_and_all_checks_unrun(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        opened = self.open()
        approved = self.decide(opened, notes="private acceptance intent")
        self.assertEqual("awaiting_review", opened["review"]["state"])
        self.assertEqual("approved", approved["review"]["state"])
        self.assertEqual(approved, r.show_review(self.root))
        for record in (approved["snapshot"], approved["decision"], approved["review"]):
            self.assertEqual("unknown", record["status"])
            self.assertFalse(record["upload_eligible"])
            self.assertEqual({key: "not_run" for key in a.UNRUN}, record["checks"])
            self.assertTrue(record.get("at", "+00:00").endswith("+00:00"))
        for path in (self.root / "reviews").rglob("*"):
            self.assertEqual(0o700 if path.is_dir() else 0o600, path.stat().st_mode & 0o777)
        self.assertEqual(0o700, (self.root / "reviews").stat().st_mode & 0o777)
        self.assertEqual(0o600, (self.root / "review.json").stat().st_mode & 0o777)
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        serialized = json.dumps(approved)
        self.assertNotIn("A lease protects", serialized)
        self.assertNotIn("Synthetic only", serialized)
        self.assertNotIn("video_id", serialized)

    def test_complete_disclosure_realism_approval_and_rejection_matrix(self):
        for disclosure in r.DISCLOSURES:
            for realism in r.REALISMS:
                with self.subTest(disclosure=disclosure, realism=realism):
                    opened = self.open(disclosure=disclosure, realism=realism)
                    if disclosure != "unknown" and realism == "non_realistic":
                        self.decide(opened)
                    else:
                        with self.assertRaisesRegex(r.ReviewError, "unresolved"):
                            self.decide(opened)
                        rejected = self.decide(opened, decision="rejected", notes="Needs a qualified review")
                        self.assertEqual("rejected", rejected["review"]["state"])

    def test_rejection_notes_expected_revision_and_transition_required(self):
        opened = self.open()
        for args in ({"decision": "rejected"}, {"expected_revision": ""}, {"expected_revision": "a" * 64},
                     {"decision": "scheduled"}, {"decision": "published"}):
            with self.subTest(args=args), self.assertRaises(r.ReviewError):
                self.decide(opened, **args)
        self.assertFalse((self.root / "reviews" / opened["review"]["revision"] / "decision.json").exists())

    def test_replay_reopening_and_input_reversion_never_overwrite_decisions(self):
        first = self.open()
        self.decide(first)
        path = self.root / "reviews" / first["review"]["revision"] / "decision.json"
        saved = path.read_bytes()
        with self.assertRaisesRegex(r.ReviewError, "replay"):
            self.decide(first, decision="rejected", notes="Cannot change prior intent")
        with self.assertRaisesRegex(r.ReviewError, "replay"):
            self.open(actor="different actor", notes="different notes")
        newer = self.open(reason="Revised declaration")
        with self.assertRaisesRegex(r.ReviewError, "stale_expected"):
            self.decide(first)
        self.decide(newer, decision="rejected", notes="Targeted rebuild")
        with self.assertRaisesRegex(r.ReviewError, "replay"):
            self.open()
        self.assertEqual(saved, path.read_bytes())

    def test_all_selected_artifact_presence_bytes_and_disappearance_invalidate(self):
        for name in r.ARTIFACTS + r.IDENTITY_FILES:
            with self.subTest(name=name):
                opened = self.open(reason=name)
                key = "files" if name in r.IDENTITY_FILES else None
                bindings = opened["snapshot"]["inputs"]["job_identity"][key] if key else opened["snapshot"]["inputs"]["artifacts"]
                self.assertEqual({"present": False, "sha256": None, "size_bytes": None}, bindings[name])
                path = self.root / name
                atomic_write_json(path, {"synthetic": "first"})
                with self.assertRaisesRegex(r.ReviewError, "inputs_changed"):
                    r.show_review(self.root)
                with self.assertRaises(r.ReviewError):
                    self.decide(opened)
                second = self.open(reason=name)
                self.assertNotEqual(opened["review"]["revision"], second["review"]["revision"])
                path.write_text('{"synthetic":"second"}')
                with self.assertRaises(r.ReviewError):
                    self.decide(second)
                third = self.open(reason=name)
                path.unlink()
                with self.assertRaises(r.ReviewError):
                    self.decide(third)

    def test_latest_attachment_repreparation_metadata_media_and_identity_binding(self):
        opened = self.open()
        a.prepare_attachments(self.root, image=IMAGE, source=SOURCE, runner=runner, renderer=fake_renderer)
        with self.assertRaises(r.ReviewError):
            self.decide(opened)
        self.open(reason="New attachment preparation")
        for name in ("output.mp4", "seo.json", "subtitles.srt", "props.json"):
            path, saved = self.root / name, (self.root / name).read_bytes()
            path.write_bytes(saved + b" ")
            with self.subTest(name=name), self.assertRaises(ValueError):
                r.show_review(self.root)
            path.write_bytes(saved)
        copied = Path(self.temp) / "job_other"
        shutil.copytree(self.root, copied)
        with self.assertRaisesRegex(r.ReviewError, "identity_or_policy_schema"):
            r.show_review(copied)

    def test_policy_source_and_disclosure_reason_change_revision(self):
        opened = self.open()
        current = r._sources(__import__("time").monotonic() + 5)
        with patch.object(r, "_sources", return_value={**current, "review.py": {"sha256": "c" * 64, "size_bytes": 1}}):
            with self.assertRaises(r.ReviewError):
                self.decide(opened)
            changed = self.open()
        self.assertNotEqual(opened["review"]["revision"], changed["review"]["revision"])
        with patch.dict(r.POLICY, {"authentication": "still_self_declared"}):
            with self.assertRaises(r.ReviewError):
                r.show_review(self.root)
        latest = self.open(reason="Changed reason")
        self.assertNotEqual(opened["review"]["revision"], latest["review"]["revision"])

    def test_single_lease_uses_internal_attachment_validation_and_rechecks(self):
        actual = a._validate_preparation
        with patch.object(a, "validate_preparation", side_effect=AssertionError("nested lease")), patch.object(a, "_validate_preparation", wraps=actual) as check:
            opened = self.open()
            self.decide(opened)
            r.show_review(self.root)
        self.assertGreaterEqual(check.call_count, 7)

    def test_mutation_before_open_writes_refuses_without_history(self):
        original, count = r._inputs, 0
        def mutate(*args):
            nonlocal count
            result = original(*args)
            count += 1
            if count == 1:
                atomic_write_json(self.root / "quality.json", {"changed": True})
            return result
        with patch.object(r, "_inputs", side_effect=mutate), self.assertRaisesRegex(r.ReviewError, "inputs_changed"):
            self.open()
        self.assertFalse((self.root / "reviews").exists())

    def test_mutation_after_decision_creation_never_advertises_and_blocks_replay(self):
        opened = self.open()
        pointer = (self.root / "review.json").read_bytes()
        original = r._create
        def mutate(path, value, deadline):
            original(path, value, deadline)
            if path.name == "decision.json":
                atomic_write_json(self.root / "audio_qc.json", {"changed": True})
        with patch.object(r, "_create", side_effect=mutate), self.assertRaises(r.ReviewError):
            self.decide(opened)
        self.assertEqual(pointer, (self.root / "review.json").read_bytes())
        with self.assertRaisesRegex(r.ReviewError, "interrupted_decision"):
            self.open(reason="New revision cannot hide interrupted decision")

    def test_actual_process_job_lock_is_nonblocking_and_released(self):
        holder = self.child("""
with job_lock(root):
    print('ready', flush=True)
    sys.stdin.readline()
""")
        self.assertEqual("ready", holder.stdout.readline().strip())
        refused = self.cli("open", "--actor", "local", "--reason", "Synthetic", "--disclosure", "not_required", "--realism", "non_realistic")
        self.assertEqual(2, refused.returncode, refused.stderr)
        holder.communicate("release\n", timeout=5)
        self.assertEqual(0, holder.returncode)
        self.open()

    def test_actual_concurrent_decision_processes_have_exactly_one_winner(self):
        opened = self.open()
        code = """
print('ready', flush=True)
sys.stdin.readline()
try:
    r.decide_review(root, expected_revision=sys.argv[3], decision='approved', actor='process')
except (ValueError, OSError, RuntimeError):
    sys.exit(2)
"""
        processes = [self.child(code, opened["review"]["revision"]) for _ in range(2)]
        for process in processes:
            self.assertEqual("ready", process.stdout.readline().strip())
        for process in processes:
            process.stdin.write("go\n")
            process.stdin.flush()
        for process in processes:
            process.communicate(timeout=20)
        self.assertEqual([0, 2], sorted(p.returncode for p in processes))
        self.assertEqual("approved", r.show_review(self.root)["review"]["state"])
        self.assertEqual(1, len(list((self.root / "reviews").glob("*/decision.json"))))

    def test_actual_concurrent_open_processes_do_not_overwrite_snapshot(self):
        code = """
print('ready', flush=True)
sys.stdin.readline()
try:
    r.open_review(root, disclosure='required', reason='Synthetic', realism='non_realistic', actor='process')
except (ValueError, OSError, RuntimeError):
    sys.exit(2)
"""
        processes = [self.child(code) for _ in range(2)]
        for process in processes:
            self.assertEqual("ready", process.stdout.readline().strip())
        for process in processes:
            process.stdin.write("go\n")
            process.stdin.flush()
        for process in processes:
            process.communicate(timeout=20)
        self.assertEqual([0, 2], sorted(p.returncode for p in processes))
        self.assertEqual(1, len(list((self.root / "reviews").glob("*/snapshot.json"))))
        r.show_review(self.root)

    def test_actual_killed_open_leaves_orphan_and_cannot_retry(self):
        process = self.child("""
import os, signal
original = r._create
def interrupt(path, value, deadline):
    original(path, value, deadline)
    if path.name == 'snapshot.json':
        os.kill(os.getpid(), signal.SIGKILL)
r._create = interrupt
r.open_review(root, disclosure='not_required', reason='Synthetic', realism='non_realistic', actor='process')
""")
        process.communicate(timeout=20)
        self.assertEqual(-signal.SIGKILL, process.returncode)
        self.assertFalse((self.root / "review.json").exists())
        self.assertEqual(1, len(list((self.root / "reviews").glob("*/snapshot.json"))))
        with self.assertRaisesRegex(r.ReviewError, "interrupted_open"):
            self.open(reason="Do not hide orphan")

    def test_actual_killed_decision_keeps_durable_record_and_refuses_replay(self):
        opened = self.open()
        process = self.child("""
import os, signal
original = r._create
def interrupt(path, value, deadline):
    original(path, value, deadline)
    if path.name == 'decision.json':
        os.kill(os.getpid(), signal.SIGKILL)
r._create = interrupt
r.decide_review(root, expected_revision=sys.argv[3], decision='rejected', actor='process', notes='Needs work')
""", opened["review"]["revision"])
        process.communicate(timeout=20)
        self.assertEqual(-signal.SIGKILL, process.returncode)
        decision_path = self.root / "reviews" / opened["review"]["revision"] / "decision.json"
        saved = decision_path.read_bytes()
        for operation in (lambda: self.decide(opened), lambda: self.open(reason="Different"), lambda: r.show_review(self.root)):
            with self.assertRaisesRegex(r.ReviewError, "interrupted_decision"):
                operation()
        self.assertEqual(saved, decision_path.read_bytes())
        fresh = self.rebuild_after_renderer_invalidation()
        self.assertTrue((self.root / fresh["thumbnail"]["path"]).is_file())
        with self.assertRaisesRegex(r.ReviewError, "interrupted_decision"):
            self.open(reason="Fresh attachments and declaration cannot hide interruption")
        self.assertEqual(saved, decision_path.read_bytes())
        self.assertFalse((decision_path.parent / "decided.json").exists())

    def test_actual_killed_after_decision_pointer_cannot_be_hidden_by_invalidation(self):
        opened = self.open()
        process = self.child("""
import os, signal
original = r.atomic_write_json
def interrupt(path, value):
    original(path, value)
    if path.name == 'review.json':
        os.kill(os.getpid(), signal.SIGKILL)
r.atomic_write_json = interrupt
r.decide_review(root, expected_revision=sys.argv[3], decision='approved', actor='process')
""", opened["review"]["revision"])
        process.communicate(timeout=20)
        self.assertEqual(-signal.SIGKILL, process.returncode)
        self.assertEqual("approved", json.loads((self.root / "review.json").read_text())["state"])
        directory = self.root / "reviews" / opened["review"]["revision"]
        saved = {p: p.read_bytes() for p in directory.iterdir()}
        self.assertFalse((directory / "decided.json").exists())
        with self.assertRaisesRegex(r.ReviewError, "interrupted_decision"):
            r.show_review(self.root)
        self.rebuild_after_renderer_invalidation()
        with self.assertRaisesRegex(r.ReviewError, "interrupted_decision"):
            self.open(reason="Different declaration after invalidation")
        self.assertEqual(saved, {p: p.read_bytes() for p in directory.iterdir()})

    def test_completion_marker_schema_digest_privacy_and_pairing_are_strict_without_pointer(self):
        opened = self.open()
        completed = self.decide(opened)
        directory = self.root / "reviews" / opened["review"]["revision"]
        marker = directory / "decided.json"
        original = marker.read_bytes()
        expected = r._completion(completed["snapshot"], completed["decision"])
        self.assertEqual(expected, json.loads(original))
        self.assertEqual(0o600, marker.stat().st_mode & 0o777)
        self.rebuild_after_renderer_invalidation()
        for raw in (b'{', b'{}', b'{"x":1,"x":1}', b'{"x":NaN}'):
            marker.write_bytes(raw)
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.open(reason="New declaration")
            self.assertEqual(raw, marker.read_bytes())
        for changed in ({**expected, "schema_version": True}, {**expected, "record_digest": "f" * 64}):
            atomic_write_json(marker, changed)
            with self.assertRaisesRegex(r.ReviewError, "corrupt_record|completion_marker"):
                self.open(reason="A matching-looking marker must validate its own digest")
        for mutate in (lambda m: m.update(schema_version=True), lambda m: m.update(revision="f" * 64),
                       lambda m: m.update(decision_digest="f" * 64), lambda m: m.update(snapshot_digest="f" * 64),
                       lambda m: m.update(pointer_digest="f" * 64), lambda m: m.update(unexpected=True)):
            changed = deepcopy(expected)
            mutate(changed)
            atomic_write_json(marker, r._sealed({k: v for k, v in changed.items() if k != "record_digest"}))
            with self.assertRaisesRegex(r.ReviewError, "corrupt_record|completion_marker"):
                self.open(reason="New declaration")
        marker.write_bytes(original)
        marker.chmod(0o644)
        with self.assertRaisesRegex(r.ReviewError, "private_regular"):
            self.open(reason="New declaration")
        marker.chmod(0o600)
        marker.unlink()
        target = Path(self.temp) / "completion.json"
        target.write_bytes(original)
        marker.symlink_to(target)
        with self.assertRaises(ValueError):
            self.open(reason="New declaration")
        self.assertEqual(original, target.read_bytes())
        marker.unlink()
        marker.write_bytes(original)
        marker.chmod(0o600)
        decision_path = directory / "decision.json"
        decision = decision_path.read_bytes()
        decision_path.unlink()
        with self.assertRaisesRegex(r.ReviewError, "interrupted_decision"):
            self.open(reason="Marker cannot exist without decision")
        decision_path.write_bytes(decision)
        decision_path.chmod(0o600)
        self.open(reason="Completed historical marker allows a new revision")

    def test_create_refuses_before_writing_when_already_over_budget(self):
        path = self.root / "must-not-exist.json"
        with self.assertRaisesRegex(a.AttachmentError, "deadline"):
            r._create(path, {"bounded": True}, 0)
        self.assertFalse(path.exists())

    def test_delayed_final_open_marker_persistence_returns_refusal_not_success(self):
        clock, original = [0], r._sync
        def delayed(directory, deadline):
            original(directory, deadline)
            if (directory / "opened.json").exists():
                clock[0] = 61
        with patch.object(r.time, "monotonic", side_effect=lambda: clock[0]), patch.object(r, "_sync", side_effect=delayed):
            with self.assertRaisesRegex(a.AttachmentError, "deadline"):
                self.open()
        # Completion persisted before refusal: acknowledgement is uncertain, not auto-retried.
        self.assertEqual("awaiting_review", r.show_review(self.root)["review"]["state"])
        with self.assertRaisesRegex(r.ReviewError, "replay"):
            self.open()

    def test_delayed_final_decision_marker_persistence_returns_refusal_not_success(self):
        opened = self.open()
        clock, original = [0], r._sync
        def delayed(directory, deadline):
            original(directory, deadline)
            if (directory / "decided.json").exists():
                clock[0] = 61
        with patch.object(r.time, "monotonic", side_effect=lambda: clock[0]), patch.object(r, "_sync", side_effect=delayed):
            with self.assertRaisesRegex(a.AttachmentError, "deadline"):
                self.decide(opened)
        self.assertEqual("approved", r.show_review(self.root)["review"]["state"])
        with self.assertRaisesRegex(r.ReviewError, "replay"):
            self.decide(opened)

    def test_delayed_open_pointer_persistence_refuses_and_leaves_interrupted_open(self):
        clock, original = [0], r.atomic_write_json
        def delayed(path, value):
            original(path, value)
            clock[0] = 61
        with patch.object(r.time, "monotonic", side_effect=lambda: clock[0]), patch.object(r, "atomic_write_json", side_effect=delayed):
            with self.assertRaisesRegex(a.AttachmentError, "deadline"):
                self.open()
        self.assertTrue((self.root / "review.json").exists())
        self.assertFalse(list((self.root / "reviews").glob("*/opened.json")))
        with self.assertRaisesRegex(r.ReviewError, "interrupted_open"):
            r.show_review(self.root)

    def test_delayed_decision_pointer_persistence_remains_interrupted_after_invalidation(self):
        opened = self.open()
        clock, original = [0], r.atomic_write_json
        def delayed(path, value):
            original(path, value)
            clock[0] = 61
        with patch.object(r.time, "monotonic", side_effect=lambda: clock[0]), patch.object(r, "atomic_write_json", side_effect=delayed):
            with self.assertRaisesRegex(a.AttachmentError, "deadline"):
                self.decide(opened)
        self.assertEqual("approved", json.loads((self.root / "review.json").read_text())["state"])
        self.assertFalse(list((self.root / "reviews").glob("*/decided.json")))
        self.rebuild_after_renderer_invalidation()
        with self.assertRaisesRegex(r.ReviewError, "interrupted_decision"):
            self.open(reason="No timeout bypass")

    def test_strict_json_corruption_duplicate_nonfinite_and_partial_records_fail_closed(self):
        opened = self.open()
        snapshot = self.root / "reviews" / opened["review"]["revision"] / "snapshot.json"
        for path in (snapshot, self.root / "review.json", self.root / "attachments.json"):
            saved = path.read_bytes()
            for raw in (b'{', b'{}', b'[]', b'{"x":1,"x":1}', b'{"x":NaN}', b'{"x":Infinity}'):
                path.write_bytes(raw)
                with self.subTest(path=path.name, raw=raw), self.assertRaises(ValueError):
                    self.decide(opened)
                self.assertEqual(raw, path.read_bytes())
            path.write_bytes(saved)
        decision = snapshot.parent / "decision.json"
        decision.write_text('{"partial":')
        decision.chmod(0o600)
        with self.assertRaises(ValueError):
            self.open(reason="No bypass")

    def test_orphan_files_directories_pointer_and_public_modes_refuse(self):
        opened = self.open()
        directory = self.root / "reviews" / opened["review"]["revision"]
        for path in (directory / "unexpected", self.root / "reviews" / "orphan"):
            path.write_text("orphan")
            with self.assertRaises(ValueError):
                r.show_review(self.root)
            path.unlink()
        for path in (self.root / "reviews", directory, directory / "snapshot.json", self.root / "review.json"):
            mode = path.stat().st_mode & 0o777
            path.chmod(0o755 if path.is_dir() else 0o644)
            with self.subTest(path=path.name), self.assertRaises(r.ReviewError):
                self.decide(opened)
            path.chmod(mode)
        saved = (self.root / "review.json").read_bytes()
        atomic_write_json(self.root / "review.json", {"revision": "f" * 64})
        with self.assertRaisesRegex(r.ReviewError, "orphan_pointer"):
            self.open(reason="No orphan bypass")
        (self.root / "review.json").write_bytes(saved)

    def test_symlink_inputs_history_pointer_locks_root_and_ancestors_refuse(self):
        opened = self.open()
        directory = self.root / "reviews" / opened["review"]["revision"]
        for path in (self.root / "attachments.json", self.root / "review.json", directory / "snapshot.json",
                     directory / "opened.json", self.root / "quality.json"):
            existed = path.exists()
            saved = path.read_bytes() if existed else b'{}'
            target = Path(self.temp) / "target.json"
            target.write_bytes(saved)
            if existed:
                path.unlink()
            path.symlink_to(target)
            with self.subTest(path=path.name), self.assertRaises(ValueError):
                self.decide(opened)
            self.assertEqual(saved, target.read_bytes())
            path.unlink()
            if existed:
                path.write_bytes(saved)
                path.chmod(0o600)
        alias = Path(self.temp) / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            r.show_review(alias)
        ancestor = Path(self.temp) / "ancestor"
        ancestor.symlink_to(Path(self.temp), target_is_directory=True)
        with self.assertRaises(ValueError):
            r.show_review(ancestor / self.root.name)
        lock = Path(self.temp) / ".locks" / "job_fixture.lock"
        lock.unlink()
        lock.symlink_to(Path(self.temp) / "target.json")
        with self.assertRaises(ValueError):
            self.decide(opened)

    def test_history_symlink_directories_and_nonregular_input_refuse(self):
        opened = self.open()
        directory = self.root / "reviews" / opened["review"]["revision"]
        for path in (directory, self.root / "reviews"):
            target = path.with_name(path.name + "-retained")
            path.rename(target)
            path.symlink_to(target, target_is_directory=True)
            with self.assertRaises(ValueError):
                r.show_review(self.root)
            path.unlink()
            target.rename(path)
        os.mkfifo(self.root / "quality.json")
        with self.assertRaises(ValueError):
            self.decide(opened)

    def test_bounded_text_artifacts_history_deadline_and_unsafe_path(self):
        for args in ({"actor": ""}, {"actor": "x" * 129}, {"reason": ""}, {"reason": "x" * 2049},
                     {"notes": "x" * 4097}, {"notes": "bad\ncontrol"}, {"actor": " leading"},
                     {"disclosure": "inferred"}, {"realism": "cartoon"}, {"timeout": 0}, {"timeout": float("nan")},
                     {"timeout": float("inf")}, {"timeout": True}):
            with self.subTest(args=list(args)), self.assertRaises(ValueError):
                self.open(**args)
        with self.assertRaises(r.ReviewError):
            r.show_review(self.root / ".." / self.root.name)
        path = self.root / "quality.json"
        path.write_bytes(b" " * (r.POLICY["json_bytes"] + 1))
        with self.assertRaises(ValueError):
            self.open()
        path.unlink()
        self.open()
        with patch.dict(r.POLICY, {"max_revisions": 1}), self.assertRaises(r.ReviewError):
            self.open(reason="Over limit")

    def test_forged_qualification_or_unsupported_decision_never_passes(self):
        opened = self.open()
        self.decide(opened)
        path = self.root / "reviews" / opened["review"]["revision"] / "decision.json"
        original = json.loads(path.read_text())
        for mutate in (lambda v: v.update(upload_eligible=True), lambda v: v.update(upload_eligible=0),
                       lambda v: v.update(schema_version=True), lambda v: v.update(status="pass"),
                       lambda v: v["checks"].update(operator_review="pass"), lambda v: v.update(state="published"),
                       lambda v: v.update(from_state="approved"), lambda v: v.update(at="2026-11-08T10:00:00")):
            changed = deepcopy(original)
            mutate(changed)
            changed = r._sealed({k: v for k, v in changed.items() if k != "record_digest"})
            atomic_write_json(path, changed)
            with self.assertRaises(ValueError):
                r.show_review(self.root)

    def test_invalidation_only_removes_latest_pointer_preserving_history(self):
        opened = self.open()
        self.decide(opened)
        before = {p: p.read_bytes() for p in (self.root / "reviews").rglob("*.json")}
        for stage, artifacts in STAGE_DOWNSTREAM_ARTIFACTS.items():
            self.assertIn("review.json", artifacts, stage)
            self.assertNotIn("reviews", artifacts, stage)
        invalidate_downstream_for_change(self.root, "renderer")
        self.assertFalse((self.root / "review.json").exists())
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.rebuild_after_renderer_invalidation()
        newer = self.open(reason="Normal rebuild after completed historical decision")
        self.assertNotEqual(opened["review"]["revision"], newer["review"]["revision"])
        self.decide(newer)
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_stdlib_cli_complete_flow_has_private_summaries_and_no_provider_imports(self):
        result = self.cli("open", "--actor", "private-actor", "--reason", "private-rationale", "--notes", "private-note",
                          "--disclosure", "not_required", "--realism", "non_realistic")
        self.assertEqual(0, result.returncode, result.stderr)
        opened = json.loads(result.stdout)
        shown = self.cli("show")
        self.assertEqual(0, shown.returncode, shown.stderr)
        self.assertEqual(opened, json.loads(shown.stdout))
        decided = self.cli("decide", "--expected-revision", opened["revision"], "--actor", "private-decider", "--decision", "approved")
        self.assertEqual(0, decided.returncode, decided.stderr)
        self.assertEqual("approved", json.loads(decided.stdout)["state"])
        for output in (result, shown, decided):
            self.assertNotIn("private-", output.stdout + output.stderr)
            self.assertNotIn(str(self.root), output.stdout + output.stderr)
        replay = self.cli("decide", "--expected-revision", opened["revision"], "--actor", "private-decider", "--decision", "approved")
        self.assertEqual(2, replay.returncode)
        self.assertEqual({"error": "offline_review_refused", "upload_eligible": False}, json.loads(replay.stdout))
        process = self.child("""
import runpy
runpy.run_path(sys.argv[3], run_name='import_only')
assert not any(n in sys.modules for n in ('fastapi', 'pydantic', 'openai', 'httpx', 'google.auth'))
""", str(CLI))
        _, stderr = process.communicate(timeout=10)
        self.assertEqual(0, process.returncode, stderr)

    def test_cli_argument_errors_never_echo_private_values(self):
        result = self.cli("open", "--actor", "private-actor", "--reason", "private-reason", "--notes", "private-note",
                          "--disclosure", "private-invalid-disclosure", "--realism", "non_realistic")
        self.assertEqual(2, result.returncode)
        self.assertNotIn("private-", result.stdout + result.stderr)
        self.assertEqual({"error": "offline_review_arguments_refused", "upload_eligible": False}, json.loads(result.stderr))
        result = self.cli("decide", "--actor", "private-actor", "--decision", "approved")
        self.assertEqual(2, result.returncode)
        self.assertNotIn("private-", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
