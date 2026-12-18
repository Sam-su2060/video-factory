import importlib.util
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
import types
import unittest
from types import SimpleNamespace
import json


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
SERVER_PATH = ROOT / "video-factory/app/video_factory/server.py"
BUILD_SERVER_PATH = SERVER_PATH
STUBBED_MODULES = (
    "fastapi",
    "fastapi.responses",
    "starlette",
    "starlette.middleware",
    "starlette.middleware.base",
    "openai",
    "pydantic",
)


def approved_rewrite_environment():
    """Synthetic ceilings for offline stubs only, never actual provider prices."""
    models = (
        "fixture",
        "fake-model",
        "google/gemini-3.8-flash",
        "google/gemini-4-hydrogen",
        "openai/gpt-4o",
        "openai/gpt-4o-mini",
    )
    return {"VIDEO_FACTORY_REWRITE_BUDGET_USD": "1", "VIDEO_FACTORY_REWRITE_MODEL_PRICES": json.dumps({
        model: {"input_per_million": "0.01", "output_per_million": "0.01"} for model in models
    })}


def approved_rewrite_budget(test_case):
    from video_factory.stages.narration import RewriteBudget
    temporary = tempfile.TemporaryDirectory(dir="/tmp/opencode")
    test_case.addCleanup(temporary.cleanup)
    env = approved_rewrite_environment()
    return RewriteBudget(Path(temporary.name), env["VIDEO_FACTORY_REWRITE_BUDGET_USD"], env["VIDEO_FACTORY_REWRITE_MODEL_PRICES"])


def install_server_dependency_stubs():
    fastapi = types.ModuleType("fastapi")

    class FastAPI:
        def __init__(self, *args, **kwargs):
            pass

        def post(self, *args, **kwargs):
            return lambda func: func

        def get(self, *args, **kwargs):
            return lambda func: func

        def on_event(self, *args, **kwargs):
            return lambda func: func

        def add_middleware(self, *args, **kwargs):
            return None

    class HTTPException(Exception):
        def __init__(self, status_code=None, detail=None):
            self.status_code = status_code
            self.detail = detail
            super().__init__(detail)

    class Request:
        pass

    fastapi.FastAPI = FastAPI
    fastapi.HTTPException = HTTPException
    fastapi.Request = Request
    sys.modules["fastapi"] = fastapi

    responses = types.ModuleType("fastapi.responses")

    class FileResponse:
        pass

    class JSONResponse:
        def __init__(self, *args, **kwargs):
            pass

    responses.FileResponse = FileResponse
    responses.JSONResponse = JSONResponse
    sys.modules["fastapi.responses"] = responses

    starlette = types.ModuleType("starlette")
    starlette_middleware = types.ModuleType("starlette.middleware")
    starlette_middleware_base = types.ModuleType("starlette.middleware.base")

    class BaseHTTPMiddleware:
        def __init__(self, *args, **kwargs):
            pass

    starlette_middleware_base.BaseHTTPMiddleware = BaseHTTPMiddleware
    sys.modules["starlette"] = starlette
    sys.modules["starlette.middleware"] = starlette_middleware
    sys.modules["starlette.middleware.base"] = starlette_middleware_base

    openai = types.ModuleType("openai")

    class OpenAI:
        pass

    openai.OpenAI = OpenAI
    sys.modules["openai"] = openai

    pydantic = types.ModuleType("pydantic")

    class BaseModel:
        pass

    pydantic.BaseModel = BaseModel
    pydantic.StrictBool = bool
    sys.modules["pydantic"] = pydantic


@contextmanager
def server_dependency_stubs():
    previous_modules = {name: sys.modules.get(name) for name in STUBBED_MODULES}
    install_server_dependency_stubs()
    try:
        yield
    finally:
        for name, module in previous_modules.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


def load_server_module():
    spec = importlib.util.spec_from_file_location("video_factory.server_under_test", SERVER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    original_mkdir = Path.mkdir

    def mkdir_for_host_import(self, *args, **kwargs):
        if str(self) == "/app/data":
            return None
        return original_mkdir(self, *args, **kwargs)

    Path.mkdir = mkdir_for_host_import
    try:
        with server_dependency_stubs():
            spec.loader.exec_module(module)
    finally:
        Path.mkdir = original_mkdir
    return module


class VideoStyleServerTest(unittest.TestCase):
    def test_section_pause_padding_matches_exact_frame_durations(self):
        server = load_server_module()

        self.assertEqual(7 / 30, server.SECTION_AUDIO_LEAD_IN_SECONDS)
        self.assertEqual(10 / 30, server.SECTION_VISUAL_TAIL_SECONDS)

    def test_build_seo_metadata_aligns_with_script_context(self):
        server = load_server_module()
        script_data = {
            "title": "AI Incident Response for SRE Teams",
            "subtitle": "Faster triage with controlled automation",
            "sections": [
                {"section_title": "Alert Triage", "text": "AI clusters noisy alerts and ranks likely causes.", "duration_seconds": 20},
                {"section_title": "Safe Rollback", "text": "Operators review suggested rollback commands before execution.", "duration_seconds": 20},
                {"section_title": "Verify", "text": "Check the service after the change.", "duration_seconds": 20},
            ],
        }

        seo = server._build_seo_metadata(script_data, "AI use in infrastructure operations", 2)

        self.assertEqual("AI Incident Response for SRE Teams", seo["youtube_title"])
        self.assertIn("Faster triage with controlled automation", seo["youtube_description"])
        self.assertIn("Chapters", seo["youtube_description"])
        self.assertIn("00:00 Alert Triage", seo["youtube_description"])
        self.assertIn("#AI", seo["hashtags"])
        self.assertIn("AI", seo["youtube_tags"])
        self.assertIn("SRE", seo["youtube_tags"])
        self.assertIn("AI Incident Response", seo["thumbnail_text"])
        self.assertIn("ai incident response", seo["search_keywords"])

    def test_template_seo_does_not_turn_requested_runtime_into_a_media_promise(self):
        server = load_server_module()
        script = {"title": "Infrastructure Failure Recovery", "sections": []}
        for minutes in (0, 6):
            seo = server.build_seo_metadata(
                script, "Create a 4-8 minute video about infrastructure recovery", minutes, use_llm=False)
            self.assertEqual("A generated explainer about Infrastructure Failure Recovery.", seo["youtube_description"].splitlines()[0])
            self.assertNotIn("4-8", json.dumps(seo))
            self.assertNotIn("6 minute", json.dumps(seo))

    def test_prompt_schema_declares_classification_and_prioritizes_evidence_over_density(self):
        server = load_server_module()
        prompt = server.build_prompt("Infrastructure recovery", 2, claim_catalog=[])
        schema, _ = json.JSONDecoder().raw_decode(prompt.split("Return ONLY valid JSON with schema: ", 1)[1])
        self.assertEqual("unknown", schema["sections"][0]["content_kind"])
        self.assertEqual([], schema["sections"][0]["claim_ids"])
        for text in ("EVIDENCE FIRST", "COLD OPEN", "explicitly state the evidence gap",
                     "non-executable pseudocode", "Never claim generated commands were executed",
                     "illustrative literals remain subject to numeric/evidence checks"):
            self.assertIn(text, prompt)
        self.assertNotIn("production-grade content", prompt)
        self.assertNotIn("copy-paste executable commands", prompt)
        architect = server.build_architect_prompt("Infrastructure recovery", 2)
        for text in ("EVIDENCE FIRST", "COLD OPEN", "explicitly hypothetical", "non-executable pseudocode"):
            self.assertIn(text, architect)

    def test_validate_request_accepts_long_descriptive_prompts(self):
        server = load_server_module()
        prompt = (
            "Create a professional 2-minute YouTube explainer for infrastructure engineering leaders. "
            "Audience: senior DevOps, SRE, platform engineering, and infrastructure managers. "
            "Every terminal command, config snippet, table, and diagram must directly match the narration. "
            "Use concrete Kubernetes, Linux systemd, logs, metrics, rollback, and incident triage examples."
        )

        topic, duration = server.validate_request(SimpleNamespace(topic=prompt, duration_minutes=2))

        self.assertEqual(prompt, topic)
        self.assertEqual(2, duration)

    def test_validate_request_rejects_excessive_prompt_lengths(self):
        server = load_server_module()
        prompt = "x" * (server.MAX_TOPIC_CHARS + 1)

        with self.assertRaises(Exception):
            server.validate_request(SimpleNamespace(topic=prompt, duration_minutes=2))

    def test_tts_text_summarizes_plain_shell_commands_without_changing_display_commands(self):
        server = load_server_module()
        text = (
            "Run kubectl get events --sort-by=.lastTimestamp, then use "
            "journalctl -u app.service --since 15m and systemctl status app.service."
        )

        spoken = server._prepare_tts_text(text)

        self.assertIn("run the kubernetes events command", spoken.lower())
        self.assertIn("use the systemd journal command for recent app service logs", spoken)
        self.assertIn("the system control status command", spoken)
        self.assertNotIn("--sort-by", spoken)
        self.assertNotIn("--since", spoken)
        self.assertIn("kubectl get events", text)
        self.assertIn("journalctl -u app.service", text)

    def test_tts_text_summarizes_inline_shell_commands(self):
        server = load_server_module()
        text = (
            "Executing the command `kubectl get events --sort-by=.lastTimestamp` shows recent Kubernetes events. "
            "The command `journalctl -u app.service --since 15m` highlights recent service logs."
        )

        spoken = server._prepare_tts_text(text)

        self.assertIn("executing the kubernetes events command", spoken.lower())
        self.assertIn("the systemd journal command for recent app service logs", spoken.lower())
        self.assertNotIn("--sort-by", spoken)
        self.assertNotIn(".lastTimestamp", spoken)
        self.assertNotIn("--since", spoken)

    def test_tts_text_summarizes_prompt_prefixed_inline_shell_commands(self):
        server = load_server_module()
        text = "Run `$ kubectl get events --sort-by=.lastTimestamp` during triage."

        spoken = server._prepare_tts_text(text)

        self.assertIn("the Kubernetes events command", spoken)
        self.assertNotIn("$", spoken)
        self.assertNotIn("--sort-by", spoken)

    def test_tts_text_summarizes_single_quoted_shell_commands(self):
        server = load_server_module()
        text = (
            "Utilizing kubectl to fetch pod logs complements journalctl for system logs. "
            "Commands like 'kubectl logs pod-name' combined with 'journalctl -u service-name' enrich triage."
        )

        spoken = server._prepare_tts_text(text)
        spoken_lower = spoken.lower()

        self.assertIn("kubernetes cli", spoken_lower)
        self.assertIn("systemd journal", spoken_lower)
        self.assertIn("kubernetes command", spoken_lower)
        self.assertIn("systemd journal command", spoken_lower)
        self.assertNotIn("kube control", spoken_lower)
        self.assertNotIn("pod-name", spoken)
        self.assertNotIn("-u service-name", spoken)

    def test_tts_text_summarizes_quoted_command_noun_without_duplicate_command_phrase(self):
        server = load_server_module()
        text = "The command 'journalctl -u service-name' extracts relevant service logs."

        spoken = server._prepare_tts_text(text)

        self.assertIn("The systemd journal command extracts", spoken)
        self.assertNotIn("command the systemd journal command", spoken)
        self.assertNotIn("-u service-name", spoken)

    def test_openai_tts_uses_env_key_when_script_key_is_openrouter_key(self):
        server = load_server_module()
        server.OPENAI_TTS_API_KEY = "sk-env-tts-key"
        seen = {}

        class FakeSpeechResponse:
            def iter_bytes(self, chunk_size=8192):
                yield b"mp3"

        class FakeSpeech:
            def create(self, **kwargs):
                seen["request"] = kwargs
                return FakeSpeechResponse()

        class FakeOpenAI:
            def __init__(self, api_key, timeout):
                seen["api_key"] = api_key
                seen["timeout"] = timeout
                self.audio = SimpleNamespace(speech=FakeSpeech())

        def fake_edge(text, output_path, speed=1.0):
            Path(output_path).write_bytes(b"edge-mp3")
            return server.speech_result(
                text,
                output_path,
                provider="edge-tts",
                model=None,
                voice="en-US-GuyNeural",
                settings={"response_format": "mp3", "speed": speed, "rate": server._edge_rate_from_speed(speed)},
            )

        server.OpenAI = FakeOpenAI
        server.synthesize_edge_tts = fake_edge

        with tempfile.TemporaryDirectory() as tmpdir:
            result = server.synthesize_speech("Narration text", Path(tmpdir) / "voice.mp3", "openrouter-key")

        self.assertEqual("openai", result["provider"])
        self.assertEqual(server.OPENAI_TTS_MODEL, result["model"])
        self.assertEqual("sk-env-tts-key", seen["api_key"])
        self.assertEqual("Narration text", seen["request"]["input"])

    def test_openai_tts_uses_env_key_when_openrouter_key_has_sk_or_prefix(self):
        server = load_server_module()
        server.OPENAI_TTS_API_KEY = "sk-env-tts-key"
        seen = {}

        class FakeSpeechResponse:
            def iter_bytes(self, chunk_size=8192):
                yield b"mp3"

        class FakeSpeech:
            def create(self, **kwargs):
                seen["request"] = kwargs
                return FakeSpeechResponse()

        class FakeOpenAI:
            def __init__(self, api_key, timeout):
                seen["api_key"] = api_key
                seen["timeout"] = timeout
                self.audio = SimpleNamespace(speech=FakeSpeech())

        def fake_edge(text, output_path, speed=1.0):
            Path(output_path).write_bytes(b"edge-mp3")
            return server.speech_result(
                text,
                output_path,
                provider="edge-tts",
                model=None,
                voice="en-US-GuyNeural",
                settings={"response_format": "mp3", "speed": speed, "rate": server._edge_rate_from_speed(speed)},
            )

        server.OpenAI = FakeOpenAI
        server.synthesize_edge_tts = fake_edge

        with tempfile.TemporaryDirectory() as tmpdir:
            result = server.synthesize_speech(
                "Narration text",
                Path(tmpdir) / "voice.mp3",
                "sk-or-v1-script-generation-key",
            )

        self.assertEqual("openai", result["provider"])
        self.assertEqual(server.OPENAI_TTS_MODEL, result["model"])
        self.assertEqual("sk-env-tts-key", seen["api_key"])
        self.assertEqual("Narration text", seen["request"]["input"])

    def test_openai_tts_retries_three_times_with_jittered_backoff_before_fallback(self):
        server = load_server_module()
        server.OPENAI_TTS_API_KEY = "sk-env-tts-key"
        attempts = []
        sleeps = []
        server.time = SimpleNamespace(sleep=lambda delay: sleeps.append(delay))
        server.random = SimpleNamespace(uniform=lambda _low, _high: 0.25)

        class FakeSpeech:
            def create(self, **_kwargs):
                attempts.append("attempt")
                raise TimeoutError("temporary outage")

        class FakeOpenAI:
            def __init__(self, api_key, timeout):
                self.audio = SimpleNamespace(speech=FakeSpeech())

        def fake_edge(text, output_path, speed=1.0):
            Path(output_path).write_bytes(b"edge-mp3")
            return server.speech_result(
                text,
                output_path,
                provider="edge-tts",
                model=None,
                voice="en-US-GuyNeural",
                settings={"response_format": "mp3", "speed": speed, "rate": server._edge_rate_from_speed(speed)},
            )

        server.OpenAI = FakeOpenAI
        server.synthesize_edge_tts = fake_edge

        with tempfile.TemporaryDirectory() as tmpdir:
            result = server.synthesize_speech("Narration text", Path(tmpdir) / "voice.mp3", "openrouter-key")

        self.assertEqual("edge-tts", result["provider"])
        self.assertIsNone(result["model"])
        self.assertEqual("en-US-GuyNeural", result["voice"])
        self.assertEqual(3, len(attempts))
        self.assertEqual([1.25, 2.25], sleeps)

    def test_openai_tts_records_exception_type_and_message_before_fallback(self):
        server = load_server_module()
        server.OPENAI_TTS_API_KEY = "sk-env-tts-key"
        errors = []
        server.time = SimpleNamespace(sleep=lambda _delay: None)
        server.random = SimpleNamespace(uniform=lambda _low, _high: 0.0)

        class FakeSpeech:
            def create(self, **_kwargs):
                raise ValueError("bad credentials")

        class FakeOpenAI:
            def __init__(self, api_key, timeout):
                self.audio = SimpleNamespace(speech=FakeSpeech())

        def fake_edge(text, output_path, speed=1.0):
            Path(output_path).write_bytes(b"edge-mp3")
            return server.speech_result(
                text,
                output_path,
                provider="edge-tts",
                model=None,
                voice="en-US-GuyNeural",
                settings={"response_format": "mp3", "speed": speed, "rate": server._edge_rate_from_speed(speed)},
            )

        server.OpenAI = FakeOpenAI
        server.synthesize_edge_tts = fake_edge

        with tempfile.TemporaryDirectory() as tmpdir:
            result = server.synthesize_speech(
                "Narration text",
                Path(tmpdir) / "voice.mp3",
                "openrouter-key",
                on_tts_error=errors.append,
            )

        self.assertEqual(("edge-tts", None, "en-US-GuyNeural"), (result["provider"], result["model"], result["voice"]))
        self.assertEqual(
            [{
                "provider": "openai",
                "exception_type": "ValueError",
                "message": "bad credentials",
                "attempts": 3,
            }],
            errors,
        )

    def test_openai_tts_failure_after_openai_selected_fails_without_edge_fallback(self):
        server = load_server_module()
        server.OPENAI_TTS_API_KEY = "sk-env-tts-key"
        errors = []
        edge_calls = []
        server.time = SimpleNamespace(sleep=lambda _delay: None)
        server.random = SimpleNamespace(uniform=lambda _low, _high: 0.0)

        class FakeSpeech:
            def create(self, **_kwargs):
                raise ConnectionError("persistent outage")

        class FakeOpenAI:
            def __init__(self, api_key, timeout):
                self.audio = SimpleNamespace(speech=FakeSpeech())

        server.OpenAI = FakeOpenAI
        server.synthesize_edge_tts = lambda text, output_path, speed=1.0: edge_calls.append(output_path)

        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaisesRegex(RuntimeError, "OpenAI TTS failed after 3 attempts: ConnectionError: persistent outage"):
                server.synthesize_speech(
                    "Narration text",
                    Path(tmpdir) / "voice.mp3",
                    "openrouter-key",
                    required_provider="openai",
                    on_tts_error=errors.append,
                )

        self.assertEqual([], edge_calls)
        self.assertEqual("ConnectionError", errors[-1]["exception_type"])

    def test_composition_section_payload_preserves_structured_visual_data(self):
        server = load_server_module()
        def prepare(**kwargs):
            section = dict(id="s1", text="First the browser, then the cache.", **kwargs)
            return server._build_composition_section_payload(
                section, job_id="job_test", section_index=0, duration=6, cursor=0)
        explicit = prepare(layout_variant="step-timeline", diagram_mode="static_asset")
        self.assertEqual("step-timeline", explicit["layout_variant"])
        self.assertEqual("static_asset", explicit["diagram_mode"])
        self.assertNotIn("layout_variant", prepare(layout_variant="unsupported"))
        comparison_items = [
            {"label": "Before", "value": "Manual", "detail": "Slow triage"},
            {"label": "After", "value": "AI-assisted", "detail": "Ranked hypotheses"},
        ]
        table_headers = ["Phase", "Manual", "AI-assisted"]
        table_rows = [["Detect", "Alert flood", "Ranked alerts"], ["Recover", "Manual", "Guided rollback"]]

        comparison_payload = server._build_composition_section_payload(
            {
                "id": "s4",
                "text": "Compare incident response outcomes.",
                "section_title": "Metrics",
                "visual_hint": "comparison",
                "visual_icon": "git-compare",
                "comparison_items": comparison_items,
            },
            job_id="job_test",
            section_index=3,
            duration=12.5,
            cursor=42.0,
        )
        table_payload = server._build_composition_section_payload(
            {
                "id": "s5",
                "text": "Show the workflow timeline.",
                "section_title": "Timeline",
                "visual_hint": "table",
                "visual_icon": "table",
                "table_headers": table_headers,
                "table_rows": table_rows,
            },
            job_id="job_test",
            section_index=4,
            duration=10.0,
            cursor=54.5,
        )

        self.assertEqual(comparison_items, comparison_payload["comparison_items"])
        self.assertEqual(table_headers, table_payload["table_headers"])
        self.assertEqual(table_rows, table_payload["table_rows"])
        self.assertEqual("generated/job_test/section_3.mp3", comparison_payload["audio_path"])
        self.assertEqual(42.0, comparison_payload["start_time"])

    def test_build_server_contains_tts_inline_command_summarizer(self):
        source = BUILD_SERVER_PATH.read_text(encoding="utf-8")
        sanitizers_source = (SERVER_PATH.parent / "sanitizers.py").read_text(encoding="utf-8")

        # server.py re-exports the helper; its implementation lives in sanitizers.py.
        self.assertIn("_summarize_inline_shell_commands_for_tts", source)
        self.assertIn("def _summarize_inline_shell_commands_for_tts", sanitizers_source)
        self.assertIn("Kubernetes events command", sanitizers_source)

    def test_prompt_requires_professional_visual_variety(self):
        server = load_server_module()
        prompt = server.build_prompt("AI use benefits in infrastructure", 2)
        self.assertIn("table_headers", prompt)
        self.assertIn("table_rows", prompt)
        self.assertIn("comparison_items", prompt)
        self.assertNotIn("at least 3 different visual_hint values", prompt)
        self.assertIn("Never invent data or commands", prompt)
        self.assertIn("No more than 40%", prompt)
        self.assertIn("Never use only 2 nodes", prompt)

    def test_table_sections_preserve_sanitized_table_data(self):
        server = load_server_module()
        sections = server.normalize_sections(
            [
                {
                    "id": "s1",
                    "text": "AI changes infrastructure planning by making cost and reliability tradeoffs visible.",
                    "duration_seconds": 15,
                    "section_title": "Impact Table",
                    "visual_hint": "table",
                    "visual_icon": "table",
                    "key_points": ["Cost", "Reliability"],
                    "table_headers": [
                        "Operational area name that is too long",
                        "Before automation state that is too long",
                        "After AI assistance state that is too long",
                        "Extra ignored column",
                    ],
                    "table_rows": [
                        [
                            "Incident triage workflow with an excessively long label",
                            "Manual review across every alert with too much detail",
                            "Ranked signals with likely root causes and owners",
                            "Extra ignored cell",
                        ],
                        ["Capacity planning", "Static buffers", "Predictive scaling", "Ignored"],
                        ["Reliability review", "Monthly reports", "Continuous risk scoring", "Ignored"],
                        ["Cost governance", "Delayed finance review", "Near-real-time anomaly flags", "Ignored"],
                        ["Change safety", "Manual approval chains", "Policy-backed recommendations", "Ignored"],
                        ["Extra row", "Should be removed", "Should be removed", "Ignored"],
                    ],
                }
            ],
            2,
            topic="AI benefits in infrastructure",
        )
        self.assertEqual("table", sections[0]["visual_hint"])
        self.assertEqual(4, len(sections[0]["table_headers"]))
        self.assertTrue(all(len(header) <= 28 for header in sections[0]["table_headers"]))
        self.assertEqual(5, len(sections[0]["table_rows"]))
        self.assertTrue(all(len(row) == 4 for row in sections[0]["table_rows"]))
        self.assertTrue(all(len(cell) <= 40 for row in sections[0]["table_rows"] for cell in row))

    def test_repetitive_two_node_diagrams_are_rebalanced_for_technical_topic(self):
        server = load_server_module()
        raw_sections = []
        for index in range(1, 7):
            raw_sections.append(
                {
                    "id": f"s{index}",
                    "text": f"Section {index} explains AI infrastructure operations with concrete engineering implications.",
                    "duration_seconds": 15,
                    "section_title": f"Part {index}",
                    "visual_hint": "diagram",
                    "visual_icon": "network",
                    "diagram_nodes": [
                        {"id": "n1", "label": "AI", "tone": "control"},
                        {"id": "n2", "label": "Infra", "tone": "infra"},
                    ],
                    "diagram_edges": [{"from": "n1", "to": "n2", "label": "helps"}],
                }
            )
        sections = server.normalize_sections(raw_sections, 2, topic="AI use in infrastructure ops")
        hints = [section["visual_hint"] for section in sections]
        self.assertEqual({"concept"}, set(hints))
        self.assertFalse(any({"diagram_nodes", "command_list", "config_snippet", "table_rows", "comparison_items"} & sec.keys() for sec in sections))

    def test_prompt_requested_visual_modes_are_enforced(self):
        server = load_server_module()
        raw_sections = []
        for index in range(1, 9):
            raw_sections.append(
                {
                    "id": f"s{index}",
                    "text": f"Section {index} explains AI infrastructure operations with practical examples.",
                    "duration_seconds": 15,
                    "section_title": f"Part {index}",
                    "visual_hint": "concept",
                    "visual_icon": "server",
                    "key_points": ["Incident response", "Capacity planning", "Security signals"],
                }
            )
        topic = (
            "Create a professional explainer for infrastructure leaders. Include one architecture or workflow "
            "diagram, one config/code scene, and one before/after comparison."
        )

        # A request can guide the author, but normalization needs real payloads.
        raw_sections[0].update(
            visual_hint="diagram",
            diagram_nodes=[{"id": name, "label": label} for name, label in
                           (("app", "API server"), ("queue", "Event queue"), ("worker", "Alert worker"))],
            diagram_edges=[{"from": "app", "to": "queue"}, {"from": "queue", "to": "worker"}],
        )
        raw_sections[1].update(visual_hint="config", config_snippet="alerts: enabled")
        raw_sections[2].update(visual_hint="comparison", comparison_items=[
            {"label": "Before", "value": "Manual", "detail": "Read each event"},
            {"label": "After", "value": "Ranked", "detail": "Review priority alerts"},
        ])
        sections = server.normalize_sections(raw_sections, 2, topic=topic)
        hints = [section["visual_hint"] for section in sections]

        self.assertTrue(any(hint in {"diagram", "architecture", "workflow"} for hint in hints))
        self.assertTrue(any(hint in {"config", "code"} for hint in hints))
        self.assertIn("comparison", hints)
        diagram_section = next(section for section in sections if section["visual_hint"] in {"diagram", "architecture", "workflow"})
        self.assertGreaterEqual(len(diagram_section.get("diagram_nodes", [])), 3)
        comparison_section = next(section for section in sections if section["visual_hint"] == "comparison")
        self.assertGreaterEqual(len(comparison_section.get("comparison_items", [])), 2)

    def test_requested_visual_modes_never_replace_valid_authored_payloads(self):
        server = load_server_module()
        topic = "Include an architecture diagram, one config/code scene, and one before/after comparison."

        for visual_hint in ("terminal", "config", "comparison"):
            raw_sections = []
            for index in range(1, 5):
                section = {
                    "id": f"s{index}",
                    "text": f"Section {index} explains infrastructure operations with practical evidence.",
                    "duration_seconds": 15,
                    "section_title": f"Part {index}",
                    "visual_hint": visual_hint,
                    "visual_icon": visual_hint,
                    "key_points": ["Incident response", "Capacity planning"],
                }
                if visual_hint == "terminal":
                    section["command_list"] = ["kubectl get events --sort-by=.lastTimestamp"]
                if visual_hint == "config":
                    section["config_snippet"] = "policy:\n  human_approval: required"
                if visual_hint == "comparison":
                    section["comparison_items"] = [
                        {"label": "Before", "value": "Manual", "detail": "Raw signal review"},
                        {"label": "After", "value": "AI-assisted", "detail": "Ranked signal review"},
                    ]
                raw_sections.append(section)

            sections = server.normalize_sections(raw_sections, 2, topic=topic)
            hints = [section["visual_hint"] for section in sections]

            self.assertEqual([visual_hint] * 4, hints)
            self.assertFalse(any(sec.get("diagram_nodes") for sec in sections))

    def test_comparison_items_are_sanitized_and_preserved(self):
        server = load_server_module()
        sections = server.normalize_sections(
            [
                {
                    "id": "s1",
                    "text": "A comparison makes the operational change easier to evaluate.",
                    "duration_seconds": 15,
                    "section_title": "Before And After",
                    "visual_hint": "comparison",
                    "visual_icon": "git-compare",
                    "comparison_items": [
                        {
                            "label": "Before AI-assisted operations label is too long",
                            "value": "Reactive manual investigation across every alert queue",
                            "detail": "Humans inspect every alert and manually correlate logs, metrics, traces, tickets, and deployment history.",
                        },
                        {
                            "label": "After AI-assisted operations label is too long",
                            "value": "Assisted triage with ranked likely causes and owners",
                            "detail": "AI ranks likely causes, links supporting signals, and leaves engineers with a shorter validation path.",
                        },
                        {
                            "label": "Risk posture label is too long",
                            "value": "Policy-aware recommendations with context",
                            "detail": "The workflow highlights risky changes before production impact while preserving operator control.",
                        },
                        {
                            "label": "Cost posture label is too long",
                            "value": "Anomaly detection before monthly reviews",
                            "detail": "Teams see capacity and spend drift while there is still time to adjust infrastructure safely.",
                        },
                        {
                            "label": "Extra item",
                            "value": "Should be removed",
                            "detail": "This fifth comparison item should not survive normalization.",
                        },
                    ],
                }
            ],
            2,
            topic="AI ops workflow",
        )
        self.assertEqual("comparison", sections[0]["visual_hint"])
        self.assertEqual(4, len(sections[0]["comparison_items"]))
        self.assertTrue(all(len(item["label"]) <= 28 for item in sections[0]["comparison_items"]))
        self.assertTrue(all(len(item["value"]) <= 36 for item in sections[0]["comparison_items"]))
        self.assertTrue(all(len(item["detail"]) <= 80 for item in sections[0]["comparison_items"]))

    def test_duration_budget_preserves_indivisible_verbose_sections_and_identities(self):
        server = load_server_module()
        long_text = " ".join(f"word{i}" for i in range(90)) + "."
        raw_sections = [
            {
                "id": f"s{index}",
                "text": long_text,
                "duration_seconds": 45,
                "section_title": f"Part {index}",
                "visual_hint": "concept",
                "visual_icon": "server",
                "key_points": ["One", "Two"],
            }
            for index in range(1, 11)
        ]

        sections = server.normalize_sections(raw_sections, 3, topic="Developer environment mastery guide")

        self.assertEqual([s["id"] for s in raw_sections], [s["id"] for s in sections])
        self.assertTrue(all(section["text"] == server._sanitize_tts_text(long_text) for section in sections))
        # A 90-word single sentence cannot be fitted by chopping its words or
        # deleting later sections. Duration diagnostics must flag the overflow.
        from video_factory.stages.narration import duration_checks
        checks = duration_checks(sections, [], {"target_narration_seconds": 170,
                    "words_per_second": server.effective_narration_wps()})
        self.assertTrue(any(c["code"] == "section_word_budget" and c["status"] == "fail" for c in checks))

    def test_build_prompt_contains_hard_duration_budget(self):
        server = load_server_module()

        prompt = server.build_prompt("AI SRE automation", 3)

        self.assertIn("Hard duration budget", prompt)
        self.assertIn("Target narration words", prompt)
        self.assertIn("5-6 sections", prompt)

    def test_command_list_fixes_common_generated_command_errors(self):
        server = load_server_module()

        sections = server.normalize_sections(
            [
                {
                    "id": "s1",
                    "text": "Command examples should be executable and relevant.",
                    "duration_seconds": 15,
                    "section_title": "Commands",
                    "visual_hint": "terminal",
                    "visual_icon": "terminal",
                    "command_list": [
                        "alias config='/usr/bin/git --git-dir=$HOME/.cfg/--work-tree=$HOME'",
                        "git add.",
                        "rg 'search term'.",
                        "git commit -m 'feat:add new feature'",
                        "git clone GitHub-Copilot",
                        "ollama run model --input 'Write a function'",
                        "obsidian sync",
                    ],
                }
            ],
            2,
            topic="developer tooling",
        )

        commands = sections[0]["command_list"]
        self.assertIn("alias config='/usr/bin/git --git-dir=$HOME/.cfg --work-tree=$HOME'", commands)
        self.assertIn("git add .", commands)
        self.assertIn("rg 'search term'", commands)
        self.assertIn("git commit -m 'feat: add new feature'", commands)
        self.assertNotIn("git clone GitHub-Copilot", commands)
        self.assertNotIn("ollama run model --input 'Write a function'", commands)
        self.assertNotIn("obsidian sync", commands)

    def test_diagram_generation_auto_enables_when_topic_requests_visuals(self):
        server = load_server_module()
        job_dir = ROOT / ".tmp_test_job_diagram_request"
        job_dir.mkdir(exist_ok=True)
        try:
            (job_dir / "request.json").write_text(
                '{"render_drawio_diagrams": false, "topic": "Show architecture diagrams and before/after workflow comparisons"}',
                encoding="utf-8",
            )

            self.assertTrue(server.should_render_drawio_diagrams(job_dir))
        finally:
            request_file = job_dir / "request.json"
            if request_file.exists():
                request_file.unlink()
            job_dir.rmdir()

    def test_audio_normalization_and_delivery_bitrate_are_configured(self):
        source = SERVER_PATH.read_text(encoding="utf-8")

        self.assertIn("loudnorm=I=-14:TP=-1:LRA=11", source)
        self.assertIn("normalize_audio_loudness(audio_path)", source)
        self.assertIn('"128k"', source)

    def test_app_lifespan_reconciles_on_enter_and_stops_worker_on_exit(self):
        import asyncio
        from unittest.mock import patch

        source = SERVER_PATH.read_text(encoding="utf-8")
        self.assertNotIn("@app.on_event", source)
        self.assertIn("lifespan=_app_lifespan", source)

        server = load_server_module()
        events = []

        async def fake_startup():
            events.append("startup")

        async def fake_shutdown():
            events.append("shutdown")

        async def exercise():
            with (
                patch.object(server, "reconcile_jobs_on_startup", side_effect=fake_startup),
                patch.object(server, "stop_worker_on_shutdown", side_effect=fake_shutdown),
            ):
                async with server._app_lifespan(server.app):
                    self.assertEqual(["startup"], events)
                self.assertEqual(["startup", "shutdown"], events)

                events.clear()
                with self.assertRaises(RuntimeError):
                    async with server._app_lifespan(server.app):
                        raise RuntimeError("boom")
                self.assertEqual(["startup", "shutdown"], events)

        asyncio.run(exercise())

    def test_extracted_stdlib_modules_import_without_third_party_stubs(self):
        import importlib

        for name in (
            "video_factory.constants",
            "video_factory.seo",
            "video_factory.sanitizers",
            "video_factory.section_normalization",
            "video_factory.prompts",
        ):
            mod = importlib.import_module(name)
            for forbidden in ("fastapi", "starlette", "pydantic", "openai"):
                self.assertNotIn(forbidden, mod.__dict__)

        server = load_server_module()
        self.assertIs(server.DEFAULT_AUTO_DURATION_MINUTES, importlib.import_module("video_factory.constants").DEFAULT_AUTO_DURATION_MINUTES)
        self.assertIs(server.build_prompt, importlib.import_module("video_factory.prompts").build_prompt)
        self.assertIs(server.normalize_sections, importlib.import_module("video_factory.section_normalization").normalize_sections)


if __name__ == "__main__":
    unittest.main()
