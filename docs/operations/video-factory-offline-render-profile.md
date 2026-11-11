# G1b offline successful-frame capture profile

This opt-in **test-only**, synthetic fixture diagnostic changes no app, renderer,
dependency, cache or production default. Actual profiling is a separate parent
action **after full checks and review**; these unit tests do not run Chromium or
containers. No G1a twelve-cell benchmark rerun is required.

## Fixed recipe and explicit invocation

From the repository root, with existing Python/Node tooling and an already present
immutable rootless local image (never build, pull, install or download):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_render_profile.py --image sha256:<existing-local-image-id>
```

`AgentSkillsVideo`, unchanged `baseline_script.json`, source frames **120–299
inclusive** (180), PNG, concurrency **2**, scale **4/3**, 2560×1440, 30 fps,
SwiftShader, muted, **no encoding**. Four fresh sequential bundle/browser/container
workers: **one warmup, three measured**. Run no tests/other rendering concurrently
with an actual profile; the OS page cache is not flushed. `onStart` must report
180 frames, resolved concurrency2 and literal `parallelEncoding:false`.

## What the callback means

Only public pinned Remotion **4.0.424 `renderFrames`** is used, with fixed native
`outputDir:'/tmp/profile-capture'`, `imageSequencePattern:'source-[frame].[ext]'`
and `everyNthFrame:1`. **No `onFrameBuffer` is supplied.** The public declaration is
`render-frames.d.ts:58–96`; `onFrameUpdate(count, sourceFrame, milliseconds)` supplies
the third argument. The lower implementation starts `performance.now()` at
`render-frame-with-option-to-reject.js:19` and calls back at line153, after capture,
**native PNG file write** and asset bookkeeping. `screenshot-task.js:69` awaits
that write before returning; these v2 timings intentionally include it.
This is **successful-attempt elapsed wall time**, including seek/capture/native
write/bookkeeping, **not CPU attribution**, encoding, streaming throughput,
additive parallel time, or full
retry history. Pinned internal retries are not fully exposed by this API; no
zero-retry claim is made. There are no outer retries or fallback render paths.
Native `renderMedia.slowestFrames` is not used: its completion-gap/capped selector
does not supply the required observed-duration ranking.

The timing callback does only constant-time validation, counters and map insertion:
**no hashing, sorting, decode, IO, copying or Promise**. Exactly180 unique source
IDs120..299, output indices0..179 and completion
ordinals1..180 must join. Finite **0 ms is valid** (clock resolution); negatives,
nonfinite values and durations exceeding the capture API wall plus the declared
**1 ms rounding tolerance** refuse. Capture wall stops immediately after the API
resolves, **before browser close**; the browser must close **before any PNG hash**.
Postprocessing validates all180 file metadata/timing joins first, then reads and
hashes **one file at a time** and base64-selects only six. Files must be private,
regular, single-linked, exactly `source-120.png` through `source-299.png`,
**8 MiB/file / 768 MiB total spool**. Missing, extra, linked, unsafe, oversized,
changed or retry-duplicate timing observations refuse; no history is overwritten.
`get-frame-padded-index.js:14–22` uses actual source frame numbers padded to three
digits; `render-frames.js:94` selects actual-frames for everyNthFrame1.
Node-child wall and RSS include that postprocessing/close; host transport wall is
separate. Unchanged Linux wait4 scope is largest accounted individual/terminated,
waited descendant highwater, **not simultaneous tree RSS or cgroup peak**.

A **50 ms cooperative watchdog outside the callback** checks logical and allocated
spool bytes against768MiB, file count/type/links/per-file limits, actual tmpfs
capacity ≤1GiB and at least16MiB free. It cancels native capture and records a
bounded numeric frame/count/bytes/reason refusal. This is not an instantaneous
768MiB filesystem quota: concurrent native writes/poll scheduling can overshoot
the guard before cancellation. The unchanged **hard1GiB tmpfs** bounds physical
storage and can itself fill; no disk spill, quota increase or guarantee of success
is implied. Native writes, monitoring IO, memory pressure and page cache can affect
observations; never compare these timings directly with G1a encoded throughput or
attribute their ranking causally to a scene/effect.

All180 source-sorted records/hashes are retained. Only source frames
**120/150/180/220/250/280** are returned as PNG payloads/saved and independently
probed/full-decoded: **six, not all180**, per run. All180 native file hashes are
observations of the bounded spool, not independent decode evidence or a host
archive of all frames. The container tmpfs is ephemeral under unchanged owned-CID
cleanup; only six PNGs, records, receipts and capped diagnostics cross to the host.

Measured reports rank the **true observed top10**, duration descending then source
frame ascending, and describe per-frame three-observation values/median/range,
section membership, and top10 repeat membership **out of three**. Warmup never
enters those statistics. Executing the actual TS `normalizeSections` declaration
and `resolveRenderTiming` in an isolated VM proves code **[90,198)** and diagram
**[198,307)**: the sample contains **78 code / 102 diagram** frames. No global
require hooks or runtime monkeypatches are installed. These are descriptions of
this small fixture, not evidence of a general production bottleneck or optimization.

## Binding, isolation and retained failures

Strict **`render-capture-profile-v2`** is separate from v1 and G1a's MP4/color protocol.
V1's 64MiB all-buffer retention is withdrawn: the parent's four-frame diagnostic
observed ~3.317MB per PNG, projecting ~569MiB/180. The original ambiguous failed
attempt and diagnostic remain preserved, excluded from measurements. No automatic
retry or relabeling; v2 requires a fresh explicitly authorized parent run.
The runner reuses unchanged G1a source freeze/hash/read/guards, local bounded pipes,
CID-owned cleanup and provisional-to-atomic publication helpers. Its container
command changes **only the exact final worker entry**. Same pullnever/networknone,
httpproxyfalse/read-only/non-root UID1000/userns-host/capdrop/no-new-privileges,
**3CPU / 4GiB RAM+swap cap / 512PIDs / 1GiB tmpfs**, no writable host mounts,
services, ports, sockets or credentials. Same120s worker/1800s shared/10s owned
cleanup, initial7GiB/maintained5GiB free space, 1GiB retained-output cap, 64KiB log
streams; capture envelope is72MiB (six at-most8MiB PNGs plus base64/records).
Failure logs retain only capped prefixes privately; no automatic cleanup/retry.
The supervisor reads bounded `memory.events` and optional `memory.peak` immediately
before/after Node, **including timeout/nonzero/SIGKILL failure**. Reports retain
known/unknown snapshots, reconstructed deltas and cumulative cgroup peak, which
includes other processes/tmpfs and is not Node-only or simultaneous-tree RSS.
Positive OOM-kill deltas refuse success; unknown/reset deltas cannot exonerate a
positive observed after-counter. Unchanged known historical counters are not new
kills. Guard cancellation, bounded process guards, nonzero exits and **unknown
SIGKILL** have distinct failure reasons. A counter increment observes a cgroup
event, **never proves Node was its OOM victim**; missing counters remain unknown.

Freeze current fixture, complete source/fonts/config, new and old helpers, plus:

- `render-frames.d.ts`
- `render-frames.js`
- `render-frame-with-option-to-reject.js`
- `render-frame-and-retry-target-close.js`
- `get-frame-padded-index.js`
- `screenshot-task.js`

Evidence comes from the local pinned installation and must match actual installed
image bytes before capture; it is rehashed after Node wait4. **Never overlay
node_modules.** Installed package/lock manifests, all four Remotion components,
Linux x64 glibc compositor path, Node24 and Chrome144.0.7559.20 binary hash are
checked. Browser downloads throw; helper bundle caching is explicitly disabled;
Node receives only PATH/HOME/LANG (no inherited credentials or OpenMP variables
that poison nproc concurrency detection).

Original/frozen sources and output budgets are rechecked throughout. Saved PNG and
receipt bytes, decoder binary hashes and sources are checked again while validating
the provisional report immediately before atomic publication. Old artifacts and
failed/provisional attempts persist, including uncertain failures; never relabel
them as measurements. This is a cooperating-writer pre-rename snapshot, not a
post-return attestation, hostile-filesystem CAS or power-loss qualification.

Reports live under private `/tmp/opencode/render-profile-*`; ephemeral local
measurements/hashes are not signatures or independent attestation. Overall remains
**unknown**, n8n latency/OCR/human phone/production qualification **not_run**,
`upload_eligible:false`, production recommendation **null**. No upload, provider,
live service, human approval or production readiness is authorized or inferred.

## Focused offline verification

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_render_profile.py' -v
```

Injected protocol/timing/size/duration/tie/section/source/guard tests, actual TS
timing/naming proof, real tiny/sparse/link-file spool tests, cooperative watchdog,
counter known/unknown/delta/OOM/failure classification, VM-stubbed Node API/timer/
close-before-hash/cache/download contracts, audited stdlib child and late
publication/source/receipt refusals do not start a browser/container.
## Recorded offline experiment — 2026-11-11

Protocolv2 completed four sequential fresh workers (one excluded warmup, three
measured), without concurrent tests. Parent revalidation passed current/frozen
sources, six installed API-byte bindings, all720 timing/hash observations, receipts,
24 saved PNG geometry/full decodes, resource checks, independently reconstructed
top10s/repeat membership and warmup exclusion. All180 PNG hashes matched across
runs; that is not independent decoding of the unsaved174 frames/run.

- Image: `sha256:981bc8b117c2e757b652bb36d77727fa1a9df938a3842e24f58c5755c28c2079`.
- Raw report: `/tmp/opencode/render-profile-tc2reqdn/report.json`, approximately
  74.015MiB retained local artifacts, **ephemeral**, not committed media.
- Report SHA256: `75c71170c0989b882f8ac467c6a930beaf63e7de4d16febf8fb60db24cc6471f`.
- Frozen sources SHA256: `97cea4f1727da07a3a818b9ceb487ae8a71e1cc87671712169103a9d04e9d262`.
- Supervisor CPython3.11.15; Node24.22.2; all four Remotion components4.0.424;
  Chrome144.0.7559.20, binarySHA256
  `6f9b88d3931232ce29ab23ee1641567e31d0649a8b8acebfad58341de64f0355`.
- Unchanged3CPU/4GiB/512PIDs/1GiBtmpfs; each spool held586,078,333 logical bytes
  (558.928MiB),586,362,880 allocated bytes. All four cgroup event deltas were zero,
  including `oom`/`oom_kill`; this says nothing about the earlier failed v1 attempt.
- Verification: **1,212 locked tests/no skips**,98 focused tests (40G1b/58G1a),
  typecheck/dependencies/memory pass; independent scoped v2 source review PASS
  (inspection only). Parent separately verified G1a helper/test bytes equal3beb11b.

Times are seconds, rounded to three decimals. RSS is the **largest accounted
individual wait4 highwater in KiB**, not simultaneous process-tree memory. Cgroup
peak includes all cgroup processes/tmpfs over that fresh worker's lifetime, not
only the timed API. Three values do not establish confidence intervals or a trend.

| Worker | Capture API wall | Node-child wall | Individual highwater KiB | Cgroup peak bytes | Code/diagram top10 counts |
|---|---:|---:|---:|---:|---:|
| Warmup (excluded) | 22.926 | 26.701 | 814,492 | 1,679,192,064 | excluded |
| Measured1 | 22.867 | 26.642 | 839,408 | 1,720,496,128 | 9 / 1 |
| Measured2 | 21.839 | 25.439 | 850,236 | 1,710,018,560 | 8 / 2 |
| Measured3 | 20.664 | 24.122 | 798,528 | 1,712,988,160 | 9 / 1 |

Measured median capture wall **21.839s** (range20.664–22.867); Node-child wall
25.439s (24.122–26.642), individual highwater839,408KiB (798,528–850,236),
host container/transport wall25.838s (24.533–27.155). Native PNG writes and the
observer recipe are included as described above; **not comparable with G1a's
streaming encoded throughput**.

Observed measured top10 source-frame IDs, in descending successful-attempt time:

| Run | Source-frame IDs |
|---|---|
| 1 | 120,197,199,135,190,189,195,193,194,175 |
| 2 | 190,200,121,120,191,193,197,192,124,202 |
| 3 | 121,200,192,193,168,158,196,186,148,197 |

Frames **193 and197** (code, output indices73/77) appeared in **3/3** top10s.
Their successful-attempt milliseconds were respectively359.510/362.151/321.055
(median359.510) and425.542/361.103/303.545 (median361.103).
Frames120/121/190/192/200 appeared in2/3; all other listed IDs in1/3.
This ranks observed wall-time attempts, not a causal code-scene/effect bottleneck.
Only78code/102diagram frames from one synthetic fixture were sampled.

The failed v1 attempt and tiny size diagnostic are excluded, not combined or
relabeled. No effect simplification, cache trial or production setting change was
made. Whole episodes, real n8n latency, CPU attribution, complete retry history,
human phone/OCR/reference/production adoption remain unqualified; overall unknown,
all qualification checks not_run, uploadfalse and recommendationnull remain.
