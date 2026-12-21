# n8n Video Factory

This workspace is the source of truth for the local `n8n` service, bridge,
video factory runtime, workflow templates, and rendered video job data.

## Offline synthetic topics: ledger, ranking, shadow, reservations and admission (F1a–F1e)

`scripts/scout_topics.py` provides `init --store`, `ingest --store --fixture`,
`show --store` and `rank --store --as-of` for a private local SQLite store.
It also provides `shadow-context --store --as-of` and
`shadow-evaluate --store --as-of --evaluation-as-of --fixture` for pure,
source-bound synthetic accept/reject/abstain counts and integer fractions.
Evaluation recomputes one acquired current ranking snapshot, not historical
knowledge or a ledger frozen until return. Slate review coverage is not corpus
recall; top-1 intent agreement is advisory, not accuracy. No decisions/reports are
persisted; repeated packets are idempotent and within-packet duplicates refuse.
Costs and autoeligibility remain `not_evaluated`, 14-day qualification `not_run`.
See [shadow protocol, metrics and limits](docs/operations/video-factory-offline-topic-shadow.md).
`init` requires a new store. Strict bounded schema-1
fixtures use `fixture-` IDs and `.example` feed/item URLs; exact batch replay is
read-only, topic declarations are immutable and disagreements remain observations.
`rank --store PATH --as-of YYYY-MM-DDTHH:MM:SSZ` reads existing validated history
without changes and returns up to five fixture topic IDs/hashes/integer coverage
scores/explanation enums. Frozen `synthetic-coverage-v1` awards 10 each for complete
owner, authority and time declarations (maximum 30), not truth or predicted demand.
Unknown editorial/live checks remain `not_run`; autoeligibility is `not_evaluated`.
See [ranking limits and advisory contract](docs/operations/video-factory-offline-topic-scoring.md).
`scripts/select_topic.py` separately provides `init|context|reserve|show`, all
requiring `--ledger`, `--reservations` and a fixture `--namespace`. Context/reserve
require `--as-of`, reserve requires `--fixture`, show requires `--attempt-id`.
A new exclusive private store binds the ledger UUID and both absolute path hashes;
no nested/overlapping stores, copies, moves, adoption or repair. A new reservation
must exactly match one freshly acquired top-five slate. Same-attempt canonical
replay returns its original historical receipt read-only before reranking/source
comparison; changed payloads or same-topic/new-attempt conflicts persist forever
per store. Historical receipts are not current eligibility or authenticated intent.
See [selection storage, packet, crash and privacy limits](docs/operations/video-factory-offline-topic-selection.md).
Python-only `topic_admission.SyntheticTopicAdmission` adds separate private synthetic
daily-count-one/estimated-microUSD accounting, disabled without four explicit
fixture policy/clock/capacity/killswitch injections. New admissions validate an
**existing** reservation read-only, then a fresh selection binding; no upstream
reservation creation, job, release, CLI/env or live adapter. Its original key alone
identifies exact historical replay, returned before current guards/policy/source
comparison. Immutable policy cannot reset counters; pending/uncertain history is
preserved without cleanup/refunds. This is local fixture accounting, not global
admission or real billing. See [F1e API, guard and durability boundaries](docs/operations/video-factory-synthetic-topic-admission.md).
No live collection, live reservations, generation, upload, transmission,
scheduling or publishing is enabled. Ownership, authority and timestamps remain
unverified. See [the contract and safe-storage instructions](docs/operations/video-factory-offline-topic-ledger.md).

## Opt-in offline render benchmark (G1a)

`tests/run_render_benchmark.py --image sha256:<existing-local-image-id>` compares
PNG/JPEG92 × concurrency2/3 on a frozen text/diagram fixture: four warmups and
eight counterbalanced measured cold workers, no production/default changes.
Existing immutable image only, networknone/read-only/non-root and bounded output;
no build/install/pull or live n8n request. Reports retain scoped Node-child wait4
RSS/walls, decode/SSIM/crop diagnostics, **not** aggregate tree RSS or production
recommendations. OCR/phone/n8n-latency/production remain not_run and uploads false.
Reports publish atomically only after final checks; failed provisional artifacts
and bounded private diagnostics persist. Bundled encoder/library provenance is
collected after Node wait4, separately from system diagnostic-tool metadata.
Protocolv3 adds a common encoding-time full601/RGB→limited709 filter, strict
actual-argument/color-tag checks and an independent tiny patch probe. The parent
must run that standalone probe in the pinned image before another matrix; host
pixel tests do not waive missing tags or qualify production color/readability.
The probe gates native output before fixed `/usr/bin/ffmpeg` diagnostic decoding,
reports that decoder separately, and never falls back or postprocesses matrix media.
An exact encoding-only SPS/VUI BSF annotates the real converted stream; copy args
stay unchanged. Direct/final-copy tags and final-copy pixels must pass independently;
the annotation is not transfer-function or ICC conversion.
See [recipe, isolation, measurements and unit-only checks](docs/operations/video-factory-offline-render-benchmark.md).

## Opt-in offline capture profile (G1b)

`tests/run_render_profile.py --image sha256:<existing-local-image-id>` uses public
Remotion `renderFrames` on the unchanged PNG2 fixture (180 source frames120–299,
scale4/3): one warmup/three measured fresh workers, no encoding. It retains all
successful-attempt callback timings/hashes, saves/decodes six PNGs only, and ranks
the true observed top10 with source-frame ties and repeat membership out of three.
Protocolv2 uses native PNG writes to a private 768MiB spool (8MiB/file), not retained
buffers; timings include those writes, not CPU/encoding/streaming/retry history.
Browser close precedes one-file-at-a-time hashing. The physical tmpfs stays1GiB;
a cooperative watchdog and cgroup memory-event diagnostics refuse unsafe runs.
Existing immutable image only; unchanged G1a isolation/guards/atomic publication,
separate strict capture protocol and installed API-byte comparisons, no downloads
or node_modules overlay. Actual run follows parent checks/review. No runtime
changes, n8n latency/OCR/phone/production approval or upload eligibility.
See [recipe, scope, limits and offline tests](docs/operations/video-factory-offline-render-profile.md).

## Opt-in offline bundle reuse trial (G1c)

`tests/run_render_bundle_cache.py --image sha256:<existing-local-image-id>` trials
private completed-output reuse keyed by source/fonts/config/lockfile/browser/image,
recipe, API evidence and admitted stable-public bytes. Webpack caching stays off;
an explicit public directory avoids implicit project-public copying. Cold/hit/
uncached controls and invalidation cases prove reuse by bundle-call counts, not
timing alone. Fresh declared A/B job-asset views reject stale references and never
enter cache entries. Three isolated workers compare sampled PNG stills only;
this is not a production cache, whole-video parity or speedup qualification.
See [recipe, trust boundary and offline checks](docs/operations/video-factory-offline-bundle-cache.md).

## Opt-in offline combined export/mix/metadata pass parity trial (G1d)

`tests/run_export_parity_trial.py --image sha256:<existing-local-image-id>` trials
combining declared sound mixing, bound second-pass loudness normalization, video
stream-copy or deterministic `libx264` export, `FFMETADATA1` format/chapter tags
and `-movflags +faststart` into one output encode/mux pass after a separate
unencoded filtergraph analysis pass (`-vn -f null -`). It proves original-over-derivative
source selection, ISO BMFF `moov < mdat` faststart layout, video packet SHA256
and `SSIM=1.0` parity, loudness/ducking/cue/PCM parity (`2` MP4 write passes and
`1` lossy AAC generation saved), and single-pass dynamic counterfactual drift.
Production export/mix/metadata defaults and upload eligibility remain unchanged.
See [parity checks, counterfactuals and offline verification](docs/operations/video-factory-offline-export-parity.md).

## Opt-in offline Shiki token, diff/line focus and terminal recording trial (G1e)

`tests/run_code_terminal_trial.py --image sha256:<existing-local-image-id>` trials
precomputed Shiki-compatible token artifacts (`shiki-precomputed-tokens-v1`),
unified diff annotations (`context`/`add`/`remove`/`modify`) with progressive beat
line-focus windows, and maintained deterministic terminal recordings
(`terminal-recording-v1`). Arbitrary generated commands, shell metacharacters,
network tools, secret reads and Docker/Podman socket access are refused; approved
fixtures run in a read-only, network-none, non-root container with a clean env
allowlist. Production defaults and dependencies remain unchanged.
See [token schema, command admission and sandbox verification](docs/operations/video-factory-offline-code-terminal-trial.md).

## Opt-in offline ELK layered layout and progressive reveal trial (G1f)

`tests/run_elk_layout_trial.py --image sha256:<existing-local-image-id>` trials
precomputed `org.eclipse.elk.layered` (`RIGHT`, orthogonal routing) graph layouts
with measured node labels (`36px`, `maxLines=2`) and edge labels (`28px`), strict
board-bounds/node-node/edge-label/non-incident-node collision checks (`0` overlaps,
eliminating fixed-slot backward horizontal edges), and preserved explicit node
identities with 100% coordinate and edge-route invariance across progressive
reveal beats. Production defaults and locked dependencies remain unchanged.
See [layout schema, collision checks and progressive reveal verification](docs/operations/video-factory-offline-elk-layout-trial.md).

## Opt-in offline channel analytics grant and minimum-sample guardrail trial (G1g)

`tests/run_channel_analytics_trial.py --image sha256:<existing-local-image-id>`
trials default-disabled read-only channel analytics grant validation
(`https://www.googleapis.com/auth/yt-analytics.readonly`, refusing write/upload
scopes and raw credentials), minimum sample-size and low-view floor guardrails
(`>= 30` qualified videos, `>= 500` views and `>= 2,000` impressions per video,
`>= 25,000` total views), and immutable `F1b` (`topic_scoring.py`) weight
preservation (refusing automatic weight tuning from low-view or qualified
cohorts). Production defaults and `synthetic-coverage-v1` weights remain
unchanged. See [grant rules, sample floors and offline verification](docs/operations/video-factory-offline-channel-analytics-trial.md).


## Services

- `n8n.service` exposes the n8n editor on `http://127.0.0.1:5678`
- `n8n-bridge.service` exposes helper endpoints on `http://127.0.0.1:50092`
- Caddy exposes n8n externally at `https://clawsrv.tail6629b1.ts.net:51443`

Inside n8n HTTP Request nodes, use host address `http://10.0.2.2` to reach
localhost services on the host machine.

## Bridge endpoints

If `N8N_BRIDGE_TOKEN` is set, send it as `X-N8N-Bridge-Token`.

- `GET /health`
- `POST /diagram/render`
- `GET /videojob/status/{job_id}`
- `GET /videojob/status/{job_id}?view=preview` — strict, authenticated allowlist projection
- `GET /videojob/download/{job_id}`
- `POST /videojob/start`
- `POST /videojob/run`
- `POST /videojob/wait`
- `POST /youtube/upload`

## Example payloads

Start a render job:

```json
{
  "topic": "How MCP helps agent workflows",
  "duration_minutes": 5,
  "render_drawio_diagrams": true,
  "telegram_chat_id": "1058994312"
}
```

Render local diagram assets from a structured spec:

```json
{
  "job_id": "job_ab12cd34",
  "base_name": "agent-workflow-overview",
  "export_formats": ["svg", "png"],
  "diagram_spec": {
    "title": "Agent Video Pipeline",
    "preset": "16:9",
    "nodes": [
      {"id": "idea", "label": "Topic", "shape": "rounded", "x": 80, "y": 180},
      {"id": "plan", "label": "Script + Diagram Plan", "shape": "process", "x": 400, "y": 180},
      {"id": "render", "label": "Video Render", "shape": "rectangle", "x": 760, "y": 180}
    ],
    "edges": [
      {"from": "idea", "to": "plan", "label": "brief"},
      {"from": "plan", "to": "render", "label": "assets"}
    ]
  }
}
```

Wait for completion and get the local MP4 path:

```json
{
  "job_id": "job_ab12cd34",
  "wait_secs": 900,
  "poll_interval": 5
}
```

Upload a rendered MP4 to YouTube:

```json
{
  "job_id": "job_ab12cd34",
  "privacy_status": "private",
  "dry_run": false
}
```

Passing `job_id` is preferred: the bridge resolves the completed job's YouTube-ready output and generated SEO metadata. New uploads require current, qualified QC bound to that media and metadata; unreviewed title/description/tag overrides are rejected. Direct `file` inputs remain accepted within the allowlist (`/tmp` by default), but must satisfy the same job/artifact QC contract. Dry-run planning is not approval.

The repository bridge upload route accepts **private uploads only**; public or unlisted requests are rejected. Publishing is a separate operator action after review. The standalone CLI retains privacy options for planning, but its actual uploads also require QC-bound reviewed private metadata; `--force` or privacy flags cannot grant QC/publication approval. Repository changes require deployment before live services adopt them. **No production QC profile is approved yet, so the new repository gate blocks all new uploads until qualification.**

Example diagram response:

```json
{
  "ok": true,
  "drawio_file": "/tmp/n8n-diagrams/job_ab12cd34/agent-workflow-overview.drawio",
  "exports": {
    "svg": "/tmp/n8n-diagrams/job_ab12cd34/agent-workflow-overview.svg",
    "png": "/tmp/n8n-diagrams/job_ab12cd34/agent-workflow-overview.png"
  },
  "warnings": [],
  "used_drawio_cli": true,
  "output_dir": "/tmp/n8n-diagrams/job_ab12cd34"
}
```

## Recommended n8n workflow shape

1. Trigger from `Schedule`, `Webhook`, or Telegram later when you have a public webhook URL.
2. Build research/title/script metadata in n8n or via a separate LLM step.
3. Use an LLM or agent node to decide whether a scene needs a diagram and emit a `diagram_spec` JSON object.
4. For external/manual diagram generation, call `POST http://10.0.2.2:50092/diagram/render` to create `.drawio` plus `SVG`/`PNG` assets.
5. For integrated renders, call `POST http://10.0.2.2:50092/videojob/start` with `render_drawio_diagrams: true` so the video factory generates section diagrams during the render pipeline.
6. Carry the returned job metadata and later status fields forward in workflow data.
7. Use n8n `Wait` + `HTTP Request` to poll `GET http://10.0.2.2:50092/videojob/status/{job_id}`.
8. When complete, call `POST http://10.0.2.2:50092/videojob/wait` once to download the MP4 to `/tmp`.
9. Check quality before uploading.
10. Call `POST http://10.0.2.2:50092/youtube/upload` with the `job_id` to upload privately for review. Keep n8n POST retries disabled until the deployed identity/delivery chain is live-qualified.
11. Notify via Telegram, email, or another n8n node.

Integrated draw.io rendering is now opt-in through `render_drawio_diagrams`. The video factory still falls back to its built-in diagram renderer if a draw.io export fails for a section.

## Preview Workflow Template

Use `workflows/video-factory-run-and-preview.json` when you want the simplest portal-friendly manual workflow:

1. Edit `Video Inputs.topic` in the n8n portal.
2. Run the workflow manually.
3. `Start Video Job` queues the render, then a `Wait` + `Check Status` loop polls until the job completes. Full renders use PNG frames at a default scale of `4/3` (2560×1440); multi-minute videos can still take tens of minutes on this CPU host.
4. `download_mp4` defaults to `true` for compatibility. Only literal boolean `true` runs `Download MP4` through the authenticated bridge; every other value goes directly to `Preview Summary` without fetching media.
5. Both branches retain the validated job ID and an allowlisted summary. The download branch also retains the producer's binary `data`; the job-only branch needs no binary. QC enums are **reported_unverified**, SEO title/thumbnail/pinned-comment fields are presence-only **unassessed**, and upload eligibility is always false. A relative download descriptor requires header auth; it is not a browser link, availability check or approval.
6. `upload_to_youtube` defaults to **false**. Explicit literal `true` sends only the job ID and private upload controls; title/description/tags come from the bridge's canonical job metadata, not summary/input overrides. QC still gates admission; publishing is separate.

**One combined preview:** After the matching release and inactive workflow have
both been adopted, set `captions_enabled: true`, `target_duration_seconds: 60`,
`duration_minutes: 0`, `background_music: false`, `download_mp4: true`, and
`upload_to_youtube: false`. Use a short topic without conflicting duration
instructions. Check the actual output of **Video Inputs**: older pinned output
must be updated or unpinned to include the caption toggle. Run the whole
workflow once, open binary `data`, and listen while checking code, diagram
labels, captions and transitions at phone size. The summary's requested and
measured seconds are producer-reported timeline values, not an MP4 probe or a
guaranteed duration. See the [operator precheck](docs/operations/video-factory-preview-summary.md#operator-precheck-for-one-manual-preview).

The status poll opts into `?view=preview`; legacy status without a view and
streaming downloads are unchanged. Adopt the **bridge and template atomically**
under separate approval: an old bridge does not enforce this view. The workflow
targets pinned n8n **2.11.2**, HTTP Request **4.2**, Set **3.4**, IF **1**.
Repository tests execute JavaScript expressions and simulate branches; they do
not execute a live n8n workflow or prove the current candidate is deployed.
See [preview operations and adoption
gates](docs/operations/video-factory-preview-summary.md).

For one deliberate feature-coverage test, run **Video Factory - Fixed Lease
Showcase Preview** from the manual trigger (not **Execute step** on Download
MP4). The workflow is inactive and unpinned, has no upload branch, and sends
the explicit `lease-showcase-v1` preset. The backend uses a fixed synthetic
storyboard: request flow, Shiki code, ELK reveal, approved terminal playback,
worker scaling, recovery and a bounded Three.js segment, with captions and
thumbnail generation. It does not ask a script model to invent the shots;
the TTS stage still uses the configured provider and may cost money. The
summary reports whether all inputs were prepared, not whether WebGL fell back
to 2D or whether playback passed. Check the finished MP4. For a custom topic,
use the normal workflow: the planner picks applicable scenes; expensive 3D is
not an automatic default or enabled by generated text.

Keep using `workflows/video-factory-start-render.json` if you want a lighter start-only workflow that returns quickly with a `job_id`.

### Creative briefs

Both templates expose `audience`, `key_points`, `tone`, `draft`, `background_music`
and `delivery_targets` in **Video Inputs** and forward them through the bridge
and helper to the API. New templates default to full-quality rendering, no music
and `delivery_targets: []`: set `["telegram"]` as well as a chat ID to request
Telegram video delivery. Private YouTube upload remains a separately gated step.

The CLI accepts the same optional fields on `start` and `run`:

```bash
python3 scripts/videojob.py start --topic 'Safe deployment rollbacks' --duration 0 \
  --brief-json '{"audience":"Platform engineers","key_points":["Rollback safety"],"tone":"Practical","draft":false,"background_music":false,"delivery_targets":[]}'
```

Explicit `false` and `[]` are preserved. Omitting the fields (or supplying `null`)
keeps API defaults, including legacy chat-only Telegram delivery. The CLI's
active-job reuse includes the brief, so a changed brief cannot silently reuse an
older in-flight job. The API's existing identity check still rejects changed
briefs under one idempotency key.

Configure script credentials in the factory service's `OPENROUTER_API_KEY`;
helpers no longer copy their environment key into API requests. Direct API
callers retain `openai_api_key` as a legacy **script-key** fallback, not a TTS key;
the service key takes priority. Credentials and request-identity overrides are
not accepted inside `--brief-json`. Deploy helpers, service configuration and
templates together; these repository changes do not modify live workflows.

Seed sources, narrative spines and second-based targets are described below.
Brief transport does not certify source credibility. Final-text diagnostics and
fail-closed upload admission are described below; production qualification is
still pending.

### Narrative spine and second targets

`spine_template` is optional: use `how_it_works`, `walkthrough`, `comparison`,
`release_explainer` or `incident_analysis`; empty/null keeps automatic structure.
The selection is validated, persisted and supplied to both architect and script
prompts. It steers structure, not factual or visual-quality approval.

`target_duration_seconds` accepts an integer from 60 to 600, or zero/null for
the existing minute/topic/architect auto behavior. Set `duration_minutes: 0`
when supplying seconds. Matching explicit units are allowed; conflicting
positive minute/second values return 422 instead of choosing one silently.
Explicit seconds override a duration mentioned in the topic.

Both fields are available in Video Inputs, bridge bodies and CLI `--brief-json`.
For example, with CLI `--duration 0`, use
`{"spine_template":"comparison","target_duration_seconds":181}`.
Second targets survive persistence, queue/requeue and fractional-minute script
budgets without rounding down to whole minutes. Architect auto decisions persist
both units atomically. Empty spines and the derived second mirror do not change
legacy request hashes; equivalent 120-second/two-minute requests share identity.

These are requested narration-budget targets, not guaranteed encoded durations.
Authoritative processed-audio timelines (`timeline.json`) and deterministic
token-range visual beat sheets (`beats.json`, `beats-v1`) bind section and beat
boundaries to integer frames and 48 kHz samples; final duration/loudness QC
remains D3 work.

### Research provenance

The repository default for `VIDEO_FACTORY_RESEARCH` remains off; live settings
are unchanged. When enabled, the stage saves a private, atomic `research.json`
(schema 2), including unsuccessful/unverified attempts. It distinguishes Tavily
`raw_content` from search snippets: snippets need a successful Jina extraction
and are never used as fetched evidence on their own.

The ledger stores bounded extracted-text snapshots (4000 characters by default,
maximum 20000), stable source IDs, SHA-256 hashes, retrieval method/time,
provider-reported publication metadata and owner/tier information. Unreported
final URLs, publication dates and versions remain unknown, not inferred. HTTP
provider/reader responses are capped at 2 MiB. Snapshots are not full-page archives.
Retrieval time is local provider-response ingestion time, not a certified origin
crawl time.

Each claim needs source IDs and exact, contiguous excerpts. Validated supports
retain Unicode-codepoint offsets and snapshot hashes; duplicate unchanged claims retain
one claim ID with multiple supports. Secondary grounding requires known distinct
owner groups, not two URLs from one vendor; identical mirrored text does not
establish independence. The conservative owner registry lives in
`video-factory/app/video_factory/stages/research.py`. Unmapped sites, unapproved
repository publications and shared paper platforms remain review-only; a
preferred-domain setting alone does not grant authority. Source/project ownership
additions need code review; repository exceptions follow the policy below.

Unverified claims no longer become grounding key points. Description attribution
rechecks snapshot hashes, IDs, exact spans and current ownership policy for the
selected grounding claims. Legacy/incomplete ledgers and unused fetched URLs do
not automatically populate a Sources block. No bulk migration or rewrite of
existing job artifacts is performed by this repository change.

**This is excerpt provenance, not factual certification.** Semantic claim support,
final spoken/on-screen/SEO validation and
production qualification remain pending. URL checks here are structural,
not a qualified DNS/redirect/subresource network boundary. Caller seed-URL
fetching is accepted only through the opt-in strict acquisition path below.

### Controlled source acquisition and seeds

The repository's `VIDEO_FACTORY_RESEARCH_STRICT_FETCH` default is **false**;
changing it in the repository does not alter live services. With both research
and strict acquisition enabled, discovered and seed URLs use the same bounded
public HTTP(S) reader instead of provider-managed text. Explicit seeds skip
Tavily discovery; source distillation still uses the configured script provider.

Set `seed_sources` to at most eight public URL strings in Video Inputs, the
bridge body or CLI `--brief-json`. Empty/omitted seeds preserve legacy request
identity. Nonempty seeds require enabled strict research before a new job is
created, participate in idempotency/reuse, and never fall back to provider text.
Existing job identities remain discoverable if strict mode is later disabled.

The static reader runs with Python site customization disabled in a child
process without service credentials, proxy variables or cookies. A 35-second
process deadline covers DNS as well as sockets. Every DNS answer must be public;
the connection pins a numeric address while retaining hostname/certificate TLS
verification. Up to three redirects are rechecked for URL/domain/DNS policy,
loops and TLS downgrades. Responses require supported text/HTML types, identity
encoding and at most 512 KiB; extracted text is bounded to 20000 characters before
the research snapshot limit. Scripts, frames, images and other subresources are
not executed or fetched. Access challenges fail closed, not bypassed.

Controlled snapshots record the observed final URL/redirect chain, body hash and
`public-pinned-v1` policy; strict attribution rejects provider-managed caches.
No live acquisition or production/browser qualification is implied by the offline
fixtures. Browser capture needs the separate D2 isolation/egress tests. Provider
mode remains available but does not accept caller seeds; rollout and paid/live
provider qualification remain separately approved operations.

### Repository publisher and content policy

`video-factory/app/video_factory/repository_sources.py` contains the reviewed
publication profiles. Authority requires an exact project, approved immutable
commit and selected file classified as documentation or release notes. Controlled
`text/plain` acquisition is required; provider-managed text and repository HTML
views cannot gain that authority. Domain preference alone still cannot approve a
hosting platform, arbitrary repository, fork, branch, commit or document path.

Initial historical profiles, checked using public read-only ref/path metadata on
2026-11-06 (**not latest/supported-version recommendations**):

| Project | Reviewed ref → pinned commit | Selected files |
|---|---|---|
| `kubernetes/kubernetes` | `v1.30.0` → `7c48c2bd72b9bf5c44d21d7338cc7bea77d0ad2a` | `README.md`; `CHANGELOG/CHANGELOG-1.30.md` |
| `prometheus/prometheus` | `v2.52.0` → `879d80922a227c37df502e7315fad8ceb10a986d` | `README.md`; `CHANGELOG.md` |

Approved display/tag URLs are mapped to pinned raw files before acquisition.
Both submitted and canonical hosts must satisfy allow/exclude policy; the
submitted URL and normalization policy are recorded separately from the actual
redirect chain. Redirect targets still undergo all network checks. Cached
publication metadata is recomputed from current policy, so revoked profiles stop
attribution rather than trusting an old publisher/tier label.

The author role is **project publication**, not an inferred individual. Snapshot
metadata records publisher, revision and content type, with individual authorship
unknown. It does not assert a verified signature. Issues, comments, discussions,
PRs, wikis, gists and supplied maintainer-looking names never grant automatic
project authority. The two initial projects retain the same conservative owner
group, so separate repositories do not establish independent corroboration.

GitLab parsing is tested with an explicit synthetic profile; no GitLab project is
approved by default. Adding projects, revisions, authorship roles or file scopes
requires reviewed evidence and tests. Origin policy does not certify excerpt
meaning, factual truth, currentness or production upload readiness.

### Claim references through script and composition

New scripts carry `claim_schema_version: 1`, a server-owned compact
`claim_catalog` (initial `claim_id`/`text` pairs), and an explicit `claim_ids` list
on every section. The catalog comes only from currently revalidated research
claims selected for the grounding brief. IDs continue to bind the initial
normalized claim text; paraphrasing narration does not rename the ledger claim.
Renderer props contain the compact catalog, not source documents, support
excerpts, provider credentials or upload-session state.

Generation, normalization and composition reject malformed, duplicate or dangling
references. Tracked cached scripts must match the current revalidated catalog;
their stored catalog cannot authorize itself when research is missing or invalid.
Invalid initial/cached links fail before audio/provider work downstream of script
generation. Internal claim/source identifiers cannot be narrated.

Expansion and polishing are text-only transactions: section identity, order and
claim metadata remain server-owned. Responses with missing/duplicate/unknown
sections, dropped/reassigned claim sets or dangling IDs are rejected without
partially mutating the original. Rewriters do not need to echo `claim_ids`; valid
text edits retain copies of the original references. Python payload construction
and actual TypeScript normalization/Root metadata preserve valid links and reject
invalid props without changing the section timing calculation.

Description attribution selects only referenced, currently revalidated claims.
An empty reference selection never falls back to all research sources, and
untracked legacy diagnostics do not acquire a Sources block from a nearby ledger.

Historical scripts without claim metadata remain diagnostic
`claim_linkage: legacy_untracked`; no catalog is retroactively attached to imply
verification. `claim_linkage: tracked` means reference integrity only. Empty
reference lists do not prove that a section makes no factual assertions, and
retained IDs do not prove a trimmed/paraphrased statement is supported. Semantic
coverage still requires qualified model/human review; deterministic diagnostics
and fail-closed upload admission are described below.

### Content classifications and final-text diagnostics

Sections may declare `content_kind`: `factual`, `explanatory`, `illustrative` or
`unknown`. Missing values remain unknown (including old caches); invalid values
fail validation. Mixed real-world assertions belong under factual. Rewriters
cannot change a section's classification, and composition preserves it.
Illustrative sections require an explicit hypothetical/fictional spoken cue and
carry a persistent **Illustrative example** label in both visual layouts. Neither
the cue nor the label proves an allegation is fictional or waives evidence.

Each run privately/atomically saves exact `_prepare_tts_text(...)` output in
schema-1 `prepared_tts.json` before audio work and uses that same text for new TTS
calls. `final_text_checks.json` is recomputed before audio and again after props
and SEO exist. Its schema/checker version, per-input SHA-256 hashes and combined
digest bind script, revalidated selected claim evidence, prepared text, composition
and SEO. Old stored check results never authorize a new run.

Checks flag missing factual references, unmatched numeric quantities/units in
each section's own referenced claims, ledger numbers missing from their exact
support excerpts, preparation-added numbers and composition metadata changes.
Visible titles, bullets, code/config/commands, table cells, comparison values and
diagram labels are inspected, along with video titles/subtitles and all generated
SEO/thumbnail-hook fields. No content kind disables those checks. URLs and
chapter timecodes are excluded from numeric extraction; chapter titles are not.
Digit quantities, versions, currencies, common units and English zero through
nineteen are handled conservatively, not complete mathematical/numeric language.
Lexical matching does not check entity, polarity, meaning or unit conversions.

Every check states `pass`, `fail`, `unknown` or `not_run`; missing composition/SEO
is explicitly not run during preflight. Preparation changes and unknown labels
remain unresolved. By default semantic critic and audio-fidelity checks are **not_run**;
matching text does not prove that an existing audio cache actually speaks it.
The overall report is **fail or unknown**, never an upload approval, and always
has `upload_eligible: false`. Status exposes the result/digest for review.

These are draft diagnostics, not upload approval: a diagnostic draft may finish
rendering while its text report fails. The separate upload gate below refuses
unqualified artifacts. Model calibration, measured duration/audio-cache binding
and rendered-pixel/OCR qualification still require later plan work. No production/provider/media or visual
qualification is implied by the offline/stubbed tests.

### Input-bound semantic critic (opt-in, uncalibrated)

`VIDEO_FACTORY_SEMANTIC_CRITIC` defaults to **false**, with no live setting change
implied by this repository code. `VIDEO_FACTORY_CRITIC_MODEL` defaults to the
configured polish model. Enabling a paid/live critic requires separate approval
and model calibration; no model calls are performed by the offline fixtures.

When enabled, the critic runs once final prepared narration, composition and SEO
are available. A private `semantic_input.json` packet contains their exact text
surfaces and the current selected claims/exact excerpts, not service credentials.
Input hashes, prompt version/hash and packet digest bind every verdict. Both
claims-to-excerpts and surfaces-to-allowed-claims require complete individual
reviews. Missing/duplicate/invented entries, stale hashes, fabricated support IDs,
unsupported claim reuse and factual narration dismissed as non-factual are invalid.
The separate system rubric treats source text as untrusted data, explicitly
checks polarity/entities/scope/currentness/quotes, and compares prepared speech
with its script. Labels cannot excuse real-world allegations or unverified code.

There is no automatic rewriting or evidence expansion. Bounds are **96 surfaces**,
**128 KiB** input JSON, **8192 output tokens**, **64 KiB** response JSON and a
**90-second HTTP timeout**, with SDK retries disabled. Oversize inputs remain
unknown rather than being silently truncated/chunked. These are request bounds,
not a calibrated dollar budget or a hard wall-clock process deadline.

`semantic_review.json` is the latest private summary. Canonical per-input/model
attempts live under private `semantic_reviews/`; a pending record is written before
the call. Exact-input cached responses must pass full current validation again;
corrupt, failed or uncertain attempts remain unknown without a fresh paid retry,
even if inputs were changed and later restored. A changed input, prompt or model
requires a distinct review. Uncertain attempts require operator reconciliation,
not automatic deletion/retry. Disabling the critic does not borrow an old approval.

Semantic status is `reviewed` for complete opinions finding no issue, `fail` for
unsupported content, or `unknown` for ambiguity, invalidity, refusal, truncation or
provider/budget failure. `reviewed` is **not pass/certification**: `calibrated` stays
false, the combined report remains fail/unknown, audio fidelity remains not_run,
and `upload_eligible` stays false. Deterministic failures cannot be overridden.
The human-authored semantic corpus tests this contract with stubbed responses,
not actual reasoning quality. Live calibration, human review and production grader
qualification remain unfinished plan work; upload admission now fails closed.

### Sentence-aware refitting and optional rewrite budgets

New narration is fitted after normalization, expansion and polishing, before the
final script is persisted or prepared for TTS. The fitter keeps complete sentence
prefixes, conservatively handles abbreviations/decimals/versions/quotes/code and
does not invent a period at a word cutoff. It never drops/reorders sections or
changes their claim IDs/classifications. An oversized first sentence, ambiguous
boundary or detected protective qualifier in a removed suffix leaves the text
intact and over-budget; it is not silently made to appear fitted.

Private `narration_fit.json` records all three phases, text/projection hashes,
word budgets and reasons. Final-text checker `final-text-v2` binds the current
duration policy/audit and checks both final-script and exact prepared-speech word
counts before audio and after SEO. Overflow fails the diagnostic; underfill and
missing/stale fit history remain unknown. Cached scripts/audio are inspected,
not silently refitted to new text. Semantic review input hashes include the
duration policy, so changed fitting targets invalidate old review bindings.

This is estimated word-budget fitting, not exact encoded runtime, natural-language
proof of safe cuts or measured audio alignment. The qualifier heuristic is
deliberately conservative and incomplete; semantic/human review remains required.
No padding, infinite corrective loop or extra refit model call is introduced.

Optional expansion/polish now require both service-side settings:

- `VIDEO_FACTORY_REWRITE_BUDGET_USD`: approved per-job reservation limit (default
  **0**, so optional paid rewrites are skipped).
- `VIDEO_FACTORY_REWRITE_MODEL_PRICES`: JSON object mapping exact model IDs to
  `input_per_million` and `output_per_million` nonnegative decimal USD ceiling
  values. Default `{}` means unpriced and skipped; no prices are inferred/fetched.

The caller must separately approve/qualify those ceilings for the actual route;
repository implementation is not that approval. This policy covers narration
corrections only, **not initial generation, research, SEO, critic or TTS spend**.
Conservative reservations use prompt UTF-8 bytes plus 1024 framing tokens and the
8192-token output cap at configured ceilings. They are local accounting under
operator assumptions, not authoritative tokenization, a provider bill or a hard
dollar guarantee if a configured rate/route is wrong.

Private `narration_rewrite_budget.json` reserves before the request, allows at most
**one expansion and one polish for the entire job**, and never refunds uncertain,
failed, truncated or rejected responses. Requeues/input/model changes do not reset
the operations. Requests cap prompt text at **64 KiB**, output at **8192 tokens**,
response text at **64 KiB**, and HTTP timeout at **90 seconds**, with no SDK retries
or provider fallback loop. Missing/unpriced/insufficient/corrupt budgets skip the
optional rewrite and retain original narration; corrupt state is not overwritten.
This timeout is not a process wall-clock deadline. No live settings were changed.

### Speech-result contract, pronunciation mapping, and byte provenance

`video_factory/providers/tts.py` defines the stdlib schema-1 speech-result,
pronunciation-mapping (`prepare-tts-v2`), character-to-word alignment, and
per-section receipt contracts consumed by the TTS pipeline.

Before synthesis, `build_prepared_tts` writes `prepared_tts.json` with
`preparation_version: "prepare-tts-v2"`, `glossary_version: "command-glossary-v1"`,
and `glossary_sha256`. Each section record binds `display_text`, spoken `text`,
their SHA-256 digests, sorted non-overlapping `pronunciation_mappings`
(`filler_opener`, `initial_capitalization`, `spaced_acronym`, `phonetic_fix`,
`inline_shell_command`, `quoted_shell_command`, `plain_shell_command`,
`command_pronunciation`, `ctl_suffix`, or `custom_preparation`), and tokenized
spoken `words` with `spoken_span`, `display_span`, `display_text`, and
`mapping_id`. `reconstruct_spoken_text` and `validate_prepared_spoken_section`
verify that applying the recorded mappings to `display_text` reconstructs
`text` byte-for-byte, and `stages/critic.py` fails `prepared_section_identity`
if any mapping or word span is tampered. Visual payload fields (`code`,
`command_list`, `config_snippet`, `diagram_nodes`) remain literal in
`props.json` while `generate_subtitles` uses the prepared spoken text (or
validated `normalized_alignment` word cues when present).

For providers that return character timestamps, `normalize_raw_character_alignment`
and `aggregate_character_alignment` validate exact character coverage of the
prepared spoken text, monotonic non-negative character and word bounds, and
optional audio duration ceilings, producing schema-1 word-level
`normalized_alignment` records and `build_aligned_subtitle_cues` (`timing:
"word_aligned"`). Current MP3-only adapters (`openai` and `edge-tts`) collect
no timestamps, so `timing_capability: "none"`, `raw_alignment: null`, and
`normalized_alignment: null` remain strictly enforced for them; non-null
alignment on an MP3 adapter or empty/mismatched/symlinked artifacts fail closed.

Before silence trimming and loudness normalization mutate `audio/section_N.mp3`,
the pipeline archives raw provider bytes to private `audio/raw/section_N.mp3`
(`0600`) and writes private `audio/section_N.speech.json` receipts plus a
job-level `speech_provenance.json` summary. Each receipt binds both raw provider
bytes and post-normalization `audio/section_N.mp3` bytes, records the requested
filter string and `normalization_outcome` (`applied_unmeasured`, `failed`, or
`unknown`), and keeps `timing_transform: null` and `verification` (`decode`,
`speech_fidelity`, `alignment`) explicitly `not_run`.

All sections in a fresh run must keep one `(provider, model, voice)` tuple; any
mid-job provider, model, or voice drift fails at the audio stage before
Remotion rendering. When `audio_cached` is true, `summarize_speech_provenance`
restores `(tts_provider, tts_model, tts_voice)` only when every section has a
current `byte_bound` receipt matching current `prepared_tts.json` text, raw and
processed MP3 hashes, and one consistent identity. Legacy caches without
receipts stay `legacy_untracked` and edited/tampered/mixed caches become
`invalid_or_stale`, with `tts_provider`, `tts_model`, and `tts_voice` kept
`null` instead of assuming `edge-tts`. Byte provenance does not certify audio
decode, speech fidelity, alignment, cache-reuse safety, or `upload_qc.json`
eligibility.

### Phone-first visual beat renderer

The native Remotion scenes use `src/theme/tokens.ts` on the 1920×1080 design
canvas: 36px body, 28px secondary, 52px compact headings and 96px stats. The
1600px primary panel occupies roughly 83% of the canvas width inside a 1728px
safe frame. `validateTextDensity` is a conservative wrapping estimate, not OCR
or browser/phone certification. Over-dense content fails with a refit error;
it is not silently reduced to small type or abbreviated.

`props.json.render_timing` is the compact projection of validated `timeline.json`.
Actual composition scheduling and Root metadata honor its exclusive frame bounds,
audio placement, optional cold open and ≤1s stinger. Old props without the field
retain the previous intro/padding/outro arithmetic. Per-section `beats` select
visuals on those absolute intervals, never guessed cue strings or new offsets.

`CameraFrame` keeps modest pushes/pans within the safe frame; `ProgressiveFocus`
highlights exact code lines, terminal commands, comparison/table rows and diagram
nodes. Code windows keep literal source, blank lines and 1-based line numbers,
can reach beyond line 12, and state their visible range. There is no partial
character typing or invented terminal output. Diagram nodes **and edges** must
be supplied and valid; missing, ambiguous, over-dense or placeholder topology
cannot synthesize a keyword graph. Missing topology yields a labeled concept
preview, not fake connections. Renderer-side invented config snippets are removed.

`QuoteCard` accepts only an exact substring of a currently excerpt-matched
`visual_evidence` entry; source title/domain are public attribution and source ID
stays DOM metadata. `KineticStat` accepts only a numeric value from the linked
claim's token set and animates presentation, not fabricated intermediate values.
Missing evidence is an explicit preview diagnostic. The badges say provenance/
claim linkage, **not verified truth**; rights remain review-required. Visible
beat/card/wordmark text is included in final-text consistency checking.

Optional `logo_row` inputs use neutral text badges only: exact name,
`asset_kind: "text_badge"`, `trademark_notice` and `attribution` are required.
No logo images are inferred/downloaded, and metadata does not imply permission
or endorsement. Actual branded art requires separate cleared assets and review.
Existing raster/draw.io assets are not text-size/OCR qualified by native tokens.

For a provider-free browser smoke using an **existing immutable development
image** (no pulls, networking, credentials or live job mounts):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_phone_first_preview.py --image sha256:<existing-development-image-id>
```

This freezes source and synthetic props in a new `/tmp/opencode` directory,
renders seven 1440p stills plus a 180-frame visual-only H.264 clip, fully decodes
the clip, and makes 640×360 samples. Reports record exact source/browser hashes
and `operator_visual_approval: not_run`. Unit/React checks, developer inspection
and synthetic renders do not approve a reference episode, phone readability,
speech alignment, rights or production upload. Existing qualification gates remain.

### Offline source receipts (D2a, diagnostic drafts only)

`stages/evidence.py` accepts a supplied HTML snapshot only when its bytes match
the controlled research source's `body_sha256` and a currently revalidated claim
support. Initial URL scope is exactly the Python 3.11 asyncio-task documentation.
`offline_snapshot` does **not** mean a live site was visited; `offline_fixture`
explicitly labels synthetic HTML. There is no capture API or automatic crawler.

The broker launches an existing immutable image with rootless Podman, UID/GID
1000, no capabilities, read-only rootfs, bounded tmpfs/CPU/memory/pids/lifetime,
and **network=none**. `--userns=host` reuses the rootless engine's namespace,
not privileged host execution; the worker independently checks its rootless UID
map. Only a fresh, bounded read-only handoff is mounted. Image bytes return over
bounded stdout, with no host-writable capture mount or runtime credentials.
Browser requests/scripts/downloads/service workers are denied independently.

Capture refuses active navigation/embeds, walls/challenges, ambiguous/changed/
hidden or occluded excerpts, missing images/styles/fonts and detected incidental
email/token text. It performs no wall bypass, cosmetic cleanup or PII redaction;
refusal means no accepted artifact. These checks are conservative diagnostics,
not exhaustive privacy review. Exact, case-sensitive, whitespace-normalized
cross-node DOM ranges yield crop/DPR/pixel rectangles. PNG CRCs and bounded full
scanline decompression, hashes, geometry and receipt digest must all validate.

Local opt-in verification, with no browser download or live source request:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_source_receipt_check.py --image sha256:<existing-development-image-id>
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_evidence_shot_preview.py --image sha256:<existing-development-image-id> --receipt-report /tmp/opencode/<capture-check-dir>/report.json
```

The security harness uses a real loopback sentinel and tests denial **without**
the URL validator or CSP; it also exercises private/metadata/IPv6/DNS/subresources,
scripts and a redirect that must never be reached. This is a deny-all boundary,
not public-egress/rebinding or live-site qualification. Reports retain exact
source/browser hashes and a full FFmpeg PNG/clip decode.

For a local draft, the validated PNG/JSON pair lives in `job_dir/evidence/`.
The pipeline rechecks current source/support and local bytes before staging only
the image into `public/generated/<job_id>/evidence/`. No HTML or full manifest is
made public. The planner requires explicit draft mode and validated protocol
fields, never an absent/self-declared `status: pass`. `EvidenceShot` shares one
pixel-space transform for image/highlights under the camera and shows offline,
OCR and rights/privacy status. Invalid/unavailable screenshots fall back only to
a current native matched quote, otherwise an explicit missing-evidence diagnostic.

**OCR is not configured and stays `not_run`; live-site verification is false.**
Rights/privacy/human review are not run, and offline receipts are always preview-
only. Final-text QC explicitly fails screenshot production qualification even
if a receipt self-claims a pass. Screenshot pixels never become model instructions
or prompt inputs; checked title/excerpt strings remain current research text.
The production upload-profile registry remains empty. Live acquisition, genuine
OCR, official-site, privacy/rights, phone/reference-episode and upload qualification
are separate, unapproved gates.

### Offline visual diagnostics (D3a, advisory only)

After master verification the pipeline writes private `quality.json` using
`stages/qc.py`. It binds the current master, `timeline.json` and `props.json`,
requires matching timeline/renderer beat schedules, and samples:

- The first/last frame and both sides of scene and beat boundaries (exclusive
  end means `end_frame - 1`, never a nonexistent final frame).
- Every scene/beat midpoint, each section's longest hold, and its highest static
  text-load estimate, including explicit code-focus windows beyond line 12.

Text load is a conservative source-field estimate, **not** rendered-pixel/OCR
measurement or an exhaustive search for the worst animation frame. Sampling is
deterministic, deduplicated and capped at 240 frames. Caps retain spread-out
scene/longest/worst-text priorities; omitted frame indices are recorded and
coverage becomes `unknown`, never a full-coverage pass.

Before extracting, FFprobe checks the actual decoded video frame count and every
presentation timestamp against the 30 fps timeline. Wrong-FPS, shifted/VFR,
short/extra or malformed media cannot silently resample into apparent alignment.
FFmpeg selects exact frame indices with frame-rate resampling disabled, scales
to 640×360 without cropping/distortion, and drops inherited metadata. Full PNG
decode checks cover every sample and 2×3 paginated contact sheet. Private
`quality/visual-*-complete/` artifacts include PNGs and an offline HTML index with
frame/time/reason and page/row/column mappings. The sheet does not shrink each
tile below 640×360; open individual samples at native size for review.

Reports store per-check `pass` / `fail` / `not_run` / `unknown`, tool versions,
input/plan/artifact hashes and evidence. A technical `diagnostic_status: pass`
means extraction/contact-sheet generation succeeded—not that the video is
publishable. Overall `status` remains `unknown` (or `fail` on diagnostic failure),
`advisory_only` stays true and `upload_eligible` is always false. Local OCR,
operator/semantic visual review and production audio qualification stay unresolved.
The standalone visual writer leaves audio unrun; finalization attaches the current
separate D3b engineering-mix result described below.
`quality.json` is **not** `media_qc.json` or a qualified upload grader.

Expected tool/input/storage/coverage failures are recorded without blocking a
diagnostic download. Stubbed/unverified master media never generates pretend
PNG passes. Reruns do not trust old quality reports; changed upstream inputs
invalidate `quality.json`, while prior review images are retained. Only a unique
failed temporary attempt is cleaned up; no retention timer is enabled. Work is
bounded by frame/JSON/sample/output limits, subprocess deadlines and a 512 MiB
free-space floor in addition to the pipeline's existing admission policy.

#### Optional offline OCR diagnostics (D3e, uncalibrated)

`VIDEO_FACTORY_LOCAL_OCR=1` opts the visual writer into `stages/ocr.py` (default
off). Only an **already-installed** local Tesseract executable with `eng` data
is used; nothing installs, downloads or calls a provider. Missing engine/language
is explicitly `not_run`; process, schema, PNG or binding errors are `fail`.
The command is `tesseract <PNG> stdout -l eng --psm 6 tsv`. Execution uses a
credential-free fixed environment, one OpenMP thread, a 60-second shared deadline,
3 seconds per process, 256 KiB combined output per process, 4096 TSV rows and at
most 24 phone samples. All paths must be safe local retained phone PNGs. Current
master/timeline/props/plan/sample hashes and full bounded PNG decoding revalidate
before/after execution; stale reports are never cached as success.
The shared deadline includes pre/post input validation, binary hashing, PNG
decoding, plan reconstruction and OCR parsing/execution. Local regular-file reads
and hashes use at most 64 KiB chunks, with time checks before/after reads and
validation steps. Caps are 4 GiB per master, 2 MiB per JSON, 128 MiB per executable
and 1,217,536 bytes per PNG. Expiration rejects the result and clears statistics.
These are cooperative checks between bounded local IO/CPU steps, **not a guarantee
that a blocked disk syscall can be interrupted at 60 seconds**; late-returning IO
is rejected immediately on return. Report persistence is outside the diagnostic
deadline.

Private `ocr_diagnostics.json` stores current input/policy/binary hashes, a bounded
numeric engine version, counts, confidence/word-box statistics and uncalibrated
concern flags, **not recognized text, recognized-text/TSV hashes** or raw engine
output. Parsed words are counted then discarded, not collected for later use.
`quality.json` binds that report and records `local_ocr` independently of visual
extraction. TSV accepts the official 12-column header, bounded hierarchy/geometry,
word-level confidence 0–100 and non-word confidence −1. Small boxes (<10 px) or
low confidence (<60) are heuristics, not calibrated readability judgments; no words
is not proof of blankness. Capped/omitted samples leave coverage `unknown`.
Even complete sampled OCR execution is not all-frame verification or phone
readability: `phone_legibility` remains `unknown`, calibration/human/rights/
production qualification remain `not_run`, and upload eligibility stays false.
OCR text never enters prompts or the HTML gallery. Upstream invalidation removes
the report, not prior PNG reviews. This does not alter source-screenshot evidence
eligibility, qualified graders, delivery selection or upload policy.

`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_ocr_diagnostics.py'`
tests original synthetic clear/tiny/blank PNGs with explicitly synthetic TSV stubs,
real PNG decoding, missing-engine/language behavior and bounded dummy processes.
These fixtures do **not** calibrate Tesseract; actual engine/readability qualification
remains unrun when no existing engine/data is available.

Opt-in full synthetic Remotion export and exact-frame/contact-cell check:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_visual_diagnostics_check.py --image sha256:<existing-development-image-id>
```

This uses the existing immutable image with networking disabled and no live job
or credential mounts. The test fixture uses one render worker and a 60-second
readiness deadline; production rendering settings are unchanged. Actual local
OCR tooling, human phone/reference-episode approval, licensed sound assets and
qualified final-mix normalization/listening remain separate D3 gates.

The full-export check also exercises local-font startup beyond the old 30-second
timer horizon. `fonts.ts` registers its font-readiness handles in a microtask
after synchronous pinned-renderer bootstrap; otherwise a later bootstrap reset
can orphan import-time handles and cancel a healthy long export. Fonts still
block readiness until loaded, and missing fonts still cancel the render. A real
TypeScript regression reproduces that reset and checks for zero orphan timers.

### Final encoded-mix diagnostics (D3b, advisory only)

`stages/mix.py` measures the actual final encoded master and delivery variants
after export/metadata work. A deduplicated set of at most four job-local MP4s is
individually hash-bound before/after analysis; it is not a reused section-TTS or
premix measurement. Upstream changes invalidate private `mix_diagnostics.json`.
No music/SFX is added, no audio file is rewritten, and no normalization is applied
to the deliverable by this diagnostic stage.

FFprobe requires one unambiguous audio track with bounded duration/rate/channels
and programme coverage. FFmpeg then fully decodes that track with fatal decode
errors enabled and sends a `loudnorm` analysis pass to a null sink. Only its
**input** integrated LUFS, true peak (dBTP), loudness range and relative threshold
are read; normalized output statistics cannot satisfy a target. Dynamic-mode
true-peak analysis upsamples internally to 192 kHz. Machine progress must end
and its completed audio duration must match the track, not merely return a zero
exit code or parse valid container headers. Timings, tool versions, policy and
input/statistic/report hashes are recorded without raw logs/metadata.

Programme target checks are **−14 LUFS ±1 LU** and **true peak ≤−1 dBTP**.
The entire interval implied by printed numeric rounding must satisfy each target:
for example a reported `-1.00` dBTP is boundary-uncertain, not rounded into a pass.
Silence/nonfinite values become JSON `null`/`unknown`, not fabricated zeroes.
Clips shorter than three seconds do not receive a fixed programme-LUFS pass;
short-SFX suitability still needs its own review. Missing/ambiguous audio, timing
coverage gaps, malformed/duplicate/incomplete statistics, incomplete decoding,
timeouts, stale bytes and unavailable tools are explicit failed/unresolved checks.
Encoded channels are measured without inferred dual-mono/platform playback gain.

`quality.json.final_audio_mix` may now contain a current engineering result,
while `mix_diagnostic_status` remains separate from visual `diagnostic_status`.
The quality checks bind the saved mix report and revalidate every referenced
encoded file before attachment. **Overall quality is still unknown/fail and
`upload_eligible` is always false.** Speech fidelity, rights, human listening,
short-SFX suitability and production audio qualification remain unresolved;
OCR/phone/operator checks are not promoted. This is not `audio_qc.json`, a
production grader or approval to normalize/publish. Qualification profiles remain
empty. A measured target miss remains visible; diagnostic download can continue.

Opt-in eight-case synthetic check in an **existing** immutable development image:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_mix_diagnostics_check.py --image sha256:<existing-development-image-id>
```

The read-only-rootfs/network-none worker sees only frozen Python source/harness
copies and a fresh bounded output directory, not live jobs or credentials. It
checks encoded target/quiet/hot-peak/silent/short/no-audio/multiple-track mixes and
an ALAC intersample-overshoot signal whose sample peak alone would miss the true-
peak violation. Reports confirm source bytes remain unchanged and qualifications
remain unresolved. Synthetic fixtures and cross-version tool checks are not
real-speech, production-reference, rights/listening or meter calibration approval.

### Offline two-pass normalization candidates (D3c, opt-in only)

`stages/normalize.py` and the stdlib-only local helper generate a **new private
candidate**, never rewrite or select a master/delivery file. There is no server
request flag, automatic pipeline call, upload or live configuration change:

```bash
python3 scripts/normalize_video_mix.py --job-dir /path/to/offline-job-copy --source output.mp4
```

Use an inactive offline/copied job. The helper acquires the shared artifact lease,
refuses active/unknown job states, and gives every explicit invocation a new
`normalizations/mix-*/` attempt. Prior attempts and review artifacts are retained;
only its own incomplete candidate is cleaned up. Private `report.json` and latest
`normalization.json` bind source, policy, tools, both passes and encoded output.
Upstream invalidation removes the latest pointer, not prior candidates. Call
`validated_candidate` to recheck current source/output bytes before technical use.

The first pass requires full, current, finite original-input measurements from
D3b. Those input LUFS/true-peak/LRA/threshold values—not job flags or normalized
output scores—become the measured parameters of one second pass. Offset is
explicitly zero. Linear mode is requested, but FFmpeg may legitimately fall back
to dynamic mode; the **actual mode** is recorded. No adaptive repair/re-encode
loop runs if acceptance fails. The internal limiter targets −3 dBTP to leave
encoder headroom; delivery acceptance still requires −14 LUFS ±1 LU and ≤−1 dBTP.

The candidate encodes AAC at 192 kb/s / 48 kHz while copying video and retaining
global attribution metadata/chapters. Exact H.264 packet payloads and rational
PTS/DTS/duration, frame count, rate and dimensions must remain unchanged. The
encoded MP4 must pass full audio/video decode and **independent D3b remeasurement
of the encoded audio**; a normalizer's output statistics cannot pass this check.
Missing, short, silent, ambiguous, stale, partial, changed-video or target-missing
results never advertise a usable candidate. Source/candidate hashes are checked
again before acceptance. Current support is bounded H.264/30 fps, mono/stereo,
3–660s programmes within loudnorm's measured-parameter ranges; unsupported values
are refused, not clamped or preconditioned silently.

Storage, media/frame/log limits, a 5 GiB free-space floor, no-overwrite encoding
and process-group deadlines bound the work. `candidate_usable: true` is only
**technical offline usability**. Overall `status` stays unknown/fail,
`upload_eligible` stays false, and production/speech/rights/listening/effects/OCR/
phone/operator qualification remains unrun. Neither `quality.json`, `audio_qc.json`,
delivery state nor any default output selection is promoted by this tool. Runtime
adoption and real asset/voice/reference approval remain separate gates.

Opt-in original synthetic fixtures in the existing immutable network-none image:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_final_mix_normalization_check.py --image sha256:<existing-development-image-id>
```

This checks quiet, target-level and peak-heavy encoded candidates plus explicit
refusals, preserves every source byte, and records actual linear/dynamic modes,
encoded measurements and current source/output hashes. Synthetic success is not
meter calibration, real-speech/listening, asset rights or production approval.

### Offline asset declarations and narration ducking (D3d)

The opt-in `stages/sound.py` / `scripts/mix_video_assets.py` tool accepts a strict
job-local manifest, not a directory scan or URL list. Narration, explicit PCM WAV
music/SFX, local license snapshots, rightsholder/credit/use declarations and their
hashes are bound and rechecked. Missing/ambiguous/stale/unsafe/extra fields and
self-approved rights refuse use. A declaration—even a known license ID—is **not
rights clearance**; all rights/credit delivery/listener/production checks stay unrun.

```bash
python3 scripts/mix_video_assets.py --job-dir /path/to/offline-job-copy --manifest sound_assets.json
```

Only the music bed is sidechain-compressed from the declared narration signal;
dry narration remains unity gain and summing uses `normalize=0`. Cues use bounded,
non-overlapping integer sample/frame windows. There is no implicit looping,
download, inferred permission, automatic normalization or default pipeline/delivery
switch. Full decode, copied video payload/timestamps, attribution metadata/chapters,
current input/output hashes and independent encoded LUFS/true peak are checked.
Private attempts and `sound_mix.json` distinguish a complete diagnostic artifact
from a target-passing technical candidate; source files and old reviews remain.

See [offline sound operations/schema](docs/operations/video-factory-offline-sound.md)
for input limits, manifest fields, attribution obligations, safety and qualification
gates. The required `narration_only` label is an assertion, not a content classifier.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_sound_assets_check.py --image sha256:<existing-development-image-id>
```

The existing-image/network-none fixture measures actual ducking/recovery, narration
gain and encoded cue contrast, then checks exact pre-encode PCM cue timing and
repeat identity. No real music, voices, legal clearance or production approval is
provided by these synthetic checks. Wider OCR/delivery/review work remains open.

### Offline thumbnail/SRT preparation (E1a)

The opt-in stdlib helper uses a dedicated **1280×720 Remotion Still**, never
FFmpeg `drawtext`, a sampled video frame, HTML injection or remote assets. Literal
printable-ASCII title/subtitle text uses bundled local fonts and conservative
density refusal rather than clipping, shrinking or truncation. On an inactive
offline job copy, supply `thumbnail_props.json` with exactly `title` and `subtitle`:

```bash
python3 scripts/prepare_video_attachments.py --job-dir /path/to/offline-job-copy --image sha256:<existing-local-image-id>
python3 tests/run_thumbnail_preparation_check.py --image sha256:<existing-local-image-id>
```

The root job lease, storage/path/deadline gates, full MP4/PNG decode, strict SRT
timing and current timeline/metadata/props/media/render-source hashes bind private
`attachments/prepare-*/receipt.json` and latest `attachments.json`. Inputs and old
reviews remain unchanged; upstream invalidation removes only the latest pointer.
Revalidate with `validate_preparation` before local use: a saved pass is not current
after source or artifact mutations. The browser runs non-root in an existing
immutable read-only/network-none container with frozen sources and no downloads.

**Preparation pass is not remote attachment success:** OAuth/grants/remote
thumbnail/captions/rights/operator/production reviews stay `not_run`, overall
`status` is unknown and `upload_eligible` is always false. No remote IDs are
invented. No uploader, delivery selection or server call is changed. The legacy
`server.generate_thumbnail` FFmpeg path is **not used** by this offline tool;
replacing it safely in the live pipeline remains a separate runtime task.
See [offline attachment operations](docs/operations/video-factory-offline-attachments.md)
for schema, limits and remaining qualification gates.

### Disabled host attachment simulation (E1f)

The host uploader has an **injection-only mock seam**: both keyword-only
`attachment_transport` and `attachment_request` must be explicitly supplied.
There is no CLI/environment/live adapter. Normal video upload and expired-ID
discovery are unchanged. Fixture-only existing ledger/current approved E1b/E1e
bindings and explicit blocked-QC fixture injection gate a separate private sealed
`youtube_attachment_simulation.json`; canonical delivery/video state is unchanged.
Independent durable thumbnail/caption attempts refuse replay after uncertainty;
explicit reconciliation retains observations/track conflicts without retry or
reinsertion. Overall unknown, eight live checks not_run, upload/transmission/retry/
insertion false always. See [host simulation contracts and verification](docs/operations/video-factory-host-attachment-simulation.md).

### Disabled canonical fixture ledger (E1h)

Python-only `attachment_backend=CanonicalFixtureLedger()` explicitly selects
`delivery.json.youtube.attachments.synthetic_fixture` instead of the E1f sidecar;
paired fixture transport/request injections are still required. Default `None`
retains sidecar behavior and ordinary recorded-ID discovery. No CLI/environment/
live adapter exists. The versioned synthetic-only envelope (`live_verified:false`)
contains the same sealed E1f record/engine, never a second uploader. Other ledger
values are protected; mixed, foreign, partial or stale authority refuses without
repair. Exact raw-byte checks surround callbacks/writes, and private readback must
match the precomputed atomic serialization before acknowledgement. This remains
offline fixtures only: blocked real QC, unknown qualification and all live-action
flags false. See [canonical fixture boundaries and tests](docs/operations/video-factory-canonical-fixture-ledger.md).

### Offline delivery preflight (E1e)

`python3 -S scripts/preflight_video_delivery.py context|evaluate --help` is opt-in,
stdlib-only and read-only: exact current E1b revision, shared lease and recheck;
no preflight sidecars, delivery-ledger reads, network or remote integration.
Context hashes bind current review pointer/attachments/media/canonical metadata/
thumbnail/SRT/disclosure/policy/module/CLI. Strict bounded synthetic packets keep
declarations separate from simulated observations and actual shared upload QC.
Independent attachment histories preserve uncertainty and cross-attempt caption
track conflicts, never last-wins success or retry/reinsert permission. Outputs
contain hashes/enums, not private metadata/actors/reasons/notes or raw IDs.
**Even all-pass is simulation only:** live checks stay not_run, overall unknown,
uploads/transmission/retry/video insertion false. See
[offline preflight contracts](docs/operations/video-factory-offline-delivery-preflight.md)
for schema, synthetic fixture, limits and documented caption/thumbnail scope differences.

### Offline sanitized review digest (E1c)

`python3 -S scripts/prepare_review_digest.py prepare|show --help` is an opt-in,
offline-only projection of current E1a attachments/E1b review. Both commands
require `--expected-revision` exactly. Private unique bounded attempts under
`review_digests/` plus latest `review_digest.json` bind current review-pointer,
policy and module/CLI bytes; stale/partial/unsafe/concurrent work refuses without
repair, retaining originals/history. CLI output only contains up to two existing
titles, thumbnail suggestion/actual still text, pinned comment, disclosure/realism,
self-declared intent, unassessed source/QC presence and validated caption summary.
Unsafe text is withheld whole, never truncated or replaced with generated prose.
Text policy v2 conservatively withholds any ASCII digit or 11+ character
`[A-Za-z0-9_-]` run anywhere in text, including video-ID shapes and short numeric/
mixed IDs. Benign numbers/long words can be withheld; semantic privacy is unproven.
**Screening is not privacy clearance:** text privacy review/all eight qualification
checks remain `not_run`, transmission unauthorized, overall unknown and uploads
false. No delivery/remote/server integration. See
[offline digest operations](docs/operations/video-factory-offline-review-digest.md).

### Offline disclosure/review intent (E1b)

`python3 -S scripts/review_video_job.py open|show|decide --help` provides opt-in
local review of a current E1a attachment preparation. Private create-once
`reviews/<revision>/` snapshots/decisions bind job identity, attachments, explicit
disclosure/reason/realism, selected source/QC artifact presence and source/policy
versions. Missing evidence appearing later invalidates intent. The shared job
lease, current-input rechecks and expected revision reject stale/replayed,
concurrent, interrupted, corrupt and unsafe operations; old history survives
invalidation of latest `review.json`. Durable decision-completion markers keep
interrupted decisions blocked even after that pointer is removed. Cooperative
persistence deadline checks refuse late returns; a refusal is not proof that a
final completion marker did not persist, and never authorizes automatic retry.

Only `awaiting_review -> approved|rejected` is supported. Actors are self-declared,
not authenticated; rejection requires notes, and unknown disclosure or realistic/
unknown realism cannot approve. **Local approval never clears QC, rights, remote
attachments or production review:** overall stays unknown, uploads false, all
eight qualification checks not_run. No server/uploader/default delivery changes.
CLI summaries omit private notes/rationale/actors/artifacts. See
[offline review operations](docs/operations/video-factory-offline-review.md).

### Disabled synthetic authenticated-review actions (E1g)

`video_factory.review_actions.SyntheticReviewActions` is offline and disabled
unless a trusted synthetic principal adapter, exact 32-byte key, integer UTC clock
and exact 1..64-principal allowlist are explicitly injected. There is no production
adapter, endpoint, CLI/env switch or server/uploader/workflow integration. Confirmed
POST approve/reject only; body identity is rejected. Private HMAC tokens bind current
job/path/revision/raw review bytes/action/notes/nonce/expiry/policy/source. One job
lease covers durable nonce consumption before E1b decisions and digest-bound applied
markers; partial/uncertain history blocks new actions, with no replay/repair/deletion.
All live checks remain not_run, overall unknown and action flags false. The E1b helper
source change invalidates old latest reviews; immutable history remains, **no
migration**. See [synthetic action contracts, limits and crash tests](docs/operations/video-factory-synthetic-review-actions.md).

### Production upload QC gate

`video_factory/upload_qc.py` is a stdlib-only gate shared by the bridge and direct
uploader. Finalization writes private schema-1 `upload_qc.json` snapshots **after**
media exports/metadata embedding. They bind request, research, script, prepared
speech, props, SEO, fitting/text/semantic evidence, canonical semantic attempt,
section audio, selected deliverable variants and exact upload metadata. Hashes
bind files, not factual truth or grader accuracy.

**The release-owned `QUALIFIED_PROFILES` registry is empty.** No profile, model,
audio or media grader is approved by this checkpoint. Current generation can
complete as a diagnostic draft with `upload_qc_status: blocked` and
`upload_eligible: false`; authenticated preview/download remains available.
Deploying this gate before qualification blocks new uploads, intentionally.
Job-side flags, copied snapshots, `--force`, direct-file inputs and service/request
environment toggles cannot register an approved profile.

A future separately qualified profile must name the approved research policy,
critic model/prompt, narration pace and audio/media grader policy contracts. The
gate independently revalidates current source excerpts/claim links, duration/fit
policy, final-text input hashes and complete semantic verdicts; explicit failures,
unknown classifications and missing/stale/partial evidence block admission.
`audio_qc.json` must attest speech/voice checks against exact prepared text and
current section files. `media_qc.json` must attest decode/quality/measured duration
against current media **and** props/audio/text-check input hashes. Those report
producers and actual qualification remain later plan work, not simulated passes.
An empty or merely self-declared `pass`/`calibrated` field cannot qualify a job.

The bridge rejects QC failures before launching the uploader. The uploader holds
the job lease, checks before OAuth/channel work, then rechecks before session/media
requests. Changed files/metadata, expired/draft/incomplete jobs, missing grader
evidence or revoked profiles fail closed. JSON is bounded to 2 MiB per artifact;
media/audio hashes stream in 1 MiB chunks, symlinks/nonregular files are refused,
and read-time file replacement/mutation is detected. This assumes the existing
same-account job-lease model, not protection against a privileged actor able to
rewrite application code or trusted grader files.

Upload session state binds exact metadata as well as media/QC digests. Old sessions
without metadata binding require reconciliation, not blind resume. Existing
recorded YouTube IDs may still be returned **without network or new upload**, even
after local media/QC expires. A forced new upload does not get that exception.
Privacy/publishing review remains separate from generation and upload admission.

CLI `--dry-run` still returns a planning result without credentials/network, with
explicit `qc` and `upload_eligible` fields. `status: dry_run`/`ok: true` is not upload
approval. Live failures return `blocked_qc`/409 using stable non-sensitive codes.
The positive offline QC fixture patches in a synthetic profile and grader records;
it tests the admission contract only, not real decoding, speech fidelity, model
accuracy, production channel grants or a live upload. No actual uploads are run.

## Timing and offline verification

`video_factory/stages/timeline.py` builds and validates `timeline.json` (`timeline-v1`), the authoritative composition timeline driving `props.json`, total render frames (`render_frame_range`), `subtitles.srt`/`subtitles.json`, YouTube chapter export, and deterministic 3–8s visual beat anchors. Frame boundaries use exclusive `end_frame` intervals (`[start_frame, end_frame)`), one rounding rule (`math.floor(seconds * FPS + 0.5)` at 30 fps), and exact 48 kHz sample conversion (`1600` samples per frame).

Each section entry in `timeline.json` records `audio_placement`, `timing_transform` (`identity_verified`, `measured_trim_verified`, or `unmeasured_postprocess` — never inferred from an FFmpeg filter string), high-resolution audio-relative and timeline-absolute word timestamps, and `beat_anchors`. When validated `normalized_alignment` word timing is present (directly on processed audio or transformed via a verified measured trim), `timeline.json` and `subtitles.json` use high-resolution speech timing (`timing: "word_aligned"`) without frame-quantization loss; current MP3-only adapters remain `timing: "estimated"` with reading-speed warnings (`VIDEO_FACTORY_SUBTITLE_MAX_CPS`, default 21). Short chapters are merged; description chapters are omitted unless at least three 10-second chapters fit.

### Per-section audio cache validation, transitive invalidation, decode verification, and telemetry

On checkpoint resume or re-run, `validate_cached_audio_section` in `stages/timeline.py` validates each cached section (`audio/section_N.mp3`, `audio/raw/section_N.mp3`, and `audio/section_N.speech.json`) against current `prepared_tts.json` input hashes, section speed settings, the job's locked `(provider, model, voice)` identity, `ffprobe` stream/duration checks, and a full `ffmpeg -v error -xerror` decode pass (`probe_and_decode_audio`). Valid cached sections are reused without new TTS calls, restoring provenance and alignment, while missing or invalidated sections are regenerated within the locked voice policy (any mid-job voice/model/provider drift fails before rendering).

`plan_transitive_invalidation` and `apply_artifact_invalidation` enforce transitive downstream invalidation across `script`, `audio`, `alignment`, `beats`, `theme`, and `renderer` fingerprints recorded in `checkpoint_manifest.json` (`checkpoint-v1`). Unversioned legacy artifacts may be previewed in `draft` mode (`legacy_preview_only: true`) but never satisfy `satisfies_checkpoint_contract(job_dir)` without validation/regeneration.

Before a job transitions to `completed`, `verify_rendered_media` runs both `ffprobe` stream/dimension/duration verification and a full `ffmpeg -v error -xerror -i ... -map 0:v:0 -map 0:a:0 -f null -` decode pass on `output.mp4` (persisted to `media_verification.json`); metadata-only container header probing is not accepted as a full decode check. `JobTelemetry` persists `telemetry.json` and `status.json` summaries with per-stage durations (`stage_durations_seconds`), provider usage records, estimated USD cost under `pricing_version: "pricing-catalog-v1"` (marking unpriced or unreported calls `"unknown"`, never `0`), and periodic subprocess heartbeats (`record_stage_heartbeat`), with all `status.json` writers serialized under `status_lock(job_dir)`.

Telegram compression runs only for a Telegram media target. `delivery_targets: []` opts out even with a chat ID; legacy chat-only requests still request video delivery. New notification-only review flows should explicitly use an empty media-target list.

See [`tests/fixtures/video_factory/README.md`](tests/fixtures/video_factory/README.md) for deterministic fixtures, local media checks and the opt-in real Chromium smoke render.

## Retry safety and retention

Use one stable `idempotency_key` per intended generation. Identical retries return the same job; changing the brief under that key returns 409. The CLI keeps its key across bounded transient retries, and the workflow templates pass workflow/execution identity. Keep n8n POST retries disabled until the deployed chain is qualified.

Uploads now persist a private, versioned `delivery.json`, serialize per job and resume interrupted sessions rather than creating a fresh upload. Existing recorded IDs are returned without uploading again; that lookup makes no network call. Asking for a thumbnail or captions on an existing video is a write to YouTube, so it needs a completed, unexpired job and open admission, sends only the bytes that were checked, and a caption retry for the same file first lists the video's tracks and adopts a matching one instead of inserting again. **Historical factory jobs without a reliable upload ledger require reconciliation**—a null old ID does not prove they were never uploaded. Uncertain outcomes never auto-reinsert; CLI `--force` is an explicit duplicate-risk override.

The pruner is dry-run unless `--execute` is passed. The daily `video-factory-prune.timer` runs it with `--execute --max-age-days 30`. After 30 days, video, audio and image artifacts are deleted, including from jobs Studio marked **Needs review**; metadata and subtitles stay. Active, pinned (`.keep` or `pinned`), YouTube publication-review and upload-pending jobs are protected, and so is a job with an unreadable review record. Byte totals are reported, expired downloads return 410, and new generation checks a configurable 5 GiB free-space floor.

The shared state package and service mounts must ship with the helpers/API. See the [canonical B1/B2 release guide](docs/operations/video-factory-b1-b2-rollout.md) before any deployment; the first old-layout transition needs a separately approved quiet window and legacy restore rehearsal. Offline ASGI/container qualification does not establish live OAuth grants or production ownership/rollback readiness.

## Canonical development and candidate builds

- Python source: `video-factory/app/video_factory/` (`state`/`timing` imports require no provider SDKs).
- Remotion source: `video-factory/remotion/`, with exact dependencies and licensed local fonts.
- Build context: `video-factory/`; Dockerfile: `video-factory/build/Dockerfile`. Legacy duplicate source trees are retired.
- Runtime: digest-pinned Node 24/Trixie, hash-locked Python 3.13 (FastAPI 0.168, Starlette 1.11, OpenAI SDK 3.x), Remotion 4.0.550 and pinned build-time Chrome 158 acquisition.

```bash
npm ci --prefix video-factory/remotion
npm run typecheck --prefix video-factory/remotion
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover tests
podman build --iidfile /tmp/opencode/video-factory.iid -t localhost/video-factory:candidate -f video-factory/build/Dockerfile video-factory
python3 tests/run_video_factory_container_check.py --image "$(cat /tmp/opencode/video-factory.iid)"
```

Use the Node version in `.node-version`; install Python from `requirements.lock` into an isolated 3.11 environment for opt-in real-ASGI tests. Candidate images never replace production `latest`. `scripts/video_factory_release.py` stages immutable manifests/releases; the deploy entry point now activates whole releases, not individual overrides. See the guide for qualification limits and approval gates.

## Recommended LLM prompt for diagram planning

Use your LLM node to output only JSON in this shape:

```text
You are planning diagram assets for a short explainer video.
Choose only diagrams that genuinely improve clarity.
Return JSON with this schema:
{
  "title": "short diagram title",
  "preset": "16:9",
  "nodes": [
    {"id": "short-id", "label": "visible label", "shape": "rounded"}
  ],
  "edges": [
    {"from": "source-id", "to": "target-id", "label": "optional label"}
  ]
}

Rules:
- Prefer 3-7 nodes.
- Use short labels that are readable on video.
- Pick from shapes: rectangle, rounded, process, ellipse, diamond, triangle, hexagon, cylinder, cloud, note, text.
- Use edges only when they improve the explanation.
- If a diagram is not helpful, return the smallest valid JSON for a single note saying no diagram is needed.
```

## Agent Memory

Use repository memory files as the source of team continuity:

- `AGENTS.md`: startup contract and memory policy.
- `PROJECT_MEMORY.md`: evergreen facts, stable conventions, and durable constraints.
- `HANDOFF.md`: rolling execution state, current focus, blockers, and next actions.

Startup routine and update boundaries:

1. Run `td usage --new-session` at conversation start, or after `/clear`.
2. Read `AGENTS.md`, then read `PROJECT_MEMORY.md` and `HANDOFF.md` before making changes.
3. Update `PROJECT_MEMORY.md` only when a fact should remain true across sessions.
4. Update `HANDOFF.md` when task state changes, blockers appear, or next actions change.

Optional personal global layer:

- `~/.config/opencode/AGENTS.md` can hold your personal defaults outside this repository.
- Keep repository policy in repo files so the team shares one committed memory contract.

Supplemental continuity tools:

- `opencode export` and `opencode import` can move session context between environments.
- `opencode --continue` can resume a previous CLI session.
- These commands are supplemental tools, they do not replace committed repository memory files.
- For this file-backed, non-git workflow, run `python3 /home/user3/n8n_srv/scripts/check_memory_setup.py` as the minimum acceptance gate before treating memory setup changes as complete.

## Notes

- Local editor access remains on `127.0.0.1:5678`.
- External GUI access is available through Caddy at `https://clawsrv.tail6629b1.ts.net:51443`.
- Telegram trigger nodes in n8n will need a public `WEBHOOK_URL` later.
- The legacy live bridge may still use `/usr/local/bin` helpers; canonical repo units use versioned helpers under `/var/lib/video-factory/current/helpers/`.
- Local diagram rendering uses `scripts/drawio_diagram.py` and writes under `DRAWIO_OUTPUT_ROOT` which defaults to `/tmp/n8n-diagrams`.
- If `drawio` is installed and the host is headless, the renderer will try `xvfb-run -a drawio ...` automatically.
- The systemd service is pinned to `docker.io/n8nio/n8n:2.11.2` so upgrades are explicit.
- Workflow templates under `workflows/` use `__N8N_BRIDGE_TOKEN__` as a placeholder; render them with `scripts/import_video_factory_workflow.py` before CLI import so the live bridge token is injected without committing secrets.
