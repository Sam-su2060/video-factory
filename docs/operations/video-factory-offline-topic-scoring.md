# F1b — offline synthetic metadata coverage

This is an advisory, stdlib-only reader of the existing F1a fixture ledger, not
a collector, editorial scorer, reservation, approved watchlist or generator.
No runtime, server, workflow, provider, job or delivery integration is added.
All `topic_ledger.fixed()` verification/action flags remain unchanged: declarations
are unverified and live collection/generation/upload/transmission/schedule/publish
are false. `qualification` is `not_run`, `prediction` is `advisory` and
`autoeligibility` is `not_evaluated`, including a score of 30.

## Explicit invocation

Use an existing valid private F1a store under its unchanged safe-ancestor policy:

```bash
python3 -S scripts/scout_topics.py rank --store "$private_parent/ledger" \
  --as-of 2026-11-09T12:00:00Z
```

Python API: `topic_scoring.rank_topics(store, *, as_of, timeout=60)`. The caller
must supply a real calendar UTC second in exact `YYYY-MM-DDTHH:MM:SSZ` form.
Offsets, fractions, implicit/current time and missing values refuse before store
or source-file IO. Only the cooperative deadline uses the machine clock.
The existing CLI argument/refusal contract returns fixed private JSON and exit 2;
invalid argument text, paths and exception messages are never echoed.

## Frozen `synthetic-coverage-v1`

First validate **all history**, including future batches. Then group observations
with `observed_at <= as_of` by declared topic ID and canonical item URL. A topic
without a visible observation is absent, not a zero-score candidate.

Each dimension awards exactly 10 points only when **every visible URL group**
satisfies its rule; otherwise it awards zero. Scores are integers, maximum 30.

| Dimension | Rule for each URL group |
|---|---|
| owner | Every declaration is non-null and all owners are identical. |
| authority | No `unknown`; all declarations agree on `claimed_primary` or all agree on `claimed_secondary`. Both alternatives earn the same 10 points. |
| time | Every publication is non-null, all publications agree, and each satisfies `published_at <= observed_at <= as_of`. |

Different URL groups may have different consistent declarations; one complete
group cannot hide another incomplete group. Duplicates, extra feeds, same-owner
URLs and mirrors earn **no count/independence bonus**. Unknowns/conflicts are not
removed by deduplication, a latest observation or primary-preference selection.
An unchanged duplicate may change evidence/history hashes, never increase points.
There is no recency decay: publication ordering is coverage, not verified freshness.

Fixed explanation enums are `complete`, `missing`, `conflict`, `invalid_order`.
If several apply, precedence is conflict, missing, invalid_order, complete.
Conflict means multiple distinct known values within a URL group. Missing means
null owner/publication or unknown authority. Invalid_order means publication after
observation. All three failure reasons earn zero for that dimension, not a numeric
penalty against other dimensions.

The other nine dimensions are explicitly `not_run`, never numeric penalties:
`pillars`, `watchlist`, `truth`, `independence`, `freshness`, `rights`, `velocity`,
`safety`, `channelhistory`. No source/body content, independent corroboration,
rights, engagement, channel analytics or approved editorial policy is examined.
Return at most five **distinct** topics by score descending, then ASCII topic ID
ascending, including zero scores when they occupy the top five.

## Read-only integrity and budgets

One nonblocking existing store lease covers one immutable/query-only SQLite
connection and the existing marker/schema/UUID/quick-check/foreign-key validation.
No nested public ledger calls, writable DB open, migration, journal recovery,
new file or persisted ranking occurs; connections close on success and failure.
F1a `init`, `ingest`, `show` and historical producer replay retain their contracts.

Before fetching history rows/BLOBs, SQL scalar aggregates cap the **combined**
batches + URLs + topics + observations at **4096 records** and a conservative
**8 MiB byte budget**. The budget charges exact raw JSON bytes, six bytes per
other SQL-value UTF-8 byte (bounds ASCII JSON escaping), 32 bytes per column and
two per record. It is not a claim of 8 MiB process RSS: reconstructed objects,
SQLite and interpreter overhead are additional. Each batch raw BLOB must also
fit F1a's **256 KiB** cap before materialization. Cursor iteration checks the
preflight record bound/deadline per row, never an unbounded `fetchall`.
The unchanged **64 MiB DB file cap** applies before opening. Schema and metadata
material are bounded by scalar queries before schema/value reads as well.

Exact raw hashes, producer-hash syntax, batch IDs/timestamps/feed/observation
counts, raw schema and derived topic/item hashes are checked. Reconstruct all
topic declarations and observations from raw batches, then require exact equality
with DB topics, observations and the URL set. Missing, extra/orphan, changed or
unexplained records refuse without repair, even if future-only. Historical
`new_url_count`/`new_topic_count` are validated only for integer/range validity,
not used to decide coverage or history identity; ingestion order changes them.

All parsing, traversal, SQL progress, file reads, hashing and ranking share one
positive **at-most-60-second cooperative deadline**. Files are read in at most
64 KiB chunks. Local disk syscalls are not preemptible; a late return refuses.
This supports cooperating writers/stable paths, not hostile same-UID swaps or
tamper-proof provenance. Hashes are not signatures, attestation or qualification.

## Logical binding and private projection

`history_sha256` covers sorted logical batches (exact raw-byte SHA-256 and
historical producer SHA-256 included), canonical URLs, topics and observations.
It excludes owner UUID, filesystem paths, SQLite layout/row order and historical
new-URL/new-topic counters. Thus reversed **ingestion order**/replay/VACUUM/new
store UUID cannot change ranking bytes for identical history. Reordering raw JSON
feed/items or whitespace changes exact raw bytes and therefore history identity;
the score can stay unchanged. Future-history changes bind the snapshot even when
the visible score/evidence does not change.

`context_sha256` binds logical history, rubric JSON/hash, explicit as-of hash and
the exact current scoring-module/ledger-module/CLI bytes. Each proposal carries
topic and sorted visible-evidence digests; `proposal_sha256` binds these with its
score/explanation and context. `result_sha256` binds the final minimal projection.
Source lookup supports both repository and immutable release layout.

Output contains only fixed enums/flags, hashes, integer scores and fixture topic
IDs. No supplied URLs, owners, labels, entity/feed/item/batch IDs, raw timestamps,
paths or prose are returned, including on refusals. Digests are provenance only;
do not use this projection as a real editorial or automatic-selection approval.

## Focused verification

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_topic_*.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_video_factory_release.py -v
```

Original synthetic fixtures exercise deterministic replay/order/ties/top-five,
empty/future/conflicting/duplicate metadata, reconstruction corruption, SQL-first
limits, deadlines/closure, no-write byte+mtime preservation, audited site-disabled
CLI, a real child-held nonblocking ranking lock and released-source hashes.
These are software contracts, not live scoring,
privacy/rights, production, editorial or engagement-prediction qualification.
