import React from "react";
import { Img, staticFile, useCurrentFrame } from "remotion";
import type { EvidenceShotReceipt } from "../visualBeats";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity, LINE_BUDGETS } from "../theme/tokens";

export const evidenceShotLayout = (receipt: EvidenceShotReceipt) => {
  const scale = Math.min(1536 / receipt.image.width, 380 / receipt.image.height, 1.5);
  // A conservative geometry refusal, not OCR/phone readability certification.
  if (receipt.rects_pixels.some(rect => rect.height * scale < FONT_SIZE_BODY)) return undefined;
  return { scale, width: receipt.image.width * scale, height: receipt.image.height * scale };
};

export const EvidenceShot: React.FC<{ receipt: EvidenceShotReceipt; accent: string; beatStart: number }> = ({ receipt, accent, beatStart }) => {
  const frame = useCurrentFrame();
  const layout = evidenceShotLayout(receipt);
  if (!layout) throw new Error("Screenshot focal text exceeds the geometry budget; use a native quote");
  requireTextDensity(receipt.source_title, 1536, FONT_SIZE_SECONDARY, LINE_BUDGETS.attribution);
  const progress = Math.min(1, Math.max(0, (frame - beatStart) / 18));
  return <div data-scene="evidence-shot" style={{ width: "100%", padding: 32, boxSizing: "border-box", borderRadius: 24, background: "#0f172a", border: `2px solid ${accent}` }}>
    <div style={{ fontSize: FONT_SIZE_SECONDARY, color: accent, marginBottom: 24 }}>
      {receipt.capture_mode === "offline_fixture" ? "Synthetic offline fixture" : "Offline HTML snapshot"} · preview only
    </div>
    <div style={{ width: layout.width, height: layout.height, margin: "0 auto", position: "relative", overflow: "hidden" }}>
      {/* Image and pixel rectangles share both scaling and the parent camera. */}
      <div data-evidence-pixel-space style={{ width: receipt.image.width, height: receipt.image.height, position: "relative", transform: `scale(${layout.scale})`, transformOrigin: "top left" }}>
        <Img src={staticFile(receipt.image_path)} style={{ width: receipt.image.width, height: receipt.image.height, display: "block" }} />
        {receipt.rects_pixels.map((rect, index) => <div key={index} data-evidence-highlight style={{ position: "absolute", left: rect.x, top: rect.y,
          width: rect.width, height: rect.height, boxSizing: "border-box", border: "3px solid #b45309", background: `rgba(250, 204, 21, ${.12 + progress * .18})`, pointerEvents: "none" }} />)}
      </div>
    </div>
    <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#cbd5e1", marginTop: 24 }}>{receipt.source_title}</div>
    <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#94a3b8", marginTop: 12 }}>{new URL(receipt.source_url).hostname} · live site not verified</div>
    <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#fbbf24", marginTop: 12 }}>OCR not run · privacy and rights review required</div>
  </div>;
};
