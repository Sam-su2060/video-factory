from array import array
import copy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "video-factory/app"))

import kokoro_tts_service as kts
from tests import test_video_style_server as style_fixtures
from tests.test_review_hardening import make_request
from video_factory.providers.tts import SpeechContractError, speech_result, validate_speech_result


class FakeKokoroEngine:
    def __init__(self, *, sample_rate: int = 24000, duration_seconds: float = 0.25) -> None:
        self.model_id = "kokoro-v1.0"
        self.default_voice = "am_michael"
        self.default_lang = "en-us"
        self.sample_rate = sample_rate
        self.duration_seconds = duration_seconds
        self.calls: list[dict[str, object]] = []

    def voices(self) -> list[str]:
        return ["af_heart", "am_michael", "bm_george"]

    def synthesize(self, text: str, *, voice: str, speed: float = 1.0, lang: str | None = None):
        self.calls.append({"text": text, "voice": voice, "speed": speed, "lang": lang})
        total = int(self.sample_rate * self.duration_seconds)
        samples = array(
            "f",
            (0.25 * math.sin(2.0 * math.pi * 440.0 * idx / self.sample_rate) for idx in range(total)),
        )
        mp3_bytes = kts.encode_pcm_f32_to_mp3(samples, self.sample_rate)
        return mp3_bytes, self.sample_rate, round(total / float(self.sample_rate), 6)


def _http_request(url: str, *, method: str = "GET", headers: dict[str, str] | None = None, body: bytes | None = None):
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        data = exc.read()
        hdrs = dict(exc.headers)
        exc.close()
        return exc.code, hdrs, data


class KokoroHTTPServiceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.root = Path(self.tmp)
        self.token = "kokoro-unit-test-token"
        self.engine = FakeKokoroEngine()
        self.httpd = kts.create_server("127.0.0.1", 0, engine=self.engine, bridge_token=self.token)
        port = self.httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def test_health_is_public_and_protected_routes_require_token(self):
        status, _, body = _http_request(f"{self.base_url}/health")
        self.assertEqual(200, status)
        health = json.loads(body)
        self.assertTrue(health["ok"])
        self.assertEqual("kokoro-tts", health["service"])
        self.assertEqual(3, health["voices_count"])

        for method, path, payload in (
            ("GET", "/voices", None),
            ("POST", "/synthesize", json.dumps({"text": "Hello"}).encode("utf-8")),
        ):
            headers = {"Content-Type": "application/json"} if payload is not None else {}
            code, _, _ = _http_request(f"{self.base_url}{path}", method=method, headers=headers, body=payload)
            self.assertEqual(401, code)
            bad_code, _, _ = _http_request(
                f"{self.base_url}{path}",
                method=method,
                headers={**headers, "X-N8N-Bridge-Token": "wrong-token"},
                body=payload,
            )
            self.assertEqual(401, bad_code)

        v_code, _, v_body = _http_request(
            f"{self.base_url}/voices",
            headers={"X-N8N-Bridge-Token": self.token},
        )
        self.assertEqual(200, v_code)
        self.assertEqual(["af_heart", "am_michael", "bm_george"], json.loads(v_body)["voices"])

        for route in ("/", "/api/gallery", "/preview?voice=am_michael&text=Hi"):
            gcode, _, _ = _http_request(f"{self.base_url}{route}")
            self.assertEqual(401, gcode, f"Gallery route {route} must stay 401 when disabled")

    def test_gallery_enabled_serves_ui_and_rate_limits_previews_while_post_stays_authenticated(self):
        httpd = kts.create_server(
            "127.0.0.1",
            0,
            engine=self.engine,
            bridge_token=self.token,
            gallery_enabled=True,
        )
        port = httpd.server_address[1]
        base = f"http://127.0.0.1:{port}"
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        # POST /synthesize and GET /voices stay strictly token-gated.
        unauth_post, _, _ = _http_request(
            f"{base}/synthesize",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=json.dumps({"text": "No token"}).encode("utf-8"),
        )
        self.assertEqual(401, unauth_post)
        unauth_voices, _, _ = _http_request(f"{base}/voices")
        self.assertEqual(401, unauth_voices)

        code, hdrs, body = _http_request(f"{base}/")
        self.assertEqual(200, code)
        self.assertIn("text/html", hdrs.get("Content-Type", ""))
        self.assertIn("Kokoro-82M Voice Gallery", body.decode("utf-8"))
        self.assertEqual(("nosniff", "DENY", "no-referrer"), (hdrs.get("X-Content-Type-Options"),
                         hdrs.get("X-Frame-Options"), hdrs.get("Referrer-Policy")))

        api_code, _, api_body = _http_request(f"{base}/api/gallery")
        self.assertEqual(200, api_code)
        catalog = json.loads(api_body)
        self.assertEqual(["af_heart", "am_michael", "bm_george"], catalog["voices"])
        self.assertEqual("am_michael", catalog["default_voice"])

        for bad_q in (
            "/preview?voice=missing_voice&text=Hello",
            f"/preview?voice=am_michael&text={'x' * (kts.GALLERY_MAX_TEXT_CHARS + 1)}",
            "/preview?voice=am_michael&speed=3.5&text=Hello",
            "/preview?voice=am_michael&text=+++",
        ):
            bad_code, _, _ = _http_request(f"{base}{bad_q}")
            self.assertEqual(400, bad_code, bad_q)

        p_code, p_hdrs, mp3_bytes = _http_request(f"{base}/preview?voice=bm_george&speed=1.0&text=Hello%20Kokoro")
        self.assertEqual(200, p_code)
        self.assertEqual("audio/mpeg", p_hdrs.get("Content-Type"))
        self.assertEqual("bm_george", p_hdrs.get("X-Kokoro-Voice"))
        self.assertEqual("en-gb", self.engine.calls[-1]["lang"])
        out = self.root / "gallery_preview.mp3"
        out.write_bytes(mp3_bytes)
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "json", str(out)],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual("mp3", json.loads(probe.stdout)["streams"][0]["codec_name"])

        # Exhaust remaining preview slots in window -> 429 with Retry-After.
        for _ in range(kts.GALLERY_RATE_LIMIT - 1):
            ok_code, _, _ = _http_request(f"{base}/preview?voice=am_michael&text=Ok")
            self.assertEqual(200, ok_code)
        limit_code, limit_hdrs, _ = _http_request(f"{base}/preview?voice=am_michael&text=OverLimit")
        self.assertEqual(429, limit_code)
        self.assertTrue(int(limit_hdrs.get("Retry-After", "0")) >= 1)

    def test_synthesize_validates_inputs_and_returns_ffprobe_verified_mp3(self):
        auth_headers = {"X-N8N-Bridge-Token": self.token, "Content-Type": "application/json"}
        for bad_payload in (
            {"text": "   "},
            {"text": "ok", "voice": "nonexistent_voice"},
            {"text": "ok", "speed": True},
            {"text": "ok", "speed": 0.2},
            {"text": "ok", "speed": 3.0},
            {"text": "ok", "lang": "ENGLISH!"},
            {"text": "ok", "response_format": "wav"},
        ):
            code, _, _ = _http_request(
                f"{self.base_url}/synthesize",
                method="POST",
                headers=auth_headers,
                body=json.dumps(bad_payload).encode("utf-8"),
            )
            self.assertEqual(400, code, bad_payload)

        oversize = b"{" + b'"text":"' + (b"a" * (kts.MAX_JSON_BODY_BYTES + 100)) + b'"}'
        too_large_code, _, _ = _http_request(
            f"{self.base_url}/synthesize",
            method="POST",
            headers=auth_headers,
            body=oversize,
        )
        self.assertEqual(413, too_large_code)

        code, hdrs, mp3_bytes = _http_request(
            f"{self.base_url}/synthesize",
            method="POST",
            headers=auth_headers,
            body=json.dumps({"text": "Testing Kokoro MP3 output.", "voice": "af_heart", "speed": 1.05}).encode("utf-8"),
        )
        self.assertEqual(200, code)
        self.assertEqual("audio/mpeg", hdrs.get("Content-Type"))
        self.assertEqual("kokoro-v1.0", hdrs.get("X-Kokoro-Model"))
        self.assertEqual("af_heart", hdrs.get("X-Kokoro-Voice"))
        self.assertEqual("24000", hdrs.get("X-Kokoro-Sample-Rate"))
        self.assertEqual(1, len(self.engine.calls))
        self.assertEqual({"text": "Testing Kokoro MP3 output.", "voice": "af_heart", "speed": 1.05, "lang": "en-us"}, self.engine.calls[0])

        out = self.root / "out.mp3"
        out.write_bytes(mp3_bytes)
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name:format=duration", "-of", "json", str(out)],
            capture_output=True,
            text=True,
            check=True,
        )
        info = json.loads(probe.stdout)
        self.assertEqual("mp3", info["streams"][0]["codec_name"])
        self.assertGreater(float(info["format"]["duration"]), 0.1)


class KokoroProviderIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.root = Path(self.tmp)
        self.server = style_fixtures.load_server_module()

    def test_synthesize_speech_uses_kokoro_http_and_binds_contract(self):
        engine = FakeKokoroEngine()
        httpd = kts.create_server("127.0.0.1", 0, engine=engine, bridge_token="bridge-secret")
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        self.server.TTS_PROVIDER = "kokoro"
        self.server.KOKORO_TTS_URL = f"http://127.0.0.1:{port}"
        self.server.KOKORO_TTS_MODEL = "kokoro-v1.0"
        self.server.KOKORO_TTS_VOICE = "am_michael"
        self.server.KOKORO_TTS_LANG = "en-us"
        self.server.N8N_BRIDGE_TOKEN = "bridge-secret"

        output = self.root / "section_0.mp3"
        result = self.server.synthesize_speech("Narration synthesized by Kokoro.", output, "", speed=0.96)
        self.assertEqual("kokoro", result["provider"])
        self.assertEqual("kokoro-v1.0", result["model"])
        self.assertEqual("am_michael", result["voice"])
        self.assertEqual("none", result["timing_capability"])
        self.assertIsNone(result["raw_alignment"])
        self.assertTrue(output.exists() and output.stat().st_size > 100)

    def test_kokoro_contract_violation_fails_without_fallback_and_retries_honor_required_provider(self):
        self.server.TTS_PROVIDER = "kokoro"
        self.server.KOKORO_TTS_URL = "http://127.0.0.1:59999"
        self.server.time = SimpleNamespace(sleep=lambda _d: None)
        self.server.random = SimpleNamespace(uniform=lambda _a, _b: 0.0)

        edge_calls = []

        def fake_edge(text, output_path, speed=1.0):
            edge_calls.append(text)
            Path(output_path).write_bytes(b"edge-fallback-bytes")
            return speech_result(
                text,
                output_path,
                provider="edge-tts",
                model=None,
                voice="en-US-GuyNeural",
                settings={"response_format": "mp3", "speed": speed, "rate": self.server._edge_rate_from_speed(speed)},
            )

        self.server.synthesize_edge_tts = fake_edge

        # 1. SpeechContractError inside Kokoro never retries or falls back.
        out_contract = self.root / "contract.mp3"
        attempts = []

        def empty_post(*_args, **_kwargs):
            attempts.append(1)
            return 200, b""

        self.server._kokoro_http_post = empty_post
        with self.assertRaises(SpeechContractError):
            self.server.synthesize_speech("Empty response contract test.", out_contract, "")
        self.assertEqual([1], attempts)
        self.assertEqual([], edge_calls)

        # 2. Persistent HTTP/network failure falls back cleanly on section 0 (required_provider="").
        errors = []
        self.server._kokoro_http_post = lambda *args, **kwargs: (_ for _ in ()).throw(ConnectionError("kokoro down"))
        fallback_out = self.root / "fallback.mp3"
        fb = self.server.synthesize_speech("Fallback check.", fallback_out, "", on_tts_error=errors.append)
        self.assertEqual("edge-tts", fb["provider"])
        self.assertEqual(1, len(edge_calls))
        self.assertEqual("kokoro", errors[-1]["provider"])
        self.assertEqual(3, errors[-1]["attempts"])

        # 3. Once locked to required_provider="kokoro", failures raise without Edge fallback.
        locked_out = self.root / "locked.mp3"
        with self.assertRaisesRegex(RuntimeError, "Kokoro TTS failed after 3 attempts"):
            self.server.synthesize_speech("Locked check.", locked_out, "", required_provider="kokoro")
        self.assertEqual(1, len(edge_calls))

        # 4. Unconfigured URL with required_provider="kokoro" raises cleanly.
        self.server.KOKORO_TTS_URL = ""
        with self.assertRaisesRegex(RuntimeError, "VIDEO_FACTORY_KOKORO_URL is not configured"):
            self.server.synthesize_speech("Missing URL.", locked_out, "", required_provider="kokoro")

    def test_validate_speech_result_enforces_kokoro_contract(self):
        audio = self.root / "sample.mp3"
        audio.write_bytes(b"kokoro-audio")
        valid = speech_result(
            "Valid Kokoro narration.",
            audio,
            provider="kokoro",
            model="kokoro-v1.0",
            voice="am_michael",
            settings={"response_format": "mp3", "speed": 1.0},
        )
        bad_rate = copy.deepcopy(valid)
        bad_rate["settings"] = {"response_format": "mp3", "speed": 1.0, "rate": "+0%"}
        with self.assertRaises(SpeechContractError):
            validate_speech_result(bad_rate, "Valid Kokoro narration.", audio)

        bad_model = copy.deepcopy(valid)
        bad_model["model"] = None
        with self.assertRaises(SpeechContractError):
            validate_speech_result(bad_model, "Valid Kokoro narration.", audio)

        bad_align = copy.deepcopy(valid)
        bad_align["timing_capability"] = "character_aligned"
        with self.assertRaises(SpeechContractError):
            validate_speech_result(bad_align, "Valid Kokoro narration.", audio)

    def test_per_job_voice_speed_and_cta_overrides_and_legacy_hash_parity(self):
        engine = FakeKokoroEngine()
        httpd = kts.create_server("127.0.0.1", 0, engine=engine, bridge_token="bridge-secret")
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        self.server.TTS_PROVIDER = "kokoro"
        self.server.KOKORO_TTS_URL = f"http://127.0.0.1:{port}"
        self.server.KOKORO_TTS_MODEL = "kokoro-v1.0"
        self.server.KOKORO_TTS_VOICE = "am_michael"
        self.server.KOKORO_TTS_LANG = "en-us"
        self.server.N8N_BRIDGE_TOKEN = "bridge-secret"

        # 1. Explicit voice override routes en-gb language for bm_george and preserves speed.
        out = self.root / "override.mp3"
        spd = self.server.tts_speed_for_section({"visual_hint": "diagram"}, speed_multiplier=0.9)
        self.assertAlmostEqual(0.9, spd, places=4)
        res = self.server.synthesize_speech("British voice test.", out, "", speed=spd, voice="bm_george")
        self.assertEqual("bm_george", res["voice"])
        self.assertEqual("en-gb", engine.calls[-1]["lang"])
        self.assertAlmostEqual(0.9, engine.calls[-1]["speed"], places=4)

        # 2. Invalid explicit Kokoro voice fails fast (HTTP 400 -> SpeechContractError, no Edge fallback).
        edge_calls = []
        self.server.synthesize_edge_tts = lambda *args, **kwargs: edge_calls.append(args)
        with self.assertRaisesRegex(SpeechContractError, "invalid_kokoro_voice_or_params"):
            self.server.synthesize_speech("Invalid voice test.", self.root / "bad.mp3", "", voice="missing_voice")
        self.assertEqual([], edge_calls)

        # 3. Request normalization omits unset overrides (preserving legacy request_hash parity)
        #    and rejects invalid voice / out-of-range speed cleanly with HTTP 422.
        base_req = make_request(topic="Test topic", duration_minutes=1)
        base_meta = self.server.normalized_request_metadata(base_req, "Test topic", 1)
        empty_req = make_request(
            topic="Test topic", duration_minutes=1, tts_voice="", tts_speed=0, tts_provider="", call_to_action=""
        )
        self.assertEqual(base_meta, self.server.normalized_request_metadata(empty_req, "Test topic", 1))

        custom_req = make_request(
            topic="Test topic",
            duration_minutes=1,
            tts_voice="af_heart",
            tts_speed=1.15,
            tts_provider="kokoro",
            call_to_action="Subscribe for weekly deep dives",
        )
        custom_meta = self.server.normalized_request_metadata(custom_req, "Test topic", 1)
        self.assertEqual("af_heart", custom_meta["tts_voice"])
        self.assertEqual(1.15, custom_meta["tts_speed"])
        self.assertEqual("kokoro", custom_meta["tts_provider"])
        self.assertEqual("Subscribe for weekly deep dives", custom_meta["call_to_action"])

        for bad_kwargs in (
            {"tts_voice": "bad voice!"},
            {"tts_speed": 0.5},
            {"tts_speed": 1.6},
            {"tts_speed": True},
            {"tts_provider": "elevenlabs"},
            {"call_to_action": "x" * 121},
        ):
            with self.subTest(bad_kwargs=bad_kwargs), self.assertRaises(self.server.HTTPException) as ctx:
                self.server.validate_request(make_request(topic="Test topic", duration_minutes=1, **bad_kwargs))
            self.assertEqual(422, ctx.exception.status_code)


class KokoroSystemdConfigTest(unittest.TestCase):
    def test_kokoro_and_video_factory_systemd_units(self):
        kokoro_unit = (ROOT / "systemd" / "kokoro-tts.service").read_text(encoding="utf-8")
        for expected in (
            "User=openclawsvc",
            "EnvironmentFile=-/etc/n8n/n8n.env",
            "KOKORO_HOST=127.0.0.1",
            "KOKORO_PORT=50093",
            "KOKORO_GALLERY_ENABLED=true",
            "NoNewPrivileges=yes",
            "ProtectSystem=strict",
            "ProtectHome=read-only",
            "PrivateTmp=yes",
            "SystemCallFilter=@system-service",
        ):
            self.assertIn(expected, kokoro_unit)

        vf_unit = (ROOT / "systemd" / "video-factory.service").read_text(encoding="utf-8")
        for expected in (
            "Wants=kokoro-tts.service",
            "VIDEO_FACTORY_TTS_PROVIDER=kokoro",
            "VIDEO_FACTORY_KOKORO_URL=http://10.0.2.2:50093",
            "--env VIDEO_FACTORY_TTS_PROVIDER",
            "--env VIDEO_FACTORY_KOKORO_URL",
            "--env VIDEO_FACTORY_KOKORO_MODEL",
            "--env VIDEO_FACTORY_KOKORO_VOICE",
        ):
            self.assertIn(expected, vf_unit)


if __name__ == "__main__":
    unittest.main()
