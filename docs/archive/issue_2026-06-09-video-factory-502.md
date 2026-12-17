# Issue: n8n "Run Video Job" node returns HTTP 502 Bad gateway

**Date opened:** 2026-06-09 19:21 UTC
**Severity:** Production — workflow runs fail mid-job
**Workflow:** `Video Factory - Run And Preview` (see `workflows/video-factory-run-and-preview.json`)
**Failing node:** `Run Video Job` (HTTP request node, POST to bridge)
**Reporter:** user (via dashboard)

---

## Symptom

The n8n workflow "Run Video Job" node returns:

```
Problem in node 'Run Video Job'
Bad gateway - the service failed to handle your request
```

`n8n_execution_id` is whatever the user just triggered. The user reports this is happening "again" (today) and previously.

## What is the 502

The `n8n-bridge` at `http://10.0.2.2:50092/videojob/run` is a thin Python service that:

1. Validates `X-N8N-Bridge-Token`
2. Builds a `videojob run …` command
3. Runs the command as a subprocess
4. Maps the exit code to an HTTP status via `_command_http_status()` — **any non-zero exit becomes 502**

So **502 = "the underlying `videojob` command exited non-zero."** The actual root cause lives one layer deeper, in the video-factory container at port 50090.

See `scripts/n8n_bridge.py:92-97` (the mapping function) and `scripts/n8n_bridge.py:349-351` (the response handler).

## Recent jobs (newest first) in `video-factory/data/`

| job_id | status | stage | dur(s) | secs | diag | error |
|---|---|---|---:|---:|---:|---|
| `job_d1e5772b` | completed | finalize | 100 | 4 | 1 | — |
| `job_f0192948` | completed | finalize | 77 | 4 | 0 | — |
| `job_f0bc3749` | **failed** | render | 137 | 5 | 0 | Chrome OOM (screenshot) |
| `job_07034d1d` | **failed** | render | 129 | 4 | 4 | Target closed → Chrome OOM |
| `job_33d1ed8a` | completed | finalize | 118 | 4 | 1 | — |
| `job_a505a1da` | completed | finalize | 114 | 4 | 0 | — |
| `job_679ead14` | completed | finalize | 79 | 4 | 3 | — |
| `job_c5b4e645` | completed | finalize | 157 | 5 | 0 | — |
| `job_fc4c081b` | **failed** | render | 178 | 6 | 1 | ReferenceError: subtitle is not defined |
| `job_0bb12b9c` | **failed** | render | 217 | 6 | 2 | "Maximum for --concurrency is 2 (number of cores on this system)" |
| `job_6e67899e` | completed | finalize | 192 | 7 | 2 | — |
| `job_28beaeee` | completed | finalize | 124 | 5 | 0 | — |

(`secs` = section_total, `diag` = diagram_total)

### Last failure timestamps (UTC)

- `job_d1e5772b` (last success): started `19:06:16`, completed `19:14:12`
- `job_07034d1d` (the OOM 4-diagram job): started `18:13:36`, failed `18:19:59`
- `job_f0bc3749`: started `18:22:38`, failed in render
- `job_fc4c081b` and `job_0bb12b9c`: failed earlier in the day (April/May timeframes)

There is **no new job in `video-factory/data/` after `19:14:12`**. The user's "just now" 502 may be the n8n UI surfacing an old execution, not a brand-new render failure.

## Full error strings (from the failed jobs' `status.json`)

### `job_07034d1d` — the canonical OOM 502
```
render command failed (rc=1): ProtocolError: Protocol error (Page.bringToFront): Target closed.
https://www.remotion.dev/docs/target-closed
    at CDPSession._onClosed (.../@remotion/renderer/dist/browser/Connection.js:224:42)
    at #onClose (.../@remotion/renderer/dist/browser/Connection.js:131:21)
    at WebSocket.<anonymous> (.../@remotion/renderer/dist/browser/NodeWebSocketTransport.js:63:30)
...
The browser crashed while rendering frame 2581, retrying 1 more times. Learn more about this error under https://www.remotion.dev/docs/target-closed
The browser crashed while rendering frame 2582, retrying 1 more times.
Error: Could not take a screenshot because Google Chrome ran out of memory or disk space.
Decrease the concurrency to use less RAM.
    at screenshotTask (.../@remotion/renderer/dist/screenshot-task.js:81:19)
```

### `job_f0bc3749` — same OOM family
```
render command failed (rc=1): Error: Could not take a screenshot because Google Chrome ran out of memory or disk space. Decrease the concurrency to use less RAM.
```

### `job_fc4c081b` — code bug
```
render command failed (rc=1): ReferenceError: subtitle is not defined
```

### `job_0bb12b9c` — different concurrency issue
```
render command failed (rc=1): Error: Maximum for --concurrency is 2 (number of cores on this system)
    at get-concurrency.js:1:1
    at /app/remotion/node_modules/@remotion/renderer/dist/composition.js:48:23
```

## Stack and config

- **video-factory container** (`localhost/video-factory:latest`) — port 50090
  - Cores: 2 (the cgroup is `--cpus=2` via systemd unit `systemd/video-factory.service`)
  - Memory: no explicit cgroup cap
  - Renderer: Remotion, headless Chrome
  - `RENDER_CONCURRENCY` defaults to `"2"` from env `VIDEO_FACTORY_RENDER_CONCURRENCY`; we just set it explicitly in `/run/video-factory/video-factory.env`
- **n8n-bridge** (`/usr/local/bin/n8n-bridge`, source in `scripts/n8n_bridge.py`) — port 50092, runs as `openclawsvc`
  - Maps any non-zero `videojob` exit → 502
- **n8n** (`docker.io/n8nio/n8n:2.11.2`) — port 5678
- **videojob** — `/usr/local/bin/videojob`, drives video-factory

### Relevant server code (in `video-factory/build/server.py` and `/var/lib/video-factory/overrides/server.py`)

- `server.py:54`: `RENDER_CONCURRENCY = os.environ.get("VIDEO_FACTORY_RENDER_CONCURRENCY", "2")`
- `server.py:925`: passes it as the Remotion `--concurrency` argument
- The container is allocated 2 cores (set in `systemd/video-factory.service`)

## Hardware (after recent upgrade)

- CPU: **4 cores** (was 2)
- RAM: **15 GiB total, 12 GiB available** (was 9.5 GiB)
- Swap: **0**
- Disk: 64 GiB, 25 GiB free (after lvextend +10 GiB and cleanup)
- Kernel: `7.0.0-22-generic`

## What the user did to remediate

1. Expanded CPU and RAM (4c/15 GiB)
2. Disk cleanup: ~16 GiB reclaimed, LVM extended
3. We set `VIDEO_FACTORY_RENDER_CONCURRENCY=2` explicitly in the video-factory env file
4. Restarted `video-factory.service` (restart at 18:57:28)

After the restart, one job ran (`job_d1e5772b`, completed 19:14:12, 4 sections, 1 diagram, 100s). **No OOM.**

## What the user wants to know

1. **Is the "just now" 502 a NEW failure or a stale n8n execution?** The user is currently looking at a Bad gateway error in the n8n UI. We cannot see any new job created in the video-factory data dir after 19:14:12. Please verify this.
2. **Root cause of the OOM render failures** (`job_07034d1d`, `job_f0bc3749`) — Chrome screenshot OOM, Target closed errors, retry exhaustion.
3. **Is `RENDER_CONCURRENCY=2` safe on the new 4c/15GiB host?** Container is still limited to 2 cores. RAM is plentiful but Chrome spikes hard.
4. **Why does the bridge return 502 specifically?** — see `scripts/n8n_bridge.py:_command_http_status` and the `do_POST` handler.
5. **Is `job_0bb12b9c` ("Maximum for --concurrency is 2") related or a separate bug?** — that error is Remotion itself complaining the requested concurrency exceeds available cores.
6. **Concrete recommendation** — should we change `RENDER_CONCURRENCY` to 1, keep 2, add swap, or do something else? Be specific.

## Files you (opencode) should inspect

Read-only investigation. DO NOT modify anything.

- `workflows/video-factory-run-and-preview.json` — the n8n workflow
- `scripts/n8n_bridge.py` — the bridge that emits 502
- `video-factory/build/server.py` and `video-factory/overrides/server.py` — render concurrency, render scale
- `video-factory/data/job_07034d1d/status.json` — full OOM error
- `video-factory/data/job_f0bc3749/status.json` — OOM
- `video-factory/data/job_fc4c081b/status.json` — subtitle ReferenceError
- `video-factory/data/job_0bb12b9c/status.json` — concurrency cap error
- `systemd/video-factory.service` — cgroup limits, env file path
- `video-factory/overrides/remotion/src/compositions/AgentSkillsVideo.tsx` — check the `subtitle` reference (if fc4c081b is real)
- `/var/lib/video-factory/overrides/server.py` — what we shipped
- `/home/user3/.hermes/config.yaml` — Hermes config (probably not relevant, but check)
- `/home/user3/.hermes/skills/devops/` — disk cleanup skill output (audit context, not needed for diagnosis)

## What good output looks like

A short, structured, plain-text diagnosis in English with:

- **Root cause** of the user's current 502 (with file:line citations)
- **Confirmation** that the 502 is a symptom (bridge error mapping) and the real failure is in the video-factory render
- **Verdict on `RENDER_CONCURRENCY=2`** on the new hardware — keep, drop, add swap, or do nothing
- **One concrete action** the user can take right now to stop seeing 502s
- **Any other findings** (e.g., the subtitle bug, the concurrency cap bug) with a recommendation for each

Read-only: **do not modify any files.** You are running with `--dangerously-skip-permissions` so you can read freely.
