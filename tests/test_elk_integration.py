"""Real ELK.js B4 layout integration, collision, cycle, over-dense refusal, and Remotion invariance tests."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_elk_layout_trial as E
from video_factory.stages.precompute import PrecomputeError, precompute_elk_layouts_for_sections, validate_elk_layout_artifact


FAN_OUT_BRANCH_GRAPH = {
    "id": "branch_dag",
    "section_title": "Event Fan-Out & Aggregation",
    "text": "Ingress fans out across validator and enricher before joining at storage.",
    "visual_hint": "diagram",
    "visual_icon": "git-branch",
    "duration_seconds": 12,
    "audio_path": "",
    "diagram_nodes": [
        {"id": "ingest", "label": "Ingest Router", "tone": "control"},
        {"id": "schema", "label": "Schema Check", "tone": "infra"},
        {"id": "enrich", "label": "Policy Enrich", "tone": "infra"},
        {"id": "sink", "label": "Ledger Store", "tone": "workload"},
    ],
    "diagram_edges": [
        {"from": "ingest", "to": "schema", "label": "validate"},
        {"from": "ingest", "to": "enrich", "label": "enrich"},
        {"from": "schema", "to": "sink", "label": "commit"},
        {"from": "enrich", "to": "sink", "label": "append"},
    ],
}

CYCLE_RECOVERY_GRAPH = {
    "id": "retry_cycle",
    "section_title": "Lease Retry Feedback",
    "text": "Workers checkpoint leases cleanly or route stale leases back through arbiter recovery.",
    "visual_hint": "diagram",
    "visual_icon": "layers",
    "duration_seconds": 12,
    "audio_path": "",
    "diagram_nodes": [
        {"id": "arbiter", "label": "Lease Arbiter", "tone": "control"},
        {"id": "worker", "label": "Worker Pool", "tone": "infra"},
        {"id": "commit", "label": "State Store", "tone": "workload"},
    ],
    "diagram_edges": [
        {"from": "arbiter", "to": "worker", "label": "lease"},
        {"from": "worker", "to": "commit", "label": "write"},
        {"from": "commit", "to": "arbiter", "label": "retry"},
    ],
}


CYCLE_FOUR_GRAPH = {
    "id": "cycle4",
    "section_title": "Continuous Feedback Loop",
    "text": "Gateway requests feed runtime services, state storage, and monitoring feedback.",
    "visual_hint": "workflow",
    "visual_icon": "refresh-cw",
    "duration_seconds": 10,
    "audio_path": "",
    "diagram_nodes": [
        {"id": "a", "label": "Ingress Proxy", "kind": "gateway"},
        {"id": "b", "label": "Agent Runtime", "kind": "service"},
        {"id": "c", "label": "Vector Store", "kind": "database"},
        {"id": "d", "label": "Audit Log", "kind": "monitor"},
    ],
    "diagram_edges": [
        {"from": "a", "to": "b", "label": "dispatch"},
        {"from": "b", "to": "c", "label": "query"},
        {"from": "c", "to": "d", "label": "trace"},
        {"from": "d", "to": "a", "label": "feedback"},
    ],
}

CHAIN_FIVE_GRAPH = {
    "id": "chain5",
    "section_title": "Five-Stage Request Pipeline",
    "text": "Client traffic flows cleanly through gateway, queue, worker, and ledger.",
    "visual_hint": "diagram",
    "visual_icon": "layers",
    "duration_seconds": 12,
    "audio_path": "",
    "diagram_nodes": [
        {"id": "n1", "label": "Client Request", "kind": "client"},
        {"id": "n2", "label": "API Gateway", "kind": "gateway"},
        {"id": "n3", "label": "Task Queue", "kind": "queue"},
        {"id": "n4", "label": "Worker Engine", "kind": "service"},
        {"id": "n5", "label": "Ledger Store", "kind": "database"},
    ],
    "diagram_edges": [
        {"from": "n1", "to": "n2", "label": "TLS POST"},
        {"from": "n2", "to": "n3", "label": "enqueue"},
        {"from": "n3", "to": "n4", "label": "consume"},
        {"from": "n4", "to": "n5", "label": "commit"},
    ],
}

JOB105_S2_GRAPH = {
    "id": "s2",
    "section_title": "Understanding the Architecture",
    "text": "AI agents integrate within a layered architecture across data sources, decision engines, and interfaces.",
    "visual_hint": "diagram",
    "visual_icon": "layers",
    "duration_seconds": 11,
    "audio_path": "",
    "diagram_nodes": [
        {"id": "n1", "label": "Data Source", "kind": "database"},
        {"id": "n2", "label": "AI Agent", "kind": "service"},
        {"id": "n3", "label": "Decision Engine", "kind": "gateway"},
        {"id": "n4", "label": "User Interface", "kind": "client"},
    ],
    "diagram_edges": [
        {"from": "n1", "to": "n2", "label": "Data flow"},
        {"from": "n2", "to": "n3", "label": "Decision"},
        {"from": "n3", "to": "n4", "label": "Output result"},
    ],
}

JOB105_S4_GRAPH = {
    "id": "s4",
    "section_title": "Remedying with Feedback Loops",
    "text": "Continuous feedback loops refine model behavior from live environment observations.",
    "visual_hint": "workflow",
    "visual_icon": "refresh-cw",
    "duration_seconds": 10,
    "audio_path": "",
    "diagram_nodes": [
        {"id": "n1", "label": "Live Environment", "kind": "cloud"},
        {"id": "n2", "label": "Feedback Collector", "kind": "service"},
        {"id": "n3", "label": "AI Model", "kind": "model"},
        {"id": "n4", "label": "Refinement System", "kind": "control"},
    ],
    "diagram_edges": [
        {"from": "n1", "to": "n2", "label": "Data Collection"},
        {"from": "n2", "to": "n3", "label": "Feedback Integration"},
        {"from": "n3", "to": "n4", "label": "Refinement"},
    ],
}


JOB108_S3_BRANCH_GRAPH = {
    "id": "s3",
    "section_title": "Deterministic Policy Routing",
    "text": "Mitigating cascade failures requires strict schema validation and bounded tool edges.",
    "visual_hint": "workflow",
    "visual_icon": "git-branch",
    "duration_seconds": 13,
    "audio_path": "",
    "diagram_nodes": [
        {"id": "prompt_gw", "kind": "model", "label": "Agent Core", "tone": "workload"},
        {"id": "policy_ctrl", "kind": "decision", "label": "Policy Graph", "tone": "control"},
        {"id": "schema_val", "kind": "gateway", "label": "Schema Validator", "tone": "control"},
        {"id": "target_tool", "kind": "api", "label": "Service API", "tone": "infra"},
        {"id": "fallback_q", "kind": "queue", "label": "Fallback Queue", "tone": "control"},
    ],
    "diagram_edges": [
        {"from": "prompt_gw", "to": "policy_ctrl", "label": "Tool Request"},
        {"from": "policy_ctrl", "to": "schema_val", "label": "Allowed Edge"},
        {"from": "schema_val", "to": "target_tool", "label": "Valid Schema"},
        {"from": "schema_val", "to": "fallback_q", "label": "On Mismatch"},
    ],
}

WIDE_BRANCH_5_GRAPH = {
    "id": "wide_branch5",
    "section_title": "Wide Branching Pipeline",
    "text": "Wide component labels exercise the 2-band serpentine branch fallback without collisions.",
    "visual_hint": "architecture",
    "visual_icon": "network",
    "duration_seconds": 12,
    "audio_path": "",
    "diagram_nodes": [
        {"id": "n1", "kind": "client", "label": "External API Gateway", "tone": "control"},
        {"id": "n2", "kind": "control", "label": "Policy Evaluation Core", "tone": "control"},
        {"id": "n3", "kind": "gateway", "label": "Deterministic Router", "tone": "infra"},
        {"id": "n4", "kind": "service", "label": "Production Executor", "tone": "infra"},
        {"id": "n5", "kind": "queue", "label": "Dead Letter Recovery", "tone": "workload"},
    ],
    "diagram_edges": [
        {"from": "n1", "to": "n2", "label": "Ingress Payload"},
        {"from": "n2", "to": "n3", "label": "Policy Check"},
        {"from": "n3", "to": "n4", "label": "Valid Route"},
        {"from": "n3", "to": "n5", "label": "Rejected Call"},
    ],
}


def _boxes_overlap(a: dict, b: dict, pad: float = 0.0) -> bool:
    return (
        a["x"] < b["x"] + b["width"] + pad
        and a["x"] + a["width"] + pad > b["x"]
        and a["y"] < b["y"] + b["height"] + pad
        and a["y"] + a["height"] + pad > b["y"]
    )


@unittest.skipUnless(shutil.which("node") and (REMOTION / "node_modules/elkjs").is_dir(), "Node and elkjs dependencies required")
class RealElkPrecomputeTest(unittest.TestCase):
    def test_real_elk_computes_g1f_reviewed_graphs_plus_branch_fanin_and_cycles(self) -> None:
        sections = [
            {
                "id": "three_pipe",
                "section_title": E.TOPOLOGY_FIXTURES["three-node-pipeline"]["section_title"],
                "diagram_nodes": deepcopy(E.TOPOLOGY_FIXTURES["three-node-pipeline"]["nodes"]),
                "diagram_edges": deepcopy(E.TOPOLOGY_FIXTURES["three-node-pipeline"]["edges"]),
            },
            {
                "id": "five_dag",
                "section_title": E.TOPOLOGY_FIXTURES["five-node-dag"]["section_title"],
                "diagram_nodes": deepcopy(E.TOPOLOGY_FIXTURES["five-node-dag"]["nodes"]),
                "diagram_edges": deepcopy(E.TOPOLOGY_FIXTURES["five-node-dag"]["edges"]),
            },
            deepcopy(FAN_OUT_BRANCH_GRAPH),
            deepcopy(CYCLE_RECOVERY_GRAPH),
            deepcopy(CYCLE_FOUR_GRAPH),
            deepcopy(CHAIN_FIVE_GRAPH),
            deepcopy(JOB105_S2_GRAPH),
            deepcopy(JOB105_S4_GRAPH),
            deepcopy(JOB108_S3_BRANCH_GRAPH),
            deepcopy(WIDE_BRANCH_5_GRAPH),
        ]
        warnings = precompute_elk_layouts_for_sections(sections, remotion_dir=REMOTION)
        self.assertEqual([], warnings)

        for idx, sec in enumerate(sections):
            layout = sec.get("diagram_layout")
            self.assertIsNotNone(layout, sec["id"])
            self.assertEqual("elkjs", layout["engine"])
            self.assertEqual("org.eclipse.elk.layered", layout["algorithm"])
            self.assertEqual("RIGHT", layout["direction"])
            self.assertEqual(len(sec["diagram_nodes"]), len(layout["nodes"]))
            self.assertEqual(len(sec["diagram_edges"]), len(layout["edges"]))
            # Non-cycle DAG/short graphs (<=3 nodes or branching DAGs) flow strictly forward left-to-right.
            if sec["id"] in {"three_pipe", "five_dag", "branch_dag"}:
                for edge in layout["edges"]:
                    self.assertLess(edge["points"][0]["x"], edge["points"][-1]["x"], (sec["id"], edge))
            # Check pairwise node clearance >= 24 px.
            nodes = layout["nodes"]
            for i in range(len(nodes)):
                if sec["diagram_nodes"][i].get("kind"):
                    self.assertEqual(sec["diagram_nodes"][i]["kind"], nodes[i].get("kind"))
                for j in range(i + 1, len(nodes)):
                    self.assertFalse(_boxes_overlap(nodes[i], nodes[j], pad=23.0), (sec["id"], nodes[i], nodes[j]))
            # Check edge label pill clearance >= 8 px against all nodes and other labels.
            label_boxes = []
            for edge in layout["edges"]:
                lp = edge.get("label_pos")
                if lp:
                    for n in nodes:
                        self.assertFalse(_boxes_overlap(lp, n, pad=7.5), (sec["id"], edge["id"], lp, n))
                    for prev_lp in label_boxes:
                        self.assertFalse(_boxes_overlap(lp, prev_lp, pad=7.5), (sec["id"], edge["id"], lp, prev_lp))
                    label_boxes.append(lp)

    def test_job105_linear_chains_ssr_render_elk_serpentine_and_semantic_roles(self) -> None:
        s2 = deepcopy(JOB105_S2_GRAPH)
        s4 = deepcopy(JOB105_S4_GRAPH)
        warnings = precompute_elk_layouts_for_sections([s2, s4], remotion_dir=REMOTION)
        self.assertEqual([], warnings)

        node_script = """
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const {renderToStaticMarkup} = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
const Div = ({children, ...props}) => React.createElement('div', props, children);
const originalLoad = Module._load;
Module._load = function(id, parent, main) {
  if (id === 'remotion') {
    return {...realRemotion, useCurrentFrame: () => 90, useVideoConfig: () => ({fps:30, width:1920, height:1080, durationInFrames:600}), AbsoluteFill: Div, Sequence: Div, Img: props => React.createElement('img', props), staticFile: v => v};
  }
  return originalLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) Module._extensions[ext] = (m, filename) => {
  m._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {compilerOptions: {module:ts.ModuleKind.CommonJS, jsx:ts.JsxEmit.React, esModuleInterop:true}}).outputText, filename);
};
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };
const comp = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const theme = {bg1:'#050a18', bg2:'#0f1e3a', accent:'#38bdf8'};
const sections = JSON.parse(fs.readFileSync(0, 'utf8'));
const htmlS2 = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: sections[0], theme, topic: 'AI Agents', sectionStartFrame: 0, evidence: []}));
assert(htmlS2.includes('data-diagram-engine="elkjs"'));
assert(htmlS2.includes('data-diagram-labels-overlay="true"'));
for (const role of ['DATABASE', 'SERVICE', 'GATEWAY', 'CLIENT']) assert(htmlS2.includes(role), role);
const htmlS4 = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: sections[1], theme, topic: 'AI Agents', sectionStartFrame: 0, evidence: []}));
assert(htmlS4.includes('data-diagram-engine="elkjs"'));
assert(htmlS4.includes('>Data Collection</text>'));
assert(htmlS4.includes('>Feedback</tspan>') && htmlS4.includes('>Integration</tspan>'));
for (const role of ['CLOUD', 'SERVICE', 'MODEL', 'CONTROL']) assert(htmlS4.includes(role), role);
console.log('JOB105_SSR_OK');
"""
        res = subprocess.run(
            ["node", "-e", node_script],
            cwd=REMOTION,
            input=json.dumps([s2, s4]),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("JOB105_SSR_OK", res.stdout)

    def test_over_dense_labels_are_refused_rather_than_shrunk_below_font_floor(self) -> None:
        dense_section = {
            "id": "too_dense",
            "diagram_nodes": [
                {"id": "n1", "label": "Very Long Overly Dense System Component Title Exceeding Two Phone Readable Lines", "tone": "control"},
                {"id": "n2", "label": "Receiver Box", "tone": "infra"},
            ],
            "diagram_edges": [{"from": "n1", "to": "n2", "label": "dispatch"}],
        }
        warnings = precompute_elk_layouts_for_sections([dense_section], remotion_dir=REMOTION)
        self.assertTrue(warnings)
        self.assertIn("elk_overdense_node_label", warnings[0])
        self.assertNotIn("diagram_layout", dense_section)

    def test_tampered_elk_geometry_and_overlap_fail_validation(self) -> None:
        sec = deepcopy(FAN_OUT_BRANCH_GRAPH)
        precompute_elk_layouts_for_sections([sec], remotion_dir=REMOTION)
        art = sec["diagram_layout"]

        colliding = deepcopy(art)
        colliding["nodes"][1]["x"] = colliding["nodes"][0]["x"] + 20
        colliding["nodes"][1]["y"] = colliding["nodes"][0]["y"]
        with self.assertRaisesRegex(PrecomputeError, "elk_node_collision"):
            validate_elk_layout_artifact(colliding, sec["diagram_nodes"], sec["diagram_edges"])

        out_bounds = deepcopy(art)
        out_bounds["nodes"][0]["x"] = 1500
        with self.assertRaisesRegex(PrecomputeError, "elk_node_out_of_bounds"):
            validate_elk_layout_artifact(out_bounds, sec["diagram_nodes"], sec["diagram_edges"])

        overlapping_label = deepcopy(art)
        overlapping_label["edges"][0]["label_pos"] = {
            "x": colliding["nodes"][0]["x"] + 4,
            "y": colliding["nodes"][0]["y"] + 4,
            "width": 120,
            "height": 46,
        }
        with self.assertRaisesRegex(PrecomputeError, "elk_edge_label_collision"):
            validate_elk_layout_artifact(overlapping_label, sec["diagram_nodes"], sec["diagram_edges"])

    def test_remotion_keeps_elk_coordinates_and_routes_invariant_across_reveals(self) -> None:
        tsx_src = (REMOTION / "src/compositions/AgentSkillsVideo.tsx").read_text(encoding="utf-8")
        self.assertNotIn("from \"elkjs\"", tsx_src)
        self.assertNotIn("require(\"elkjs\")", tsx_src)

        sec = deepcopy(FAN_OUT_BRANCH_GRAPH)
        warnings = precompute_elk_layouts_for_sections([sec], remotion_dir=REMOTION)
        self.assertEqual([], warnings)

        node_script = """
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const {renderToStaticMarkup} = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
const Div = ({children, ...props}) => React.createElement('div', props, children);
let frame = 90;
const originalLoad = Module._load;
Module._load = function(id, parent, main) {
  if (id === 'remotion') {
    return {...realRemotion, useCurrentFrame: () => frame, useVideoConfig: () => ({fps:30, width:1920, height:1080, durationInFrames:600}), AbsoluteFill: Div, Sequence: Div, Img: props => React.createElement('img', props), staticFile: v => v};
  }
  return originalLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) Module._extensions[ext] = (m, filename) => {
  m._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {compilerOptions: {module:ts.ModuleKind.CommonJS, jsx:ts.JsxEmit.React, esModuleInterop:true}}).outputText, filename);
};
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };
const comp = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const theme = {bg1:'#0a0f1a', bg2:'#141e30', accent:'#60a5fa'};
const baseSec = JSON.parse(fs.readFileSync(0, 'utf8'));
const beats = [
  {anchor_id:'b1', section_id:baseSec.id, start_frame:0, end_frame:150, claim_ids:[], scene:'diagram-reveal-node', focal_target:{active_node_id:'ingest', revealed_node_ids:['ingest']}, camera_motion:{mode:'push-in', start_scale:1, end_scale:1.02}},
  {anchor_id:'b2', section_id:baseSec.id, start_frame:150, end_frame:360, claim_ids:[], scene:'diagram-reveal-node', focal_target:{active_node_id:'sink', revealed_node_ids:['ingest','schema','enrich','sink']}, camera_motion:{mode:'push-in', start_scale:1.02, end_scale:1.04}},
];
const planA = comp.buildDiagramPlan({...baseSec, beats:[beats[0]]});
const planB = comp.buildDiagramPlan({...baseSec, beats:[beats[1]]});
assert.deepEqual(planA.nodes, planB.nodes);
assert.deepEqual(planA.edges, planB.edges);
frame = 50;
const html1 = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section:{...baseSec, diagram_mode:'animated_graph', beats}, theme, topic:'Flow', sectionStartFrame:0, evidence:[]}));
frame = 200;
const html2 = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section:{...baseSec, diagram_mode:'animated_graph', beats}, theme, topic:'Flow', sectionStartFrame:0, evidence:[]}));
assert(html1.includes('data-diagram-engine="elkjs"'));
assert(html2.includes('data-diagram-engine="elkjs"'));
assert(html1 !== html2);
console.log('ELK_SSR_OK');
"""
        res = subprocess.run(
            ["node", "-e", node_script],
            cwd=REMOTION,
            input=json.dumps(sec),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("ELK_SSR_OK", res.stdout)

    def test_fallback_diagram_board_prevents_pill_overlap_and_text_overflow(self) -> None:
        node_script = """
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const {renderToStaticMarkup} = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
const Div = ({children, ...props}) => React.createElement('div', props, children);
const originalLoad = Module._load;
Module._load = function(id, parent, main) {
  if (id === 'remotion') {
    return {...realRemotion, useCurrentFrame: () => 240, useVideoConfig: () => ({fps:30, width:1920, height:1080, durationInFrames:600}), AbsoluteFill: Div, Sequence: Div, Img: props => React.createElement('img', props), staticFile: v => v};
  }
  return originalLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) Module._extensions[ext] = (m, filename) => {
  m._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {compilerOptions: {module:ts.ModuleKind.CommonJS, jsx:ts.JsxEmit.React, esModuleInterop:true}}).outputText, filename);
};
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };
const comp = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const theme = {bg1:'#0a0f1a', bg2:'#141e30', accent:'#60a5fa'};
const sections = JSON.parse(fs.readFileSync(0, 'utf8'));
function overlap(a, b, pad = 0) {
  return a.x < b.x + b.width + pad && a.x + a.width + pad > b.x && a.y < b.y + b.height + pad && a.y + a.height + pad > b.y;
}
for (const sec of sections) {
  const plan = comp.buildDiagramPlan(sec);
  assert.equal(sec.diagram_nodes.length, plan.nodes.length);
  const html = renderToStaticMarkup(React.createElement(comp.SectionVisual, {section: {...sec, diagram_mode: 'animated_graph'}, theme, topic: 'AI Agents', sectionStartFrame: 0, evidence: []}));
  assert(html.includes('data-diagram-engine="layered-fallback"'), sec.id);
  const overlay = html.split('data-diagram-labels-overlay="true"')[1] || '';
  const rects = [...overlay.matchAll(/<rect x="([^"]+)" y="([^"]+)" width="([^"]+)" height="([^"]+)"/g)].map(m => ({
    x: Number(m[1]), y: Number(m[2]), width: Number(m[3]), height: Number(m[4]),
  }));
  assert.equal(sec.diagram_edges.length, rects.length, sec.id);
  for (let i = 0; i < rects.length; i++) {
    const r = rects[i];
    assert(r.x >= 0 && r.y >= 0 && r.x + r.width <= 1600 && r.y + r.height <= 700, JSON.stringify(r));
    for (const n of plan.nodes) {
      assert(!overlap(r, n, 4), `${sec.id} pill ${i} overlaps node ${n.id}: ${JSON.stringify(r)} vs ${JSON.stringify(n)}`);
    }
    for (let j = i + 1; j < rects.length; j++) {
      assert(!overlap(r, rects[j], 4), `${sec.id} pill ${i} overlaps pill ${j}`);
    }
  }
}
console.log('FALLBACK_NO_OVERLAP_OK');
"""
        res = subprocess.run(
            ["node", "-e", node_script],
            cwd=REMOTION,
            input=json.dumps([JOB108_S3_BRANCH_GRAPH, WIDE_BRANCH_5_GRAPH]),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("FALLBACK_NO_OVERLAP_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
