# G1c: offline completed-bundle output trial

Test-only; **no production cache or runtime/default change**. G1a/G1b remain
unchanged. The parent session owns full-suite/typecheck/review and the actual
image trial. This guide records the runnable protocol and offline trial
observations, **not a production cache recommendation**.

## Explicit invocation (parent/operator only)

From the repository root, with no competing test/render jobs:

```sh
python3 tests/run_render_bundle_cache.py --image sha256:981bc8b117c2e757b652bb36d77727fa1a9df938a3842e24f58c5755c28c2079
```

Only an existing local immutable image is admitted; no build, pull, install,
network/provider access or live service/job lookup. Outputs remain in a private
fresh `/tmp/opencode/render-bundle-cache-*` directory. Failed attempts and
provisional reports are preserved; no outer retries, eviction, repair or adoption.
The cache itself exists only in each worker's private tmpfs and is not imported
from or exported to a reusable host cache. Report manifests retain its receipts.

## Protocol and proof

Three fresh sequential isolated workers: excluded warmup, then two observations.
Each performs cold compile → same-key hit → uncached control → inert imported
source-comment miss → stable-public A → stable-public B → fresh job A/B views.
The sole counted wrapper calls the actual pinned `bundle` function on misses and
control; cumulative counts are **1,1,2,3,4,5,5,5**. Timing alone never proves a hit.
Compile, lookup/validation and view-copy times are separate; the Node wait4
wall/RSS and host container/transport walls have separate scopes. Linux wait4 RSS
is largest accounted individual highwater, **not simultaneous tree RSS**.
Compile timing covers the native bundle call, not output admission/publication.
Lookup timing covers store/entry validation on a hit, but excludes the common
source/public/identity checks before and after lookup. View-copy timing includes
copy/hash/inventory, not browser rendering. None is total production cache latency.

Domain-separated keys bind logical source/font/config/package/raw-lock inventory,
entry/recipe and adapter/evidence bytes, immutable image, actual installed Node,
platform, four Remotion packages and browser metadata/binary hash, and exact
stable-public path/size/content declarations. Changed lock/browser inputs produce
different keys but **refuse installed identity admission before bundle/render**;
they do not pretend changed dependencies or a changed browser executed.

Browser binary admission is a separate **input-only256MiB cap**, not the ordinary
128MiB installed-tool reader or any bundle/output allowance. The pinned input was
observed as **205,610,048bytes** in a read-only admission probe; that is not a cache
measurement. Both Node and the independent post-wait4 worker SHA256 the actual
installed binary using **64KiB reads**, a shared per-hash **5s deadline**, regular/
single-link admission and before/after descriptor plus pathname stat checks.
Growth, replacement, metadata drift, oversize or late completion refuse. Neither
reader allocates the whole browser; both hashes must exactly equal current
browser metadata. The worker's size/hash receipt is retained and validated in
the strict report protocol. G1a's generic installed reader remains unchanged.

The original warmup failed admission before publication and has no measurements;
its failure and the admission probe remain preserved. Changed helper/source
bindings require a fresh separately approved trial, not relabeling that attempt.

Pinned bundler4.0.424 `bundle.js` publicDir truthiness fallback and copy-dir
symlink forwarding are frozen and compared against the installed image, together
with declarations/Webpack/read-recursively evidence. The still/selection/browser/
cancel API declaration and implementation bytes are also frozen and independently
compared before and after Node. Every bundle explicitly
uses an existing admitted publicDir and `enableCaching:false`. Baseline publicDir
is empty; only exact synthetic stable A/B text declarations are admitted. Private
project/public generated A/B traps must never enter the completed output.
Source-imported fonts stay in the source inventory; no real project public/job
data is scanned or copied. Each private frozen source snapshot has one checked
node_modules link to the installed tree, never a dependency overlay/install.

Only completed bounded regular single-link output is atomically renamed from an
exclusive pending entry. Every published key is validated before hits or misses,
including unrelated keys; partial/corrupt entries cannot be ignored. Completed
directories/files require exact0500/0400 modes, so permission-only unsealing
refuses without repair. Hits rehash every output file before and after use.
The trusted compiler's fresh private pending output
is type/link/owner/size checked and tightened to0700/0600 first: pinned copyFile
preserves installed favicon/WASM source modes. This never repairs or adopts an
existing cache/input. Foreign, corrupt, linked, incomplete or undeclared
assets refuse without overwrite. Fresh views are byte-copies, not hardlinks,
with only exact declared synthetic generated A/B diagrams overlaid. Props must
equal the baseline or precisely the one diagram-asset variant. Audio, remote,
file/data/evidence additions, extra staticFile references and stale A-in-B refuse.
Cache, public, props and view declarations are revalidated around rendering.

Cold/hit/control each render source **120,150,180,220,250,280** as PNG stills,
scale4/3 (2560×1440). Each comparison case has a fresh browser; no warm browser
crosses cold/hit/control or generated A/B. Exact PNG hashes/bytes must match
baseline comparisons. A/B each render frame250 and must differ; stale-A props
are independently rejected. The parent transports and fully decodes exactly
these **20 PNGs/worker, 60 total**, with explicit case/hash coverage. This is not
all180-frame decode, encoded-media parity, human/OCR approval or live latency.

## Unchanged resource and publication gates

- Reuses G1a source freeze/hash, isolation command (only final worker entry
  replaced), bounded wait4, owned-CID cleanup, capacity guards and atomic report
  publication; reuses G1b cgroup telemetry and PNG geometry/full-decode checks.
- Rootless/non-root UID1000, read-only rootfs/handoff, networknone, no capabilities,
  credential/socket/host-writable mounts; **3CPU/4GiB/512PIDs/1GiBtmpfs**.
- **120s worker/1800s shared/10s cleanup; initial7GiB/maintained5GiB disk**.
- File32MiB/entry64MiB/cache256MiB/workspace768MiB; max4096 inventory entries,
  depth16; PNG8MiB/transport64MiB/envelope96MiB. 50ms cooperative watchdog,
  16MiB minimum tmpfs free; positive OOM-kill observations refuse. The watchdog
  cannot preempt blocked filesystem syscalls or synchronous compilation; outer
  bounded supervisor/cgroup limits remain the hard boundary. No quota expansion.
- Current source/evidence/receipt/PNG/decoder hashes are checked again around a
  provisional report, then the unchanged G1a final atomic publication primitive.
  A pre-rename validated snapshot is not post-return attestation or crash-proof
  durability. Late publication-check failures leave no success report.
- Failure diagnostics retain only allowlisted check reasons or IO enums. A tiny
  typed Node refusal may appear in a private failed-process prefix; arbitrary API
  exception text, paths, stderr and successful PNG/base64 payloads are omitted.
  Worker/host failure projections revalidate these fields rather than forwarding
  an unfiltered child envelope. Unknown failures retain a generic refusal enum.

Hashes are not signatures. This is trusted fixture/code and cooperating-path
isolation, not protection against hostile same-UID writers. Two observations and
within-worker Node/OS warmth do not establish production speedup or general
cache/per-job security. Overall stays **unknown**, qualification checks
**not_run**, uploads **false**, recommendation **null**. Production caching,
effect simplification, human/reference/live qualification and adoption are
separate approval gates.

Focused offline verification (no browser/container/network):

```sh
python3 -B -m unittest discover -s tests -p 'test_render_bundle_cache.py'
node --check tests/render_bundle_cache.cjs
```

## Recorded offline experiment — 2026-11-12

`render-bundle-cache-v1` completed three sequential fresh workers (one excluded
warmup, two measured observations) with no competing verification jobs. Parent
revalidation passed current/frozen sources, bundler/renderer installed API
evidence, streaming browser binary size/hash receipts, four published entry
manifests per worker, call-count progressions, lock/browser invalidation
refusals, stale-A rejection, receipts and **60 independently probed/full-decoded
2560×1440 PNG stills** (20 per worker). All 20 PNG hashes matched identically
across all three workers; `cold`, `hit` and `control` matched byte-for-byte at
source frames **120, 150, 180, 220, 250, 280**, and `job-A-250`
(`ff150c3c200da29b80c34d93758a3fd74daa74167e1f385a837dc8fc9684b201`,
2,397,403 bytes) differed from `job-B-250`
(`44ffbfe24d4e776a84f37fd9413768cdc302a9514d6787e047e384e453ab04e6`,
2,397,678 bytes).

- Image: `sha256:981bc8b117c2e757b652bb36d77727fa1a9df938a3842e24f58c5755c28c2079`.
- Raw report: `/tmp/opencode/render-bundle-cache-tjhe0ey_/report.json`,
  approximately 180.002 MiB (`188,745,955` bytes) retained local artifacts,
  **ephemeral**, not committed media.
- Report SHA256: `87a031d8cad37630b57067d625ebc75d332ed8dfdc463ccda9b58390d07bdfc6`.
- Frozen sources SHA256: `874b6a16babc9502b931a36e765d5a791ec9575d0e87527d2bdcb51d73e6a6e5`.
- Supervisor CPython 3.11.15; Node `v24.22.2`; all four Remotion components
  `4.0.424`; Chrome `144.0.7559.20`, binary SHA256
  `6f9b88d3931232ce29ab23ee1641567e31d0649a8b8acebfad58341de64f0355`
  (`205,610,048` bytes verified via 64 KiB streaming reads).
- Host diagnostic decoder tools: FFmpeg/ffprobe `8.0.1-3ubuntu2`
  (`bdf6aabffdba7411edff8d36c389d695257fcdf823d196020176e117612862f6` /
  `a6dac1e9e8631e04075d06854cc4069308aec279bb04683b4a0bca5e4f54b2fe`).
- Unchanged 3 CPU / 4 GiB / 512 PIDs / 1 GiB tmpfs; each worker published four
  sealed entries totaling `59,640,190` bytes (`56.877 MiB`: `14,909,970`,
  `14,910,012`, `14,910,104`, `14,910,104` bytes) and transported `62,283,403`
  PNG bytes (`59.398 MiB`). All cgroup event deltas were zero across all three
  workers (`oom: 0`, `oom_kill: 0`).
- Verification: **1,253 locked tests/no skips**, 139 rendering tests (41 G1c /
  40 G1b / 58 G1a), Node 24 typecheck, 49-package compatibility and memory
  checks pass; independent scoped source/browser-binding/redaction reviews PASS
  (inspection only). G1a/G1b helpers and tests remain unchanged.

| Worker | Node-child wall (s) | Host container/transport wall (s) | Individual wait4 highwater KiB | Cgroup peak bytes | Bundle calls |
|---|---:|---:|---:|---:|---:|
| Warmup (excluded) | 22.847 | 24.270 | 1,041,108 | 1,719,939,072 | 5 |
| Measured 1 | 20.663 | 21.889 | 1,163,976 | 1,534,590,976 | 5 |
| Measured 2 | 20.654 | 21.809 | 1,085,964 | 1,451,917,312 | 5 |

Two-observation measured case timings (seconds, rounded to three decimals;
compile, lookup/validation and view-copy have separate scopes as defined above):

| Case | Hit | Calls (`before→after`) | Compile values (median) | Lookup/validation values (median) | View-copy values (median) |
|---|---|---|---:|---:|---:|
| `cold` | false | `0→1` | `2.480, 2.493` (**2.486**) | `0.000, 0.000` (0.000) | `0.038, 0.023` (0.030) |
| `hit` | true | `1→1` | `0.000, 0.000` (0.000) | `0.010, 0.011` (**0.011**) | `0.021, 0.025` (0.023) |
| `control` | false | `1→2` | `1.972, 1.870` (**1.921**) | `0.000, 0.000` (0.000) | `0.020, 0.019` (0.019) |
| `source-miss` | false | `2→3` | `1.947, 1.941` (**1.944**) | `0.000, 0.000` (0.000) | `0.021, 0.016` (0.018) |
| `public-A` | false | `3→4` | `1.861, 1.823` (**1.842**) | `0.000, 0.000` (0.000) | `0.022, 0.042` (0.032) |
| `public-B` | false | `4→5` | `1.808, 1.845` (**1.827**) | `0.000, 0.000` (0.000) | `0.030, 0.017` (0.023) |
| `job-A` | true | `5→5` | `0.000, 0.000` (0.000) | `0.034, 0.038` (**0.036**) | `0.022, 0.017` (0.020) |
| `job-B` | true | `5→5` | `0.000, 0.000` (0.000) | `0.037, 0.045` (**0.041**) | `0.025, 0.017` (0.021) |

The earlier failed warmup attempt (128 MiB reader cap vs 205.610 MB browser)
and read-only admission probe remain excluded. No production bundle cache,
runtime setting or effect simplification was adopted; overall status remains
`unknown`, all qualification checks `not_run`, `upload_eligible: false` and
`production_recommendation: null`.
