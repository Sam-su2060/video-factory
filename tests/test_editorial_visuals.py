"""Tests for editorial Remotion visuals, sanitization, critic coverage, and SSR rendering."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "video-factory/app"))

from test_n8n_bridge_drawio_config import load_bridge_module_without_drawio_env  # noqa: E402
from test_review_hardening import make_request  # noqa: E402
from test_video_style_server import load_server_module  # noqa: E402
from test_videojob_wait_limits import load_videojob_module  # noqa: E402
from video_factory.providers.tts import build_prepared_tts  # noqa: E402
from video_factory.stages.beats import VALID_BEAT_TYPES, plan_beat_sheet  # noqa: E402
from video_factory.stages.critic import build_final_text_report  # noqa: E402
import video_factory_studio as studio  # noqa: E402


class EditorialVisualsTest(unittest.TestCase):
    def test_sanitize_and_plan_editorial_sections_and_critic_visibility(self) -> None:
        server = load_server_module()
        raw_sections = [
            {
                "id": "s1",
                "section_title": "Launch Claim vs Reality",
                "text": "Official posts highlight speed, yet benchmark tables reveal a larger security lead.",
                "visual_hint": "editorial",
                "visual_icon": "file-text",
                "content_kind": "illustrative",
                "claim_ids": [],
                "editorial_clipping": {
                    "headline": "Introducing Model X",
                    "excerpt": "Model X scores 51.3 percent on WebExploitBench while cutting latency in half.",
                    "highlight_phrase": "51.3 percent on WebExploitBench",
                    "highlight_tone": "blue",
                    "source_label": "Official Blog · Nov 2026",
                    "published_label": "Nov 2026",
                },
                "benchmark_chart": {
                    "title": "WebExploitBench v1.2",
                    "orientation": "vertical",
                    "unit": "%",
                    "items": [
                        {"label": "Model X", "value": 51.3, "display_value": "51.3%", "delta": "+14.2", "highlight": True},
                        {"label": "Rival Y", "value": 37.1, "display_value": "37.1%"},
                    ],
                },
                "source_citation": "Official Blog · Nov 2026",
            },
            {
                "id": "s2",
                "section_title": "Agent Rankings",
                "text": "On agent evaluations it places second overall with strong cost efficiency.",
                "visual_hint": "leaderboard",
                "visual_icon": "award",
                "content_kind": "illustrative",
                "claim_ids": [],
                "leaderboard_items": [
                    {"rank": 1, "name": "Leader A", "score": "1,453"},
                    {"rank": 2, "name": "Model X", "score": "1,336", "highlight": True},
                ],
            },
            {
                "id": "s3",
                "section_title": "Pricing & Safety",
                "text": "Input pricing is three dollars per million tokens with low shortcut rates.",
                "visual_hint": "scorecard",
                "visual_icon": "layers",
                "content_kind": "illustrative",
                "claim_ids": [],
                "metric_cards": [
                    {"label": "Input Price", "value": "$3", "sublabel": "per 1M tokens", "badge": "Launch", "tone": "hero"},
                    {"label": "Shortcuts", "value": "2.45%", "sublabel": "cheating eval", "tone": "accent"},
                ],
            },
            {
                "id": "s4",
                "section_title": "Path Check",
                "text": "Inspect the upload handler where unsanitized filenames create traversal risk.",
                "visual_hint": "code",
                "visual_icon": "code",
                "content_kind": "illustrative",
                "claim_ids": [],
                "code": "def save_upload(name):\n  path = '/srv/' + name\n  return open(path, 'wb')",
                "code_callouts": [{"line": 2, "label": "CWE-22 traversal", "tone": "risk"}],
            },
        ]
        normalized = server.normalize_sections(raw_sections, 2, topic="Model X release", visual_focus="editorial")
        self.assertEqual(["editorial", "leaderboard", "scorecard", "code"], [s["visual_hint"] for s in normalized])
        self.assertEqual(2, len(normalized[0]["benchmark_chart"]["items"]))
        self.assertEqual("CWE-22 traversal", normalized[3]["code_callouts"][0]["label"])

        prepared = build_prepared_tts(normalized)
        sheet = plan_beat_sheet({"title": "Model X", "sections": normalized}, prepared)
        for beat_name in ("editorial-split", "leaderboard-row", "metric-card"):
            self.assertIn(beat_name, VALID_BEAT_TYPES)
        # s1 has editorial_clipping; s2 leaderboard; s3 scorecard; s4 code
        self.assertEqual("editorial-split", sheet["sections"][0]["beats"][-1]["beat_type"])
        self.assertEqual("leaderboard-row", sheet["sections"][1]["beats"][0]["beat_type"])
        self.assertEqual("metric-card", sheet["sections"][2]["beats"][0]["beat_type"])

        comp = {
            "title": "Model X",
            "sections": [
                server._build_composition_section_payload(sec, job_id="job_test", section_index=idx, duration=12.0, cursor=idx * 12.0)
                for idx, sec in enumerate(normalized)
            ],
        }
        report = build_final_text_report({"title": "Model X", "sections": normalized}, prepared, [], composition=comp)
        surface_paths = {s["path"] for s in report["surfaces"]}
        self.assertTrue(any("editorial_clipping" in p for p in surface_paths))
        self.assertTrue(any("benchmark_chart" in p for p in surface_paths))

    def test_editorial_obsidian_and_visual_focus_supported_end_to_end(self) -> None:
        server = load_server_module()
        req = make_request(topic="Model X", theme_palette="editorial-obsidian", visual_focus="editorial")
        topic, mins = server.validate_request(req)
        meta = server.normalized_request_metadata(req, topic, mins)
        self.assertEqual("editorial-obsidian", meta["theme_palette"])
        self.assertEqual("editorial", meta["visual_focus"])

        bridge = load_bridge_module_without_drawio_env()
        cli = load_videojob_module()
        cmd = bridge._build_videojob_start({"topic": "Model X", "theme_palette": "editorial-obsidian", "visual_focus": "editorial"})
        args = cli.build_parser().parse_args(cmd[1:])
        self.assertIn("editorial-obsidian", cli.THEME_PALETTES)
        self.assertIn("editorial", cli.VISUAL_FOCUS_VALUES)
        self.assertIn("editorial-obsidian", studio.ALLOWED_THEME_PALETTES)
        self.assertIn("editorial", studio.ALLOWED_VISUAL_FOCUS)

        wf = json.loads((ROOT / "workflows/video-factory-production.json").read_text(encoding="utf-8"))
        form_node = next(n for n in wf["nodes"] if n["name"] == "Production Form")
        fields = {f["fieldName"]: f for f in form_node["parameters"]["formFields"]["values"]}
        self.assertTrue(any("editorial-obsidian" in o["option"] for o in fields["theme_palette"]["fieldOptions"]["values"]))
        self.assertTrue(any("editorial" in o["option"] for o in fields["visual_focus"]["fieldOptions"]["values"]))

    def test_editorial_visual_components_render_in_react_ssr(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("Node binary required for Remotion SSR checks")
        node_script = r"""
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const {renderToStaticMarkup} = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
let frame = 30;
const Div = ({children, ...props}) => React.createElement('div', props, children);
const remotion = {
  ...realRemotion,
  useCurrentFrame: () => frame,
  useVideoConfig: () => ({fps: 30, width: 1920, height: 1080, durationInFrames: 900}),
  AbsoluteFill: Div,
  Sequence: Div,
  Audio: () => null,
  Img: (props) => React.createElement('img', props),
  staticFile: (value) => value,
};
const originalLoad = Module._load;
Module._load = function(id, parent, main) {
  return id === 'remotion' ? remotion : originalLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) {
  Module._extensions[ext] = (m, filename) => {
    const out = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true},
    }).outputText;
    m._compile(out, filename);
  };
}
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };

const comp = localRequire(path.resolve('src', 'compositions/AgentSkillsVideo.tsx'));
const theme = comp.getTheme('Model X', 'editorial-obsidian');

const sections = [
  {
    id: 's1',
    text: 'Model X leads on security.',
    audio_path: '',
    duration_seconds: 6,
    section_title: 'Security Lead',
    visual_hint: 'editorial',
    visual_icon: 'file-text',
    source_citation: 'DeepMind Model Card · p. 4',
    editorial_clipping: {
      headline: 'Model X Launch',
      excerpt: 'Model X achieves 51.3% on WebExploitBench at half the token cost.',
      highlight_phrase: '51.3% on WebExploitBench',
      highlight_tone: 'blue',
      source_label: 'Official Blog · Nov 2026',
    },
    benchmark_chart: {
      title: 'WebExploitBench',
      orientation: 'vertical',
      unit: '%',
      items: [
        {label: 'Model X', value: 51.3, display_value: '51.3%', delta: '+14.2', highlight: true},
        {label: 'Rival Y', value: 37.1, display_value: '37.1%'},
      ],
    },
  },
  {
    id: 's2',
    text: 'Ranked second on Agent Arena.',
    audio_path: '',
    duration_seconds: 6,
    section_title: 'Agent Arena',
    visual_hint: 'leaderboard',
    visual_icon: 'award',
    leaderboard_items: [
      {rank: 1, name: 'Claude Fable 5.2', score: '1,453'},
      {rank: 2, name: 'Model X', score: '1,336', highlight: true},
    ],
  },
  {
    id: 's3',
    text: 'Three dollars per million input tokens.',
    audio_path: '',
    duration_seconds: 6,
    section_title: 'Pricing & Safety',
    visual_hint: 'scorecard',
    visual_icon: 'layers',
    metric_cards: [
      {label: 'Input Price', value: '$3', sublabel: 'per 1M tokens', badge: 'Launch', tone: 'hero'},
      {label: 'Shortcut Rate', value: '2.45%', sublabel: 'coding safety', tone: 'accent'},
    ],
  },
  {
    id: 's4',
    text: 'Path traversal check in upload handler.',
    audio_path: '',
    duration_seconds: 6,
    section_title: 'Upload Handler',
    visual_hint: 'code',
    visual_icon: 'code',
    code: 'def save(name):\n  path = "/srv/" + name\n  return open(path, "wb")',
    code_callouts: [{line: 2, label: 'CWE-22 risk', tone: 'risk'}],
  },
];

for (const sec of sections) {
  const html = renderToStaticMarkup(React.createElement(comp.SectionVisual, {
    section: sec,
    theme,
    topic: 'Model X',
    sectionStartFrame: 0,
    evidence: [],
    editorialStyle: true,
  }));
  assert(!html.includes('NaN'), `NaN found in ${sec.id}`);
}

const fullHtml = renderToStaticMarkup(React.createElement(comp.AgentSkillsVideo, {
  title: 'Model X Release',
  subtitle: 'Deep Dive',
  callToAction: 'Stay updated on AI',
  theme_palette: 'editorial-obsidian',
  sections,
}));
assert(fullHtml.includes('data-scene="document-highlight-split"'));
assert(fullHtml.includes('data-highlight-sweep'));
assert(fullHtml.includes('data-scene="benchmark-chart"'));
assert(fullHtml.includes('data-scene="leaderboard-panel"'));
assert(fullHtml.includes('data-scene="metric-scorecard"'));
assert(fullHtml.includes('data-code-callout-line="2"'));
assert(fullHtml.includes('data-source-citation'));
assert(fullHtml.includes('data-outro-style="editorial-obsidian"'));
console.log('EDITORIAL_SSR_OK');
"""
        res = subprocess.run(
            [node, "-e", node_script],
            cwd=REMOTION,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("EDITORIAL_SSR_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
