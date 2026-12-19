"""Offline contract and drift checks for the hardened production and upload workflow templates."""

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
UPLOAD_WORKFLOW = ROOT / "workflows" / "video-factory-upload-approved.json"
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
        cls.upload_raw = UPLOAD_WORKFLOW.read_bytes()
        cls.upload_workflow = json.loads(cls.upload_raw)
        cls.upload_nodes = {node["name"]: node for node in cls.upload_workflow["nodes"]}

    def test_export_matches_generator_and_has_unique_non_colliding_ids(self):
        generated = subprocess.check_output(
            [sys.executable, "scripts/build_production_workflow.py"], cwd=ROOT, timeout=20,
        )
        self.assertEqual(generated, self.raw)

        generated_upload = subprocess.check_output(
            [sys.executable, "scripts/build_upload_workflow.py"], cwd=ROOT, timeout=20,
        )
        self.assertEqual(generated_upload, self.upload_raw)

        def collect_ids(wf):
            ids = [wf["id"], *(node["id"] for node in wf["nodes"])]
            for node in wf["nodes"]:
                for field in node.get("parameters", {}).get("assignments", {}).get("assignments", []):
                    ids.append(field["id"])
            return ids

        all_sets = [
            ("production", collect_ids(self.workflow)),
            ("upload_approved", collect_ids(self.upload_workflow)),
            ("canonical", collect_ids(json.loads(CANONICAL.read_text(encoding="utf-8")))),
            ("feature", collect_ids(json.loads(FEATURE.read_text(encoding="utf-8")))),
        ]
        seen = set()
        for label, ids in all_sets:
            self.assertEqual(len(ids), len(set(ids)), label)
            self.assertFalse(seen.intersection(ids), label)
            seen.update(ids)

    def test_inactive_unpinned_hardened_http_and_private_upload_defaults(self):
        self.assertIs(False, self.workflow["active"])
        self.assertEqual({}, self.workflow["pinData"])
        self.assertEqual(5400, self.workflow["settings"]["executionTimeout"])

        assignments = {
            item["name"]: item["value"]
            for item in self.nodes["Production Inputs"]["parameters"]["assignments"]["assignments"]
        }
        self.assertIs(True, assignments["download_mp4"])
        self.assertEqual("private", assignments["youtube_privacy_status"])
        self.assertIs(False, assignments["youtube_made_for_kids"])
        self.assertIs(False, assignments["youtube_dry_run"])
        self.assertIn("Production Form", self.nodes)
        self.assertIn("Studio Webhook", self.nodes)
        self.assertIn("Capture Studio Input", self.nodes)
        self.assertIn("Fetch Studio Defaults", self.nodes)
        self.assertIn("Studio Inputs", self.nodes)
        self.assertIn("Start Studio Job", self.nodes)
        self.assertIn("Capture Trigger Input", self.nodes)
        self.assertIn("Fetch Saved Defaults", self.nodes)
        self.assertIn("Studio Poll Context", self.nodes)
        self.assertIn("Form Poll Context", self.nodes)
        self.assertIn("Job Poll Context", self.nodes)
        self.assertNotIn("From Studio Webhook?", self.nodes)
        self.assertIn("Respond to Studio", self.nodes)
        self.assertIn("Notify Telegram", self.nodes)
        self.assertIn("Notify Telegram Failure", self.nodes)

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
        self.assertEqual("0 (Auto - match topic and format)", form_fields["target_duration_seconds"]["defaultValue"])
        self.assertEqual("dropdown", form_fields["tts_voice"]["fieldType"])
        self.assertEqual("dropdown", form_fields["tts_speed"]["fieldType"])
        self.assertEqual("dropdown", form_fields["visual_focus"]["fieldType"])
        self.assertEqual("dropdown", form_fields["theme_palette"]["fieldType"])
        self.assertEqual("dropdown", form_fields["frame_color"]["fieldType"])
        self.assertEqual("dropdown", form_fields["script_model"]["fieldType"])
        self.assertEqual("dropdown", form_fields["reasoning_effort"]["fieldType"])
        self.assertEqual("dropdown", form_fields["research_mode"]["fieldType"])
        self.assertEqual("dropdown", form_fields["youtube_category_id"]["fieldType"])
        self.assertEqual("dropdown", form_fields["caption_language"]["fieldType"])

        conns = self.workflow["connections"]
        self.assertEqual([[{"node": "Capture Studio Input", "type": "main", "index": 0}]], conns["Studio Webhook"]["main"])
        self.assertEqual([[{"node": "Fetch Studio Defaults", "type": "main", "index": 0}]], conns["Capture Studio Input"]["main"])
        self.assertEqual([[{"node": "Studio Inputs", "type": "main", "index": 0}]], conns["Fetch Studio Defaults"]["main"])
        self.assertEqual([[{"node": "Start Studio Job", "type": "main", "index": 0}]], conns["Studio Inputs"]["main"])
        self.assertEqual([[{"node": "Respond to Studio", "type": "main", "index": 0}]], conns["Start Studio Job"]["main"])
        self.assertEqual([[{"node": "Studio Poll Context", "type": "main", "index": 0}]], conns["Respond to Studio"]["main"])
        self.assertEqual([[{"node": "Job Poll Context", "type": "main", "index": 0}]], conns["Studio Poll Context"]["main"])
        self.assertEqual([[{"node": "Capture Trigger Input", "type": "main", "index": 0}]], conns["Production Form"]["main"])
        self.assertEqual([[{"node": "Capture Trigger Input", "type": "main", "index": 0}]], conns["Manual Trigger"]["main"])
        self.assertEqual([[{"node": "Fetch Saved Defaults", "type": "main", "index": 0}]], conns["Capture Trigger Input"]["main"])
        self.assertEqual([[{"node": "Production Inputs", "type": "main", "index": 0}]], conns["Fetch Saved Defaults"]["main"])
        self.assertEqual([[{"node": "Form Poll Context", "type": "main", "index": 0}]], conns["Start Video Job"]["main"])
        self.assertEqual([[{"node": "Job Poll Context", "type": "main", "index": 0}]], conns["Form Poll Context"]["main"])
        self.assertEqual([[{"node": "Wait", "type": "main", "index": 0}]], conns["Job Poll Context"]["main"])

        # n8n 2.11.2 FormTrigger rejects GET /form/... whenever respondToWebhook is reachable from Production Form.
        def reachable_from(start: str) -> set[str]:
            seen = set()
            stack = [start]
            while stack:
                cur = stack.pop()
                for branch in conns.get(cur, {}).get("main", []):
                    for edge in branch:
                        nxt = edge["node"]
                        if nxt not in seen:
                            seen.add(nxt)
                            stack.append(nxt)
            return seen

        form_reach = reachable_from("Production Form")
        manual_reach = reachable_from("Manual Trigger")
        studio_reach = reachable_from("Studio Webhook")
        self.assertFalse(
            any(self.nodes[n]["type"] == "n8n-nodes-base.respondToWebhook" for n in form_reach),
            "respondToWebhook must never be reachable from Production Form",
        )
        self.assertFalse(any(self.nodes[n]["type"] == "n8n-nodes-base.respondToWebhook" for n in manual_reach))
        self.assertIn("Job Poll Context", form_reach)
        self.assertIn("Wait", form_reach)
        self.assertIn("Respond to Studio", studio_reach)
        self.assertIn("Job Poll Context", studio_reach)
        self.assertIn("Wait", studio_reach)
        self.assertEqual([[{"node": "Notify Telegram Failure", "type": "main", "index": 0}]], conns["Job Failed"]["main"])
        self.assertEqual([[{"node": "Stop Failed Production", "type": "main", "index": 0}]], conns["Notify Telegram Failure"]["main"])
        self.assertEqual(
            [[
                {"node": "Should Upload to YouTube?", "type": "main", "index": 0},
                {"node": "Notify Telegram", "type": "main", "index": 0},
            ]],
            conns["Production Summary"]["main"],
        )

        # Dead SEO override fields must not exist in Production Inputs.
        for dead in ("youtube_title", "youtube_description", "youtube_tags"):
            self.assertNotIn(dead, assignments)

        http_nodes = {
            name: node for name, node in self.nodes.items()
            if node["type"] == "n8n-nodes-base.httpRequest"
        }
        self.assertEqual(
            {
                "Fetch Studio Defaults",
                "Start Studio Job",
                "Fetch Saved Defaults",
                "Start Video Job",
                "Check Status",
                "Download MP4",
                "Notify Telegram",
                "Notify Telegram Failure",
                "Upload to YouTube",
            },
            set(http_nodes),
        )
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

        for name in ("Fetch Studio Defaults", "Fetch Saved Defaults", "Notify Telegram", "Notify Telegram Failure"):
            self.assertEqual("continueRegularOutput", self.nodes[name]["onError"], name)
            self.assertIs(True, self.nodes[name]["parameters"]["options"]["response"]["response"]["neverError"], name)

        self.assertIs(False, self.nodes["Start Studio Job"]["retryOnFail"])

        self.assertIs(False, self.nodes["Start Video Job"]["retryOnFail"])
        self.assertIs(False, self.nodes["Upload to YouTube"]["retryOnFail"])
        self.assertIs(False, self.nodes["Notify Telegram"]["retryOnFail"])
        self.assertIs(False, self.nodes["Notify Telegram Failure"]["retryOnFail"])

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

    def test_upload_approved_workflow_contract(self):
        self.assertIs(False, self.upload_workflow["active"])
        self.assertEqual({}, self.upload_workflow["pinData"])
        self.assertEqual(1200, self.upload_workflow["settings"]["executionTimeout"])
        self.assertEqual(
            {
                "Upload Webhook",
                "Validate Upload Request",
                "Is Valid Upload Request?",
                "Respond Invalid Request",
                "Upload to YouTube",
                "Respond Upload Result",
            },
            set(self.upload_nodes),
        )
        upload = self.upload_nodes["Upload to YouTube"]
        self.assertEqual("http://10.0.2.2:50092/youtube/upload", upload["parameters"]["url"])
        self.assertIs(False, upload["retryOnFail"])
        self.assertEqual("continueRegularOutput", upload["onError"])
        self.assertIn('privacy_status: "private"', upload["parameters"]["jsonBody"])
        self.assertEqual({"youTubeOAuth2Api": {"id": "uM1kJq7q9N4HB3yG", "name": "YouTube account"}}, upload["credentials"])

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
        self.assertIn("workflows/video-factory-upload-approved.json", sources)
        self.assertIn("helpers/video_factory_studio.py", sources)
        self.assertIn("systemd/video-factory-studio.service", sources)
        self.assertIn("helpers/assess_job_qc.py", sources)

    def test_import_helper_renders_api_safe_token_copy_outside_repo(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            for workflow_path, expected_name in (
                (WORKFLOW, "Video Factory - Production"),
                (UPLOAD_WORKFLOW, "Video Factory - Upload Approved"),
            ):
                out_path = Path(tmp) / f"{workflow_path.stem}.rendered.json"
                proc = subprocess.run(
                    [sys.executable, str(ROOT / "scripts/import_video_factory_workflow.py"), str(workflow_path), str(out_path)],
                    env={**os.environ, "N8N_BRIDGE_TOKEN": "test-render-token"},
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(0, proc.returncode, proc.stderr)
                rendered = json.loads(out_path.read_text(encoding="utf-8"))
                self.assertEqual({"name", "nodes", "connections", "settings"}, set(rendered))
                self.assertEqual(expected_name, rendered["name"])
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
    def test_manual_form_and_studio_webhook_coalesce_defaults_and_upload_validation(self):
        capture_assignments = self.nodes["Capture Trigger Input"]["parameters"]["assignments"]["assignments"]
        studio_capture_assignments = self.nodes["Capture Studio Input"]["parameters"]["assignments"]["assignments"]
        inputs_assignments = self.nodes["Production Inputs"]["parameters"]["assignments"]["assignments"]
        studio_inputs_assignments = self.nodes["Studio Inputs"]["parameters"]["assignments"]["assignments"]
        form_poll_ctx_assignments = self.nodes["Form Poll Context"]["parameters"]["assignments"]["assignments"]
        studio_poll_ctx_assignments = self.nodes["Studio Poll Context"]["parameters"]["assignments"]["assignments"]
        job_poll_ctx_assignments = self.nodes["Job Poll Context"]["parameters"]["assignments"]["assignments"]
        start_expr = self.nodes["Start Video Job"]["parameters"]["jsonBody"]
        studio_start_expr = self.nodes["Start Studio Job"]["parameters"]["jsonBody"]
        upload_expr = self.nodes["Upload to YouTube"]["parameters"]["jsonBody"]
        validate_assignments = self.upload_nodes["Validate Upload Request"]["parameters"]["assignments"]["assignments"]
        respond_expr = self.upload_nodes["Respond Upload Result"]["parameters"]["responseBody"]
        js = """
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
function evalExpr(val, ctx) {
  if (typeof val !== 'string' || !val.startsWith('={{')) return val;
  const code = val.slice(3, -2);
  const fn = Function('$json', '$workflow', '$execution', '$node', 'return (' + code + ')');
  return fn(ctx.json, {id: 'wf-prod'}, {id: 200}, ctx.nodes || {});
}
function evalSet(assignments, ctx) {
  const out = {};
  for (const item of assignments) {
    out[item.name] = evalExpr(item.value, ctx);
  }
  return out;
}
function runPipeline(triggerJson, defaultsJson, isStudio) {
  const capAssignments = isStudio ? input.studioCaptureAssignments : input.captureAssignments;
  const capNodeName = isStudio ? 'Capture Studio Input' : 'Capture Trigger Input';
  const inpAssignments = isStudio ? input.studioInputsAssignments : input.inputsAssignments;
  const inpNodeName = isStudio ? 'Studio Inputs' : 'Production Inputs';
  const startNodeName = isStudio ? 'Start Studio Job' : 'Start Video Job';
  const branchCtxAssignments = isStudio ? input.studioPollCtxAssignments : input.formPollCtxAssignments;
  const captured = evalSet(capAssignments, {json: triggerJson});
  const inputs = evalSet(inpAssignments, {
    json: defaultsJson,
    nodes: {[capNodeName]: {json: captured}},
  });
  const start = JSON.parse(evalExpr(isStudio ? input.studioStartExpr : input.startExpr, {json: inputs}));
  const branchCtx = evalSet(branchCtxAssignments, {
    json: {job_id: 'job_1234abcd', status: 'queued'},
    nodes: {[inpNodeName]: {json: inputs}, [startNodeName]: {json: {job_id: 'job_1234abcd', status: 'queued'}}},
  });
  const jobPollCtx = evalSet(input.jobPollCtxAssignments, {json: branchCtx});
  const upload = JSON.parse(evalExpr(input.uploadExpr, {
    json: {job_id: jobPollCtx.job_id},
    nodes: {'Job Poll Context': {json: jobPollCtx}},
  }));
  return {captured, inputs, start, jobPollCtx, upload};
}

const manualOutage = runPipeline({}, {error: {status: 502}});
const savedDefaults = {
  ok: true,
  defaults: {
    target_duration_seconds: 120,
    tts_voice: 'bf_emma',
    tts_speed: 1.0,
    tts_provider: 'kokoro',
    spine_template: 'how_it_works',
    visual_focus: 'code',
    theme_palette: 'teal-frost',
    frame_color: 'purple',
    script_model: 'google/gemini-3.8-flash',
    reasoning_effort: 'low',
    research_mode: 'on_7d',
    audience: 'Infra Engineers',
    tone: 'Concise',
    presenter: 'Saved Channel',
    call_to_action: 'Saved CTA',
    description_footer: 'Saved Footer',
    captions_enabled: false,
    three_pilot_enabled: false,
    render_drawio_diagrams: false,
    draft: false,
    background_music: true,
    youtube_category_id: '27',
    caption_language: 'fr',
    caption_name: 'French',
    upload_thumbnail: true,
    upload_captions: true,
  },
};
const manualWithDefaults = runPipeline({}, savedDefaults);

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
  frame_color: 'cyan (Neon Cyan)',
  script_model: 'google/gemini-4-hydrogen',
  reasoning_effort: 'minimal (Lowest thinking cost)',
  research_mode: 'on_30d (Enable - Last 30 days)',
  audience: 'SRE teams',
  tone: 'Clear and direct',
  key_points: 'Ingress controllers\\nTLS termination',
  presenter: '',
  call_to_action: 'Subscribe for weekly infra deep dives',
  description_footer: 'Links: https://example.com',
  captions_enabled: 'true (On - Burned-in captions)',
  three_pilot_enabled: 'false (Off - Fast 2D render, default)',
  render_drawio_diagrams: 'false (Off - Sleek Remotion diagrams, default)',
  draft: 'false (Production 1080p quality)',
  background_music: 'true (On - Subtle music bed)',
  upload_to_youtube: 'true (Upload as Private for YouTube preview)',
  youtube_category_id: '26 (Howto & Style)',
  caption_language: 'es (Spanish)',
  caption_name: '',
};
const formRun = runPipeline(formPayload, savedDefaults);
const autoForm = runPipeline({...formPayload, target_duration_seconds:'0 (Auto)', research_mode:'auto',
  spine_template:'auto', theme_palette:'auto', visual_focus:'auto'}, savedDefaults);

const studioWebhookRun = runPipeline({
  headers: {'content-type': 'application/json', 'x-video-factory-studio': '1'},
  body: {
    _source: 'video_factory_studio',
    topic: 'Cilium eBPF Datapath',
    theme_palette: '',
    upload_to_youtube: true,
    key_points: ['XDP fast path', 'Socket LB'],
  },
}, savedDefaults, true);

const studioWebhookMissingHeader = runPipeline({
  headers: {'content-type': 'application/json'},
  body: {_source: 'video_factory_studio', topic: 'Forged Cross-Origin Job'},
}, savedDefaults, true);

const studioWebhookBrowserOrigin = runPipeline({
  headers: {'content-type': 'application/json', 'x-video-factory-studio': '1', 'origin': 'https://evil.example', 'sec-fetch-site': 'cross-site'},
  body: {_source: 'video_factory_studio', topic: 'Forged Origin Job'},
}, savedDefaults, true);

const uploadValid = evalSet(input.validateAssignments, {
  json: {headers: {'content-type': 'application/json', 'x-video-factory-studio': '1'}, body: {job_id: 'job_aabb1122', confirm: true, dry_run: true}},
});
const uploadBad = evalSet(input.validateAssignments, {
  json: {headers: {'content-type': 'application/json', 'x-video-factory-studio': '1'}, body: {job_id: '../evil', confirm: true}},
});
const uploadMissingHeader = evalSet(input.validateAssignments, {
  json: {headers: {'content-type': 'text/plain', 'origin': 'https://evil.example', 'sec-fetch-site': 'cross-site'}, body: {job_id: 'job_aabb1122', confirm: true}},
});
const uploadResp = JSON.parse(evalExpr(input.respondExpr, {json: {statusCode: 409, body: {ok: false, error: 'qc_record_not_passed'}}}));

process.stdout.write(JSON.stringify({
  manualOutage, manualWithDefaults, formRun, autoForm, studioWebhookRun, studioWebhookMissingHeader, studioWebhookBrowserOrigin, uploadValid, uploadBad, uploadMissingHeader, uploadResp
}));
"""
        res = subprocess.run(
            ["node", "-e", js],
            input=json.dumps({
                "captureAssignments": capture_assignments,
                "studioCaptureAssignments": studio_capture_assignments,
                "inputsAssignments": inputs_assignments,
                "studioInputsAssignments": studio_inputs_assignments,
                "formPollCtxAssignments": form_poll_ctx_assignments,
                "studioPollCtxAssignments": studio_poll_ctx_assignments,
                "jobPollCtxAssignments": job_poll_ctx_assignments,
                "startExpr": start_expr,
                "studioStartExpr": studio_start_expr,
                "uploadExpr": upload_expr,
                "validateAssignments": validate_assignments,
                "respondExpr": respond_expr,
            }),
            text=True, capture_output=True, check=True, timeout=15,
        )
        out = json.loads(res.stdout)

        # Manual trigger without Studio falls back cleanly to original defaults.
        manual_inputs = out["manualOutage"]["inputs"]
        self.assertIs(False, manual_inputs["upload_to_youtube"])
        self.assertIs(False, manual_inputs["captions_enabled"])
        self.assertIs(False, manual_inputs["_from_studio_webhook"])
        self.assertEqual(0, out["manualOutage"]["start"]["target_duration_seconds"])
        self.assertEqual("am_liam", manual_inputs["tts_voice"])
        self.assertEqual(1.1, manual_inputs["tts_speed"])
        self.assertEqual("28", manual_inputs["youtube_category_id"])
        self.assertEqual("en", manual_inputs["caption_language"])
        self.assertEqual("English", manual_inputs["caption_name"])
        for omitted in (
            "presenter", "description_footer", "theme_palette", "frame_color",
            "script_model", "reasoning_effort", "research_enabled", "research_recency_days", "visual_focus",
        ):
            self.assertNotIn(omitted, out["manualOutage"]["start"])

        # Manual trigger WITH saved Studio defaults inherits them.
        m_saved = out["manualWithDefaults"]["start"]
        self.assertEqual(120, m_saved["target_duration_seconds"])
        self.assertEqual("bf_emma", m_saved["tts_voice"])
        self.assertEqual("code", m_saved["visual_focus"])
        self.assertEqual("teal-frost", m_saved["theme_palette"])
        self.assertEqual("purple", m_saved["frame_color"])
        self.assertEqual("google/gemini-3.8-flash", m_saved["script_model"])
        self.assertEqual("low", m_saved["reasoning_effort"])
        self.assertIs(False, m_saved["captions_enabled"])
        self.assertIs(True, m_saved["research_enabled"])
        self.assertEqual(7, m_saved["research_recency_days"])
        self.assertEqual("Saved Channel", m_saved["presenter"])
        self.assertIs(False, out["manualWithDefaults"]["inputs"]["upload_to_youtube"])

        automatic = out["autoForm"]["start"]
        self.assertEqual(0, automatic["target_duration_seconds"])
        self.assertEqual("", automatic["spine_template"])
        for key in ("research_enabled", "research_recency_days", "theme_palette", "visual_focus"):
            self.assertNotIn(key, automatic)

        # Production form overrides non-empty fields and coalesces blank text fields from saved defaults.
        form_start = out["formRun"]["start"]
        self.assertEqual("Kubernetes Ingress Deep Dive", form_start["topic"])
        self.assertEqual(180, form_start["target_duration_seconds"])
        self.assertEqual("bm_george", form_start["tts_voice"])
        self.assertEqual(0.95, form_start["tts_speed"])
        self.assertEqual("walkthrough", form_start["spine_template"])
        self.assertEqual("diagrams", form_start["visual_focus"])
        self.assertEqual("emerald-ops", form_start["theme_palette"])
        self.assertEqual("cyan", form_start["frame_color"])
        self.assertEqual("google/gemini-4-hydrogen", form_start["script_model"])
        self.assertEqual("minimal", form_start["reasoning_effort"])
        self.assertIs(True, form_start["captions_enabled"])
        self.assertIs(True, form_start["research_enabled"])
        self.assertEqual(30, form_start["research_recency_days"])
        self.assertEqual("Saved Channel", form_start["presenter"])
        self.assertIs(True, out["formRun"]["inputs"]["upload_to_youtube"])
        self.assertEqual("26", out["formRun"]["upload"]["category_id"])
        self.assertEqual("es", out["formRun"]["upload"]["caption_language"])
        self.assertEqual("Spanish", out["formRun"]["upload"]["caption_name"])

        # Studio webhook respects explicit "" override (theme_palette), inherits omitted defaults, and blocks upload_to_youtube.
        st_in = out["studioWebhookRun"]["inputs"]
        st_start = out["studioWebhookRun"]["start"]
        self.assertIs(True, st_in["_from_studio_webhook"])
        self.assertIs(False, st_in["_unauthorized_webhook"])
        self.assertIs(False, st_in["upload_to_youtube"])
        self.assertEqual("Cilium eBPF Datapath", st_start["topic"])
        self.assertEqual("bf_emma", st_start["tts_voice"])
        self.assertNotIn("theme_palette", st_start)
        self.assertEqual(["XDP fast path", "Socket LB"], st_start["key_points"])

        # Unauthorized or cross-origin Studio Webhook requests are blocked before starting any job.
        self.assertIs(True, out["studioWebhookMissingHeader"]["inputs"]["_unauthorized_webhook"])
        self.assertEqual({"topic": ""}, out["studioWebhookMissingHeader"]["start"])
        self.assertIs(True, out["studioWebhookBrowserOrigin"]["inputs"]["_unauthorized_webhook"])
        self.assertEqual({"topic": ""}, out["studioWebhookBrowserOrigin"]["start"])

        # Upload webhook validation.
        self.assertIs(True, out["uploadValid"]["valid"])
        self.assertEqual("private", out["uploadValid"]["privacy_status"])
        self.assertIs(False, out["uploadBad"]["valid"])
        self.assertIs(False, out["uploadMissingHeader"]["valid"])
        self.assertEqual({"ok": False, "error": "qc_record_not_passed"}, out["uploadResp"])


if __name__ == "__main__":
    unittest.main()
