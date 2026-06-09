# Professional YouTube Video Pipeline — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Date:** 2026-06-09
**Goal:** Close the remaining gaps between the current video-factory pipeline and "ultimate professional and realistic" YouTube output: correct the quality-degrading defects, add the missing production polish (music, model/TTS realism), make the render path reliable on the upgraded 4-core/15 GiB host, and validate with a real end-to-end render + unlisted YouTube upload.

**Basis:** Full project review on 2026-06-09 (this plan supersedes the action lists in `review_2026-06-08.md` and `review_opus_2026-06-09.md`). All findings below were re-verified against the working tree on 2026-06-09 — do not re-verify against those review docs; they describe older states.

---

## Verified Current State (2026-06-09)

What is already DONE and working — do not redo:

- `python3 -m unittest discover tests` → **57 tests, all green**.
- `build/server.py` and `overrides/server.py` are **byte-identical** (2626 lines).
- Deployed quality stack: OpenAI TTS `tts-1-hd`/`onyx` with edge-tts fallback, per-section TTS pacing, narration polish pass + sanitization, loudnorm −14 LUFS, SVG-first diagrams, SectionDissolve transitions (no full-screen crossfade), intro/end-screen, chapter overlays, subtitles, thumbnail, LLM SEO with template fallback, color-graded YouTube export command, draft mode, duration budgeting.
- The `embed_video_metadata()` `+faststart` fix is in the repo (`server.py:651`) — **staged, not yet deployed**.
- Uncommitted but complete in working tree: creative-brief request fields (`audience`/`key_points`/`tone` → `build_prompt()`), bridge OAuth bearer passthrough to `youtube-upload`, `OPENAI_API_KEY` in `fetch_video_factory_env.sh`, run-and-preview workflow's gated YouTube upload path, plus new tests (`tests/test_video_factory_secrets.py`, `tests/test_youtube_upload_workflow.py`).
- Hardware upgraded: host now **4 cores / 15 GiB RAM** (issue doc `issue_2026-06-09-video-factory-502.md`), no swap.
- `video-factory/data/` was pruned to 13 jobs / 1.2 GB.

What is BROKEN or MISSING (verified in code, file:line cited per task below):

| # | Finding | Severity |
|---|---|---|
| 1 | YouTube export re-encodes the **compressed Telegram file**, not the original render (`overrides/server.py:2472`) | Critical quality |
| 2 | Rate limiter: 10 req/min per IP = one global bucket for the single-IP `videojob` poller (polls ~12/min) → intermittent 429 → bridge 502 (`overrides/server.py:24-41`) | Critical reliability |
| 3 | TTS: single attempt, silent `except: pass` fallback (`overrides/server.py:1020-1035`); with the mid-job voice-consistency guard, one transient OpenAI failure either silently downgrades the whole job to edge-tts (section 1) or fails a 25–40 min render (mid-job) | Critical reliability |
| 4 | Chrome OOM render failures (`job_07034d1d`, `job_f0bc3749`); Remotion also hard-rejects `--concurrency` > container cores (`job_0bb12b9c`); container limits not yet re-tuned for the 4-core host | Critical reliability |
| 5 | `/app/music` is empty in the container → `music_applied=false` on every render; videos are narration-over-silence | High polish |
| 6 | Deployed `/var/lib/video-factory/overrides/server.py` **differs from repo** (faststart fix + creative brief not live); deploy is root-only | High ops |
| 7 | `Run Video Job` is one synchronous HTTP request held open up to 45 min (`workflows/video-factory-run-and-preview.json`) — the historical source of gateway 502s | High reliability |
| 8 | Script model contradiction: systemd forces `openai/gpt-4o-mini` (`systemd/video-factory.service:17`) while code defaults to `gpt-4o` | Medium quality |
| 9 | Renders are ~11× real-time (`--scale 1.5` + PNG frames) — tuned for the old 2-core box | Medium throughput |
| 10 | No per-stage checkpoint/resume; any failure discards the whole render | Medium reliability |
| 11 | video-factory API has no inbound auth; no systemd hardening on either unit | Medium security |
| 12 | Nits: `<Audio volume={1.2}>` after −14 LUFS loudnorm risks clipping; OAuth token passed as argv (visible in `ps`); dead `EDGE_TTS_VOICE` constant; diagram labels clip on long text; no data-retention policy | Low |

---

## Hard Constraints (read before any task)

1. **Test gate:** `python3 -m unittest discover tests` must be green before AND after every task. New behavior needs a new failing-first test (see `CODING_GUIDELINES.md` §4).
2. **Sync rule:** every change to `video-factory/overrides/server.py` or `overrides/remotion/.../AgentSkillsVideo.tsx` must be mirrored byte-identically to the `build/` counterpart in the same task. Verify with `diff`.
3. **Deploy is root-only.** The live path `/var/lib/video-factory/overrides/` is not writable as `user3`, and this harness denies `sudo`. After code tasks, hand off to the user: ask them to run `sudo bash scripts/deploy_video_factory_overrides.sh` (it backs up, validates, restarts, health-checks, auto-rolls-back). Do NOT attempt sudo yourself.
4. **Never commit secrets.** Workflow JSON keeps the `__N8N_BRIDGE_TOKEN__` placeholder; env files stay out of git.
5. **TypeScript check:** run `npm run typecheck` in `video-factory/build/remotion/` after any `.tsx` change (if `node_modules` is absent, note it in the handoff and ask the user to run it pre-deploy).
6. **Update memory files** (`HANDOFF.md`, `VIDEO_FACTORY_HANDOFF.md`) at each phase boundary; `PROJECT_MEMORY.md` only for durable facts.
7. Long renders are normal (up to 40 min non-draft). Use **draft mode** (`{"draft": true}`) for iteration; full renders only for validation.

---

## Phase 0 — Baseline: commit, deploy, verify

### Task 0.1: Commit the working tree in logical commits

**Files:** everything in `git status` (modified + untracked listed in Verified Current State).

- [ ] Run the full suite; confirm 57 green.
- [ ] Commit in separate commits: (a) faststart fix + creative-brief server fields + quality tests, (b) bridge OAuth passthrough + `_command_http_status` + bridge/videojob tests, (c) `fetch_video_factory_env.sh` OPENAI key + `tests/test_video_factory_secrets.py`, (d) workflow YouTube-upload path + `tests/test_youtube_upload_workflow.py` + plan docs, (e) `scripts/youtube-upload` if not yet tracked.
- [ ] Do NOT commit `video-factory/preview/` (generated artifacts — add to `.gitignore` if not already ignored), `issue_*.md`/`review_*.md` only if the user wants them tracked (ask once, default: commit them as docs).

### Task 0.2: Deploy current repo state to live

- [ ] Hand the deploy to the user: `sudo bash scripts/deploy_video_factory_overrides.sh`.
- [ ] After they confirm, verify parity: `diff /var/lib/video-factory/overrides/server.py video-factory/overrides/server.py` (readable read-only) and `curl -s http://127.0.0.1:50090/health`.
- [ ] Verify the faststart fix live: render a draft job, then `ffprobe -v trace <output> 2>&1 | grep -m2 "type:'\(moov\|mdat\)'"` → `moov` must precede `mdat`.

---

## Phase 1 — Critical correctness fixes (quality + reliability)

### Task 1.1: YouTube export must derive from the ORIGINAL render

**Files:** `video-factory/overrides/server.py` (≈ lines 2440–2487), `video-factory/build/server.py`, `tests/test_video_factory_quality.py`

Today: `selected_output` becomes `output_compressed.mp4` whenever the render exceeds 15 MB (essentially every non-draft render), music is mixed onto that, and `export_youtube_version(selected_output, …)` (`server.py:2472`) re-encodes the ~0.66 Mbps Telegram file at 8 Mbps — a big file with compressed-source quality.

- [ ] Write a failing test: the enhancement block must call `export_youtube_version` with the **original** `output.mp4`-derived source, never `output_compressed.mp4` (refactor the block into a testable helper, e.g. `select_youtube_source(...)`, if needed).
- [ ] Fix: YouTube path = original `output.mp4` → (if music) mix into a separate copy (`output_youtube_premix.mp4`) → `export_youtube_version` → metadata embed. Telegram path stays exactly as-is (compressed + music as today). Clean up the intermediate premix file.
- [ ] Keep `status.json` keys unchanged (`youtube_output_path`, `music_applied`); add `youtube_source` (`"original"`) for verification.
- [ ] Full suite green; mirror to `build/`.

### Task 1.2: Defuse the rate limiter on the trusted path

**Files:** `video-factory/overrides/server.py:24-41`, `build/server.py`, `tests/test_video_factory_quality.py` (or a new test module)

- [ ] Failing test first: requests from loopback / private callers (the only real callers) are never 429'd at the `videojob` poll rate (~12/min + download).
- [ ] Fix (pick simplest): exempt loopback client IPs (`127.0.0.1`, `::1`, `10.0.2.2`) from the limit; keep the limiter for anything else. Also evict empty IP entries from `_rate_limit_store`.
- [ ] Full suite green; mirror to `build/`.

### Task 1.3: TTS retry with backoff + surfaced errors + job-level provider decision

**Files:** `video-factory/overrides/server.py` (`synthesize_speech` ≈1015–1035, voice-guard ≈2083, pipeline TTS loop), `build/server.py`, tests

- [ ] Failing tests first: (a) OpenAI TTS retries up to 3 attempts with jittered exponential backoff on exception before falling back; (b) the exception type/message is recorded (returned or via a callback) so the pipeline can write it into `status.json` (e.g. `tts_errors: [...]`); (c) provider fallback is decided **once per job** — if section 1 used OpenAI, a later persistent OpenAI failure after retries fails the job with a clear `error` (current behavior, now with logged cause) rather than silently mixing voices.
- [ ] Implement; keep `synthesize_speech()`'s signature change minimal and update call sites.
- [ ] Full suite green; mirror to `build/`.

### Task 1.4: Render resource hardening for the 4-core/15 GiB host

**Files:** `systemd/video-factory.service`, `video-factory/overrides/server.py` (`RENDER_CONCURRENCY` ≈ line 54 and the render-command builder), `build/server.py`, tests

Context: `job_0bb12b9c` failed because Remotion rejects `--concurrency` greater than visible cores; `job_07034d1d`/`job_f0bc3749` were Chrome OOM kills; host now has 4 cores / 15 GiB but **0 swap**, and the container previously saw 2 cores.

- [ ] In the unit file: give the container 4 CPUs (`--cpus=4`) and an explicit memory cap below host RAM (e.g. `--memory=10g`) so Chrome OOM kills the render, not the host. Repo unit only — deployment of `/etc/systemd/system/video-factory.service` is a user/sudo step; include exact instructions in the handoff.
- [ ] In `server.py`: clamp the effective render concurrency to `min(configured, os.cpu_count())` with a failing-first test, so a misconfigured env can never trip Remotion's hard error again.
- [ ] Set `VIDEO_FACTORY_RENDER_CONCURRENCY=3` as the new default recommendation (leave 1 core for TTS/ffmpeg/API), via the env file note in the handoff — do not hardcode.
- [ ] Recommend (to the user, in handoff): add 4–8 GiB swap as an OOM safety net; renders died on memory spikes before.
- [ ] Full suite green; mirror to `build/`.

---

## Phase 2 — Professional & realism levers

### Task 2.1: Background music (the single biggest "professional feel" gap)

**Files:** `systemd/video-factory.service`, docs/handoff; no server code change expected (`mix_background_music()` already works and ducks under narration)

- [ ] Add a `-v /var/lib/video-factory/music:/app/music:ro,Z` volume to the unit's podman command so music ships without an image rebuild (mirror the overrides-mount pattern).
- [ ] Instruct the user (root step) to create `/var/lib/video-factory/music/` and drop in 3–5 **CC0/royalty-free** instrumental tracks (suggest: Pixabay Music or FreePD — CC0, no attribution required; avoid CC-BY unless the description will carry attribution). Calm tech/corporate beds, 2–4 min, no vocals.
- [ ] After deploy + restart, run a draft render and confirm `music_applied: true` in `status.json`; listen-check that ducking keeps narration clearly dominant (music bed roughly −25 to −30 dB under voice; tune `MUSIC_VOLUME` env if needed).
- [ ] While here, fix the related clipping nit: `<Audio volume={1.2}>` in `AgentSkillsVideo.tsx` (≈ line 1843) → `1.0` (loudnorm already targets −14 LUFS / −1 dBTP; 1.2 pushes peaks over). Mirror to `build/` TSX; `npm run typecheck`.

### Task 2.2: Resolve the script-model contradiction (decide once, align everything)

**Files:** `systemd/video-factory.service:17`, `PROJECT_MEMORY.md`, deploy handoff

- [ ] Ask the user once: keep `openai/gpt-4o-mini` (cheap, current live behavior) or upgrade to `openai/gpt-4o` (the single biggest script-quality lever per both prior reviews; the deploy script already supports `UPGRADE_SCRIPT_MODEL=1` to pin it via drop-in). **Recommend gpt-4o** given the "ultimate professional" goal.
- [ ] Align the systemd env, the code default, and `PROJECT_MEMORY.md` to the decision so no contradiction remains. Polish pass stays on `gpt-4o-mini`.

### Task 2.3: TTS realism evaluation — `gpt-4o-mini-tts` with voice instructions

**Files:** env only (`VIDEO_FACTORY_OPENAI_TTS_MODEL`), optionally `server.py` if instructions support is added; tests for any code change

OpenAI's `gpt-4o-mini-tts` (2025) supports steerable delivery via an `instructions` parameter (tone, pacing, emotion) — a substantive realism upgrade over `tts-1-hd`. The code already env-gates the model name.

- [ ] Verify with a direct API check (model list / one synth call) that `gpt-4o-mini-tts` is available on the account.
- [ ] If available: add optional `instructions` support to the OpenAI TTS call (env `VIDEO_FACTORY_OPENAI_TTS_INSTRUCTIONS`, default e.g. "Confident, warm tech-presenter delivery. Natural pacing with brief pauses at sentence boundaries. Slightly energetic but never salesy."), failing-test-first, fallback-safe (omit param for `tts-1*` models).
- [ ] A/B: render the same short topic as two draft jobs (`tts-1-hd` vs `gpt-4o-mini-tts`+instructions), give the user both preview URLs, let them pick; set the winner in the env file (user/root step).

### Task 2.4: Re-tune render speed for the 4-core host (quality-preserving)

**Files:** measurement first; then possibly env defaults (`VIDEO_FACTORY_RENDER_SCALE`), `AgentSkillsVideo.tsx` CSS

Renders are ~11× real-time, tuned for 2 cores. With 4 cores + concurrency 3 this should drop substantially before touching quality knobs.

- [ ] Measure first: after Task 1.4 deploys, time a standard 2-min draft and a full render; record minutes-per-video-minute in `VIDEO_FACTORY_HANDOFF.md`.
- [ ] If still too slow (> ~8× real-time): benchmark `--scale 1.25` + JPEG (`--jpeg-quality 95`) vs current `1.5` + PNG on the same job; compare text legibility on a 1080p screen. Per Remotion's own guidance, scale/format and CSS cost are the real levers — **do not** chase GPU flags on this box (no GPU; SwiftShader is correct).
- [ ] Audit `AgentSkillsVideo.tsx` for expensive-on-CPU CSS (`box-shadow`, `text-shadow`, `filter: blur()`, large gradients) and trim where visually negligible. TSX changes: typecheck + mirror + contract tests must stay green (`tests/test_remotion_visual_contract.py`).

### Task 2.5: Diagram label auto-sizing

**Files:** `scripts/drawio_diagram.py`, its tests

- [ ] Failing test: a node with a long label gets a wider node and/or word-wrapped multi-line label instead of clipping (estimate width from char count × font size; cap and wrap beyond).
- [ ] Implement minimal auto-sizing; keep existing specs rendering identically when labels are short (regression assertions on current fixture output).

---

## Phase 3 — Pipeline reliability & ops

### Task 3.1: Replace the 45-minute synchronous n8n request with start + poll loop

**Files:** `workflows/video-factory-run-and-preview.json`, `tests/test_youtube_upload_workflow.py` (+ new workflow contract test), import via `scripts/import_video_factory_workflow.py`

- [ ] Restructure: `Start Video Job` (POST `/videojob/start`, seconds) → `Wait` (60–90 s) → `Check Status` (GET `/videojob/status/{job_id}`) → IF not done, loop back to Wait (cap iterations ≈ 45 min total) → on `completed`, `Download MP4` (or `/videojob/wait` with a short residual window) → existing Preview/Upload path unchanged. Keep retry-on-fail + `error_hint` conventions from the current template.
- [ ] Update the workflow contract tests for the new node graph (upload gate assertions must keep passing).
- [ ] Import to live n8n with the import script; run one manual execution to verify; deactivate/retire the old synchronous version only after a successful run (HANDOFF #7).

### Task 3.2: Stage checkpoint / resume

**Files:** `video-factory/overrides/server.py` (`run_pipeline`, `reconcile_incomplete_jobs`, worker), `build/server.py`, tests

- [ ] Failing tests: (a) a job whose `script.json` and section audio files already exist and validate skips script-gen and TTS on re-run; (b) a `failed` job can be re-queued (`POST /jobs/{id}/requeue` or equivalent) and resumes from the first missing artifact.
- [ ] Implement artifact-gated stages (script → audio → diagrams already persist to disk; add "exists and valid" checks) and the requeue path. Keep it minimal — no new queue infrastructure (ARQ/Redis explicitly out of scope; single-tenant box).
- [ ] Note the limitation honestly: a job needing OpenRouter/OpenAI keys can only resume while `JOB_API_KEYS` still holds them (process memory) OR if env keys cover it; document in code comment + handoff.

### Task 3.3: Minimal auth + systemd hardening

**Files:** `video-factory/overrides/server.py`, `build/server.py`, `scripts/videojob.py`, `systemd/n8n-bridge.service`, `systemd/video-factory.service`, tests

- [ ] video-factory API: require `X-N8N-Bridge-Token` (reuse the existing `N8N_BRIDGE_TOKEN` env, already passed to the container per the unit file) on all endpoints except `/health`, failing-test-first. Update `videojob.py` to send it. This closes the "anyone on loopback can POST /generate" gap with zero new secrets.
- [ ] `n8n-bridge.service`: add the standard hardening stanza (`NoNewPrivileges=yes`, `ProtectSystem=strict` + needed `ReadWritePaths`, `ProtectHome=read-only` — it must read `video-factory/data` under `/home/user3`, so verify paths — `PrivateTmp=yes`, `SystemCallFilter=@system-service`). `video-factory.service`: podman-compatible subset only (`NoNewPrivileges`, `ProtectKernelTunables`).
- [ ] Bridge: pass the YouTube OAuth token to `youtube-upload` via env var or stdin instead of argv (visible in `/proc/*/cmdline` on this multi-user host) — small change in `scripts/n8n_bridge.py` `_build_youtube_upload` + `scripts/youtube-upload`, test-first.
- [ ] Deployment of units is a user/root step — include exact `cp` + `daemon-reload` + restart commands in the handoff.

### Task 3.4: Job-data retention

**Files:** new small script `scripts/prune_video_factory_jobs.py` + test; optional systemd timer unit in `systemd/`

- [ ] Test-first: prune deletes `*.mp4`/`*.mp3`/frame artifacts from jobs older than N days (default 14) while always keeping `status.json` + `seo.json` + `subtitles`; never touches jobs newer than N days or non-`job_*` paths.
- [ ] Provide a `--dry-run` default; document a cron/timer suggestion in the handoff (enabling the timer = user step).

### Task 3.5: Dead-code nits (single small commit)

- [ ] Delete unused `EDGE_TTS_VOICE` constant (`server.py:65` region) and the stale CWD `ffmpeg2pass-0.log` cleanup if still present; remove the unused `effectiveDurationFrames` in `AgentSkillsVideo.tsx` if still unused. Suite + typecheck green; mirror to `build/`.

---

## Phase 4 — End-to-end validation & release

### Task 4.1: Full-quality validation render

- [ ] After Phases 1–2 are deployed (user runs the deploy script), trigger one **non-draft** render via the new n8n start+poll workflow on a realistic topic with a creative brief (audience + key_points + tone) and diagrams.
- [ ] Verify in `status.json` / artifacts: `tts_provider: openai` (chosen model), `music_applied: true`, `seo_source: llm`, `youtube_source: original`, `youtube_exported: true`, thumbnail + subtitles present, diagram count > 0.
- [ ] Verify media: ffprobe resolution matches chosen scale; `moov` before `mdat` on BOTH the selected output and `output_youtube.mp4`; loudness ≈ −14 LUFS (`ffmpeg -af loudnorm=print_format=json` on the audio); duration within ±10% of requested.

### Task 4.2: Human quality review

- [ ] Serve the preview (Tailscale Serve pattern from `HANDOFF.md`) and have the user watch it end-to-end. Checklist: hook/intro lands in <5 s; no repeated section openers; transitions smooth; music present but unobtrusive; narration sounds natural (the Task 2.3 winner); diagrams legible; tables/comparisons render with real data; end screen + chapters correct; thumbnail readable at small size.
- [ ] File any visual/audio findings as new tasks rather than hot-fixing untested.

### Task 4.3: Real unlisted YouTube upload (HANDOFF #12)

- [ ] Run the workflow with `upload_to_youtube=true`, `youtube_privacy_status=unlisted`, `youtube_dry_run=false`. Confirm: upload uses `output_youtube.mp4` (the now-correct high-quality export — check which file the workflow/bridge passes and fix the path to prefer `youtube_output_path` if it currently uploads the compressed selected output), SEO title/description/tags applied, video URL appears in `Upload Summary`, and the YouTube processed version looks clean at 1080p+.

### Task 4.4: Close out

- [ ] Update `HANDOFF.md` (status, completed next-actions 5/7/12/13/14/15), `VIDEO_FACTORY_HANDOFF.md` (new render timings, model/TTS decisions, job references), `PROJECT_MEMORY.md` (durable changes only: music volume mount, auth requirement, retention policy, final model choices).
- [ ] Commit everything in logical commits; suite green; `python3 scripts/check_memory_setup.py` passes.

---

## Decisions Needed From the User (ask at the task that needs them, not all upfront)

1. **Script model** (Task 2.2): gpt-4o (recommended for this goal, higher cost) vs keep gpt-4o-mini.
2. **TTS model** (Task 2.3): pick A/B winner between `tts-1-hd` and `gpt-4o-mini-tts`+instructions.
3. **Render scale** (Task 2.4): only if speed is still unacceptable — 1.5+PNG (max quality) vs 1.25+JPEG (≈2× faster).
4. **Music tracks** (Task 2.1): user must supply/approve the CC0 tracks (licensing is their call).
5. **Tracked review docs** (Task 0.1): commit `review_*.md` / `issue_*.md` or leave untracked.

## Root/Sudo Steps the Executor Must Hand Off (cannot run them itself)

- `sudo bash scripts/deploy_video_factory_overrides.sh` (after each server/TSX phase).
- Installing updated systemd units (`/etc/systemd/system/video-factory.service`, n8n-bridge unit) + `daemon-reload` + restart.
- Creating `/var/lib/video-factory/music/` and placing music files.
- Adding swap (Task 1.4 recommendation).
- `npm run typecheck` if `node_modules` is missing locally.

## Success Criteria (definition of done)

1. Full test suite green (>57 tests, with new failing-first tests added per task).
2. A non-draft render completes with: OpenAI TTS (chosen model), music applied, LLM SEO, YouTube export derived from the original render, faststart on all deliverables, no 429/502 anywhere in the n8n execution.
3. The n8n workflow completes via start+poll with no single HTTP request older than ~2 minutes.
4. A real unlisted YouTube upload succeeds using the high-quality export, and the user signs off on watch quality (Task 4.2 checklist).
5. Memory files updated; no secrets in git; `build/` ≡ `overrides/`; deployed path ≡ repo.
