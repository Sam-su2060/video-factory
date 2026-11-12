"""Offline G1d combined export/mix/metadata pass parity unit tests."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import run_export_parity_trial as parity
from test_mix_diagnostics import ROOT, runner, synthetic_media
from test_sound_assets import sha, sound_fixture
from video_factory.stages import normalize
from video_factory.state import digest


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Local FFmpeg/ffprobe required")
class ExportParityTrialTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix="export-parity-fixture-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.shared.cleanup)
        shared_root = Path(cls.shared.name)
        cls.manifest_path, cls.manifest = sound_fixture(shared_root, narration_amplitude=0.11)
        cls.derivative = synthetic_media(shared_root, "output_compressed.mp4", "0.05*sin(2*PI*440*t)", duration=10)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="export-parity-test-", dir="/tmp/opencode"))
        self.root = Path(self.temp) / "job_fixture"
        shutil.copytree(self.shared.name, self.root)
        self.path = self.root / self.manifest_path.name
        self.selected = self.root / self.derivative.name
        self.meta = parity.default_metadata_spec()

    def apply(self, *, export_mode="stream_copy", metadata_spec=None, selected_output="default", **kwargs):
        chosen_selected = self.selected if selected_output == "default" else selected_output
        return parity.run_combined_export_trial(
            self.root,
            self.path,
            deepcopy(self.meta if metadata_spec is None else metadata_spec),
            export_mode=export_mode,
            selected_output=chosen_selected,
            run_subprocess_fn=kwargs.pop("run_subprocess_fn", runner),
            **kwargs,
        )

    def test_stream_copy_combined_pass_proves_source_faststart_loudness_video_and_metadata_parity(self):
        before = {p.name: sha(p) for p in self.root.rglob("*") if p.is_file()}
        report = self.apply(export_mode="stream_copy")
        self.assertEqual("pass", report["parity_status"], report["checks"])
        self.assertTrue(report["candidate_usable"])
        self.assertEqual("unknown", report["status"])
        self.assertTrue(report["advisory_only"])
        self.assertFalse(report["upload_eligible"])
        self.assertFalse(report["production_adoption"])
        self.assertIsNone(report["recommendation"])
        candidate = parity.validated_combined_candidate(self.root, report)
        self.assertTrue(candidate.exists())
        self.assertEqual(0o600, candidate.stat().st_mode & 0o777)
        self.assertEqual("narration.mp4", report["source"]["selected"])
        self.assertTrue(report["source"]["original_selected_over_derivative"])
        self.assertEqual(1, report["combined_candidate"]["mp4_write_passes"])
        self.assertEqual(3, report["sequential_reference"]["mp4_write_passes"])
        self.assertEqual(2, report["parity"]["mp4_write_passes_saved"])
        self.assertEqual(1, report["parity"]["lossy_aac_generations_saved"])
        self.assertTrue(report["parity"]["faststart_both"])
        self.assertTrue(report["parity"]["video_packet_sha256_equal"])
        self.assertEqual(1.0, report["parity"]["video_ssim_all"])
        self.assertLessEqual(report["parity"]["lufs_delta_lu"], parity.POLICY["lufs_parity_tolerance_lu"])
        self.assertLessEqual(report["parity"]["true_peak_delta_dbtp"], parity.POLICY["true_peak_parity_tolerance_dbtp"])
        self.assertLessEqual(report["parity"]["pcm_rms_combined_vs_sequential"], parity.POLICY["pcm_rms_parity_max"])
        self.assertLessEqual(report["parity"]["pcm_rms_combined_vs_unencoded_ref"], parity.POLICY["pcm_rms_parity_max"])
        self.assertTrue(report["parity"]["metadata_and_chapters_equal"])
        self.assertEqual(
            normalize.video_manifest(self.root / "narration.mp4", runner, 30),
            normalize.video_manifest(candidate, runner, 30),
        )
        for name, expected_sha in before.items():
            self.assertEqual(expected_sha, sha(next(p for p in self.root.rglob(name) if p.is_file())))
        self.assertFalse(any((self.root / name).exists() for name in ("audio_qc.json", "delivery.json", "upload_qc.json", "quality.json")))

    def test_video_encode_combined_pass_proves_libx264_packet_and_ssim_parity(self):
        report = self.apply(export_mode="video_encode")
        self.assertEqual("pass", report["parity_status"], report["checks"])
        candidate = parity.validated_combined_candidate(self.root, report)
        seq_path = self.root / report["sequential_reference"]["path"]
        self.assertEqual(
            normalize.video_manifest(seq_path, runner, 30),
            normalize.video_manifest(candidate, runner, 30),
        )
        self.assertEqual(1.0, report["parity"]["video_ssim_all"])
        self.assertTrue(report["parity"]["faststart_both"])
        self.assertTrue(report["parity"]["metadata_and_chapters_equal"])

    def test_separate_analysis_pass_is_required_and_single_pass_counterfactual_drifts(self):
        report = self.apply(export_mode="stream_copy")
        self.assertEqual("linear", report["combined_candidate"]["actual_mode"])
        self.assertLess(report["separate_analysis"]["input_integrated_lufs"], -20.0)
        counterfactual = report["single_pass_counterfactual"]
        self.assertEqual("dynamic", counterfactual["actual_mode"])
        self.assertEqual("fail", counterfactual["encoded_status"])
        self.assertLess(counterfactual["integrated_lufs"], -15.0)
        self.assertTrue(counterfactual["target_miss_or_dynamic_drift"])

    def test_mp4_atom_inspector_detects_non_faststart_and_corrupt_boxes(self):
        no_faststart = self.root / "no_faststart.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(self.root / "narration.mp4"), "-c", "copy", str(no_faststart)],
            check=True,
            capture_output=True,
            timeout=20,
        )
        info = parity.inspect_mp4_atoms(no_faststart)
        self.assertFalse(info["faststart"])
        self.assertGreater(info["moov_offset"], info["mdat_offset"])
        with self.assertRaisesRegex(parity.ExportParityError, "mp4_moov_after_mdat_not_faststart"):
            parity.require_faststart(no_faststart)

        corrupt = self.root / "corrupt.mp4"
        corrupt.write_bytes(b"\x00\x00\x00\x04ftypisom0000")
        with self.assertRaisesRegex(parity.ExportParityError, "corrupt_mp4_box_bounds"):
            parity.inspect_mp4_atoms(corrupt)

    def test_mp4_atom_inspector_supports_64bit_largesize_header(self):
        path = self.root / "largesize.mp4"
        ftyp = struct.pack(">I4s8s", 16, b"ftyp", b"isom0000")
        moov = struct.pack(">I4s8s", 16, b"moov", b"01234567")
        mdat = struct.pack(">I4sQ8s", 1, b"mdat", 24, b"payload!")
        path.write_bytes(ftyp + moov + mdat)
        info = parity.require_faststart(path)
        self.assertTrue(info["faststart"])
        self.assertEqual(["ftyp", "moov", "mdat"], info["order"])
        self.assertEqual(16, info["moov_offset"])
        self.assertEqual(32, info["mdat_offset"])

    def test_mp4_atom_inspector_rejects_missing_ftyp_duplicate_moov_and_truncated_headers(self):
        cases = [
            (b"short", "invalid_mp4_size"),
            (struct.pack(">I4s8s", 16, b"moov", b"01234567") + struct.pack(">I4s8s", 16, b"mdat", b"01234567"), "missing_ftyp_header"),
            (
                struct.pack(">I4s8s", 16, b"ftyp", b"01234567")
                + struct.pack(">I4s8s", 16, b"moov", b"01234567")
                + struct.pack(">I4s8s", 16, b"moov", b"01234567")
                + struct.pack(">I4s8s", 16, b"mdat", b"01234567"),
                "ambiguous_or_missing_moov_mdat",
            ),
            (struct.pack(">I4s8s", 16, b"ftyp", b"01234567") + b"1234", "truncated_mp4_box_header"),
            (struct.pack(">I4s8s", 16, b"ftyp", b"01234567") + struct.pack(">I4s4s", 1, b"mdat", b"short"), "truncated_mp4_largesize_header"),
            (struct.pack(">I4s8s", 16, b"f\xffyp", b"01234567") + struct.pack(">I4s8s", 16, b"mdat", b"01234567"), "non_ascii_mp4_box_type"),
        ]
        for index, (payload, expected_code) in enumerate(cases):
            target = self.root / f"bad_atoms_{index}.mp4"
            target.write_bytes(payload)
            with self.assertRaisesRegex(parity.ExportParityError, expected_code):
                parity.inspect_mp4_atoms(target)

    def test_metadata_validation_and_ffmetadata_escaping_reject_unsafe_or_disjoint_chapters(self):
        spec = deepcopy(self.meta)
        spec["title"] = "Title = A; Part #1 \\ Demo"
        text, validated = parity.format_ffmetadata(spec, 10.0)
        self.assertIn(r"title=Title \= A\; Part \#1 \\ Demo", text)
        self.assertEqual(3, len(validated["chapters"]))

        bad_specs = [
            "not-a-dict",
            {"title": "only title"},
            {**deepcopy(self.meta), "title": "Bad\x00Title"},
            {**deepcopy(self.meta), "description": ""},
            {**deepcopy(self.meta), "comment": "x" * 201},
            {**deepcopy(self.meta), "copyright": "Bad\nCopyright"},
            {**deepcopy(self.meta), "chapters": []},
            {**deepcopy(self.meta), "chapters": [{"start_ms": True, "end_ms": 10000, "title": "BoolStart"}]},
            {**deepcopy(self.meta), "chapters": [{"start_ms": 0, "end_ms": 5000, "title": "Incomplete"}]},
            {
                **deepcopy(self.meta),
                "chapters": [
                    {"start_ms": 0, "end_ms": 4000, "title": "One"},
                    {"start_ms": 3500, "end_ms": 10000, "title": "Overlapping"},
                ],
            },
        ]
        for bad in bad_specs:
            with self.assertRaises(parity.ExportParityError):
                parity.format_ffmetadata(bad, 10.0)

    def test_source_selection_rejects_symlinks_outside_paths_and_prefers_original_over_derivative(self):
        chosen = parity.select_export_source(self.root, self.root / "narration.mp4", self.selected)
        self.assertEqual(self.root / "narration.mp4", chosen)
        symlink_source = self.root / "symlink.mp4"
        symlink_source.symlink_to(self.root / "narration.mp4")
        with self.assertRaisesRegex(parity.ExportParityError, "unsafe_original_export_source"):
            parity.select_export_source(self.root, symlink_source, self.selected)
        outside = Path(self.temp) / "outside.mp4"
        shutil.copyfile(self.root / "narration.mp4", outside)
        with self.assertRaisesRegex(parity.ExportParityError, "unsafe_original_export_source"):
            parity.select_export_source(self.root, outside, self.selected)
        with self.assertRaisesRegex(parity.ExportParityError, "unsafe_selected_delivery_source"):
            parity.select_export_source(self.root, self.root / "narration.mp4", outside)

    def test_input_mutation_during_encode_refuses_candidate_and_preserves_prior_attempt(self):
        previous = self.apply()
        prev_candidate = parity.validated_combined_candidate(self.root, previous)
        prev_bytes = prev_candidate.read_bytes()

        def mutate_on_combined(command, timeout):
            result = runner(command, timeout)
            if command[0] == "ffmpeg" and "-n" in command and str(command[-1]).endswith("combined.part.mp4"):
                with (self.root / "licenses/bed.txt").open("ab") as stream:
                    stream.write(b"mutated during combined pass\n")
            return result

        report = self.apply(run_subprocess_fn=mutate_on_combined)
        self.assertEqual("fail", report["parity_status"])
        self.assertFalse(report["candidate_usable"])
        self.assertIsNone(report["combined_candidate"])
        self.assertEqual(prev_bytes, prev_candidate.read_bytes())
        self.assertFalse((self.root / report["attempt"] / "combined.part.mp4").exists())

    def test_reencoded_video_in_stream_copy_mode_is_rejected(self):
        def replace_video(command, timeout):
            result = runner(command, timeout)
            if command[0] == "ffmpeg" and "-n" in command and str(command[-1]).endswith("combined.part.mp4"):
                subprocess.run(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        "color=c=darkred:s=64x36:r=30:d=10",
                        "-i",
                        str(self.root / "narration.mp4"),
                        "-map",
                        "0:v:0",
                        "-map",
                        "1:a:0",
                        "-c:v",
                        "libx264",
                        "-preset",
                        "ultrafast",
                        "-threads",
                        "1",
                        "-c:a",
                        "copy",
                        "-movflags",
                        "+faststart",
                        command[-1],
                    ],
                    check=True,
                    capture_output=True,
                    timeout=20,
                )
            return result

        report = self.apply(run_subprocess_fn=replace_video)
        self.assertEqual("fail", report["parity_status"])
        self.assertFalse(report["candidate_usable"])
        self.assertTrue(any(row["evidence"].get("reason") == "stream_copy_video_packets_changed" for row in report["checks"]))

    def test_non_faststart_output_is_rejected_at_faststart_parity(self):
        def strip_faststart(command, timeout):
            if command[0] == "ffmpeg" and "-n" in command and str(command[-1]).endswith("combined.part.mp4"):
                modified = []
                skip_next = False
                for token in command:
                    if skip_next:
                        skip_next = False
                        continue
                    if token == "-movflags":
                        skip_next = True
                        continue
                    modified.append(token)
                return runner(modified, timeout)
            return runner(command, timeout)

        report = self.apply(run_subprocess_fn=strip_faststart)
        self.assertEqual("fail", report["parity_status"])
        self.assertFalse(report["candidate_usable"])
        self.assertTrue(
            any(row["evidence"].get("reason") == "mp4_moov_after_mdat_not_faststart" for row in report["checks"]),
            report["checks"],
        )

    def test_incomplete_combined_encode_progress_refuses(self):
        def short_progress(command, timeout):
            if command[0] == "ffmpeg" and "-n" in command and str(command[-1]).endswith("combined.part.mp4"):
                return subprocess.CompletedProcess(command, 0, "out_time_us=1000000\nprogress=end\n", "")
            return runner(command, timeout)

        report = self.apply(run_subprocess_fn=short_progress)
        self.assertEqual("fail", report["parity_status"])
        self.assertFalse(report["candidate_usable"])
        self.assertTrue(any(row["evidence"].get("reason") == "incomplete_combined_encode" for row in report["checks"]))

    def test_encoded_loudness_target_miss_is_rejected_without_retry(self):
        calls = []

        def replace_with_quiet_audio(command, timeout):
            result = runner(command, timeout)
            if command[0] == "ffmpeg" and "-n" in command and str(command[-1]).endswith("combined.part.mp4"):
                calls.append(command)
                subprocess.run(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-y",
                        "-i",
                        str(self.root / "narration.mp4"),
                        "-map",
                        "0:v:0",
                        "-map",
                        "0:a:0",
                        "-c:v",
                        "copy",
                        "-af",
                        "volume=0.05",
                        "-c:a",
                        "aac",
                        "-ar",
                        "48000",
                        "-movflags",
                        "+faststart",
                        command[-1],
                    ],
                    check=True,
                    capture_output=True,
                    timeout=20,
                )
            return result

        report = self.apply(run_subprocess_fn=replace_with_quiet_audio)
        self.assertEqual(1, len(calls))
        self.assertEqual("fail", report["parity_status"])
        self.assertFalse(report["candidate_usable"])
        self.assertTrue(any(row["evidence"].get("reason") == "encoded_loudness_target_not_pass" for row in report["checks"]))

    def test_metadata_or_chapter_tampering_on_combined_output_is_rejected(self):
        def strip_metadata(command, timeout):
            if command[0] == "ffmpeg" and "-n" in command and str(command[-1]).endswith("combined.part.mp4"):
                modified = []
                skip_next = False
                for token in command:
                    if skip_next:
                        skip_next = False
                        continue
                    if token in ("-map_metadata", "-map_chapters"):
                        skip_next = True
                        continue
                    modified.append(token)
                return runner(modified, timeout)
            return runner(command, timeout)

        report = self.apply(run_subprocess_fn=strip_metadata)
        self.assertEqual("fail", report["parity_status"])
        self.assertFalse(report["candidate_usable"])
        self.assertTrue(any(row["evidence"].get("reason") == "metadata_or_chapter_parity_mismatch" for row in report["checks"]))

    def test_unsafe_job_dir_or_symlink_trial_directory_refuses(self):
        symlink_job = Path(self.temp) / "symlink_job"
        symlink_job.symlink_to(self.root)
        with self.assertRaisesRegex(parity.ExportParityError, "unsafe_export_parity_job"):
            parity.run_combined_export_trial(symlink_job, self.path, self.meta, run_subprocess_fn=runner)

        trials_dir = self.root / "export_parity_trials"
        trials_dir.symlink_to(self.temp)
        with self.assertRaisesRegex(parity.ExportParityError, "unsafe_export_parity_directory"):
            self.apply()

    def test_forged_or_stale_parity_reports_do_not_validate(self):
        report = self.apply()
        candidate = parity.validated_combined_candidate(self.root, report)
        for changes in (
            {"candidate_usable": False},
            {"upload_eligible": True},
            {"production_adoption": True},
            {"recommendation": "combine_in_production"},
            {"status": "pass"},
            {"combined_candidate": {**report["combined_candidate"], "path": "../outside.mp4"}},
        ):
            forged = {**deepcopy(report), **changes}
            forged["report_digest"] = digest({key: value for key, value in forged.items() if key != "report_digest"})
            with self.assertRaises(parity.ExportParityError):
                parity.validated_combined_candidate(self.root, forged)
        with candidate.open("ab") as stream:
            stream.write(b"tampered after parity verification")
        with self.assertRaises(parity.ExportParityError):
            parity.validated_combined_candidate(self.root, report)

    def test_storage_floor_and_unsupported_mode_fail_before_tools(self):
        with (
            patch.object(parity.shutil, "disk_usage", return_value=shutil._ntuple_diskusage(1, 1, 0)),
            patch.object(parity, "_run") as tools,
        ):
            report = self.apply()
        self.assertEqual("fail", report["parity_status"])
        tools.assert_not_called()

        with patch.object(parity, "_run") as tools:
            bad_mode = self.apply(export_mode="invalid_mode")
        self.assertEqual("fail", bad_mode["parity_status"])
        tools.assert_not_called()

    def test_cli_requires_immutable_sha256_image_digest(self):
        for bad_image in ("latest", "localhost/video-factory:latest", "sha256:short"):
            proc = subprocess.run(
                [sys.executable, str(ROOT / "tests/run_export_parity_trial.py"), "--image", bad_image],
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertNotEqual(0, proc.returncode)
            self.assertIn("Immutable existing development image required", proc.stderr)

    def test_production_and_prior_g1_sources_remain_untouched(self):
        self.assertNotIn("run_combined_export_trial", (ROOT / "video-factory/app/video_factory/server.py").read_text())
        from video_factory.upload_qc import QUALIFIED_PROFILES
        self.assertEqual({}, QUALIFIED_PROFILES)


if __name__ == "__main__":
    unittest.main()
