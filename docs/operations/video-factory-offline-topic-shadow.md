# F1c — offline synthetic shadow evaluation

Pure stdlib functions in `topic_shadow.py` read the existing synthetic F1a store
and freshly recompute F1b; no collector, scorer change, selector, runtime hook,
decision ledger or report persistence is added. `topic_ledger.fixed()` stays intact,
`selection` is false, `intent_verification` is `unauthenticated`, and autoeligibility,
real `costs` and `corpus_recall` are `not_evaluated`. Qualification and
`qualification_14_day` stay `not_run`, even with 14 days of declared fixture times.

## Explicit APIs and CLI

```python
shadow_context(store, *, as_of, timeout=60)
evaluate_shadow(store, *, as_of, evaluation_as_of, fixture=None, packet=None, timeout=60)
```

Evaluation requires exactly one local fixture path or packet (plain dict / JSON
bytes). Both cutoffs require exact calendar UTC `YYYY-MM-DDTHH:MM:SSZ`, with
`as_of < evaluation_as_of`, validated before any file/store/source IO. No machine
wall-clock default or timestamp authentication is supplied.

```bash
python3 -S scripts/scout_topics.py shadow-context --store "$private_parent/ledger" \
  --as-of 2026-11-09T12:00:00Z
python3 -S scripts/scout_topics.py shadow-evaluate --store "$private_parent/ledger" \
  --as-of 2026-11-09T12:00:00Z --evaluation-as-of 2026-11-23T12:00:00Z \
  --fixture "$private_parent/decisions.json"
```

CLI errors remain fixed private JSON/exit 2, without arguments, paths or exception
messages. There is no packet writer or input repair/migration command.

## Strict schema-1 synthetic packet

Every field below is required, even an empty decisions list; unknown fields refuse
at every level. No actors, notes, reasons, prices or prose fields are accepted.

| Object | Exact fields |
|---|---|
| Root | `schema_version` (integer 1), `mode` (`synthetic_fixture`), `binding`, `window`, `decisions` |
| Binding | Exact `binding` object returned by a fresh `shadow-context` |
| Window | `fixtureID`, `start`, `end` |
| Each decision | `window_id`, `topic_id`, `proposal_sha256`, `intent`, `decided_at` |

Window `fixtureID` and topic IDs follow F1a's bounded `fixture-` identifier rule.
`start == as_of < end <= evaluation_as_of`. Up to five decisions may each declare
`accept`, `reject` or `abstain`; `window_id` must equal window `fixtureID`, topic and
proposal hash must be an exact slate member, and `start <= decided_at < end`.
Duplicate `(window_id, topic_id)` entries **within one packet refuse**, even
identical copies. Missing decisions mean unreviewed, never rejected or abstained.

`tests/fixtures/video_factory/topic_shadow_synthetic.json` is explicitly a template:
its empty binding/zero proposal hashes refuse. For a new synthetic experiment,
insert the fresh context binding and slate proposal hashes before evaluation.
Never refresh/relabel old decisions to disguise stale history or source changes;
retain old packets as history and create a new explicit fixture instead.

## Binding and snapshot meaning

Exactly one call to `rank_topics` acquires its existing locked read-only snapshot.
It validates and binds **all** current ledger history, including future history
not visible to the declared ranking cutoff. F1c binds that fresh F1b result hash,
context hash and **ordered topic-ID/proposal-hash slate**, frozen protocol JSON
hash and exact evaluator-module/CLI byte hashes. Repository and immutable-release
source lookup are supported. Any changed binding refuses, including reordered
slates or source changes, without migration/relabeling or persistence.

This is one acquired **current** snapshot with declared visibility cutoffs, not
authenticated historical knowledge/replay. The rank lease ends when `rank_topics`
returns: the ledger need not stay frozen through the remainder of evaluation.
Subsequent evaluation acquires a new snapshot and may refuse an old packet.
Cooperating writers and stable paths are assumed; hashes are not signatures,
independent attestation or protection against privileged source/state rewriting.

Decisions are sorted by ASCII topic ID before hashing. Window contents and explicit
evaluation cutoff are also hashed. Reordering packet entries/JSON whitespace does
not change output; decision content/time changes do. Repeated whole-packet
evaluation is intentionally idempotent against the same context. Nothing accumulates
between calls, and duplicate entries are not treated as replay successes.

## Counts and integer fractions

`N` is the returned slate size (0–5), not the whole ledger/corpus. `A`, `R`, `B`
count accepts, rejects and abstentions; `V=A+R+B`, `U=N-V`. `top1_counts` applies
the same rules to the first ranked proposal. Every metric returns integer
`numerator`, integer `denominator`, and `status` (`known` or `unknown`). A zero
denominator is **unknown**, never an interpreted zero ratio, NaN or implicit pass.

| Metric | Fraction |
|---|---|
| `top1_agreement` | A1 / (A1 + R1) |
| `top1_review` | V1 / min(1, N) |
| `top5_review` | V / N |
| `decisive` | (A + R) / N |
| `rejection` | R / (A + R) |
| `abstention` | B / V |
| `unreviewed` | U / N |

Top-1 agreement references unauthenticated declared intent only:
`top1_reference=advisory_not_accuracy`. Slate review coverage is **not corpus
recall**, and no cost accounting, live qualification, calibrated prediction,
automatic eligibility, selection or action authorization is inferred.

Outputs contain fixture IDs, hashes, counts/fractions and fixed enums/flags only,
not raw decisions, timestamps, actors, prose, labels, URLs, owners or store paths.

## Bounds and verification

F1a's reader rejects nonregular, symlink and multi-link files **before open**,
including FIFO and stable ledger aliases; reads are at most 64 KiB chunks with a
256 KiB cap. Its bounded duplicate-key-rejecting JSON parser and object traversal
are reused: depth 8 (root zero), 4096 nodes, list length 256, strings 2048,
signed-64-bit integers and 256 KiB encoded-size budget **before encoding**. F1c
further caps decisions at five. F1b retains its SQL-first combined4096-record/8-MiB
history and64-MiB DB bounds. These are allocation/materialization budgets, not RSS.

One positive at-most-60-second **cooperative** deadline covers fixture read/parse,
source reads, rank with only remaining time, metrics and all output hashes. No
budget reset or second snapshot occurs. A blocked kernel disk syscall is not
preemptible; a late result refuses. No writes, new store files or decision/report
sidecars are created; previous ledger bytes/mtimes and packets are preserved.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_topic_*.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_video_factory_release.py -v
```

Synthetic fixtures, mocked time/source changes and audited site-disabled CLI/release
checks verify software contracts only. Real operator identity, elapsed14-day
operation, collection, corpus recall, costs/budgets, source qualification and
production accuracy remain unrun/not evaluated and require separate evidence.
