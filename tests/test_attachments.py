"""Offline attachment byte/format contracts, not remote grants or production QC."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.stages import attachments as a
from video_factory.stages import timeline as timeline_stage
from video_factory.stages.timeline import build_timeline, timeline_subtitles, STAGE_DOWNSTREAM_ARTIFACTS, invalidate_downstream_for_change
from video_factory.providers.tts import build_prepared_tts
from video_factory.state import atomic_write_json, digest, job_lock

IMAGE = "sha256:" + "a" * 64
SOURCE = ROOT / "video-factory/remotion"


def png_fixture(width=1280, height=720, *, scanline_filter=0, tail=b""):
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress((bytes([scanline_filter]) + b"\x18\x32\x50" * width) * height) + tail) + chunk(b"IEND", b""))


def attachment_fixture(root):
    root = Path(root)
    sections = [{"id": "s1", "text": "A lease protects the state before a write.", "duration_seconds": 3}]
    timeline = build_timeline(sections, prepared_tts=build_prepared_tts(sections))
    duration = timeline["total_duration_frames"] / 30
    atomic_write_json(root / "status.json", {"status": "completed"})
    atomic_write_json(root / "timeline.json", timeline)
    atomic_write_json(root / "props.json", {"render_timing": {"version": timeline["timeline_version"], "fps": 30,
        "total_duration_frames": timeline["total_duration_frames"], **{k: timeline.get(k) for k in ("intro", "outro", "stinger")},
        "sections": [{k: entry[k] for k in ("id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")}
                     for entry in timeline["sections"]]}})
    atomic_write_json(root / "seo.json", {"youtube_title": "Lease review", "youtube_description": "Synthetic only", "youtube_tags": ["lease"]})
    atomic_write_json(root / "thumbnail_props.json", {"title": "Lease: 'safe'", "subtitle": '<b>literal</b> & 100%: [x] \\ "q"'})
    srt, _ = timeline_subtitles(timeline)
    (root / "subtitles.srt").write_text(srt)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c=navy:s=160x90:r=30:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency=997:sample_rate=48000:duration={duration}", "-c:v", "libx264", "-threads", "1",
        "-c:a", "aac", "-shortest", str(root / "output.mp4")], check=True, capture_output=True, timeout=30)
    return timeline


def runner(command, timeout):
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout)


def fake_renderer(*_):
    return png_fixture(), {"remotion": "4.0.424", "version": "144.0.7559.20", "binarySha256": "b" * 64,
                           "path": "/app/remotion/node_modules/.remotion/synthetic-browser"}


class AttachmentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="attachment-shared-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.timeline = attachment_fixture(cls.temp.name)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="attachment-test-", dir="/tmp/opencode"))
        self.root = Path(self.temp) / "job_fixture"
        shutil.copytree(self.__class__.temp.name, self.root)

    def prepare(self, **kwargs):
        return a.prepare_attachments(self.root, image=IMAGE, source=SOURCE, runner=runner,
            renderer=kwargs.pop("renderer", fake_renderer), **kwargs)

    def test_private_pass_is_preparation_only_and_preserves_sources_and_previous_reviews(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        first = self.prepare()
        self.assertEqual("pass", a.validate_preparation(self.root, first)["preparation_status"])
        self.assertEqual("unknown", first["status"])
        self.assertFalse(first["upload_eligible"])
        self.assertTrue(all(value == "not_run" for value in first["checks"].values()))
        self.assertEqual("estimated", first["srt"]["timing"])
        self.assertEqual(0o600, (self.root / "attachments.json").stat().st_mode & 0o777)
        self.assertEqual(0o600, (self.root / first["thumbnail"]["path"]).stat().st_mode & 0o777)
        second = self.prepare()
        self.assertNotEqual(first["thumbnail"]["path"], second["thumbnail"]["path"])
        self.assertTrue((self.root / first["thumbnail"]["path"]).exists())
        self.assertEqual(before, {name: (self.root / name).read_bytes() for name in before})
        self.assertNotIn("video_id", json.dumps(first))

    def test_literal_props_and_density_refusal(self):
        props = {"title": "It's: [x]; 100%", "subtitle": '<script> \\ " & = %'}
        self.assertEqual(props, a.validate_thumbnail_props(props))
        for title in ("", "x" * 17, "x " * 25, " leading", "two  spaces", "bad\nline", "bad\u202e"):
            with self.subTest(title=title), self.assertRaises(a.AttachmentError):
                a.validate_thumbnail_props({"title": title, "subtitle": ""})
        with self.assertRaises(a.AttachmentError):
            a.validate_thumbnail_props({**props, "image": "https://example.invalid"})

    def test_verification_rehash_growth_is_bounded_before_tools_and_preserves_prior_review(self):
        report = self.prepare()
        thumbnail = self.root / report["thumbnail"]["path"]
        retained = {path: path.read_bytes() for path in
                    (self.root / "attachments.json", thumbnail, thumbnail.with_name("receipt.json"))}
        video = self.root / "output.mp4"
        identity = (video.stat().st_dev, video.stat().st_ino)
        cap = max(video.stat().st_size + 1, 131072)
        original_read, verify = os.read, a.verify_rendered_media
        verifying, reads = [False], []

        def media_verification(*args, **kwargs):
            self.assertTrue(callable(kwargs.get("artifact_reader")))
            verifying[0] = True
            return verify(*args, **kwargs)

        def growing_read(fd, count):
            info = os.fstat(fd)
            if verifying[0] and (info.st_dev, info.st_ino) == identity:
                with video.open("ab") as stream:
                    stream.write(b"x" * (cap + 1))
                chunk = original_read(fd, count)
                reads.append((count, len(chunk)))
                return chunk
            return original_read(fd, count)

        tools, renderer = Mock(side_effect=AssertionError("media tool forbidden")), Mock(side_effect=AssertionError("renderer forbidden"))
        with patch.dict(a.POLICY, {"max_media_bytes": cap}), \
                patch.object(a, "verify_rendered_media", side_effect=media_verification), \
                patch.object(os, "read", side_effect=growing_read), \
                patch.object(timeline_stage, "file_artifact", side_effect=AssertionError("unbounded fallback forbidden")) as legacy:
            with self.assertRaisesRegex(ValueError, "ocr_input_limit"):
                a.prepare_attachments(self.root, image=IMAGE, source=SOURCE, runner=tools, renderer=renderer)
        self.assertEqual(cap + 1, sum(size for _, size in reads))
        self.assertLessEqual(len(reads), cap // 65536 + 1)
        self.assertTrue(all(0 < count <= 65536 for count, _ in reads))
        for operation in (tools, renderer, legacy):
            operation.assert_not_called()
        self.assertEqual(retained, {path: path.read_bytes() for path in retained})
        with job_lock(self.root, blocking=False):
            pass

    def test_verification_rehash_expiry_is_checked_after_read_before_tools(self):
        report = self.prepare()
        thumbnail = self.root / report["thumbnail"]["path"]
        retained = {path: path.read_bytes() for path in
                    (self.root / "attachments.json", thumbnail, thumbnail.with_name("receipt.json"))}
        video = self.root / "output.mp4"
        identity = (video.stat().st_dev, video.stat().st_ino)
        original_read, verify = os.read, a.verify_rendered_media
        verifying, clock, reads = [False], [0], []

        def media_verification(*args, **kwargs):
            self.assertTrue(callable(kwargs.get("artifact_reader")))
            verifying[0] = True
            return verify(*args, **kwargs)

        def late_read(fd, count):
            chunk = original_read(fd, count)
            info = os.fstat(fd)
            if verifying[0] and (info.st_dev, info.st_ino) == identity:
                reads.append(len(chunk))
                clock[0] = a.POLICY["deadline_seconds"] + 1
            return chunk

        tools, renderer = Mock(side_effect=AssertionError("media tool forbidden")), Mock(side_effect=AssertionError("renderer forbidden"))
        with patch.object(a.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(a, "verify_rendered_media", side_effect=media_verification), \
                patch.object(os, "read", side_effect=late_read), \
                patch.object(timeline_stage, "file_artifact", side_effect=AssertionError("unbounded fallback forbidden")) as legacy:
            with self.assertRaisesRegex(ValueError, "ocr_deadline_exceeded"):
                a.prepare_attachments(self.root, image=IMAGE, source=SOURCE, runner=tools, renderer=renderer)
        self.assertEqual(1, len(reads))
        self.assertGreater(reads[0], 0)
        for operation in (tools, renderer, legacy):
            operation.assert_not_called()
        self.assertEqual(retained, {path: path.read_bytes() for path in retained})
        with job_lock(self.root, blocking=False):
            pass

    def test_media_verifier_omitted_and_none_reader_keep_default_behavior(self):
        video = self.root / "output.mp4"
        expected = a._read(video, a.POLICY["max_media_bytes"], time.monotonic() + 5)[0]
        for kwargs in ({}, {"artifact_reader": None}):
            with self.subTest(kwargs=kwargs), patch.object(timeline_stage, "file_artifact", wraps=timeline_stage.file_artifact) as legacy:
                result = timeline_stage.verify_rendered_media(video, run_subprocess_fn=runner, **kwargs)
                legacy.assert_called_once_with(video)
                self.assertEqual("pass", result["status"])
                self.assertTrue(result["full_decode"])
                self.assertEqual(expected["sha256"], result["sha256"])
                self.assertEqual(expected["size_bytes"], result["size_bytes"])

    def test_actual_typescript_component_and_root(self):
        result = subprocess.run(["node", str(ROOT / "tests/remotion_thumbnail_contract.cjs")], cwd=SOURCE,
            capture_output=True, text=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("pass", json.loads(result.stdout)["status"])

    def test_strict_srt_timestamps_indices_bounds_and_text(self):
        good = b"1\n00:00:00,000 --> 00:00:01,000\nLiteral punctuation: [x] & %\n"
        self.assertEqual(1, a.validate_srt(good, 2)["cue_count"])
        malformed = [good.replace(b"1\n", b"2\n", 1), good.replace(b"01,000", b"00,000"),
            good.replace(b"01,000", b"03,000"), good.replace(b"00:00:01", b"00:60:01"),
            good.replace(b",000", b".000"), good.replace(b"Literal", b"<b>Literal"),
            good + b"\n2\n00:00:00,900 --> 00:00:01,900\nOverlap\n", good.replace(b"Literal", b"x" * 43),
            b"\xef\xbb\xbf" + good, good.replace(b"Literal", b"bad\x00")]
        for raw in malformed:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                a.validate_srt(raw, 2)

    def test_full_png_rejects_crc_deflate_filter_tail_truncation_and_geometry(self):
        valid = png_fixture()
        bad_crc = bytearray(valid)
        bad_crc[50] ^= 1
        cases = (bytes(bad_crc), valid[:-12], png_fixture(scanline_filter=5), png_fixture(tail=b"trailing"),
                 png_fixture(640, 360), valid + b"garbage", valid[:33] + valid[33:50])
        for raw in cases:
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                self.prepare(renderer=lambda *_: (raw, fake_renderer()[1]))
        self.assertFalse((self.root / "attachments.json").exists())

    def test_renderer_identity_and_receipt_object_schema_refuse(self):
        report = self.prepare()
        for mutate in (lambda r: r.update(image="latest"), lambda r: r.update(browser={}),
                       lambda r: r["browser"].update(remotion="unqualified"),
                       lambda r: r["browser"].update(version="changed"),
                       lambda r: r["browser"].update(binarySha256="not-a-hash"),
                       lambda r: r["browser"].update(path="/etc/browser"),
                       lambda r: r["browser"].update(path="/app/remotion/node_modules/.remotion/../browser"),
                       lambda r: r.update(media_verification=[]), lambda r: r.update(thumbnail=[])):
            changed = deepcopy(report)
            mutate(changed)
            changed["report_digest"] = digest({k: v for k, v in changed.items() if k != "report_digest"})
            with self.subTest(mutate=mutate), self.assertRaises(a.AttachmentError):
                a.validate_preparation(self.root, changed)
        for malformed in (None, [], "receipt"):
            with self.subTest(report=malformed), self.assertRaises(a.AttachmentError):
                a.validate_preparation(self.root, malformed)
        before = (self.root / "attachments.json").read_bytes()
        with self.assertRaises(a.AttachmentError):
            self.prepare(renderer=lambda *_: (png_fixture(), {}))
        self.assertEqual(before, (self.root / "attachments.json").read_bytes())

    def test_mutations_to_every_bound_surface_make_receipt_stale(self):
        report = self.prepare()
        for name in ("seo.json", "props.json", "timeline.json", "thumbnail_props.json", "status.json", "subtitles.srt", "output.mp4", report["thumbnail"]["path"]):
            path = self.root / name
            before = path.read_bytes()
            path.write_bytes(before + b" ")
            with self.subTest(name=name), self.assertRaises(ValueError):
                a.validate_preparation(self.root, report)
            path.write_bytes(before)
        with patch.object(a, "preparer_sources", return_value={}):
            with self.assertRaises(a.AttachmentError):
                a.validate_preparation(self.root, report)

    def test_frozen_renderer_source_mutations_invalidate_without_touching_reviews(self):
        source = Path(self.temp) / "remotion"
        for name in a.render_sources(SOURCE, time.monotonic() + 10):
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / name, target)
        report = a.prepare_attachments(self.root, image=IMAGE, source=source, runner=runner, renderer=fake_renderer)
        (source / "src/compositions/ThumbnailStill.tsx").write_text("changed")
        with self.assertRaises(a.AttachmentError):
            a.validate_preparation(self.root, report, source=source)
        self.assertTrue((self.root / report["thumbnail"]["path"]).exists())

    def test_midrender_mutation_rejects_receipt_preserving_previous(self):
        first = self.prepare()
        saved = (self.root / "attachments.json").read_bytes()
        def mutate(*args):
            (self.root / "seo.json").write_text('{"youtube_title":"changed"}')
            return fake_renderer()
        with self.assertRaises(a.AttachmentError):
            self.prepare(renderer=mutate)
        self.assertEqual(saved, (self.root / "attachments.json").read_bytes())
        with self.assertRaises(a.AttachmentError):
            a.validate_preparation(self.root, first)

    def test_active_missing_expired_duplicate_and_malformed_json_refuse_before_renderer(self):
        for data in ('{"status":"running"}', '{"status":"queued"}', '{}',
                     '{"status":"completed","artifacts_expired":true}', '{"status":"completed","status":"completed"}',
                     '{"status":"completed","bad":NaN}', 'null'):
            (self.root / "status.json").write_text(data)
            with patch.object(a, "render_thumbnail") as render, self.assertRaises(ValueError):
                self.prepare()
            render.assert_not_called()
        (self.root / "status.json").unlink()
        with self.assertRaises(OSError):
            self.prepare()

    def test_root_lease_and_storage_deadline_and_unsafe_names(self):
        with job_lock(self.root), self.assertRaises(BlockingIOError):
            self.prepare()
        with patch.object(a.shutil, "disk_usage", return_value=type("Disk", (), {"free": 0})()), self.assertRaises(a.AttachmentError):
            self.prepare()
        with self.assertRaises(ValueError):
            self.prepare(timeout=0)
        for field, value in (("media_name", "../output.mp4"), ("props_name", "/etc/passwd")):
            with self.subTest(field=field), self.assertRaises(a.AttachmentError):
                self.prepare(**{field: value})

    def test_symlink_inputs_outputs_root_and_ancestors_refuse(self):
        for name in ("seo.json", "output.mp4", "subtitles.srt", "thumbnail_props.json"):
            path = self.root / name
            saved = path.read_bytes()
            target = Path(self.temp) / (name + ".copy")
            target.write_bytes(saved)
            path.unlink()
            path.symlink_to(target)
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.prepare()
            path.unlink()
            path.write_bytes(saved)
        alias = Path(self.temp) / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(a.AttachmentError):
            a.prepare_attachments(alias, image=IMAGE)
        report = self.prepare()
        path = self.root / report["thumbnail"]["path"]
        saved = path.read_bytes()
        target = Path(self.temp) / "copy.png"
        target.write_bytes(saved)
        path.unlink()
        path.symlink_to(target)
        with self.assertRaises(a.AttachmentError):
            a.validate_preparation(self.root, report)

    def test_srt_must_match_current_timeline_and_corrupt_media_refuses(self):
        path = self.root / "subtitles.srt"
        saved = path.read_bytes()
        path.write_bytes(saved.replace(b"lease", b"LEASE"))
        with self.assertRaises(a.AttachmentError):
            self.prepare()
        path.write_bytes(saved)
        (self.root / "output.mp4").write_bytes(b"not an MP4")
        with self.assertRaises(ValueError):
            self.prepare()

    def test_output_and_nested_source_symlinks_refuse_without_overwriting_targets(self):
        target = Path(self.temp) / "retained.json"
        target.write_text("retained review")
        (self.root / "attachments.json").symlink_to(target)
        with self.assertRaises(a.AttachmentError):
            self.prepare()
        self.assertEqual("retained review", target.read_text())
        (self.root / "attachments.json").unlink()
        (self.root / "attachments").symlink_to(Path(self.temp), target_is_directory=True)
        with self.assertRaises(a.AttachmentError):
            self.prepare()
        nested = Path(self.temp) / "source"
        nested.mkdir()
        (nested / "src").symlink_to(SOURCE / "src", target_is_directory=True)
        with self.assertRaises(a.AttachmentError):
            a.render_sources(nested, time.monotonic() + 5)

    def test_forged_local_pass_does_not_set_unrun_remote_or_eligibility(self):
        report = self.prepare()
        for mutate in (lambda r: r.update(upload_eligible=True), lambda r: r.update(status="pass"),
                       lambda r: r["checks"].update(oauth="pass"), lambda r: r["checks"].update(remote_captions="pass"),
                       lambda r: r.update(remote_id="invented"), lambda r: r["srt"].update(timing="word_aligned"),
                       lambda r: r["media_verification"].update(full_decode=False), lambda r: r["thumbnail"].update(width=64)):
            changed = deepcopy(report)
            mutate(changed)
            changed["report_digest"] = digest({k: v for k, v in changed.items() if k != "report_digest"})
            with self.assertRaises(a.AttachmentError):
                a.validate_preparation(self.root, changed)

    def test_invalidation_removes_only_latest_pointer_not_prior_attempts(self):
        report = self.prepare()
        for stage in STAGE_DOWNSTREAM_ARTIFACTS:
            self.assertIn("attachments.json", STAGE_DOWNSTREAM_ARTIFACTS[stage])
        invalidate_downstream_for_change(self.root, "renderer")
        self.assertFalse((self.root / "attachments.json").exists())
        self.assertTrue((self.root / report["thumbnail"]["path"]).exists())

    def test_local_subprocess_deadline_and_output_caps(self):
        with self.assertRaises(a.AttachmentError):
            a.run_local([sys.executable, "-c", "import time; time.sleep(30)"], .05)
        with self.assertRaises(a.AttachmentError):
            a.run_local([sys.executable, "-c", "import sys; sys.stderr.write('x'*100000)"], 5)

    def test_cli_refusal_is_credential_free_stdlib_and_no_upload(self):
        result = subprocess.run([sys.executable, "-S", str(ROOT / "scripts/prepare_video_attachments.py"), "--job-dir", str(self.root), "--image", "latest"],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertFalse(json.loads(result.stdout)["upload_eligible"])


if __name__ == "__main__":
    unittest.main()
