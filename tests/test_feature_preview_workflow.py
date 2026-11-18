"""Offline contract and drift checks for the fixed feature-preview export."""

import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from test_n8n_bridge_drawio_config import load_bridge_module_without_drawio_env
from test_videojob_wait_limits import load_videojob_module


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "workflows" / "video-factory-feature-preview.json"
CANONICAL = ROOT / "workflows" / "video-factory-run-and-preview.json"


class FeaturePreviewWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = WORKFLOW.read_bytes()
        cls.workflow = json.loads(cls.raw)
        cls.nodes = {node["name"]: node for node in cls.workflow["nodes"]}

    def test_export_matches_generator_and_does_not_reuse_canonical_ids(self):
        result = subprocess.check_output(
            [sys.executable, "scripts/build_feature_preview_workflow.py"], cwd=ROOT, timeout=20,
        )
        self.assertEqual(result, self.raw)
        canonical = json.loads(CANONICAL.read_text(encoding="utf-8"))

        def ids(workflow):
            return [workflow["id"], *(node["id"] for node in workflow["nodes"])]

        export_ids = ids(self.workflow)
        self.assertEqual(len(export_ids), len(set(export_ids)))
        self.assertFalse(set(export_ids).intersection(ids(canonical)))

    def test_inactive_unpinned_and_only_authenticated_local_preview_routes(self):
        self.assertIs(self.workflow["active"], False)
        self.assertEqual({}, self.workflow["pinData"])
        self.assertTrue(0 < self.workflow["settings"]["executionTimeout"] <= 3600)
        self.assertNotRegex(self.raw.decode(), r"(?i)/youtube/upload|upload_to_youtube|youtubeOAuth2Api")
        self.assertTrue(all("credentials" not in node and node.get("onError", "stopWorkflow") == "stopWorkflow"
                            for node in self.nodes.values()))
        self.assertEqual(["Manual Trigger"], [name for name, node in self.nodes.items()
                         if node["type"].endswith("Trigger")])
        http = {name: node["parameters"] for name, node in self.nodes.items()
                if node["type"] == "n8n-nodes-base.httpRequest"}
        self.assertEqual({
            "Start Video Job": ("POST", "http://10.0.2.2:50092/videojob/start"),
            "Check Status": ("GET", '=http://10.0.2.2:50092/videojob/status/{{$node["Start Video Job"].json["job_id"]}}?view=preview'),
            "Download MP4": ("GET", '=http://10.0.2.2:50092/videojob/download/{{$node["Start Video Job"].json["job_id"]}}'),
        }, {name: (params.get("method", "GET"), params["url"]) for name, params in http.items()})
        for params in http.values():
            self.assertEqual([{"name": "X-N8N-Bridge-Token", "value": "__N8N_BRIDGE_TOKEN__"}],
                             params["headerParameters"]["parameters"])
            self.assertIs(False, params["options"]["redirect"]["redirect"]["followRedirects"])
        self.assertIs(False, self.nodes["Start Video Job"]["retryOnFail"])

    def test_branch_graph_has_no_extras_and_propagates_failed_job(self):
        edges = self.workflow["connections"]
        self.assertEqual({
            "Manual Trigger": [["Video Inputs"]],
            "Video Inputs": [["Start Video Job"]],
            "Start Video Job": [["Wait"]],
            "Wait": [["Check Status"]],
            "Check Status": [["Is Done?"]],
            "Is Done?": [["Should Download MP4?"], ["Should Continue?"]],
            "Should Continue?": [["Wait"], ["Job Failed"]],
            "Job Failed": [["Stop Failed Preview"]],
            "Should Download MP4?": [["Download MP4"], ["Preview Summary"]],
            "Download MP4": [["Preview Summary"]],
        }, {name: [[edge["node"] for edge in branch] for branch in output["main"]]
            for name, output in edges.items()})
        self.assertEqual(set(edges) | {"Preview Summary", "Stop Failed Preview"}, self.nodes.keys())
        self.assertEqual("n8n-nodes-base.stopAndError", self.nodes["Stop Failed Preview"]["type"])
        self.assertEqual({"amount": 90, "unit": "seconds"}, self.nodes["Wait"]["parameters"])
        download = self.nodes["Download MP4"]["parameters"]["options"]["response"]["response"]
        self.assertEqual(("file", "data"), (download["responseFormat"], download["outputPropertyName"]))
        summary = self.nodes["Preview Summary"]["parameters"]
        self.assertEqual((True, "selected", "", False), (
            summary["includeOtherFields"], summary["include"], summary["includeFields"], summary["options"]["stripBinary"],
        ))

    def run_expressions(self, code):
        result = subprocess.check_output(["node", "-e", r"""
const assert = require('node:assert/strict');
const w = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const nodes = Object.fromEntries(w.nodes.map(n => [n.name, n]));
const inputs = Object.fromEntries(nodes['Video Inputs'].parameters.assignments.assignments.map(a => [a.name, a.value]));
function evaluate(value, variables) {
  return new Function(...Object.keys(variables), 'return (' + value.slice(3, -2) + ')')(...Object.values(variables));
}
""" + code], input=self.raw, timeout=20)
        return json.loads(result)

    def test_evaluated_body_reaches_generate_via_bridge_and_uses_live_identity(self):
        body = self.run_expressions(r"""
const expression = nodes['Start Video Job'].parameters.jsonBody;
const inbound = {...inputs, n8n_execution_id: 'stale', n8n_workflow_id: 'stale',
                 upload_to_youtube: true, telegram_chat_id: 'untrusted', delivery_targets:['telegram'],
                 captions_enabled:false, three_pilot_enabled:false, visual_test_preset:'untrusted'};
const start = ($execution, $workflow) => JSON.parse(evaluate(expression, {$json: inbound, $execution, $workflow}));
assert.deepEqual(start({}, {id:'actual-workflow'}), {});
assert.deepEqual(start({id:42}, {}), {});
assert.equal(start({id:43}, {id:'actual-workflow'}).n8n_execution_id, '43');
assert.equal(inputs.download_mp4, true);
console.log(JSON.stringify(start({id:42}, {id:'actual-workflow'})));
""")
        self.assertEqual("42", body["n8n_execution_id"])
        self.assertEqual("actual-workflow", body["n8n_workflow_id"])
        bridge = load_bridge_module_without_drawio_env()
        cli = load_videojob_module()
        cmd = bridge._build_videojob_start(body)
        args = cli.build_parser().parse_args(cmd[1:])
        with patch.object(cli, "request_json", return_value={}) as request, patch.object(cli, "emit"):
            args.func(args)
        method, path, payload = request.call_args.args
        self.assertEqual(("POST", "/generate"), (method, path))
        self.assertEqual(f"n8n:{bridge.N8N_INSTANCE_ID}:actual-workflow:42", payload["idempotency_key"])
        self.assertEqual("42", payload["n8n_execution_id"])
        self.assertEqual("lease-showcase-v1", payload["visual_test_preset"])
        self.assertEqual((0, 60, []), (payload["duration_minutes"], payload["target_duration_seconds"], payload["delivery_targets"]))
        for flag in ("captions_enabled", "three_pilot_enabled"):
            self.assertIs(True, payload[flag])
        for flag in ("draft", "background_music", "render_drawio_diagrams"):
            # The helper represents false Draw.io by omitting the opt-in flag.
            self.assertIs(False, body[flag])
            self.assertIs(False, payload.get(flag, False))
        for field in ("telegram_chat_id", "upload_to_youtube", "openai_api_key"):
            self.assertNotIn(field, payload)
        for point, expected in zip(payload["key_points"], (
            "motion-request-flow", "Shiki TypeScript", "ELK", 'approved_terminal_fixtures: ["vf-lease-verify-v1"]',
            "motion-worker-scale", "motion-failure-recovery", "motion-three-architecture",
            "caption cues and a short, high-contrast thumbnail",
        ), strict=True):
            self.assertIn(expected, point)
            self.assertIn(point, body["key_points"])

    def test_actual_poll_and_failure_expressions_are_bounded_and_safe(self):
        result = self.run_expressions(r"""
const condition = nodes['Should Continue?'].parameters.conditions.boolean[0];
const keep = (status, age, $runIndex) => evaluate(condition.value1, {
  $json:{status}, $node:{'Video Inputs':{json:{preview_started_at_ms:age === null ? undefined : 4000000-age}}},
  $runIndex, Date:{now:() => 4000000}
}) === condition.value2;
const errorFields = nodes['Job Failed'].parameters.assignments.assignments;
const failure = status => Object.fromEntries(errorFields.filter(a => ['render_status','error_message'].includes(a.name))
  .map(a => [a.name, evaluate(a.value, {$json:{status}})]));
assert.equal(keep('queued', 1000, 0), true);
assert.equal(keep('processing', 3299999, 34), true);
assert.equal(keep('running', 3300000, 34), false);
assert.equal(keep('running', 1000, 35), false);
assert.equal(keep('queued', null, 0), false);
for (const status of ['failed', 'completed', 'private-detail']) assert.equal(keep(status, 1000, 0), false);
assert.deepEqual(failure('running'), {render_status:'running',error_message:'preview_poll_limit_reached_or_unavailable'});
assert.deepEqual(failure('failed'), {render_status:'failed',error_message:'preview_job_not_completed'});
assert.deepEqual(failure('private-detail'), {render_status:'unknown',error_message:'preview_job_not_completed'});
console.log('true');
""")
        self.assertIs(True, result)
