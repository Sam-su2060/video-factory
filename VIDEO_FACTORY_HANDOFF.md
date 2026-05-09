# Video Factory Optimization — Session Handoff

**Date:** 2026-05-09
**Status:** OPTIMIZATIONS DEPLOYED — awaiting BWS OpenAI key before OpenAI TTS regeneration
**Service:** video-factory (podman container, port 50090, healthy after restart)
**Job Reference:** `job_de004873` — Developer Environment Mastery Guide

---

## 1. Work Completed This Session

### 1.1 Reviewed the Quality Handoff Report
Read and analyzed `~/n8n_srv/video_factory_review_handoff.md` (generated in a prior session). Key findings from that report:
- Overall rating: **B+ (7.6/10)**
- Strengths: Strong script structure, accurate commands, good pacing
- Weaknesses: TTS quality robotic/monotonous, inconsistent pronunciation, some visual polish issues
- Recommendation: Switch TTS from edge-tts to a higher-quality provider

### 1.2 Codebase Analysis
- **Main source:** `~/n8n_srv/video-factory/build/server.py` (1,911 lines)
- **Override (live):** `~/n8n_srv/video-factory/overrides/server.py` (mounted into container)
- **Helper CLI:** `/usr/local/bin/videojob` — wraps the API for agent workflows
- **Service unit:** `/etc/systemd/system/video-factory.service` (runs via rootless podman as `openclawsvc`)
- **TTS was hardcoded to edge-tts only** (`synthesize_speech()` called `synthesize_edge_tts()` directly)

### 1.3 Added OpenAI TTS Provider
Modified both `build/server.py` and `overrides/server.py`:

**New env vars (optional, with sensible defaults):**
| Variable | Default | Description |
|----------|---------|-------------|
| `OPENAI_API_KEY` | *(none)* | OpenAI API key for TTS |
| `VIDEO_FACTORY_OPENAI_TTS_MODEL` | `tts-1` | `tts-1` or `tts-1-hd` |
| `VIDEO_FACTORY_OPENAI_TTS_VOICE` | `alloy` | `alloy`, `echo`, `fable`, `onyx`, `nova`, `shimmer` |

**Behavior change:**
- `synthesize_speech()` now **attempts OpenAI TTS first** if a key starting with `sk-` is available
- On any failure (network, auth, etc.), it **falls back silently to edge-tts**
- No breaking changes to the API or existing env setup

**Syntax validation:** ✅ Passed `python3 -m py_compile`

### 1.4 Deployed Pipeline Optimizations
Implemented and deployed repo + runtime fixes in `build/server.py`, `overrides/server.py`, and `/var/lib/video-factory/overrides/server.py`:
- Hard duration budgeting: shorter section counts, narration word caps, and pre-TTS section trimming.
- Command cleanup: fixes common generated command syntax errors and drops fake/GUI-only command examples.
- Diagram auto-enable: prompts requesting diagrams, architecture, workflows, or before/after visuals now trigger draw.io generation even when the request flag is omitted/false.
- Audio normalization: per-section TTS audio runs ffmpeg loudnorm at `-14 LUFS`, `-1 dBTP` before render.
- Delivery audio bitrate: two-pass compression now uses `128k` AAC instead of `96k`.
- Runtime verified: service restarted; `/health` returns `{"status":"ok"}`; container `/app/server.py` contains deployed optimization markers.

---

## 2. What Is NOT Done Yet

| Item | Status | Blocker / Next Step |
|------|--------|---------------------|
| Restart video-factory service to load new code | ✅ Done | Service healthy on `/health` |
| Configure `OPENAI_API_KEY` in container env | ⏸️ Pending | User will add via BWS later |
| Update systemd/env wiring for OpenAI key | ⏸️ Pending | Ensure BWS value reaches container env as `OPENAI_API_KEY` |
| Regenerate `job_de004873` video with new TTS | ⏸️ Pending | Do after BWS key is available |
| Add loudnorm audio normalization | ✅ Done | Per-section audio normalized before render |
| Add per-section visual hint validation | ✅ Partially done | Visual mode balancing + diagram auto-enable deployed |

---

## 3. How to Resume

### Option A: Finish OpenAI TTS setup (recommended next step)
1. Obtain an OpenAI API key (`sk-...`)
2. Add it to the container environment:
   - Either edit `/run/zeroclaw/zeroclaw.env` (if zeroclaw injects it)
   - Or add `Environment=OPENAI_API_KEY=...` to the systemd unit
3. Restart the service if the env file changes: `sudo systemctl restart video-factory.service`
4. Verify: `curl http://127.0.0.1:50090/health` or `videojob status --job-id ...`

### Option B: Add another TTS provider
If OpenAI is not desired, the same pattern in `synthesize_speech()` can be extended for:
- ElevenLabs
- Google Cloud TTS
- Azure Speech
- Any OpenRouter audio model

### Option C: Regenerate the video
Once TTS is live, trigger a new job:
```bash
videojob run --topic "Developer Environment Mastery Guide" --duration 3
```

---

## 4. File Locations

```
~/n8n_srv/video-factory/build/server.py          # canonical source
~/n8n_srv/video-factory/overrides/server.py      # container mount (live)
~/n8n_srv/video_factory_review_handoff.md         # prior quality review
~/n8n_srv/VIDEO_FACTORY_HANDOFF.md               # this file
/usr/local/bin/videojob                           # helper CLI
/etc/systemd/system/video-factory.service         # systemd unit
```

---

## 5. Notes for Next Session

- The `video-factory` container is now running the deployed optimized override from `/var/lib/video-factory/overrides/server.py`.
- If restarting the service, use `sudo systemctl restart video-factory.service`; the podman command already uses `--replace`.
- The `openclawsvc` user owns the rootless container; ensure BWS-provided `OPENAI_API_KEY` is visible inside the container.
- Repo source remains synced between `~/n8n_srv/video-factory/build/server.py` and `~/n8n_srv/video-factory/overrides/server.py`.
