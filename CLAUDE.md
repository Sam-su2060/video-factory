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

Three services work together:

| Service | Port | Container | Purpose |
|---|---|---|---|
| **n8n** | 5678 (local), 51443 (Caddy) | `docker.io/n8nio/n8n:2.11.2` | Workflow automation engine |
| **n8n-bridge** | 50092 | none (Python process) | HTTP bridge: n8n → host-side CLIs |
| **video-factory** | 50090 | `localhost/video-factory:latest` | Remotion video rendering + Python API |

**Data flow:**
```
n8n (in container) → http://10.0.2.2:50092 (bridge) → CLI tools on host
                                                      → video-factory (50090)
```

n8n reaches the host via `10.0.2.2` (slirp4netns allow_host_loopback). External access goes through Caddy at `https://clawsrv.tail6629b1.ts.net:51443`.

## Key Files

| Path | Purpose |
|---|---|
| `scripts/n8n_bridge.py` | FastAPI bridge — all bridge endpoints live here |
| `scripts/drawio_diagram.py` | Builds draw.io diagrams from structured JSON specs |
| `scripts/import_video_factory_workflow.py` | Injects `N8N_BRIDGE_TOKEN` into workflow JSON before import |
| `video-factory/build/Dockerfile` | Container build (Node 20 + Python + Remotion + FFmpeg) |
| `video-factory/build/remotion/` | Remotion project (React/TypeScript compositions) |
| `video-factory/overrides/` | Runtime overrides mounted into the container at startup |
| `workflows/` | n8n workflow JSON templates |
| `systemd/` | systemd service units for all three services |

Environment variables are loaded from `/etc/n8n/n8n.env` and the currently deployed service environment files. Never commit secrets.

## Bridge API Endpoints

All authenticated with `N8N_BRIDGE_TOKEN` header.

- `GET /health`
- `POST /diagram/render` — render draw.io diagram from JSON spec
- `POST /videojob/start` — start async render job
- `GET /videojob/status/{job_id}` — poll for completion
- `GET /videojob/download/{job_id}` — download rendered MP4
- `POST /videojob/run` — start + wait for completion
- `POST /videojob/wait` — wait + download
- `POST /youtube/upload` — upload completed video to YouTube

## Video Factory

**Building the container** (run from `video-factory/build/`):
```bash
podman build -t localhost/video-factory:latest .
```

**Remotion development** (run from `video-factory/build/remotion/`):
```bash
npm run studio       # interactive preview
npm run typecheck    # TypeScript check only
npm run render       # render to out/
```

The container mounts overrides at runtime — edit files under `video-factory/overrides/` to change server or composition behavior without rebuilding the image.

Current deployed video-factory runtime uses `/var/lib/video-factory/overrides/server.py` and Remotion override files mounted into the container. After changing repo override files, sync the deployed override path and restart `video-factory.service` when the live service must pick up changes.

## Service Management

All three services are **system** units (run as `openclawsvc`, deployed under `/etc/systemd/system/`):

```bash
systemctl status n8n n8n-bridge video-factory
sudo journalctl -u n8n-bridge -f
```

Service units are in `systemd/`. To deploy changes, copy the unit file then reload (requires sudo):
```bash
sudo cp systemd/n8n-bridge.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl restart n8n-bridge
```

The live bridge runs a deployed copy of `scripts/n8n_bridge.py` at `/usr/local/bin/n8n-bridge`; after changing the repo script, copy it there and restart the service.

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
