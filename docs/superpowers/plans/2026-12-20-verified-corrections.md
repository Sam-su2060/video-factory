# Correct known failures before the video is delivered

20 December 2026 · Video Factory · td-adb3e4, td-e013fd · Steps 1 to 3 implemented locally, not deployed

Follows the [generation reliability plan](2026-12-19-generation-reliability.md). Release `f84cf6a2f62f403cd8af90a2` detects most of the problems in `job_363183b0` and delivers the video anyway. This plan connects each check to a repair, then holds the job if the repair fails.

## Why the last fixes did not hold

| Symptom | Cause confirmed in code or by replay |
| --- | --- |
| Eight failed text checks shipped | Gate 1 is the only stage that can rewrite a script. It never runs the text checks. Replaying it on the saved script returns `pass` with zero anomalies, while `build_final_text_report` fails the same script. Later stages write the failures to a file and continue. |
| “Zero-Delay” could not have been repaired | `apply_targeted_section_repairs` does not accept `section_title`. |
| “Always active camera” contradicts OpenAI | Research held 11 claims. `server.py:4127` keeps the first eight. The dropped eleventh says the camera is only active when live video is turned on. `upload_qc.py:146` has the same cut. |
| “41 voices” failed although true | The check compares against the claim sentence and ignores its source excerpt, which says “41 unique voices”. |
| Meaning was never reviewed | `VIDEO_FACTORY_SEMANTIC_CRITIC` is off by default. Number checks cannot judge battery or privacy wording. |
| “15” heard as “50” in two jobs | `am_liam` blurs “-teen” before “new” inside a long take. See the test below. The speech check runs after synthesis and only writes a report. |
| The speech warning is easy to ignore | It flagged four of six sections. One was a real number error. The others were “1.2” heard as “1”, a stray “1” and a misspelled name. |
| 172 words/min, 13s short | Section speeds were 0.95 to 1.0. The word budget used 2.78 words/s, or 167 words/min, so the script was written for a fast read. Nothing adjusts speed after measuring. |
| Generic “Manual Steps” opening | The prompt says “plus kind-specific fields” without naming them. The model sent `items`. `VisualMetaphorCard.tsx:229` then filled in its own default text. |
| Thumbnail missed the camera | `_demonstration` requires a listed opening type, and `metaphor` and `architecture` are not on it. Removing that condition alone selects a padlock, because the subject comes from keyword order. |
| Empty chart for about eight seconds | Both bars stay at zero opacity until their spoken cue, at frame 2,944 of a section that starts at 2,692. |
| 4 out of 5 drawn as a full bar | Bars scale to the largest value. The chart has no way to state “out of 5”. |

## Number test

Local Kokoro, no live service calls. Seven numbers from 13 to 19, three voices, the full text of section five. Three recognizers scored each take, and two had to agree.

| Method | Correct | Notes |
| --- | --- | --- |
| Current full section | 20 of 21 | The miss is `am_liam` with 15, the shipped case. |
| Changed stress on “-teen” | 19 of 21 | Fixes 15 and breaks 14, heard as “for teen”. Rejected. |
| **Sentence synthesized on its own, then joined** | **21 of 21** | Recommended repair. |

A narrow check that only looks for missing values from 13 to 19 and 30 to 90, using the recognizer already in production, caught every wrong take. It also raised a false alarm on three correct current takes and one correct repaired take. A false alarm costs one extra local synthesis or a short listen. These are recognizer results. A person still needs to listen.

Kokoro speed is not proportional. On this script the voiced rate was 176 words/min at 1.0, 168 at 0.90, 161 at 0.85, 145 at 0.80 and 128 at 0.75. About 0.83 should reach 155 words/min and, with the existing pauses, land near 150s. Measure each take instead of calculating the speed.

Takes, scores and scripts are in `~/Videos/number-repair-20261220/`.

## Work, in order

Each step starts with a failing test built from `job_363183b0`. Commit each verified step separately.

### 1. Give the writer all the evidence and repair unsupported text

- [x] Replace both `[:8]` cuts with one shared limit of 16, below the existing maximum of 24. Put claims that match the request's key points first. Keep saved jobs valid against the catalog they were written with.
- [x] In `critic.py`, accept a number that appears in the linked claim or its cited excerpt.
- [x] Run the text checks inside Gate 1. Turn each failure into a `content_fixable` anomaly naming the field, the unsupported value and the linked claims. The existing limit of two repair attempts stays.
- [x] Allow repairs to change `section_title`. Recheck the whole script after every repair.
- [x] If an unsupported title remains, replace it with a plain title built from that section's claim. Apply the same rule to every SEO field, chapters included. `ground_thumbnail_copy` already does this for thumbnails.
- [x] Run the semantic review on the script before synthesis and pass its findings to the same repair. Review the final text once more before rendering.

**Done when** the saved script fails Gate 1 on “Zero-Delay” and passes on 41 voices. With stubbed model replies, a repaired title passes, a refused repair gets the plain title, and the camera-control claim reaches the writer. The four unsupported versions in `job_b464e8b6` must still fail.

**Result, 20 December.** The archived script fails only on “Zero-Delay”, which becomes “==Split-Screen== Help” without a paid call. “41 voices” passes and all 11 claims reach the writer. Differences from the plan:

- Gate 1 reports only material values: prices, percentages, versions, units, counts above 12 and zero-delay promises. The raw check also flagged phrases such as “four steps” and “zero-day”. The strict final report is unchanged.
- The existing semantic review stays off. It must return a hash and verdict for every screen text, which needs about 31 to 39 KB per reply and exceeds its own output limit. A shorter review returns only problems with exact quotes, then rechecks the sections that changed.
- Repairs now use minimal reasoning. High reasoning shares the 4,096-token reply limit and could cut the answer off.
- Spending is reserved before each call and stored in `correction_spend.json`, so a requeued job shares one limit. `VIDEO_FACTORY_CORRECTION_BUDGET_USD` is off by default in code and 0.10 in the service file.

Model quality is untested until the approved pilot. The tests use fixed replies.

### 2. Repair misread numbers before building the timeline

- [x] Move the recognition pass to directly after synthesis and before beat planning in `server.py`.
- [x] Separate the result into `number_mismatch`, which triggers a repair, and `spelling_difference`, which is only recorded.
- [x] On a mismatch, synthesize that sentence alone with the same voice, join it with a natural pause and check again. Record the joined parts in the speech receipt so cached audio still validates.
- [x] If the second check fails, mark the passage with its timestamp for listening. Never alter the script's number to match the audio.

**Done when** section five of the archived job is repaired automatically, the other five sections are left alone, and all 21 test combinations end either correct or marked for listening. Run the same test for the 30 to 90 group.

**Result, 20 December.** A run of the real audio stages on the archived script flagged only section five, spoke “OpenAI also added 15 new multilingual voices” on its own and cleared the check. Two separate Whisper models also heard 15. Short takes read about 11% slower, so the joined section is measured and sped up once if it is more than 5% longer. Anything still misheard is marked `listen` in `local_alignment.json`. A person still needs to listen.

### 3. Control pace and length from measured audio

- [x] Set the word budget from the target pace of 155 words/min, not from recent fast takes.
- [x] Measure the first take. If the overall rate is outside 145 to 165, choose one speed for the whole video from the measured curve, synthesize again and recheck. Allow two corrections. Keep sections within 5% of each other so the voice does not change speed noticeably.
- [x] Combine this with step 2 so a section is synthesized again at most once per correction.
- [x] Treat a requested speed of 1.0 as normal pace. Any other requested speed stays fixed.

**Done when** the archived script lands within 145 to 165 words/min and within 5% of 150s, with no section above 175. All captions stay at or below 21 characters/s. Three currently exceed it.

**Result, 20 December.** On the archived script, one correction moved the pace from 174 to 155 words/min. The video came to 153.7s against 150s, sections ranged from 146 to 161 and all 46 captions were at or below 21 characters/s. The whole audio stage, including listening, took 72s. Measurements of four voices gave the first correction, and at most two corrections run. `am_michael` reads at 133 words/min at speed 1.0, so it needs speeding up, not slowing. Only Kokoro is corrected because other voices cost money. Saved audio keeps its original speeds.

### 4. Open on the actual demonstration

- [x] Name every required field for each metaphor type in the prompt. Map two `items` to the two labels. If a label is missing, drop the card and use the section's own points.
- [x] Remove default content text from `VisualMetaphorCard`, and replace the fixed “Legacy Workflow” and “Modern Workflow” headings with “Before” and “Now”. Make a missing label an error the Gate 1 render probe can catch. Review the same pattern in the thumbnail components, such as “CONTENDER A” and “BEFORE”.
- [x] Turn the director's one-sentence `visual_demonstration` into a small structure with subject, action, result and an icon from a fixed list. Pass it through to section one.
- [x] Add a `device_demo` scene for both formats. It shows a phone framing the subject, the voice and the reply, each appearing on its spoken cue. Build it from the existing camera signal in `SpokenWalkthrough.tsx` and the phone in `DemonstrationThumbnail.tsx`. Keep current scenes for topics without a physical or on-screen action.
- [x] Use that same subject for the thumbnail and remove the opening-type condition and keyword ordering.

**Done when** a replay shows a phone camera on an espresso machine within three seconds, and the thumbnail shows the same subject at full size and 320×180. Check a router, a terminal and a benchmark topic too, so the fix is not specific to this video.

**Result, 20 December.** On the archived script the opening shows a phone camera on an espresso machine by frame 60. The name and voice appear on their spoken words, and the thumbnail shows the same subject at full size and 320×180. Router, terminal and benchmark topics are covered by tests. Differences from the plan:

- The object comes from the words of section one, not from the director's sentence. A suggested object is used only if it is spoken, so a rewrite that removes it also removes the picture.
- An espresso machine now has its own icon. Objects outside the list get a plain box with their name.
- In vertical videos the phone lies sideways, which keeps it clear of the captions.

### 5. Fix charts and empty scenes

- [x] Add an optional maximum to chart data and fill it from “N out of M”. Keep the largest-value scale when no maximum is stated.
- [x] Show labels and empty tracks from the first frame. Only the bar and its value wait for the cue.
- [x] Add a render check that fails when a section's main visual is blank for more than two seconds.

**Done when** 4 out of 5 fills 80% in both formats, and the blank check fails on the archived job and passes on the replay.

**Result, 20 December.** 4 out of 5 fills 80% in both formats and in the thumbnail. With the previous panels the check reports 8.5s of empty chart in section five and 3.5s of nearly invisible diagram in section four. It reports nothing on the replay. The same fault existed in seven other panels, so all of them now share one rule: names show dimmed from the first frame, while values, links and highlights wait for the voice. Leaderboards show only the rank before the cue. Vertical diagrams used to hide later step names and now follow the same rule.

A blank scene is reported in `av_review.json` and marks the video “Needs review”. It does not stop the render.

### 6. Say plainly when a video is not ready

- [x] Add one `delivery_state` of `ready` or `needs_review`, with short reasons and timestamps. Unrepaired facts, unrepaired numbers, pace or length outside limits, blank scenes and an incomplete review all mean `needs_review`.
- [x] Still render the video so it can be watched. In Studio and Telegram, replace “Video Ready” with “Needs review” and list the reasons.
- [x] Keep the separate upload qualification unchanged. `ready` never approves publishing.

**Done when** the archived job reads “Needs review” with its real reasons, a clean fixture reads “Ready”, and neither can be uploaded through this status.

**Result, 20 December.** Each finished job stores `delivery_review` with `ready` or `needs_review`, up to 12 reasons and their times. Studio shows it on the video list and above the player. Telegram says “Video Ready” or “Video Needs Review” with up to four reasons. Jobs made before this change read “Video Rendered, Not Checked”. Upload approval does not read it.

On the archived `job_363183b0` it lists the Zero-Delay title, 172 words/min, two fast sections and the short length. `job_b464e8b6` lists the four claims whose quoted source text never mentions GPT-Live-1.2. That check was added after the replay showed the status missing them.

A length more than 5% from the target, a missing meaning review, unchecked spoken numbers and a video with no verified sources all mean “Needs review”. A speed the user chose is not treated as a fault.

## Proving it works

1. **Offline.** Replay `job_363183b0` and `job_b464e8b6` from copies. Run the full suite, TypeScript, thumbnail and Studio checks. Render both formats and inspect the opening, chart, thumbnail and number sentence.
   **Done, 20 December.** The complete pipeline ran locally on the archived script with real voice, alignment and rendering, without paid calls. The 16:9 pace was 155 words/min and the length was 153.7s with the old 5s ending, or 149.7s with the 1s ending fresh jobs use. A three-section 9:16 version ran at 157 words/min and 74.7s against 75s. Neither had a blank scene. The only open reason in both was the meaning review, which needs the paid pilot. Overlapping arrow labels in a five-step 16:9 diagram are an older layout fault outside this plan.
2. **Deploy with approval.** Use the guarded release script and keep `f84cf6a2f62f403cd8af90a2` for rollback. Expected changes are Video Factory, Studio and the n8n Production workflow. Kokoro should not change.
3. **Fresh pilot with approval.** Generate four videos: this topic again, a different explainer, a comparison and a Short. Use `am_liam` for at least two. Record first results and final results separately.

**The release passes only if** all four videos have no unsupported number, correct numbers confirmed by a listener, 145 to 165 words/min, length within 5%, a subject-led opening and thumbnail, and no blank scene. A video that stops at “Needs review” with the correct reason counts as a safe hold, not a success. If any defect ships as “Ready”, stop and fix that gate first. Four videos are a pilot, so keep recording the same measures afterward.

## Decisions, approved 20 December

1. **Meaning review is on**, with all paid corrections capped at $0.10 per video. The expected average is about $0.05, estimated from recorded tokens and list prices.
2. **Speed 1.0 means normal pace**, about 155 words/min.
3. **Failed repairs still render** and are labelled “Needs review”.

Deployment, the paid pilot, pushing and publishing still need separate approval.

## Follow-up before deployment, 20 December

- **Diagram layout.** The archived job already held a clean layout for its section two diagram. The renderer rejected it because its text estimate was stricter than the layout step. This affected 7 of 100 archived diagrams with a computed layout. Both sides now read measured DM Sans widths, and all 99 computed layouts are accepted. Ten archived diagrams still get no computed layout. The three with invalid node names still draw nothing.
- **Writing model.** Decided by a paid comparison on 20 December ($1.97 of an approved $2). Default writer is now `openai/gpt-6.2-sol` at medium effort. Helium, Terra, Hydrogen and Flash remain selectable.
- **Claim checks.** Replaying the comparison showed the number check rejecting true claims: bold text in a source, “zero-day”, “the three models”, “39 cents”, and pages that say “the model” where the claim names it. Fixed. Usable claims across 18 saved runs rose from 141 to 180 and none were lost. A named product must still appear on the cited page, and that passage is now stored with the claim.
- **Blocked repairs.** A motion panel after the opening card was reported as a code defect, which stops all script repairs. It affected two of three Sol scripts. Fixed.

### Writing model comparison

Each writer produced the source summary, blueprint and script for three archived topics from identical sources, followed by the real Gate 1. Muse Ember 1.1 and Haiku 5.5 then reviewed every script for unsupported meaning. One run per topic, so small gaps mean little.

| Writer | Cost per video | Meaning flags, 3 topics | Longest call |
|---|---|---|---|
| GPT-6.2 Sol, medium | $0.110 | 4 | 50s |
| Gemini Helium, low | $0.098 | 9 | 42s |
| Gemini 3.8 Flash, low (old default) | $0.029 | 40 | 26s |

- Over two topics: Terra medium had 1 flag at $0.046 but one call took 95s and its second script ranked last. Helium medium had 11 at $0.184 and invented a product name. Muse Ember had 5 at $0.006, but its third script was cut off by the test's 8,000-token limit. Haiku 5.5 finished one of two scripts. Hydrogen was not run as a writer because of its cost.
- Costs exclude the decision plan, SEO copy, review and repair. A real Sol repair took 23.5s and $0.031, with every edit accepted.
- **Reviewer.** All eight configurations caught all 62 planted errors with no false alarms. Flash stays as reviewer at about $0.002 per review because it comes from a different maker than Sol. The planted errors were clear ones, so this does not prove subtle cases.
- `VIDEO_FACTORY_DECISION_MODEL` keeps the 15-second decision call on Flash, since Sol has no `minimal` effort. Script repair now uses `low`. The writer timeout is 180s.

**Deployed 20 December** as `b81c9aad39ba646053ddfcfb`, with the updated service unit, n8n Production form and saved Studio default. The four-video pilot paused after video 1 exposed weak sources, a meaningless thumbnail headline and repeated icons. Those fixes are staged and await approval to deploy.

**Pilot finished 20 December.** All four videos completed and need review. The fixes found along the way are in `7c80a72`, `7827228` (live), `491bf20` and `00a395f` (staged as `e7d6b8b9f17b7b2e910784bf`). Results are in `VIDEO_FACTORY_HANDOFF.md`. Listening review and a re-run of the Short remain.
