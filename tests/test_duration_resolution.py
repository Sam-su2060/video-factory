"""Duration resolution: explicit request > topic mention > architect decision.

Also covers the narration expansion pass that keeps underfilled scripts from
silently shrinking the video below the requested length.
"""

from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_video_style_server import load_server_module, approved_rewrite_budget  # noqa: E402


class TopicDurationParseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def test_single_duration_mention(self):
        self.assertEqual(self.server._duration_from_topic("Create a stunning 6 minute YouTube explainer"), 6)

    def test_range_uses_midpoint(self):
        self.assertEqual(self.server._duration_from_topic("a 4-8 minute video about SRE"), 6)

    def test_min_abbreviation(self):
        self.assertEqual(self.server._duration_from_topic("roughly 3 min walkthrough"), 3)

    def test_no_mention_returns_none(self):
        self.assertIsNone(self.server._duration_from_topic("AI agents in production"))

    def test_decimal_minutes_not_misread(self):
        # "2.5 minute" must round to 3, not be misread as "5" (regression).
        self.assertEqual(self.server._duration_from_topic("a 2.5 minute video about Kubernetes"), 3)
        self.assertEqual(self.server._duration_from_topic("2.5 min explainer"), 3)
        self.assertEqual(self.server._duration_from_topic("make a 7.5 minute guide"), 8)

    def test_clamped_to_supported_range(self):
        self.assertEqual(self.server._duration_from_topic("an epic 45 minute documentary"), 10)


class ValidateRequestDurationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def _req(self, topic, duration_minutes=None):
        from types import SimpleNamespace

        return SimpleNamespace(topic=topic, duration_minutes=duration_minutes)

    def test_explicit_duration_wins_over_topic(self):
        topic, duration = self.server.validate_request(
            self._req(topic="a 6 minute explainer", duration_minutes=4)
        )
        self.assertEqual(duration, 4)

    def test_zero_means_auto_and_topic_governs(self):
        topic, duration = self.server.validate_request(
            self._req(topic="Create a stunning 6 minute YouTube explainer", duration_minutes=0)
        )
        self.assertEqual(duration, 6)

    def test_missing_duration_without_topic_mention_defers_to_pipeline(self):
        topic, duration = self.server.validate_request(self._req(topic="AI agents in production"))
        self.assertIsNone(duration)

    def test_out_of_range_explicit_duration_rejected(self):
        with self.assertRaises(Exception):
            self.server.validate_request(self._req(topic="anything", duration_minutes=11))


class QueuedJobAutoDurationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def test_zero_duration_loads_as_auto(self):
        with tempfile.TemporaryDirectory() as tmp:
            job_dir = Path(tmp)
            (job_dir / "request.json").write_text(
                json.dumps({"topic": "AI agents", "duration_minutes": 0}), encoding="utf-8"
            )
            topic, duration = self.server.load_queued_job_request(job_dir)
            self.assertEqual(topic, "AI agents")
            self.assertIsNone(duration)


class ResolveAutoDurationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def test_architect_choice_is_used_and_persisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            job_dir = Path(tmp)
            (job_dir / "request.json").write_text(
                json.dumps({"topic": "x", "duration_minutes": 0}), encoding="utf-8"
            )
            meta = {"duration_minutes": 0}
            minutes = self.server._resolve_auto_duration(
                job_dir, {"target_duration_minutes": 7, "sections": []}, meta
            )
            self.assertEqual(minutes, 7)
            self.assertEqual(meta["duration_minutes"], 7)
            stored = json.loads((job_dir / "request.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["duration_minutes"], 7)

    def test_missing_blueprint_falls_back_to_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            job_dir = Path(tmp)
            minutes = self.server._resolve_auto_duration(job_dir, None, {})
            self.assertEqual(minutes, self.server.DEFAULT_AUTO_DURATION_MINUTES)


class BlueprintTargetDurationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def _sections(self):
        return [
            {"section_title": "One", "visual_hint": "concept", "objective": "a"},
            {"section_title": "Two", "visual_hint": "config", "objective": "b"},
            {"section_title": "Three", "visual_hint": "terminal", "objective": "c"},
        ]

    def test_auto_mode_extracts_target_duration(self):
        blueprint = self.server._sanitize_blueprint(
            {"sections": self._sections(), "target_duration_minutes": 5}, None
        )
        self.assertEqual(blueprint["target_duration_minutes"], 5)

    def test_explicit_duration_ignores_architect_field(self):
        blueprint = self.server._sanitize_blueprint(
            {"sections": self._sections(), "target_duration_minutes": 5}, 4
        )
        self.assertNotIn("target_duration_minutes", blueprint)

    def test_auto_prompt_asks_for_duration_field(self):
        prompt = self.server.build_architect_prompt("AI agents", None)
        self.assertIn("target_duration_minutes", prompt)

    def test_explicit_prompt_does_not_ask_for_duration_field(self):
        prompt = self.server.build_architect_prompt("AI agents", 6)
        self.assertNotIn("target_duration_minutes", prompt)
        self.assertIn("6-minute", prompt)


class NarrationExpansionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server_module()

    def _short_sections(self):
        return [
            {"id": "s1", "section_title": "One", "text": "Short narration one.", "duration_seconds": 8.0},
            {"id": "s2", "section_title": "Two", "text": "Short narration two.", "duration_seconds": 8.0},
        ]

    def test_full_script_is_left_alone(self):
        # ~target words for 1 minute split over two sections — no expansion call.
        wps = self.server.effective_narration_wps()
        words = int(self.server._target_narration_seconds(1) * wps)
        text = " ".join(["word"] * (words // 2 + 5))
        sections = [
            {"id": "s1", "section_title": "One", "text": text, "duration_seconds": 30.0},
            {"id": "s2", "section_title": "Two", "text": text, "duration_seconds": 30.0},
        ]
        out, changed = self.server._expand_underfilled_narration(sections, "topic", 1, "")
        self.assertFalse(changed)

    def test_underfilled_script_triggers_expansion_request(self):
        server = self.server
        calls = {}

        class FakeCompletions:
            def create(self, **kwargs):
                calls["prompt"] = kwargs["messages"][0]["content"]
                expanded = " ".join(["substance"] * 80)
                payload = {"sections": [{"id": "s1", "text": expanded}, {"id": "s2", "text": expanded}]}
                message = type("M", (), {"content": json.dumps(payload)})()
                choice = type("C", (), {"message": message, "finish_reason": "stop"})()
                return type("R", (), {"choices": [choice]})()

        class FakeClient:
            chat = type("Chat", (), {"completions": FakeCompletions()})()
            def with_options(self, **kwargs):
                return self

        original = server.get_script_candidates
        server.get_script_candidates = lambda key: [(FakeClient(), "fake-model", "fake")]
        try:
            out, changed = server._expand_underfilled_narration(self._short_sections(), "topic", 4, "", rewrite_budget=approved_rewrite_budget(self))
        finally:
            server.get_script_candidates = original

        self.assertTrue(changed)
        self.assertIn("too short", calls["prompt"])
        for section in out:
            self.assertGreater(len(section["text"].split()), 50)

    def test_expansion_failure_keeps_original_sections(self):
        server = self.server

        class BoomCompletions:
            def create(self, **kwargs):
                raise RuntimeError("provider down")

        class BoomClient:
            chat = type("Chat", (), {"completions": BoomCompletions()})()
            def with_options(self, **kwargs):
                return self

        original = server.get_script_candidates
        server.get_script_candidates = lambda key: [(BoomClient(), "fake-model", "fake")]
        try:
            sections = self._short_sections()
            out, changed = server._expand_underfilled_narration(sections, "topic", 4, "", rewrite_budget=approved_rewrite_budget(self))
        finally:
            server.get_script_candidates = original

        self.assertFalse(changed)
        self.assertEqual(out[0]["text"], "Short narration one.")


if __name__ == "__main__":
    unittest.main()
