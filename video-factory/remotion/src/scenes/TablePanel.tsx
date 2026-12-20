import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { InsightList } from "../components/InsightList";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import { isLightCardTheme, SEMANTIC_CARD_PALETTE, type VideoTheme } from "../theme/videoThemes";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";
import { onCue, rowOpacity } from "../waitingRow";

export const TablePanel: React.FC<{
  headers: string[];
  rows: string[][];
  theme: VideoTheme;
  keyPoints: string[];
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
}> = ({
  headers,
  rows,
  theme,
  keyPoints,
  beat,
  beats,
  sectionStartFrame = 0,
}) => {
  const frame = useCurrentFrame();
  const columnCount = Math.max(1, headers.length);
  if (beat?.focal_target?.focus_index !== undefined && beat.focal_target.focus_index >= rows.length) throw new Error("Invalid table focus");
  rows.forEach(row => row.forEach(cell => requireTextDensity(cell, 1560 / columnCount - 40, FONT_SIZE_BODY, 2)));
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", rows.length);
  const earliestRowFrame = revealState.progressive && revealState.firstFrameByIndex.size > 0
    ? Math.min(...Array.from(revealState.firstFrameByIndex.values()))
    : 0;
  const preview = revealState.progressive && beat?.focal_target?.focus_index === undefined && frame < earliestRowFrame && !beat?.spoken_focus;
  const lightCard = isLightCardTheme(theme);
  const rowPadding = rows.length <= 2 ? 44 : rows.length === 3 ? 32 : 18;

  return (
    <div
      data-scene="table-panel"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth: 1600,
        borderRadius: 24,
        overflow: "hidden",
        background: lightCard ? "#ffffff" : (theme.cardBg || "rgba(19, 27, 42, 0.94)"),
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : `1px solid ${theme.cardBorder || "rgba(148, 163, 184, 0.16)"}`,
        boxShadow: lightCard
          ? "0 24px 60px rgba(0, 0, 0, 0.24)"
          : "0 24px 60px rgba(0, 0, 0, 0.45)",
      }}
    >
      <div style={{ padding: "20px 26px", borderBottom: lightCard ? "1px solid #e2e8f0" : `1px solid ${theme.accent}33`, color: lightCard ? "#047857" : theme.accent, fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, letterSpacing: 1.6, textTransform: "uppercase" }}>
        At a glance
      </div>
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${columnCount}, 1fr)`, background: lightCard ? "#f1f5f9" : `${theme.accent}1a` }}>
        {headers.map((header) => (
          <div key={header} style={{ padding: "16px 20px", fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, color: lightCard ? "#0f172a" : "#f8fafc", borderRight: lightCard ? "1px solid #e2e8f0" : "1px solid rgba(255,255,255,0.08)" }}>
            {header}
          </div>
        ))}
      </div>
      {rows.map((row, rowIndex) => {
        const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(rowIndex) ?? 0) : 0;
        const isRevealed = !revealState.progressive || frame >= firstFrame;
        const reveal = revealState.progressive
          ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
          : interpolate(frame, [12 + rowIndex * 10, 28 + rowIndex * 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
        const pal = SEMANTIC_CARD_PALETTE[rowIndex % SEMANTIC_CARD_PALETTE.length];
        const isFocused = isRevealed && beat?.focal_target?.focus_index === rowIndex;
        return (
          <div
            key={`row-${rowIndex}`}
            data-table-row-index={rowIndex}
            data-focused={isFocused ? "true" : "false"}
            data-revealed={isRevealed ? "true" : "false"}
            style={{
              display: "grid",
              gridTemplateColumns: `repeat(${columnCount}, 1fr)`,
              background: lightCard
                ? (isFocused ? "#eff6ff" : rowIndex % 2 === 0 ? "#ffffff" : "#f8fafc")
                : isFocused
                  ? `linear-gradient(90deg, ${pal.bg}, rgba(15,23,42,0.88))`
                  : rowIndex % 2 === 0
                    ? "rgba(11,20,40,0.86)"
                    : "rgba(15,23,42,0.68)",
              borderLeft: `4px solid ${lightCard ? (isFocused ? theme.accent : "#cbd5e1") : (isFocused ? pal.border : `${pal.border}88`)}`,
              boxShadow: isFocused && !lightCard ? `inset 0 0 24px ${pal.glow}` : undefined,
              opacity: rowOpacity(revealState, isRevealed, reveal, beat?.focal_target?.focus_index === undefined || isFocused ? 1 : .66),
                          }}
          >
            {headers.map((_, colIndex) => (
              <div key={`${rowIndex}-${colIndex}`} style={{ ...onCue(isRevealed || preview || colIndex === 0), padding: `${rowPadding}px 20px`, fontSize: FONT_SIZE_BODY, lineHeight: 1.25, color: lightCard ? (colIndex === 0 ? "#0f172a" : "#334155") : (colIndex === 0 ? "#f8fafc" : "#cbd5e1"), fontWeight: colIndex === 0 ? 800 : 500, borderRight: lightCard ? "1px solid #e2e8f0" : "1px solid rgba(255,255,255,0.06)", borderTop: lightCard ? "1px solid #e2e8f0" : "1px solid rgba(255,255,255,0.06)" }}>
                {row[colIndex] || ""}
              </div>
            ))}
          </div>
        );
      })}
      <div style={{ padding: "20px 26px 24px" }}>
        <InsightList points={keyPoints} theme={theme} compact activeIndex={beat?.focal_target?.key_point_index} beats={beats} sectionStartFrame={sectionStartFrame} />
      </div>
    </div>
  );
};
