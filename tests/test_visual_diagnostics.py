"""Offline deterministic plans and real FFmpeg frame/sheet checks, no providers."""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.stages import qc
from video_factory.stages.timeline import build_timeline, validate_timeline, STAGE_DOWNSTREAM_ARTIFACTS, invalidate_downstream_for_change
from video_factory.providers.tts import build_prepared_tts
from video_factory.state import atomic_write_json, digest


def fixture(*, cold_open=False, stinger=0, duration=6):
    sections = [{"id": f"s{index}", "section_title": "Inspect exact source", "text": ("A bounded read retains the complete source before review. " * 6).strip(),
                 "duration_seconds": duration, "audio_path": "", "claim_ids": [], "visual_hint": "code",
                 "code": "\n".join("x" * (100 if line == 17 else 10) for line in range(24))} for index in range(2)]
    prepared = build_prepared_tts(sections)
    timeline = build_timeline(sections, prepared_tts=prepared, cold_open=cold_open, stinger_duration_seconds=stinger)
    for section, entry in zip(sections, timeline["sections"]):
        section["beats"] = deepcopy(entry["beat_anchors"])
    props = {"title": "Synthetic diagnostics", "sections": sections, "render_timing": {
        "version": timeline["timeline_version"], "fps": 30, "total_duration_frames": timeline["total_duration_frames"],
        **{key: timeline.get(key) for key in ("intro", "outro", "stinger")}, "sections": [
            {key: entry[key] for key in ("id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")}
            for entry in timeline["sections"]]}}
    return timeline, props


def runner(command, timeout):
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout)


class SamplingPlanTest(unittest.TestCase):
    def test_frame_selection_expression_is_balanced_and_preserves_every_index(self):
        for count in (1, 2, 40, 200, qc.MAX_SAMPLES):
            frames = list(range(0, count * 3, 3))
            expression = qc._frame_selection_expression(frames)
            self.assertEqual(frames, [int(x) for x in re.findall(r"eq\(n\\,(\d+)\)", expression)])
            depth = maximum = 0
            for char in expression:
                depth += (char == "(") - (char == ")")
                maximum = max(maximum, depth)
                self.assertGreaterEqual(depth, 0)
            self.assertEqual(0, depth)
            self.assertLessEqual(maximum, math.ceil(math.log2(count)) + 1)
        for frames in ([], [True], [-1], [qc.MAX_FRAMES], [0, 0], [2, 1], ["0"], list(range(qc.MAX_SAMPLES + 1))):
            with self.subTest(frames=frames[:3]), self.assertRaises(qc.VisualQCError):
                qc._frame_selection_expression(frames)

    def test_exclusive_boundaries_midpoints_deduplication_and_scene_edges(self):
        timeline, props = fixture(cold_open=True, stinger=.8, duration=12)
        plan = qc.plan_visual_samples(timeline, props)
        frames = [sample["frame"] for sample in plan["samples"]]
        self.assertEqual(sorted(set(frames)), frames)
        self.assertEqual(0, frames[0])
        self.assertEqual(timeline["total_duration_frames"] - 1, frames[-1])
        self.assertEqual("pass", plan["coverage_status"])
        for entry in [timeline["intro"], timeline["stinger"], *timeline["sections"], timeline["outro"]]:
            if entry["end_frame"] > entry["start_frame"]:
                for frame in (entry["start_frame"], entry["end_frame"] - 1):
                    self.assertIn(frame, frames)
        for entry in timeline["sections"]:
            for beat in entry["beat_anchors"]:
                for frame in (beat["start_frame"], beat["end_frame"] - 1,
                              beat["start_frame"] + (beat["end_frame"] - beat["start_frame"] - 1) // 2):
                    self.assertIn(frame, frames)
        self.assertNotIn(timeline["total_duration_frames"], frames)

    def test_one_frame_beat_and_explicit_worst_text_focus_after_line_twelve(self):
        timeline, props = fixture()
        entry = timeline["sections"][0]
        first = deepcopy(entry["beat_anchors"][0])
        first.update(end_frame=first["start_frame"] + 1, anchor_id="one", scene="code-line-focus",
                     focal_target={"source_field": "code", "start_line": 1, "end_line": 1})
        last = {**deepcopy(first), "start_frame": first["end_frame"], "end_frame": entry["end_frame"], "anchor_id": "last",
                "focal_target": {"source_field": "code", "start_line": 18, "end_line": 18}}
        entry["beat_anchors"] = [first, last]
        props["sections"][0]["beats"] = deepcopy(entry["beat_anchors"])
        validate_timeline(timeline)
        plan = qc.plan_visual_samples(timeline, props)
        one = next(sample for sample in plan["samples"] if sample["frame"] == first["start_frame"])
        self.assertIn("beat_midpoint", {reason["kind"] for reason in one["reasons"]})
        worst = [sample for sample in plan["samples"] if any(reason["kind"] == "worst_text_estimate" and reason["section_id"] == entry["id"] for reason in sample["reasons"])]
        self.assertEqual(1, len(worst))
        self.assertEqual(last["start_frame"] + (last["end_frame"] - last["start_frame"] - 1) // 2, worst[0]["frame"])
        self.assertEqual(100, next(hold for hold in plan["holds"] if hold["anchor_id"] == "last")["text_load"]["max_line_columns"])
        self.assertTrue(all(hold["text_load"]["basis"] == "static_source_estimate_not_pixel_measurement" for hold in plan["holds"]))

    def test_cap_is_deterministic_retains_endpoints_and_reports_unknown_coverage(self):
        timeline, props = fixture(duration=24)
        first = qc.plan_visual_samples(timeline, props, max_samples=4)
        self.assertEqual(first, qc.plan_visual_samples(deepcopy(timeline), deepcopy(props), max_samples=4))
        self.assertEqual("unknown", first["coverage_status"])
        self.assertEqual(4, first["sample_count"])
        self.assertGreater(len(first["omitted_frames"]), 0)
        self.assertEqual(first["candidate_count"], first["sample_count"] + len(first["omitted_frames"]))
        self.assertEqual(0, first["samples"][0]["frame"])
        self.assertEqual(timeline["total_duration_frames"] - 1, first["samples"][-1]["frame"])

    def test_timeline_props_beat_and_focus_tampering_refuse_planning(self):
        timeline, props = fixture()
        for mutate in (lambda t, p: p["render_timing"].update(total_duration_frames=1),
                       lambda t, p: p["sections"][0]["beats"][0].update(start_frame=0),
                       lambda t, p: p["sections"][0].update(id="other"),
                       lambda t, p: t.update(fps=25)):
            t, p = deepcopy(timeline), deepcopy(props)
            mutate(t, p)
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                qc.plan_visual_samples(t, p)
        with self.assertRaises(ValueError):
            qc.plan_visual_samples(timeline, props, max_samples=qc.MAX_SAMPLES + 1)

    def test_every_upstream_trigger_invalidates_only_report_not_prior_review_images(self):
        for trigger, names in STAGE_DOWNSTREAM_ARTIFACTS.items():
            self.assertIn("quality.json", names, trigger)
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as temp:
            root = Path(temp)
            (root / "quality.json").write_text("old report")
            (root / "quality").mkdir()
            image = root / "quality/prior-review.png"
            image.write_bytes(b"prior review fixture")
            invalidate_downstream_for_change(root, "renderer")
            self.assertFalse((root / "quality.json").exists())
            self.assertEqual(b"prior review fixture", image.read_bytes())

    def test_shifted_pts_and_frame_count_do_not_pass_metadata_only_probe(self):
        plan = {"fps": 30, "total_frames": 3}
        payload = {"streams": [{"width": 640, "height": 360, "avg_frame_rate": "30/1", "r_frame_rate": "30/1", "nb_frames": "3"}],
                   "frames": [{"best_effort_timestamp_time": str(index / 30)} for index in range(3)]}
        def probe(data):
            return lambda cmd, timeout: subprocess.CompletedProcess(cmd, 0, json.dumps(data), "")
        self.assertEqual(3, qc._probe_frames(Path("fixture.mp4"), plan, probe(payload), 1)["frames"])
        for change in (lambda p: p["frames"][1].update(best_effort_timestamp_time="0.1"),
                       lambda p: p["frames"].pop(), lambda p: p["streams"][0].update(avg_frame_rate="25/1")):
            bad = deepcopy(payload)
            change(bad)
            with self.assertRaises(ValueError):
                qc._probe_frames(Path("fixture.mp4"), plan, probe(bad), 1)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Local FFmpeg/ffprobe required")
class EncodedVisualDiagnosticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix="visual-qc-media-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.shared.cleanup)
        cls.timeline, cls.props = fixture(duration=1)
        cls.source = Path(cls.shared.name) / "source.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-frames:v", str(cls.timeline["total_duration_frames"]),
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "0", "-c:a", "aac", "-shortest", "-threads", "1", str(cls.source)], check=True, capture_output=True, timeout=30)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="visual-qc-test-", dir="/tmp/opencode"))
        self.root = Path(self.temp)
        self.video = self.root / "output.mp4"
        shutil.copyfile(self.source, self.video)
        atomic_write_json(self.root / "timeline.json", self.timeline)
        atomic_write_json(self.root / "props.json", self.props)

    def run_qc(self, **kwargs):
        return qc.write_quality_report(self.root, self.video, run_subprocess_fn=kwargs.pop("run_subprocess_fn", runner), **kwargs)

    def decode_rgb(self, path, vf=None):
        cmd = ["ffmpeg", "-v", "error", "-i", str(path)]
        if vf:
            cmd += ["-vf", vf]
        return subprocess.check_output([*cmd, "-vsync", "0", "-threads", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=20)

    def test_maximum_sample_selection_retains_exact_pts(self):
        frames = list(range(0, qc.MAX_SAMPLES * 2, 2))
        result = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-f", "lavfi",
            "-i", f"testsrc2=size=16x16:rate=30:duration={qc.MAX_SAMPLES * 2 / 30}",
            "-vf", "select=" + qc._frame_selection_expression(frames), "-vsync", "0",
            "-threads", "1", "-f", "framemd5", "-"], capture_output=True, text=True, timeout=20)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("#tb 0: 1/30", result.stdout)
        pts = [int(line.split(",")[2]) for line in result.stdout.splitlines() if line and not line.startswith("#")]
        self.assertEqual(frames, pts)

    def test_exact_encoded_frames_paginated_sheets_hashes_and_unqualified_statuses(self):
        report = self.run_qc()
        self.assertEqual("pass", report["diagnostic_status"], report["checks"])
        self.assertEqual("unknown", report["status"])
        self.assertFalse(report["upload_eligible"])
        self.assertTrue(report["advisory_only"])
        self.assertEqual({"pass", "not_run", "unknown"}, {check["status"] for check in report["checks"]})
        self.assertEqual({"ffmpeg", "ffprobe"}, set(report["tools"]))
        self.assertTrue(set(qc.TECHNICAL_CHECKS).issubset({check["code"] for check in report["checks"]}))
        self.assertEqual(digest(report["sampling_plan"]), report["sampling_plan_sha256"])
        self.assertEqual(report, json.loads((self.root / "quality.json").read_text()))
        samples = report["artifacts"]["samples"]
        self.assertGreater(len(report["artifacts"]["sheets"]), 1)
        for sample in (samples[0], samples[len(samples) // 2], samples[-1]):
            path = self.root / sample["path"]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), sample["sha256"])
            expected = self.decode_rgb(self.video, f"select=eq(n\\,{sample['frame']})")
            self.assertEqual(expected, self.decode_rgb(path))
            sheet = self.root / report["artifacts"]["sheets"][sample["page"] - 1]["path"]
            x = qc.GAP + (sample["column"] - 1) * (640 + qc.GAP)
            y = qc.GAP + (sample["row"] - 1) * (360 + qc.GAP)
            self.assertEqual(expected, self.decode_rgb(sheet, f"crop=640:360:{x}:{y}"))
        index = self.root / report["artifacts"]["index"]["path"]
        self.assertIn("not readability or production approval", index.read_text())
        self.assertNotIn("Inspect exact source", index.read_text())

    def test_incomplete_sampling_never_becomes_a_full_coverage_pass(self):
        report = self.run_qc(max_samples=4)
        self.assertEqual("unknown", report["status"])
        self.assertEqual("unknown", report["diagnostic_status"])
        self.assertEqual(4, len(report["artifacts"]["samples"]))
        self.assertGreater(len(report["sampling_plan"]["omitted_frames"]), 0)
        self.assertEqual(4, report["artifacts"]["sheets"][0]["sample_count"])
        # An incomplete last sheet is padded, not filled with duplicated samples.
        sheet = self.root / report["artifacts"]["sheets"][0]["path"]
        blank = self.decode_rgb(sheet, "crop=640:360:12:756")
        self.assertEqual(bytes((17, 24, 39)) * (640 * 360), blank)

    def test_corrupt_png_bitstream_refuses_even_with_intact_header(self):
        def corrupt(command, timeout):
            result = runner(command, timeout)
            if command[0] == "ffmpeg" and "sample-%04d.png" in command[-1] and "-frames:v" in command:
                path = Path(command[-1]).parent / "sample-0001.png"
                data = path.read_bytes()
                path.write_bytes(data[:len(data) // 2])
            return result
        report = self.run_qc(run_subprocess_fn=corrupt)
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertEqual({}, report["artifacts"])
        self.assertEqual([], list((self.root / "quality").iterdir()))
        self.assertTrue(any(c["code"] == "phone_frame_extraction" and c["status"] == "fail" for c in report["checks"]))

    def test_mutation_during_sampling_does_not_leave_stale_success_or_remove_prior_review(self):
        prior = self.root / "quality/prior-review"
        prior.mkdir(parents=True)
        (prior / "keep.png").write_bytes(b"existing review fixture")
        atomic_write_json(self.root / "quality.json", {"status": "pass"})
        def mutate(command, timeout):
            result = runner(command, timeout)
            if command[0] == "ffmpeg" and "-frames:v" in command and "sample-%04d.png" in command[-1]:
                (self.root / "props.json").write_text('{"changed":true}')
            return result
        report = self.run_qc(run_subprocess_fn=mutate)
        self.assertEqual("fail", report["status"])
        self.assertEqual({}, report["artifacts"])
        self.assertEqual(b"existing review fixture", (prior / "keep.png").read_bytes())
        self.assertTrue(any(c["evidence"].get("reason") == "diagnostic_inputs_changed" for c in report["checks"]))
        self.assertEqual(report, json.loads((self.root / "quality.json").read_text()))

    def test_missing_tools_unverified_media_and_symlinks_never_pass(self):
        with patch.object(qc, "_run", side_effect=FileNotFoundError):
            report = self.run_qc()
        self.assertEqual("fail", report["diagnostic_status"])
        report = self.run_qc(media_verification={"status": "stubbed_fixture"})
        self.assertEqual("not_run", report["diagnostic_status"])
        target = self.root / "real.mp4"
        self.video.rename(target)
        self.video.symlink_to(target)
        report = self.run_qc()
        self.assertEqual("fail", report["status"])
        self.assertEqual({}, report["artifacts"])

    def test_actual_wrong_fps_and_short_media_refuse_before_sampling(self):
        for rate, frames in ((25, self.timeline["total_duration_frames"]), (30, 30)):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=size=64x36:rate={rate}",
                "-frames:v", str(frames), "-c:v", "libx264", "-threads", "1", str(self.video)], check=True, capture_output=True, timeout=20)
            report = self.run_qc()
            self.assertEqual("fail", report["diagnostic_status"])
            self.assertEqual({}, report["artifacts"])
            self.assertTrue(any(c["code"] == "encoded_frame_timing" and c["status"] == "fail" for c in report["checks"]))

    def test_missing_sample_or_output_budget_failure_discards_only_this_attempt(self):
        def remove_sample(command, timeout):
            result = runner(command, timeout)
            if command[0] == "ffmpeg" and "sample-%04d.png" in command[-1] and "-frames:v" in command:
                (Path(command[-1]).parent / "sample-0001.png").unlink()
            return result
        report = self.run_qc(run_subprocess_fn=remove_sample)
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertTrue(any(c["evidence"].get("reason") == "missing_sampled_frames" for c in report["checks"]))
        with patch.object(qc, "MAX_OUTPUT_BYTES", 1):
            report = self.run_qc()
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertTrue(any(c["evidence"].get("reason") == "diagnostic_output_size_limit" for c in report["checks"]))
        self.assertEqual([], list((self.root / "quality").iterdir()))

    def test_json_growth_after_initial_hash_is_still_bounded_before_parsing(self):
        original = qc._artifact
        changed = False
        def mutate(path):
            nonlocal changed
            result = original(path)
            if path.name == "props.json" and not changed:
                changed = True
                path.write_bytes(b" " * (qc.MAX_JSON_BYTES + 1))
            return result
        with patch.object(qc, "_artifact", side_effect=mutate), patch.object(qc, "_run") as media:
            report = self.run_qc()
        self.assertEqual("fail", report["status"])
        self.assertTrue(any(c["evidence"].get("reason") == "diagnostic_json_size_limit" for c in report["checks"]))
        media.assert_not_called()

    def test_deeply_nested_or_non_utf8_json_writes_failed_quality_report(self):
        deep_utf16 = ('{"a":"\\"","b":' + "[" * 200 + "1" + "]" * 200 + "}").encode("utf-16-le")
        for label, payload, expected_reason in (
            ("above_depth_cap", b"[" * (qc.MAX_JSON_DEPTH + 5) + b"1" + b"]" * (qc.MAX_JSON_DEPTH + 5), "diagnostic_json_depth_limit"),
            ("above_recursion_limit", b"[" * 2000 + b"1" + b"]" * 2000, "diagnostic_json_depth_limit"),
            ("utf16_le", deep_utf16, "diagnostic_failed_or_inputs_invalid"),
        ):
            with self.subTest(case=label):
                (self.root / "props.json").write_bytes(payload)
                with patch.object(qc, "_run") as media:
                    report = self.run_qc()
                media.assert_not_called()
                self.assertEqual("fail", report["diagnostic_status"])
                self.assertEqual("fail", report["status"])
                self.assertFalse(report["upload_eligible"])
                self.assertEqual({}, report["artifacts"])
                self.assertTrue(any(c["evidence"].get("reason") == expected_reason for c in report["checks"]))
                self.assertEqual(report, json.loads((self.root / "quality.json").read_text()))
        atomic_write_json(self.root / "props.json", self.props)
        with patch.object(qc, "plan_visual_samples", side_effect=RecursionError("simulated recursion")), patch.object(qc, "_run") as media:
            escaped = self.run_qc()
        media.assert_not_called()
        self.assertEqual("fail", escaped["diagnostic_status"])
        self.assertEqual("fail", escaped["status"])
        self.assertFalse(escaped["upload_eligible"])
        self.assertTrue(any(c["evidence"].get("reason") == "diagnostic_failed_or_inputs_invalid" for c in escaped["checks"]))
        self.assertEqual(escaped, json.loads((self.root / "quality.json").read_text()))


class PipelineVisualDiagnosticsTest(unittest.TestCase):
    def test_stubbed_media_persists_unknown_quality_without_any_false_grader_pass(self):
        import test_claim_references as fixtures
        case = fixtures.ServerClaimFlowTest()
        case.setUp()
        server = case.server
        script = {"title": "Synthetic", "claim_schema_version": 1, "claim_catalog": fixtures.CATALOG, "sections": fixtures.sections()}
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as temp, patch.object(server, "audio_duration_seconds", return_value=6), patch.object(server, "synthesize_speech") as tts:
            job = case.job(Path(temp), script)
            (job / "audio").mkdir()
            (job / "audio/section_0.mp3").write_bytes(b"fixture-only cached speech")
            def render(cmd, stage, **kwargs):
                (job / "output.mp4").write_bytes(b"fixture-only render")
            with patch.object(server, "run_command", side_effect=render):
                server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            report = json.loads((job / "quality.json").read_text())
            self.assertEqual("completed", status["status"], status)
            self.assertEqual("unknown", status["quality_status"])
            self.assertEqual("not_run", status["quality_diagnostic_status"])
            self.assertFalse(status["upload_eligible"])
            self.assertFalse(report["upload_eligible"])
            self.assertEqual("not_run", next(c["status"] for c in report["checks"] if c["code"] == "local_ocr"))
            self.assertFalse((job / "media_qc.json").exists())
            tts.assert_not_called()


class FontReadinessTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node") and (ROOT / "video-factory/remotion/node_modules/typescript").is_dir(), "Node/TS required")
    def test_local_fonts_register_after_bootstrap_and_leave_no_orphan_timers(self):
        result = subprocess.run(["node", str(ROOT / "tests/remotion_font_readiness.cjs")], cwd=ROOT / "video-factory/remotion",
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("clear every timer", result.stdout)


if __name__ == "__main__":
    unittest.main()
