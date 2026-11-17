"""Offline two-pass candidates with original synthetic AAC/ALAC fixtures only."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_mix_diagnostics import ROOT, create_fixtures, runner
from video_factory.stages import mix, normalize
from video_factory.stages.timeline import STAGE_DOWNSTREAM_ARTIFACTS, invalidate_downstream_for_change
from video_factory.state import atomic_write_json, digest, job_lock

CLI = ROOT / "scripts/normalize_video_mix.py"


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Local FFmpeg/ffprobe required")
class FinalMixNormalizationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix="normalization-fixtures-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.shared.cleanup)
        cls.fixtures = create_fixtures(cls.shared.name)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="normalization-test-", dir="/tmp/opencode"))
        self.root = Path(self.temp) / "job_fixture"
        self.root.mkdir()
        self.files = {}
        for name, source in self.fixtures.items():
            target = self.root / source.name
            shutil.copyfile(source, target)
            self.files[name] = target

    def apply(self, name="quiet", **kwargs):
        return normalize.normalize_final_mix(self.root, self.files[name], run_subprocess_fn=kwargs.pop("run_subprocess_fn", runner), **kwargs)

    def test_quiet_mix_uses_bound_second_pass_and_remeasures_encoded_candidate(self):
        source = self.files["quiet"].read_bytes()
        report = self.apply()
        self.assertEqual("pass", report["normalization_status"], report["checks"])
        candidate = normalize.validated_candidate(self.root, report)
        self.assertNotEqual(self.files["quiet"], candidate)
        self.assertEqual(source, self.files["quiet"].read_bytes())
        self.assertEqual("fail", report["first_pass"]["status"])
        self.assertEqual("pass", report["remeasurement"]["status"])
        self.assertEqual(digest(report["first_pass"]), report["second_pass"]["first_pass_sha256"])
        self.assertIn("measured_I=-30.", report["second_pass"]["filter"])
        self.assertIn("TP=-3", report["second_pass"]["filter"])
        self.assertEqual(1, report["second_pass"]["encode_attempts"])
        self.assertFalse(report["second_pass"]["output_statistics_used_for_acceptance"])
        self.assertTrue(report["encoded_verification"]["full_decode"])
        self.assertEqual("unknown", report["status"])
        self.assertFalse(report["upload_eligible"])
        self.assertEqual(0o600, candidate.stat().st_mode & 0o777)
        self.assertEqual(report, json.loads((self.root / "normalization.json").read_text()))
        self.assertEqual(report, json.loads((self.root / report["attempt"] / "report.json").read_text()))
        self.assertTrue(all(c["status"] == "not_run" for c in report["checks"] if c["code"] not in normalize.TECHNICAL_CHECKS))
        self.assertFalse((self.root / "audio_qc.json").exists())
        self.assertFalse((self.root / "quality.json").exists())

    def test_peak_heavy_mix_records_actual_dynamic_fallback_not_assumed_linear(self):
        report = self.apply("hot_peak")
        self.assertEqual("pass", report["normalization_status"], report["checks"])
        self.assertTrue(report["second_pass"]["requested_linear"])
        self.assertEqual("dynamic", report["second_pass"]["actual_mode"])
        self.assertGreater(report["first_pass"]["measurements"]["metrics"]["true_peak_dbtp"]["value"], -1)
        self.assertLess(report["remeasurement"]["measurements"]["metrics"]["true_peak_dbtp"]["value"], -1)
        self.assertEqual("not_run", next(c["status"] for c in report["checks"] if c["code"] == "listener_review"))

    def test_video_payload_timestamps_count_and_full_decode_are_preserved(self):
        report = self.apply()
        row = next(c for c in report["checks"] if c["code"] == "video_continuity")
        self.assertEqual("pass", row["status"])
        self.assertEqual(report["source_video"], row["evidence"])
        candidate = normalize.validated_candidate(self.root, report)
        self.assertEqual(normalize.video_manifest(self.files["quiet"], runner, 20), normalize.video_manifest(candidate, runner, 20))
        stream = next(c["evidence"] for c in report["remeasurement"]["checks"] if c["code"] == "audio_stream")
        self.assertEqual(("aac", 48000, 2), (stream["codec"], stream["sample_rate_hz"], stream["channels"]))

    def test_candidate_keeps_attribution_metadata_and_chapters_without_filter_interpolation(self):
        metadata = self.root / "fixture-chapters.txt"
        metadata.write_text(";FFMETADATA1\ntitle=Synthetic attribution\ncopyright=Fixture owner\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=3000\ntitle=Fixture chapter\n")
        tagged = self.root / "tagged.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.files["quiet"]), "-i", str(metadata), "-map", "0:v:0", "-map", "0:a:0",
            "-c", "copy", "-map_metadata", "1", "-map_chapters", "1", str(tagged)], check=True, capture_output=True, timeout=20)
        report = normalize.normalize_final_mix(self.root, tagged, run_subprocess_fn=runner)
        self.assertEqual("pass", report["normalization_status"], report["checks"])
        candidate = normalize.validated_candidate(self.root, report)
        data = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format_tags=title,copyright:chapter=start_time,end_time:chapter_tags=title",
            "-of", "json", str(candidate)], text=True, timeout=20))
        self.assertEqual({"title": "Synthetic attribution", "copyright": "Fixture owner"}, data["format"]["tags"])
        self.assertEqual("Fixture chapter", data["chapters"][0]["tags"]["title"])
        self.assertEqual(("0.000000", "3.000000"), (data["chapters"][0]["start_time"], data["chapters"][0]["end_time"]))
        self.assertTrue(report["container_metadata"]["faststart"]["faststart"])
        self.assertEqual({"copyright": "Fixture owner", "title": "Synthetic attribution"}, report["container_metadata"]["tags"])

    def test_missing_faststart_or_dropped_metadata_is_rejected(self):
        metadata = self.root / "fixture-meta.txt"
        metadata.write_text(";FFMETADATA1\ntitle=Required Title\ncopyright=Owner\n")
        tagged = self.root / "tagged.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.files["quiet"]), "-i", str(metadata), "-map", "0:v:0", "-map", "0:a:0",
            "-c", "copy", "-map_metadata", "1", str(tagged)], check=True, capture_output=True, timeout=20)
        def strip_meta(command, timeout):
            if "-c:v" in command:
                filtered = []
                i = 0
                while i < len(command):
                    if command[i] == "-map_metadata" and i + 1 < len(command):
                        filtered.extend(["-map_metadata", "-1"])
                        i += 2
                    else:
                        filtered.append(command[i])
                        i += 1
                return runner(filtered, timeout)
            return runner(command, timeout)
        bad_meta = normalize.normalize_final_mix(self.root, tagged, run_subprocess_fn=strip_meta)
        self.assertEqual("fail", bad_meta["normalization_status"])
        self.assertFalse(bad_meta["candidate_usable"])
        self.assertTrue(any(c["evidence"].get("reason") == "metadata_or_chapters_changed" for c in bad_meta["checks"]))

        def no_faststart(command, timeout):
            if "-c:v" in command:
                filtered = [token for token in command if token not in {"-movflags", "+faststart"}]
                return runner(filtered, timeout)
            return runner(command, timeout)
        bad_moov = normalize.normalize_final_mix(self.root, self.files["quiet"], run_subprocess_fn=no_faststart)
        self.assertEqual("fail", bad_moov["normalization_status"])
        self.assertFalse(bad_moov["candidate_usable"])
        self.assertTrue(any(c["evidence"].get("reason") == "candidate_missing_faststart_moov" for c in bad_moov["checks"]))

    def test_multi_deliverable_offline_qualification_preserves_originals_and_verifies_every_variant(self):
        deliverables = self.root / "deliverables"
        deliverables.mkdir()
        meta = self.root / "deliverables-meta.txt"
        meta.write_text(";FFMETADATA1\ntitle=Deliverable Mix\ndescription=Offline check\ncomment=Generated\ncopyright=Video Factory\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=3000\ntitle=Intro\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=3000\nEND=6000\ntitle=Body\n")
        for dest_name, fixture_name in (("output.mp4", "quiet"), ("output_compressed.mp4", "quiet"), ("output_youtube.mp4", "hot_peak")):
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.files[fixture_name]), "-i", str(meta), "-map", "0:v:0", "-map", "0:a:0",
                "-c", "copy", "-map_metadata", "1", "-map_chapters", "1", "-movflags", "+faststart", str(deliverables / dest_name)],
                check=True, capture_output=True, timeout=20)
        atomic_write_json(deliverables / "status.json", {"status": "completed", "youtube_exported": True,
            "output_path": str(deliverables / "output.mp4"), "compressed_output_path": str(deliverables / "output_compressed.mp4"),
            "youtube_output_path": str(deliverables / "output_youtube.mp4")})
        before = {name: hashlib.sha256((deliverables / name).read_bytes()).hexdigest()
                  for name in ("output.mp4", "output_compressed.mp4", "output_youtube.mp4")}
        summary = normalize.normalize_intended_deliverables(deliverables, run_subprocess_fn=runner)
        self.assertEqual("pass", summary["normalization_status"], summary)
        self.assertTrue(summary["all_deliverables_usable"])
        self.assertEqual("unknown", summary["status"])
        self.assertFalse(summary["upload_eligible"])
        self.assertEqual("not_run", summary["listener_review"])
        verified = normalize.validated_deliverable_candidates(deliverables, summary)
        self.assertEqual(["output.mp4", "output_compressed.mp4", "output_youtube.mp4"], list(verified))
        for name, candidate in verified.items():
            self.assertEqual(before[name], hashlib.sha256((deliverables / name).read_bytes()).hexdigest())
            self.assertEqual(normalize.video_manifest(deliverables / name, runner, 20), normalize.video_manifest(candidate, runner, 20))
            metrics = summary["deliverables"][name]["remeasurement"]["measurements"]["metrics"]
            self.assertGreater(metrics["integrated_lufs"]["value"], -15)
            self.assertLess(metrics["integrated_lufs"]["value"], -13)
            self.assertLess(metrics["true_peak_dbtp"]["value"], -1)
            self.assertTrue(summary["deliverables"][name]["container_metadata"]["faststart"]["faststart"])
            self.assertEqual(2, len(summary["deliverables"][name]["container_metadata"]["chapters"]))

        cli_result = subprocess.run([sys.executable, "-S", str(CLI), "--job-dir", str(deliverables), "--all-deliverables"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(0, cli_result.returncode, cli_result.stdout + cli_result.stderr)
        payload = json.loads(cli_result.stdout)
        self.assertTrue(payload["all_deliverables_usable"])
        self.assertFalse(payload["upload_eligible"])
        self.assertEqual(set(before), set(payload["candidates"]))

        # Missing declared deliverable must fail closed instead of silently omitting YouTube/compressed outputs.
        (deliverables / "output_youtube.mp4").unlink()
        missing = normalize.normalize_intended_deliverables(deliverables, run_subprocess_fn=runner)
        self.assertEqual("fail", missing["normalization_status"])
        self.assertFalse(missing["all_deliverables_usable"])
        with self.assertRaises(normalize.NormalizationError):
            normalize.validated_deliverable_candidates(deliverables, missing)

    def test_silence_short_missing_ambiguous_or_out_of_range_inputs_never_encode(self):
        for name in ("silence", "short", "no_audio", "ambiguous", "intersample"):
            calls = []
            def observe(command, timeout):
                if "-c:v" in command:
                    calls.append(command)
                return runner(command, timeout)
            report = self.apply(name, run_subprocess_fn=observe)
            self.assertNotEqual("pass", report["normalization_status"], name)
            self.assertFalse(report["candidate_usable"])
            self.assertIsNone(report["candidate"])
            self.assertEqual([], calls)

    def test_first_pass_is_not_reused_after_source_changes(self):
        def mutate(command, timeout):
            result = runner(command, timeout)
            if command[0] == "ffmpeg" and "-af" in command and "-c:v" not in command:
                with self.files["quiet"].open("ab") as stream:
                    stream.write(b"fixture changed after first-pass decode")
            return result
        report = self.apply(run_subprocess_fn=mutate)
        self.assertEqual("fail", report["normalization_status"])
        self.assertFalse(report["candidate_usable"])
        self.assertIsNone(report["second_pass"])

    def test_source_mutation_during_encode_refuses_candidate_and_preserves_old_attempt(self):
        previous = self.apply()
        previous_file = self.root / previous["candidate"]["path"]
        previous_bytes = previous_file.read_bytes()
        def mutate(command, timeout):
            result = runner(command, timeout)
            if "-c:v" in command:
                with self.files["quiet"].open("ab") as stream:
                    stream.write(b"fixture changed during second pass")
            return result
        report = self.apply(run_subprocess_fn=mutate)
        self.assertEqual("fail", report["normalization_status"])
        self.assertFalse(report["candidate_usable"])
        self.assertEqual(previous_bytes, previous_file.read_bytes())
        self.assertEqual([], list((self.root / report["attempt"]).glob("*.mp4")))

    def test_failed_partial_encode_cleans_only_its_file_and_does_not_retry(self):
        marker = self.root / "normalizations/operator-review.txt"
        marker.parent.mkdir()
        marker.write_text("retain this review")
        calls = []
        def fail(command, timeout):
            if "-c:v" in command:
                calls.append(command)
                Path(command[-1]).write_bytes(b"incomplete fixture")
                return subprocess.CompletedProcess(command, 1, "", "fixture-raw-error-not-for-report")
            return runner(command, timeout)
        report = self.apply(run_subprocess_fn=fail)
        self.assertEqual(1, len(calls))
        self.assertFalse(report["candidate_usable"])
        self.assertNotIn("fixture-raw-error", json.dumps(report))
        self.assertEqual("retain this review", marker.read_text())
        self.assertEqual([], list((self.root / report["attempt"]).glob("*.mp4")))

    def test_zero_exit_partial_progress_and_missing_output_are_not_success(self):
        for mode in ("progress", "missing_output"):
            def incomplete(command, timeout):
                if "-c:v" in command:
                    return subprocess.CompletedProcess(command, 0, "out_time_us=1000000\nprogress=end\n" if mode == "progress" else "out_time_us=6000000\nprogress=end\n", "no summary")
                return runner(command, timeout)
            report = self.apply(run_subprocess_fn=incomplete)
            self.assertEqual("fail", report["normalization_status"])
            self.assertFalse(report["candidate_usable"])

    def test_actual_encoded_target_miss_is_rejected_without_repair_loop(self):
        calls = []
        def replace_audio(command, timeout):
            result = runner(command, timeout)
            if "-c:v" in command:
                calls.append(command)
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(self.files["quiet"]), "-map", "0:v:0", "-map", "0:a:0",
                    "-c:v", "copy", "-af", "volume=0.1", "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart", command[-1]],
                    check=True, capture_output=True, timeout=20)
            return result
        report = self.apply(run_subprocess_fn=replace_audio)
        self.assertEqual(1, len(calls))
        self.assertEqual("fail", report["normalization_status"])
        self.assertEqual("fail", report["remeasurement"]["status"])
        self.assertLess(report["remeasurement"]["measurements"]["metrics"]["integrated_lufs"]["value"], -30)
        self.assertFalse(report["candidate_usable"])

    def test_reencoded_video_is_rejected_even_when_dimensions_and_duration_match(self):
        def replace_video(command, timeout):
            result = runner(command, timeout)
            if "-c:v" in command:
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x36:r=30:d=6", "-i", str(self.files["quiet"]),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1", "-c:a", "aac", "-t", "6", command[-1]],
                    check=True, capture_output=True, timeout=20)
            return result
        report = self.apply(run_subprocess_fn=replace_video)
        self.assertEqual("fail", report["normalization_status"])
        self.assertTrue(any(c["evidence"].get("reason") == "video_packets_or_timing_changed" for c in report["checks"]))
        self.assertFalse(report["candidate_usable"])

    def test_stale_and_forged_candidate_reports_do_not_authorize_use(self):
        report = self.apply()
        candidate = normalize.validated_candidate(self.root, report)
        for changes in ({"candidate_usable": False}, {"upload_eligible": True}, {"status": "pass"},
                        {"candidate": {**report["candidate"], "path": "../outside.mp4"}}):
            bad = {**deepcopy(report), **changes}
            bad["report_digest"] = digest({key: value for key, value in bad.items() if key != "report_digest"})
            with self.assertRaises(normalize.NormalizationError):
                normalize.validated_candidate(self.root, bad)
        with candidate.open("ab") as stream:
            stream.write(b"candidate changed after review")
        with self.assertRaises(normalize.NormalizationError):
            normalize.validated_candidate(self.root, report)

    def test_storage_source_symlinks_and_deadlines_fail_before_candidate_use(self):
        with patch.object(normalize.shutil, "disk_usage", return_value=shutil._ntuple_diskusage(1, 1, 0)), patch.object(normalize, "_run") as tools:
            report = self.apply()
        self.assertEqual("fail", report["normalization_status"])
        tools.assert_not_called()
        with patch.object(normalize, "MAX_MEDIA_BYTES", 1):
            self.assertFalse(self.apply()["candidate_usable"])
        with patch.object(normalize, "_run", side_effect=subprocess.TimeoutExpired("fixture", 1)):
            self.assertFalse(self.apply()["candidate_usable"])
        source = self.root / "linked.mp4"
        source.symlink_to(self.files["quiet"])
        report = normalize.normalize_final_mix(self.root, source, run_subprocess_fn=runner)
        self.assertEqual("fail", report["normalization_status"])

    def test_opt_in_cli_is_stdlib_only_inactive_and_lease_protected(self):
        help_result = subprocess.run([sys.executable, "-S", str(CLI), "--help"], capture_output=True, text=True, timeout=10)
        self.assertEqual(0, help_result.returncode, help_result.stderr)
        command = [sys.executable, "-S", str(CLI), "--job-dir", str(self.root), "--source", "quiet.mp4"]
        with job_lock(self.root):
            busy = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(2, busy.returncode)
        self.assertEqual("normalization_job_busy", json.loads(busy.stdout)["error"])
        atomic_write_json(self.root / "status.json", {"status": "running"})
        active = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(2, active.returncode)
        self.assertFalse((self.root / "normalization.json").exists())
        atomic_write_json(self.root / "status.json", {"status": "completed"})
        completed = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertTrue(json.loads(completed.stdout)["candidate_usable"])
        self.assertEqual({"status": "completed"}, json.loads((self.root / "status.json").read_text()))


class NormalizationContractTest(unittest.TestCase):
    def test_policy_is_opt_in_not_server_delivery_or_upload_qualification(self):
        self.assertNotIn("normalize_final_mix", (ROOT / "video-factory/app/video_factory/server.py").read_text())
        from video_factory.upload_qc import QUALIFIED_PROFILES
        self.assertEqual({}, QUALIFIED_PROFILES)
        for trigger, names in STAGE_DOWNSTREAM_ARTIFACTS.items():
            self.assertIn("normalization.json", names, trigger)
            self.assertIn("normalization_deliverables.json", names, trigger)
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as temp:
            root = Path(temp)
            (root / "normalization.json").write_text("old pointer")
            (root / "normalization_deliverables.json").write_text("old deliverables pointer")
            (root / "normalizations").mkdir()
            review = root / "normalizations/prior-review.mp4"
            review.write_bytes(b"prior fixture")
            invalidate_downstream_for_change(root, "renderer")
            self.assertFalse((root / "normalization.json").exists())
            self.assertFalse((root / "normalization_deliverables.json").exists())
            self.assertEqual(b"prior fixture", review.read_bytes())

    def test_cli_deadline_kills_its_owned_subprocess_group(self):
        spec = importlib.util.spec_from_file_location("normalization_cli_fixture", CLI)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result = module.run_tool([sys.executable, "-c", "import time; time.sleep(20)"], .05)
        self.assertEqual(124, result.returncode)
        self.assertEqual("", result.stdout)


if __name__ == "__main__":
    unittest.main()
