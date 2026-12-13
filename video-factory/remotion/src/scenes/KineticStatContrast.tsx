import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";

export type StatContrastData = {
  before_label: string;
  before_value: string;
  after_label: string;
  after_value: string;
  delta_badge?: string;
  kicker: string;
  tone?: "positive" | "warning" | "neutral";
};

export const KineticStatContrast: React.FC<{
  data: StatContrastData;
  accent: string;
  secondaryAccent?: string;
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
  compact?: boolean;
  monoFontFamily?: string;
  serifFontFamily?: string;
  lightCard?: boolean;
}> = ({
  data,
  accent,
  secondaryAccent = "#ef4444",
  beat,
  beats,
  sectionStartFrame = 0,
  compact = false,
  monoFontFamily = "monospace",
  serifFontFamily = "Instrument Serif, Georgia, serif",
  lightCard = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  requireTextDensity(data.before_label, compact ? 660 : 560, FONT_SIZE_SECONDARY, 2);
  requireTextDensity(data.before_value, compact ? 660 : 540, 48, 2);
  requireTextDensity(data.after_label, compact ? 660 : 560, FONT_SIZE_SECONDARY, 2);
  requireTextDensity(data.after_value, compact ? 660 : 540, 48, 2);
  requireTextDensity(data.kicker, compact ? 740 : 1360, compact ? FONT_SIZE_SECONDARY : FONT_SIZE_BODY, compact ? 3 : 2);

  const focusedIdx = beat?.focal_target?.focus_index;
  if (focusedIdx !== undefined && focusedIdx >= 2) {
    throw new Error("Invalid stat contrast focus");
  }

  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", 2);
  const f0 = revealState.progressive ? (revealState.firstFrameByIndex.get(0) ?? 0) : 0;
  const f1 = revealState.progressive ? (revealState.firstFrameByIndex.get(1) ?? 12) : 12;
  const rev0 = !revealState.progressive || frame >= f0;
  const rev1 = !revealState.progressive || frame >= f1;
  const pop0 = rev0 ? interpolate(frame, [f0, f0 + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0;
  const pop1 = rev1
    ? (revealState.progressive
        ? interpolate(frame, [f1, f1 + 16], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
        : spring({ frame: Math.max(0, frame - 10), fps, config: { damping: 18, stiffness: 110 } }))
    : 0;

  const isPositive = data.tone !== "warning";
  const afterAccent = isPositive ? accent : secondaryAccent;
  const cardBg = lightCard ? "#ffffff" : "linear-gradient(180deg, rgba(10, 14, 24, 0.96), rgba(6, 9, 16, 0.98))";
  const innerBeforeBg = lightCard ? "#f8fafc" : "rgba(15, 23, 42, 0.72)";
  const innerAfterBg = lightCard ? (isPositive ? "#eff6ff" : "#fef2f2") : `linear-gradient(160deg, ${afterAccent}26, rgba(10, 16, 30, 0.96))`;
  const titleInk = lightCard ? "#0f172a" : "#ffffff";
  const mutedInk = lightCard ? "#475569" : "#94a3b8";

  return (
    <div
      data-scene="kinetic-stat-contrast"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth: compact ? 860 : 1540,
        borderRadius: 24,
        padding: compact ? "24px 22px" : "36px 40px",
        background: cardBg,
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : `1.5px solid ${accent}38`,
        boxShadow: lightCard ? "0 24px 60px rgba(0,0,0,0.22)" : "0 28px 70px rgba(0,0,0,0.58)",
        display: "flex",
        flexDirection: "column",
        gap: compact ? 20 : 28,
        boxSizing: "border-box",
      }}
    >
      <div
        style={{
          display: "grid",
          gridTemplateColumns: compact ? "1fr" : "1fr auto 1.15fr",
          gap: compact ? 16 : 26,
          alignItems: "center",
        }}
      >
        {/* Before state */}
        <div
          data-contrast-side="before"
          data-focused={rev0 && focusedIdx === 0 ? "true" : "false"}
          data-revealed={rev0 ? "true" : "false"}
          style={{
            borderRadius: 20,
            padding: compact ? "20px 22px" : "30px 32px",
            background: innerBeforeBg,
            border: `2px solid ${focusedIdx === 0 ? accent : lightCard ? "#cbd5e1" : "rgba(148, 163, 184, 0.25)"}`,
            opacity: rev0 ? pop0 * (focusedIdx === 1 ? 0.65 : 1) : 0,
            transform: `translateY(${interpolate(pop0, [0, 1], [14, 0])}px)`,
            display: "flex",
            flexDirection: "column",
            gap: 10,
          }}
        >
          <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, textTransform: "uppercase", letterSpacing: 1.2, color: mutedInk }}>
            {data.before_label}
          </div>
          <div
            style={{
              fontSize: compact ? 54 : 74,
              lineHeight: 1.02,
              fontWeight: 800,
              fontFamily: monoFontFamily,
              color: lightCard ? "#64748b" : "#94a3b8",
              textDecoration: pop1 > 0.5 ? "line-through" : "none",
            }}
          >
            {data.before_value}
          </div>
        </div>

        {/* Direction indicator */}
        <div
          style={{
            display: "flex",
            flexDirection: compact ? "row" : "column",
            alignItems: "center",
            justifyContent: "center",
            gap: 10,
            opacity: pop1,
          }}
        >
          <div
            style={{
              width: 58,
              height: 58,
              borderRadius: 999,
              background: afterAccent,
              color: "#ffffff",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: 30,
              fontWeight: 900,
              boxShadow: `0 10px 26px ${afterAccent}55`,
            }}
          >
            {compact ? "↓" : "→"}
          </div>
          {data.delta_badge ? (
            <div
              style={{
                padding: "5px 14px",
                borderRadius: 999,
                background: lightCard ? (isPositive ? "#dcfce7" : "#fee2e2") : `${afterAccent}22`,
                border: `1px solid ${afterAccent}88`,
                color: lightCard ? (isPositive ? "#15803d" : "#b91c1c") : "#f8fafc",
                fontSize: FONT_SIZE_SECONDARY,
                fontWeight: 800,
                fontFamily: monoFontFamily,
                whiteSpace: "nowrap",
              }}
            >
              {data.delta_badge}
            </div>
          ) : null}
        </div>

        {/* After state */}
        <div
          data-contrast-side="after"
          data-focused={rev1 && focusedIdx === 1 ? "true" : "false"}
          data-revealed={rev1 ? "true" : "false"}
          style={{
            borderRadius: 20,
            padding: compact ? "22px 24px" : "34px 36px",
            background: innerAfterBg,
            border: `2.5px solid ${afterAccent}`,
            boxShadow: focusedIdx === 1 ? `0 16px 38px ${afterAccent}36` : "0 10px 24px rgba(0,0,0,0.14)",
            opacity: rev1 ? pop1 * (focusedIdx === 0 ? 0.62 : 1) : 0,
            transform: `scale(${interpolate(pop1, [0, 1], [0.92, 1])})`,
            display: "flex",
            flexDirection: "column",
            gap: 10,
          }}
        >
          <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, textTransform: "uppercase", letterSpacing: 1.2, color: afterAccent }}>
            {data.after_label}
          </div>
          <div
            style={{
              fontSize: compact ? 66 : 92,
              lineHeight: 0.98,
              fontWeight: 900,
              fontFamily: monoFontFamily,
              color: titleInk,
              letterSpacing: -2,
            }}
          >
            {data.after_value}
          </div>
        </div>
      </div>

      {/* Bottom "so what?" kicker */}
      <div
        style={{
          paddingTop: compact ? 12 : 16,
          borderTop: `1px solid ${lightCard ? "#e2e8f0" : "rgba(148, 163, 184, 0.22)"}`,
          display: "flex",
          alignItems: "baseline",
          gap: 12,
        }}
      >
        <span
          style={{
            fontFamily: serifFontFamily,
            fontStyle: "italic",
            fontSize: compact ? 30 : 38,
            color: afterAccent,
            flexShrink: 0,
          }}
        >
          Impact:
        </span>
        <span style={{ fontSize: compact ? FONT_SIZE_SECONDARY : FONT_SIZE_BODY, fontWeight: 700, color: titleInk, lineHeight: 1.25 }}>
          {data.kicker}
        </span>
      </div>
    </div>
  );
};
