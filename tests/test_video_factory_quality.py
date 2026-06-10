"""Tests for the professional-quality pipeline upgrades:
draft mode, color grading, per-section TTS pacing, and LLM-powered SEO.

These reuse the dependency-stub loader from test_video_style_server so the
FastAPI/OpenAI-dependent server module can be imported without those packages.
"""
from pathlib import Path
import asyncio
import sys
import tempfile
import unittest
from types import SimpleNamespace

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


class RateLimitTest(unittest.TestCase):
    def _request(self, client_ip, path="/videojob/status/job_123"):
        return SimpleNamespace(
            url=SimpleNamespace(path=path),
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

        for client_ip in ("127.0.0.1", "::1", "10.0.2.2"):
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

        with server_dependency_stubs():
            responses = [
                asyncio.run(middleware.dispatch(self._request("203.0.113.10"), call_next))
                for _ in range(server._RATE_LIMIT_MAX_REQUESTS + 1)
            ]

        self.assertTrue(all(response is marker for response in responses[:server._RATE_LIMIT_MAX_REQUESTS]))
        self.assertIsNot(responses[-1], marker)
        self.assertNotIn("198.51.100.10", server._rate_limit_store)


class TtsPacingTest(unittest.TestCase):
    def test_speed_varies_by_content_type_within_safe_band(self):
        server = load_server_module()
        self.assertLess(server.tts_speed_for_section({"visual_hint": "concept"}), 1.0)
        self.assertGreater(server.tts_speed_for_section({"visual_hint": "table"}), 1.0)
        self.assertLess(server.tts_speed_for_section({"visual_hint": "terminal"}), 1.0)
        self.assertEqual(1.0, server.tts_speed_for_section({"visual_hint": "diagram"}))
        for hint in ("concept", "table", "terminal", "diagram", ""):
            speed = server.tts_speed_for_section({"visual_hint": hint})
            self.assertGreaterEqual(speed, 0.85)
            self.assertLessEqual(speed, 1.15)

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
                {"section_title": "Intro", "duration_seconds": 20},
                {"section_title": "Architecture", "duration_seconds": 40},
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


if __name__ == "__main__":
    unittest.main()
