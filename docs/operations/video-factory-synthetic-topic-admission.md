# F1e — disabled synthetic daily-limit/budget accounting

`video_factory.topic_admission.SyntheticTopicAdmission` is **Python-only**, stdlib,
local synthetic accounting. There is no CLI, environment switch, live adapter,
server/worker/job/release integration, price lookup, real-time default or billing
qualification. Every receipt remains historical synthetic intent, not current
eligibility. All live-action flags, including day-cap/budget/admission activation,
generation, upload, transmission, scheduling and publishing, remain false.

## Explicit injections and API

All three operations require four presence/type-valid explicit injections:

- Exact frozen `FixturePolicy(mode, enabled, valid_from, valid_until,
  daily_ceiling_microusd, disk_floor_bytes, daily_count=1)` instance. Mode must be
  `synthetic_fixture`; enabled must be a literal boolean. Validity is a half-open
  UTC epoch-seconds interval `[valid_from, valid_until)`, from epoch zero through
  year 9999 (exclusive upper endpoint may be 253402300800). Daily ceiling and disk
  floor are positive int64 integers; daily count is exactly integer **one**.
- `clock()`: trusted fixture callback returning exact integer UTC epoch seconds,
  never bool/float/string, no realtime fallback.
- `capacity()`: trusted fixture callback returning exactly
  `{"free_bytes": integer, "slots": integer}` (nonnegative int64). Free bytes must
  meet the policy floor and slots must be at least one.
- `killswitch()`: trusted fixture callback returning **literal False**; zero,
  missing/unknown or any other value refuses.

Missing/spoofed/malformed injections refuse before filesystem IO or callbacks.
An explicit disabled but otherwise valid policy is permitted for historical reads;
new init/admission refuses when disabled. Callbacks are trusted, not sandboxed.
Exceptions refuse, but blocked callbacks/syscalls cannot be preempted cooperatively.

```python
from video_factory.topic_admission import FixturePolicy, SyntheticTopicAdmission

policy = FixturePolicy("synthetic_fixture", True, 1794182400, 1794441600,
                       1000000, 4096)
api = SyntheticTopicAdmission(fixture_policy=policy, clock=lambda: 1794225600,
    capacity=lambda: {"free_bytes": 4096, "slots": 1}, killswitch=lambda: False)
# ledger/reservations already explicitly initialized with the SAME fixture namespace.
api.init(ledger, reservations, admissions, namespace="fixture-demo")
# packet is the ORIGINAL already-reserved F1d packet, not a new selection.
request = {"selection_packet": packet, "as_of": "2026-11-09T12:00:00Z",
           "reservation_receipt_sha256": reservation_receipt["receipt_sha256"],
           "estimated_cost_microusd": 1000000}
receipt = api.admit(ledger, reservations, admissions, namespace="fixture-demo",
                    request=request)
assert api.show(ledger, reservations, admissions, namespace="fixture-demo",
                reservation_key=receipt["reservation_key"]) == receipt
```

`request` accepts a bounded dict or JSON bytes, closed fields as above. The original
F1d packet uses its unchanged closed schema. No actor, bypass, live price, policy,
guard or release controls belong in the request. Unknown/duplicate fields refuse.
Estimate must be known, positive int64 **micro-USD**, never decimal USD/float,
string, bool, null, unknown, zero or a negative credit. It is an explicit synthetic
estimate, not a qualified rate or actual cost. Each method accepts `timeout` in
`(0,60]` seconds, one cooperative monotonic deadline including cleanup/readback.

## Store and bindings

Init exclusively creates a nonexistent 0700 directory with exactly `owner.json`,
`.lock`, `admissions.json`, all current-UID regular 0600 single-link files. Existing
safe parent required; ancestry follows F1a/F1d (root-owned sticky `/tmp` allowed,
group-writable scratch not allowed). Equal/nested admission paths relative to
**either** upstream store refuse before mkdir; upstream stores are also disjoint.
No runtime data or credentials are read. Owner binds namespace, all three absolute
path hashes, ledger UUID, reservation UUID/context hash, admission UUID, immutable
policy/protocol and historical source hashes. Copies/moves/replaced upstream
identities/foreign or partial stores refuse; hashes are not signatures.

One nonblocking exclusive admission flock covers full-history reconstruction,
new admission and replacement. Upstream identity/show/context operations use only
their existing read-only SQLite paths (their existing lock files open read/write
for flock, without content writes). No `reserve_topic` call is made, including
validation: only **existing** `show_reservation` must match exact reconstructed F1d
receipt, supplied digest and original packet payload hash, followed by one fresh
`selection_context` whose whole binding must match. The upstream acquired snapshot
is not claimed frozen through replacement. Upstream stores/packets are unchanged.

## Historical replay, guards and accounting

The **existing F1d reservation key is the sole idempotency identity**. Every read
reconstructs every historical request, chronology, receipt, immutable policy/source
claims, unique key and daily count/estimated totals; stored flags/counters are not
trusted. No mutable totals are stored. The complete canonical request must match
for replay (JSON whitespace/order immaterial); changed estimate, receipt, time or
packet conflicts under that key. No new admission ID or retry-as-new escape exists.

Show/exact committed replay returns the original receipt read-only **before** any
clock/capacity/killswitch/rank/current-source helper or current-vs-stored policy/
protocol comparison. Presence/type-valid explicit injections and structural bound
upstream identities still validate. Expired/disabled/different valid current policy
does not relabel or hide old history; old sources are claims, not reattestations.
New admission requires current policy/protocol/source bytes equal the immutable
owner claims; changed policy cannot loosen or reset counts. Preserve old stores,
do not migrate/relabel them to bypass refusal.

For a new key, integer UTC epoch arithmetic enforces
`as_of <= declared_at <= observed`, with all three in the **same UTC day**.
Observed clock samples are nondecreasing within the operation and against all
persisted observed times. Every final guard requires that same day and half-open
policy validity; disk/slots and literal-false switch are rechecked before
persistence, replacement and acknowledgement, including after lock cleanup.
Derived daily count `<1` and estimated total plus estimate `<= daily ceiling` are
checked under the same lease before writing. There are no refunds, releases, jobs,
daily reset mutations or policy-reset operations. Later days derive separate totals
from preserved history. This is per-store synthetic accounting, **not global**
uniqueness/admission or a real billing/spending gate.

## Persistence, uncertainty and bounds

The new complete JSON is validated and serialized once before mutation. Exclusive
0600 `admissions.pending` is written/fsynced, then its directory fsynced. Recheck
exact old owner/admission bytes and exact precomputed pending bytes before atomic
replacement; fsync directory again, then require exact precomputed readback and
final guards/deadline before success. Foreign substitutions are never adopted.
Any pending/extra/missing/partial/corrupt file refuses and is **preserved**; there is
no automatic unlink, cleanup, recovery, repair or refund. Pre-replace SIGKILL leaves
pending and refuses. After replacement, a crash/fsync/readback/deadline/late-close
failure can mean uncertain acknowledgement: intact committed bytes remain visible
by exact replay/show, not another charge or refund. Corrupt bytes still refuse.
Init interruption likewise preserves a refusing partial store.

Closed JSON limits apply before encoding and after bounded reads: **32 entries**,
**256 KiB per JSON/request**, depth **8**, nodes **4096**, strings 2048 characters,
lists 256. Combined node/byte caps may bind before 32 entries. No retention, new
store rollover or cleanup mechanism is provided. Limits are not RSS/power-cut/
hostile-filesystem guarantees; only stable paths/cooperating writers are supported.

## Focused offline verification

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_topic_admission.py -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_video_factory_release.py -v
```

Original synthetic policy fixture, mocked guards, real cooperating child races,
owned-child pre/post-replace SIGKILL, fsync/substitution/readback/late-cleanup faults,
audited `-S` upstream-readonly operation and released-module tests verify only local
software contracts. No live source/time/pricing/operator/production qualification,
runtime activation, network, provider, deployment or publishing is supplied.
