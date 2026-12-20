# Video generation reliability and narration plan

19 December 2026 · Video Factory · td-d8445f · Local implementation on 20 December under td-9ce91e

## Local results

The operator authorized deployment on 20 December. Release `f84cf6a2f62f403cd8af90a2` is live with English Kokoro word alignment. A checked box indicates implementation and offline testing. The fresh provider pilot and human listening review remain open. The original job was preserved and nothing was published.

| Area | Offline result | Remaining evidence |
| --- | --- | --- |
| Factual support | `366b3df` and `ffe93bf` check model identity, common bounds and counted nouns across excerpts and copy. All four unsupported version references still fail on the original. Omitting those versions in a separate fixture, rebuilding claim links and rechecking the source spans retained eight claims with zero failed text checks. | Review their meaning independently. The replay preserves the old script. |
| Narration | `b4bfdb9` adds speech, pace and tail checks. Three recognizers returned 50 for the scripted 15 near 1:28. All three returned 15, 41 and 11 on a separate six-second take using two sentences. | Listen to both takes. Check an approved fresh script for natural delivery, speaking rate and length. |
| Director | `58f15ea` exercises validated plans, distinct failures, compact recovery on subsequent invocations and reuse on resume. Studio shows the selected source and fallback reason. | Validate real first-attempt behavior in the approved pilot. The original failure cause remains unknown. |
| Variety and thumbnail | `f64173b` checks separate opening, scene, style and thumbnail outcomes. Four comparable Auto fixtures gave four different combinations. The close-up retained the router at full size and 320×180. `412f112` shows the loose cable, reconnection and green indicator alongside the graph. | Check these choices across real briefs. Automatic rotation applies to compatible layouts. The cable illustration requires unambiguous ordered wording. |
| Synchronization | `9df9621` preserves all 291 words in 36 non-overlapping captions below 21 characters/s. One caption starts 310 ms into its first word. Both formats passed all 18 focus and three cable probes. The largest difference from a separate Whisper base.en word timestamp was 147 ms. | The live worker aligned all six archived takes. Human onset marks are still needed. |

The full Python suite ran 1,671 tests across 103 modules. 1,658 passed and 13 skipped. TypeScript, Studio, local fonts and 18 thumbnail checks passed. See [the video handoff](../../../VIDEO_FACTORY_HANDOFF.md) for the private replay, audio checks and release gates.

## Outcome

A viewer should see the problem demonstrated, follow the action as the narrator explains it and hear the same facts that appear on screen. Each job should say which tools actually ran, where a fallback took over and what still needs review.

Use `job_b464e8b6` as a read-only regression case. The [audit and replay results](../../../VIDEO_FACTORY_HANDOFF.md) distinguish the original release `dffc4d2e5eccd75a83c740a0` from the local candidate at `e8fe41b`. A successful replay reuses the old script and voice. Only a fresh generation can test the director, writing and synthesis together.

## Five features to verify

| Feature | What happened | What remains |
| --- | --- | --- |
| Final factual verification | Four version references lack support in their own excerpts. The original thumbnail also promised zero delay. | Keep the local number checks. Repair the evidence or wording and verify every final surface in step 1. |
| AI creative director | The provider call failed. Rules selected the plan. AI still produced the storyboard and script. | Exercise the local 2,048-token limit and distinct error states against real and simulated outcomes in step 3. The original cause is unconfirmed. |
| Cross-video variety | The recorded flag was false. It only measures palette or design rotation. | Check the actual opening, scene sequence and thumbnail independently in step 4. |
| Demonstration thumbnail | An incidental metric displaced the router walkthrough. | Verify the local demonstration preference and three-job layout history across topics in step 4. |
| Word-level synchronization | Six of 18 cues differed from offline word starts by over 250 ms. The largest gap was 799 ms. | Qualify the optional worker and test visible motion and captions against independent listening marks in step 5. |

## Implementation order

### 1. Verify facts before spending time on narration

- [x] Trace each flagged version to its claim and exact supporting passage. Check the subject, version, quantity, units and qualifiers together. If support is missing, omit the claim or narrow the wording to what the evidence establishes. Keep the archived job intact.
- [x] Run the existing checks in `stages/critic.py` before synthesis and again on the final script, prepared speech, captions, diagram labels, cards, title and thumbnail. Preserve claim links through rewrites. Invalidate prior reviews when a source, script or rendered surface changes.
- [x] Prefer a directly supporting primary source where available. Replace clipped, repetitive page titles with readable attribution while preserving the source link and claim mapping.

**Pass when** the unchanged fixture still flags all four references, unsupported “zero delay” copy fails, and a corrected fixture has no unsupported or unresolved material claims. Matching digits alone cannot establish factual support.

### 2. Make the narration accurate, conversational and well paced

- [ ] **Pronunciation first.** Listen to the original at 1:28. Three recognition runs returned “fifty” for scripted “15”. Treat this as a review flag. Independently transcribe short audio windows around critical numbers, versions and names. Compare normalized values to the approved script. Missing or uncertain recognition stays unverified. Forced alignment cannot establish what was said.
- [ ] Test “fifteen” and “fifty” as a contrast pair, plus decimals, acronyms and product names. Use reversible spoken forms in `providers/tts.py` and retain the original display text. For confirmed errors, regenerate the affected take, refresh its cache identity and rebuild dependent timing, captions and reviews. Listen again before clearing the flag.
- [x] **Delivery.** Use plain actions instead of reading headings aloud. Replace “Fixing Hardware uses your live camera” with a sentence such as “Point the camera at the router and check which cable is loose.” Keep one verified idea per sentence. Preserve the requested voice, speed and music setting.
- [x] **Pacing.** Extend the existing voice calibration in `stages/narration.py` with measured section rates after synthesis. The original reached 181 words/min and ran 118.7s against a 150s brief. For this English explainer, try 145–165 words/min overall and review sections above 175. Aim for 135–165s total. Use useful detail, shorter clauses and pauses. Avoid filler, padded silence and forced speed changes.
- [x] **Ending.** Measure the final audible word through the end of the encoded file. The original has 5.8s of silence including a five-second outro. For automatic endings, finish the takeaway over the closing visual or shorten the hold. Try at most two seconds of trailing silence. Preserve intentional end screens and existing saved timelines. Keep Python timing, validation and both Remotion compositions in sync.

**Pass when** a listener can distinguish all test values, the final take matches the approved text, and the opening, fastest passage and ending sound natural. Recheck the full mix against existing loudness and peak limits. The original measured −14.06 LUFS and −2.67 dBTP. The proposed pacing and silence targets are trial criteria for this brief.

### 3. Make director outcomes visible and recoverable

- [x] Exercise `server.py` and `stages/decision_engine.py` with valid, truncated, malformed, timed-out, unavailable and disabled calls. Report the requested and effective plan, decision source and reason separately from storyboard and script success. Show the actual outcome in Studio using safe status fields.
- [x] Inspect the failure category before changing behavior. On confirmed truncation, shorten the requested output and retest the full schema. On invalid JSON, narrow the response shape. On timeout or provider failure, check latency and availability before changing limits. Keep the validated fallback and manual choices intact. Keep additional paid attempts disabled unless covered by an approved budget.

**Pass when** every simulated failure is identified correctly and resumed jobs retain the same validated plan. In the fresh pilot, require a validated director plan for each AI-enabled case. Record every fallback, investigate its cause and rerun the affected case before calling the director reliable.

### 4. Choose the visual story and thumbnail together

- [x] Extend `stages/creative_history.py` to compare the first action, scene sequence, palette, design and thumbnail separately. Record why each choice stayed the same, whether it was pinned, already distinct, missing history or lacked a suitable alternative. Honor pinned styles. Prefer changing the demonstration over a cosmetic recolor.
- [x] In `stages/beats.py`, show the object, action and result. For the router example, follow the loose cable through reconnection and status change. Reserve tables for genuine comparisons. Retain cue protection, visible diagram paths, legible sources and counter-free headers in both formats.
- [x] Exercise `stages/thumbnail.py` and `seo.py` with guidance on and off. A walkthrough should show its subject and action. A benchmark may lead with a verified result. Check the full image and a 320×180 preview for readability, overlap and unsupported copy.

**Pass when** four consecutive comparable Auto briefs avoid repeating an opening and thumbnail combination whenever a suitable alternative exists. Verify the three-job thumbnail history, a pinned layout, an empty history and a benchmark control. Inspect actual frames and thumbnails alongside the recorded choices.

### 5. Synchronize the finished voice, visuals and subtitles

- [x] Qualify the [local English alignment worker](../../video-factory-local-alignment.md) on final processed audio in an isolated environment. Keep valid provider timing first. On missing weights, timeout, changed audio or rejected timing, mark affected sections as estimated. Exercise mixed timing and resume paths.
- [ ] Drive actions, highlights and captions from the same timeline. Check the first visible change in decoded frames against independently marked speech onsets. Include the two largest original gaps, transitions, branching diagrams and the fastest passage.
- [x] Generalize the local subtitle readability improvements in `providers/tts.py` and `stages/timeline.py`. Reflow phrases and use available pauses without revealing the next phrase early. Check both the sidecar and embedded captions.

**Pass when** all 18 reference cues are visible in both formats, with no card covering the active subject. Trial a maximum 250 ms offset from independent marks. Preserve all 291 words in the unchanged replay, with no subtitle overlap or cue above 21 characters/s. Recalculate counts for rewritten scripts.

## Verification and rollout

1. **Offline first.** Add failing cases before each fix. Run the focused suites below, Remotion typecheck and thumbnail checks. Before release, run the full suite and decode candidate media. Compare against the archived job without modifying it.
2. **Fresh tests with separate approval.** Generate one full explainer and one Short using the approved candidate. Then test a comparison and a second walkthrough. Record attempts, validated plans, fallbacks, source failures, repeated choices, timing coverage, pace, silence and listening results for each. Report first-attempt and final outcomes separately. Four examples are a pilot. Track the same measures across subsequent approved jobs to assess ongoing reliability.
3. **Release decision.** Keep unresolved claims and speech discrepancies visible. Preserve independent upload qualification. Review fresh results before an approved rollout. Keep the previous release available and verify the alignment worker can be disabled independently. Push, deployment and publication remain separate decisions.

The baseline at `e8fe41b` passed 158 focused Python tests, TypeScript and 15 thumbnail checks. The local results above supersede that baseline for offline testing. The fresh pilot still needs approval. Run from the repository root with the project's Node version and installed dependencies.

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=video-factory/app:tests python3 -m unittest \
  test_claim_references test_final_text_checks test_generation_quality \
  test_speech_contract test_sentence_fitting test_video_factory_timing \
  test_decision_engine test_creative_history_and_variety test_phone_first_visuals \
  test_local_alignment test_speech_cues test_captions_and_calibration test_av_review
npm --prefix video-factory/remotion run typecheck
(cd video-factory/remotion && node ../../tests/remotion_thumbnail_contract.cjs)
```
