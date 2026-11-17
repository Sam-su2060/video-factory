import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { dmSansFontFamily } from "../fonts";
import { FONT_SIZE_SECONDARY } from "../theme/tokens";

export type CaptionCue = {
  text: string;
  start_seconds: number;
  end_seconds: number;
  chars_per_second?: number;
  timing?: string;
};

export function activeCaptionCue(
  cues: CaptionCue[] | undefined,
  currentSeconds: number,
): CaptionCue | undefined {
  if (!Array.isArray(cues) || !Number.isFinite(currentSeconds)) {
    return undefined;
  }
  return cues.find(
    (cue) =>
      cue &&
      typeof cue.text === "string" &&
      cue.text.trim().length > 0 &&
      Number.isFinite(cue.start_seconds) &&
      Number.isFinite(cue.end_seconds) &&
      currentSeconds >= cue.start_seconds &&
      currentSeconds < cue.end_seconds,
  );
}

/**
 * Opt-in accessible phrase-caption overlay bounded to processed timeline cues.
 * Never overstates estimated timing as word-accurate forced alignment.
 */
export const CaptionBar: React.FC<{
  enabled?: boolean;
  cues?: CaptionCue[];
  timingMode?: string;
}> = ({ enabled = false, cues, timingMode = "estimated" }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (!enabled) {
    return null;
  }
  const currentSeconds = frame / Math.max(1, fps);
  const cue = activeCaptionCue(cues, currentSeconds);
  if (!cue) {
    return null;
  }

  const normalizedMode = (cue.timing || timingMode || "estimated").trim().toLowerCase();
  const modeLabel = normalizedMode === "word_aligned" ? "Word-aligned captions" : "Estimated captions";

  return (
    <div
      data-caption-bar="true"
      data-caption-timing-mode={normalizedMode}
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom: 18,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 6,
        zIndex: 120,
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          maxWidth: 1320,
          padding: "10px 24px",
          borderRadius: 14,
          background: "rgba(2, 6, 23, 0.88)",
          border: "1px solid rgba(148, 163, 184, 0.35)",
          boxShadow: "0 12px 28px rgba(0, 0, 0, 0.55)",
          fontFamily: dmSansFontFamily,
          fontSize: 32,
          fontWeight: 600,
          lineHeight: 1.28,
          color: "#f8fafc",
          textAlign: "center",
          whiteSpace: "pre-line",
        }}
      >
        {cue.text}
      </div>
      <div
        data-caption-disclosure
        style={{
          padding: "2px 12px",
          borderRadius: 999,
          background: "rgba(15, 23, 42, 0.84)",
          fontFamily: dmSansFontFamily,
          fontSize: FONT_SIZE_SECONDARY,
          color: "#94a3b8",
        }}
      >
        {modeLabel}
      </div>
    </div>
  );
};
