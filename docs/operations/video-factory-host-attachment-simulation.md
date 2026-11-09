# E1f: disabled host attachment simulation

The sidecar/default contract below remains E1f. E1h adds a separate explicit
Python-only canonical fixture storage marker using the **same engine**, documented
in [canonical fixture ledger](video-factory-canonical-fixture-ledger.md). It is
not selected by default and does not supply a live adapter.

This is an **injected mock protocol test**, not a YouTube client or live delivery
feature. There is no real transport implementation, parser option, environment
switch, bridge/workflow integration or credential access. Normal `upload_video`
calls, including recorded-ID discovery after expiration, retain their existing
behavior. Both optional keyword arguments absent/`None` select that exact branch.

Explicit `attachment_transport` **and** `attachment_request` select only
`video_factory.youtube_attachments.simulate_attachments_locked` under the existing
uploader job lease, before video logic. Partial injection and force refuse;
before any directory/lease creation, a shared read-only validator requires an
existing safely named job directory, no traversal/symlink ancestors, and safe
`.locks`/lock paths (existing locks must be single-link regular files).
Active sessions, absent/nonfixture IDs, unbound ledger media/size/metadata,
nonprivate or nonuploaded ledger state also refuse. No simulation path can
initialize/resume/reinsert video or modify `delivery.json`/Telegram/video status.
The module requires the caller's lease; it never nests E1a/E1b/E1e public locks.

## Injection contract

Use only disposable offline job copies and trusted mock code. The injected object
must declare `provenance = "synthetic_fixture"` and provide these synchronous
methods (all receive keyword-only `deadline`, a monotonic cooperative deadline):

- `preflight(packet, *, deadline)` returns the exact supplied E1e packet.
- `set_thumbnail(target, *, deadline)` and `insert_caption(target, *, deadline)`
  return synthetic observation receipts. No bytes, local paths or tokens are
  supplied; callbacks cannot attach real artifacts using this interface.
- `reconcile(kind, target, *, deadline)` returns observations only; it must never
  mutate/retry/insert. It is called solely for explicit reconciliation requests.

The exact request object has `schema_version:1`,
`provenance:"synthetic_fixture"`, `operation:"simulate"|"reconcile"`,
`expected_revision` (exact current E1b revision),
`fixture_qc:"explicit_blocked_fixture"`, nonempty unique `kinds` from
`["thumbnail","caption"]`, and `packet`. The packet is the strict E1e schema,
bound to the **approved current** review context, with empty thumbnail/caption
attempt lists and ledger-matching fixture video/channel/media/metadata identity.
All twelve declared/simulated gates must be yes/pass before mock mutation.

Shared upload QC is independently observed via E1e. Only the explicit
`explicit_blocked_fixture` injection may exercise blocked QC. A real/shared QC
pass is **rejected**, never converted into live admission. Current known
disclosure and nonrealistic approved intent are required; self-declared E1b intent
does not establish authenticated operator or production approval.

Targets contain fixture video/channel IDs, media/metadata/artifact hashes,
`provenance`, and `context_sha256`. Observation receipts have exactly
`provenance:"synthetic_fixture"`, `context_sha256`,
`outcome:"match"|"absent"|"ambiguous"`, and `observations`. Observations use
E1e's exact target identity/hash schema; captions additionally need one unique
`fixture-track-*` ID for a match. Missing, mismatched, multiple, null-track,
malformed, pending, exceptional or late results never acknowledge success.

## Durable diagnostic state, not a canonical ledger

Only private `youtube_attachment_simulation.json` is persisted (normal shared
lease files and atomic-write temporary files are implementation overhead).
Bounded sealed schema 1 includes explicit synthetic mode/provenance, fixed
non-authorizing flags, current E1e context and exact ledger-byte binding, policy,
module/uploader/shared-QC source hashes, independent attempt IDs/artifact hashes/
UTC creation times, ordered events, acknowledgements and reconciliation history.
It never copies ledger contents, session URIs, errors, credentials or review prose.
Returned summaries contain hashes/enums only, not fixture IDs or local paths.

All requested kinds become durable `pending` **before any preflight callback**;
each becomes durable `in_progress` before its sole mock mutation. Exact matching
acknowledgement is durable before return, including caption track observation.
Other valid observations remain retained as uncertain evidence. Rechecks surround
every callback and save, including after durable acknowledgement: current review,
media, metadata, thumbnail, SRT, policy, sources and **exact ledger bytes** must
still match. Canonical ledger bytes are never rewritten.

Each kind has at most one mutation attempt, even after acknowledgement/failure.
Pending/interrupted/uncertain/corrupt histories block replay, including changed
revision/context; nothing is silently cleaned, reset or repaired. A save failure
may have durable bytes despite refusal; preserve and inspect them, never blindly
retry. Explicit reconciliation appends a durable pending query then bounded
observations without altering original attempt events. Only exact matches can
resolve uncertainty. Absence/conflicts/duplicate tracks remain unresolved;
historical conflicting tracks are never overwritten by a later apparent match.
Reconciliation never authorizes mutation/reinsertion. At most four queries per
kind are retained; interrupted queries remain visible/unresolved.

Requests, responses and stored records use E1e's deadline-checked **plain JSON
traversal before serialization**: 32 KiB, depth 12, 4096 nodes, 64 container items,
256 characters per string and bounded integers. Strict reads reject duplicate
keys/nonfinite JSON, symlinks, nonregular/multiply-linked/public sidecars and
unsafe paths; the ledger must also be a private single-link regular file. These
checks reject canonical-ledger aliases before content reads/overwrites. The
60-second deadline can be shortened by `timeout_secs`; blocked callbacks/kernel
IO cannot be preempted, so late results refuse after return. Mock implementations
are trusted test code, **not sandboxed**; provenance strings/seals are not hostile
writer protection or independently authenticated evidence.

Every result/state keeps overall `status:"unknown"`, eight live checks `not_run`,
and upload/transmission/retry/video-insertion authorization false. Fixtures do not
qualify grants, channel/processing/custom thumbnails, disclosure, rights, operator,
caption alignment, privacy, production QC or live delivery. No live adoption is
authorized by this feature.

## Verification

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_youtube_attachment_state.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_youtube_delivery_state.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_video_factory_release.py'
```

The attachment suite uses actual synthetic local media/preparation/review
fixtures and injected callbacks. Its actual `python -S` uploader run installs
audit hooks forbidding network/process operations and checks SDK-free imports;
fixture generation happens before that audited run, never inside simulation.
