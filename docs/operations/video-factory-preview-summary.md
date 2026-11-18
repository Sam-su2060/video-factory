# E1d: job-only preview summaries (repository only)

No deployment, workflow import/execution, OAuth, transmission or upload is
qualified by this change. Start-only templates, factory/server, uploader, QC,
review and digest contracts remain unchanged. Production QC profiles remain empty.

## Strict bridge view

`GET /videojob/status/job_12abcdef?view=preview` uses the existing token header
and authenticates **before** the helper. The exact selector is opt-in; empty,
duplicate, additional, unknown or malformed query selectors reject with
`invalid_preview_request`/400, never raw fallback. Preview job IDs must fully
match `job_[0-9a-f]{8}`. The helper must return `ok: true`, the matching request
ID, and one of `queued`, `processing`, `running`, `completed`, `failed`.

The response is constructed from a fixed allowlist:

- `ok`, validated `job_id`, enumerated `status`.
- `qc.assessment: reported_unverified`; enum-only `upload_qc_status`
  (`blocked`, `pass`, `unknown`) and `quality_status`
  (`pass`, `fail`, `unknown`, `not_run`). Malformed/unknown reports become
  `unknown`, never copied text. These are **unverified reports**, not gate checks.
- `seo.assessment: unassessed`; boolean `title_present`,
  `thumbnail_text_present`, `pinned_comment_present` only. Nonempty string
  presence is not privacy, content, thumbnail/artifact or readiness assessment.
- `download: null`, or a constructed relative descriptor
  `{"path":"/videojob/download/job_12abcdef","header_auth_required":true}`.
  Only a reported completed job with a configured token and an absent or literal
  false `artifacts_expired` flag gets a descriptor. True/malformed flags suppress
  it. Insecure development auth with no token **never** gets a descriptor.
  This is not a browser link, media existence/availability probe, byte validation,
  upload approval or authorization to fetch/transmit. Actual download still
  performs its existing checks and can fail (including expiry after polling).
- `upload_eligible: false`, regardless of helper claims.
- `requested_duration_seconds` (resolved target) and `measured_duration_seconds`
  (composition timeline length), with a fixed `duration_assessment` label.
  The bridge and workflow accept only finite positive numbers up to 3600;
  absent or invalid values are null, not zero. Neither is independently probed.

Raw paths, URLs, status-code bodies, errors, stderr/stdout, prose, reasons,
execution/session/remote IDs and private SEO text are not forwarded. Helper
exceptions, malformed payloads, identity/status failures and nonzero exits yield
only `preview_status_unavailable`/502 (helper timeout exit 124: 504), never the
supplied error or HTTP status. Authentication retains its fixed existing failures.
No-view status retains legacy payload/HTTP behavior and IDs; streaming download
implementation and raw development-mode auth are unchanged.

## Operator precheck for one manual preview

From the checkout on the service host, use the approved job-reader account
and the release ID from the **combined candidate's** verified manifest:

```sh
python3 scripts/check_preview_readiness.py --expected-release <24-hex-release-id> --check-health
```

The command is read-only. Unknown state, unreadable jobs, an unexpected release
or failed service checks are a reason to stop; do not change job permissions
or force a restart to make it pass. A pass is a snapshot, not a deploy lock or
proof of running image identity. Confirm the running image and synced inactive
workflow separately. It reports local artifact evidence, **not** the last
successful authenticated download. For the actual trial, follow the
[one-run settings in the README](../../README.md#preview-workflow-template).
Only playback verifies the operator's preview.

## Pinned workflow semantics

Target: n8n **2.11.2**, upstream commit
`847f64e664fd0f684614ffcccde53cd8a6d113f0`. The source semantics for that pin
were supplied as verified implementation inputs; tests here are **not** a live
n8n runtime test or independent import qualification.

- HTTP Request **4.2** file response belongs at
  `options.response.response.{responseFormat: 'file', outputPropertyName: 'data'}`,
  **not** top-level `responseFormat`. The HTTP producer supplies the binary.
- Set **3.4** needs `includeOtherFields: true`, `include: 'selected'`,
  `includeFields: ''`, `options.stripBinary: false` to drop all inherited JSON
  while retaining the binary. `includeOtherFields: false` sets `include: 'none'`
  and drops binary regardless of `stripBinary`; Set does not create binary data.
- IF **1** conditions explicitly evaluate `=== true`. Missing/null/string/number/
  object values cannot opt into downloads or uploads through truthy coercion.

`download_mp4` defaults true for existing portal behavior; false/missing/nonboolean
goes directly from `Should Download MP4?` to `Preview Summary`. Both branches
reconstruct allowlisted summary fields and retain job identity independently of
binary. IDs/enums/booleans are validated again; supplied URLs are not forwarded.
`download_path`, when present, is relative and requires the bridge token header;
it is not an unauthenticated browser link or availability approval. `Job Failed`
has a fixed safe error/status, no upstream error text. Upload Summary also avoids
stringifying raw upload responses. Inputs/start/optional-upload HTTP execution
records are **not** promised sanitized; protect n8n execution storage normally.

Upload defaults off; explicit opt-in still uses the existing credential attachment,
private policy, disabled POST retries and QC admission. Its body contains only
`job_id`, `privacy_status`, `made_for_kids`, `dry_run`, `timeout`: SEO overrides
are omitted so the bridge resolves canonical metadata. Older title/description/tag
input fields are retained for template compatibility but do not override metadata.

## Adoption gate and offline checks

Bridge + preview template adoption is **atomic and separately approved**. Pause
clients and preserve the old pair before an authorized rollout; do not import the
new template against an old bridge (it may ignore the view and expose raw status).
Qualify the new bridge view before enabling the template, and roll back both
together. Both generation templates now support the same opt-in caption field;
keep credentials protected, workflow
inactive and upload default off. This document grants no rollout permission.

These offline checks do **not** import or execute the candidate in n8n. Fake-handler tests forbid network
and mock helpers; workflow tests execute actual stored JS expressions with Node
and simulate the pinned IF/HTTP/Set branch contracts, not n8n internals:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_bridge_preview_summary.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_workflow_start_poll_loop.py'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_youtube_upload_workflow.py'
```
