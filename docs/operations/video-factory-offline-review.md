# Offline disclosure and review intent (E1b)

This is an **opt-in local, inactive-job tool**, not an authenticated operator
review, YouTube/Studio client, server endpoint or delivery integration. It never
loads credentials, invokes providers, clears QC/rights/grants, uploads, schedules
or publishes. Use an offline job copy with a current E1a `attachments.json`.

```bash
python3 -S scripts/review_video_job.py open --job-dir /path/to/offline-job-copy \
  --actor local-editor --disclosure not_required --reason 'Non-realistic diagrams' \
  --realism non_realistic
python3 -S scripts/review_video_job.py show --job-dir /path/to/offline-job-copy
python3 -S scripts/review_video_job.py decide --job-dir /path/to/offline-job-copy \
  --expected-revision <exact-64-character-revision> --decision rejected \
  --actor local-editor --notes 'Rebuild the explanation before reconsidering'
```

`open` requires explicit disclosure (`required`, `not_required`, `unknown`), a
nonempty reason and realism (`non_realistic`, `realistic`, `unknown`). Only
`awaiting_review -> approved|rejected` is supported. Approval is refused for
unknown disclosure or realistic/unknown realism, even when disclosure is marked
required. Rejection always needs notes. Actors are **self-declared**, never
authenticated. UTC times are local clock observations, not trusted timestamps.
Approved means local intent only: **overall unknown, upload_eligible false, all
eight E1a remote/OAuth/grants/rights/operator/alignment/production checks not_run**.

## Private, revision-bound records

One nonblocking shared job lease encloses attachment validation, history checking,
input rechecks and writes. The internal E1a validator is called under that lease,
not via a nested public lock. The revision hashes job basename, presence and raw
hash/size of request/submission identity files, the **current latest** validated
attachment receipt, disclosure/reason/realism, policy/version and exact review
module/CLI/state source bindings. It also binds explicit presence/hash/size for
`script.json`, `research.json`, `prepared_tts.json`, `quality.json`,
`upload_qc.json`, `audio_qc.json`, `media_qc.json`, `semantic_review.json`.
Missing evidence remains explicit, not passed; its appearance invalidates intent.
The attachment validator additionally rechecks current media/SEO/timeline/props/
SRT/PNG/render/preparer inputs. Repeated preparations therefore need a new review.

`reviews/<revision>/snapshot.json` contains bindings and bounded declarations,
actor/time/notes, not copies of scripts/research/QC/media/credentials. A create-once
`opened.json` marks completed opening. Create-once `decision.json` binds the exact
snapshot and transition. A create-once, digest-sealed `decided.json` marks decision
completion **after** pointer persistence and input revalidation; its strict schema
binds revision, snapshot, decision and pointer digests. A decision and its completion
marker must both exist, with private regular-file modes, even in historical
revisions with no latest pointer. Private atomic `review.json` is the latest
pointer, not the authority to authorize delivery. Files are 0600, review directories 0700.
CLI output (including `show`) contains only revision/state and fixed unresolved
qualification fields: no actor, notes, rationale, raw artifacts or paths.
Inspect private JSON locally when detailed review records are needed; do not put
secrets in actor/reason/notes or command-line arguments.

JSON objects are strict (duplicate keys, nonfinite numbers, oversized/nonregular
files refuse); each read is capped at 2 MiB, history at 128 revisions, actor at
128 characters, reason at 2048 and notes at 4096. Controls and surrounding
whitespace are rejected. Cooperative deadline checks run before and after file
writes/flushes/fsync and atomic pointer persistence, including final markers;
work returning after the 60-second budget is refused, never reported successful.
Blocked kernel disk IO is not claimed interruptible. No tools are spawned by the
review module. Symlinks (including ancestors/locks), path traversal, malformed
history, orphan files/directories/pointers and inconsistent private modes refuse.

## Staleness and interruption

All inputs revalidate before writes, including after creating decisions before
advertising them. No existing snapshot or decision is overwritten, and neither
reopening nor redeciding a prior exact revision is allowed. Mutations require a
new revision, never deletion/reuse of an old decision. `show` and `decide` refuse
stale latest records. Reversion to an old reviewed input still cannot replay it.
Upstream invalidation removes **only latest `review.json`**, preserving history.

Interrupted opens without their completed marker, partial JSON, or decisions
without their valid durable completion marker fail closed. This remains true
after upstream invalidation deletes `review.json`, new attachments are prepared,
or a new declaration is supplied. Completed historical decisions allow new
revisions after normal invalidation without changing any old files.

A timeout or killed caller is not proof that no bytes persisted: a final marker
may already be durably complete before the post-write deadline check refuses or
the caller receives an acknowledgement. Such a complete record remains complete
and cannot be replayed; missing/partial/inconsistent markers remain interrupted,
never inferred complete from the decision or pointer alone. There is no automatic
repair, retry, cleanup or remote reconciliation. Stop and have the owning
operator investigate a preserved offline copy; do not remove records to bypass
replay protection. This lease protects cooperating local processes, not a
privileged hostile writer; hashes are not signatures or trusted attestation.
Actual authenticated review, disclosure qualification, rights, calibrated QC,
OAuth/remote attachments and production runtime adoption remain separate gates.

Verification (offline, disposable fixtures):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_offline_review.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_video_factory_release.py'
```
