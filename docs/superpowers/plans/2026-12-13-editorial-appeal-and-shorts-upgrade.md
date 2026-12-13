# Video Factory Editorial Appeal, Visual Variety & Shorts Upgrade Plan (Waves 1–3)

**Date:** 2026-12-13
**Branch:** `professional-youtube-video-pipeline`
**Origin:** Comparative visual/structural analysis of three real-world YouTube videos on GPT-6.3 Astra (`XZeC3PCA19U` Universe of AI — 50.7K views / 2d; `exJn2LHEk0I` RandomAI — 76.4K views / <24h; `MtT9Bq3vHYU` The AI Drill — 86s Short) against our own render (`job_fd743b9e`).
**Design Goal:** Elevate our faceless programmatic pipeline from uniform dark-mode technical dashboards to high-CTR, editorial-grade, fast-paced YouTube videos (both mainstream-friendly and deep-tech) plus native 9:16 YouTube Shorts — without weakening existing evidence, provenance, Remotion determinism, `request_hash` parity, or fail-closed upload QC invariants.

---

## Multi-Session Resume Protocol

Any new agent session picking up this plan after a context/turn limit MUST follow this exact routine:

1. Run `td usage --new-session` and read `AGENTS.md`, `CLAUDE.md`, `PROJECT_MEMORY.md`, `HANDOFF.md`, `VIDEO_FACTORY_HANDOFF.md`, and `CODING_GUIDELINES.md`.
2. Check the **Progress Tracker** below and run `git status -sb` + `git log -n 5 --oneline` to verify which sub-waves are already committed or deployed.
3. Resume from the **first unchecked (`[ ]`) sub-wave**, reading only the target files listed in that sub-wave.
4. Preserve all **Non-Negotiable Invariants** listed below.
5. After completing a sub-wave or full wave:
   - Run its listed verification commands (`tsc --noEmit`, `node --check`, `remotion_thumbnail_contract.cjs`, targeted `unittest` suites, `check_memory_setup.py`, `git diff --check`).
   - Update the checkboxes and commit hashes in this plan + `HANDOFF.md` + `VIDEO_FACTORY_HANDOFF.md`.
   - Propose (or execute only with explicit user approval) a clean local git checkpoint before starting the next wave. Do **not** push or live-deploy without explicit approval.

---

## Progress Tracker

| Sub-Wave | Scope | Status | Commit / Release |
|---|---|---|---|
| **Wave 1.1** | High-CTR thumbnail archetypes (`bold_banner`, `split_vs`), generic-hook ban, clean subtitle fitting, concrete visual prompts | `[x]` Done (committed) | `f8f360a` |
| **Wave 1.2** | Anti-whitepaper story hooks, everyday metric translation, faster editorial pacing, Gate 1 verifier guardrails (`thin_comparison_panel`, `ungrounded_comparison_entity`) | `[x]` Done (committed) | `f8f360a` |
| **Wave 1.3** | Topic Scout dual-angle framing (Public vs Technical) stored in `_memory/topics.sqlite` and wired to Studio Audience picker buttons | `[x]` Done (committed) | `f8f360a` |
| **Wave 2.1** | Local vendored editorial serif font (`Instrument Serif` / `Playfair Display` italic) + font manifest + mixed sans/italic-serif headline helper | `[x]` Done (committed) | `dabb0d1` |
| **Wave 2.2** | High-contrast & light-card Remotion palettes (`editorial-contrast`, `studio-cobalt`) + borderless/white-card styling + warm-cream beat resets | `[x]` Done (committed) | `dabb0d1` |
| **Wave 2.3** | 5 editorial Remotion scene primitives (`KineticStatContrast`, `QuoteReactionWall`, `ScoreboardTracker`, `VisualMetaphorCard`, `ChapterStinger`) + beat/verifier wiring | `[x]` Done (committed) | `dabb0d1` |
| **Wave 3.1** | Native 9:16 vertical `ShortsVideo.tsx` Remotion composition (`1080x1920`), word-highlighted bottom captions, `aspect_ratio` end-to-end transport | `[x]` Done (committed) | `dabb0d1` |
| **Wave 3.2** | Studio one-click **"Generate 60s Short"** from Trending Topics & completed jobs + companion Short metadata/linking | `[x]` Done (committed) | `dabb0d1` |

---

## Non-Negotiable Invariants (All Waves)

1. **Legacy `Root.tsx` & `ThumbnailStill.tsx` contracts untouched:** `tests/remotion_thumbnail_contract.cjs` enforces strict `{title, subtitle}` ASCII schema and zero `<img`/`<script`/`url(` on `ThumbnailStill.tsx`. All new thumbnail layouts live in `TopicThumbnailStill.tsx` (`src/topic-thumbnail-index.tsx`).
2. **Legacy `request_hash` & brief parity:** Default/omitted new fields (`thumbnail_mode=""/"auto"`, `aspect_ratio="16:9"`, etc.) MUST be omitted from `normalized_request_metadata()` and `_canonical_reuse_brief()` so existing idempotency keys/hashes never drift.
3. **`_target_section_count(target_minutes)` signature & formula preserved:** `tests/test_structured_brief_targets.py` asserts `_target_section_count(2.5) == 5` and `_target_section_count(4) == 8`. Pacing adjustments must use a separate helper or upper bound without breaking `_target_section_count`.
4. **Offline determinism & font manifest:** Every Remotion font must be vendored locally under `video-factory/remotion/src/fonts/` with license + entry in the font manifest verified by `tests/test_video_factory_release.py::test_font_manifest_matches_vendored_assets_and_licenses`. No runtime CDN calls.
5. **Fail-closed upload QC & secrets:** Never weaken `upload_qc.py` (`QUALIFIED_PROFILES = {}`), never inject credentials into briefs/URLs/logs, never store secrets in memory files.
6. **Release registration:** `scripts/video_factory_release.py` automatically bundles `video-factory/app/**/*.py` and `video-factory/remotion/src/**/*`. Any new script under `scripts/` or `remotion/scripts/` or `workflows/` MUST be explicitly added to `release_sources()` and tested in `tests/test_video_factory_release.py`.

---

## Wave 1 — Fast CTR, Storytelling, Guardrails & Dual-Angle Topic Scout

**Objective:** Fix the concrete flaws observed in `job_fd743b9e` (generic `"SYSTEMS BREAKDOWN"` thumbnail, mid-sentence truncated subtitle, whitepaper narration, 1-bar benchmark chart, fabricated comparison model `"Open-Weights Sovereign-70B"`, and dry engineering-only trending titles) without changing container images or font assets.

### Wave 1.1 — High-CTR Thumbnail Archetypes & Copy Hygiene
- **Files:**
  - `video-factory/app/video_factory/stages/thumbnail.py`
  - `video-factory/remotion/src/compositions/TopicThumbnailStill.tsx`
  - `video-factory/remotion/src/topic-thumbnail-index.tsx`
  - `video-factory/app/video_factory/server.py`
  - `scripts/video_factory_studio.py`
  - `scripts/n8n_bridge.py`
  - `scripts/videojob.py`
- **Specification:**
  1. Expand `THUMBNAIL_MODES` to `("auto", "ai_hybrid", "bold_banner", "split_vs", "remotion_template")`.
     - Preserve `resolve_effective_thumbnail_mode("auto", env_default="ai_hybrid", has_api_key=True) == "ai_hybrid"` and `has_api_key=False -> "remotion_template"` for backward compatibility.
     - Add `resolve_thumbnail_layout(effective_mode, *, request_category="", entities=None, banner_text="", audience_profile="") -> str` returning `"ai_hybrid" | "bold_banner" | "split_vs"`:
       - Explicit `"bold_banner"` / `"split_vs"` always render via `TopicThumbnailStill` with `layout="bold_banner"` / `layout="split_vs"` (using AI art if available and appropriate, or crisp high-contrast programmatic backdrops if API key is absent or art fails — no downgrade to plain `ThumbnailStill` unless Remotion still itself fails).
       - Under `"auto"` (when `effective_mode == "ai_hybrid"` and no explicit `ai_hybrid` override was requested): pick `"split_vs"` for `head_to_head_comparison` with `>= 2` entities, `"bold_banner"` when a punchy `banner_text` exists or `audience_profile in {"general_public", "tech_curious"}`, else `"ai_hybrid"`.
  2. Upgrade `TopicThumbnailStill.tsx` with additive optional props (`layout`, `banner_text`, `badge_callout`, `left_label`, `right_label`):
     - `layout="ai_hybrid"`: existing two-zone composition with cleaner subtitle box (hidden when empty).
     - `layout="bold_banner"` *(Universe of AI style)*: full-bleed dark-scrimmed artwork (or rich radial editorial backdrop), crisp upper entity/eyebrow badge, massive bold white primary headline, and a high-contrast vivid crimson/amber impact banner (`banner_text`, e.g., `"BEATS FABLE!"`, `"10X CHEAPER!"`), plus optional angled corner callout tag (`badge_callout`).
     - `layout="split_vs"` *(RandomAI style)*: sharp 50/50 vertical split (deep cobalt/emerald left vs midnight/coral right, optional AI art behind soft split gradient), bold high-contrast top pills (`left_label` lime pill vs `right_label` warm-cream pill), glowing center `VS` medallion, and optional compact bottom kicker strip (`title`).
  3. Fix thumbnail copy & prompt hygiene in `server.py` + `thumbnail.py`:
     - `_clean_thumbnail_subtitle()` / `_fit_ascii_lines(..., clean_connectors=True)`: never leave a trailing dangling connector (`and`, `or`, `of`, `the`, `for`, `to`, `with`, `in`, `on`, `at`, `by`, `vs`, `from`, `a`, `an`) or trailing `:`, `,`, `-`, `/`.
     - Ban generic filler `thumbnail_text` labels (`SYSTEMS BREAKDOWN`, `DEEP DIVE`, `TECH OVERVIEW`, `TECHNICAL GUIDE`, `ENGINEERING REVIEW`, `FULL ANALYSIS`, `COMPLETE GUIDE`, `SYSTEM OVERVIEW`, `ARCHITECTURE GUIDE`). When the LLM emits one, deterministically synthesize a subject-anchored hook from `youtube_title` / `topic`.
     - Extend `_llm_seo_overrides()` JSON schema with optional `"thumbnail_banner"` (2–3 uppercase punch words, max 22 chars, e.g. `"BEATS FABLE!"` or `"10X CHEAPER"`) and tighten `"thumbnail_text"` rules to name the subject or core contrast.
     - Upgrade `build_thumbnail_visual_prompt()` to support `layout` (`ai_hybrid` / `bold_banner` / `split_vs`) and explicitly instruct against generic sci-fi crystal cubes in favor of concrete, recognizable topic visuals.
  4. Expose `bold_banner` and `split_vs` in Studio defaults & Edit Thumbnail drawer (plus optional Banner Text input in Edit Thumbnail) and allow them in `n8n_bridge.py` / `videojob.py` / `server.py` validation.

### Wave 1.2 — Anti-Whitepaper Storytelling, Editorial Pacing & Gate 1 Verifier Guardrails
- **Files:**
  - `video-factory/app/video_factory/server.py`
  - `video-factory/app/video_factory/stages/verifier.py`
  - `video-factory/app/video_factory/stages/lesson_memory.py`
- **Specification:**
  1. **Snappier Editorial Pacing** (`server.py`):
     - Keep `_target_section_count(target_minutes)` unchanged (`max(4, min(14, int(float(target_minutes) * 2)))`).
     - Add `_editorial_section_range(duration_minutes: float) -> tuple[int, int]` used by `build_architect_prompt()` and `_sanitize_blueprint()` so longer videos (≥3 min) target **~20–28s per section** (`min_sec = _target_section_count(d)`, `max_sec = min(16, max(min_sec, int(round(d * 2.5))))`) instead of dragging 40–45s per static slide.
  2. **Story-Driven Cold Opens, Caveat Steelmanning & Everyday Metric Translation** (`server.py`):
     - In `build_architect_prompt()` & `build_prompt()`:
       - Ban textbook/whitepaper openers (*"Production engineering teams often assume..."*, *"Rigorous evaluation across standardized..."*, *"Architectural decisions inevitably involve..."*). Start with concrete human tension, recent backstory/conflict, or direct viewer stakes.
       - Mandate a dedicated **"Where it doesn't win / Real limits"** caveat beat on model releases, tools, and comparisons.
       - Mandate **everyday user metric translation** alongside raw API stats (e.g., cost per real task/video, subscription impact, speed/time saved).
     - In `_llm_seo_overrides()`: ban dry `"X Architecture: Benchmarks & Systems Deep Dive"` titles unless `deep_tech` audience explicitly asked; favor curiosity/contrast/outcome titles.
  3. **Gate 1 Verifier Guardrails** (`stages/verifier.py`, `stages/lesson_memory.py`):
     - Add `thin_comparison_panel` (`owner="content_fixable"`, `severity="error"`): fires when `visual_hint == "benchmark"` has `< 2` items in `benchmark_chart.items`, or `leaderboard` / `comparison` has `< 2` items.
     - Add `ungrounded_comparison_entity` (`owner="content_fixable"`, `severity="error"`): fires when a `benchmark_chart`, `leaderboard_items`, or `table_rows` in a `factual` section contains (a) placeholder/fabricated competitor labels (`Model A`, `Model B`, `Competitor X`, `Sovereign-70B`, `Open-Weights Sovereign`, `Baseline Model`, `Generic ...`) OR (b) when `verified_claims` is non-empty, a named versioned AI model (`GPT-x`, `Claude x`, `Gemini x`, `Llama x`, `DeepSeek x`, `<Word>-<digits>B`) that appears in neither the `topic` nor any claim in `verified_claims`.
     - Add both codes to `ANOMALY_LESSON_TEMPLATES` in `stages/lesson_memory.py`.

### Wave 1.3 — Topic Scout Dual-Angle Framing (Public vs Technical) Wired to Studio Audience Buttons
- **Files:**
  - `video-factory/app/video_factory/stages/topic_scout.py`
  - `scripts/video_factory_studio.py`
- **Specification:**
  1. **Backward-compatible SQLite migration** in `init_topic_store()`:
     - Inspect `PRAGMA table_info(topics)` and run `ALTER TABLE topics ADD COLUMN ...` if absent for:
       - `public_title TEXT NOT NULL DEFAULT ''`
       - `public_suggested_topic TEXT NOT NULL DEFAULT ''`
       - `public_key_points_json TEXT NOT NULL DEFAULT '[]'`
     - `_row_to_topic_dict()` safely handles older read-only DBs missing those columns (via `row.keys()` check) and always returns `public_title`, `public_suggested_topic`, `public_key_points`.
  2. **Dual-angle LLM prompt & deterministic fallback** in `topic_scout.py`:
     - Update `_build_llm_prompts()` so each selected item emits BOTH technical framing (`title`, `suggested_topic`, `key_points`) AND broad public framing (`public_title`, `public_suggested_topic`, `public_key_points` — plain-English curiosity hook + 3 everyday-impact points).
     - Add deterministic `_default_public_topic(cluster)` and `_default_public_key_points(cluster)` fallbacks when LLM is off or omits public fields.
  3. **Studio Audience-Synced Topic Cards & Generation** (`scripts/video_factory_studio.py`):
     - In `_handle_topic_generate()`: when `audience_preset in {"general_public", "tech_curious"}` (or resolved `audience` is non-technical/public), select `topic.get("public_suggested_topic") or topic["suggested_topic"]` and `topic.get("public_key_points") or topic.get("key_points")`.
     - In `STUDIO_HTML`: clicking **General Public** or **Tech Curious** on a trending topic card immediately swaps the displayed card headline & bullet preview to the public framing (showing a subtle `Public angle` pill when public framing is active), and **Load in Form** copies the active framing into `#topic-input` & `#keypoints-input`!

### Wave 1 Verification Checklist
- `python3 -m py_compile` on all touched Python modules
- `(cd video-factory/remotion && npx tsc --noEmit && node ../../tests/remotion_thumbnail_contract.cjs)`
- `TMPDIR=/tmp python3 -m unittest tests/test_topic_thumbnail_and_operator_upload.py tests/test_topic_scout.py tests/test_video_factory_studio.py tests/test_verifier_and_lesson_memory.py tests/test_structured_brief_targets.py tests/test_video_factory_quality.py tests/test_creative_brief_forwarding.py tests/test_video_factory_release.py -v`
- `python3 scripts/check_memory_setup.py && git diff --check`

---

## Wave 2 — Editorial Visual Design System & 5 High-Retention Scene Primitives

**Objective:** Close the visual polish gap with Universe of AI (`XZeC3PCA19U`) and RandomAI (`exJn2LHEk0I`) using 100% deterministic local Remotion components.

### Wave 2.1 — Local Editorial Serif Font & Mixed Sans/Italic-Serif Typography
- **Files:**
  - `video-factory/remotion/src/fonts/` (vendor SIL OFL `instrument-serif-italic-latin.woff2` + license text + update font manifest JSON)
  - `video-factory/remotion/src/fonts.ts` (export `editorialSerifFontFamily`, register inside existing `queueMicrotask` `delayRender` loader)
  - `video-factory/remotion/src/components/EditorialHeadline.tsx` (new small helper parsing `*emphasis*` spans into italic serif + accent tint; safe plain React text spans, zero `dangerouslySetInnerHTML`)
  - `tests/test_video_factory_release.py` (confirm `test_font_manifest_matches_vendored_assets_and_licenses` passes)
- **Exit Criteria:** `tsc --noEmit`, `remotion_thumbnail_contract.cjs`, font manifest test, and SSR test rendering `*emphasis*` in `Instrument Serif` italic.

### Wave 2.2 — High-Contrast & Light-Card Visual Palettes (`editorial-contrast` & `studio-cobalt`)
- **Files:**
  - `video-factory/remotion/src/compositions/AgentSkillsVideo.tsx`
  - `video-factory/app/video_factory/server.py`
  - `video-factory/app/video_factory/stages/decision_engine.py`
  - `scripts/video_factory_studio.py`, `scripts/n8n_bridge.py`, `scripts/videojob.py`, `scripts/build_production_workflow.py`, `workflows/video-factory-production.json`
- **Specification:**
  - **`editorial-contrast`** *(Universe of AI aesthetic)*: pure matte `#0d0d0f` canvas, `frame_color="none"` auto-pairing when frame is `theme`, hairline bottom citation footer, giant white display typography, and **crisp bright-white (`#ffffff` / `#f8fafc`) elevated data cards/tables** with crisp slate-900 text and soft blue/amber winner cell highlights.
  - **`studio-cobalt`** *(RandomAI aesthetic)*: vibrant royal-blue radial/diagonal studio backdrop (`#1b5fd9` → `#2563eb` → `#1e40af`), **elevated white rounded UI cards** (`borderRadius: 24`, crisp shadow), emerald vs terracotta contender accents, and optional **warm-cream (`#f5f2ea`) full-screen typographic beat resets** between chapters.
  - Decision Engine recommends `studio-cobalt` for `head_to_head_comparison` / `general_public` visual-comparison briefs and `editorial-contrast` for `model_release` / `editorial` briefs when `theme_palette` is `auto`.
- **Exit Criteria:** `tsc --noEmit`, Node 24 React SSR contract checks for both new themes, `verify-ssr-contract.mjs` pass, and live Chromium still inspection of white-card contrast & readability.

### Wave 2.3 — 5 New Editorial Scene Primitives
- **Files:**
  - `video-factory/remotion/src/scenes/KineticStatContrast.tsx` — giant before→after stat reveal (e.g., `$5.11` → `$0.26`, `3x`, `24 days`) with animated numeric transition + 1-line "so what?" kicker.
  - `video-factory/remotion/src/scenes/QuoteReactionWall.tsx` — 1–3 sourced editorial quote cards from `research.json` (author, affiliation/source, exact excerpt, accent highlight).
  - `video-factory/remotion/src/scenes/ScoreboardTracker.tsx` — running head-to-head round scoreboard (`Entity A  2 - 1  Entity B`) with round checklist & winner crown highlight.
  - `video-factory/remotion/src/scenes/VisualMetaphorCard.tsx` — programmatic visual metaphors (`ratio_strip` like `4 out of 5` cards, `radial_timer` like `26h`, `replaces_crossing` like crossed-out legacy artifact → modern workflow).
  - `video-factory/remotion/src/scenes/ChapterStinger.tsx` — crisp 1.5–2s full-bleed pattern-interrupt act opener (`02 / Video & Sound` or warm-cream typographic beat reset + bottom progress dots).
  - Wire new visual hints (`stat_contrast`, `quote_wall`, `scoreboard`, `metaphor`, `stinger`) cleanly into `AgentSkillsVideo.tsx`, `server.py` sanitizers/prompts, `stages/beats.py`, `stages/critic.py` (`VISIBLE_FIELDS`), and `stages/verifier.py` (`_item_labels_for_section` + SSR probe).
- **Exit Criteria:** Node 24 React SSR tests for all 5 scenes (zero overlap, monotonic beat focus, `VISIBLE_FIELDS` coverage), `verify-ssr-contract.mjs`, and Chromium still visual audit.

---

## Wave 3 — Native 9:16 YouTube Shorts Pipeline & One-Click Companion Generation

**Objective:** Turn every trending topic or completed long-form job into a high-discovery 45–85s vertical YouTube Short (`1080x1920`) reusing the same research, voice, and verification infrastructure.

### Wave 3.1 — `aspect_ratio` End-to-End Transport & `ShortsVideo.tsx` Vertical Composition
- **Files:**
  - `video-factory/remotion/src/compositions/ShortsVideo.tsx` (1080×1920 vertical layout: top-third mixed-serif hook/title, middle visual stage supporting `KineticStatContrast`, `VisualMetaphorCard`, `BeforeAfter` comparison, `ScoreboardTracker`, `QuoteReactionWall`, and `ChapterStinger` numbered `01..05` cards; bottom safe zone with word-highlighted karaoke captions + progress dots; respects YouTube Shorts UI safe margins: bottom 340px / right 140px clear of interactive cards).
  - `video-factory/remotion/src/shorts-index.tsx` (dedicated entry point registering `<Composition id="ShortsVideo" width={1080} height={1920} ... />` without mutating `Root.tsx` so legacy Node loader tests keep `AgentSkillsVideo` & `ThumbnailStill` isolated).
  - `video-factory/app/video_factory/server.py`, `scripts/n8n_bridge.py`, `scripts/videojob.py`, `scripts/build_production_workflow.py`, `workflows/video-factory-production.json`:
    - Add optional `aspect_ratio: "16:9" | "9:16"` (default `"16:9"`, omitted from `request_hash` when `"16:9"` to preserve legacy hash parity).
    - When `aspect_ratio == "9:16"`: cap default duration to `60s` (`45–85s`), enable crisp word-highlighted captions by default (`captions_enabled=True`), select `ShortsVideo` composition at `1080x1920` (scale `1.0`), fast 4–6 beat pacing, and vertical-safe FFmpeg YouTube delivery profile (`1080x1920` H.264 High + 128k AAC `-14 LUFS`).
- **Exit Criteria:** `tsc --noEmit`, `request_hash` parity test, Node 24 SSR test for `ShortsVideo`, offline synthetic 1080×1920 render & ffprobe dimension/decode verification.

### Wave 3.2 — Studio One-Click **"Generate 60s Short"** Companion Workflow
- **Files:**
  - `scripts/video_factory_studio.py`
  - `video-factory/app/video_factory/stages/topic_scout.py` (optional `short_job_id` linkage or companion job listing)
  - `tests/test_video_factory_studio.py`, `tests/test_topic_scout.py`
- **Specification:**
  - Add a compact **"Generate Short (9:16)"** button alongside **Generate Video** on each Trending AI Topics card (respecting the card's selected Audience button and using public framing by default for Shorts!) AND a **"Create 60s Short from Job"** button on completed 16:9 jobs in Studio preview.
  - Display a `9:16 Short` badge on vertical jobs in Studio Recent Jobs + vertical phone-frame preview player styling (`max-width: 360px` centered).
- **Exit Criteria:** Full Studio HTTP + JS `node --check` tests, release verification (`test_video_factory_release.py`), and end-to-end offline dry-run verification.

---

## Session Resume Log

- **2026-12-13 — Wave 1 (`1.1`–`1.3`):** Committed locally at `f8f360a` on `professional-youtube-video-pipeline`.
- **2026-12-13 — Waves 2 & 3 (`2.1`–`2.3`, `3.1`–`3.2`):** Committed locally at `dabb0d1` on `professional-youtube-video-pipeline` across all production modules, Remotion compositions/scenes, n8n workflow export, Topic Scout SQLite migration, and Studio Shorts endpoints/UI.
  - Registered `ShortsVideo` (`1080x1920`) via dedicated `video-factory/remotion/src/shorts-index.tsx` instead of `Root.tsx`.
  - Verification passed locally: `py_compile` across 13 modified/new Python files, `npx tsc --noEmit` (`0` errors), `node ../../tests/remotion_thumbnail_contract.cjs` (`12/12` checks pass), and `248/248` unit/integration tests across 17 suites (`test_wave2_editorial_system.py`, `test_wave3_shorts_pipeline.py`, `test_editorial_visuals.py`, `test_final_text_checks.py`, `test_verifier_and_lesson_memory.py`, `test_decision_engine.py`, `test_structured_brief_targets.py`, `test_creative_brief_forwarding.py`, `test_production_workflow.py`, `test_video_factory_release.py`, `test_video_factory_offline_media.py`, `test_claim_references.py`, `test_remotion_visual_contract.py`, `test_topic_thumbnail_and_operator_upload.py`, `test_topic_scout.py`, `test_video_factory_studio.py`, `test_video_factory_quality.py`).
- **2026-12-13 — Live Rollout (`2641f84c4d12b98cc661e554`):** Staged and activated immutable release `/var/lib/video-factory/releases/2641f84c4d12b98cc661e554` (`140` files verified, `previous -> 00748fdfcee477e08e7fded8`, snapshot `/var/lib/video-factory/backups/20261213-210453-16743`), restarted `video-factory.service`, `n8n-bridge.service`, and `video-factory-studio.service`, and synced active `Video Factory - Production` (`zE0sWycroyhXqhzh`, `active=True`, `29` nodes, `youTubeOAuth2Api` `uM1kJq7q9N4HB3yG` intact, backup `/var/lib/video-factory/backups/workflows-20261213-210509/zE0sWycroyhXqhzh.json`). Live checks passed across all 6 services, `check_preview_readiness.py` (`release_match=true`, `preliminary_checks_passed=true`), live container probe, bridge `/health`, and Studio `/health` + `/api/defaults` + `/api/topics` + `/` UI controls + CSRF `403` + invalid aspect `400`.
  - Managed rollback: `sudo env ROLLBACK=1 bash /home/user3/n8n_srv/scripts/deploy_video_factory_overrides.sh`.
  - Remaining gates: `git push`, optional docs commit for live-deployment tracking, and operator YouTube OAuth reconnect (`uM1kJq7q9N4HB3yG`) if still needed.
