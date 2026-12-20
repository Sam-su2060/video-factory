import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";
import { onCue, rowOpacity } from "../waitingRow";

export type BenchmarkItem = {
  label: string;
  value: number;
  display_value?: string;
  tag?: string;
  delta?: string;
  highlight?: boolean;
};

export type BenchmarkChartData = {
  title: string;
  subtitle?: string;
  unit?: string;
  /** Stated full scale, such as 5 for "4 out of 5". */
  max_value?: number;
  orientation?: "horizontal" | "vertical";
  items: BenchmarkItem[];
};

export const BenchmarkChart: React.FC<{
  chart: BenchmarkChartData;
  accent: string;
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
  compact?: boolean;
  monoFontFamily?: string;
  lightCard?: boolean;
}> = ({ chart, accent, beat, beats, sectionStartFrame = 0, compact = false, monoFontFamily = "monospace", lightCard = false }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const items = chart.items.slice(0, compact ? 4 : 6);
  const orientation = chart.orientation === "vertical" ? "vertical" : "horizontal";
  const maxWidth = compact ? 852 : 1540;
  const labelSize = compact && orientation === "horizontal" ? 36 : FONT_SIZE_SECONDARY;
  requireTextDensity(chart.title, maxWidth - 48, FONT_SIZE_BODY, compact ? 3 : 2);
  items.forEach((item) => {
    requireTextDensity(item.label, compact ? 480 : 420, labelSize, 2);
  });

  const maxValue = Math.max(
    chart.max_value || 1,
    ...items.map((item) => (Number.isFinite(item.value) && item.value > 0 ? item.value : 0)),
  );
  const focusedIdx = beat?.focal_target?.focus_index;
  if (focusedIdx !== undefined && focusedIdx >= items.length) {
    throw new Error("Invalid benchmark focus");
  }
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", items.length);

  const surfaceBg = lightCard ? "#ffffff" : "#131b2a";
  const surfaceBorder = lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : "1px solid rgba(148, 163, 184, 0.16)";
  const surfaceShadow = lightCard ? "0 24px 60px rgba(0, 0, 0, 0.24)" : "0 24px 60px rgba(0, 0, 0, 0.45)";
  const titleColor = lightCard ? "#0f172a" : "#eef2f6";
  const mutedColor = lightCard ? "#475569" : "#94a3b8";
  const heroLabelColor = lightCard ? "#0f172a" : "#eef2f6";
  const normalLabelColor = lightCard ? "#334155" : "#cbd5e1";
  const trackBg = lightCard ? "#e2e8f0" : "rgba(148, 163, 184, 0.14)";

  return (
    <div
      data-scene="benchmark-chart"
      data-chart-orientation={orientation}
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth,
        borderRadius: lightCard ? 24 : 22,
        padding: compact ? "24px 28px" : "30px 36px",
        background: surfaceBg,
        border: surfaceBorder,
        boxShadow: surfaceShadow,
        boxSizing: "border-box",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 16, marginBottom: compact ? 18 : 24 }}>
        <div>
          <div style={{ fontSize: FONT_SIZE_BODY, fontWeight: 700, color: titleColor, lineHeight: 1.15 }}>
            {chart.title}
          </div>
          {chart.subtitle ? (
            <div style={{ fontSize: FONT_SIZE_SECONDARY, color: mutedColor, marginTop: 6 }}>
              {chart.subtitle}
            </div>
          ) : null}
        </div>
        {chart.unit ? (
          <div style={{ fontSize: FONT_SIZE_SECONDARY, color: mutedColor, fontWeight: 600, flexShrink: 0 }}>
            {chart.unit}
          </div>
        ) : null}
      </div>

      {orientation === "vertical" ? (
        <div style={{ display: "grid", gridTemplateColumns: `repeat(${Math.max(1, items.length)}, 1fr)`, gap: 20, alignItems: "end", paddingTop: 18 }}>
          {items.map((item, index) => {
            const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
            const isRevealed = !revealState.progressive || frame >= firstFrame;
            const grow = revealState.progressive
              ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
              : spring({
                  frame: Math.max(0, frame - index * 6),
                  fps,
                  config: { damping: 20, stiffness: 95 },
                });
            const ratio = Math.max(0.08, Math.min(1, item.value / maxValue));
            const barHeight = Math.round((compact ? 220 : 280) * ratio * grow);
            const isHero = isRevealed && (Boolean(item.highlight) || focusedIdx === index);
            const dimmed = isRevealed && focusedIdx !== undefined && focusedIdx !== index;
            const valueText = item.display_value || `${item.value}${chart.unit ? ` ${chart.unit}` : ""}`;
            return (
              <div
                key={`${item.label}-${index}`}
                data-focused={isRevealed && focusedIdx === index ? "true" : "false"}
                data-revealed={isRevealed ? "true" : "false"}
                style={{
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  gap: 10,
                  opacity: rowOpacity(revealState, isRevealed, 1, dimmed ? 0.58 : 1),
                }}
              >
                {item.delta ? (
                  <div
                    style={{
                      ...onCue(isRevealed),
                      padding: "4px 12px",
                      borderRadius: 999,
                      background: lightCard ? (isHero ? "#dbeafe" : "#fee2e2") : (isHero ? "rgba(59, 130, 246, 0.20)" : "rgba(239, 68, 68, 0.16)"),
                      border: `1px solid ${isHero ? accent : "#ef4444"}88`,
                      color: lightCard ? (isHero ? "#1d4ed8" : "#b91c1c") : (isHero ? "#93c5fd" : "#fca5a5"),
                      fontSize: FONT_SIZE_SECONDARY,
                      fontWeight: 700,
                      fontFamily: monoFontFamily,
                    }}
                  >
                    {item.delta}
                  </div>
                ) : null}
                <div style={{ ...onCue(isRevealed), fontSize: FONT_SIZE_BODY, fontWeight: 800, color: isHero ? heroLabelColor : normalLabelColor, fontFamily: monoFontFamily }}>
                  {valueText}
                </div>
                <div style={{ width: "100%", height: compact ? 220 : 280, display: "flex", alignItems: "flex-end", justifyContent: "center",
                  background: `linear-gradient(${trackBg}, ${trackBg}) center / 72% 100% no-repeat` }}>
                  <div
                    style={{
                      width: "72%",
                      height: barHeight,
                      borderRadius: "12px 12px 4px 4px",
                      background: isHero
                        ? `linear-gradient(180deg, ${accent}, #2563eb)`
                        : lightCard
                          ? "linear-gradient(180deg, #94a3b8, #cbd5e1)"
                          : "linear-gradient(180deg, rgba(100, 116, 139, 0.72), rgba(51, 65, 85, 0.65))",
                      boxShadow: isHero && !lightCard ? `0 0 28px ${accent}55` : "none",
                    }}
                  />
                </div>
                <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: isHero ? 700 : 500, color: isHero ? heroLabelColor : normalLabelColor, textAlign: "center" }}>
                  {item.label}
                </div>
                {item.tag ? (
                  <div style={{ fontSize: FONT_SIZE_SECONDARY, color: mutedColor, textAlign: "center" }}>
                    {item.tag}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: compact ? 26 : 20 }}>
          {items.map((item, index) => {
            const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
            const isRevealed = !revealState.progressive || frame >= firstFrame;
            const grow = revealState.progressive
              ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
              : interpolate(frame, [index * 5, 18 + index * 5], [0, 1], {
                  extrapolateLeft: "clamp",
                  extrapolateRight: "clamp",
                });
            const ratio = Math.max(0.06, Math.min(1, item.value / maxValue));
            const isHero = isRevealed && (Boolean(item.highlight) || focusedIdx === index);
            const dimmed = isRevealed && focusedIdx !== undefined && focusedIdx !== index;
            const valueText = item.display_value || `${item.value}`;
            return (
              <div
                key={`${item.label}-${index}`}
                data-focused={isRevealed && focusedIdx === index ? "true" : "false"}
                data-revealed={isRevealed ? "true" : "false"}
                style={{ display: "flex", flexDirection: "column", gap: 8, opacity: rowOpacity(revealState, isRevealed, 1, dimmed ? 0.56 : 1) }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 12 }}>
                  <div style={{ display: "flex", flexDirection: compact ? "column" : "row", alignItems: "baseline", gap: compact ? 2 : 12, minWidth: 0 }}>
                    <span style={{ fontSize: labelSize, fontWeight: isHero ? 700 : 500, color: isHero ? heroLabelColor : normalLabelColor }}>
                      {item.label}
                    </span>
                    {item.tag ? (
                      <span style={{ fontSize: FONT_SIZE_SECONDARY, color: mutedColor }}>
                        {item.tag}
                      </span>
                    ) : null}
                  </div>
                  <div style={{ ...onCue(isRevealed), display: "flex", alignItems: "center", gap: 10, flexShrink: 0 }}>
                    {item.delta ? (
                      <span style={{ fontSize: FONT_SIZE_SECONDARY, color: lightCard ? accent : "#93c5fd", fontWeight: 700, fontFamily: monoFontFamily }}>
                        {item.delta}
                      </span>
                    ) : null}
                    <span style={{ fontSize: compact ? 48 : FONT_SIZE_BODY, fontWeight: 800, color: isHero ? heroLabelColor : normalLabelColor, fontFamily: monoFontFamily }}>
                      {valueText}
                    </span>
                  </div>
                </div>
                <div style={{ width: "100%", height: 34, borderRadius: 10, background: trackBg, overflow: "hidden" }}>
                  <div
                    style={{
                      width: `${Math.round(ratio * grow * 100)}%`,
                      height: "100%",
                      borderRadius: 10,
                      background: isHero
                        ? `linear-gradient(90deg, ${accent}, #60a5fa)`
                        : lightCard
                          ? "linear-gradient(90deg, #94a3b8, #64748b)"
                          : "linear-gradient(90deg, rgba(100, 116, 139, 0.72), rgba(71, 85, 105, 0.78))",
                      boxShadow: isHero && !lightCard ? `0 0 20px ${accent}55` : "none",
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
