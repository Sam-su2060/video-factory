# G1a: offline frozen render benchmark

This **test-only opt-in diagnostic** does not change application, Remotion,
runtime, dependency or production settings. It uses no services, provider calls,
credentials, uploads or generated command execution. The fixture's displayed
commands are inert text. No production configuration recommendation is made.

## Entry points

Unit/helper contracts only (no Podman/browser or actual render matrix):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_render_benchmark.py'
node --check tests/render_benchmark.cjs
```

The separately authorized **parent/operator** runs the actual matrix after tests
and review, with an already-existing local immutable development image:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_render_benchmark.py --image sha256:<existing-local-image-id>
```

There is no build, pull, install, browser-download, fallback-image, remote-engine,
runtime activation, cache tuning, or live n8n latency request. Mutable image tags
and root execution refuse. The command creates a fresh private
`/tmp/opencode/render-benchmark-*` directory and prints its `report.json` path
only after the complete matrix and comparisons succeed. Failed attempts remain
for inspection; they are not automatically retried, repaired or deleted.

### Publication and acknowledgement boundary

Only **`report.json`** is a published completed benchmark receipt. The helper
exclusively writes/fsyncs `report.provisional.json`, rechecks current capacity,
original/frozen sources, exact candidate bytes/inode and the shared deadline,
then atomically renames it to `report.json` as the final commit step. A provisional
file may contain intended `diagnostic_status:pass` JSON but is **not a completion
receipt**. Any failed pre-publication check leaves it preserved, with no published
report or success-path stdout. Existing candidates/reports refuse without retry,
replacement of earlier history, repair or deletion.

Publication is a **last-pre-rename validated snapshot**, not a post-return current
source claim, hostile-filesystem CAS or power-loss/directory-fsync guarantee.
Disk syscalls are not interruptible deadline guarantees. If rename returns after
the deadline, the validated snapshot remains published: no post-publication
capacity/source/deadline check can retroactively reject it while leaving a success
file. Rename errors, interruption or lost stdout acknowledgement may leave an
uncertain publication; inspect the existing attempt, never automatically rerun it.

### Private failure diagnostics

Failed worker/cleanup, host validation and media-comparison calls retain an
exclusive mode0600 per-run `failure.json`: fixed failure enum/stage, return code
(null if unavailable), request/source digests, and available stdout/stderr prefixes
(at most2048 bytes each) with truncation flags. Node's failure envelope retains
its bounded message/output, not stack/environment dumps. No raw logs are printed
publicly, successful media envelopes are not duplicated, no pass report is made,
and no worker is retried. Protocol is `render-benchmark-v3`; old/mismatched worker
envelopes refuse. Failure receipts share the output/free-space cap and a bounded
cleanup allowance even after a render deadline; if storage admission itself fails,
no unbounded diagnostic write bypasses it. Existing failure artifacts persist.

## Frozen recipe

The unchanged SHA-bound `baseline_script.json` supplies code/text and illustrative
diagram scenes. Source frames **120–299 inclusive** become output frames 0–179:
180 frames / 6 seconds, 30 fps, AgentSkillsVideo, 2560×1440 (1920×1080 at 4/3),
video-only H.264 CRF18 / x264 medium / limited-range BT.709 yuv420p / SwiftShader. PNG has **no**
`jpegQuality` property. JPEG alone uses quality92. The only varying options are
PNG/JPEG92 and requested concurrency2/3; renderer `onStart` must report exactly
180 frames and the requested **resolved** concurrency.

### Common encoding-time color correction and standalone probe

Both formats explicitly set `colorSpace:'bt709'` and `pixelFormat:'yuv420p'`.
The public `ffmpegOverride` validates the pinned single libx264 `-vf` value
`zscale=matrix=709:matrixin=709:range=limited`, then replaces that filter value
with the same filter in every cell:

```text
scale=in_range=full:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p
```

JPEG inputs are full-range601; RGB PNG ignores the input matrix. The native
matrixin709 filter would misinterpret JPEG601 values, and output tags alone do
not correct pixels. This is an **encoding-time** conversion, never a post-timing
normalization of benchmark media. Exact original copy-stitcher arguments are
preserved. Both `pre-stitcher` and `stitcher` routes are handled; only one encode
followed by copy, or one encode-only stitcher, is accepted. Missing/duplicate/
unexpected hooks, codec/options/filters and changed native filter strings refuse.
The worker retains actual **post-override argument lists**, and the host verifies
those lists, common recipe, output color tags, frame count/rates/every PTS/decode.

The encoding hook also inserts exactly one pair immediately before the output:

```text
-bsf:v h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:video_full_range_flag=0
```

This **encoding-only SPS/VUI annotation** makes the already-converted stream's
709/limited interpretation explicit when codec CLI flags alone omit primaries
or transfer. Existing/duplicate/aliased BSF options refuse; copy hooks receive no
BSF and are unchanged. Both the real matrix/range conversion and this annotation
are common to all cells and execute inside the measured encoding call. The BSF
does **not** convert pixel values, transfer functions, gamma, gamut or ICC profiles;
it cannot replace `COLOR_FILTER` or relax native tag/format/reference checks.

Before any new matrix, the parent can import the frozen worker helper **inside
the already-qualified pinned network-none/read-only image** and call:

```python
from render_benchmark_worker import color_conversion_probe
proof = color_conversion_probe()  # optional new output_dir=Path('/tmp/new-probe')
assert proof['status'] == 'pass'
```

No browser, Node render or matrix is involved in this standalone API. Source
generation/encoding and native probing use only the fixed bundled FFmpeg/FFprobe.
Diagnostic YUV decode explicitly uses **`/usr/bin/ffmpeg` in the same pinned image**:
the bundled minimal FFmpeg lacks the rawvideo muxer. This is an independently
declared decoder, **not a fallback**. No PATH lookup, Node-supplied binary path,
alternate-program retry or capability-based selection is allowed. A missing
decoder/rawvideo capability fails the probe. Inside normal workers it runs strictly
**after Node wait4** (as do binary/library provenance probes), so it cannot inflate
Node child RSS/wall or renderMedia timings. Host container/transport wall does
include these explicitly reported post-Node diagnostics.

The fixture is a128×64 RGB PNG with eight32×32 black/white/R/G/B/C/M/Y tiles.
Each tile's central `[8,24)×[8,24)` pixels are sampled (16×16 Y,8×8 U/V). A separate
MJPEG source (`-q:v 2`, explicitly full601 yuvj420p) is diagnostic input, **not a
claim that FFmpeg quality2 equals browser JPEG92**. Both sources are genuinely
encoded with the common filter, CRF18, medium, yuv420p, requested709 tags and exact
encoding-only VUI BSF. The direct native H.264 must pass bundled FFprobe checks,
then a bundled copy-only step uses Remotion's unchanged copy flags (including no
BSF/filter/pixel-format override). That final copy must independently pass codec,
size, count, rate and
**all** yuv420p/tv/bt709 matrix/primaries/transfer tags **before** diagnostic decode.
Both direct and final native observations/probe hashes and encoded/final byte
hashes are retained and revalidated by the host; only the **final copy** is decoded.
No second unannotated baseline encode is run per worker. Decode uses
no scale/range/matrix filters or normalization; `-pix_fmt yuv420p` is a no-op
request only after that native format has been confirmed. Benchmark media itself
is never postprocessed. Independent normalized R'G'B' equations are:

- `L=.2126R'+.7152G'+.0722B'`, `Y=16+219L`.
- `U=128+224(B'-L)/(2(1-.0722))`, `V=128+224(R'-L)/(2(1-.2126))`.

Every sampled component's extrema must be within **3 code values** of its
floating-point reference, not just a favorable mean. Encoded pixel format/range,
matrix, primaries and transfer must all be yuv420p/tv/bt709. Values/extrema/means,
actual command lists and source/encoded/decoded/tool/version hashes remain in
the probe record. `decoder` separately records fixed path, version, binary byte
size/SHA and version-output hash, rather than identifying it as the bundled
encoder. The probe also records `vui_bsf`, `direct_native_stream`, `native_stream`
(final), and `final_sha256`. Strict protocolv3 requires these fields, both native
checks and exact role-specific encode/copy/decode commands;
earlier probe records without it are stale. The enclosing worker request/source
bindings and immutable image bind these observations to the benchmark attempt.
This tests synthetic range/matrix conversion, not ICC profiles,
midtone transfer/gamma calibration, gamut correctness, OCR or readability.

Bounds:10s shared (caller may lower, never raise),2s/process,64KiB per stdout/stderr,
1MiB/file,8MiB combined with headroom,16MiB free floor; only a fresh private probe
directory, no deletion or retry. Failures preserve files. Tag/decode/pixel failures
raise `BenchmarkError` with `.color_probe`, write `probe.failed.json`, and attach
the bounded failed stage/partial native observations to normal worker failure
envelopes (file persistence still obeys storage/deadline admission). A failed proof
cannot satisfy host protocol admission. The overall120s worker ceiling still
applies, including probes; no new render-time budget is silently granted.

Codec flags alone can discard primaries/transfer, and the pinned build does not
include the `setparams` filter. No such filter or fallback is used. Unit helpers
exercise real host direct encoding plus final copy with the exact VUI BSF and
independent YUV references; malformed/missing BSF, BSF on copy, and incomplete
native tags at either stage refuse before decode. A wrong real conversion still
fails pixel references even when SPS tags claim709. These host checks do not
qualify a pinned-image proof. The parent must obtain a genuine passing standalone
probe in the pinned image before considering another matrix. Earlier attempts
and their outputs remain historical failures, never migrated or repaired.

Twelve sequential cold workers, no parallel render jobs:

1. Four explicit warmups: P2, P3, J2, J3.
2. Measured repeat0: P2, P3, J2, J3.
3. Measured repeat1: J3, J2, P3, P2.

Every run gets a fresh container, bundle and browser. OS page caches are **not**
flushed; “cold” means those worker-local resources, not cold host disk/cache.
The test bundle explicitly uses `enableCaching:false` and reports that value;
it never attempts to write a Webpack cache beneath read-only image dependencies.
The Node worker's clean environment omits OpenMP thread variables: pinned
Remotion 4.0.424 computes its concurrency ceiling from `min(os.cpus,nproc)`, and
the image's `nproc` reports one when `OMP_NUM_THREADS=1` is inherited. Actual CPU
usage remains hard-capped by the three-CPU cgroup; host validation/tool probes
retain their independent one-thread settings. Neither change affects production.
Warmups are retained and validated but excluded from medians/ranges. Each variant
has two measured observations; this is a small fixture experiment, not statistical
production qualification or a whole-episode throughput claim.

## Isolation, identity and bounds

- Complete current `src` (including fonts/licenses), package/lock, TypeScript and
  Remotion configuration, existing thumbnail helper, benchmark helpers and baseline
  fixture are copied into a bounded read-only container handoff. Maximum512 source
  files, 8MiB/file and64MiB combined. Original enumeration/hashes and frozen bytes
  are rechecked throughout. Source bindings are hashes, not independent attestation.
- Thumbnail-style read-only `src`/config mounts preserve installed image modules;
  `createRequire('/app/remotion/package.json')` resolves them, never the handoff.
  Package and lock bytes must match the image, all four Remotion components must
  be4.0.424, and browser metadata144.0.7559.20 must match the actual binary SHA.
  Missing/mismatched packages/browser refuse without download. Worker identities
  must remain identical across all twelve runs.
- Node asserts Linux/x64/glibc and the public compositor package's exact directory
  `/app/remotion/node_modules/@remotion/compositor-linux-x64-gnu`. Every cell fixes
  the same `binariesDirectory` to it. Reports record remotion/renderer/bundler/
  compositor versions, plus SHA/byte sizes for bundled `ffmpeg`, `ffprobe`,
  `remotion` and all seven `libav*`, `libswresample`, `libswscale` libraries. Bundled
  FFmpeg/FFprobe version lines and full version-output hashes are collected by
  Python **after Node wait4**, along with these file hashes (128MiB/file,
  512MiB combined,5s provenance deadline). Node-supplied directories must exactly
  match that pinned path before file/probe access; there is no private API lookup,
  directory scan, download or system-encoder fallback. `/usr/bin`/host tool data
  separately describe diagnostic tools, not the renderer's actual bundled encoder.
- Local rootless Podman, `--pull=never`, networknone, httpproxyfalse, read-only
  rootfs, read-only-tmpfsfalse, userns-host and UID/GID1000; all capabilities
  dropped, no-new-privileges,3CPU,4GiB memory with no additional swap,512PIDs,
  explicit1GiB `/tmp` tmpfs. Worker checks effective cgroup limits, root mount,
  UID/map/capabilities and loopback-only interfaces. No host-writable output mount,
  socket, credential, job-data or port mount exists.
- Per-worker120s, Node115s, shared1800s; cleanup has its own10s ceiling. Node/log
  streams each64KiB, MP464MiB, base64 response envelope96MiB. Initial free space
  must be≥7GiB, maintained floor≥5GiB and retained output budget≤1GiB. Checks are
  cooperative between bounded operations; a kernel disk syscall is not preempted.
  Output highwater failures retain owned artifacts rather than deleting history.
- Cleanup removes **only** the fresh engine-generated CID in that run's private
  directory. It never lists/removes foreign containers, production data, images or
  unrelated artifacts. No CID means no removal attempt; malformed CID refuses.

## Measurements and comparisons

The Python supervisor inside each worker starts Node in its own process group and
reaps **that exact child with Linux `wait4` before host validation**. Reported
`ru_maxrss` is the largest accounted individual/terminated-and-waited descendant
highwater in KiB, **not simultaneous aggregate process-tree RSS**, cgroup peak or
sum of child RSS. No process-global `RUSAGE_CHILDREN` measurement is used. Node
child monotonic wall includes bundle/browser/render/close; `renderMediaSeconds`
covers only that API call. Host container/transport wall includes launch, worker
preflight and base64 transport/protocol validation, excludes CID cleanup and host
FFmpeg validation/comparisons. It is not n8n/API latency. Raw values, two-point
medians/min/max and scope labels remain in the report; no winner is promoted.

Host FFprobe checks one H.264 video-only stream, exact geometry/rates, yuv420p/tv
and BT.709 matrix/primaries/transfer, all180
decoded frames and every presentation timestamp. Full fatal-error FFmpeg decode
must finish at frame180 with `progress=end`. Every measured candidate is compared
over all180 frames with **the P2 of the same repeat**; the two P2 outputs also get
a baseline-variance comparison. Per-frame SSIM, minimum/mean and bound logs are
retained, not converted into an upload/readability pass threshold.

Output frames **0/30/60/100/130/160** retain full PNGs plus header
`(128,64,2304,256)` and body `(128,320,2304,1088)` crops. Comparisons save native-size
side-by-sides and absolute RGB differences, with component-count/max/mean/RMS and
nonzero-component statistics. Input MP4/sample/crop bindings revalidate before
and after comparisons. Reports bind source/fixture/font/helper/browser, image,
Node/Remotion/encoder/tool identities, options, order, limits, media and comparison
artifact hashes. Outputs are local diagnostics, not bit-reproducibility claims.

`n8n_latency`, `ocr`, `human_phone_review` and `production_qualification` stay
**not_run**, overall status **unknown**, `upload_eligible:false`, and
`production_recommendation:null`. Human phone/OCR, production traffic/latency,
reference-episode and production-adoption qualification remain separate gates.
