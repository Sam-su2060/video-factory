from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
COMPOSITION_PATH = ROOT / "video-factory" / "overrides" / "remotion" / "src" / "compositions" / "AgentSkillsVideo.tsx"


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

    def test_section_transitions_do_not_render_next_section_cards(self):
        source = COMPOSITION_PATH.read_text(encoding="utf-8")

        self.assertNotIn("Next Section", source)
        self.assertNotIn("<SectionDivider", source)


if __name__ == "__main__":
    unittest.main()
