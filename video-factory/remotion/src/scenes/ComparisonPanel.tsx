import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { InsightList } from "../components/InsightList";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import { isLightCardTheme, SEMANTIC_CARD_PALETTE, type VideoTheme } from "../theme/videoThemes";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";
import { thingSymbol } from "../narrationSymbols";
import { onCue, rowOpacity } from "../waitingRow";

export const ComparisonPanel: React.FC<{
  items: Array<{ label: string; value: string; detail?: string }>;
  theme: VideoTheme;
  keyPoints: string[];
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
}> = ({ items, theme, keyPoints, beat, beats, sectionStartFrame = 0 }) => {
  const frame = useCurrentFrame();
  const columns = Math.max(2, Math.min(4, items.length));
  if (beat?.focal_target?.focus_index !== undefined && beat.focal_target.focus_index >= items.length) throw new Error("Invalid comparison focus");
  items.forEach(item => {
    requireTextDensity(item.value, (1500 / columns) - 56, 48, 3);
    if (item.detail) requireTextDensity(item.detail, (1500 / columns) - 56, FONT_SIZE_BODY, 4);
  });
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", items.length);
  const lightCard = isLightCardTheme(theme);
  // Two products of one kind rightly share a picture.
  const symbols = items.map(item => thingSymbol(`${item.value} ${item.label}`));
  const pictured = columns <= 3 && symbols.every(Boolean);
  const valueSize = columns === 2 && items.every(item => item.value.length <= 24) ? 62 : 48;

  return (
    <div
      data-scene="comparison-panel"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth: 1600,
        borderRadius: 24,
        padding: 28,
        background: lightCard ? "#ffffff" : (theme.cardBg || "rgba(19, 27, 42, 0.94)"),
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : `1px solid ${theme.cardBorder || "rgba(148, 163, 184, 0.16)"}`,
        boxShadow: lightCard
          ? "0 24px 60px rgba(0, 0, 0, 0.24)"
          : "0 24px 60px rgba(0, 0, 0, 0.45)",
      }}
    >
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${columns}, 1fr)`, gap: 18 }}>
        {items.map((item, index) => {
          const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
          const isRevealed = !revealState.progressive || frame >= firstFrame;
          const reveal = revealState.progressive
            ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
            : interpolate(frame, [10 + index * 12, 28 + index * 12], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
          const pal = SEMANTIC_CARD_PALETTE[index % SEMANTIC_CARD_PALETTE.length];
          const isFocused = isRevealed && beat?.focal_target?.focus_index === index;
          const lightAccents = ["#047857", "#b45309", "#1d4ed8", "#b91c1c"];
          const lightLabelColor = lightAccents[index % lightAccents.length];
          return (
            <div
              key={`${item.label}-${index}`}
              data-comparison-index={index}
              data-focused={isFocused ? "true" : "false"}
              data-revealed={isRevealed ? "true" : "false"}
              style={{
                minHeight: 320,
                borderRadius: 20,
                padding: 24,
                background: lightCard
                  ? (isFocused ? "#f0f9ff" : "#f8fafc")
                  : isFocused
                    ? `linear-gradient(180deg, ${pal.bg}, rgba(11,20,40,0.95))`
                    : "linear-gradient(180deg, rgba(11,20,40,0.92), rgba(7,13,28,0.96))",
                border: lightCard
                  ? `2px solid ${isFocused ? theme.accent : "#e2e8f0"}`
                  : `1.5px solid ${isFocused ? pal.border : `${pal.border}66`}`,
                boxShadow: lightCard
                  ? (isFocused ? "0 14px 28px rgba(37, 99, 235, 0.14)" : "0 8px 18px rgba(15, 23, 42, 0.06)")
                  : isFocused ? `0 0 30px ${pal.glow}` : "0 14px 28px rgba(0,0,0,0.35)",
                opacity: rowOpacity(revealState, isRevealed, reveal, beat?.focal_target?.focus_index === undefined || isFocused ? 1 : .66),
                transform: revealState.progressive ? undefined : `translateY(${interpolate(reveal, [0, 1], [18, 0])}px)`,
                display: "flex",
                flexDirection: "column",
              }}
            >
              <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, letterSpacing: 1.5, textTransform: "uppercase", color: lightCard ? lightLabelColor : pal.text }}>
                {item.label}
              </div>
              <div style={{ marginTop: 14, width: "100%", height: 6, borderRadius: 999, background: lightCard ? "#e2e8f0" : "rgba(255,255,255,0.06)", overflow: "hidden" }}>
                <div
                  style={{
                    width: `${Math.round(reveal * 100)}%`,
                    height: "100%",
                    borderRadius: 999,
                    background: lightCard ? lightLabelColor : `linear-gradient(90deg, ${pal.border}, ${pal.text})`,
                  }}
                />
              </div>
              {pictured ? <div data-comparison-picture style={{ height: 190, marginTop: 18, display: "grid", placeItems: "center",
                color: lightCard ? lightLabelColor : pal.text }}>
                {React.createElement(symbols[index]!, { size: 160, strokeWidth: 1.4 })}
              </div> : null}
              <div style={{ ...onCue(isRevealed), marginTop: 20, fontSize: valueSize, lineHeight: 1.15, fontWeight: 800, color: lightCard ? "#0f172a" : "#f8fafc" }}>
                {item.value}
              </div>
              {item.detail ? <div style={{ ...onCue(isRevealed), marginTop: 18, fontSize: FONT_SIZE_BODY, lineHeight: 1.3, color: lightCard ? "#334155" : "#cbd5e1" }}>{item.detail}</div> : null}
            </div>
          );
        })}
      </div>
      <div style={{ marginTop: 22 }}>
        <InsightList points={keyPoints} theme={theme} compact activeIndex={beat?.focal_target?.key_point_index} beats={beats} sectionStartFrame={sectionStartFrame} />
      </div>
    </div>
  );
};
