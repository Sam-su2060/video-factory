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
- `video-factory/build/`: video-factory build context (Dockerfile, remotion/, requirements.txt)
- `video-factory/overrides/`: runtime overrides mounted into container (server.py, Root.tsx, AgentSkillsVideo.tsx)
- `video-factory/data/`: rendered video job outputs (one subdirectory per job)
- `/etc/systemd/system/video-factory.service`: systemd unit for the video-factory container

## Project Structure

- `scripts/`: host-side bridge and helper CLIs.
- `systemd/`: repo copies of service units; deployed units may live under `/etc/systemd/system/` or user service locations depending on service.
- `workflows/`: n8n workflow JSON templates, including start-only and run-and-preview variants; the run-and-preview workflow includes a manual-gated YouTube upload path through the n8n bridge.
- `tests/`: Python regression tests for bridge, workflow, videojob, memory, and video-factory server behavior.
- `docs/superpowers/specs/` and `docs/superpowers/plans/`: design and implementation planning artifacts.
- `video-factory/build/`: container build context, canonical build-side server/remotion files, Dockerfile, requirements.
- `video-factory/overrides/`: repo override source for live-mounted server/remotion behavior.
- `video-factory/data/`: generated job artifacts; ignored in git and expected to grow until manually cleaned.
- `.opencode/skills/`: project-local Superpowers skill definitions that are safe to version; `.opencode/node_modules/` remains ignored.

## Runtime Model

- `video-factory.service` runs rootless podman as `openclawsvc` and publishes the API on host loopback `127.0.0.1:50090`.
- All three services (`n8n`, `n8n-bridge`, `video-factory`) are system units under `/etc/systemd/system/` running as `openclawsvc`; the live bridge executes a deployed copy of `scripts/n8n_bridge.py` at `/usr/local/bin/n8n-bridge`, so bridge changes require copying there and restarting `n8n-bridge.service` (sudo).
- Auth fails closed: when `N8N_BRIDGE_TOKEN` is unset, the bridge and the video-factory API reject all non-`/health` requests. Development-only escape hatches: `N8N_BRIDGE_ALLOW_INSECURE=1` (bridge) and `VIDEO_FACTORY_ALLOW_INSECURE=1` (video-factory). `/health` is auth-exempt on both services.
- All pipeline subprocesses (ffmpeg/ffprobe/Remotion) run through `run_subprocess()`, which starts a new session and SIGKILLs the process group on timeout (rc 124): `VIDEO_FACTORY_FFPROBE_TIMEOUT` 120s, `VIDEO_FACTORY_FFMPEG_TIMEOUT` 3600s, `VIDEO_FACTORY_RENDER_TIMEOUT` 7200s. The worker loop body is exception-guarded, `/generate` and requeue call `ensure_worker_thread()`, and `/health` exposes `worker_alive`.
- `/download/{job_id}` and `/youtube/{job_id}` require job status `completed` (409 otherwise, 404 with no status.json) so failed or in-flight jobs never serve partial outputs. Bridge download proxying, videojob downloads (`.part` + atomic rename), and the YouTube upload PUT body are all streamed, never whole-file buffered.
- Cached `diagram_assets.json` paths point under Remotion `public/generated/{job_id}`, which is wiped after each render; `restore_cached_diagram_assets()` re-stages them from the durable `job_dir/diagrams` copies on requeue and regenerates when restoration fails.
- `build/` and `overrides/` copies of `server.py`, `Root.tsx`, and `AgentSkillsVideo.tsx` must stay byte-identical (enforced by `BuildOverrideParityTest` and by the deploy script's `cmp` gate).
- `scripts/deploy_video_factory_overrides.sh` aborts when any job is queued/running (`FORCE=1` overrides), verifies build/overrides parity, and typechecks the Remotion project (`SKIP_TYPECHECK=1` to skip). Host helper deploys: `scripts/n8n_bridge.py` → `/usr/local/bin/n8n-bridge`, `scripts/videojob.py` → `/usr/local/bin/videojob`, `scripts/youtube-upload` → `/usr/local/bin/youtube-upload`; keep them synced or live behavior silently lags the repo.
- `video-factory.service` hard-requires `video-factory-secrets.service`, both ordered after `network-online.target`, with an ExecStartPre readability check on `/run/video-factory/video-factory.env`.
- The live container mounts `/var/lib/video-factory/overrides/server.py` to `/app/server.py`; repo changes under `video-factory/overrides/` are not live until copied to the deployed override path and the service is restarted.
- `video-factory/build/server.py` and `video-factory/overrides/server.py` should stay synced unless deliberately testing a build-only or override-only change.
- Script generation uses OpenRouter model `openai/gpt-4o` via `OPENROUTER_API_KEY` from `/run/video-factory/video-factory.env`.
- OpenAI TTS activates when BWS/runtime env supplies a valid `OPENAI_API_KEY`; non-OpenAI script keys passed through job requests must not suppress the env TTS key, and edge-tts remains the fallback on provider failure.
- Current video-factory output guardrails include duration budgeting, command cleanup, quoted-command TTS summarization, structured table/comparison prop preservation, diagram auto-enable, per-section loudnorm audio normalization, SVG-first diagrams, font-aware fallback SVG diagram label wrapping, 40% shorter section padding, generated SEO metadata, and 128k AAC delivery compression.
- Generated narration should avoid stage-direction section openers such as `Next`, `Then`, `Finally`, `Furthermore`, `Moreover`, and `Ultimately`; sanitization removes these when they appear at the start of a section.
- Render composition uses measured TTS audio for playback; the requested section duration acts as a visual floor only up to a short trailing-silence cap (`SECTION_MAX_TRAILING_SILENCE_SECONDS`, currently 0.35s), and TTS audio is silence-trimmed (`TTS_SILENCE_TRIM_FILTER`) before loudnorm, so sections never carry long dead air. Hitting the requested video length is the script generator's job: `build_prompt` enforces a mandatory per-section narration word range derived from `effective_narration_wps()` = `NARRATION_WORDS_PER_SECOND` (~2.0 base for OpenAI tts-1-hd onyx) × `tts_speed_multiplier()` (`VIDEO_FACTORY_TTS_SPEED_MULTIPLIER`, default 1.1), so narration pace and word budgets stay in sync.
- Script generation is two-stage when `VIDEO_FACTORY_ARCHITECT` is enabled (default true): an architect pass (`generate_video_blueprint`) first designs a storyboard (per-section titles, objectives, visual_hint, diagram archetypes) which `build_prompt` then embeds as a mandatory section plan; the pipeline falls back to single-pass generation if the architect call fails. The blueprint is stored as `blueprint.json` in the job dir and `architect_planned` appears in job status.
- Visual diversity is enforced at the render-family level, not the hint-string level: 'diagram'/'architecture'/'workflow' all render as diagrams, and `_enforce_visual_family_diversity` hard-caps diagram-family sections at 40% (min 1) with no two adjacent, converting excess sections to config/code/terminal/table/comparison/concept based on their available payload (and stripping diagram_nodes, since the TSX renders a diagram whenever nodes are present regardless of hint). The same rule strips stray diagram_nodes from any non-diagram-family section so the planned visual always wins.
- The script LLM routinely lowballs per-section `duration_seconds`; `_fit_sections_to_duration_budget` therefore derives duration from the actual narration length (words / `effective_narration_wps()`) when the claimed duration is lower, and trims narration against the per-section budget (target seconds / section count), never against the LLM's claimed duration. The storyboard plan embeds an explicit "write N-M narration words" target on every section line, and the prompt mandates honest duration_seconds values.
- Script prompt mandates rich on-screen content: 6-14 line config/code snippets, 3-6 realistic terminal commands, 4-5 node diagrams with varied (branching/fan-in/feedback) topology and a mandatory per-node `kind`, tables/comparisons where fitting; intro is 3s and outro 5s (server constants must match the TSX `INTRO_SECONDS`/`OUTRO_SECONDS`).
- Diagram nodes carry a `kind` (service/api/database/cache/queue/gateway/client/cloud/monitor/security/etc.) that `NODE_KIND_SHAPES` maps to draw.io shapes (database→cylinder, queue→hexagon, cloud/saas→cloud, user/client→ellipse, gateway→diamond), and the fallback SVG renderer draws true component silhouettes with per-kind accent strokes so diagrams read as real infrastructure, not uniform boxes.
- Fallback SVG diagrams export with a tight content-cropped viewBox and transparent background (no full-page canvas), titles anchored just above content, and edges arc over intermediate nodes they would otherwise cross; the Remotion diagram panel sizes to the diagram instead of a fixed full-screen card.
- The composition shows chapter progress ("hint · N of M") persistently in each section's top-left header; there must be no transient overlay chips that flash at section start (enforced by `test_no_transient_chapter_chip_flash`).
- The n8n run-and-preview workflow has a gated YouTube upload path. The `Upload to YouTube` HTTP Request node uses n8n's `youTubeOAuth2Api` credential and posts `job_id` (not a file path) to the bridge; `/youtube/upload` resolves the completed job's output under `VIDEO_FACTORY_DATA_ROOT` (status must be `completed`, container `/app/data/` prefixes are mapped, paths are containment-checked inside the job dir), falls back to the job's generated SEO metadata for title/description/tags, and forwards the OAuth bearer token to `/usr/local/bin/youtube-upload` via `YOUTUBE_ACCESS_TOKEN` env with `YOUTUBE_UPLOAD_ALLOWED_DIRS` scoped to `/tmp` plus the data root for that invocation. Direct `file` bodies remain supported for `/tmp` paths only.
- Workflow templates must not enable `retryOnFail` on non-idempotent HTTP nodes: `Start Video Job` (each `/generate` creates a new job) and `Upload to YouTube` (retries can publish duplicates). Polling/download GET nodes may retry.
- `scripts/import_video_factory_workflow.py` only renders a token-injected copy (`INPUT OUTPUT` args); pushing to live n8n is a separate `PUT /api/v1/workflows/{id}` with only `name`/`nodes`/`connections`/`settings` (n8n 2.11.2 rejects `pinData`/`versionId`/`meta`). Never write token-bearing JSON into the repo.
- Long renders are normal because Remotion renders at `--scale 1.5` with PNG frames; wait windows should allow up to 40 minutes or more for multi-minute videos.
- Temporary tailnet previews can be served by binding an HTTP server to the Tailscale IP and a high port, but these are transient and should be recorded in `HANDOFF.md`, not evergreen memory.

## Workflow IDs

- `Video Factory - Run And Preview`: `4c6f5e9c-9a88-4694-8ba8-fe6d0b00bc1b` (tracks the repo template; inactive by default)
- `Video Factory - Run And Preview - Start Poll`: `5NdxBWVPaM8B63GP` (start+poll variant used for manual retests; inactive by default)

Template workflows in this repository can be imported into live n8n and may receive environment-specific runtime IDs.

## Operational Caveats

- Do not use deleted legacy workspaces or historical mirrors for video generation work; keep current work in `/home/user3/n8n_srv`.
- When tools or Superpowers skills are used, mention them clearly in progress updates and include a concise `Tools/Skills Used` line in final summaries for non-trivial work.
- Keep secrets out of committed files, keep bridge auth in environment or approved runtime secret stores.
- Treat this file as evergreen memory only, do not record rolling status, active task state, or one-off debug chronology.
- Support artifacts under `.sisyphus/*` and `.todos/*` are operational aids, not canonical memory sources.
- The live runtime source of truth for n8n records is the n8n SQLite database path listed above.
- The systemd n8n image is intentionally pinned so upgrades are explicit and deliberate.
- Deploying video-factory overrides restarts the service and kills any in-flight render job; check for running jobs (newest `video-factory/data/job_*/status.json`) before deploying.
- Remotion TSX pacing constants (`SECTION_AUDIO_LEAD_IN_FRAMES`, `SECTION_VISUAL_TAIL_FRAMES`, `INTRO_SECONDS`, `OUTRO_SECONDS`) must stay aligned with the server's seconds-based budget constants; parity is enforced by tests in `tests/test_remotion_visual_contract.py`.
- The active video-factory runtime is OpenRouter-only for script generation and reads `OPENROUTER_API_KEY` from `/run/video-factory/video-factory.env`.
- Do not store historical job IDs in `PROJECT_MEMORY.md`; use `HANDOFF.md` or `VIDEO_FACTORY_HANDOFF.md` only for active/recent job continuity.
- The n8n bridge uses `/home/user3/n8n_srv/video-factory/data` as the live video-factory data root for diagram and media paths.

### Known Non-Goals

- Do not replace the start-only workflow template with preview behavior.
- Do not rely on historical render job IDs as canonical operational references.
