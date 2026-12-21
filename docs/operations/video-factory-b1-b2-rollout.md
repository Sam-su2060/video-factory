# Canonical source and locked runtime — B1/B2

**Repository/candidate implementation, not a production deployment record.** This supersedes the source paths and deployment steps in the A3–A5 rollout guide; its job/delivery/retention contracts and approval gates still apply.

## Source and build contract

- Python: `video-factory/app/video_factory/`. `server.py` retains pipeline behavior; `state.py` is the stdlib lock/artifact protocol and `timing.py` is the extracted frame-layout seam. Importing the package, state or timing never loads provider SDKs. `app/server.py` is a temporary `server:app` entry-point shim, not another implementation.
- Remotion: `video-factory/remotion/`. Legacy repo build/override server and TSX copies are retired. Local `node_modules` left under the old build directory is ignored development state, not source; it was not deleted during migration.
- Build context is **`video-factory/`**, not `video-factory/build/`. The allowlist `.dockerignore` excludes jobs, credentials, caches, installed dependencies and generated media. The Dockerfile copies canonical app/Remotion trees directly.
- Base: `node:24-trixie` (Debian Trixie), pinned by the Dockerfile's image digest; the image reports its own Node patch version (24.22.3 in the live image), while `.node-version` pins 24.22.2 for host development. All Remotion packages stay at one version (4.0.550); bump them together and update the Chrome pin with them. Only `npm ci` installs Node dependencies; there is no post-install version mutation.
- Python inputs are `requirements.in`; `requirements.lock` pins/hashes all transitive dependencies (universal, Python 3.13 as in the image). Regenerate intentionally with `uv pip compile video-factory/requirements.in --universal --generate-hashes --python-version 3.13 --output-file video-factory/requirements.lock`. OpenAI SDK 3.x uses `httpx2` with the system trust store (`truststore`), so the image must keep `ca-certificates`. SDK/model/provider behavior is not qualified by successful dependency resolution.
- Remotion's pinned Chrome Headless Shell is 158.0.8127.2. `build/ensure-browser.cjs` rejects a different package-selected version, acquires it during build and records version/path/binary hash in `remotion/browser.json`. Rendering needs no browser download.
- DM Sans and JetBrains Mono Latin variable fonts are bundled under `remotion/src/fonts/`, with source URLs, hashes and original OFL licenses. They are the same files formerly fetched by the Google Fonts loader. Browser layout waits for them; a load failure aborts rendering.
- `VIDEO_FACTORY_DATA_DIR` and `VIDEO_FACTORY_REMOTION_DIR` allow disposable qualification paths; production defaults remain `/app/data` and `/app/remotion`.
- This locks application inputs and the base image, **not bit-for-bit rebuilds**: Debian package repositories still move, and independent Chromium/H.264 sessions can differ slightly. Preserve the qualified immutable image ID; do not rebuild a mutable production `latest` tag and call it the same release.

## Offline verification

Use Node from `video-factory/remotion/.node-version` and an isolated Python 3.11 environment. Do not install old pinned dependencies globally into host Python 3.14.

```bash
uv venv /tmp/opencode/video-factory-venv --python 3.11
uv pip sync --python /tmp/opencode/video-factory-venv/bin/python --require-hashes video-factory/requirements.lock
npm ci --prefix video-factory/remotion
npm run typecheck --prefix video-factory/remotion
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover tests
VIDEO_FACTORY_REAL_ASGI_TESTS=1 PYTHONDONTWRITEBYTECODE=1 /tmp/opencode/video-factory-venv/bin/python -m unittest discover -s tests -p test_video_factory_asgi.py
VIDEO_FACTORY_REAL_ASGI_TESTS=1 PYTHONDONTWRITEBYTECODE=1 /tmp/opencode/video-factory-venv/bin/python -m unittest discover -s tests -p test_semantic_critic.py
```

The default suite skips 13 opt-in tests. Ten real-ASGI tests (`test_video_factory_asgi.py`) and one locked-SDK test (`test_semantic_critic.py`) run against the locked stack as above; they use real auth/Pydantic/HTTP routing and temporary data, with credentials/worker starts mocked, and never request generation from a provider. The two feature-preview tests (`VIDEO_FACTORY_FEATURE_PREVIEW_TESTS=1`) need the candidate image with `--network=none`.

Candidate build/qualification, from repo root:

```bash
podman build --iidfile /tmp/opencode/video-factory.iid -t localhost/video-factory:candidate -f video-factory/build/Dockerfile video-factory
python3 tests/run_video_factory_container_check.py --image "$(cat /tmp/opencode/video-factory.iid)"
```

The runner accepts only immutable local image IDs. It uses **network-none** containers, no credentials/host ports/live data, full decode and identical frame/dimension/duration assertions. Source/browser hashes and five lossless stills must match exactly. Every decoded H.264 frame must have SSIM ≥0.995, and the mean must be ≥0.9999; the report retains decoded hashes and measured variance rather than claiming bit-identical lossy video. This is layout/runtime qualification, not a factual, narration, OAuth or publishability gate.

`.github/workflows/video-factory.yml` runs locked installs, unit/typecheck/real-ASGI tests, candidate build and the isolated comparison. Actions are SHA-pinned. A local run is not evidence that hosted CI has executed.

## Immutable release staging

`scripts/video_factory_release.py stage` copies an explicit bounded inventory: canonical app/source/fonts, dependencies/build inputs, host helpers, repo units and token-free workflow templates. It excludes live data, environments and dependencies. The manifest binds every file, source hash, dependency hashes and immutable image ID; release content is read-only. Re-staging identical inputs is idempotent. `verify` rejects missing/extra/changed files. There is no release garbage collection.

```bash
python3 scripts/video_factory_release.py stage --releases /tmp/opencode/vf-staging/releases --image sha256:<qualified-image-id>
python3 scripts/video_factory_release.py verify /tmp/opencode/vf-staging/releases/<release-id>
```

`select` changes only `current`/`previous` symlinks atomically. It does not make a live process adopt new files, import a workflow, cancel work or restart a service. Do not use it to bypass the guarded deployment procedure.

## First canonical-layout migration — operator gate

The legacy-to-directory transition still requires a **paused-client quiet window and manual legacy restore rehearsal**. That production rehearsal was not performed by repository work.

1. Approve/review A3–A5 and B1/B2 together. Pause all clients, including direct `/tmp` uploads and manual CLI callers, before helper/bridge restarts. Drain alone does not police unrelated standalone upload directories. Wait for render/upload/cleanup leases to finish. Keep reference/review jobs pinned; no retention timer is activated here.
2. **Before changing any unit**, snapshot the actual legacy units/drop-ins, deployed host helpers and override tree, prior image identity, workflow definitions and credential references into approved private backup storage. The wrapper's later snapshot cannot recover a unit that was already replaced. Preserve secret storage without printing/copying secrets into the repository.
3. Promote the qualified image into the **`openclawsvc` rootless image store**, preserving/verifying its immutable ID. A candidate built as `user3` is not automatically available to that account. Keep the prior image and production `latest` untouched. The wrapper refuses a missing service-account image before entering drain.
4. As root, stage the reviewed source release under `/var/lib/video-factory/releases/` using the promoted image ID. Verify it. If this is the first release, select it once to provision `current/runtime.env` **while old units and clients remain paused**. This pointer is not a known-good managed rollback target yet.
5. Review/install the canonical factory and bridge unit definitions, preserving necessary host-specific settings/drop-ins. They mount only `current/app/video_factory` and `current/remotion/src`, leaving installed dependencies/public assets visible. The factory reads its immutable image from `current/runtime.env`; the bridge uses versioned host helpers. Reload systemd; do not restart prematurely. Keep the prune timer disabled.
6. In the quiet window, invoke the historical deploy entry point with `RELEASE=<absolute-staged-release> BOOTSTRAP_DRAIN=1`. First canonical migration uses bootstrap even if the earlier server advertises drain support. The wrapper verifies the manifest/image, enters owned drain, rejects active/locked/unreadable jobs, typechecks, snapshots helpers/units privately, selects the release, updates compatibility helper links, and restarts factory/bridge. Initial legacy rollback remains manual; a failed release leaves admission drained unless a healthy prior managed release can be restored.
7. Verify health/auth, actual package/source mounts, service-account image/module parity and a short **approved offline** workflow/render. Templates in the release are not automatically imported; update live n8n only as a separately reviewed action preserving OAuth attachments, inactive settings, private defaults and disabled POST retries.
8. Resume clients only after health/auth and rollback checks pass. Live generation/provider/OAuth tests, paid budgets, reference pinning and retention policy/timer approval remain separate gates.

For a failed first migration: keep clients paused; restore the genuine **pre-migration** legacy units/drop-ins/helpers from step 2, retain the untouched legacy overrides/image, daemon-reload and restart the compatible services. Verify health/auth before clearing only the correct owner drain with the canonical state helper. Never erase idempotency/delivery records to force success.

## Subsequent managed release activation/rollback

Stage/verify the new immutable release and promote its image first; pause helper/upload clients before restarting the bridge. With the canonical unit layout already installed:

```bash
RELEASE=/var/lib/video-factory/releases/<new-release> sudo -E bash scripts/deploy_video_factory_overrides.sh
ROLLBACK=1 sudo -E bash scripts/deploy_video_factory_overrides.sh
```

`previous` selects the prior compatible app/source/image/helper set. Source/image pointer rollback is tested in temporary fixtures; first-layout restoration and live systemd/user ownership still need operator rehearsal. Workflow/service-contract migrations after B must keep their own compatible unit/workflow snapshots; selecting source cannot undo an n8n API write.

## Remaining boundaries

No live unit/helper/workflow replacement, production image-tag change, paid provider call, OAuth upload, publishing, production prune, reference pin or timer activation is implied by these commands being documented. Runtime dependency installation and isolated candidate images are development artifacts only. The host disk is tight after candidate builds; obtain approval for scoped build-cache/artifact cleanup or extra capacity before further large builds. Do not substitute a broad container/system prune for the reviewed job-retention policy.
