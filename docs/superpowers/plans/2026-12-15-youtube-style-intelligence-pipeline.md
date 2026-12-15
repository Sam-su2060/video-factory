# YouTube Packaging & Style Intelligence Pipeline — Implementation Plan

**Date:** 2026-12-15
**Branch:** `professional-youtube-video-pipeline`
**Design Goal:** Add a safe, policy-compliant, API-only, zero-`yt-dlp`, zero-multimodal-cost YouTube packaging and design intelligence pipeline running on the same host, cleanly feeding Stage 0 Director, Architect, SEO, Thumbnail layout selection, Topic Scout demand validation, and Video Factory Studio governance without weakening any existing safety, determinism, or anti-repetition invariants.

---

## Approved Configuration Decisions

1. **Hybrid Pattern Activation Mode (Both):**
   - Newly mined patterns default to `status = "candidate"` requiring 1-click **Approve** (or **Pin** / **Disable**) in Studio.
   - An explicit opt-in setting (`auto_activate_enabled`, default `false`, `auto_activate_threshold = 80`, `auto_activate_min_samples = 3`) stored in `_memory/style_playbook.sqlite` allows automatic promotion of high-confidence, sanitized patterns to `active` when enabled in Studio or passed explicitly on a scout run, while lower-confidence patterns still land in `candidate`.
2. **Curated Default Watchlist + Full Studio Management (Both):**
   - First-time initialization seeds an editable curated default list of 8 well-known AI explainer/benchmark handles (`watchlist_seeded = "1"` so operator deletions are never silently re-added).
   - Operators can add `@handle` or `UC...` channels, toggle enabled/disabled, remove channels, or explicitly reset defaults in Studio.

---

## Progress Tracker

| Wave | Scope | Status |
|---|---|---|
| **Wave 1** | `fetch_video_factory_env.sh` optional `YOUTUBE_API_KEY`, stdlib `stages/youtube_style_scout.py` (SQLite 29-day TTL store, watchlist, YouTube API v3 client, outlier scorer, chapter/title/ephemeral FFmpeg+Tesseract analyzer, text-only LLM/fallback distiller, sanitizer), unit tests | `[x]` Done |
| **Wave 2** | Pipeline integration: `decision_engine.py`, `thumbnail.py`, `topic_scout.py` (0-API-call local demand boost), `server.py` routes & read-only prompt/layout hooks | `[x]` Done |
| **Wave 3** | `n8n_bridge.py` proxy routes, `build_style_scout_workflow.py` + `workflows/video-factory-style-scout.json` (inactive by default), `video_factory_studio.py` Style Playbook UI, APIs & Telegram `style_digest` | `[x]` Done |
| **Wave 4** | `video_factory_release.py` manifest registration, `test_video_factory_release.py`, full regression verification, `PROJECT_MEMORY.md` / `HANDOFF.md` / `VIDEO_FACTORY_HANDOFF.md` updates, local git checkpoint | `[x]` Done |

---

## Non-Negotiable Safety & Repo Invariants

1. **Zero `yt-dlp`, Zero Scraping, Zero Stream Downloads:** Official YouTube Data API v3 only via read-only `YOUTUBE_API_KEY` sent via `X-Goog-Api-Key` header (never serialized in URLs/logs/errors). Completely isolated from upload OAuth (`uM1kJq7q9N4HB3yG`).
2. **YouTube API Policy III.E.4 (≤30-Day Retention):** `youtube_observations` enforces `expires_at = fetched_at + 29 days` with automatic purge on scout runs and read-time `expires_at > now` filtering. Ephemeral thumbnail JPEGs (allowlisted `i.ytimg.com` / `i9.ytimg.com`, `<= 2 MiB`) live only in `tempfile.TemporaryDirectory()` and are deleted unconditionally in `finally`.
3. **Firewall From Factual Grounding:** YouTube data never enters `stages/research.py`, `research.json`, `claim_catalog`, or `verified_claims`.
4. **Anti-Poisoning & Prompt-Injection Defense:** Every `style_patterns.rule_text` passes strict `sanitize_style_rule_text()` and `structured_bias_json` passes strict enum/range validation.
5. **Anti-Repetition & Overrides:** Explicit user overrides always win; `creative_history.py` cooldown rotation always runs after style preferences so sequential videos stay visually varied.
6. **Backward Compatibility:** `Root.tsx`, `ThumbnailStill.tsx`, `upload_qc.py` (`QUALIFIED_PROFILES = {}`), `_target_section_count()`, and legacy `request_hash` parity remain untouched. `youtube_style_scout.py` is 100% stdlib so host helpers remain free of provider SDK dependencies.

---

## Separate Operator Gates (Post-Implementation)

1. Provision `YOUTUBE_API_KEY` (restricted to YouTube Data API v3 in Google Cloud Console) in Bitwarden Secrets Manager (BWS) and run `sudo systemctl start video-factory-secrets.service` after deployment.
2. Deploy staged immutable release (`deploy_video_factory_overrides.sh`) and restart `video-factory`, `n8n-bridge`, and `video-factory-studio`.
3. Import and optionally activate `workflows/video-factory-style-scout.json` in n8n after a manual `dry_run: true` check.
4. `git push` remains a separate approval gate.
