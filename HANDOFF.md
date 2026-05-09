# Handoff

## Current Focus

- OpenRouter-only n8n video workflow is active and rendering end-to-end.
- This repository is now the only active workspace for n8n workflows, bridge code, video-factory overrides, and job data.
- Diagram bridge deployment issue is fixed: `n8n-bridge` now points at the maintained repo renderer and the renderer emits fallback SVG when the desktop draw.io CLI is unavailable.
- Next quality target is a hybrid professional tech-video style: cinematic architecture, hands-on terminal/config/code proof, and data/table scenes when the prompt asks for business impact.

## Current Status

- **video-factory.service**: active (running) on port 127.0.0.1:50090
- **n8n.service**: active (running) on port 127.0.0.1:5678 (external https://clawsrv.tail6629b1.ts.net:51443)
- **n8n-bridge.service**: active (running) on port 127.0.0.1:50092
- Runtime script generation is **OpenRouter-only** — all OpenCode-Go model references removed from code.
- `edge_tts` installed in rebuilt `localhost/video-factory:latest` image; jobs complete through audio, polish, diagram, render, compress, finalize.
- n8n workflow templates in `workflows/` include retry-on-fail, explicit HTTP safety options, and operator-facing error hints.
- Latest generated showcase video (AI-assisted SRE Incident Response) completed successfully with edge-tts, 5 sections, comparison/table props preserved, and 160.66s duration; exact job details are in `VIDEO_FACTORY_HANDOFF.md`.
- Temporary Tailscale-bound preview server is running on `100.103.3.101:58091`; preview URL is `http://100.103.3.101:58091/output.mp4`.
- Video-factory directory structure:
  - `video-factory/build/` — build context (Dockerfile, remotion/, requirements.txt)
  - `video-factory/overrides/` — runtime overrides (server.py, Root.tsx, AgentSkillsVideo.tsx)
  - `video-factory/data/` — job outputs
- Script model: `openai/gpt-4o-mini` via **OpenRouter** (NOT OpenCode-Go)
- TTS provider: OpenAI TTS is code-ready and will activate when BWS supplies `OPENAI_API_KEY`; edge-tts remains fallback/current path until then.
- Deleted legacy workspaces must not be used as a source or mirror.
- Agent communication convention updated: clearly mention tools and Superpowers skills used in progress updates, and add a concise `Tools/Skills Used` line to final summaries for non-trivial work.
- TTS command pronunciation fix deployed: narration audio summarizes full inline/plain/single-quoted shell commands for TTS, uses clearer standalone labels such as "Kubernetes CLI" and "systemd journal", and leaves on-screen terminal commands unchanged.
- Visual review fixes deployed: removed hardcoded concept-panel design note, removed section-to-section divider cards, strengthened requested visual-mode balancing, and preserved structured `comparison_items`, `table_headers`, and `table_rows` into final Remotion props.

### Quality Upgrades (Deployed & Validated)

**Narration Polish Pass** (`_polish_narration()` in server.py):
- Whole-script review via OpenRouter after section normalization, before audio synthesis
- Anti-repetition rules added to `build_prompt()`: section opener variety, transitions, whole-script coherence
- Validated with a prior 7-section render: all unique openers (CI/CD, A, Transitioning, Throughout, In, To, Moreover)
- Graceful fallback: returns original sections on any API/parse failure

**SVG-First Diagrams** (`generate_drawio_assets()` + `DrawioDiagramPanel` + `drawio_diagram.py`):
- Pipeline prefers SVG export over PNG; falls back to PNG if SVG unavailable
- Remotion component renders SVG with `imageRendering: "crisp-edges"` and subtle spring animation (0.95→1.0)
- Bridge renderer creates deterministic fallback SVG from `.drawio` source when the desktop draw.io CLI is unavailable
- Validated: all 7 diagrams in test job were SVG files in Remotion public dir

**Render & Compression Quality**:
- Remotion render: `--scale 1.5` (2880×1620 output) + `--image-format png` (lossless frames)
- Two-pass compression: bitrate multiplier 0.85→0.90, added `-preset slow`
- Per-section audio loudness normalization: ffmpeg loudnorm `-14 LUFS`, true peak `-1 dBTP`, before render
- Two-pass compression audio: 96k→128k AAC; fallback compression: CRF 34→23, preset slow→medium, audio 64k→128k
- Verified via ffprobe: output is 2880×1620 h264

**Pipeline Guardrails (Deployed May 9)**:
- Hard duration budgeting trims LLM sections and narration words before TTS for requested video length.
- Command cleanup fixes common generated syntax errors and drops fake/GUI-only commands.
- Diagram generation auto-enables when prompts request diagrams, architecture, workflows, or before/after visuals.
- Repo `build/server.py`, repo `overrides/server.py`, and deployed `/var/lib/video-factory/overrides/server.py` are synced; service restarted and `/health` passed.

### Post-Review Blocking Issues (FIXED)

1. **ffmpeg 2-pass + CRF conflict** — `compress_video()` pass 2 specifies both `-b:v` and `-crf 23`. In libx264, CRF overrides bitrate targeting, making 2-pass analysis useless and file sizes unpredictable. **Fix**: removed `-crf 23` from pass 2.
2. **Polished text bypasses TTS sanitization** — `_polish_narration()` updates section text without running `_sanitize_tts_text()` on the result. The polish LLM can reintroduce filler openers and phoneticizations. **Fix**: `_sanitize_tts_text()` now applied to each polished section text before returning.
3. **Build/overrides sync gap** — `build/server.py` (184 lines) and `build/remotion/src/compositions/AgentSkillsVideo.tsx` (352 lines) are severely stale vs. `overrides/` (1592 and 1783 lines). Container rebuilds without volume mounts would silently revert all quality fixes. **Fix**: synced build/ with overrides/, rebuilt image, restarted service.

## Active Files

- `HANDOFF.md`
- `PROJECT_MEMORY.md`
- `video-factory/overrides/server.py` (primary — has all quality upgrades)
- `video-factory/overrides/remotion/src/compositions/AgentSkillsVideo.tsx` (SVG diagram panel)
- `scripts/drawio_diagram.py`
- `scripts/n8n_bridge.py`

## Open Risks

- **Render time increased significantly**: `--scale 1.5` + `--image-format png` increased render time from ~3x real-time to ~11x real-time. A 2-minute video now takes 25-35 minutes to render.
  - Execution #45 (Apr 22, 13:58): failed with 404 on Download MP4 because the job was still rendering after the 15-minute timeout. **Fix applied**: `MAX_WAIT_SECS` increased; `_emit_wait_result` now returns `ok: False` on timeout.
  - Execution #46 (Apr 22, 19:28): failed with "Bad gateway" because the n8n workflow still had `wait_secs: 1500` (25 min). The render completed successfully seconds after the CLI timeout. With the new timeout logic returning exit code 6, the bridge returned 502 instead of 200. **Fix applied**: workflow template updated to `wait_secs: 2400` (40 min) and HTTP timeout increased to 2700000ms (45 min). User must update the imported n8n workflow with these values.
  - Execution/job 52 completed successfully after 35.2 minutes, but n8n saw `Bad gateway` / `job did not complete within wait time` because `scripts/videojob.py` silently capped requested `wait_secs: 2400` down to 1800. **Fix applied**: `MAX_WAIT_SECS` increased to 3600 and live `/usr/local/bin/videojob` redeployed; tests cover preserving a 2400-second wait window.
- Diagram node sizes are fixed regardless of label text length; very long labels may still clip.
- Latest reviewed n8n execution 49 generated no draw.io assets before the bridge fix because `/usr/local/bin/drawio-diagram` was missing on the bridge host path.
- Job output directory will grow over time; no automated cleanup policy defined yet.
- BWS has not yet supplied `OPENAI_API_KEY`; until it does, TTS still falls back to edge-tts.
- Compressed output for long videos (169s+) may still exceed Telegram's 15MB limit even with CRF 23; pipeline falls back to oversized original.
- No post-polish programmatic validation enforces "no same-word opener" rule beyond LLM instruction-following.
- Temporary preview servers are not managed by systemd; stop or replace them manually when no longer needed.

## Next Actions

1. ~~[BLOCKING] Fix ffmpeg 2-pass + CRF conflict in `compress_video()` — remove `-crf 23` from pass 2.~~ **DONE**
2. ~~[BLOCKING] Add `_sanitize_tts_text()` call in `_polish_narration()` before returning polished sections.~~ **DONE**
3. ~~[BLOCKING] Sync `build/server.py` and `build/remotion/src/compositions/AgentSkillsVideo.tsx` with their `overrides/` counterparts.~~ **DONE**
4. Design and implement the hybrid professional video style system for future renders.
5. Add `OPENAI_API_KEY` through BWS/runtime env, restart `video-factory.service`, then regenerate the developer environment test video.
6. Review and archive or purge old job outputs in `video-factory/data/`.
7. Import hardened workflow templates into live n8n and retire older copies.
8. Consider automating periodic health checks or job output rotation.
9. Monitor render times with `--scale 1.5`; if consistently too slow, consider reducing to `--scale 1.2` or switching to JPEG frames for faster renders while maintaining acceptable sharpness.
10. Decide whether to formalize Tailscale video previews through Caddy/Tailscale Serve instead of ad-hoc `python3 -m http.server`.
11. Review latest AI-assisted SRE Incident Response preview in-browser and decide whether to keep, rerender after OpenAI TTS, or tune visual/TTS rules further.

## Verification Shortcuts

- `test -f ~/n8n_srv/HANDOFF.md && test -d ~/n8n_srv/video-factory/build && test -d ~/n8n_srv/video-factory/overrides && test -d ~/n8n_srv/video-factory/data`
- `grep -n "## Current Focus\|## Next Actions" ~/n8n_srv/HANDOFF.md && ! grep -q "## Current Focus\|## Next Actions" ~/n8n_srv/memory/archive/*.md`
- `grep -n "historical narratives\|reference material, not active memory inputs" ~/n8n_srv/HANDOFF.md ~/n8n_srv/PROJECT_MEMORY.md`
- `grep -n "Agent Memory\|PROJECT_MEMORY.md\|HANDOFF.md\|~/.config/opencode/AGENTS.md\|opencode export\|opencode --continue" ~/n8n_srv/README.md && ! grep -q "\.opencode/AGENTS.md" ~/n8n_srv/README.md`
