"""Tests for Task 3.3: API auth, systemd hardening, OAuth token via env."""

import importlib.machinery
import importlib.util
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module, server_dependency_stubs  # noqa: E402


class VideoFactoryAuthMiddlewareTest(unittest.TestCase):
    def test_health_endpoint_exempt_from_auth(self):
        server = load_server_module()
        server.N8N_BRIDGE_TOKEN = "test-secret-token"

        class FakeRequest:
            class url:
                path = "/health"
            class client:
                host = "127.0.0.1"
            headers = {}

        middleware = server.AuthMiddleware(app=None)
        self.assertTrue(middleware._is_exempt(FakeRequest()))

    def test_generate_endpoint_requires_auth(self):
        server = load_server_module()
        server.N8N_BRIDGE_TOKEN = "test-secret-token"

        class FakeRequest:
            class url:
                path = "/generate"
            class client:
                host = "127.0.0.1"
            headers = {}

        middleware = server.AuthMiddleware(app=None)
        self.assertFalse(middleware._is_exempt(FakeRequest()))

    def test_auth_passes_with_valid_token(self):
        server = load_server_module()
        server.N8N_BRIDGE_TOKEN = "test-secret-token"

        class FakeRequest:
            class url:
                path = "/generate"
            headers = {"X-N8N-Bridge-Token": "test-secret-token"}

        middleware = server.AuthMiddleware(app=None)
        self.assertTrue(middleware._check_auth(FakeRequest()))

    def test_auth_fails_without_token(self):
        server = load_server_module()
        server.N8N_BRIDGE_TOKEN = "test-secret-token"

        class FakeRequest:
            class url:
                path = "/generate"
            headers = {}

        middleware = server.AuthMiddleware(app=None)
        self.assertFalse(middleware._check_auth(FakeRequest()))

    def test_auth_fails_with_wrong_token(self):
        server = load_server_module()
        server.N8N_BRIDGE_TOKEN = "test-secret-token"

        class FakeRequest:
            class url:
                path = "/generate"
            headers = {"X-N8N-Bridge-Token": "wrong-token"}

        middleware = server.AuthMiddleware(app=None)
        self.assertFalse(middleware._check_auth(FakeRequest()))

    def test_auth_disabled_when_token_env_empty(self):
        server = load_server_module()
        server.N8N_BRIDGE_TOKEN = ""

        class FakeRequest:
            class url:
                path = "/generate"
            headers = {}

        middleware = server.AuthMiddleware(app=None)
        self.assertTrue(middleware._check_auth(FakeRequest()))


class VideoJobAuthHeaderTest(unittest.TestCase):
    def test_videojob_sends_bridge_token_header(self):
        spec = importlib.util.spec_from_file_location(
            "videojob_under_test", ROOT / "scripts" / "videojob.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        old_token = os.environ.get("N8N_BRIDGE_TOKEN")
        os.environ["N8N_BRIDGE_TOKEN"] = "test-token-123"
        try:
            headers = module._build_request_headers()
            self.assertEqual("test-token-123", headers.get("X-N8N-Bridge-Token"))
        finally:
            if old_token is None:
                os.environ.pop("N8N_BRIDGE_TOKEN", None)
            else:
                os.environ["N8N_BRIDGE_TOKEN"] = old_token

    def test_videojob_omits_header_when_no_token(self):
        spec = importlib.util.spec_from_file_location(
            "videojob_under_test2", ROOT / "scripts" / "videojob.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        old_token = os.environ.get("N8N_BRIDGE_TOKEN")
        os.environ.pop("N8N_BRIDGE_TOKEN", None)
        try:
            headers = module._build_request_headers()
            self.assertNotIn("X-N8N-Bridge-Token", headers)
        finally:
            if old_token is not None:
                os.environ["N8N_BRIDGE_TOKEN"] = old_token


class SystemdHardeningTest(unittest.TestCase):
    def test_n8n_bridge_service_has_no_new_privileges(self):
        unit = (ROOT / "systemd" / "n8n-bridge.service").read_text(encoding="utf-8")
        self.assertIn("NoNewPrivileges=yes", unit)

    def test_n8n_bridge_service_has_protect_system(self):
        unit = (ROOT / "systemd" / "n8n-bridge.service").read_text(encoding="utf-8")
        self.assertIn("ProtectSystem=strict", unit)

    def test_n8n_bridge_service_has_protect_home(self):
        unit = (ROOT / "systemd" / "n8n-bridge.service").read_text(encoding="utf-8")
        self.assertIn("ProtectHome=read-only", unit)

    def test_n8n_bridge_service_has_private_tmp(self):
        unit = (ROOT / "systemd" / "n8n-bridge.service").read_text(encoding="utf-8")
        self.assertIn("PrivateTmp=yes", unit)

    def test_n8n_bridge_service_has_syscall_filter(self):
        unit = (ROOT / "systemd" / "n8n-bridge.service").read_text(encoding="utf-8")
        self.assertIn("SystemCallFilter=@system-service", unit)

    def test_n8n_bridge_service_has_read_write_paths(self):
        unit = (ROOT / "systemd" / "n8n-bridge.service").read_text(encoding="utf-8")
        self.assertIn("ReadWritePaths=", unit)
        self.assertIn("/var/lib/n8n-bridge", unit)

    def test_n8n_bridge_service_uses_state_directory_for_diagrams(self):
        unit = (ROOT / "systemd" / "n8n-bridge.service").read_text(encoding="utf-8")
        self.assertIn("StateDirectory=n8n-bridge", unit)
        self.assertIn("Environment=DRAWIO_OUTPUT_ROOT=/var/lib/n8n-bridge/diagrams", unit)

    def test_video_factory_service_omits_no_new_privileges_for_rootless_podman(self):
        unit = (ROOT / "systemd" / "video-factory.service").read_text(encoding="utf-8")
        self.assertNotIn("NoNewPrivileges=yes", unit)

    def test_video_factory_service_omits_proc_hardening_for_rootless_podman(self):
        unit = (ROOT / "systemd" / "video-factory.service").read_text(encoding="utf-8")
        self.assertNotIn("ProtectKernelTunables=yes", unit)


class YouTubeUploadOAuthEnvTest(unittest.TestCase):
    def test_bridge_passes_oauth_token_via_env_not_argv(self):
        spec = importlib.util.spec_from_file_location(
            "n8n_bridge_oauth_test", ROOT / "scripts" / "n8n_bridge.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        cmd = module._build_youtube_upload(
            {"file": "/tmp/render.mp4", "title": "Render"},
            access_token="secret-oauth-token",
        )

        self.assertNotIn("--access-token", cmd)
        self.assertNotIn("secret-oauth-token", cmd)

    def test_bridge_returns_env_dict_with_oauth_token(self):
        spec = importlib.util.spec_from_file_location(
            "n8n_bridge_oauth_test2", ROOT / "scripts" / "n8n_bridge.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        cmd, env = module._build_youtube_upload(
            {"file": "/tmp/render.mp4", "title": "Render"},
            access_token="secret-oauth-token",
        )

        self.assertEqual("secret-oauth-token", env.get("YOUTUBE_ACCESS_TOKEN"))

    def test_bridge_no_env_when_no_token(self):
        spec = importlib.util.spec_from_file_location(
            "n8n_bridge_oauth_test3", ROOT / "scripts" / "n8n_bridge.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        cmd, env = module._build_youtube_upload(
            {"file": "/tmp/render.mp4", "title": "Render"},
            access_token="",
        )

        self.assertNotIn("YOUTUBE_ACCESS_TOKEN", env)

    def test_youtube_upload_reads_token_from_env(self):
        loader = importlib.machinery.SourceFileLoader(
            "youtube_upload_env_test", str(ROOT / "scripts" / "youtube-upload")
        )
        spec = importlib.util.spec_from_loader("youtube_upload_env_test", loader)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        self.assertTrue(hasattr(module, "get_access_token_from_env"))


if __name__ == "__main__":
    unittest.main()
