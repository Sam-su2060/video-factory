"""Offline contract and drift checks for the hardened production workflow template."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "workflows" / "video-factory-production.json"
CANONICAL = ROOT / "workflows" / "video-factory-run-and-preview.json"
FEATURE = ROOT / "workflows" / "video-factory-feature-preview.json"

sys.path.insert(0, str(ROOT / "scripts"))
from video_factory_release import release_sources  # noqa: E402


class ProductionWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = WORKFLOW.read_bytes()
        cls.workflow = json.loads(cls.raw)
        cls.nodes = {node["name"]: node for node in cls.workflow["nodes"]}

    def test_export_matches_generator_and_has_unique_non_colliding_ids(self):
        generated = subprocess.check_output(
            [sys.executable, "scripts/build_production_workflow.py"], cwd=ROOT, timeout=20,
        )
        self.assertEqual(generated, self.raw)

        def collect_ids(wf):
            ids = [wf["id"], *(node["id"] for node in wf["nodes"])]
            for node in wf["nodes"]:
                for field in node.get("parameters", {}).get("assignments", {}).get("assignments", []):
                    ids.append(field["id"])
            return ids

        prod_ids = collect_ids(self.workflow)
        self.assertEqual(len(prod_ids), len(set(prod_ids)))
        for other_path in (CANONICAL, FEATURE):
            other_ids = set(collect_ids(json.loads(other_path.read_text(encoding="utf-8"))))
            self.assertFalse(set(prod_ids).intersection(other_ids), other_path.name)

    def test_inactive_unpinned_hardened_http_and_private_upload_defaults(self):
        self.assertIs(False, self.workflow["active"])
        self.assertEqual({}, self.workflow["pinData"])
        self.assertEqual(5400, self.workflow["settings"]["executionTimeout"])

        assignments = {
            item["name"]: item["value"]
            for item in self.nodes["Production Inputs"]["parameters"]["assignments"]["assignments"]
        }
        self.assertIs(True, assignments["download_mp4"])
        self.assertIs(True, assignments["upload_thumbnail"])
        self.assertIs(True, assignments["upload_captions"])
        self.assertEqual("private", assignments["youtube_privacy_status"])
        self.assertIs(False, assignments["youtube_made_for_kids"])
        self.assertIs(False, assignments["youtube_dry_run"])
        self.assertIn("Production Form", self.nodes)
        form_node = self.nodes["Production Form"]
        self.assertEqual("n8n-nodes-base.formTrigger", form_node["type"])
        self.assertEqual(2.5, form_node["typeVersion"])
        form_options = form_node["parameters"]["options"]
        self.assertEqual("video-factory", form_options["path"])
        respond_vals = form_options["respondWithOptions"]["values"]
        self.assertEqual("text", respond_vals["respondWith"])
        self.assertTrue(respond_vals["formSubmittedText"].strip())
        inputs_notes = self.nodes["Production Inputs"]["notes"]
        self.assertIn("NOT 'Execute step'", inputs_notes)
        self.assertNotIn("Use Production Form ('Execute step')", inputs_notes)
        form_fields = {f["fieldName"]: f for f in form_node["parameters"]["formFields"]["values"]}
        self.assertEqual("dropdown", form_fields["tts_voice"]["fieldType"])
        self.assertEqual("dropdown", form_fields["tts_speed"]["fieldType"])
        self.assertEqual("dropdown", form_fields["visual_focus"]["fieldType"])
        self.assertEqual("dropdown", form_fields["theme_palette"]["fieldType"])
        self.assertEqual("dropdown", form_fields["script_model"]["fieldType"])
        self.assertEqual("dropdown", form_fields["research_mode"]["fieldType"])
        self.assertEqual("dropdown", form_fields["youtube_category_id"]["fieldType"])
        self.assertEqual("dropdown", form_fields["caption_language"]["fieldType"])
        conns = self.workflow["connections"]
        self.assertEqual([[{"node": "Production Inputs", "type": "main", "index": 0}]], conns["Production Form"]["main"])
        self.assertEqual([[{"node": "Production Inputs", "type": "main", "index": 0}]], conns["Manual Trigger"]["main"])
        # Dead SEO override fields must not exist in Production Inputs.
        for dead in ("youtube_title", "youtube_description", "youtube_tags"):
            self.assertNotIn(dead, assignments)

        http_nodes = {
            name: node for name, node in self.nodes.items()
            if node["type"] == "n8n-nodes-base.httpRequest"
        }
        self.assertEqual({"Start Video Job", "Check Status", "Download MP4", "Upload to YouTube"}, set(http_nodes))
        for name, node in http_nodes.items():
            params = node["parameters"]
            self.assertEqual(4.2, node["typeVersion"], name)
            self.assertIs(False, params["options"]["redirect"]["redirect"]["followRedirects"], name)
            self.assertIs(False, params["options"]["allowUnauthorizedCerts"], name)
            self.assertTrue(
                any(
                    h["name"] == "X-N8N-Bridge-Token" and h["value"] == "__N8N_BRIDGE_TOKEN__"
                    for h in params["headerParameters"]["parameters"]
                ),
                name,
            )

        self.assertIs(False, self.nodes["Start Video Job"]["retryOnFail"])
        self.assertIs(False, self.nodes["Upload to YouTube"]["retryOnFail"])

        start_body = self.nodes["Start Video Job"]["parameters"]["jsonBody"]
        self.assertIn("$execution?.id", start_body)
        self.assertIn("n8n_workflow_id: $workflow.id", start_body)
        self.assertIn("captions_enabled:", start_body)
        self.assertIn("three_pilot_enabled:", start_body)
        self.assertIn("tts_voice:", start_body)
        self.assertIn("tts_speed:", start_body)
        self.assertIn("tts_provider:", start_body)
        self.assertIn("call_to_action:", start_body)
        self.assertIn("presenter:", start_body)
        self.assertIn("description_footer:", start_body)
        self.assertIn("theme_palette:", start_body)
        self.assertIn("script_model:", start_body)
        self.assertIn("research_enabled:", start_body)
        self.assertIn("research_recency_days:", start_body)
        self.assertIn("visual_focus:", start_body)

        upload = self.nodes["Upload to YouTube"]
        self.assertEqual({"youTubeOAuth2Api": {"id": "uM1kJq7q9N4HB3yG", "name": "YouTube account"}}, upload["credentials"])
        upload_body = upload["parameters"]["jsonBody"]
        self.assertIn('privacy_status: "private"', upload_body)
        self.assertIn("category_id:", upload_body)
        self.assertIn("caption_language:", upload_body)
        self.assertIn("caption_name:", upload_body)
        self.assertIn("upload_thumbnail:", upload_body)
        self.assertIn("upload_captions:", upload_body)
        self.assertNotIn("youtube_title", upload_body)

    def test_bounded_poll_loop_binary_preservation_and_release_registration(self):
        should_continue = self.nodes["Should Continue?"]["parameters"]["conditions"]["boolean"][0]
        self.assertIn("$runIndex < 55", should_continue["value1"])
        self.assertIn("5100000", should_continue["value1"])
        self.assertIn("poll_started_at_ms", should_continue["value1"])
        self.assertIs(True, should_continue["value2"])

        download = self.nodes["Download MP4"]["parameters"]["options"]["response"]["response"]
        self.assertEqual(("file", "data"), (download["responseFormat"], download["outputPropertyName"]))

        summary = self.nodes["Production Summary"]["parameters"]
        self.assertIs(True, summary["includeOtherFields"])
        self.assertEqual("selected", summary["include"])
        self.assertEqual("", summary["includeFields"])
        self.assertIs(False, summary["options"]["stripBinary"])
        summary_fields = {a["name"] for a in summary["assignments"]["assignments"]}
        self.assertTrue({
            "preview_ready", "job_id", "render_status", "stage", "outcome",
            "render_seconds", "total_elapsed_seconds", "download_path",
            "thumbnail_download_path", "subtitles_download_path", "upload_eligible",
        }.issubset(summary_fields))

        sources = release_sources(ROOT)
        self.assertIn("workflows/video-factory-production.json", sources)
        self.assertIn("helpers/assess_job_qc.py", sources)

    def test_import_helper_renders_api_safe_token_copy_outside_repo(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            out_path = Path(tmp) / "production.rendered.json"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts/import_video_factory_workflow.py"), str(WORKFLOW), str(out_path)],
                env={**os.environ, "N8N_BRIDGE_TOKEN": "test-render-token"},
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(0, proc.returncode, proc.stderr)
            rendered = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual({"name", "nodes", "connections", "settings"}, set(rendered))
            self.assertEqual("Video Factory - Production", rendered["name"])
            self.assertNotIn("__N8N_BRIDGE_TOKEN__", out_path.read_text(encoding="utf-8"))
            self.assertIn("test-render-token", out_path.read_text(encoding="utf-8"))

    @unittest.skipUnless(shutil.which("node"), "Node required to evaluate workflow expression")
    def test_start_body_expression_forwards_and_omits_optional_voice_speed_cta(self):
        expression = self.nodes["Start Video Job"]["parameters"]["jsonBody"]
        js = """
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const fn = Function('$json', '$workflow', '$execution', 'return (' + input.expression.slice(3, -2) + ')');
process.stdout.write(fn(input.fields, {id: 'wf-1'}, {id: 105}));
"""
        base_fields = {
            "topic": "Fixture",
            "duration_minutes": 0,
            "target_duration_seconds": 60,
            "spine_template": "",
            "audience": "",
            "key_points": [],
            "tone": "",
            "tts_voice": "",
            "tts_speed": 0,
            "tts_provider": "",
            "call_to_action": "",
            "seed_sources": [],
            "draft": False,
            "background_music": False,
            "captions_enabled": True,
            "three_pilot_enabled": False,
            "render_drawio_diagrams": False,
            "delivery_targets": [],
            "telegram_chat_id": "",
        }
        res_empty = subprocess.run(
            ["node", "-e", js],
            input=json.dumps({"expression": expression, "fields": base_fields}),
            text=True, capture_output=True, check=True, timeout=15,
        )
        payload_empty = json.loads(res_empty.stdout)
        for key in ("tts_voice", "tts_speed", "tts_provider", "call_to_action"):
            self.assertNotIn(key, payload_empty)

        override_fields = {
            **base_fields,
            "tts_voice": "bm_george",
            "tts_speed": 0.95,
            "tts_provider": "kokoro",
            "call_to_action": "Follow for more!",
        }
        res_set = subprocess.run(
            ["node", "-e", js],
            input=json.dumps({"expression": expression, "fields": override_fields}),
            text=True, capture_output=True, check=True, timeout=15,
        )
        payload_set = json.loads(res_set.stdout)
        self.assertEqual("bm_george", payload_set["tts_voice"])
        self.assertEqual(0.95, payload_set["tts_speed"])
        self.assertEqual("kokoro", payload_set["tts_provider"])
        self.assertEqual("Follow for more!", payload_set["call_to_action"])

    @unittest.skipUnless(shutil.which("node"), "Node required to evaluate workflow expression")
    def test_manual_and_form_triggers_evaluate_inputs_start_and_upload_bodies(self):
        assignments = self.nodes["Production Inputs"]["parameters"]["assignments"]["assignments"]
        start_expr = self.nodes["Start Video Job"]["parameters"]["jsonBody"]
        upload_expr = self.nodes["Upload to YouTube"]["parameters"]["jsonBody"]
        js = """
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
function evalExpr(val, ctx) {
  if (typeof val !== 'string' || !val.startsWith('={{')) return val;
  const code = val.slice(3, -2);
  const fn = Function('$json', '$workflow', '$execution', '$node', 'return (' + code + ')');
  return fn(ctx.json, {id: 'wf-prod'}, {id: 200}, ctx.nodes || {});
}
function evalInputs(rawFormJson) {
  const out = {};
  for (const item of input.assignments) {
    out[item.name] = evalExpr(item.value, {json: rawFormJson});
  }
  return out;
}
const manualInputs = evalInputs({});
const manualStart = JSON.parse(evalExpr(input.startExpr, {json: manualInputs}));
const manualUpload = JSON.parse(evalExpr(input.uploadExpr, {
  json: {job_id: 'job_1234abcd'},
  nodes: {'Production Inputs': {json: manualInputs}},
}));

const formPayload = {
  topic: 'Kubernetes Ingress Deep Dive',
  target_duration_seconds: '180 (3 min)',
  tts_voice: 'bm_george (UK Male - George)',
  tts_voice_custom: '',
  tts_speed: '0.95 (Relaxed)',
  tts_provider: 'kokoro (Local Kokoro-82M)',
  spine_template: 'walkthrough (Goal -> Steps -> Verify -> Rollback)',
  visual_focus: 'diagrams (Favor architecture & workflow diagrams)',
  theme_palette: 'emerald-ops (Dark Slate + Emerald)',
  script_model: 'anthropic/claude-sonnet-4',
  research_mode: 'on_30d (Enable - Last 30 days)',
  audience: 'SRE teams',
  tone: 'Clear and direct',
  key_points: 'Ingress controllers\\nTLS termination',
  presenter: 'Cloud Ops Lab',
  call_to_action: 'Subscribe for weekly infra deep dives',
  description_footer: 'Links: https://example.com',
  captions_enabled: 'true (On - Burned-in captions)',
  three_pilot_enabled: 'false (Off - Fast 2D render, default)',
  render_drawio_diagrams: 'false (Off - Sleek Remotion diagrams, default)',
  draft: 'false (Production 1080p quality)',
  background_music: 'true (On - Subtle music bed)',
  upload_to_youtube: 'true (Upload as Private for YouTube preview)',
  youtube_category_id: '27 (Education)',
  caption_language: 'es (Spanish)',
  caption_name: '',
};
const formInputs = evalInputs(formPayload);
const formStart = JSON.parse(evalExpr(input.startExpr, {json: formInputs}));
const formUpload = JSON.parse(evalExpr(input.uploadExpr, {
  json: {job_id: 'job_deadbeef'},
  nodes: {'Production Inputs': {json: formInputs}},
}));
process.stdout.write(JSON.stringify({manualInputs, manualStart, manualUpload, formInputs, formStart, formUpload}));
"""
        res = subprocess.run(
            ["node", "-e", js],
            input=json.dumps({"assignments": assignments, "startExpr": start_expr, "uploadExpr": upload_expr}),
            text=True, capture_output=True, check=True, timeout=15,
        )
        out = json.loads(res.stdout)
        manual_inputs = out["manualInputs"]
        self.assertIs(False, manual_inputs["upload_to_youtube"])
        self.assertIs(True, manual_inputs["download_mp4"])
        self.assertIs(True, manual_inputs["captions_enabled"])
        self.assertIs(False, manual_inputs["three_pilot_enabled"])
        self.assertEqual("am_liam", manual_inputs["tts_voice"])
        self.assertEqual(1.1, manual_inputs["tts_speed"])
        self.assertEqual("28", manual_inputs["youtube_category_id"])
        self.assertEqual("en", manual_inputs["caption_language"])
        self.assertEqual("English", manual_inputs["caption_name"])
        for omitted in ("presenter", "description_footer", "theme_palette", "script_model", "research_enabled", "research_recency_days", "visual_focus"):
            self.assertNotIn(omitted, out["manualStart"])
        self.assertEqual("28", out["manualUpload"]["category_id"])
        self.assertEqual("en", out["manualUpload"]["caption_language"])
        self.assertEqual("English", out["manualUpload"]["caption_name"])
        self.assertEqual("private", out["manualUpload"]["privacy_status"])

        form_start = out["formStart"]
        self.assertEqual("Kubernetes Ingress Deep Dive", form_start["topic"])
        self.assertEqual(180, form_start["target_duration_seconds"])
        self.assertEqual("bm_george", form_start["tts_voice"])
        self.assertEqual(0.95, form_start["tts_speed"])
        self.assertEqual("kokoro", form_start["tts_provider"])
        self.assertEqual("walkthrough", form_start["spine_template"])
        self.assertEqual("diagrams", form_start["visual_focus"])
        self.assertEqual("emerald-ops", form_start["theme_palette"])
        self.assertEqual("anthropic/claude-sonnet-4", form_start["script_model"])
        self.assertIs(True, form_start["research_enabled"])
        self.assertEqual(30, form_start["research_recency_days"])
        self.assertEqual(["Ingress controllers", "TLS termination"], form_start["key_points"])
        self.assertEqual("Cloud Ops Lab", form_start["presenter"])
        self.assertEqual("Links: https://example.com", form_start["description_footer"])
        self.assertIs(True, form_start["background_music"])
        self.assertEqual("27", out["formUpload"]["category_id"])
        self.assertEqual("es", out["formUpload"]["caption_language"])
        self.assertEqual("Spanish", out["formUpload"]["caption_name"])
        self.assertEqual("private", out["formUpload"]["privacy_status"])


if __name__ == "__main__":
    unittest.main()
