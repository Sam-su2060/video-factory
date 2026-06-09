# Video Pacing SEO Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce section transition padding by 40%, keep OpenAI `tts-1-hd` with the `onyx` deep male voice, and auto-generate SEO metadata that n8n uses for unlisted/private YouTube uploads.

**Architecture:** The video factory will generate SEO metadata from the final script payload and write it to `seo.json` beside `props.json` and `status.json`. The `videojob` CLI will include SEO metadata in completed run results so the existing n8n workflow can pass title, description, and tags directly to the YouTube upload bridge. The workflow remains preview-safe by defaulting to `unlisted` unless the operator selects `private`.

**Tech Stack:** Python video-factory FastAPI service, Python `videojob` CLI, n8n workflow JSON, existing YouTube upload bridge, Python unittest.

---

### Task 1: Pacing Constants

**Files:**
- Modify: `video-factory/overrides/server.py`
- Modify: `video-factory/build/server.py`
- Test: `tests/test_video_style_server.py`

- [ ] Add a test that asserts `SECTION_AUDIO_LEAD_IN_SECONDS == 0.21` and `SECTION_VISUAL_TAIL_SECONDS == 0.33`.
- [ ] Run the focused test and verify it fails with the current `0.35` and `0.55` values.
- [ ] Change both server copies to `0.21` and `0.33`.
- [ ] Run the focused test and verify it passes.

### Task 2: SEO Metadata Generation

**Files:**
- Modify: `video-factory/overrides/server.py`
- Modify: `video-factory/build/server.py`
- Test: `tests/test_video_style_server.py`

- [ ] Add tests for deterministic SEO metadata built from title, subtitle, topic, and sections.
- [ ] Verify the tests fail before `_build_seo_metadata()` exists.
- [ ] Implement `_build_seo_metadata()` with `youtube_title`, `youtube_description`, `youtube_tags`, `hashtags`, `chapters`, `pinned_comment`, `thumbnail_text`, and `search_keywords`.
- [ ] Write `seo.json` during `run_pipeline()` and include `seo` in final status.
- [ ] Run focused tests and the full suite.

### Task 3: CLI And Workflow Integration

**Files:**
- Modify: `scripts/videojob.py`
- Modify: `workflows/video-factory-run-and-preview.json`
- Test: `tests/test_videojob_wait_limits.py`
- Test: `tests/test_youtube_upload_workflow.py`

- [ ] Add a test that `_emit_wait_result()` includes `seo` from completed status.
- [ ] Add workflow tests that verify `Upload to YouTube` uses SEO metadata before manual defaults.
- [ ] Update `videojob.py` to emit `seo`.
- [ ] Update the n8n workflow upload body to use generated SEO title, description, and tags, with privacy defaulting to `unlisted`.
- [ ] Run focused tests and the full suite.

### Task 4: Deploy And Verify

**Files:**
- Deploy: `/var/lib/video-factory/overrides/server.py`
- Update: `HANDOFF.md`
- Update: `VIDEO_FACTORY_HANDOFF.md`

- [ ] Compile server files with a temporary pycache prefix.
- [ ] Copy the override to `/var/lib/video-factory/overrides/server.py` and restart `video-factory.service`.
- [ ] Verify `/health` returns `{"status":"ok"}`.
- [ ] Run a short render or inspect a new job status to confirm `seo` is present and TTS remains `openai` / `tts-1-hd`.
- [ ] Update rolling handoff files with deployed behavior and any caveats.

Self-review: This plan covers the requested pacing change, voice confirmation, automatic context-aligned SEO metadata, and unlisted/private-safe upload behavior. No placeholders remain. Function and field names are consistent across server, CLI, and workflow tasks.
