# Video Factory Offline Combined Export/Mix/Metadata Pass Parity Trial (G1d)

## Scope and Non-Qualification Boundary

`tests/run_export_parity_trial.py` and `tests/test_export_parity_trial.py` implement the offline **G1d** combined export/mix/metadata pass parity trial (`g1d-offline-export-parity-v1`) from `docs/superpowers/plans/2026-11-04-video-factory-modernization.md`:

- **Opt-in offline trial only:** Evaluates combining declared sound-asset mixing (`stages/sound.py`), two-pass EBU R128 / ITU-R BS.1770 loudness normalization (`stages/normalize.py`), video stream copy or deterministic `libx264` export, `FFMETADATA1` format/chapter embedding, and `-movflags +faststart` into a single output encode/mux pass after a separate unencoded audio analysis pass.
- **Separate loudness analysis pass required:** Proves empirically that two-pass loudness normalization requires a separate full-programme input analysis pass (`ffmpeg ... -vn -f null -`) before the combined output pass. Collapsing loudness normalization into a single pass without prior input statistics (`measured_I`, `measured_TP`, `measured_LRA`, `measured_thresh`) forces `loudnorm` into `dynamic` mode and misses the `-14.0` LUFS (`(-15.0, -13.0)` LUFS) target window on the synthetic programme (`-15.72` LUFS in the pinned container image).
- **Production defaults unchanged:** `video-factory/app/video_factory/server.py`, `stages/mix.py`, `stages/normalize.py`, `stages/sound.py`, `stages/timeline.py`, `upload_qc.py` (`QUALIFIED_PROFILES == {}`), and all G1a (`3beb11b`), G1b (`6ac2c93`), and G1c (`2217ba2`) helper/test bytes remain untouched.
- **No live or publishing qualification:** Reports always set `advisory_only: true`, `status: "unknown"`, `upload_eligible: false`, `production_adoption: false`, `recommendation: null`, and keep all eight qualification checks (`production_audio_qualification`, `speech_fidelity`, `rights_clearance`, `attribution_delivery`, `listener_review`, `ocr_phone_operator_review`, `live_n8n_latency`, `production_export_adoption`) as `"not_run"`.

## Technical Parity Checks (`TECHNICAL_CHECKS`)

1. `source_binding`: Validates the declared sound-asset manifest (`sound-assets-v1`), license snapshot bindings, and 5 GiB free-storage floor before invoking external media tools.
2. `tools`: Records exact `ffmpeg` and `ffprobe` version lines.
3. `source_selection`: Enforces selecting the original render MP4 (`narration.mp4`) rather than a compressed delivery derivative (`output_compressed.mp4`), rejects symlinks or paths outside the job root, verifies source video packet manifest (`300` frames, `10.0s`, `30` fps), and validates/escapes the `FFMETADATA1` specification.
4. `separate_analysis_pass`: Runs the unencoded filtergraph loudness analysis pass (`sound.build_audio_filter` + `mix.FILTER` to `-vn -f null -`) with zero intermediate MP4 writes and zero intermediate lossy AAC encodes, derives the bound `normalize.second_pass_filter`, and records the single-pass dynamic counterfactual.
5. `sequential_reference`: Executes the 3-pass reference chain (Pass 1: sound mix to intermediate MP4 with AAC encode #1; Pass 2: video copy/encode + second-pass `loudnorm` to intermediate MP4 with AAC encode #2; Pass 3: `FFMETADATA1` tag/chapter remux with `-movflags +faststart`).
6. `combined_candidate`: Executes the single combined output pass (sound mix + bound second-pass `loudnorm` + video stream-copy or `libx264` encode + `FFMETADATA1` tags/chapters + `-movflags +faststart` in 1 MP4 write pass and 1 AAC encode).
7. `faststart_parity`: Parses top-level ISO BMFF boxes (`ftyp`, `moov`, `free`, `mdat`, including 64-bit `largesize == 1` support) and verifies `moov_offset < mdat_offset` on both sequential and combined outputs (while rejecting bare `-c copy` files where `moov` trails `mdat`).
8. `video_quality_parity`: Verifies full decode (`verify_rendered_media`), exact `video_manifest` `packet_payload_and_timing_sha256` equality (`combined == sequential == source` for `stream_copy`; `combined == sequential` for `video_encode`), and `SSIM == 1.0`.
9. `loudness_and_audio_parity`: Re-measures encoded outputs with `mix.measure_encoded_mix` (`status == "pass"`, `abs(combined_lufs - sequential_lufs) <= 0.25` LU, `abs(combined_tp - sequential_tp) <= 0.35` dBTP), verifies PCM RMS parity against both sequential and unencoded floating-point references (`<= 0.002`), and verifies sidechain ducking and SFX cue contrast (`music_attenuation_db >= 8.0`, `encoded_cue_contrast_db > 30.0`).
10. `metadata_chapter_parity`: Probes `format_tags` (`title`, `description`, `comment`, `copyright`) and `chapters` (`start_ms`, `end_ms`, `title`) via `ffprobe` and verifies exact equality across specification, sequential reference, and combined candidate.
11. `current_bindings`: Re-verifies all input and output SHA256/size bindings before atomically publishing `combined.mp4` (`0600`).

## Verification Commands

Run unit tests (20 cases):

```bash
PYTHONPATH=video-factory/app:tests python3 -B -m unittest tests/test_export_parity_trial.py -v
```

Run the isolated container check against the existing immutable development image (`--pull=never --network=none --read-only`):

```bash
python3 -B tests/run_export_parity_trial.py --image sha256:981bc8b117c2e757b652bb36d77727fa1a9df938a3842e24f58c5755c28c2079
```

## Verified Container Trial Summary (2026-11-12)

- **Immutable image:** `sha256:981bc8b117c2e757b652bb36d77727fa1a9df938a3842e24f58c5755c28c2079`
- **Container tools:** `ffmpeg version 5.1.9-0+deb12u1`, `ffprobe version 5.1.9-0+deb12u1`
- **Report path:** `/tmp/opencode/export-parity-check-9vpwtue0/report.json` (ephemeral `/tmp/opencode` artifact, `4,258,108` bytes / `4.061 MiB`)
- **Report SHA256:** `618d61555802774b86a5a8665a6cdd690a485a0a60717bace8ba6ad5860fa0b0`
- **Bound source hashes:**
  - `mix.py`: `a544e2ed8b2626e2b9f0568ba2319fcb5244f36132bf8d234b143673836b9426`
  - `normalize.py`: `fe6cde273a5a1d902c01c3fe7b8c936e50691878aba4dcbaf8c3190a12a7bff8`
  - `sound.py`: `65c632dfde42d189d4f7265b97c3beb83f7e1f85fd32c5cd83f9e19e7dee02e4`
  - `timeline.py`: `2157e54195bb47ec9754d94c22df983b00937b7426527652cbfff67ed4ddbef5`
  - `run_export_parity_trial.py`: `52ebee000b5f3ab936dccb9cd43fd0c62849482c65e6d2708e2ba27b81849907`
- **Measured parity results (`stream_copy` and `video_encode`):**
  - Separate unencoded analysis pass: input `-22.99` LUFS / `-17.14` dBTP (`first_pass_digest: 7fc024f660f71f993758c1e0e31f1e43a980bd26473864205385da2622961270`), enabling `linear` two-pass normalization (`actual_mode: "linear"`).
  - Single-pass counterfactual (no separate analysis pass): forced into `dynamic` mode (`actual_mode: "dynamic"`), encoded integrated loudness `-15.72` LUFS (`encoded_status: "fail"`).
  - Faststart box layout: `['ftyp', 'moov', 'free', 'mdat']` with `moov_offset: 32 < mdat_offset: 11052` on both sequential and combined outputs; negative control without `+faststart` (`['ftyp', 'free', 'mdat', 'moov']`) rejected.
  - Video parity:
    - `stream_copy`: `packet_payload_and_timing_sha256` `619ce2b955d99fea3274e7f239cd29adf43db87aa536c255eda08129fd504c26` identical across source, sequential reference (`ff9e9b5755dc...`, `206,989` bytes), and combined candidate (`7af3135bd665...`, `254,217` bytes); `SSIM All: 1.0`.
    - `video_encode`: `packet_payload_and_timing_sha256` `d4e5ffed3e51972e063452f2dc76d0ba375c51ad49dbdf08f735b7f08777e98d` identical between sequential reference (`7b948fdee72b...`, `207,008` bytes) and combined candidate (`efe30720a2d2...`, `254,236` bytes); `SSIM All: 1.0`.
  - Loudness and audio waveform parity:
    - Combined `-13.99` LUFS / `-8.17` dBTP vs sequential `-13.99` LUFS / `-8.13` dBTP (`lufs_delta_lu: 0.0`, `true_peak_delta_dbtp: 0.04`).
    - PCM RMS diff: `0.00079399` (combined vs sequential), `0.00071366` (combined vs unencoded float reference).
    - Ducking & SFX cue metrics: `music_attenuation_db: 9.2956` dB, `music_recovery_change_db: 0.0087` dB, `music_tail_change_db: 0.0344` dB, `dry_narration_change_db: +8.9878` dB, `encoded_cue_contrast_db: 67.3088` dB.
    - Passes saved: `2` MP4 write passes saved (`1` vs `3`), `1` lossy AAC encode generation saved (`1` vs `2`).
