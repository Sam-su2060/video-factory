import React from "react";
import { useCurrentFrame } from "remotion";
import type { VisualEvidence } from "../visualBeats";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, FONT_SIZE_STAT, requireTextDensity } from "../theme/tokens";

function formatStatDisplay(raw: string): string {
  const trimmed = String(raw || "").trim();
  if (/^\d{5,}$/.test(trimmed)) {
    return trimmed.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }
  return trimmed;
}

export const KineticStat: React.FC<{ evidence: VisualEvidence; value: string; label: string; accent: string; lightCard?: boolean }> = ({ evidence, value, label, accent, lightCard = false }) => {
  const frame = useCurrentFrame();
  if (!evidence.stat_values.includes(value)) throw new Error("Stat value is not present in the linked claim");
  const displayValue = formatStatDisplay(value);
  requireTextDensity(displayValue, 1456, FONT_SIZE_STAT, 2);
  requireTextDensity(label, 1456, FONT_SIZE_BODY, 2);
  requireTextDensity(evidence.source_title, 1456, FONT_SIZE_SECONDARY, 2);
  const opacity = Math.min(1, (frame + 1) / 8);
  // Animate presentation, NEVER count through invented intermediate quantities.
  return (
    <div
      data-scene="kinetic-stat"
      data-provenance="claim-linked"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        padding: 64,
        boxSizing: "border-box",
        borderRadius: 28,
        background: lightCard ? "#ffffff" : "#131b2a",
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : "1px solid rgba(148, 163, 184, 0.16)",
        boxShadow: lightCard ? "0 24px 60px rgba(0, 0, 0, 0.22)" : "0 24px 60px rgba(0, 0, 0, 0.45)",
        textAlign: "center",
        opacity,
      }}
    >
      <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, letterSpacing: 1.4, textTransform: "uppercase", color: lightCard ? "#475569" : "#94a3b8" }}>
        KEY METRIC
      </div>
      <div style={{ fontSize: FONT_SIZE_STAT, fontWeight: 800, color: accent, margin: "36px 0" }}>{displayValue}</div>
      <div style={{ fontSize: FONT_SIZE_BODY, lineHeight: 1.3, color: lightCard ? "#0f172a" : "#eef2f6" }}>{label}</div>
      <div style={{ fontSize: FONT_SIZE_SECONDARY, color: lightCard ? "#64748b" : "#94a3b8", marginTop: 40 }}>{evidence.source_title}</div>
    </div>
  );
};
