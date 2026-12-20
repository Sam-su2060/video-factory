"""Tests for Wave 2 editorial typography, light-card palettes, and 5 new scenes."""
from __future__ import annotations

import hashlib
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
from video_factory.stages.decision_engine import VALID_THEME_PALETTES, decide_video_plan  # noqa: E402
from video_factory.stages.verifier import verify_pre_tts_plan  # noqa: E402
import video_factory_studio as studio  # noqa: E402


class Wave2EditorialSystemTest(unittest.TestCase):
    def test_chart_notes_that_do_not_fit_are_left_out(self):
        chart = load_server_module()._sanitize_benchmark_chart({"title": "Codes", "items": [
            {"label": "Caught", "value": 98.5, "tag": "Share of phishing codes"},
            {"label": "Benign", "value": 15, "tag": "Not proof that the parking meter sticker is safe"}]})
        self.assertEqual(["Share of phishing codes", None], [item.get("tag") for item in chart["items"]])

    def test_vendored_instrument_serif_fonts_and_manifest(self) -> None:
        fonts_dir = REMOTION / "src" / "fonts"
        manifest = json.loads((fonts_dir / "manifest.json").read_text(encoding="utf-8"))
        for rel_file in (
            "instrument-serif-regular-latin.woff2",
            "instrument-serif-italic-latin.woff2",
        ):
            self.assertIn(rel_file, manifest)
            asset = fonts_dir / rel_file
            self.assertTrue(asset.is_file(), f"Missing {asset}")
            raw = asset.read_bytes()
            self.assertEqual(b"wOF2", raw[:4])
            self.assertEqual(manifest[rel_file]["sha256"], hashlib.sha256(raw).hexdigest())

        lic = fonts_dir / "InstrumentSerif-OFL.txt"
        self.assertTrue(lic.is_file())
        self.assertIn("InstrumentSerif-OFL.txt", manifest)
        lic_raw = lic.read_bytes()
        self.assertEqual(manifest["InstrumentSerif-OFL.txt"]["sha256"], hashlib.sha256(lic_raw).hexdigest())
        self.assertIn("SIL OPEN FONT LICENSE", lic_raw.decode("utf-8").upper())

    def test_palette_propagation_and_decision_engine(self) -> None:
        server = load_server_module()
        cli = load_videojob_module()
        bridge = load_bridge_module_without_drawio_env()

        for palette in ("editorial-contrast", "studio-cobalt"):
            self.assertIn(palette, server.THEME_PALETTES)
            self.assertIn(palette, VALID_THEME_PALETTES)
            self.assertIn(palette, cli.THEME_PALETTES)
            self.assertIn(palette, studio.ALLOWED_THEME_PALETTES)
            req = make_request(topic="AI Costs vs Speed", theme_palette=palette)
            topic, mins = server.validate_request(req)
            meta = server.normalized_request_metadata(req, topic, mins)
            self.assertEqual(palette, meta["theme_palette"])
            cmd = bridge._build_videojob_start({"topic": "AI Costs", "theme_palette": palette})
            cli.build_parser().parse_args(cmd[1:])

        wf = json.loads((ROOT / "workflows/video-factory-production.json").read_text(encoding="utf-8"))
        form_node = next(n for n in wf["nodes"] if n["name"] == "Production Form")
        fields = {f["fieldName"]: f for f in form_node["parameters"]["formFields"]["values"]}
        opts = [o["option"] for o in fields["theme_palette"]["fieldOptions"]["values"]]
        self.assertTrue(any("editorial-contrast" in opt for opt in opts))
        self.assertTrue(any("studio-cobalt" in opt for opt in opts))

        comp_plan = decide_video_plan("GPT-5.4 vs Claude Opus 4.6 comparison", audience="General public everyday users")
        self.assertEqual("editorial-obsidian", comp_plan["effective_theme_palette"])

        rel_plan = decide_video_plan("Gemini 4 Release Overview", overrides={"visual_focus": "editorial"})
        self.assertEqual("editorial-obsidian", rel_plan["effective_theme_palette"])

    def test_wave2_3_server_beats_critic_verifier_and_ssr_contract(self) -> None:
        server = load_server_module()
        raw_sections = [
            {
                "id": "s1",
                "section_title": "Why ==Cost== Dropped",
                "text": "The Legacy Cloud approach cost five thousand dollars while the Local Agent Engine runs for four hundred dollars, saving ninety two percent.",
                "visual_hint": "before_after",
                "visual_icon": "trending-up",
                "content_kind": "illustrative",
                "claim_ids": [],
                "stat_contrast": {
                    "before_label": "Legacy Cloud",
                    "before_value": "$5,000",
                    "after_label": "Local Agent Engine",
                    "after_value": "$400",
                    "delta_badge": "-92%",
                    "kicker": "Illustrative monthly spend drops by an order of magnitude.",
                    "tone": "positive",
                },
            },
            {
                "id": "s2",
                "section_title": "Developer ==Reactions==",
                "text": "Maya Lin from DevWeekly and Sam Patel both highlighted latency cuts in early workflows.",
                "visual_hint": "reactions",
                "visual_icon": "message-square",
                "content_kind": "illustrative",
                "claim_ids": [],
                "quote_wall": [
                    {
                        "quote": "Cutting context switches made debugging twice as fast in staging.",
                        "author": "Maya Lin",
                        "role": "Staff Reviewer",
                        "source": "DevWeekly",
                        "highlight_phrase": "twice as fast",
                    },
                    {
                        "quote": "Latency dropped enough for real-time terminal feedback.",
                        "author": "Sam Patel",
                        "role": "Systems Lead",
                        "source": "OpsReport",
                    },
                ],
            },
            {
                "id": "s3",
                "section_title": "Head to ==Head== Scoreboard",
                "text": "Between Model Alpha and Model Beta, coding quality and reasoning speed decided the overall scoreboard.",
                "visual_hint": "score",
                "visual_icon": "award",
                "content_kind": "illustrative",
                "claim_ids": [],
                "scoreboard": {
                    "left_name": "Model Alpha",
                    "right_name": "Model Beta",
                    "left_score": 2,
                    "right_score": 1,
                    "rounds": [
                        {"category": "Coding quality", "winner": "left", "note": "Passes multi-file edits"},
                        {"category": "Reasoning speed", "winner": "right", "note": "Lower time to first token"},
                    ],
                    "verdict": "Model Alpha leads overall on multi-file tasks",
                },
            },
            {
                "id": "s4",
                "section_title": "Automated ==Workflow== Shift",
                "text": "Four of five stages run automatically instead of manual scripts, replacing cron jobs with event queues.",
                "visual_hint": "metaphor",
                "visual_icon": "layers",
                "content_kind": "illustrative",
                "claim_ids": [],
                "metaphor": {
                    "kind": "ratio_strip",
                    "headline": "4 of 5 deployment checks automated",
                    "sublabel": "Illustrative stage coverage",
                    "ratio_filled": 4,
                    "ratio_total": 5,
                    "items": ["Lint", "Build", "Test", "Verify", "Release"],
                },
            },
            {
                "id": "s5",
                "section_title": "Chapter ==Transition==",
                "text": "Moving to the final rollout checklist for reliability teams.",
                "visual_hint": "chapter",
                "visual_icon": "bookmark",
                "content_kind": "illustrative",
                "claim_ids": [],
                "stinger_data": {
                    "chapter_number": "05",
                    "chapter_title": "What ==Matters== Next",
                    "kicker": "Illustrative rollout summary",
                    "surface": "cream",
                },
            },
        ]

        normalized = server.normalize_sections(raw_sections, 2.0, topic="Model Alpha vs Model Beta", visual_focus="editorial")
        self.assertEqual(
            ["stat_contrast", "quote_wall", "scoreboard", "metaphor", "stinger"],
            [s["visual_hint"] for s in normalized],
        )

        prepared = build_prepared_tts(normalized)
        sheet = plan_beat_sheet({"title": "Model Alpha vs Model Beta", "sections": normalized}, prepared)
        expected_beats = ["stat-contrast", "quote-wall", "scoreboard-round", "visual-metaphor", "chapter-stinger"]
        for idx, expected_beat in enumerate(expected_beats):
            self.assertIn(expected_beat, VALID_BEAT_TYPES)
            beats = sheet["sections"][idx]["beats"]
            beat_types = [b["beat_type"] for b in beats]
            self.assertIn(expected_beat, beat_types)

        comp = {
            "title": "Model Alpha vs Model Beta",
            "theme_palette": "studio-cobalt",
            "sections": [
                server._build_composition_section_payload(sec, job_id="job_12345678", section_index=idx, duration=12.0, cursor=idx * 12.0)
                for idx, sec in enumerate(normalized)
            ],
        }
        report = build_final_text_report({"title": "Model Alpha vs Model Beta", "sections": normalized}, prepared, [], composition=comp)
        surface_paths = {s["path"] for s in report["surfaces"]}
        for field in ("stat_contrast", "quote_wall", "scoreboard", "metaphor", "stinger_data"):
            self.assertTrue(any(field in p for p in surface_paths), f"critic missed {field}")

        node = shutil.which("node") or "/home/user3/.local/bin/node"
        if not Path(node).exists() and not shutil.which("node"):
            self.skipTest("Node binary unavailable")
        v_report = verify_pre_tts_plan(
            {"title": "Model Alpha vs Model Beta", "sections": normalized},
            prepared,
            sheet,
            topic="Model Alpha vs Model Beta",
            run_ssr=True,
            remotion_dir=REMOTION,
        )
        self.assertEqual("pass", v_report.get("ssr_status"), v_report)
        self.assertEqual(0, v_report.get("error_count"), v_report.get("anomalies"))

    def test_editorial_headline_and_all_five_scenes_render_in_node_ssr(self) -> None:
        node = shutil.which("node") or "/home/user3/.local/bin/node"
        if not Path(node).exists() and not shutil.which("node"):
            self.skipTest("Node binary unavailable")

        node_script = r"""
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const { renderToStaticMarkup } = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
let frame = 24;
const Div = ({ children, ...props }) => React.createElement('div', props, children);
const remotion = {
  ...realRemotion,
  useCurrentFrame: () => frame,
  useVideoConfig: () => ({ fps: 30, width: 1920, height: 1080, durationInFrames: 900 }),
  AbsoluteFill: Div,
  Sequence: Div,
  Audio: () => null,
  Img: (props) => React.createElement('img', props),
  staticFile: (value) => value,
};
const origLoad = Module._load;
Module._load = function (id, parent, main) {
  return id === 'remotion' ? remotion : origLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) {
  Module._extensions[ext] = (m, filename) => {
    const out = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true },
    }).outputText;
    m._compile(out, filename);
  };
}
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };

const comp = localRequire(path.resolve('src', 'compositions/AgentSkillsVideo.tsx'));
const { EditorialHeadline, parseEditorialSegments, stripEditorialMarkup } = localRequire(path.resolve('src', 'components/EditorialHeadline.tsx'));
const { VisualMetaphorCard } = localRequire(path.resolve('src', 'scenes/VisualMetaphorCard.tsx'));

const parsed = parseEditorialSegments('Why *Cost* Dropped *Fast*');
assert.deepEqual(
  parsed.map((s) => [s.text, s.italic]),
  [['Why ', false], ['Cost', true], [' Dropped ', false], ['Fast', true]],
);

const parsedEq = parseEditorialSegments('The Price of ==Superhuman== Promises');
assert.deepEqual(
  parsedEq.map((s) => [s.text, s.italic]),
  [['The Price of ', false], ['Superhuman', true], [' Promises', false]],
);
assert.equal(stripEditorialMarkup('Why ==Cost== *Dropped*'), 'Why Cost Dropped');

const headHtml = renderToStaticMarkup(React.createElement(EditorialHeadline, { text: 'Plain Headline *Emphasis*' }));
assert.ok(headHtml.includes('data-editorial-headline="true"'));
assert.ok(headHtml.includes('data-editorial-emphasis="true"'));
assert.ok(!headHtml.includes('*'));

const eqHeadHtml = renderToStaticMarkup(React.createElement(EditorialHeadline, { text: 'The Price of ==Superhuman== Promises' }));
assert.ok(eqHeadHtml.includes('data-editorial-emphasis="true"'));
assert.ok(eqHeadHtml.includes('Superhuman'));
assert.ok(!eqHeadHtml.includes('=='));

const cobalt = comp.getTheme('Demo', 'studio-cobalt');
const contrast = comp.getTheme('Demo', 'editorial-contrast');
assert.equal(comp.isLightCardTheme(cobalt), true);
assert.equal(comp.isLightCardTheme(contrast), true);
assert.equal(cobalt.surfaceMode, 'cobalt_studio');
assert.equal(contrast.surfaceMode, 'light_cards');

const sections = [
  {
    id: 's1', text: 'Before and after cost.', audio_path: '', duration_seconds: 6,
    section_title: 'Before *After*', visual_hint: 'stat_contrast', visual_icon: 'trending-up',
    stat_contrast: { before_label: 'Before', before_value: '$12', after_label: 'After', after_value: '$2', delta_badge: '-83%', kicker: 'Dramatic savings', tone: 'positive' },
  },
  {
    id: 's2', text: 'Reaction quotes.', audio_path: '', duration_seconds: 6,
    section_title: 'Reactions', visual_hint: 'quote_wall', visual_icon: 'message-square',
    quote_wall: [{ quote: 'Much faster runs.', author: 'Alex Rivera', role: 'Lead', source: 'HN', highlight_phrase: 'faster runs' }],
  },
  {
    id: 's3', text: 'Round breakdown.', audio_path: '', duration_seconds: 6,
    section_title: 'Scoreboard', visual_hint: 'scoreboard', visual_icon: 'award',
    scoreboard: { left_name: 'Model A', right_name: 'Model B', left_score: 2, right_score: 1, rounds: [{ category: 'Code', winner: 'left', note: 'Clean pass' }], verdict: 'A wins' },
  },
  {
    id: 's4', text: 'Ratio check.', audio_path: '', duration_seconds: 6,
    section_title: 'Coverage', visual_hint: 'metaphor', visual_icon: 'layers',
    metaphor: { kind: 'ratio_strip', headline: '4 of 5 checks pass', ratio_filled: 4, ratio_total: 5, items: ['Lint', 'Type', 'SSR', 'Audio', 'Mux'] },
  },
  {
    id: 's5', text: 'Chapter stinger.', audio_path: '', duration_seconds: 6,
    section_title: 'Next', visual_hint: 'stinger', visual_icon: 'bookmark',
    stinger_data: { chapter_number: '02', chapter_title: 'Real *Limits*', kicker: 'Where gaps remain', surface: 'cream' },
  },
];

const fullHtml = renderToStaticMarkup(React.createElement(comp.AgentSkillsVideo, {
  title: 'Wave 2 *Showcase*',
  theme_palette: 'studio-cobalt',
  frame_color: 'theme',
  sections,
}));
assert.ok(fullHtml.includes('data-scene="kinetic-stat-contrast"'));
assert.ok(fullHtml.includes('data-scene="quote-reaction-wall"'));
assert.ok(fullHtml.includes('data-scene="scoreboard-tracker"'));
assert.ok(fullHtml.includes('data-scene="visual-metaphor-card"'));
assert.ok(fullHtml.includes('data-scene="chapter-stinger"'));
assert.ok(fullHtml.includes('data-card-surface="light"'));
assert.ok(!fullHtml.includes('data-video-frame='));

for (const kind of ['ratio_strip', 'radial_timer', 'replaces_crossing']) {
  const mHtml = renderToStaticMarkup(React.createElement(VisualMetaphorCard, {
    metaphor: { kind, headline: 'Visual *Metaphor*', timer_value: '26h', timer_unit: 'saved', legacy_label: 'Manual', modern_label: 'Automated' },
    accent: '#2563eb',
    lightCard: true,
  }));
  assert.ok(mHtml.includes(`data-metaphor-kind="${kind}"`), `missing ${kind}`);
}
process.stdout.write('OK\n');
"""
        res = subprocess.run([str(node), "-e", node_script], cwd=REMOTION, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, res.returncode, res.stderr or res.stdout)
        self.assertIn("OK", res.stdout)

    def test_editorial_markup_stripped_from_seo_and_chapters(self) -> None:
        from video_factory.stages.timeline import strip_editorial_markup, timeline_chapters

        self.assertEqual("The Price of Superhuman Promises", strip_editorial_markup("The Price of ==Superhuman== Promises"))
        self.assertEqual("Why Cost Dropped", strip_editorial_markup("Why *Cost* ==Dropped=="))
        self.assertEqual("a == b", strip_editorial_markup("a == b"))

        timing = {
            "total_duration_frames": 2400,
            "sections": [
                {"id": "s1", "section_title": "The Price of ==Superhuman== Promises", "start_frame": 15},
                {"id": "s2", "section_title": "What Changed: The ==Astra== Engine", "start_frame": 690},
                {"id": "s3", "section_title": "Inside the *Thinking* Loop", "start_frame": 1380},
            ],
        }
        chapters = timeline_chapters(timing)
        self.assertEqual(
            [
                "00:00 The Price of Superhuman Promises",
                "00:23 What Changed: The Astra Engine",
                "00:46 Inside the Thinking Loop",
            ],
            chapters,
        )

        server = load_server_module()
        seo = server._build_seo_metadata(
            {
                "title": "Inside ==GPT-6.3== Astra",
                "subtitle": "Real *impact* for daily work",
                "sections": [
                    {"id": "s1", "section_title": "The Price of ==Superhuman== Promises", "duration_seconds": 20.0},
                    {"id": "s2", "section_title": "What Changed: The ==Astra== Engine", "duration_seconds": 20.0},
                    {"id": "s3", "section_title": "Inside the *Thinking* Loop", "duration_seconds": 20.0},
                ],
            },
            topic="GPT-6.3 Astra",
            duration_minutes=1,
        )
        self.assertNotIn("==", seo["youtube_title"])
        self.assertNotIn("==", seo["youtube_description"])
        self.assertNotIn("*", seo["youtube_description"])
        self.assertNotIn("==", seo["pinned_comment"])
        self.assertTrue(all("==" not in ch and "*" not in ch for ch in seo["chapters"]))

    def test_max_length_sanitized_wave2_and_editorial_payloads_never_overflow_16x9_or_9x16_ssr(self) -> None:
        server = load_server_module()
        long_str = "word " * 120

        # Scoreboard with raw benchmark scores >20 must fall back to round wins (1-0), not bogus 20-20.
        sb_scores = server._sanitize_scoreboard({
            "left_name": "Claude Fable 5.2 Enterprise Edition Long Name",
            "right_name": "GPT-6.3 Astra Architecture Edition Long Name",
            "left_score": 64.8,
            "right_score": 64.0,
            "rounds": [{"category": "AA Intelligence Index v5.0.2 " + long_str, "winner": "left", "note": "Claude edges out Astra by 0.8 points overall " + long_str}],
            "verdict": long_str,
        })
        self.assertIsNotNone(sb_scores)
        self.assertEqual((1, 0), (sb_scores["left_score"], sb_scores["right_score"]))

        # Build worst-case max-length sanitized payloads across every Wave 2 & editorial scene.
        sections = [
            {
                "id": "s1", "section_title": "Stat ==Contrast==", "visual_hint": "stat_contrast", "visual_icon": "zap",
                "text": "Contrast.", "duration_seconds": 6.0, "audio_path": "",
                "stat_contrast": server._sanitize_stat_contrast({
                    "before_label": "Legacy " + long_str, "before_value": "$999,999,999/mo " + long_str,
                    "after_label": "Modern " + long_str, "after_value": "$123,456/mo " + long_str,
                    "delta_badge": "-99.9% " + long_str, "kicker": "Impact " + long_str, "tone": "positive",
                }),
            },
            {
                "id": "s2", "section_title": "Quote ==Wall==", "visual_hint": "quote_wall", "visual_icon": "message-square",
                "text": "Quotes.", "duration_seconds": 6.0, "audio_path": "",
                "quote_wall": server._sanitize_quote_wall([
                    {"quote": f"Quote {i} " + long_str, "author": f"Author {i} " + long_str, "role": long_str, "source": long_str}
                    for i in range(3)
                ]),
            },
            {
                "id": "s3", "section_title": "Head to ==Head==", "visual_hint": "scoreboard", "visual_icon": "award",
                "text": "Scoreboard.", "duration_seconds": 6.0, "audio_path": "",
                "scoreboard": sb_scores,
            },
            {
                "id": "s4", "section_title": "Visual ==Metaphor==", "visual_hint": "metaphor", "visual_icon": "layers",
                "text": "Metaphor.", "duration_seconds": 6.0, "audio_path": "",
                "metaphor": server._sanitize_metaphor({
                    "kind": "ratio_strip", "headline": "Headline " + long_str, "sublabel": "Sublabel " + long_str,
                    "ratio_filled": 4, "ratio_total": 5, "items": [f"Step {i} " + long_str for i in range(5)],
                }),
            },
            {
                "id": "s5", "section_title": "Next ==Chapter==", "visual_hint": "stinger", "visual_icon": "bookmark",
                "text": "Stinger.", "duration_seconds": 6.0, "audio_path": "",
                "stinger_data": server._sanitize_stinger_data({
                    "chapter_number": "05", "chapter_title": "Chapter " + long_str, "kicker": "Kicker " + long_str, "surface": "cream",
                }),
            },
            {
                "id": "s6", "section_title": "Editorial ==Split==", "visual_hint": "editorial", "visual_icon": "file",
                "text": "Editorial.", "duration_seconds": 6.0, "audio_path": "",
                "editorial_clipping": server._sanitize_editorial_clipping({
                    "headline": long_str, "excerpt": "Excerpt " + long_str, "source_label": "Source " + long_str,
                }),
            },
            {
                "id": "s7", "section_title": "Bench ==Chart==", "visual_hint": "benchmark", "visual_icon": "bar-chart",
                "text": "Benchmark.", "duration_seconds": 6.0, "audio_path": "",
                "benchmark_chart": server._sanitize_benchmark_chart({
                    "title": "Chart " + long_str,
                    "items": [{"label": f"Model {i} " + long_str, "value": 80 - i} for i in range(4)],
                }),
            },
            {
                "id": "s8", "section_title": "Leader ==Board==", "visual_hint": "leaderboard", "visual_icon": "trophy",
                "text": "Leaderboard.", "duration_seconds": 6.0, "audio_path": "",
                "leaderboard_items": server._sanitize_leaderboard_items([
                    {"rank": i + 1, "name": f"Model {i} " + long_str, "score": f"145{i} pts " + long_str}
                    for i in range(4)
                ]),
            },
            {
                "id": "s9", "section_title": "Metric ==Cards==", "visual_hint": "scorecard", "visual_icon": "gauge",
                "text": "Scorecard.", "duration_seconds": 6.0, "audio_path": "",
                "metric_cards": server._sanitize_metric_cards([
                    {"label": f"Metric {i} " + long_str, "value": f"$4.{i}0/task " + long_str, "sublabel": long_str}
                    for i in range(4)
                ]),
            },
        ]

        node = shutil.which("node") or "/home/user3/.local/bin/node"
        if not Path(node).exists() and not shutil.which("node"):
            self.skipTest("Node binary unavailable")

        node_script = r"""
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const { renderToStaticMarkup } = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
const Div = ({ children, ...props }) => React.createElement('div', props, children);
const remotion = {
  ...realRemotion,
  useCurrentFrame: () => 24,
  useVideoConfig: () => ({ fps: 30, width: 1920, height: 1080, durationInFrames: 1800 }),
  AbsoluteFill: Div,
  Sequence: Div,
  Audio: () => null,
  Img: (props) => React.createElement('img', props),
  staticFile: (value) => value,
};
const origLoad = Module._load;
Module._load = function (id, parent, main) {
  return id === 'remotion' ? remotion : origLoad.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) {
  Module._extensions[ext] = (m, filename) => {
    const out = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true },
    }).outputText;
    m._compile(out, filename);
  };
}
Module._extensions['.woff2'] = (m, filename) => { m.exports = filename; };
const sections = JSON.parse(fs.readFileSync(0, 'utf8'));
const { AgentSkillsVideo } = localRequire(path.resolve('src', 'compositions/AgentSkillsVideo.tsx'));
const { ShortsVideo } = localRequire(path.resolve('src', 'compositions/ShortsVideo.tsx'));
renderToStaticMarkup(React.createElement(AgentSkillsVideo, { title: 'Max *Length* 16:9', theme_palette: 'studio-cobalt', sections }));
renderToStaticMarkup(React.createElement(ShortsVideo, { title: 'Max ==Length== 9:16', theme_palette: 'studio-cobalt', sections }));
process.stdout.write('MAX_DENSITY_OK\n');
"""
        res = subprocess.run(
            [str(node), "-e", node_script],
            input=json.dumps(sections),
            cwd=REMOTION,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr or res.stdout)
        self.assertIn("MAX_DENSITY_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
