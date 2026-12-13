"""Tests for hybrid topic thumbnail generation/regeneration and operator-approved private YouTube upload."""

from __future__ import annotations

import base64
from http.client import HTTPConnection
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(ROOT / "tests"))

from video_factory.stages import thumbnail as thumb_stage
from test_bridge_job_upload import load_bridge_module
from test_video_style_server import load_server_module
from test_youtube_delivery_state import load_uploader


def _load_studio():
    spec = importlib.util.spec_from_file_location("video_factory_studio_topic_test", ROOT / "scripts/video_factory_studio.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _http_request(url: str, *, method: str = "GET", headers: dict[str, str] | None = None, body: bytes | None = None):
    parsed = urlsplit(url)
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    conn = HTTPConnection(parsed.hostname, parsed.port, timeout=5)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, dict(resp.getheaders()), resp.read()
    finally:
        conn.close()


FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"x" * 64


class ThumbnailStageUnitTest(unittest.TestCase):
    def test_mode_and_model_validation_and_resolution(self) -> None:
        self.assertEqual("ai_hybrid", thumb_stage.resolve_effective_thumbnail_mode("auto", env_default="ai_hybrid", has_api_key=True))
        self.assertEqual("remotion_template", thumb_stage.resolve_effective_thumbnail_mode("auto", env_default="ai_hybrid", has_api_key=False))
        self.assertEqual("remotion_template", thumb_stage.resolve_effective_thumbnail_mode("remotion_template", env_default="ai_hybrid", has_api_key=True))
        self.assertEqual("google/gemini-3.1-flash-image", thumb_stage.normalize_thumbnail_model(""))
        self.assertEqual("openai/gpt-5-image-mini", thumb_stage.normalize_thumbnail_model("openai/gpt-5-image-mini"))
        with self.assertRaises(ValueError):
            thumb_stage.normalize_thumbnail_mode("bogus")
        for bad_model in ("not-a-slug", "../evil/model", "a" * 130):
            with self.assertRaises(ValueError):
                thumb_stage.normalize_thumbnail_model(bad_model)

    def test_build_thumbnail_visual_prompt_is_topic_specific_and_text_free(self) -> None:
        prompt = thumb_stage.build_thumbnail_visual_prompt(
            topic="How LLMs Actually Work: From Prompt to Next-Token Output",
            title="HOW LLMS WORK",
            subtitle="Transformer Pipeline",
            theme_palette="editorial-obsidian",
            frame_color="cyan",
            sections=[{"section_title": "Tokenization"}, {"section_title": "Attention Layers"}],
        )
        self.assertIn("How LLMs Actually Work", prompt)
        self.assertIn("Tokenization", prompt)
        self.assertIn("RIGHT 55%", prompt)
        self.assertIn("LEFT 45%", prompt)
        self.assertIn("NO text", prompt)

        custom = thumb_stage.build_thumbnail_visual_prompt(
            topic="Kubernetes",
            custom_prompt="Glowing obsidian container ship floating over neon blue ocean waves",
        )
        self.assertIn("Glowing obsidian container ship", custom)

    def test_extract_openrouter_image_bytes_supports_multimodal_and_b64_and_rejects_bad(self) -> None:
        b64 = base64.b64encode(FAKE_PNG).decode("ascii")
        # 1. OpenRouter chat completions choices[0].message.images[*].image_url.url
        raw1, fmt1 = thumb_stage.extract_openrouter_image_bytes({
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": "",
                    "images": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}],
                }
            }]
        })
        self.assertEqual((FAKE_PNG, "png"), (raw1, fmt1))

        # 2. Content list part
        raw2, fmt2 = thumb_stage.extract_openrouter_image_bytes({
            "choices": [{
                "message": {
                    "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}]
                }
            }]
        })
        self.assertEqual((FAKE_PNG, "png"), (raw2, fmt2))

        # 3. Dedicated images API data[0].b64_json
        raw3, fmt3 = thumb_stage.extract_openrouter_image_bytes({"data": [{"b64_json": b64}]})
        self.assertEqual((FAKE_PNG, "png"), (raw3, fmt3))

        # Reject non-image bytes and missing payloads
        bad_b64 = base64.b64encode(b"<html>not-an-image</html>").decode("ascii")
        with self.assertRaises(ValueError):
            thumb_stage.extract_openrouter_image_bytes({"data": [{"b64_json": bad_b64}]})
        with self.assertRaises(ValueError):
            thumb_stage.extract_openrouter_image_bytes({"choices": [{"message": {"content": "text only"}}]})

    def test_request_openrouter_thumbnail_art_sends_16_9_modalities_and_redacts_key(self) -> None:
        b64 = base64.b64encode(FAKE_PNG).decode("ascii")
        captured = []

        def fake_urlopen(req, timeout=90.0):
            captured.append((req.full_url, dict(req.header_items()), json.loads(req.data.decode("utf-8"))))
            payload = json.dumps({
                "choices": [{"message": {"images": [{"image_url": {"url": f"data:image/png;base64,{b64}"}}]}}],
                "usage": {"total_tokens": 120},
            }).encode("utf-8")
            return type("Resp", (), {
                "read": lambda self, n=-1: payload,
                "__enter__": lambda self: self,
                "__exit__": lambda self, *a: False,
            })()

        raw, ext, usage = thumb_stage.request_openrouter_thumbnail_art(
            "3D glowing transformer prism",
            api_key="sk-or-secret-test-key",
            model="google/gemini-3.1-flash-image",
            urlopen_fn=fake_urlopen,
        )
        self.assertEqual((FAKE_PNG, "png", {"total_tokens": 120}), (raw, ext, usage))
        url, headers, body = captured[0]
        self.assertTrue(url.endswith("/chat/completions"))
        self.assertEqual(["image", "text"], body["modalities"])
        self.assertEqual({"aspect_ratio": "16:9"}, body["image_config"])
        self.assertEqual("google/gemini-3.1-flash-image", body["model"])

        def fail_urlopen(req, timeout=90.0):
            raise RuntimeError("socket failure with sk-or-secret-test-key")

        with self.assertRaises(RuntimeError) as err:
            thumb_stage.request_openrouter_thumbnail_art(
                "3D prism",
                api_key="sk-or-secret-test-key",
                urlopen_fn=fail_urlopen,
            )
        self.assertNotIn("sk-or-secret-test-key", str(err.exception))

    def test_ensure_youtube_png_size_limit_optimizes_oversized_png(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            png_path = Path(tmp) / "thumbnail.png"
            png_path.write_bytes(FAKE_PNG + b"A" * 2_400_000)
            calls = []

            def fake_sub(cmd, timeout_secs):
                calls.append(list(cmd))
                out = Path(cmd[-1])
                if "-filter_complex" in cmd:
                    out.write_bytes(FAKE_PNG + b"B" * 400_000)
                else:
                    # Pass 1 still slightly over target, forcing Pass 2 palettegen/paletteuse.
                    out.write_bytes(FAKE_PNG + b"C" * 2_100_000)
                return subprocess.CompletedProcess(cmd, 0, "", "")

            info = thumb_stage.ensure_youtube_png_size_limit(png_path, run_subprocess_fn=fake_sub)
            self.assertTrue(info["optimized"])
            self.assertEqual("palette_256", info["strategy"])
            self.assertLessEqual(png_path.stat().st_size, thumb_stage.MAX_YOUTUBE_THUMBNAIL_BYTES)
            self.assertEqual(2, len(calls))


class TopicThumbnailRemotionSSRTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for Remotion SSR contract check")
    def test_topic_thumbnail_still_ssr_and_root_registration(self) -> None:
        js = """
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const req = Module.createRequire(path.resolve('package.json'));
const ts = req('typescript');
const React = req('react');
const {renderToStaticMarkup} = req('react-dom/server');
const remotion = req('remotion');
const load = Module._load;
let registeredRoot = null;
Module._load = function(id, parent, main) {
  if (id === 'remotion') {
    return {
      ...remotion,
      AbsoluteFill: ({children, ...props}) => React.createElement('div', props, children),
      Img: (props) => React.createElement('img', props),
      staticFile: (p) => '/public/' + p,
      registerRoot: (fn) => { registeredRoot = fn; },
    };
  }
  return load.call(this, id, parent, main);
};
for (const ext of ['.ts', '.tsx']) {
  Module._extensions[ext] = (m, file) => m._compile(
    ts.transpileModule(fs.readFileSync(file, 'utf8'), {
      compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true}
    }).outputText,
    file
  );
}
Module._extensions['.woff2'] = (m, file) => { m.exports = file; };
const {TopicThumbnailStill} = req(path.resolve('src/compositions/TopicThumbnailStill.tsx'));
const html = renderToStaticMarkup(React.createElement(TopicThumbnailStill, {
  title: 'HOW LLMS WORK',
  subtitle: 'Prompt <to> & Token',
  background_image: 'generated/job_12345678_thumb/thumb_bg.png',
  frame_color: 'cyan',
  eyebrow: 'TechHub',
}));
assert(html.includes('data-topic-thumbnail="hybrid-v1"'));
assert(html.includes('data-thumbnail-frame="cyan"'));
assert(html.includes('/public/generated/job_12345678_thumb/thumb_bg.png'));
assert(html.includes('Prompt &lt;to&gt; &amp; Token'));
assert(html.includes('TechHub'));

const noFrameHtml = renderToStaticMarkup(React.createElement(TopicThumbnailStill, {
  title: 'NO FRAME',
  subtitle: '',
  background_image: 'https://evil.example/a.png',
  frame_color: 'none',
}));
assert(!noFrameHtml.includes('data-thumbnail-frame'));
assert(!noFrameHtml.includes('https://evil.example'));

const {TopicThumbnailRoot} = req(path.resolve('src/topic-thumbnail-index.tsx'));
assert.equal(registeredRoot, TopicThumbnailRoot);
const topicStill = TopicThumbnailRoot();
assert(topicStill && topicStill.type === remotion.Still);
assert.equal(topicStill.props.id, 'TopicThumbnailStill');
assert.equal(topicStill.props.width, 1280);
assert.equal(topicStill.props.height, 720);

const boldBannerHtml = renderToStaticMarkup(React.createElement(TopicThumbnailStill, {
  title: 'GPT-6.3 ASTRA',
  subtitle: 'Everyday Impact & Pricing',
  layout: 'bold_banner',
  banner_text: '10X CHEAPER!',
  badge_callout: 'NEW 2026',
  frame_color: 'none',
  eyebrow: 'TechHub',
}));
assert(boldBannerHtml.includes('data-topic-thumbnail="hybrid-v1"'));
assert(boldBannerHtml.includes('data-thumbnail-layout="bold_banner"'));
assert(boldBannerHtml.includes('data-thumbnail-banner="10X CHEAPER!"'));
assert(boldBannerHtml.includes('NEW 2026'));
assert(!boldBannerHtml.includes('data-thumbnail-frame'));

const splitVsHtml = renderToStaticMarkup(React.createElement(TopicThumbnailStill, {
  title: 'WHO ACTUALLY WINS?',
  subtitle: '',
  layout: 'split_vs',
  left_label: 'GPT-6.3',
  right_label: 'CLAUDE 4',
  banner_text: 'SURPRISE UPSET',
}));
assert(splitVsHtml.includes('data-topic-thumbnail="hybrid-v1"'));
assert(splitVsHtml.includes('data-thumbnail-layout="split_vs"'));
assert(splitVsHtml.includes('data-vs-left="GPT-6.3"'));
assert(splitVsHtml.includes('data-vs-right="CLAUDE 4"'));
assert(splitVsHtml.includes('>VS<'));
assert(splitVsHtml.includes('SURPRISE UPSET'));
process.stdout.write(JSON.stringify({ok: true}));
"""
        res = subprocess.run(
            ["node", "-e", js],
            cwd=ROOT / "video-factory/remotion",
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertEqual({"ok": True}, json.loads(res.stdout))


class ServerHybridThumbnailTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.root = Path(self.tmp)
        self.server = load_server_module()

    def test_generate_thumbnail_hybrid_flow_fallback_and_regenerate_endpoint(self) -> None:
        job_dir = self.root / "job_aa11bb22"
        job_dir.mkdir()
        mp4 = job_dir / "output.mp4"
        mp4.write_bytes(b"fake-mp4")
        remotion_dir = self.root / "remotion"
        remotion_dir.mkdir()
        seen_renders = []

        def fake_sub(cmd, timeout_secs, **kwargs):
            out = Path(cmd[-1])
            out.write_bytes(FAKE_PNG + b"N" * 512)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        def fake_still(comp_id: str, out_path: Path, props_path: Path) -> bool:
            props = json.loads(props_path.read_text(encoding="utf-8"))
            seen_renders.append((comp_id, props))
            if comp_id == "TopicThumbnailStill":
                self.assertTrue((remotion_dir / "public" / props["background_image"]).is_file())
            out_path.write_bytes(FAKE_PNG + b"R" * 1024)
            return True

        art_calls = []

        def fake_art(prompt, **kwargs):
            art_calls.append((prompt, kwargs))
            return FAKE_PNG, "png", {"total_tokens": 50}

        meta_out: dict = {}
        with (
            patch.object(self.server, "REMOTION_DIR", remotion_dir),
            patch.object(self.server, "run_subprocess", side_effect=fake_sub),
            patch.object(self.server, "OPENROUTER_API_KEY", "sk-or-fixture"),
        ):
            out = self.server.generate_thumbnail(
                job_dir,
                mp4,
                "HOW LLMS WORK",
                "From Prompt to Output",
                topic="How LLMs Actually Work",
                frame_color="cyan",
                theme_palette="editorial-obsidian",
                presenter="TechHub",
                thumbnail_mode="ai_hybrid",
                meta_out=meta_out,
                remotion_still_fn=fake_still,
                art_fn=fake_art,
            )

        self.assertEqual(job_dir / "thumbnail.png", out)
        self.assertEqual(1, len(art_calls))
        self.assertEqual("TopicThumbnailStill", seen_renders[0][0])
        self.assertEqual("cyan", seen_renders[0][1]["frame_color"])
        self.assertEqual("TechHub", seen_renders[0][1]["eyebrow"])
        self.assertTrue((job_dir / "thumbnail_bg.png").is_file())
        self.assertTrue((job_dir / "thumbnail_meta.json").is_file())
        self.assertFalse((remotion_dir / "public" / "generated" / "job_aa11bb22_thumb").exists())
        self.assertEqual("ai_hybrid", meta_out["mode"])
        self.assertFalse(meta_out["fallback_used"])

        # Fallback to ThumbnailStill if AI art raises an error.
        seen_renders.clear()
        meta_fb: dict = {}
        with (
            patch.object(self.server, "REMOTION_DIR", remotion_dir),
            patch.object(self.server, "run_subprocess", side_effect=fake_sub),
            patch.object(self.server, "OPENROUTER_API_KEY", "sk-or-fixture"),
        ):
            out_fb = self.server.generate_thumbnail(
                job_dir,
                mp4,
                "HOW LLMS WORK",
                "From Prompt to Output",
                topic="How LLMs Actually Work",
                thumbnail_mode="ai_hybrid",
                meta_out=meta_fb,
                remotion_still_fn=fake_still,
                art_fn=Mock(side_effect=RuntimeError("provider_503")),
            )
        self.assertEqual(job_dir / "thumbnail.png", out_fb)
        self.assertEqual("ThumbnailStill", seen_renders[0][0])
        self.assertTrue(meta_fb["fallback_used"])
        self.assertEqual("remotion_template", meta_fb["mode"])

        # Regenerate endpoint helper with reuse_background=True skips art_fn and updates status.json.
        (job_dir / "status.json").write_text(json.dumps({
            "job_id": job_dir.name, "status": "completed", "stage": "finalize", "selected_output_path": "output.mp4",
        }), encoding="utf-8")
        (job_dir / "request.json").write_text(json.dumps({"topic": "How LLMs Actually Work", "frame_color": "cyan"}), encoding="utf-8")
        (job_dir / "seo.json").write_text(json.dumps({"thumbnail_text": "HOW LLMS WORK"}), encoding="utf-8")
        art_never = Mock(side_effect=AssertionError("reuse_background should skip art call"))
        with (
            patch.object(self.server, "DATA_DIR", self.root),
            patch.object(self.server, "REMOTION_DIR", remotion_dir),
            patch.object(self.server, "run_subprocess", side_effect=fake_sub),
            patch.object(self.server, "OPENROUTER_API_KEY", "sk-or-fixture"),
        ):
            regen = self.server._regenerate_job_thumbnail_locked(
                job_dir.name,
                SimpleNamespace(
                    title="LLM SECRETS",
                    subtitle=None,
                    custom_prompt=None,
                    mode=None,
                    model=None,
                    frame_color="emerald",
                    reuse_background=True,
                ),
                remotion_still_fn=fake_still,
                art_fn=art_never,
            )
        self.assertTrue(regen["ok"])
        self.assertTrue(regen["thumbnail_meta"]["background_reused"])
        self.assertEqual("LLM SECRETS", regen["thumbnail_meta"]["title"])
        updated_status = json.loads((job_dir / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(regen["thumbnail_sha256"], updated_status["thumbnail_sha256"])

        # Missing job returns 404 without creating a directory.
        with patch.object(self.server, "DATA_DIR", self.root):
            with self.assertRaises(self.server.HTTPException) as err404:
                self.server._regenerate_job_thumbnail_locked(
                    "job_99999999",
                    SimpleNamespace(title=None, subtitle=None, custom_prompt=None, mode=None, model=None, frame_color=None, reuse_background=False),
                )
        self.assertEqual(404, err404.exception.status_code)
        self.assertFalse((self.root / "job_99999999").exists())

    def test_wave1_thumbnail_archetypes_copy_hygiene_and_programmatic_fallback(self) -> None:
        from video_factory.stages import thumbnail as thumb_stage

        # Generic filler hooks are rejected and replaced with a subject-anchored hook.
        self.assertTrue(thumb_stage.is_generic_thumbnail_hook("SYSTEMS BREAKDOWN"))
        self.assertTrue(thumb_stage.is_generic_thumbnail_hook("Deep Dive"))
        self.assertFalse(thumb_stage.is_generic_thumbnail_hook("GPT-6.3 ASTRA"))

        hook, sub = self.server.select_thumbnail_copy(
            {"thumbnail_text": "SYSTEMS BREAKDOWN", "youtube_title": "GPT-6.3 Astra: Why Costs Just Dropped 10x"},
            {"title": "GPT-6.3 Astra: Architecture, Benchmarks, and Pricing Tradeoffs", "subtitle": "Overview"},
            "GPT-6.3 Astra release",
        )
        self.assertFalse(thumb_stage.is_generic_thumbnail_hook(hook))
        self.assertIn("GPT-6.3", hook)

        # Clipped subtitle trims trailing connector ("and", ",", ":").
        coerced = self.server.coerce_thumbnail_props(
            "GPT-6.3 ASTRA",
            "GPT-6.3 Astra: Architecture, Benchmarks, and Real-World Economics for Teams",
        )
        self.assertFalse(coerced["subtitle"].lower().endswith((" and", " or", " of", " for", ",", ":")))

        # Auto layout routing chooses split_vs for head-to-head and bold_banner for general public.
        self.assertEqual(
            "split_vs",
            thumb_stage.resolve_thumbnail_layout(
                "ai_hybrid",
                requested_mode="auto",
                request_category="head_to_head_comparison",
                entities=["GPT-6.3", "Claude 4"],
            ),
        )
        self.assertEqual(
            "bold_banner",
            thumb_stage.resolve_thumbnail_layout(
                "ai_hybrid",
                requested_mode="auto",
                audience_profile="general_public",
            ),
        )
        self.assertEqual(
            "ai_hybrid",
            thumb_stage.resolve_thumbnail_layout(
                "ai_hybrid",
                requested_mode="ai_hybrid",
                audience_profile="general_public",
            ),
        )

        # split_vs works cleanly without API key or AI art call; bold_banner degrades gracefully on art error.
        job_dir = self.root / "job_cc33dd44"
        job_dir.mkdir()
        mp4 = job_dir / "output.mp4"
        mp4.write_bytes(b"fake-mp4")
        remotion_dir = self.root / "remotion"
        remotion_dir.mkdir()
        seen_renders = []

        def fake_sub(cmd, timeout_secs, **kwargs):
            out = Path(cmd[-1])
            out.write_bytes(FAKE_PNG + b"N" * 256)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        def fake_still(comp_id: str, out_path: Path, props_path: Path) -> bool:
            seen_renders.append((comp_id, json.loads(props_path.read_text(encoding="utf-8"))))
            out_path.write_bytes(FAKE_PNG + b"R" * 512)
            return True

        meta_vs: dict = {}
        with (
            patch.object(self.server, "REMOTION_DIR", remotion_dir),
            patch.object(self.server, "run_subprocess", side_effect=fake_sub),
            patch.object(self.server, "OPENROUTER_API_KEY", ""),
        ):
            out_vs = self.server.generate_thumbnail(
                job_dir,
                mp4,
                "WHO WINS?",
                "",
                topic="GPT-6.3 vs Claude 4",
                thumbnail_mode="split_vs",
                entities=["GPT-6.3", "Claude 4"],
                banner_text="big upset!",
                meta_out=meta_vs,
                remotion_still_fn=fake_still,
            )
        self.assertEqual(job_dir / "thumbnail.png", out_vs)
        self.assertEqual("TopicThumbnailStill", seen_renders[-1][0])
        self.assertEqual("split_vs", seen_renders[-1][1]["layout"])
        self.assertEqual("GPT-6.3", seen_renders[-1][1]["left_label"])
        self.assertEqual("CLAUDE 4", seen_renders[-1][1]["right_label"])
        self.assertEqual("BIG UPSET!", seen_renders[-1][1]["banner_text"])
        self.assertEqual("", seen_renders[-1][1]["background_image"])
        self.assertFalse(meta_vs["fallback_used"])

        meta_bb: dict = {}
        with (
            patch.object(self.server, "REMOTION_DIR", remotion_dir),
            patch.object(self.server, "run_subprocess", side_effect=fake_sub),
            patch.object(self.server, "OPENROUTER_API_KEY", "sk-or-fixture"),
        ):
            out_bb = self.server.generate_thumbnail(
                job_dir,
                mp4,
                "GPT-6.3 ASTRA",
                "Real-World Limits",
                topic="GPT-6.3 Astra",
                thumbnail_mode="bold_banner",
                banner_text="10x cheaper!",
                badge_callout="new 2026",
                meta_out=meta_bb,
                remotion_still_fn=fake_still,
                art_fn=Mock(side_effect=RuntimeError("provider_timeout")),
            )
        self.assertEqual(job_dir / "thumbnail.png", out_bb)
        self.assertEqual("TopicThumbnailStill", seen_renders[-1][0])
        self.assertEqual("bold_banner", seen_renders[-1][1]["layout"])
        self.assertEqual("10X CHEAPER!", seen_renders[-1][1]["banner_text"])
        self.assertEqual("NEW 2026", seen_renders[-1][1]["badge_callout"])
        self.assertEqual("", seen_renders[-1][1]["background_image"])
        self.assertFalse(meta_bb["fallback_used"])
        self.assertIn("RuntimeError", meta_bb.get("art_fallback", ""))

        # Bridge and videojob accept bold_banner and split_vs without dropping hash parity for defaults.
        vj_spec = importlib.util.spec_from_file_location("videojob_wave1_test", ROOT / "scripts/videojob.py")
        assert vj_spec is not None and vj_spec.loader is not None
        videojob = importlib.util.module_from_spec(vj_spec)
        vj_spec.loader.exec_module(videojob)
        n8n_bridge = load_bridge_module("n8n_bridge_wave1_test")
        self.assertEqual("bold_banner", videojob._validated_brief({"thumbnail_mode": "bold_banner"})["thumbnail_mode"])
        self.assertEqual("split_vs", videojob._validated_brief({"thumbnail_mode": "split_vs"})["thumbnail_mode"])
        self.assertEqual("", videojob._canonical_reuse_brief({"thumbnail_mode": "auto"})["thumbnail_mode"])
        cmd = n8n_bridge._build_videojob_start({"topic": "GPT-6.3 vs Claude 4", "thumbnail_mode": "split_vs"})
        self.assertIn("--brief-json", cmd)
        self.assertEqual("split_vs", json.loads(cmd[cmd.index("--brief-json") + 1])["thumbnail_mode"])


class OperatorApprovedPrivateUploadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.data_root = Path(self.tmp)
        self.job_dir = self.data_root / "job_1234abcd"
        self.job_dir.mkdir()
        self.video = self.job_dir / "output_youtube.mp4"
        self.video.write_bytes(b"0123456789MP4DATA")
        self.thumb = self.job_dir / "thumbnail.png"
        self.thumb.write_bytes(FAKE_PNG)
        self.srt = self.job_dir / "subtitles.srt"
        self.srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nHello.\n", encoding="utf-8")
        (self.job_dir / "status.json").write_text(json.dumps({
            "job_id": self.job_dir.name,
            "status": "completed",
            "youtube_output_path": "/app/data/job_1234abcd/output_youtube.mp4",
            "seo": {
                "youtube_title": "Generated Title",
                "youtube_description": "Generated Desc",
                "youtube_tags": ["ai", "tech"],
            },
        }), encoding="utf-8")
        (self.job_dir / "delivery.json").write_text(json.dumps({
            "schema_version": 1,
            "youtube": {"status": "disabled", "video_id": None},
        }), encoding="utf-8")
        (self.job_dir / "upload_qc.json").write_text(json.dumps({
            "schema_version": 1, "status": "blocked", "upload_eligible": False, "reason": "qualification_not_approved",
        }), encoding="utf-8")
        self.uploader = load_uploader()
        self.bridge = load_bridge_module("n8n_bridge_operator_test")
        self.bridge.VIDEO_FACTORY_DATA_ROOT = str(self.data_root)

    def test_operator_approved_private_upload_succeeds_with_edited_metadata_and_attachments(self) -> None:
        # Bridge accepts operator_approved=True for completed private job with edited metadata.
        cmd, env = self.bridge._build_youtube_upload({
            "job_id": self.job_dir.name,
            "privacy_status": "private",
            "operator_approved": True,
            "title": "Edited Operator Title",
            "description": "Custom edited description",
            "tags": "llm,architecture",
            "category_id": "27",
            "upload_thumbnail": True,
            "upload_captions": True,
            "caption_language": "en",
            "caption_name": "English",
        })
        self.assertIn("--operator-approved-private", cmd)
        self.assertEqual("Edited Operator Title", cmd[cmd.index("--title") + 1])
        self.assertEqual("Custom edited description", cmd[cmd.index("--description") + 1])
        self.assertEqual("llm,architecture", cmd[cmd.index("--tags") + 1])
        self.assertEqual("27", cmd[cmd.index("--category-id") + 1])
        self.assertEqual(str(self.thumb), cmd[cmd.index("--thumbnail") + 1])
        self.assertEqual(str(self.srt), cmd[cmd.index("--captions") + 1])

        # Without operator_approved, bridge still fails closed with 409 QC block.
        with self.assertRaises(self.bridge.BridgeRequestError) as blocked:
            self.bridge._build_youtube_upload({"job_id": self.job_dir.name, "privacy_status": "private"})
        self.assertEqual(409, blocked.exception.status_code)

        # Bridge rejects operator_approved without job_id, non-private, or oversized fields.
        with self.assertRaises(self.bridge.BridgeRequestError):
            self.bridge._build_youtube_upload({"file": str(self.video), "title": "Direct", "operator_approved": True})
        with self.assertRaisesRegex(ValueError, "private"):
            self.bridge._build_youtube_upload({"job_id": self.job_dir.name, "privacy_status": "public", "operator_approved": True})
        with self.assertRaises(self.bridge.BridgeRequestError):
            self.bridge._build_youtube_upload({"job_id": self.job_dir.name, "operator_approved": True, "title": "x" * 101})

        # Uploader executes private upload + thumbnail + captions under operator_approved_private=True
        # even with the REAL empty QUALIFIED_PROFILES!
        metadata = {
            "snippet": {"title": "Edited Operator Title", "description": "Custom edited description", "categoryId": "27", "tags": ["llm", "architecture"]},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
        }
        calls = []

        def fake_yt(url, *, method, token, data=None, headers=None, timeout_secs=120):
            calls.append((method, url))
            if method == "GET":
                return 200, {"items": [{"id": "UC-test-channel"}]}, {}
            if "thumbnails/set" in url:
                return 200, {"items": [{}]}, {}
            if "/youtube/v3/captions" in url:
                return 200, {"id": "cap-op-1"}, {}
            if method == "POST":
                return 200, {}, {"location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=op-sess"}
            return 200, {"id": "yt-priv-123"}, {}

        with patch.object(self.uploader, "youtube_request", side_effect=fake_yt):
            result = self.uploader.upload_video(
                self.job_dir,
                self.video,
                metadata,
                lambda: "oauth-token",
                operator_approved_private=True,
                thumbnail_path=self.thumb,
                captions_path=self.srt,
            )

        self.assertEqual("yt-priv-123", result["video_id"])
        self.assertEqual("private", result["privacy_status"])
        self.assertEqual("uploaded", result["attachments"]["thumbnail"]["status"])
        self.assertEqual("uploaded", result["attachments"]["captions"]["status"])
        saved = json.loads((self.job_dir / "delivery.json").read_text(encoding="utf-8"))["youtube"]
        self.assertEqual("operator_private_review", saved["approval_mode"])
        self.assertEqual("yt-priv-123", saved["video_id"])

    def test_operator_approved_private_enforces_private_only_and_detects_mid_upload_tampering(self) -> None:
        # Non-private rejected immediately before OAuth/network.
        public_meta = {"snippet": {"title": "Bad"}, "status": {"privacyStatus": "public"}}
        with patch.object(self.uploader, "youtube_request") as yt_mock:
            with self.assertRaises(self.uploader.UploadError) as err:
                self.uploader.upload_video(self.job_dir, self.video, public_meta, lambda: "tok", operator_approved_private=True)
            yt_mock.assert_not_called()
        self.assertEqual(400, err.exception.status_code)

        # Media mutation after session init aborts before uploading media bytes.
        priv_meta = {"snippet": {"title": "OK"}, "status": {"privacyStatus": "private"}}
        seen = []

        def tamper_after_init(url, *, method, token, data=None, headers=None, timeout_secs=120):
            seen.append(method)
            if method == "GET":
                return 200, {"items": [{"id": "UC-chan"}]}, {}
            if method == "POST":
                self.video.write_bytes(b"TAMPERED-BYTES")
                return 200, {}, {"location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=op-sess"}
            raise AssertionError("PUT must never run after tampering")

        with patch.object(self.uploader, "youtube_request", side_effect=tamper_after_init):
            with self.assertRaises(self.uploader.UploadError) as err2:
                self.uploader.upload_video(self.job_dir, self.video, priv_meta, lambda: "tok", operator_approved_private=True)
        self.assertEqual(["GET", "POST"], seen)
        self.assertEqual("blocked_qc", err2.exception.state)

        # CLI dry-run with --operator-approved-private reports truthful qc + operator_upload_ready.
        res = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/youtube-upload"),
                "--file", str(self.video),
                "--job-dir", str(self.job_dir),
                "--title", "Edited Title",
                "--thumbnail", str(self.thumb),
                "--operator-approved-private",
                "--dry-run",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1", "YOUTUBE_UPLOAD_ALLOWED_DIRS": self.tmp},
        )
        self.assertEqual(0, res.returncode, res.stderr)
        dry = json.loads(res.stdout)
        self.assertEqual("dry_run", dry["status"])
        self.assertEqual("operator_private_review", dry["approval_mode"])
        self.assertTrue(dry["operator_upload_ready"])
        self.assertFalse(dry["upload_eligible"])


class StudioEditableUploadAndThumbnailRegenTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.root = Path(self.tmp)
        self.studio = _load_studio()
        self.defaults_path = self.root / "state" / "defaults.json"
        self.data_root = self.root / "data"
        self.data_root.mkdir()
        self.token = "studio-bridge-secret"
        self.store = self.studio.DefaultsStore(self.defaults_path)
        self.reader = self.studio.JobReader(self.data_root)
        self.httpd = self.studio.create_server(
            "127.0.0.1",
            0,
            defaults_store=self.store,
            job_reader=self.reader,
            bridge_token=self.token,
            ui_enabled=True,
            video_factory_url="http://127.0.0.1:50090",
            upload_webhook_url="http://127.0.0.1:5678/webhook/video-factory-upload",
        )
        self.port = self.httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.csrf_headers = {"Content-Type": "application/json", "X-Video-Factory-Studio": "1"}
        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

        self.job_dir = self.data_root / "job_55aa66bb"
        self.job_dir.mkdir()
        (self.job_dir / "output.mp4").write_bytes(b"MP4")
        (self.job_dir / "thumbnail.png").write_bytes(FAKE_PNG)
        (self.job_dir / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")
        (self.job_dir / "status.json").write_text(json.dumps({
            "job_id": "job_55aa66bb", "status": "completed", "stage": "finalize", "thumbnail_sha256": "abc123",
        }), encoding="utf-8")
        (self.job_dir / "seo.json").write_text(json.dumps({
            "youtube_title": "Original SEO", "youtube_description": "Original Desc", "youtube_tags": ["ai"],
            "thumbnail_text": "HOW LLMS WORK", "thumbnail_visual_prompt": "Glowing 3D prism",
        }), encoding="utf-8")
        (self.job_dir / "thumbnail_meta.json").write_text(json.dumps({
            "mode": "ai_hybrid", "model": "google/gemini-3.1-flash-image", "title": "HOW LLMS WORK", "size_bytes": 512000,
        }), encoding="utf-8")

    @unittest.skipUnless(shutil.which("node"), "Node required for JS syntax verification")
    def test_embedded_studio_javascript_parses_cleanly(self) -> None:
        match = re.search(r"<script>(.*)</script>", self.studio.STUDIO_HTML, re.S)
        self.assertIsNotNone(match)
        js_file = self.root / "studio_check.js"
        js_file.write_text(match.group(1), encoding="utf-8")
        res = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True, timeout=10)
        self.assertEqual(0, res.returncode, res.stderr)

    def test_studio_editable_upload_and_thumbnail_regenerate_routes(self) -> None:
        # Detail includes thumbnail_meta and thumbnail_visual_prompt.
        code, _, raw = _http_request(f"{self.base_url}/api/jobs/job_55aa66bb")
        self.assertEqual(200, code)
        job = json.loads(raw)["job"]
        self.assertEqual("ai_hybrid", job["thumbnail_meta"]["mode"])
        self.assertEqual("Glowing 3D prism", job["seo"]["thumbnail_visual_prompt"])

        # Non-private upload rejected cleanly.
        bad_code, _, bad_raw = _http_request(
            f"{self.base_url}/api/jobs/job_55aa66bb/upload",
            method="POST",
            headers=self.csrf_headers,
            body=json.dumps({"confirm": True, "privacy_status": "public", "title": "Oops"}).encode("utf-8"),
        )
        self.assertEqual(400, bad_code)
        self.assertEqual("private_upload_only", json.loads(bad_raw)["error"])

        # Editable private upload forwards operator_approved=True and edited options to n8n webhook.
        captured = []

        def fake_urlopen(req, timeout=10):
            captured.append((req.full_url, dict(req.header_items()), json.loads(req.data.decode("utf-8"))))
            if req.full_url.endswith("/video-factory-upload"):
                body = json.dumps({"ok": True, "video_id": "yt-999", "url": "https://www.youtube.com/watch?v=yt-999"}).encode("utf-8")
            else:
                body = json.dumps({"ok": True, "job_id": "job_55aa66bb", "thumbnail_sha256": "newsha", "thumbnail_size_bytes": 420000}).encode("utf-8")
            return type("Resp", (), {
                "status": 200,
                "read": lambda self: body,
                "__enter__": lambda self: self,
                "__exit__": lambda self, *a: False,
            })()

        with patch.object(self.studio.urllib.request, "urlopen", side_effect=fake_urlopen):
            ucode, _, uraw = _http_request(
                f"{self.base_url}/api/jobs/job_55aa66bb/upload",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({
                    "confirm": True,
                    "privacy_status": "private",
                    "title": "My Edited Title",
                    "description": "My Edited Desc\n00:00 Intro",
                    "tags": "llm, transformers",
                    "category_id": "27",
                    "upload_thumbnail": True,
                    "upload_captions": False,
                    "made_for_kids": False,
                    "dry_run": False,
                }).encode("utf-8"),
            )
            self.assertEqual(200, ucode, uraw)
            self.assertEqual("yt-999", json.loads(uraw)["video_id"])

            rcode, _, rraw = _http_request(
                f"{self.base_url}/api/jobs/job_55aa66bb/thumbnail/regenerate",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({
                    "title": "INSIDE LLMS",
                    "custom_prompt": "Glowing neon neural lattice",
                    "mode": "ai_hybrid",
                    "frame_color": "cyan",
                    "reuse_background": False,
                }).encode("utf-8"),
            )
            self.assertEqual(200, rcode, rraw)
            self.assertEqual("newsha", json.loads(rraw)["thumbnail_sha256"])

        upload_url, upload_hdrs, upload_body = captured[0]
        self.assertTrue(upload_url.endswith("/video-factory-upload"))
        self.assertIs(True, upload_body["operator_approved"])
        self.assertEqual("private", upload_body["privacy_status"])
        self.assertEqual("My Edited Title", upload_body["title"])
        self.assertEqual("llm,transformers", upload_body["tags"])
        self.assertEqual("27", upload_body["category_id"])
        self.assertIs(False, upload_body["upload_captions"])
        self.assertFalse(any(k.lower() == "x-n8n-bridge-token" for k in upload_hdrs))

        regen_url, regen_hdrs, regen_body = captured[1]
        self.assertTrue(regen_url.endswith("/jobs/job_55aa66bb/thumbnail/regenerate"))
        self.assertEqual("INSIDE LLMS", regen_body["title"])
        self.assertEqual("Glowing neon neural lattice", regen_body["custom_prompt"])
        self.assertEqual(self.token, {k.lower(): v for k, v in regen_hdrs.items()}.get("x-n8n-bridge-token"))

        # Thumbnail regeneration enforces CSRF.
        csrf_code, _, _ = _http_request(
            f"{self.base_url}/api/jobs/job_55aa66bb/thumbnail/regenerate",
            method="POST",
            headers={"Content-Type": "application/json"},
            body=b"{}",
        )
        self.assertEqual(403, csrf_code)

        # Partial attachment failure preserves video_id/url/attachments through Studio upload route,
        # and the embedded UI refreshes the job when data.video_id is present on a non-OK response.
        partial_payload = json.dumps({
            "ok": False,
            "status": "attachment_failed",
            "status_code": 403,
            "video_id": "yt-partial-1",
            "url": "https://www.youtube.com/watch?v=yt-partial-1",
            "attachments": {
                "thumbnail": {"status": "failed", "reason": "forbidden"},
                "captions": {"status": "uploaded"},
            },
            "error": "Thumbnail upload failed after video upload: channel lacks custom thumbnail permission",
        }).encode("utf-8")

        def fake_partial_err(req, timeout=10):
            raise self.studio.urllib.error.HTTPError(
                req.full_url, 403, "Forbidden", {}, io.BytesIO(partial_payload)
            )

        with patch.object(self.studio.urllib.request, "urlopen", side_effect=fake_partial_err):
            pcode, _, praw = _http_request(
                f"{self.base_url}/api/jobs/job_55aa66bb/upload",
                method="POST",
                headers=self.csrf_headers,
                body=json.dumps({"confirm": True, "privacy_status": "private", "title": "My Edited Title"}).encode("utf-8"),
            )
        self.assertEqual(403, pcode)
        pdata = json.loads(praw)
        self.assertEqual("yt-partial-1", pdata["video_id"])
        self.assertEqual("uploaded", pdata["attachments"]["captions"]["status"])
        self.assertIn("if (data.video_id)", self.studio.STUDIO_HTML)
        self.assertIn("await selectJob(selectedJobId, false);", self.studio.STUDIO_HTML)

    @unittest.skipUnless(shutil.which("node"), "Node required to evaluate n8n upload workflow expressions")
    def test_upload_workflow_forwards_operator_approved_and_editable_metadata(self) -> None:
        wf = json.loads((ROOT / "workflows/video-factory-upload-approved.json").read_text(encoding="utf-8"))
        nodes = {n["name"]: n for n in wf["nodes"]}
        assignments = nodes["Validate Upload Request"]["parameters"]["assignments"]["assignments"]
        upload_expr = nodes["Upload to YouTube"]["parameters"]["jsonBody"]
        js = """
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
function evalExpr(val, json) {
  if (typeof val !== 'string' || !val.startsWith('={{')) return val;
  return Function('$json', 'return (' + val.slice(3, -2) + ')')(json);
}
function run(body) {
  const out = {};
  const trigger = { headers: { 'content-type': 'application/json', 'x-video-factory-studio': '1' }, body };
  for (const a of input.assignments) out[a.name] = evalExpr(a.value, trigger);
  const uploadBody = JSON.parse(evalExpr(input.uploadExpr, out));
  return { validated: out, uploadBody };
}
const edited = run({
  job_id: 'job_11223344',
  confirm: true,
  operator_approved: true,
  title: 'Custom Title',
  description: 'Custom Desc',
  tags: ['ai', 'youtube'],
  category_id: '27',
  upload_thumbnail: true,
  upload_captions: false,
  made_for_kids: false,
  dry_run: false,
});
const minimal = run({ job_id: 'job_11223344', confirm: true });
process.stdout.write(JSON.stringify({ edited, minimal }));
"""
        res = subprocess.run(
            ["node", "-e", js],
            input=json.dumps({"assignments": assignments, "uploadExpr": upload_expr}),
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        out = json.loads(res.stdout)
        ed = out["edited"]["uploadBody"]
        self.assertIs(True, ed["operator_approved"])
        self.assertEqual("private", ed["privacy_status"])
        self.assertEqual("Custom Title", ed["title"])
        self.assertEqual("Custom Desc", ed["description"])
        self.assertEqual("ai,youtube", ed["tags"])
        self.assertEqual("27", ed["category_id"])
        self.assertIs(False, ed["upload_captions"])

        mn = out["minimal"]["uploadBody"]
        self.assertIs(False, mn["operator_approved"])
        self.assertNotIn("title", mn)
        self.assertNotIn("description", mn)
        self.assertNotIn("tags", mn)

    @unittest.skipUnless(shutil.which("node"), "Node required to evaluate n8n upload workflow expressions")
    def test_upload_workflow_classifies_oauth_refresh_and_node_errors_without_leaking_secrets(self) -> None:
        wf = json.loads((ROOT / "workflows/video-factory-upload-approved.json").read_text(encoding="utf-8"))
        nodes = {n["name"]: n for n in wf["nodes"]}
        respond_params = nodes["Respond Upload Result"]["parameters"]
        body_expr = respond_params["responseBody"]
        code_expr = respond_params["options"]["responseCode"]
        js = """
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
function evalExpr(val, json) {
  return Function('$json', 'return (' + val.slice(3, -2) + ')')(json);
}
function run(json) {
  return {
    code: evalExpr(input.codeExpr, json),
    body: JSON.parse(evalExpr(input.bodyExpr, json)),
  };
}
const oauthErr = run({
  error: {
    name: 'NodeApiError',
    message: 'The provided authorization grant (e.g., authorization code, resource owner credentials) or refresh token is invalid, expired, revoked, secret=Bearer_LEAK_123',
  }
});
const timeoutErr = run({
  error: { name: 'NodeOperationError', message: 'ETIMEDOUT waiting on socket' }
});
const bridge403 = run({
  statusCode: 403,
  body: { ok: false, video_id: 'yt-1', error: 'Thumbnail upload failed' }
});
process.stdout.write(JSON.stringify({ oauthErr, timeoutErr, bridge403 }));
"""
        res = subprocess.run(
            ["node", "-e", js],
            input=json.dumps({"bodyExpr": body_expr, "codeExpr": code_expr}),
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        out = json.loads(res.stdout)
        self.assertEqual(401, out["oauthErr"]["code"])
        self.assertEqual("youtube_oauth_expired", out["oauthErr"]["body"]["error_code"])
        self.assertIn("Reconnect", out["oauthErr"]["body"]["error"])
        self.assertNotIn("Bearer_LEAK_123", json.dumps(out["oauthErr"]))

        self.assertEqual(504, out["timeoutErr"]["code"])
        self.assertEqual("upload_timeout", out["timeoutErr"]["body"]["error_code"])

        self.assertEqual(403, out["bridge403"]["code"])
        self.assertEqual("yt-1", out["bridge403"]["body"]["video_id"])


if __name__ == "__main__":
    unittest.main()
