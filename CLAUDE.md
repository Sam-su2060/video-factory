# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Behavioral Guidelines

Before writing or editing code, read [`CODING_GUIDELINES.md`](./CODING_GUIDELINES.md) for project-wide behavioral expectations.

## Memory System — Read First

This repo uses a file-backed agent memory system. Before starting any task, read these files in order:

1. **`AGENTS.md`** — startup contract and memory protocol
2. **`CLAUDE.md`** — this file, Claude-specific architecture and operations guidance
3. **`PROJECT_MEMORY.md`** — evergreen facts, conventions, stable constraints
4. **`HANDOFF.md`** — current focus, blockers, and next actions
5. **`VIDEO_FACTORY_HANDOFF.md`** — required for video-factory, rendering, TTS, n8n preview, or generated-job quality work

Update `HANDOFF.md` whenever status, blockers, or next actions change. Update `VIDEO_FACTORY_HANDOFF.md` for video-factory render/TTS/preview state. Update `PROJECT_MEMORY.md` only for durable facts. Never store secrets or tokens in memory files. Do not put historical job IDs in `PROJECT_MEMORY.md`; current active/generated job IDs may be noted only in rolling handoff files when needed for continuity.

Validate memory files with:
```bash
python3 /home/user3/n8n_srv/scripts/check_memory_setup.py
```

## Architecture

Six systemd services work together:

| Service | Port | Runtime | Purpose |
|---|---|---|---|
| **n8n** | 5678 (local), 51443 (Caddy) | `docker.io/n8nio/n8n:2.11.2` (`user3`) | Workflow automation engine |
| **n8n-bridge** | 50092 | Host Python (`openclawsvc`) | HTTP bridge: n8n → host-side CLIs & video-factory |
| **video-factory** | 50090 | Rootless Podman (`openclawsvc`) | Remotion video rendering + Python API |
| **kokoro-tts** | 50093 (local), 50493 (Caddy) | Host Python (`openclawsvc`) | Local Kokoro-82M ONNX TTS service (54 voices) |
| **video-factory-studio** | 50094 (local), 50494 (Caddy) | Host Python (`openclawsvc`) | Tailnet Studio UI, defaults store, preview & Telegram notifier |
| **video-factory-secrets** | — (oneshot) | Root → `/run/video-factory/*.env` | Fetches BWS secrets via `LoadCredentialEncrypted` |

**Data flow:**
```
n8n (in container, user3) → http://10.0.2.2:50092 (bridge, openclawsvc) → CLI tools on host
                                                                        → video-factory (50090) → kokoro-tts (10.0.2.2:50093)
Studio UI (50094 / :50494) → n8n webhooks (5678) & video-factory (50090) & Telegram Bot API
```

n8n reaches the host via `10.0.2.2` (slirp4netns allow_host_loopback). External Tailnet access goes through Caddy at `https://clawsrv.tail6629b1.ts.net:51443` (n8n), `:50494` (Studio), and `:50493` (Kokoro gallery).

## Key Files

| Path | Purpose |
|---|---|
| `scripts/n8n_bridge.py` | Python `ThreadingHTTPServer` bridge — all bridge endpoints live here |
| `scripts/video_factory_studio.py` | Tailnet Studio UI, defaults manager, media range streaming, Telegram notifier |
| `scripts/kokoro_tts_service.py` | Local Kokoro-82M ONNX TTS HTTP server + voice gallery |
| `scripts/drawio_diagram.py` | Builds draw.io diagrams from structured JSON specs |
| `scripts/import_video_factory_workflow.py` | Injects `N8N_BRIDGE_TOKEN` into workflow JSON before import |
| `scripts/fetch_video_factory_env.sh` | BWS secret fetcher deployed to `/usr/local/libexec/video-factory/fetch_video_factory_env.sh` |
| `scripts/deploy_video_factory_overrides.sh` | Guarded release activation & rollback (`video-factory`, `n8n-bridge`, `video-factory-studio`, conditional `kokoro-tts`) |
| `video-factory/build/Dockerfile` | Digest-pinned Node 24/Trixie (`node:24-trixie`, FFmpeg `>=7.1.5` CVE-2026-8461 check) + locked Python/Remotion/Tesseract build |
| `video-factory/app/video_factory/` | Canonical Python package; server assembly plus stdlib state/timing/stage seams |
| `video-factory/remotion/` | Canonical Remotion project, lockfile and licensed local fonts |
| `scripts/video_factory_release.py` | Immutable source/image/dependency manifests and atomic release selection |
| `workflows/` | n8n workflow JSON templates |
| `systemd/` | systemd service units for all services |
| `memory/archive/` | Archived historical rolling handoff logs (reference only, not active memory inputs) |

Environment variables are loaded from `/etc/n8n/n8n.env` and `/run/video-factory/{video-factory,telegram}.env`. Never commit secrets.

## Bridge API Endpoints

All authenticated with `N8N_BRIDGE_TOKEN` header (except `GET /health`).

- `GET /health`
- `POST /diagram/render` — render draw.io diagram from JSON spec
- `GET /topics` — list Topic Scout ledger entries
- `POST /topics/scout` — run Trending AI Topic Scout
- `GET /style/playbook` — inspect Style Playbook patterns & scouted observations
- `GET /style/watchlist` — list Style Scout reference channels
- `POST /style/scout` — run API-only YouTube Packaging & Style Scout
- `GET /videojob/status/{job_id}` — poll status (`?view=preview` returns strict allowlist projection)
- `GET /videojob/download/{job_id}` — download rendered MP4
- `POST /videojob/start` — start async render job
- `POST /videojob/run` — start + wait for completion
- `POST /videojob/wait` — wait + download
- `POST /youtube/upload` — upload completed video to YouTube

The repository upload route requires private privacy; publishing is a separate operator action. Deployed helpers and workflow copies must be updated together before live behavior changes. Full-quality repository renders default to 2560×1440 (scale `4/3`) for 16:9 and 1080×1920 for 9:16 Shorts; frame-based timing and estimated caption provenance are covered by the fixtures in `tests/fixtures/video_factory/README.md`.

Generation supports stable idempotency keys and original-brief hash conflicts. Upload state is durable/private and legacy jobs require reconciliation before re-upload. Host helpers import `video_factory.state`, never the API/provider SDKs. Retain the A3–A5 operational gates; do not deploy new server code alone or enable retention without reviewing protected jobs.

## Video Factory

**Building an isolated candidate** (run from the repository root; never replace production `latest` for qualification):
```bash
podman build --iidfile /tmp/opencode/video-factory.iid -t localhost/video-factory:candidate -f video-factory/build/Dockerfile video-factory
```

**Remotion development** (Node version in `.node-version`; run from `video-factory/remotion/`):
```bash
npm run studio       # interactive preview
npm run typecheck    # TypeScript check only
npm run render       # render to out/
```

Edit canonical source only. Legacy repo build/override source copies are retired. The live `/var/lib/video-factory/current/` release layout mounts the package directory and complete Remotion source tree read-only without hiding installed dependencies/public assets; see `HANDOFF.md` for the currently active release hash.

## Service Management

`n8n.service` runs as `user3`; `n8n-bridge`, `video-factory`, `video-factory-studio`, and `kokoro-tts` run as `openclawsvc` (all system units under `/etc/systemd/system/`):

```bash
systemctl status n8n n8n-bridge video-factory video-factory-studio kokoro-tts caddy
sudo journalctl -u n8n-bridge -f
```

Service units are in `systemd/`. To deploy unit changes, copy the unit file then reload (requires sudo):
```bash
sudo cp systemd/n8n-bridge.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl restart n8n-bridge
```

Live host helpers run from the active immutable release via `/var/lib/video-factory/current/helpers/...` (with `/usr/local/bin/{n8n-bridge,videojob,youtube-upload}` symlinked to `current/helpers/`); stage via `scripts/video_factory_release.py` and activate/roll back with `scripts/deploy_video_factory_overrides.sh`.

Auth fails closed: with no `N8N_BRIDGE_TOKEN` configured, the bridge and video-factory reject all non-`/health` requests. The development-only overrides are `N8N_BRIDGE_ALLOW_INSECURE=1` (bridge) and `VIDEO_FACTORY_ALLOW_INSECURE=1` (video-factory).

## Workflow Import

`scripts/import_video_factory_workflow.py` only renders a token-injected copy of a workflow template — it does **not** call the n8n API:
```bash
N8N_BRIDGE_TOKEN=<token> python3 scripts/import_video_factory_workflow.py workflows/<file>.json /tmp/<file>.rendered.json
```

Push the rendered `nodes`/`connections`/`settings` to n8n yourself via `PUT /api/v1/workflows/{id}` with the `X-N8N-API-KEY` header (key in `/etc/n8n/n8n.env`; n8n 2.11.2 rejects extra top-level fields like `pinData`, `versionId`, `meta`). Never write token-bearing JSON into the repo.

## Diagram Rendering

`drawio_diagram.py` accepts structured JSON specs and supports:
- **Presets:** `16:9`, `4:3`, `a4`, `letter`, `square`
- **Shapes:** rectangle, rounded, process, ellipse, diamond, triangle, hexagon, cylinder, cloud, note, text
- **Outputs:** SVG, PNG, PDF

See `README.md` for the full JSON payload schema and example LLM planning prompt.
