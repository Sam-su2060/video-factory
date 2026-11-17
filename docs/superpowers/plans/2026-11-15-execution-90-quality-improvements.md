# Execution 90 — Video Review and Quality Implementation Plan

Date: 2026-11-15; updated 2026-11-16 with the production-guide/safety-review assessment and implementation authorization. Status: evidence review complete; staged implementation authorized.

## Scope and authorization

- User requested review of completed n8n execution `90` and an implementation list incorporating the video-tools report recommendations.
- User explicitly authorized read-only sudo inspection of execution/job evidence and private review copies under `/tmp/opencode`. No original artifacts, services, workflow settings, providers, or package installations were changed.
- **2026-11-16 authorization:** user explicitly selected the full roadmap and approved reviewed/pinned dependency and model/browser downloads in project/candidate environments, isolated candidate builds/tests, and automatic local commits for each verified roadmap checkpoint, including this plan. Check disk capacity before downloads/builds. Preserve unrelated changes and use explicit staging plus diff/secret checks for every commit.
- **Excluded approvals:** host-wide installs, pushes, production deployment/service or workflow activation, paid API calls, uploads/publication and artifact deletion. Ask separately before these actions. Existing diagnostic/upload security gates remain intact; this authorization does not certify models, media, rights or production readiness.
- Main workflow: `4c6f5e9c-9a88-4694-8ba8-fe6d0b00bc1b`; verified job: `job_2f52f5c1`.

## 1. Verified execution and output

| Measure | Result |
| --- | --- |
| n8n execution | `90`, manual, `success`, finished; job request/status both contain `n8n_execution_id: "90"` |
| Backend start/completion | 2026-11-15 22:21:33 to 22:47:49 UTC |
| Backend elapsed | 1,576.52 seconds (26m 16.5s) |
| n8n final recorded interval | 22:48:35.222–22:48:35.662 UTC; this resumed/final execution interval is not end-to-end render duration |
| Requested duration | 360 seconds / 6 minutes, full-quality, music off |
| Encoded video duration | 318.033 seconds, 9,541 frames at 30 fps; 41.97 seconds / 11.66% below requested target |
| Encoded container duration | 318.059 seconds, including AAC audio tail |
| Format | H.264, 2560×1440; AAC stereo, 48 kHz |
| Primary output | 90,852,447 bytes; SHA256 `962feef2714d9f8580db3ca4b9b4f6725d7723065cadff7fba655d584473adba` |
| YouTube derivative | 314,648,839 bytes (recorded artifact size; approximately 3.46× primary output) |
| Main time consumers | Render 1,215.91s (20m 16s); enhance 237.13s (3m 57s); audio generation 55.78s |
| Technical media checks | Job media verification passed; independent full audio/video decode of the private primary-output copy passed |
| Audio measurement | Independent host measurement matched stored measurements: −16.81 LUFS, −3.74 dBTP, LRA 3.90 LU |
| Upload state | Blocked: `qualification_not_approved`; successful rendering is not upload qualification |

The earlier running-process inspection identified PNG frames, scale 4/3, concurrency 3, and software graphics (`swiftshader`) on a four-CPU host. This is evidence for a substantial render workload, not proof that increasing concurrency or adding GPU/3D packages will improve performance.

### Evidence and review limits

- Private review directory: `/tmp/opencode/execution90-review-78cCnh` (temporary, not committed). `review-summary.json` records measurements and limitations; `review-samples.json` and `detail-samples.json` index the images.
- Inspected 22 extracted frames: intro, every section midpoint, outro, and three temporal samples each of diagram/code/terminal scenes. Contact sheets: `sheet-001.png`, `sheet-002.png`, `sheet-003.png`, `detail-sheet.png`.
- Copied video hash matches the stored mix and visual-QC bindings; copied timeline/props hashes match the visual-QC bindings.
- Independent full decode and loudness measurement were performed on the primary MP4. The YouTube derivative's loudness result is recorded job evidence, not a fresh independent measurement of that derivative.
- No continuous audiovisual playback, perceptual listening, independent speech transcription, calibrated OCR, or exhaustive all-frame visual review was performed. Speech naturalness, pronunciation, subtle temporal artifacts, and complete factual accuracy remain unqualified.

## 2. Findings from this video

### F1 — Broken visual diagnostic extraction (confirmed, high priority)

`quality.json` planned 200 samples and passed input/frame-timing checks, but `phone_frame_extraction` failed with `ffmpeg_failed`. No contact-sheet artifacts were retained. OCR was **not run because `local_ocr_disabled`**, not because the earlier job's mix-binding issue was observed here.

Repeating the same planned 200-frame extraction against the private copy with host FFmpeg succeeded in 13.27 seconds (200 PNGs, 32,085,229 bytes). This narrows investigation to the deployed command/runtime conditions but **does not establish the original root cause**. Do not label it a timeout, missing codec, thread failure, or corrupt video without reproducing and retaining bounded diagnostic evidence.

### F2 — Final mix below policy (confirmed)

Both stored variant measurements and the independent primary-output measurement show **−16.81 LUFS**, outside the project's **−15 to −13 LUFS** interval. True peak **−3.74 dBTP** passes its ≤−1 dBTP limit. Fix final encoded-programme normalization and remeasure; do not infer speech fidelity or listener approval from loudness.

### F3 — Weak evidence and undisclosed illustrative technical content (confirmed artifacts; editorial assessment)

- Five research sources, but zero accepted catalog claims and zero claim references; research remains unverified. All 11 sections have `content_kind: "unknown"`.
- Four banned-prose checks fail; five numeric-membership checks fail. These are **five check failures, not five independently proven factual errors**: code/config values recur across script/composition, and SEO retains a `4–8 minutes` phrase.
- Around 02:00 the Terraform example contains a placeholder-like AMI; around 03:07 the configuration has an example-domain deployment webhook; around 04:03 the terminal displays generic `monitoring-tool` and `dashboard` commands under a `KUBECTL` heading without identifying their tool or illustrative status.
- The opening narration discusses broad adoption rather than a specific production failure or concrete promise. Later sections repeat high-level benefits without walking through the shown code or showing observed command output.
- Semantic review is `not_run`. This job does **not** demonstrate the earlier `113 > 96` semantic-budget exception; retain that as a separate known regression case.

### F4 — Visuals are consistent but repetitive and weakly explanatory (sampled review)

- Five of 11 sections use the same three-card concept layout, with large surrounding empty areas. The 00:17, 03:34, 04:31, and 04:59 samples illustrate the repeated treatment.
- At about 01:16 and 02:41, diagrams use small node/edge text and a zigzag path across the board. The concern is reading effort and weak emphasis, not a proven incorrect edge direction.
- At 01:04/01:16/01:28, the diagram retains the same full graph rather than showing node-specific explanation. Whole-panel camera motion is not the same as semantic node/edge animation.
- At 02:00/02:12/02:24, source-line windows and highlights change correctly; the narrower late window is explicitly labeled, **not accidental source truncation**. However, the panel height/position changes noticeably as fewer lines remain, and subdued code colors plus small helper text make phone viewing harder.
- At 03:51/04:03/04:15, terminal focus changes but the display contains commands rather than a demonstrated command/result sequence.
- No narration captions appear in the inspected frames. SRT/JSON artifacts exist, but their timing is `estimated`; the OpenAI MP3 adapter reports timing capability `none`.

### F5 — Delivery, duration, and observability gaps (confirmed)

- `thumbnail_path` is null: this run did not produce a thumbnail.
- Duration is 11.66% below target. The target is not currently an exact-duration guarantee; decide a tolerance and calibrate narration rather than padding 42 seconds of silence.
- Estimated cost remains `unknown`.
- The 20-minute render plus four-minute enhancement stage deserves profiling on representative scenes. The larger derivative is a reason to inspect export settings and visual benefit, **not proof of wasted bitrate or a quality regression**.
- Host probing did not report explicit color-space/range/transfer/primaries fields for the primary output. Check intentional conversion/tagging during export qualification; absence alone does not prove visibly incorrect color.

## 3. Implementation priorities

The implementation checklist below is proposed work. Preserve execution 90 as evidence; do not overwrite its artifacts or relabel its QC as passing.

### Phase A — Correctness and useful diagnostics (before adding packages)

- [ ] **A0. Verify and remediate decoder security before expanding ingestion.** *(2026-11-17 partial checkpoint `2c516d9`: added read-only FFmpeg release floor check [`video-factory/build/check-ffmpeg-security.py`](video-factory/build/check-ffmpeg-security.py) + [`tests/test_ffmpeg_security_check.py`](tests/test_ffmpeg_security_check.py); audited host `8.0.1` < `8.0.3`, pinned image `5.1.9-0+deb12u1` < `5.1.10`, and Remotion bundled `n7.1` `--disable-decoders` / `unknown`; patched candidate package/image rebuild remains gated until image build approval.)* The November 16 upstream check confirms CVE-2026-8461, a MagicYUV decoder issue. Execution 90's tool record reports `5.1.9-0+deb12u1`; Debian currently lists source package `7:5.1.9-0+deb12u1` as vulnerable and references a fix in the upstream 5.1.10 branch. Verify the exact deployed package/build and patch provenance, then qualify a patched immutable candidate rather than assuming a fresh build of the current Bookworm recipe receives a fix. Audit host, image, Remotion-bundled and any future PyAV decoder separately. This is not proof of compromise or the cause of this H.264 job's QC failure. Do not enable untrusted-media ingestion pending package/security review. Package/build changes and deployment require approval, focused decode/extraction/mix regression tests and rollback evidence.
- [x] **A1. Reproduce and fix deployed frame extraction.** Scope: `video-factory/app/video_factory/stages/qc.py`, relevant render/runtime integration, `tests/test_visual_diagnostics.py`. Capture bounded, redacted command/exit/tool/runtime evidence for the failure; reproduce in a separately approved isolated candidate using the same media and 200-sample plan. Fix only the demonstrated cause, keeping storage/time/sample limits. Acceptance: all 200 planned samples produced or omissions explicitly reported; PNGs and paginated sheets fully decoded, indexed, and bound to current media/timeline/props. Host-only success is insufficient. Add the exact failing case as a regression. *(Verified in isolated pinned image `sha256:981bc8b...` on private `job_2f52f5c1` copy; production deployment remains separately gated.)*
- [x] **A2. Ground the script and make examples honest.** Scope: `video-factory/app/video_factory/server.py`, `claims.py`, `stages/research.py`, `stages/critic.py`, `stages/beats.py`. Require explicit content classification, preserve verified claim links, and distinguish real runnable examples from disclosed illustrations. Replace unsupported generic commands with reviewed tool-specific examples or clearly labeled non-executable pseudocode; never run generated shell commands on the host. Make the story follow one concrete production problem, implementation, failure, and remedy instead of eleven broad benefit summaries. Acceptance: every substantive factual section has appropriate evidence or an explicit unresolved state; illustrative material has visible/spoken disclosure; source code stays literal; no unsupported tools presented as observed demonstrations. *(Verified `e5f67b9`: `final-text-v3`, literal payload checks, disclosed example enforcement, placeholder command/prose/SEO duration linting, Evidence-First/Cold-Open prompts, and bounded zero-budget prose cleanup.)*
  - Add regressions for execution 90's AMI/config/version and generic-command cases, prose-lint failures, and stale SEO duration phrase. Numeric tokens in code must be interpreted in context without blanket exemptions or quietly waiving failures.
  - Preserve existing diagnostic-render behavior unless a separately reviewed product decision adds a stricter publish-candidate mode. Do not silently turn all upload-off previews into blocked jobs because the claim catalog is empty.
- [x] **A3. Qualify a compliant final audio mix.** Scope: `stages/normalize.py`, `stages/mix.py`, `server.py`, `tests/test_final_mix_normalization.py`, `tests/test_mix_diagnostics.py`. First produce a separate offline normalization candidate, preserving the original; measure the final encoded candidate independently. Acceptance: every intended deliverable is −14 ±1 LUFS and ≤−1 dBTP, decodes fully, preserves copied video packets/timestamps and required metadata, and passes human listening. Runtime adoption follows approval; passing meters does not grant upload rights or prove narration accuracy. *(Verified offline multi-deliverable normalization & metadata/faststart/packet qualification in `cd0b54c`, preserving originals; runtime `server.py` adoption & human listening remain separately gated.)*
- [x] **A4. Repair earlier smoke regressions separately.** Scope: `stages/semantic.py`, `stages/ocr.py`, related tests. Preserve the earlier 113-surface packet and mix-augmented quality report as regression cases. Design bounded semantic coverage without dropping surfaces, accepting partial verdicts, or silently expanding paid-call budgets; any batching requires explicit call/cost limits and source/cache-binding review. Validate only explicitly allowed current OCR binding additions, not arbitrary keys. Execution 90's disabled semantic/OCR stages are not evidence these paths now work. *(Verified `149f6bf` for OCR mix-binding/bounded JSON + `f2c475e` for bounded multi-batch semantic coverage `MAX_BATCHES=4` covering >=113 surfaces without partial verdicts.)*
- [x] **A5. Make preview success understandable.** Scope: `scripts/n8n_bridge.py`, the run-and-preview template, existing preview tests. Keep `completed` distinct from diagnostic failure and upload eligibility; expose only allowlisted stage/elapsed/progress/error enums. Preserve 90-second polling, disabled generation/upload POST retries, auth, and sanitized summaries. Acceptance: execution 90-like success clearly indicates available video, failed diagnostics, absent thumbnail, and blocked upload without disclosing private data. If frame progress is added, verify it represents real completed work, not elapsed-time estimates. *(Verified `6803a37`: fixed diagnostic enums `PREVIEW_DIAGNOSTIC_STATUSES`, explicit diagnostic statuses + `thumbnail_status` in bridge summary & n8n workflow.)*

### Phase B — Improve the actual on-screen explanation

- [x] **B1. Fix diagram selection and readable layout before adding ELK.** Scope: `video-factory/remotion/src/compositions/AgentSkillsVideo.tsx`, `src/visualBeats.ts`, `stages/beats.py`, `scripts/drawio_diagram.py`. Execution 90 supplies `diagram_asset_path` for both diagrams. The current asset branch selects `DrawioDiagramPanel` without the native `beat` prop; native reveal behavior therefore does not reach these asset diagrams. Choose explicitly between a static reference asset and an animated native graph; do not merely improve an unused rendering path. Acceptance: narration-appropriate nodes/edges change emphasis across beats while graph identity/coordinates remain stable; rendered labels meet phone-readable design floors; no confusing overlap, clipped labels, or invented edges. *(Verified in `dce8610`: `diagram_mode: "animated_graph" | "static_asset"` explicit routing, `computeLayeredSlots`, directional ports/pills, and `AgentSkillsVideo.tsx` animated reveal priority over static assets.)*
- [x] **B2. Stabilize code panels and improve shot planning with existing tools.** Scope: `AgentSkillsVideo.tsx`, `src/visualBeats.ts`, `src/theme/tokens.ts`, `stages/beats.py`, script/storyboard generation. Reserve a stable code viewport while changing source windows; strengthen code contrast; avoid ending on mostly braces or boilerplate when narration discusses a different concept. Vary meaningful scene layouts rather than changing decorative backgrounds. Prefer a concrete cold open, code-to-result comparison, failure/recovery sequence, and focused conclusion. Use already-installed transitions only where they preserve authoritative frame/audio timing. *(Verified across `ec38f4f` continuous beat camera scaling & `prevMotion` continuity and `dce8610` fixed `minHeight: 590` / `376` code viewport, brighter palette, EOF `lineWindow` backfill, `_is_substantive_code_line`, alternating `ConceptPanel` multi-layouts, and `SHOT STRUCTURE` prompt guidance.)*
  - Proposed review criteria: no three consecutive near-identical card treatments; a reviewer can explain what each focal change teaches; essential labels remain readable at 640×360. These are editorial criteria, not a mandate for random motion or an automatic readability certificate.
- [x] **B2a. Reusable 2D/2.5D motion scenes and bounded 3D pilot.** User explicitly requested selected motion/3D segments rather than rejecting them categorically. Add reviewed, frame-driven request-flow, worker-scaling and failure/recovery templates, with optional layered perspective and readable native labels. Normal jobs select validated templates/parameters, never generate/execute arbitrary TSX or shell commands. Add a short `@remotion/three`/R3F/Three.js architecture-reveal pilot with version-compatible reviewed pins and a 2D fallback; keep native 3D opt-in until measured candidate validation succeeds. Scene topology and quantities must come from supported inputs or an explicitly disclosed illustrative scenario. Acceptance: source-data preservation, no independent clock/randomness/network assets, timeline/audio parity, deterministic repeated-frame tests, phone-size review, and measured 20–30-second isolated comparison render recording wall time/memory. Do not introduce unvalidated 3D defaults or repurpose the Motion web library as the video timeline. *(Verified across `808f5cf`, `e65083d`, and `e43ddeb`: added `MotionArchitectureScene.tsx` with `motion-request-flow`, `motion-worker-scale`, `motion-failure-recovery`, plus bounded opt-in default-false `ThreeArchitecturePilot.tsx` using `@remotion/three@4.0.424` / `@react-three/fiber@9.1.2` / `three@0.175.0`, `--gl swangle` opt-in selection + `detectBrowserWebGL` / `ThreeErrorBoundary` automatic 2D fallback, SSR repeatability checks, and Chromium `still_520`/`still_660`/`fallback2d_660` + 90-frame H.264 excerpt checks in `76.3s` total / `69.4s` media. Full 20–30s candidate-image comparison render awaits candidate image rebuild approval.)*
- [x] **B3. Integrate real Shiki as a pre-render stage.** Proposed new work: Node preprocessing helper and validated token reader, wired into canonical server props and `AgentSkillsVideo.tsx`; reviewed dependency pins in `video-factory/remotion/package.json`/lockfile and candidate image. Include **HCL/Terraform**, YAML, shell, and the project's approved languages—this job's Terraform sample is not covered merely by a generic Python/TypeScript demo. Generate tokens once, preserve source text/blank lines/indentation exactly, allowlist styles, render escaped text, and retain bounded plain-text fallback. Acceptance: actual Shiki engine integration tests, exact text reconstruction, visible language-aware highlighting, no network/highlighter execution per video frame, and successful pinned-image rendering. Existing G1e fixture results are not engine qualification; keep them historical. *(Verified across `808f5cf` and `1f7bcae`: pinned `shiki@3.23.0` offline highlighter `precompute-shiki-tokens.mjs`, `precompute.py`, `codeTokens.ts`, `HCL`/YAML/Bash/Python/TS/JSON/SQL/TOML/Dockerfile/Go/Rust grammars, escaped React `<span>` rendering, and Chromium `still_150.png` confirmation; candidate image `npm ci` rebuild remains gated.)*
- [x] **B4. Integrate real ELK.js into the selected animated diagram path.** Proposed new work: offline layout helper and validated layout reader, wired into the path chosen in B1. Review license and pin the engine; measure node/edge labels, persist coordinates/routes, validate diagram identity and bounds, and refuse over-dense layouts rather than shrinking type. Acceptance: real engine tests on the two reviewed graphs plus branch/fan-in/cycle cases, zero collisions under defined checks, invariant node coordinates/routes across reveals, and human phone review. Existing G1f schema-compatible Python fixtures do not test ELK itself. *(Verified across `808f5cf`, `fa6e3ca`, and `e43ddeb`: pinned `elkjs@0.12.1`, offline `precompute-elk-layout.mjs`, `elkLayout.ts`, `precompute.py`, over-dense & collision refusal, invariant reveal coordinates, and Chromium `still_320.png` confirmation; candidate image `npm ci` rebuild remains gated.)*
- [ ] **B5. Replace pseudo-terminal displays with approved demonstrations where useful.** Reuse G1e sandbox/recording contracts before selecting another terminal package. Capture only reviewed fixture commands with bounded output, sanitized environment, no production credentials/network/socket mounts, and truthful fixture disclosure. Acceptance: exact repeatable command/output, no generated-command execution path, timestamps mapped to explanatory beats, and readable output instead of decoration.

### Phase C — Optional captions, pacing, and efficient delivery

- [ ] **C1. Pilot captions without overstating timing.** Start with readable phrase captions using existing SRT/timeline data; retain the `estimated` designation. Consider `@remotion/captions@4.0.424` as a utility, not a timing engine. Compare pinned **faster-whisper CPU/int8** against whisper.cpp on the same technical narration before choosing one engine; neither is installed/qualified here. ASR is not forced alignment, and whisper.cpp explicitly labels word-level timestamps experimental. Preserve the known script and pronunciation/display mapping; compare timing against actual processed audio, not pre-trim audio. Acceptance: manually annotated technical-term samples meet agreed text/timing thresholds, uncertainty falls back to phrase captions, no unsupported claim of speech-fidelity certification. Model downloads/install and runtime adoption require approval. See E2 for offline-worker and resource controls.
- [ ] **C2. Calibrate duration and report cost.** Scope: narration budgeting/refitting, timeline generation, telemetry/pricing and input UI. Make requested versus measured duration visible; approve a duration tolerance before changing fitting behavior (candidate target: ±5%, not an existing guarantee). Use content revision and voice-specific pacing, not long silent padding or word chopping. Configure reviewed pricing/cost ceilings; distinguish estimates from actual billed costs. Acceptance: a representative fixed-voice corpus meets the chosen tolerance and reports measured duration plus bounded cost/unknown states.
- [ ] **C3. Profile before changing render/export defaults.** Reuse G1 benchmark/caching/export tooling with representative full-episode scenes. Investigate the 1,215.91s render, 237.13s enhancement, larger derivative, and absent probe color fields separately. Compare PNG/JPEG, approved concurrency, bundle reuse, and combined export only against the same content/quality baseline; require complete decode, color/metadata verification, speech/video timing parity, phone text review, peak memory/disk and wall-time measurements. No promised speedup from six-second fixtures; no default change until an approved candidate wins under agreed criteria.
- [ ] **C4. Produce a thumbnail and later purpose-built alternate layouts.** Reuse the existing attachment/`ThumbnailStill` path rather than adding a thumbnail service. Acceptance: a current hash-bound readable thumbnail with honest text. Optional 9:16/square layouts must reflow code/graphs/captions rather than center-crop the 16:9 master; budget their additional rendering/review cost. Live attachment delivery remains a separate gate.

### Phase D — Independent upload qualification (not required for diagnostic previews)

- [ ] Qualify actual semantic, speech, audio, media, rights/disclosure, OCR and human-review evidence; keep `QUALIFIED_PROFILES` empty until independently reviewed qualification supports registration.
- [ ] After preview-quality fixes, separately approve candidate-image OCR/English installation and calibrate it with complete declared sample coverage. OCR confidence alone cannot establish readability.
- [ ] Reauthorize YouTube OAuth and complete real authenticated-review/Telegram wiring if those delivery features are required. Run only an explicitly approved disposable **private** upload after QC passes; scheduling/publication remains separate.

### Tool decisions

| Tool/report idea | Decision |
| --- | --- |
| FFmpeg + Remotion | Keep; repair/extend the existing integration rather than adding a parallel toolchain |
| Shiki / ELK.js | Recommended implementation pilots B3/B4 from the prior project-specific evaluation; not tools explicitly listed in the attached report |
| Official Remotion skills | Optional reviewed/pinned development guidance; not a runtime visual improvement or security guarantee; current examples must match the pinned Remotion version |
| Playwright demo capture | Strong new fit, isolated pilot E1; capture controlled real UI states, not the production admin portal |
| faster-whisper / whisper.cpp + captions | Compare one-at-a-time in C1/E2; choose by measured accuracy/resources, not library name or upstream speed claims |
| Three.js / R3F / `@remotion/three` | Approved bounded B2a pilot for selected scenes; production adoption remains opt-in and requires headless performance/quality qualification |
| Blender / Resolve Studio | Defer; not justified for this headless technical-explainer pipeline without an actual 3D/manual-finishing requirement |
| Motion / Motion AI Kit | Not needed for MP4 generation; reconsider only for a custom interactive review UI |
| Additional FFmpeg MCP wrapper | No demonstrated need; duplicates existing helpers and adds execution surface |
| Cloud Montage / VideoDB / Runway | No current justification; reject confidential/regulated media by default, with any exception requiring explicit organizational/vendor/data approval |

### Phase E — Additions from the production guide (assessed 2026-11-16)

- [ ] **E1. Controlled real-UI capture with Playwright.** Add a separate opt-in capture worker for a disposable local demo app, reviewed browser actions and synthetic records. Do not broaden the current supplied-HTML evidence broker (`video-factory/capture/worker.cjs`): its scripts-disabled, deny-all-network boundary has a different purpose. Prefer stable screenshots/states composed in Remotion for explanatory beats; record short continuous interaction clips only where the movement itself teaches something. Set viewport and recording size explicitly, await application state rather than arbitrary sleeps, close the context to flush video, and probe the capture before composition. Playwright's default video scaling can reduce captures to fit 800×800; action repeatability does not guarantee frame-identical recordings.
  - Proposed acceptance: captures use no production login, user data, tokens or desktop/microphone recording; local app/browser assets are pre-staged; external network is denied; no secrets in screenshots/recordings/logs; three repeated runs reach the same expected UI states; complete recording/decoding and readable annotated crops; source IDs/time ranges bind each demonstration to its narration. This pilot needs reviewed Playwright/browser pins and isolation tests before any live-site exception. No Playwright MCP is required.
- [ ] **E2. Local transcription/mismatch diagnostic worker.** Add an opt-in bounded worker, not an unconditional dependency in the API's process. faster-whisper supports Python ≥3.9 and CPU int8, fitting the Python 3.11 image at the language level; native CTranslate2/PyAV wheels and actual host performance still need testing. Stage and hash model weights, tokenizer/config and native dependencies during approved setup; use local paths and verify inference with network disabled. PyAV bundles FFmpeg libraries, so updating the system FFmpeg does not automatically patch that decoder.
  - Use actual narration audio and compare transcription with `prepared_tts.json` for possible omissions, substitutions, acronyms and timing drift. Record disagreement as advisory: an ASR error is not proof the speaker was wrong, and matching transcripts are not semantic truth certification. Preserve pronunciation/display mappings. Cap CPU threads and avoid competing with an active render on the four-CPU host. Compare against whisper.cpp under the same model/settings/corpus where feasible; agree timing/text/RAM/time criteria before choosing a single engine.
- [ ] **E3. Add a representative preview-and-review gate.** Before an expensive new full-quality style render, generate one still and a 15–30-second moving excerpt from an existing/admitted composition, including sound, code/diagram text and a transition. This is a render excerpt, **not a change to the brief API's 60-second minimum**. Reuse current preview/download and frame-range machinery; report actual excerpt bounds and requested versus measured duration. Human playback must check speech, pacing, first/last frames and music/caption synchronization. Do not claim contact sheets or full decode substitute for listening. *(2026-11-17 partial verification: rendered synthetic B1–B4/B2a stills and a 3s / 90-frame H.264 excerpt inside `chrome-headless-shell` 144 via `--gl swangle` plus `--gl swiftshader` 2D fallback without container rebuild (`e43ddeb`); full API/workflow 15–30s audio+transition excerpt gate & human listening remain open after candidate image rebuild.)*
- [ ] **E4. Adopt project-specific production guidance, not an installer bundle.** If approved, vendor a reviewed/pinned subset of official Remotion guidance plus a short local checklist covering brief, rights, evidence, source inspection, preview, final export and handoff. Keep one canonical guide; choose agent discovery wiring only after verifying the installed agent's supported paths. Treat skills as trusted instructions only after review, while fetched docs and media text remain untrusted data. No skill/agent configuration has been installed or changed by this assessment.
- [ ] **E5. Qualify renderer/capture/decoder isolation and licensing.** Preserve originals read-only and use bounded private outputs, no host sockets, non-root workers and default-denied external network. Keep provider secrets in the service component that needs them; do not blindly remove keys from the script/TTS orchestrator or assume they are absent from inherited renderer subprocess environments. Review and test a credential-free renderer/decoder worker boundary before claiming isolation. Locally generated frames/transcripts sent to a hosted coding model are still a separate data destination; confidential/local-only jobs require separate permission and cannot be declared local-only merely because FFmpeg runs locally.
  - The current build already runs `build/ensure-browser.cjs` to pre-stage pinned Chromium and registers its hash; the evidence worker forbids browser download. These are implemented controls, not new gaps. New Playwright and transcription assets need equivalent pre-staging without altering the evidence worker's safety contract.
  - Review Remotion's applicable license/telemetry terms for the actual use and pinned version before changing renderer APIs. Current upstream docs describe keyed successful server renders versus always-reported non-aborted client renders, indefinite telemetry retention, and a Remotion 5.0 Automators-specific obligation. This project uses server-side 4.0.424, not the client web renderer; current docs do not establish its deployed network behavior. `isProduction:false` is only for genuine development renders, not a privacy switch or license bypass. Respect required reporting or arrange an approved alternative rather than silently blocking obligations.

### Corrections and boundaries for the supplied safety review

- The guide's source-first, preview-first, final-audio captions and explicit playback limits are a good fit. Keep Remotion for this project's titles/callouts instead of switching them wholesale to FFmpeg filters merely to reduce tool count.
- “Adopt with controls” is not sufficient reason to add the community FFmpeg wrapper here. Its advertised structured operations overlap existing helpers; README/SECURITY/PR claims are not a full code audit. A short MCP listing is not authorization enforcement.
- The reported CVE now has primary-source support, but fix status must follow exact distribution packages/builds, not just upstream major versions. No attack or exploit test was performed.
- A skill pin establishes revision identity, not safety. A vendor's data-handling statement is not a certification. Review network, credentials and writes in exact dependencies/install hooks and update that review when pins change.
- Confidential media must not reach an unapproved hosted media service **or** coding-agent model. Renderer isolation, model-provider permission and connected-service permission are separate decisions. The three-destination model is useful but is not a complete security audit of storage, logs, backups or access control.
- The guide's two null-output probe/decode commands do not intentionally write media files, but decoding remains code execution on potentially hostile input; resource limits, network restrictions, patching and sandboxing still apply.

### Source evidence for the addendum

Checked 2026-11-16; current docs and source descriptions, not installation/runtime qualification:

- [Playwright videos](https://playwright.dev/docs/videos): explicit recording size and context closure.
- [faster-whisper upstream README](https://github.com/SYSTRAN/faster-whisper): Python/CPU-int8 support, word timestamps, native dependencies, PyAV decoding and automatic model downloads versus local paths.
- [Remotion telemetry](https://www.remotion.dev/docs/telemetry): event conditions, information sent, retention and license-option/version distinctions.
- [FFmpeg security](https://ffmpeg.org/security.html) and [Debian CVE-2026-8461 tracker](https://security-tracker.debian.org/tracker/CVE-2026-8461): published issue/fixes and distribution-specific package status.
- [FFmpeg skill PR 124](https://github.com/kajisho5/ffmpeg-skill/pull/124) and [repository](https://github.com/kajisho5/ffmpeg-skill): upstream fix narrative and wrapper/MCP descriptions, not an independent full implementation audit.

Suggested order: A0 security review plus A1/A2/A3 quality fixes; E3 small-preview gate; B1/B2/B2a and real Shiki/ELK; E1 real demos; C1/E2 one qualified caption engine. E4/E5 are controlled workflow improvements. The bounded B2a 3D pilot is now included by explicit user direction; Blender, Resolve, hosted generation and extra MCP remain unnecessary for this cycle.

## 4. Verification and checkpoints

For each implementation phase, use the focused suites relevant to the changed files, then the project's documented full verification before candidate release. Existing targeted command form:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_visual_diagnostics.py'
npm run typecheck --prefix video-factory/remotion
python3 scripts/check_memory_setup.py
git diff --check
```

Existing suites to select by scope:

- A1: `test_visual_diagnostics.py`.
- A2: `test_research_provenance.py`, `test_claim_references.py`, `test_final_text_checks.py`, `test_video_style_server.py`, `test_beats_and_house_style.py`.
- A3: `test_final_mix_normalization.py`, `test_mix_diagnostics.py`.
- A4: `test_semantic_critic.py`, `test_ocr_diagnostics.py`, `test_upload_qc.py`.
- A5: `test_bridge_preview_summary.py`, `test_workflow_start_poll_loop.py`, `test_youtube_upload_workflow.py`.
- B1/B2: `test_phone_first_visuals.py`, `test_drawio_diagram_fallback.py`, `test_beats_and_house_style.py`, Remotion typecheck.
- B3/B4/B5: add real-engine/recording integration tests; retain `test_code_terminal_trial.py` and `test_elk_layout_trial.py` as historical fixture contracts. Do not weaken or relabel inventory/provenance assertions to imply old trials exercised newly installed engines.
- C1/C2: `test_speech_contract.py`, `test_video_factory_timing.py`, plus new engine/timing and narration-budget cases as needed.

Final preview acceptance requires a separately approved bounded render: correct example content, working visual diagnostics, compliant final mix, readable stable layouts, and human audio/visual review. Keep upload disabled until Phase D independently passes.

Commit each verified coherent phase only under explicit scoped authorization. Preserve this original job and historical review receipts; any new outputs are distinct candidates with fresh bindings. Candidate images/packages/models, paid providers, deployment, publishing, and deletion remain separate approval gates. Do not deploy while a render is active.

## 5. Review performed for this document

- Read-only n8n SQLite query and private job evidence inspection confirmed execution/job identity and success.
- Independent `ffprobe`, full FFmpeg audio/video decode, and final-programme loudness measurement passed as described above; loudness remained outside policy.
- Reproduced all 200 planned frame extractions successfully on **host** FFmpeg; original runtime failure remains unresolved.
- Visually inspected 22 manually extracted frames, not a continuous video or every diagnostic sample.
- No implementation regression suite, new image, ASR, dependency install, paid render, or production change was performed for this analysis. Document/memory checks are recorded in the rolling handoffs.
