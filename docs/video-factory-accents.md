# Optional narration accents

Use this only on a private, inactive copy of a job. Leave the command out to retain the original narration-only mix. Nothing in the service runs this automatically.

Place the matching `timeline.json`, `props.json` and a narration-only H.264 master with stereo 48 kHz audio in the same folder. The command accepts the complete timeline or a preview ending exactly before the outro. The operator identifies the matching master because an equal frame count alone cannot establish its origin.

```bash
python3 scripts/mix_video_assets.py --job-dir "$COPY" --accents-for-narration narration.mp4
```

The planner requires a consistent render plan and word-aligned timing. It can accent a send, transfer, save, check or count reduction. Each event uses a locally synthesized 100 ms sine sweep, at least two seconds apart. The gain is −29 dB for regular events and −26 dB for reductions. A maximum of eight events is distributed across the programme. No eligible events means no candidate.

The music-free `sound-accents-v1` manifest is restricted to offline synthetic fixtures. Existing `sound-assets-v1` jobs still require their declared music and attribution. The mixer checks input hashes, exact frame and sample boundaries, encoded loudness, peak and unchanged video packets. It writes a separate `sound_mixes` candidate and an advisory `sound_mix.json`. Retain the original for comparison. Review on headphones and phone speakers before considering any broader use. A successful technical check leaves rights review, listener approval and delivery eligibility unresolved.
