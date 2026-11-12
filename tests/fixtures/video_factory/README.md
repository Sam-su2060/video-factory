# Video factory baseline fixtures

- `test_channel_analytics_trial.py` / `run_channel_analytics_trial.py`: G1g
  test-only `g1g-offline-channel-analytics-v1` offline channel analytics grant
  and minimum-sample guardrail trial. Requires explicit opt-in read-only
  `yt-analytics.readonly` fixture grants (refusing write/upload scopes and raw
  tokens), enforces minimum sample-size and low-view floors (`>= 30` qualified
  videos, `>= 500` views and `>= 2,000` impressions per video, `>= 25,000`
  total views; refusing 5-video and low-view cohorts), and proves `F1b`
  (`topic_scoring.py` `synthetic-coverage-v1`) weights remain 100% immutable.
  See [G1g operations](../../../docs/operations/video-factory-offline-channel-analytics-trial.md).

- `test_elk_layout_trial.py` / `run_elk_layout_trial.py`: G1f test-only
  `g1f-offline-elk-layout-v1` offline ELK (`org.eclipse.elk.layered`) graph layout
  trial with measured 36px node labels (`maxLines=2`) and 28px edge labels,
  strict board-bounds/node-node/edge-label/non-incident-node collision checks
  (`0` collisions; eliminates backward horizontal edges present in fixed-slot
  `getDiagramSlots(3)` and `getDiagramSlots(5)` baselines), and preserved explicit
  node identity with 100% coordinate and edge-route invariance across progressive
  reveal beats. Verified in isolated container SSR probe without changing
  production files or locked dependencies. See
  [G1f operations](../../../docs/operations/video-factory-offline-elk-layout-trial.md).

- `test_code_terminal_trial.py` / `run_code_terminal_trial.py`: G1e test-only
  `g1e-offline-code-terminal-v1` precomputed Shiki token (`shiki-precomputed-tokens-v1`),
  unified diff and progressive line-focus window, and maintained deterministic
  terminal recording (`terminal-recording-v1`) trial. Verifies exact source
  reconstruction, ellipsis refusal, 36px phone-reading density budgets, unified
  diff focus shifts, strict command admission (refusing arbitrary commands, shell
  metacharacters, network tools, secret reads, and Docker/Podman socket access),
  and isolated container execution (`--read-only --network=none --user=1000:1000
  --cap-drop=ALL`) without changing production files or locked dependencies. See
  [G1e operations](../../../docs/operations/video-factory-offline-code-terminal-trial.md).

- `test_export_parity_trial.py` / `run_export_parity_trial.py`: G1d test-only
  `g1d-offline-export-parity-v1` combined export/mix/metadata pass parity trial on
  synthetic pulsed-narration/music/cue fixtures. Proves original-over-derivative
  source selection, separate unencoded filtergraph `loudnorm` analysis necessity
  versus single-pass dynamic drift (`-15.72` LUFS target miss), 3-pass sequential
  reference versus 1-pass combined output parity across `stream_copy` and
  deterministic `video_encode` modes, ISO BMFF `moov < mdat` (`+faststart`) box
  inspection (including 64-bit `largesize` headers and bare-copy rejection), exact
  video packet SHA256 and `SSIM=1.0` parity, LUFS/dBTP/PCM RMS/ducking/SFX parity,
  and escaped `FFMETADATA1` tags/contiguous chapters. Saves 2 intermediate MP4 write
  passes and 1 lossy AAC generation without changing production defaults or upload
  eligibility. See [G1d operations](../../../docs/operations/video-factory-offline-export-parity.md).

- `test_render_bundle_cache.py` / `run_render_bundle_cache.py` /
  `render_bundle_cache.cjs` / `render_bundle_cache_worker.py`: G1c test-only keyed
  completed-output reuse; source/lockfile/browser/image/API/recipe/stable-public
  inputs, explicit publicDir and Webpack caching disabled. Fresh private entries
  and byte-copied A/B asset views, true bundle-call-count hits, cold/control/source/
  public misses and lock/browser admission refusals. Stale/undeclared assets,
  corrupt/partial/linked entries, source/receipt/deadline/publication failures refuse.
  Three isolated workers (excluded warmup/two observations),20 sampled PNG stills
  each; synthetic VM tests launch no containers or browsers. No production cache,
  full-video/encoded parity, performance or live qualification is inferred.
  See [G1c operations](../../../docs/operations/video-factory-offline-bundle-cache.md).

- `test_render_profile.py` / `run_render_profile.py` / `render_profile.cjs` /
  `render_profile_worker.py`: G1b capture-only `render-capture-profile-v2`, unchanged
  PNG2/scale4/3/source120–299 fixture; one warmup/three measured fresh workers.
  Native outputDir PNG writes and O(1) timing-only callbacks join exactly180 private
  source files/hash/timing records; 8MiB/frame/768MiB spool within unchanged1GiB
  tmpfs, cooperative50ms watchdog and cgroup event/peak known/unknown diagnostics.
  Capture timing includes native writes; browser closes before one-file-at-a-time
  hashes, six transported/saved/decoded PNGs only (not all-frame host archive).
  Link/missing/extra/size/retry-duplicate/counter/SIGKILL/guard refusal tests preserve
  prior failed attempts. Actual TS timing proves78code/102diagram sampled
  frames. True duration-desc/source-ID-asc top10 and repeat membership exclude
  warmup; not CPU/encoding/streaming/full retry history or a production-hotspot claim.
  Injected contracts, VM-stub Node API/timer/limits, source-byte evidence, audited
  child and late-publication tests never launch containers/browsers. Actual four
  workers follow parent verification/review; no latency/OCR/human/production
  qualification, defaults/cache adoption or uploads.
  See [G1b operations](../../../docs/operations/video-factory-offline-render-profile.md).

- `test_render_benchmark.py` / `run_render_benchmark.py` / `render_benchmark.cjs`
  / `render_benchmark_worker.py`: G1a test-only PNG/JPEG92 × concurrency2/3 recipe
  on unchanged baseline frames120–299 inclusive. Four warmups/eight balanced
  measured fresh workers; frozen sources, immutable existing image and explicit
  resource/isolation/output limits. Injected protocol/options/source/deadline/
  highwater/SSIM/crop-corruption tests and Node stub contracts never start the
  actual browser matrix. Real bounded dummy children test wait4's **individual,
  not aggregate-tree** RSS scope. Tiny-file late guard/source/deadline/substitution
  and process-free main tests verify provisional-to-atomic snapshot publication;
  private bounded failure receipts and post-wait4 bundled encoder provenance use
  strict protocolv3. The common encoding-time601/full→709/limited override retains
  actual args and refuses unexpected hooks/filters; real tiny host PNG/JPEG
  decodes test independent YUV math, incorrect-matrix refusal and strict tag gates.
  A post-wait4 bounded standalone color probe must pass in the pinned image before
  another matrix; host FFmpeg8 incomplete tags never become a passing image proof.
  Native tags/geometry/count/rate gate the explicit fixed `/usr/bin/ffmpeg`
  diagnostic decoder; separate decoder provenance and no-fallback failure tests
  distinguish it from unchanged bundled encoding/probing.
  Exact encoding-only `h264_metadata` SPS/VUI annotation follows the real color
  conversion; no BSF is permitted on copy. Direct and final-copy native probes
  both gate final-copy pixel checks; metadata annotation is not transfer/ICC conversion.
  Actual matrix is a separate parent/operator
  check; no production recommendation, n8n latency/OCR/phone qualification or
  uploads. See [G1a operations](../../../docs/operations/video-factory-offline-render-benchmark.md).

- `topic_admission_synthetic.json` / `test_topic_admission.py`: F1e **synthetic
  policy only**, not a ready admission request or live budget/rate qualification.
  Python-only API requires explicit frozen policy and clock/capacity/killswitch
  callbacks plus original already-reserved F1d packet/as-of/receipt digest/known
  positive integer microUSD estimate. Tests cover default-disabled/spoofed inputs,
  UTC/half-open/rollback/day boundaries, count-one/estimated ceiling, immutable
  policy and guard-free historical replay, full bounded reconstruction, disjoint
  stores, fsync/readback/substitution/late-close faults, real cooperating writer
  races, pre/post-replace owned-child SIGKILL, audited upstream-readonly and released
  module operation. No jobs, refunds/releases, CLI/env/live adapter or real billing.
  See [F1e operations](../../../docs/operations/video-factory-synthetic-topic-admission.md).

- `topic_selection_synthetic.json` / `test_topic_selection.py`: F1d **template**,
  not a ready-to-reserve packet. Insert a fresh context binding and exact topic/
  proposal hashes explicitly; the unchanged template refuses. Separate private
  path/namespace/ledger-bound reservations test same-attempt canonical historical
  replay, permanent topic/attempt conflicts, full-history reconstruction, forged
  flags, SQL-first limits, unsafe/copy/move/foreign-store refusal, nonblocking
  cooperating children, actual pre/post-COMMIT SIGKILL, audited `-S` CLI and release
  operation. No real operator authentication, job creation, budget/day-cap or live
  activation. See [F1d operations](../../../docs/operations/video-factory-offline-topic-selection.md).

- `topic_shadow_synthetic.json` / `test_topic_shadow.py`: original F1c decision
  **template**, not a ready-to-evaluate packet. Tests explicitly insert a freshly
  recomputed `shadow-context` binding and each current proposal hash; empty binding
  and zero placeholder hashes deliberately refuse unchanged. The F1b five-topic
  slate yields N=5/A=2/R=1/B=1/V=4/U=1, including a declared synthetic 14-day window
  that never qualifies real shadow operation. Tests cover empty/zero/reject/abstain,
  half-open time bounds, duplicate/unknown-field refusal, permutation/idempotence,
  stale/tampered/future/source bindings, bounded parsing/paths/deadlines, read-only
  audited `-S` CLI and release operation. These are unauthenticated fixture intents,
  not editorial accuracy, corpus recall, real costs or production qualification.
  See [F1c operations](../../../docs/operations/video-factory-offline-topic-shadow.md).

- `topic_scoring_synthetic.json` / `test_topic_scoring.py`: six original synthetic
  topics freeze `synthetic-coverage-v1` scores 30/30/20/10/0/0 and ASCII tie/top-five
  ordering. Tests retain missing/conflicting duplicate declarations, filter future
  observations only after full integrity validation, bind all logical history and
  verify read-only bounded snapshots and audited `-S` CLI/release operation.
  These are coverage contracts, not truth, live topic qualification or predictions.
  See [F1b operations](../../../docs/operations/video-factory-offline-topic-scoring.md).

- `topic_feed_synthetic.json` / `test_topic_ledger.py`: original synthetic schema-1
  feed declarations with fixture-prefixed identities and reserved `.example`
  URLs only. Equivalent URLs share identity while owner/authority/time
  disagreements remain separate unverified observations. Tests exercise strict
  input/storage/schema bounds, exact read-only replay, transactional conflicts,
  real competing children and actual pre/post-COMMIT SIGKILL; audited `-S` CLI
  permits no network/job/credential access. No live feeds, approved watchlist,
  scoring, generation, reservations or delivery. See
  [F1a operations](../../../docs/operations/video-factory-offline-topic-ledger.md).

- `baseline_script.json`: frozen synthetic code, illustrative diagram and native evidence-layout card. This is not a researched episode, and deliberately fast placeholder prose should trigger caption reading-speed warnings.
- `evaluation_corpus.json`: five fixed evaluation briefs. Release/advisory versions must be selected and fetched before real evaluations. Unit tests never fetch these seed URLs.
- `semantic_cases.json`: eight human-authored expectations for supported paraphrase, polarity reversal, entity/currentness/quote overreach, misleading illustration, prepared-speech qualifier loss and uncertain commands. Stubbed critic responses verify complete input-bound verdict propagation only; they do not measure model accuracy, prompt-injection robustness or calibration.
- `test_video_factory_timing.py`: expected integer scene boundaries, estimated caption formatting and eligible YouTube chapters.
- `test_video_factory_offline_media.py`: local synthetic H.264/AAC export, full decode, faststart, CLI privacy dry-run, and execution of the real TSX timing/Root metadata through TypeScript. Font loading is stubbed for this last check; this is not a browser rendering test.
- `test_phone_first_visuals.py` / `remotion_d1b_contract.cjs`: actual TS/React frame/density/evidence contracts with frame/font stubs, exact code windows and graph honesty; no claim of visual/font qualification from these unit tests.
- `capture/tasks.html` / `test_source_receipts.py`: explicitly synthetic cross-node Python Tasks HTML plus source/HTML/excerpt/PNG/digest/geometry/isolation/draft/QC contracts. Synthetic decodable PNGs are protocol fixtures, not genuine source screenshots.
- `test_visual_diagnostics.py`: deterministic exclusive-boundary/midpoint/longest-hold/static-worst-text plans, explicit coverage caps, stale-input/cache handling and real FFmpeg frame-to-PNG-to-contact-cell equality. Includes silent synthetic AAC/video, wrong-FPS/short media, intact-header/corrupt PNG, missing output, unavailable tool and output-budget failures. These are diagnostics, not OCR/readability/audio qualification.
- `test_mix_diagnostics.py`: generated original synthetic AAC/ALAC mixes, per-encoded-variant input LUFS/true-peak checks, complete decode progress/duration, intersample overshoot, boundary rounding uncertainty and explicit silent/short/missing/ambiguous states. Corrupt `mdat`, stale/mutating bytes, unavailable/malformed/duplicate/oversized output, timeouts and partial-success records cannot qualify audio. Current mix summaries preserve unresolved rights/speech/listener/OCR/operator checks; no provider voices or external music are used.
- `test_final_mix_normalization.py`: opt-in bound two-pass candidates, independent encoded remeasurement, actual linear/dynamic modes, copied video payload/timing continuity, attribution/chapter preservation and refusal of changed/stale/partial/failed/target-missing artifacts. Includes inactive-job/artifact-lease CLI protection, stdlib-only imports, owned subprocess deadlines, source preservation and retained prior reviews. No runtime output selection or qualification is enabled.
- `test_sound_assets.py`: original pulsed-narration/music/cue tones and local declaration-only license snapshots. Strict manifests, hashes, paths, roles, explicit references, gains, frame/sample bounds and no-overlap/no-loop refusal; actual encoded ducking/recovery/tail/dry-gain/cue contrast and exact PCM scheduling/repeat identity. Includes stale/self-approved rights, disguised playlists, partial/missing tools, source/license mutation, attribution/chapters and retained reviews. A valid fixture never grants rights or production qualification.

Opt-in D3d synthetic manifest/ducking check:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_sound_assets_check.py --image sha256:<existing-development-image-id>
```

The immutable read-only-rootfs/network-none worker has only frozen source/harness
and private disposable output. Synthetic frequency separation measures music
attenuation/recovery/tail, dry narration preservation and encoded SFX contrast.
Exact PCM cue-window differences and repeat identity catch scheduler/EOF regressions
that midpoint loudness tests miss. All source/asset/license bytes remain unchanged,
declarations cannot self-approve rights, and overall quality remains unknown/upload
false. No real assets, speech/listening/legal or production calibration is implied.

Opt-in D3c candidate-generation check in an existing immutable image:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_final_mix_normalization_check.py --image sha256:<existing-development-image-id>
```

Eight original synthetic inputs yield three independently remeasured candidates
(quiet/target/peak-heavy) and five explicit refusals (silence/short/no-audio/
multiple tracks/out-of-range input measurements). The read-only-rootfs/network-none
worker uses frozen source/harness copies and private output only. Reports preserve
source bytes, actual mode, copied video packet/timestamp hashes and unresolved
qualification; no automatic repair retry, delivery selection, provider or deployment.

Opt-in D3b synthetic final-mix diagnostics in an existing immutable image:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_mix_diagnostics_check.py --image sha256:<existing-development-image-id>
```

Eight encoded cases exercise programme targets, a peak violation despite in-band
LUFS, silence, short clips, missing/multiple audio tracks and intersample overshoot
missed by sample peak. The rootfs is read-only, networking denied, and only fresh
copied Python source/harness plus disposable output are mounted. Reports bind the
actual tool/source/input bytes, confirm no audio rewriting, and retain unknown
overall quality/upload ineligibility. They are not meter, rights, speech or human
listening calibration/qualification.

Opt-in D3a full synthetic Remotion export/contact-sheet check:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_visual_diagnostics_check.py --image sha256:<existing-development-image-id>
```

The helper freezes current source and real timeline/beat props, renders the full
intro/stinger/code-focus/comparison/outro clip at 1440p with no network/provider/
production mounts, and runs the actual quality writer. It checks complete video
decode and exact encoded-frame/phone-PNG/contact-cell RGB equality. Reports bind
renderer/QC source hashes and tools; overall quality stays `unknown`, OCR/audio/
operator checks unresolved, and uploads ineligible. Test-only concurrency/readiness
settings do not change production defaults.

`remotion_font_readiness.cjs` executes actual `fonts.ts` with the pinned TypeScript
compiler, reproduces the renderer's post-import handle reset and verifies deferred
font readiness, cleared timers and fail-closed font errors. The full export runs
longer than the original timeout horizon; short stills/clips alone did not expose
the orphaned import-time timer bug.

Opt-in D2a checks use only an existing immutable development image:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_source_receipt_check.py --image sha256:<existing-development-image-id>
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_evidence_shot_preview.py --image sha256:<existing-development-image-id> --receipt-report /tmp/opencode/<capture-check-dir>/report.json
```

The first runs the real broker plus independent network/script/DOM refusal probes
in the identical non-root/read-only/network-none sandbox, with a loopback sentinel
and full PNG decode. The second stages that current receipt through the real
loader, renders EvidenceShot camera/highlight start/mid/end and matched-quote
fallback stills, plus a decoded 180-frame 1440p clip and 640×360 samples. No live
fetch/provider/image build or production mount occurs. All screenshots remain
offline preview-only: OCR/privacy/rights/operator review are `not_run`, and public
egress/live-site/production qualification is not established.

Opt-in D1b browser samples use an existing development image, with networking,
pulls, host credentials and live job mounts disabled:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_phone_first_preview.py --image sha256:<existing-development-image-id>
```

The helper freezes the current source, renders code/diagram/quote/stat/wordmark/
comparison/table stills at 1440p plus a six-second 180-frame visual-only clip,
fully decodes it and writes 640×360 samples. Report hashes bind the exact rendered
source/browser; rights, speech, operator phone review and production qualification
remain unapproved. It never downloads a browser or changes an image/service.

Run the default tests without paid providers:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover tests
```

Opt-in real 18.867-second Chromium smoke, using an already-installed browser:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_video_factory_smoke.py
```

The smoke uses current PNG/1440p render settings, synthetic tone audio and an isolated public asset directory. It never calls research, script, TTS or upload services, never downloads a browser, and never writes into live job data. Fonts are now bundled in canonical source, with original OFL licenses and source/hash metadata. It writes the video, phone-size contact sheet, SRT/estimated timing metadata, render log and measured report to a new directory under `/tmp/opencode` (or a new `--output-dir`). A missing browser/fonts or render error is a failed smoke, not a passing unit-test substitute.

The fixture has **566 frames**: 90 intro + (91 + 17) + (92 + 17) + (92 + 17) + 150 outro. YouTube chapters are omitted because fewer than three eligible 10-second chapters fit. Narration word alignment, source screenshots and final production-mix targets are later milestones, not claims made by this fixture.

## First measured fixture baseline — 2026-11-04

Local Remotion 4.0.424 / cached Chromium 144 / Node 24.13, full PNG profile, scale `4/3`, default render concurrency 2:

- Video: 2560×1440, 566 frames at 30 fps, 18.866667 seconds; format duration 18.922667 seconds (audio/container duration differs slightly).
- Render: 51.503 seconds; maximum child RSS 1,101,644 KiB (about 1.05 GiB).
- Synthetic audio only: -22.22 LUFS input, -21.03 dBTP. These tones are not narration and are not evidence of the later production-mix release gate.
- Full decode and contact-sheet generation passed. The sheet confirms scene transitions/outro, not phone legibility; current code text remains too small, as expected before D1.
- Report/media remain outside the repository at `/tmp/opencode/video-factory-smoke-0_e81k9g/`. This temporary location is not a durable checkpoint.

## B1/B2 local rerender — 2026-11-04

Canonical source, Node 24.22.2, Remotion 4.0.424 and cached Chrome 144: same 2560×1440, 566 frames / 18.866667 seconds and successful full decode. Render wall time 63.459 seconds, peak child RSS 1,101,988 KiB. Synthetic loudness remains -22.22 LUFS / -21.03 dBTP. The longer wall time is an observation, not a controlled performance regression verdict. Assets/report: `/tmp/opencode/video-factory-smoke-3fqqn9jb/`.

For image-only versus mounted-source qualification with **network disabled**:

```bash
python3 tests/run_video_factory_container_check.py --image sha256:<immutable-local-image-id>
```

This checks streams/dimensions/frame count, full decode, identical source/browser hashes, five exactly matching lossless stills and bounded H.264 variance across every decoded frame (minimum SSIM ≥0.995 and mean ≥0.9999). Decoded hashes are recorded, not assumed identical: initial same-source runs measured minimum 0.998328 / mean 0.999983 despite an exactly matching lossless code frame. It accepts neither mutable tags nor production data paths.

Qualified candidate pair: 75.662s image-only / 76.449s mounted, identical five lossless stills, minimum SSIM 0.998766 / mean 0.999943. Both ran Node 24.22.2, Python 3.11.2 and the same pinned Chrome binary with no network. Report: `/tmp/opencode/video-factory-container-0o4vw_w0/qualification.json`. This is a source/layout comparison, not a production narration or speed benchmark.
