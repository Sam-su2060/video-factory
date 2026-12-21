"""Tests for the professional-quality pipeline upgrades:
draft mode, color grading, per-section TTS pacing, and LLM-powered SEO.

These reuse the dependency-stub loader from test_video_style_server so the
FastAPI/OpenAI-dependent server module can be imported without those packages.
"""
from pathlib import Path
import asyncio
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module, server_dependency_stubs  # noqa: E402


class DraftModeTest(unittest.TestCase):
    def test_high_quality_render_command_uses_png_and_full_scale(self):
        server = load_server_module()
        cmd = server.build_render_command(Path("/tmp/out.mp4"), Path("/tmp/props.json"), "0-100", draft=False)
        self.assertIn("AgentSkillsVideo", cmd)
        self.assertIn("png", cmd)
        self.assertIn(server.RENDER_SCALE, cmd)
        self.assertNotIn("--jpeg-quality", cmd)
        self.assertNotIn("jpeg", cmd)

    def test_draft_render_command_uses_jpeg_and_draft_scale(self):
        server = load_server_module()
        cmd = server.build_render_command(Path("/tmp/out.mp4"), Path("/tmp/props.json"), "0-100", draft=True)
        self.assertIn("jpeg", cmd)
        self.assertIn(server.DRAFT_RENDER_SCALE, cmd)
        self.assertIn("--jpeg-quality", cmd)
        # frame range and props are always threaded through
        self.assertIn("0-100", cmd)
        self.assertIn("/tmp/props.json", cmd)

    def test_render_command_clamps_concurrency_to_visible_cpu_count(self):
        server = load_server_module()
        server.RENDER_CONCURRENCY = "999"
        original_cpu_count = server.os.cpu_count
        server.os.cpu_count = lambda: 4
        try:
            cmd = server.build_render_command(Path("/tmp/out.mp4"), Path("/tmp/props.json"), "0-100")
        finally:
            server.os.cpu_count = original_cpu_count

        concurrency_index = cmd.index("--concurrency") + 1
        self.assertEqual("4", cmd[concurrency_index])

    def test_render_command_passes_through_configured_concurrency_when_below_cpu_count(self):
        server = load_server_module()
        server.RENDER_CONCURRENCY = "2"
        original_cpu_count = server.os.cpu_count
        server.os.cpu_count = lambda: 8
        try:
            cmd = server.build_render_command(Path("/tmp/out.mp4"), Path("/tmp/props.json"), "0-100")
        finally:
            server.os.cpu_count = original_cpu_count

        concurrency_index = cmd.index("--concurrency") + 1
        self.assertEqual("2", cmd[concurrency_index])

    def test_render_command_handles_cpu_count_none(self):
        server = load_server_module()
        server.RENDER_CONCURRENCY = "3"
        original_cpu_count = server.os.cpu_count
        server.os.cpu_count = lambda: None
        try:
            cmd = server.build_render_command(Path("/tmp/out.mp4"), Path("/tmp/props.json"), "0-100")
        finally:
            server.os.cpu_count = original_cpu_count

        concurrency_index = cmd.index("--concurrency") + 1
        self.assertEqual("3", cmd[concurrency_index])

    def test_resolve_draft_mode_request_flag_overrides_env(self):
        server = load_server_module()
        self.assertTrue(server.resolve_draft_mode(SimpleNamespace(draft=True)))
        self.assertFalse(server.resolve_draft_mode(SimpleNamespace(draft=False)))
        # None falls back to the env default
        self.assertEqual(server.DRAFT_MODE, server.resolve_draft_mode(SimpleNamespace(draft=None)))


class ColorGradeTest(unittest.TestCase):
    def test_youtube_export_applies_color_grade_when_enabled(self):
        server = load_server_module()
        server.COLOR_GRADE_ENABLED = True
        cmd = server.build_youtube_export_command(Path("/tmp/in.mp4"), Path("/tmp/yt.mp4"))
        self.assertIn("-vf", cmd)
        self.assertIn(server.COLOR_GRADE_FILTER.strip(), cmd)
        self.assertIn("+faststart", cmd)
        self.assertIn(server.YOUTUBE_BITRATE, cmd)

    def test_youtube_export_skips_color_grade_when_disabled(self):
        server = load_server_module()
        server.COLOR_GRADE_ENABLED = False
        cmd = server.build_youtube_export_command(Path("/tmp/in.mp4"), Path("/tmp/yt.mp4"))
        self.assertNotIn("-vf", cmd)
        self.assertIn("+faststart", cmd)

    def test_youtube_export_supports_inline_metadata_and_copy_audio(self):
        server = load_server_module()
        cmd = server.build_youtube_export_command(
            Path("/tmp/in.mp4"),
            Path("/tmp/yt.mp4"),
            metadata=("Title", "Desc", "Topic"),
            copy_audio=True,
        )
        self.assertIn("copy", cmd[cmd.index("-c:a") + 1])
        self.assertIn("title=Title", cmd)
        self.assertIn("+faststart", cmd)
        self.assertEqual(server.YOUTUBE_PRESET, cmd[cmd.index("-preset") + 1])


class YoutubeSourceTest(unittest.TestCase):
    def test_youtube_source_prefers_original_render_when_telegram_uses_compressed_output(self):
        server = load_server_module()
        original_output = Path("/tmp/job/output.mp4")
        telegram_output = Path("/tmp/job/output_compressed.mp4")

        youtube_source = server.select_youtube_source(original_output, telegram_output)

        self.assertEqual(original_output, youtube_source)
        self.assertNotEqual(telegram_output, youtube_source)

    def test_youtube_premix_uses_original_render_when_music_is_applied(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            job_dir = Path(temp_dir)
            original_output = job_dir / "output.mp4"
            telegram_output = job_dir / "output_compressed.mp4"
            calls = []

            def fake_mix(input_path, output_path, sections):
                calls.append((input_path, output_path, sections))
                output_path.write_bytes(b"premix")
                return True

            old_mix = server.mix_background_music
            server.mix_background_music = fake_mix
            try:
                source, premix = server.prepare_youtube_export_source(
                    original_output,
                    telegram_output,
                    job_dir,
                    [{"section_title": "Intro"}],
                    music_applied=True,
                )
            finally:
                server.mix_background_music = old_mix

        self.assertEqual(original_output, calls[0][0])
        self.assertEqual(job_dir / "output_youtube_premix.mp4", source)
        self.assertEqual(job_dir / "output_youtube_premix.mp4", premix)

    def test_youtube_export_is_skipped_when_music_premix_fails(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            job_dir = Path(temp_dir)
            original_output = job_dir / "output.mp4"
            telegram_output = job_dir / "output_compressed.mp4"
            calls = []

            def fake_mix(input_path, output_path, sections):
                calls.append((input_path, output_path, sections))
                return False

            old_mix = server.mix_background_music
            server.mix_background_music = fake_mix
            try:
                source, premix = server.prepare_youtube_export_source(
                    original_output,
                    telegram_output,
                    job_dir,
                    [{"section_title": "Intro"}],
                    music_applied=True,
                )
            finally:
                server.mix_background_music = old_mix

        self.assertEqual(original_output, calls[0][0])
        self.assertIsNone(source)
        self.assertEqual(job_dir / "output_youtube_premix.mp4", premix)

    def test_youtube_export_cleans_premix_after_successful_export(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            job_dir = Path(temp_dir)
            premix = job_dir / "output_youtube_premix.mp4"
            youtube_output = job_dir / "output_youtube.mp4"
            premix.write_bytes(b"premix")
            calls = []

            def fake_export(input_path, output_path):
                calls.append((input_path, output_path))
                output_path.write_bytes(b"youtube")
                return True

            old_export = server.export_youtube_version
            server.export_youtube_version = fake_export
            try:
                exported = server.export_youtube_deliverable(premix, youtube_output, premix)
            finally:
                server.export_youtube_version = old_export

            self.assertFalse(premix.exists())

        self.assertTrue(exported)
        self.assertEqual([(premix, youtube_output)], calls)

    def test_youtube_export_publishes_only_a_finished_file(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            job_dir = Path(temp_dir)
            output = job_dir / "output_youtube.mp4"

            def ffmpeg(code):
                def run(cmd, _timeout):
                    Path(cmd[-1]).write_bytes(b"partial")
                    return SimpleNamespace(returncode=code)
                return run

            output.write_bytes(b"stale from an earlier attempt")
            with patch.object(server, "run_subprocess", side_effect=ffmpeg(124)):
                self.assertFalse(server.export_youtube_version(job_dir / "in.mp4", output))
            self.assertEqual([], list(job_dir.iterdir()))
            with patch.object(server, "run_subprocess", side_effect=ffmpeg(0)):
                self.assertTrue(server.export_youtube_version(job_dir / "in.mp4", output))
            self.assertEqual([output], list(job_dir.iterdir()))

    def test_youtube_export_cleans_premix_after_failed_export(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            job_dir = Path(temp_dir)
            premix = job_dir / "output_youtube_premix.mp4"
            youtube_output = job_dir / "output_youtube.mp4"
            premix.write_bytes(b"premix")

            old_export = server.export_youtube_version
            server.export_youtube_version = lambda _input, _output: False
            try:
                exported = server.export_youtube_deliverable(premix, youtube_output, premix)
            finally:
                server.export_youtube_version = old_export

            self.assertFalse(premix.exists())

        self.assertFalse(exported)


class FaststartTest(unittest.TestCase):
    def test_metadata_embed_reasserts_faststart(self):
        # The metadata embed is the final pass on the delivered MP4; without
        # +faststart a bare `-c copy` remux relocates moov to the end, breaking
        # progressive playback. Guard against regressing that flag.
        server = load_server_module()
        cmd = server.build_metadata_embed_command(
            Path("/tmp/in.mp4"), Path("/tmp/in.meta.mp4"), "T", "D", "topic"
        )
        self.assertIn("-movflags", cmd)
        self.assertIn("+faststart", cmd)
        self.assertIn("title=T", cmd)


class NarrationSanitizerTest(unittest.TestCase):
    def test_stage_direction_openers_are_removed_from_tts_text(self):
        server = load_server_module()

        self.assertEqual(
            "Architecting AI systems for scale requires explicit contracts.",
            server._sanitize_tts_text("Next, architecting AI systems for scale requires explicit contracts."),
        )
        self.assertEqual(
            "Continuous monitoring keeps production agents accountable.",
            server._sanitize_tts_text("Furthermore, continuous monitoring keeps production agents accountable."),
        )
        self.assertEqual(
            "Feedback loops keep the model aligned with reality.",
            server._sanitize_tts_text("Ultimately, feedback loops keep the model aligned with reality."),
        )


class CompositionDurationTest(unittest.TestCase):
    def test_composition_section_duration_caps_trailing_silence(self):
        server = load_server_module()

        duration = server.composition_section_duration({"duration_seconds": 30.0}, measured_duration=18.5)

        self.assertEqual(18.5 + server.SECTION_MAX_TRAILING_SILENCE_SECONDS, duration)

    def test_composition_section_duration_keeps_requested_padding_when_small(self):
        server = load_server_module()

        duration = server.composition_section_duration({"duration_seconds": 18.7}, measured_duration=18.5)

        self.assertEqual(18.7, duration)

    def test_section_gap_budget_stays_near_one_second(self):
        server = load_server_module()

        gap = (
            server.SECTION_MAX_TRAILING_SILENCE_SECONDS
            + server.SECTION_AUDIO_LEAD_IN_SECONDS
            + server.SECTION_VISUAL_TAIL_SECONDS
        )

        self.assertLessEqual(gap, 1.0)

    def test_tts_silence_trim_runs_before_loudnorm(self):
        server = load_server_module()

        self.assertIn("silenceremove", server.TTS_SILENCE_TRIM_FILTER)
        self.assertIn("areverse", server.TTS_SILENCE_TRIM_FILTER)

    def test_composition_section_duration_uses_measured_when_longer_than_requested(self):
        server = load_server_module()

        duration = server.composition_section_duration({"duration_seconds": 12.0}, measured_duration=18.5)

        self.assertEqual(18.5, duration)

    def test_composition_section_duration_falls_back_to_requested_without_audio(self):
        server = load_server_module()

        duration = server.composition_section_duration({"duration_seconds": 27.5}, measured_duration=0.0)

        self.assertEqual(27.5, duration)

    def test_build_prompt_requires_minimum_section_words(self):
        server = load_server_module()

        prompt = server.build_prompt("AI agents in production", 4)

        self.assertIn("NARRATION LENGTH (MANDATORY)", prompt)
        self.assertNotIn("concise sections instead of exhaustive coverage", prompt)

    def test_build_prompt_requires_rich_snippets_and_varied_diagrams(self):
        server = load_server_module()

        prompt = server.build_prompt("Kubernetes operators", 5)

        self.assertIn("SNIPPET DEPTH:", prompt)
        self.assertIn("DIAGRAM TOPOLOGY", prompt)
        self.assertIn("do not pad to a command count or promise copy-paste safety", prompt)


class SnippetNormalizationTest(unittest.TestCase):
    def test_double_escaped_newlines_become_real_lines(self):
        server = load_server_module()

        snippet = "signing: \\n  keys: \\n    - name: 'default'"
        normalized = server._normalize_snippet_text(snippet)

        self.assertEqual(3, len(normalized.splitlines()))
        self.assertNotIn("\\n", normalized)

    def test_normalize_sections_fixes_snippet_escapes(self):
        server = load_server_module()

        sections = server.normalize_sections(
            [
                {
                    "id": "s1",
                    "text": "Configuration drives the pipeline behavior in production.",
                    "duration_seconds": 20,
                    "visual_hint": "config",
                    "config_snippet": "stages:\\n  - build\\n  - test\\n  - deploy",
                }
            ],
            2,
            topic="CI/CD",
        )

        self.assertEqual(4, len(sections[0]["config_snippet"].splitlines()))


class TtsSpeedTest(unittest.TestCase):
    def test_default_speed_multiplier_is_ten_percent_faster(self):
        server = load_server_module()
        os.environ.pop("VIDEO_FACTORY_TTS_SPEED_MULTIPLIER", None)

        self.assertEqual(1.1, server.tts_speed_multiplier())

    def test_speed_multiplier_env_override_is_clamped(self):
        server = load_server_module()
        os.environ["VIDEO_FACTORY_TTS_SPEED_MULTIPLIER"] = "9"
        try:
            self.assertEqual(1.4, server.tts_speed_multiplier())
        finally:
            os.environ.pop("VIDEO_FACTORY_TTS_SPEED_MULTIPLIER", None)

    def test_section_speed_applies_global_multiplier(self):
        server = load_server_module()
        os.environ.pop("VIDEO_FACTORY_TTS_SPEED_MULTIPLIER", None)

        speed = server.tts_speed_for_section({"visual_hint": "concept"})

        self.assertAlmostEqual(0.96 * 1.1, speed, places=3)

    def test_word_budget_scales_with_speed_multiplier(self):
        server = load_server_module()
        os.environ.pop("VIDEO_FACTORY_TTS_SPEED_MULTIPLIER", None)

        self.assertAlmostEqual(2.2, server.effective_narration_wps(), places=3)
        self.assertEqual(int(30 * 2.2), server._max_words_for_section(30.0))


class VisualFamilyDiversityTest(unittest.TestCase):
    @staticmethod
    def _diagram_section(idx, hint="diagram"):
        return {
            "id": f"s{idx}",
            "visual_hint": hint,
            "section_title": f"Part {idx}",
            "diagram_nodes": [
                {"id": "a", "label": "API"},
                {"id": "b", "label": "Service"},
                {"id": "c", "label": "Store"},
            ],
            "diagram_edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}],
        }

    def test_diagram_family_capped_and_never_adjacent(self):
        server = load_server_module()
        hints = ["diagram", "diagram", "architecture", "workflow", "comparison", "architecture", "workflow"]
        sections = [self._diagram_section(i, hint) for i, hint in enumerate(hints)]
        sections[4] = {
            "id": "s4",
            "visual_hint": "comparison",
            "section_title": "Part 4",
            "comparison_items": [
                {"label": "Before", "value": "Manual", "detail": "x"},
                {"label": "After", "value": "Auto", "detail": "y"},
            ],
        }

        result = server._enforce_visual_family_diversity(sections)

        families = [server._visual_family(s["visual_hint"]) for s in result]
        diagram_count = families.count("diagram")
        self.assertLessEqual(diagram_count, 3)
        for prev, cur in zip(families, families[1:]):
            self.assertFalse(prev == cur == "diagram", f"adjacent diagram-family sections: {families}")

    def test_converted_sections_drop_diagram_payload(self):
        server = load_server_module()
        sections = [self._diagram_section(i) for i in range(5)]

        result = server._enforce_visual_family_diversity(sections)

        for section in result:
            if server._visual_family(section["visual_hint"]) != "diagram":
                self.assertNotIn("diagram_nodes", section)
                self.assertNotIn("diagram_edges", section)

    def test_conversion_prefers_existing_payload(self):
        server = load_server_module()
        section = self._diagram_section(1)
        section["config_snippet"] = "replicas: 3\nstrategy: rolling"

        server._convert_diagram_section(section)

        self.assertEqual("config", section["visual_hint"])
        self.assertNotIn("diagram_nodes", section)

    def test_non_diagram_sections_cannot_smuggle_diagram_nodes(self):
        server = load_server_module()
        sections = [
            {
                "id": "s1",
                "visual_hint": "concept",
                "section_title": "Hook",
                "diagram_nodes": [{"id": "a", "label": "App"}, {"id": "b", "label": "DB"}],
                "diagram_edges": [{"from": "a", "to": "b"}],
            },
            self._diagram_section(2),
            {"id": "s3", "visual_hint": "terminal", "section_title": "Run", "command_list": ["kubectl get pods"]},
        ]

        result = server._apply_professional_visual_balance(sections, "microservices architecture")

        concept = next(s for s in result if s["id"] == "s1")
        self.assertNotIn("diagram_nodes", concept)
        self.assertNotIn("diagram_edges", concept)

    def test_short_videos_left_untouched(self):
        server = load_server_module()
        sections = [self._diagram_section(i) for i in range(3)]

        result = server._enforce_visual_family_diversity(sections)

        self.assertEqual(3, sum(1 for s in result if s["visual_hint"] == "diagram"))


class ArchitectLayerTest(unittest.TestCase):
    def test_architect_prompt_mandates_visual_planning(self):
        server = load_server_module()
        prompt = server.build_architect_prompt("Kubernetes networking deep dive", 5)

        self.assertIn("storyboard", prompt.lower())
        self.assertIn("diagram_archetype", prompt)
        self.assertIn("no two consecutive sections", prompt.lower())

    def test_blueprint_sanitization_enforces_diversity(self):
        server = load_server_module()
        data = {
            "title": "T",
            "subtitle": "S",
            "narrative_arc": "arc",
            "sections": [
                {"section_title": f"Part {i}", "visual_hint": "diagram", "objective": "explain", "diagram_archetype": "pipeline"}
                for i in range(6)
            ],
        }

        blueprint = server._sanitize_blueprint(data, 3)

        self.assertIsNotNone(blueprint)
        families = [server._visual_family(s["visual_hint"]) for s in blueprint["sections"]]
        self.assertLessEqual(families.count("diagram"), max(1, int(len(families) * 0.4 + 0.5)))
        for prev, cur in zip(families, families[1:]):
            self.assertFalse(prev == cur == "diagram")

    def test_blueprint_rejects_invalid_payloads(self):
        server = load_server_module()
        self.assertIsNone(server._sanitize_blueprint("not a dict", 3))
        self.assertIsNone(server._sanitize_blueprint({"sections": []}, 3))
        self.assertIsNone(server._sanitize_blueprint({"sections": [{"section_title": "only one"}]}, 3))

    def test_build_prompt_embeds_storyboard(self):
        server = load_server_module()
        blueprint = {
            "title": "T",
            "subtitle": "S",
            "narrative_arc": "From pain to payoff",
            "sections": [
                {"section_title": "Hook", "visual_hint": "concept", "objective": "frame the problem"},
                {"section_title": "Flow", "visual_hint": "diagram", "objective": "show the system", "diagram_archetype": "request-flow"},
                {"section_title": "Hands On", "visual_hint": "terminal", "objective": "run it"},
            ],
        }

        prompt = server.build_prompt("Topic", 3, blueprint=blueprint)

        self.assertIn("STORYBOARD (MANDATORY)", prompt)
        self.assertIn("request-flow", prompt)
        self.assertIn("exactly 3 sections", prompt)

    def test_build_prompt_without_blueprint_keeps_range(self):
        server = load_server_module()
        prompt = server.build_prompt("Topic", 3)

        self.assertNotIn("STORYBOARD (MANDATORY)", prompt)
        self.assertIn("sections", prompt)

    def test_storyboard_lines_carry_word_targets(self):
        server = load_server_module()
        blueprint = {
            "title": "T",
            "subtitle": "S",
            "sections": [
                {"section_title": "Hook", "visual_hint": "concept", "objective": "frame"},
                {"section_title": "Flow", "visual_hint": "diagram", "objective": "show"},
                {"section_title": "Run", "visual_hint": "terminal", "objective": "do"},
            ],
        }

        prompt = server.build_prompt("Topic", 3, blueprint=blueprint)

        self.assertEqual(3, prompt.count("— write "), "every storyboard line should carry the word target")
        self.assertIn("duration_seconds' to approximately", prompt)

    def test_lowballed_llm_duration_does_not_truncate_narration(self):
        server = load_server_module()
        os.environ.pop("VIDEO_FACTORY_TTS_SPEED_MULTIPLIER", None)
        text = " ".join(["word"] * 60)
        sections = [{"id": "s1", "text": text, "duration_seconds": 12, "visual_hint": "concept"} for _ in range(4)]

        fitted = server._fit_sections_to_duration_budget([dict(s) for s in sections], 3)

        budget = server._target_narration_seconds(3) / 4
        for section in fitted:
            self.assertEqual(60, len(section["text"].split()), "claimed 12s must not trim a 60-word narration")
            self.assertGreater(section["duration_seconds"], 12, "duration should grow to match real narration length")
            self.assertLessEqual(section["duration_seconds"], budget)

    def test_script_prompt_mandates_node_kinds(self):
        server = load_server_module()
        prompt = server.build_prompt("Topic", 3)

        self.assertIn("NODE KINDS (MANDATORY", prompt)
        self.assertIn("diagram-family", prompt)


class DiagramNodeKindTest(unittest.TestCase):
    def test_sanitize_keeps_valid_kind(self):
        server = load_server_module()
        nodes = server._sanitize_diagram_nodes(
            [
                {"id": "db", "label": "Postgres", "kind": "database"},
                {"id": "x", "label": "Thing", "kind": "not-a-kind"},
            ]
        )

        self.assertEqual("database", nodes[0].get("kind"))
        self.assertNotIn("kind", nodes[1])

    def test_kind_maps_to_drawio_shape(self):
        server = load_server_module()
        spec = server.build_drawio_spec_for_section(
            {
                "section_title": "Infra",
                "diagram_nodes": [
                    {"id": "u", "label": "Client", "kind": "user"},
                    {"id": "g", "label": "Gateway", "kind": "gateway"},
                    {"id": "q", "label": "Queue", "kind": "queue"},
                    {"id": "db", "label": "Postgres", "kind": "database"},
                    {"id": "ext", "label": "Stripe", "kind": "saas"},
                ],
                "diagram_edges": [{"from": "u", "to": "g"}],
            }
        )

        shapes = {node["id"]: node["shape"] for node in spec["nodes"]}
        self.assertEqual("ellipse", shapes["u"])
        self.assertEqual("diamond", shapes["g"])
        self.assertEqual("hexagon", shapes["q"])
        self.assertEqual("cylinder", shapes["db"])
        self.assertEqual("cloud", shapes["ext"])

    def test_kind_overrides_tone_shape(self):
        server = load_server_module()
        spec = server.build_drawio_spec_for_section(
            {
                "section_title": "Infra",
                "diagram_nodes": [
                    {"id": "db", "label": "Postgres", "kind": "database", "tone": "control"},
                    {"id": "svc", "label": "API", "tone": "control"},
                ],
                "diagram_edges": [],
            }
        )

        shapes = {node["id"]: node["shape"] for node in spec["nodes"]}
        self.assertEqual("cylinder", shapes["db"])
        self.assertEqual("rounded", shapes["svc"])


class RateLimitTest(unittest.TestCase):
    def _request(self, client_ip, path="/videojob/status/job_123"):
        return SimpleNamespace(
            scope={"path": path},
            client=SimpleNamespace(host=client_ip),
        )

    def test_trusted_videojob_callers_are_not_rate_limited_at_poll_rate(self):
        server = load_server_module()

        async def exercise(client_ip):
            marker = object()
            middleware = server.RateLimitMiddleware()

            async def call_next(_request):
                return marker

            responses = []
            for _ in range(12):
                responses.append(await middleware.dispatch(self._request(client_ip), call_next))
            responses.append(await middleware.dispatch(self._request(client_ip, "/videojob/download/job_123"), call_next))
            return responses, marker

        for client_ip in ("127.0.0.1", "::1", "10.0.2.2", "10.0.2.100"):
            with self.subTest(client_ip=client_ip):
                with server_dependency_stubs():
                    responses, marker = asyncio.run(exercise(client_ip))
                self.assertTrue(all(response is marker for response in responses))
                self.assertNotIn(client_ip, server._rate_limit_store)

    def test_rate_limiter_still_blocks_untrusted_callers_and_evicts_empty_entries(self):
        server = load_server_module()
        server._rate_limit_store["198.51.100.10"] = [0.0]
        marker = object()
        middleware = server.RateLimitMiddleware()

        async def call_next(_request):
            return marker

        captured_json_calls = []
        with server_dependency_stubs():
            import fastapi.responses as fr
            orig_json = fr.JSONResponse

            class CapturingJSONResponse(orig_json):
                def __init__(self, *args, **kwargs):
                    captured_json_calls.append((args, kwargs))
                    super().__init__(*args, **kwargs)

            fr.JSONResponse = CapturingJSONResponse
            responses = [
                asyncio.run(middleware.dispatch(self._request("203.0.113.10"), call_next))
                for _ in range(server._RATE_LIMIT_MAX_REQUESTS + 1)
            ]

        self.assertTrue(all(response is marker for response in responses[:server._RATE_LIMIT_MAX_REQUESTS]))
        self.assertIsNot(responses[-1], marker)
        self.assertNotIn("198.51.100.10", server._rate_limit_store)
        self.assertEqual(1, len(captured_json_calls))
        self.assertEqual({"Retry-After": str(server._RATE_LIMIT_WINDOW)}, captured_json_calls[0][1]["headers"])

    def test_thumbnail_and_subtitles_require_completed_unexpired_job(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            root = Path(tmp)
            server.DATA_DIR = root
            job_id = "job_abcdef12"
            job_dir = root / job_id
            job_dir.mkdir()
            (job_dir / "thumbnail.png").write_bytes(b"png")
            (job_dir / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")

            (job_dir / "status.json").write_text('{"status": "running"}', encoding="utf-8")
            for fn in (server.download_thumbnail, server.download_subtitles):
                with self.assertRaises(server.HTTPException) as exc:
                    asyncio.run(fn(job_id))
                self.assertEqual(409, exc.exception.status_code)

            (job_dir / "status.json").write_text('{"status": "completed", "artifacts_expired": true}', encoding="utf-8")
            for fn in (server.download_thumbnail, server.download_subtitles):
                with self.assertRaises(server.HTTPException) as exc:
                    asyncio.run(fn(job_id))
                self.assertEqual(410, exc.exception.status_code)


class TtsPacingTest(unittest.TestCase):
    def test_in_take_direction_respects_literals_and_requested_multiplier(self):
        server = load_server_module()
        def pace(text, hint="concept", factor=1.0):
            return server.tts_speed_for_section({"text": text, "visual_hint": hint}, factor)

        neutral = pace("The client reads the cache.")
        self.assertEqual(.96, neutral)
        self.assertLess(pace("Why? A fresh copy is local."), neutral)
        self.assertGreater(pace("Hit refresh. The copy is local."), neutral)
        self.assertLess(pace("One download.", "summary"), neutral)
        self.assertEqual(neutral, pace("Fetch /logo?v=1 next."))
        self.assertEqual(.98, pace("Run sudo now?", "terminal"))
        self.assertEqual(round(.96 * .97 * .9, 4), pace("How?", factor=.9))
        self.assertGreaterEqual(pace("Why?", factor=.75), .7)
        self.assertLessEqual(pace("Click now!", "diagram", 1.35), 1.4)

    def test_dense_explanations_are_not_rushed(self):
        server = load_server_module()
        for hint in ("diagram", "table", "comparison"):
            section = {"text": "The camera follows each step. " * 8, "visual_hint": hint}
            speed = server.tts_speed_for_section(section, 1.0)
            self.assertLess(speed, 1.0)
            self.assertAlmostEqual(server.tts_speed_for_section(section, 1.1), 1.1 * speed)

    def test_speed_varies_by_content_type_within_safe_band(self):
        server = load_server_module()
        os.environ.pop("VIDEO_FACTORY_TTS_SPEED_MULTIPLIER", None)
        default_speed = server.tts_speed_for_section({"visual_hint": "diagram"})
        self.assertLess(server.tts_speed_for_section({"visual_hint": "concept"}), default_speed)
        self.assertGreater(server.tts_speed_for_section({"visual_hint": "table"}), default_speed)
        self.assertLess(server.tts_speed_for_section({"visual_hint": "terminal"}), default_speed)
        self.assertAlmostEqual(server.tts_speed_multiplier(), default_speed, places=3)
        for hint in ("concept", "table", "terminal", "diagram", ""):
            speed = server.tts_speed_for_section({"visual_hint": hint})
            self.assertGreaterEqual(speed, 0.8)
            self.assertLessEqual(speed, 1.35)

    def test_edge_rate_string_matches_speed(self):
        server = load_server_module()
        self.assertEqual("+0%", server._edge_rate_from_speed(1.0))
        self.assertEqual("-4%", server._edge_rate_from_speed(0.96))
        self.assertEqual("+5%", server._edge_rate_from_speed(1.05))


class SeoMetadataTest(unittest.TestCase):
    def _script(self):
        return {
            "title": "Scaling n8n Workflows",
            "subtitle": "Automation at scale",
            "sections": [
                {"section_title": "Intro", "text": "Frame the problem.", "duration_seconds": 20},
                {"section_title": "Architecture", "text": "Show the system.", "duration_seconds": 40},
                {"section_title": "Example", "text": "Walk through the example.", "duration_seconds": 20},
            ],
        }

    def test_template_baseline_is_used_when_llm_disabled(self):
        server = load_server_module()
        meta = server.build_seo_metadata(self._script(), "n8n", 2, api_key="", use_llm=False)
        self.assertEqual("template", meta["seo_source"])
        self.assertTrue(meta["youtube_title"])
        self.assertTrue(meta["chapters"])

    def test_llm_overrides_disabled_without_api_key(self):
        server = load_server_module()
        # use_llm True but no key → no network call, returns {} → baseline preserved
        self.assertEqual({}, server._llm_seo_overrides(self._script(), "n8n", 2, ""))

    def test_merge_overlays_llm_fields_and_preserves_chapters(self):
        server = load_server_module()
        baseline = server._build_seo_metadata(self._script(), "n8n", 2)
        llm = {
            "youtube_title": "Scale n8n Like a Pro: Battle-Tested Patterns",
            "youtube_description": "Everything you need to scale n8n in production.",
            "youtube_tags": ["n8n scaling", "workflow automation"],
            "thumbnail_text": "Scale n8n",
        }
        merged = server._merge_seo_metadata(baseline, llm)
        self.assertEqual("llm", merged["seo_source"])
        self.assertTrue(merged["youtube_title"].startswith("Scale n8n Like a Pro"))
        self.assertEqual("Scale n8n", merged["thumbnail_text"])
        self.assertIn("n8n scaling", merged["youtube_tags"])
        # the LLM hook leads, but timing-based chapters are retained from baseline
        self.assertIn("Everything you need", merged["youtube_description"])
        self.assertIn("Chapters", merged["youtube_description"])

    def test_merge_with_empty_llm_returns_baseline(self):
        server = load_server_module()
        baseline = server._build_seo_metadata(self._script(), "n8n", 2)
        self.assertEqual(baseline, server._merge_seo_metadata(baseline, {}))


class CreativeBriefTest(unittest.TestCase):
    def test_normalize_key_points_from_string_and_list(self):
        server = load_server_module()
        self.assertEqual(
            ["alpha", "beta", "gamma"],
            server.normalize_key_points("alpha; beta\n- gamma"),
        )
        self.assertEqual(["x", "y"], server.normalize_key_points(["x", " y ", "", "x"]))
        self.assertEqual([], server.normalize_key_points(None))
        self.assertLessEqual(len(server.normalize_key_points(",".join(f"p{i}" for i in range(20)))), 8)

    def test_build_prompt_includes_brief_when_provided(self):
        server = load_server_module()
        prompt = server.build_prompt(
            "AI in infra",
            2,
            audience="platform engineers",
            key_points=["toil reduction", "alert triage"],
            tone="pragmatic, no vendor pitch",
        )
        self.assertIn("TARGET AUDIENCE: platform engineers", prompt)
        self.assertIn("toil reduction", prompt)
        self.assertIn("alert triage", prompt)
        self.assertIn("TONE/BRAND: pragmatic, no vendor pitch", prompt)
        # still contains the structural scaffold (brief augments, doesn't replace)
        self.assertIn("Return ONLY valid JSON", prompt)
        self.assertIn("visual_hint", prompt)

    def test_build_prompt_omits_brief_when_absent(self):
        server = load_server_module()
        prompt = server.build_prompt("AI in infra", 2)
        for marker in ("TARGET AUDIENCE", "MUST-COVER POINTS", "TONE/BRAND"):
            self.assertNotIn(marker, prompt)
        # base prompt is unchanged in spirit — still the full scaffold
        self.assertIn("Return ONLY valid JSON", prompt)

    def test_build_prompt_brief_is_backward_compatible_signature(self):
        # Existing 2-arg callers keep working.
        server = load_server_module()
        self.assertIsInstance(server.build_prompt("topic", 1), str)


class BackgroundMusicOptionalTest(unittest.TestCase):
    def test_video_request_has_background_music_field_defaulting_false(self):
        server = load_server_module()
        annotations = server.VideoRequest.__annotations__
        self.assertIn("background_music", annotations)

    def test_should_mix_background_music_false_when_absent(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            job_dir = Path(temp_dir)
            (job_dir / "request.json").write_text('{"topic": "test"}')
            self.assertFalse(server.should_mix_background_music(job_dir))

    def test_should_mix_background_music_false_when_explicitly_false(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            job_dir = Path(temp_dir)
            (job_dir / "request.json").write_text('{"topic": "test", "background_music": false}')
            self.assertFalse(server.should_mix_background_music(job_dir))

    def test_should_mix_background_music_true_when_requested(self):
        server = load_server_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            job_dir = Path(temp_dir)
            (job_dir / "request.json").write_text('{"topic": "test", "background_music": true}')
            self.assertTrue(server.should_mix_background_music(job_dir))


class HighValueOverridesTest(unittest.TestCase):
    def test_normalized_metadata_legacy_hash_parity_and_validation(self):
        from test_review_hardening import make_request
        server = load_server_module()

        base = server.normalized_request_metadata(make_request(topic="Legacy Parity", duration_minutes=1), "Legacy Parity", 1)
        with_defaults = server.normalized_request_metadata(
            make_request(
                topic="Legacy Parity",
                duration_minutes=1,
                presenter="",
                description_footer="",
                theme_palette="auto",
                frame_color="default",
                script_model="default",
                reasoning_effort="default",
                research_enabled=None,
                research_recency_days=0,
                visual_focus="auto",
            ),
            "Legacy Parity",
            1,
        )
        self.assertEqual(base, with_defaults)
        self.assertEqual(server.digest(base), server.digest(with_defaults))

        rich = server.normalized_request_metadata(
            make_request(
                topic="Legacy Parity",
                duration_minutes=1,
                presenter="  Cloud   Lab ",
                description_footer="Line 1\r\n\r\n\r\nLine 2\n",
                theme_palette="Emerald-Ops",
                frame_color="Purple",
                script_model="google/gemini-3.8-flash",
                reasoning_effort="Low",
                research_enabled=False,
                research_recency_days=30,
                visual_focus="Diagrams",
            ),
            "Legacy Parity",
            1,
        )
        self.assertEqual("Cloud Lab", rich["presenter"])
        self.assertEqual("Line 1\n\nLine 2", rich["description_footer"])
        self.assertEqual("emerald-ops", rich["theme_palette"])
        self.assertEqual("purple", rich["frame_color"])
        self.assertEqual("google/gemini-3.8-flash", rich["script_model"])
        self.assertEqual("low", rich["reasoning_effort"])
        self.assertIs(False, rich["research_enabled"])
        self.assertEqual(30, rich["research_recency_days"])
        self.assertEqual("diagrams", rich["visual_focus"])

        for bad in (
            {"presenter": "x" * 81},
            {"description_footer": "y" * 601},
            {"theme_palette": "invalid-palette"},
            {"frame_color": "gold-leaf"},
            {"script_model": "not-a-provider-slug"},
            {"script_model": "../evil/model"},
            {"script_model": "google/bad model"},
            {"reasoning_effort": "turbo"},
            {"research_enabled": "true"},
            {"research_enabled": 1},
            {"research_recency_days": True},
            {"research_recency_days": 366},
            {"visual_focus": "invalid-focus"},
        ):
            with self.subTest(bad=bad), self.assertRaises(server.HTTPException) as ctx:
                server.validate_request(make_request(topic="Test topic", duration_minutes=1, **bad))
            self.assertEqual(422, ctx.exception.status_code)

    def test_script_model_footer_visual_focus_presenter_and_research_override(self):
        from unittest.mock import MagicMock, patch
        server = load_server_module()

        for slug in ("google/gemini-3.8-flash", "google/gemini-4-hydrogen", "google/gemini-4-hydrogen:batch"):
            with patch.object(server, "make_openrouter_client", return_value="mock-client"):
                candidates = server.get_script_candidates("test-key", model_override=slug)
            self.assertEqual(slug, candidates[0][1])

        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = "ok-resp"
        res = server._create_openrouter_completion(
            mock_client,
            model="google/gemini-3.8-flash",
            messages=[{"role": "user", "content": "hi"}],
            reasoning_effort="low",
        )
        self.assertEqual("ok-resp", res)
        self.assertEqual(
            {"reasoning": {"effort": "low"}},
            mock_client.chat.completions.create.call_args.kwargs["extra_body"],
        )

        # Fallback retry without extra_body if provider returns 400 mentioning reasoning.
        flaky_client = MagicMock()
        err_400 = RuntimeError("Error code: 400 - reasoning parameter is not supported for this model")
        flaky_client.chat.completions.create.side_effect = [err_400, "fallback-ok"]
        self.assertEqual(
            "fallback-ok",
            server._create_openrouter_completion(
                flaky_client,
                model="deepseek/deepseek-chat",
                messages=[{"role": "user", "content": "hi"}],
                reasoning_effort="low",
            ),
        )
        self.assertEqual(2, flaky_client.chat.completions.create.call_count)
        self.assertNotIn("extra_body", flaky_client.chat.completions.create.call_args.kwargs)

        t_title, t_sub = server.select_thumbnail_copy(
            {"thumbnail_text": "ZERO TRUST MESH", "youtube_title": "Zero Trust Service Mesh Explained"},
            {"title": "Service Mesh Deep Dive", "subtitle": "5-minute explainer"},
            "Service mesh",
        )
        self.assertEqual("ZERO TRUST MESH", t_title)
        self.assertEqual("Service Mesh Deep Dive", t_sub)
        fb_title, fb_sub = server.select_thumbnail_copy(
            {"thumbnail_text": ""},
            {"title": "Fallback Title", "subtitle": "Fallback Subtitle"},
            "Topic",
        )
        self.assertEqual(("Fallback Title", "Fallback Subtitle"), (fb_title, fb_sub))

        desc = server._append_footer_to_description("Summary.\n\nChapters\n0:00 Intro", "Docs: https://example.com\nSub!")
        self.assertTrue(desc.endswith("Summary.\n\nChapters\n0:00 Intro\n\nDocs: https://example.com\nSub!"))

        arch = server.build_architect_prompt("Kubernetes", 2, visual_focus="diagrams")
        script_p = server.build_prompt("Kubernetes", 2, visual_focus="motion")
        self.assertIn("VISUAL FOCUS (diagrams)", arch)
        self.assertIn("VISUAL FOCUS (motion)", script_p)

        cmd = server.build_metadata_embed_command(
            Path("/tmp/in.mp4"), Path("/tmp/in.meta.mp4"), "Title", "Desc", "Topic", presenter="Cloud Lab"
        )
        self.assertIn("copyright=Cloud Lab", cmd)
        self.assertIn("comment=Generated by Cloud Lab - Topic", cmd)

        with patch.object(server, "RESEARCH_ENABLED", True), patch.object(server, "search_sources") as search:
            self.assertIsNone(server.gather_research("Topic", "", enabled_override=False))
            search.assert_not_called()

    def test_motion_and_three_pilot_preserve_concept_sections_and_word_budgets_align_with_fitter(self):
        from unittest.mock import MagicMock, patch
        from test_video_style_server import approved_rewrite_budget
        server = load_server_module()

        base_sections = [
            {
                "id": "s1",
                "visual_hint": "concept",
                "section_title": "Tool Loop",
                "text": "Consider a hypothetical agent loop.",
                "key_points": ["Ambiguous payload", "Retry loop", "Token burn"],
            },
            {
                "id": "s2",
                "visual_hint": "code",
                "section_title": "Trace Span",
                "text": "Traces expose divergence.",
                "code": "span.set_attribute('ok', True)",
            },
            {
                "id": "s3",
                "visual_hint": "workflow",
                "section_title": "Policy Graph",
                "text": "Policy routing stops cascades.",
                "diagram_nodes": [
                    {"id": "a", "label": "Agent Core", "kind": "model"},
                    {"id": "b", "label": "Policy Gate", "kind": "decision"},
                    {"id": "c", "label": "Service API", "kind": "api"},
                ],
                "diagram_edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}],
            },
            {
                "id": "s4",
                "visual_hint": "motion",
                "section_title": "Resilient Lifecycle",
                "text": "Layered runtime constraints stabilize production.",
                "key_points": ["Step counters", "Token budgets", "Escalation queues"],
                "config_snippet": "stray: true",
            },
        ]
        preserved = server._apply_professional_visual_balance(
            [dict(s) for s in base_sections],
            "AI Agents in Production",
            visual_focus="motion",
            three_pilot_enabled=True,
        )
        self.assertEqual("concept", preserved[0]["visual_hint"])
        self.assertNotIn("command_list", preserved[0])
        self.assertEqual("motion", preserved[3]["visual_hint"])
        self.assertNotIn("config_snippet", preserved[3])

        # Default technical balance uses digit-free snippets so numeric_membership does not fail on "15".
        balanced_default = server._apply_professional_visual_balance(
            [dict(base_sections[0]), dict(base_sections[1]), dict(base_sections[2]), {**base_sections[3], "visual_hint": "concept"}],
            "AI Agents in Production",
        )
        self.assertNotIn("15m", " ".join(balanced_default[0].get("command_list", [])))
        self.assertNotIn("15m", balanced_default[3].get("config_snippet", ""))

        # Prompt word bounds stay <= fit_narration() per-section ceiling.
        min_w, max_w = server._section_word_range(47)
        self.assertLessEqual(max_w, 47)
        self.assertGreaterEqual(min_w, 24)
        prompt = server.build_prompt("AI Agents", 1.5, three_pilot_enabled=True)
        self.assertIn("3D ARCHITECTURE PILOT ENABLED", prompt)
        self.assertIn("'motion'", prompt)
        self.assertIn(f"{min_w}-{max_w} words of narration", prompt)

        # _bounded_narration_rewrite forwards reasoning_effort via _create_openrouter_completion.
        mock_client = MagicMock()
        configured = mock_client.with_options.return_value
        configured.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content='{"sections":[]}', refusal=None))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )
        budget = approved_rewrite_budget(self)
        with patch.object(server, "OPENROUTER_POLISH_MODEL", "google/gemini-3.8-flash"), \
             patch.object(server, "OPENROUTER_POLISH_REASONING_EFFORT", "minimal"):
            out = server._bounded_narration_rewrite(
                mock_client,
                "google/gemini-3.8-flash",
                "polish prompt",
                "polish",
                budget,
                reasoning_effort=server.OPENROUTER_POLISH_REASONING_EFFORT,
            )
        self.assertEqual({"sections": []}, out)
        self.assertEqual(
            {"reasoning": {"effort": "minimal"}},
            configured.chat.completions.create.call_args.kwargs["extra_body"],
        )

        # Optional guardrail disables unallowlisted custom slugs when configured.
        with patch.object(server, "OPENROUTER_ALLOW_CUSTOM_MODELS", False):
            self.assertEqual("google/gemini-3.8-flash", server.normalize_script_model("google/gemini-3.8-flash"))
            with self.assertRaises(server.HTTPException) as ctx:
                server.normalize_script_model("custom/unlisted-expensive-model")
            self.assertEqual(422, ctx.exception.status_code)


class FillerOpenerTest(unittest.TestCase):
    def test_only_whole_filler_words_are_removed(self):
        server = load_server_module()
        self.assertEqual("Some scanners check redirects.", server._sanitize_tts_text("Some scanners check redirects."))
        self.assertEqual("Nowadays most codes work.", server._sanitize_tts_text("Nowadays most codes work."))
        self.assertEqual("The code is safe.", server._sanitize_tts_text("So, the code is safe."))

class NaturalDisclosureTest(unittest.TestCase):
    def test_natural_lead_ins_disclose_and_bare_labels_are_dropped(self):
        from video_factory.sanitizers import _sanitize_key_points
        from video_factory.stages.critic import EXAMPLE_CUE
        for text in ("Imagine a sticker on the meter.", "Say you scan it.", "Picture this: a sticker.", "Let’s say it redirects."):
            self.assertRegex(text, EXAMPLE_CUE)
        self.assertNotRegex("The picture shows a meter.", EXAMPLE_CUE)
        self.assertEqual(["Parking meter code", "Hypothetical example"],
                         _sanitize_key_points(["Parking meter code", "This hypothetical", "Hypothetical example"]))


class TopicTitleTest(unittest.TestCase):
    def test_numbers_from_the_topic_stay_in_the_title(self):
        server = load_server_module()
        from video_factory.stages.critic import claim_evidence
        script, actions = {"title": "What Happens in the Two Seconds After You Tap to Pay?"}, []
        server._ground_video_title(script, "What actually happens in the two seconds after you tap your card to pay",
                                   claim_evidence([]), [], actions)
        self.assertEqual("What Happens in the Two Seconds After You Tap to Pay?", script["title"])
        self.assertEqual([], actions)


if __name__ == "__main__":
    unittest.main()
