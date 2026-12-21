"""The opening picture is a short attention grab that leaves the first narration clear."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "video-factory/remotion/src/scenes/OpeningPicture.tsx"


def _constants() -> dict[str, int]:
    text = SOURCE.read_text(encoding="utf-8")
    return {name: int(value) for name, value in re.findall(r"^const (LONGEST|SHORTEST|FADE) = (\d+);", text, re.M)}


def opening_frames(first_cue_frame: int | None, c: dict[str, int]) -> int:
    # Mirrors openingFrames() in OpeningPicture.tsx.
    cue = c["LONGEST"] + 6 if first_cue_frame is None else first_cue_frame
    return max(c["SHORTEST"], min(c["LONGEST"], cue - 6))


class OpeningPictureTimingTest(unittest.TestCase):
    def test_formula_in_source_is_the_one_mirrored_here(self):
        self.assertIn("Math.max(SHORTEST, Math.min(LONGEST, (firstCueFrame ?? LONGEST + 6) - 6))", SOURCE.read_text())

    def test_picture_lasts_about_a_second_at_most(self):
        c = _constants()
        self.assertEqual({"LONGEST", "SHORTEST", "FADE"}, set(c))
        self.assertLessEqual(c["LONGEST"], 36)  # 1.2 s at 30 fps
        self.assertLess(c["FADE"], c["SHORTEST"])
        for cue in (None, 0, 20, 40, 90, 300):
            self.assertLessEqual(opening_frames(cue, c), 36)

    def test_picture_ends_before_the_first_cue_when_there_is_room(self):
        c = _constants()
        for cue in range(c["SHORTEST"] + 6, 120):
            self.assertLess(opening_frames(cue, c), cue)


if __name__ == "__main__":
    unittest.main()
