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

    def test_bws_fetch_script_writes_telegram_secrets_separately_from_container_env(self):
        script = FETCH_SCRIPT.read_text(encoding="utf-8")

        self.assertIn('TG_ENV_FILE="${RUN_DIR}/telegram.env"', script)
        self.assertIn("TELEGRAM_BOT_TOKEN", script)
        self.assertIn("TELEGRAM_CHAT_ID", script)
        self.assertIn("ZEROCLAW_TELEGRAM_CHAT_ID", script)
        self.assertIn('chmod 640 "${TG_ENV_FILE}"', script)
        self.assertIn('chown root:openclawsvc "${TG_ENV_FILE}"', script)
        # Ensure TELEGRAM_BOT_TOKEN is never written into TMP_ENV (video-factory container env).
        for line in script.splitlines():
            if "TMP_ENV" in line and "TMP_TG_ENV" not in line:
                self.assertNotIn("TELEGRAM_BOT_TOKEN", line)


if __name__ == "__main__":
    unittest.main()
