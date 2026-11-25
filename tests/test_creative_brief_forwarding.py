"""Offline creative-brief transport, retry and active-job reuse contracts."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_n8n_bridge_drawio_config import load_bridge_module_without_drawio_env
from test_review_hardening import make_request
from test_video_style_server import load_server_module
from test_videojob_wait_limits import load_videojob_module

ROOT = Path(__file__).resolve().parents[1]
BRIEF = {
    "audience": "Platform engineers",
    "key_points": ["Safe rollback", "Measured trade-offs"],
    "tone": "Practical, not hype",
    "draft": False,
    "background_music": False,
    "delivery_targets": [],
    "seed_sources": [],
}


class CreativeBriefTransportTest(unittest.TestCase):
    def setUp(self):
        self.cli = load_videojob_module()
        self.bridge = load_bridge_module_without_drawio_env()

    def test_bridge_start_and_run_forward_brief_without_copying_environment_keys(self):
        brief = {**BRIEF, "captions_enabled": True}
        for command in ("start", "run"):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as tmp:
                self.cli.STATE_FILE = str(Path(tmp) / "reuse.json")
                builder = getattr(self.bridge, f"_build_videojob_{command}")
                cmd = builder({"topic": "Safe deployments", "telegram_chat_id": "123", **brief})
                args = self.cli.build_parser().parse_args(cmd[1:])
                with patch.dict(os.environ, {"OPENROUTER_API_KEY": "helper-key-must-not-travel"}), \
                     patch.object(self.cli, "request_json", return_value={"job_id": "job_12345678"}) as request, \
                     patch.object(self.cli, "wait_for_job", return_value={"status": "queued"}), \
                     patch.object(self.cli, "_emit_wait_result", return_value=0), \
                     patch.object(self.cli, "emit", return_value=0):
                    self.assertEqual(0, args.func(args))
                payload = request.call_args.args[2]
                self.assertEqual(brief, {name: payload[name] for name in brief})
                self.assertNotIn("openai_api_key", payload)
                self.assertNotIn("helper-key-must-not-travel", json.dumps(payload))
                if command == "run":
                    saved = json.loads(Path(self.cli.STATE_FILE).read_text())
                    self.assertEqual(brief, saved["brief"])
                    self.assertNotIn("helper-key-must-not-travel", json.dumps(saved))

    def test_omitted_brief_keeps_legacy_chat_delivery_and_draft_defaults(self):
        cmd = self.bridge._build_videojob_start({"topic": "Legacy", "telegram_chat_id": "123"})
        args = self.cli.build_parser().parse_args(cmd[1:])
        with patch.object(self.cli, "request_json", return_value={}) as request, \
             patch.object(self.cli, "emit", return_value=0):
            args.func(args)
        payload = request.call_args.args[2]
        self.assertEqual(["telegram"], payload["delivery_targets"])
        self.assertNotIn("draft", payload)
        self.assertNotIn("captions_enabled", payload)

    def test_visual_options_preserve_explicit_defaults_and_opt_ins(self):
        for command in ("start", "run"):
            for fields in (
                {},
                {"captions_enabled": False, "three_pilot_enabled": False, "visual_test_preset": ""},
                {"captions_enabled": True, "three_pilot_enabled": True, "visual_test_preset": "lease-showcase-v1"},
            ):
                with self.subTest(command=command, fields=fields):
                    builder = getattr(self.bridge, f"_build_videojob_{command}")
                    args = self.cli.build_parser().parse_args(builder({"topic": "Fixture", **fields})[1:])
                    brief = self.cli._brief_from_args(args)
                    self.assertEqual(fields, brief)
                    with patch.object(self.cli, "request_json", return_value={}) as request:
                        self.cli.start_job("Fixture", 0, "", brief=brief)
                    payload = request.call_args.args[2]
                    self.assertEqual(fields, {key: payload[key] for key in fields})
                    for key in ("captions_enabled", "three_pilot_enabled", "visual_test_preset"):
                        self.assertEqual(key in fields, key in payload)

    def test_voice_speed_provider_and_cta_forwarding_validation_and_reuse_scope(self):
        valid_override = {
            **BRIEF,
            "tts_voice": "af_heart",
            "tts_speed": 0.95,
            "tts_provider": "kokoro",
            "call_to_action": "Subscribe for architecture deep dives",
        }
        for command in ("start", "run"):
            with self.subTest(command=command):
                builder = getattr(self.bridge, f"_build_videojob_{command}")
                args = self.cli.build_parser().parse_args(builder({"topic": "Fixture", **valid_override})[1:])
                brief = self.cli._brief_from_args(args)
                for field in ("tts_voice", "tts_speed", "tts_provider", "call_to_action"):
                    self.assertEqual(valid_override[field], brief[field])

        for bad in (
            {"tts_voice": "bad voice"},
            {"tts_speed": 0.4},
            {"tts_speed": 1.6},
            {"tts_speed": True},
            {"tts_provider": "unknown"},
            {"call_to_action": "x" * 121},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.bridge._build_videojob_start({"topic": "Fixture", **bad})
            with self.subTest(bad_cli=bad), self.assertRaises(ValueError):
                self.cli._validated_brief(bad)

        legacy = {"topic": "Fixture", "duration": 0, "brief": {}}
        self.assertTrue(
            self.cli._same_reuse_scope(
                legacy,
                "Fixture",
                0,
                "",
                False,
                "",
                brief={"tts_voice": "", "tts_speed": 0, "tts_provider": "", "call_to_action": ""},
            )
        )
        self.assertFalse(
            self.cli._same_reuse_scope(
                legacy, "Fixture", 0, "", False, "", brief={"tts_voice": "bm_george"}
            )
        )

    def test_high_value_brief_overrides_validation_and_reuse_scope(self):
        high_value = {
            **BRIEF,
            "presenter": "Cloud Ops Lab",
            "description_footer": "More guides at https://example.com\nSubscribe for updates",
            "theme_palette": "emerald-ops",
            "frame_color": "purple",
            "script_model": "google/gemini-3.8-flash",
            "reasoning_effort": "low",
            "research_enabled": True,
            "research_recency_days": 30,
            "visual_focus": "diagrams",
        }
        for command in ("start", "run"):
            with self.subTest(command=command):
                builder = getattr(self.bridge, f"_build_videojob_{command}")
                args = self.cli.build_parser().parse_args(builder({"topic": "Fixture", **high_value})[1:])
                brief = self.cli._brief_from_args(args)
                for field in (
                    "presenter", "description_footer", "theme_palette", "frame_color",
                    "script_model", "reasoning_effort", "research_enabled", "research_recency_days", "visual_focus",
                ):
                    self.assertEqual(high_value[field], brief[field])

        for bad in (
            {"presenter": "x" * 81},
            {"description_footer": "y" * 601},
            {"theme_palette": "neon-rainbow"},
            {"frame_color": "chartreuse"},
            {"script_model": "not-a-provider-slug"},
            {"script_model": "../evil/model"},
            {"reasoning_effort": "turbo"},
            {"research_enabled": "yes"},
            {"research_recency_days": True},
            {"research_recency_days": 366},
            {"visual_focus": "3d-only"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.bridge._build_videojob_start({"topic": "Fixture", **bad})
            with self.subTest(bad_cli=bad), self.assertRaises(ValueError):
                self.cli._validated_brief(bad)

        legacy = {"topic": "Fixture", "duration": 0, "brief": {}}
        self.assertTrue(
            self.cli._same_reuse_scope(
                legacy,
                "Fixture",
                0,
                "",
                False,
                "",
                brief={
                    "presenter": "",
                    "description_footer": "",
                    "theme_palette": "auto",
                    "frame_color": "default",
                    "script_model": "default",
                    "reasoning_effort": "default",
                    "research_enabled": None,
                    "research_recency_days": 0,
                    "visual_focus": "auto",
                },
            )
        )
        self.assertFalse(
            self.cli._same_reuse_scope(
                legacy, "Fixture", 0, "", False, "", brief={"theme_palette": "rose-pulse"}
            )
        )
        self.assertFalse(
            self.cli._same_reuse_scope(
                legacy, "Fixture", 0, "", False, "", brief={"frame_color": "cyan"}
            )
        )
        self.assertFalse(
            self.cli._same_reuse_scope(
                legacy, "Fixture", 0, "", False, "", brief={"reasoning_effort": "minimal"}
            )
        )

    def test_invalid_visual_options_are_rejected_before_helpers_or_requests(self):
        invalid_flags = (None, "true", "false", 1, 0, [], {})
        invalid_fields = {
            "captions_enabled": invalid_flags,
            "three_pilot_enabled": invalid_flags,
            "visual_test_preset": (*invalid_flags, False, " lease-showcase-v1", "unknown"),
        }
        for command in ("start", "run"):
            for field, values in invalid_fields.items():
                for value in values:
                    with self.subTest(command=command, field=field, value=value):
                        builder = getattr(self.bridge, f"_build_videojob_{command}")
                        with self.assertRaisesRegex(ValueError, field):
                            builder({"topic": "Fixture", field: value})
                        args = self.cli.build_parser().parse_args([
                            command, "--topic", "Fixture",
                            "--brief-json", json.dumps({field: value}),
                        ])
                        with patch.object(self.cli, "request_json") as request, \
                             patch.object(self.cli, "_load_state") as state, \
                             patch.object(self.cli, "emit", return_value=3) as emit:
                            self.assertEqual(3, args.func(args))
                        request.assert_not_called()
                        state.assert_not_called()
                        self.assertEqual(400, emit.call_args.args[0]["status_code"])

    def test_caption_reuse_defaults_off_but_opt_in_is_a_different_scope(self):
        for stored in ({}, {"captions_enabled": False}, {"captions_enabled": True}):
            for requested in ({}, {"captions_enabled": False}, {"captions_enabled": True}):
                with self.subTest(stored=stored, requested=requested):
                    state = {"topic": "Fixture", "duration": 0, "brief": {**BRIEF, **stored}}
                    self.assertEqual(stored.get("captions_enabled", False) is requested.get("captions_enabled", False),
                                     self.cli._same_reuse_scope(
                                         state, "Fixture", 0, "", False, "", brief={**BRIEF, **requested}))
        legacy = {"topic": "Fixture", "duration": 0}
        self.assertTrue(self.cli._same_reuse_scope(
            legacy, "Fixture", 0, "", False, "", brief={"captions_enabled": False}))
        self.assertFalse(self.cli._same_reuse_scope(
            legacy, "Fixture", 0, "", False, "", brief={"captions_enabled": True}))

    def test_three_and_preset_participate_in_reuse_with_default_omission_parity(self):
        scopes = ({}, {"three_pilot_enabled": False, "visual_test_preset": ""},
                  {"three_pilot_enabled": True},
                  {"three_pilot_enabled": True, "visual_test_preset": "lease-showcase-v1"})
        for i, stored in enumerate(scopes):
            for j, requested in enumerate(scopes):
                with self.subTest(stored=stored, requested=requested):
                    state = {"topic": "Fixture", "duration": 0, "brief": stored}
                    self.assertEqual(i == j or (i < 2 and j < 2), self.cli._same_reuse_scope(
                        state, "Fixture", 0, "", False, "", brief=requested))

    def test_preset_does_not_inherit_telegram_destination(self):
        for command in ("start", "run"):
            args = self.cli.build_parser().parse_args([
                command, "--topic", "Fixture", "--brief-json", '{"visual_test_preset":"lease-showcase-v1"}',
            ])
            with self.subTest(command=command), patch.dict(os.environ, {"ZEROCLAW_TELEGRAM_CHAT_ID": "123"}), \
                 patch.object(self.cli, "_load_state", return_value={}), \
                 patch.object(self.cli, "_save_state"), \
                 patch.object(self.cli, "request_json", return_value={"job_id": "job_12345678"}) as request, \
                 patch.object(self.cli, "wait_for_job", return_value={}), \
                 patch.object(self.cli, "_emit_wait_result", return_value=0), \
                 patch.object(self.cli, "emit", return_value=0):
                self.assertEqual(0, args.func(args))
                self.assertNotIn("telegram_chat_id", request.call_args.args[2])
                self.assertNotIn("delivery_targets", request.call_args.args[2])

    def test_direct_cli_accepts_string_key_points_and_explicit_media_target(self):
        brief = {**BRIEF, "key_points": "rollback; recovery", "draft": True,
                 "background_music": True, "delivery_targets": ["telegram"]}
        args = self.cli.build_parser().parse_args([
            "start", "--topic", "Deployments", "--brief-json", json.dumps(brief),
        ])
        with patch.object(self.cli, "request_json", return_value={}) as request, \
             patch.object(self.cli, "emit", return_value=0):
            args.func(args)
        self.assertEqual(brief, {name: request.call_args.args[2][name] for name in brief})

    def test_invalid_briefs_fail_before_any_request_without_echoing_values(self):
        invalid = [[], {"topic": "override"}, {"draft": "false"}, {"tone": {}},
                   {"key_points": [1]}, {"delivery_targets": "telegram"},
                   {"openai_api_key": "must-not-be-echoed"}]
        for brief in invalid:
            with self.subTest(brief=brief), patch.object(self.cli, "request_json") as request, \
                 patch.object(self.cli, "emit", return_value=3) as emit:
                args = self.cli.build_parser().parse_args([
                    "start", "--topic", "Fixture", "--brief-json", json.dumps(brief),
                ])
                self.assertEqual(3, args.func(args))
                request.assert_not_called()
                self.assertEqual(400, emit.call_args.args[0]["status_code"])
                self.assertNotIn("must-not-be-echoed", json.dumps(emit.call_args.args[0]))

    def test_invalid_json_is_rejected_without_echoing_it(self):
        for command in ("start", "run"):
            args = self.cli.build_parser().parse_args([
                command, "--topic", "Fixture", "--brief-json", "must-not-be-echoed:{",
            ])
            with self.subTest(command=command), patch.object(self.cli, "request_json") as request, \
                 patch.object(self.cli, "emit", return_value=3) as emit:
                self.assertEqual(3, args.func(args))
                request.assert_not_called()
                self.assertEqual(400, emit.call_args.args[0]["status_code"])
                self.assertNotIn("must-not-be-echoed", json.dumps(emit.call_args.args[0]))

    def test_brief_cannot_override_request_identity_or_provider_credentials(self):
        with patch.object(self.cli, "request_json") as request:
            for name in ("topic", "duration_minutes", "idempotency_key", "openai_api_key", "openrouter_api_key"):
                with self.subTest(field=name), self.assertRaises(ValueError):
                    self.cli.start_job("Fixture", 2, "", brief={name: "override"})
            request.assert_not_called()
        command = self.bridge._build_videojob_start({
            "topic": "Fixture", "openai_api_key": "must-not-travel", **BRIEF,
        })
        self.assertNotIn("must-not-travel", json.dumps(command))

    def test_nullable_fields_retain_server_defaults(self):
        brief = {name: None for name in BRIEF}
        with patch.object(self.cli, "request_json", return_value={}) as request:
            self.cli.start_job("Fixture", 0, "", brief=brief)
        self.assertEqual(brief, {name: request.call_args.args[2][name] for name in brief})

    def test_retries_retain_the_same_brief_and_identity(self):
        brief = {**BRIEF, "captions_enabled": True, "three_pilot_enabled": True,
                 "visual_test_preset": "lease-showcase-v1", "target_duration_seconds": 60}
        with patch.object(self.cli, "request_json", side_effect=[TimeoutError("lost response"), {}]) as request:
            self.cli.start_job_with_retries("Fixture", 2, "", brief=brief, backoff_secs=0)
        first, second = [call.args[2] for call in request.call_args_list]
        self.assertEqual(first, second)
        self.assertEqual(brief, {name: second[name] for name in brief})
        self.assertTrue(second["idempotency_key"])

    def test_changed_brief_never_reuses_an_active_job(self):
        state = {"topic": "Fixture", "duration": 0, "telegram_chat_id": "",
                 "render_drawio_diagrams": False, "n8n_execution_id": "", "brief": BRIEF}
        self.assertTrue(self.cli._same_reuse_scope(state, "Fixture", 0, "", False, "", brief=BRIEF))
        for name, value in {"audience": "Beginners", "key_points": [], "tone": "Calm",
                            "draft": True, "background_music": True,
                            "delivery_targets": ["telegram"]}.items():
            with self.subTest(field=name):
                self.assertFalse(self.cli._same_reuse_scope(
                    state, "Fixture", 0, "", False, "", brief={**BRIEF, name: value}))
        legacy = {key: value for key, value in state.items() if key != "brief"}
        self.assertTrue(self.cli._same_reuse_scope(legacy, "Fixture", 0, "", False, ""))
        self.assertFalse(self.cli._same_reuse_scope(legacy, "Fixture", 0, "", False, "", brief=BRIEF))

    def test_run_checks_brief_before_reusing_known_job(self):
        state = {"job_id": "job_11111111", "topic": "Fixture", "duration": 0,
                 "telegram_chat_id": "", "brief": BRIEF}
        for changed in (False, True):
            brief = {**BRIEF, "tone": "Different"} if changed else BRIEF
            args = self.cli.build_parser().parse_args([
                "run", "--topic", "Fixture", "--brief-json", json.dumps(brief),
            ])
            with self.subTest(changed=changed), patch.dict(os.environ, {"ZEROCLAW_TELEGRAM_CHAT_ID": ""}), \
                 patch.object(self.cli, "_load_state", return_value=state), \
                 patch.object(self.cli, "_save_state"), \
                 patch.object(self.cli, "status_job", return_value={"status": "running"}), \
                 patch.object(self.cli, "start_job_with_retries", return_value={"job_id": "job_22222222"}) as start, \
                 patch.object(self.cli, "wait_for_job", return_value={}) as wait, \
                 patch.object(self.cli, "_emit_wait_result", return_value=0):
                self.assertEqual(0, args.func(args))
                self.assertEqual(int(changed), start.call_count)
                self.assertEqual("job_22222222" if changed else "job_11111111", wait.call_args.args[0])


class CredentialPreferenceTest(unittest.TestCase):
    def test_api_prefers_server_key_and_retains_legacy_request_fallback(self):
        server = load_server_module()
        request = make_request(openai_api_key="legacy-request-key")
        with patch.object(server, "OPENROUTER_API_KEY", "server-side-key"):
            self.assertEqual("server-side-key", server.resolve_api_key(request))
        with patch.object(server, "OPENROUTER_API_KEY", ""):
            self.assertEqual("legacy-request-key", server.resolve_api_key(request))


class WorkflowBriefTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required to evaluate workflow expression")
    def test_workflow_inputs_and_json_expressions_preserve_false_and_empty_arrays(self):
        expected = {**BRIEF, "spine_template": "", "target_duration_seconds": 0, "captions_enabled": False}
        for name in ("video-factory-start-render.json", "video-factory-run-and-preview.json"):
            workflow = json.loads((ROOT / "workflows" / name).read_text())
            nodes = {node["name"]: node for node in workflow["nodes"]}
            assignments = nodes["Video Inputs"]["parameters"]["assignments"]["assignments"]
            self.assertTrue(set(expected).issubset({item["name"] for item in assignments}), name)
            expression = nodes["Start Video Job"]["parameters"]["jsonBody"]
            source = """
const fs = require('node:fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const result = Function('$json', '$workflow', 'return (' + input.expression.slice(3, -2) + ')')(
  input.fields, {id: 'offline-workflow'});
process.stdout.write(result);
"""
            result = subprocess.run(["node", "-e", source], text=True, capture_output=True, check=True,
                                    input=json.dumps({"expression": expression, "fields": {"topic": "Fixture", **expected}}))
            payload = json.loads(result.stdout)
            self.assertEqual(expected, {field: payload[field] for field in expected}, name)
            self.assertFalse(nodes["Start Video Job"].get("retryOnFail"))

    @unittest.skipUnless(shutil.which("node"), "Node required to evaluate workflow expression")
    def test_workflow_captions_require_literal_true_even_with_legacy_pinned_inputs(self):
        source = """
const assert = require('node:assert/strict');
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const nodes = Object.fromEntries(input.nodes.map(n => [n.name, n]));
const fields = nodes['Video Inputs'].parameters.assignments.assignments;
assert.deepEqual(fields.find(a => a.name === 'captions_enabled').value, false);
assert.equal(fields.find(a => a.name === 'captions_enabled').type, 'boolean');
assert.ok(!fields.some(a => a.name === 'three_pilot_enabled'));
const expression = nodes['Start Video Job'].parameters.jsonBody;
for (const flag of [true,false,'true','false',1,0,null,undefined,[],{}]) {
  const pinned = {topic:'Fixture',n8n_execution_id:'92',three_pilot_enabled:true};
  if (flag !== undefined) pinned.captions_enabled = flag;
  const result = JSON.parse(Function('$json','$workflow','$execution',
    'return (' + expression.slice(3,-2) + ')')(pinned,{id:'offline'},{id:101}));
  assert.equal(result.captions_enabled, flag === true);
  assert.equal(result.n8n_execution_id,'101');
  assert.ok(!('three_pilot_enabled' in result));
}
"""
        for name in ("video-factory-start-render.json", "video-factory-run-and-preview.json"):
            with self.subTest(workflow=name):
                subprocess.run(["node", "-e", source], text=True, capture_output=True, check=True,
                               input=(ROOT / "workflows" / name).read_text(), timeout=20)

    @unittest.skipUnless(shutil.which("node"), "Node required to evaluate workflow expression")
    def test_start_video_job_prefers_live_execution_id_when_video_inputs_are_pinned(self):
        for name in ("video-factory-start-render.json", "video-factory-run-and-preview.json"):
            workflow = json.loads((ROOT / "workflows" / name).read_text())
            nodes = {node["name"]: node for node in workflow["nodes"]}
            expression = nodes["Start Video Job"]["parameters"]["jsonBody"]
            source = """
const fs = require('node:fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const result = Function('$json', '$workflow', '$execution', 'return (' + input.expression.slice(3, -2) + ')')(
  input.fields, {id: 'offline-workflow'}, {id: 101});
process.stdout.write(result);
"""
            fields = {**BRIEF, "topic": "Fixture", "target_duration_seconds": 60, "n8n_execution_id": "92"}
            result = subprocess.run(["node", "-e", source], text=True, capture_output=True, check=True,
                                    input=json.dumps({"expression": expression, "fields": fields}))
            payload = json.loads(result.stdout)
            self.assertEqual("101", payload["n8n_execution_id"], name)
            self.assertEqual(60, payload["target_duration_seconds"], name)


if __name__ == "__main__":
    unittest.main()
