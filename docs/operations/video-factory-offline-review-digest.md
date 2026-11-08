# Offline sanitized review digest (E1c)

This opt-in stdlib tool prepares **local private files only**, on an inactive
offline job copy with current E1a attachments and E1b review. It has no network,
provider, credential, server, uploader, notification, schedule or publish path.
Nothing is transmitted; do not pipe its output to a delivery tool.

```bash
python3 -S scripts/prepare_review_digest.py prepare --job-dir /path/to/offline-job-copy \
  --expected-revision <exact-current-review-revision>
python3 -S scripts/prepare_review_digest.py show --job-dir /path/to/offline-job-copy \
  --expected-revision <exact-current-review-revision>
```

Both commands require the exact 64-character lowercase review revision. They use
the internal current-review validator under the single nonblocking shared job
lease; no nested public attachment/review lock. Even a decision at the **same
revision** changes the review pointer and makes the old digest stale. Changed
source/QC presence or bytes, review declarations, attachments, media, metadata,
timeline, props, policies or bound module/CLI sources also refuse current use.
`show` does not generate a replacement. Only an explicit `prepare` creates one.

## Projection allowlist

The module return value and CLI output contain only:

- At most two distinct, screened existing `seo.youtube_title` / `script.title`
  candidates, in that order. No generated alternatives or other title fallback.
- Screened `seo.thumbnail_text`, `seo.pinned_comment` and the actual still's
  title/subtitle, read through validated `attachments.props_name`, not an assumed
  default props file or the SEO thumbnail suggestion.
- Disclosure decision and realism, **not its reason**. Review intent is explicitly
  labelled `self_declared`, never authenticated approval.
- Fixed source/visual/upload/audio/media/semantic QC presence labels:
  `present_unassessed` / `missing_unassessed`. No findings, verdicts or raw failures.
- Revalidated attachment cue count, last cue end milliseconds, estimated/
  word-aligned/mixed timing, reading-speed-exceeded boolean and unrun timing review.
- Fixed unresolved qualification fields. `text_privacy_review: not_run`,
  `transmission_authorized: false`, overall `status: unknown`,
  `upload_eligible: false`, all eight attachment qualification checks `not_run`.

Dedicated source excerpt/URL, Studio/remote ID, delivery ledger, actor, notes,
path, capture/browser, description/tag, recognized OCR text and arbitrary JSON
fields are never projected. `delivery.json` is not read. Identifiers embedded in
allowlisted text receive the conservative shape screening below, not semantic
privacy certification.

## Whole-value withholding, not privacy clearance

Available text is bounded printable ASCII: letters, digits, spaces and
`. , ! ? ( ) ' -` only. Limits are 100 characters per candidate title, 96 for the
SEO thumbnail suggestion, 400 for the pinned comment, 48/64 for actual still text.
Text policy `ascii_whole_value_withholding_v2` withholds the **entire value** for
any ASCII digit (`[0-9]`) or contiguous run of 11+ `[A-Za-z0-9_-]` characters,
anywhere in prose as well as standalone values. This includes standard
11-character video-ID shapes with or without digits, lowercase/uppercase/mixed
case, hyphens or underscores; shorter mixed-alphanumeric and decimal values are
withheld regardless of length (including `a1`, `7`, `000123`, `0.5`). Unsafe/control/
non-ASCII/markup/credential/session/domain/email/URI/path/encoding indicators,
hex runs of 8+ characters and opaque apostrophe/hyphen tokens of 24+ remain refused.
Missing/empty values use `missing`; other refusals use `withheld`; only `available`
has text. No truncation, partial substitution, reason echo or per-value text hash.
Numbers, versions, ordinary long words and domain-like punctuation cause accepted
false positives. Screening is deliberately incomplete: shorter alphabetic IDs,
split/obfuscated identifiers and sensitive ordinary-looking prose may evade it.
It cannot establish a general semantic privacy proof. **It is not privacy review,
rights clearance or transmission consent.** `text_privacy_review` remains `not_run`
and transmission remains unauthorized. The receipt schema version is unchanged;
the changed text-policy hash/module binding invalidates old current digests.
Historical records advertising newly refused text also refuse validation; they
are preserved, never automatically repaired, re-screened in place or deleted.

## Private persistence and refusal

Unique `review_digests/digest-<random-id>/digest.json` receipts privately bind the
raw current review pointer hash/size and record digest, expected revision,
digest-policy hash and exact digest module/CLI sources. The review itself binds
its source/QC/identity/attachment inputs. Internal receipt integrity hashes are
not per-value hashes or signatures and are never printed by this CLI.
`completed.json` marks a completed attempt; `review_digest.json` is only the latest
pointer. Directories are 0700, files 0600. Original inputs and all historical
attempts/reviews are preserved. There is no automatic cleanup or invalidation
hook: revalidate with `show`, never consume a pointer or historical JSON alone.

History is capped at 128 attempts and digest JSON at 16 KiB; inherited source JSON
reads are capped at 2 MiB. Strict JSON, private regular paths, symlink/ancestor/
lock checks, exact schemas and cooperative 60-second deadlines apply. Input
rechecks surround persistence and occur before returning. A killed pointer writer
leaves an incomplete attempt (including any staged `latest.tmp`); missing markers,
orphan files, partial/duplicate/nonfinite JSON or inconsistent/missing pointers
refuse, even after a new review. No automatic repair/retry or remote state machine.

A refusal or timeout can follow durable bytes, including a completed record;
acknowledgement is uncertain. Stop and let the owning operator investigate a
preserved offline copy; do not delete records to bypass refusal. Blocked kernel
disk IO is not claimed interruptible. The lease protects cooperating writers,
not privileged hostile code. Real privacy/operator/disclosure/rights/production
qualification and any future transmission require separate approval.

Verification (disposable offline fixtures, including real process contention and
interruption; synthetic thumbnail renderer is not browser/privacy qualification):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_review_digest.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_video_factory_release.py'
```
