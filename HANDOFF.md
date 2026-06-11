# Handoff

## Current Focus

- **2026-06-11 (evening): Execution 80 feedback round implemented and DEPLOYED (backup `backup-20260611-133812`).** User feedback on n8n execution `80` / job `job_92ec5186` (205s, 7 sections) drove five changes: (1) **chapter chip flash bug fixed** — the bottom-left `ChapterOverlay` chip popped up at each section start and vanished within ~2s; removed entirely, chapter progress now lives persistently in the top-left header as "hint · N of M" (contract test `test_no_transient_chapter_chip_flash`). (2) **Narration slowed**: `VIDEO_FACTORY_TTS_SPEED_MULTIPLIER` default 1.2 → 1.1 (~2.2 wps), word budgets auto-rescale. (3) **Architect layer added**: `generate_video_blueprint()` runs a storyboard/design LLM pass (stage `architect`, output `blueprint.json`, status flag `architect_planned`) before scripting; `build_prompt` embeds the plan as a mandatory per-section storyboard; falls back to single-pass on failure; toggle `VIDEO_FACTORY_ARCHITECT` (default on). (4) **Diagram overuse fixed at the family level** — exec 80 had 6/7 sections as diagrams because diagram/architecture/workflow are one render family; `_enforce_visual_family_diversity` now hard-caps diagram-family at 40% (min 1), forbids adjacent diagram sections, and converts excess to config/code/terminal/table/comparison/concept based on payload (stripping diagram_nodes, which would otherwise still render). (5) **Real infra diagrams**: diagram nodes carry `kind` (database/queue/cloud/user/gateway/service/...) mapped via `NODE_KIND_SHAPES` to draw.io shapes, and the fallback SVG renderer now draws true silhouettes (cylinder, hexagon, cloud, ellipse, diamond, process bars) with per-kind accent strokes — verified visually via `/tmp/shapetest/preview.png`. First draft validation `job_49683675` proved the architect mix (concept→diagram→config→terminal→code→comparison, 1 diagram/6 sections, storyboard followed 1:1) but exposed two follow-up bugs, both fixed and redeployed (final backup `backup-20260611-134932`): (a) the script model lowballed `duration_seconds` (12s) and `_fit_sections_to_duration_budget` trimmed narration down to that claim — now duration grows to match actual narration and trimming uses the real per-section budget, plus each storyboard line carries an explicit "write N-M narration words" target and the prompt mandates honest duration_seconds; (b) non-diagram sections could smuggle `diagram_nodes` that the TSX would render as a diagram anyway — `_apply_professional_visual_balance` now strips diagram payload from non-diagram-family sections. Final validation `job_6ccd5d6f` (draft, 3-min) PASSED: 172.55s for a 180s request (57-63 words/section, 362 total), 2/6 diagram sections non-adjacent, persistent "hint · N of M" header indicator with no chip flash at section starts, infra diagrams with diamond gateway/hexagon queue/cylinder database, 8-line config card, animated terminal, and boundary gaps 0.70-1.14s. Tests `180 OK`, typecheck clean, build/==overrides/, deployed md5 parity, health OK. Ready for full-quality n8n retest via workflow `5NdxBWVPaM8B63GP`.

- **2026-06-11 (later): Two more root causes found via draft validation `job_430e2255` and fixed+deployed (backup `backup-20260611-012227`).** (a) Section gaps still measured ~1.9s because the TSX hardcoded `SECTION_VISUAL_TAIL_FRAMES = 40` (1.33s) while the server budgeted 0.33s — every section gap was silently stretched and outro frames were stolen; TSX lead/tail now 7/10 frames matching the server seconds, with parity regression tests (`test_section_padding_frames_match_server_budget`, `test_intro_outro_seconds_match_server`). Trailing-silence cap further tightened to 0.25s and TTS trim keeps 0.1s/0.15s. (b) gpt-4o emits double-escaped `\\n` in `code`/`config_snippet`, so snippet cards rendered one long line (the "empty stub card" look); `_normalize_snippet_text()` now converts literal backslash-n to real newlines during `normalize_sections` and the prompt forbids double-escaping. Caution learned: deploying restarts the service and **kills in-flight render jobs** (`job_f8e5277f` died this way) — check for running jobs first. **Final validation `job_357e507b` (draft, 2-min) PASSED:** 119.59s total for a 120s request (word budgeting now lands on target: 271 words vs 264 target), section-boundary gaps measured 0.9-1.1s via silencedetect (was 4.5-5.4s in execution 79), speech ≈2.5 words/sec (+20% pace), config card renders a realistic 8-line syntax-highlighted Prometheus alert rule, and the diagram scene shows a 5-node multi-row topology with halo-readable edge labels. Ready for a full-quality n8n retest via workflow `5NdxBWVPaM8B63GP` (suggest duration 4-6, diagrams on, upload off).

- **2026-06-11: Execution 79 pacing + richness upgrades DEPLOYED.** n8n execution `79` / job `job_bcba6446` validated the exec-78 fixes (52-60 words/section, compact content-hugging diagram panels) but section-boundary silences still measured 4.5-5.4s via silencedetect, and terminal/config cards were under-filled (2-3 line stubs floating in empty space) with every diagram a linear 3-box chain. Deployed fixes (backup `/var/lib/video-factory/overrides/backup-20260611-011537`): (1) `SECTION_MAX_TRAILING_SILENCE_SECONDS` 2.5→0.35 and new `TTS_SILENCE_TRIM_FILTER` (silenceremove before loudnorm) targeting ~1s perceived section gaps; (2) narration +20% via `tts_speed_multiplier()` (`VIDEO_FACTORY_TTS_SPEED_MULTIPLIER`, default 1.2, clamp 0.8-1.4) applied over per-section pacing and `effective_narration_wps()` scaling all word budgets so faster speech still fills requested duration; (3) prompt now mandates 6-14 line config/code snippets, 3-6 terminal commands, 4-5 node diagrams with branching/feedback topology; (4) INTRO 4→3s, OUTRO 7→5s (server + TSX synced); (5) fallback SVG edge labels get paint-order stroke halo; (6) section count cap 12→14 for longer videos. Tests `157 OK`, typecheck clean, deployed=repo verified by md5, health OK. Draft validation render `job_430e2255` in flight to confirm pacing on real output.

- **2026-06-10: Execution 78 quality fixes implemented (repo); deployed late 2026-06-10 (backup `backup-20260610-234030`).** n8n execution `78` / job `job_6fd51fe7` (4-min AI Agents retest) completed at 233.35s but ~47% of the runtime was silence: TTS audio measured 15.5-22.4s per section while the exec-77 "visual floor" stretched every section to its requested 30-33s, leaving 11-17s dead air per section. Diagrams also rendered as a near-full-screen dark slab: the fallback SVG painted an opaque 1600x900 page with three small nodes in the middle, and `DrawioDiagramPanel` stretched it into a fixed 1520x820 card; one edge (`n1->n3`) was drawn straight through the middle node. Fixes (repo, build/==overrides/): (1) `composition_section_duration` now caps trailing silence at `SECTION_MAX_TRAILING_SILENCE_SECONDS=2.5` beyond measured audio (falls back to requested duration when audio is missing); (2) `build_prompt` adds a mandatory per-section narration word range (~90-120% of `target_words/section_count`, e.g. 51-68 words/section at 4 min) and drops the "concise sections" phrasing that caused under-filled scripts; (3) `_write_fallback_svg` in `scripts/drawio_diagram.py` now emits a tight content-cropped viewBox with transparent background, repositions the title just above content, and routes edges that would cross intermediate nodes as quadratic arcs; (4) `DrawioDiagramPanel` hugs the diagram (width 1448, height auto, maxHeight 820) instead of a fixed slab. Tests: full suite `149 OK`; `npm run typecheck` clean. The diagram renderer fix is live immediately (n8n-bridge subprocesses the repo `scripts/drawio_diagram.py` per request). **Deploy pending (root-only): user must run `sudo bash scripts/deploy_video_factory_overrides.sh`** to ship the server.py + TSX changes, then rerun workflow `5NdxBWVPaM8B63GP`.

- **2026-06-10: Execution 77 analyzed and regression fixes deployed.** n8n execution `77` completed job `job_f538d431` at 85.5s despite `duration_minutes=2`; extracted frames confirmed fallback SVG diagram text overflow (`Production System` crossed the right node border; `Resource Allocation` crowded the edge). No `Next Section` visual card exists in TSX; the spoken regression came from narration text (`script.json` section 2 started `Next, ...`, later sections started `Furthermore`/`Ultimately`). Fixes now deployed: narration sanitizer/prompt/polish bans stage-direction openers (`Next`, `Then`, `Finally`, `Furthermore`, `Moreover`, `Ultimately`), composition section duration now preserves requested section duration as a visual floor when measured TTS is shorter, and draw.io autosize now accounts for the 26px fallback SVG node font. Tests: targeted regressions green; full suite `142 OK`; build/override server and Remotion copies match; live deploy backup `/var/lib/video-factory/overrides/backup-20260610-221921`; `video-factory` and authenticated `n8n-bridge` health OK. Live workflow `5NdxBWVPaM8B63GP` is updated for retest with duration `4`, diagrams enabled, YouTube upload disabled, and the AI Agents 4-8 minute prompt.

- **2026-06-10: Visual feedback fixes deployed; workflow ready for retest.** Ran `sudo -n bash scripts/deploy_video_factory_overrides.sh`; live backup is `/var/lib/video-factory/overrides/backup-20260610-163852`. `video-factory.service` restarted active, `/health` returns `{"status":"ok"}`, and deployed `server.py`, `Root.tsx`, and `AgentSkillsVideo.tsx` match repo overrides. Authenticated `n8n-bridge` health passes. Live workflow `5NdxBWVPaM8B63GP` (`Video Factory - Run And Preview - Start Poll`) is ready for manual n8n testing: active=false, 13 nodes, 11 connection groups, default topic `generate a video about AI use in Infra and Ops team work`, duration 2, diagrams enabled, YouTube upload disabled, and `Should Continue?` handles `queued`/`processing`/`running`.

- **2026-06-10: Visual feedback fixes implemented and verified (repo only).** Removed distracting floating background shapes from Remotion scenes, changed the shared background to static gradient positions, tightened the code-card accent/glow so it stays aligned to the card, and fixed fallback SVG diagram labels to render wrapped `<br>` labels as centered `<tspan>` lines instead of escaped text. Updated `tests/test_remotion_visual_contract.py` and `tests/test_drawio_diagram_autosize.py`; `python3 -m unittest discover tests` passes at 139 tests, `npm run typecheck` passes in `video-factory/build/remotion/`, and build/override `AgentSkillsVideo.tsx` copies are byte-identical. Deploy still pending before live n8n rerender: run the video-factory override deploy/restart path, then execute workflow `5NdxBWVPaM8B63GP` for visual confirmation.

- **2026-06-10: Start+poll workflow loop fixed for `running` status.** n8n execution `75` showed `Check Status` returned `status=running` / `stage=audio`, but `Should Continue?` only treated `queued`/`processing` as retryable, so it routed to `Job Failed` and ended before download. Updated repo template and live workflow `5NdxBWVPaM8B63GP` so `Should Continue?` retries `processing`, `queued`, and `running`.

- **2026-06-10: Start Video Job 502 fixed.** Root cause was stale deployed host helpers: `/usr/local/bin/videojob` lacked the new `X-N8N-Bridge-Token` header for video-factory auth, and `/usr/local/bin/n8n-bridge` lacked Phase 3 bridge changes. Synced repo `scripts/videojob.py` and `scripts/n8n_bridge.py` to `/usr/local/bin/`, restarted `n8n-bridge.service`, and verified `POST /videojob/start` through the bridge returns 200 with queued job `job_6d965a1c`.

- **2026-06-10: Live start+poll workflow created for n8n testing.** The earlier PUT targeted `4c6f5e9c-9a88-4694-8ba8-fe6d0b00bc1b`, which `PROJECT_MEMORY.md` records as `Video Factory - Start Render`, not the run-and-preview template. A new sanitized workflow was created instead: `5NdxBWVPaM8B63GP` named `Video Factory - Run And Preview - Start Poll`, with 13 nodes and 11 connection groups. Test this new workflow in n8n. n8n 2.11.2 rejects template-only top-level fields (`pinData`, `versionId`, `meta`) on workflow writes, so create/update payloads must contain only API-accepted fields such as `name`, `nodes`, `connections`, and `settings`.

- **2026-06-10: Task 3.3 (auth + systemd hardening + OAuth env) completed on branch `professional-youtube-video-pipeline`.** video-factory API now requires `X-N8N-Bridge-Token` on all endpoints except `/health` (reuses existing `N8N_BRIDGE_TOKEN` env). `videojob.py` and `n8n_bridge.py` updated to send the token. YouTube OAuth token now passed via `YOUTUBE_ACCESS_TOKEN` env var instead of argv (no longer visible in `/proc/*/cmdline`). systemd hardening added to both units. 134 tests green. Deploy pending: user must `cp` updated unit files + `daemon-reload` + restart, and run `sudo bash scripts/deploy_video_factory_overrides.sh`.

- **2026-06-10: Phase 1 deployed and live. Phase 2 partial (Tasks 2.1, 2.2, 2.5, 3.5) committed.** Script model upgraded to `openai/gpt-4o`. Background music is now opt-in via `background_music: true` in generate request (default off). `<Audio volume>` fixed from 1.2 to 1.0 to prevent clipping. Diagram label auto-sizing and dead-code cleanup also committed. 79 tests green, typecheck clean. Deploy pending: user runs `sudo bash scripts/deploy_video_factory_overrides.sh` and installs updated `systemd/video-factory.service`. Next: Phase 3 (start+poll workflow, stage checkpoint, auth hardening, job retention).

- **2026-06-09: Phase 0.1 of `docs/superpowers/plans/2026-06-09-professional-youtube-video-pipeline.md` completed on branch `professional-youtube-video-pipeline`.** The prior dirty working tree was committed in seven logical commits (`d6a8dcd`..`35053a2`); `python3 -m unittest discover tests` remains green at 57 tests. Phase 0.2 is blocked on the root-only deploy step: user must run `sudo bash scripts/deploy_video_factory_overrides.sh`, then verify live parity/health before Phase 1.

- **2026-06-09: Full project review completed; executor plan written to `docs/superpowers/plans/2026-06-09-professional-youtube-video-pipeline.md`.** It supersedes the action lists in `review_2026-06-08.md` / `review_opus_2026-06-09.md` and the open Next Actions below. Verified state: 57 tests green, build/≡overrides/, but three critical items remain unfixed in code (YouTube export sourced from compressed file at `overrides/server.py:2472`, 10/min rate limiter throttling the poll path, single-attempt silent-fallback TTS), `/app/music` is still empty, the deployed override differs from repo (faststart fix + creative brief not live), and ~442 lines of validated work are uncommitted. Start with the plan's Phase 0.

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
- Live `Video Factory - Run And Preview` workflow now includes a manual-gated YouTube upload path: `upload_to_youtube=false` by default, then `Should Upload to YouTube` -> `Upload to YouTube` -> `Upload Summary` when enabled.
- Latest generated video-factory validation video completed as `job_7c967b50` with `tts_provider: openai`, `tts_model: tts-1-hd`, 5 sections, 1 SVG diagram, generated SEO metadata, and 118.88s duration; exact job details are in `VIDEO_FACTORY_HANDOFF.md`.
- Temporary Tailscale-bound preview servers are running on `100.103.3.101:58091` for the older SRE preview, `100.103.3.101:58092` for quick job `job_c1168d31`, and a loopback Python server behind Tailscale Serve HTTPS on `clawsrv.tail6629b1.ts.net:58093` for `job_7c967b50`; latest verified preview URL is `https://clawsrv.tail6629b1.ts.net:58093/output.mp4`.
- Video-factory directory structure:
  - `video-factory/build/` — build context (Dockerfile, remotion/, requirements.txt)
  - `video-factory/overrides/` — runtime overrides (server.py, Root.tsx, AgentSkillsVideo.tsx)
  - `video-factory/data/` — job outputs
- Script model: `openai/gpt-4o-mini` via **OpenRouter** (NOT OpenCode-Go)
- TTS provider: OpenAI TTS is deployed with `tts-1-hd` / `onyx`; edge-tts remains fallback on provider failure.
- Deleted legacy workspaces must not be used as a source or mirror.
- Agent communication convention updated: clearly mention tools and Superpowers skills used in progress updates, and add a concise `Tools/Skills Used` line to final summaries for non-trivial work.
- Hermes Agent cleanup repair: `~/.hermes/hermes-agent/venv` symlinked to a removed uv-managed CPython 3.11.15 runtime; reinstalled it with `uv python install 3.11.15`, restarted `hermes-gateway.service` and `hermes-dashboard.service`, and verified CLI/status/dashboard HTTP response on May 17.
- TTS command pronunciation fix deployed: narration audio summarizes full inline/plain/single-quoted shell commands for TTS, uses clearer standalone labels such as "Kubernetes CLI" and "systemd journal", and leaves on-screen terminal commands unchanged.
- Visual review fixes deployed: removed hardcoded concept-panel design note, removed section-to-section divider cards, strengthened requested visual-mode balancing, and preserved structured `comparison_items`, `table_headers`, and `table_rows` into final Remotion props.
- Pacing + SEO upgrade deployed: section lead-in/tail padding reduced 40% (`0.21s`/`0.33s`), `seo.json` is generated from final script/composition context, completed `videojob run` results include `seo`, and the live n8n `Video Factory - Run And Preview` upload node auto-prefers generated SEO title/description/tags while keeping privacy defaulted to `unlisted`.

### review_2026-06-08 Verification & Fixes (2026-06-09)

Checked the `review_2026-06-08.md` "Implementation Status" table against the working tree. The claimed features exist in code but were uncommitted and broke the test suite; fixed:

- **Rate-limiting test stub**: new `server.py` imports (`fastapi.Request`, `fastapi.responses.JSONResponse`, `starlette.middleware.base.BaseHTTPMiddleware`, `app.add_middleware`) were not covered by the `test_video_style_server.py` dependency stub, erroring 22 tests at import. Stub extended; tests pass.
- **Section transitions (review item #5) conflicted with `test_remotion_visual_contract`**: the review's `TransitionSeries.Transition` + `fade()` full-screen crossfade is explicitly forbidden by `test_section_transitions_do_not_crossfade_full_screens`, AND its 12-frame transition overlap drifted section timing and double-played narration during fades. Replaced with a `SectionDissolve` wrapper that fades each section's **content** in during the silent lead-in and out during the silent tail, keeping sequential (non-overlapping) `TransitionSeries.Sequence` layout. Result: smooth transitions, sample-accurate narration, contract test green.
- **build/ ↔ overrides/ resync**: `build/AgentSkillsVideo.tsx` was missing the `subtitle` prop destructure (referenced but undefined → broken build render); `build/server.py` had `RENDER_CONCURRENCY=4` vs override `2`. Both pairs are now byte-identical; `RENDER_CONCURRENCY` default is `2` (env-overridable to higher only with confirmed spare cores on swiftshader).
- Full suite: `python3 -m unittest discover tests` → 41 passed. Changes are uncommitted; container not yet rebuilt/redeployed.

**Quality roadmap completion (2026-06-09):** implemented the remaining review levers (build/ + overrides/ synced; **52 tests pass**):
- **LLM-powered SEO** (M5) — `build_seo_metadata()` + `_llm_seo_overrides()`/`_merge_seo_metadata()`, template fallback, `seo.seo_source` flag.
- **Color grading** (H4) — `build_youtube_export_command()` applies `VIDEO_FACTORY_COLOR_GRADE_FILTER` to the YouTube export only.
- **Per-section TTS pacing** (M1) — `tts_speed_for_section()` → OpenAI `speed` / edge-tts `rate`.
- **Draft mode** (review #10) — `VIDEO_FACTORY_DRAFT` env or `draft` request flag; `build_render_command()` (JPEG/low-scale, skips polish passes).
- New env vars: `VIDEO_FACTORY_DRAFT`, `VIDEO_FACTORY_RENDER_SCALE`, `VIDEO_FACTORY_DRAFT_SCALE`, `VIDEO_FACTORY_COLOR_GRADE[_FILTER]`, `VIDEO_FACTORY_LLM_SEO`. New tests in `tests/test_video_factory_quality.py`.
- Remaining: architecture A1/A2 (single-thread pipeline lock, in-memory job API keys) kept by design; A3/A4 already satisfied. GPU rendering (`--gl angle-egl`) is env-ready via `VIDEO_FACTORY_RENDER_GL` but requires GPU hardware. Draft is not yet surfaced through the videojob CLI / n8n bridge (env + API field only).
- **DEPLOYED & LIVE-VALIDATED (2026-06-09):** `scripts/deploy_video_factory_overrides.sh` ran via sudo; live `/var/lib/video-factory/overrides/` now matches the repo, service restarted healthy, and a live draft render (`job_679ead14`) completed end-to-end (h264 1920×1080, 78.6s, openai/tts-1-hd, draft skips confirmed). Prior deploy backed up at `/var/lib/video-factory/overrides/backup-20260609-155330/`.
- **Deploy mechanism (for future changes):** the unit mounts `server.py` + both `.tsx` files as direct `:ro` volumes, so **no image rebuild is needed**. Run `sudo bash scripts/deploy_video_factory_overrides.sh` (backs up current deploy, validates, installs, restarts, health-checks, auto-rolls-back on failure). The base unit forces `VIDEO_FACTORY_OPENROUTER_MODEL=openai/gpt-4o-mini`, which overrides the code's gpt-4o default — pass `UPGRADE_SCRIPT_MODEL=1` to add a drop-in pinning gpt-4o (review item #1; higher cost). TSX could not be `tsc`-checked locally (no node_modules) — run `npm run typecheck` in `video-factory/build/remotion/` before/after deploy if possible.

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
3. **Build/overrides sync gap** — `build/server.py` and `build/remotion/src/compositions/AgentSkillsVideo.tsx` were severely stale vs. `overrides/`. Container rebuilds without volume mounts would silently revert all quality fixes. **Fix**: synced build/ with overrides/, rebuilt image, restarted service.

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
- Latest validation job `job_7c967b50` verified preview service through Tailscale Serve HTTPS on `https://clawsrv.tail6629b1.ts.net:58093/output.mp4`; local shell still requires forced IP mapping for FQDN verification because MagicDNS does not resolve there. This render confirms OpenAI TTS, generated SEO status/CLI/bridge propagation, and SVG diagram generation in one output.
- Job output directory will grow over time; no automated cleanup policy defined yet.
- BWS `OPENAI_API_KEY` pass-through and TTS key selection are fixed: `fetch_video_factory_env.sh` writes the key and TTS defaults to `/run/video-factory/video-factory.env`, and `synthesize_speech()` now rejects OpenRouter `sk-or-...` request keys when choosing the OpenAI TTS key. Regression tests pass, service restarted, and `job_40204c28` confirms OpenAI TTS in real render status.
- Generated SEO is deterministic from the render context rather than a separate n8n LLM call; it currently includes YouTube title, description with chapters/hashtags, tags, hashtags, pinned comment, thumbnail text, and search keywords. Live workflow was updated via n8n API and verified to use these fields for upload metadata.
- YouTube upload bridge now consumes the OAuth bearer token supplied by n8n's `youTubeOAuth2Api` credential on the `Upload to YouTube` HTTP Request node; YouTube OAuth secrets should not be duplicated into the bridge environment.
- Compressed output for long videos (169s+) may still exceed Telegram's 15MB limit even with CRF 23; pipeline falls back to oversized original.
- No post-polish programmatic validation enforces "no same-word opener" rule beyond LLM instruction-following.
- Temporary preview servers are not managed by systemd; stop or replace them manually when no longer needed.

## Next Actions

1. ~~[BLOCKING] Fix ffmpeg 2-pass + CRF conflict in `compress_video()` — remove `-crf 23` from pass 2.~~ **DONE**
2. ~~[BLOCKING] Add `_sanitize_tts_text()` call in `_polish_narration()` before returning polished sections.~~ **DONE**
3. ~~[BLOCKING] Sync `build/server.py` and `build/remotion/src/compositions/AgentSkillsVideo.tsx` with their `overrides/` counterparts.~~ **DONE**
4. ~~Design and implement the hybrid professional video style system for future renders.~~ **DONE** (2026-06-08: full professional upgrade deployed)
5. Regenerate a short test video and confirm the job status records `tts_provider: openai`, `tts_model: tts-1-hd`, includes `seo`, and keeps the expected `onyx` voice quality.
6. Review and archive or purge old job outputs in `video-factory/data/`.
7. Import hardened workflow templates into live n8n and retire older copies.
8. Consider automating periodic health checks or job output rotation.
9. Monitor render times with `--scale 1.5`; if consistently too slow, consider reducing to `--scale 1.2` or switching to JPEG frames for faster renders while maintaining acceptable sharpness.
10. Decide whether to formalize Tailscale video previews through Caddy/Tailscale Serve instead of ad-hoc `python3 -m http.server`.
11. Review latest AI-assisted SRE Incident Response preview in-browser and decide whether to keep, rerender after OpenAI TTS, or tune visual/TTS rules further.
12. Run a real unlisted upload test with `upload_to_youtube=true` and confirm the uploaded YouTube URL appears in `Upload Summary`.
13. Add royalty-free background music MP3 files to `/app/music/` directory in the container.
14. Rebuild video-factory container image with new code and restart service.
15. Test end-to-end with a short render to verify all new features (intro, crossfades, chapters, end screen, thumbnails, subtitles, YouTube export).

## Verification Shortcuts

- `test -f ~/n8n_srv/HANDOFF.md && test -d ~/n8n_srv/video-factory/build && test -d ~/n8n_srv/video-factory/overrides && test -d ~/n8n_srv/video-factory/data`
- `grep -n "## Current Focus\|## Next Actions" ~/n8n_srv/HANDOFF.md && ! grep -q "## Current Focus\|## Next Actions" ~/n8n_srv/memory/archive/*.md`
- `grep -n "historical narratives\|reference material, not active memory inputs" ~/n8n_srv/HANDOFF.md ~/n8n_srv/PROJECT_MEMORY.md`
- `grep -n "Agent Memory\|PROJECT_MEMORY.md\|HANDOFF.md\|~/.config/opencode/AGENTS.md\|opencode export\|opencode --continue" ~/n8n_srv/README.md && ! grep -q "\.opencode/AGENTS.md" ~/n8n_srv/README.md`
