"""Offline sanitization and durable refusal, never privacy or production clearance."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.stages import review_digest as d, review as r, attachments as a
from video_factory.state import atomic_write_json
from test_attachments import attachment_fixture, fake_renderer, runner, IMAGE, SOURCE

CLI = ROOT / "scripts/prepare_review_digest.py"
IDENTIFIERS = ("dQw4w9WgXcQ", "abcdefghijk", "ABCDEFGHIJK", "AbCdEfGhIjK", "zzzzzzzzzzz",
               "-abcdefghij", "abcdefghij-", "abcde-fghij", "abcde_fghij", "-----------", "00000000000",
               "a1", "1a", "abc123", "n8n", "B2", "7", "12345", "1234567890", "000123", "0.5")
CHILD = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from video_factory.stages import review_digest as d, review as r
from video_factory.state import job_lock
root = Path(sys.argv[2])
revision = sys.argv[3]
"""


class ReviewDigestTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix="digest-shared-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.shared.cleanup)
        root = Path(cls.shared.name)
        attachment_fixture(root)
        atomic_write_json(root / "seo.json", {"youtube_title": "Lease review", "thumbnail_text": "Safe lease",
            "pinned_comment": "What would you test?", "youtube_description": "PRIVATE DESCRIPTION https://example.invalid",
            "youtube_tags": ["PRIVATE TAG"]})
        atomic_write_json(root / "actual_still.json", {"title": "Actual still", "subtitle": "A bounded write"})
        atomic_write_json(root / "script.json", {"title": "A second title", "sections": [{"text": "PRIVATE SOURCE EXCERPT"}]})
        atomic_write_json(root / "research.json", {"url": "https://example.invalid", "excerpt": "PRIVATE SOURCE EXCERPT"})
        atomic_write_json(root / "quality.json", {"failures": ["PRIVATE QC FAILURE"], "capture": "PRIVATE CAPTURE"})
        atomic_write_json(root / "delivery.json", {"studio_id": "PRIVATE STUDIO ID", "session": "PRIVATE SESSION"})
        a.prepare_attachments(root, props_name="actual_still.json", image=IMAGE, source=SOURCE, runner=runner, renderer=fake_renderer)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="digest-test-", dir="/tmp/opencode"))
        self.root = Path(self.temp) / "job_fixture"
        shutil.copytree(self.shared.name, self.root)
        self.opened = self.open()
        self.revision = self.opened["review"]["revision"]

    def open(self, **kwargs):
        return r.open_review(self.root, disclosure=kwargs.pop("disclosure", "not_required"), realism="non_realistic",
            actor="PRIVATE ACTOR", reason=kwargs.pop("reason", "PRIVATE REASON"), notes="PRIVATE NOTES", **kwargs)

    def prepare(self, **kwargs):
        return d.prepare_review_digest(self.root, expected_revision=kwargs.pop("expected_revision", self.revision), **kwargs)

    def show(self, **kwargs):
        return d.show_review_digest(self.root, expected_revision=kwargs.pop("expected_revision", self.revision), **kwargs)

    def cli(self, command, *args):
        return subprocess.run([sys.executable, "-S", str(CLI), command, "--job-dir", str(self.root), *args],
                              capture_output=True, text=True, timeout=20)

    def child(self, code):
        process = subprocess.Popen([sys.executable, "-S", "-c", CHILD + code, str(ROOT / "video-factory/app"), str(self.root), self.revision],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        return process

    def records(self):
        return sorted((self.root / "review_digests").glob("*/digest.json"))

    def test_exact_allowlist_and_actual_props_not_default_or_generated_alternatives(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.prepare()
        self.assertEqual(result, self.show())
        self.assertEqual([{"availability": "available", "text": v} for v in ("Lease review", "A second title")], result["titles"])
        self.assertEqual({"title": d._screen("Actual still", 48), "subtitle": d._screen("A bounded write", 64)}, result["thumbnail"])
        self.assertEqual({"decision": "not_required", "realism": "non_realistic"}, result["disclosure"])
        self.assertEqual({"state": "awaiting_review", "authentication": "self_declared"}, result["intent"])
        self.assertEqual("present_unassessed", result["evidence_presence"]["sources"])
        self.assertEqual("missing_unassessed", result["evidence_presence"]["audio_qc"])
        self.assertEqual({"cue_count": 1, "end_ms": 3733, "timing": "estimated", "reading_speed_exceeded": False,
                          "timing_review": "not_run"}, result["captions"])
        self.assertEqual(set(d._fixed()) | {"titles", "thumbnail_text", "pinned_comment", "thumbnail", "disclosure", "intent", "evidence_presence", "captions"}, set(result))
        for value in (result, self.show()):
            for key, fixed in d._fixed().items():
                self.assertEqual(fixed, value[key])
        raw = json.dumps(result) + "".join(p.read_text() for p in self.records())
        for secret in ("PRIVATE", "example.invalid", "Lease: 'safe'", "browser", "capture", "delivery.json", "sha256:aaaa"):
            self.assertNotIn(secret, raw)
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_private_unique_attempts_preserve_all_history_and_originals(self):
        self.prepare()
        first = {p: p.read_bytes() for p in (self.root / "review_digests").rglob("*") if p.is_file()}
        self.prepare()
        self.assertEqual(2, len(self.records()))
        self.assertEqual(first, {p: p.read_bytes() for p in first})
        for path in (self.root / "review_digests", *(self.root / "review_digests").rglob("*"), self.root / "review_digest.json"):
            self.assertEqual(0o700 if path.is_dir() else 0o600, path.stat().st_mode & 0o777)

    def test_whole_value_privacy_adversarial_corpus_and_fixed_labels(self):
        unsafe = ["safe\nunsafe", "safe\x00unsafe", "safe\tunsafe", "bad\x7f", "nonascii é", "bidi\u202e",
            "<b>markup</b>", "[link](host)", "**bold**", "&lt;html&gt;", "hello@example.invalid", "example.com",
            "example . com", "127.0.0.1", "https://example.invalid", "mailto:person", "/tmp/private", "C:\\private",
            "../private", "~/private", "file.txt", "PASSWORD huntertwo", "token short", "session short", "Cookie short",
            "Authorization Bearer short", "api-key short", "access key short", "private key short", "client secret short",
            "sk-short", "ghp-short", "github-pat-short", "AKIA-short", "a" * 24, "ABCdef0123456789ABCdef01XY",
            "deadbeef", "YWJjZGVmZ2hpamtsbW5vcHFyc3Q", "%61%62", "\\u0061", "base64 YWJj", "example dot com",
            "sessionid short", "password123", "mysecret value", "localhost",
            "a" * 401, " leading", "trailing ", "   ", 42, True, [], {}, "A safe prefix " + "x" * 401]
        unsafe += [value for identifier in IDENTIFIERS for value in (identifier, "Read " + identifier + " now.")]
        for value in unsafe:
            with self.subTest(value=repr(value)):
                self.assertEqual({"availability": "withheld", "text": None}, d._screen(value, 400))
        for value in (None, ""):
            self.assertEqual({"availability": "missing", "text": None}, d._screen(value, 400))
        for value in ("It's safe! (A test)", "Lease - write, check!", "z" * 10):
            self.assertEqual({"availability": "available", "text": value}, d._screen(value, 400))

    def test_identifier_values_are_withheld_whole_on_all_projection_and_cli_surfaces(self):
        withheld = {"availability": "withheld", "text": None}
        for index, identifier in enumerate(IDENTIFIERS):
            with self.subTest(identifier=identifier):
                prose = "Read " + identifier + " now."
                atomic_write_json(self.root / "seo.json", {"youtube_title": identifier, "thumbnail_text": prose, "pinned_comment": prose})
                atomic_write_json(self.root / "script.json", {"title": prose})
                atomic_write_json(self.root / "actual_still.json", {"title": prose, "subtitle": prose})
                a.prepare_attachments(self.root, props_name="actual_still.json", image=IMAGE, source=SOURCE, runner=runner, renderer=fake_renderer)
                self.revision = self.open(reason="Identifier case " + str(index))["review"]["revision"]
                projection = self.prepare()
                shown = self.show()
                results = [self.cli(command, "--expected-revision", self.revision) for command in ("prepare", "show")]
                for result in results:
                    self.assertEqual(0, result.returncode, result.stderr)
                    self.assertNotIn(prose, result.stdout + result.stderr)
                for value in (projection, shown, *(json.loads(result.stdout) for result in results)):
                    self.assertEqual([withheld], value["titles"])
                    for item in (value["thumbnail_text"], value["pinned_comment"], value["thumbnail"]["title"], value["thumbnail"]["subtitle"]):
                        self.assertEqual(withheld, item)
                    for key, fixed in d._fixed().items():
                        self.assertEqual(fixed, value[key])
                latest = json.loads((self.root / "review_digest.json").read_text())
                record = json.loads((self.root / "review_digests" / latest["attempt"] / "digest.json").read_text())
                self.assertEqual(projection, record["projection"])
                self.assertNotIn(prose, json.dumps(record))

    def test_identifier_policy_v2_refuses_cached_available_identifiers_without_repair(self):
        self.assertEqual("ascii_whole_value_withholding_v2", d.POLICY["text"])
        self.prepare()
        path = self.records()[0]
        record = json.loads(path.read_text())
        record["projection"]["titles"] = [{"availability": "available", "text": "Read dQw4w9WgXcQ now."}]
        record["inputs"]["policy_sha256"] = r.digest({**d.POLICY, "text": "ascii_whole_value_withholding_v1"})
        record = r._sealed({k: v for k, v in record.items() if k != "record_digest"})
        atomic_write_json(path, record)
        atomic_write_json(path.parent / "completed.json", d._pointer(record))
        atomic_write_json(self.root / "review_digest.json", d._pointer(record))
        saved = path.read_bytes()
        for method in (self.prepare, self.show):
            with self.assertRaisesRegex(d.DigestError, "unsafe_text"):
                method()
        for command in ("prepare", "show"):
            result = self.cli(command, "--expected-revision", self.revision)
            self.assertEqual(2, result.returncode, result.stderr)
            self.assertNotIn("dQw4w9WgXcQ", result.stdout + result.stderr)
        self.assertEqual(saved, path.read_bytes())

    def test_unsafe_values_withheld_in_persisted_and_cli_projection_no_hash_or_truncation(self):
        seo = json.loads((self.root / "seo.json").read_text())
        seo.update(youtube_title="Safe prefix session short", thumbnail_text="example.com", pinned_comment="<b>PRIVATE</b>")
        atomic_write_json(self.root / "seo.json", seo)
        atomic_write_json(self.root / "script.json", {"title": "a" * 24})
        atomic_write_json(self.root / "actual_still.json", {"title": "token short", "subtitle": ""})
        a.prepare_attachments(self.root, props_name="actual_still.json", image=IMAGE, source=SOURCE, runner=runner, renderer=fake_renderer)
        self.revision = self.open(reason="Fresh unsafe surfaces")["review"]["revision"]
        result = self.cli("prepare", "--expected-revision", self.revision)
        self.assertEqual(0, result.returncode, result.stderr)
        value = json.loads(result.stdout)
        self.assertEqual([{"availability": "withheld", "text": None}], value["titles"])
        self.assertEqual({"availability": "missing", "text": None}, value["thumbnail"]["subtitle"])
        for item in (value["thumbnail_text"], value["pinned_comment"], value["thumbnail"]["title"]):
            self.assertEqual({"availability": "withheld", "text": None}, item)
        for output in (result.stdout, self.records()[0].read_text()):
            self.assertNotIn("Safe prefix", output)
            self.assertNotIn("PRIVATE", output)
            self.assertNotIn("example.com", output)
        self.assertNotIn("sha256", result.stdout)

    def test_title_deduplication_no_synthesis_or_fallback_from_other_fields(self):
        atomic_write_json(self.root / "script.json", {"title": "Lease review", "youtube_title": "Not a candidate"})
        self.revision = self.open(reason="Same titles")["review"]["revision"]
        self.assertEqual([d._screen("Lease review", 100)], self.prepare()["titles"])

    def test_review_intent_pointer_changes_even_at_same_revision_require_new_digest(self):
        self.prepare()
        first = self.records()[0]
        saved = first.read_bytes()
        r.decide_review(self.root, expected_revision=self.revision, decision="approved", actor="PRIVATE DECIDER")
        with self.assertRaisesRegex(d.DigestError, "stale"):
            self.show()
        self.assertEqual("approved", self.prepare()["intent"]["state"])
        self.assertEqual(saved, first.read_bytes())

    def test_new_source_revision_preserves_completed_history_and_rejected_unknown_intent(self):
        self.prepare()
        saved = {p: p.read_bytes() for p in (self.root / "review_digests").rglob("*") if p.is_file()}
        atomic_write_json(self.root / "script.json", {"title": "Revised existing title"})
        self.revision = self.open(reason="Changed source", disclosure="unknown")["review"]["revision"]
        r.decide_review(self.root, expected_revision=self.revision, decision="rejected", actor="PRIVATE REJECTOR", notes="PRIVATE REJECTION")
        result = self.prepare()
        self.assertEqual("rejected", result["intent"]["state"])
        self.assertEqual("unknown", result["disclosure"]["decision"])
        for key, value in d._fixed().items():
            self.assertEqual(value, result[key])
        self.assertEqual(saved, {p: p.read_bytes() for p in saved})
        self.assertEqual(result, self.show())

    def test_exact_expected_revision_required_for_prepare_and_show(self):
        for method in (self.prepare, self.show):
            for revision in (None, "", "a" * 63, "A" * 64, "a" * 64, True):
                with self.subTest(method=method.__name__, revision=revision), self.assertRaises(ValueError):
                    method(expected_revision=revision)
        self.assertFalse((self.root / "review_digests").exists())

    def test_all_review_source_qc_presence_and_bytes_mutations_refuse(self):
        self.prepare()
        for name in r.ARTIFACTS + r.IDENTITY_FILES:
            path = self.root / name
            original = path.read_bytes() if path.exists() else None
            for raw in (b'{"PRIVATE":"new evidence"}', None):
                if raw is None:
                    if not path.exists():
                        continue
                    path.unlink()
                else:
                    path.write_bytes(raw)
                if raw == original:
                    continue
                # Missing remains missing only when the original was also absent.
                if raw is None and original is None:
                    continue
                with self.subTest(name=name, present=raw is not None), self.assertRaises(ValueError):
                    self.show()
                with self.assertRaises(ValueError):
                    self.prepare()
            if original is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(original)
        self.show()

    def test_attachment_media_metadata_props_timeline_and_review_inputs_stale(self):
        self.prepare()
        for name in ("attachments.json", "output.mp4", "seo.json", "actual_still.json", "timeline.json", "props.json", "subtitles.srt", "review.json"):
            path = self.root / name
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.show()
            path.write_bytes(original)
        self.show()

    def test_policy_module_cli_sources_and_review_source_changes_refuse(self):
        self.prepare()
        original = d._sources(time.monotonic() + 5)
        for name in original:
            with patch.object(d, "_sources", return_value={**original, name: {"sha256": "c" * 64, "size_bytes": 1}}):
                with self.assertRaisesRegex(d.DigestError, "stale"):
                    self.show()
                self.prepare()
            with self.assertRaisesRegex(d.DigestError, "stale"):
                self.show()
            self.prepare()
        with patch.dict(d.POLICY, {"text": "changed_policy"}):
            with self.assertRaisesRegex(d.DigestError, "stale"):
                self.show()
            self.prepare()
        with patch.object(r, "_sources", return_value={}):
            with self.assertRaises(ValueError):
                self.show()

    def test_current_internal_helpers_under_one_lease_and_no_public_nested_validation(self):
        with patch.object(r, "show_review", side_effect=AssertionError("nested lease")), patch.object(a, "validate_preparation", side_effect=AssertionError("nested lease")), patch.object(r, "_current", wraps=r._current) as current:
            self.prepare()
            self.show()
        self.assertGreaterEqual(current.call_count, 7)

    def test_mutation_before_writes_refuses_without_history(self):
        original, count = d._context, 0
        def mutate(*args):
            nonlocal count
            value = original(*args)
            count += 1
            if count == 1:
                atomic_write_json(self.root / "audio_qc.json", {"changed": True})
            return value
        with patch.object(d, "_context", side_effect=mutate), self.assertRaises(ValueError):
            self.prepare()
        self.assertFalse((self.root / "review_digests").exists())

    def test_mutation_after_record_preserves_attempt_and_prevents_advertising_or_repair(self):
        self.prepare()
        previous = (self.root / "review_digest.json").read_bytes()
        original = d._create
        def mutate(path, value, deadline):
            original(path, value, deadline)
            if path.name == "digest.json":
                atomic_write_json(self.root / "audio_qc.json", {"changed": True})
        with patch.object(d, "_create", side_effect=mutate), self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual(previous, (self.root / "review_digest.json").read_bytes())
        self.revision = self.open(reason="New revision cannot hide interruption")["review"]["revision"]
        with self.assertRaisesRegex(d.DigestError, "interrupted"):
            self.prepare()
        self.assertEqual(2, len(self.records()))

    def test_bound_attachment_reread_refuses_changed_props_name_before_reading_it(self):
        original, count = a._json, 0
        def changed(path, deadline):
            nonlocal count
            binding, value = original(path, deadline)
            if path.name == "attachments.json":
                count += 1
                if count == 2:
                    return {"sha256": "f" * 64, "size_bytes": 1}, {"props_name": "/private.json"}
            return binding, value
        with patch.object(a, "_json", side_effect=changed), self.assertRaisesRegex(d.DigestError, "inputs_changed"):
            self.prepare()

    def test_strict_json_partial_duplicate_nonfinite_orphan_and_forged_projection_refuse(self):
        self.prepare()
        record = self.records()[0]
        for path in (record, record.parent / "completed.json", self.root / "review_digest.json"):
            original = path.read_bytes()
            for raw in (b"{", b"{}", b"[]", b'{"x":1,"x":1}', b'{"x":NaN}', b'{"x":Infinity}'):
                path.write_bytes(raw)
                with self.subTest(path=path.name, raw=raw), self.assertRaises(ValueError):
                    self.show()
                self.assertEqual(raw, path.read_bytes())
            path.write_bytes(original)
        value = json.loads(record.read_text())
        for mutate in (lambda v: v["projection"].update(upload_eligible=True), lambda v: v["projection"].update(transmission_authorized=True),
                       lambda v: v["projection"].update(text_privacy_review="pass"), lambda v: v["projection"].update(actor="PRIVATE"),
                       lambda v: v["projection"]["thumbnail"].update(title=d._screen("safe", 48) | {"sha256": "f" * 64}),
                       lambda v: v["projection"]["captions"].update(cue_count=True), lambda v: v.update(schema_version=True)):
            changed = deepcopy(value)
            mutate(changed)
            atomic_write_json(record, r._sealed({k: v for k, v in changed.items() if k != "record_digest"}))
            with self.assertRaises(ValueError):
                self.show()

    def test_unsafe_private_modes_symlinks_nonregular_paths_and_traversal_refuse(self):
        self.prepare()
        record = self.records()[0]
        for path in (self.root / "review_digests", record.parent, record, record.parent / "completed.json", self.root / "review_digest.json"):
            mode = path.stat().st_mode & 0o777
            path.chmod(0o755 if path.is_dir() else 0o644)
            with self.subTest(path=path.name), self.assertRaises(ValueError):
                self.show()
            path.chmod(mode)
            retained = path.with_name(path.name + "-retained")
            path.rename(retained)
            path.symlink_to(retained, target_is_directory=retained.is_dir())
            with self.assertRaises(ValueError):
                self.prepare()
            path.unlink()
            retained.rename(path)
        for path in (self.root / "alias", Path(self.temp) / "ancestor"):
            path.symlink_to(self.root, target_is_directory=True)
            with self.assertRaises(ValueError):
                d.show_review_digest(path, expected_revision=self.revision)
        with self.assertRaises(ValueError):
            d.show_review_digest(self.root / ".." / self.root.name, expected_revision=self.revision)
        saved = record.read_bytes()
        record.unlink()
        os.mkfifo(record, 0o600)
        with self.assertRaises(ValueError):
            self.show()
        record.unlink()
        record.write_bytes(saved)

    def test_history_limits_oversized_and_missing_or_orphan_records_never_auto_repair(self):
        self.prepare()
        with patch.dict(d.POLICY, {"max_attempts": 1}), self.assertRaisesRegex(d.DigestError, "limit"):
            self.prepare()
        record = self.records()[0]
        saved = record.read_bytes()
        record.write_bytes(b" " * (d.POLICY["json_bytes"] + 1))
        with self.assertRaisesRegex(d.DigestError, "limit"):
            self.show()
        record.write_bytes(saved)
        for path in (record.parent / "latest.tmp", self.root / "review_digests" / "orphan"):
            path.write_text("orphan")
            with self.assertRaises(ValueError):
                self.prepare()
            path.unlink()
        marker = record.parent / "completed.json"
        marker.unlink()
        with self.assertRaisesRegex(d.DigestError, "interrupted"):
            self.prepare()
        self.assertFalse(marker.exists())

    def test_missing_or_forged_pointer_and_boolean_completion_refuse_without_repair(self):
        self.prepare()
        pointer = self.root / "review_digest.json"
        saved = pointer.read_bytes()
        pointer.unlink()
        for method in (self.prepare, self.show):
            with self.assertRaisesRegex(d.DigestError, "missing_pointer"):
                method()
        self.assertFalse(pointer.exists())
        pointer.write_bytes(saved)
        pointer.chmod(0o600)
        marker = self.records()[0].parent / "completed.json"
        original = json.loads(marker.read_text())
        atomic_write_json(marker, {**original, "schema_version": True})
        with self.assertRaisesRegex(d.DigestError, "completion_schema"):
            self.show()
        atomic_write_json(marker, original)
        atomic_write_json(pointer, {**original, "attempt": "digest-" + "f" * 32})
        with self.assertRaisesRegex(d.DigestError, "pointer_inconsistent"):
            self.prepare()

    def test_deadline_invalid_timeout_and_late_persistence_never_report_success(self):
        for timeout in (0, -1, True, float("nan"), float("inf")):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                self.prepare(timeout=timeout)
        clock, original = [0], d._create
        def delayed(path, value, deadline):
            original(path, value, deadline)
            if path.name == "completed.json":
                clock[0] = 61
        with patch.object(r.time, "monotonic", side_effect=lambda: clock[0]), patch.object(d, "_create", side_effect=delayed):
            with self.assertRaisesRegex(ValueError, "deadline"):
                self.prepare()
        # A durable completed record can exist despite a refused acknowledgement.
        self.show()
        with self.assertRaisesRegex(ValueError, "deadline"):
            d._create(self.root / "must-not-exist.json", {}, 0)
        self.assertFalse((self.root / "must-not-exist.json").exists())

    def test_actual_process_lock_contention_refuses_prepare_and_show_nonblocking(self):
        self.prepare()
        holder = self.child("""
with job_lock(root):
    print('ready', flush=True)
    sys.stdin.readline()
""")
        self.assertEqual("ready", holder.stdout.readline().strip())
        for command in ("prepare", "show"):
            result = self.cli(command, "--expected-revision", self.revision)
            self.assertEqual(2, result.returncode, result.stderr)
        holder.communicate("release\n", timeout=5)
        self.assertEqual(0, holder.returncode)
        self.show()

    def test_actual_concurrent_writer_refuses_second_without_overwriting_history(self):
        holder = self.child("""
original = d._create
def pause(path, value, deadline):
    original(path, value, deadline)
    if path.name == 'digest.json':
        print('ready', flush=True)
        sys.stdin.readline()
d._create = pause
d.prepare_review_digest(root, expected_revision=revision)
""")
        self.assertEqual("ready", holder.stdout.readline().strip())
        refused = self.cli("prepare", "--expected-revision", self.revision)
        self.assertEqual(2, refused.returncode, refused.stderr)
        _, stderr = holder.communicate("release\n", timeout=20)
        self.assertEqual(0, holder.returncode, stderr)
        self.assertEqual(1, len(self.records()))
        self.show()

    def test_actual_killed_record_and_pointer_writers_preserve_history_and_refuse_repair(self):
        self.prepare()
        first = {p: p.read_bytes() for p in (self.root / "review_digests").rglob("*") if p.is_file()}
        process = self.child("""
import os, signal
original = d.os.replace
def interrupt(src, dst):
    original(src, dst)
    os.kill(os.getpid(), signal.SIGKILL)
d.os.replace = interrupt
d.prepare_review_digest(root, expected_revision=revision)
""")
        process.communicate(timeout=20)
        self.assertEqual(-signal.SIGKILL, process.returncode)
        self.assertEqual(first, {p: p.read_bytes() for p in first})
        self.assertEqual(2, len(self.records()))
        self.revision = self.open(reason="Different revision after interruption")["review"]["revision"]
        for method in (self.prepare, self.show):
            with self.assertRaisesRegex(d.DigestError, "interrupted"):
                method()

    def test_actual_killed_first_record_writer_has_no_pointer_or_automatic_retry(self):
        process = self.child("""
import os, signal
original = d._create
def interrupt(path, value, deadline):
    original(path, value, deadline)
    if path.name == 'digest.json':
        os.kill(os.getpid(), signal.SIGKILL)
d._create = interrupt
d.prepare_review_digest(root, expected_revision=revision)
""")
        process.communicate(timeout=20)
        self.assertEqual(-signal.SIGKILL, process.returncode)
        self.assertFalse((self.root / "review_digest.json").exists())
        self.assertEqual(1, len(self.records()))
        with self.assertRaisesRegex(d.DigestError, "interrupted"):
            self.prepare()

    def test_stdlib_cli_prepare_show_errors_and_no_provider_import_or_delivery_read(self):
        delivery = self.root / "delivery.json"
        delivery.unlink()
        os.mkfifo(delivery)
        for command in ("prepare", "show"):
            result = self.cli(command, "--expected-revision", self.revision)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(self.show(), json.loads(result.stdout))
            self.assertNotIn(str(self.root), result.stdout + result.stderr)
            self.assertNotIn(self.revision, result.stdout + result.stderr)
        for args in ((), ("--expected-revision", "PRIVATE INVALID"), ("--publish", "PRIVATE INPUT")):
            result = self.cli("show", *args)
            self.assertEqual(2, result.returncode)
            self.assertNotIn("PRIVATE", result.stdout + result.stderr)
        process = self.child("""
import runpy
runpy.run_path(sys.argv[4], run_name='import_only')
assert not any(n in sys.modules for n in ('fastapi', 'pydantic', 'openai', 'httpx', 'google.auth'))
""".replace("sys.argv[4]", repr(str(CLI))))
        _, stderr = process.communicate(timeout=10)
        self.assertEqual(0, process.returncode, stderr)


if __name__ == "__main__":
    unittest.main()
