import React from "react";
import { CountContrast, canShowCountGrid } from "./CountContrast";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";

export type StatContrastData = {
  before_label: string;
  before_value: string;
  after_label: string;
  after_value: string;
  delta_badge?: string;
  kicker: string;
  tone?: "positive" | "warning" | "neutral";
};

const ADVERSE_METRIC_RE = /\b(?:cost|costs|price|pricing|spend|spending|bill|bills|billing|expense|expenses|latency|delay|delays|lag|error|errors|risk|risks|overhead|slower|expensive|failure)\b/i;
const POSITIVE_METRIC_RE = /\b(?:accuracy|speed|score|reliability|throughput|efficiency|success|faster|pass)\b/i;

export function inferStatContrastTone(data: StatContrastData): "positive" | "warning" | "neutral" {
  if (data.tone === "positive" || data.tone === "warning" || data.tone === "neutral") {
    return data.tone;
  }
  const delta = (data.delta_badge || "").trim();
  const combined = `${delta} ${data.kicker || ""}`.toLowerCase();
  if (/(?:\+|\bx\b|\bmore\b|\bhigher\b|\bslower\b|\bup\b|\bincrease)/.test(combined) && ADVERSE_METRIC_RE.test(combined)) {
    return "warning";
  }
  if ((delta.includes("-") || /\b(?:lower|drop|worse|down|decrease)\b/.test(combined)) && POSITIVE_METRIC_RE.test(combined)) {
    return "warning";
  }
  if (/\b(?:higher cost|more expensive|slower|costlier)\b/.test(combined)) {
    return "warning";
  }
  return "positive";
}

function formatStatValue(val: string): string {
  return String(val || "").replace(/\s*\/\s*/g, "/\u00A0");
}

function statValueFontSize(val: string, compact: boolean, isAfter: boolean): number {
  const len = formatStatValue(val).length;
  if (isAfter) {
    if (compact) return len > 11 ? 46 : len > 8 ? 54 : 64;
    return len > 12 ? 56 : len > 9 ? 66 : len > 7 ? 76 : 88;
  }
  if (compact) return len > 11 ? 40 : len > 8 ? 46 : 54;
  return len > 12 ? 48 : len > 9 ? 56 : len > 7 ? 64 : 72;
}

export const KineticStatContrast: React.FC<{
  data: StatContrastData;
  accent: string;
  secondaryAccent?: string;
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
  compact?: boolean;
  monoFontFamily?: string;
  serifFontFamily?: string;
  lightCard?: boolean;
}> = ({
  data,
  accent,
  secondaryAccent = "#ef4444",
  beat,
  beats,
  sectionStartFrame = 0,
  compact = false,
  monoFontFamily = "monospace",
  serifFontFamily = "Instrument Serif, Georgia, serif",
  lightCard = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  requireTextDensity(data.before_label, compact ? 660 : 560, FONT_SIZE_SECONDARY, 2);
  requireTextDensity(data.before_value, compact ? 660 : 540, 48, 2);
  requireTextDensity(data.after_label, compact ? 660 : 560, FONT_SIZE_SECONDARY, 2);
  requireTextDensity(data.after_value, compact ? 660 : 540, 48, 2);
  requireTextDensity(data.kicker, compact ? 740 : 1360, compact ? FONT_SIZE_SECONDARY : FONT_SIZE_BODY, compact ? 3 : 2);

  const focusedIdx = beat?.focal_target?.focus_index;
  if (focusedIdx !== undefined && focusedIdx >= 2) {
    throw new Error("Invalid stat contrast focus");
  }

  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", 2);
  const f0 = revealState.progressive ? (revealState.firstFrameByIndex.get(0) ?? 0) : 0;
  const f1 = revealState.progressive ? (revealState.firstFrameByIndex.get(1) ?? 12) : 12;
  const rev0 = !revealState.progressive || frame >= f0;
  const rev1 = !revealState.progressive || frame >= f1;
  const isColdOpen = beat?.scene === "cold-open-hook" && !rev1;
  const pop0 = rev0 ? interpolate(frame, [f0, f0 + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0;
  const pop1 = rev1
    ? (revealState.progressive
        ? interpolate(frame, [f1, f1 + 16], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
        : spring({ frame: Math.max(0, frame - 10), fps, config: { damping: 18, stiffness: 110 } }))
    : 0;

  const resolvedTone = inferStatContrastTone(data);
  const isWarning = resolvedTone === "warning";
  const isNeutral = resolvedTone === "neutral";
  const afterAccent = isWarning ? secondaryAccent : isNeutral ? "#2563eb" : accent;
  if (!lightCard && canShowCountGrid(data)) {
    return <CountContrast data={data} compact={compact} mono={monoFontFamily} frame={frame}
      first={f0} second={f1} focus={focusedIdx} accent={isWarning ? "#ff9080" : isNeutral ? "#b9a8ff" : "#b2fa99"} />;
  }
  const cardBg = lightCard ? "#ffffff" : "#131b2a";
  const innerBeforeBg = lightCard ? "#f8fafc" : "rgba(22, 32, 50, 0.85)";
  const innerAfterBg = lightCard
    ? (isWarning ? "#fef2f2" : isNeutral ? "#f8fafc" : "#ecfdf5")
    : `linear-gradient(160deg, ${afterAccent}22, rgba(19, 27, 42, 0.96))`;
  const pillBg = lightCard
    ? (isWarning ? "#fee2e2" : isNeutral ? "#f1f5f9" : "#dcfce7")
    : `${afterAccent}22`;
  const pillInk = lightCard
    ? (isWarning ? "#b91c1c" : isNeutral ? "#334155" : "#15803d")
    : "#eef2f6";
  const titleInk = lightCard ? "#0f172a" : "#eef2f6";
  const mutedInk = lightCard ? "#475569" : "#94a3b8";
  const formattedBefore = formatStatValue(data.before_value);
  const formattedAfter = formatStatValue(data.after_value);

  return (
    <div
      data-scene="kinetic-stat-contrast"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth: compact ? 860 : 1540,
        borderRadius: 24,
        padding: compact ? "24px 22px" : "36px 40px",
        background: cardBg,
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : "1px solid rgba(148, 163, 184, 0.16)",
        boxShadow: lightCard ? "0 24px 60px rgba(0,0,0,0.22)" : "0 24px 60px rgba(0, 0, 0, 0.45)",
        display: "flex",
        flexDirection: "column",
        gap: compact ? 20 : 28,
        boxSizing: "border-box",
      }}
    >
      <div
        style={{
          display: "grid",
          gridTemplateColumns: compact ? "1fr" : "1fr auto 1.15fr",
          gap: compact ? 16 : 26,
          alignItems: "center",
        }}
      >
        {/* Before state */}
        <div
          data-contrast-side="before"
          data-focused={rev0 && focusedIdx === 0 ? "true" : "false"}
          data-revealed={rev0 ? "true" : "false"}
          style={{
            borderRadius: 20,
            padding: compact ? "20px 22px" : "30px 32px",
            background: innerBeforeBg,
            border: `2px solid ${!isColdOpen && focusedIdx === 0 ? accent : lightCard ? "#cbd5e1" : "rgba(148, 163, 184, 0.25)"}`,
            opacity: rev0 ? pop0 * (focusedIdx === 1 ? 0.65 : 1) : 0,
            transform: `translateY(${interpolate(pop0, [0, 1], [14, 0])}px)`,
            display: "flex",
            flexDirection: "column",
            gap: 10,
          }}
        >
          <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, textTransform: "uppercase", letterSpacing: 1.2, color: mutedInk }}>
            {data.before_label}
          </div>
          <div
            style={{
              fontSize: statValueFontSize(data.before_value, compact, false),
              lineHeight: 1.05,
              fontWeight: 800,
              fontFamily: monoFontFamily,
              color: lightCard ? "#64748b" : "#94a3b8",
              textDecoration: rev1 && pop1 > 0.5 ? "line-through" : "none",
              whiteSpace: "nowrap",
            }}
          >
            {formattedBefore}
          </div>
        </div>

        {/* Direction indicator */}
        <div
          style={{
            display: "flex",
            flexDirection: compact ? "row" : "column",
            alignItems: "center",
            justifyContent: "center",
            gap: 10,
            opacity: rev1 ? pop1 : 0.25,
          }}
        >
          <div
            style={{
              width: 58,
              height: 58,
              borderRadius: 999,
              background: rev1 ? afterAccent : (lightCard ? "#cbd5e1" : "rgba(148,163,184,0.35)"),
              color: "#ffffff",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: 30,
              fontWeight: 900,
              boxShadow: rev1 ? `0 10px 26px ${afterAccent}55` : "none",
            }}
          >
            {compact ? "↓" : "→"}
          </div>
          {data.delta_badge && rev1 ? (
            <div
              style={{
                padding: "5px 14px",
                borderRadius: 999,
                background: pillBg,
                border: `1px solid ${afterAccent}88`,
                color: pillInk,
                fontSize: FONT_SIZE_SECONDARY,
                fontWeight: 800,
                fontFamily: monoFontFamily,
                whiteSpace: "nowrap",
              }}
            >
              {data.delta_badge}
            </div>
          ) : null}
        </div>

        {/* After state (shows subtle dashed slot while unrevealed so right half is balanced, while keeping data-revealed="false") */}
        <div
          data-contrast-side="after"
          data-focused={rev1 && focusedIdx === 1 ? "true" : "false"}
          data-revealed={rev1 ? "true" : "false"}
          style={{
            borderRadius: 20,
            padding: compact ? "22px 24px" : "34px 36px",
            background: rev1 ? innerAfterBg : (lightCard ? "#f8fafc" : "rgba(15, 23, 42, 0.36)"),
            border: rev1 ? `2.5px solid ${afterAccent}` : `2px dashed ${lightCard ? "#cbd5e1" : "rgba(148, 163, 184, 0.25)"}`,
            boxShadow: rev1 ? (focusedIdx === 1 ? `0 16px 38px ${afterAccent}36` : "0 10px 24px rgba(0,0,0,0.14)") : "none",
            opacity: rev1 ? pop1 * (focusedIdx === 0 ? 0.62 : 1) : 1,
            transform: rev1 ? `scale(${interpolate(pop1, [0, 1], [0.92, 1])})` : "scale(1)",
            display: "flex",
            flexDirection: "column",
            gap: 10,
          }}
        >
          {rev1 ? (
            <>
              <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, textTransform: "uppercase", letterSpacing: 1.2, color: lightCard && isWarning ? "#b91c1c" : afterAccent }}>
                {data.after_label}
              </div>
              <div
                style={{
                  fontSize: statValueFontSize(data.after_value, compact, true),
                  lineHeight: 1.02,
                  fontWeight: 900,
                  fontFamily: monoFontFamily,
                  color: titleInk,
                  letterSpacing: -1.5,
                  whiteSpace: "nowrap",
                }}
              >
                {formattedAfter}
              </div>
            </>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 14, opacity: isColdOpen ? 0.72 : 0.45 }}>
              <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, textTransform: "uppercase", letterSpacing: 1.2, color: mutedInk }}>
                {data.after_label}
              </div>
              {isColdOpen ? (
                <div
                  data-cold-open-teaser="true"
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 10,
                    alignSelf: "flex-start",
                    padding: "10px 18px",
                    borderRadius: 999,
                    background: lightCard ? "#e2e8f0" : "rgba(148, 163, 184, 0.16)",
                    border: `1px solid ${lightCard ? "#cbd5e1" : "rgba(148, 163, 184, 0.28)"}`,
                    fontSize: FONT_SIZE_SECONDARY,
                    fontWeight: 700,
                    color: titleInk,
                  }}
                >
                  <span style={{ color: accent, fontWeight: 900 }}>VS</span>
                  <span>Comparing...</span>
                </div>
              ) : (
                <div
                  data-pending-teaser="true"
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 10,
                    alignSelf: "flex-start",
                    padding: "10px 18px",
                    borderRadius: 999,
                    background: lightCard ? "#e2e8f0" : "rgba(148, 163, 184, 0.14)",
                    border: `1px solid ${lightCard ? "#cbd5e1" : "rgba(148, 163, 184, 0.24)"}`,
                    fontSize: FONT_SIZE_SECONDARY,
                    fontWeight: 700,
                    color: mutedInk,
                  }}
                >
                  <span style={{ color: accent, fontWeight: 900 }}>VS</span>
                  <span>Comparing...</span>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Bottom "so what?" kicker */}
      <div
        style={{
          visibility: rev1 ? "visible" : "hidden",
          paddingTop: compact ? 12 : 16,
          borderTop: `1px solid ${lightCard ? "#e2e8f0" : "rgba(148, 163, 184, 0.22)"}`,
          display: "flex",
          alignItems: "baseline",
          gap: 12,
        }}
      >
        <span
          style={{
            fontFamily: serifFontFamily,
            fontStyle: "italic",
            fontSize: compact ? 30 : 38,
            color: lightCard && isWarning ? "#b91c1c" : afterAccent,
            flexShrink: 0,
          }}
        >
          Impact:
        </span>
        <span style={{ fontSize: compact ? FONT_SIZE_SECONDARY : FONT_SIZE_BODY, fontWeight: 700, color: titleInk, lineHeight: 1.25 }}>
          {data.kicker}
        </span>
      </div>
    </div>
  );
};
