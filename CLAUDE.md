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
| `scripts/n8n_bridge.py` | Python `ThreadingHTTPServer` bridge — all bridge endpoints live here |
| `scripts/drawio_diagram.py` | Builds draw.io diagrams from structured JSON specs |
| `scripts/import_video_factory_workflow.py` | Injects `N8N_BRIDGE_TOKEN` into workflow JSON before import |
| `video-factory/build/Dockerfile` | Digest-pinned Node 24/Bookworm + locked Python/Remotion/FFmpeg build |
| `video-factory/app/video_factory/` | Canonical Python package; server assembly plus stdlib state/timing seams |
| `video-factory/remotion/` | Canonical Remotion project, lockfile and licensed local fonts |
| `scripts/video_factory_release.py` | Immutable source/image/dependency manifests and atomic release selection |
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

The repository upload route requires private privacy; publishing is a separate operator action. Deployed helpers and workflow copies must be updated together before live behavior changes. Full-quality repository renders default to 2560×1440 (scale `4/3`); frame-based timing and estimated caption provenance are covered by the fixtures in `tests/fixtures/video_factory/README.md`.

Generation supports stable idempotency keys and original-brief hash conflicts. Upload state is durable/private and legacy jobs require reconciliation before re-upload. Host helpers import `video_factory.state`, never the API/provider SDKs. Follow `docs/operations/video-factory-b1-b2-rollout.md` for canonical release migration, and retain the A3–A5 operational gates; do not deploy new server code alone or enable retention without reviewing protected jobs.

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

Edit canonical source only. Legacy repo build/override source copies are retired. The repo unit mounts the package directory and complete Remotion source tree from an immutable release, without hiding installed dependencies/public assets. The currently deployed old layout is unchanged until the separately approved migration; consult rolling handoffs rather than assuming repository units are live.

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

The live bridge may still run the legacy `/usr/local/bin/n8n-bridge` copy. The canonical repo unit uses `/var/lib/video-factory/current/helpers/n8n_bridge.py`; migrate helpers, units and package together, not one file at a time.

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
