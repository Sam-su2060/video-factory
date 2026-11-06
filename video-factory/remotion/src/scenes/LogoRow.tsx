import React from "react";
import type { LogoBadge } from "../visualBeats";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";

export const LogoRow: React.FC<{ items: LogoBadge[]; accent: string }> = ({ items, accent }) => {
  if (!Array.isArray(items) || items.length > 3) throw new Error("Logo row exceeds density budget");
  for (const item of items) {
    if (item.asset_kind !== "text_badge" || !item.name || !item.trademark_notice || !item.attribution) {
      throw new Error("Explicit badge asset/trademark obligations are required");
    }
    requireTextDensity(item.name, 440, FONT_SIZE_BODY, 2);
    requireTextDensity(`${item.trademark_notice} ${item.attribution}`, 440, FONT_SIZE_SECONDARY, 4);
  }
  // Neutral text badges only. No inferred licensing or downloaded brand images.
  return <div data-scene="logo-row" style={{ display: "flex", gap: 28, marginTop: 28 }}>
    {items.map((item, index) => <div key={`${item.name}-${index}`} style={{ flex: 1, borderTop: `2px solid ${accent}`, paddingTop: 16 }}>
      <div style={{ fontSize: FONT_SIZE_BODY, fontWeight: 700 }}>{item.name}</div>
      <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#94a3b8", marginTop: 12 }}>{item.trademark_notice} {item.attribution}</div>
    </div>)}
  </div>;
};
