import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";

export type MetricCardItem = {
  label: string;
  value: string;
  sublabel?: string;
  badge?: string;
  tone?: "hero" | "risk" | "accent" | "neutral";
};

const TONE_MAP = {
  hero: { border: "#3b82f6", glow: "rgba(59, 130, 246, 0.25)", pillBg: "rgba(59, 130, 246, 0.18)", pillText: "#93c5fd" },
  risk: { border: "#ef4444", glow: "rgba(239, 68, 68, 0.24)", pillBg: "rgba(239, 68, 68, 0.18)", pillText: "#fca5a5" },
  accent: { border: "#22d3ee", glow: "rgba(34, 211, 238, 0.22)", pillBg: "rgba(34, 211, 238, 0.16)", pillText: "#a5f3fc" },
  neutral: { border: "rgba(148, 163, 184, 0.35)", glow: "none", pillBg: "rgba(148, 163, 184, 0.14)", pillText: "#cbd5e1" },
} as const;

export const MetricScorecard: React.FC<{
  items: MetricCardItem[];
  accent: string;
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
  layout?: "grid" | "stacked";
  monoFontFamily?: string;
}> = ({ items, accent, beat, beats, sectionStartFrame = 0, layout = "grid", monoFontFamily = "monospace" }) => {
  const frame = useCurrentFrame();
  const visible = items.slice(0, 4);
  const focusedIdx = beat?.focal_target?.focus_index;
  if (focusedIdx !== undefined && focusedIdx >= visible.length) {
    throw new Error("Invalid metric card focus");
  }
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", visible.length);
  const cols = Math.max(1, Math.min(4, visible.length));
  visible.forEach((item) => {
    requireTextDensity(item.label, layout === "stacked" ? 560 : 1480 / cols, FONT_SIZE_SECONDARY, 2);
    requireTextDensity(item.value, layout === "stacked" ? 320 : 1480 / cols, FONT_SIZE_BODY, 2);
  });

  if (layout === "stacked") {
    return (
      <div
        data-scene="metric-scorecard"
        data-scorecard-layout="stacked"
        style={{ display: "flex", flexDirection: "column", gap: 14, width: "100%" }}
      >
        {visible.map((item, index) => {
          const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
          const isRevealed = !revealState.progressive || frame >= firstFrame;
          const reveal = revealState.progressive
            ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
            : interpolate(frame, [index * 6, 16 + index * 6], [0, 1], {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
              });
          const tone = TONE_MAP[item.tone || "neutral"] || { ...TONE_MAP.neutral, border: accent };
          const isFocused = isRevealed && focusedIdx === index;
          return (
            <div
              key={`${item.label}-${index}`}
              data-revealed={isRevealed ? "true" : "false"}
              style={{
                borderRadius: 18,
                padding: "18px 22px",
                background: "linear-gradient(180deg, rgba(11, 16, 28, 0.96), rgba(7, 10, 18, 0.98))",
                border: `1.5px solid ${isFocused ? tone.border : `${tone.border}66`}`,
                boxShadow: isFocused && tone.glow !== "none" ? `0 0 24px ${tone.glow}` : "0 12px 24px rgba(0,0,0,0.4)",
                opacity: isRevealed ? reveal * (focusedIdx === undefined || isFocused ? 1 : 0.62) : 0,
                transform: `translateY(${interpolate(reveal, [0, 1], [12, 0])}px)`,
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 16,
              }}
            >
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: "#e2e8f0" }}>
                  {item.label}
                </div>
                {item.sublabel ? (
                  <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#94a3b8", marginTop: 4 }}>
                    {item.sublabel}
                  </div>
                ) : null}
              </div>
              <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 6, flexShrink: 0 }}>
                <div style={{ fontSize: 44, fontWeight: 800, color: "#ffffff", lineHeight: 1.05, fontFamily: monoFontFamily }}>
                  {item.value}
                </div>
                {item.badge ? (
                  <div style={{ padding: "3px 12px", borderRadius: 999, background: tone.pillBg, color: tone.pillText, fontSize: FONT_SIZE_SECONDARY, fontWeight: 700 }}>
                    {item.badge}
                  </div>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>
    );
  }

  return (
    <div
      data-scene="metric-scorecard"
      data-scorecard-layout="grid"
      style={{
        width: "100%",
        maxWidth: 1580,
        display: "grid",
        gridTemplateColumns: `repeat(${cols}, 1fr)`,
        gap: 20,
      }}
    >
      {visible.map((item, index) => {
        const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
        const isRevealed = !revealState.progressive || frame >= firstFrame;
        const reveal = revealState.progressive
          ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
          : interpolate(frame, [index * 6, 18 + index * 6], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            });
        const tone = TONE_MAP[item.tone || (index === 0 ? "hero" : "neutral")];
        const isFocused = isRevealed && focusedIdx === index;
        return (
          <div
            key={`${item.label}-${index}`}
            data-revealed={isRevealed ? "true" : "false"}
            style={{
              minHeight: 300,
              borderRadius: 22,
              padding: "28px 26px",
              background: "linear-gradient(180deg, rgba(11, 16, 28, 0.96), rgba(7, 10, 18, 0.98))",
              border: `1.5px solid ${isFocused ? tone.border : `${tone.border}77`}`,
              boxShadow: isFocused && tone.glow !== "none" ? `0 0 32px ${tone.glow}` : "0 20px 44px rgba(0,0,0,0.48)",
              opacity: isRevealed ? reveal * (focusedIdx === undefined || isFocused ? 1 : 0.62) : 0,
              transform: `translateY(${interpolate(reveal, [0, 1], [18, 0])}px)`,
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              alignItems: "flex-start",
              gap: 16,
            }}
          >
            <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: "#cbd5e1", letterSpacing: 0.4 }}>
              {item.label}
            </div>
            <div style={{ fontSize: 64, fontWeight: 800, color: "#ffffff", lineHeight: 1.05, fontFamily: monoFontFamily }}>
              {item.value}
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%" }}>
              {item.sublabel ? (
                <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#94a3b8", lineHeight: 1.25 }}>
                  {item.sublabel}
                </div>
              ) : null}
              {item.badge ? (
                <div
                  style={{
                    alignSelf: "flex-start",
                    padding: "5px 14px",
                    borderRadius: 999,
                    background: tone.pillBg,
                    border: `1px solid ${tone.border}66`,
                    color: tone.pillText,
                    fontSize: FONT_SIZE_SECONDARY,
                    fontWeight: 700,
                  }}
                >
                  {item.badge}
                </div>
              ) : null}
            </div>
          </div>
        );
      })}
    </div>
  );
};
