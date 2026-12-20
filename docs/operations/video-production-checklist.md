# Video Production Operational Checklist (E4)

Canonical pre-render and release review checklist for the Video Factory pipeline. Does not install third-party skill bundles or alter runtime defaults.

1. **Brief & Bounds**
   - Keep explicit `target_duration_seconds` (`60..600s`) or `duration_minutes=0` auto-derived scope.
   - Verify requested vs measured `duration_calibration` and telemetry cost bounds before approving longer runs.
2. **Research, Claims & Disclosure**
   - Require domain/corroborated `research.json` sources and versioned `claim_catalog` references (`claim_schema_version = 1`).
   - Disclose illustrative examples explicitly in narration, headers (`Illustrative example`), and diagrams/motion panels.
   - Check `final-text-v5` for unsupported versions, quantities and bounds in the script, captions and thumbnail. Inspect the cited passages for meaning. Never invent commands or results.
3. **Offline Precomputation & Determinism**
   - Precompute Shiki syntax tokens (`precompute-shiki-tokens.mjs`) and ELK diagram layouts (`precompute-elk-layout.mjs`) once before render.
   - Attach only reviewed sandboxed `APPROVED_TERMINAL_FIXTURES` recordings (`terminal-recording-v1`); disclose static `command_list` snippets as unexecuted.
   - Keep `three_pilot_enabled` opt-in (`False` by default) and `captions_enabled` opt-in (`False` by default, labeled `"Estimated captions"` unless word-aligned).
4. **Isolation & Security Boundaries (A0 / E5)**
   - Ensure `run_subprocess` executes Remotion and FFmpeg under `sanitized_subprocess_env()` with zero API keys, OAuth credentials, or tokens inherited.
   - Keep `video-factory/capture/worker.cjs` offline (`network: deny-all`, pre-staged browser).
   - Verify FFmpeg security floor (`video-factory/build/check-ffmpeg-security.py`) before expanding untrusted media ingestion.
5. **Representative Preview Gate (E3) & Final Export (C3 / C4)**
   - Before long full-quality renders or image upgrades, render stills plus a bounded moving excerpt covering text, transitions, and sound.
   - Generate and hash-bind `thumbnail_props.json` + `thumbnail.png`; validate `subtitles.srt`/`subtitles.json` and multi-deliverable loudnorm/faststart parity.
   - Check Studio for director fallback, repeated openings, fast sections, caption timing and silent endings. Listen to flagged counts, product names and closing words against the script before release.
   - Keep upload gates fail-closed (`upload_eligible = False`) unless independent Phase D semantic, visual/OCR, audio, and human review checks pass.
