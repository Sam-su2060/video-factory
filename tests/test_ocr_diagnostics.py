"""Synthetic PNG/official-schema TSV stubs only, not calibrated Tesseract output.

No engine/data installs, provider calls or skipped real-engine tests. Explicit
missing-engine checks leave real OCR not_run; synthetic subprocesses test limits.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory import state
from video_factory.stages import mix, ocr, qc
from video_factory.stages.timeline import STAGE_DOWNSTREAM_ARTIFACTS, invalidate_downstream_for_change
from video_factory.state import atomic_write_json, digest
from test_visual_diagnostics import fixture, runner


def synthetic_png(kind):
    """Original clear/tiny pixel lettering and blank, no external fonts/libraries."""
    pixels = bytearray(b"\xff" * (640 * 360 * 3))
    # Repeated block E glyphs at 4px and 1px scale. Not OCR calibration samples.
    scale = 4 if kind == "clear" else 1
    if kind != "blank":
        for origin in range(20, 100, 20):
            for y in range(7):
                for x in range(5):
                    if x == 0 or y in {0, 3, 6}:
                        for dy in range(scale):
                            for dx in range(scale):
                                pos = ((30 + y * scale + dy) * 640 + origin + x * scale + dx) * 3
                                pixels[pos:pos + 3] = b"\x00\x00\x00"
    raw = b"".join(b"\0" + pixels[row * 1920:(row + 1) * 1920] for row in range(360))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 640, 360, 8, 2, 0, 0, 0)) +
            chunk(b"pHYs", struct.pack(">IIB", 1, 1, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def synthetic_tsv(kind="clear", *, text="SYNTHETIC_ONLY", confidence="96.5", height=28):
    rows = ["\t".join(ocr.HEADER), "1\t1\t0\t0\t0\t0\t0\t0\t640\t360\t-1\t"]
    if kind != "blank":
        height = 7 if kind == "tiny" else height
        confidence = "22.25" if kind == "tiny" else confidence
        rows += [f"{level}\t1\t" + "\t".join(str(int(index < level - 1)) for index in range(4)) +
                 f"\t20\t30\t80\t{height}\t-1\t" for level in range(2, 5)]
        rows += [f"5\t1\t1\t1\t1\t1\t20\t30\t80\t{height}\t{confidence}\t{text}"]
    return "\n".join(rows) + "\n"


class TSVContractTest(unittest.TestCase):
    def test_clear_tiny_blank_statistics_do_not_claim_readability(self):
        clear = ocr.parse_tsv(synthetic_tsv())
        self.assertEqual(1, clear["word_count"])
        self.assertEqual(96.5, clear["mean_confidence"])
        self.assertEqual([], clear["concerns"])
        tiny = ocr.parse_tsv(synthetic_tsv("tiny"))
        self.assertEqual(["small_word_boxes", "low_engine_confidence"], tiny["concerns"])
        blank = ocr.parse_tsv(synthetic_tsv("blank"))
        self.assertEqual(0, blank["word_count"])
        self.assertIsNone(blank["mean_confidence"])
        self.assertEqual(["no_words_detected_not_proof_of_blankness"], blank["concerns"])
        self.assertNotIn("SYNTHETIC_ONLY", json.dumps(clear))

    def test_strict_schema_confidence_geometry_and_hierarchy_refusals(self):
        good = synthetic_tsv()
        changes = [good.replace("level\tpage_num", "page_num\tlevel"), good.replace("\t96.5\t", "\tnan\t"),
                   good.replace("\t96.5\t", "\tinf\t"), good.replace("\t96.5\t", "\t101\t"),
                   good.replace("\t96.5\t", "\t-1\t"), good.replace("\t-1\t", "\t0\t", 1),
                   good.replace("\t20\t30\t80\t28\t96.5", "\t630\t30\t80\t28\t96.5"),
                   good.replace("\t80\t28\t96.5", "\t0\t28\t96.5"),
                   good.replace("5\t1\t1\t1\t1\t1", "5\t1\t1\t1\t2\t1"),
                   good.replace("5\t1\t1\t1\t1\t1", "5\t2\t1\t1\t1\t1"),
                   good.replace("SYNTHETIC_ONLY", "x" * 257), good.replace("SYNTHETIC_ONLY", "x\textra"),
                   good.replace("SYNTHETIC_ONLY", ""), good + good.splitlines()[-1] + "\n",
                   good.replace("\t20\t30", "\t-1\t30"), "\t".join(ocr.HEADER) + "\n"]
        for bad in changes:
            with self.subTest(bad=changes.index(bad)), self.assertRaises(ocr.OCRDiagnosticError):
                ocr.parse_tsv(bad)
        with patch.object(ocr, "MAX_ROWS", 2), self.assertRaises(ocr.OCRDiagnosticError):
            ocr.parse_tsv(good)
        with self.assertRaises(ocr.OCRDiagnosticError):
            ocr.parse_tsv("x" * (ocr.MAX_TSV_BYTES + 1))

    def test_boundary_confidences_and_nonword_minus_one_are_valid(self):
        for confidence in ("0", "100", "49.123456"):
            self.assertEqual(float(confidence), ocr.parse_tsv(synthetic_tsv(confidence=confidence))["mean_confidence"])

    def test_recognized_word_substitution_does_not_change_statistics_or_hashes(self):
        first = ocr.parse_tsv(synthetic_tsv(text="FIRST_SYNTHETIC_WORD"))
        second = ocr.parse_tsv(synthetic_tsv(text="DIFFERENT_SYNTHETIC_WORD"))
        self.assertEqual(first, second)
        self.assertFalse(any("sha256" in key or "text" in key for key in first))


class OCRReportTest(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="synthetic-ocr-", dir="/tmp/opencode"))
        self.root = Path(self.temp)
        timeline, props = fixture(duration=1)
        atomic_write_json(self.root / "timeline.json", timeline)
        atomic_write_json(self.root / "props.json", props)
        (self.root / "output.mp4").write_bytes(b"synthetic report binding only, not encoded video")
        self.directory = self.root / "quality/visual-synthetic-complete"
        self.directory.mkdir(parents=True)
        self.plan = qc.plan_visual_samples(timeline, props)
        samples = []
        for index, sample in enumerate(self.plan["samples"]):
            path = self.directory / f"sample-{index + 1:04d}.png"
            path.write_bytes(synthetic_png(("clear", "tiny", "blank")[index % 3]))
            samples.append({**sample, **ocr._artifact(path), "width": 640, "height": 360, "path": str(path.relative_to(self.root))})
        bindings = {name: ocr._artifact(self.root / name) for name in ("timeline.json", "props.json", "output.mp4")}
        self.quality = {"checker_version": qc.VERSION, "advisory_only": True, "upload_eligible": False,
                        "bindings": bindings, "binding_digest": digest(bindings), "sampling_plan": self.plan,
                        "sampling_plan_sha256": digest(self.plan), "checks": [{"code": code, "status": "pass"} for code in qc.TECHNICAL_CHECKS],
                        "artifacts": {"samples": samples}}
        # Existing Python executable stands in ONLY for binary hashing/discovery.
        # It is never invoked as Tesseract; stub() supplies labelled synthetic TSV.
        self.engine = self.enterContext(patch.object(ocr.shutil, "which", return_value=sys.executable))
        self.commands = []

    def stub(self, command, timeout):
        self.commands.append((command, timeout))
        if command[-1] == "--version":
            return "tesseract 0.0 SYNTHETIC_STUB_NOT_CALIBRATED\n"
        if command[-1] == "--list-langs":
            return "List of synthetic languages (1):\neng\n"
        self.assertEqual(["stdout", "-l", "eng", "--psm", "6", "tsv"], command[2:])
        index = int(Path(command[1]).stem.split("-")[-1]) - 1
        return synthetic_tsv(("clear", "tiny", "blank")[index % 3])

    def run_ocr(self, **kwargs):
        return ocr.write_ocr_diagnostics(self.root, self.quality, enabled=True, run_fn=kwargs.get("run_fn", self.stub))

    def attach_mix(self):
        (self.root / "output_youtube.mp4").write_bytes(b"synthetic derivative binding only")
        report = mix.write_mix_diagnostics(self.root, [self.root / name for name in ("output.mp4", "output_youtube.mp4")],
            run_subprocess_fn=lambda *_: self.fail("Synthetic unverified media must not invoke tools"),
            source_verification={"status": "stubbed_fixture"})
        self.quality = mix.attach_mix_summary(self.root, self.quality, report)
        self.assertIn("mix_diagnostics.json", self.quality["bindings"])
        return report

    def rebind_mix(self, report):
        atomic_write_json(self.root / "mix_diagnostics.json", report)
        self.quality["bindings"]["mix_diagnostics.json"] = ocr._artifact(self.root / "mix_diagnostics.json")
        self.quality["binding_digest"] = digest(self.quality["bindings"])

    def assert_unqualified(self, report):
        self.assertIn(report["status"], {"unknown", "fail"})
        self.assertFalse(report["upload_eligible"])
        self.assertEqual("unknown", report["phone_legibility"])
        for key in ("calibration", "operator_review", "rights_review", "production_qualification"):
            self.assertEqual("not_run", report[key])
        self.assertFalse((self.root / "media_qc.json").exists())

    def test_missing_engine_explicit_not_run_and_disabled_never_probes(self):
        disabled = ocr.write_ocr_diagnostics(self.root, self.quality, run_fn=self.stub)
        self.assertEqual("not_run", disabled["diagnostic_status"])
        self.assertEqual("local_ocr_disabled", disabled["reason"])
        self.engine.assert_not_called()
        with patch.object(ocr.shutil, "which", return_value=None):
            absent = self.run_ocr()
        self.assertEqual("not_run", absent["diagnostic_status"])
        self.assertEqual("local_ocr_engine_missing", absent["reason"])
        self.assertEqual([], self.commands)
        self.assert_unqualified(absent)

    def test_missing_language_explicit_not_run_no_recognition(self):
        def missing(command, timeout):
            return "List of synthetic languages (1):\nosd\n" if command[-1] == "--list-langs" else self.stub(command, timeout)
        report = self.run_ocr(run_fn=missing)
        self.assertEqual("not_run", report["diagnostic_status"])
        self.assertEqual("local_ocr_language_missing", report["reason"])
        self.assertEqual([], report["samples"])
        self.assert_unqualified(report)

    def test_synthetic_success_retains_only_hashes_stats_private_report(self):
        report = self.run_ocr()
        self.assertEqual("pass", report["diagnostic_status"], report)
        self.assertEqual(len(self.plan["samples"]), len(report["samples"]))
        self.assertTrue(all(timeout <= ocr.SAMPLE_SECONDS for _, timeout in self.commands))
        self.assertTrue(report["coverage"]["complete_sample_plan"])
        self.assertFalse(report["coverage"]["all_video_frames_verified"])
        self.assertNotIn("SYNTHETIC_ONLY", json.dumps(report))
        self.assertNotIn("SYNTHETIC_STUB", json.dumps(report))
        self.assertEqual({"binary", "version"}, set(report["engine"]))
        self.assertEqual("0.0", report["engine"]["version"])
        for sample in report["samples"]:
            self.assertEqual({"frame", "sample_sha256", "statistics"}, set(sample))
            self.assertFalse(any("sha256" in key or "text" in key for key in sample["statistics"]))
        self.assertEqual(report, json.loads((self.root / "ocr_diagnostics.json").read_text()))
        self.assertEqual(0o600, (self.root / "ocr_diagnostics.json").stat().st_mode & 0o777)
        self.assert_unqualified(report)

    def test_current_mix_augmented_visual_bindings_execute_without_qualification(self):
        base = self.run_ocr()
        self.attach_mix()
        report = self.run_ocr()
        self.assertEqual("pass", base["diagnostic_status"])
        self.assertEqual("pass", report["diagnostic_status"], report["reason"])
        self.assertNotEqual(base["input_sha256"], report["input_sha256"])
        self.assertEqual(base["samples"], report["samples"])
        self.assertNotIn("SYNTHETIC_ONLY", json.dumps(report))
        self.assert_unqualified(report)

    def test_stale_mix_report_or_derivative_refuses_before_engine(self):
        self.attach_mix()
        for name in ("mix_diagnostics.json", "output_youtube.mp4"):
            with self.subTest(name=name):
                path = self.root / name
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                report = self.run_ocr()
                path.write_bytes(original)
                self.assertEqual("fail", report["diagnostic_status"])
                self.assertEqual("stale_ocr_source", report["reason"])
                self.assertEqual([], report["samples"])
                self.assert_unqualified(report)
        self.assertEqual([], self.commands)

    def test_rebound_invalid_mix_contract_or_manifest_refuses_before_engine(self):
        baseline = self.attach_mix()
        mutations = [lambda r: r.update(schema_version=2),
                     lambda r: r.update(schema_version=True),
                     lambda r: r.update(checker_version="unknown"),
                     lambda r: r["policy"].update(scope="unknown"),
                     lambda r: r.update(advisory_only=False),
                     lambda r: r.update(upload_eligible=True),
                     lambda r: r.update(diagnostic_status="approved"),
                     lambda r: r.update(binding_digest="0" * 64),
                     lambda r: r.update(bindings={}),
                     lambda r: r["bindings"].pop("output.mp4"),
                     lambda r: r["bindings"].update({"props.json": self.quality["bindings"]["props.json"]}),
                     lambda r: r["bindings"].update({f"extra_{i}.mp4": r["bindings"]["output.mp4"] for i in range(4)})]
        for index, mutate in enumerate(mutations):
            with self.subTest(mutation=index):
                report = deepcopy(baseline)
                mutate(report)
                report["report_digest"] = digest({key: value for key, value in report.items() if key != "report_digest"})
                self.rebind_mix(report)
                result = self.run_ocr()
                self.assertEqual("fail", result["diagnostic_status"])
                self.assertEqual("invalid_ocr_mix_report", result["reason"])
                self.assert_unqualified(result)
        report = deepcopy(baseline)
        report["tools"]["ffmpeg"] = "tampered report without updated digest"
        self.rebind_mix(report)
        self.assertEqual("invalid_ocr_mix_report", self.run_ocr()["reason"])
        self.assertEqual([], self.commands)

    def test_unknown_binding_refuses_even_with_current_hash_and_digest(self):
        for augmented in (False, True):
            if augmented:
                self.attach_mix()
            self.quality["bindings"]["unknown.json"] = self.quality["bindings"]["props.json"]
            self.quality["binding_digest"] = digest(self.quality["bindings"])
            report = self.run_ocr()
            self.assertEqual("invalid_ocr_source_bindings", report["reason"])
            self.assertEqual("fail", report["diagnostic_status"])
            self.assert_unqualified(report)
        self.assertEqual([], self.commands)

    def test_mix_report_size_cap_refuses_even_with_rebound_hash(self):
        self.attach_mix()
        path = self.root / "mix_diagnostics.json"
        path.write_bytes(b" " * (mix.MAX_LOG_BYTES + 1))
        self.quality["bindings"]["mix_diagnostics.json"] = ocr._artifact(path)
        self.quality["binding_digest"] = digest(self.quality["bindings"])
        report = self.run_ocr()
        self.assertEqual("ocr_input_limit_or_not_regular", report["reason"])
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertEqual([], self.commands)

    def test_deeply_nested_or_non_utf8_rebound_inputs_fail_safely_before_engine(self):
        self.attach_mix()
        mix_path = self.root / "mix_diagnostics.json"
        deep_payload = '{"a":"\\"","b":' + "[" * 200 + "1" + "]" * 200 + "}"
        for label, target, payload, expected_reason in (
            ("above_depth_cap", mix_path, b"[" * (ocr.MAX_JSON_DEPTH + 5) + b"1" + b"]" * (ocr.MAX_JSON_DEPTH + 5), "ocr_json_depth_limit"),
            ("above_recursion_limit", mix_path, b'{"schema_version":1,"deep":' + b"[" * 2000 + b"1" + b"]" * 2000 + b"}", "ocr_json_depth_limit"),
            ("utf8_bom_mix", mix_path, "\ufeff{}".encode("utf-8"), "ocr_failed_or_inputs_invalid"),
            ("utf16_mix", mix_path, deep_payload.encode("utf-16"), "ocr_failed_or_inputs_invalid"),
            ("utf16le_mix", mix_path, deep_payload.encode("utf-16-le"), "ocr_failed_or_inputs_invalid"),
            ("utf32le_mix", mix_path, deep_payload.encode("utf-32-le"), "ocr_failed_or_inputs_invalid"),
        ):
            with self.subTest(case=label):
                target.write_bytes(payload)
                self.quality["bindings"][target.name] = ocr._artifact(target)
                self.quality["binding_digest"] = digest(self.quality["bindings"])
                report = self.run_ocr()
                self.assertEqual("fail", report["diagnostic_status"])
                self.assertEqual("fail", report["status"])
                self.assertEqual(expected_reason, report["reason"])
                self.assertEqual([], report["samples"])
                self.assertEqual(report, json.loads((self.root / "ocr_diagnostics.json").read_text()))
                self.assert_unqualified(report)
        props_path = self.root / "props.json"
        original_props = props_path.read_bytes()
        props_path.write_bytes(deep_payload.encode("utf-16-le"))
        self.quality["bindings"]["props.json"] = ocr._artifact(props_path)
        self.quality["binding_digest"] = digest(self.quality["bindings"])
        props_report = self.run_ocr()
        props_path.write_bytes(original_props)
        self.assertEqual("fail", props_report["diagnostic_status"])
        self.assertEqual("fail", props_report["status"])
        self.assertEqual("ocr_failed_or_inputs_invalid", props_report["reason"])
        self.assertEqual([], self.commands)
        self.quality["bindings"]["props.json"] = ocr._artifact(props_path)
        baseline = self.attach_mix()
        baseline["tools"]["quoted_brackets"] = "[" * 200 + '\\"' + "]" * 200
        baseline["report_digest"] = digest({key: value for key, value in baseline.items() if key != "report_digest"})
        self.rebind_mix(baseline)
        self.assertEqual("pass", self.run_ocr()["diagnostic_status"])
        self.commands.clear()
        with patch.object(state.json, "loads", side_effect=RecursionError("simulated recursion")):
            escaped = self.run_ocr()
        self.assertEqual("fail", escaped["diagnostic_status"])
        self.assertEqual("fail", escaped["status"])
        self.assertEqual("ocr_failed_or_inputs_invalid", escaped["reason"])
        self.assertEqual([], escaped["samples"])
        self.assertEqual([], self.commands)
        self.assertEqual(escaped, json.loads((self.root / "ocr_diagnostics.json").read_text()))
        self.assert_unqualified(escaped)

    def test_mix_mutation_during_recognition_clears_statistics(self):
        self.attach_mix()
        def mutate(cmd, timeout):
            raw = self.stub(cmd, timeout)
            if cmd[-1] == "tsv":
                with (self.root / "mix_diagnostics.json").open("ab") as stream:
                    stream.write(b" ")
            return raw
        report = self.run_ocr(run_fn=mutate)
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertEqual("stale_ocr_source", report["reason"])
        self.assertEqual([], report["samples"])
        self.assert_unqualified(report)

    def test_disabled_mix_augmented_report_never_validates_or_probes(self):
        self.attach_mix()
        (self.root / "mix_diagnostics.json").write_bytes(b"invalid synthetic report")
        with patch.object(ocr, "_inputs") as inputs:
            report = ocr.write_ocr_diagnostics(self.root, self.quality, run_fn=self.stub)
        inputs.assert_not_called()
        self.engine.assert_not_called()
        self.assertEqual("not_run", report["diagnostic_status"])
        self.assertEqual("local_ocr_disabled", report["reason"])
        self.assertEqual([], self.commands)
        self.assert_unqualified(report)

    def test_reports_are_identical_for_different_recognized_words_and_raw_tsv(self):
        first = self.run_ocr()
        def different_words(cmd, timeout):
            return self.stub(cmd, timeout).replace("SYNTHETIC_ONLY", "OTHER_SYNTHETIC_CONTENT")
        second = self.run_ocr(run_fn=different_words)
        self.assertEqual(first, second)
        for key in ("recognized_text_sha256", "tsv_sha256", "version_sha256", "languages_sha256"):
            self.assertNotIn(key, json.dumps(second))
        self.assert_unqualified(second)

    def test_engine_version_is_bounded_numeric_not_build_text(self):
        def build_version(cmd, timeout):
            return "tesseract 5.3.0-SYNTHETIC_BUILD_<script>\n" if cmd[-1] == "--version" else self.stub(cmd, timeout)
        report = self.run_ocr(run_fn=build_version)
        self.assertEqual("pass", report["diagnostic_status"])
        self.assertEqual("5.3.0", report["engine"]["version"])
        self.assertNotIn("SYNTHETIC_BUILD", json.dumps(report))
        self.assert_unqualified(report)

    def test_sample_cap_and_visual_omissions_are_unknown_not_pass(self):
        with patch.object(ocr, "MAX_SAMPLES", 2):
            report = self.run_ocr()
        self.assertEqual("unknown", report["diagnostic_status"])
        self.assertEqual(2, report["coverage"]["executed"])
        self.assertEqual("partial_sample_coverage", report["reason"])
        # An actual capped visual plan, not a changed self-declared coverage flag.
        timeline = json.loads((self.root / "timeline.json").read_text())
        props = json.loads((self.root / "props.json").read_text())
        plan = qc.plan_visual_samples(timeline, props, max_samples=2)
        selected = {s["frame"] for s in plan["samples"]}
        self.quality["artifacts"]["samples"] = [s for s in self.quality["artifacts"]["samples"] if s["frame"] in selected]
        self.quality.update(sampling_plan=plan, sampling_plan_sha256=digest(plan))
        self.assertEqual("unknown", self.run_ocr()["diagnostic_status"])

    def test_stale_sources_samples_plan_and_unsafe_paths_fail_before_engine(self):
        baseline = deepcopy(self.quality)
        mutations = [lambda q: q["bindings"]["props.json"].update(sha256="0" * 64),
                     lambda q: q["artifacts"]["samples"][0].update(sha256="0" * 64),
                     lambda q: q["artifacts"]["samples"][0].update(size_bytes=ocr.PNG_BYTES + 1),
                     lambda q: q["artifacts"]["samples"][0].update(path="../outside.png"),
                     lambda q: q["artifacts"]["samples"][0].update(path=str(self.root / "outside.png")),
                     lambda q: q["artifacts"]["samples"][0].update(frame=999),
                     lambda q: q["artifacts"]["samples"].pop(),
                     lambda q: q["sampling_plan"].update(coverage_status="unknown"),
                     lambda q: q["checks"][0].update(status="fail")]
        for mutate in mutations:
            self.quality = deepcopy(baseline)
            mutate(self.quality)
            self.assertEqual("fail", self.run_ocr()["diagnostic_status"])
        self.assertEqual([], self.commands)

    def test_symlink_ancestor_and_corrupt_png_refuse_even_with_rebound_hash(self):
        sample = self.quality["artifacts"]["samples"][0]
        path = self.root / sample["path"]
        path.write_bytes(path.read_bytes()[:-13])
        sample.update(ocr._artifact(path))
        self.assertEqual("fail", self.run_ocr()["diagnostic_status"])
        path.write_bytes(synthetic_png("clear"))
        sample.update(ocr._artifact(path))
        moved = self.root / "moved"
        self.directory.rename(moved)
        self.directory.symlink_to(moved, target_is_directory=True)
        self.assertEqual("fail", self.run_ocr()["diagnostic_status"])
        self.assertEqual([], self.commands)

    def test_process_timeout_output_schema_failure_and_changed_inputs_clear_results(self):
        for failure in (subprocess.TimeoutExpired("synthetic", 1), ocr.OCRDiagnosticError("synthetic_error")):
            with self.subTest(failure=type(failure).__name__):
                report = self.run_ocr(run_fn=lambda *_: (_ for _ in ()).throw(failure))
                self.assertEqual("fail", report["diagnostic_status"])
                self.assertEqual([], report["samples"])
        for output in ("x" * (ocr.MAX_TSV_BYTES + 1), "malformed synthetic TSV"):
            report = self.run_ocr(run_fn=lambda cmd, timeout: output if cmd[-1] == "tsv" else self.stub(cmd, timeout))
            self.assertEqual("fail", report["diagnostic_status"])
        def mutate(cmd, timeout):
            raw = self.stub(cmd, timeout)
            if cmd[-1] == "tsv":
                (self.root / "output.mp4").write_bytes(b"changed synthetic source")
            return raw
        report = self.run_ocr(run_fn=mutate)
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertEqual([], report["samples"])
        self.assert_unqualified(report)

    def test_total_deadline_is_not_reset_for_each_sample(self):
        clock = [0]
        def slow(cmd, timeout):
            clock[0] += 5
            return self.stub(cmd, timeout)
        with patch.object(ocr.time, "monotonic", side_effect=lambda: clock[0]), patch.object(ocr, "DEADLINE_SECONDS", 7):
            report = self.run_ocr(run_fn=slow)
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertEqual(2, len(self.commands))
        self.assertEqual(2, self.commands[-1][1])

    def test_slow_local_reads_abort_pre_and_post_validation_and_clear_statistics(self):
        self.attach_mix()
        original_read = os.read
        targets = (self.root / "output.mp4", self.root / "props.json", self.directory / "sample-0001.png",
                   self.root / "mix_diagnostics.json", self.root / "output_youtube.mp4")
        for post_validation in (False, True):
            for target in targets:
                with self.subTest(post_validation=post_validation, target=target.name):
                    self.commands.clear()
                    clock, recognition_started, read_sizes = [0], [False], []
                    identity = target.stat()
                    def slow_read(fd, size):
                        data = original_read(fd, size)
                        current = os.fstat(fd)
                        if ((current.st_dev, current.st_ino) == (identity.st_dev, identity.st_ino) and
                                (not post_validation or recognition_started[0])):
                            read_sizes.append(size)
                            clock[0] += ocr.DEADLINE_SECONDS + 1
                        return data
                    def stub(cmd, timeout):
                        raw = self.stub(cmd, timeout)
                        if cmd[-1] == "tsv":
                            recognition_started[0] = True
                        return raw
                    with patch.object(ocr.time, "monotonic", side_effect=lambda: clock[0]), patch.object(ocr.os, "read", side_effect=slow_read):
                        report = self.run_ocr(run_fn=stub)
                    self.assertEqual("fail", report["diagnostic_status"])
                    self.assertEqual("ocr_deadline_exceeded", report["reason"])
                    self.assertEqual([], report["samples"])
                    self.assertNotIn("coverage", report)
                    self.assertTrue(read_sizes)
                    self.assertLessEqual(max(read_sizes), ocr.IO_CHUNK_BYTES)
                    self.assertEqual(post_validation, bool(self.commands))
                    self.assert_unqualified(report)

    def test_slow_png_decode_or_plan_reconstruction_fails_before_engine(self):
        original_decoder, original_plan = ocr.zlib.decompressobj, qc.plan_visual_samples
        for stage in ("png_decode", "plan"):
            with self.subTest(stage=stage):
                clock = [0]
                class SlowDecoder:
                    def __init__(self):
                        self.decoder = original_decoder()
                    def decompress(self, *args):
                        result = self.decoder.decompress(*args)
                        clock[0] += ocr.DEADLINE_SECONDS + 1
                        return result
                    def __getattr__(self, name):
                        return getattr(self.decoder, name)
                def slow_plan(*args, **kwargs):
                    result = original_plan(*args, **kwargs)
                    clock[0] += ocr.DEADLINE_SECONDS + 1
                    return result
                delayed = patch.object(ocr.zlib, "decompressobj", side_effect=SlowDecoder) if stage == "png_decode" else patch.object(qc, "plan_visual_samples", side_effect=slow_plan)
                with patch.object(ocr.time, "monotonic", side_effect=lambda: clock[0]), delayed:
                    report = self.run_ocr()
                self.assertEqual("fail", report["diagnostic_status"])
                self.assertEqual("ocr_deadline_exceeded", report["reason"])
                self.assertEqual([], report["samples"])
                self.assertEqual([], self.commands)
                self.assert_unqualified(report)

    def test_json_master_png_and_engine_size_caps_refuse_before_engine(self):
        for constant in ("JSON_BYTES", "MASTER_BYTES", "PNG_BYTES", "ENGINE_BYTES"):
            with self.subTest(constant=constant), patch.object(ocr, constant, 1):
                report = self.run_ocr()
            self.assertEqual("fail", report["diagnostic_status"])
            self.assertEqual([], report["samples"])
            self.assertEqual([], self.commands)

    def test_chunked_validation_stops_after_the_first_overdue_chunk(self):
        path = self.root / "output.mp4"
        path.write_bytes(b"x" * (ocr.IO_CHUNK_BYTES * 3))
        self.quality["bindings"]["output.mp4"] = ocr._artifact(path)
        self.quality["binding_digest"] = digest(self.quality["bindings"])
        identity, original_read, clock, chunks = path.stat(), os.read, [0], []
        def slow_master_read(fd, size):
            raw = original_read(fd, size)
            if os.fstat(fd).st_ino == identity.st_ino:
                chunks.append(len(raw))
                clock[0] += ocr.DEADLINE_SECONDS + 1
            return raw
        with patch.object(ocr.time, "monotonic", side_effect=lambda: clock[0]), patch.object(ocr.os, "read", side_effect=slow_master_read):
            report = self.run_ocr()
        self.assertEqual([ocr.IO_CHUNK_BYTES], chunks)
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertEqual([], report["samples"])
        self.assertEqual([], self.commands)

    def test_sample_mutation_during_execution_refuses_all_prior_statistics(self):
        def mutate(cmd, timeout):
            raw = self.stub(cmd, timeout)
            if cmd[-1] == "tsv":
                Path(cmd[1]).write_bytes(synthetic_png("blank"))
            return raw
        report = self.run_ocr(run_fn=mutate)
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertEqual([], report["samples"])
        self.assert_unqualified(report)

    def test_all_upstream_invalidation_removes_report_not_pngs(self):
        for trigger, paths in STAGE_DOWNSTREAM_ARTIFACTS.items():
            self.assertIn("ocr_diagnostics.json", paths)
        self.run_ocr()
        original = (self.directory / "sample-0001.png").read_bytes()
        invalidate_downstream_for_change(self.root, "renderer")
        self.assertFalse((self.root / "ocr_diagnostics.json").exists())
        self.assertEqual(original, (self.directory / "sample-0001.png").read_bytes())


class BoundedSyntheticProcessTest(unittest.TestCase):
    def test_synthetic_process_environment_limits_and_failure(self):
        command = [sys.executable, "-S", "-c", "import os; print(os.environ['OMP_THREAD_LIMIT'], os.environ['OMP_NUM_THREADS']); assert 'SYNTHETIC_SECRET' not in os.environ"]
        with patch.dict(os.environ, {"SYNTHETIC_SECRET": "not-forwarded"}):
            self.assertEqual("1 1\n", ocr._run(command, 2))
        for code, timeout in (("import time; time.sleep(10)", .05),
                              ("import sys; sys.stdout.write('x'*300000)", 2),
                              ("import sys; sys.stderr.write('x'*300000)", 2), ("raise SystemExit(1)", 2)):
            with self.subTest(code=code), self.assertRaises(ocr.OCRDiagnosticError):
                ocr._run([sys.executable, "-S", "-c", code], timeout)


class QualityIntegrationTest(unittest.TestCase):
    def test_real_pngs_synthetic_ocr_and_explicit_missing_engine_never_qualify(self):
        # Actual FFmpeg-generated PNGs exercise pHYs/decode and quality wiring;
        # all OCR output is the labelled synthetic stub, never a real-engine test.
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as temp:
            root = Path(temp)
            timeline, props = fixture(duration=1)
            atomic_write_json(root / "timeline.json", timeline)
            atomic_write_json(root / "props.json", props)
            video = root / "output.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
                            "-frames:v", str(timeline["total_duration_frames"]), "-c:v", "libx264", "-preset", "ultrafast",
                            "-threads", "1", str(video)], check=True, capture_output=True, timeout=20)
            def stub(cmd, timeout):
                if cmd[-1] == "--version":
                    return "tesseract 0.0 SYNTHETIC_STUB\n"
                if cmd[-1] == "--list-langs":
                    return "Synthetic languages:\neng\n"
                return synthetic_tsv(text="<script>SYNTHETIC_ONLY</script>")
            with patch.object(ocr.shutil, "which", return_value=sys.executable), patch.object(ocr, "_run", side_effect=stub):
                quality = qc.write_quality_report(root, video, run_subprocess_fn=runner, ocr_enabled=True)
            self.assertEqual("pass", quality["diagnostic_status"])
            self.assertEqual("pass", next(c["status"] for c in quality["checks"] if c["code"] == "local_ocr"))
            self.assertEqual("unknown", quality["status"])
            self.assertFalse(quality["upload_eligible"])
            self.assertNotIn("SYNTHETIC_ONLY", json.dumps(quality))
            self.assertNotIn("SYNTHETIC_ONLY", (root / quality["artifacts"]["index"]["path"]).read_text())
            self.assertEqual(ocr._artifact(root / "ocr_diagnostics.json")["sha256"], quality["ocr_diagnostics"]["sha256"])
            with patch.object(ocr.shutil, "which", return_value=sys.executable), patch.object(ocr, "_run", side_effect=ocr.OCRDiagnosticError("synthetic_failure")):
                failed = qc.write_quality_report(root, video, run_subprocess_fn=runner, ocr_enabled=True)
            self.assertEqual("fail", failed["status"])
            self.assertEqual("pass", failed["diagnostic_status"])
            self.assertFalse(failed["upload_eligible"])
            with patch.object(ocr.shutil, "which", return_value=None), patch.dict(os.environ, {"VIDEO_FACTORY_LOCAL_OCR": "1"}):
                quality = qc.write_quality_report(root, video, run_subprocess_fn=runner)
            self.assertEqual("not_run", quality["ocr_diagnostics"]["diagnostic_status"])
            self.assertEqual("unknown", quality["status"])
            self.assertFalse((root / "media_qc.json").exists())


if __name__ == "__main__":
    unittest.main()
