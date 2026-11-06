import React from "react";
import type { VisualEvidence } from "../visualBeats";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, LINE_BUDGETS, requireTextDensity } from "../theme/tokens";

export const QuoteCard: React.FC<{ evidence: VisualEvidence; quote: string; accent: string }> = ({ evidence, quote, accent }) => {
  if (!quote || !evidence.excerpt.includes(quote)) throw new Error("Quote is not an exact evidence excerpt");
  requireTextDensity(quote, 1456, FONT_SIZE_BODY, LINE_BUDGETS.quote);
  requireTextDensity(evidence.source_title, 1456, FONT_SIZE_SECONDARY, LINE_BUDGETS.attribution);
  return <div data-scene="quote-card" style={{ width: "100%", boxSizing: "border-box", padding: 64, background: "#0f172a", border: `2px solid ${accent}`, borderRadius: 28 }}>
    <div style={{ fontSize: FONT_SIZE_SECONDARY, color: accent, marginBottom: 32 }}>Source excerpt · excerpt matched, not truth-certified</div>
    <blockquote style={{ margin: 0, fontSize: FONT_SIZE_BODY, lineHeight: 1.4, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{quote}</blockquote>
    <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#cbd5e1", marginTop: 40 }}>{evidence.source_title}</div>
    <div data-source-id={evidence.source_id} style={{ fontSize: FONT_SIZE_SECONDARY, color: "#94a3b8", marginTop: 16 }}>{new URL(evidence.source_url).hostname} · rights review required</div>
  </div>;
};
