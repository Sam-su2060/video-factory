import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";

export type VisualMetaphorData = {
  kind: "ratio_strip" | "radial_timer" | "replaces_crossing";
  headline: string;
  sublabel?: string;
  ratio_filled?: number;
  ratio_total?: number;
  timer_value?: string;
  timer_unit?: string;
  legacy_label?: string;
  modern_label?: string;
  items?: string[];
};

export const VisualMetaphorCard: React.FC<{
  metaphor: VisualMetaphorData;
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
  metaphor,
  accent,
  secondaryAccent = "#dc2626",
  beat,
  beats,
  sectionStartFrame = 0,
  compact = false,
  monoFontFamily = "monospace",
  serifFontFamily = "Instrument Serif, Georgia, serif",
  lightCard = false,
}) => {
  const frame = useCurrentFrame();
  // Example text must never stand in for missing content.
  if ((metaphor.kind === "replaces_crossing" && !(metaphor.legacy_label?.trim() && metaphor.modern_label?.trim())) ||
      (metaphor.kind === "radial_timer" && !metaphor.timer_value?.trim())) {
    throw new Error("Incomplete metaphor: required label missing");
  }
  requireTextDensity(metaphor.headline, compact ? 760 : 1240, compact ? 32 : FONT_SIZE_BODY, compact ? 3 : 2);
  if (metaphor.sublabel) {
    requireTextDensity(metaphor.sublabel, compact ? 760 : 1240, FONT_SIZE_SECONDARY, compact ? 3 : 2);
  }

  const cardBg = lightCard ? "#ffffff" : "linear-gradient(180deg, rgba(10, 14, 24, 0.96), rgba(6, 9, 16, 0.98))";
  const ink = lightCard ? "#0f172a" : "#ffffff";
  const mutedInk = lightCard ? "#475569" : "#94a3b8";

  const customItems = Array.isArray(metaphor.items) ? metaphor.items.filter(Boolean).slice(0, 6) : [];
  const totalSlots =
    metaphor.kind === "ratio_strip"
      ? Math.max(2, Math.min(8, Number(metaphor.ratio_total || customItems.length || 5)))
      : metaphor.kind === "replaces_crossing"
        ? 2
        : Math.max(1, customItems.length);
  const filledSlots = Math.max(1, Math.min(totalSlots || 1, Number(metaphor.ratio_filled || Math.max(1, totalSlots - 1))));

  const focusedIdx = beat?.focal_target?.focus_index;
  if (focusedIdx !== undefined && totalSlots > 0 && focusedIdx >= totalSlots) {
    throw new Error("Invalid metaphor focus");
  }
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", Math.max(2, totalSlots || 2));
  const earliestRevealFrame = revealState.progressive && revealState.firstFrameByIndex.size > 0
    ? Math.min(...Array.from(revealState.firstFrameByIndex.values()))
    : 0;
  const isOverviewBeat = revealState.progressive && focusedIdx === undefined && frame < earliestRevealFrame;

  return (
    <div
      data-scene="visual-metaphor-card"
      data-metaphor-kind={metaphor.kind}
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth: compact ? 860 : 1520,
        borderRadius: 24,
        padding: compact ? "24px 22px" : "36px 42px",
        background: cardBg,
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : `1.5px solid ${accent}38`,
        boxShadow: lightCard ? "0 24px 60px rgba(0, 0, 0, 0.22)" : "0 28px 70px rgba(0, 0, 0, 0.58)",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: compact ? 18 : 26,
        boxSizing: "border-box",
      }}
    >
      <div style={{ textAlign: "center", maxWidth: 1120 }}>
        <div style={{ fontSize: compact ? 32 : 42, fontWeight: 800, color: ink, lineHeight: 1.15 }}>
          {metaphor.headline}
        </div>
        {metaphor.sublabel ? (
          <div style={{ marginTop: 8, fontSize: FONT_SIZE_SECONDARY, color: mutedInk }}>
            {metaphor.sublabel}
          </div>
        ) : null}
      </div>

      {metaphor.kind === "ratio_strip" ? (
        <div
          style={{
            width: "100%",
            display: "grid",
            gridTemplateColumns: `repeat(${totalSlots}, 1fr)`,
            gap: compact ? 10 : 16,
          }}
        >
          {Array.from({ length: totalSlots }).map((_, index) => {
            const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
            const isRevealed = !revealState.progressive || frame >= firstFrame;
            const pop = isRevealed
              ? interpolate(frame, [firstFrame, firstFrame + 12], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
              : 0;
            const active = index < filledSlots;
            const isFocused = isRevealed && focusedIdx === index;
            const label = customItems[index] || (active ? `0${index + 1}` : "—");
            return (
              <div
                key={index}
                data-metaphor-slot={index}
                data-focused={isFocused ? "true" : "false"}
                data-revealed={isRevealed ? "true" : "false"}
                style={{
                  minHeight: compact ? 116 : 160,
                  borderRadius: 18,
                  padding: "16px 12px",
                  background: active
                    ? (lightCard ? `${accent}18` : `${accent}26`)
                    : (lightCard ? "#f1f5f9" : "rgba(15, 23, 42, 0.56)"),
                  border: `2px solid ${isFocused ? ink : active ? accent : (lightCard ? "#cbd5e1" : "rgba(148, 163, 184, 0.2)")}`,
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 8,
                  textAlign: "center",
                  opacity: isRevealed ? pop : isOverviewBeat ? 0.42 : 0,
                  transform: `translateY(${isRevealed ? interpolate(pop, [0, 1], [12, 0]) : 0}px)`,
                }}
              >
                <div
                  style={{
                    width: 24,
                    height: 24,
                    borderRadius: 999,
                    background: active ? accent : (lightCard ? "#cbd5e1" : "rgba(148,163,184,0.35)"),
                  }}
                />
                <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: active ? 800 : 600, color: active ? ink : mutedInk }}>
                  {label}
                </div>
              </div>
            );
          })}
        </div>
      ) : null}

      {metaphor.kind === "radial_timer" ? (() => {
        const radius = compact ? 92 : 122;
        const circ = 2 * Math.PI * radius;
        const progress = interpolate(frame, [0, 26], [0, 0.78], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
        const dashOffset = circ * (1 - progress);
        const timerVal = (metaphor.timer_value ?? "").trim();
        return (
          <div
            data-focused={focusedIdx === 0 ? "true" : "false"}
            data-revealed="true"
            style={{ position: "relative", width: (radius + 24) * 2, height: (radius + 24) * 2, display: "flex", alignItems: "center", justifyContent: "center" }}
          >
            <svg width={(radius + 24) * 2} height={(radius + 24) * 2}>
              <circle
                cx={radius + 24}
                cy={radius + 24}
                r={radius}
                fill="none"
                stroke={lightCard ? "#e2e8f0" : "rgba(148, 163, 184, 0.18)"}
                strokeWidth={18}
              />
              <circle
                cx={radius + 24}
                cy={radius + 24}
                r={radius}
                fill="none"
                stroke={accent}
                strokeWidth={18}
                strokeLinecap="round"
                strokeDasharray={circ}
                strokeDashoffset={dashOffset}
                transform={`rotate(-90 ${radius + 24} ${radius + 24})`}
              />
            </svg>
            <div style={{ position: "absolute", display: "flex", flexDirection: "column", alignItems: "center" }}>
              <div style={{ fontSize: compact ? 52 : 68, fontWeight: 900, fontFamily: monoFontFamily, color: ink, lineHeight: 1 }}>
                {timerVal}
              </div>
              {metaphor.timer_unit ? (
                <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: accent, marginTop: 4 }}>
                  {metaphor.timer_unit}
                </div>
              ) : null}
            </div>
          </div>
        );
      })() : null}

      {metaphor.kind === "replaces_crossing" ? (() => {
        const strike = interpolate(frame, [6, 22], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
        return (
          <div style={{ width: "100%", display: "grid", gridTemplateColumns: compact ? "1fr" : "1fr auto 1fr", gap: 22, alignItems: "center" }}>
            <div
              data-focused={focusedIdx === 0 ? "true" : "false"}
              data-revealed="true"
              style={{
                position: "relative",
                borderRadius: 18,
                padding: compact ? "24px 26px" : "56px 32px",
                background: lightCard ? "#fef2f2" : "rgba(239, 68, 68, 0.12)",
                border: `2px solid ${secondaryAccent}66`,
                textAlign: "center",
              }}
            >
              <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: secondaryAccent, textTransform: "uppercase", marginBottom: 6 }}>
                Before
              </div>
              {/* The line belongs to the words, so it stays centred on them at any size. */}
              <div style={{ position: "relative", display: "inline-block", fontSize: compact ? 34 : 50, fontWeight: 800, color: mutedInk }}>
                {metaphor.legacy_label}
                <div style={{ position: "absolute", left: 0, top: "52%", height: 5, borderRadius: 999, background: secondaryAccent,
                  width: `${Math.round(strike * 100)}%` }} />
              </div>
            </div>
            <div style={{ fontSize: 40, fontWeight: 900, color: accent, textAlign: "center" }}>
              {compact ? "↓" : "→"}
            </div>
            <div
              data-focused={focusedIdx === 1 ? "true" : "false"}
              data-revealed="true"
              style={{
                borderRadius: 18,
                padding: compact ? "24px 26px" : "56px 32px",
                background: lightCard ? "#ecfdf5" : `${accent}20`,
                border: `2.5px solid ${accent}`,
                textAlign: "center",
              }}
            >
              <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, color: accent, textTransform: "uppercase", marginBottom: 6 }}>
                Now
              </div>
              <div style={{ fontSize: compact ? 34 : 54, fontWeight: 900, color: ink, fontFamily: serifFontFamily, fontStyle: "italic" }}>
                {metaphor.modern_label}
              </div>
            </div>
          </div>
        );
      })() : null}
    </div>
  );
};
