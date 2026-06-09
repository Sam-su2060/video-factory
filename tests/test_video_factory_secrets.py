from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
FETCH_SCRIPT = ROOT / "scripts" / "fetch_video_factory_env.sh"


class VideoFactorySecretsTest(unittest.TestCase):
    def test_bws_fetch_script_exports_openai_tts_key_when_present(self):
        script = FETCH_SCRIPT.read_text(encoding="utf-8")

        self.assertIn("OPENAI_API_KEY", script)
        self.assertIn("printf 'OPENAI_API_KEY=%s", script)

    def test_bws_fetch_script_sets_recommended_openai_tts_defaults(self):
        script = FETCH_SCRIPT.read_text(encoding="utf-8")

        self.assertIn("VIDEO_FACTORY_OPENAI_TTS_MODEL=tts-1-hd", script)
        self.assertIn("VIDEO_FACTORY_OPENAI_TTS_VOICE=onyx", script)


if __name__ == "__main__":
    unittest.main()
