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
  const headingSize = heading.length === 1 ? 94 : heading.length === 2 ? 84 : 74;
  const headingLineHeight = heading.length === 1 ? "104px" : heading.length === 2 ? "94px" : "84px";

  return (
    <AbsoluteFill
      style={{
        backgroundColor: "#060816",
        backgroundImage:
          "radial-gradient(circle at 82% 22%, rgba(168, 85, 247, 0.38) 0%, rgba(168, 85, 247, 0) 50%), " +
          "radial-gradient(circle at 14% 88%, rgba(34, 211, 238, 0.25) 0%, rgba(34, 211, 238, 0) 48%), " +
          "linear-gradient(135deg, #050816 0%, #0d132b 52%, #170d2e 100%)",
        color: "#ffffff",
        fontFamily: dmSansFontFamily,
        overflow: "hidden",
      }}
    >
      {/* Subtle studio grid texture */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage:
            "repeating-linear-gradient(90deg, rgba(148, 163, 184, 0.045) 0px, rgba(148, 163, 184, 0.045) 1px, transparent 1px, transparent 48px), " +
            "repeating-linear-gradient(180deg, rgba(148, 163, 184, 0.045) 0px, rgba(148, 163, 184, 0.045) 1px, transparent 1px, transparent 48px)",
        }}
      />

      {/* Signature thin glowing electric-purple outer frame */}
      <div
        style={{
          position: "absolute",
          top: 14,
          left: 14,
          right: 14,
          bottom: 14,
          borderRadius: 24,
          border: "3px solid rgba(192, 132, 252, 0.9)",
          boxShadow: "0 0 28px rgba(168, 85, 247, 0.55), inset 0 0 22px rgba(168, 85, 247, 0.22)",
        }}
      />
      <div
        style={{
          position: "absolute",
          top: 21,
          left: 21,
          right: 21,
          bottom: 21,
          borderRadius: 18,
          border: "1px solid rgba(34, 211, 238, 0.24)",
        }}
      />

      {/* Main two-column studio layout */}
      <div
        style={{
          position: "relative",
          zIndex: 5,
          display: "flex",
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
          width: "100%",
          height: "100%",
          padding: "58px 68px",
          boxSizing: "border-box",
          gap: 32,
        }}
      >
        {/* Left editorial headline column */}
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            maxWidth: 760,
            flex: 1,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 28 }}>
            <div
              style={{
                width: 118,
                height: 10,
                borderRadius: 999,
                backgroundImage: "linear-gradient(90deg, #a855f7 0%, #c084fc 48%, #22d3ee 100%)",
                boxShadow: "0 0 20px rgba(168, 85, 247, 0.72)",
              }}
            />
            <div
              style={{
                width: 12,
                height: 12,
                borderRadius: 999,
                backgroundColor: "#22d3ee",
                boxShadow: "0 0 14px #22d3ee",
              }}
            />
          </div>

          <div
            style={{
              fontSize: headingSize,
              lineHeight: headingLineHeight,
              fontWeight: 800,
              letterSpacing: -2.1,
              display: "flex",
              flexDirection: "column",
              gap: 4,
            }}
          >
            {heading.map((line, index) => {
              const isAccentLine = heading.length > 1 && index === heading.length - 1;
              return (
                <div
                  key={index}
                  style={{
                    color: isAccentLine ? "#e9d5ff" : "#ffffff",
                    textShadow: isAccentLine
                      ? "0 0 28px rgba(168, 85, 247, 0.55), 0 10px 30px rgba(0, 0, 0, 0.8)"
                      : "0 10px 30px rgba(0, 0, 0, 0.8)",
                  }}
                >
                  {line}
                </div>
              );
            })}
          </div>

          {detail.length > 0 ? (
            <div
              style={{
                marginTop: 28,
                padding: "14px 22px",
                borderRadius: 14,
                backgroundColor: "rgba(15, 23, 42, 0.82)",
                border: "1px solid rgba(148, 163, 184, 0.26)",
                borderLeft: "5px solid #22d3ee",
                boxShadow: "0 14px 32px rgba(0, 0, 0, 0.48)",
                fontSize: 31,
                lineHeight: "42px",
                fontWeight: 600,
                color: "#e2e8f0",
              }}
            >
              {detail.map((line, index) => (
                <div key={index}>{line}</div>
              ))}
            </div>
          ) : null}
        </div>

        {/* Right architectural vector centerpiece */}
        <div
          style={{
            width: 340,
            height: 520,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            flexShrink: 0,
          }}
        >
          <svg width="340" height="520" viewBox="0 0 340 520" fill="none">
            {/* Outer glass card */}
            <rect
              x="16"
              y="24"
              width="308"
              height="472"
              rx="28"
              fill="rgba(11, 18, 36, 0.82)"
              stroke="rgba(168, 85, 247, 0.55)"
              strokeWidth="2.5"
            />
            <rect
              x="32"
              y="44"
              width="276"
              height="432"
              rx="20"
              fill="rgba(6, 11, 25, 0.72)"
              stroke="rgba(56, 189, 248, 0.22)"
              strokeWidth="1.5"
            />
            {/* Top window control dots */}
            <circle cx="58" cy="68" r="6" fill="#f43f5e" />
            <circle cx="78" cy="68" r="6" fill="#f59e0b" />
            <circle cx="98" cy="68" r="6" fill="#10b981" />
            <line x1="32" y1="90" x2="308" y2="90" stroke="rgba(148, 163, 184, 0.18)" strokeWidth="1.5" />

            {/* Ambient radar rings */}
            <circle cx="170" cy="242" r="108" stroke="rgba(168, 85, 247, 0.18)" strokeWidth="1.5" strokeDasharray="6 6" />
            <circle cx="170" cy="242" r="76" stroke="rgba(34, 211, 238, 0.25)" strokeWidth="1.5" />
            <circle cx="170" cy="242" r="44" fill="rgba(168, 85, 247, 0.14)" stroke="rgba(192, 132, 252, 0.65)" strokeWidth="2" />

            {/* Orthogonal circuit paths */}
            <path
              d="M92 154 H170 V198 M248 154 H170 M170 286 V334 H102 M170 334 H238"
              stroke="#38bdf8"
              strokeWidth="3"
              strokeLinecap="round"
              strokeLinejoin="round"
            />

            {/* Top-left & top-right architecture nodes */}
            <rect x="54" y="126" width="76" height="52" rx="12" fill="rgba(30, 27, 75, 0.92)" stroke="#c084fc" strokeWidth="2.5" />
            <circle cx="92" cy="152" r="9" fill="#c084fc" />
            <rect x="210" y="126" width="76" height="52" rx="12" fill="rgba(12, 45, 72, 0.92)" stroke="#22d3ee" strokeWidth="2.5" />
            <circle cx="248" cy="152" r="9" fill="#22d3ee" />

            {/* Central core hub */}
            <circle cx="170" cy="242" r="18" fill="#a855f7" />
            <circle cx="170" cy="242" r="8" fill="#ffffff" />

            {/* Bottom nodes */}
            <rect x="58" y="312" width="82" height="48" rx="12" fill="rgba(6, 46, 42, 0.92)" stroke="#34d399" strokeWidth="2.5" />
            <rect x="76" y="331" width="46" height="10" rx="5" fill="#34d399" />
            <rect x="200" y="312" width="82" height="48" rx="12" fill="rgba(30, 27, 75, 0.92)" stroke="#a855f7" strokeWidth="2.5" />
            <rect x="218" y="331" width="46" height="10" rx="5" fill="#c084fc" />

            {/* Telemetry signal bars at bottom */}
            <rect x="58" y="416" width="18" height="28" rx="4" fill="rgba(56, 189, 248, 0.45)" />
            <rect x="86" y="402" width="18" height="42" rx="4" fill="rgba(56, 189, 248, 0.7)" />
            <rect x="114" y="386" width="18" height="58" rx="4" fill="#22d3ee" />
            <rect x="142" y="396" width="18" height="48" rx="4" fill="#a855f7" />
            <rect x="170" y="376" width="18" height="68" rx="4" fill="#c084fc" />
            <rect x="198" y="392" width="18" height="52" rx="4" fill="#a855f7" />
            <rect x="226" y="382" width="18" height="62" rx="4" fill="#34d399" />
            <rect x="254" y="406" width="18" height="38" rx="4" fill="rgba(52, 211, 153, 0.65)" />
          </svg>
        </div>
      </div>
    </AbsoluteFill>
  );
};
