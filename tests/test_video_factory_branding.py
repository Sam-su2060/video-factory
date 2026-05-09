from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class VideoFactoryBrandingTest(unittest.TestCase):
    def test_presenter_uses_neutral_branding(self):
        for rel_path in (
            "video-factory/build/server.py",
            "video-factory/overrides/server.py",
        ):
            with self.subTest(path=rel_path):
                text = (ROOT / rel_path).read_text(encoding="utf-8")
                self.assertIn('"presenter": "Video Factory"', text)
                self.assertNotIn("ZeroClaw Video Factory", text)


if __name__ == "__main__":
    unittest.main()
