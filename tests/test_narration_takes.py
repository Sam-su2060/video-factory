"""Pace decisions and own-take repairs. Recognizer output and audio are fixtures here."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_factory.stages.local_alignment import speech_check
from video_factory.stages.takes import MAX_PACE_CORRECTIONS, MAX_WPM, MIN_WPM, NORMAL_WPM, own_take_parts, pace_decision
from test_video_style_server import load_server_module

SECTION = ("Acme scored higher than every rival on 4 out of 5 voice benchmarks. Fewer misheard steps mean less backtracking. "
           "Acme also added 15 new multilingual voices. That brings the total to 41.")


class NumberCheck(unittest.TestCase):
    def test_teen_heard_as_ten_is_separate_from_spelling_differences(self):
        wrong = speech_check(SECTION, "acme scored on four out of five added fifty new voices total to forty one")
        self.assertEqual(["15"], wrong["misheard_numbers"])
        spelling = speech_check("GPT Live 1.2 listens.", "gpt live one listens")
        self.assertEqual("review", spelling["status"])
        self.assertEqual([], spelling["misheard_numbers"])

    def test_repeated_value_must_be_heard_as_often_as_it_is_spoken(self):
        self.assertEqual(["15"], speech_check("Add 15 voices. Then 15 more.", "add fifteen voices then fifty more")["misheard_numbers"])


class OwnTake(unittest.TestCase):
    def test_only_the_affected_sentence_is_separated_and_no_word_changes(self):
        parts = own_take_parts(SECTION, ["15"])
        self.assertEqual("Acme also added 15 new multilingual voices.", parts[1])
        self.assertEqual(3, len(parts))
        self.assertEqual(SECTION, " ".join(parts))

    def test_spelled_numbers_decimals_and_single_sentences(self):
        self.assertEqual("It adds fifteen voices.", own_take_parts("Version 1.2 is out. It adds fifteen voices. Try it.", ["15"])[1])
        self.assertEqual([], own_take_parts("It adds 15 voices.", ["15"]))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
    def test_parts_join_into_one_decodable_take_that_claims_the_full_text(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "section_0.mp3"

            def synthesize(text, piece):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=300:duration=1",
                                "-ar", "24000", str(piece)], check=True)
                return server.speech_result(text, piece, provider="kokoro", model="kokoro-v1.0", voice="am_liam",
                                            settings={"response_format": "mp3", "speed": .9})

            parts = own_take_parts(SECTION, ["15"])
            speech = server._synthesize_parts(parts, path, synthesize)
            server.validate_speech_result(speech, SECTION, path)
            seconds = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                           check=True, capture_output=True, text=True).stdout)
            self.assertAlmostEqual(3.3, seconds, delta=.15)
            self.assertEqual([path], list(Path(folder).iterdir()))


class Pace(unittest.TestCase):
    def settle(self, curve, words, target, pause=7):
        samples, factor = [], 1.0
        for _ in range(6):
            wpm = curve(factor)
            samples.append((factor, wpm))
            spoken = 60 * words / wpm
            following = pace_decision(samples, words, spoken, spoken + pause, target)
            if following is None:
                return wpm, spoken + pause, len(samples) - 1
            factor = following
        self.fail("pace never settled")

    def test_measured_voices_settle_in_range_within_two_corrections(self):
        def measured(points):
            points = sorted(points)

            def curve(x):
                pairs = list(zip(points, points[1:]))
                (a, u), (b, v) = next((p for p in pairs if x <= p[1][0]), pairs[-1])
                return u + (x - a) * (v - u) / (b - a)
            return curve
        voices = {"pilot_payment": [(.729, 134.3), (.797, 143.6), (1, 188.7), (1.2, 215)],
                  "pilot_wifi": [(.75, 133.7), (.82, 151.8), (1, 184.7), (1.2, 210)],
                  "am_liam": [(.75, 128.1), (.8, 145), (.85, 161.2), (.9, 167.7), (1, 176.5), (1.1, 184.3)],
                  "am_michael": [(.85, 117.8), (1, 133), (1.1, 141), (1.3, 157)],
                  "af_heart": [(.85, 130.2), (1, 146.2), (1.1, 153.5)]}
        for voice, points in voices.items():
            for words in (355, 374, 390):
                wpm, seconds, corrections = self.settle(measured(points), words, 150)
                with self.subTest(voice=voice, words=words, wpm=wpm, seconds=seconds):
                    self.assertTrue(MIN_WPM <= wpm <= MAX_WPM)
                    self.assertLessEqual(corrections, MAX_PACE_CORRECTIONS)

    def test_slow_edge_take_is_corrected_toward_normal(self):
        # job_0252963a: 1.0 read 201.8 words/min, 0.793 read 152.6, on target length.
        following = pace_decision([(1.0, 201.8), (0.793, 152.6)], 438, 172.2, 179, 180)
        self.assertIsNotNone(following)
        self.assertTrue(0.8 < following < 0.86)
        self.assertIsNone(pace_decision([(1.0, 201.8), (0.82, 159.0)], 438, 165.3, 172, 180))

    def test_good_first_take_is_kept_and_length_never_forces_an_unnatural_pace(self):
        self.assertIsNone(pace_decision([(1.0, 160)], 395, 148, 154, 150))
        # A short script is not slowed down to fill its target.
        wpm, _, _ = self.settle(lambda x: 190 * x, 300, 180)
        self.assertGreaterEqual(wpm, NORMAL_WPM - 3)
        # Far too few words: stay at the slow end of the natural range and leave the length for review.
        wpm, seconds, _ = self.settle(lambda x: 155 * x ** .65, 200, 150)
        self.assertGreaterEqual(wpm, MIN_WPM)
        self.assertLess(seconds, 142)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
class PipelineRetakes(unittest.TestCase):
    """Real audio stages with generated tones. Stops before rendering."""

    def test_pace_is_corrected_and_only_the_misread_section_is_retaken(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as folder:
            job = Path(folder) / "job_aaaa2222"
            job.mkdir()
            second = "The total is measured again here for everyone listening today. It adds 15 new voices for people everywhere. That completes the list of changes this month."
            first = " ".join(["Controllers compare the desired state with the observed state."] * 3)
            sections = [{"id": f"s{i}", "section_title": f"Part {i}", "visual_hint": "concept", "duration_seconds": 10,
                         "key_points": ["Desired state", "Observed state"], "text": text} for i, text in enumerate((first, second))]
            (job / "script.json").write_text(json.dumps({"title": "Voices", "sections": sections}))
            (job / "request.json").write_text(json.dumps({"topic": "Voices", "duration_minutes": 0.4, "tts_speed": 1.0}))
            calls, listens = [], []

            def synthesize(text, path, speed=1.0, voice=""):
                calls.append((text, speed))
                seconds = len(text.split()) * 60 / (185 * speed)
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=220:duration={seconds}",
                                "-ar", "24000", str(path)], check=True)
                return server.speech_result(text, path, provider="kokoro", model="kokoro-v1.0", voice="am_liam",
                                            settings={"response_format": "mp3", "speed": speed})

            def align(sections, prepared, audio_dir, *, home, runner, language, only=None):
                listens.append(only)
                heard = [prepared[0]["text"], prepared[1]["text"] if only else prepared[1]["text"].replace("15", "fifty")]
                return {"sections": [{"id": s["id"], "status": "estimated", "speech_check": speech_check(p["text"], h)}
                                     for s, p, h in zip(sections, prepared, heard)]}

            def stop(*args, **kwargs):
                raise RuntimeError("stop before render")

            environment = {"VIDEO_FACTORY_ALIGNER_HOME": folder}
            with patch.dict(server.os.environ, environment), \
                 patch.object(server, "TTS_PROVIDER", "kokoro"), patch.object(server, "KOKORO_TTS_URL", "http://fixture"), \
                 patch.object(server, "REMOTION_DIR", Path(folder) / "remotion"), \
                 patch.object(server, "synthesize_kokoro_tts", new=synthesize), patch.object(server, "align_sections", new=align), \
                 patch.object(server, "_llm_seo_overrides", new=lambda *a, **k: {}), patch.object(server, "run_command", new=stop), \
                 patch.object(server, "precompute_shiki_tokens_for_sections", new=lambda *a, **k: []), \
                 patch.object(server, "precompute_elk_layouts_for_sections", new=lambda *a, **k: []):
                for name in ("VIDEO_FACTORY_NARRATION_WPS", "VIDEO_FACTORY_TTS_SPEED_MULTIPLIER"):
                    server.os.environ.pop(name, None)
                server.run_pipeline(job.name, job, "Voices", 0.4, "")
                self.assertIn("stop before render", json.loads((job / "status.json").read_text())["error"])
                takes = json.loads((job / "narration_takes.json").read_text())
                report = json.loads((job / "local_alignment.json").read_text())
                provenance = json.loads((job / "speech_provenance.json").read_text())
                props = json.loads((job / "props.json").read_text())
                first_run = len(calls)
                # A requeue reuses the corrected audio, including the joined take.
                server.run_pipeline(job.name, job, "Voices", 0.4, "")

            self.assertTrue(MIN_WPM <= takes["pace"][-1]["words_per_minute"] <= MAX_WPM, takes)
            self.assertLess(takes["speed_factor"], 1)
            self.assertEqual([None, {1}], listens[:2])
            self.assertIn("It adds 15 new voices for people everywhere.", [text for text, _ in calls])
            self.assertEqual({"first_take": ["15"], "retaken": True, "status": "repaired"}, report["sections"][1]["number_check"])
            self.assertNotIn("number_check", report["sections"][0])
            self.assertEqual("byte_bound", provenance["provenance_status"])
            self.assertAlmostEqual(props["sections"][0]["duration_seconds"], props["sections"][1]["start_time"], delta=.02)
            self.assertTrue(all(" ".join(text.split()) in second for text, _ in calls[first_run:]))


class PacePolicy(unittest.TestCase):
    def test_only_unset_or_normal_speed_on_kokoro_is_measured(self):
        server = load_server_module()
        with patch.dict(server.os.environ, {}, clear=False):
            for name in ("VIDEO_FACTORY_NARRATION_WPS", "VIDEO_FACTORY_TTS_SPEED_MULTIPLIER"):
                server.os.environ.pop(name, None)
            self.assertTrue(server._normal_pace("kokoro", 1.0))
            self.assertTrue(server._normal_pace("kokoro", None))
            self.assertFalse(server._normal_pace("kokoro", 1.1))
            self.assertFalse(server._normal_pace("openai", 1.0))
            server.os.environ["VIDEO_FACTORY_TTS_SPEED_MULTIPLIER"] = "1.1"
            self.assertFalse(server._normal_pace("kokoro", None))


if __name__ == "__main__":
    unittest.main()
