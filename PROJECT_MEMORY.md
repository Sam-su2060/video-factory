# Project Memory

## Project Purpose

This workspace hosts the n8n deployment and integration layer for the local video factory pipeline. It provides workflow templates and bridge tooling so n8n can start, monitor, and retrieve rendered video jobs, then hand off approved outputs for upload workflows.

This workspace is the only active source of truth for the n8n workflow templates, bridge service, video factory overrides, and rendered video job data.

## Live Access

- n8n local editor: `http://127.0.0.1:5678`
- n8n external GUI through Caddy: `https://clawsrv.tail6629b1.ts.net:51443`
- n8n bridge local endpoint: `http://127.0.0.1:50092`
- video-factory local endpoint: `http://127.0.0.1:50090`
- Tailscale host identity: `clawsrv.tail6629b1.ts.net`, Tailscale IPv4 currently `100.103.3.101`
- Host access from n8n HTTP Request nodes: `http://10.0.2.2:50092`

Stable bridge routes used by workflows:

- `GET /health`
- `POST /diagram/render`
- `GET /videojob/status/{job_id}`
- `GET /videojob/download/{job_id}`
- `POST /videojob/start`
- `POST /videojob/run`
- `POST /videojob/wait`
- `POST /youtube/upload`

## Important Files

- `AGENTS.md`: startup routine and memory contract, including required memory files and redaction policy
- `CLAUDE.md`: Claude-specific repo guidance, architecture summary, and memory read order
- `PROJECT_MEMORY.md`: canonical evergreen project memory for durable facts
- `HANDOFF.md`: sole rolling handoff file for current focus, risks, and next actions
- `VIDEO_FACTORY_HANDOFF.md`: rolling video-factory memory for render-quality, TTS, preview, and generated-job context
- `.sisyphus/plans/opencode-memory-setup.md`: memory setup plan and acceptance criteria
- `scripts/n8n_bridge.py`: bridge service implementation used by n8n workflows
- `scripts/import_video_factory_workflow.py`: workflow import helper that injects runtime bridge auth from environment
- `scripts/drawio_diagram.py`: local diagram rendering utility for draw.io based assets
- `systemd/n8n.service`: n8n service unit definition
- `systemd/n8n-bridge.service`: bridge service unit definition
- `systemd/video-factory-secrets.service`: oneshot systemd unit that refreshes `OPENROUTER_API_KEY` into `/run/video-factory/video-factory.env`
- `workflows/video-factory-start-render.json`: start-only workflow template
- `workflows/video-factory-run-and-preview.json`: preview-oriented workflow template that waits and retrieves final media
- `scripts/fetch_video_factory_env.sh`: repo source of truth for the BWS secret fetch script deployed to `/usr/local/libexec/video-factory/fetch_video_factory_env.sh`
- `/var/lib/n8n/database.sqlite`: live n8n workflow records in runtime storage
- `/etc/n8n/n8n.env`: contains the n8n public API key used for workflow/execution investigation; read it with appropriate privileges and never print the raw key.
- `video-factory/app/video_factory/`: canonical Python package (`server.py`, stdlib `state.py` and `timing.py`, plus `providers/tts.py`, `claims.py`, `upload_qc.py`, `source_fetch.py`, `repository_sources.py`, and `stages/*`)
- `video-factory/remotion/`: canonical Remotion source, lockfile, licensed fonts and Node version
- `video-factory/build/Dockerfile`: image recipe; build context is the parent `video-factory/` directory
- `scripts/video_factory_release.py`: immutable source/image/dependency manifests and guarded release selection support
- `video-factory/data/`: rendered video job outputs (one subdirectory per job)
- `/etc/systemd/system/video-factory.service`: systemd unit for the video-factory container

## Project Structure

- `scripts/`: host-side bridge and helper CLIs.
- `systemd/`: repo copies of service units; deployed units may live under `/etc/systemd/system/` or user service locations depending on service.
- `workflows/`: n8n workflow JSON templates, including start-only and run-and-preview variants; the run-and-preview workflow includes a manual-gated YouTube upload path through the n8n bridge.
- `tests/`: Python regression tests for bridge, workflow, videojob, memory, and video-factory server behavior.
- `docs/superpowers/specs/` and `docs/superpowers/plans/`: design and implementation planning artifacts.
- `video-factory/app/video_factory/` and `video-factory/remotion/`: single canonical application/source trees; legacy duplicate source copies are retired.
- `video-factory/build/`: Dockerfile and browser acquisition helper only. `requirements.in`/`requirements.lock` and `.dockerignore` live at `video-factory/`, the build context.
- `video-factory/data/`: generated job artifacts; ignored in git and expected to grow until manually cleaned.
- `.opencode/skills/`: project-local Superpowers skill definitions that are safe to version; `.opencode/node_modules/` remains ignored.

## Runtime Model

- `video-factory.service` runs rootless podman as `openclawsvc` and publishes the API on host loopback `127.0.0.1:50090`.
- All three services (`n8n`, `n8n-bridge`, `video-factory`) are system units under `/etc/systemd/system/` running as `openclawsvc`; the live bridge executes a deployed copy of `scripts/n8n_bridge.py` at `/usr/local/bin/n8n-bridge`, so bridge changes require copying there and restarting `n8n-bridge.service` (sudo).
- Auth fails closed: when `N8N_BRIDGE_TOKEN` is unset, the bridge and the video-factory API reject all non-`/health` requests. Development-only escape hatches: `N8N_BRIDGE_ALLOW_INSECURE=1` (bridge) and `VIDEO_FACTORY_ALLOW_INSECURE=1` (video-factory). `/health` is auth-exempt on both services.
- All pipeline subprocesses (ffmpeg/ffprobe/Remotion) run through `run_subprocess()`, which starts a new session and SIGKILLs the process group on timeout (rc 124): `VIDEO_FACTORY_FFPROBE_TIMEOUT` 120s, `VIDEO_FACTORY_FFMPEG_TIMEOUT` 3600s, `VIDEO_FACTORY_RENDER_TIMEOUT` 7200s. The worker loop body is exception-guarded, `/generate` and requeue call `ensure_worker_thread()`, and `/health` exposes `worker_alive`.
- `/download/{job_id}` and `/youtube/{job_id}` require job status `completed` (409 otherwise, 404 with no status.json) so failed or in-flight jobs never serve partial outputs. Bridge download proxying, videojob downloads (`.part` + atomic rename), and the YouTube upload PUT body are all streamed, never whole-file buffered.
- Cached `diagram_assets.json` paths point under Remotion `public/generated/{job_id}`, which is wiped after each render; `restore_cached_diagram_assets()` re-stages them from the durable `job_dir/diagrams` copies on requeue and regenerates when restoration fails.
- The image and repo unit consume the same canonical Python package and complete Remotion source directory. Tests enforce this wiring instead of duplicate-file parity. Never mount over all `/app` or `/app/remotion`: doing so hides installed dependencies and runtime/public assets.
- Repository deploy tooling verifies an immutable release manifest and service-account image, enters owner-scoped drain, checks active/locked/unreadable jobs (`FORCE=1` overrides), and typechecks Remotion (`SKIP_TYPECHECK=1` to skip). It selects whole app/source/image/helper releases, preserves private unit/helper snapshots, and supports managed rollback via `ROLLBACK=1`. First canonical migration needs paused clients and separately preserved legacy units/helpers; see `docs/operations/video-factory-b1-b2-rollout.md`.
- `video-factory.service` hard-requires `video-factory-secrets.service`, both ordered after `network-online.target`, with an ExecStartPre readability check on `/run/video-factory/video-factory.env`.
- The legacy live layout mounts individual files under `/var/lib/video-factory/overrides/`; canonical repo units instead consume immutable directory releases. Migration is explicit and coordinated; see rolling handoffs for whether it has actually happened.
- Legacy repo server/TSX mirrors are retired. Current deployed-layout facts belong in rolling handoffs; do not treat canonical repo units as evidence of live migration.
- Script generation uses OpenRouter model `openai/gpt-4o` via `OPENROUTER_API_KEY` from `/run/video-factory/video-factory.env`.
- OpenAI TTS activates when BWS/runtime env supplies a valid `OPENAI_API_KEY`; non-OpenAI script keys passed through job requests must not suppress the env TTS key, and edge-tts remains the fallback on provider failure.
- Current video-factory output guardrails include duration budgeting, command cleanup, quoted-command TTS summarization, structured table/comparison prop preservation, diagram auto-enable, per-section loudnorm audio normalization, SVG-first diagrams, font-aware fallback SVG diagram label wrapping, 40% shorter section padding, generated SEO metadata, and 128k AAC delivery compression.
- Generated narration should avoid stage-direction section openers such as `Next`, `Then`, `Finally`, `Furthermore`, `Moreover`, and `Ultimately`; sanitization removes these when they appear at the start of a section.
- Render composition uses measured TTS audio for playback; the requested section duration acts as a visual floor only up to a short trailing-silence cap (`SECTION_MAX_TRAILING_SILENCE_SECONDS`, currently 0.35s), and TTS audio is silence-trimmed (`TTS_SILENCE_TRIM_FILTER`) before loudnorm, so sections never carry long dead air. Hitting the requested video length is the script generator's job: `build_prompt` enforces a mandatory per-section narration word range derived from `effective_narration_wps()` = `NARRATION_WORDS_PER_SECOND` (~2.0 base for OpenAI tts-1-hd onyx) × `tts_speed_multiplier()` (`VIDEO_FACTORY_TTS_SPEED_MULTIPLIER`, default 1.1), so narration pace and word budgets stay in sync.
- Script generation is two-stage when `VIDEO_FACTORY_ARCHITECT` is enabled (default true): an architect pass (`generate_video_blueprint`) first designs a storyboard (per-section titles, objectives, visual_hint, diagram archetypes) which `build_prompt` then embeds as a mandatory section plan; the pipeline falls back to single-pass generation if the architect call fails. The blueprint is stored as `blueprint.json` in the job dir and `architect_planned` appears in job status.
- Visual diversity is enforced at the render-family level, not the hint-string level: 'diagram'/'architecture'/'workflow' all render as diagrams, and `_enforce_visual_family_diversity` hard-caps diagram-family sections at 40% (min 1) with no two adjacent, converting excess sections to config/code/terminal/table/comparison/concept based on their available payload (and stripping diagram_nodes, since the TSX renders a diagram whenever nodes are present regardless of hint). The same rule strips stray diagram_nodes from any non-diagram-family section so the planned visual always wins.
- The script LLM routinely lowballs per-section `duration_seconds`; the fitter derives estimated duration from actual narration word count rather than that low claim. It attempts only complete sentence prefixes against the requested budget, preserving/flagging unsplittable or qualifier-sensitive overflow instead of chopping words or deleting sections. Storyboards retain per-section word targets; estimated fitting is not measured runtime certification.
- Script prompt mandates rich on-screen content: 6-14 line config/code snippets, 3-6 realistic terminal commands, 4-5 node diagrams with varied (branching/fan-in/feedback) topology and a mandatory per-node `kind`, tables/comparisons where fitting; intro is 3s and outro 5s (server constants must match the TSX `INTRO_SECONDS`/`OUTRO_SECONDS`).
- Diagram nodes carry a `kind` (service/api/database/cache/queue/gateway/client/cloud/monitor/security/etc.) that `NODE_KIND_SHAPES` maps to draw.io shapes (database→cylinder, queue→hexagon, cloud/saas→cloud, user/client→ellipse, gateway→diamond), and the fallback SVG renderer draws true component silhouettes with per-kind accent strokes so diagrams read as real infrastructure, not uniform boxes.
- Fallback SVG diagrams export with a tight content-cropped viewBox and transparent background (no full-page canvas), titles anchored just above content, and edges arc over intermediate nodes they would otherwise cross; the Remotion diagram panel sizes to the diagram instead of a fixed full-screen card.
- The composition shows chapter progress ("hint · N of M") persistently in each section's top-left header; there must be no transient overlay chips that flash at section start (enforced by `test_no_transient_chapter_chip_flash`).
- The n8n run-and-preview workflow has a gated YouTube upload path. The `Upload to YouTube` HTTP Request node uses n8n's `youTubeOAuth2Api` credential and posts `job_id` (not a file path) to the bridge; `/youtube/upload` resolves the completed job's output under `VIDEO_FACTORY_DATA_ROOT` (status must be `completed`, container `/app/data/` prefixes are mapped, paths are containment-checked inside the job dir), falls back to the job's generated SEO metadata for title/description/tags, and forwards the OAuth bearer token to `/usr/local/bin/youtube-upload` via `YOUTUBE_ACCESS_TOKEN` env with `YOUTUBE_UPLOAD_ALLOWED_DIRS` scoped to `/tmp` plus the data root for that invocation. Direct `file` bodies remain supported for `/tmp` paths only.
- Workflow POST retries stay disabled until end-to-end live qualification. Repository generation deduplicates stable keys against normalized original-request hashes; same-key/different-brief conflicts. CLI transient retries reuse one key; direct calls without identity remain new requests. Uploads serialize and reconcile saved sessions, but uncertain completion requires operator review rather than a blind new insert.
- Creative-brief transport: templates/bridge and `videojob start/run --brief-json` preserve audience, key_points, tone, draft, background_music and delivery_targets, including false/empty values. The helper validates an allowlist and includes the brief in active-job reuse. Configure script credentials in the factory service; helpers do not forward their environment key, and direct API `openai_api_key` is only a legacy script-key fallback behind the service key. Never put credentials in briefs or reuse state.
- Structured briefs also support enumerated narrative spines and 60-600 second targets (zero/null retains legacy auto behavior). Conflicting explicit minute/second units fail; equivalent units and derived/default fields preserve legacy identity. Exact seconds are authoritative for queue recovery and fractional-minute budgeting; auto architect decisions persist both units atomically. Targets are not a claim of exact encoded duration or final timeline qualification.
- Research schema 2 snapshots bounded fetched text, hashes, retrieval/unknown metadata and conservative owner groups in private atomic `research.json`; snippets alone are not evidence. Stdlib `stages/research.py` checks stable IDs, exact excerpt spans and multi-support claims, rejects unverified fallback and revalidates attribution instead of trusting cached URL lists/legacy ledgers. Unmapped hosts and unapproved repository publications remain review-only. This is excerpt provenance, not semantic truth or upload approval; structural URL checks are not a qualified fetch/network boundary.
- Claim linkage schema 1 uses a server-owned compact revalidated catalog and explicit per-section claim_ids through script generation, text-only expansion/polish and Python/Remotion composition. Invalid initial/cached references fail before downstream TTS; optional malformed rewrites are rejected transactionally with original metadata retained. Tracked caches must match current research, not self-authorize. Historical diagnostics stay legacy_untracked. Reference integrity is not semantic coverage, prepared-speech fidelity or production upload approval; IDs still identify the original ledger statement after paraphrases.
- Sections declare factual/explanatory/illustrative/unknown content_kind (missing means unknown); text rewrites cannot retag them, and illustrative sections retain spoken/visible disclosures without evidence exemptions. Each run saves exact prepared_tts.json before audio and recomputes versioned final_text_checks.json before audio/after SEO, hashing script, current evidence, prepared text, composition and SEO. Numeric/reference checks are lexical diagnostics only: semantic review defaults not_run and audio fidelity remains not_run, overall fail/unknown and upload_eligible false. Diagnostic rendering may continue; upload gating and validated audio-cache bindings are separate unfinished contracts.
- Optional semantic review uses stdlib stages/semantic.py and defaults off. Exact final surfaces/current excerpt evidence plus input/prompt hashes bind complete per-claim/per-surface verdicts; factual narration cannot be exempted, and invalid/stale/partial responses remain unresolved. Bounded single attempts use private per-input/model records (pending before call, no SDK retries); cached responses revalidate and uncertain/corrupt attempts do not auto-retry, including input reversions. Complete opinions are reviewed, not certified/calibrated; deterministic failures and upload_eligible false remain. Offline contract fixtures do not qualify model accuracy or production upload readiness.
- New narration is sentence-refitted after normalization/expansion/polish with private narration_fit.json hashes/reasons; final-text-v2 binds the current duration policy and inspects both script and prepared TTS word budgets. Cached text/audio is never silently refitted; missing/stale history remains unknown. Optional narration corrections require approved service-side USD/rate ceilings (default zero/unpriced skips), reserve privately before requests, and allow one expansion plus one polish per job without refunds/retries/fallback. Reservations assume qualified operator ceilings, not actual provider billing, and do not cap other pipeline stages. See stages/narration.py and README for fixed request bounds.
- Upload admission is shared stdlib upload_qc.py: private post-export upload_qc.json binds current artifacts/audio/media/exact metadata, but only independently reviewed release-owned qualification profiles plus current semantic/audio/media evidence can authorize new/resumed/forced uploads. The profile registry has no approved production entries until genuine qualification. Bridge checks preflight; uploader checks under the job lease before OAuth and before remote/media requests. Missing/stale/failed/unqualified QC blocks uploads while diagnostic rendering/download can complete. Direct files/force/privacy flags cannot bypass QC; dry-run is planning, not approval. Existing remote IDs remain discoverable without network; old sessions missing metadata bindings require reconciliation. Hashes/grader records are not truth certification or protection against privileged code/state rewriting.
- Speech adapter results, pronunciation mappings, and byte provenance live in stdlib `providers/tts.py`: `build_prepared_tts` (`prepare-tts-v2`) records per-section `display_text`, spoken `text`, hashes, `glossary_version`/`glossary_sha256`, reconstructible `pronunciation_mappings`, and word-level display/spoken spans in `prepared_tts.json` while keeping `code`/`command_list`/`config_snippet`/`diagram_nodes` literal in `props.json`. `generate_subtitles` uses prepared spoken text (or `build_aligned_subtitle_cues` when `normalized_alignment` is present). `aggregate_character_alignment` normalizes character-timestamp payloads into monotonic word-level `normalized_alignment` bound to prepared spoken words, while MP3-only adapters (`openai` and `edge-tts`) strictly enforce `timing_capability: "none"` and null alignment slots. Fresh runs reject mid-job provider/model/voice drift before rendering, archive raw provider bytes in private `audio/raw/section_N.mp3` before `normalize_audio_loudness`, and write private `audio/section_N.speech.json` plus `speech_provenance.json` recording `normalization_outcome` (`applied_unmeasured`/`failed`/`unknown`) and `decode`/`speech_fidelity`/`alignment` as `not_run`. Cached runs restore `(tts_provider, tts_model, tts_voice)` only when all section receipts are `byte_bound` and consistent; missing (`legacy_untracked`) or stale/mixed (`invalid_or_stale`) receipts leave identity `null` and never qualify cache reuse or upload QC.
- Repository origin policy lives in `repository_sources.py`: approved project/publisher, immutable revision and exact documentation/release-note path plus controlled plain-text acquisition are required for repository authority. Approved display/tag URLs normalize to pinned raw files without bypassing either host's network policy. Cached publisher metadata is recomputed; individual authorship/signatures are not inferred and maintainer-looking comment/PR metadata cannot grant authority. Initial profiles are historical evidence, not current-version recommendations; new profiles need reviewed metadata and tests.
- Controlled acquisition is opt-in via `VIDEO_FACTORY_RESEARCH_STRICT_FETCH` alongside enabled research. A credential-free, site-disabled child with a hard deadline validates all DNS answers, pins TCP/TLS peers, checks every redirect and reads only bounded static text/HTML (no subresources). `source_fetch.py` records observed final URL/body hash/policy; strict attribution rejects provider-managed caches. Up to eight seed URLs use this same boundary and cannot enqueue without enabled strict research; empty seeds retain old request hashes. This does not qualify browser capture or production rollout.
- `scripts/import_video_factory_workflow.py` only renders a token-injected copy (`INPUT OUTPUT` args); pushing to live n8n is a separate `PUT /api/v1/workflows/{id}` with only `name`/`nodes`/`connections`/`settings` (n8n 2.11.2 rejects `pinData`/`versionId`/`meta`). Never write token-bearing JSON into the repo.
- Full-quality repository renders use PNG frames at scale `4/3` (2560×1440), overridable with `VIDEO_FACTORY_RENDER_SCALE`; long renders remain normal, so wait windows must retain multi-minute render headroom. Consult rolling handoffs for deployed release state.
- Temporary tailnet previews can be served by binding an HTTP server to the Tailscale IP and a high port, but these are transient and should be recorded in `HANDOFF.md`, not evergreen memory.

## Workflow IDs

- `Video Factory - Run And Preview`: `4c6f5e9c-9a88-4694-8ba8-fe6d0b00bc1b` (tracks the repo template; inactive by default)
- `Video Factory - Run And Preview - Start Poll`: `5NdxBWVPaM8B63GP` (start+poll variant used for manual retests; inactive by default)

Template workflows in this repository can be imported into live n8n and may receive environment-specific runtime IDs.

## Operational Caveats

- Do not use deleted legacy workspaces or historical mirrors for video generation work; keep current work in `/home/user3/n8n_srv`.
- When tools or Superpowers skills are used, mention them clearly in progress updates and include a concise `Tools/Skills Used` line in final summaries for non-trivial work.
- Keep secrets out of committed files, keep bridge auth in environment or approved runtime secret stores.
- Git checkpoint convention: proactively announce coherent local checkpoints at verified task/phase boundaries and before accumulating the next phase/refactor. Commit only with user authorization; explicit scoped standing authorization covers completed, verified tasks without repeat prompts. Record its exact scope in rolling handoffs/the active plan, inspect explicit staged paths and preserve unrelated work. Record hashes/verification in rolling handoffs, not evergreen memory. See `AGENTS.md` → Git Checkpoints; commits do not approve pushes, deployment or destructive actions.
- Treat this file as evergreen memory only, do not record rolling status, active task state, or one-off debug chronology.
- Support artifacts under `.sisyphus/*` and `.todos/*` are operational aids, not canonical memory sources.
- The live runtime source of truth for n8n records is the n8n SQLite database path listed above.
- The systemd n8n image is intentionally pinned so upgrades are explicit and deliberate.
- Deploying video-factory overrides restarts the service and kills any in-flight render job; check for running jobs (newest `video-factory/data/job_*/status.json`) before deploying.
- Remotion TSX pacing constants (`SECTION_AUDIO_LEAD_IN_FRAMES`, `SECTION_VISUAL_TAIL_FRAMES`, `INTRO_SECONDS`, `OUTRO_SECONDS`) must match the server frame arithmetic exactly: 7/10 padding frames at 30 fps, 3s intro and 5s outro. Stdlib `stages/timeline.py` writes authoritative `timeline.json` (`timeline-v1`) with exclusive `end_frame` boundaries, `math.floor(seconds * FPS + 0.5)` rounding, 48 kHz sample conversion (`1600` samples/frame), measured `timing_transform` records (never inferred from a filter string), high-resolution word times, and deterministic beat anchors, driving `props.json`, `render_frame_range`, `subtitles.srt`/`subtitles.json`, and YouTube chapters. Cross-language timing tests cover total-frame/Root metadata parity; current MP3-only adapters remain `timing: "estimated"` until a timestamped provider is qualified.
- Repository bridge uploads are private-only; the standalone CLI defaults to private but allows explicit operator privacy choices. Publishing is separate from generation delivery. `delivery_targets: []` explicitly disables Telegram media/compression even when a chat ID is present; legacy chat-only callers retain media delivery.
- `video_factory.state` and `video_factory.timing` are stdlib-only seams; host helpers locate the canonical package in the repo or their immutable release, without importing the HTTP API/provider SDKs. API/worker/uploader/pruner share job leases and private atomic JSON state under the same service account/data root.
- Runtime inputs: digest-pinned Node 24/Bookworm, exact Remotion 4.0.424 packages via `npm ci`, hash-locked Python 3.11 requirements, build-time Chrome 144.0.7559.20 acquisition, and bundled OFL DM Sans/JetBrains Mono fonts. OS package repositories and lossy encoder output are not claimed bit-reproducible; preserve qualified immutable images and record validation evidence.
- Development qualification uses default offline unit/media tests plus opt-in real FastAPI tests (`VIDEO_FACTORY_REAL_ASGI_TESTS=1` against locked Python 3.11) and `tests/run_video_factory_container_check.py` for network-none image/mounted source/browser/frame/decode parity. Lossless stills/source hashes match exactly; lossy frame similarity is bounded and measured. CI configuration does not imply a hosted run occurred.
- Versioned delivery ledgers preserve Telegram/YouTube state, bind upload channel/media/session, and protect pending review. Legacy factory jobs without a reliable upload ledger cannot automatically re-upload. Resumable session URLs are sensitive runtime state and must never enter public responses/logs/memory.
- Repository retention defaults to dry-run, skips active/pinned/recent/locked/pending-review or uncertain-upload jobs, and records `artifacts_expired` before deletion. Expired downloads return 410; expired artifacts cannot be requeued. New admission/requeue/expensive stages enforce a configurable 5 GiB free-space floor, and existing identities remain discoverable during drain/low space. Timer enablement and deployed state belong in rolling handoffs.
- The active video-factory runtime is OpenRouter-only for script generation and reads `OPENROUTER_API_KEY` from `/run/video-factory/video-factory.env`.
- Do not store historical job IDs in `PROJECT_MEMORY.md`; use `HANDOFF.md` or `VIDEO_FACTORY_HANDOFF.md` only for active/recent job continuity.
- The n8n bridge uses `/home/user3/n8n_srv/video-factory/data` as the live video-factory data root for diagram and media paths.

### Known Non-Goals

- Do not replace the start-only workflow template with preview behavior.
- Do not rely on historical render job IDs as canonical operational references.
