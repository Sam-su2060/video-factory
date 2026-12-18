# Narration, motion and sound quality plan

18 December 2026 · Video Factory · td-27d401

## Outcome

A viewer should be able to follow the same explanation in landscape or portrait. An object appears when it is named, the relevant change is visible as it is explained, and the result stays on screen long enough to understand. Keep the presenter, palette and objects recognizable from the first question to the final answer.

## Baseline and boundaries

Start at `137a884`. The existing factory prepares spoken and display text separately, synthesizes Kokoro audio, detects pauses, builds a 30 fps timeline and renders through Remotion. It already has ordered label matches, full-set continuity, a count grid, an SSR verifier, and media and loudness checks. Preserve those paths as baselines. The existing browser-cache example has three processed takes, eight cues, two aspect ratios and 635 frames. Use it to compare like with like, then exercise a longer mixed-scene timeline.

- Keep one authoritative timeline. Use section-local seconds during alignment, absolute frames for visual and sound cues, and local frames inside Remotion sequences. Never estimate speech from a render's duration when word times exist.
- Keep prepared spelling, pronunciation mappings, approved evidence, provider identity, leading and trailing padding and the selected voice intact. Synthetic examples must be identified. Avoid inferring relationships from keyword proximity.
- Work in the requested order. Commit each coherent, verified phase locally under the existing standing authorization. Keep models, media, caches and experiments outside Git. Record actual results and limits in the video handoff.
- No new paid services or per-job network downloads. Keep heavyweight tools isolated. Push, production installation, deployment, external delivery, timer changes and artifact deletion are separate decisions.

## Implementation sequence

### 1. Align the recorded words

Use [stable-ts](https://github.com/jianfch/stable-ts) first because its alignment API accepts the exact prepared text and the processed audio. Evaluate [WhisperX](https://github.com/m-bain/whisperX) if the first approach misses too many boundaries or takes too long. Avoid unnecessary transcription and speaker identification for single-voice scripts.

- Run an optional local CPU worker after loudness repair and before timeline construction. Load a preinstalled model once per job. Bound the worker's time and inputs and retain provider timestamps when present.
- Bind input to the final audio and prepared text. Reject mismatches, missing words, overlap, negative times, nonfinite numbers and results beyond the processed take. Reuse the existing normalized word contract. Preserve pause estimates for unsupported languages, unavailable models or rejected sections. Identify the source honestly.
- Check individual word and cue placement on real takes, technical pronunciations and numerical text. Measure runtime and coverage. Compare against independently checked boundaries before recommending broad activation. A model timestamp is still an estimate of acoustic onset.

### 2. Explain actions visually

Derive a small, deterministic list of actions from authored data and timed mentions. Distinguish introducing a concept, revisiting it, directing attention along a verified edge, and reducing a count. Keep claim references, source order and units. Pass only validated actions to both compositions. Keep the ordinary beat path when ambiguous.

Verify that a result is hidden up to its cue, an edge travels only between visible linked endpoints, repeated renders agree and unsupported data introduces no invented action. Check the browser, server, cache and 24-to-1 example frame by frame.

### 3. Direct the narrator

Give script generation explicit guidance for questions, explanations and conclusions. Use natural punctuation and a restrained, bounded pace at section granularity with the existing voice and speed control. Retain literal commands, values, acronyms and intentional user choices. Ensure cache identity follows the actual speech settings. Recompute timing from each finished take.

Check slow and fast limits, unchanged neutral cases, identity across sections, pronunciation expansion and natural pauses. Compare one fixed script at the baseline and directed pace. Listening remains the test for naturalness.

### 4. Preserve objects across a longer explanation

Extend the existing exact-set continuity to partial overlap in compatible adjacent scenes. Match only unique normalized names. Keep slots and colors for retained items, release departed slots for newcomers and do not expose newcomers before their cue. Reset at unrelated or incompatible scenes and explicit layout boundaries.

Test reorder, insertion, removal, repeated labels, disjoint chapters, portrait safe areas and a sequence of three or more scenes. Inspect frames on both sides of the cut.

### 5. Review picture and speech together

Check finalized timing, focus, action targets, text and caption placement before rendering. Check the rendered media timeline and audible speech against expected sections after rendering. Surface clear section-level findings, distinguish missing measurements from failures and keep the existing delivery checks. Block objectively broken timing. Treat uncertain acoustic findings as warnings.

Test shifted reveals, missing captions when requested, invalid objects, silent or shifted speech, normal pauses, estimated timing and a clean render. State what the checks cannot certify, including factual accuracy and aesthetic judgment.

### 6. Pilot HyperFrames alongside Remotion

Use [HyperFrames](https://github.com/heygen-com/hyperframes) in an isolated workspace to animate a single original scene from the same cue data. Keep Remotion responsible for composition, captions, narration and final output. Use a trusted local template, fixed dimensions, seekable motion and no remote assets or generated executable input from jobs.

Compare equivalent footage in each aspect ratio. Measure render time, frame count, decoding, cue accuracy, repeatability and integration effort. Retain the native path for unavailable tooling or failure. Make a keep, defer or reject recommendation and leave the pilot off the service path until justified.

### 7. Add restrained sound

Map only significant, validated visual events to quiet, short synthesized sounds. Give the narrator priority with conservative gain, spacing and an event cap. Keep an off switch, preserve the unmodified master and avoid unlicensed assets. Use the existing audio validation and export conventions.

Verify sample placement, overlapping cues, silence when disabled, loudness and peak headroom, unchanged video duration and full decode. Compare the same narration with and without accents before recommending a default.

## Acceptance and rollout

| Check | Evidence to collect |
| --- | --- |
| Speech | Aligned and fallback section counts, input duration, elapsed seconds, per-cue differences and reasons for rejection |
| Motion | Exact frame boundaries, stable identity, factual direction, no early numeric result, caption and camera safety in 16∶9 and 9∶16 |
| Quality review | A clean case and intentionally corrupted cases, plus recorded detection limits |
| Audio | Measured loudness, peak and identical frame count for silent-effects and enhanced versions |
| Regression | Python suite, Remotion typecheck, SSR, font and thumbnail contracts, release inventory and memory checks |
| User review | Local narrated previews, reproducible commands and a concise list of what is active, optional, experimental or still unverified |

Run targeted checks per step and the full suite at integration. Keep explicit settings and fallback behavior available during any later rollout. If synchronization or readability regresses, disable the optional layer or revert its isolated checkpoint after review. Existing jobs and delivered assets remain intact.
