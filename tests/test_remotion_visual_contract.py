from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
COMPOSITION_PATH = ROOT / "video-factory" / "overrides" / "remotion" / "src" / "compositions" / "AgentSkillsVideo.tsx"


class BuildOverrideParityTest(unittest.TestCase):
    """The container build and the runtime overrides must not drift: a rebuild
    or missing mount would otherwise silently change live behavior."""

    MIRRORED_FILES = (
        "server.py",
        "remotion/src/Root.tsx",
        "remotion/src/compositions/AgentSkillsVideo.tsx",
    )

    def test_build_and_override_copies_are_identical(self):
        base = ROOT / "video-factory"
        for rel in self.MIRRORED_FILES:
            build_copy = (base / "build" / rel).read_text(encoding="utf-8")
            override_copy = (base / "overrides" / rel).read_text(encoding="utf-8")
            self.assertEqual(build_copy, override_copy, f"build/ and overrides/ copies of {rel} differ")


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
        self.assertIn("{section.visual_hint}", source, "the visual-hint label should remain in the persistent header")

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

        source = COMPOSITION_PATH.read_text(encoding="utf-8")
        server_source = (ROOT / "video-factory" / "overrides" / "server.py").read_text(encoding="utf-8")

        lead_frames = int(re.search(r"SECTION_AUDIO_LEAD_IN_FRAMES = (\d+)", source).group(1))
        tail_frames = int(re.search(r"SECTION_VISUAL_TAIL_FRAMES = (\d+)", source).group(1))
        lead_seconds = float(re.search(r"SECTION_AUDIO_LEAD_IN_SECONDS = ([\d.]+)", server_source).group(1))
        tail_seconds = float(re.search(r"SECTION_VISUAL_TAIL_SECONDS = ([\d.]+)", server_source).group(1))

        self.assertLessEqual(abs(lead_frames - lead_seconds * 30), 1.0)
        self.assertLessEqual(abs(tail_frames - tail_seconds * 30), 1.0)

    def test_intro_outro_seconds_match_server(self):
        import re

        source = COMPOSITION_PATH.read_text(encoding="utf-8")
        server_source = (ROOT / "video-factory" / "overrides" / "server.py").read_text(encoding="utf-8")

        tsx_intro = int(re.search(r"const INTRO_SECONDS = (\d+)", source).group(1))
        tsx_outro = int(re.search(r"const OUTRO_SECONDS = (\d+)", source).group(1))
        srv_intro = float(re.search(r"^INTRO_SECONDS = ([\d.]+)", server_source, re.MULTILINE).group(1))
        srv_outro = float(re.search(r"^OUTRO_SECONDS = ([\d.]+)", server_source, re.MULTILINE).group(1))

        self.assertEqual(tsx_intro, srv_intro)
        self.assertEqual(tsx_outro, srv_outro)

    def test_drawio_diagram_panel_hugs_content_instead_of_fixed_slab(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")
        panel = source.split("const DrawioDiagramPanel", 1)[1].split("const DiagramBoard", 1)[0]

        self.assertNotIn("height: 820", panel)
        self.assertIn("maxHeight: 820", panel)
        self.assertIn('height: "auto"', panel)


if __name__ == "__main__":
    unittest.main()
