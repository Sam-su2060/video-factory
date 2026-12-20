"""Tests for SQLite creative history ledger, anti-repetition director, multi-system Remotion designs, and job_34edda7e fixes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "video-factory/app"))

from test_video_style_server import load_server_module  # noqa: E402
from video_factory.stages import creative_history as ch  # noqa: E402
from video_factory.stages import thumbnail as thumb_stage  # noqa: E402
from video_factory.stages.decision_engine import (  # noqa: E402
    build_decision_triage_prompt,
    decide_video_plan,
)


def _find_node() -> str | None:
    return shutil.which("node") or ("/usr/local/bin/node" if Path("/usr/local/bin/node").exists() else None)


def _write_fake_completed_job(
    root: Path,
    job_id: str,
    *,
    topic: str,
    category: str,
    palette: str,
    design_system: str,
    thumb_layout: str,
    hints: list[str],
    titles: list[str],
    status: str = "completed",
    draft: bool = False,
) -> Path:
    jd = root / job_id
    jd.mkdir(parents=True, exist_ok=True)
    (jd / "status.json").write_text(
        json.dumps(
            {
                "job_id": job_id,
                "status": status,
                "draft": draft,
                "topic": topic,
                "request_category": category,
                "completed_at": f"2026-12-14T18:0{len(list(root.glob('job_*')))}:00Z",
            }
        ),
        encoding="utf-8",
    )
    (jd / "props.json").write_text(
        json.dumps(
            {
                "title": topic,
                "theme_palette": palette,
                "design_system": design_system,
                "aspect_ratio": "16:9",
                "sections": [
                    {"id": f"s{i+1}", "visual_hint": h, "section_title": t}
                    for i, (h, t) in enumerate(zip(hints, titles))
                ],
            }
        ),
        encoding="utf-8",
    )
    (jd / "thumbnail_meta.json").write_text(
        json.dumps({"mode": "remotion_data", "layout": thumb_layout}),
        encoding="utf-8",
    )
    return jd


class CreativeHistoryAndVarietyTests(unittest.TestCase):
    def test_stdlib_only_import(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.path.insert(0, 'video-factory/app'); "
                "from video_factory.stages import creative_history as m; "
                "print(m.CREATIVE_HISTORY_SCHEMA_VERSION, len(m.VALID_DESIGN_SYSTEMS))",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("1 5", proc.stdout)

    def test_sqlite_store_permissions_symlink_guard_and_backfill(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root = Path(tmp)
            db_path = root / "_memory" / "creative_history.sqlite"

            # Absent store read-only query must return [] without creating DB
            self.assertEqual([], ch.get_recent_creative_history(db_path))
            self.assertFalse(db_path.exists())

            # Symlink guard refuses symlinked DB or parent dir
            sym_db = root / "sym.sqlite"
            sym_db.symlink_to(db_path)
            with self.assertRaises(ch.CreativeHistoryError):
                ch.init_creative_history_store(sym_db)

            # Create fake completed + failed + draft jobs and backfill
            _write_fake_completed_job(
                root,
                "job_1111aaaa",
                topic="GPT-6.3 Astra vs Claude Fable 5.2",
                category="head_to_head_comparison",
                palette="editorial-obsidian",
                design_system="benchmark_lab",
                thumb_layout="data_hero",
                hints=["stat_contrast", "benchmark", "table"],
                titles=["Price Gap", "Coding ==Scores==", "Where It Doesn't Win"],
            )
            _write_fake_completed_job(
                root,
                "job_2222bbbb",
                topic="Failed WIP Job",
                category="model_release",
                palette="editorial-obsidian",
                design_system="editorial_magazine",
                thumb_layout="data_hero",
                hints=["stat_contrast"],
                titles=["Broken"],
                status="failed",
            )
            _write_fake_completed_job(
                root,
                "job_3333cccc",
                topic="Draft Preview Job",
                category="model_release",
                palette="editorial-obsidian",
                design_system="editorial_magazine",
                thumb_layout="data_hero",
                hints=["stat_contrast"],
                titles=["Draft"],
                status="completed",
                draft=True,
            )

            added = ch.sync_completed_jobs_to_creative_history(root, db_path)
            self.assertEqual(1, added)
            self.assertEqual(0o700, stat.S_IMODE(db_path.parent.stat().st_mode))
            self.assertEqual(0o600, stat.S_IMODE(db_path.stat().st_mode))

            rows = ch.get_recent_creative_history(db_path, limit=5)
            self.assertEqual(1, len(rows))
            self.assertEqual("job_1111aaaa", rows[0]["job_id"])
            self.assertEqual(["Price Gap", "Coding Scores", "Where It Doesn't Win"], rows[0]["section_titles"])
            self.assertEqual("stat_contrast", rows[0]["opening_visual_hint"])

            # Thumbnail regeneration updates stored thumbnail columns
            ch.update_job_thumbnail_history(
                db_path,
                "job_1111aaaa",
                thumbnail_mode="blueprint_schematic",
                thumbnail_layout="blueprint_schematic",
                thumbnail_hero_kind="metric_contrast",
            )
            updated = ch.get_recent_creative_history(db_path, limit=5)[0]
            self.assertEqual("blueprint_schematic", updated["thumbnail_layout"])
            self.assertEqual("metric_contrast", updated["thumbnail_hero_kind"])

            # Similarity helper distinguishes mirrored sequences from varied sequences
            self.assertGreater(
                ch.sequence_similarity(["stat_contrast", "benchmark", "table"], ["stat_contrast", "benchmark", "scorecard"]),
                0.50,
            )
            self.assertLess(
                ch.sequence_similarity(["stat_contrast", "benchmark", "table"], ["editorial", "architecture", "metaphor"]),
                0.20,
            )

    def test_four_auto_openings_keep_the_demo_and_respect_manual_choices(self):
        recent = []
        choices = set()
        opening = {"visual_hint":"concept", "text":"Which cable is loose?", "key_points":["Cable", "Signal"]}
        for _ in range(4):
            plan = {"layout_variant":"split-signals"}
            ch.vary_opening(opening, plan, recent)
            layout = thumb_stage.resolve_thumbnail_layout("remotion_data",
                hero_data={"demonstration":{"subject":"router", "context":"camera"}},
                recent_layouts=[row["thumbnail_layout"] for row in recent])
            self.assertIn(layout, ("demonstration", "demo_detail"))
            choices.add((plan["layout_variant"], layout))
            recent.insert(0, {"opening_layout":plan["layout_variant"], "thumbnail_layout":layout,
                              "opening_action":"question", "section_sequence":["concept","motion"]})
        self.assertEqual(4, len(choices))
        for change in ({"layout_variant":"split-signals"}, {"visual_hint":"diagram"}, {"table_rows":[{}]}):
            plan = {"layout_variant":"split-signals"}
            ch.vary_opening(dict(opening, **change), plan, recent)
            self.assertEqual("split-signals", plan["layout_variant"])
        self.assertIn("question", ch.build_creative_constraints(recent, request_category="technical_explainer")["recent_summary_lines"][0])

    def test_variety_compares_rendered_choices_independently(self):
        recent = [{"opening_action": "question", "theme_palette": "teal", "design_system": "board",
                   "section_sequence": ["concept", "diagram"], "thumbnail_layout": "demonstration"}]
        props = {"sections": [{"visual_hint": "concept", "text": "Open the lid."}, {"visual_hint": "diagram"}],
                 "theme_palette": "teal", "design_system": "board"}
        result = ch.variety_review(props, recent, "demo_detail", opening_reason="rotated",
                                   overrides={"theme_palette": True}, thumbnail_pinned=False)
        self.assertEqual({"opening_action": "distinct", "opening_layout": "rotated", "palette": "pinned",
                          "design": "repeated", "sequence_similarity": 1, "thumbnail": "distinct"}, result)
        result = ch.variety_review(props, [], "editorial_poster", opening_reason="no_history",
                                   overrides={}, thumbnail_pinned=True)
        self.assertEqual("pinned", result["thumbnail"])
        self.assertIsNone(result["sequence_similarity"])
        self.assertEqual("no_history", result["palette"])

    def test_opening_history_handles_old_exports_and_skips_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = root / "job_aa11bb22"
            job.mkdir()
            (job / "props.json").write_text(json.dumps({"sections":[{"text":"What changes?",
                "visual_hint":"concept", "layout_variant":"spotlight-grid"}]}))
            (root / "job_00000000").symlink_to(job)
            rows = [{"job_id": key} for key in (job.name,"job_00000000","../job_aa11bb22","missing")]
            ch.add_opening_history(root, rows)
            self.assertEqual("question", rows[0]["opening_action"])
            self.assertEqual("spotlight-grid", rows[0]["opening_layout"])
            self.assertTrue(all("opening_layout" not in row for row in rows[1:]))

    def test_stage0_cross_job_anti_repetition_and_user_override_respect(self) -> None:
        # 1. Without history -> preserves baseline defaults
        base_plan = decide_video_plan(
            "DeepSeek-v4.1-Flash Deep Dive: Architecture and Benchmarks",
            overrides={"motion_mode": "auto", "three_d_mode": "auto", "diagram_engine": "auto"},
        )
        self.assertEqual("editorial-obsidian", base_plan["effective_theme_palette"])
        self.assertEqual("editorial_magazine", base_plan["effective_design_system"])

        # 2. Simulate sequential model releases: Job 2 avoids Job 1, Job 3 avoids Jobs 1 & 2
        history: list[dict] = [
            {
                "job_id": "job_prev_1",
                "topic": "Claude 5 Release Deep Dive",
                "request_category": "model_release",
                "theme_palette": base_plan["effective_theme_palette"],
                "design_system": base_plan["effective_design_system"],
                "thumbnail_layout": "data_hero",
                "opening_visual_hint": "stat_contrast",
                "section_sequence": ["stat_contrast", "architecture", "editorial", "benchmark"],
                "section_titles": ["Where It Doesn't Win"],
            }
        ]
        prompt_with_hist = build_decision_triage_prompt(
            "DeepSeek-v4.1-Flash Release",
            {"request_category": "model_release", "subject": "DeepSeek-v4.1-Flash"},
            recent_creative_history=history,
        )
        self.assertIn("RECENT CHANNEL CREATIVE HISTORY", prompt_with_hist)
        self.assertIn("recommended_design_system", prompt_with_hist)

        plan2 = decide_video_plan(
            "DeepSeek-v4.1-Flash Deep Dive: Architecture and Benchmarks",
            overrides={"motion_mode": "auto", "three_d_mode": "auto", "diagram_engine": "auto"},
            recent_creative_history=history,
        )
        self.assertNotEqual(base_plan["effective_theme_palette"], plan2["effective_theme_palette"])
        self.assertNotEqual(base_plan["effective_design_system"], plan2["effective_design_system"])
        self.assertIn("palette_rotated_for_variety", plan2["policy_notes"])
        self.assertIn("design_system_rotated_for_variety", plan2["policy_notes"])
        self.assertIs(True, plan2["creative_variety_applied"])

        history.insert(
            0,
            {
                "job_id": "job_prev_2",
                "topic": "DeepSeek-v4.1-Flash Deep Dive",
                "request_category": "model_release",
                "theme_palette": plan2["effective_theme_palette"],
                "design_system": plan2["effective_design_system"],
                "thumbnail_layout": "metric_contrast",
                "opening_visual_hint": "editorial",
                "section_sequence": ["editorial", "architecture", "scorecard"],
                "section_titles": ["Model Card Specs"],
            },
        )
        plan3 = decide_video_plan(
            "Qwen 3.5 Ultra Release Architecture",
            overrides={"motion_mode": "auto", "three_d_mode": "auto", "diagram_engine": "auto"},
            recent_creative_history=history,
        )
        self.assertNotIn(plan3["effective_theme_palette"], {base_plan["effective_theme_palette"], plan2["effective_theme_palette"]})
        self.assertNotIn(plan3["effective_design_system"], {base_plan["effective_design_system"], plan2["effective_design_system"]})

        # 3. Explicit user override is never replaced by anti-repetition rotation
        pinned = decide_video_plan(
            "DeepSeek-v4.1-Flash Deep Dive",
            overrides={"theme_palette": "editorial-obsidian", "design_system": "editorial_magazine"},
            recent_creative_history=history,
        )
        self.assertEqual("editorial-obsidian", pinned["effective_theme_palette"])
        self.assertEqual("editorial_magazine", pinned["effective_design_system"])
        self.assertIs(False, pinned["creative_variety_applied"])

    def test_architect_prompt_injects_creative_history_without_breaking_caveat_contract(self) -> None:
        server = load_server_module()
        history = [
            {
                "job_id": "job_34edda7e",
                "topic": "DeepSeek-v4.1-Flash Deep Dive",
                "request_category": "model_release",
                "theme_palette": "editorial-obsidian",
                "design_system": "editorial_magazine",
                "thumbnail_layout": "data_hero",
                "opening_visual_hint": "stat_contrast",
                "section_sequence": ["stat_contrast", "architecture", "editorial", "benchmark"],
                "section_titles": ["The High-Cost Frontier Squeeze", "Where It Doesn't Win"],
            }
        ]
        prompt = server.build_architect_prompt(
            "Qwen 3.5 Coder Architecture",
            None,
            intake_plan={"request_category": "model_release", "editorial_angle": "MoE efficiency"},
            recent_creative_history=history,
        )
        self.assertIn("Where it doesn't win", prompt)
        self.assertIn("RECENT CHANNEL HISTORY", prompt)
        self.assertIn("stat_contrast", prompt)
        self.assertIn("Where It Doesn't Win", prompt)

    def test_thumbnail_factual_first_priority_and_layout_rotation(self) -> None:
        # Mirrors job_34edda7e where s1 is factual stat_contrast and s4 is illustrative benchmark_chart
        sections = [
            {
                "section_title": "The High-Cost Frontier Squeeze",
                "content_kind": "factual",
                "visual_hint": "stat_contrast",
                "stat_contrast": {
                    "before_label": "Frontier Closed API",
                    "before_value": "$3.00",
                    "after_label": "DeepSeek Flash Peak",
                    "after_value": "$0.30",
                    "delta_badge": "-90%",
                    "kicker": "Peak Uncached Input Per 1M Tokens",
                    "tone": "positive",
                },
                "key_points": ["90% input cost reduction", "Permissive MIT license"],
            },
            {
                "section_title": "Asymmetric Encoder-Decoder Routing",
                "content_kind": "factual",
                "visual_hint": "architecture",
                "diagram_nodes": [
                    {"id": "n1", "kind": "client", "label": "Prompt Ingest"},
                    {"id": "n2", "kind": "gateway", "label": "Sparse Router"},
                    {"id": "n3", "kind": "model", "label": "Causal Encoder (8B)"},
                    {"id": "n4", "kind": "model", "label": "Decoder FFNs (16B)"},
                ],
                "diagram_edges": [
                    {"from": "n1", "to": "n2", "label": "Tokens & Images"},
                    {"from": "n2", "to": "n3", "label": "Active Prefill"},
                    {"from": "n3", "to": "n4", "label": "Latent States"},
                ],
            },
            {
                "section_title": "Official Model-Card Proof",
                "content_kind": "factual",
                "visual_hint": "editorial",
                "editorial_clipping": {
                    "headline": "DeepSeek-V4.1-Flash Architecture & Open Weights",
                    "excerpt": "DeepSeek released DeepSeek-V4.1-Flash under the MIT license with a 1 million token window.",
                    "source_label": "Official DeepSeek Release Card",
                },
            },
            {
                "section_title": "Reasoning Benchmarks",
                "content_kind": "illustrative",
                "visual_hint": "benchmark",
                "benchmark_chart": {
                    "title": "Evaluations on Standard Coding",
                    "items": [
                        {"label": "Claude 3.5 Sonnet", "value": 93, "display_value": "93", "highlight": True},
                        {"label": "DeepSeek-Flash", "value": 88, "display_value": "88", "highlight": False},
                    ],
                },
            },
        ]
        hero = thumb_stage.extract_thumbnail_hero_data(
            sections,
            topic="DeepSeek-V4.1-Flash Deep Dive",
            request_category="model_release",
        )
        # Must pick factual stat_contrast over illustrative benchmark bars!
        self.assertEqual("metric_contrast", hero["kind"])
        self.assertEqual("$0.30", hero["after_value"])
        self.assertEqual(4, len(hero["schematic_nodes"]))
        self.assertIn("MIT license", hero["editorial_quote"])
        self.assertIn("blueprint_schematic", hero["available_layouts"])
        self.assertIn("editorial_poster", hero["available_layouts"])

        # Without recent history -> natural metric_contrast
        self.assertEqual(
            "metric_contrast",
            thumb_stage.resolve_thumbnail_layout("remotion_data", hero_data=hero, request_category="model_release"),
        )
        # After a metric_contrast job -> rotates to blueprint_schematic
        self.assertEqual(
            "blueprint_schematic",
            thumb_stage.resolve_thumbnail_layout(
                "remotion_data",
                hero_data=hero,
                request_category="model_release",
                recent_layouts=["metric_contrast"],
            ),
        )
        # After blueprint_schematic + metric_contrast -> rotates to another fresh layout (never repeating)
        next_layout = thumb_stage.resolve_thumbnail_layout(
            "remotion_data",
            hero_data=hero,
            request_category="model_release",
            recent_layouts=["blueprint_schematic", "metric_contrast"],
        )
        self.assertNotIn(next_layout, {"blueprint_schematic", "metric_contrast"})

        # Explicit layout mode works even without AI key and ignores recent_layouts
        self.assertEqual(
            "blueprint_schematic",
            thumb_stage.resolve_effective_thumbnail_mode("blueprint_schematic", env_default="remotion_data", has_api_key=False),
        )
        self.assertEqual(
            "editorial_poster",
            thumb_stage.resolve_thumbnail_layout("editorial_poster", hero_data=hero, recent_layouts=["editorial_poster"]),
        )

    def test_remotion_design_systems_new_thumbnails_and_job_34edda7e_ssr_fixes(self) -> None:
        node = _find_node()
        self.assertIsNotNone(node, "Node.js required for Remotion SSR tests")

        probe_js = r"""
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const localRequire = Module.createRequire(path.resolve('package.json'));
const ts = localRequire('typescript');
const React = localRequire('react');
const { renderToStaticMarkup } = localRequire('react-dom/server');
const realRemotion = localRequire('remotion');
let frame = 5;
const Div = ({ children, ...props }) => React.createElement('div', props, children);
const remotion = {
  ...realRemotion,
  useCurrentFrame: () => frame,
  useVideoConfig: () => ({ fps: 30, width: 1920, height: 1080, durationInFrames: 900 }),
  AbsoluteFill: Div, Sequence: Div, Audio: () => null, Img: () => null, staticFile: (v) => v,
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

const comp = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const thumbComp = localRequire(path.resolve('src/compositions/TopicThumbnailStill.tsx'));
const { VisualMetaphorCard } = localRequire(path.resolve('src/scenes/VisualMetaphorCard.tsx'));

// 1. New TopicThumbnailStill layouts: blueprint_schematic, editorial_poster (light & dark), theme-aware metric_contrast
const bpThumb = renderToStaticMarkup(React.createElement(thumbComp.TopicThumbnailStill, {
  title: 'DEEPSEEK V4.1 FLASH',
  subtitle: 'MoE Routing & Deployment',
  theme_palette: 'midnight-cyan',
  layout: 'blueprint_schematic',
  eyebrow: 'TECHHUB',
  banner_text: '-90% INPUT COST',
  hero_data: {
    kicker: 'SPARSE ROUTING',
    schematic_nodes: [
      { label: 'Prompt Ingest', kind: 'client' },
      { label: 'Sparse Router', kind: 'gateway' },
      { label: 'Causal Encoder (8B)', kind: 'model' },
    ],
    schematic_edges: [{ from_idx: 0, to_idx: 1, label: 'Tokens & Images' }],
  },
}));
assert(bpThumb.includes('data-thumbnail-layout="blueprint_schematic"'));
assert(bpThumb.includes('ARCHITECTURE SPEC'));
assert(bpThumb.includes('Prompt Ingest'));
assert(bpThumb.includes('Tokens &amp; Images'));

const epLight = renderToStaticMarkup(React.createElement(thumbComp.TopicThumbnailStill, {
  title: 'DEEPSEEK V4.1 FLASH',
  subtitle: 'Open MIT Weights & 1M Window',
  theme_palette: 'editorial-contrast',
  layout: 'editorial_poster',
  eyebrow: 'TECHHUB',
  hero_data: {
    kicker: 'RELEASE CARD',
    editorial_quote: 'DeepSeek released DeepSeek-V4.1-Flash under the MIT license.',
    editorial_source: 'Official Release Card',
  },
}));
assert(epLight.includes('data-thumbnail-layout="editorial_poster"'));
assert(epLight.includes('data-poster-paper="light"'));
assert(epLight.includes('MIT license'));

const epDark = renderToStaticMarkup(React.createElement(thumbComp.TopicThumbnailStill, {
  title: 'WHY CLAUDE REFUSED',
  subtitle: 'Guardrail Tripwire Analysis',
  theme_palette: 'amber-incident',
  layout: 'editorial_poster',
  hero_data: {
    kicker: 'POSTMORTEM',
    spec_pills: ['Safety trigger', 'Path parser halt', 'Token overhead'],
  },
}));
assert(epDark.includes('data-poster-paper="dark"'));
assert(epDark.includes('Safety trigger'));

// 2. All 5 AgentSkillsVideo design_system modes + zero spurious data-visual-hint pills + Python vs JSON fix
const designSystems = ['editorial_magazine', 'systems_blueprint', 'benchmark_lab', 'incident_dossier', 'clean_keynote'];
for (const ds of designSystems) {
  const fullHtml = renderToStaticMarkup(React.createElement(comp.AgentSkillsVideo, {
    title: 'DeepSeek-V4.1-Flash Architecture',
    theme_palette: ds === 'incident_dossier' ? 'amber-incident' : 'midnight-cyan',
    design_system: ds,
    frame_color: 'theme',
    sections: [
      {
        id: 's1',
        section_title: 'SDK Migration',
        text: 'Use the OpenAI Python SDK with the deepseek-flash model.',
        content_kind: 'factual',
        visual_hint: 'code',
        visual_icon: 'code',
        duration_seconds: 10,
        audio_path: '',
        code: 'from openai import OpenAI\nclient = OpenAI()\nmessages = [{"role": "user", "content": "Audit this."}]',
        key_points: ['Standard client', 'Flash model ID'],
      },
    ],
  }));
  assert(fullHtml.includes(`data-design-system="${ds}"`), `Missing data-design-system for ${ds}`);
  assert(!fullHtml.includes('data-visual-hint'), `Factual section must not emit data-visual-hint on ${ds}`);
  assert(fullHtml.includes('PYTHON') && !fullHtml.includes('>JSON<'), `Python SDK code must badge PYTHON, not JSON (${ds})`);
  if (ds === 'editorial_magazine' || ds === 'clean_keynote') {
    assert(!fullHtml.includes('data-video-frame='), `${ds} + frame_color=theme should render clean borderless frame`);
  }
}

// Pure JSON still badges JSON
const jsonHtml = renderToStaticMarkup(React.createElement(comp.SectionVisual, {
  section: {
    id: 's2',
    section_title: 'API Payload',
    text: 'Configure the JSON payload.',
    content_kind: 'factual',
    visual_hint: 'code',
    visual_icon: 'braces',
    duration_seconds: 10,
    audio_path: '',
    code: '{\n  "model": "deepseek-flash",\n  "max_tokens": 1024\n}',
    key_points: ['Model key', 'Token limit'],
  },
  theme: comp.getTheme('Payload', 'midnight-cyan'),
  topic: 'Payload',
  sectionStartFrame: 0,
}));
assert(jsonHtml.includes('>JSON<'));

// 3. VisualMetaphorCard ratio_strip overview beat (frame=5, slots start revealing at frame=90) renders non-blank preview
frame = 5;
const metHtml = renderToStaticMarkup(React.createElement(VisualMetaphorCard, {
  metaphor: {
    kind: 'ratio_strip',
    headline: 'Memory Footprint vs 80GB GPUs',
    ratio_filled: 3,
    ratio_total: 4,
    items: ['GPU 1 (80GB)', 'GPU 2 (80GB)', 'GPU 3 (80GB)', 'Cluster 4'],
  },
  accent: '#34d399',
  beats: [
    { anchor_id: 'b0', start_frame: 0, end_frame: 90, focal_target: {} },
    { anchor_id: 'b1', start_frame: 90, end_frame: 180, focal_target: { focus_index: 0 } },
    { anchor_id: 'b2', start_frame: 180, end_frame: 270, focal_target: { focus_index: 1 } },
  ],
  sectionStartFrame: 0,
}));
assert(metHtml.includes('data-revealed="false"'), 'Overview beat stays monotonically unrevealed before reveal frame');
assert(metHtml.includes('opacity:0.42'), 'Overview beat ratio_strip slots must show soft preview instead of empty black box');

console.log('CREATIVE_HISTORY_SSR_OK');
"""
        res = subprocess.run(
            [node, "-e", probe_js],
            cwd=REMOTION,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertIn("CREATIVE_HISTORY_SSR_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
