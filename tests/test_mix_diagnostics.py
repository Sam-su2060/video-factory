"""Synthetic encoded programme diagnostics; no real voices, assets or providers."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.stages import mix
from video_factory.stages.timeline import STAGE_DOWNSTREAM_ARTIFACTS


def runner(command, timeout):
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout)


def stats(**changes):
    return {"input_i": "-14.00", "input_tp": "-3.00", "input_lra": "0.00", "input_thresh": "-24.00",
            "output_i": "-14.00", "output_tp": "-1.00", "output_lra": "0.00", "output_thresh": "-24.00",
            "normalization_type": "dynamic", "target_offset": "0.00", **changes}


def synthetic_media(root, name, expression="0.2*sin(2*PI*997*t)", *, duration=6, codec="aac", tracks=1):
    """Small original synthetic test signal, never production/reference speech."""
    output = Path(root) / name
    command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c=navy:s=64x36:r=30:d={duration}"]
    for _ in range(tracks):
        command += ["-f", "lavfi", "-i", f"aevalsrc='{expression}|{expression}':s=48000:d={duration}"]
    command += ["-map", "0:v:0"]
    for index in range(tracks):
        command += ["-map", f"{index + 1}:a:0"]
    command += ["-t", str(duration), "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1"]
    if tracks:
        command += ["-c:a", codec, "-ar", "48000", "-ac", "2"]
        if codec == "aac":
            command += ["-b:a", "192k"]
    command += ["-movflags", "+faststart", str(output)]
    subprocess.run(command, check=True, capture_output=True, timeout=30)
    return output


def create_fixtures(root):
    root = Path(root)
    return {
        "target": synthetic_media(root, "target.mp4"),
        "quiet": synthetic_media(root, "quiet.mp4", "0.03*sin(2*PI*997*t)"),
        "hot_peak": synthetic_media(root, "hot_peak.mp4", "0.2*sin(2*PI*997*t)+if(lt(mod(t,1),0.002),0.95*sin(2*PI*11000*t),0)"),
        "silence": synthetic_media(root, "silence.mp4", "0"),
        "short": synthetic_media(root, "short.mp4", duration=.2),
        "no_audio": synthetic_media(root, "no_audio.mp4", tracks=0),
        "intersample": synthetic_media(root, "intersample.mp4", "0.92*sin(2*PI*12000*t+PI/4)", codec="alac"),
        "ambiguous": synthetic_media(root, "ambiguous.mp4", tracks=2),
    }


def quality_fixture():
    return {"schema_version": 1, "checker_version": "visual-diagnostics-v1", "advisory_only": True, "upload_eligible": False,
            "status": "unknown", "diagnostic_status": "pass", "bindings": {}, "checks": [
                {"code": code, "status": status, "evidence": {}} for code, status in (("final_audio_mix", "not_run"),
                ("local_ocr", "not_run"), ("phone_legibility", "unknown"), ("operator_review", "not_run"))]}


class MixContractTest(unittest.TestCase):
    def test_input_statistics_not_normalized_output_determine_targets(self):
        record = mix.parse_input_stats("fixture log\n" + json.dumps(stats(input_i="-30.00", input_tp="-0.50")))
        self.assertTrue(record["analysis_only"])
        self.assertTrue(record["output_statistics_ignored"])
        self.assertEqual("fail", mix.target_status(record["metrics"]["integrated_lufs"], -15, -13))
        self.assertEqual("fail", mix.target_status(record["metrics"]["true_peak_dbtp"], maximum=-1))

    def test_printed_precision_at_limits_is_unknown_not_rounded_into_pass(self):
        for value, expected in (("-1.00", "unknown"), ("-1.01", "pass"), ("-0.99", "fail")):
            metric = mix.parse_input_stats(json.dumps(stats(input_tp=value)))["metrics"]["true_peak_dbtp"]
            self.assertEqual(expected, mix.target_status(metric, maximum=-1), value)
        for value, expected in (("-15.00", "unknown"), ("-13.00", "unknown"), ("-14.00", "pass"), ("-16.00", "fail")):
            metric = mix.parse_input_stats(json.dumps(stats(input_i=value)))["metrics"]["integrated_lufs"]
            self.assertEqual(expected, mix.target_status(metric, -15, -13), value)

    def test_nonfinite_silence_is_explicit_null_and_unknown_not_json_infinity(self):
        record = mix.parse_input_stats(json.dumps(stats(input_i="-inf", input_tp="-inf")))
        self.assertIsNone(record["metrics"]["integrated_lufs"]["value"])
        self.assertEqual("unknown", mix.target_status(record["metrics"]["true_peak_dbtp"], maximum=-1))
        json.dumps(record, allow_nan=False)

    def test_missing_duplicate_ambiguous_malformed_or_oversized_stats_refuse(self):
        incomplete = stats()
        incomplete.pop("input_tp")
        duplicate = json.dumps(stats()).replace('"input_i": "-14.00"', '"input_i": "-14.00", "input_i": "-30.00"')
        for value in (json.dumps(incomplete), duplicate, json.dumps(stats()) * 2, "no summary", json.dumps(stats(input_i="NaN")),
                      json.dumps(stats(input_i="1e100")), json.dumps(stats(input_tp=0)), "x" * (mix.MAX_LOG_BYTES + 1)):
            with self.subTest(value_length=len(value)), self.assertRaises(ValueError):
                mix.parse_input_stats(value)

    def test_all_invalidation_triggers_cover_mix_report_without_adding_qualifications(self):
        for trigger, names in STAGE_DOWNSTREAM_ARTIFACTS.items():
            self.assertIn("mix_diagnostics.json", names, trigger)
        from video_factory.upload_qc import QUALIFIED_PROFILES, ARTIFACTS
        self.assertEqual({}, QUALIFIED_PROFILES)
        self.assertNotIn("mix_diagnostics.json", ARTIFACTS)

    def test_completion_requires_final_end_and_finite_bounded_time(self):
        self.assertEqual(6, mix.completed_audio_seconds("out_time_us=0\nprogress=continue\nout_time_us=6000000\nprogress=end\n"))
        for value in ("", "out_time_us=6000000\nprogress=continue\n", "out_time_us=NaN\nprogress=end\n",
                      "out_time_us=0\nprogress=end\n", "out_time_us=1\nprogress=end\nout_time_us=2\nprogress=end\n",
                      "out_time_us=1\nout_time_us=2\nprogress=end\n", "out_time_us=6000000\nprogress=end\ntrailing"):
            with self.subTest(progress=value), self.assertRaises(ValueError):
                mix.completed_audio_seconds(value)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Local FFmpeg/ffprobe required")
class EncodedMixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix="mix-fixtures-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.shared.cleanup)
        cls.fixtures = create_fixtures(cls.shared.name)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="mix-diagnostics-", dir="/tmp/opencode"))
        self.root = Path(self.temp)
        self.files = {}
        for name, source in self.fixtures.items():
            target = self.root / source.name
            shutil.copyfile(source, target)
            self.files[name] = target

    def measure(self, names, **kwargs):
        return mix.write_mix_diagnostics(self.root, [self.files[name] for name in names],
            run_subprocess_fn=kwargs.pop("run_subprocess_fn", runner), **kwargs)

    def test_encoded_target_pass_is_advisory_unchanged_and_not_audio_qc(self):
        before = hashlib.sha256(self.files["target"].read_bytes()).hexdigest()
        report = self.measure(["target"])
        self.assertEqual("pass", report["diagnostic_status"], report)
        self.assertEqual("unknown", report["status"])
        self.assertTrue(report["advisory_only"])
        self.assertFalse(report["upload_eligible"])
        self.assertEqual(before, hashlib.sha256(self.files["target"].read_bytes()).hexdigest())
        self.assertEqual(before, report["bindings"]["target.mp4"]["sha256"])
        self.assertEqual({"ffmpeg", "ffprobe"}, set(report["tools"]))
        self.assertTrue(all(c["status"] == "pass" for c in report["files"][0]["checks"]))
        self.assertFalse((self.root / "audio_qc.json").exists())
        self.assertEqual(report, json.loads((self.root / "mix_diagnostics.json").read_text()))
        self.assertEqual(0o600, (self.root / "mix_diagnostics.json").stat().st_mode & 0o777)

    def test_every_encoded_variant_is_independently_measured_and_rechecked(self):
        report = self.measure(["target", "quiet", "hot_peak"])
        by_name = {item["name"]: item for item in report["files"]}
        self.assertEqual("pass", by_name["target.mp4"]["status"])
        self.assertEqual("fail", by_name["quiet.mp4"]["status"])
        self.assertEqual("fail", by_name["hot_peak.mp4"]["status"])
        self.assertEqual("fail", report["diagnostic_status"])
        hot = {c["code"]: c["status"] for c in by_name["hot_peak.mp4"]["checks"]}
        self.assertEqual("fail", hot["true_peak"])
        self.assertEqual("pass", hot["integrated_loudness"])

    def test_true_peak_detects_intersample_overshoot_missed_by_sample_peak(self):
        report = self.measure(["intersample"])
        item = report["files"][0]
        peak = item["measurements"]["metrics"]["true_peak_dbtp"]["value"]
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(self.files["intersample"]), "-map", "0:a:0", "-vn",
            "-f", "f32le", "-acodec", "pcm_f32le", "-"], timeout=20)
        import math
        sample_peak = 20 * math.log10(max(abs(value[0]) for value in struct.iter_unpack("<f", raw)))
        self.assertLess(sample_peak, -3.5)
        self.assertGreater(peak, -1)
        self.assertEqual("fail", next(c["status"] for c in item["checks"] if c["code"] == "true_peak"))

    def test_silence_short_missing_and_ambiguous_audio_do_not_become_passes(self):
        for name, expected in (("silence", "unknown"), ("short", "unknown"), ("no_audio", "fail"), ("ambiguous", "unknown")):
            with self.subTest(name=name):
                report = self.measure([name])
                self.assertEqual(expected, report["diagnostic_status"], report)
                self.assertFalse(report["upload_eligible"])
                self.assertNotEqual("pass", report["status"])
                json.dumps(report, allow_nan=False)

    def test_corrupt_mdat_cannot_pass_container_metadata_only(self):
        target = self.files["target"]
        data = bytearray(target.read_bytes())
        position = data.index(b"mdat") + 4
        data[position:] = b"\xff" * (len(data) - position)
        target.write_bytes(data)
        report = self.measure(["target"])
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertIsNone(report["files"][0]["measurements"])
        self.assertTrue(any(c["status"] == "fail" for c in report["files"][0]["checks"]))

    def test_mutation_after_measurement_or_between_variants_refuses_stale_success(self):
        changed = False
        def mutate(command, timeout):
            nonlocal changed
            result = runner(command, timeout)
            if command[0] == "ffmpeg" and "-af" in command and not changed:
                changed = True
                with self.files["target"].open("ab") as stream:
                    stream.write(b"fixture-mutation")
            return result
        report = self.measure(["target", "quiet"], run_subprocess_fn=mutate)
        self.assertEqual("fail", report["diagnostic_status"])
        self.assertTrue(any(c["evidence"].get("reason") == "encoded_mix_changed_during_measurement" for c in report["checks"]))
        self.assertTrue(all(item["measurements"] is None for item in report["files"]))

    def test_tools_timeout_oversized_or_malformed_output_refuse(self):
        with patch.object(mix, "_run", side_effect=FileNotFoundError):
            report = self.measure(["target"])
        self.assertEqual("fail", report["diagnostic_status"])
        for mode in ("timeout", "oversize", "malformed"):
            def bad(command, timeout):
                if command[0] == "ffmpeg" and "-af" in command:
                    if mode == "timeout":
                        raise subprocess.TimeoutExpired(command, timeout)
                    return subprocess.CompletedProcess(command, 0, "", "x" * (mix.MAX_LOG_BYTES + 1) if mode == "oversize" else "no stats")
                return runner(command, timeout)
            report = self.measure(["target"], run_subprocess_fn=bad)
            self.assertEqual("fail", report["diagnostic_status"], mode)

    def test_zero_exit_with_partial_or_missing_decode_completion_cannot_pass(self):
        for progress in ("", "out_time_us=3000000\nprogress=end\n"):
            def partial(command, timeout):
                result = runner(command, timeout)
                if command[0] == "ffmpeg" and "-af" in command:
                    result.stdout = progress
                return result
            report = self.measure(["target"], run_subprocess_fn=partial)
            self.assertEqual("fail", report["diagnostic_status"])
            self.assertIsNone(report["files"][0]["measurements"])
            self.assertEqual("fail", next(c["status"] for c in report["files"][0]["checks"] if c["code"] == "full_audio_decode"))

    def test_stubbed_sources_and_invalid_or_symlink_manifests_cannot_measure(self):
        with patch.object(mix, "_run") as tools:
            report = self.measure(["target"], source_verification={"status": "stubbed_fixture"})
        tools.assert_not_called()
        self.assertEqual("not_run", report["diagnostic_status"])
        for paths in ([], [self.files["target"]] * 2, list(self.files.values()), [self.root / "missing.mp4"]):
            report = mix.write_mix_diagnostics(self.root, paths, run_subprocess_fn=runner)
            self.assertEqual("fail", report["diagnostic_status"])
        link = self.root / "linked.mp4"
        link.symlink_to(self.files["target"])
        report = mix.write_mix_diagnostics(self.root, [link], run_subprocess_fn=runner)
        self.assertEqual("fail", report["diagnostic_status"])

    def test_quality_attachment_requires_current_report_preserves_unresolved_qualification(self):
        report = self.measure(["target"])
        quality = mix.attach_mix_summary(self.root, quality_fixture(), report)
        self.assertEqual("pass", quality["mix_diagnostic_status"])
        self.assertEqual("unknown", quality["status"])
        self.assertFalse(quality["upload_eligible"])
        self.assertEqual("not_run", next(c["status"] for c in quality["checks"] if c["code"] == "production_audio_qualification"))
        self.assertEqual("not_run", next(c["status"] for c in quality["checks"] if c["code"] == "operator_review"))
        self.assertEqual("not_run", next(c["status"] for c in quality["checks"] if c["code"] == "local_ocr"))
        self.assertEqual("not_run", next(c["status"] for c in quality["checks"] if c["code"] == "mix_speech_fidelity"))
        self.assertEqual("not_run", next(c["status"] for c in quality["checks"] if c["code"] == "mix_rights_clearance"))
        quality = mix.attach_mix_summary(self.root, quality, report)
        self.assertEqual(1, len([c for c in quality["checks"] if c["code"] == "final_audio_mix"]))
        with self.files["target"].open("ab") as stream:
            stream.write(b"changed after analysis")
        stale = mix.attach_mix_summary(self.root, quality_fixture(), report)
        self.assertEqual("fail", stale["mix_diagnostic_status"])
        self.assertEqual("fail", stale["status"])
        forged = deepcopy(report)
        forged["upload_eligible"] = True
        self.assertEqual("fail", mix.attach_mix_summary(self.root, quality_fixture(), forged)["mix_diagnostic_status"])
        (self.root / "mix_diagnostics.json").write_bytes(b"[" * 2000 + b"1" + b"]" * 2000)
        deep = mix.attach_mix_summary(self.root, quality_fixture(), report)
        self.assertEqual("fail", deep["mix_diagnostic_status"])
        self.assertEqual("fail", deep["status"])
        self.assertFalse(deep["upload_eligible"])

    def test_independent_multi_deliverable_mix_diagnostics_stay_advisory(self):
        deliverables = []
        for name in ("output.mp4", "output_compressed.mp4", "output_youtube.mp4"):
            dest = self.root / name
            shutil.copyfile(self.files["target"], dest)
            deliverables.append(dest)
        report = mix.write_mix_diagnostics(self.root, deliverables, run_subprocess_fn=runner)
        self.assertEqual("pass", report["diagnostic_status"], report)
        self.assertEqual("unknown", report["status"])
        self.assertFalse(report["upload_eligible"])
        self.assertEqual(3, len(report["files"]))
        for item in report["files"]:
            self.assertEqual("pass", item["status"])
            metrics = item["measurements"]["metrics"]
            self.assertGreater(metrics["integrated_lufs"]["value"], -15)
            self.assertLess(metrics["integrated_lufs"]["value"], -13)
            self.assertLess(metrics["true_peak_dbtp"]["value"], -1)
        self.assertEqual("not_run", next(c["status"] for c in report["checks"] if c["code"] == "listener_review"))


class MixPipelineTest(unittest.TestCase):
    def test_pipeline_records_unresolved_final_mix_after_exports_without_providers(self):
        import test_claim_references as fixtures
        case = fixtures.ServerClaimFlowTest()
        case.setUp()
        server = case.server
        script = {"title": "Synthetic", "claim_schema_version": 1, "claim_catalog": fixtures.CATALOG, "sections": fixtures.sections()}
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as temp, patch.object(server, "audio_duration_seconds", return_value=6), patch.object(server, "synthesize_speech") as tts:
            job = case.job(Path(temp), script)
            (job / "audio").mkdir()
            (job / "audio/section_0.mp3").write_bytes(b"fixture-only cached speech")
            def render(command, stage, **kwargs):
                (job / "output.mp4").write_bytes(b"fixture-only render")
            with patch.object(server, "run_command", side_effect=render):
                server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("completed", status["status"], status)
            self.assertEqual("not_run", status["mix_diagnostic_status"])
            mix_report = json.loads((job / "mix_diagnostics.json").read_text())
            quality = json.loads((job / "quality.json").read_text())
            self.assertEqual(["output.mp4"], list(mix_report["bindings"]))
            self.assertEqual("not_run", quality["mix_diagnostic_status"])
            self.assertEqual("unknown", quality["status"])
            self.assertFalse(status["upload_eligible"])
            self.assertFalse((job / "audio_qc.json").exists())
            tts.assert_not_called()

    def test_pipeline_binds_selected_encoded_variant_after_compression_and_deduplicates_it(self):
        import test_claim_references as fixtures
        case = fixtures.ServerClaimFlowTest()
        case.setUp()
        server = case.server
        script = {"title": "Synthetic", "claim_schema_version": 1, "claim_catalog": fixtures.CATALOG, "sections": fixtures.sections()}
        events = []
        original = server.write_mix_diagnostics
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as temp, patch.object(server, "audio_duration_seconds", return_value=6), patch.object(server, "synthesize_speech") as tts:
            job = case.job(Path(temp), script)
            (job / "audio").mkdir()
            (job / "audio/section_0.mp3").write_bytes(b"fixture-only cached speech")
            def render(command, stage, **kwargs):
                events.append("render")
                (job / "output.mp4").write_bytes(b"fixture-only master")
            def compress(video, directory):
                events.append("compress")
                target = job / "output_compressed.mp4"
                target.write_bytes(b"fixture-only final encoded variant")
                return target
            def observe(directory, paths, **kwargs):
                events.append("mix")
                self.assertEqual(["output.mp4", "output_compressed.mp4"], [path.name for path in paths])
                self.assertEqual(b"fixture-only final encoded variant", paths[1].read_bytes())
                return original(directory, paths, **kwargs)
            with patch.object(server, "run_command", side_effect=render), patch.object(server, "prepare_telegram_output", side_effect=compress), \
                 patch.object(server, "write_mix_diagnostics", side_effect=observe):
                server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("completed", status["status"], status)
            report = json.loads((job / "mix_diagnostics.json").read_text())
            self.assertEqual({"output.mp4", "output_compressed.mp4"}, set(report["bindings"]))
            self.assertEqual(["render", "compress", "mix"], events)
            tts.assert_not_called()


if __name__ == "__main__":
    unittest.main()
