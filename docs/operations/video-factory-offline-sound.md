# Offline declared sound assets and narration ducking

This is an **opt-in private candidate tool**, not a runtime rollout or rights
clearance system. No assets are downloaded, scanned from a directory or assumed
licensed because of their platform/filename/license identifier. Production
qualification profiles remain empty; generated candidates cannot authorize upload.

## Local inputs

Use an inactive offline/copied job with one H.264/30 fps MP4, one full-duration
music bed and optional SFX. The MP4 must have one stereo 48 kHz audio programme
and 3–660 seconds of video. The required `narration_only` declaration is a human
assertion, **not speech classification**: do not pass an already music-mixed source
and assume the system can separate it. No narration gain/normalization is applied.

This first slice accepts only stereo 48 kHz PCM16 WAV assets and local UTF-8
license-text snapshots. Compressed/other-rate/channel assets need separately
reviewed preparation, not silent conversion. A valid declaration binds bytes and
records obligations; it does not verify authenticity, ownership, grant scope,
commercial/platform permissions, attribution compliance or the speaker's rights.

Example `sound_assets.json` (replace every hash and declaration with actual local
data; these placeholders cannot validate):

```json
{
  "schema_version": 1,
  "manifest_version": "sound-assets-v1",
  "mode": "operator_supplied",
  "narration": {
    "path": "narration.mp4",
    "sha256": "<actual MP4 SHA-256>",
    "content_declaration": "narration_only",
    "total_frames": 300
  },
  "assets": [{
    "id": "bed",
    "role": "music",
    "path": "assets/bed.wav",
    "sha256": "<actual WAV SHA-256>",
    "origin": "operator_supplied",
    "rights": {
      "license_id": "LicenseRef-Operator-Supplied",
      "license_path": "licenses/bed.txt",
      "license_sha256": "<actual license snapshot SHA-256>",
      "rightsholder": "<declared rightsholder>",
      "attribution": "<complete required credit declaration>",
      "usage_declaration": "<declared intended use and permission context>",
      "review_status": "not_run"
    }
  }],
  "music": {"asset_id": "bed", "gain_db": -20},
  "sfx": []
}
```

- All paths are job-local: direct MP4/JSON basenames, `assets/<name>.wav` and
  `licenses/<name>.txt`. URLs, traversal and symlinks are refused. MOV/WAV demuxers
  are forced and protocols restricted to local file/pipe, independently of suffixes.
- Exactly one explicit music asset is required. At most four SFX assets/eight cues
  are allowed; all declared assets must be used. There is no all-assets fallback.
- Music gain is −42 to −12 dB; SFX gain is −36 to −12 dB. The bed must cover the
  whole programme: no implicit loops, shuffles, downloads or replacement tracks.
- Each SFX asset has the same identity/provenance/rights fields with `role: "sfx"`.
  A cue has exactly `asset_id`, `start_frame`, `source_start_sample`,
  `duration_samples`, `gain_db`. `start_frame` is absolute from encoded frame 0,
  converted to 1600 samples/frame at 48 kHz; source windows use sample indices and
  exclusive ends. Durations are 480–96000 samples, must fit source/programme bounds,
  and cues cannot overlap. No fuzzy placement or silent truncation is used.
- `mode: "offline_fixture"` requires every origin to be `synthetic_fixture`.
  Operator inputs require `operator_supplied`. Neither mode can self-approve
  `review_status`; it stays `not_run`. Missing attribution/license snapshots,
  duplicate/extra fields, invalid numbers and mismatched hashes are refused.

## Mixing and evidence

```bash
python3 scripts/mix_video_assets.py --job-dir /path/to/offline-job-copy --manifest sound_assets.json
```

The shared artifact lease/inactive-job check protects the job. A fresh private
`sound_mixes/sound-*/` attempt is created; input audio, license snapshots, metadata
and older reviews are never overwritten. Only that attempt's incomplete MP4 is
cleaned on failure. The latest `sound_mix.json` pointer is invalidated by upstream
changes, while old artifacts remain private.

The dry narration path stays at unity. An independent narration branch controls
**only the bed**, using sidechain RMS compression (threshold .03, ratio 8, attack
15 ms, release 250 ms, no makeup). Narration/bed blocks are aligned to 1024 samples
to avoid frame-size/EOF-dependent tails; padding beyond the last programme sample
is trimmed. Explicit SFX sample windows/delays are summed with `amix normalize=0`,
so adding a cue cannot silently rescale narration. These settings are not calibrated
speech/music intelligibility or sound-design approval.

All assets fully decode before use. The final AAC MP4 must have complete encode
progress/duration, full audio/video decode, unchanged copied video payload/PTS/DTS/
frame continuity, and current manifest/source/asset/license/output bindings.
Original global metadata and chapters are retained. New asset credits are recorded
privately in the bound manifest/report; **public attribution delivery is not run**.

`rendering_status` records construction/integrity; `encoded_target_status` records
independent D3b programme LUFS/true-peak results. A complete diagnostic mix may be
retained even on a target miss, but `candidate_usable` requires both to pass. The
default `validated_sound_artifact` rechecks that status and every current binding;
`require_targets=False` is only for explicit offline inspection/further processing.
There is no automatic normalization/retry or default delivery selection. D3c can
be invoked separately on an inactive copy of the attempt if needed; retain the
parent asset/rights report and obligations through any further processing.

Overall quality stays unknown/fail, uploads false, and rights, narration content,
credit delivery, listener/speech/SFX suitability, ducking calibration and production
qualification stay unrun. A license ID or successful signal test never clears them.
This tool does not bless the old unqualified runtime `MUSIC_DIR` scanning behavior;
real asset use/runtime adoption remains a separate approval gate.

## Verification

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tests/run_sound_assets_check.py --image sha256:<existing-development-image-id>
```

The existing immutable image uses read-only rootfs/network-none, frozen source and
harness copies, and a private output area. Original synthetic frequencies isolate
music attenuation/recovery (including the tail), unchanged dry narration, encoded
cue timing/contrast and exact pre-encode PCM cue windows. It checks repeated PCM
identity, source/license preservation, current code/artifact hashes and refusal of
self-approved rights. These are synthetic engineering fixtures, not legal clearance,
real-speech calibration, human listening, phone/reference or production approval.
