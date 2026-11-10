# F1d — offline synthetic topic reservations

This stdlib-only local fixture tool is **not** a job creator, callback handler,
live operator action, release, day-cap, budget or scheduler. It changes only a
separate explicitly initialized reservation store. Ledger/scorer/shadow/runtime
behavior is unchanged. All live actions remain false, intent verification is
`unauthenticated`, qualification `not_run`, autoeligibility `not_evaluated`.
Even a successful `reserved_synthetic` receipt is historical synthetic intent,
**not current eligibility**, authentication, editorial or production approval.

## Explicit CLI and safe storage

Python 3.11+, no packages, network, environment activation or credentials:

```bash
private_parent="$(mktemp -d "$HOME/topic-selection.XXXXXX")"
python3 -S scripts/scout_topics.py init --store "$private_parent/ledger"
python3 -S scripts/scout_topics.py ingest --store "$private_parent/ledger" \
  --fixture tests/fixtures/video_factory/topic_scoring_synthetic.json
python3 -S scripts/select_topic.py init --ledger "$private_parent/ledger" \
  --reservations "$private_parent/reservations" --namespace fixture-demo
python3 -S scripts/select_topic.py context --ledger "$private_parent/ledger" \
  --reservations "$private_parent/reservations" --namespace fixture-demo \
  --as-of 2026-11-09T12:00:00Z
```

All four commands require `--ledger`, `--reservations`, `--namespace`. Context and
reserve require canonical UTC `--as-of`; reserve additionally requires a local
`--fixture` packet, show requires `--attempt-id`. Invalid arguments/refusals exit 2
with fixed private JSON, not supplied paths/content or exception details. Outputs
contain only fixture topic/attempt IDs, hashes/domain-prefixed keys and fixed enums/
false flags, never raw timestamps, paths, namespace/owner details, feed prose/URLs.

`init` requires a nonexistent directory with existing safe parent. Equal or nested
ledger/reservation paths refuse **before creating anything**. Store mode is 0700,
exactly `owner.json`, `.lock`, `reservations.sqlite3`, each 0600/current UID/regular/
single-linked. Ancestors follow the ledger's root/current-UID non-writable-directory
policy, including root-owned sticky `/tmp`; group-writable scratch is unsuitable.
No symlinks, extra files, surviving journal, WAL/SHM or WAL header is adopted,
recovered or deleted. Missing/foreign/partial stores refuse without repair.

Owner plus exact DB metadata bind namespace (a `fixture-` ID), ledger UUID, hashes
of both absolute paths, reservation UUID, application ID and schema version. Copy,
move, different ledger/path/namespace and foreign schemas refuse; no migration or
automatic relabeling. Rewriting code and all state as a privileged same-account
actor is outside this integrity contract. Hashes are not signatures or secrets.

## Packet and stable identity

`topic_selection_synthetic.json` is a deliberately unbound **template**. Explicitly
copy the current context `binding` and chosen `orderedslate` member's topic/hash/
proposal fields into a local packet; do not rewrite historical packets to bypass
staleness. Empty binding/placeholder hashes refuse. Closed schema, no unknown or
duplicate fields, no actor/prose/notes:

- Packet: integer `schema_version:1`, `mode:synthetic_fixture`, `binding`, fixture
  `attempt_id`, `topic_id`, `topic_sha256`, `proposal_sha256`, `intent:select`,
  canonical UTC `declared_at` (packet-only, must be >= required as-of).
- Binding: `store_context_sha256`, `as_of_sha256`, `rank_context_sha256`,
  `rank_result_sha256`, `orderedslate`, `protocol_sha256`, `sources`.
- Ordered slate: up to five exact distinct `{topic_id,topic_sha256,proposal_sha256}`
  members in current F1b order. No empty slate can be selected. Every source entry
  is a lowercase 64-hex SHA-256 for selection/CLI/ledger/scorer/scout CLI bytes.
- `as_of_sha256` hashes the required canonical UTC argument, never a raw timestamp
  in output; it is checked even on exact replay. Declared times are not trusted time.

Reserve usage after explicitly preparing `packet.json`:

```bash
python3 -S scripts/select_topic.py reserve --ledger "$private_parent/ledger" \
  --reservations "$private_parent/reservations" --namespace fixture-demo \
  --as-of 2026-11-09T12:00:00Z --fixture packet.json
python3 -S scripts/select_topic.py show --ledger "$private_parent/ledger" \
  --reservations "$private_parent/reservations" --namespace fixture-demo \
  --attempt-id fixture-selection-attempt
```

Key = `fixture-topic-attempt-v1:` + SHA-256(canonical ASCII JSON of
`["fixture-topic-attempt-v1", [store_context_sha256, topic_id, attempt_id]]`).
Mutable packet fields, sources, declared time and ranking do **not** change the
key. The attempt PK, topic UNIQUE and key UNIQUE apply forever within this store;
same attempt with another topic/payload, or same topic under another attempt,
refuses. There is no release, retry-as-new, reset or adoption operation.

## Transactions, historical replay and limits

One nonblocking exclusive reservation lease covers all operations. Read-only
immutable preflight validates owner, exact schema/index SQL, app/version, metadata,
quick/FK checks, all SQL-first bounds and **every historical row** before any
writable open. The two tables contain metadata and immutable reservations with
attempt/topic/key, canonical packet SHA/blob, reconstructed receipt SHA/blob, plus
private `as_of` text so the argument hash and declared-time ordering can be checked
for every historical record. No other state exists: receipts are always
`reserved_synthetic`. Stored flags are never trusted, even if their attacker-supplied
receipt hash is recomputed; reconstruct the whole receipt from packet/store context
and format-checked historical source claims, then require exact bytes/hashes.

An exact **canonical-packet** replay (JSON whitespace/key ordering immaterial)
returns the original receipt read-only, before reranking or comparing current
source/protocol/history. Required as-of hash and bound ledger UUID/path/store
identity still validate. Show likewise returns history, not a current eligibility
evaluation. Old source claims are **not reattested** and receipt source hashes are
never replaced with current ones. Ledger logical-history corruption can block a
new rank while an intact historical reservation remains observable/replayable;
ledger structural identity checks still apply.

A genuinely new attempt recomputes F1b once and requires exact whole binding and
selected member equality. Ledger locking/ranking is finished **before** opening a
SQLite write transaction. The snapshot is current at acquisition, **not frozen
until reservation COMMIT**. One explicit BEGIN IMMEDIATE/INSERT/COMMIT uses DELETE
journaling, verified synchronous=EXTRA, FKs and memory temp storage. Rollback
cleanup always closes even if rollback itself fails. The lease coordinates only
cooperating same-UID writers with stable paths, not hostile filesystem swaps.

Limits: 256 KiB packet/receipt, depth8/4096 nodes/2048-character strings via bounded
ledger helpers; fixture files regular, single-linked, non-symlink (no FIFO/device).
SQL scalar count/byte bounds precede history BLOB fetching/encoding: 4096 total
metadata+reservation rows (two are metadata), conservative 8 MiB materialization
budget. New rows must also fit before writable open. DB pre-open/page-growth cap
64 MiB, rollback journal additional. These are not process RSS bounds. A single
cooperative <=60-second deadline covers reads/parse/validation/rank/SQL/hashes and
commit acknowledgement; only remaining time is passed to F1b, no budget reset.
Lock-exit validation checks the deadline after connection cleanup, including
historical replay/show early returns. A late cleanup cannot return success; the
original stored receipt remains observable by a later valid read. Disk
syscalls/fsync are not cooperatively preemptible.

A child killed before COMMIT may leave a journal: preserve/refuse, never repair.
After COMMIT or a late/uncertain acknowledgement, exact original replay/show is
the only recovery observation, not permission for another attempt/reset. Real
SIGKILL tests are not power-cut/storage durability qualification.

## Focused offline verification

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_topic_selection.py -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_video_factory_release.py -v
```

Fixtures, concurrency, SQL faults, real owned-child pre/post-COMMIT kills, bounded
history corruption and audited `-S` CLI/released source bindings test local software
contracts only. No job, network, callback, real operator, editorial calibration,
day-cap, budget, provider, deployment or live qualification is supplied. Runtime
integration and all production approvals remain separate unimplemented gates.
