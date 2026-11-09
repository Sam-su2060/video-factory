# F1a — offline synthetic topic ledger

This is a stdlib-only **local fixture ledger**, not a trend collector, approved
watchlist, scoring/ranking engine, topic reservation, scheduler or generation
path. It imports no runtime/research/job/credential modules and has no network
client. `live_collection`, `generation`, `upload`, `transmission`, `schedule` and
`publish` are always false. No server, workflow, provider, service or timer uses it.

## Explicit private storage and CLI

Use Python 3.11 or later. Choose a new store beneath safe ancestors, outside job
data and credential storage. The parent must already exist. For example:

```bash
private_parent="$(mktemp -d "$HOME/topic-scout.XXXXXX")"
python3 -S scripts/scout_topics.py init --store "$private_parent/ledger"
python3 -S scripts/scout_topics.py ingest --store "$private_parent/ledger" \
  --fixture tests/fixtures/video_factory/topic_feed_synthetic.json
python3 -S scripts/scout_topics.py show --store "$private_parent/ledger"
```

F1a provides `init`, `ingest --fixture` and `show`. F1b adds the read-only
[`rank --as-of` coverage projection](video-factory-offline-topic-scoring.md),
not a collector or selection trigger. F1a output contains fixed status and
qualification flags, counts and ingestion hashes, never supplied IDs, URLs,
owners, labels, timestamps, paths or exception text. Invalid arguments and
refusals exit 2 with fixed private JSON; no environment activation exists.
`show` is a read-only count projection, not a proposal/authority interface.

`init` exclusively creates a **previously nonexistent** 0700 store with exactly
`owner.json`, `.lock` and `topics.sqlite3`, each 0600, current UID, regular and
single-linked. It never adopts an existing directory, even an empty one.
Ancestors must be real directories owned by root/current UID and not group/world
writable; root-owned sticky shared directories such as `/tmp` are the exception.
Symlink ancestors, files, unsafe modes, foreign ownership, hardlinks, unknown
files and missing markers refuse. A group-writable repository or scratch parent
is intentionally unsuitable; do not weaken permissions checks to use it.

All operations take the same nonblocking exclusive advisory store lock, including
`show`. These are cooperating-writer/stable-path checks, **not hostile same-UID
filesystem-swap isolation, signatures, encryption or tamper-proof attestation**.
An owner marker/UUID identifies this store; it does not verify a feed publisher.

## Closed schema 1 fixture contract

See `tests/fixtures/video_factory/topic_feed_synthetic.json`. Every object rejects
missing/unknown fields and duplicate JSON keys. The exact shape is:

- Batch: `schema_version: 1` (integer, not boolean),
  `mode: "synthetic_fixture"`, `batch_id`, `observed_at`, `feeds`.
- Feed: `feed_id`, `url`, `items`.
- Item: `item_id`, `url`, `topic`, `declared_owner`, `declared_authority`,
  `published_at`.
- Topic: `topic_id`, `entity`, `version`, `label`.

All IDs, entity identifiers and non-null declared owners match
`fixture-[a-z0-9][a-z0-9_-]{0,119}` (at most 128 characters). Topic version is a
nonempty string of at most 128 characters, label at most 256. Other strings,
including URLs, are nonempty and at most 2048 characters; keys at most 128.
Controls/DEL and lone Unicode surrogates refuse. Dates must be real calendar UTC
`YYYY-MM-DDTHH:MM:SSZ` strings; publication may be null. Authorities are only
`unknown`, `claimed_primary`, `claimed_secondary`; owner may be null. These are
**unverified declarations**, not ownership, authority, freshness or independence
evidence. Neither ordering nor claimed publication time chooses a winning claim.

Limits: 256 KiB raw/encoded JSON, 1–8 feeds, 0–64 items per feed, at most 256 items
total, depth 8 (root depth 0), 4096 value/container nodes. Dictionary keys count
toward the string/encoded-byte limits, not value nodes. Exact-type bounded
traversal, string limits and computed ASCII-JSON byte size precede object API
encoding; byte input is size/nesting checked before parsing and then traversed.
Fixture files must be bounded regular single-link non-symlinks; FIFOs/devices
refuse before opening. No unbounded URL/body/feed reads or directory scans occur.
Feed and item URLs must use a DNS name ending **`.example`**, not real domains or
address literals. Feed IDs are unique per batch; item IDs unique per feed.

## URL identity, not fetching policy

The structural normalizer accepts ASCII HTTP(S), lowercases scheme/DNS names,
removes default ports and fragments, supplies `/` for an empty path, decodes only
percent-escaped unreserved characters and uppercases other escapes. It preserves
query ordering, duplicates, `+`, `%20`, reserved escapes, tracking parameters,
path case, repeated/trailing slashes, dot segments and a trailing empty `?`.
Thus `/a/../b` is **not** `/b`, `%2F` is **not** `/`, `+` is **not** `%20`, and
`?b=2&a=1` is **not** `?a=1&b=2`. No sorting or tracking stripping occurs.

Userinfo, malformed authorities/escapes, literal whitespace/backslashes, escaped
C0/DEL controls, credential-shaped query keys, private/non-global literal
addresses, legacy numeric addresses and IPv6 mapped/6to4/Teredo/NAT64 forms refuse.
Credential-key refusal is conservative and may refuse legitimate query names;
it is not a general sensitive-prose/secret detector. DNS is never resolved;
hostnames may resolve privately. This normalizer **does not establish SSRF-safe
acquisition, DNS/redirect safety, source authenticity or rights**. It is not wired
to existing research normalization or acquisition.

## Persistence, replay, conflicts and interruptions

Before any existing DB is opened writable, a read-only immutable connection checks
the marker UUID against exact `meta`, application ID, version, exact tables,
columns/constraints/SQL/index set, quick check and foreign keys. Triggers, views,
extra indexes/tables and foreign/legacy DBs refuse without adoption or migration.
WAL headers, WAL/SHM files and **any surviving rollback journal** refuse before
SQLite can recover or change modes. There is no repair/delete/reset command.

Tables hold store metadata; exact batch bytes/raw SHA-256/module-producer SHA-256
and recorded counts; canonical URL identities; immutable topic declarations; and
immutable per-batch/feed/item observations with URL/topic FKs, canonical feed URL,
original item URL, declared owner/authority/publication time and item hash. Topic
IDs cannot change entity/version/label; `(entity, version)` cannot silently get a
different topic ID. URL identity reuse never replaces observations or resolves
disagreements. Explicit fixture topic declarations are not semantic clustering.

Validate the entire batch, then use one explicit `BEGIN IMMEDIATE`/`COMMIT` or
`ROLLBACK` transaction (`isolation_level=None`, foreign keys enabled before the
transaction, no `executescript`). Connection cleanup closes even if explicit
rollback itself fails. Cleanup failure
does not authorize repair or adoption of a partially initialized store.
Changed bytes under an existing batch ID refuse;
exact raw-byte replay returns its original counts and producer hash with no
writable open. Whitespace changes count as changed bytes. Object API inputs use
deterministic ASCII JSON. Topic conflicts roll back the whole new batch, including
earlier inserted new topics/URLs. Producer hashes identify code bytes, not trust;
replay retains historical provenance rather than relabeling it with current code.

The DB is capped at 64 MiB (pre-open size and SQLite page-growth cap); temporary
rollback-journal disk usage is additional. SQLite uses DELETE journaling and
**synchronous=EXTRA**, verified on each writable open. SQLite's
[synchronous documentation](https://www.sqlite.org/pragma.html#pragma_synchronous)
explains that FULL in rollback mode is not always power-loss durable: EXTRA also
syncs the directory after journal unlink. Correct filesystem/fsync/storage
behavior is still required; process-kill tests are **not power-cut qualification**.

A shared at-most-60-second cooperative deadline covers reads, parsing, traversal
and SQL progress, with checks before/after commit. Disk syscalls/fsync cannot be
preempted cooperatively. A late acknowledgement can have committed bytes: use
read-only `show`/exact replay if the store remains valid, never reset history.
A pre-commit killed child can leave a journal; all normal opens then refuse,
preserving DB/journal bytes for separately approved operator investigation.
Interrupted initialization likewise leaves an unusable store, never auto-adopted.

## Offline verification and remaining gates

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_topic_ledger.py -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_video_factory_release.py -v
```

Tests use real SQLite, simultaneous children, held-lock contention, actual owned
child SIGKILL immediately before/after COMMIT, read-only replay, full rollback,
schema/ownership/link/sidecar/bounds refusals and a `-S` audited CLI forbidding
network/process/job/credential access. The immutable release includes only the
new stdlib module/helper, never a store or fixtures. These software checks do not
approve a live watchlist, collection, scoring, selection, request budgets,
generation, upload, transmission, scheduling or publication. All remain separate
unimplemented/unapproved gates; no production/runtime adoption is supplied here.
