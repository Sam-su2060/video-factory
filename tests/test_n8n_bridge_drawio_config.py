import importlib.util
import os
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_DRAWIO_BIN = "/home/user3/n8n_srv/scripts/drawio_diagram.py"


def load_bridge_module_without_drawio_env():
    old_value = os.environ.pop("DRAWIO_DIAGRAM_BIN", None)
    try:
        spec = importlib.util.spec_from_file_location("n8n_bridge_under_test", ROOT / "scripts" / "n8n_bridge.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        if old_value is not None:
            os.environ["DRAWIO_DIAGRAM_BIN"] = old_value


class N8nBridgeDrawioConfigTest(unittest.TestCase):
    def test_bridge_defaults_to_repo_drawio_renderer(self):
        module = load_bridge_module_without_drawio_env()
        self.assertEqual(EXPECTED_DRAWIO_BIN, module.DRAWIO_DIAGRAM_BIN)
        self.assertTrue(Path(module.DRAWIO_DIAGRAM_BIN).is_file())

    def test_systemd_unit_uses_release_versioned_drawio_renderer(self):
        unit = (ROOT / "systemd" / "n8n-bridge.service").read_text(encoding="utf-8")
        self.assertIn("Environment=DRAWIO_DIAGRAM_BIN=/var/lib/video-factory/current/helpers/drawio_diagram.py", unit)


class N8nBridgePollingTest(unittest.TestCase):
    def test_run_and_wait_poll_defaults_and_override(self):
        module = load_bridge_module_without_drawio_env()
        for builder, body in ((module._build_videojob_run, {"topic": "Fixture"}),
                              (module._build_videojob_wait, {"job_id": "job_abc12345"})):
            for override, expected in (({}, "15"), ({"poll_interval": 30}, "30")):
                with self.subTest(builder=builder.__name__, override=override):
                    cmd = builder({**body, **override})
                    self.assertEqual(expected, cmd[cmd.index("--poll-interval") + 1])


class N8nBridgeYoutubeUploadTest(unittest.TestCase):
    def test_youtube_upload_command_uses_n8n_oauth_bearer_token(self):
        module = load_bridge_module_without_drawio_env()

        cmd, extra_env = module._build_youtube_upload(
            {"file": "/tmp/render.mp4", "title": "Render", "dry_run": True},
            access_token="n8n-oauth-token",
        )

        self.assertEqual("n8n-oauth-token", extra_env.get("YOUTUBE_ACCESS_TOKEN"))
        self.assertNotIn("--access-token", cmd)

    def test_youtube_upload_preserves_unauthorized_status_for_oauth_refresh(self):
        module = load_bridge_module_without_drawio_env()

        status = module._command_http_status(
            "/youtube/upload",
            1,
            {"ok": False, "status_code": 401, "error": "YouTube HTTP 401"},
        )

        self.assertEqual(module.HTTPStatus.UNAUTHORIZED, status)


    def test_factory_validation_errors_stay_422(self):
        module = load_bridge_module_without_drawio_env()
        status = module._command_http_status("/videojob/start", 3, {"ok": False, "status_code": 422})
        self.assertEqual(module.HTTPStatus.UNPROCESSABLE_ENTITY, status)

if __name__ == "__main__":
    unittest.main()
