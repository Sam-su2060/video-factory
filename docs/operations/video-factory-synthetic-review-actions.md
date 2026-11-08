# Disabled synthetic authenticated-review contracts (E1g)

`video_factory.review_actions.SyntheticReviewActions` is a **stdlib-only offline
test contract**, not a production identity adapter, HTTP endpoint, browser review
page, CLI, environment toggle or Telegram integration. Nothing calls it from the
server, bridge, workflow, uploader or delivery code. Use disposable offline jobs
with current E1a attachments and an open E1b review. No network, credential lookup,
SDK, subprocess, upload, scheduling or publishing implementation is provided.

## Explicit trust boundary

The constructor defaults disabled. Both `issue` and `consume` refuse absent or
partial injection **before filesystem access, key use or callbacks**. Four explicit
keyword injections are mandatory:

- `principal_adapter`: trusted synthetic callback accepting the opaque `request`.
  Its exact result is `namespace`, `issuer`, `subject`, `method`, `session_valid`,
  `csrf_valid`. Namespace must be `synthetic-e1g-v1`, method exactly `POST`, and
  session/CSRF attestations literal `True`. There is no real session validator.
- `signing_key`: exact `bytes`, exactly 32 bytes; no file, callable, env or fallback.
  Generate real keys outside this contract; the public test key is not a secret.
- `clock`: trusted callback yielding exact integer UTC Unix seconds, not bool,
  float, datetime or an inferred/local timezone; range 0..253402300799.
- `allowlist`: list/tuple of **1..64 distinct exact `(issuer, subject)` tuples**.
  Each identity component is 1..48 ASCII characters matching
  `[A-Za-z0-9][A-Za-z0-9_.:@/-]*`. No wildcard, case folding, prefix or chat/actor
  inference. Mutable lists can explicitly revoke/change the fixture policy.

These callbacks are trusted code, not sandboxed. Calling this API with a supplied
adapter does not establish real authentication, CSRF protection or authorization.
Production identity/session lifecycle, TLS, browser transport, origin/CSRF design,
privacy, operator rights and deployment need separate review and implementation.

## Private API and signed claims

`issue(job_dir, request=..., body=..., ttl=300, source=None, timeout=60)` returns
only a **private token string**. `consume` accepts the same arguments/body plus
`token=...` (no `ttl`) and returns only namespace/revision/state plus fixed gates.
The exact body is `revision`, `action`, `notes`, `confirmed`. Revision is the exact
64-character lowercase E1b revision. Actions are only `approve` or `reject`;
`confirmed` must be literal `True` at both steps. All other fields, including
body principal/issuer/subject/actor/session/method, reject. Notes use E1b's exact
4096-character/control/whitespace policy, and rejection requires nonempty notes.

The unpadded base64url canonical ASCII JSON payload plus lowercase hex signature
uses HMAC-SHA256 over `video-factory/review-action/synthetic-e1g-v1\0` plus payload,
with `hmac.compare_digest` verification. No duplicate keys, unknown fields,
noncanonical JSON/base64, nonfinite numbers or loose integer coercion. Token size
is capped at 8192 characters, decoded claims at 4096 bytes before parsing. Claims:

- `namespace`, exact `principal` (`issuer`, `subject`);
- `job_identity_sha256` of E1b identity and `path_sha256` of resolved path bytes;
- `revision`, raw `review_pointer_sha256` and raw `snapshot_sha256`;
- `action`, SHA-256 of exact UTF-8 notes (`notes_sha256`);
- integer `iat`, `exp`, with 1..300-second TTL, `iat <= now < exp`, **no skew**;
- cryptographically random 32-byte nonce (hex);
- `policy_sha256`, canonical sorted `allowlist_sha256`, exact `module_sha256`.

Do not log, print, persist or place tokens in URLs, commands, environment, browser
history or delivery metadata. Keys/tokens are never written by the module.
Issuance writes no action record. Allowlist/adapter/session/CSRF/method, principal,
clock, current source/policy and exact review inputs revalidate at issuance and
consumption, before applying and before acknowledging. Clock rollback is refused
within an API instance, relative to token issuance and persisted completed-action
high-water timestamps; this is not a trusted wall-clock service or a global log
of unconsumed issued tokens. Issuance cannot predate its E1b snapshot.

## Lease, durable consumption and uncertainty

One nonblocking shared job lease encloses history/current E1b/E1a revalidation and
the complete mutation. The private E1b locked helper preserves disclosure checks,
rejection notes, awaiting-review-only transitions and its decision/pointer/decided
persistence order. The E1b actor is derived from the adapter principal as
`synthetic-e1g-v1:<canonical-principal-digest>`, never from the body or snapshot's
self-declared actor. The injected integer clock supplies the UTC decision time.
The ordinary E1b public API remains self-declared and does not opt into E1g.

After all E1b validation, its private before-write hook create-once persists
`review_actions/<sha256-of-nonce-bytes>/consumed.json` **before decision bytes**.
After the E1b decision and durable `decided.json`, a create-once `applied.json`
binds consumed/decision/decided record digests. Consumed records retain bounded
claim bindings and principal, not the raw nonce, token, key or notes plaintext.
Directories are 0700, JSON 0600, regular/single-link only, records capped at
16 KiB, complete action history capped at **128**. Parent directories and files
are fsynced. Strict E1b history and declared E1a inputs reject stable hardlink
aliases; symlink ancestors/locks, FIFOs, traversal and unknown files refuse.

Any orphan directory/file, partial/missing marker, corrupt binding, interrupted
decision or consumed-but-unacknowledged action blocks **all new E1g actions**, even
after a new E1b revision or latest-pointer invalidation. No replay, repair, retry,
deletion or reconciliation API exists. Preserve state for operator investigation.
A completed applied marker can persist before a caller is killed or a post-write
deadline refuses the return: lost acknowledgement never authorizes replay. Complete
history permits a genuinely new current revision, never reuse of the old action.
History survives normal renderer/revision invalidation without changing old bytes.

Deadlines are cooperative (maximum E1b 60 seconds); blocked kernel IO is not
interruptible. Leases/path checks assume stable paths and cooperating same-account
writers, not hostile swaps or privileged state/code/key rewriting. At-rest digest
seals are corruption bindings, not an external audit signature. Re-signing with
the trusted key is authority to create another token, not a protected attacker.

**Source change / no migration:** extracting the E1b helper changes its source
binding and invalidates pre-change latest reviews. Old immutable history is kept;
do not relabel, migrate or delete records to make them current. Open a genuinely
new revision against current sources/attachments. E1g source/policy changes also
invalidate outstanding tokens.

All eight live qualification checks remain `not_run`, status `unknown`, and
upload/transmission/publish/schedule flags **false**. Synthetic tests do not qualify
real identity, disclosure, rights, QC, OAuth, attachments, production or delivery.

## Offline verification

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_authenticated_review.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_offline_review.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_video_factory_release.py'
```

Tests include independent concurrent consumers, actual owned-child SIGKILL after
consumption/decision/decided (pre-ack) and applied persistence, early refusal,
crypto/bounds/staleness/revocation, E1b compatibility and audited stdlib children
that forbid network, subprocesses and credential/delivery reads. They are not
live browser/session or production qualification.
