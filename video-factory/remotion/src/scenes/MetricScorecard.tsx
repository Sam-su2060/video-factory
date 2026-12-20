import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";
import { onCue, rowOpacity } from "../waitingRow";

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

const LIGHT_TONE_MAP = {
  hero: { border: "#2563eb", glow: "rgba(37, 99, 235, 0.16)", pillBg: "#dbeafe", pillText: "#1d4ed8" },
  risk: { border: "#dc2626", glow: "rgba(220, 38, 38, 0.16)", pillBg: "#fee2e2", pillText: "#b91c1c" },
  accent: { border: "#059669", glow: "rgba(5, 150, 105, 0.16)", pillBg: "#d1fae5", pillText: "#047857" },
  neutral: { border: "#cbd5e1", glow: "none", pillBg: "#f1f5f9", pillText: "#334155" },
} as const;

export const MetricScorecard: React.FC<{
  items: MetricCardItem[];
  accent: string;
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
  layout?: "grid" | "stacked";
  monoFontFamily?: string;
  lightCard?: boolean;
}> = ({ items, accent, beat, beats, sectionStartFrame = 0, layout = "grid", monoFontFamily = "monospace", lightCard = false }) => {
  const frame = useCurrentFrame();
  const visible = items.slice(0, 4);
  const focusedIdx = beat?.focal_target?.focus_index;
  if (focusedIdx !== undefined && focusedIdx >= visible.length) {
    throw new Error("Invalid metric card focus");
  }
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", visible.length);
  const earliestRevealFrame = revealState.progressive && revealState.firstFrameByIndex.size > 0
    ? Math.min(...Array.from(revealState.firstFrameByIndex.values()))
    : 0;
  const isOverviewBeat = revealState.progressive && focusedIdx === undefined && frame < earliestRevealFrame;
  const preview = isOverviewBeat && !beat?.spoken_focus;
  const cols = Math.max(1, Math.min(4, visible.length));
  visible.forEach((item) => {
    requireTextDensity(item.label, layout === "stacked" ? 560 : 1480 / cols, FONT_SIZE_SECONDARY, 2);
    requireTextDensity(item.value, layout === "stacked" ? 380 : 1480 / cols, FONT_SIZE_BODY, 2);
  });
  const tonePalette = lightCard ? LIGHT_TONE_MAP : TONE_MAP;

  if (layout === "stacked") {
    return (
      <div
        data-scene="metric-scorecard"
        data-scorecard-layout="stacked"
        data-card-surface={lightCard ? "light" : "dark"}
        style={{ display: "flex", flexDirection: "column", gap: 14, width: "100%", boxSizing: "border-box" }}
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
          const tone = tonePalette[item.tone || "neutral"] || { ...tonePalette.neutral, border: accent };
          const isFocused = isRevealed && focusedIdx === index;
          return (
            <div
              key={`${item.label}-${index}`}
              data-focused={isRevealed && focusedIdx === index ? "true" : "false"}
              data-revealed={isRevealed ? "true" : "false"}
              style={{
                borderRadius: lightCard ? 22 : 18,
                padding: "18px 22px",
                background: lightCard ? "#ffffff" : "linear-gradient(180deg, rgba(11, 16, 28, 0.96), rgba(7, 10, 18, 0.98))",
                border: lightCard ? `2px solid ${isFocused ? tone.border : "#e2e8f0"}` : `1.5px solid ${isFocused ? tone.border : `${tone.border}66`}`,
                boxShadow: isFocused && tone.glow !== "none" ? `0 0 24px ${tone.glow}` : lightCard ? "0 16px 32px rgba(0,0,0,0.18)" : "0 12px 24px rgba(0,0,0,0.4)",
                opacity: !isRevealed && preview ? 0.72 : rowOpacity(revealState, isRevealed, reveal, focusedIdx === undefined || isFocused ? 1 : 0.62),
                transform: revealState.progressive ? undefined : `translateY(${interpolate(reveal, [0, 1], [12, 0])}px)`,
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 16,
                boxSizing: "border-box",
              }}
            >
              <div style={{ minWidth: 0, overflowWrap: "break-word" }}>
                <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: lightCard ? "#1e293b" : "#e2e8f0" }}>
                  {item.label}
                </div>
                {item.sublabel ? (
                  <div style={{ ...onCue(isRevealed || preview), fontSize: FONT_SIZE_SECONDARY, color: lightCard ? "#475569" : "#94a3b8", marginTop: 4 }}>
                    {item.sublabel}
                  </div>
                ) : null}
              </div>
              <div style={{ ...onCue(isRevealed || preview), display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 6, flexShrink: 0 }}>
                <div style={{ fontSize: 44, fontWeight: 800, color: lightCard ? "#0f172a" : "#ffffff", lineHeight: 1.05, fontFamily: monoFontFamily }}>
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
      data-card-surface={lightCard ? "light" : "dark"}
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
        const tone = tonePalette[item.tone || (index === 0 ? "hero" : "neutral")];
        const isFocused = isRevealed && focusedIdx === index;
        return (
          <div
            key={`${item.label}-${index}`}
            data-focused={isRevealed && focusedIdx === index ? "true" : "false"}
            data-revealed={isRevealed ? "true" : "false"}
            style={{
              minHeight: 300,
              borderRadius: lightCard ? 24 : 22,
              padding: "28px 26px",
              background: lightCard ? "#ffffff" : "linear-gradient(180deg, rgba(11, 16, 28, 0.96), rgba(7, 10, 18, 0.98))",
              border: lightCard ? `2px solid ${isFocused ? tone.border : "#e2e8f0"}` : `1.5px solid ${isFocused ? tone.border : `${tone.border}77`}`,
              boxShadow: isFocused && tone.glow !== "none" ? `0 0 32px ${tone.glow}` : lightCard ? "0 20px 44px rgba(0,0,0,0.22)" : "0 20px 44px rgba(0,0,0,0.48)",
              opacity: !isRevealed && preview ? 0.72 : rowOpacity(revealState, isRevealed, reveal, focusedIdx === undefined || isFocused ? 1 : 0.62),
              transform: revealState.progressive ? undefined : `translateY(${interpolate(reveal, [0, 1], [18, 0])}px)`,
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              alignItems: "flex-start",
              gap: 16,
            }}
          >
            <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: lightCard ? "#334155" : "#cbd5e1", letterSpacing: 0.4 }}>
              {item.label}
            </div>
            <div style={{ ...onCue(isRevealed || preview), fontSize: 64, fontWeight: 800, color: lightCard ? "#0f172a" : "#ffffff", lineHeight: 1.05, fontFamily: monoFontFamily }}>
              {item.value}
            </div>
            <div style={{ ...onCue(isRevealed || preview), display: "flex", flexDirection: "column", gap: 10, width: "100%" }}>
              {item.sublabel ? (
                <div style={{ fontSize: FONT_SIZE_SECONDARY, color: lightCard ? "#475569" : "#94a3b8", lineHeight: 1.25 }}>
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
