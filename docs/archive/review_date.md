# Project Review - 2026-06-11

Review-only pass. No project code, workflows, services, or memory files were changed. This report is the only file written.

## Executive Summary

The project has a mature local video-factory/n8n pipeline, a broad regression suite, and useful operational memory. The highest-risk issues are around security fail-open behavior, a currently broken YouTube upload path, non-idempotent retries around expensive/externally visible operations, and build/deploy drift that can make live behavior diverge from rebuilt behavior.

## Critical Findings

1. **Bridge and video-factory auth fail open when `N8N_BRIDGE_TOKEN` is missing.**
   Refs: `scripts/n8n_bridge.py:21`, `scripts/n8n_bridge.py:115-117`, `video-factory/overrides/server.py:71-73`, `systemd/n8n-bridge.service:10-11`, `systemd/video-factory.service:13-14`.
   Risk: if the optional env files are absent or missing the token, all non-health bridge endpoints and video-factory endpoints accept unauthenticated local/container requests. A local process or reachable container path could start renders, download outputs, render diagrams, or reach upload plumbing.
   Recommendation: fail closed unless an explicit development override is set. Make token presence a startup requirement for bridge and video-factory, and update tests that currently codify fail-open behavior.

2. **The gated YouTube upload workflow is currently broken.**
   Refs: `workflows/video-factory-run-and-preview.json:398`, `scripts/n8n_bridge.py:190-196`, `scripts/videojob.py:373-376`, `video-factory/overrides/server.py:3064-3067`, `scripts/youtube-upload:20`, `scripts/youtube-upload:143-161`.
   Risk: the workflow posts `file: $node["Check Status"].json["path"]`, but `/videojob/status` returns status JSON, not the `/tmp` download `path` created by `videojob wait/run`. Even if switched to `youtube_output_path`, the status value is a container path under `/app/data`, while the host uploader allowlist defaults to `/tmp` and `/var/lib/video-factory/data`, not the live host data root.
   Recommendation: make `/youtube/upload` accept `job_id` and resolve the selected YouTube-ready file under the configured host data root, or add a bridge endpoint that maps job status to a validated host path. Add an end-to-end workflow test for `upload_to_youtube=true`.

## High Findings

3. **Non-idempotent POST retries can create duplicate renders or duplicate YouTube uploads.**
   Refs: `workflows/video-factory-run-and-preview.json:145-147`, `workflows/video-factory-run-and-preview.json:423-425`, `video-factory/overrides/server.py:3097-3118`.
   Risk: n8n retries `Start Video Job` and `Upload to YouTube`. `/generate` always creates a new UUID job, so a transient response failure can launch multiple expensive renders. Upload retry can publish duplicate videos.
   Recommendation: implement idempotency keys using `n8n_execution_id` for render creation and a `job_id`/upload state for YouTube uploads, or disable retries on non-idempotent nodes.

4. **Request field `openai_api_key` is used as an OpenRouter script key.**
   Refs: `video-factory/overrides/server.py:238-241`, `video-factory/overrides/server.py:1108-1109`, `video-factory/overrides/server.py:1157-1184`, `video-factory/overrides/server.py:1224-1238`.
   Risk: the API name implies an OpenAI key, but script generation sends that value to `https://openrouter.ai/api/v1`. A caller who supplies a real OpenAI key could unintentionally disclose it to the wrong provider.
   Recommendation: split request schema into `openrouter_api_key` and optional `openai_tts_api_key`, reject OpenAI-looking keys for OpenRouter, and avoid reusing one request secret across providers.

5. **Build and runtime Remotion `Root.tsx` files are out of sync.**
   Refs: `video-factory/build/remotion/src/Root.tsx:14-16`, `video-factory/build/remotion/src/Root.tsx:27-33`, `video-factory/overrides/remotion/src/Root.tsx:12-13`, `video-factory/overrides/remotion/src/Root.tsx:24-31`, `systemd/video-factory.service:24`.
   Risk: live runtime mounts the override with a 660s composition ceiling and generated-video default props, but a rebuild or missing mount uses stale build defaults around the bundled timeline. Long renders can truncate or fail in non-mounted/runtime fallback scenarios.
   Recommendation: sync `Root.tsx` across build and overrides, then add a parity test for `server.py`, `Root.tsx`, and `AgentSkillsVideo.tsx`.

6. **Long-running render/ffmpeg subprocesses can hang the single pipeline worker indefinitely.**
   Refs: `video-factory/overrides/server.py:257`, `video-factory/overrides/server.py:1303`, `video-factory/overrides/server.py:1325`, `video-factory/overrides/server.py:1373`, `video-factory/overrides/server.py:1398`, `video-factory/overrides/server.py:1405-1418`, `video-factory/overrides/server.py:2964-2965`.
   Risk: most ffmpeg/probe/render commands have no timeout, and the pipeline runs under a global `PIPELINE_LOCK`. A stuck Remotion or ffmpeg process can block every queued job until manual intervention.
   Recommendation: set stage-specific timeouts, run subprocesses in process groups, kill descendants on timeout, and mark the affected job failed with cleanup.

7. **Workflow import helper and docs can produce unusable or secret-bearing workflow JSON.**
   Refs: `CLAUDE.md:105-110`, `scripts/import_video_factory_workflow.py:16-17`, `scripts/import_video_factory_workflow.py:33-44`, `workflows/video-factory-run-and-preview.json:545`, `workflows/video-factory-run-and-preview.json:691-693`, `HANDOFF.md:23`.
   Risk: docs show one input argument, while the script requires `INPUT OUTPUT`. The helper writes a token-injected JSON file to any output path and preserves `pinData`, `versionId`, and `meta`, even though memory notes say live n8n 2.11.2 rejects those on API writes.
   Recommendation: make the helper output an API-safe payload, strip rejected top-level fields, default rendered output to `/tmp`, and refuse repo outputs unless explicitly forced.

8. **Deploy script restarts video-factory without active-job protection and does not validate TSX.**
   Refs: `scripts/deploy_video_factory_overrides.sh:39-40`, `scripts/deploy_video_factory_overrides.sh:51-55`, `scripts/deploy_video_factory_overrides.sh:68-78`, `PROJECT_MEMORY.md:101`, `HANDOFF.md:7`.
   Risk: the script restarts the service immediately, and memory records that this kills in-flight renders. It only `py_compile`s `server.py` and checks `/health`; broken mounted TSX can pass deploy and fail at render time.
   Recommendation: abort if recent `status.json` files show queued/running jobs unless `FORCE=1`, and run Remotion typecheck or a minimal render smoke test before restart.

## Medium Findings

9. **Diagram cache becomes invalid after failure/requeue.**
   Refs: `video-factory/overrides/server.py:971-984`, `video-factory/overrides/server.py:2928-2940`, `video-factory/overrides/server.py:3085-3088`.
   Risk: `diagram_assets.json` caches paths under Remotion `public/generated/{job_id}`, but the `finally` block deletes that public job directory. Requeued jobs can reuse stale asset paths and render missing diagrams.
   Recommendation: store durable diagram assets under `job_dir`, or verify/copy/regenerate cached assets before using them.

10. **`background_music` is exposed in the API but not persisted, so real requests cannot enable it.**
    Refs: `video-factory/overrides/server.py:238-253`, `video-factory/overrides/server.py:331-353`, `video-factory/overrides/server.py:490-492`, `tests/test_video_factory_quality.py:778-803`.
    Risk: `should_mix_background_music()` reads `request.json`, but `write_request_metadata()` never writes the field. Tests hand-write `request.json`, so they pass while `/generate` requests silently ignore `background_music: true`.
    Recommendation: persist the field and add a test that goes through `write_request_metadata()`.

11. **Downloads can serve stale, failed, or partial outputs.**
    Refs: `video-factory/overrides/server.py:396-412`, `video-factory/overrides/server.py:3140-3147`.
    Risk: `/download/{job_id}` serves any existing `output.mp4` or compressed file without requiring `status == completed`. Failed or interrupted jobs can expose leftovers.
    Recommendation: render to temporary names and atomic-rename on success, and require completed status before download.

12. **Large videos are fully buffered in memory across download/upload paths.**
    Refs: `scripts/n8n_bridge.py:40-54`, `scripts/n8n_bridge.py:103-112`, `scripts/n8n_bridge.py:319`, `scripts/videojob.py:181-188`, `scripts/youtube-upload:222-235`.
    Risk: bridge downloads, local `videojob` downloads, and YouTube upload all materialize full MP4s in memory. Long high-quality renders can spike memory or OOM services.
    Recommendation: stream in chunks, write downloads to secure temporary files with atomic rename, and use resumable file-backed YouTube upload.

13. **Worker liveness is fragile after unexpected worker-thread failure.**
    Refs: `video-factory/overrides/server.py:1045-1051`, `video-factory/overrides/server.py:1066-1076`, `video-factory/overrides/server.py:3116-3117`, `video-factory/overrides/server.py:3133-3136`.
    Risk: `next_queued_job()` runs outside the per-job `try`, and `/generate`/requeue only call `wake_worker()`. If the daemon worker dies, jobs can remain queued forever.
    Recommendation: wrap the whole worker loop body, call `ensure_worker_thread()` on generate/requeue, and expose worker health in `/health` or status.

14. **Creative request fields are not bounded like `topic`.**
    Refs: `video-factory/overrides/server.py:238-253`, `video-factory/overrides/server.py:1278-1288`, `video-factory/overrides/server.py:1425-1459`.
    Risk: `audience`, `tone`, and `key_points` can be very large, inflating prompts, cost, logs, and job metadata. Only `topic` and `duration_minutes` receive hard validation.
    Recommendation: use Pydantic field limits, cap item lengths, and consider request body size limits.

15. **Systemd secrets dependency can start stale or missing.**
    Refs: `systemd/video-factory.service:3-5`, `systemd/video-factory.service:24`, `systemd/video-factory-secrets.service:3`, `systemd/video-factory-secrets.service:7`.
    Risk: video-factory only `Wants` the secrets service, both use `network.target` rather than `network-online.target`, and `RemainAfterExit=yes` can hide stale secret refresh state on later restarts.
    Recommendation: use `Requires=video-factory-secrets.service`, order after `network-online.target`, and add a preflight check for `/run/video-factory/video-factory.env` readability/freshness.

16. **Tests encode several false-confidence assumptions.**
    Refs: `tests/test_task_3_3_auth_and_hardening.py:81-91`, `tests/test_youtube_upload_workflow.py:55`, `tests/test_video_factory_quality.py:798-803`, `tests/test_remotion_visual_contract.py:6`, `tests/test_pipeline_checkpoint_resume.py:213-221`.
    Risk: tests currently bless fail-open auth, require the broken upload `Check Status.path` expression, bypass real `background_music` metadata persistence, inspect only override composition files, and let checkpoint resume pass even if the pipeline fails later.
    Recommendation: rewrite those tests around desired production behavior and add parity/import/handler-level coverage.

17. **Operational documentation is stale in several places.**
    Refs: `CLAUDE.md:90-100`, `README.md:64-72`, `README.md:118-128`, `video-factory/build/remotion/package.json:8`, `video-factory/build/remotion/README.md:45-56`.
    Risk: docs point at `systemctl --user` while the repo units are system services, README still describes a synchronous preview flow and a 900s wait example, and Remotion package docs render `MainVideo` while production renders `AgentSkillsVideo`.
    Recommendation: update docs after the operational fixes so operators test and restart the actual live paths.

## Positive Notes

1. `video-factory/build/server.py` and `video-factory/overrides/server.py` are byte-identical.
2. `video-factory/build/remotion/src/compositions/AgentSkillsVideo.tsx` and the override copy are byte-identical.
3. The reviewed Python subprocess calls use argv lists, not `shell=True`; I did not find a high-confidence shell metacharacter injection issue.
4. The tracked workflow templates use `__N8N_BRIDGE_TOKEN__` placeholders, and the limited secret scan found no committed real API keys in tracked source files.
5. The regression suite is broad and currently passes, but several tests assert the current flawed behavior noted above.

## Verification Run

1. `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover tests` passed: 180 tests.
2. `npm run typecheck` in `video-factory/build/remotion` passed.
3. `PYTHONDONTWRITEBYTECODE=1 python3 scripts/check_memory_setup.py` passed.
4. `git status --short` was clean before writing this report.

## Suggested Fix Order

1. Fail closed on missing auth token and update auth tests.
2. Redesign YouTube upload around `job_id` and host-path resolution.
3. Add idempotency keys for render creation and uploads.
4. Sync `Root.tsx` and add build/override parity tests.
5. Harden deploy with active-job checks and TSX validation.
6. Add timeouts/process cleanup for render and ffmpeg stages.
7. Fix false-confidence tests and import-helper sanitization.

Tools/Skills Used: read/grep/glob/bash/task/todowrite/apply_patch; disclosing-tool-and-skill-use, karpathy-guidelines.
