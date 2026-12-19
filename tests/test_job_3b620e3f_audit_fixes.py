"""Regressions for every defect found in the job_3b620e3f quality audit."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "video-factory/app"))

from test_video_style_server import load_server_module  # noqa: E402
from video_factory.providers.tts import build_prepared_tts  # noqa: E402
from video_factory.stages.beats import plan_beat_sheet  # noqa: E402
from video_factory.stages.thumbnail import build_thumbnail_visual_prompt, sanitize_visual_prompt  # noqa: E402
from video_factory.stages.timeline import _subtitle_chunks  # noqa: E402
from video_factory.stages.verifier import (  # noqa: E402
    apply_targeted_section_repairs,
    build_section_repair_prompt,
    infer_stat_contrast_tone,
    verify_pre_tts_plan,
)


def _find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    candidate = Path("/home/user3/.local/bin/node")
    if candidate.exists():
        return str(candidate)
    return None


class Job3b620e3fAuditFixesTest(unittest.TestCase):
    def test_no_hardcoded_sre_diagram_overwrite_on_general_public_architecture_topic(self) -> None:
        server = load_server_module()
        sections = [
            {
                "id": "s1",
                "visual_hint": "stat_contrast",
                "section_title": "The Next ==Leap== in AI?",
                "text": "Chat models cost little while autonomous runs cost more.",
                "content_kind": "explanatory",
                "claim_ids": [],
                "stat_contrast": {
                    "before_label": "Standard Chat",
                    "before_value": "Low Cost",
                    "after_label": "Astra Agent",
                    "after_value": "$4.40 / task",
                    "delta_badge": "+266% Cost",
                    "kicker": "Complex agentic runs spike per-task billing",
                },
            },
            {
                "id": "s2",
                "visual_hint": "motion",
                "section_title": "Under the ==Hood== of Astra",
                "text": "Astra tracks live video, audio, and memory across apps.",
                "key_points": ["Live screen input", "Continuous memory", "App execution"],
                "content_kind": "explanatory",
                "claim_ids": [],
            },
            {
                "id": "s3",
                "visual_hint": "benchmark",
                "section_title": "Handling the ==Messy Real World==",
                "text": "On Terminal-Bench 4.1, Astra scored 67.3% at $4.40 per task.",
                "key_points": ["Terminal-Bench 4.1 score", "67.3% success", "$4.40 per task"],
                "content_kind": "factual",
                "claim_ids": [],
                "benchmark_chart": {
                    "title": "Terminal-Bench 4.1",
                    "items": [
                        {"label": "GPT-6.3 Astra", "value": 67.3, "display_value": "67.3%", "highlight": True},
                        {"label": "Previous Model", "value": 61.2, "display_value": "61.2%"},
                    ],
                },
            },
            {
                "id": "s4",
                "visual_hint": "table",
                "section_title": "Should You ==Upgrade Today==?",
                "text": "Coding sees high value while casual writing is slower.",
                "content_kind": "explanatory",
                "claim_ids": [],
                "table_headers": ["User Type", "Astra Fit"],
                "table_rows": [["Coding", "High Value"], ["Casual", "Poor Value"]],
            },
        ]

        norm = server.normalize_sections(
            sections,
            4,
            topic="GPT-6.3 Astra Architecture: Benchmarks & Systems Deep Dive",
            audience="General public and everyday users — plain English, relatable real-world impact, avoid jargon",
            visual_focus="motion",
        )
        # stat_contrast auto-infers warning tone for +266% Cost
        self.assertEqual("warning", norm[0]["stat_contrast"]["tone"])
        # s3 stays a benchmark (never hijacked to Signals -> AI Correlation -> Operator Action)
        self.assertEqual("benchmark", norm[2]["visual_hint"])
        self.assertNotIn("diagram_nodes", norm[2])
        all_text = json.dumps(norm)
        self.assertNotIn("AI Correlation", all_text)
        self.assertNotIn("Operator Action", all_text)

        # Explicit diagram request for a technical audience derives diagram nodes from section key_points
        explicit_secs = [
            {
                "id": "s1",
                "visual_hint": "concept",
                "section_title": "Request Intake",
                "text": "Requests pass intake, validation, and storage.",
                "key_points": ["Request Intake", "Schema Validation", "Durable Storage"],
            },
            {
                "id": "s2",
                "visual_hint": "comparison",
                "section_title": "Compare Modes",
                "text": "Sync vs async comparison.",
                "comparison_items": [
                    {"label": "Sync", "value": "Low Latency"},
                    {"label": "Async", "value": "High Durability"},
                ],
            },
            {
                "id": "s3",
                "visual_hint": "concept",
                "section_title": "Summary",
                "text": "Keep stages decoupled.",
                "key_points": ["Decoupled stages", "Bounded retries"],
            },
        ]
        norm_explicit = server.normalize_sections(
            explicit_secs,
            2,
            topic="Include one architecture or workflow diagram for distributed services",
        )
        diag_sec = next(s for s in norm_explicit if s["visual_hint"] == "architecture")
        diag_labels = [n["label"] for n in diag_sec["diagram_nodes"]]
        self.assertEqual(["Request Intake", "Schema Validation", "Durable Storage"], diag_labels)

        for text in ("Storage and validation happen before intake.", "We then discuss latency, throughput and cost."):
            section = dict(explicit_secs[0], text=text)
            result = server.normalize_sections([section], 2, topic="Include a workflow diagram.")
            self.assertEqual("concept", result[0]["visual_hint"])
            self.assertNotIn("diagram_nodes", result[0])

    def test_seo_tags_citations_and_thumbnail_markup_hygiene(self) -> None:
        server = load_server_module()
        seo = server._build_seo_metadata(
            {
                "title": "GPT-6.3 Astra Architecture: Benchmarks & Systems Deep Dive",
                "subtitle": "Real Performance and Costs for Everyday Users",
                "sections": [
                    {"section_title": "The Next ==Leap== in AI?", "text": "Intro.", "duration_seconds": 20},
                    {"section_title": "The Price Tag", "text": "Costs.", "duration_seconds": 20},
                ],
            },
            "GPT-6.3 Astra: Is the New AI Model Actually Worth It?",
            2,
        )
        tags_lower = {t.lower() for t in seo["youtube_tags"]}
        self.assertIn("ai", tags_lower)
        self.assertNotIn("n8n", tags_lower)
        self.assertNotIn("devops", tags_lower)
        self.assertNotIn("video production", tags_lower)

        # Citation truncation respects word boundaries ("Persistent Mode", never "Persistent Mod")
        raw_cite = "GPT-6.3 Astra Deep Dive: Video Understanding, Persistent Mode and Pricing · www.youtube.com"
        sanitized = server._sanitize_source_citation(raw_cite)
        self.assertLessEqual(len(sanitized), 100)
        title_short = server._truncate_on_word_boundary(
            "GPT-6.3 Astra Deep Dive: Video Understanding, Persistent Mode Benchmarks",
            60,
        )
        self.assertLessEqual(len(title_short), 60)
        self.assertTrue(title_short.endswith("Persistent"), title_short)
        self.assertFalse(title_short.endswith("Mod"))
        title_short_62 = server._truncate_on_word_boundary(
            "GPT-6.3 Astra Deep Dive: Video Understanding, Persistent Mode Benchmarks",
            62,
        )
        self.assertTrue(title_short_62.endswith("Persistent Mode"), title_short_62)

        # Thumbnail visual prompt strips ==phrase== / *phrase* editorial markers
        self.assertEqual("The Next Leap in AI?", sanitize_visual_prompt("The Next ==Leap== in *AI*? "))
        thumb_prompt = build_thumbnail_visual_prompt(
            topic="GPT-6.3 Astra Review",
            sections=[{"section_title": "The Next ==Leap== in AI?"}, {"section_title": "Under the ==Hood== of Astra"}],
        )
        self.assertNotIn("==", thumb_prompt)
        self.assertIn("The Next Leap in AI?", thumb_prompt)

        # select_thumbnail_copy strips duplicated hook prefix instead of showing "GPT-6.3 Astra Architecture" twice
        hook, sub = server.select_thumbnail_copy(
            {"thumbnail_text": "GPT-6.3 Astra Architecture", "youtube_title": "GPT-6.3 Astra Architecture: Benchmarks & Systems Deep Dive"},
            {"title": "GPT-6.3 Astra Architecture: Benchmarks & Systems Deep Dive", "subtitle": "Real Costs"},
            "GPT-6.3 Astra Architecture",
        )
        self.assertEqual("GPT-6.3 Astra Architecture", hook)
        self.assertEqual("Benchmarks & Systems Deep Dive", sub)

    def test_subtitle_chunks_avoid_single_word_orphan_cues(self) -> None:
        samples = [
            (
                "Silicon Valley claims GPT-6.3 Astra represents a massive generational breakthrough "
                "for daily computer tasks. Yet beneath the flashy launch presentations lies an uncomfortable "
                "reality for ordinary consumers facing skyrocketing compute expenses. Marketing teasers "
                "promise direct autonomous operation across your laptop, but early deployment data shows "
                "operating expenses climbing over three times higher than typical chat models.",
                23.17,
            ),
            (
                "Standard automated software testing exposes how Astra actually performs when messy "
                "real-world errors strike. On Terminal-Bench 4.1, GPT-6.3 Astra achieved a score of "
                "67.3% at a cost of $4.40 per task. That means two out of every three system problems "
                "get resolved cleanly, but running fifty automated office chores every day creates "
                "staggering monthly API charges.",
                22.69,
            ),
            (
                "Looking at the Daily Assistant Tier, users enjoy a predictable flat rate, whereas the "
                "Astra Autonomous Tier introduces variable pricing per task. Alongside billing increases, "
                "the Latency Impact introduces noticeable delays during execution. Power users quickly "
                "exhaust standard quotas, forcing reliance on premium compute pools.",
                18.83,
            ),
        ]
        for text, dur in samples:
            chunks = _subtitle_chunks(text, dur)
            self.assertTrue(chunks)
            reconstructed = " ".join(" ".join(chunks).split())
            self.assertEqual(" ".join(text.split()), reconstructed)
            for chunk in chunks:
                lines = chunk.splitlines()
                self.assertLessEqual(len(lines), 2, chunk)
                self.assertTrue(all(len(ln) <= 42 for ln in lines), chunk)
                self.assertGreaterEqual(len(chunk.split()), 2, f"Orphan 1-word cue found: {chunk!r} in {chunks}")

    def test_verifier_catches_unspoken_keypoints_ungrounded_quote_and_narration_collapse(self) -> None:
        sections = [
            {
                "id": "s6",
                "section_title": "The Price Tag: ==Real Limits==",
                "visual_hint": "comparison",
                "content_kind": "explanatory",
                "claim_ids": [],
                "duration_seconds": 19.0,
                "text": (
                    "Looking at the Daily Assistant Tier, users enjoy a predictable flat rate, whereas the "
                    "Astra Autonomous Tier introduces variable pricing per task. Alongside billing increases, "
                    "the Latency Impact introduces noticeable delays during execution. Power users quickly "
                    "exhaust standard quotas, forcing reliance on premium compute pools."
                ),
                "comparison_items": [
                    {"label": "Daily Assistant Tier", "value": "Predictable rate", "detail": "Predictable chat drafting"},
                    {"label": "Astra Autonomous Tier", "value": "Variable billing", "detail": "Higher cost per task"},
                    {"label": "Latency Impact", "value": "Noticeable lag", "detail": "Extra thinking time"},
                ],
                "key_points": [
                    "Rapid quota exhaustion",
                    "High local hardware heat",
                    "Frequent peak-hour throttling",
                ],
            },
            {
                "id": "s7",
                "section_title": "What the ==Fine Print== Says",
                "visual_hint": "editorial",
                "content_kind": "factual",
                "claim_ids": [],
                "duration_seconds": 20.0,
                "text": (
                    "Official system disclosures warn that long continuous memory sessions introduce "
                    "context confusion and subtle spreadsheet errors unless humans review outputs."
                ),
                "editorial_clipping": {
                    "headline": "System Model Card Disclosures",
                    "excerpt": "Long continuous sessions show increased context drift across active spreadsheets.",
                    "highlight_phrase": "context drift across active spreadsheets",
                    "source_label": "GPT-6.3 Astra System Card",
                },
                "key_points": [
                    "Continuous context confusion",
                    "Spreadsheet formula drift",
                    "Mandatory human review",
                ],
            },
        ]
        prep = build_prepared_tts(sections)
        sheet = plan_beat_sheet({"title": "Astra Limits", "sections": sections}, prep, motion_enabled=False)

        # beats.py now progresses editorial-split across key_points!
        s7_beats = sheet["sections"][1]["beats"]
        self.assertEqual("editorial-split", s7_beats[0]["beat_type"])
        s7_focus = [b["focal_target"].get("focus_index") for b in s7_beats]
        self.assertEqual([0, 1, 2], sorted(set(x for x in s7_focus if x is not None)))

        rep = verify_pre_tts_plan(
            {"title": "Astra Limits", "sections": sections},
            prep,
            sheet,
            verified_claims=[{"claim_id": "c1", "text": "Terminal-Bench 4.1 score is 67.3%."}],
            run_ssr=False,
        )
        parity_msgs = [a["message"] for a in rep["anomalies"] if a["code"] == "visual_narration_parity_gap"]
        self.assertTrue(any("High local hardware heat" in m and "Frequent peak-hour throttling" in m for m in parity_msgs), parity_msgs)
        self.assertTrue(any(a["code"] == "ungrounded_editorial_quote" and a["section_id"] == "s7" for a in rep["anomalies"]), rep["anomalies"])

        repair_prompt, allowed = build_section_repair_prompt("Astra Limits", sections, rep["anomalies"], duration_minutes=2.0)
        self.assertIn("original_word_count", repair_prompt)
        self.assertIn("PRESERVE NARRATION LENGTH", repair_prompt)

        # Reject collapsing a 45-word section down to 14 words when duration_budget_drift shrink isn't requested
        collapsed_updated, collapsed_ids, rejected = apply_targeted_section_repairs(
            sections,
            {
                "sections": [
                    {
                        "id": "s6",
                        "text": "Daily Assistant Tier, Astra Autonomous Tier, and Latency Impact all affect billing.",
                    }
                ]
            },
            allowed,
            allow_length_shrink=False,
        )
        self.assertEqual([], collapsed_ids)
        self.assertIn("s6:narration_collapsed", rejected)
        self.assertEqual(sections[0]["text"], collapsed_updated[0]["text"])

        # Stat contrast tone inference handles cost/latency increases accurately
        self.assertEqual("warning", infer_stat_contrast_tone("+266% Cost", "Average Complex Task Cost"))
        self.assertEqual("positive", infer_stat_contrast_tone("-67%", "Cuts daily run cost"))

    def test_studio_cobalt_all_scenes_light_cards_contrast_and_beat_progress_in_ssr(self) -> None:
        node = _find_node()
        if not node or not (REMOTION / "node_modules").exists():
            self.skipTest("Node binary or Remotion node_modules unavailable")

        sections = [
            {
                "id": "s1",
                "section_title": "The Next ==Leap== in AI?",
                "visual_hint": "stat_contrast",
                "visual_icon": "zap",
                "content_kind": "explanatory",
                "duration_seconds": 18.0,
                "text": "Standard Chat AI costs little per query. GPT-6.3 Astra autonomous tasks reach $4.40 / task.",
                "stat_contrast": {
                    "before_label": "Standard Chat AI",
                    "before_value": "$1.20 / task",
                    "after_label": "GPT-6.3 Astra",
                    "after_value": "$4.40 / task",
                    "delta_badge": "+266% Cost",
                    "kicker": "Average Complex Task Cost",
                },
                "key_points": ["Standard Chat baseline", "GPT-6.3 Astra cost spike"],
                "claim_ids": [],
            },
            {
                "id": "s2",
                "section_title": "Under the ==Hood== of Astra",
                "visual_hint": "motion",
                "visual_icon": "layers",
                "content_kind": "explanatory",
                "motion_scene": "motion-request-flow",
                "duration_seconds": 18.0,
                "text": "Engineers feed live screen video into continuous memory and execute autonomous app steps.",
                "key_points": ["Live screen ingestion", "Continuous memory", "Autonomous execution"],
                "claim_ids": [],
            },
            {
                "id": "s3",
                "section_title": "How Context ==Flows==",
                "visual_hint": "diagram",
                "visual_icon": "network",
                "content_kind": "explanatory",
                "source_citation": "Technical Architecture Overview",
                "duration_seconds": 18.0,
                "text": "Screen capture feeds planning memory before verified output completes the workflow.",
                "diagram_nodes": [
                    {"id": "cap", "label": "Screen Capture", "kind": "client", "tone": "infra"},
                    {"id": "mem", "label": "Planning Memory", "kind": "service", "tone": "control"},
                    {"id": "out", "label": "Verified Action", "kind": "model", "tone": "workload"},
                ],
                "diagram_edges": [
                    {"from": "cap", "to": "mem", "label": "streams"},
                    {"from": "mem", "to": "out", "label": "guides"},
                ],
                "key_points": ["Screen capture", "Planning memory", "Verified action"],
                "claim_ids": [],
            },
            {
                "id": "s4",
                "section_title": "How Thinking ==Actually Flows==",
                "visual_hint": "concept",
                "visual_icon": "cpu",
                "layout_variant": "spotlight-grid",
                "content_kind": "explanatory",
                "duration_seconds": 18.0,
                "text": "Astra performs multi-step plan verification, recursive checking, and noticeable response latency pauses.",
                "key_points": ["Multi-step plan verification", "Recursive error checking", "Noticeable response latency"],
                "claim_ids": [],
            },
            {
                "id": "s5",
                "section_title": "What the ==Fine Print== Says",
                "visual_hint": "editorial",
                "visual_icon": "file",
                "content_kind": "illustrative",
                "duration_seconds": 18.0,
                "text": "Persistent context confusion leads to silent spreadsheet drift requiring mandatory human oversight.",
                "editorial_clipping": {
                    "headline": "Illustrative Disclosure Example",
                    "excerpt": "Long sessions risk subtle spreadsheet drift without manual review checkpoints.",
                    "highlight_phrase": "subtle spreadsheet drift",
                    "highlight_tone": "amber",
                    "source_label": "Illustrative Example Card",
                },
                "key_points": ["Persistent context confusion", "Silent spreadsheet drift", "Mandatory human oversight"],
                "claim_ids": [],
            },
            {
                "id": "s6",
                "section_title": "Should You ==Upgrade Today==?",
                "visual_hint": "table",
                "visual_icon": "globe",
                "content_kind": "explanatory",
                "duration_seconds": 18.0,
                "text": "Coding & Systems shows high value, Casual Writing shows poor value, and Office Knowledge is moderate.",
                "table_headers": ["User Type", "Astra Fit"],
                "table_rows": [["Coding & Systems", "High Value"], ["Casual Writing", "Poor Value"], ["Office Knowledge", "Moderate"]],
                "key_points": ["Coding high ROI", "Casual poor value", "Office moderate fit"],
                "claim_ids": [],
            },
        ]
        prep = build_prepared_tts(sections)
        sheet = plan_beat_sheet({"title": "GPT-6.3 ==Astra==", "sections": sections}, prep, motion_enabled=True)

        ssr_script = ROOT / "video-factory/remotion/scripts/verify-ssr-contract.mjs"
        comp_secs = []
        cursor = 15
        rt_secs = []
        for idx, sec in enumerate(sections):
            plan_sec = sheet["sections"][idx]
            dur_f = int(round(sec["duration_seconds"] * 30))
            beats = []
            b_cur = cursor
            n_b = len(plan_sec["beats"])
            for bi, pb in enumerate(plan_sec["beats"]):
                b_end = cursor + dur_f if bi == n_b - 1 else min(cursor + dur_f - (n_b - 1 - bi), b_cur + max(30, dur_f // n_b))
                beats.append({
                    "anchor_id": pb["beat_id"],
                    "section_id": sec["id"],
                    "start_frame": b_cur,
                    "end_frame": b_end,
                    "scene": pb.get("scene") or pb["beat_type"],
                    "beat_type": pb["beat_type"],
                    "claim_ids": [],
                    "focal_target": pb.get("focal_target") or {},
                    "camera_motion": pb.get("camera_motion") or {},
                })
                b_cur = b_end
            sec_payload = {k: v for k, v in sec.items()}
            sec_payload["beats"] = beats
            if plan_sec.get("motion_scene"):
                sec_payload["motion_scene"] = plan_sec["motion_scene"]
            comp_secs.append(sec_payload)
            rt_secs.append({"id": sec["id"], "start_frame": cursor, "end_frame": cursor + dur_f})
            cursor += dur_f

        ssr_props = {
            "title": "GPT-6.3 ==Astra== Overview",
            "theme_palette": "studio-cobalt",
            "total_duration_frames": cursor + 150,
            "render_timing": {"total_duration_frames": cursor + 150, "sections": rt_secs},
            "sections": comp_secs,
            "visual_evidence": [],
            "evidence_shots": [],
        }
        clean_env = {k: v for k, v in os.environ.items() if k != "NODE_PATH"}
        ssr_res = subprocess.run([node, str(ssr_script)], input=json.dumps(ssr_props), env=clean_env, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, ssr_res.returncode, ssr_res.stderr)
        ssr_parsed = json.loads(ssr_res.stdout)
        self.assertTrue(ssr_parsed["ok"], ssr_parsed)

        # Render specific components in SSR under studio-cobalt to assert light cards, high-contrast headlines, and zero DevOps labels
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
let frame = 90;
const Div = ({ children, ...props }) => React.createElement('div', props, children);
const remotion = {
  ...realRemotion,
  useCurrentFrame: () => frame,
  useVideoConfig: () => ({ fps: 30, width: 1920, height: 1080, durationInFrames: 2400 }),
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

const props = JSON.parse(fs.readFileSync(0, 'utf8'));
const comp = localRequire(path.resolve('src/compositions/AgentSkillsVideo.tsx'));
const theme = comp.getTheme(props.title, 'studio-cobalt');
assert.equal(theme.headlineItalicColor, '#fde68a');

const allHtml = [];
props.sections.forEach((section, idx) => {
  const rt = props.render_timing.sections[idx];
  const dur = rt.end_frame - rt.start_frame;
  const beats = section.beats || [];
  const htmlList = beats.map((b) => {
    frame = Math.floor((b.start_frame + b.end_frame) / 2) - rt.start_frame;
    return renderToStaticMarkup(React.createElement(comp.SectionVisual, {
      section, theme, topic: props.title, sectionStartFrame: rt.start_frame, sectionDurationFrames: dur,
      sectionIndex: idx, totalSections: props.sections.length, evidence: [], receipts: [], editorialStyle: true,
    }));
  });
  htmlList.forEach((h) => {
    assert(h.includes('data-card-surface="light"'), `Section ${section.id} did not render light card surface under studio-cobalt`);
    assert(!h.includes('#e05a47') || section.visual_hint === 'stat_contrast', `Low-contrast #e05a47 leaked into headline in ${section.id}`);
    assert(!h.includes('Core Signal'), `DevOps Core Signal leaked in ${section.id}`);
    assert(!h.includes('Signal 2'), `DevOps Signal 2 leaked in ${section.id}`);
    assert(!h.includes('Operational Snapshot'), `DevOps Operational Snapshot leaked in ${section.id}`);
    assert(!h.includes('Architecture flow preview'), `DevOps Architecture flow preview leaked in ${section.id}`);
  });
  if (section.id === 's1') {
    const lateStat = htmlList[htmlList.length - 1];
    assert(lateStat.includes('#fee2e2') || lateStat.includes('#b91c1c'), 'Warning tone for +266% Cost missing in KineticStatContrast');
    assert(lateStat.includes('white-space:nowrap'), 'KineticStatContrast values must prevent mid-slash wrapping');
  }
  if (section.id === 's3') {
    assert(htmlList[0].includes('data-source-citation'), 'Diagram section must render source_citation');
  }
  if (section.id === 's5') {
    assert(new Set(htmlList).size >= 2, 'Editorial split right column must change active card across beats');
  }
  allHtml.push(...htmlList);
});
console.log('STUDIO_COBALT_AUDIT_SSR_OK');
"""
        node_res = subprocess.run(
            [node, "-e", probe_js],
            input=json.dumps(ssr_props),
            cwd=REMOTION,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(0, node_res.returncode, node_res.stderr)
        self.assertIn("STUDIO_COBALT_AUDIT_SSR_OK", node_res.stdout)


if __name__ == "__main__":
    unittest.main()
