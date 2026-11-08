import React from "react";
import { AbsoluteFill } from "remotion";
import { dmSansFontFamily } from "../fonts";

export type ThumbnailStillProps = { title: string; subtitle: string };

// Conservative worst-glyph bounds, not font shrinking, clipping or truncation.
// Printable ASCII is intentional: no unqualified glyph fallback or bidi controls.
export const thumbnailLines = (text: string, columns: number, rows: number, required = false): string[] => {
  if (typeof text !== "string" || !/^[\x20-\x7e]*$/.test(text) || text !== text.trim() ||
      text.includes("  ") || text.length > columns * rows || (required && !text)) {
    throw new Error("thumbnail_text_policy");
  }
  const lines: string[] = [];
  for (const word of text ? text.split(" ") : []) {
    if (word.length > columns) throw new Error("thumbnail_density_refused");
    const last = lines.length - 1;
    if (last >= 0 && lines[last].length + 1 + word.length <= columns) lines[last] += ` ${word}`;
    else lines.push(word);
  }
  if (lines.length > rows) throw new Error("thumbnail_density_refused");
  return lines;
};

export const ThumbnailStill: React.FC<ThumbnailStillProps> = ({ title, subtitle }) => {
  const heading = thumbnailLines(title, 16, 3, true);
  const detail = thumbnailLines(subtitle, 32, 2);
  return <AbsoluteFill style={{ backgroundColor: "#0b1220", color: "#ffffff", fontFamily: dmSansFontFamily,
    padding: 80, justifyContent: "center" }}>
    <div style={{ width: 96, height: 10, backgroundColor: "#6ee7b7", marginBottom: 36 }} />
    <div style={{ fontSize: 68, lineHeight: "84px", fontWeight: 800 }}>
      {heading.map((line, index) => <div key={index}>{line}</div>)}
    </div>
    <div style={{ fontSize: 32, lineHeight: "44px", marginTop: detail.length ? 30 : 0, color: "#cbd5e1" }}>
      {detail.map((line, index) => <div key={index}>{line}</div>)}
    </div>
  </AbsoluteFill>;
};
