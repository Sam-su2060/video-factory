"""Real Shiki B3 pre-render tokenization and Remotion SSR validation tests."""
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

from video_factory.stages.precompute import PrecomputeError, precompute_shiki_tokens_for_sections, validate_shiki_artifact


HCL_SAMPLE = '''# Isolated production VPC
resource "aws_vpc" "isolated" {
  cidr_block = "10.20.0.0/16"

  enable_dns_hostnames = true
}'''

YAML_SAMPLE = '''apiVersion: apps/v1
kind: Deployment
metadata:
  name: worker-pool
spec:
  replicas: 3'''

BASH_SAMPLE = '''#!/usr/bin/env bash
set -euo pipefail
echo "verifying deployment"
kubectl get pods -n production'''

PYTHON_SAMPLE = '''def bounded_retry(attempt: int) -> int:
    # Cap backoff cleanly
    return min(30, attempt * 2)'''

TS_SAMPLE = '''export const clampScale = (value: number): number => {
  return Math.min(1.04, Math.max(1, value));
};'''

JSON_SAMPLE = '''{
  "service": "video-factory",
  "replicas": 2
}'''


@unittest.skipUnless(shutil.which("node") and (REMOTION / "node_modules/shiki").is_dir(), "Node and shiki dependencies required")
class RealShikiPrecomputeTest(unittest.TestCase):
    def test_precomputes_hcl_yaml_bash_python_ts_json_with_exact_reconstruction(self) -> None:
        sections = [
            {"id": "s_hcl", "code": HCL_SAMPLE},
            {"id": "s_yaml", "config_snippet": YAML_SAMPLE},
            {"id": "s_bash", "code": BASH_SAMPLE},
            {"id": "s_py", "code": PYTHON_SAMPLE},
            {"id": "s_ts", "code": TS_SAMPLE},
            {"id": "s_json", "config_snippet": JSON_SAMPLE},
        ]
        warnings = precompute_shiki_tokens_for_sections(sections, remotion_dir=REMOTION)
        self.assertEqual([], warnings)

        expected = [
            (0, "code", "code_tokens", "hcl", HCL_SAMPLE),
            (1, "config_snippet", "config_tokens", "yaml", YAML_SAMPLE),
            (2, "code", "code_tokens", "bash", BASH_SAMPLE),
            (3, "code", "code_tokens", "python", PYTHON_SAMPLE),
            (4, "code", "code_tokens", "typescript", TS_SAMPLE),
            (5, "config_snippet", "config_tokens", "json", JSON_SAMPLE),
        ]
        for idx, _, tok_key, expected_lang, src in expected:
            artifact = sections[idx].get(tok_key)
            self.assertIsNotNone(artifact, tok_key)
            self.assertEqual("shiki", artifact["engine"])
            self.assertEqual(expected_lang, artifact["language"])
            reconstructed = "\n".join("".join(t["c"] for t in row) for row in artifact["lines"])
            self.assertEqual(src, reconstructed)
            colors = {t["color"] for row in artifact["lines"] for t in row if t["c"].strip()}
            self.assertGreaterEqual(len(colors), 2, f"Expected multi-color highlights for {expected_lang}: {colors}")

        # Blank line in HCL sample preserved verbatim
        self.assertEqual([], sections[0]["code_tokens"]["lines"][3])

    def test_tampered_tokens_and_invalid_colors_fail_validation_closed(self) -> None:
        sections = [{"id": "s1", "code": PYTHON_SAMPLE}]
        precompute_shiki_tokens_for_sections(sections, remotion_dir=REMOTION)
        art = sections[0]["code_tokens"]

        bad_color = deepcopy(art)
        bad_color["lines"][0][0]["color"] = "expression(alert(1))"
        with self.assertRaisesRegex(PrecomputeError, "invalid_shiki_token_color"):
            validate_shiki_artifact(bad_color, PYTHON_SAMPLE)

        bad_text = deepcopy(art)
        bad_text["lines"][0][0]["c"] = "tampered"
        with self.assertRaisesRegex(PrecomputeError, "shiki_line_reconstruction_mismatch"):
            validate_shiki_artifact(bad_text, PYTHON_SAMPLE)

        bad_rows = deepcopy(art)
        bad_rows["lines"].pop()
        with self.assertRaisesRegex(PrecomputeError, "shiki_line_count_mismatch"):
            validate_shiki_artifact(bad_rows, PYTHON_SAMPLE)

    def test_remotion_component_consumes_shiki_escaped_without_runtime_highlighter(self) -> None:
        tsx_src = (REMOTION / "src/compositions/AgentSkillsVideo.tsx").read_text(encoding="utf-8")
        self.assertNotIn("createHighlighter", tsx_src)
        self.assertNotIn('from "shiki"', tsx_src)

        xss_code = 'resource "aws_vpc" "xss" {\n  # <script>alert(1)</script>\n  cidr_block = "10.0.0.0/16"\n}'
        sec = {"id": "s1", "code": xss_code}
        warnings = precompute_shiki_tokens_for_sections([sec], remotion_dir=REMOTION)
        self.assertEqual([], warnings)

        tampered = deepcopy(sec["code_tokens"])
        tampered["lines"][0][0]["c"] = "corrupt"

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
    return {...realRemotion, useCurrentFrame: () => 20, useVideoConfig: () => ({fps:30, width:1920, height:1080, durationInFrames:600}), AbsoluteFill: Div, Sequence: Div, Img: props => React.createElement('img', props), staticFile: v => v};
  }
  return originalLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) Module._extensions[ext] = (m, filename) => {
  m._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {compilerOptions: {module:ts.ModuleKind.CommonJS, jsx:ts.JsxEmit.React, esModuleInterop:true}}).outputText, filename);
};
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };
const data = JSON.parse(fs.readFileSync(0, 'utf8'));
const comp = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const theme = {bg1:'#0a0f1a', bg2:'#141e30', accent:'#60a5fa'};
const shikiHtml = renderToStaticMarkup(React.createElement(comp.SectionVisual, {
  section: {id:'s1', text:'Deploy isolated VPC subnet.', section_title:'Terraform VPC', visual_hint:'code', visual_icon:'code', duration_seconds:10, audio_path:'', code:data.code, code_tokens:data.tokens},
  theme, topic:'Infra', sectionStartFrame:0, evidence:[],
}));
assert(shikiHtml.includes('data-highlight-engine="shiki"'));
assert(shikiHtml.includes('HCL'));
assert(!shikiHtml.includes('<script>'));
assert(shikiHtml.includes('&lt;script&gt;'));
const fallbackHtml = renderToStaticMarkup(React.createElement(comp.SectionVisual, {
  section: {id:'s1', text:'Deploy isolated VPC subnet.', section_title:'Terraform VPC', visual_hint:'code', visual_icon:'code', duration_seconds:10, audio_path:'', code:data.code, code_tokens:data.tampered},
  theme, topic:'Infra', sectionStartFrame:0, evidence:[],
}));
assert(fallbackHtml.includes('data-highlight-engine="fallback"'));
assert(fallbackHtml.includes('cidr_block'));
console.log('SHIKI_SSR_OK');
"""
        res = subprocess.run(
            ["node", "-e", node_script],
            cwd=REMOTION,
            input=json.dumps({"code": xss_code, "tokens": sec["code_tokens"], "tampered": tampered}),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("SHIKI_SSR_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
