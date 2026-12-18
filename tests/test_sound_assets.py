"""Original synthetic tones prove ducking/timing, never rights or speech quality."""
from array import array
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_mix_diagnostics import ROOT, runner, synthetic_media
from video_factory.stages import accents, sound, normalize
from video_factory.stages.timeline import build_timeline
from video_factory.providers.tts import aggregate_character_alignment, build_prepared_tts
from video_factory.stages.timeline import STAGE_DOWNSTREAM_ARTIFACTS, invalidate_downstream_for_change
from video_factory.state import atomic_write_json, digest, job_lock

CLI = ROOT / "scripts/mix_video_assets.py"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sound_fixture(root, *, narration_amplitude=.22):
    root = Path(root)
    (root / "assets").mkdir(parents=True, exist_ok=True)
    (root / "licenses").mkdir(exist_ok=True)
    narration = synthetic_media(root, "narration.mp4", f"if(between(t,1,3)+between(t,5,7),{narration_amplitude}*sin(2*PI*997*t),0)", duration=10)
    assets = []
    for name, role, frequency, duration, amplitude in (("bed", "music", 211, 10, .4), ("cue", "sfx", 2800, 1, .5)):
        path = root / "assets" / (name + ".wav")
        expression = f"{amplitude}*sin(2*PI*{frequency}*t)"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc='{expression}|{expression}':s=48000:d={duration}",
            "-c:a", "pcm_s16le", str(path)], check=True, capture_output=True, timeout=20)
        license_path = root / "licenses" / (name + ".txt")
        license_path.write_text("Original synthetic test signal. Fixture declaration only, not production rights certification.\n")
        assets.append({"id": name, "role": role, "path": f"assets/{name}.wav", "sha256": sha(path), "origin": "synthetic_fixture",
            "rights": {"license_id": "LicenseRef-Synthetic-Tests-Only", "license_path": f"licenses/{name}.txt", "license_sha256": sha(license_path),
                "rightsholder": "Synthetic fixture generator", "attribution": "Original synthetic test signal; not a licensed production asset",
                "usage_declaration": "Offline synthetic verification only", "review_status": "not_run"}})
    manifest = {"schema_version": 1, "manifest_version": sound.MANIFEST_VERSION, "mode": "offline_fixture",
        "narration": {"path": narration.name, "sha256": sha(narration), "content_declaration": "narration_only", "total_frames": 300},
        "assets": assets, "music": {"asset_id": "bed", "gain_db": -20}, "sfx": [
            {"asset_id": "cue", "start_frame": 240, "source_start_sample": 0, "duration_samples": 12000, "gain_db": -18}]}
    path = root / "sound_assets.json"
    atomic_write_json(path, manifest)
    return path, manifest


def decoded_pcm(path):
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-vn", "-ar", "48000", "-ac", "2",
        "-f", "f32le", "-acodec", "pcm_f32le", "-"], timeout=30)
    values = array("f", raw)
    if sys.byteorder != "little":
        values.byteswap()
    return values


def tone_amplitude(samples, frequency, start, end):
    first, last = round(start * 48000), round(end * 48000)
    left = samples[first * 2:last * 2:2]
    real = sum(value * math.cos(2 * math.pi * frequency * index / 48000) for index, value in enumerate(left))
    imag = sum(value * math.sin(2 * math.pi * frequency * index / 48000) for index, value in enumerate(left))
    return 2 * math.hypot(real, imag) / len(left)


def ducking_metrics(narration, candidate):
    original, mixed = decoded_pcm(narration), decoded_pcm(candidate)
    active = tone_amplitude(mixed, 211, 1.5, 2.5)
    recovered = tone_amplitude(mixed, 211, 3.8, 4.8)
    initial = tone_amplitude(mixed, 211, 0, .5)
    tail = tone_amplitude(mixed, 211, 9.7, 9.9)
    narration_change = 20 * math.log10(tone_amplitude(mixed, 997, 1.5, 2.5) / tone_amplitude(original, 997, 1.5, 2.5))
    cue = tone_amplitude(mixed, 2800, 8.05, 8.20)
    no_cue = max(tone_amplitude(mixed, 2800, 7.7, 7.9), tone_amplitude(mixed, 2800, 8.4, 8.6))
    return {"music_attenuation_db": 20 * math.log10(recovered / active), "music_recovery_change_db": 20 * math.log10(recovered / initial),
            "music_tail_change_db": 20 * math.log10(max(tail, 1e-12) / initial),
            "dry_narration_change_db": narration_change, "encoded_cue_contrast_db": 20 * math.log10(cue / max(no_cue, 1e-12))}


def filter_pcm(root, plan, info):
    manifest = plan["manifest"]
    ids = {asset["id"]: asset for asset in manifest["assets"]}
    command = ["ffmpeg", "-v", "error", "-i", str(Path(root) / manifest["narration"]["path"])]
    for item in [manifest["music"], *manifest["sfx"]]:
        if item is None:
            continue
        command += ["-f", "wav", "-i", str(Path(root) / ids[item["asset_id"]]["path"])]
    command += ["-filter_complex_threads", "1", "-filter_complex", sound.build_audio_filter(plan, info), "-map", "[out]", "-vn", "-f", "f32le", "-acodec", "pcm_f32le", "-"]
    values = array("f", subprocess.check_output(command, timeout=30))
    if sys.byteorder != "little":
        values.byteswap()
    return values


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Local FFmpeg required")
class SoundAssetsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix="sound-assets-fixture-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.shared.cleanup)
        cls.manifest_path, cls.manifest = sound_fixture(cls.shared.name)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="sound-assets-test-", dir="/tmp/opencode"))
        self.root = Path(self.temp) / "job_fixture"
        shutil.copytree(self.shared.name, self.root)
        self.path = self.root / self.manifest_path.name

    def write_manifest(self, value):
        atomic_write_json(self.path, value)

    def apply(self, **kwargs):
        return sound.mix_sound_assets(self.root, self.path, run_subprocess_fn=kwargs.pop("run_subprocess_fn", runner), **kwargs)

    def test_aligned_gestures_generate_quiet_music_free_comparison(self):
        section = dict(id="example", text="Browser checks data. Server sends data.",
                       key_points=["Browser", "Server"], duration_seconds=9.43)
        prep = build_prepared_tts([section])
        text = prep["sections"][0]["text"]
        section["normalized_alignment"] = aggregate_character_alignment(prep["sections"][0], {
            "characters": list(text), "character_start_times_seconds": [i*.17 for i in range(len(text))],
            "character_end_times_seconds": [(i+1)*.17 for i in range(len(text))]}, max_duration_seconds=9.43)
        timeline = build_timeline([section], prepared_tts=prep, cold_open=True)
        entry = timeline["sections"][0]
        timing = {k: timeline.get(k) for k in ("fps", "intro", "outro", "stinger", "total_duration_frames")}
        timing["sections"] = [entry]
        section.update(beats=entry["beat_anchors"], narration_cues=entry["narration_cues"])
        atomic_write_json(self.root / "props.json", dict(render_timing=timing, sections=[section]))
        atomic_write_json(self.root / "timeline.json", timeline)
        self.assertEqual(300, timeline["outro"]["start_frame"])
        self.path = accents.prepare_accents(self.root, "narration.mp4", runner)
        report = self.apply()
        self.assertEqual("pass", report["rendering_status"])
        plan = report["asset_plan"]
        self.assertIsNone(plan["manifest"]["music"])
        self.assertFalse(report["upload_eligible"])
        mixed = filter_pcm(self.root, plan, report["asset_info"])
        dry = decoded_pcm(self.root / "narration.mp4")
        self.assertEqual(2*480000, len(mixed))
        first = plan["manifest"]["sfx"][0]["start_frame"] * 1600 * 2
        self.assertLess(max(abs(x-y) for x,y in zip(mixed[:first], dry[:first])), 2e-6)
        peak = max(abs(mixed[i]-dry[i]) for i in range(first, first + 2*accents.SAMPLES))
        self.assertTrue(.01 < peak < .025)
        self.assertLess(abs(mixed[first+9600]-dry[first+9600]), 2e-6)

    def test_accents_skip_estimates_enforce_spacing_and_cover_later_chapters(self):
        section = {"timing_mode": "estimated", "end_frame": 5000, "narration_cues": [
            {"action": {"kind": "transfer", "frame": n}} for n in range(0, 4950, 10)]}
        self.assertFalse(accents.accent_cues({"sections": [section]}))
        section["timing_mode"] = "word_aligned"
        cues = accents.accent_cues({"sections": [section]})
        self.assertEqual(8, len(cues))
        self.assertGreater(cues[-1]["start_frame"], 4800)
        self.assertTrue(all(b["start_frame"] - a["start_frame"] >= 60 for a,b in zip(cues, cues[1:])))

    def test_valid_declarations_bind_bytes_but_do_not_clear_rights(self):
        plan = sound.read_asset_manifest(self.root, self.path)
        self.assertEqual(self.manifest, plan["manifest"])
        self.assertEqual(6, len(plan["bindings"]))
        operator = deepcopy(self.manifest)
        operator["mode"] = "operator_supplied"
        for asset in operator["assets"]:
            asset["origin"] = "operator_supplied"
            asset["rights"]["license_id"] = "CC0-1.0"
        self.write_manifest(operator)
        parsed = sound.read_asset_manifest(self.root, self.path)
        self.assertTrue(all(asset["rights"]["review_status"] == "not_run" for asset in parsed["manifest"]["assets"]))

    def test_invalid_identity_rights_paths_gains_and_timing_refuse_before_tools(self):
        mutations = (lambda m: m.update(api_key="fixture-not-authorized"), lambda m: m.update(schema_version=True),
            lambda m: m["assets"][0]["rights"].update(review_status="approved"), lambda m: m["assets"][0]["rights"].update(attribution=""),
            lambda m: m["assets"][0]["rights"].pop("license_id"), lambda m: m["assets"][0].update(path="https://example.invalid/music.wav"),
            lambda m: m["assets"][0].update(path="assets/../../outside.wav"), lambda m: m["assets"][0].update(sha256="0" * 64),
            lambda m: m["assets"][0]["rights"].update(license_path="/etc/passwd"), lambda m: m["assets"][1].update(id="bed"),
            lambda m: m["music"].update(gain_db=float("nan")), lambda m: m["music"].update(gain_db=True),
            lambda m: m["sfx"][0].update(start_frame=299), lambda m: m["sfx"][0].update(duration_samples=0),
            lambda m: m["sfx"].append(deepcopy(m["sfx"][0])), lambda m: m.update(sfx=[]))
        for mutate in mutations:
            data = deepcopy(self.manifest)
            mutate(data)
            # Deliberately malformed JSON constants must be rejected on read.
            self.path.write_text(json.dumps(data))
            with patch.object(sound, "_run") as tools:
                report = self.apply()
            self.assertEqual("fail", report["rendering_status"])
            self.assertFalse(report["candidate_usable"])
            tools.assert_not_called()

    def test_duplicate_keys_missing_empty_stale_or_symlink_license_refuse(self):
        self.path.write_text('{"schema_version":1,"schema_version":1}')
        with self.assertRaises(ValueError):
            sound.read_asset_manifest(self.root, self.path)
        self.write_manifest(self.manifest)
        license_path = self.root / "licenses/bed.txt"
        license_path.write_text("changed snapshot")
        self.assertEqual("fail", self.apply()["rendering_status"])
        data = deepcopy(self.manifest)
        license_path.write_bytes(b"")
        data["assets"][0]["rights"]["license_sha256"] = sha(license_path)
        self.write_manifest(data)
        self.assertEqual("fail", self.apply()["rendering_status"])
        license_path.unlink()
        license_path.symlink_to(self.root / "licenses/cue.txt")
        self.assertEqual("fail", self.apply()["rendering_status"])

    def test_mix_preserves_sources_video_and_unresolved_qualifications(self):
        plan = sound.read_asset_manifest(self.root, self.path)
        before = {name: sha(self.root / name) for name in plan["bindings"]}
        report = self.apply()
        self.assertEqual("pass", report["rendering_status"], report["checks"])
        self.assertEqual("pass", report["encoded_target_status"], report["encoded_measurement"])
        candidate = sound.validated_sound_artifact(self.root, report)
        self.assertTrue(report["candidate_usable"])
        self.assertEqual("unknown", report["status"])
        self.assertFalse(report["upload_eligible"])
        self.assertEqual(before, {name: sha(self.root / name) for name in before})
        self.assertEqual(normalize.video_manifest(self.root / "narration.mp4", runner, 30), normalize.video_manifest(candidate, runner, 30))
        self.assertTrue(all(row["status"] == "not_run" for row in report["checks"] if row["code"] not in sound.RENDER_CHECKS))
        self.assertFalse(any((self.root / name).exists() for name in ("quality.json", "audio_qc.json", "delivery.json", "upload_qc.json")))
        self.assertEqual(0o600, candidate.stat().st_mode & 0o777)

    def test_encoded_ducking_recovery_and_dry_narration_gain_are_measured(self):
        report = self.apply()
        candidate = sound.validated_sound_artifact(self.root, report)
        measured = ducking_metrics(self.root / "narration.mp4", candidate)
        self.assertGreaterEqual(measured["music_attenuation_db"], 8, measured)
        self.assertLess(abs(measured["music_recovery_change_db"]), 1.5, measured)
        self.assertLess(abs(measured["music_tail_change_db"]), .5, measured)
        self.assertLess(abs(measured["dry_narration_change_db"]), .5, measured)
        self.assertGreater(measured["encoded_cue_contrast_db"], 30, measured)

    def test_sfx_placement_matches_exact_pcm_samples_without_ducking_narration(self):
        report = self.apply()
        plan = report["asset_plan"]
        full = filter_pcm(self.root, plan, report["asset_info"])
        self.assertEqual(full, filter_pcm(self.root, plan, report["asset_info"]))
        music_only = deepcopy(plan)
        music_only["manifest"]["sfx"] = []
        music_only["manifest"]["assets"] = [music_only["manifest"]["assets"][0]]
        baseline = filter_pcm(self.root, music_only, report["asset_info"])
        self.assertEqual(48000 * 10 * 2, len(full))
        self.assertEqual(len(full), len(baseline))
        first, end = 240 * 1600 * 2, (240 * 1600 + 12000) * 2
        self.assertLess(max(abs(full[i] - baseline[i]) for i in range(first)), 2e-6)
        self.assertLess(max(abs(full[i] - baseline[i]) for i in range(end, len(full))), 2e-6)
        cue = decoded_pcm(self.root / "assets/cue.wav")
        gain = 10 ** (-18 / 20)
        self.assertLess(max(abs(full[first + i] - baseline[first + i] - cue[i] * gain) for i in range(end - first)), 2e-6)

    def test_asset_stream_short_bed_and_source_window_fail_without_implicit_loop(self):
        data = deepcopy(self.manifest)
        data["sfx"][0]["source_start_sample"] = 48000
        self.write_manifest(data)
        report = self.apply()
        self.assertTrue(any(row["evidence"].get("reason") == "sfx_source_window_outside_asset" for row in report["checks"]))
        self.write_manifest(self.manifest)
        bed = self.root / "assets/bed.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=1", "-c:a", "pcm_s16le", str(bed)], check=True, capture_output=True, timeout=20)
        data = deepcopy(self.manifest)
        data["assets"][0]["sha256"] = sha(bed)
        self.write_manifest(data)
        report = self.apply()
        self.assertTrue(any(row["evidence"].get("reason") == "music_bed_short_no_implicit_loop" for row in report["checks"]))
        self.assertFalse(report["candidate_usable"])

    def test_disguised_remote_playlist_is_rejected_by_forced_local_wav_parser(self):
        bed = self.root / "assets/bed.wav"
        bed.write_text("#EXTM3U\n#EXT-X-TARGETDURATION:6\nhttp://127.0.0.1:1/fixture-unreachable\n")
        data = deepcopy(self.manifest)
        data["assets"][0]["sha256"] = sha(bed)
        self.write_manifest(data)
        commands = []
        def observe(command, timeout):
            commands.append(command)
            return runner(command, timeout)
        report = self.apply(run_subprocess_fn=observe)
        self.assertEqual("fail", report["rendering_status"])
        wav_probe = next(cmd for cmd in commands if cmd[0] == "ffprobe" and "wav" in cmd)
        self.assertIn("file,pipe", wav_probe)
        self.assertEqual("wav", wav_probe[wav_probe.index("-f") + 1])
        self.assertFalse(any("-filter_complex" in cmd for cmd in commands))

    def test_changed_license_during_encode_refuses_new_output_preserves_previous_review(self):
        previous = self.apply()
        old = sound.validated_sound_artifact(self.root, previous)
        old_bytes = old.read_bytes()
        def mutate(command, timeout):
            result = runner(command, timeout)
            if "-filter_complex" in command:
                with (self.root / "licenses/bed.txt").open("a") as stream:
                    stream.write("fixture changed after encoding")
            return result
        report = self.apply(run_subprocess_fn=mutate)
        self.assertFalse(report["candidate_usable"])
        self.assertIsNone(report["mixed_artifact"])
        self.assertEqual(old_bytes, old.read_bytes())
        self.assertEqual([], list((self.root / report["attempt"]).glob("*.mp4")))

    def test_stale_manifest_asset_output_and_self_approved_reports_never_authorize_use(self):
        report = self.apply()
        artifact = sound.validated_sound_artifact(self.root, report)
        bad = deepcopy(report)
        bad["upload_eligible"] = True
        bad["report_digest"] = digest({key: value for key, value in bad.items() if key != "report_digest"})
        with self.assertRaises(ValueError):
            sound.validated_sound_artifact(self.root, bad)
        bad = deepcopy(report)
        next(row for row in bad["checks"] if row["code"] == "rights_clearance")["status"] = "pass"
        bad["report_digest"] = digest({key: value for key, value in bad.items() if key != "report_digest"})
        with self.assertRaises(ValueError):
            sound.validated_sound_artifact(self.root, bad)
        with artifact.open("ab") as stream:
            stream.write(b"changed fixture output")
        with self.assertRaises(ValueError):
            sound.validated_sound_artifact(self.root, report)
        changed = deepcopy(self.manifest)
        changed["music"]["gain_db"] = -24
        self.write_manifest(changed)
        with self.assertRaises(ValueError):
            sound.validated_sound_artifact(self.root, report)

    def test_encoder_failure_and_storage_floor_clean_only_unique_attempt(self):
        def fail(command, timeout):
            if "-filter_complex" in command:
                Path(command[-1]).write_bytes(b"partial fixture")
                return subprocess.CompletedProcess(command, 1, "", "fixture raw error must not persist")
            return runner(command, timeout)
        report = self.apply(run_subprocess_fn=fail)
        self.assertEqual("fail", report["rendering_status"])
        self.assertNotIn("fixture raw error", json.dumps(report))
        self.assertEqual([], list((self.root / report["attempt"]).glob("*.mp4")))
        with patch.object(sound.shutil, "disk_usage", return_value=shutil._ntuple_diskusage(1, 1, 0)), patch.object(sound, "_run") as tools:
            report = self.apply()
        tools.assert_not_called()
        self.assertFalse(report["candidate_usable"])

    def test_target_miss_retains_diagnostic_artifact_but_not_usable_candidate(self):
        folder = self.root / "hot_fixture"
        path, _ = sound_fixture(folder, narration_amplitude=.8)
        report = sound.mix_sound_assets(folder, path, run_subprocess_fn=runner)
        self.assertEqual("pass", report["rendering_status"], report["checks"])
        self.assertEqual("fail", report["encoded_target_status"])
        self.assertFalse(report["candidate_usable"])
        self.assertEqual("fail", report["status"])
        self.assertTrue(sound.validated_sound_artifact(folder, report, require_targets=False).exists())
        with self.assertRaises(ValueError):
            sound.validated_sound_artifact(folder, report)
        self.assertFalse((folder / "normalization.json").exists())

    def test_source_attribution_and_chapters_are_preserved_but_asset_credit_not_certified(self):
        metadata = self.root / "fixture-metadata.txt"
        metadata.write_text(";FFMETADATA1\ntitle=Narration fixture\ncopyright=Fixture owner\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=3000\ntitle=Fixture chapter\n")
        tagged = self.root / "tagged.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.root / "narration.mp4"), "-i", str(metadata), "-map", "0:v:0", "-map", "0:a:0",
            "-c", "copy", "-map_metadata", "1", "-map_chapters", "1", str(tagged)], check=True, capture_output=True, timeout=20)
        tagged.replace(self.root / "narration.mp4")
        data = deepcopy(self.manifest)
        data["narration"]["sha256"] = sha(self.root / "narration.mp4")
        self.write_manifest(data)
        report = self.apply()
        candidate = sound.validated_sound_artifact(self.root, report)
        output = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format_tags=title,copyright:chapter_tags=title", "-of", "json", str(candidate)], text=True, timeout=20))
        self.assertEqual({"title": "Narration fixture", "copyright": "Fixture owner"}, output["format"]["tags"])
        self.assertEqual("Fixture chapter", output["chapters"][0]["tags"]["title"])
        self.assertEqual("not_run", next(row["status"] for row in report["checks"] if row["code"] == "attribution_delivery"))

    def test_declarations_never_become_filter_instructions(self):
        data = deepcopy(self.manifest)
        data["assets"][0]["rights"]["attribution"] = "Fixture credit [out]; volume=99; not filter code"
        self.write_manifest(data)
        report = self.apply()
        self.assertEqual("pass", report["rendering_status"])
        self.assertNotIn("volume=99", report["audio_filter"])
        self.assertFalse(report["upload_eligible"])
        self.assertEqual("not_run", next(row["status"] for row in report["checks"] if row["code"] == "rights_clearance"))

    def test_missing_tools_and_partial_success_progress_cannot_pass(self):
        with patch.object(sound, "_run", side_effect=FileNotFoundError):
            report = self.apply()
        self.assertEqual("fail", report["rendering_status"])
        def partial(command, timeout):
            result = runner(command, timeout)
            if "-filter_complex" in command:
                result.stdout = "out_time_us=1000000\nprogress=end\n"
            return result
        report = self.apply(run_subprocess_fn=partial)
        self.assertFalse(report["candidate_usable"])
        self.assertIsNone(report["mixed_artifact"])
        self.assertEqual([], list((self.root / report["attempt"]).glob("*.mp4")))

    def test_inactive_lease_protected_stdlib_cli_and_no_default_adoption(self):
        command = [sys.executable, "-S", str(CLI), "--job-dir", str(self.root), "--manifest", self.path.name]
        with job_lock(self.root):
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual("sound_mix_job_busy", json.loads(result.stdout)["error"])
        atomic_write_json(self.root / "status.json", {"status": "running"})
        self.assertEqual(2, subprocess.run(command, capture_output=True, text=True, timeout=10).returncode)
        atomic_write_json(self.root / "status.json", {"status": "completed"})
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual("not_run", json.loads(result.stdout)["rights_clearance"])
        self.assertEqual({"status": "completed"}, json.loads((self.root / "status.json").read_text()))
        self.assertNotIn("mix_sound_assets", (ROOT / "video-factory/app/video_factory/server.py").read_text())


class SoundPolicyTest(unittest.TestCase):
    def test_pointer_invalidation_never_deletes_previous_sound_artifacts(self):
        for trigger, names in STAGE_DOWNSTREAM_ARTIFACTS.items():
            self.assertIn("sound_mix.json", names, trigger)
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as temp:
            root = Path(temp)
            (root / "sound_mix.json").write_text("old pointer")
            (root / "sound_mixes").mkdir()
            previous = root / "sound_mixes/prior-review.mp4"
            previous.write_bytes(b"prior fixture")
            invalidate_downstream_for_change(root, "renderer")
            self.assertFalse((root / "sound_mix.json").exists())
            self.assertEqual(b"prior fixture", previous.read_bytes())


if __name__ == "__main__":
    unittest.main()
