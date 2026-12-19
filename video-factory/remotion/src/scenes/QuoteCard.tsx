import React from "react";
import type { VisualEvidence } from "../visualBeats";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, LINE_BUDGETS, requireTextDensity } from "../theme/tokens";

export const QuoteCard: React.FC<{ evidence: VisualEvidence; quote: string; accent: string; lightCard?: boolean }> = ({ evidence, quote, accent, lightCard = false }) => {
  if (!quote || !evidence.excerpt.includes(quote)) throw new Error("Quote is not an exact evidence excerpt");
  const parts = quote.split(/\*\*([^*\n]+)\*\*/g);
  requireTextDensity(parts.join(""), 1456, FONT_SIZE_BODY, LINE_BUDGETS.quote);
  requireTextDensity(evidence.source_title, 1456, FONT_SIZE_SECONDARY, LINE_BUDGETS.attribution);
  return (
    <div
      data-scene="quote-card"
      data-provenance="excerpt matched"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        boxSizing: "border-box",
        padding: 64,
        background: lightCard ? "#ffffff" : "#131b2a",
        border: lightCard ? `1.5px solid ${accent}` : `1.5px solid ${accent}66`,
        boxShadow: lightCard ? "0 24px 60px rgba(0, 0, 0, 0.22)" : "0 24px 60px rgba(0, 0, 0, 0.45)",
        borderRadius: 28,
      }}
    >
      <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, letterSpacing: 1.4, textTransform: "uppercase", color: accent, marginBottom: 32 }}>
        SOURCE EXCERPT
      </div>
      <blockquote style={{ margin: 0, fontSize: FONT_SIZE_BODY, lineHeight: 1.4, color: lightCard ? "#0f172a" : "#eef2f6", whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
        {parts.map((part, i) => i % 2 ? <strong key={i}>{part}</strong> : part)}
      </blockquote>
      <div style={{ fontSize: FONT_SIZE_SECONDARY, color: lightCard ? "#334155" : "#cbd5e1", marginTop: 40 }}>
        {evidence.source_title}
      </div>
      <div data-source-id={evidence.source_id} data-rights-notice="rights review required" style={{ fontSize: FONT_SIZE_SECONDARY, color: lightCard ? "#64748b" : "#94a3b8", marginTop: 16 }}>
        {new URL(evidence.source_url).hostname}
      </div>
    </div>
  );
};
