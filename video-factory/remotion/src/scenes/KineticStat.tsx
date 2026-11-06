import React from "react";
import { useCurrentFrame } from "remotion";
import type { VisualEvidence } from "../visualBeats";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, FONT_SIZE_STAT, requireTextDensity } from "../theme/tokens";

export const KineticStat: React.FC<{ evidence: VisualEvidence; value: string; label: string; accent: string }> = ({ evidence, value, label, accent }) => {
  const frame = useCurrentFrame();
  if (!evidence.stat_values.includes(value)) throw new Error("Stat value is not present in the linked claim");
  requireTextDensity(value, 1456, FONT_SIZE_STAT, 2);
  requireTextDensity(label, 1456, FONT_SIZE_BODY, 2);
  requireTextDensity(evidence.source_title, 1456, FONT_SIZE_SECONDARY, 2);
  const opacity = Math.min(1, (frame + 1) / 8);
  // Animate presentation, NEVER count through invented intermediate quantities.
  return <div data-scene="kinetic-stat" style={{ width: "100%", padding: 64, boxSizing: "border-box", borderRadius: 28, background: "#0f172a", textAlign: "center", opacity }}>
    <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#cbd5e1" }}>Claim-linked quantity · interpretation still requires review</div>
    <div style={{ fontSize: FONT_SIZE_STAT, fontWeight: 800, color: accent, margin: "36px 0" }}>{value}</div>
    <div style={{ fontSize: FONT_SIZE_BODY, lineHeight: 1.3 }}>{label}</div>
    <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#94a3b8", marginTop: 40 }}>{evidence.source_title}</div>
  </div>;
};
