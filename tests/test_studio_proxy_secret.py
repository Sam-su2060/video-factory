"""Optional STUDIO_PROXY_SECRET gate for the Studio UI APIs."""

from __future__ import annotations

import io
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from test_topic_scout import _http_request, _load_studio  # noqa: E402


class StudioProxySecretTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "data").mkdir()
        self.studio = _load_studio()

    def serve(self, proxy_secret: str) -> str:
        httpd = self.studio.create_server(
            "127.0.0.1", 0,
            defaults_store=self.studio.DefaultsStore(self.root / "defaults.json"),
            job_reader=self.studio.JobReader(self.root / "data"),
            bridge_token="bridge-tok", ui_enabled=True, proxy_secret=proxy_secret,
        )
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{httpd.server_address[1]}"

    def get(self, base: str, headers=None) -> int:
        return _http_request(f"{base}/api/defaults", headers=headers or {})[0]

    def test_without_a_secret_the_ui_stays_open(self):
        self.assertEqual(200, self.get(self.serve("")))

    def test_with_a_secret_only_the_proxy_or_bridge_token_get_in(self):
        base = self.serve("proxy-secret")
        self.assertEqual(401, self.get(base))
        self.assertEqual(401, self.get(base, {"X-Studio-Proxy-Secret": "wrong"}))
        self.assertEqual(401, self.get(base, {"X-Studio-Proxy-Secret": "proxy-secr\u00e9t"}))
        self.assertEqual(200, self.get(base, {"X-Studio-Proxy-Secret": "proxy-secret"}))
        self.assertEqual(200, self.get(base, {"X-N8N-Bridge-Token": "bridge-tok"}))
        # /health and the static page stay reachable for probes.
        self.assertEqual(200, _http_request(f"{base}/health")[0])
        # Mutating APIs still need the CSRF header on top of the secret.
        code, _, _ = _http_request(
            f"{base}/api/defaults/reset", method="POST",
            headers={"X-Studio-Proxy-Secret": "proxy-secret", "Content-Type": "application/json"}, body=b"{}",
        )
        self.assertEqual(403, code)

    def test_startup_warns_when_ui_is_open(self):
        env = {"STUDIO_UI_ENABLED": "true", "N8N_BRIDGE_TOKEN": "t", "STUDIO_PROXY_SECRET": ""}
        err = io.StringIO()
        with patch.dict("os.environ", env), patch.object(self.studio, "create_server") as create, redirect_stderr(err):
            create.return_value.serve_forever.side_effect = KeyboardInterrupt
            try:
                self.studio.main(["--port", "0", "--data-root", str(self.root / "data"),
                                  "--defaults-path", str(self.root / "defaults.json")])
            except KeyboardInterrupt:
                pass
        self.assertIn("STUDIO_PROXY_SECRET", err.getvalue())
        self.assertEqual("", create.call_args.kwargs["proxy_secret"])


if __name__ == "__main__":
    unittest.main()
