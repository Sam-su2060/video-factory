# Video Factory Pipeline Optimizations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden video-factory output quality for broad technical videos by enforcing duration, command correctness, visual intent, audio normalization, and runtime deployment sync.

**Architecture:** Keep the current single-file Python server pipeline and Remotion composition. Add deterministic helper functions around script normalization, request metadata, TTS audio preparation, and compression so LLM output is constrained before expensive render work starts.

**Tech Stack:** Python 3, FastAPI, OpenAI Python client, ffmpeg/ffprobe, Remotion, unittest.

---

## File Structure

- Modify `video-factory/overrides/server.py`: source of runtime pipeline helpers and API behavior.
- Modify `video-factory/build/server.py`: keep build source synced with override source.
- Modify `tests/test_video_style_server.py`: add unit coverage for duration budgeting, command cleanup, diagram auto-enable, and prompt constraints.
- Modify `/var/lib/video-factory/overrides/server.py`: deployed mount source after repo tests pass.

## Task 1: Duration Budgeting And Prompt Constraints

**Files:**
- Modify: `video-factory/overrides/server.py`
- Test: `tests/test_video_style_server.py`

- [ ] Add tests asserting a 3-minute video caps section count and trims verbose narration.
- [ ] Run `python3 -m unittest tests.test_video_style_server.VideoStyleServerTest.test_duration_budget_trims_verbose_sections tests.test_video_style_server.VideoStyleServerTest.test_build_prompt_contains_hard_duration_budget -v` and confirm the new tests fail before implementation.
- [ ] Add helpers: `_target_section_count()`, `_target_narration_seconds()`, `_max_words_for_section()`, `_trim_text_to_word_budget()`, and `_fit_sections_to_duration_budget()`.
- [ ] Update `build_prompt()` to request realistic section count, narration word budget, and hard duration compliance.
- [ ] Call `_fit_sections_to_duration_budget()` from `normalize_sections()` before visual balancing.
- [ ] Re-run the targeted tests and confirm they pass.

## Task 2: Command Validation And Cleanup

**Files:**
- Modify: `video-factory/overrides/server.py`
- Test: `tests/test_video_style_server.py`

- [ ] Add tests for fixing `git add.`, bad dotfiles alias spacing, `feat:add`, trailing `rg` punctuation, and dropping fake or GUI-only commands.
- [ ] Run the targeted command cleanup test and confirm it fails before implementation.
- [ ] Add `_normalize_command()` and use it inside `_sanitize_command_list()`.
- [ ] Re-run the targeted test and confirm it passes.

## Task 3: Diagram Auto-Enable

**Files:**
- Modify: `video-factory/overrides/server.py`
- Test: `tests/test_video_style_server.py`

- [ ] Add tests for `should_render_drawio_diagrams()` returning true when request metadata includes diagram/architecture/workflow/before-after language even if `render_drawio_diagrams` is false.
- [ ] Run the targeted test and confirm it fails before implementation.
- [ ] Add `_topic_requests_diagrams()` and update `should_render_drawio_diagrams()` to inspect request topic text plus explicit boolean flag.
- [ ] Re-run the targeted test and confirm it passes.

## Task 4: Audio Normalization And Compression Bitrate

**Files:**
- Modify: `video-factory/overrides/server.py`
- Test: `tests/test_video_style_server.py`

- [ ] Add source-level tests asserting ffmpeg loudnorm configuration exists and delivery AAC bitrate is `128k`.
- [ ] Run the targeted tests and confirm they fail before implementation.
- [ ] Add `normalize_audio_loudness()` using ffmpeg `loudnorm=I=-14:TP=-1:LRA=11` with safe temp-file replacement.
- [ ] Call `normalize_audio_loudness(audio_path)` immediately after `synthesize_speech()` and before copying audio into Remotion public assets.
- [ ] Change `compress_video()` pass-two audio bitrate from `96k` to `128k`.
- [ ] Re-run the targeted tests and confirm they pass.

## Task 5: Sync Build Source And Run Verification

**Files:**
- Modify: `video-factory/build/server.py`

- [ ] Copy the verified override source to `video-factory/build/server.py`.
- [ ] Run `python3 -m py_compile video-factory/overrides/server.py video-factory/build/server.py`.
- [ ] Run `python3 -m unittest tests.test_video_style_server tests.test_video_factory_branding tests.test_remotion_visual_contract`.
- [ ] Review `git diff` for accidental broad changes.

## Task 6: Deploy Runtime Override And Restart

**Files:**
- Modify: `/var/lib/video-factory/overrides/server.py`

- [ ] Copy `video-factory/overrides/server.py` to `/var/lib/video-factory/overrides/server.py` preserving ownership/permissions as needed.
- [ ] Restart `video-factory.service`.
- [ ] Verify `curl -fsS http://127.0.0.1:50090/health` returns `{"status":"ok"}`.
- [ ] Verify deployed source contains `OPENAI_API_KEY`, `loudnorm=I=-14:TP=-1:LRA=11`, and `128k` AAC markers.

## Task 7: Memory And Handoff Updates

**Files:**
- Modify: `HANDOFF.md`
- Modify: `VIDEO_FACTORY_HANDOFF.md`

- [ ] Update handoff state with deployed optimization status and note that OpenAI TTS activates when BWS supplies `OPENAI_API_KEY`.
- [ ] Keep entries short and do not store secrets.

## Self-Review

- Spec coverage: duration, TTS readiness, audio loudness, command validation, diagram auto-enable, visual variety preservation, repo/runtime deployment, and tests are covered.
- Completeness scan: no incomplete implementation steps remain.
- Type consistency: helper names and test targets are consistent across tasks.
