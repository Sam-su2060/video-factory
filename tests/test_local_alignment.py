"""Offline validation of the optional worker boundary."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "video-factory/app"))
from video_factory.providers.tts import build_prepared_tts, build_aligned_subtitle_cues
from video_factory.stages.local_alignment import align_sections
from video_factory.stages.timeline import build_timeline


class AlignmentTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        python = self.root / "align-env/bin/python"
        python.parent.mkdir(parents=True)
        python.touch()
        self.sections = [dict(id=key, text="Browser. Server.", audio_duration_seconds=2,
                              duration_seconds=2, key_points=["Browser", "Server"]) for key in ("a", "b")]
        self.prep = build_prepared_tts(self.sections)
        for i in range(2):
            (self.root / f"section_{i}.mp3").write_bytes(bytes([i]))

    def align(self, transform=lambda result: None, lang="en-us", rc=0):
        def runner(cmd, timeout, *, input_text):
            self.assertLessEqual(timeout, 300)
            self.assertIn("-I", cmd)
            results = []
            for task in json.loads(input_text):
                results.append(dict(index=task["index"], sha256=task["sha256"], words=[
                    dict(word="Browser.", start=.1, end=.5, score=.9),
                    dict(word="Server.", start=1, end=1.8, score=.9)]))
            transform(results[0])
            return subprocess.CompletedProcess(cmd, rc, json.dumps(results), "")
        return align_sections(self.sections, self.prep["sections"], self.root, home=str(self.root),
                              runner=runner, language=lang)["sections"]

    def test_blind_number_and_name_checks_do_not_rely_on_forced_timing(self):
        from video_factory.stages.local_alignment import speech_check
        script = "GPT-Live-1.2 has 15 voices. Now 41 in 11 languages."
        heard = "g p t live one point two has fifteen voices now forty one in eleven languages"
        self.assertEqual(speech_check(script, heard)["status"], "no_discrepancy")
        for bad in ("fifty", "51", "five", ""):
            check = speech_check(script, heard.replace("fifteen", bad))
            self.assertEqual(check["status"], "review")
            self.assertEqual(check["expected"][1], "15")
        self.assertEqual(speech_check(script, heard.replace("g p t", "p p t"))["status"], "review")
        self.assertEqual(speech_check(script, "")["status"], "unmeasured")
        self.assertEqual(speech_check("No numbers here.", "a test")["status"], "not_applicable")
        self.assertEqual(speech_check("ChatGPT supports 50.", "chat g p t supports fifty")["status"], "no_discrepancy")
        self.assertEqual(speech_check("15 and 50", "fifty and fifteen")["status"], "review")

    def test_missing_recognition_does_not_certify_aligned_words(self):
        self.assertEqual(self.align()[0]["speech_check"]["status"], "unmeasured")

    def test_bound_clock_and_pause(self):
        self.assertEqual("aligned", self.align()[0]["status"])
        entry = build_timeline(self.sections, prepared_tts=self.prep)["sections"][0]
        self.assertEqual("word_aligned", entry["timing_mode"])
        self.assertEqual(entry["audio_start_frame"] + 30, entry["narration_cues"][1]["frame"])
        self.assertEqual(2, len(build_aligned_subtitle_cues(entry["normalized_alignment"])))

    def test_local_clock_and_outro_invalidate_derivatives_with_unchanged_receipts(self):
        from video_factory.stages.timeline import compute_alignment_fingerprint, compute_beats_fingerprint
        provenance = {"sections": [{"id": "a"}, {"id": "b"}]}
        old = build_timeline(self.sections, prepared_tts=self.prep)
        self.align()
        new = build_timeline(self.sections, prepared_tts=self.prep)
        self.assertNotEqual(compute_alignment_fingerprint(provenance, old),
                            compute_alignment_fingerprint(provenance, new))
        compact = build_timeline(self.sections, prepared_tts=self.prep, compact_outro=True)
        self.assertNotEqual(compute_beats_fingerprint(new), compute_beats_fingerprint(compact))

    def test_invalid_section_preserves_sibling(self):
        for invalid in [dict(word="Wrong"), dict(start=-1), dict(end=1), dict(end=2.1),
                        dict(start=.4), dict(score=float("nan")), dict(score=.01)]:
            with self.subTest(invalid=invalid):
                status = self.align(lambda r: r["words"][1].update(invalid))
                self.assertEqual("rejected_alignment", status[0]["reason"])
                self.assertNotIn("normalized_alignment", self.sections[0])
                self.assertIn(status[1]["status"], ("aligned", "provider"))

    def test_written_numbers_are_aligned_as_they_are_said(self):
        from video_factory.stages.local_alignment import joined_words, spoken_token
        self.assertEqual("ninety eight point five percent".split(), spoken_token("98.5%,"))
        self.assertEqual("four dollars and fifty cents".split(), spoken_token("$4.50"))
        self.assertEqual(["ten", "thousand"], spoken_token("10,000"))
        self.assertEqual("twenty twenty six".split(), spoken_token("2026"))
        self.assertEqual(["six", "E"], spoken_token("6E"))
        self.assertEqual(["caught"], spoken_token("caught"))
        groups = [["caught"], ["fifteen", "percent"]]
        words = [dict(word=w, start=i, end=i + .5, score=s) for i, (w, s) in
                 enumerate([("caught", 1), ("fifteen", .8), ("percent", .6)])]
        joined = joined_words(["caught", "15%"], groups, words)
        self.assertEqual([("caught", 0, .5), ("15%", 1, 2.5)], [(w["word"], w["start"], w["end"]) for w in joined])
        self.assertAlmostEqual(.7, joined[1]["score"])
        self.assertEqual(words[:2], joined_words(["caught", "15%"], groups, words[:2]))

    def test_words_finishing_long_before_the_voice_are_refused(self):
        def early(result):
            result["words"][0].update(start=.05, end=.2)
            result["words"][1].update(start=.25, end=.45)
        self.sections[0]["audio_duration_seconds"] = 4
        self.assertEqual("rejected_alignment", self.align(early)[0]["reason"])

    def test_input_changes_and_unavailable_worker(self):
        self.assertEqual("unsupported_language", self.align(lang="es")[0]["reason"])
        self.assertEqual("worker_unavailable", self.align(rc=124)[0]["reason"])
        result = self.align(lambda _: (self.root / "section_0.mp3").write_bytes(b"other"))
        self.assertEqual("rejected_alignment", result[0]["reason"])
        self.assertEqual("aligned", result[1]["status"])
        self.assertEqual("provider", self.align(lambda r: r["words"].pop())[1]["status"])
        self.assertNotIn("normalized_alignment", self.sections[0])
        self.assertEqual("rejected_alignment", self.align(lambda r: r.update(sha256="wrong"))[0]["reason"])
