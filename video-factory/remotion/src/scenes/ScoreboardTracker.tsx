import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";

export type ScoreboardRound = {
  category: string;
  winner: "left" | "right" | "tie";
  note?: string;
};

export type ScoreboardData = {
  left_name: string;
  right_name: string;
  left_score: number;
  right_score: number;
  rounds: ScoreboardRound[];
  verdict?: string;
};

export const ScoreboardTracker: React.FC<{
  board: ScoreboardData;
  accent: string;
  secondaryAccent?: string;
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
  compact?: boolean;
  monoFontFamily?: string;
  lightCard?: boolean;
}> = ({
  board,
  accent,
  secondaryAccent = "#e05a47",
  beat,
  beats,
  sectionStartFrame = 0,
  compact = false,
  monoFontFamily = "monospace",
  lightCard = false,
}) => {
  const frame = useCurrentFrame();
  const rounds = board.rounds.slice(0, compact ? 4 : 5);
  const focusedIdx = beat?.focal_target?.focus_index;
  if (focusedIdx !== undefined && focusedIdx >= rounds.length) {
    throw new Error("Invalid scoreboard focus");
  }

  requireTextDensity(board.left_name, compact ? 360 : 560, FONT_SIZE_SECONDARY, 2);
  requireTextDensity(board.right_name, compact ? 360 : 560, FONT_SIZE_SECONDARY, 2);
  rounds.forEach((r) => {
    requireTextDensity(r.category, compact ? 580 : 960, FONT_SIZE_SECONDARY, 2);
    if (r.note) {
      requireTextDensity(r.note, compact ? 660 : 960, FONT_SIZE_SECONDARY, 2);
    }
  });

  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", rounds.length);
  const revealedFlags = rounds.map((_, idx) => {
    const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(idx) ?? 0) : 0;
    return !revealState.progressive || frame >= firstFrame;
  });
  const allRevealed = revealedFlags.every(Boolean);
  const liveLeftScore = allRevealed
    ? board.left_score
    : rounds.reduce((acc, r, idx) => acc + (revealedFlags[idx] && r.winner === "left" ? 1 : 0), 0);
  const liveRightScore = allRevealed
    ? board.right_score
    : rounds.reduce((acc, r, idx) => acc + (revealedFlags[idx] && r.winner === "right" ? 1 : 0), 0);
  const outerBg = lightCard ? "#ffffff" : "#131b2a";
  const ink = lightCard ? "#0f172a" : "#eef2f6";
  const mutedInk = lightCard ? "#475569" : "#94a3b8";

  return (
    <div
      data-scene="scoreboard-tracker"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth: compact ? 880 : 1540,
        borderRadius: 24,
        padding: compact ? "22px 22px" : "30px 36px",
        background: outerBg,
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : "1px solid rgba(148, 163, 184, 0.16)",
        boxShadow: lightCard ? "0 24px 60px rgba(0, 0, 0, 0.22)" : "0 24px 60px rgba(0, 0, 0, 0.45)",
        display: "flex",
        flexDirection: "column",
        gap: compact ? 16 : 22,
        boxSizing: "border-box",
      }}
    >
      {/* Top scoreboard header */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1fr auto 1fr",
          alignItems: "center",
          gap: compact ? 12 : 24,
          paddingBottom: compact ? 14 : 18,
          borderBottom: `1px solid ${lightCard ? "#e2e8f0" : "rgba(148, 163, 184, 0.20)"}`,
        }}
      >
        <div
          style={{
            justifySelf: "start",
            padding: compact ? "10px 18px" : "12px 26px",
            borderRadius: 14,
            background: accent,
            color: "#ffffff",
            fontSize: compact ? FONT_SIZE_SECONDARY : 30,
            fontWeight: 900,
          }}
        >
          {board.left_name}
        </div>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 14,
            fontFamily: monoFontFamily,
            fontSize: compact ? 44 : 58,
            fontWeight: 900,
            color: ink,
          }}
        >
          <span>{liveLeftScore}</span>
          <span style={{ color: mutedInk, fontSize: compact ? 28 : 34 }}>–</span>
          <span>{liveRightScore}</span>
        </div>
        <div
          style={{
            justifySelf: "end",
            padding: compact ? "10px 18px" : "12px 26px",
            borderRadius: 14,
            background: secondaryAccent,
            color: "#ffffff",
            fontSize: compact ? FONT_SIZE_SECONDARY : 30,
            fontWeight: 900,
          }}
        >
          {board.right_name}
        </div>
      </div>

      {/* Round rows */}
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {rounds.map((r, index) => {
          const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
          const isRevealed = !revealState.progressive || frame >= firstFrame;
          const reveal = revealState.progressive
            ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
            : interpolate(frame, [index * 5, 16 + index * 5], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
          const isFocused = isRevealed && focusedIdx === index;
          const isDimmed = isRevealed && focusedIdx !== undefined && focusedIdx !== index;

          const winnerLabel =
            r.winner === "left" ? board.left_name : r.winner === "right" ? board.right_name : "Tie";
          const winnerColor =
            r.winner === "left" ? accent : r.winner === "right" ? secondaryAccent : "#64748b";

          return (
            <div
              key={`${r.category}-${index}`}
              data-round-index={index}
              data-focused={isFocused ? "true" : "false"}
              data-revealed={isRevealed ? "true" : "false"}
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 16,
                padding: compact ? "12px 16px" : "16px 22px",
                borderRadius: 16,
                background: lightCard
                  ? (isFocused ? "#f0f9ff" : "#f8fafc")
                  : (isFocused ? `${winnerColor}22` : "rgba(15, 23, 42, 0.62)"),
                border: lightCard
                  ? `1.5px solid ${isFocused ? accent : "#e2e8f0"}`
                  : `1.5px solid ${isFocused ? winnerColor : "rgba(148, 163, 184, 0.16)"}`,
                opacity: isRevealed ? reveal * (isDimmed ? 0.58 : 1) : 0.22,
                transform: `translateY(${isRevealed ? interpolate(reveal, [0, 1], [10, 0]) : 4}px)`,
              }}
            >
              <div style={{ display: "flex", flexDirection: "column", gap: 3, minWidth: 0 }}>
                <div style={{ fontSize: compact ? FONT_SIZE_SECONDARY : 26, fontWeight: 700, color: ink }}>
                  {r.category}
                </div>
                {r.note ? (
                  <div style={{ fontSize: 20, color: mutedInk }}>
                    {r.note}
                  </div>
                ) : null}
              </div>
              <div
                style={{
                  padding: "6px 16px",
                  borderRadius: 999,
                  background: lightCard ? `${winnerColor}1f` : `${winnerColor}30`,
                  border: `1.5px solid ${winnerColor}`,
                  color: lightCard ? winnerColor : "#ffffff",
                  fontSize: FONT_SIZE_SECONDARY,
                  fontWeight: 800,
                  flexShrink: 0,
                }}
              >
                {winnerLabel}
              </div>
            </div>
          );
        })}
      </div>

      {board.verdict ? (
        <div
          style={{
            visibility: allRevealed ? "visible" : "hidden",
            paddingTop: 8,
            fontSize: FONT_SIZE_SECONDARY,
            fontWeight: 700,
            color: mutedInk,
            textAlign: "center",
          }}
        >
          {board.verdict}
        </div>
      ) : null}
    </div>
  );
};
