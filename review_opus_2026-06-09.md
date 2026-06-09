# Video Factory — Full Code Review

**Date:** 2026-06-09
**Reviewer:** Claude (Opus 4.8), in-session with full codebase + web research
**Scope:** `video-factory/` service, n8n bridge, workflows, systemd units, tests
**Prior reviews read:** `video_factory_review_handoff.md` (2026-05-08, B+ 7.6/10), `review_2026-06-08.md` (pro-upgrade plan + "✅ Done" status table)

---

## 1. Executive summary (TL;DR)

- **The regression suite is red and the most important test module doesn't even import.** `python3 -m unittest discover tests` → **18 pass, 22 errors, 1 failure**. The 22 errors are all `ImportError: cannot import name 'Request' from 'fastapi'` — the 2026-06-08 pro-upgrade added `Request`/`starlette` imports for the new rate-limiter but never updated the test's dependency **stub**, so every `server.py` behavior test now executes *nothing*. The 1 real failure is a genuine behavioral-contract violation (crossfades). **Net: the entire "✅ Done" pro-upgrade shipped without passing tests, and there is currently no safety net under the deployed code.**
- **The rate limiter added in the pro-upgrade actively harms the primary workflow.** It allows 10 req/min *per client IP*, but every request to video-factory comes from one host-side IP (the `videojob` CLI). Status polling runs at 12 req/min, so polls + the final download intermittently get 429 → bridge 502 → n8n retries. It provides ~zero security value (sole caller is trusted localhost). Self-inflicted fragility.
- **The "high-quality YouTube export" is built from the already-compressed Telegram file** (`server.py:2232`), so for any render >15 MB (i.e. essentially all of them) the 8 Mbps YouTube file is upscaled from a ~0.66 Mbps source — big file, no recovered quality. The feature defeats its own purpose.
- **The deployed script model is `gpt-4o-mini`, not `gpt-4o`.** `systemd/video-factory.service:17` sets `VIDEO_FACTORY_OPENROUTER_MODEL=openai/gpt-4o-mini`, overriding the code default. The headline "script model upgrade to gpt-4o" (review item H1/#1) is a **no-op in production**.
- **The good news:** the core data-flow is sound and crash-tolerant (atomic status writes, job-id regex validation everywhere, reconcile-on-startup, idempotent job reuse). Secret hygiene in git is clean. The documented ffmpeg 2-pass/CRF fix and the TTS voice guard are genuinely present. This is a feature-rich, single-tenant factory that works — it's the *operational discipline and a few design choices* that need attention, not a rewrite.

Overall: solid engine, **regressed test/CI discipline**, and three concrete correctness/quality defects introduced by the un-validated pro-upgrade.

---

## 2. What I read (file index)

| Area | Files |
|---|---|
| Memory/contract | `AGENTS.md`, `CLAUDE.md`, `PROJECT_MEMORY.md`, `HANDOFF.md`, `VIDEO_FACTORY_HANDOFF.md`, `CODING_GUIDELINES.md`, `README.md` |
| Prior reviews | `video_factory_review_handoff.md`, `review_2026-06-08.md` |
| Server (core) | `video-factory/overrides/server.py` (2385 lines, **live**), `video-factory/build/server.py` (diff: only `RENDER_CONCURRENCY` default 2 vs 4) |
| Remotion | `overrides/remotion/src/compositions/AgentSkillsVideo.tsx` (1861), `build/.../AgentSkillsVideo.tsx` (1860; differs by 1 line), `Root.tsx`, `MainVideo.tsx` |
| Bridge & CLIs | `scripts/n8n_bridge.py` (366), `scripts/videojob.py` (415), `scripts/youtube-upload`, `scripts/drawio_diagram.py` (534), `scripts/fetch_video_factory_env.sh`, `scripts/import_video_factory_workflow.py` |
| Workflows | `workflows/video-factory-run-and-preview.json` (8 nodes), `video-factory-start-render.json` (6 nodes), `video-factory-render-diagram-assets.json` |
| Infra | `systemd/video-factory.service`, `video-factory-secrets.service`, `n8n-bridge.service`, `n8n.service`, `build/Dockerfile`, `.gitignore` |
| Tests | all 9 `tests/*.py` (ran the suite) |
| Data | `video-factory/data/` (55 jobs, 3.3 GB) |

---

## 3. Architecture assessment

```
                         n8n (container, :5678)
                               │  HTTP Request nodes → http://10.0.2.2:50092
                               ▼
                     n8n-bridge.py (host, :50092)          [shell-outs, token-auth when set]
        ┌──────────────┬───────────────┬─────────────────┐
        │ videojob CLI │ youtube-upload │ drawio_diagram  │
        │ (subprocess) │  (subprocess)  │  (subprocess)   │
        └──────┬───────┴───────┬────────┴─────────────────┘
               │ HTTP 127.0.0.1:50090 (POST /generate, poll GET /status, GET /download)
               ▼
        video-factory (rootless podman, :50090)  ── NO inbound auth, rate-limited only
               │  FastAPI + single background worker thread + PIPELINE_LOCK
               ▼
   file-state queue (data/<job>/status.json, atomic writes)
   script(OpenRouter) → polish → TTS(OpenAI→edge) → loudnorm → diagrams(→bridge) →
   Remotion render(npx, swiftshader, scale 1.5, png) → compress(2-pass) →
   enhance(music/subs/thumb/youtube/metadata) → finalize
```

**Verdict:** Appropriate shape for a single-node, single-tenant renderer. Three structural smells:

1. **`server.py` is a 2385-line god-module** mixing the HTTP API, the queue/worker, ~400 lines of TTS regex normalization, the render/compress/enhance pipeline, SEO, and ffmpeg orchestration. It's navigable but every change touches a large blast radius — and right now it has no working unit tests (§5, 🔴-1).
2. **The bridge shells out to `videojob`, which re-calls video-factory's own HTTP API.** That extra hop is what collides with the rate limiter (🔴-2). For status, the bridge could read `status.json` from the shared data root directly and skip the HTTP round-trip entirely.
3. **File-state-as-source-of-truth is actually a good choice here** (atomic writes + reconcile-on-startup give crash tolerance without a DB). The weak point is `JOB_API_KEYS` held only in process memory (`server.py:129`) — lost on crash, though `reconcile_incomplete_jobs` correctly fails such jobs rather than corrupting them.

---

## 4. Strengths (what's working well — not padding)

- **Path traversal is properly closed.** `JOB_ID_RE = ^job_[0-9a-f]{8}$` and `validate_job_id()` gate every `/status`, `/download`, `/youtube`, `/thumbnail`, `/subtitles` endpoint (`server.py:241-243, 2311-2360`). Bridge `_safe_name()` sanitizes diagram paths.
- **Crash tolerance.** `_atomic_write_json` (tmp + `replace`), and `reconcile_incomplete_jobs()` on startup marks orphaned `running` jobs `failed` with a clear reason (`server.py:276-302`). No half-written status.
- **Idempotent re-run.** `videojob run` reuses an in-flight job when topic/duration/chat/exec-id match (`_same_reuse_scope`, `videojob.py:69-83`), so n8n's `maxTries:3` retry on a 45-min node won't spawn duplicate renders.
- **Secret hygiene in git is clean.** Workflows ship `__N8N_BRIDGE_TOKEN__` placeholders (injected at import); no `sk-…` keys committed; `.gitignore` excludes `data/`, `*.mp4/mp3`; BWS token via `LoadCredentialEncrypted`; env file written `chmod 640 root:openclawsvc`.
- **Documented prior fixes are genuinely present:** 2-pass compression no longer mixes `-crf` with `-b:v` (`server.py:944-967`); polished narration is re-sanitized (`_polish_narration`→`_sanitize_tts_text`, `2041-2047,1941`); the OpenRouter `sk-or-` key is correctly rejected for OpenAI TTS (`server.py:826`).
- **TTS voice consistency guard exists** (`server.py:2083-2086`) — a mid-pipeline provider switch fails the job instead of shipping mixed voices.
- **SVG-first diagrams with deterministic fallback**, and `youtube-upload` enforces a `YOUTUBE_UPLOAD_ALLOWED_DIRS` allowlist on the file it uploads. No `shell=True` anywhere.

---

## 5. Issues found (by severity)

### 🔴 Critical

**🔴-1 — Test suite is red; the core module's tests don't import. The pro-upgrade shipped unvalidated.**
*Files:* `tests/test_video_style_server.py:14-41` (stub), `video-factory/overrides/server.py:15-17` (new imports), `tests/test_remotion_visual_contract.py:19`.
`python3 -m unittest discover tests` → **`Ran 41 tests … FAILED (failures=1, errors=22)`**.
- **22 errors:** the harness stubs `fastapi` with only `FastAPI` + `HTTPException`. The pro-upgrade added `from fastapi import …, Request` and `from starlette.middleware.base import BaseHTTPMiddleware` (for the rate limiter), so `server.py` import dies with `ImportError: cannot import name 'Request' from 'fastapi'`. Every server-behavior test (duration budgeting, TTS sanitization, SEO, comparison/table preservation, OpenAI-key selection…) now asserts on **nothing**.
- **1 failure:** `test_section_transitions_do_not_crossfade_full_screens` asserts `presentation={fade()}` must **not** appear — but the pro-upgrade added exactly that (`AgentSkillsVideo.tsx:1837,1854`). Either the contract is obsolete (full-screen crossfades were previously deemed bad) or the crossfade is wrong; nobody reconciled it.
*Why it matters:* every "✅ Done" claim in `review_2026-06-08.md` is unverified, and future edits have zero protection on the live module. *Fix:* add `Request` to the fastapi stub + a minimal `starlette.middleware.base.BaseHTTPMiddleware` stub (or drop stubbing and depend on the real, installed packages); then consciously update or delete the crossfade contract test. Add a pre-deploy gate: `python3 -m unittest discover tests` must be green before any `sudo-cp` to `/var/lib/video-factory/overrides/`.

**🔴-2 — The rate limiter throttles the primary polling/download path and protects nothing.**
*Files:* `server.py:23-44` (10 req/60s per `request.client.host`), `videojob.py:163,182-197` (polls `GET /status` every 5 s).
All video-factory traffic originates from a single host-side IP (the `videojob` subprocess), so "per-IP" = **one global bucket of 10/min**. Polling alone is ~12/min; add the final `/download` and concurrent workflows and you exceed it. 429s aren't counted toward the window (check precedes append, `:38-41`), so it self-throttles to ~10 successful reads/min with the rest 429 → bridge returns 502 → n8n `maxTries:3` retries paper over it. *Why it matters:* spurious failures/retries on the happy path, and it falls apart entirely if two workflows run at once — for no security benefit (sole client is trusted loopback). *Fix:* exempt loopback/the bridge token, or raise the limit far above the poll rate, or (better) have the bridge serve `/videojob/status` by reading `status.json` from the shared data root and stop round-tripping the HTTP API for polls.

**🔴-3 — "High-quality YouTube export" is derived from the compressed Telegram file.**
*File:* `server.py:2176-2206, 2232`.
When `output.mp4 > 15 MB` (true for nearly every multi-minute 2880×1620 render — e.g. `job_de004873` original was 177 MB), `selected_output` becomes `output_compressed.mp4` (~0.66 Mbps). `export_youtube_version(selected_output, …)` then re-encodes *that* at 8 Mbps → a large file with the visual quality of the Telegram-degraded source. *Why it matters:* the entire point of the separate YouTube path (review H5) is lost; you ship bloated low-quality uploads. *Fix:* always derive the YouTube export from the **original** `output.mp4` (and, if music is wanted on YouTube, mix music into a copy of the original, not the compressed file).

### 🟡 Important

**🟡-4 — Deployed script model is `gpt-4o-mini`, contradicting the "upgrade."**
*File:* `systemd/video-factory.service:17` (`Environment=VIDEO_FACTORY_OPENROUTER_MODEL=openai/gpt-4o-mini`) overrides `server.py:52` default `openai/gpt-4o`. The 2026-06-08 headline "script model upgrade to gpt-4o" is inert in production. `PROJECT_MEMORY.md` still says gpt-4o-mini, so the *memory* may be right and the *code default* aspirational — but they disagree, which is the problem. *Fix:* decide deliberately; set the env to match intent and delete the contradiction from one side. (gpt-4o-mini is a defensible cost choice — but then stop calling it an upgrade.)

**🟡-5 — TTS has no retry/backoff and swallows the OpenAI exception.**
*File:* `server.py:823-842`. One attempt; on *any* exception, silent `pass` → permanent edge-tts for that section, no log. Combined with the job-level voice guard (`2083-2086`), a single transient OpenAI 429/timeout on **section 1** silently downgrades the whole job to edge, and a hiccup **mid-stream** *fails* the entire 25–40 min render. `VIDEO_FACTORY_HANDOFF.md` already flags "surface the OpenAI TTS exception" as unfinished. 2025 best practice is exponential backoff **with jitter** + circuit breaker before falling back, and logging the cause. *Fix:* retry OpenAI 2–3× with jittered backoff; log failures into `status.json`; decide fallback policy once at job start, not per-section.

**🟡-6 — No per-stage checkpoint/resume; any failure discards a 25–40 min render.**
*Files:* `run_pipeline()` (`server.py:1983+`), `reconcile_incomplete_jobs()`.
A render failure at frame 1500/1800, or a service restart, marks the job `failed`; the worker only ever picks up `queued` jobs, so recovery means a brand-new job from scratch (re-script, re-TTS, re-render). Given renders are ~11× real-time (`HANDOFF` open risk), this is expensive. *Fix:* checkpoint completed stages (script/audio/diagrams already persist to disk — gate each stage on "artifact exists and is valid" and resume); allow re-queue of a `failed` job.

**🟡-7 — video-factory HTTP API is unauthenticated (rate-limit only).**
*File:* `server.py` endpoints — the only token use (`:544`) is *outbound* to the diagram bridge. Because `systemd/video-factory.service:23` runs podman with `--network slirp4netns:allow_host_loopback=true`, the n8n container (and any other local user on this multi-user host) can hit `127.0.0.1:50090` directly and POST `/generate` or read any job, bypassing the bridge token entirely. *Why it matters:* defense-in-depth gap; the bridge's token is the only auth and it's trivially side-stepped. *Fix:* require a shared token header on video-factory too (the bridge already has `N8N_BRIDGE_TOKEN`), or restrict which loopback callers are accepted.

**🟡-8 — No systemd hardening on either service unit.**
*Files:* `systemd/n8n-bridge.service`, `video-factory.service`. Neither sets `NoNewPrivileges`, `ProtectSystem`, `ProtectHome`, `PrivateTmp`, or `SystemCallFilter`. `n8n-bridge` is a plain non-root Python process that can adopt the full 2025 baseline immediately; the podman unit can take at least `NoNewPrivileges=yes`, `ProtectHome=read-only`, `ProtectKernelTunables=yes`. (See §6 for the sourced baseline.) *Fix:* add the hardening stanza; non-root `User=` already implies `NoNewPrivileges`, but make it explicit and add the rest.

**🟡-9 — `build/` vs `overrides/` drift is creeping back.**
The 2026-06-08 fix #3 ("build/overrides sync gap") is already eroding: `build/.../AgentSkillsVideo.tsx` is missing the `subtitle` prop that `overrides/` has (1860 vs 1861 lines), so a container rebuild from `build/` silently drops it — the exact "silent revert on rebuild" class that fix claimed to close. The test stub drift (🔴-1) is the same disease. *Fix:* make `overrides/` the single source and have the Dockerfile copy from it (or add a CI check that `diff`s the pair, allowing only the intentional `RENDER_CONCURRENCY` default). Deployed `/var/lib/.../server.py` currently **does** match the repo override — good — so only build/ is stale.

### 🟢 Nits

- **🟢-10 `<Audio volume={1.2}>` after loudnorm `I=-14:TP=-1`** (`AgentSkillsVideo.tsx:1843`, `server.py:887`) pushes true peak to ~+0.6 dBTP → likely clipping. Drop to `1.0`, or loudnorm to `-16`/raise gain in ffmpeg with a limiter, not in Remotion.
- **🟢-11 Dead/duplicated duration math.** `effectiveDurationFrames` is computed and never used (`AgentSkillsVideo.tsx:1817`). Separately, server `total_duration` (`server.py:2115-2121`) doesn't subtract the `(N+1)×12`-frame crossfade overlaps, so `--frames` slightly overshoots the real content → a couple seconds of trailing background. Cosmetic.
- **🟢-12 Dead constant `EDGE_TTS_VOICE = "en-US-GuyNeural"`** (`server.py:65`) is never referenced; the live edge voice is read from `VIDEO_FACTORY_TTS_VOICE` env at `:818` (set to `en-US-ChristopherNeural` by systemd). Misleading — delete the constant.
- **🟢-13 Container runs as root inside.** `build/Dockerfile` has no `USER`. Rootless podman maps it to `openclawsvc` so impact is limited, but add a non-root `USER` for defense-in-depth.
- **🟢-14 OAuth access token passed as argv** to `youtube-upload` (`n8n_bridge.py:217-218`) → visible via `ps`/`/proc/<pid>/cmdline` to other users on this multi-user host. Pass via env or stdin instead.
- **🟢-15 Rate-limit store never evicts empty IP entries** (`server.py:35-37`) — minor unbounded growth.
- **🟢-16 Stale CWD log cleanup.** `server.py:969-971` still `unlink`s `ffmpeg2pass-0.log` from CWD even though `-passlogfile` now writes into `job_dir` — a no-op now, and `job_c5b4e645` shows pass logs left behind in its dir. Clean up in `job_dir`.
- **🟢-17 No job-data retention policy.** `data/` is 55 jobs / **3.3 GB** and grows forever (`HANDOFF` next-action #6 still open). Add age/size-based pruning (keep status.json + seo.json, drop mp4s after N days).

---

## 6. Best-practice gaps vs 2025–2026 standards (with sources)

**Remotion at scale — the prior review's GPU advice is wrong for this box.** `review_2026-06-08.md` H3 says `--gl swiftshader` is slow and `--gl angle-egl` gives "5–10x speedup." Remotion's own docs say **most renders do not get faster with a GPU**; the real levers are concurrency ≈ `os.cpus().length` and avoiding GPU-accelerated CSS (`box-shadow`, `text-shadow`, `filter: blur()`, gradients) which are *expensive on CPU/SwiftShader*. This 2-core, GPU-less container is correctly on SwiftShader; `RENDER_CONCURRENCY=2` is right. The actual fix for the 11× real-time slowness is **lower `--scale` (1.5→1.0/1.25), switch PNG→JPEG frames, and prune heavy shadow/blur/gradient CSS** in `AgentSkillsVideo.tsx` — not chasing a GPU flag.
Sources: [Performance Tips](https://www.remotion.dev/docs/performance), [Using the GPU](https://www.remotion.dev/docs/gpu), [renderMedia()](https://www.remotion.dev/docs/renderer/render-media).

**n8n long-running jobs — the synchronous `/videojob/run` node is the anti-pattern.** The accepted 2025 patterns are (a) start → poll status until done, or (b) start → return immediately → resume via Wait-node **webhook callback**, with an explicit timeout path. Holding one 45-minute HTTP request open (the run-and-preview "Run Video Job" node) is exactly what causes the gateway timeouts/502s documented in `HANDOFF.md`. The start-render workflow's poll shape is closer to correct but only polls once. *Recommendation:* convert run-and-preview to start + poll-loop (or a completion webhook), so no single request must survive 40 minutes.
Sources: [n8n: best pattern for long-running agent workflows](https://community.n8n.io/t/what-is-the-best-pattern-for-waiting-on-long-running-agent-workflows/232953), [Async polling for long-running AI workflows](https://community.n8n.io/t/built-in-solution-for-async-polling-with-long-running-ai-workflows/125678), [Async Video Polling Engine template](https://n8n.io/workflows/12684-async-video-polling-engine-background-job-handler-for-ai-video-generation/).

**FastAPI background work — the hand-rolled queue is OK, but its weak points are textbook.** Guidance: FastAPI `BackgroundTasks` is unsuitable for heavy/CPU-bound/failure-prone work (no status, lost on crash); use a real queue (Celery/**ARQ**/RQ + Redis) when you need retries, per-task status, multi-worker, and crash recovery. The current single-thread file-queue gives status + crash *detection* but no retry/resume/backpressure, and `JOB_API_KEYS` lives only in memory. For a single-node factory this is acceptable; if reliability/throughput ever matter, **ARQ** (async-native) is the cleanest upgrade path and would also dissolve 🔴-2 and 🟡-6.
Sources: [FastAPI Background Tasks docs](https://fastapi.tiangolo.com/tutorial/background-tasks/), [BackgroundTasks vs ARQ+Redis](https://davidmuraya.com/blog/fastapi-background-tasks-arq-vs-built-in/), [Practical background processing job-queue design (2025)](https://blog.greeden.me/en/2025/12/02/practical-background-processing-with-fastapi-a-job-queue-design-guide-with-backgroundtasks-and-celery/).

**TTS reliability — no backoff/jitter/circuit-breaker today.** Standard pattern is exponential backoff **with jitter**, a circuit breaker to stop hammering a failing provider, and explicit multi-provider fallback with logging — none of which `synthesize_speech` does (one try, silent swallow). See 🟡-5.
Sources: [Error handling & retries for model calls](https://medium.com/@sonitanishk2003/error-handling-retries-making-llm-calls-reliable-ee7722fc2ea9), [Queue-based exponential backoff](https://dev.to/andreparis/queue-based-exponential-backoff-a-resilient-retry-pattern-for-distributed-systems-37f3), [Handling TTS API latency](https://zilliz.com/ai-faq/how-do-you-handle-latency-issues-when-using-tts-apis).

**systemd hardening — current units have none.** 2025 baseline: `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateTmp=yes`, `SystemCallFilter=@system-service`, plus `ProtectKernelTunables`/`ProtectControlGroups`/`CapabilityBoundingSet=`. Non-root `User=` already implies `NoNewPrivileges`, which suits the rootless-podman setup. Apply the baseline to `n8n-bridge.service` now; apply the podman-compatible subset to `video-factory.service`. See 🟡-8.
Sources: [Arch Wiki: systemd/Sandboxing](https://wiki.archlinux.org/title/Systemd/Sandboxing), [Fedora SystemdSecurityHardening (2025)](https://fedoraproject.org/wiki/Changes/SystemdSecurityHardening), [Rocky: systemd hardening](https://docs.rockylinux.org/10/guides/security/systemd_hardening/).

---

## 7. Recommended refactor plan (ordered by impact ÷ effort)

**Do today (high impact, low effort):**
1. **Make tests green again** (🔴-1): add `Request` to the fastapi stub + a `starlette.middleware.base` stub; reconcile the crossfade contract test. ~1 hr.
2. **Neuter the rate limiter** (🔴-2): exempt loopback/the bridge token, or raise the cap well above poll rate. ~30 min.
3. **Fix the YouTube source** (🔴-3): `export_youtube_version(output_mp4, …)` from the original. ~15 min.
4. **Resolve the model contradiction** (🟡-4): set the systemd env to the intended model and update memory to match. ~10 min.
5. **Add the systemd hardening stanza** to `n8n-bridge.service` (🟡-8). ~30 min.

**This week (high impact, moderate effort):**
6. **TTS retry + backoff + logging** (🟡-5); surface the provider/exception in `status.json`.
7. **Stage checkpoint/resume** (🟡-6): gate each pipeline stage on existing valid artifacts; allow re-queue of `failed`.
8. **Authenticate video-factory** (🟡-7) with the existing bridge token.
9. **Render speed, the real way** (§6 Remotion): drop `--scale` to 1.0–1.25, PNG→JPEG, audit heavy CSS — measure with `npx remotion benchmark`.
10. **Job-data retention** (🟢-17): prune mp4s older than N days.

**When reliability/throughput matters (larger effort):**
11. Convert run-and-preview to **start + poll-loop or webhook callback** (§6 n8n).
12. Consider **ARQ + Redis** to replace the bespoke queue (gets retries, status, multi-worker, persistent job context — folds in 🔴-2 and 🟡-6).
13. Split `server.py` into modules (api / queue / tts_text / pipeline / media) so the TTS-regex pile and pipeline are independently testable.

---

## 8. Open questions for the user

1. **Script model:** is `gpt-4o-mini` the intended production model (cost), or should the deployment honor the code's `gpt-4o` default? (Resolves 🟡-4.)
2. **Crossfades:** was `test_section_transitions_do_not_crossfade_full_screens` an intentional rule (full-screen text crossfades look muddy), or is it now obsolete? That determines whether 🔴-1's failure means "fix the test" or "remove the crossfade."
3. **YouTube path:** do you actually use `output_youtube.mp4` for uploads, or does n8n upload the file `videojob` drops at `/tmp/<job>.mp4` (the selected/compressed output)? This changes how much 🔴-3 matters in practice.
4. **Threat model for `:50090`:** is the host genuinely multi-tenant with untrusted local users, or effectively single-operator? Drives how hard to push 🟡-7.
5. **Background music:** `MUSIC_DIR=/app/music` is empty (HANDOFF #13 open), so `mix_background_music` is dormant. Ship music, or drop the feature for now?
6. **Scale vs. quality:** acceptable to drop `--scale` to 1.25 and PNG→JPEG to roughly halve render time, given text legibility was rated WCAG-AAA at 2880×1620?

---

## 9. Tools/Skills Used

- **Read / Bash / Grep / Edit-less inspection** — read all memory/handoff/review docs, `server.py` (both copies), `AgentSkillsVideo.tsx`, `Root.tsx`, the bridge, `videojob.py`, `youtube-upload`, `drawio_diagram.py`, workflow JSON, systemd units, Dockerfile, `.gitignore`.
- **`python3 -m unittest discover tests` / `pytest`** — ran the suite; root-caused the 22 import errors (stale fastapi stub) and the 1 crossfade-contract failure.
- **`git` / `diff` / `du` / `find`** — verified build-vs-overrides drift, deployed-vs-repo parity (`/var/lib/...` matches repo), committed-secret scan (clean), and `data/` growth (55 jobs / 3.3 GB).
- **WebSearch** ×5 — Remotion SSR/GPU/concurrency, n8n long-running patterns, FastAPI background tasks, TTS retry/fallback, systemd hardening (URLs cited inline in §6).
- No files were modified; this was read-only review per the request.
```

*Per `AGENTS.md`: no secrets, tokens, or credentials are reproduced in this document.*
