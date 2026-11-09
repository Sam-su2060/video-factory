# Offline attachment preparation (E1a)

This is an explicit local preparation helper, not a remote attachment client.
No OAuth, grants, upload, publishing, provider, service or delivery operation runs.
Use an **inactive offline/copied job** and an already present immutable image ID:

```bash
python3 scripts/prepare_video_attachments.py --job-dir /path/to/offline-job-copy --image sha256:<existing-image-id>
```

Optional `--media output_youtube.mp4` and `--props thumbnail_props.json` accept
only job-local basenames. No existing image is built, installed, pulled or tagged.
The helper needs local FFmpeg/ffprobe, rootless Podman and the image's pinned
Remotion 4.0.424 / Chrome 144.0.7559.20 browser. A missing or changed local browser
refuses rendering; there is no download or FFmpeg thumbnail fallback.

## Inputs and limits

Required current files: `status.json` (`completed` or `failed`, not expired),
`seo.json`, authoritative `timeline.json`, matching `props.json` render timing,
`subtitles.srt`, the selected MP4 and thumbnail props. Missing/legacy/unknown states,
symlinks (including ancestors), non-regular/empty/oversized inputs, malformed or
duplicate-key/non-finite JSON, stale timeline/SRT and unsafe names refuse use.
The root job lease is shared with workers/uploader/pruner; busy jobs refuse.

`thumbnail_props.json` contains **exactly** two strings, e.g.:

```json
{"title":"Lease: 'safe'", "subtitle":"<b>literal</b> & 100%: [x]"}
```

Text is literal React text, not markup, CSS, command arguments or FFmpeg filters.
Printable ASCII is intentionally the qualified glyph subset; control/bidi and
non-ASCII characters, leading/trailing/repeated spaces refuse. Title: at most
3 greedily wrapped lines ×16 characters at 68px; subtitle: 2×32 at 32px. A word
longer than its line or text exceeding the line/row budget refuses rather than
shrinking/truncating. The Still uses bundled DM Sans, fixed colors and safe bounds,
with no images, video samples, URLs, fetched fonts or external HTML.

SRT is UTF-8, at most 1 MiB /4096 contiguous positive sequential cues, exact
`HH:MM:SS,mmm --> HH:MM:SS,mmm`, non-overlapping increasing positive intervals,
and within current timeline duration. Each cue has 1–2 nonempty lines ×42 chars;
markup, controls and timestamp arrows in text refuse. CRLF is normalized for
comparison, not rewritten. Text/times must equal current `timeline_subtitles`.
Estimated/mixed/aligned provenance and reading-speed concerns are retained, not
promoted to listening/alignment review.

MP4 is bounded to 2 GiB/660 seconds, forced through the local MOV demuxer with
only `file,pipe` protocols; existing verification checks streams/duration and full
audio/video decode. PNG is bounded to 8 MiB, exactly 1280×720, 8-bit RGB/RGBA,
non-interlaced. Every chunk CRC, chunk structure/order, complete bounded zlib
stream, scanline length and filter byte is validated, not just the IHDR header.

## Isolation, deadlines, receipts

The 180-second preparation budget is checked around capped 64 KiB local input
reads/hashes and validation steps; a blocked kernel filesystem syscall is not
claimed interruptible. This includes the media verifier's pre-decode rehash:
E1a supplies its capped, shared-deadline artifact reader rather than the legacy
read-to-EOF helper. Reader errors propagate without fallback, before media tools
or thumbnail rendering. Growing-file/expired-read refusals preserve the previous
latest receipt, per-attempt receipt and PNG, and release the job lease. Other
verifier callers retain the omitted/explicit-None default reader behavior.
Media subprocesses share remaining time with per-tool
20/60-second caps. Renderer lifetime is at most 120 seconds, outer call 125 seconds;
its unique worker cleanup has a separate 10-second cap. Both output pipes are
bounded while running; timed-out process groups are killed. No late result passes.
The job filesystem must have at least 5 GiB free.

The broker freezes the dedicated entry/component/fonts/Root/helper/config/lock
sources into a fresh bounded handoff. The immutable existing image runs UID1000,
read-only rootfs, no capabilities/new privileges, no proxy/network/credentials,
and bounded memory/CPU/process/tmpfs/file sizes. Only read-only handoff/source
mounts are exposed; PNG returns as bounded base64 over stdout. The helper verifies
the pinned browser binary hash, refuses browser downloads and records its identity.
This is not public-network/browser-security or production image qualification.

Every successful invocation writes a unique private `attachments/prepare-*/`
PNG/receipt and private latest `attachments.json`. Bindings include exact status,
SEO/private metadata, media, timeline, composition/thumbnail props, SRT, dedicated
render sources, preparer modules/policy/image, browser and PNG. Source inputs and
previous attempts/reviews are never overwritten. Inputs are rechecked after
rendering; changed/failed attempts never replace the prior latest receipt.
Upstream script/audio/alignment/beats/theme/renderer invalidation removes the
latest pointer, **not** review attempts. Manual mutations invalidate on current
byte revalidation even if the pointer remains. Read with strict local JSON and
call `validate_preparation(job_dir, receipt)` under the same source release before
local use. Receipts are byte provenance, not signatures or tamper resistance
against privileged source/state rewriting.
Revalidation refuses mutable image tags, missing/malformed browser identities and
versions outside the pinned renderer/browser pair. This checks the recorded
identity format; it does not independently attest an image or rerun the browser.
Producer-source changes, including the bounded verification-reader correction,
make earlier receipts stale. Preserve historical attempts and prepare a fresh
current receipt; never relabel or rewrite an old receipt to bypass revalidation.

`preparation_status: pass` only means local preparation passed. Overall `status`
remains `unknown`; `upload_eligible` is always false. Remote thumbnail/caption
attachment, OAuth, grants, rights, operator, speech alignment and production checks
remain explicitly `not_run`; there are no invented remote IDs. The tool never
writes `delivery.json`, qualified QC or default output selection. Existing
`server.generate_thumbnail` remains a legacy FFmpeg path and **is never called by
this helper**. Server replacement, genuine operator/rights/readability approval,
remote attachment grants/resume/idempotency/reconciliation and production upload
qualification are separate tasks/gates.

## Verification

```bash
python3 -m unittest discover -s tests -p test_attachments.py -v
python3 -m unittest discover -s tests -p test_video_factory_release.py -v
(cd video-factory/remotion && npm run typecheck)
python3 tests/run_thumbnail_preparation_check.py --image sha256:<existing-image-id>
```

The opt-in real smoke copies and freezes current render sources, prepares a fresh
synthetic job, uses the actual network-none/read-only existing-image renderer,
fully decodes the PNG using FFmpeg, validates the receipt and verifies original
input/current source hashes. Its private `verification.json` reports preparation
only; developer image inspection does not count as operator/production approval.
