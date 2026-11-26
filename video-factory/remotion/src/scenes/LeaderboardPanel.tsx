import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import type { VisualBeat } from "../visualBeats";

export type LeaderboardItem = {
  rank: number;
  name: string;
  score: string;
  tag?: string;
  highlight?: boolean;
};

export const LeaderboardPanel: React.FC<{
  items: LeaderboardItem[];
  title?: string;
  accent: string;
  beat?: VisualBeat;
  compact?: boolean;
  monoFontFamily?: string;
}> = ({ items, title, accent, beat, compact = false, monoFontFamily = "monospace" }) => {
  const frame = useCurrentFrame();
  const visible = items.slice(0, compact ? 5 : 6);
  const focusedIdx = beat?.focal_target?.focus_index;
  if (focusedIdx !== undefined && focusedIdx >= visible.length) {
    throw new Error("Invalid leaderboard focus");
  }
  const maxWidth = compact ? 760 : 1480;
  visible.forEach((item) => {
    requireTextDensity(item.name, compact ? 420 : 860, FONT_SIZE_BODY, 1);
  });

  return (
    <div
      data-scene="leaderboard-panel"
      style={{
        width: "100%",
        maxWidth,
        borderRadius: 22,
        padding: compact ? "22px 24px" : "28px 34px",
        background: "linear-gradient(180deg, rgba(10, 14, 24, 0.96), rgba(6, 9, 16, 0.98))",
        border: "1px solid rgba(148, 163, 184, 0.18)",
        boxShadow: "0 24px 60px rgba(0,0,0,0.55)",
        boxSizing: "border-box",
      }}
    >
      {title ? (
        <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: "#94a3b8", marginBottom: 16, letterSpacing: 0.8, textTransform: "uppercase" }}>
          {title}
        </div>
      ) : null}
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {visible.map((item, index) => {
          const reveal = interpolate(frame, [index * 5, 16 + index * 5], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
          const isHero = Boolean(item.highlight) || focusedIdx === index;
          const dimmed = focusedIdx !== undefined && focusedIdx !== index;
          return (
            <div
              key={`${item.rank}-${item.name}-${index}`}
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 16,
                padding: compact ? "14px 18px" : "18px 24px",
                borderRadius: 16,
                background: isHero ? `linear-gradient(90deg, ${accent}22, rgba(15, 23, 42, 0.92))` : "rgba(15, 23, 42, 0.56)",
                border: `1.5px solid ${isHero ? accent : "rgba(148, 163, 184, 0.16)"}`,
                boxShadow: isHero ? `0 0 24px ${accent}30` : "none",
                opacity: reveal * (dimmed ? 0.58 : 1),
                transform: `translateY(${interpolate(reveal, [0, 1], [12, 0])}px)`,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 18, minWidth: 0 }}>
                <span style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, color: isHero ? "#93c5fd" : "#94a3b8", fontFamily: monoFontFamily, flexShrink: 0 }}>
                  #{item.rank}
                </span>
                <span style={{ fontSize: FONT_SIZE_BODY, fontWeight: isHero ? 700 : 500, color: isHero ? "#ffffff" : "#e2e8f0" }}>
                  {item.name}
                </span>
                {item.tag ? (
                  <span style={{ fontSize: FONT_SIZE_SECONDARY, color: "#94a3b8" }}>
                    {item.tag}
                  </span>
                ) : null}
              </div>
              <span style={{ fontSize: FONT_SIZE_BODY, fontWeight: 800, color: isHero ? "#ffffff" : "#cbd5e1", fontFamily: monoFontFamily, flexShrink: 0 }}>
                {item.score}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
