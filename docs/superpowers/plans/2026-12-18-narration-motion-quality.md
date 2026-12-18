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

## Implementation results

All seven steps were implemented and tested locally on 18 December 2026. The service has not been deployed. These measurements describe the test material.

1. **Alignment** · `3adce89`. The stable-ts English tiny and base trials produced zero-duration words. The [optional WhisperX worker](../../video-factory-local-alignment.md) accepted all 59 words of the same three Kokoro takes in 3.8 seconds on CPU. The eight visual cue changes relative to pause estimates were −1, −1, +2, −2, −2, +2, −7 and +4 frames. A separate four-word calibration used isolated words separated by silence and the first 5 ms window above −42 dBFS as a reference. Absolute onset differences were 3, 75, 24 and 28 ms. This small check does not establish accuracy across voices. Two more recordings with commands, an acronym and numbers passed.
2. **Actions** · `a5c95f4`. The noun selects an object. A direct verb can trigger a request, send, check or save gesture. Transfers require a matching directed link. Whole-number decreases use the count scene. Ambiguous labels retain the ordinary beat plan. Visual transitions and sound use the same clock.
3. **Delivery** · `3ae581e`. The prompt directs phrasing, and the speed calculation accounts for questions, short instructions and conclusions. In the fixed-script test the same Kokoro voice produced 634 frames including padding before the outro, compared with 635 previously. A listening review is still needed for expressiveness.
4. **Continuity** · `9c93a88`. Matching concepts keep their slots, colors and fallback icons while new labels wait for their cue. Both layouts passed 48 sampled beats on a simulated 192.3-second timeline with 12 sections and 33 cues. This was a structural rendering test. Narrated playback was tested on the shorter example.
5. **Review** · `230bffc` and `f00e6ef`. The pre-render check compares the script, visual plan, render ranges and captions to the timeline. The post-render check compares decoded volume patterns in 50 ms windows. It flagged deliberately muted audio and a 300 ms delay. It cannot certify the meaning of the pixels, factual correctness or naturalness. Resume discards obsolete diagnostics and preserves authored layout choices.
6. **HyperFrames** · `9b7d77e`. The [isolated count pilot](../../../video-factory/remotion/pilots/hyperframes/README.md) rendered 239 frames in about 2.2 seconds. Independent runs produced identical decoded video hashes. In both final compositions the green download appeared at local frame 176. Keep this optional for custom scenes. Remotion owns the final encode.
7. **Sound** · `b4f50c8`. The [offline comparison](../../video-factory-accents.md) adds three 100 ms accents at frames 79, 235 and 571. The narration-only versions measured −14.14 LUFS and −1.98 dBTP. With accents they measured −14.15 LUFS and −1.94 dBTP. The video packet hashes were unchanged in each aspect ratio.

### Preview calibration and remaining checks

The final regression run passed 1,612 Python tests with 13 skips, including release inventory checks. The 81 storage-sensitive tests used private disk-backed scratch. TypeScript, local font readiness, 12 thumbnail checks, structural rendering and full media decode passed. A second clean alignment-only installation reproduced the three word counts.

The two combined examples are original browser-cache explanations. Each uses three English Kokoro takes, the HyperFrames insert and Remotion captions. The 21.13-second excerpts stop before the outro. Each final file decoded with 634 frames at 30 fps.

For these local listening copies only, cross-correlation of the first three seconds of each take with the decoded master measured a uniform 42.25–42.625 ms delay. After checking that the leading audio was silent, the preview finishing pass removed 2,028 samples at 48 kHz before loudness normalization. The remaining waveform offset measured 0–0.375 ms. Word-boundary uncertainty is separate. Do not apply a fixed offset to other jobs. Check additional encodes and voices before considering general timing compensation.

Before rollout, compare voice-only and accented versions on a phone and headphones. Qualify the optional worker under the service account, then check a real long-form job for cue accuracy, rhythm and continuity. No deployment, upload or publishing authority is implied.
