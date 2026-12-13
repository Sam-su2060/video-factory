import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, LINE_BUDGETS, requireTextDensity } from "../theme/tokens";
import type { VisualBeat } from "../visualBeats";
import { BenchmarkChart, type BenchmarkChartData } from "./BenchmarkChart";
import { LeaderboardPanel, type LeaderboardItem } from "./LeaderboardPanel";
import { MetricScorecard, type MetricCardItem } from "./MetricScorecard";

export type EditorialClipping = {
  headline?: string;
  excerpt: string;
  highlight_phrase?: string;
  highlight_tone?: "blue" | "crimson" | "amber";
  source_label: string;
  published_label?: string;
};

const HIGHLIGHT_COLORS = {
  blue: { bg: "rgba(59, 130, 246, 0.24)", border: "#2563eb" },
  crimson: { bg: "rgba(239, 68, 68, 0.22)", border: "#dc2626" },
  amber: { bg: "rgba(245, 158, 11, 0.25)", border: "#d97706" },
} as const;

export const DocumentHighlightSplit: React.FC<{
  clipping: EditorialClipping;
  accent: string;
  beat?: VisualBeat;
  beatStart?: number;
  keyPoints?: string[];
  benchmarkChart?: BenchmarkChartData;
  leaderboardItems?: LeaderboardItem[];
  metricCards?: MetricCardItem[];
  monoFontFamily?: string;
  lightCard?: boolean;
}> = ({
  clipping,
  accent,
  beat,
  beatStart = 0,
  keyPoints = [],
  benchmarkChart,
  leaderboardItems,
  metricCards,
  monoFontFamily = "monospace",
  lightCard = false,
}) => {
  const frame = useCurrentFrame();
  requireTextDensity(clipping.excerpt, 700, FONT_SIZE_SECONDARY, LINE_BUDGETS.quote + 2);
  requireTextDensity(clipping.source_label, 700, FONT_SIZE_SECONDARY, LINE_BUDGETS.attribution);

  // Sweep highlighter once when the section opens instead of re-sweeping on every beat cut.
  const sweep = interpolate(frame, [8, 28], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const cardEnter = interpolate(frame, [0, 14], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const tone = HIGHLIGHT_COLORS[clipping.highlight_tone || "blue"];
  const phrase = (clipping.highlight_phrase || "").trim();
  const matchIdx = phrase ? clipping.excerpt.toLowerCase().indexOf(phrase.toLowerCase()) : -1;

  let before = clipping.excerpt;
  let highlighted = "";
  let after = "";
  if (matchIdx >= 0 && phrase) {
    before = clipping.excerpt.slice(0, matchIdx);
    highlighted = clipping.excerpt.slice(matchIdx, matchIdx + phrase.length);
    after = clipping.excerpt.slice(matchIdx + phrase.length);
  }

  return (
    <div
      data-scene="document-highlight-split"
      style={{
        width: "100%",
        maxWidth: 1640,
        display: "grid",
        gridTemplateColumns: "0.94fr 1.06fr",
        gap: 28,
        alignItems: "center",
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 14, opacity: cardEnter, transform: `translateY(${interpolate(cardEnter, [0, 1], [16, 0])}px)` }}>
        <div
          style={{
            borderRadius: 18,
            padding: "28px 30px",
            background: "#f8fafc",
            color: "#0f172a",
            boxShadow: "0 24px 60px rgba(0, 0, 0, 0.55), 0 0 0 1px rgba(255, 255, 255, 0.14)",
          }}
        >
          {(clipping.headline || clipping.published_label) ? (
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 12, marginBottom: 14, paddingBottom: 12, borderBottom: "1px solid #e2e8f0" }}>
              <div style={{ fontSize: FONT_SIZE_BODY, fontWeight: 800, color: "#0f172a", lineHeight: 1.15 }}>
                {clipping.headline || clipping.source_label}
              </div>
              {clipping.published_label ? (
                <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#64748b", fontWeight: 600, flexShrink: 0 }}>
                  {clipping.published_label}
                </div>
              ) : null}
            </div>
          ) : null}
          <div style={{ fontSize: FONT_SIZE_SECONDARY, lineHeight: 1.48, color: "#1e293b", fontWeight: 500 }}>
            {before}
            {highlighted ? (
              <span
                data-highlight-sweep
                style={{
                  background: `linear-gradient(90deg, ${tone.bg} ${Math.round(sweep * 100)}%, transparent ${Math.round(sweep * 100)}%)`,
                  borderBottom: `2px solid ${tone.border}`,
                  padding: "1px 4px",
                  borderRadius: 4,
                  fontWeight: 700,
                  color: "#0f172a",
                }}
              >
                {highlighted}
              </span>
            ) : null}
            {after}
          </div>
        </div>
        <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#94a3b8", paddingLeft: 4 }}>
          • {clipping.source_label}
        </div>
      </div>

      <div style={{ width: "100%", display: "flex", flexDirection: "column", justifyContent: "center" }}>
        {benchmarkChart && benchmarkChart.items.length >= 2 ? (
          <BenchmarkChart chart={benchmarkChart} accent={accent} beat={beat} compact monoFontFamily={monoFontFamily} lightCard={lightCard} />
        ) : leaderboardItems && leaderboardItems.length >= 2 ? (
          <LeaderboardPanel items={leaderboardItems} accent={accent} beat={beat} compact monoFontFamily={monoFontFamily} lightCard={lightCard} />
        ) : metricCards && metricCards.length >= 2 ? (
          <MetricScorecard items={metricCards} accent={accent} beat={beat} layout="stacked" monoFontFamily={monoFontFamily} lightCard={lightCard} />
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {keyPoints.slice(0, 4).map((pt, idx) => (
              <div
                key={`${pt}-${idx}`}
                style={{
                  borderRadius: lightCard ? 20 : 16,
                  padding: "20px 24px",
                  background: lightCard ? "#ffffff" : "linear-gradient(180deg, rgba(11, 16, 28, 0.96), rgba(7, 10, 18, 0.98))",
                  border: lightCard ? `2px solid ${idx === 0 ? accent : "#e2e8f0"}` : `1.5px solid ${idx === 0 ? accent : "rgba(148, 163, 184, 0.22)"}`,
                  fontSize: FONT_SIZE_BODY,
                  fontWeight: 600,
                  color: lightCard ? "#0f172a" : "#f8fafc",
                }}
              >
                {pt}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
