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
            # Non-cycle DAG graphs flow strictly forward left-to-right.
            if sec["id"] != "retry_cycle":
                for edge in layout["edges"]:
                    self.assertLess(edge["points"][0]["x"], edge["points"][-1]["x"], (sec["id"], edge))
            # Check pairwise clearance >= 24 px.
            nodes = layout["nodes"]
            for i in range(len(nodes)):
                for j in range(i + 1, len(nodes)):
                    a, b = nodes[i], nodes[j]
                    overlap_x = a["x"] < b["x"] + b["width"] + 23 and a["x"] + a["width"] + 23 > b["x"]
                    overlap_y = a["y"] < b["y"] + b["height"] + 23 and a["y"] + a["height"] + 23 > b["y"]
                    self.assertFalse(overlap_x and overlap_y, (sec["id"], a, b))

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


if __name__ == "__main__":
    unittest.main()
