import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";
import { onCue, rowOpacity } from "../waitingRow";

export type QuoteReactionItem = {
  quote: string;
  author: string;
  role?: string;
  source?: string;
  highlight_phrase?: string;
};

export const QuoteReactionWall: React.FC<{
  quotes: QuoteReactionItem[];
  accent: string;
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
  compact?: boolean;
  serifFontFamily?: string;
  lightCard?: boolean;
}> = ({
  quotes,
  accent,
  beat,
  beats,
  sectionStartFrame = 0,
  compact = false,
  serifFontFamily = "Instrument Serif, Georgia, serif",
  lightCard = false,
}) => {
  const frame = useCurrentFrame();
  const visible = quotes.slice(0, compact ? 2 : 3);
  const focusedIdx = beat?.focal_target?.focus_index;
  if (focusedIdx !== undefined && focusedIdx >= visible.length) {
    throw new Error("Invalid quote wall focus");
  }

  visible.forEach((item) => {
    requireTextDensity(
      item.quote,
      compact ? 760 : Math.floor(1440 / Math.max(1, visible.length)),
      FONT_SIZE_SECONDARY,
      !compact && visible.length >= 3 ? 7 : 6,
    );
    requireTextDensity(item.author, 520, FONT_SIZE_SECONDARY, 2);
  });

  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", visible.length);
  const cols = compact || visible.length === 1 ? 1 : visible.length;

  return (
    <div
      data-scene="quote-reaction-wall"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth: compact ? 860 : 1580,
        display: "grid",
        gridTemplateColumns: `repeat(${cols}, 1fr)`,
        gap: compact ? 16 : 22,
        alignItems: "stretch",
      }}
    >
      {visible.map((item, index) => {
        const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
        const isRevealed = !revealState.progressive || frame >= firstFrame;
        const reveal = revealState.progressive
          ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
          : interpolate(frame, [index * 6, 18 + index * 6], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
        const isFocused = isRevealed && focusedIdx === index;
        const isDimmed = isRevealed && focusedIdx !== undefined && focusedIdx !== index;

        const phrase = (item.highlight_phrase || "").trim();
        const matchIdx = phrase ? item.quote.toLowerCase().indexOf(phrase.toLowerCase()) : -1;
        let before = item.quote;
        let highlighted = "";
        let after = "";
        if (matchIdx >= 0 && phrase) {
          before = item.quote.slice(0, matchIdx);
          highlighted = item.quote.slice(matchIdx, matchIdx + phrase.length);
          after = item.quote.slice(matchIdx + phrase.length);
        }

        const bg = lightCard
          ? "#ffffff"
          : isFocused
            ? `linear-gradient(180deg, rgba(15, 23, 42, 0.98), rgba(9, 13, 24, 0.98))`
            : "linear-gradient(180deg, rgba(11, 16, 28, 0.94), rgba(7, 10, 18, 0.96))";
        const border = lightCard
          ? `2px solid ${isFocused ? accent : "#e2e8f0"}`
          : `1.5px solid ${isFocused ? accent : "rgba(148, 163, 184, 0.24)"}`;

        return (
          <div
            key={`${item.author}-${index}`}
            data-quote-index={index}
            data-focused={isFocused ? "true" : "false"}
            data-revealed={isRevealed ? "true" : "false"}
            style={{
              borderRadius: 22,
              padding: compact ? "20px 22px" : "28px 30px",
              background: bg,
              border,
              boxShadow: isFocused
                ? `0 18px 42px ${accent}2e`
                : lightCard
                  ? "0 18px 40px rgba(0, 0, 0, 0.18)"
                  : "0 18px 42px rgba(0, 0, 0, 0.45)",
              opacity: rowOpacity(revealState, isRevealed, reveal, isDimmed ? 0.58 : 1),
              transform: revealState.progressive ? undefined : `translateY(${interpolate(reveal, [0, 1], [16, 0])}px)`,
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              gap: 16,
              minHeight: compact ? 180 : 280,
            }}
          >
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <div
                style={{
                  fontFamily: serifFontFamily,
                  fontStyle: "italic",
                  fontSize: compact ? 42 : 56,
                  lineHeight: 0.75,
                  color: accent,
                }}
              >
                “
              </div>
              <div
                style={{
                  ...onCue(isRevealed),
                  fontSize: visible.length === 1 && !compact ? 36 : compact ? FONT_SIZE_SECONDARY : 28,
                  lineHeight: 1.38,
                  fontWeight: 500,
                  color: lightCard ? "#0f172a" : "#f8fafc",
                }}
              >
                {before}
                {highlighted ? (
                  <span
                    style={{
                      background: lightCard ? "#dbeafe" : `${accent}30`,
                      borderBottom: `2px solid ${accent}`,
                      borderRadius: 4,
                      padding: "1px 5px",
                      fontWeight: 700,
                      color: lightCard ? "#1e3a8a" : "#ffffff",
                    }}
                  >
                    {highlighted}
                  </span>
                ) : null}
                {after}
              </div>
            </div>

            <div
              style={{
                paddingTop: 12,
                borderTop: `1px solid ${lightCard ? "#e2e8f0" : "rgba(148, 163, 184, 0.18)"}`,
                display: "flex",
                justifyContent: "space-between",
                alignItems: "baseline",
                gap: 10,
              }}
            >
              <div>
                <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, color: lightCard ? "#0f172a" : "#ffffff" }}>
                  {item.author}
                </div>
                {item.role ? (
                  <div style={{ fontSize: 20, color: lightCard ? "#475569" : "#94a3b8", marginTop: 2 }}>
                    {item.role}
                  </div>
                ) : null}
              </div>
              {item.source ? (
                <div
                  style={{
                    padding: "4px 12px",
                    borderRadius: 999,
                    background: lightCard ? "#f1f5f9" : "rgba(148, 163, 184, 0.16)",
                    color: lightCard ? "#334155" : "#cbd5e1",
                    fontSize: 18,
                    fontWeight: 700,
                    flexShrink: 0,
                  }}
                >
                  {item.source}
                </div>
              ) : null}
            </div>
          </div>
        );
      })}
    </div>
  );
};
