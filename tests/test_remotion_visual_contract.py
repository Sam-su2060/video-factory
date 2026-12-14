from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
COMPOSITION_PATH = ROOT / "video-factory/remotion/src/compositions/AgentSkillsVideo.tsx"


class CanonicalSourceTest(unittest.TestCase):
    def test_legacy_source_copies_are_retired(self):
        for rel in ("build/server.py", "overrides/server.py", "build/remotion/src/Root.tsx", "overrides/remotion/src/Root.tsx"):
            self.assertFalse((ROOT / "video-factory" / rel).exists(), rel)

    def test_build_and_mounts_consume_canonical_package_and_source(self):
        dockerfile = (ROOT / "video-factory/build/Dockerfile").read_text()
        unit = (ROOT / "systemd/video-factory.service").read_text()
        self.assertIn("COPY app/ /app/", dockerfile)
        self.assertIn("COPY remotion/", dockerfile)
        self.assertIn("/app/video_factory:ro", unit)
        self.assertIn("/app/remotion/src:ro", unit)
        self.assertNotIn("/app/remotion:ro", unit)


class RemotionVisualContractTest(unittest.TestCase):
    def test_concept_panel_does_not_render_developer_note(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")

        self.assertNotIn("Modern explainer layout", source)
        self.assertNotIn("generic filler visuals", source)

    def test_section_transitions_do_not_crossfade_full_screens(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")

        self.assertNotIn("presentation={fade()}", source)
        self.assertNotIn("<SectionHandoff", source)
        self.assertNotIn("TransitionSeries.Transition", source)

    def test_no_transient_chapter_chip_flash(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")

        self.assertNotIn("ChapterOverlay", source, "transient chapter chip must not flash at section start")
        self.assertNotIn("of {totalSections}", source, "section counter (N of M) must not render in headers")
        self.assertIn("data-visual-hint", source, "illustrative disclosure pill remains present")
        self.assertEqual(3, source.count('section.content_kind === "illustrative" ? ('))
        self.assertNotIn(': section.visual_hint}', source, "internal visual_hint type labels must not render in video headers")

    def test_section_transitions_do_not_render_next_section_cards(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")

        self.assertNotIn("Next Section", source)
        self.assertNotIn("<SectionDivider", source)

    def test_sections_do_not_render_distracting_floating_background_shapes(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")

        self.assertNotIn("<FloatingShapes", source)

    def test_animated_background_uses_static_gradient_positions(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")
        animated_background = source.split("const AnimatedBackground", 1)[1].split("const TopicIcon", 1)[0]

        self.assertNotIn("useCurrentFrame", animated_background)
        self.assertNotIn("noise2D", animated_background)

    def test_code_card_glow_does_not_bleed_outside_card(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")
        code_block = source.split("const CodeBlock", 1)[1].split("const SectionVisual", 1)[0]

        self.assertNotIn("0 0 80px", code_block)
        self.assertIn("inset 0 1px 0", code_block)

    def test_section_padding_frames_match_server_budget(self):
        import re
        from test_video_style_server import load_server_module

        source = COMPOSITION_PATH.read_text(encoding="utf-8")
        server = load_server_module()

        lead_frames = int(re.search(r"SECTION_AUDIO_LEAD_IN_FRAMES = (\d+)", source).group(1))
        tail_frames = int(re.search(r"SECTION_VISUAL_TAIL_FRAMES = (\d+)", source).group(1))
        self.assertEqual(lead_frames, server.SECTION_AUDIO_LEAD_IN_FRAMES)
        self.assertEqual(tail_frames, server.SECTION_VISUAL_TAIL_FRAMES)
        self.assertEqual(lead_frames / server.FPS, server.SECTION_AUDIO_LEAD_IN_SECONDS)
        self.assertEqual(tail_frames / server.FPS, server.SECTION_VISUAL_TAIL_SECONDS)

    def test_intro_outro_seconds_match_server(self):
        import re

        source = COMPOSITION_PATH.read_text(encoding="utf-8")
        from video_factory import timing

        tsx_intro = float(re.search(r"const INTRO_SECONDS = (\d+(?:\.\d+)?)", source).group(1))
        tsx_outro = float(re.search(r"const OUTRO_SECONDS = (\d+(?:\.\d+)?)", source).group(1))
        srv_intro = timing.INTRO_SECONDS
        srv_outro = timing.OUTRO_SECONDS

        self.assertEqual(0.5, srv_intro)
        self.assertEqual(tsx_intro, srv_intro)
        self.assertEqual(tsx_outro, srv_outro)
        intro_seq = source.split("const IntroSequence", 1)[1].split("const EndScreenWithSubscribe", 1)[0]
        self.assertIn("duration <= 30", intro_seq)

    def test_drawio_diagram_panel_hugs_content_instead_of_fixed_slab(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")
        panel = source.split("const DrawioDiagramPanel", 1)[1].split("const DiagramBoard", 1)[0]

        self.assertNotIn("height: 820", panel)
        self.assertIn("maxHeight: 720", panel)
        self.assertIn('height: "auto"', panel)

    def test_b1_b2_stable_code_viewport_multi_layout_and_explicit_diagram_mode(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")
        self.assertIn("data-concept-layout", source)
        self.assertIn("step-timeline", source)
        self.assertIn("spotlight-grid", source)
        code_block = source.split("const CodeBlock", 1)[1].split("const SectionVisual", 1)[0]
        self.assertIn("minHeight: 590", code_block)
        self.assertIn("diagram_mode", source)

    def test_diagram_board_uses_sleek_geometry_without_sketch_warp(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")
        self.assertNotIn("warpPath", source)
        self.assertNotIn("noise2D", source)
        self.assertIn("Diagram board", source)
        self.assertIn("data-diagram-engine", source)
        self.assertIn("resolveDiagramNodeStyle", source)
        self.assertIn("data-diagram-labels-overlay", source)
        self.assertIn("36px 96px 84px", source)
        self.assertIn("data-source-citation", source)


if __name__ == "__main__":
    unittest.main()
