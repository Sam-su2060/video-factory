# A3–A5 reliability rollout and state contract

**Repository implementation; not a record of deployment.** Do not run a privileged rollout, enable retention, upload a video, or change OAuth grants without operator approval. Initial migration cannot be made race-safe by a flag that old code does not understand.

**B1/B2 supersession:** canonical source has moved to `video-factory/app/video_factory/` and `video-factory/remotion/`. The compatibility file paths and first-rollout steps below describe the prior A3–A5 checkpoint; use [the canonical release guide](video-factory-b1-b2-rollout.md) for current staging/deployment. The delivery/retention safety contracts remain in force.

## Contracts

- A caller supplies a stable `idempotency_key` for one intended generation. Same normalized brief/key returns the existing job (including failed/expired jobs); a changed brief with that key returns 409. A deliberate new generation needs a new key.
- `videojob start/run` generates a key once before transient retries if none is supplied. It does not retry auth/validation/conflict errors. n8n templates forward `$execution.id` and `$workflow.id`; the bridge adds `N8N_INSTANCE_ID` (default `local`). Configure distinct stable instance IDs before connecting multiple n8n instances to the same factory.
- Direct legacy `/generate` calls with only `n8n_execution_id` use `VIDEO_FACTORY_INSTANCE_ID` (default `local`) and a legacy namespace. Direct calls with neither identity are deliberately new submissions, not retry-safe requests.
- `.idempotency/` and `job_*/submission.json` retain hashed identity/original brief hashes; credentials are excluded. A corrupt/missing ready-job lifecycle fails closed. Do not delete these metadata files to make a retry work.
- Worker startup is serialized across submission threads, and request-specific keys are registered before a job becomes queue-visible. Keys remain process-local; after a restart, queued/requeued work still needs server-side credentials.
- The canonical compatibility helper is `video-factory/build/video_factory_state.py`. Factory, uploader, pruner and deploy tooling must use this same protocol and the same data root. B1 will relocate it with the rest of canonical source; there is no mirrored helper under repo overrides.
- All writers use the service account (`openclawsvc`), including the prune unit. Private atomic state is mode 0600, new job directories 0700; do not work around permission errors with world-writable directories. Locks live under the data root's `.locks/`, outside job directories so lock creation does not reset retention age.
- Worker, upload and requeue share a per-job artifact lease. The lease covers the entire pipeline including exception reporting/cleanup. Status updates have a separate serialized read-modify-write lock. The admission lock serializes reservations and maintenance drain changes.

## YouTube delivery

- Generation bridge uploads remain private-only. `delivery.json` preserves its nested Telegram/YouTube objects and now has `schema_version: 1` for new jobs.
- Before sending media, the uploader verifies one authorized channel via `channels.list(mine=true)` and durably records channel, media hash/size and resumable session. This may require OAuth read permission in addition to an upload-only grant. Grant availability has **not** been live-qualified in this batch; failures stop before `videos.insert`.
- Repeating an uploaded job returns its recorded ID, even after local media expiration. A changed file conflicts rather than silently replacing the remote video. `--job-dir` binds a CLI call to the factory ledger; direct factory-file calls also infer the job directory. Unrelated standalone files use a separate per-path ledger.
- Interrupted uploads probe the saved session and resume only unacknowledged bytes. Lost final responses can recover the remote ID without inserting again. Unknown/expired sessions and lost initialization responses stop for reconciliation, not blind reinsertion. This is not an exactly-once remote-delivery guarantee.
- Session URLs are sensitive: they live only in private runtime state and never in helper responses, status endpoints, logs or memory. Tokens are not persisted. Do not paste private delivery state into an issue or chat.
- **Legacy jobs with an unversioned ledger and no video ID are blocked from new uploads.** Before retrying historical jobs, reconcile their existing remote IDs/channel/media with the operator. Never infer that `video_id: null` means an old job was not uploaded. Manual `--force` is the explicit duplicate-risk override; it retains previous attempt history and is not exposed as an automatic workflow retry.
- New successful uploads are marked `review_state: awaiting_review`, which protects their local artifacts from retention. Public publishing, custom attachments and interactive approvals remain E1 work.

## Retention and admission

- Dry-run is still the default and creates no lock/state files. Execute alone takes artifact leases and records expiration **before** deletion, so a partial prune cannot advertise a stale master.
- Pruning skips active, locked, recent, pinned (`.keep` or `pinned`), pending-review and resumable/uncertain-upload jobs. Unknown/malformed state and symlinks fail closed. JSON research/claim/timeline/delivery metadata and SRT are preserved.
- Reports distinguish candidate/deleted bytes and expose skipped/error reasons. Candidate bytes are exact for the inspected snapshot, not a filesystem reservation. Errors result in a nonzero CLI exit.
- Expired master downloads return 410. Requeue refuses expired artifacts; submit a deliberate new request instead. The lifecycle can remain `completed` while `artifacts_expired` is true: completion is historical, not a promise that a master is still retained.
- The default free-space floor is 5 GiB (`VIDEO_FACTORY_MIN_FREE_BYTES=5368709120`). New generation/requeue and expensive stage transitions check available space; existing request identity remains queryable below that floor. This is a configurable floor, not a reservation for every queued job.
- `.draining` blocks new generation/requeue and upload work; existing jobs/recorded IDs remain discoverable. `/health` reports `drain_supported` and `draining`. The maintenance helper sets/clears drain under the admission lock and only its owner can clear it.
- Bridge child helpers have outer operation-sized deadlines and process-group cleanup (504 on timeout). This does not cancel an already-accepted durable job in the separate factory service; query/retry its same identity. Start/upload workflow POST retries stay disabled pending end-to-end live qualification.

## First rollout: mandatory operator-controlled quiet window

1. Review/approve the complete release and preserve unrelated work. Snapshot deployed override files, all three host helpers, the service unit/drop-ins and workflow definitions/credential references. Keep the prior compatible release available; do not rely on an override-only rollback for host helpers/workflows.
2. Pause **all generation and upload clients**, including manual CLI runs. Wait for active rendering, uploads and cleanup to finish. Old code cannot honor the new drain file. Confirm known reference/pending-review jobs are pinned before any later retention run.
3. Stage the shared helper at both `/var/lib/video-factory/overrides/video_factory_state.py` and `/usr/local/bin/video_factory_state.py`, root-owned and readable. Preserve any existing helper first. This must precede adding its container mount, so an unexpected restart does not encounter a missing source file.
4. Inspect the live `video-factory.service` and drop-ins; apply the shared-module read-only mount from the repo unit and the minimum-space env passthrough without discarding host-specific settings. Reload systemd; do not restart prematurely. The updated Dockerfile also includes the helper for future image-only builds.
5. Update `/usr/local/bin/{videojob,youtube-upload,n8n-bridge}` from the reviewed release and restart the bridge only once its clients/helpers are idle. The override deploy script installs/backs up the shared helper but intentionally does **not** deploy/restart those three host helpers or rewrite the service unit for you.
6. In this approved quiet window only, run the override deploy script with `BOOTSTRAP_DRAIN=1` for the initial old-runtime transition. Normal future runs require the health endpoint to advertise drain support. The script refuses a missing module mount, checks active/locked/unreadable jobs after entering drain, and retains drain if health fails. `FORCE=1` remains an explicit destructive override, not normal operation.
7. Update both live workflow copies from the reviewed templates while preserving OAuth credential attachments and inactive/schedule settings. Verify private defaults, correct execution identity, and disabled POST retries. API imports must still use the allowed top-level workflow fields and keep token-bearing JSON out of the repo.
8. Verify health/auth, data-root/owner/module parity, dry-run CLI behavior, and offline fixtures before resuming clients. Provider-backed generation and private upload/resume tests require their own budget/test-video approval. Do not publish an existing real video to test the API.
9. Approve a proposed retention dry-run and reference pins separately. Only then install/enable the revised prune unit/timer and test it under the service account. The timer has **not** been enabled by repository implementation.

If deployment fails, leave clients paused, restore the compatible overrides **and** helpers/unit/workflows as applicable, verify health, then clear only the correct owner drain. Do not manually remove uncertain upload state or unpin pending-review masters merely to get a green status.

## Verification boundaries

The default `unittest` suite runs actual filesystem/fsync/lock tests (including independent processes), deterministic subprocess timeout/decode tests, and mocked remote upload scenarios. It also exercises deploy **refusal paths** using fake commands and temporary data, never real service/root operations.

The host Python currently lacks FastAPI/Pydantic/OpenAI/httpx. Route tests use the repository's existing dependency stubs; a real ASGI/container integration run, clean container build, live OAuth/channel-grant check and restore rehearsal remain rollout/B2 qualification work. Passing a mocked upload test is not evidence of live account permissions.
