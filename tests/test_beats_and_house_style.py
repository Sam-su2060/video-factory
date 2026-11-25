"""Offline tests for D1a: house style, banned-prose lint, token-range beats, and diagram honesty."""
import copy
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory" / "app"))
sys.path.insert(0, str(ROOT / "tests"))

import test_claim_references as claim_fixtures
from video_factory.providers.tts import build_prepared_tts
from video_factory.stages.beats import (
    BEATS_PLANNER_VERSION,
    BEATS_SCHEMA_VERSION,
    COLD_OPEN_MAX_SECONDS,
    HOUSE_STYLE_VERSION,
    MAX_BEAT_HOLD_SECONDS,
    MAX_CODE_HOLD_SECONDS,
    MAX_MEDIAN_BEAT_SECONDS,
    MAX_STINGER_SECONDS,
    NARRATIVE_SPINE_SPECS,
    BeatContractError,
    check_substantive_anchor,
    collect_protected_spans,
    is_placeholder_diagram_label,
    lint_banned_prose,
    plan_beat_sheet,
    rewrite_banned_prose_bounded,
    validate_beat_sheet,
    validate_cold_open,
    validate_diagram_topology,
)
from video_factory.stages.pilot_render import MAX_PILOT_FRAMES, plan_pilot_ranges
from video_factory.stages.critic import build_final_text_report
from video_factory.stages.timeline import TimelineContractError, build_timeline, validate_timeline


class HouseStyleAndBeatsTest(unittest.TestCase):
    def setUp(self):
        Path("/tmp/opencode").mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp/opencode")
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_narrative_spine_specs_cover_all_supported_templates(self):
        expected = {
            "how_it_works",
            "walkthrough",
            "comparison",
            "release_explainer",
            "incident_analysis",
        }
        self.assertEqual(expected, set(NARRATIVE_SPINE_SPECS.keys()))
        for name, spec in NARRATIVE_SPINE_SPECS.items():
            self.assertGreaterEqual(len(spec.get("stages", ())), 5, name)
            self.assertTrue(spec.get("cold_open_style"), name)

    def test_banned_prose_lint_flags_unprotected_buzzwords_and_exempts_quotes_and_code_identifiers(self):
        claims = [
            {
                "claim_id": "clm_quote01",
                "text": "Upstream release notes state it will revolutionize seamless failover.",
                "supports": [
                    {
                        "source_id": "src_1",
                        "excerpt": "Upstream release notes state it will revolutionize seamless failover.",
                    }
                ],
            }
        ]
        section = {
            "id": "s1",
            "claim_ids": ["clm_quote01"],
            "code": "def seamless_failover(robust_retry: int) -> bool:\n    return True",
            "command_list": ["kubectl rollout status --robust-mode --leverage-cache"],
        }

        # 1. Unprotected marketing prose fails lint.
        bad_text = (
            "In today's fast-paced world, this cutting-edge controller is a game-changer "
            "that helps teams delve into robust telemetry."
        )
        bad_res = lint_banned_prose(bad_text, section=section, verified_claims=claims)
        self.assertEqual("fail", bad_res["status"])
        flagged_phrases = {h["phrase"] for h in bad_res["hits"]}
        self.assertIn("in today's fast-paced world", flagged_phrases)
        self.assertIn("cutting-edge", flagged_phrases)
        self.assertIn("game-changer", flagged_phrases)
        self.assertIn("delve into", flagged_phrases)
        self.assertIn("robust", flagged_phrases)

        # 2. Exact source quote and code/CLI identifiers are exempted and preserved byte-for-byte.
        exempt_text = (
            'The release notes state: "Upstream release notes state it will revolutionize seamless failover." '
            "Operators run `--robust-mode` with `seamless_failover` and ROBUST_RETRY_COUNT on /opt/cutting-edge/bin."
        )
        exempt_res = lint_banned_prose(exempt_text, section=section, verified_claims=claims)
        self.assertEqual("pass", exempt_res["status"], exempt_res)
        self.assertEqual([], exempt_res["hits"])
        self.assertGreaterEqual(len(exempt_res["exempted_hits"]), 3)

        rewritten, applied = rewrite_banned_prose_bounded(
            exempt_text,
            section=section,
            verified_claims=claims,
        )
        self.assertEqual(exempt_text, rewritten)
        self.assertEqual([], applied)

        # 3. Mixed text: unprotected buzzwords are rewritten while protected quote and CLI flags remain byte-identical.
        mixed_text = (
            'We leverage "Upstream release notes state it will revolutionize seamless failover." '
            "to unlock `--robust-mode` and seamless_failover in production."
        )
        rewritten_mixed, mixed_applied = rewrite_banned_prose_bounded(
            mixed_text,
            section=section,
            verified_claims=claims,
        )
        self.assertGreaterEqual(len(mixed_applied), 2)
        post_lint = lint_banned_prose(rewritten_mixed, section=section, verified_claims=claims)
        self.assertEqual("pass", post_lint["status"], post_lint)
        self.assertIn(
            '"Upstream release notes state it will revolutionize seamless failover."',
            rewritten_mixed,
        )
        self.assertIn("`--robust-mode`", rewritten_mixed)
        self.assertIn("seamless_failover", rewritten_mixed)
        self.assertNotIn("leverage", rewritten_mixed.lower())
        self.assertNotIn("unlock", rewritten_mixed.lower())

    def test_substantive_anchor_and_diagram_honesty_checks(self):
        # Section with concrete code walkthrough passes substantive anchor.
        code_sec = {
            "id": "s_code",
            "section_title": "Lease Acquisition",
            "visual_hint": "code",
            "text": "The controller acquires a lease timeout before writing state.",
            "code": "lease := client.Acquire(ctx, 15*time.Second)\nif !lease.Valid() { return ErrStaleLease }",
            "content_kind": "explanatory",
        }
        anchor_ok = check_substantive_anchor(code_sec)
        self.assertEqual("pass", anchor_ok["status"])
        self.assertIn("code_walkthrough", anchor_ok["anchors"])

        # Abstract filler section without numbers, code, comparisons, or mechanism cues fails substantive anchor.
        fluff_sec = {
            "id": "s_fluff",
            "section_title": "Overview",
            "visual_hint": "concept",
            "text": "Teams work together every day to build better software systems for everyone.",
            "content_kind": "explanatory",
        }
        anchor_bad = check_substantive_anchor(fluff_sec)
        self.assertEqual("fail", anchor_bad["status"])

        # Placeholder diagram labels fail diagram honesty.
        for bad_label in ("Node A", "Node B", "Node 1", "Service 2", "Component 1", "Monitoring Hub", "Placeholder"):
            self.assertTrue(is_placeholder_diagram_label(bad_label), bad_label)
        for good_label in ("Envoy Ingress", "etcd Raft Log", "PostgreSQL Primary", "Queue Worker"):
            self.assertFalse(is_placeholder_diagram_label(good_label), good_label)

        placeholder_diag = {
            "id": "s_diag_bad",
            "section_title": "System Topology",
            "visual_hint": "architecture",
            "text": "Requests route from the ingress proxy to the state store.",
            "diagram_nodes": [
                {"id": "n1", "label": "Node A", "kind": "gateway"},
                {"id": "n2", "label": "Node B", "kind": "service"},
                {"id": "n3", "label": "Service 1", "kind": "database"},
            ],
            "diagram_edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}],
        }
        diag_res = validate_diagram_topology(placeholder_diag, topic="Distributed Lease Architecture")
        self.assertEqual("fail", diag_res["status"])
        self.assertEqual("placeholder_diagram_labels", diag_res["reason"])

        # Non-system topic forced into a diagram fails diagram honesty.
        non_system_diag = {
            "id": "s_diag_topic",
            "section_title": "Career Roadmap",
            "visual_hint": "diagram",
            "text": "This learning path covers beginner to advanced certification study guide steps.",
            "diagram_nodes": [
                {"id": "n1", "label": "Linux Basics", "kind": "service"},
                {"id": "n2", "label": "Networking", "kind": "gateway"},
                {"id": "n3", "label": "Containers", "kind": "database"},
            ],
            "diagram_edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}],
        }
        non_sys_res = validate_diagram_topology(non_system_diag, topic="Kubernetes Learning Path and Study Guide")
        self.assertEqual("fail", non_sys_res["status"])
        self.assertEqual("non_system_topic_topology", non_sys_res["reason"])

        # Critic report surfaces banned_prose_lint, substantive_anchor, and diagram_honesty failures.
        script = {
            "title": "Synthetic",
            "claim_schema_version": 1,
            "claim_catalog": [],
            "sections": [
                {
                    **fluff_sec,
                    "claim_ids": [],
                    "text": "This cutting-edge platform will revolutionize everything.",
                    "visual_hint": "diagram",
                    "diagram_nodes": [
                        {"id": "n1", "label": "Node A", "kind": "service"},
                        {"id": "n2", "label": "Node B", "kind": "service"},
                        {"id": "n3", "label": "Node C", "kind": "database"},
                    ],
                }
            ],
        }
        prepared = build_prepared_tts(script["sections"])
        report = build_final_text_report(script, prepared, [], house_style_strict=True)
        self.assertEqual("fail", report["status"])
        by_code = {c["code"]: c for c in report["checks"] if c["path"] == "script.sections[0]"}
        self.assertEqual("fail", by_code["banned_prose_lint"]["status"])
        self.assertEqual("fail", by_code["substantive_anchor"]["status"])
        self.assertEqual("fail", by_code["diagram_honesty"]["status"])

    def test_token_range_beat_planner_and_authoritative_timeline_integration(self):
        sections = [
            {
                "id": "s1",
                "section_title": "Payoff and Failure Mode",
                "visual_hint": "comparison",
                "duration_seconds": 12.0,
                "audio_duration_seconds": 11.4,
                "text": (
                    "Split-brain writes corrupt primary storage within 200 milliseconds when a stale leader "
                    "ignores fencing tokens, whereas quorum leases block zombie writes before disk commit."
                ),
                "comparison_items": [
                    {"label": "Unfenced Leader", "value": "Corrupts state", "detail": "Stale writes bypass lock"},
                    {"label": "Fenced Quorum", "value": "Rejects stale epoch", "detail": "Storage checks token"},
                ],
                "claim_ids": ["clm_fence01"],
                "content_kind": "factual",
            },
            {
                "id": "s2",
                "section_title": "Epoch Verification Code",
                "visual_hint": "code",
                "duration_seconds": 14.0,
                "audio_duration_seconds": 13.2,
                "text": (
                    "The storage node compares the request epoch against the highest committed term on every write. "
                    "If the incoming token is lower, the write is rejected immediately with a stale epoch error."
                ),
                "code": (
                    "func (s *Store) Write(req WriteReq) error {\n"
                    "    if req.Epoch < s.CurrentEpoch() {\n"
                    "        return ErrStaleEpoch\n"
                    "    }\n"
                    "    return s.commit(req)\n"
                    "}"
                ),
                "claim_ids": ["clm_fence01"],
                "content_kind": "explanatory",
            },
        ]
        claims = [
            {
                "claim_id": "clm_fence01",
                "text": "Split-brain writes corrupt primary storage within 200 milliseconds without fencing tokens.",
                "supports": [
                    {
                        "source_id": "src_jepsen",
                        "excerpt": "Split-brain writes corrupt primary storage within 200 milliseconds without fencing tokens.",
                    }
                ],
            }
        ]
        prepared_tts = build_prepared_tts(sections)
        beat_sheet = plan_beat_sheet(
            {"title": "Fencing Tokens Explained", "sections": sections},
            prepared_tts,
            verified_claims=claims,
            spine_template="how_it_works",
            stinger_duration_seconds=0.8,
            topic="Fencing Tokens in Distributed Storage",
        )
        validated = validate_beat_sheet(beat_sheet, prepared_tts=prepared_tts)
        self.assertEqual(BEATS_SCHEMA_VERSION, validated["schema_version"])
        self.assertEqual(BEATS_PLANNER_VERSION, validated["beats_version"])
        self.assertEqual(HOUSE_STYLE_VERSION, validated["house_style_version"])
        self.assertEqual("pass", validated["cold_open"]["status"])
        self.assertLessEqual(validated["cold_open"]["payoff_window_seconds"], COLD_OPEN_MAX_SECONDS)
        self.assertLessEqual(validated["cold_open"]["stinger_duration_seconds"], MAX_STINGER_SECONDS)
        self.assertLessEqual(validated["summary"]["median_beat_duration_seconds"], MAX_MEDIAN_BEAT_SECONDS)
        self.assertEqual("cold-open-hook", validated["sections"][0]["beats"][0]["scene"])

        # Every section's beats partition 0..word_count-1 contiguously.
        for idx, sec_entry in enumerate(validated["sections"]):
            prep_words = prepared_tts["sections"][idx]["words"]
            cursor = 0
            for beat in sec_entry["beats"]:
                self.assertEqual(cursor, beat["word_start_index"])
                self.assertGreaterEqual(beat["word_end_index"], beat["word_start_index"])
                expected_ids = [
                    w["word_id"]
                    for w in prep_words[beat["word_start_index"] : beat["word_end_index"] + 1]
                ]
                self.assertEqual(expected_ids, beat["word_ids"])
                if beat["estimated_duration_seconds"] > MAX_BEAT_HOLD_SECONDS:
                    self.assertLessEqual(beat["estimated_duration_seconds"], MAX_CODE_HOLD_SECONDS)
                    self.assertTrue(beat["hold_reason"])
                cursor = beat["word_end_index"] + 1
            self.assertEqual(len(prep_words), cursor)

        # Build authoritative timeline with beat_sheet and stinger.
        timeline = build_timeline(
            sections,
            prepared_tts=prepared_tts,
            beat_sheet=validated,
        )
        validate_timeline(timeline)
        self.assertIn("stinger", timeline)
        self.assertEqual(24, timeline["stinger"]["duration_frames"])  # 0.8s * 30fps = 24 frames
        self.assertEqual("after_intro", timeline["stinger"]["placement"])
        self.assertTrue(timeline.get("beats_sha256"))
        self.assertEqual(
            len(validated["sections"][0]["beats"]),
            len(timeline["sections"][0]["beat_anchors"]),
        )
        self.assertEqual(
            "cold-open-hook",
            timeline["sections"][0]["beat_anchors"][0]["scene"],
        )

        # Reject stinger > 1.0s in both validate_cold_open and build_timeline.
        with self.assertRaises(BeatContractError):
            validate_cold_open(sections, stinger_duration_seconds=1.5)
        with self.assertRaises(TimelineContractError):
            build_timeline(sections, prepared_tts=prepared_tts, stinger_duration_seconds=1.5)

        # Reject beat hold > 8.0s when hold_reason is missing.
        tampered = json.loads(json.dumps(validated))
        tampered["sections"][0]["beats"][0]["estimated_duration_seconds"] = 9.2
        tampered["sections"][0]["beats"][0]["hold_reason"] = None
        with self.assertRaises(BeatContractError):
            validate_beat_sheet(tampered, prepared_tts=prepared_tts)

    def test_pipeline_writes_beats_json_and_attaches_beat_anchors_to_props(self):
        fixture_case = claim_fixtures.ServerClaimFlowTest()
        fixture_case.setUp()
        server = fixture_case.server
        job_builder = fixture_case.job
        script = {
            "title": "Synthetic",
            "claim_schema_version": 1,
            "claim_catalog": claim_fixtures.CATALOG,
            "sections": [
                {
                    **claim_fixtures.sections()[0],
                    "content_kind": "factual",
                    "duration_seconds": 9.0,
                }
            ],
        }
        job = job_builder(self.root, script)

        def fake_tts(text, audio_path, *args, **kwargs):
            audio_path.write_bytes(b"fixture-only-not-real-audio")
            speed = kwargs.get("speed", 1.0)
            return server.speech_result(
                text,
                audio_path,
                provider="edge-tts",
                model=None,
                voice="en-US-GuyNeural",
                settings={"response_format": "mp3", "speed": speed, "rate": server._edge_rate_from_speed(speed)},
            )

        def fake_render(cmd, stage, **kwargs):
            (job / "output.mp4").write_bytes(b"fixture-only-not-real-video")

        with patch.object(server, "audio_artifacts_are_complete", return_value=False), \
             patch.object(server, "audio_duration_seconds", return_value=6.0), \
             patch.object(server, "normalize_audio_loudness", return_value="applied_unmeasured"), \
             patch.object(server, "synthesize_speech", side_effect=fake_tts), \
             patch.object(server, "run_command", side_effect=fake_render):
            server.run_pipeline(job.name, job, "Synthetic", 1, "")

        self.assertTrue((job / "beats.json").exists())
        beats_data = json.loads((job / "beats.json").read_text(encoding="utf-8"))
        validate_beat_sheet(beats_data)

        timeline_data = json.loads((job / "timeline.json").read_text(encoding="utf-8"))
        self.assertTrue(timeline_data.get("beats_sha256"))

        props_data = json.loads((job / "props.json").read_text(encoding="utf-8"))
        self.assertEqual(BEATS_PLANNER_VERSION, props_data.get("beats_version"))
        self.assertEqual(HOUSE_STYLE_VERSION, props_data.get("house_style_version"))
        self.assertIn("cold_open", props_data)
        self.assertEqual(
            timeline_data["sections"][0]["beat_anchors"],
            props_data["sections"][0]["beats"],
        )

    def test_section_camera_motion_is_continuous_across_all_beat_types(self):
        long_text = " ".join(f"word{i}" for i in range(60))
        sections = [
            {"id": "s1", "visual_hint": "concept", "duration_seconds": 24.0, "text": long_text, "key_points": ["First", "Second", "Third"], "claim_ids": []},
            {"id": "s2", "visual_hint": "code", "duration_seconds": 24.0, "text": long_text, "code": "\n".join(f"line_{i}" for i in range(10)), "claim_ids": []},
            {"id": "s3", "visual_hint": "terminal", "duration_seconds": 24.0, "text": long_text, "command_list": ["cmd a", "cmd b", "cmd c"], "claim_ids": []},
            {"id": "s4", "visual_hint": "comparison", "duration_seconds": 24.0, "text": long_text, "comparison_items": [{"label": "A", "value": "1"}, {"label": "B", "value": "2"}], "claim_ids": []},
            {
                "id": "s5", "visual_hint": "diagram", "duration_seconds": 24.0, "text": long_text, "claim_ids": [],
                "diagram_nodes": [{"id": "n1", "label": "Ingress Proxy"}, {"id": "n2", "label": "Worker Pool"}],
                "diagram_edges": [{"from": "n1", "to": "n2", "label": "dispatch"}],
            },
        ]
        prepared_tts = build_prepared_tts(sections)
        sheet = plan_beat_sheet({"title": "Reliability", "sections": sections}, prepared_tts)
        for sec in sheet["sections"]:
            beats = sec["beats"]
            self.assertGreaterEqual(len(beats), 4)
            self.assertEqual(1.0, beats[0]["camera_motion"]["start_scale"])
            self.assertEqual(1.04, beats[-1]["camera_motion"]["end_scale"])
            for idx, beat in enumerate(beats):
                cam = beat["camera_motion"]
                self.assertNotEqual("steady", cam["mode"])
                self.assertGreaterEqual(cam["start_scale"], 1.0)
                self.assertLessEqual(cam["end_scale"], 1.04)
                self.assertGreater(cam["end_scale"], cam["start_scale"])
                if idx > 0:
                    self.assertEqual(beats[idx - 1]["camera_motion"]["end_scale"], cam["start_scale"])

    def test_b1_b2_code_focus_skips_closing_braces_and_rotates_concept_layouts(self):
        long_text = " ".join(f"word{i}" for i in range(60))
        braced_code = "\n".join([f"function run_{i}() {{" if i == 0 else f"  const step_{i} = {i};" for i in range(10)] + ["}", "}"])
        sections = [
            {"id": "s1", "visual_hint": "concept", "section_title": "Problem Scope", "duration_seconds": 18.0, "text": long_text, "key_points": ["A", "B", "C"], "claim_ids": []},
            {"id": "s2", "visual_hint": "concept", "section_title": "Architecture Basis", "duration_seconds": 18.0, "text": long_text, "key_points": ["D", "E", "F"], "claim_ids": []},
            {"id": "s3", "visual_hint": "concept", "section_title": "Recovery Sequence", "duration_seconds": 18.0, "text": long_text, "key_points": ["G", "H", "I"], "claim_ids": []},
            {"id": "s4", "visual_hint": "code", "section_title": "Worker Config", "duration_seconds": 24.0, "text": long_text, "code": braced_code, "claim_ids": []},
            {
                "id": "s5", "visual_hint": "diagram", "section_title": "Worker Flow", "duration_seconds": 24.0, "text": long_text, "claim_ids": [],
                "diagram_nodes": [{"id": "n1", "label": "Queue Ingest"}, {"id": "n2", "label": "Worker Pool"}],
                "diagram_edges": [{"from": "n1", "to": "n2", "label": "enqueue"}],
            },
        ]
        sheet = plan_beat_sheet({"title": "Worker Resilience", "sections": sections}, build_prepared_tts(sections))
        layouts = [sheet["sections"][i]["layout_variant"] for i in range(3)]
        self.assertEqual("step-timeline", layouts[2])
        self.assertNotEqual(layouts[0], layouts[1])
        self.assertNotEqual(layouts[1], layouts[2])
        self.assertEqual("animated_graph", sheet["sections"][4]["diagram_mode"])

        code_lines = braced_code.splitlines()
        code_beats = sheet["sections"][3]["beats"]
        last_focus = code_beats[-1]["focal_target"]
        focused_slice = code_lines[last_focus["start_line"] - 1 : last_focus["end_line"]]
        self.assertTrue(any(line.strip() not in {"", "}"} for line in focused_slice), focused_slice)

    def test_three_pilot_enabled_promotes_concept_or_motion_section_without_narrow_keyword_match(self):
        long_text = " ".join(f"token{i}" for i in range(44))
        sections = [
            {
                "id": "s1",
                "visual_hint": "concept",
                "section_title": "The Recursive Tool Trap",
                "duration_seconds": 14.0,
                "text": long_text,
                "key_points": ["Ambiguous payload", "Unbounded retries", "Mutation cascade"],
                "claim_ids": [],
            },
            {
                "id": "s2",
                "visual_hint": "code",
                "section_title": "Tracing the Failure Path",
                "duration_seconds": 14.0,
                "text": long_text,
                "code": "def trace():\n    return True",
                "claim_ids": [],
            },
            {
                "id": "s3",
                "visual_hint": "workflow",
                "section_title": "Deterministic Policy Routing",
                "duration_seconds": 14.0,
                "text": long_text,
                "diagram_nodes": [
                    {"id": "n1", "label": "Agent Core", "kind": "model"},
                    {"id": "n2", "label": "Policy Graph", "kind": "decision"},
                    {"id": "n3", "label": "Service API", "kind": "api"},
                ],
                "diagram_edges": [
                    {"from": "n1", "to": "n2", "label": "request"},
                    {"from": "n2", "to": "n3", "label": "allow"},
                ],
                "claim_ids": [],
            },
            {
                "id": "s4",
                "visual_hint": "concept",
                "section_title": "Resilient Execution Lifecycle",
                "duration_seconds": 20.0,
                "text": "Production stability depends on layered runtime constraints outside inference.",
                "key_points": ["Hard execution budgets", "Deterministic checks", "Human escalation queues"],
                "claim_ids": [],
            },
        ]
        sheet = plan_beat_sheet(
            {"title": "AI Agents in Production", "sections": sections},
            build_prepared_tts(sections),
            three_pilot_enabled=True,
        )
        three_sections = [sec for sec in sheet["sections"] if sec.get("three_pilot_enabled") is True]
        self.assertEqual(1, len(three_sections))
        self.assertEqual("s4", three_sections[0]["section_id"])
        self.assertEqual("motion-three-architecture", three_sections[0].get("motion_scene"))
        self.assertEqual("motion-three-architecture", three_sections[0]["beats"][0]["scene"])
        self.assertTrue(
            all(str(b["scene"]).startswith("motion-") and b["scene"] != "motion-three-architecture" for b in three_sections[0]["beats"][1:])
        )
        three_beat_seconds = sum(
            float(b.get("target_duration_seconds", 0.0))
            for sec in sheet["sections"]
            for b in sec.get("beats", [])
            if b.get("scene") == "motion-three-architecture"
        )
        self.assertLessEqual(three_beat_seconds, 11.0)

    def test_three_pilot_scales_safely_on_long_multi_section_videos(self) -> None:
        sections = []
        for idx in range(10):
            hint = "code" if idx % 2 == 0 else ("motion" if idx in (1, 3, 5, 7) else "concept")
            entry = {
                "id": f"s{idx + 1}",
                "visual_hint": hint,
                "section_title": f"Architecture Stage {idx + 1}",
                "duration_seconds": 30.0,
                "text": "Workers process queued requests cleanly with explicit policy checks across lanes and recovery paths.",
                "key_points": ["Request ingress", "Policy validation", "Worker execution"],
                "claim_ids": [],
            }
            if idx == 0:
                entry["visual_hint"] = "concept"
            elif hint == "code":
                entry["code"] = "def run():\n    return 'ok'\n"
            sections.append(entry)

        tts = build_prepared_tts(sections)
        sheet = plan_beat_sheet({"title": "Long Architecture Deep Dive", "sections": sections}, tts, three_pilot_enabled=True)
        three_sections = [sec for sec in sheet["sections"] if sec.get("three_pilot_enabled") is True]
        self.assertEqual(["s2", "s6"], [sec["section_id"] for sec in three_sections])
        for sec in three_sections:
            three_beats = [b for b in sec["beats"] if b["scene"] == "motion-three-architecture"]
            self.assertEqual(1, len(three_beats))

        timeline = build_timeline(sections, prepared_tts=tts, beat_sheet=sheet)
        composition = {"sections": copy.deepcopy(sections)}
        composition["render_timing"] = {
            "version": timeline["timeline_version"],
            **{k: timeline[k] for k in ("fps", "total_duration_frames", "intro", "outro", "stinger")},
            "sections": [
                {k: s[k] for k in ("id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")}
                for s in timeline["sections"]
            ],
        }
        for sec, row in zip(composition["sections"], timeline["sections"]):
            sec["beats"] = copy.deepcopy(row["beat_anchors"])
        plan = plan_pilot_ranges(timeline, composition, enabled=True, gl_mode="swiftshader")
        swangle_spans = [r for r in plan if r.gl_mode == "swangle"]
        self.assertEqual(2, len(swangle_spans))
        self.assertLessEqual(sum(r.end - r.start for r in swangle_spans), MAX_PILOT_FRAMES)


if __name__ == "__main__":
    unittest.main()
