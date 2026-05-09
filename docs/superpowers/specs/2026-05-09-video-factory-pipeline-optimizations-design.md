# Video Factory Pipeline Optimizations Design

## Scope

Harden the existing video-factory pipeline for broad technical content, including tech, AI, SRE, DevOps, sysadmin, and automation videos. Keep the current `server.py` pipeline and Remotion composition architecture. Add deterministic guardrails around LLM output and media processing rather than replacing the renderer or script provider.

## Goals

- Honor requested duration more closely by budgeting section count, section text length, and measured narration duration before render.
- Improve narration delivery by enabling OpenAI TTS when `OPENAI_API_KEY` is later supplied through BWS, while keeping edge-tts fallback.
- Normalize final audio to YouTube-friendly loudness (`-14 LUFS`, true peak `-1 dBTP`) and keep delivery audio at least `128k` AAC.
- Prevent common command examples from being visibly wrong in technical videos.
- Auto-enable diagram generation when prompts explicitly request diagrams, workflows, architecture, or before/after comparisons.
- Preserve visual variety across sections without forcing one domain-specific style.
- Sync verified repo changes to the deployed runtime override and restart the service after verification.

## Non-Goals

- No OpenAI API key or secret changes in the repository; BWS will provide the key later.
- No wholesale Remotion redesign.
- No new external service dependency beyond the already-added OpenAI client and existing ffmpeg tooling.
- No domain-specific prompt hardcoding that would make non-SRE videos worse.

## Approach

Implement small helper functions in `video-factory/overrides/server.py`, then sync to `video-factory/build/server.py`:

- Duration helpers compute a target narration budget from `duration_minutes`, cap generated section count, cap per-section words, and trim verbose sections before TTS when the LLM exceeds budget.
- Command helpers fix high-confidence syntax mistakes and drop commands that are likely placeholders or GUI-only pseudo-commands.
- Diagram request detection inspects the topic/request text and enables draw.io generation when the user explicitly asks for diagrams or architecture visuals. The current API default remains compatible: existing requests that do not mention diagrams keep `render_drawio_diagrams` disabled unless they pass it explicitly.
- Audio normalization runs ffmpeg `loudnorm` on synthesized per-section audio before copying to Remotion public assets, so render and compression both use normalized audio.
- Compression keeps AAC at `128k` and preserves the existing two-pass/fallback strategy.

## Testing

- Add unit tests in `tests/test_video_style_server.py` for duration trimming, command cleanup, diagram auto-enable, and prompt budget language.
- Run the existing video-factory test files and `python3 -m py_compile` for both server files.
- Verify live `/health` and deployed override markers after syncing runtime files.

## Deployment

After tests pass, copy the verified repo override to `/var/lib/video-factory/overrides/server.py`, restart `video-factory.service`, and verify `/health`. The service will keep using edge-tts until BWS provides `OPENAI_API_KEY`, then OpenAI TTS will activate without another code change.
