# Offline HyperFrames insert

**Decision — keep this as an optional design tool.** The insert shows 24 browser windows collapsing into a single download. Remotion supplies the surrounding explanation, labels, captions, voice and final encode. Normal roots have no provider for the insert, so the native count grid remains the default. This pilot is outside the service entry points and release inventory.

Use a new private scratch directory containing reviewed local props and their matching Remotion public files. The one supported example must contain a single 24-to-1 count section and the timed reduction action. Both formats use the same 672 × 448 silent clip with a 30 fps clock. Keep separate public directories for different timelines. Never reuse another example's insert.

From the Remotion directory, set `WORK` to that scratch directory and `CHROME` to the absolute path of the local headless Chrome executable. Install the tools once with Node 24. The template loads GSAP locally. Only three validated numeric values enter it.

```bash
npm install --prefix "$WORK/tools" --ignore-scripts --no-audit --no-fund hyperframes@0.10.49 gsap@3.14.2
python3 pilots/hyperframes/prepare.py "$WORK/full.json" "$WORK/tools/node_modules" "$WORK/public" "$CHROME"
```

Only after successful preparation, use the isolated entry point with the same props. For a portrait comparison use matching `short.json`. On preparation, decode or render failure use the original Remotion entry with the original props. No production job invokes this command.

```bash
node_modules/.bin/remotion render pilots/hyperframes/entry.tsx CountPilot "$WORK/comparison.mp4" \
  --props="$WORK/full.json" --public-dir="$WORK/public" --browser-executable="$CHROME" --concurrency=2
```

The local cache example yielded 239 insert frames in 2.2 seconds on CPU. The two decoded video hashes matched. The first reveal starts at local frame 27 and the download appears at 176. Both final layouts were decoded and inspected at the result cue. This is one example. The additional toolchain, pre-render, decode and compositing work need a stronger visual payoff before a general rollout. HyperFrames does not control the narration clock.
