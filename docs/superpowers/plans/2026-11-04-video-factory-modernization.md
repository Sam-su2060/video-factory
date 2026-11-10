# Video Factory Modernization — Implementation Plan

**Date:** 2026-11-04

**Status:** A–B/C1 implementation is committed; AGY continued C2a/C2b/C3a/C3b/D1a in `cf07b16`, `c5fa2b6`, `379e320`, `7c3761d`, `c87b5de` (takeover `d1a84cc`). D1b is committed as `a9b01d0`; D2a as `f484ec6`; D3a as `1c93198`; D3b as `8c8405b`; D3c as `bad09cb`; D3d offline declared assets/ducking as `858f53c`. Broader live/public-egress/OCR/calibration, real asset/voice/listener/reference/runtime qualification, delivery/review and production operations remain open; the plan is not complete and no production QC profile is approved. Standing local-commit authorization remains `baa8828` / `td-60aeac`.

**Tracking:** `td-bbb8a4` (planning); `td-167bb5` (A0–A2); `td-3f0208` (A3); `td-26a897` (A4–A5); `td-3c42e5` (B1); `td-641bff` (B2); `td-a9eda5` (C1a); `td-1c511d` (C1b); `td-5ab541` (C1c); `td-402693` (C1d); `td-ec86c2` (C1e); `td-5922b7` (C1f); `td-a3b9cd` (C1g); `td-91512d` (C1h); `td-73db75` (C1i); `td-2b76a3` (C1j upload gate); `td-60aeac` (standing local commit authorization).

**Continuation tracking:** `td-003975` (C2a), `td-e5c086` (C2b), `td-8d476a` (C3a), `td-4a6c98` (C3b), `td-8ad101` (D1a), `td-d0f091` (D1b renderer).

**Local commit authorization (2026-11-05):** The user authorizes automatic local commits after every completed, verified coherent task/checkpoint in this implementation plan; no repeated permission prompt is required within this scope. Announce scope/message/verification, inspect explicit staged paths and preserve unrelated work. Unverified or out-of-scope changes require a new decision. This authorization does not approve pushes, deployment, paid/provider calls, publishing, timer activation, deletion or independent review.

**Input:** [`review_2026-11-04.md`](../../../review_2026-11-04.md).
**Goal:** Produce credible, phone-legible technical videos, deliver them privately for human review, then introduce a conservative topic scout.

This plan governs the November work. The June plan remains historical context, not a new checklist to rerun. Preserve existing hardening, authentication, source-quality protections, original-master YouTube export, and single-render concurrency.

## 1. Assessment and corrections to the review

The editorial-first direction is correct. Keep n8n, FastAPI, Remotion, FFmpeg, OpenRouter, and Tavily/Jina. Add capabilities in small vertical slices instead of replacing the orchestration stack.

Source checks confirmed the timing, grounding, upload, pruning, brief-forwarding, and runtime findings. Important implementation qualifications:

1. **Frame math, not seconds-only offsets.** The actual renderer uses 7 lead-in and 10 tail frames at 30 fps: 0.233333 s and 0.333333 s, not 0.21 s and 0.33 s. Each section duration is rounded separately in TypeScript. The quick fix must mirror that rounding and derive total frames from the same boundaries, including `Root.tsx` duration handling and the render range. Simply adding the intro to existing float cursors still drifts.
2. **YouTube chapters are not frame-accurate metadata.** Description timestamps have whole-second resolution. YouTube requires a first timestamp at 00:00, at least three chapters, and a minimum 10-second chapter. Do not emit a 3-second Intro chapter. Merge the intro with the first substantive chapter, coalesce short chapters, and omit the chapter block when ineligible. Keep internal scene boundaries frame-exact; tolerate up to one second in exported chapter timestamps.
3. **The TTS deadline is verified.** The official OpenAI deprecations page currently specifies January 6, 2027 for the existing Speech models and January 14 for the cited GPT-4 snapshots. Realtime is a different integration, not a model-string substitution. OpenRouter route availability must be checked separately. Target a qualified replacement by **November 27**, leaving December for contingency.
4. **Retries already happen below n8n.** `scripts/videojob.py:start_job_with_retries()` can duplicate jobs even with workflow retries disabled. Persist the identity before allowing retries; do not equate disabling n8n retries with idempotency.
5. **Upload deduplication needs crash/concurrency handling.** A stored video ID prevents ordinary repeats, not duplicate simultaneous uploads or a lost final success response. Use a per-job lock, persisted resumable session, status reconciliation, and an explicit uncertain state. Do not claim exactly-once remote delivery.
6. **`delivery.json` already exists.** It has nested `telegram` and `youtube` objects, including `youtube.video_id`. Extend it compatibly; do not create a competing top-level `youtube_video_id` authority or overwrite Telegram state.
7. **Research corroboration currently counts URLs, not independent owners.** Two pages from one vendor are not two independent sources. Persist document text/hash and ownership metadata, and distinguish a search snippet from a fetched primary document. An excerpt match proves provenance, not the truth of an interpretation.
8. **Rootless capture is necessary, not sufficient SSRF protection.** Block private/link-local/metadata destinations, IPv6 equivalents, redirects, and subresources at an enforced network boundary; test DNS rebinding. Do not rely solely on initial URL validation or the absence of host-loopback forwarding.
9. **Telegram callbacks have a connectivity dependency.** The documented tailnet URL on port 51443 is not a Telegram-compatible public webhook. Start with outbound digest + Studio review; choose a protected tailnet review link or separately approved webhook/polling integration later. Never expose the n8n editor as an incidental part of this task.
10. **Automated QA is not certification.** A critic or OCR pass cannot guarantee factual accuracy, human legibility, rights clearance, or monetization eligibility. Keep human review; calibrate subjective checks before making them hard gates. A private review checkbox alone does not satisfy YouTube's originality policies.
11. **Avoid unsupported performance promises.** 2560×1440 has about 21% fewer pixels than 2880×1620, but not necessarily 21% shorter renders. A particular YouTube codec is not guaranteed. JPEG can introduce text artifacts; benchmark before changing that default. ELK still needs label-size and routing checks.
12. **Capture readiness and timing need bounds.** Prefer DOM/locator readiness and bounded font/image loading over a mandatory `networkidle` wait. Preserve original evidence pixels; never hide a paywall/challenge to make it appear to pass. Rebase alignment after measured trimming and any duration-changing processing, not from a guessed silence offset.

## 2. Scope and proposed defaults

- One render worker on the current 4-vCPU host; screenshot capture concurrency 1, scheduled to avoid overlapping heavy rendering where possible.
- Automatic delivery means **private upload**, never automatic public publishing. The standard generation workflow should reject public/unlisted requests; publishing is a separate authorized action.
- YouTube SRT track on by default; burned-in kinetic captions off until the operator selects them.
- Evaluate ElevenLabs timestamped speech first; do not purchase, change the primary voice, or assume a particular model is compatible without approval and an account-level check.
- Edge TTS can remain a clearly marked draft/emergency fallback. A fallback that lacks qualified alignment or approved production rights cannot silently pass the production gate.
- Keep Tavily/Jina; do not add another research vendor before fixing provenance.
- New screenshots are an optional enhancement with a sourced native-card fallback. Missing credible research is an upload blocker, not an excuse to generate confident unsupported narration.
- Drafts may render with failed quality checks for diagnosis, but cannot enter the production upload path. Preview links remain authenticated/tailnet-only; no bridge token in a URL.
- PostgreSQL, Redis queue mode, Temporal, S3, tracing infrastructure, and photorealistic B-roll remain deferred.

## 3. Milestones and dependency order

Estimates are **focused engineering days for one implementer**, not calendar promises. Provider approval, credentials, privileged deployment, listening/visual review, and render queues can extend elapsed time. Approximately **6–8 engineering weeks**, plus the scout's two-week observation period, is more credible than completing every review item in five weeks.

| Milestone | Estimate | Outcome / exit gate |
|---|---:|---|
| A — Safe, cheaper baseline | 4–6 d | Private-only generation delivery; frame-based timing patch; durable request/upload dedupe; safe retention; unnecessary compression skipped |
| B — Small module boundary + reproducible runtime | 2–3 d | Canonical source packaged and mounted correctly; locked build on supported Node; unchanged fixture render |
| C — Credibility + narration + authoritative timeline | 6–9 d | Claim ledger survives edits; qualified voice and timestamps; validated per-section cache; timeline drives outputs |
| D — Publishable reference episode | 6–9 d | Better writing, phone layout, visual beats, source receipts, and a measured final audio mix |
| E — Complete private review loop | 4–6 d | Thumbnail/SRT attached, QC gate enforced, secure review decisions, optional publish/schedule capability |
| F — Trend scout MVP | 4–6 d + 14 calendar days shadow | Ranked digest with evidence and operator selection; auto-generation remains opt-in |
| G — Profile-driven depth | Backlog | Advanced code/terminal scenes, ELK, render caching, and analytics justified by measurements |

**Critical path:** A → B → C → D → E → F. Provider evaluation may start during A using approved short samples; it need not wait for visual polish. Within C, research and narration are independent until timeline/script integration. If time slips, reduce D–G scope, not the narration migration buffer.

**First deliverable:** a short, deterministic offline fixture exercising captions, chapters, code, diagram, evidence card, and original-master export. It becomes the comparison baseline for every architectural/runtime change.

## 4. Work packages

Each package is a separately reviewable change with targeted tests. Do not mix a mechanical move with behavior changes in the same change. Open implementation `td` tasks from these packages only after plan approval; the planning task is not an implementation epic.

### A0 — Establish the execution baseline

**Paths:** `tests/`, `video-factory/build/remotion/`, deployment scripts, rolling handoffs.

- [x] Record current branch/diff and preserve the already-modified handoffs and untracked review. Do not auto-commit or clean them.
- [ ] Recheck free space, current jobs, deployed-file parity and workflow IDs at implementation start; review observations are not perpetual live facts. Disk/jobs/override parity checked; live workflow refresh is blocked by read-only SQLite access.
- [ ] Pin the current comparison job and obtain approval before deleting any existing artifact.
- [x] Add synthetic/offline media + script fixtures; freeze a five-topic evaluation corpus: how-it-works, CLI walkthrough, comparison, release explainer, incident/advisory.
- [x] Record the frozen fixture's render wall time, RSS, dimensions, duration, synthetic mix loudness, and phone-sized contact sheet in `tests/fixtures/video_factory/README.md`. Real narration/production benchmarks still require an approved provider test budget.

**Verify:** existing Python suite, Remotion typecheck and memory validator pass; fixture inputs and output expectations are documented. No live service change in this package.

### A1 — Private delivery defaults and small render savings

**Paths:** `workflows/video-factory-run-and-preview.json`, `scripts/n8n_bridge.py`, `scripts/youtube-upload`, both existing server copies, workflow/quality tests.

- [x] Change every repository generation-upload default/fallback to private; bridge rejects non-private and invalid values. Live copies remain unchanged until deployment.
- [x] Keep direct operator CLI privacy behavior explicit and documented; public release is never an implicit retry/default.
- [x] Default media delivery targets to empty when no Telegram video delivery is requested. Explicit `[]` disables media even with a chat ID; legacy chat-only requests remain compatible. Review-notification plumbing is deferred to E1 rather than adding an unused field now.
- [x] Run compression only for an explicit Telegram media target; preserve original-master YouTube export and dual-target behavior.
- [x] Use the precise `4 / 3` render scale representation and assert the **probed output** is 2560×1440; keep PNG initially.

**Verify:** missing/invalid privacy fails closed; absent Telegram target makes zero compression calls; explicit Telegram still works; a short actual render probes to 2560×1440. Patch both live video workflow copies only in the approved deployment step, preserving OAuth credential attachments and inactivity.

### A2 — Frame-based timing compatibility patch

**Paths:** existing server copies; `AgentSkillsVideo.tsx` and `Root.tsx` copies as needed; `tests/test_remotion_visual_contract.py`, new timing tests.

- [x] Calculate intro, section start/audio start/end, tail, outro and total duration in integer frames with the existing TypeScript rounding convention.
- [x] Keep measured speech duration separate from visual hold duration. Match the renderer's filtering of empty sections and fallback behavior.
- [x] Generate phrase-sized SRT cues (at most two 42-character lines), with positive durations, no overlaps, and a configurable reading-speed warning limit. Persist `subtitles.json` and status provenance as `estimated`, not word-accurate.
- [x] Derive description chapters from those boundaries, folding the short intro into chapter 1 at 00:00, coalescing sub-10-second chapters, and omitting ineligible chapter lists.
- [x] Eliminate independent total-duration/frame-range calculations that can cut off the outro. Root metadata uses the composition helper; the server refuses an over-limit render instead of silently truncating it.

**Verify:** fractional-duration, many-section, empty-narration and short-video fixtures match rendered boundaries without cumulative drift; SRT never exceeds audio/video bounds. Do not claim <250 ms word alignment until C3.

### A3 — Durable job creation identity

**Paths:** `VideoRequest`, `/generate`, request persistence, bridge, `scripts/videojob.py`, both workflow templates, idempotency tests.

- [x] Add bounded `idempotency_key` and `n8n_execution_id`; namespace workflow-derived keys with instance/workflow/execution identity. The CLI generates one stable key before its retry loop when none is supplied.
- [x] Hash the normalized requested brief, excluding secrets, timestamps and execution metadata. Do not hash later architect mutations as if they were the original request.
- [x] Serialize lookup/create with a lock and atomic persistent index. Persist recovery metadata in the job directory so restart recovery closes an index-write crash window.
- [x] Same key + same request returns the original job and current state; same key + different request returns 409. Failed/expired jobs are returned as such, never silently rerun. A deliberate new attempt uses a new key/revision.
- [x] Preserve authenticated access; resolve an existing request before new-job disk admission or paid work. Retry only transient errors, not validation/auth/conflict responses.

**Verify:** simultaneous duplicate requests, helper retry after lost response, process restart, interrupted persistence, conflicting briefs and expired job all behave deterministically. Keep n8n POST retries disabled until the full chain passes.

### A4 — Durable upload state and deduplication

**Paths:** `scripts/youtube-upload`, bridge upload path, existing `delivery.json` writer/readers, new uploader tests.

- [x] Lock each job across upload processes and preserve nested `delivery.youtube` / `delivery.telegram` state. Use an atomic read-modify-write protocol compatible with both host and container writers.
- [x] Persist selected media hash, size, channel identity, upload attempt, session location, and progress **before** sending video bytes. Store runtime state with restrictive permissions; resumable URLs are sensitive and never appear in logs, status responses, digests or memory.
- [x] Return an existing `youtube.video_id` without opening another upload, including when local media has since expired. Changed media is a new revision, not an invisible overwrite.
- [x] Probe and resume interrupted sessions. If success may have happened but cannot be reconciled, mark `needs_reconciliation` and stop; do not automatically call `videos.insert` again.
- [x] Persist the remote video ID immediately on success. Dry-run performs no remote or delivery-state mutation. Thumbnail/caption substeps and their independent retry state remain E1; they are not implemented here.
- [x] Re-upload override requires an explicit operator action and warning; retain prior attempt IDs/history.

**Verify:** two concurrent callers create one upload session; repeat returns the same ID; lost final response is recovered via session status; expired/ambiguous sessions do not blindly duplicate; malformed delivery state fails closed; unrelated state survives updates.

### A5 — Safe retention, admission and deploy drain

**Paths:** pruner, server generate/requeue/download routes, bridge status mapping, prune units, deploy script, pruner/checkpoint tests.

- [x] Skip queued/running/processing, recently updated, pinned (`.keep` or `pinned`), upload-in-progress, and awaiting-review jobs. Treat unknown/malformed state conservatively.
- [x] Coordinate prune, requeue and delivery with per-job locking; recheck state immediately before deletion. Enforce path containment and do not follow symlinks outside job storage.
- [x] Dry-run reports protected/skipped jobs and exact candidate bytes without modifying metadata. Execute reports actual deleted bytes and preserves research, source excerpts, scripts, quality, timeline and delivery records.
- [x] Mark expired artifacts explicitly and return a distinguishable 410 on expired downloads; do not leave stale paths pretending media exists. Requeue must regenerate missing artifacts or clearly refuse.
- [x] Add configurable free-space admission (initial 5 GiB floor) at enqueue/requeue and before expensive stages. Re-evaluate against measured peak temporary space; a fixed threshold is not a reservation system.
- [x] Add a drain/admission lock so deployment cannot race new submissions on the new runtime; handle existing queue deliberately and clear only the owned drain when healthy. Old-runtime bootstrap requires paused clients. Add an outer bridge helper deadline sized by operation, with process-group cleanup and structured errors.
- [ ] Review prune policy/dry-run and reference pins with the operator before enabling the timer. The repo prune unit now uses `openclawsvc`; verify live lock/delete/update ownership in the approved rollout, without broad root access.

**Verify:** active/pending-review/racing requeue jobs are never deleted; corrupt/symlink fixtures are protected; exact bytes and 410 tested; generate during drain is rejected; helper timeout leaves no running upload/render child. Timer enablement is a separate operator-approved privileged step, not permission to prune all old jobs immediately.

**A3–A5 implementation checkpoint (2026-11-04):** Shared stdlib state lives at `video-factory/build/video_factory_state.py`; server/build copies remain identical. New ledgers are versioned, and legacy jobs without a reliable upload record require reconciliation or explicit operator force. Request-specific keys are registered before queue visibility; worker check/start is serialized for executor-thread submissions. The lease spans rendering, error handling and cleanup. Corrupt status reads return 503, not fictional queued state. See [`docs/operations/video-factory-a3-a5-rollout.md`](../../operations/video-factory-a3-a5-rollout.md) for coordinated module/helper/unit deployment and complete-release rollback requirements. Real ASGI/container/OAuth qualification and restore rehearsal remain open; no live rollout, paid calls, upload, production deletion or timer activation was performed.

**Offline verification:** 347 Python tests pass, including real filesystem/process-lock/timeout fixtures, mocked remote upload/recovery scenarios and deploy refusal paths. Remotion typecheck, memory validator, Python/shell syntax, build/override parity, workflow identity/JSON and diff-whitespace checks pass. FastAPI/Pydantic/OpenAI/httpx are absent from host Python, so route tests still use dependency stubs rather than a real ASGI stack. The A0–A2 Chromium smoke remains the latest actual render benchmark; this reliability batch did not rerender it.

### B1 — Canonical source and minimal module seam

**Paths:** `video-factory/app/`, `video-factory/remotion/`, Dockerfile/build context, systemd mounts, deploy script, import/parity tests.

- [x] Move existing code mechanically into one canonical Python package and one canonical Remotion tree. Preserve the pipeline; expose only stdlib artifact/state and frame-timing seams in this batch.
- [x] Point tests at canonical imports. Retain a temporary `server:app` shim for image compatibility; prove host helpers do not import provider SDKs merely to upload.
- [x] Move build consumption to the canonical tree by explicitly changing the container build context/COPY paths. Exclude data, secrets, node_modules and generated media via `.dockerignore`.
- [x] Replace individual Python file mounts in repo units with the package directory; mount the complete Remotion **source** tree separately. Image/mounted-source execution is tested without hiding dependencies, data or public assets. No live unit replacement.
- [x] Implement immutable source/image/dependency manifests, private unit/helper snapshots, guarded activation and one-command **managed-release** rollback; test selection/rollback in disposable fixtures.
- [ ] Rehearse the first legacy-layout restore, preserve genuine pre-migration units/helpers, promote the image into the service account's store, and perform an approved paused-client directory-release activation. The initial legacy rollback is manual, not covered by a managed-pointer test.
- [x] Replace duplicate-source parity tests after build/repo deployment consume canonical source. Retire legacy repo source copies explicitly; preserve ignored installed dependencies and all live deployed files.

**Verify:** image-only and mounted-source execution both import and render the fixture identically; rollback to the previous layout is rehearsed; no provider call or API behavior changes in the mechanical move.

### B2 — Reproducible runtime

- [x] Qualify Node 24.22.2 on Bookworm and pin the tested base digest. Retain every Remotion package at exact 4.0.424.
- [x] Add versioned Node/Python lockfiles; install through `npm ci` and hash-locked Python 3.11 dependencies only. Remove post-install version changes, pin build-time Chrome 144.0.7559.20 and bundle licensed local fonts. Included in user-authorized local checkpoint `d3b9d51`; review and deployment remain separate gates.
- [x] Add SHA-pinned CI for locked install/typecheck/unit/real-ASGI/build/network-none image/mounted smoke. Qualify an isolated immutable candidate ID without replacing production `latest`. Hosted CI execution is still unobserved.
- [x] Keep capture/browser and new provider adapters outside this runtime slice. Lock existing direct SDK requirements; actual voice/provider changes remain C2 and separately approved.

**Verify:** clean build from lockfiles, real import/decode checks and deterministic smoke render pass. Record intentional OS/browser font differences. n8n upgrade is a separate maintenance operation with SQLite-consistent DB + encryption-key backup and a tested restore path, not bundled with the video runtime migration.

**B1/B2 candidate checkpoint (2026-11-05):** Canonical `app/video_factory` + `remotion` sources, explicit parent build context, stdlib state/timing imports, immutable release tooling, exact Node/Remotion/Python inputs, local OFL fonts and build-time browser pin are implemented. Candidate image `sha256:981bc8b117c2e757b652bb36d77727fa1a9df938a3842e24f58c5755c28c2079` built successfully in the development user's store. Real ASGI tests passed both in an isolated locked venv and in the network-none image. Image/mounted renders passed source/browser/hash and five exact lossless-still comparisons, 2560×1440 / 566 frames / 18.866667s, full decode, minimum frame SSIM 0.998766 / mean 0.999943. Render times: 75.662s image, 76.449s mounted. Report: `/tmp/opencode/video-factory-container-0o4vw_w0/qualification.json`. Strict full-video hash equality initially failed on tiny lossy differences despite identical source/lossless frames; qualification now retains exact source/still gates plus tight per-frame/mean SSIM bounds rather than claiming bit-identical encodes. Debian repositories are not snapshot-pinned, so preserve the qualified immutable image. Source staging/managed selection rollback passed in temporary fixtures; production legacy restore/activation remains gated. See [`canonical rollout guide`](../../operations/video-factory-b1-b2-rollout.md). No live helper/unit/workflow/image-tag replacement, provider calls, uploads, publishing or production pruning; root storage is now tight after development image builds and needs an approved capacity/cleanup decision before more large builds.

**Verification:** 361 tests pass with `VIDEO_FACTORY_REAL_ASGI_TESTS=1` on locked Python 3.11 / Node 24, with no skips. Node 24 typecheck, Python/shell syntax, Node lock consistency, memory and whitespace checks pass. Candidate build and image-only real-ASGI tests also pass. The older locked FastAPI/Starlette/httpx stack emits deprecation/resource warnings; no broad SDK migration was mixed into this slice. Hosted CI has not run; commits are local and have not been pushed. Follow `AGENTS.md` → Git Checkpoints before accumulating further phase changes.

### C1 — Structured briefs, claim ledger and final-script checks

**Paths after B:** `app/video_factory/schemas.py`, `stages/research.py`, `stages/critic.py`, bridge/CLI/workflows, research tests and fixtures.

- [x] Forward existing audience, key_points, tone, draft, background_music and delivery targets end-to-end. Preserve explicit false/empty values and include the brief in CLI active-job reuse (C1a).
- [x] Add seed_sources end to end, requiring opt-in controlled static acquisition and enabled research for new seed jobs. Empty seeds preserve legacy request hashes; deliberate seeds skip incidental paid discovery (C1c).
- [x] Add validated spine_template and exact internal target_duration_seconds end to end; preserve minute/auto behavior and legacy identity for matching units/default fields. Use exact second targets in queue recovery, architect/script prompts and word/section budgeting rather than whole-minute truncation (C1d).
- [x] Prefer server-side script credentials; helpers no longer copy their environment key into requests. Retain the old direct-API alias as a fallback behind the service key; no new key field is needed. Credentials are excluded from briefs, identity hashes and CLI reuse state.
- [x] Persist bounded fetched-text snapshots/excerpts with stable source ID, reported URL, hash, method/time, owner/tier and provider publication metadata. Unreported final URL/version/date remain explicitly unknown; no snippet-only evidence (C1b).
- [x] Implement/test one controlled static acquisition boundary for seed/discovered URLs: all-answer public DNS, pinned TCP/verified TLS, per-hop redirect policy, no executed HTML/subresources, bounded bodies and hard child-process deadline. Record observed final URL and policy; no strict fallback to provider-managed text (C1c).
- [ ] Qualify production/live acquisition rollout and the separate D2 browser/subresource boundary. Strict acquisition remains opt-in; legacy provider mode cannot accept seeds and does not acquire controlled-network status.
- [x] Accept only snapshot source IDs and exact verified excerpt spans. Remove raw-URL/old-tag acceptance, unverified-to-grounded fallback, blanket GitHub/GitLab trust and description fallback to all uncited sources; recheck cached attribution under current policy (C1b).
- [x] Persist stable IDs for unchanged normalized claim text with **a list of supports**, hashes and spans. Use conservative known owner groups and mirror checks rather than URL counts; unmapped owners remain review-only (C1b).
- [x] Enforce curated repository project/publisher/content rules at approved immutable revisions and exact raw documentation/release-note paths, using controlled plain-text acquisition. Project-publisher authorship is explicit; individuals/signatures are unknown and issue/comment/PR author labels cannot grant authority. Initial Kubernetes/Prometheus profiles are historical evidence, with GitLab unapproved by default; unknown repositories/paper platforms remain review-only (C1e).
- [x] Preserve server-owned ledger claim IDs through script generation, normalization, text-only expansion/polish, cached-script checks and Python/Remotion composition. Reject dangling/stale initial/cache references before downstream audio work and invalid optional rewrites transactionally; mark historical diagnostics legacy_untracked, never implicitly verified (C1f).
- [x] Add validated factual/explanatory/illustrative/unknown declarations, preserve them through rewrites/composition, require spoken/persistent visible example disclosures and keep all kinds subject to numeric/evidence/semantic review. Labels cannot certify allegations as fictional; missing classifications remain unknown (C1g).
- [x] Persist exact prepared TTS input and input-bound pre-audio/post-SEO deterministic claim/numeric reports for narration, visible fields, titles/subtitles and all SEO/thumbnail hooks. Flag missing references, excerpt/claim quantity mismatches, preparation changes and composition divergence; missing semantic/audio review cannot produce an overall pass (C1g).
- [x] Implement an opt-in input-bound semantic critic contract/rubric for every final surface and selected claim/excerpt. Reject missing/stale/partial/unsupported-reference verdicts, persist bounded single-attempt reviews, and exercise polarity/entity/scope/example/prepared/SEO overreach with human-authored offline fixtures and stubbed responses. No-issue opinions remain uncalibrated and cannot override deterministic failures or approve uploads (C1h).
- [ ] Qualify/calibrate the selected live critic against reviewed semantic cases before using it as a production QC gate. Offline contract fixtures are not evidence of actual model accuracy or prompt-injection robustness; no mathematical truth certification is claimed. Critic defaults off; budget/live qualification approval remains required.
- [x] Sentence-prefix refit after normalization/expansion/polish, preserving identities and flagging unsplittable/qualifier-sensitive overflow. Bind fit history/current duration policy and recheck final/prepared narration; never silently refit cached audio inputs (C1i).
- [x] Bound optional narration corrections to one expansion and one polish per whole job with durable pre-call USD reservations at configured rate ceilings, fixed request/token/response/timeout caps and no retries/fallback/refunds. Default zero/unpriced skips optional paid rewrites; estimates assume separately approved/qualified route ceilings and do not cap other stages (C1i).
- [x] Enforce fail-closed current artifact/media/metadata QC in bridge and direct uploader, before OAuth/network and during admission. Independently revalidate research, final/semantic/fit inputs and bound grader evidence; direct files/force/dry-run flags cannot grant approval. Diagnostic drafts remain available; existing remote-ID discovery stays network-free (C1j).
- [ ] Qualify actual critic/audio/media graders and approved release-owned production QC profiles before enabling uploads. Registry is deliberately empty; mocked positive fixtures do not create qualification. Human review, model/pricing/provider approvals and production rollout remain separate gates.

**Verify:** unfetched URLs and arbitrary-owner repo claims fail; two same-owner URLs do not satisfy independent corroboration; hallucinated polish numbers are flagged; cached source provenance remains reproducible.

**C1a transport checkpoint (2026-11-05, user-authorized local commit `df1a358`):** Both workflow templates expose the six existing creative fields and forward them through the bridge's allowlist and CLI `--brief-json`. API metadata and idempotency include the same brief; explicit `[]` disables legacy chat delivery, while omitted/null fields retain API defaults. New templates default to no Telegram media and full-quality/no-music rendering. The CLI validates types/allowed fields and refuses request/credential overrides; active-job reuse compares the validated brief. Factory credentials take priority; direct legacy API callers retain their script-key fallback. Fresh **374 tests including real ASGI, no skips** and Node 24 typecheck pass, including real JavaScript workflow-expression evaluation and bridge/CLI/API metadata/conflict tests. Memory and staged syntax/scope/sensitive-pattern/whitespace checks pass. Existing locked-stack deprecation/resource warnings remain. No new source verification, draft/upload QC gate, image/render qualification, paid calls or live rollout is implied. Latest disk snapshot: 76.5% used / 14.16 GiB free; no cleanup by this session. No push; continue remaining C1 work in separately verified checkpoints.

**C1b excerpt-provenance checkpoint (2026-11-05, local commit `68bc8ed`):** New stdlib `stages/research.py` defines bounded text snapshots, content/source/initial-claim IDs, exact multi-support excerpts and conservative owner grouping. The existing Tavily/Jina adapters distinguish raw fetched text from snippets, bound responses and persist schema-2 ledgers atomically with private permissions, including failures. Snapshot text is the exact bounded distiller input, not a full-page archive; unreported final URLs remain null. Invalid source IDs, quote spans, self-declared cached authority, same-owner URLs and exact mirrors cannot establish grounding. Unverified claims never fall back into key points, and description attribution revalidates selected grounding claims instead of using all fetched/legacy URLs. Fresh **404 tests including real ASGI, no skips**, Node 24 typecheck and memory/staged syntax/scope/diff checks pass; release tests package the new stage files. Exact excerpts prove provenance, not claim entailment, final-script coverage, independence of reporting or factual truth. No seed-fetch surface, qualified DNS/redirect/subresource boundary, rewrite-ID propagation, semantic critic or upload-QC gate is claimed. No new dependencies, paid/live research calls, image/render qualification, deployment or publishing. No push; continue remaining C1 work with verified local commits under the authorization above.

**C1c controlled-acquisition checkpoint (2026-11-05, `ea95e9c`):** Opt-in static acquisition runs in a credential-free, site-disabled child with a hard deadline covering blocked DNS. All-answer address checks, pinned sockets, verified TLS hostname, per-hop redirect/domain/downgrade checks and body/type/encoding limits are tested; no scripts/subresources execute. Observed final URL/chain/body/policy metadata is retained and strict cached attribution requires controlled snapshots. Up to eight seed URLs reach the API through templates/bridge/CLI and participate in identity/reuse; empty seeds preserve legacy hashes. New seed jobs require enabled strict research, explicit seeds skip incidental discovery, and strict failure never falls back to provider text. **427 tests including real ASGI, no skips**, Node 24 typecheck, memory/dependency and staged scope/syntax/sensitive-pattern/whitespace checks pass. No actual source/provider call, image/render qualification, deployment, publishing, deletion or push. Production/live static qualification and D2 browser egress remain separate, explicit gates; strict mode remains off by default.

**C1d structured-target checkpoint (2026-11-05, `8b0b1b6`):** Optional validated narrative spines and 60-600 second targets reach both prompt paths and persist through templates/bridge/CLI/API, blueprints and queue recovery. Conflicting explicit units fail; matching units and default/derived fields retain old request identity. Fractional-minute budgets no longer truncate whole minutes; architect auto choices atomically persist both units and fail on persistence errors. **441 locked tests including real ASGI, no skips**, every supported second target, Node 24 typecheck, memory and staged scope/syntax/sensitive-pattern/whitespace checks pass. Encoded duration, final timeline, story quality and semantic truth are not certified. No provider/media/live calls, deployment, publishing, deletion or push; continue remaining C1 ownership/claim/QC under standing local-commit authorization.

**C1e repository-origin checkpoint (2026-11-06, `f0afc01`):** Curated project-publisher profiles bind reviewed release aliases to immutable commit IDs and exact documentation/release-note paths. Repository authority requires canonical raw URLs and controlled plain-text acquisition; HTML/provider-managed snapshots, unapproved refs/paths/projects and maintainer-looking issue/comment/PR metadata cannot grant it. Project publication is the explicit author role, with individual authorship/signatures unknown. Approved display/tag inputs normalize without bypassing either host or redirect policy; current policy recomputes cached publication metadata and revoked approvals stop attribution. Initial historical Kubernetes/Prometheus refs and selected file paths were checked through public read-only documentation/ref/path metadata; no default GitLab approval was inferred from the inspected 404 endpoint. The GitLab parser is covered by synthetic policy fixtures only. **460 locked tests including real ASGI, no skips**, Node 24 typecheck, memory/dependencies and staged syntax/scope/sensitive-pattern/whitespace checks pass. Origin and excerpt provenance do not certify factual meaning, currentness, named-author statements or upload readiness. No generation/provider or production acquisition/browser qualification, service changes, publishing, deletion or push; continue remaining C1 rewrite/final-QC work.

**C1f reference-flow checkpoint (2026-11-06, `f6d3b78`):** Revalidated selected research claims form a server-owned compact catalog; new scripts persist claim schema 1 and explicit per-section IDs. Normalization, text-only expansion/polishing and Python/Remotion composition retain those references. Unknown/duplicate/stale input or cache references fail before downstream audio work; invalid optional rewrite responses are rejected transactionally with original metadata preserved. Stored catalogs cannot authorize themselves, and legacy diagnostics remain untracked without borrowed Sources attribution. Attribution uses only referenced revalidated claims, never an empty-selection fallback. Actual TypeScript normalization and Root metadata preserve valid IDs and reject invalid props without changing timing. **482 locked tests including real ASGI, no skips**, Node 24 typecheck, memory/dependencies and staged syntax/scope/sensitive-pattern/whitespace checks pass, including stubbed pipeline artifacts and release manifests for the new Python/TS files. Structural reference integrity does not establish semantic coverage, paraphrase support, prepared-speech fidelity or delivery readiness. No actual provider/model calls, new browser/media qualification, service change, deployment/upload/publish, deletion or push; continue examples/final-script/SEO/sentence-fit/upload QC under standing local-commit authorization.

**C1g final-text diagnostic checkpoint (2026-11-06, `c423999`):** Declared factual/explanatory/illustrative/unknown kinds are validated, immutable during rewrites and preserved by Python/TypeScript composition. Illustrative sections need spoken cues and persistent labels; no classification exempts numbers or treats real-world allegations as proven fiction. Exact schema-1 prepared_tts.json is privately persisted and supplies new TTS calls. Fresh pre-audio/post-SEO reports bind script, selected revalidated evidence, prepared text, props and SEO with SHA-256 hashes/digest and per-surface check states. Deterministic checks flag missing factual refs, unmatched quantities/units, claim/excerpt number discrepancies, preparation deltas and composition divergence across visible fields and metadata. Semantic critic/audio fidelity remain not_run; overall fail/unknown and upload_eligible false. Diagnostic drafts may render; production upload enforcement is unfinished. **504 locked tests including real ASGI, no skips**, Node 24 typecheck, memory/dependencies and staged syntax/scope/sensitive-pattern/whitespace checks pass. Actual TS/Root checks cover classification; pipeline/provider/media fixtures are stubbed, not render/visual/provider qualification. No live service change, provider/model call, publishing, deletion or push. Next: semantic critic, sentence-aware refitting/corrective bounds and fail-closed bridge/uploader QC under standing local-commit authorization.

**C1h semantic-contract checkpoint (2026-11-06, `9fea0dd`):** Exact final script/prepared/visible/SEO text and current selected claim excerpts form a bounded packet with input/prompt/packet hashes. Strict complete per-claim/per-surface verdicts reject stale, partial, duplicate, invented or unsupported references; factual narration cannot be waived as non-factual. Rubric addresses polarity, entities, scope/currentness, quotes, misleading examples and prepared-speech changes while treating source strings as untrusted data. Post-SEO adapter defaults off; input/surface/output/HTTP-timeout bounds and disabled SDK retries limit each attempt. Private per-input/model pending records prevent automatic retries after uncertainty/corruption or input reversions, while valid exact-input cache responses revalidate. Complete no-issue opinions are reviewed but explicitly uncalibrated; combined reports remain fail/unknown, upload_eligible false and audio fidelity not_run. **530 locked tests including real ASGI without skips**, eight human-authored semantic contract fixtures with stubbed verdicts, stubbed pipeline and real locked SDK/in-memory HTTP transport pass, plus Node 24 typecheck, memory/dependencies and staged syntax/scope/sensitive-pattern/whitespace checks. This is not actual model-accuracy/prompt-injection calibration, a hard process deadline, dollar-budget guarantee or production upload qualification. No actual provider/model call, live service change, render/visual qualification, publishing, deletion or push. Continue sentence-aware fitting/corrective bounds and fail-closed upload QC under standing local-commit authorization; live calibration and existing operational/provider gates remain open.

**C1i fitting/budget checkpoint (2026-11-06, `09daa53`):** New narration is sentence-prefix refitted after normalization, expansion and polishing before script persistence/TTS. Sections, order, claim IDs and classifications survive; no word chopping, fabricated periods or excess-section deletion. Indivisible/ambiguous/qualifier-sensitive overflow stays intact and flagged. Private fit phase/hash audits and final-text-v2 bind current policy and inspect script/prepared word counts; cached text/audio is never silently refitted and missing/stale history remains unknown. Optional correction requests require explicit service-side approved USD and model-rate ceilings, default zero/unpriced skips. Durable reservations precede at most one expansion and one polish per whole job, with fixed request/output/response/HTTP-timeout caps and no SDK retries/fallback/refunds on uncertainty. This bounds local reservations under operator assumptions, not actual provider billing, all pipeline stages or a hard process deadline. **553 locked tests including real ASGI/SDK fixtures without skips**, Node 24 typecheck, memory/dependencies and staged syntax/scope/sensitive-pattern/whitespace checks pass. Only screening match is an unchanged baseline TTS fixture, inspected redacted; no new sensitive patterns. No actual provider/model call, live setting/service change, pricing approval, render/visual qualification, upload/publish, deletion or push. Continue fail-closed upload QC under standing local-commit authorization; measured runtime, live critic/rate calibration and existing operational/provider gates remain open.

**C1j upload-admission checkpoint (2026-11-06, `94a6b8b`):** Shared stdlib bridge/uploader gate binds private post-export QC snapshots to current request/research/script/prepared/props/SEO/fitting/semantic evidence, canonical review attempt, section audio, deliverable media and exact metadata. It independently revalidates source claims, final checks/fit/semantic coverage and bound audio/media grader contracts; snapshots/flags cannot register release-owned qualification. New/resumed/forced/direct-file uploads fail before OAuth/network on missing/stale/corrupt/unknown/failed/unqualified evidence, and admission rechecks detect changes during channel/session steps before sending media. Session metadata is bound; old unbound sessions require reconciliation, while existing recorded IDs remain network-free discoverable after expiry. Production profile registry is empty, current snapshots stay blocked and diagnostic rendering/download can complete; genuine model/audio/media grader qualification is not fabricated. **579 locked tests including real ASGI/SDK fixtures without skips**, real shared-gate bridge/uploader/CLI rejection, interrupted resume, mutation, private draft snapshots and stdlib-only import fixtures pass, plus Node 24 typecheck, memory/dependencies and staged syntax/scope/sensitive-pattern/whitespace checks. Positive profiles/grades are synthetic test contracts only. No actual upload, provider/model call, live changes, profile approval, new render/visual qualification, publishing, deletion or push. Continue C2 speech/provider contracts under standing local-commit authorization; budget/voice, critic/pricing/grade calibration and operational/independent-review gates remain open.

### C2 — Narration qualification and provider adapters

**Paths:** `providers/tts.py`, `providers/llm.py`, audio artifacts/provenance, secrets wiring and evaluation fixtures.

- [x] Define a small speech result contract: audio, raw/normalized alignment, approved spoken text hash, provider/model/voice/settings and timing capability. Adapt current providers before adding a candidate (C2a).
- [ ] Run approved short A/B samples on the corpus: ElevenLabs native character timestamps first; supported OpenAI replacement second if useful. Check actual account/model compatibility, commercial rights, cost/minute, latency, pronunciation, script fidelity and alignment errors.
- [x] Aggregate character timing into words with explicit normalization mapping. Store exact display text, spoken text and pronunciation mappings; captions describe actual speech without corrupting code labels (C2b).
- [ ] Check omissions/substitutions with independent transcript/listening samples, especially if a generative Realtime path is evaluated. Forced alignment alone does not prove the model read every approved word.
- [ ] Select one qualified primary and a qualified fallback policy. Lock provider/model/voice for a job; a mid-job switch fails or regenerates all narration under a new revision, never mixes voices silently (enforced for existing adapters in C2a; candidate qualification pending).
- [ ] Evaluate current OpenRouter routes on structured-output validity, supported claims, style rubric, latency and cost. Confirm route/model IDs in the live catalog; do not select defaults from names in a document alone.

**Verify:** saved section audio/alignment/provenance reproduce the brief; operator approves voice; production has a supported narration route by November 27 target. Credential acquisition and paid tests are explicit operator dependencies.

**C2a speech-contract checkpoint (2026-11-06, `cf07b16`):** Stdlib `video_factory/providers/tts.py` defines schema-1 speech results, raw-provider byte archiving (`audio/raw/section_N.mp3`), per-section receipts (`audio/section_N.speech.json`) and job-level `speech_provenance.json` for the existing OpenAI MP3 and `edge-tts` adapters. Results bind exact prepared-text SHA-256, requested `(provider, model, voice)` (`model: null` for `edge-tts`), non-secret pacing settings and provider MP3 byte hashes/sizes while keeping `timing_capability: "none"`, `raw_alignment: null` and `normalized_alignment: null` explicit. Fresh runs reject mid-job provider, model or voice drift before rendering, archive raw provider bytes before `normalize_audio_loudness`, and distinguish raw vs processed audio with `normalization_outcome` (`applied_unmeasured`/`failed`/`unknown`) and `decode`/`speech_fidelity`/`alignment: not_run`. Cached runs restore `(tts_provider, tts_model, tts_voice)` only when all section receipts are `byte_bound` and consistent; legacy untracked or stale/mixed caches keep identity `null` and never qualify cache reuse or `upload_qc.json`. **587 locked tests including real ASGI/SDK fixtures, no skips**, Node 24 typecheck, memory and staged checks pass. No live/paid speech calls or candidate provider/voice qualification occurred.

**C2b pronunciation-mapping and alignment checkpoint (2026-11-06, `c5fa2b6`):** `video_factory/providers/tts.py` adds `prepare-tts-v2` (`build_prepared_tts`, `prepare_spoken_section`, `validate_prepared_spoken_section`, `reconstruct_spoken_text`) and character-timestamp normalization (`normalize_raw_character_alignment`, `aggregate_character_alignment`, `validate_normalized_alignment`, `build_aligned_subtitle_cues`). `prepared_tts.json` persists `display_text`, spoken `text`, hashes, `glossary_version`/`glossary_sha256`, reconstructible `pronunciation_mappings`, and word-level display/spoken spans; `stages/critic.py` fails `prepared_section_identity` if mappings or word spans are tampered. `generate_subtitles` uses prepared spoken text (or validated `normalized_alignment` word cues when present) while keeping `code`, `command_list`, `config_snippet`, and `diagram_nodes` literal in `props.json`. Non-MP3-only adapters can validate `timing_capability: "character_aligned"` results while `"openai"` and `"edge-tts"` remain strictly `"none"`. **591 locked tests including real ASGI/SDK fixtures, no skips**, Node 24 typecheck, memory and staged checks pass. No live/paid speech calls or candidate provider/voice qualification occurred.

### C3 — Authoritative timeline and reliable checkpoints

**Paths:** `stages/timeline.py`, artifact validation, Remotion props/composition metadata, subtitle/chapter generation, checkpoint tests.

- [x] Freeze the final spoken script before TTS. Persist raw audio and the trim/speed transform; align to final processed narration or apply the measured transform and verify it. Do not infer the trim amount from a filter string (C3a).
- [x] Build `timeline.json` with integer frame boundaries, audio-relative high-resolution word times and audio placement. Use exclusive end frames; define one rounding rule and sample/frame conversion at boundaries (C3a).
- [x] Drive render props, total frames, SRT, chapter export and visual beat anchors from it. Caption alignment uses high-resolution speech timing rather than losing precision to frame quantization (C3a).
- [x] Validate cached audio per section using input hashes, provider settings, stream/duration checks and a decode pass. Reuse valid sections, restore original provenance, and regenerate only invalidated sections within the locked voice policy (C3b).
- [x] Invalidate downstream artifacts transitively when script, audio, alignment, beats, theme or renderer changes. Unversioned legacy artifacts may be previewed but do not satisfy a new checkpoint contract without validation/regeneration (C3b).
- [x] Before completed status, ffprobe verifies streams/dimensions/duration and FFmpeg decodes the output; metadata-only probing is not a full decode check (C3b).
- [x] Persist per-stage duration, provider usage, estimated cost with pricing version and periodic heartbeat during long subprocesses. Mark unavailable costs unknown, not zero; serialize status writers to avoid lost heartbeat/stage updates (C3b).

**Verify:** forced interruption resumes valid sections without new TTS calls; altered inputs invalidate the correct descendants; corrupt media never completes; scene cuts are frame-exact; manually checked caption boundaries reach p95 <250 ms on the labeled evaluation set.

**C3a authoritative-timeline checkpoint (2026-11-06, `379e320`):** Stdlib `video_factory/stages/timeline.py` (`timeline-v1`) builds and validates `timeline.json` with exclusive `end_frame` boundaries (`[start_frame, end_frame)`), one rounding rule (`math.floor(seconds * FPS + 0.5)` at 30 fps), exact 48 kHz sample conversion (`1600` samples/frame), measured `timing_transform` records (`identity_verified`, `measured_trim_verified`, or `unmeasured_postprocess` — never inferred from a filter string), high-resolution audio-relative and timeline-absolute word times, `audio_placement`, and deterministic 3–8s visual `beat_anchors`. `timeline.json` drives `props.json` total duration/frames, `render_frame_range`, `subtitles.srt`/`subtitles.json` (`timeline_subtitles`), and YouTube chapters (`timeline_chapters`). **593 locked tests including real ASGI/SDK fixtures, no skips**, Node 24 typecheck, memory and staged checks pass. No live/paid provider calls occurred.

**C3b checkpoint-validation and telemetry checkpoint (2026-11-06, `7c3761d`):** Extended `video_factory/providers/tts.py`, `video_factory/stages/timeline.py`, and `video_factory/server.py` with per-section audio cache validation (`validate_cached_audio_section`), full `ffprobe` + `ffmpeg -v error -xerror` audio/video decode verification (`probe_and_decode_audio`, `verify_rendered_media` writing `media_verification.json`), transitive downstream artifact invalidation (`plan_transitive_invalidation`, `apply_artifact_invalidation`, `checkpoint_manifest.json` `checkpoint-v1`), and per-stage telemetry (`JobTelemetry` writing `telemetry.json` and serialized `status.json` summaries under `status_lock(job_dir)`). Valid cached sections reuse audio and restore provenance without calling `synthesize_speech`; invalidated sections regenerate within the locked `(provider, model, voice)` policy while mid-job voice drift fails closed before render. Unversioned legacy artifacts may be previewed in `draft` mode (`legacy_preview_only: True`) without satisfying `satisfies_checkpoint_contract`. Corrupt `mdat` packets fail before `completed`; unpriced/unreported calls record `"unknown"` cost (never `0`). **601 locked tests including real ASGI/SDK fixtures, no skips**, Node 24 typecheck, memory and staged checks pass. No live/paid provider calls occurred.

### D1 — Writing and phone-first visual beats

**Paths:** style guide/config, `stages/beats.py`, critic, Remotion theme/components/scenes.

- [x] Add house style, bounded banned-prose lint, one substantive anchor per section, and at most one critic/rewrite pass. Exact source quotations and code identifiers are not automatically rewritten because they contain a banned word (D1a).
- [x] Add distinct narrative spines and a payoff-first cold open within the first 8 seconds; optional ≤1-second stinger is part of the timeline, never a new hardcoded timing offset (D1a).
- [x] Plan beats using stable token/word ranges, not ambiguous repeated cue strings. Target 3–8 seconds, median ≤6 seconds; longer code-reading holds require an explicit review reason rather than frantic meaningless cuts (D1a).
- [x] Introduce typography tokens (body ≥36 px, secondary ≥28 px on the 1080p design canvas), compact headings and a large primary safe-frame visual. Refuse over-dense content rather than shrink type; conservative wrap estimates are not browser/OCR/phone certification (D1b).
- [x] Implement CameraFrame and actual frame-bound progressive code/terminal/compare/diagram focus, excerpt/claim-linked QuoteCard/KineticStat and optional obligation-bearing neutral text wordmarks. No downloaded logos, inferred rights or truth badges; literal source/code stays exact (D1b).
- [x] Remove Remotion keyword-node/auto-edge synthesis and invented config fallback; require explicit non-placeholder topology and show a concept diagnostic when unavailable. ELK remains deferred (D1a/D1b).
- [ ] Obtain operator review of sampled 640×360 stills/motion and the later reference episode. D1b's network-none synthetic smoke and developer inspection are not that approval; external raster/draw.io label/OCR quality and real asset rights remain unresolved.

**Verify:** deterministic beat fixtures cover every interval and reference valid words/claims; code/data stay exact; operator reviews sampled 640×360 frames and a short motion preview before a full episode render.

**D1a house-style, diagram-honesty, and beat-planner checkpoint (2026-11-06, `c87b5de`):** Added stdlib `video_factory/stages/beats.py` (`beats-v1`, `house-style-v1`) and wired it into `stages/critic.py`, `stages/timeline.py`, and `server.py`. `collect_protected_spans`, `lint_banned_prose`, and `rewrite_banned_prose_bounded` detect and rewrite banned marketing buzzwords while protecting exact source quotations (`verified_claims` excerpts/text and quoted spans) and code/CLI identifiers (inline backticks, `--flags`, `/paths`, `snake_case`, `camelCase`, `ENV_VARS`, and tokens from `code`/`config_snippet`/`command_list`) byte-for-byte. `check_substantive_anchor` verifies each section has a concrete anchor, and `validate_diagram_topology` / `is_placeholder_diagram_label` reject placeholder labels (`Node A`, `Service 1`, `Component 1`, `Monitoring Hub`, `Placeholder`) and diagrams forced onto non-system topics (`learning path`, `study guide`, `career roadmap`). `validate_cold_open`, `plan_beat_sheet`, and `validate_beat_sheet` write `beats.json` with payoff-first cold open validation (≤8.0s), optional ≤1.0s stinger segments in `timeline.json`, and 3–8s visual beats bound to contiguous 0-based `prepared_tts` word-index ranges (`median ≤ 6.0s`, explicit `hold_reason` required for >8.0s / ≤10.0s code holds). **606 locked tests including real ASGI/SDK fixtures**, Node 24 typecheck, memory and staged checks pass. No live/paid provider calls occurred.

**D1b renderer checkpoint (2026-11-06, `a9b01d0`):** Continued from AGY's clean takeover without repeating C2a–D1a. Added native 36/28px typography floors, conservative density refusal and exact code windows beyond line 12; bounded camera and actual absolute beat focus drive code/terminal/compare/diagram scenes. Root/actual sequences consume compact validated timeline scheduling (including supplied cold-open/stinger frames), while unversioned props preserve legacy timing. Quote/stat cards require current exact-excerpt/claim-linked evidence, use provenance-only badges and retain rights review; optional wordmarks are obligation-bearing text badges, not downloaded logos. Renderer keyword-node/auto-edge and config synthesis are removed. New visible card/beat/wordmark text remains checked. **616 locked tests including real ASGI/SDK/actual TS/React without skips**, Node 24 typecheck, memory/dependencies and staged syntax/scope/sensitive-pattern/whitespace checks pass. Network-none existing development-image frontend-source smoke produced seven 1440p stills, 640×360 samples and a fully decoded 180-frame H.264 clip, with exact current source/browser hashes. Developer inspection is not operator phone/reference/rights/speech/production approval; those gates remain open. No image build, provider/model call, live source fetch, deployment, upload/publish, production deletion, timer activation or push. Continue D2 offline receipt/isolation fixtures under standing local-commit authorization.

### D2 — Isolated source receipts, end-to-end

**Paths:** `video-factory/capture/`, capture unit/network policy, evidence manifests, Remotion `EvidenceShot.tsx`, security/DOM fixtures.

- [x] **D2a offline vertical (`td-789931`, `f484ec6`):** Current source/HTML/excerpt-bound supplied snapshot → rootless non-root/read-only/network-none worker → hash/CRC/bitstream/geometry/digest-bound PNG manifest → draft-only EvidenceShot/attribution under one pixel/camera transform. Synthetic fixture and offline snapshot modes remain distinct; no live-site/OCR/rights/privacy qualification is inferred. Native matched-quote fallback and explicit screenshot production-QC rejection are tested. Capture scripts are included in immutable release/image source layout; no build/deployment occurred.
- [x] **D2a independent boundary checks:** Existing immutable development image, identical sandbox flags, loopback positive control then zero browser sentinel hits/responses without URL validation/CSP, private/metadata/IPv6/DNS/subresource denial, script sentinel, changed/ambiguous/hidden/cross-node text, walls/CAPTCHA, missing fonts/styles/images/CSS assets and sensitive-text refusal. Actual PNG fully decodes; four 1440p stills/640×360 samples and a decoded 180-frame clip pass. **631 locked tests/no skips**, Node 24 typecheck and memory/dependencies pass. Reports in canonical handoffs. Developer inspection is not operator phone/rights approval.

The original end-to-end/production D2 gates below are intentionally still open:

- [ ] Build the smallest first slice: one official docs source, exact excerpt, PNG/manifest, one EvidenceShot beat and attribution. Expand to a curated official-source set only after this renders correctly.
- [ ] Use a rootless, non-root, resource-limited browser with no credentials, no host mounts beyond a bounded output area, read-only rootfs and controlled temporary storage. Use a job request queue/manifest handoff or a narrowly authenticated private service, not an unauthenticated host-reachable capture API.
- [ ] Enforce public HTTP(S)-only egress for all requests, redirects, DNS results and subresources. Block loopback/private/link-local/metadata and host gateway destinations, including IPv6; disable unnecessary downloads, service workers and WebSockets. Test the enforced boundary independently of URL validation.
- [ ] Use bounded DOM readiness, fonts/images and exact excerpt localization first. Fuzzy matches only become eligible after unambiguous verification; do not silently highlight a different sentence.
- [ ] Record CSS viewport coordinates, device scale factor, crop and image dimensions, so highlight transforms are correct through camera zoom. Keep provenance/hash/capture time and scrub incidental personal data before storing the final artifact.
- [ ] Abort walls/challenges/CAPTCHAs without bypass. Cosmetic clutter cleanup is allowlisted and recorded, never used to disguise failed access. Fall back only to a verified native quote/data card.
- [ ] OCR the target crop, then render dynamic highlight/spotlight and attribution. Keep screenshot content out of instruction prompts; research text remains explicitly untrusted data too.

**Verify:** offline pages cover cross-node text, changed excerpts, cookie wall, missing fonts, redirect-to-private, subresource SSRF, rebinding and CAPTCHA rejection. A small approved live sample confirms official-site behavior. The reference episode includes ≥3 validated receipts or sourced data cards per approximately five minutes.

### D3 — Final mix and calibrated QA

**Paths:** music/SFX manifest, pronunciation glossary, final export, `stages/qc.py`, `quality.json`, contact-sheet output.

- [x] **D3a offline diagnostics (`td-92c8cb`, `1c93198`):** Current master/timeline/props-bound exact encoded-frame scene/beat boundaries, midpoints, longest-hold and conservative static-worst-text selection; verify decoded frame count/every PTS before extracting 640×360 PNGs without frame-rate resampling. Bounded private paginated contact sheets/index record frame/time/reason/cell maps and decoded/artifact/plan/tool evidence. Coverage omissions remain unknown. Expected failures replace stale success with explicit failure/unresolved checks and remove only the unique failed attempt; old review images remain private.
- [x] **D3a status/long-export regression:** `quality.json` is advisory, not an upload grader; technical diagnostic pass never makes overall quality pass. OCR/phone/operator/semantic/audio checks remain explicit unresolved, `upload_eligible: false`. **647 locked tests/no skips**, Node 24 typecheck, memory/dependencies/staged checks pass. Full existing-image/network-none **778-frame 1440p** clip fully decodes, **19 phone samples/four sheets**, exact frame/PNG/cell RGB checks and current source/input/artifact hashes pass. Full export exposed a pre-existing pinned-renderer post-import font-handle reset: deferred font registration and a baseline-failing regression eliminate orphan timers while retaining readiness/error refusal. Report in canonical handoffs. No image build/runtime deployment or production/rights/phone/OCR/audio qualification occurred.

- [x] **D3b encoded-mix diagnostics (`td-d0a43b`, `8c8405b`):** Read-only per-final-variant loudnorm **input** LUFS/oversampled true-peak/LRA/threshold measurement after exports/metadata, full decode/end-progress/duration and current byte/policy/tool/report bindings. Private advisory `mix_diagnostics.json` attaches current evidence to `quality.json` without granting speech/rights/listener/OCR/phone/operator/production qualification. Printed-precision target boundaries, silence/short/missing/ambiguous/stale/corrupt/incomplete cases are failed/unresolved, not implicit passes. No deliverable normalization, asset addition or `audio_qc.json` grader fabrication.
- [x] **D3b offline verification:** **665 locked tests/no skips**, Node 24 typecheck and memory/dependencies/whitespace pass. Eight original synthetic encoded cases pass inside the existing immutable read-only-rootfs/network-none image (FFmpeg/ffprobe **5.1.9**, host tests **8.0.1**), source bytes unchanged and current source hash bound. Includes programme-target pass, peak failure despite in-band LUFS, silence/short/missing/multiple tracks and intersample true-peak violation missed by sample peak. Reports in canonical handoffs. Engineering diagnostics do not qualify actual meters, voices, music, rights, listening or reference episodes.

- [x] **D3c offline two-pass candidates (`td-176f36`, `bad09cb`):** Opt-in local module/stdlib helper only, no server/default delivery switch. Fresh bound first-pass input stats drive one AAC/48 kHz measured-parameter pass with encoder headroom and actual linear/dynamic mode recorded. Independent encoded target remeasurement/full decode and exact video payload/timestamps/frame continuity gate technical usability. Source/metadata/chapters/old attempts remain; silent/short/missing/ambiguous/out-of-range/stale/partial/mutated/target-missing candidates refuse without a repair loop. Shared artifact lease, inactive-job/path/storage/process limits, immutable helper packaging and latest-pointer invalidation are covered.
- [x] **D3c offline verification:** **681 locked tests/no skips**, Node 24 typecheck. Existing immutable read-only-rootfs/network-none image checks eight original synthetic cases: three independently verified candidates/five refusals, unchanged sources, current code/candidate hashes. Quiet **−14.06 LUFS / −12.65 dBTP** linear and peak-heavy **−14.34 LUFS / −2.95 dBTP** dynamic pass encoded targets (image FFmpeg/ffprobe 5.1.9, host tests 8.0.1). Reports in canonical handoffs. Technical candidates remain overall unknown/fail and upload false; no rights/speech/listening/effects/OCR/phone/operator/production qualification or runtime adoption is inferred.

- [x] **D3d offline asset declarations/ducking (`td-f31435`, `858f53c`):** Strict current local PCM WAV/license/credit/use/provenance manifests, explicit full-duration bed/bounded non-overlapping sample/frame SFX and no downloads/scans/implicit loops or rights inference. Opt-in mixer/stdlib helper only: dry narration unity, music-only sidechain RMS compression and unnormalized summing. Fixed 1024-sample blocks solve the tail/EOF issue exposed by exact PCM comparisons. Full decode, forced local MOV/WAV protocols, original video payload/timestamps/metadata/chapters and current asset/license/output bytes are checked; full diagnostic artifacts and target-pass candidates are distinct. All rights/credit/narration/listener/SFX/calibration/production reviews remain unrun and upload false.
- [x] **D3d offline verification:** **698 locked tests/no skips**, Node 24 typecheck, existing immutable read-only-rootfs/network-none proof with exact current code/input/output hashes and original source/license bytes retained. Synthetic output **−14.63 LUFS / −12.56 dBTP**, music attenuation **14.5701 dB**, recovery **−0.0247 dB**, tail **+0.0048 dB**, dry narration change **−0.0000019 dB**, cue contrast **67.3073 dB**. PCM cue max error **8.43e−9**, repeat output identical (image FFmpeg/ffprobe 5.1.9, host 8.0.1); self-approved/stale/unsafe/partial/target-missing cases tested. Reports in canonical handoffs; these are synthetic technical checks, not asset rights, real-speech/listening or production qualification.

The remaining real-asset/credit/runtime/OCR/calibrated-reference gates are intentionally open:

- [x] **D3e offline OCR/readability software (`td-f3b431`, `2cee132`):** Optional existing local Tesseract TSV on current hash-bound phone PNGs; no installs/downloads/provider/Codex calls. Strict TSV/PNG/schema/confidence/geometry, capped cooperative local IO/planning deadline and bounded credential-free/thread-limited engine calls. Private statistics only: no recognized plaintext/text-derived hashes or prompt/gallery use. Missing/disabled/language unavailable not_run, failures fail, partial coverage unknown; calibration/phone/human/rights/production unresolved and uploads false. **720 locked tests/no skips**, Node 24 typecheck/dependencies; independent re-review confirms privacy/deadline fixes (kernel reads are not claimed interruptible). Real synthetic video/12 PNG unavailable-engine proof in handoffs; actual OCR remains **not_run** because engine/library/cache are absent. Synthetic clear/tiny/blank PNG+TSV stubs/dummy subprocesses do not qualify real OCR/calibration/reference work, whose gates remain open.

**Coordination exploration (2026-11-07, `td-30d807`):** User authorized capability/model queries and one bounded read-only Codex review of D3d `858f53c`, not general provider usage or native agent/config/upgrade changes. Installed 0.98.0 catalog/protocol discovery succeeded; the one static-review attempt timed out without a completed report. No review/qualification approval or additional model attempt is inferred. See `docs/operations/codex-coordination.md` and canonical handoff for actual capabilities, unresolved inference/usage and retry-approval boundary. This exploration does not check off the remaining human/production gates.

- [ ] Add operator-supplied licensed music/SFX with license/attribution metadata and narration ducking. Do not download arbitrary tracks or treat platform library membership as blanket rights clearance.
- [ ] Measure and normalize the **final mix**, including music/SFX, to -14 LUFS ±1 LU and true peak ≤-1 dBTP. Recheck encoded deliverables; do not use a fixed LUFS target as the sole short-SFX loudness criterion.
- [ ] Generate contact sheets and sample beat midpoints, scene boundaries and longest/worst-case text frames at phone size. Use local OCR first; optional paid vision checks require budget and redaction approval.
- [ ] Store check status as pass/fail/not_run/unknown plus evidence and tool version. Unknown critical checks never become implicit passes. Start subjective OCR/critic scores in advisory mode, calibrate on operator labels, then gate.

**Verify / reference gate:** one 4–6 minute episode receives explicit operator approval on phone and desktop; no unsupported numeric assertions or unlabeled examples; no banned marketing prose; readable focal text; qualified captions; receipts; measured pacing and final audio. A machine score alone cannot declare it publishable.

### E1 — Delivery attachments and operator review

**Paths:** host uploader/delivery code, `ThumbnailStill.tsx`, workflow templates, QC/review endpoints, review state tests.

- [x] **E1h disabled canonical fixture attachment ledger software (`td-61ce53`, `88a6fe1`, verified 2026-11-09).**
  Explicit Python-only marker plus paired fixture transport/request writes the actual canonical owned `youtube.attachments.synthetic_fixture` namespace through the shared E1f engine (synthetic/`live_verified:false`, no sidecar). Protected other-provider/video/ID/status/history JSON values, exact raw-byte pre/post checks and precomputed serializer/private readback refuse lost/substituted writes; no self-invalidating hash or automatic reset/migration. Pending/ack durability, uncertain replay/refusal, explicit reconciliation and track conflicts preserve identity without another mutation/video insert. Default None/CLI/env/sidecar/expired-ID behavior unchanged; mixed/foreign/legacy states refuse. **955 locked tests/no skips**,29 focused canonical cases/typecheck/dependencies, independent scoped review PASS; parent five-child/four-SIGKILL source-bound proof in handoffs. Trusted mocks/cooperating writers/cooperative deadlines, not hostile CAS or live qualification; action flags false, no real adapter/OAuth/upload/publish/adoption. Unrelated config/HANDOFF paragraph excluded from commits; remaining live/formal/qualification gates stay open.

- [x] **E1g disabled authenticated-review action contract software (`td-784214`, `00b7592`, verified 2026-11-08).**
  Explicit trusted synthetic principal/session/CSRF adapter,32-byte key/integer UTC clock/exact operator allowlist only; defaults refuse before IO/callbacks. Confirmed POST approve/reject, canonical domain-separated HMAC/constant-time verification binds current job/path/revision/pointer/snapshot/action/notes/nonce/1–300s expiry/policy/source. One lease durably consumes nonce before shared E1b decision rules, then applied completion binds durable decision/decided records; replay/stale/expiry/revocation/orphan/crash states refuse without repair. **926 locked tests/no skips**,35 parent security tests/typecheck/dependencies; independent scoped review PASS and source-bound seven-child/four-SIGKILL proof in handoffs. No raw token/key persistence, live identity/endpoint/Telegram/CLI/env activation or publish/schedule action; qualification remains unresolved/action flags false. E1b source change invalidates pre-change latest reviews without migration; real identity/key/time/session/CSRF/adoption and broader gates below remain open. Unrelated OpenCode config/HANDOFF hunk excluded from commits.

- [x] **E1f disabled host attachment substep simulation software (`td-837c37`, `3a66cf8`, verified 2026-11-08).**
  Paired keyword-only fixture/mock seam, no CLI/env switch/real adapter, normal uploaded-ID/video behavior preserved. Separate sealed diagnostic state binds canonical ledger bytes/current approved nonrealistic E1b/E1e/media/metadata/artifacts/policy/sources, persists pending before callbacks and ack before return, refuses replay and preserves explicit reconciliation/track conflicts without video re-upload or canonical state changes. **Scoped independent path-ordering re-review PASS by inspection**; reviewer git checks denied/tests unrun, parent confirmed exact committed bytes and freshly passed six focused path/default regressions. Original finding closed only; formal task acceptance/whole-plan/production approval not inferred. Prior **891 locked tests/no skips**, typecheck/dependencies and four audited child/SIGKILL checks remain the feature baseline; no application change, full-suite repeat or delivery advancement for this docs-only closure. Overall unknown/live checks not_run/action flags false; real adapters/canonical ledger integration/adoption and remaining E1/qualification gates stay open. No OAuth/transmission/upload/publish/deploy.

- [x] **E1e offline delivery-preflight/attachment-reconciliation software (`td-75ec37`, `86b6195`, verified 2026-11-08).**
  Pure opt-in read-only context/evaluate, exact current E1a/E1b/media/metadata/thumbnail/SRT/policy/source binding, fixture-only identities/strict bounded declarations/observations. Full independent attempt histories preserve uncertainty/active attempts/track conflicts; real shared QC remains separate/blocked. Reviewer-found ledger hardlink-alias/pre-encoding allocation gaps fixed and re-reviewed; bounded traversal/single-link regular pre-read checks assume cooperating writers, not hostile swaps. Redundant disclosure fingerprint removed. **851 locked tests/no skips**, Node 24 typecheck/dependencies; parent15 actual audited CLI cases/current-source proof in handoffs. No sidecar authority/ledger or credential/network reads, runtime/uploader/bridge/workflow/QC/review changes, OAuth/attachment/upload/publish operations or retry/insertion permission. Overall unknown, eight live checks not_run, profiles empty; live preflight/reconciliation/qualification gates below stay open.

- [x] **E1d optional-MP4/job-ID sanitized preview software (`td-de4a43`, `993bb97`, verified 2026-11-08).**
  Repository-only template/strict authenticated bridge projection; literal-true optional download, binary-independent ID/allowlisted summary, unverified enum QC/presence-only SEO/fixed errors and default upload-off/private/QC/retry gates. **Independent scoped source review PASS 2026-11-09**, no supported blockers; reviewer read/grep only after git denial, parent confirmed six files exactly match `993bb97`/HEAD/worktree and freshly passed **29 focused bridge/workflow regressions**. Documented compatibility: enabled downloads can fail before summary for completed jobs with expired/missing descriptors; relative descriptor is not availability/browser-auth assurance. No code/delivery advancement or new full-suite run for this docs-only closure; prior E1d810/current E1h955 baselines remain historical. Actual n8n import/execution and formal acceptance/deployment/live browser/operator/qualification remain open; legacy raw status/streaming/start-only unchanged. No live import/transmission/OAuth/upload/publish/deploy approval; unrelated config/HANDOFF hunk excluded from commits.

- [x] **E1c offline sanitized review-digest preparation software (`td-0f852f`, `f3da326`, verified 2026-11-08).**
  Minimal current-review/attachment/input/policy/source-bound local allowlist, private bounded retained attempts/latest pointer and path/schema/stale/concurrency/partial/deadline refusal. Existing text only, no generated alternatives/raw sources/QC/URLs/actor/notes/reasons/capture/browser/delivery/remote-ID fields; presence summaries unassessed. Reviewer-discovered identifier-shaped text gap fixed/re-reviewed: whole-value v2 withholds digits and 11+ identifier-like sequences, but sensitive ordinary prose/shorter or obfuscated IDs may evade and benign numbers/long words may withhold. **796 locked tests/no skips**, Node 24 typecheck/dependencies; parent14 CLI calls/three attempts/current-source evidence in handoffs. Text privacy and all qualification checks remain not_run, overall unknown/uploads/transmission false, profiles empty. No sending/Studio URL/HTTP/Telegram/OAuth/upload/publish/default-delivery changes; full outbound digest and real review/qualification gates below stay open.

- [x] **E1b offline disclosure/review intent software (`td-d0dcc8`, `09d723a`, verified 2026-11-08):** Opt-in stdlib CLI/private immutable revision history binds explicit disclosure/reason/realism/self-declared actor/time/notes to current attachment/source/QC presence/hash/job/policy/review-source inputs. Unknown/realistic cases cannot approve, rejection notes required; only awaiting_review→approved/rejected. Shared lease, strict bounded private records, stale/replay/concurrency/path/corruption/refusal and persistent completion markers preserve history across pointer invalidation; actual interrupted-decision/rebuild gap was fixed and independently re-reviewed. Cooperative deadline checks cover persistence; uncertain acknowledgement never auto-retries/repairs. **769 locked tests/no skips**, Node 24 typecheck/dependencies; parent actual 12 CLI calls/three revisions and fresh real thumbnail render/decode evidence in handoffs. This is not authenticated operator/disclosure/QC/rights/remote/production authorization; overall unknown, uploads false, all eight checks not_run, profiles empty. No HTTP/Telegram/OAuth/upload/schedule/publish integration; remaining live E1 gates stay open.

- [x] **E1a offline thumbnail/SRT preparation software (`td-e740e9`, feature `3e3480e`); review fix `3992215`, verified 2026-11-09 (`td-8b3f44`).**
  Independent scoped re-review PASS after fixing uncapped media-verifier rehash: optional shared reader defaults unchanged, E1a injects existing bounded 64-KiB/2-GiB/shared-deadline reader, no fallback after error. Actual growth/deadline/default-reader regressions preserve old review artifacts/lease and prevent tool/render calls on refusal. **958 locked tests/no skips**,21 focused tests/typecheck/dependencies; fresh actual immutable-image/network-none PNG render/decode/current-source receipt proof in handoffs. Earlier source-bound receipts become stale; preserve attempts/prepare fresh, no migration/relabeling. Dedicated literal-text Still/strict current SRT/PNG/provenance remain local preparation only: status unknown/upload false/eight checks not_run, no rights/operator/production clearance. Legacy server thumbnail/default delivery and all live OAuth/upload/publish/adoption gates unchanged/open; unrelated config/HANDOFF hunk excluded from commits.

- [ ] Keep OAuth delivery on the host/bridge side where it currently belongs. New factory modules must not force a wholesale OAuth relocation or duplicate uploader implementation; retain `scripts/youtube-upload` as a thin CLI when its logic is extracted.
- [ ] Render the dedicated thumbnail; use safe text inputs rather than interpolating arbitrary titles into FFmpeg filters. Record thumbnail and SRT hashes.
- [ ] Verify OAuth grants before use: captions insertion requires broader permission than upload-only credentials. Reauthorization, channel custom-thumbnail eligibility and processing readiness are explicit preflights.
- [ ] Set synthetic-media decision plus reason explicitly; unknown/realistic-asset cases require review. Upload private, persist ID, then attach thumbnail and captions with independent resumable/reconcilable substep state, including caption track IDs.
- [ ] Enforce QC in the delivery entry point as well as n8n so direct bridge calls cannot bypass it. Existing test/draft behavior is explicit and cannot publish.
- [ ] Make MP4 download optional; carry job ID, authenticated preview location and sanitized QC/SEO summaries through n8n, not the master binary or capture/session secrets.
- [ ] Send Studio URL, alternative titles, thumbnail text, pinned-comment draft, sources/receipts, QC failures and disclosure decision in an outbound Telegram digest. Private Studio access remains owner-authorized, not a shareable public preview.
- [ ] Model decisions durably: awaiting_review → approved / rejected / scheduled / published, with actor/time/job revision. Rejection stores notes; targeted rebuild invalidates descendants and requires a new review revision, without deleting the old uploaded video.
- [ ] Initial approval is manual in Studio or an authenticated tailnet review page. Interactive Telegram callbacks require separately approved connectivity and installed-version compatibility, allowlisted operator/chat IDs, expiring one-use actions and replay protection. A URL GET must not publish; use explicit confirmation + authorized POST.
- [ ] Add API publish/schedule only after scoped credential preflight and operator approval on a **disposable test video**, never an existing real upload. Validate future timezone-aware publishAt; past timestamps can publish immediately. Preserve other mutable status settings when updating, and verify the remote result.

**Verify:** failed/missing QC blocks upload; an attachment failure does not re-upload video; unauthorized/replayed/stale-revision callbacks fail; rejection stays private; schedule rejects past/naive dates. A private upload works without any new public webhook; automated public publishing remains disabled until its separate test is authorized.

### F1 — Trend scout, digest first

**Paths:** a separate `Video Factory - Trend Scout` workflow, small collector/scoring module, topic ledger, sanitized feed fixtures.

- [x] **F1e disabled offline daily-limit/budget-admission software (`td-fa5962`, verified 2026-11-10; checkpoint pending).**
  Explicit frozen fixture policy/clock/capacity/killswitch only, defaults refuse beforeIO/callbacks. Disjoint private bounded JSON accounting, immutable upstream/policy/protocol/source identities, existing reservation key/idempotent historical replay and <=1UTCday/int64 estimated-microUSD ceiling derived from history in one atomic pending/fsync/replace/readback update. New entries require existing F1d receipt/fresh context, same-day/nonrollback/validity/disk/worker/literalFalse kill guards through acknowledgement; pending/partial/uncertain state preserved/refused, no refund/reset/release/job. **1,114 locked tests/no skips**,166 focused/typecheck/dependencies, scoped independent PASS; parent nine-child/two-SIGKILL proof in handoffs. Not real pricing/billing/auth/global admission/production budgets, all live action flags false and no CLI/env/runtime activation. Existing upstream modules/schema/runtime unchanged, unrelated config/HANDOFF excluded. Formal acceptance and real auto-generation/day-budget/kill-switch/shadow/calibration/adoption gates below remain open.

- [x] **F1d offline synthetic proposal-selection/idempotent reservation software (`td-6a3d0d`, `3b3fca9`, verified 2026-11-10).**
  Disjoint private namespace/ledgerUUID/path/schema-owned SQLite store, current top-five/source/proposal checks for new inserts and stable topic-attempt keys. Exact canonical replay original/historical/readonly before rerank; changed payload or same-topic alternate attempts conflict permanently per store. Full bounded receipt/history reconstruction, explicit transactions/DELETE/EXTRA and no reset/release/adoption. **1,084 locked tests/no skips**,136 focused cases/typecheck/dependencies, independent initial/re-review PASS; parent late-close deadline regression fixed and24-child/two-SIGKILL/source-bound proof in handoffs. No global uniqueness/authentication/current eligibility/job/callback/daycap/budget/generation/publish authorization; all actions false, unchanged ledger/scorer/shadow/runtime. Unrelated config/HANDOFF hunk excluded. Formal acceptance and real authorized selection/job admission/limits/shadow/calibration/live qualification gates below remain open.

- [x] **F1c offline synthetic shadow-mode evaluation software (`td-8a885d`, `eb41b62`, verified 2026-11-09).**
  Pure current-ranked-slate/result/proposal/source/protocol binding, required UTC cutoffs/half-open window and <=5 unique synthetic accept/reject/abstain intentions. Deterministic counts/exact fractions distinguish abstentions/unreviewed/unknown denominators; duplicate/conflicting/stale/out-of-window/tampered packets refuse, whole-packet replay/permutation idempotent without persistence. **1,051 locked tests/no skips**,103 focused cases/typecheck/dependencies; independent scoped review PASS, ten audited CLI/source-bound cases in handoffs. Not historical knowledge, authenticated decisions, accuracy/corpus recall/cost or real14-day qualification; no thresholds/selection/generation/publish authority, all live flags false. Ledger/scorer/runtime unchanged, unrelated config/HANDOFF hunk excluded. Formal acceptance and actual operator/cost/transmission/selection/shadow/calibration/threshold/budget/live gates below remain open.

- [x] **F1b offline versioned coverage scoring/explained proposal software (`td-7a4405`, `2bddf3b`, verified 2026-11-09).**
  Explicit-as-of read-only integrity-checked synthetic snapshot; frozen0–30 coverage rubric, stable top-five topic-ID ties, fixed explanations/unknowns/hashes without quantity/mirror/authority-preference bonuses. SQL-first4096-record/8-MiB budgets, raw-batch/derived-row reconstruction and logical history/source/rubric/as-of binding; no DB/history/report mutation. **1,023 locked tests/no skips**,75 focused cases/typecheck/dependencies; scoped independent review PASS (README note fixed). Parent actual held-lock refusal and seven audited CLI calls verify determinism/reversed-store order/replay/future metadata/byte preservation, proof in handoffs. Not truth/freshness/rights/pillars/independence/editorial calibration or production thresholds; autoeligibility not_evaluated/all live flags false. No collection/operator selection/generation/publish integration; formal acceptance and real scoring/calibration/live/shadow-mode gates below remain open, unrelated config/HANDOFF hunk excluded.

- [x] **F1a offline URL normalization/dedup and transactional topic-ledger software (`td-1c1685`, `7d569cb`, verified 2026-11-09).**
  Stdlib local-file synthetic fixtures only, conservative URL identity/immutable declared topics and owner/time observations, exact raw-byte read-only replay/whole-batch conflict rollback in private exclusive schema-owned SQLite. Explicit transactions/FKs/DELETE/EXTRA, bounds and strict foreign-file/schema/journal refusal without repair. **994 locked tests/no skips**,35 ledger+11 release cases/typecheck/dependencies; parent rollback-close regression fixed and independently re-reviewed PASS after initial scoped PASS. Source-bound19-child/two-SIGKILL plus five audited CLI call evidence in handoffs; not power-loss/live acquisition/authority qualification. No collection/scoring/reservation/generation/job/delivery/review/runtime/approval changes, all live flags false; unrelated config/HANDOFF hunk excluded. Formal acceptance and full live scout/watchlist/pillars/budgets/shadow-mode gates below remain open.

- [ ] Confirm topic pillars and curated watchlist. Start with official vendor/project RSS/releases, GitHub API and HN; use existing Tavily for enrichment. Keep advisories manual-only; defer arXiv, YouTube competition queries and Trends until needed.
- [ ] Normalize URLs, cluster topic/entity/version, track source owners, freshness, request budgets/rate limits and channel history. Star velocity needs stored observations; current star counts alone are not velocity. HN attention is not T1 corroboration.
- [ ] Use deterministic scoring first with a versioned rubric and explanations; SQLite is sufficient for the small transactional topic ledger. Do not install a vector database for initial niche matching.
- [ ] Deliver top-five proposals with evidence and predicted auto-selection. Authorized selection calls `/generate` with the same rich brief/seed sources and a stable topic-attempt idempotency key.
- [ ] Operate digest-only for 14 days; compare proposed picks with operator decisions, duplicates and actual costs before changing thresholds.
- [ ] Enable auto-generation only by explicit operator opt-in: score ≥75, niche fit ≥0.70, ≥2 independent authoritative owners, hard safety gates, a transactional ≤1/day limit, daily budget, available disk/worker capacity and kill switch. Single-owner announcements remain valid manual suggestions, not silently weakened auto-gates.
- [ ] All generated outputs still stop at private review. No scout path can approve or publish its own video.

**Verify:** replayed schedules/collector partial failures/operator double-clicks do not duplicate jobs; budget/day-boundary tests are deterministic; excluded topics never auto-start; shadow-mode evidence supports threshold selection.

### G1 — Optional, measured follow-ups

- [ ] Benchmark PNG vs JPEG 92 and concurrency 2 vs 3 on frozen text/diagram fixtures; record wall time, peak RSS, text artifacts and n8n latency before changing production settings.
- [ ] Profile slow frames and simplify static effects; trial bundle caching keyed by source/lockfile/browser hashes without capturing stale per-job public assets.
- [ ] Combine compatible export/mix/metadata passes only after proving source, faststart, loudness and quality parity; two-pass loudness analysis may still require a separate analysis pass.
- [ ] Add Shiki precomputed tokens and diff/line focus, then maintained deterministic terminal recordings. Never execute arbitrary generated commands; sandbox approved commands without host secrets, network or Docker/Podman socket access.
- [ ] Trial ELK with measured labels and collision checks; preserve node identity for progressive reveal.
- [ ] Add channel analytics only with appropriate grants and minimum sample size; do not tune scout weights from a handful of low-view videos.

Revisit PostgreSQL/multiple workers at a second render host or >1 active render worker; object storage at cross-host asset sharing/archival need; queue mode at actual n8n traffic pressure; Temporal/tracing only for demonstrated distributed-workflow problems.

## 5. Target structure and artifact contract

```text
video-factory/
  app/video_factory/
    server.py                 # HTTP/worker assembly; existing pipeline shrinks incrementally
    schemas.py
    artifacts.py              # version/hash/atomic I/O; explicit writer/lock ownership
    providers/{tts,llm}.py
    stages/{research,critic,beats,timeline,qc}.py
  remotion/                   # one package.json + lockfile + canonical src
    src/compositions/{AgentSkillsVideo,ThumbnailStill}.tsx
    src/scenes/               # EvidenceShot, CodeTerminal, Diagram, QuoteCard, KineticStat
    src/components/           # CameraFrame, optional KineticCaptions
    src/theme/tokens.ts
  capture/                    # separate image, bounded egress, no secrets
  build/                      # image recipe/locked Python dependencies, not mirrored app source
scripts/
  youtube-upload              # compatible host CLI; delivery logic extracted only once
  video_factory_delivery.py   # proposed stdlib host delivery module; no factory SDK dependency
  n8n_bridge.py
  videojob.py
tests/
  fixtures/                   # small source/media/timing/capture inputs, no paid dependency
```

Artifact dependencies are a graph, not just an ordered list:

```text
brief → source documents/research → blueprint → final script
research + final claim selection → evidence
final script → raw speech/alignment → processed audio/alignment
final script + evidence → beats
processed speech/alignment + beats → timeline
timeline + scene/assets/theme hashes → props/render → final mix/master
script/research + timeline + final master → quality + SEO + thumbnail/SRT
QC-approved master + attachments → private delivery → human review decision
```

Every new artifact records `schema_version`, input/content hashes, creation time and producer version. Use relative artifact paths and explicit section/claim/word IDs. Preserve high-resolution audio timing as well as frame timing; validation rejects negative/non-monotonic/out-of-range intervals and dangling references. Hash relevant configuration/prompts/models/glossary/assets as stage inputs. Credentials and resumable URLs are never part of public artifact payloads.

`request.json` remains a compatibility input during migration; introduce `brief.json` only with a defined conversion, not two competing mutable requests. `quality.json` contains machine evidence and the remaining human checks. Delivery readiness and render completion are separate states: a completed render may still fail QC or await attachments/review. `delivery.json` retains its existing nested provider structure and adds revision-specific state; publish approval is bound to the exact uploaded revision.

## 6. Verification and rollout policy

For every implementation package:

1. Add a focused regression test for the new behavior; preserve existing tests unless replacing an explicitly retired contract.
2. Run targeted tests, then `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover tests`; run Remotion typecheck for TypeScript changes and memory validation for memory updates.
3. Use real short audio/video fixtures for duration, full decode, SRT and mix checks. Add a real FastAPI integration seam so dependency stubs do not hide request validation/auth/idempotency bugs.
4. Keep provider/live-upload tests opt-in with bounded cost and explicit consent. Fixture success is not evidence of live credentials or provider quality.
5. Stage a release without restarting production; enter drain, verify no active/queued work is lost, snapshot the existing unit/helpers/workflow configuration and preserve credential references.
6. Operator runs privileged deployment after approval. Verify image/source manifest, service health/auth, short offline render and relevant workflow behavior; rollback the complete compatible release on failure.
7. Only then run an approved production-sized reference job/private upload. Do not publish, activate schedules, enable a destructive prune timer, expose public ingress, or upgrade live n8n without the corresponding operator gate.

Keep `CLAUDE.md`, README, PROJECT_MEMORY and rolling handoffs accurate as each change actually lands. In particular, fix the bridge description to `ThreadingHTTPServer`, and retire obsolete model/privacy/render statements without rewriting unrelated historical entries. Do not record proposed choices as deployed facts.

## 7. Review coverage / backlog map

| Review items | Work packages |
|---|---|
| F1 | C2; B2 for runtime/provider dependencies |
| F2, P2 | A2 → C3; optional burned captions in D1 |
| F3 | C1; D2 for visual evidence |
| F4 | A3, A4 |
| F5 | C3; A5 retention/requeue coordination |
| F6 | A5 |
| F7 | B1, B2 |
| P1, P3, P4, P5, P8 | D1, D2 |
| P6 / F8, P9 / F9 | D1 diagram honesty now; G1 advanced scenes/layout |
| P7 / F10 | C2 pronunciation mapping; D3 mix |
| P10 | D3; E1 enforcement |
| P11, O11 | E1 |
| O1, O4 | A1; G1 format benchmark |
| O2, O3, O5 | G1 (measure before optimizing) |
| O6, O7, O8 | C1; C3 duration validation |
| O9, O12 | E1 |
| O10, O15 | A5 |
| O13 | A0 and package-level tests throughout |
| O14 | C3 |
| O16 | A/B rollout documentation; ongoing memory updates |
| Review §7 publish loop | A1/A4 → E1 |
| Review §8 restructuring | B1/B2 and artifact contracts |
| Review §9 scout | F1; G1 analytics later |

## 8. Operator decisions and approval checkpoints

Recommended defaults, **not yet confirmed**:

1. Private-only generation upload; publish remains a separate human action.
2. ElevenLabs-first evaluation using approved sample spend; choose a monthly/per-video budget and approved primary/fallback voice before C2 production rollout.
3. Pillars: Kubernetes/cloud-native, SRE/observability, DevOps automation, AI infrastructure/agents, Linux troubleshooting. Confirm/refine before house-style finalization and scout scoring.
4. Clean uploaded SRT first; optional burned captions later.
5. Telegram outbound digest + Studio/manual publishing first. Confirm bot/chat ownership and whether a protected review page, polling receiver or public webhook is wanted later.
6. Confirm retention window and protected reference/pending-review jobs before A5 execution/timer enablement. Recommended starting policy: 14 days for unpinned terminal intermediates, retain pending-review masters until an explicit decision/expiry policy exists.

**Recommended first implementation batch:** A0 + A1 + A2, followed immediately by A3–A5. Start provider evaluation early after budget approval. Review each batch before deployment; do not interpret approval of the roadmap as blanket authorization for paid APIs, deletion, public ingress or publishing.

## 9. Planning verification and sources

This session inspected the review, repository guidance, server/composition timing, host helpers, retention units, deploy script, workflow tests and prior plan. It did not perform a new live service/storage audit, paid provider call, container build, render, upload, publish test or deletion.

Fresh checks on the unchanged application baseline:

- Python regression suite: **257 passed**.
- Remotion `npm run typecheck`: **passed**.
- Memory validator and tracked diff whitespace check: **passed** after saving the plan/handoff updates.
- Plan coverage check: **passed** for all 34 primary review IDs (F1–F7, P1–P11, O1–O16); relative review link resolves.

Documentation consulted on 2026-11-04 (recheck at implementation/provider selection):

- [OpenAI deprecations](https://developers.openai.com/api/docs/deprecations) — confirmed Speech and GPT-4 snapshot deadlines; Context7 also confirms the non-drop-in Realtime migration.
- [YouTube chapters](https://support.google.com/youtube/answer/9884579?hl=en) — first 00:00, at least three, minimum ten seconds.
- [YouTube insert](https://developers.google.com/youtube/v3/docs/videos/insert), [video status](https://developers.google.com/youtube/v3/docs/videos), [update](https://developers.google.com/youtube/v3/docs/videos/update), [captions insert](https://developers.google.com/youtube/v3/docs/captions/insert) — explicit privacy/disclosure, grants, schedule restrictions, update preservation.
- [YouTube resumable protocol](https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol) — probe/resume/recover final responses; session expiry needs deliberate handling.
- [ElevenLabs timestamp endpoint](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps) — character alignment and normalized alignment are separate arrays measured in seconds.
- [Remotion performance](https://www.remotion.dev/docs/performance), [quality](https://www.remotion.dev/docs/quality) — scale and JPEG/PNG tradeoffs; output must be measured on the pinned runtime.
- [Playwright Python page API](https://playwright.dev/python/docs/api/class-page) — discouraged networkidle dependence and bounded explicit readiness.
- [n8n Wait](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.wait/), [Telegram message operations](https://docs.n8n.io/integrations/builtin/app-nodes/n8n-nodes-base.telegram/message-operations/) — per-execution resume URLs and public HTTPS callback prerequisites. Current docs may describe features newer than installed n8n 2.11.2; compatibility must be checked.

**Tools/Skills Used:** read, grep, glob, shell (git/td/tests), Context7, webfetch, patch; disclosing-tool-and-skill-use, karpathy-guidelines. No delegated agents or live mutations.
