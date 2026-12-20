/**
 * Rows hold their place and name from the first frame. Their content arrives on
 * its spoken cue, so a panel is never an empty card and never runs ahead of the voice.
 */
const WAITING_OPACITY = 0.6;

type Reveal = { progressive: boolean };

/** `progress` is the row's own 0-1 entrance, `emphasis` any dimming of unfocused rows. */
export const rowOpacity = (reveal: Reveal, shown: boolean, progress: number, emphasis = 1) =>
  !shown ? WAITING_OPACITY
    : (reveal.progressive ? WAITING_OPACITY + (1 - WAITING_OPACITY) * progress : progress) * emphasis;

export const onCue = (shown: boolean): { visibility: "visible" | "hidden" } => ({ visibility: shown ? "visible" : "hidden" });
