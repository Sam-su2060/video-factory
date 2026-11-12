# Video Factory Offline Channel Analytics & Minimum-Sample Guardrail Trial (`G1g`)

This runbook documents the test-only **G1g** (`g1g-offline-channel-analytics-v1`) trial for **read-only channel analytics grant admission**, **minimum sample-size and low-view floor guardrails**, and **immutable `F1b` (`topic_scoring.py`) weight preservation**.

## Scope and Non-Goals

- **Offline & Test-Only:** [run_channel_analytics_trial.py](../../tests/run_channel_analytics_trial.py) and [test_channel_analytics_trial.py](../../tests/test_channel_analytics_trial.py) live strictly under `tests/` and write reports only under `/tmp/opencode/...`.
- **Default-Disabled & Grant-Bounded:** Requires explicit `enabled: true`, `mode: "synthetic_offline_fixture"`, fixture channel identity (`^UC_FIXTURE_[A-Z0-9_]{4,32}$`), non-revoked/unexpired window (`issued_at <= as_of < expires_at`), and exact `https://www.googleapis.com/auth/yt-analytics.readonly` scope. Write/upload scopes (`youtube.upload`, `youtube.force-ssl`, `youtubepartner`) and raw OAuth/Bearer tokens are refused.
- **Minimum Sample Size & Low-View Floor Guardrails:**
  - `MIN_COHORT_VIDEOS = 30`
  - `MIN_VIEWS_PER_VIDEO = 500`
  - `MIN_IMPRESSIONS_PER_VIDEO = 2000`
  - `MIN_TOTAL_VIEWS = 25000`
  - Cohorts with a handful of videos (`handful-low-view-5`, `5` videos / `800` total views) or `30` videos below the per-video view floor (`thirty-videos-below-view-floor`, `0` qualified videos / `8,445` total views) are deterministically refused (`sample_sufficient = false`, `pillar_advisory_summary = null`, `weight_tuning_eligible = false`).
- **Immutable `F1b` Scout Weights:** Even when a `32`-video high-view cohort (`qualified-32-video-cohort`, `44,560` qualified views) passes sample-size admission, [topic_scoring.py](../../video-factory/app/video_factory/topic_scoring.py) (`synthetic-coverage-v1`, `rubric_sha256: 6b8cf49fbcce1314a2573750c4c14702b57d7eed4bea963ab94ad8ba8b3f6e13`, `"channelhistory"` in `UNKNOWN`) remains 100% unchanged (`scout_weights_mutated = false`, `weight_tuning_eligible = false`), and `attempt_scout_weight_mutation` fails closed (`automatic_scout_weight_tuning_refused`).

## Commands

Run the 7-test unit suite (host/sandbox):

```bash
python3 -B -m unittest tests/test_channel_analytics_trial.py -v
```

Run the isolated container trial against the pinned image digest:

```bash
python3 -B tests/run_channel_analytics_trial.py \
  --image sha256:981bc8b117c2e757b652bb36d77727fa1a9df938a3842e24f58c5755c28c2079
```

## Verified Trial Receipts (`2026-11-12`)

- **Report Path:** `/tmp/opencode/channel-analytics-trial-6rl0k4xb/report.json`
- **Report SHA-256:** `a21f6b0789ae72fcc1709e50070651977d85b3c8fef3736a19ff5a0ed20803a1`
- **Report Digest:** `d4b8fdcef74379227658ace486070237ff915ea6c4247aa76786f7919d9d309f`
- **Scout Rubric SHA-256:** `6b8cf49fbcce1314a2573750c4c14702b57d7eed4bea963ab94ad8ba8b3f6e13` (`version: "synthetic-coverage-v1"`, `maximum: 30`, `channelhistory_unknown: true`)
- **Source Hashes:**
  - `topic_scoring.py`: `a472f67c1d2bac4f378f8e749c597a64baf37402036ca61c1530e70ee1a3c476`
  - `topic_ledger.py`: `96bb95570d02403a6a2de52e7476839b95d8ae46a851a33fac9a0cc3b8f2334a`
  - `topic_shadow.py`: `c6709a0d584eecb213a2e3c200d8dd117cddaba344ff50d6d99099bd4b0ac2b5`
  - `run_channel_analytics_trial.py`: `de9bf2744acacab5864e70100d73fa062e0ce7f8c1149f44261538a90a382596`
