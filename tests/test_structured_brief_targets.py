"""Second-based brief targets and narrative spines; no provider/media work."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_review_hardening import make_request
from test_video_style_server import load_server_module
from test_n8n_bridge_drawio_config import load_bridge_module_without_drawio_env
from test_videojob_wait_limits import load_videojob_module


class StructuredTargetsTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()

    def test_explicit_seconds_override_topic_without_rounding_minutes(self):
        request = make_request(topic="A 6 minute explainer", duration_minutes=0, target_duration_seconds=181)
        topic, minutes = self.server.validate_request(request)
        self.assertEqual(181, round(minutes * 60))
        self.assertNotEqual(3, minutes)
        metadata = self.server.normalized_request_metadata(request, topic, minutes)
        self.assertEqual(181, metadata["target_duration_seconds"])
        self.assertEqual(minutes, metadata["duration_minutes"])

    def test_conflicting_units_invalid_ranges_and_spines_are_rejected(self):
        for fields in ({"target_duration_seconds": 59}, {"target_duration_seconds": 601},
                       {"target_duration_seconds": -1}, {"target_duration_seconds": 90.5},
                       {"target_duration_seconds": 181, "duration_minutes": 3},
                       {"spine_template": "invent a real-world allegation"}):
            with self.subTest(fields=fields), self.assertRaises(Exception) as error:
                self.server.validate_request(make_request(**{"duration_minutes": 0, **fields}))
            self.assertEqual(422, error.exception.status_code)

    def test_matching_units_and_legacy_auto_remain_compatible(self):
        request = make_request(duration_minutes=2, target_duration_seconds=120)
        self.assertEqual(2, self.server.validate_request(request)[1])
        request = make_request(topic="a 4 minute explainer", duration_minutes=0, target_duration_seconds=0)
        self.assertEqual(4, self.server.validate_request(request)[1])
        request = make_request(topic="No time requested", duration_minutes=0, target_duration_seconds=None)
        self.assertIsNone(self.server.validate_request(request)[1])

    def test_fractional_minutes_keep_second_based_budgets(self):
        self.assertEqual(144, self.server._target_narration_seconds(2.5))
        self.assertEqual(175, self.server._target_narration_seconds(181 / 60))
        self.assertEqual(5, self.server._target_section_count(2.5))
        self.assertEqual(233, self.server._target_narration_seconds(4))
        self.assertEqual(8, self.server._target_section_count(4))

    def test_every_supported_second_target_round_trips_without_integer_minute_truncation(self):
        for seconds in range(60, 601):
            request = make_request(duration_minutes=0, target_duration_seconds=seconds)
            topic, minutes = self.server.validate_request(request)
            metadata = self.server.normalized_request_metadata(request, topic, minutes)
            self.assertEqual(seconds, metadata["target_duration_seconds"])
            self.assertEqual(seconds, round(metadata["duration_minutes"] * 60))

    def test_seconds_and_selected_spine_are_used_by_both_prompts(self):
        for build in (self.server.build_architect_prompt, self.server.build_prompt):
            prompt = build("Synthetic", 181 / 60, spine_template="walkthrough")
            self.assertIn("181-second", prompt)
            self.assertIn("NARRATIVE SPINE (walkthrough)", prompt)
            self.assertIn("verification, rollback", prompt)
        self.assertNotIn("NARRATIVE SPINE", self.server.build_prompt("Synthetic", 2))

    def test_queued_second_target_is_authoritative_and_legacy_queue_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp)
            path = job / "request.json"
            path.write_text(json.dumps({"topic": "Synthetic", "duration_minutes": 3, "target_duration_seconds": 181}))
            self.assertEqual(181 / 60, self.server.load_queued_job_request(job)[1])
            path.write_text(json.dumps({"topic": "Synthetic", "duration_minutes": 2}))
            self.assertEqual(2, self.server.load_queued_job_request(job)[1])
            path.write_text(json.dumps({"topic": "Synthetic", "duration_minutes": "NaN"}))
            with self.assertRaises(RuntimeError):
                self.server.load_queued_job_request(job)

    def test_architect_auto_resolution_persists_both_units_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp)
            path = job / "request.json"
            path.write_text(json.dumps({"topic": "Synthetic", "duration_minutes": 0}))
            metadata = {"duration_minutes": 0}
            self.server._resolve_auto_duration(job, {"target_duration_minutes": 7}, metadata)
            self.assertEqual(420, metadata["target_duration_seconds"])
            self.assertEqual(420, json.loads(path.read_text())["target_duration_seconds"])
            self.assertEqual(0o600, path.stat().st_mode & 0o777)
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.server, "_atomic_write_json", side_effect=OSError("fixture disk failure")):
            with self.assertRaises(OSError):
                self.server._resolve_auto_duration(Path(tmp), None, {})

    def test_blueprint_records_requested_spine_and_exact_seconds(self):
        client = Mock()
        payload = {"sections": [{"section_title": f"Part {i}", "visual_hint": "concept", "objective": "Synthetic"} for i in range(3)]}
        client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.server, "ARCHITECT_ENABLED", True), \
             patch.object(self.server, "get_script_candidates", return_value=[(client, "fixture", "fixture")]):
            blueprint = self.server.generate_video_blueprint(Path(tmp), "Synthetic", 181 / 60, "", spine_template="comparison")
        self.assertEqual("comparison", blueprint["spine_template"])
        self.assertEqual(181, blueprint["target_duration_seconds"])

    def test_pipeline_uses_persisted_seconds_and_forwards_spine_before_provider_work(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.server, "RESEARCH_ENABLED", False), \
             patch.object(self.server, "script_artifact_is_valid", return_value=False), \
             patch.object(self.server, "generate_video_blueprint", return_value=None) as architect, \
             patch.object(self.server, "build_prompt", return_value="fixture prompt") as script, \
             patch.object(self.server, "get_script_candidates", side_effect=RuntimeError("fixture stop before provider")):
            job = Path(tmp)
            (job / "request.json").write_text(json.dumps({"topic": "Synthetic", "target_duration_seconds": 181, "spine_template": "walkthrough"}))
            self.server._run_pipeline_locked("job_12345678", job, "Synthetic", None, "")
            self.assertEqual(181 / 60, architect.call_args.args[2])
            self.assertEqual("walkthrough", architect.call_args.kwargs["spine_template"])
            self.assertEqual(181 / 60, script.call_args.args[1])
            self.assertEqual("walkthrough", script.call_args.kwargs["spine_template"])

    def test_auto_director_budget_and_demonstration_reach_both_passes_and_requeue(self):
        for aspect, seconds in (("16:9", 210), ("16:9", 360), ("9:16", 45), ("9:16", 74)):
            direction = "Follow a single event as the worker takes it from the queue."
            triage = Mock(return_value={"request_category": "technical_explainer",
                                       "recommended_duration_seconds": seconds,
                                       "visual_demonstration": direction})
            with self.subTest(aspect=aspect, seconds=seconds), tempfile.TemporaryDirectory() as tmp, \
                 patch.object(self.server, "_run_decision_llm_triage", return_value=triage), \
                 patch.object(self.server, "_style_playbook_db_path", return_value=Path(tmp) / "style"), \
                 patch.object(self.server, "get_active_style_playbook", return_value={"patterns": [{"scope": "title"}]}) as lookup, \
                 patch.object(self.server, "script_artifact_is_valid", return_value=False), \
                 patch.object(self.server, "generate_video_blueprint", return_value=None) as architect, \
                 patch.object(self.server, "build_prompt", wraps=self.server.build_prompt) as script, \
                 patch.object(self.server, "get_script_candidates", side_effect=RuntimeError("fixture stop")):
                job = Path(tmp)
                topic = "How event queues work"
                (job / "request.json").write_text(json.dumps({"topic": topic, "aspect_ratio": aspect, "research_enabled": False}))
                self.server._run_pipeline_locked("job_12345678", job, topic, None, "")
                self.assertIn(aspect, triage.call_args.args[0])
                self.assertEqual(seconds / 60, architect.call_args.args[2])
                self.assertEqual(seconds / 60, script.call_args.args[1])
                for call in (architect.call_args, script.call_args):
                    self.assertEqual(direction, call.kwargs["intake_plan"]["visual_demonstration"])
                self.assertEqual((topic, seconds / 60), self.server.load_queued_job_request(job))
                self.assertTrue(lookup.call_args_list[0].kwargs["request_category"])
                saved = json.loads((job / "decision_plan.json").read_text())
                self.assertEqual(["title"], saved["matched_style_scopes"])
                self.assertFalse(saved.get("style_playbook_applied"))
                self.assertEqual("ai", saved["duration_source"])
                self.assertEqual("ai", json.loads((job / "request.json").read_text())["duration_source"])
                self.server._run_pipeline_locked("job_12345678", job, topic, seconds / 60, "")
                self.assertEqual(1, triage.call_count)
                resumed = json.loads((job / "decision_plan.json").read_text())
                self.assertTrue(resumed["reused"])
                self.assertEqual(direction, resumed["visual_demonstration"])
                resumed["effective_motion_enabled"] = "corrupt"
                (job / "decision_plan.json").write_text(json.dumps(resumed))
                self.server._run_pipeline_locked("job_12345678", job, topic, seconds / 60, "")
                self.assertEqual(2, triage.call_count)
                self.server._run_pipeline_locked("job_12345678", job, "Different topic", seconds / 60, "")
                self.assertEqual(3, triage.call_count)

    def test_helper_transports_second_targets_and_spines_and_does_not_reuse_different_briefs(self):
        bridge, cli = load_bridge_module_without_drawio_env(), load_videojob_module()
        brief = {"spine_template": "comparison", "target_duration_seconds": 181}
        command = bridge._build_videojob_start({"topic": "Synthetic", "duration_minutes": 0, **brief})
        args = cli.build_parser().parse_args(command[1:])
        with patch.object(cli, "request_json", return_value={}) as request, patch.object(cli, "emit", return_value=0):
            args.func(args)
        self.assertEqual(brief, {name: request.call_args.args[2][name] for name in brief})
        state = {"topic": "Synthetic", "duration": 0, "brief": brief}
        self.assertTrue(cli._same_reuse_scope(state, "Synthetic", 0, "", False, "", brief=brief))
        self.assertFalse(cli._same_reuse_scope(state, "Synthetic", 0, "", False, "", brief={**brief, "target_duration_seconds": 182}))


if __name__ == "__main__":
    unittest.main()
