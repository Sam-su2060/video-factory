import json
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / "workflows" / "video-factory-run-and-preview.json"


class StartPollLoopContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
        cls.nodes = {node["name"]: node for node in cls.workflow["nodes"]}
        cls.connections = cls.workflow["connections"]

    def test_execution_timeout(self):
        self.assertEqual(self.workflow["settings"]["executionTimeout"], 2700)

    def test_no_synchronous_run_video_job_node(self):
        self.assertNotIn("Run Video Job", self.nodes)

    def test_start_video_job_node_exists(self):
        node = self.nodes["Start Video Job"]
        self.assertEqual("n8n-nodes-base.httpRequest", node["type"])
        self.assertEqual("POST", node["parameters"]["method"])
        self.assertIn("/videojob/start", node["parameters"]["url"])
        headers = node["parameters"]["headerParameters"]["parameters"]
        self.assertTrue(
            any(h["name"] == "X-N8N-Bridge-Token" and h["value"] == "__N8N_BRIDGE_TOKEN__" for h in headers)
        )

    def test_wait_node_exists(self):
        node = self.nodes["Wait"]
        self.assertEqual("n8n-nodes-base.wait", node["type"])
        self.assertEqual(node["parameters"]["amount"], 90)
        self.assertEqual(node["parameters"]["unit"], "seconds")

    def test_check_status_node_exists(self):
        node = self.nodes["Check Status"]
        self.assertEqual("n8n-nodes-base.httpRequest", node["type"])
        self.assertIn("/videojob/status/", node["parameters"]["url"])
        headers = node["parameters"]["headerParameters"]["parameters"]
        self.assertTrue(
            any(h["name"] == "X-N8N-Bridge-Token" and h["value"] == "__N8N_BRIDGE_TOKEN__" for h in headers)
        )

    def test_is_done_if_node_exists(self):
        node = self.nodes["Is Done?"]
        self.assertEqual("n8n-nodes-base.if", node["type"])

    def test_should_continue_if_node_exists(self):
        node = self.nodes["Should Continue?"]
        self.assertEqual("n8n-nodes-base.if", node["type"])
        conditions = node["parameters"]["conditions"]
        string_conds = conditions["string"]
        self.assertNotIn("options", conditions)
        self.assertEqual(node["parameters"].get("combineOperation"), "any")
        checked_values = {c["value2"] for c in string_conds}
        self.assertIn("processing", checked_values)
        self.assertIn("queued", checked_values)
        self.assertIn("running", checked_values)

    def test_loop_connections(self):
        conns = self.connections
        self.assertEqual("Wait", conns["Start Video Job"]["main"][0][0]["node"])
        self.assertEqual("Check Status", conns["Wait"]["main"][0][0]["node"])
        is_done_outputs = conns["Is Done?"]["main"]
        self.assertEqual("Should Download MP4?", is_done_outputs[0][0]["node"])
        self.assertEqual("Should Continue?", is_done_outputs[1][0]["node"])
        should_continue_outputs = conns["Should Continue?"]["main"]
        self.assertEqual("Wait", should_continue_outputs[0][0]["node"])
        self.assertEqual("Job Failed", should_continue_outputs[1][0]["node"])
        self.assertEqual("Stop Failed Preview", conns["Job Failed"]["main"][0][0]["node"])
        self.assertEqual("n8n-nodes-base.stopAndError", self.nodes["Stop Failed Preview"]["type"])

    def test_download_mp4_follows_literal_boolean_gate(self):
        self.assertIn("Download MP4", self.nodes)
        self.assertEqual("Should Download MP4?", self._upstream_of("Download MP4"))
        outputs = self.connections["Should Download MP4?"]["main"]
        self.assertEqual("Download MP4", outputs[0][0]["node"])
        self.assertEqual("Preview Summary", outputs[1][0]["node"])

    def test_preview_summary_follows_download(self):
        self.assertEqual("Download MP4", self._upstream_of("Preview Summary"))

    def test_pinned_http_file_and_set_binary_contract(self):
        download = self.nodes["Download MP4"]
        self.assertEqual(4.2, download["typeVersion"])
        self.assertNotIn("responseFormat", download["parameters"])
        response = download["parameters"]["options"]["response"]["response"]
        self.assertEqual("file", response["responseFormat"])
        self.assertEqual("data", response["outputPropertyName"])
        summary = self.nodes["Preview Summary"]
        self.assertEqual(3.4, summary["typeVersion"])
        parameters = summary["parameters"]
        # Pinned 2.11.2: includeOtherFields:false sets include=none, dropping
        # binary even with stripBinary:false. Select no JSON fields instead.
        self.assertIs(True, parameters["includeOtherFields"])
        self.assertEqual("selected", parameters["include"])
        self.assertEqual("", parameters["includeFields"])
        self.assertIs(False, parameters["options"]["stripBinary"])
        self.assertTrue(self.nodes["Check Status"]["parameters"]["url"].endswith("?view=preview"))

    def run_js(self, script):
        completed = subprocess.run(["node", "-e", script], input=json.dumps(self.workflow),
                                   text=True, capture_output=True, timeout=20, check=True)
        return json.loads(completed.stdout)

    def test_actual_expressions_and_branches_preserve_job_without_download(self):
        result = self.run_js(r'''
const assert = require('node:assert/strict');
const w = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const nodes = Object.fromEntries(w.nodes.map(n => [n.name, n]));
const job = 'job_12abcdef';
const secret = 'PRIVATE /private/path https://example.invalid/session?token=secret';
const inputs = Object.fromEntries(nodes['Video Inputs'].parameters.assignments.assignments.map(a => [a.name,a.value]));
const report = {job_id:job,status:'completed',qc:{upload_qc_status:'blocked',quality_status:'fail',
    quality_diagnostic_status:'fail',mix_diagnostic_status:'fail',final_text_check_status:'fail'},
  thumbnail_status:'reported_absent',
  requested_duration_seconds:360,measured_duration_seconds:318.033,
  seo:{title_present:true,thumbnail_text_present:true,pinned_comment_present:true},
  download:{path:'/videojob/download/'+job,header_auth_required:true}, error:secret,stderr:secret,
  output_path:secret,session_url:secret,seo_private:secret,upload_eligible:true};
function evaluate(value, item, refs) {
  if (typeof value !== 'string' || !value.startsWith('={{')) return value;
  return new Function('$json','$binary','$node','return ('+value.slice(3,-2)+')')(item.json,item.binary,refs);
}
// Model pinned Set3.4 selected-field composition, not a live n8n execution.
function set(name,item,refs) {
  const p=nodes[name].parameters;
  const include=p.includeOtherFields ? p.include || 'all' : 'none';
  let json=include === 'all' ? {...item.json} : {};
  if (include === 'selected') {
    for (const field of (p.includeFields || '').split(',').filter(Boolean)) json[field]=item.json[field];
  }
  for (const a of p.assignments.assignments) json[a.name]=evaluate(a.value,item,refs);
  const out={json};
  if (!p.options?.stripBinary && include !== 'none' && item.binary) out.binary=item.binary;
  return out;
}
function gate(name,item,refs) {
  const c=nodes[name].parameters.conditions.boolean[0];
  assert.equal(nodes[name].typeVersion,1);
  return evaluate(c.value1,item,refs) === c.value2;
}
const keys=['preview_ready','job_id','render_status','qc_assessment','upload_qc_status','quality_status',
  'quality_diagnostic_status','mix_diagnostic_status','final_text_check_status','thumbnail_status',
  'requested_duration_seconds','measured_duration_seconds','duration_assessment',
  'seo_assessment','title_present','thumbnail_text_present','pinned_comment_present','download_path','upload_eligible'].sort();
let cases=0;
for (const flag of [true,false,'true','false',1,0,null,undefined,[],{}]) {
  const refs={'Video Inputs':{json:{...inputs,download_mp4:flag}},'Check Status':{json:report},
    'Start Video Job':{json:{job_id:job,private:secret}}};
  let item={json:{...report,private:secret}};
  const take=gate('Should Download MP4?',item,refs);
  assert.equal(take, flag === true);
  const branch=w.connections['Should Download MP4?'].main[take ? 0 : 1][0].node;
  assert.equal(branch,take ? 'Download MP4' : 'Preview Summary');
  if (take) {
    const response=nodes[branch].parameters.options.response.response;
    assert.equal(response.responseFormat,'file');
    // File HTTP producer uses its own response JSON, not inherited item JSON.
    item={json:{},binary:{[response.outputPropertyName]:{id:'fixture-producer-data',mimeType:'video/mp4'}}};
    assert.equal(w.connections[branch].main[0][0].node,'Preview Summary');
  }
  const summary=set('Preview Summary',item,refs);
  const withoutBinary=set('Preview Summary',{json:{}},refs);
  assert.equal(withoutBinary.json.job_id,job);
  assert.equal(withoutBinary.json.preview_ready,false);
  assert.equal(withoutBinary.binary,undefined);
  assert.deepEqual(Object.keys(summary.json).sort(),keys);
  assert.equal(summary.json.job_id,job);
  assert.equal(summary.json.preview_ready,take);
  assert.equal(summary.json.upload_eligible,false);
  assert.equal(summary.json.qc_assessment,'reported_unverified');
  assert.equal(summary.json.render_status,'completed');
  assert.equal(summary.json.quality_diagnostic_status,'fail');
  assert.equal(summary.json.mix_diagnostic_status,'fail');
  assert.equal(summary.json.final_text_check_status,'fail');
  assert.equal(summary.json.thumbnail_status,'reported_absent');
  assert.equal(summary.json.requested_duration_seconds,360);
  assert.equal(summary.json.measured_duration_seconds,318.033);
  assert.equal(summary.json.duration_assessment,'Reported timeline estimate only; not media-probed, billed or certified');
  const {preview_ready,...sameSummary}=summary.json;
  const {preview_ready:withoutPreview,...sameWithout}=withoutBinary.json;
  assert.deepEqual(sameSummary,sameWithout);
  assert.equal(summary.json.seo_assessment,'unassessed');
  assert.equal(summary.binary?.data?.id,take ? 'fixture-producer-data' : undefined);
  assert.ok(!JSON.stringify(summary.json).includes(secret));
  assert.equal(gate('Should Upload to YouTube',summary,refs),false);
  for (const uploadFlag of [true,false,'true',1,null,{}]) {
    refs['Video Inputs'].json.upload_to_youtube=uploadFlag;
    assert.equal(gate('Should Upload to YouTube',summary,refs),uploadFlag === true);
  }
  // Optional upload uses canonical bridge SEO, never summary/report/input prose.
  const body=JSON.parse(evaluate(nodes['Upload to YouTube'].parameters.jsonBody,summary,refs));
  assert.deepEqual(Object.keys(body).sort(),['job_id','privacy_status','made_for_kids','dry_run','timeout'].sort());
  assert.equal(body.job_id,job);
  assert.equal(body.privacy_status,'private');
  assert.equal(body.dry_run,false);
  cases++;
}
console.log(JSON.stringify({cases}));
''')
        self.assertEqual({"cases": 10}, result)

    def test_actual_summary_expressions_reject_hostile_fields_and_fixed_failures(self):
        result = self.run_js(r'''
const assert = require('node:assert/strict');
const w=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const nodes=Object.fromEntries(w.nodes.map(n=>[n.name,n]));
const secret='PRIVATE /private/path https://example.invalid/session?token=secret';
const job='job_12abcdef';
function project(name,report) {
  const refs={'Check Status':{json:report},'Start Video Job':{json:{job_id:secret}},
    'Video Inputs':{json:{topic:secret}},'Preview Summary':{json:{job_id:job}}};
  return Object.fromEntries(nodes[name].parameters.assignments.assignments.map(a=>[a.name,
    typeof a.value==='string' && a.value.startsWith('={{') ?
    new Function('$node','$binary','return ('+a.value.slice(3,-2)+')')(refs,undefined) : a.value]));
}
for (const id of [job,secret,[job],{},null,12,'job_12ABCDEf','job_12abcdef\n']) {
  const report={job_id:id,status:secret,qc:{upload_qc_status:secret,quality_status:secret,
      quality_diagnostic_status:secret,mix_diagnostic_status:secret,final_text_check_status:secret},
    thumbnail_status:secret,thumbnail_path:secret,diagnostics:{error:secret},
    seo:{title_present:'true',thumbnail_text_present:1,pinned_comment_present:secret},
    download:{path:secret,header_auth_required:true},error:secret,stderr:secret};
  const summary=project('Preview Summary',report);
  assert.equal(summary.job_id,id === job ? job : '');
  assert.equal(summary.render_status,'unknown');
  assert.equal(summary.upload_qc_status,'unknown');
  assert.equal(summary.quality_status,'unknown');
  assert.equal(summary.quality_diagnostic_status,'unknown');
  assert.equal(summary.mix_diagnostic_status,'unknown');
  assert.equal(summary.final_text_check_status,'unknown');
  assert.equal(summary.thumbnail_status,'unknown');
  assert.equal(summary.title_present,false);
  assert.equal(summary.thumbnail_text_present,false);
  assert.equal(summary.pinned_comment_present,false);
  assert.equal(summary.download_path,'');
  assert.ok(!JSON.stringify(summary).includes(secret));
  const failed=project('Job Failed',report);
  assert.deepEqual(failed,{job_id:id === job ? job : '',render_status:'failed',
    error_message:'preview_job_not_completed',upload_eligible:false});
  const uploaded=project('Upload Summary',report);
  assert.ok(!JSON.stringify(uploaded).includes(secret));
  assert.equal(uploaded.youtube_upload_result,'reported_unverified');
}
for (const path of [secret,'https://example.invalid/videojob/download/'+job,'/videojob/download/job_ffffffff']) {
  const summary=project('Preview Summary',{job_id:job,status:'completed',download:{path,header_auth_required:true}});
  assert.equal(summary.download_path,'');
}
assert.equal(project('Preview Summary',{}).job_id,'');
assert.equal(project('Preview Summary',{}).requested_duration_seconds,null);
assert.equal(project('Preview Summary',{}).measured_duration_seconds,null);
for (const value of [60,181.5,0.001,3600,3600.001,0,-1,NaN,Infinity,-Infinity,
                     secret,'60',null,undefined,true,false,[],{}]) {
  const summary=project('Preview Summary',{requested_duration_seconds:value,
    measured_duration_seconds:value,duration_assessment:secret,duration_calibration:{billed:true}});
  const expected=typeof value === 'number' && Number.isFinite(value) && value > 0 && value <= 3600 ? value : null;
  assert.equal(summary.requested_duration_seconds,expected);
  assert.equal(summary.measured_duration_seconds,expected);
  assert.equal(summary.duration_assessment,'Reported timeline estimate only; not media-probed, billed or certified');
  assert.equal(summary.upload_eligible,false);
  assert.ok(!JSON.stringify(summary).includes(secret));
}
for (const value of ['pass','fail','unknown','not_run',secret,'approved',null,true,1,[],{}]) {
  const summary=project('Preview Summary',{job_id:job,status:'completed',qc:{
    quality_diagnostic_status:value,mix_diagnostic_status:value,final_text_check_status:value}});
  for (const key of ['quality_diagnostic_status','mix_diagnostic_status','final_text_check_status']) {
    assert.equal(summary[key],['pass','fail','unknown','not_run'].includes(value) ? value : 'unknown');
  }
  assert.equal(summary.upload_eligible,false);
  assert.ok(!JSON.stringify(summary).includes(secret));
}
for (const value of ['reported_present','reported_absent','unknown',secret,null,true,1,[],{}]) {
  const summary=project('Preview Summary',{job_id:job,status:'completed',thumbnail_status:value});
  assert.equal(summary.thumbnail_status,['reported_present','reported_absent','unknown'].includes(value) ? value : 'unknown');
}
console.log(JSON.stringify({hostile_cases:8}));
''')
        self.assertEqual({"hostile_cases": 8}, result)

    def test_upload_gate_intact(self):
        self.assertEqual("Preview Summary", self._upstream_of("Should Upload to YouTube"))
        self.assertEqual(
            "Upload to YouTube",
            self.connections["Should Upload to YouTube"]["main"][0][0]["node"],
        )
        self.assertEqual("Upload to YouTube", self._upstream_of("Upload Summary"))

    def test_all_http_nodes_have_bridge_token(self):
        for name, node in self.nodes.items():
            if node["type"] == "n8n-nodes-base.httpRequest":
                headers = node["parameters"].get("headerParameters", {}).get("parameters", [])
                self.assertTrue(
                    any(h["name"] == "X-N8N-Bridge-Token" and h["value"] == "__N8N_BRIDGE_TOKEN__" for h in headers),
                    f"{name} missing X-N8N-Bridge-Token header",
                )

    def _upstream_of(self, node_name):
        for src, conn in self.connections.items():
            for output in conn.get("main", []):
                for target in output:
                    if target["node"] == node_name:
                        return src
        return None


if __name__ == "__main__":
    unittest.main()
