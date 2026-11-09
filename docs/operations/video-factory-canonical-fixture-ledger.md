# E1h: disabled canonical fixture attachment ledger

This is **Python-only synthetic fixture storage**, not live delivery adoption.
There is no CLI argument, environment switch, real transport, credential access,
server/bridge/workflow endpoint or QC bypass. Use disposable offline job copies
only. Explicit `attachment_backend=CanonicalFixtureLedger()` (from
`video_factory.youtube_attachments`) additionally requires the existing paired
`attachment_transport` and `attachment_request` fixture injections to
`scripts/youtube-upload.upload_video`. Backend-only, unsupported backend, partial
injection and force refuse **before mkdir/job lease creation**. Nonfixture
transport/request provenance also refuses before path IO. The marker has no
settings, paths or live implementation; subclasses are not accepted.

`attachment_backend=None` retains E1f sidecar storage for paired injections.
All three omitted/None retain ordinary video behavior and network-free recorded-ID
discovery, including expired media; diagnostic history is not interpreted there.
The canonical backend never enters video insertion/resumption, OAuth or live
attachment logic. Fixture-only existing uploaded video/channel IDs, private media/
metadata/size bindings, current approved nonrealistic E1b/E1e context and explicitly
blocked shared upload QC remain mandatory. A real QC pass cannot admit fixtures.

## One narrowly owned namespace

Only `delivery.json.youtube.attachments.synthetic_fixture` is owned. Its exact
envelope fields are:

- `schema_version`: integer `1` (not boolean).
- `version`: `youtube-canonical-fixture-ledger-v1`.
- `mode` and `provenance`: `synthetic_fixture`.
- `live_verified`: literal `false`.
- `record`: the existing sealed E1f schema-1 record
  (`youtube-attachment-simulation-v1`, mode `synthetic_simulation`).

The contained record keeps independent thumbnail/caption attempts, exact artifact/
context/policy/source bindings, ordered events, acknowledgements, reconciliation
observations, fixed nonauthorizing flags and `record_digest`. The engine and E1e
receipt reducer are shared with sidecar mode, not duplicated or migrated.

Canonical mode creates **no sidecar** and refuses any existing E1f sidecar, even
partial/empty. Both fixture storage modes refuse foreign/null/empty/legacy
`youtube.attachments` shapes; only a missing container or the exact canonical
envelope is accepted by canonical mode. Sidecar mode refuses canonical state.
Unknown envelope fields, incomplete records, invalid seals/versions and stale
context/source/policy never trigger repair, deletion, reset or migration.

## Protected projection and exact-byte acknowledgement

The canonical record binds a domain-separated protected-ledger projection:
remove **only** `youtube.attachments.synthetic_fixture`, then prune its empty
`attachments` container. Every other root/YouTube/Telegram field, including
unknown fields, IDs, status, null session values and histories, remains bound and
is preserved as a JSON value on writes. Nonempty active sessions still refuse.
The projection digest uses an explicit `:protected-ledger` domain; the backend
binding also identifies `youtube-canonical-fixture-ledger-v1`. The record never
copies private ledger values, session history, errors or review prose into its
diagnostic data/summary. No raw fixture IDs/paths are returned in the summary.

An invocation tracks the **exact expected raw delivery bytes** separately from
the stable projection. Rechecks surround every callback and save. Immediately
before merging, reread and compare the private, regular, single-link ledger;
merge only the owned namespace, bound the **entire merged object** with E1e's
existing traversal/size/depth/container/string limits, precompute SHA-256/length
using `atomic_write_json`'s exact UTF-8/ensure-ascii/sorted-key serialization,
and recheck before writing. Private strict readback must equal both the exact
serialized hash/length and the bounded object **before adopting** a new expected
hash. Reformatting/raw whitespace, namespace/foreign-field substitutions,
lost writes and invalid permissions cannot be accepted as our acknowledgement.
Current context, sources and protected values are checked again afterward.

The shared uploader job lease serializes cooperating callers. These checks do
not provide a filesystem compare-and-swap, sandbox trusted callbacks, detect an
unobserved change-and-restore, or defend against hostile/privileged writers
ignoring the lease during an atomic-write syscall. A private changed record is
not authenticated by its hash. Deadlines are cooperative, not kernel/callback
preemption.

## Persistence and uncertainty

All requested kinds are durably pending before any preflight callback; each is
durably in-progress before its sole fixture mutation; a matching acknowledgement
must be durable/read back before success is returned. Failed/late callbacks,
crashes and uncertain writes retain the existing E1f refusal/replay rules. An
already durable write can accompany a refused return: preserve it, never blindly
retry a mutation. Source/context changes refuse rather than starting new history.
Explicit reconciliation persists a pending query before read-only observations;
original events/receipts remain, and historical caption-track conflicts never
become last-wins success. At most four queries per kind; never a second mutation
or video insertion. Thumbnail/caption kinds remain independent.

All results retain overall `unknown`, eight live checks `not_run`, and upload,
transmission, retry and video-insertion authorization false; envelope
`live_verified` remains false. Fixtures do not qualify live OAuth/grants/channel/
processing/disclosure/rights/authenticated operator/caption alignment/privacy/
production QC. No deployment, live mutation or broader runtime adoption is implied.

## Offline verification

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_canonical_attachment_ledger.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_youtube_attachment_state.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_youtube_delivery_state.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_video_factory_release.py'
```

Tests use actual synthetic preparation/review fixtures and actual canonical
writes, injected callbacks, crash/failure boundaries and concurrent uploader
calls. Four actual owned-child SIGKILL cases stop immediately after durable
pending, in-progress, acknowledgement or reconciliation-pending writes. Fresh
invocations refuse another mutation; explicit reconciliation preserves original
events, protected ledger values and any interrupted query without erasing it.
A real `python -S` child audit forbids network/process/credential reads
during simulation and checks SDK-free imports. Fixture media generation occurs
before that audited child. Release tests verify the immutable packaged marker,
uploader seam and source bindings; no live adapter or production clearance exists.
