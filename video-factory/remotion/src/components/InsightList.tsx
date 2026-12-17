import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_SIZE_SECONDARY } from "../theme/tokens";
import { isLightCardTheme, SEMANTIC_CARD_PALETTE, type VideoTheme } from "../theme/videoThemes";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";

export const InsightList: React.FC<{
  points: string[];
  theme: VideoTheme;
  compact?: boolean;
  activeIndex?: number | null;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
}> = ({
  points,
  theme,
  compact = false,
  activeIndex,
  beats,
  sectionStartFrame = 0,
}) => {
  const frame = useCurrentFrame();
  const visible = points.slice(0, compact ? 3 : 4);
  const lightCard = isLightCardTheme(theme);
  const hasFocus =
    activeIndex !== undefined &&
    activeIndex !== null &&
    Number.isInteger(activeIndex) &&
    activeIndex >= 0 &&
    visible.length > 0;
  const clampedActive = hasFocus ? Math.min(visible.length - 1, activeIndex!) : -1;
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "key_point_index", visible.length, true);
  return (
    <div
      data-insight-list="true"
      data-active-insight={hasFocus ? String(clampedActive) : "overview"}
      style={{
        display: "flex",
        flexDirection: compact ? "row" : "column",
        flexWrap: compact ? "wrap" : "nowrap",
        gap: 12,
        width: "100%",
      }}
    >
      {visible.map((point, index) => {
        const pal = SEMANTIC_CARD_PALETTE[index % SEMANTIC_CARD_PALETTE.length];
        const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
        const isRevealed = !revealState.progressive || frame >= firstFrame;
        const itemReveal = revealState.progressive
          ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
          : 1;
        const isFocused = isRevealed && hasFocus && index === clampedActive;
        const isDimmed = isRevealed && hasFocus && index !== clampedActive;
        const cardBg = lightCard
          ? (isFocused ? "#eff6ff" : "#f8fafc")
          : isFocused
            ? `linear-gradient(180deg, ${pal.bg}, rgba(10, 18, 36, 0.96))`
            : compact
              ? "linear-gradient(180deg, rgba(10, 18, 36, 0.92), rgba(6, 11, 24, 0.96))"
              : "linear-gradient(180deg, rgba(11, 20, 40, 0.88), rgba(6, 11, 24, 0.95))";
        const cardBorder = lightCard
          ? `1.5px solid ${isFocused ? theme.accent : "#cbd5e1"}`
          : `1.5px solid ${isFocused ? pal.border : isDimmed ? `${pal.border}40` : `${pal.border}66`}`;
        const textColor = lightCard
          ? (isFocused ? "#0f172a" : isDimmed ? "#475569" : "#1e293b")
          : (isFocused ? "#ffffff" : isDimmed ? "#cbd5e1" : "#e2e8f0");
        return (
          <div
            key={`${point}-${index}`}
            data-insight-index={index}
            data-focused={isFocused ? "true" : "false"}
            data-revealed={isRevealed ? "true" : "false"}
            style={{
              padding: compact ? "10px 16px" : "14px 18px",
              borderRadius: 14,
              border: cardBorder,
              background: cardBg,
              boxShadow: lightCard
                ? (isFocused ? "0 8px 20px rgba(37, 99, 235, 0.14)" : "0 4px 12px rgba(15, 23, 42, 0.06)")
                : isFocused
                  ? `0 0 24px ${pal.glow}, inset 0 1px 0 ${pal.border}66`
                  : `0 10px 24px rgba(0,0,0,0.28), inset 0 1px 0 ${theme.accent}1a`,
              opacity: isRevealed ? itemReveal * (isDimmed ? 0.58 : 1) : 0,
              transform: isFocused
                ? "translateY(-2px)"
                : revealState.progressive
                  ? `translateY(${interpolate(itemReveal, [0, 1], [12, 0])}px)`
                  : "none",
              minWidth: compact ? "unset" : 0,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <span
                style={{
                  width: 8,
                  height: 8,
                  borderRadius: 999,
                  flexShrink: 0,
                  background: isFocused ? (lightCard ? theme.accent : pal.border) : (lightCard ? "#94a3b8" : `${pal.border}66`),
                  boxShadow: isFocused && !lightCard ? `0 0 10px ${pal.border}` : "none",
                }}
              />
              <div
                style={{
                  fontSize: FONT_SIZE_SECONDARY,
                  lineHeight: 1.35,
                  color: textColor,
                  fontWeight: isFocused ? 700 : 600,
                  letterSpacing: 0.2,
                }}
              >
                {point}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};
