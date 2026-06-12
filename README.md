# n8n Video Factory

This workspace is the source of truth for the local `n8n` service, bridge,
video factory runtime, workflow templates, and rendered video job data.

## Services

- `n8n.service` exposes the n8n editor on `http://127.0.0.1:5678`
- `n8n-bridge.service` exposes helper endpoints on `http://127.0.0.1:50092`
- Caddy exposes n8n externally at `https://clawsrv.tail6629b1.ts.net:51443`

Inside n8n HTTP Request nodes, use host address `http://10.0.2.2` to reach
localhost services on the host machine.

## Bridge endpoints

If `N8N_BRIDGE_TOKEN` is set, send it as `X-N8N-Bridge-Token`.

- `GET /health`
- `POST /diagram/render`
- `GET /videojob/status/{job_id}`
- `GET /videojob/download/{job_id}`
- `POST /videojob/start`
- `POST /videojob/run`
- `POST /videojob/wait`
- `POST /youtube/upload`

## Example payloads

Start a render job:

```json
{
  "topic": "How MCP helps agent workflows",
  "duration_minutes": 5,
  "render_drawio_diagrams": true,
  "telegram_chat_id": "1058994312"
}
```

Render local diagram assets from a structured spec:

```json
{
  "job_id": "job_ab12cd34",
  "base_name": "agent-workflow-overview",
  "export_formats": ["svg", "png"],
  "diagram_spec": {
    "title": "Agent Video Pipeline",
    "preset": "16:9",
    "nodes": [
      {"id": "idea", "label": "Topic", "shape": "rounded", "x": 80, "y": 180},
      {"id": "plan", "label": "Script + Diagram Plan", "shape": "process", "x": 400, "y": 180},
      {"id": "render", "label": "Video Render", "shape": "rectangle", "x": 760, "y": 180}
    ],
    "edges": [
      {"from": "idea", "to": "plan", "label": "brief"},
      {"from": "plan", "to": "render", "label": "assets"}
    ]
  }
}
```

Wait for completion and get the local MP4 path:

```json
{
  "job_id": "job_ab12cd34",
  "wait_secs": 900,
  "poll_interval": 5
}
```

Upload a rendered MP4 to YouTube:

```json
{
  "job_id": "job_ab12cd34",
  "privacy_status": "unlisted",
  "dry_run": false
}
```

Passing `job_id` is preferred: the bridge resolves the completed job's YouTube-ready output itself and falls back to the job's generated SEO metadata for `title`, `description`, and `tags` (any of which you can still override in the body). A direct `file` path is also accepted, but only for paths inside the uploader allowlist (`/tmp` by default).

Example diagram response:

```json
{
  "ok": true,
  "drawio_file": "/tmp/n8n-diagrams/job_ab12cd34/agent-workflow-overview.drawio",
  "exports": {
    "svg": "/tmp/n8n-diagrams/job_ab12cd34/agent-workflow-overview.svg",
    "png": "/tmp/n8n-diagrams/job_ab12cd34/agent-workflow-overview.png"
  },
  "warnings": [],
  "used_drawio_cli": true,
  "output_dir": "/tmp/n8n-diagrams/job_ab12cd34"
}
```

## Recommended n8n workflow shape

1. Trigger from `Schedule`, `Webhook`, or Telegram later when you have a public webhook URL.
2. Build research/title/script metadata in n8n or via a separate LLM step.
3. Use an LLM or agent node to decide whether a scene needs a diagram and emit a `diagram_spec` JSON object.
4. For external/manual diagram generation, call `POST http://10.0.2.2:50092/diagram/render` to create `.drawio` plus `SVG`/`PNG` assets.
5. For integrated renders, call `POST http://10.0.2.2:50092/videojob/start` with `render_drawio_diagrams: true` so the video factory generates section diagrams during the render pipeline.
6. Carry the returned job metadata and later status fields forward in workflow data.
7. Use n8n `Wait` + `HTTP Request` to poll `GET http://10.0.2.2:50092/videojob/status/{job_id}`.
8. When complete, call `POST http://10.0.2.2:50092/videojob/wait` once to download the MP4 to `/tmp`.
9. Add an approval gate.
10. Call `POST http://10.0.2.2:50092/youtube/upload` with the `job_id` after approval. Do not enable n8n retries on the start or upload nodes — they are not idempotent.
11. Notify via Telegram, email, or another n8n node.

Integrated draw.io rendering is now opt-in through `render_drawio_diagrams`. The video factory still falls back to its built-in diagram renderer if a draw.io export fails for a section.

## Preview Workflow Template

Use `workflows/video-factory-run-and-preview.json` when you want the simplest portal-friendly manual workflow:

1. Edit `Video Inputs.topic` in the n8n portal.
2. Run the workflow manually.
3. `Start Video Job` queues the render, then a `Wait` + `Check Status` loop polls until the job completes (long renders are normal: with `--scale 1.5` and PNG frames a multi-minute video can take 30-40+ minutes).
4. `Download MP4` fetches the final video as binary data through the authenticated n8n bridge.
5. Open the binary `data` field from `Preview Summary` in the execution view to preview or download the MP4.
6. Optionally set `upload_to_youtube` to `true` to push the result through the gated `Upload to YouTube` node, which posts the `job_id` to the bridge.

Keep using `workflows/video-factory-start-render.json` if you want a lighter start-only workflow that returns quickly with a `job_id`.

## Recommended LLM prompt for diagram planning

Use your LLM node to output only JSON in this shape:

```text
You are planning diagram assets for a short explainer video.
Choose only diagrams that genuinely improve clarity.
Return JSON with this schema:
{
  "title": "short diagram title",
  "preset": "16:9",
  "nodes": [
    {"id": "short-id", "label": "visible label", "shape": "rounded"}
  ],
  "edges": [
    {"from": "source-id", "to": "target-id", "label": "optional label"}
  ]
}

Rules:
- Prefer 3-7 nodes.
- Use short labels that are readable on video.
- Pick from shapes: rectangle, rounded, process, ellipse, diamond, triangle, hexagon, cylinder, cloud, note, text.
- Use edges only when they improve the explanation.
- If a diagram is not helpful, return the smallest valid JSON for a single note saying no diagram is needed.
```

## Agent Memory

Use repository memory files as the source of team continuity:

- `AGENTS.md`: startup contract and memory policy.
- `PROJECT_MEMORY.md`: evergreen facts, stable conventions, and durable constraints.
- `HANDOFF.md`: rolling execution state, current focus, blockers, and next actions.

Startup routine and update boundaries:

1. Run `td usage --new-session` at conversation start, or after `/clear`.
2. Read `AGENTS.md`, then read `PROJECT_MEMORY.md` and `HANDOFF.md` before making changes.
3. Update `PROJECT_MEMORY.md` only when a fact should remain true across sessions.
4. Update `HANDOFF.md` when task state changes, blockers appear, or next actions change.

Optional personal global layer:

- `~/.config/opencode/AGENTS.md` can hold your personal defaults outside this repository.
- Keep repository policy in repo files so the team shares one committed memory contract.

Supplemental continuity tools:

- `opencode export` and `opencode import` can move session context between environments.
- `opencode --continue` can resume a previous CLI session.
- These commands are supplemental tools, they do not replace committed repository memory files.
- For this file-backed, non-git workflow, run `python3 /home/user3/n8n_srv/scripts/check_memory_setup.py` as the minimum acceptance gate before treating memory setup changes as complete.

## Notes

- Local editor access remains on `127.0.0.1:5678`.
- External GUI access is available through Caddy at `https://clawsrv.tail6629b1.ts.net:51443`.
- Telegram trigger nodes in n8n will need a public `WEBHOOK_URL` later.
- The bridge reuses `/usr/local/bin/videojob` and `/usr/local/bin/youtube-upload`.
- Local diagram rendering uses `scripts/drawio_diagram.py` and writes under `DRAWIO_OUTPUT_ROOT` which defaults to `/tmp/n8n-diagrams`.
- If `drawio` is installed and the host is headless, the renderer will try `xvfb-run -a drawio ...` automatically.
- The systemd service is pinned to `docker.io/n8nio/n8n:2.11.2` so upgrades are explicit.
- Workflow templates under `workflows/` use `__N8N_BRIDGE_TOKEN__` as a placeholder; render them with `scripts/import_video_factory_workflow.py` before CLI import so the live bridge token is injected without committing secrets.
