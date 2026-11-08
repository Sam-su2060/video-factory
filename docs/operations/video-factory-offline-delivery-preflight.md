# E1e: offline delivery preflight / synthetic reconciliation

This opt-in **protocol demonstration is not a delivery client**. It makes no
network/provider/OAuth calls, writes no preflight sidecars, and never opens
`delivery.json` (including a FIFO). It does not alter uploader, review, attachments,
QC, workflow, bridge, runtime selection or grant configuration. Existing shared
lease files may be created by the normal E1b lease implementation.

```sh
python3 -S scripts/preflight_video_delivery.py context \
  --job-dir /offline/job_fixture --expected-revision EXACT_CURRENT_E1B_SHA256
python3 -S scripts/preflight_video_delivery.py evaluate \
  --job-dir /offline/job_fixture --expected-revision EXACT_CURRENT_E1B_SHA256 \
  --packet /offline/synthetic-packet.json
```

Both commands call `review._current` under `review._lease`, require the exact
expected revision, and recompute/recheck before returning. Context SHA-256 binds
exact review-pointer bytes (including same-revision decisions), attachment/current
media, canonical private metadata, thumbnail, timeline SRT, policy,
qualification registry, module and CLI sources. E1a/E1b transitively revalidate
their input/source/policy/history bindings. Disclosure and its private reason
remain bound through the review revision/pointer; no separate disclosure/reason
fingerprint is emitted. Only decision/realism enums are projected. It is not a signature or protection
against a privileged concurrent writer. No actor, reason, notes, metadata text,
paths, raw IDs or QC error prose is returned: only fixed flags, hashes and enums.

The actual shared `require_upload_qc` gate is observed **separately** as `blocked`
or `observed_pass`, with a hash of any successful observation. Synthetic QC claims
cannot fabricate a real pass. The production registry is unchanged/empty; this
tool does not produce qualifying evidence. Even a genuinely observed gate return
would not authorize an action here. Context changes invalidate existing packets.

## Strict schema 1 packet

`tests/fixtures/video_factory/delivery_preflight_synthetic.json` is a complete
synthetic template. Its zero hashes deliberately cannot match a real context.
Tests bind it to disposable fixtures, not live jobs or remote IDs.

- Exact keys: `schema_version:1` (not boolean), `provenance:synthetic_fixture`,
  `context_sha256`, `declared_gates`, `simulated_gates`, `video`,
  `thumbnail_attempts`, `caption_attempts`. Unknown/missing keys refuse.
- Both gate maps require exactly OAuth, video/thumbnail/caption grants, channel,
  custom-thumbnail eligibility, processing, disclosure, QC, rights, operator and
  production (`GATES` in the module). Declarations are `yes|no|unknown`; simulated
  observations are `pass|fail|unknown`. Only yes/pass is `simulated_pass`.
  Yes/fail and no/pass are `simulated_conflict`; other no or fail cases are
  `simulated_fail`; all other combinations stay `simulated_unknown`.
- `video` contains fixture-only `video_id`, `channel_id`, and exact current
  `media_sha256`/`metadata_sha256`. IDs use `fixture-video-*`, `fixture-channel-*`,
  `fixture-attempt-*`, `fixture-track-*`, with a lowercase letter then up to 31
  lowercase letters/digits/hyphens; platform-shaped IDs/URLs are refused.
- Independent thumbnail/caption attempt lists (at most 16 each) retain supplied
  order/history. Each attempt has `attempt_id`, `artifact_sha256`, `events`,
  `reconciliation`. IDs are unique across both lists. Events are exact objects
  `{sequence:1,state:pending}`, then `2/in_progress`, then optionally
  `3/acknowledged|failed|uncertain`. Prefixes are allowed; replay, skipped/reordered
  sequences, duplicate events, post-terminal events and unknown keys refuse.
- Reconciliation has `outcome:match|absent|ambiguous`, `observations` (at most 4).
  Every observation contains exact video fields plus `artifact_sha256`; captions
  also require `track_id` (null remains unresolved). Only one exact match with a
  unique fixture-track ID for captions can demonstrate acknowledgement. Missing,
  mismatched, duplicate or conflicting observations never imply success. Absence
  requires zero observations and never authorizes insertion/retry.
- **Full history**, not last-wins: any earlier pending/in-progress/uncertain/
  acknowledged or unreconciled attempt makes later apparent success explicitly
  ambiguous. Multiple active attempts remain ambiguous. Conflicting track IDs
  across same-video/current-artifact observations remain ambiguous, including
  observations in failed/absent histories. Failed/absent history is retained, not
  erased; a later supplied acknowledgement is only another synthetic observation.

Outputs retain every supplied attempt as hashes plus ordered event enums; raw
fixture IDs/observations are not echoed. Input packets, originals and existing
histories are never rewritten. There are no instructions to act and no automatic
retry, repair, insertion, attachment or delivery operation.

All outputs keep the eight live checks `not_run`, overall `status:unknown`, and
`upload_eligible`, `transmission_authorized`, `retry_authorized`,
`video_insertion_authorized` **false**. Even all-pass is explicitly
`mode:synthetic_simulation`, `simulation_status:simulated_pass`, never live success.
Declared rights/disclosure/operator/production claims are not authentication,
clearance, verification or permission.

## Bounds / refusal

Packets are strict duplicate-key/nonfinite-free JSON objects, at most 32 KiB.
Before whole-object serialization, in-memory inputs are copied by a deadline-
checked traversal: at most 12 levels, 4096 nodes (including keys), 64 items per
container, 256 characters per string/key, and 64-bit-magnitude integers. Only
plain dict/list/string/integer/boolean/null values are accepted. Exact escaped
ASCII JSON size is charged during traversal, refusing oversized aggregate inputs
before invoking the encoder; bounded encoding is deadline-checked too.

Reads reject symlinks, traversal, nonregular files and mutation. Packet files
must have exactly one hard link, checked by stat **before any packet content
read** and again before the final byte recheck. This conservatively rejects all
multiply-linked packets, including hardlink aliases of `delivery.json`, without
reading or opening ledger content. The literal ledger basename is also forbidden.
This is a cooperating-writer boundary: the shared lease coordinates job writers,
and external packet paths/link topology must remain stable during validation.
Pre-read stat checks do not defend against an uncooperative writer swapping paths
or links between stat and open; no hostile-writer filesystem isolation is claimed.
Both operations
share one nonblocking job lease, with a cooperative maximum 60-second deadline
(`--timeout` can shorten it). Existing E1a/E1b input/history caps still apply.
Kernel disk syscalls and the existing shared QC call are not claimed preemptible;
deadline checks before/after them refuse late acknowledgements. Invalid CLI input
produces fixed private errors, not echoed paths/arguments or exception details.

## OAuth scope distinction — documentation only

Authoritative YouTube Data API references:

- [captions.insert](https://developers.google.com/youtube/v3/docs/captions/insert):
  `https://www.googleapis.com/auth/youtube.force-ssl` or
  `https://www.googleapis.com/auth/youtubepartner`.
- [thumbnails.set](https://developers.google.com/youtube/v3/docs/thumbnails/set):
  additionally accepts `https://www.googleapis.com/auth/youtube.upload` and
  `https://www.googleapis.com/auth/youtube` (along with force-ssl/partner).

Thus an upload-only grant is not evidence of caption insertion permission.
The distinct synthetic grant fields merely demonstrate that boundary; **no scope
parser, OAuth flow, credential inspection, reauthorization or grant activation is
implemented**. Real channel/thumbnail eligibility, processing, attachment success,
rights, operator review and production qualification remain separate approvals.

## Targeted verification

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_delivery_preflight.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_video_factory_release.py'
```

Fixtures prove protocol/refusal/binding behavior, not live API, grant, caption,
thumbnail, privacy, human review, production or end-to-end delivery qualification.
