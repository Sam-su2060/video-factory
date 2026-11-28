import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import { dmSansFontFamily } from "../fonts";
import { thumbnailLines } from "./ThumbnailStill";

export type TopicThumbnailStillProps = {
  title: string;
  subtitle: string;
  background_image?: string;
  frame_color?: string;
  eyebrow?: string;
};

const FRAME_PRESETS: Record<
  string,
  { border: string; glow: string; innerGlow: string; accent: string; accentSoft: string; barGradient: string }
> = {
  purple: {
    border: "rgba(192, 132, 252, 0.92)",
    glow: "rgba(168, 85, 247, 0.56)",
    innerGlow: "rgba(168, 85, 247, 0.22)",
    accent: "#e9d5ff",
    accentSoft: "#22d3ee",
    barGradient: "linear-gradient(90deg, #a855f7 0%, #c084fc 52%, #22d3ee 100%)",
  },
  cyan: {
    border: "rgba(103, 232, 249, 0.92)",
    glow: "rgba(34, 211, 238, 0.52)",
    innerGlow: "rgba(34, 211, 238, 0.20)",
    accent: "#a5f3fc",
    accentSoft: "#38bdf8",
    barGradient: "linear-gradient(90deg, #06b6d4 0%, #38bdf8 55%, #818cf8 100%)",
  },
  emerald: {
    border: "rgba(110, 231, 183, 0.92)",
    glow: "rgba(16, 185, 129, 0.52)",
    innerGlow: "rgba(16, 185, 129, 0.20)",
    accent: "#a7f3d0",
    accentSoft: "#34d399",
    barGradient: "linear-gradient(90deg, #10b981 0%, #34d399 55%, #22d3ee 100%)",
  },
  blue: {
    border: "rgba(147, 197, 253, 0.92)",
    glow: "rgba(59, 130, 246, 0.54)",
    innerGlow: "rgba(59, 130, 246, 0.20)",
    accent: "#bfdbfe",
    accentSoft: "#60a5fa",
    barGradient: "linear-gradient(90deg, #2563eb 0%, #60a5fa 55%, #38bdf8 100%)",
  },
  amber: {
    border: "rgba(252, 211, 77, 0.92)",
    glow: "rgba(245, 158, 11, 0.52)",
    innerGlow: "rgba(245, 158, 11, 0.20)",
    accent: "#fde68a",
    accentSoft: "#fbbf24",
    barGradient: "linear-gradient(90deg, #f59e0b 0%, #fbbf24 55%, #fb7185 100%)",
  },
  rose: {
    border: "rgba(253, 164, 175, 0.92)",
    glow: "rgba(244, 63, 94, 0.52)",
    innerGlow: "rgba(244, 63, 94, 0.20)",
    accent: "#fecdd3",
    accentSoft: "#fb7185",
    barGradient: "linear-gradient(90deg, #f43f5e 0%, #fb7185 55%, #c084fc 100%)",
  },
};

const safeStaticImage = (raw?: string): string => {
  const cleaned = String(raw || "").trim().replace(/^\/+/, "");
  if (!cleaned || cleaned.includes("..") || /^[a-z]+:/i.test(cleaned)) {
    return "";
  }
  return cleaned;
};

const safeEyebrow = (raw?: string): string => {
  const cleaned = String(raw || "")
    .replace(/[^\x20-\x7e]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned.slice(0, 32);
};

export const TopicThumbnailStill: React.FC<TopicThumbnailStillProps> = ({
  title,
  subtitle,
  background_image,
  frame_color,
  eyebrow,
}) => {
  const heading = thumbnailLines(title, 16, 3, true);
  const detail = thumbnailLines(subtitle, 32, 2);
  const headingSize = heading.length === 1 ? 104 : heading.length === 2 ? 90 : 78;
  const headingLineHeight = heading.length === 1 ? "112px" : heading.length === 2 ? "98px" : "86px";

  const rawFrame = String(frame_color || "").trim().toLowerCase();
  const showFrame = rawFrame !== "none";
  const frameKey = FRAME_PRESETS[rawFrame] ? rawFrame : "purple";
  const palette = FRAME_PRESETS[frameKey];
  const bgAsset = safeStaticImage(background_image);
  const badgeText = safeEyebrow(eyebrow);

  return (
    <AbsoluteFill
      data-topic-thumbnail="hybrid-v1"
      style={{
        backgroundColor: "#050816",
        backgroundImage:
          "radial-gradient(circle at 80% 24%, rgba(56, 189, 248, 0.22) 0%, rgba(56, 189, 248, 0) 48%), " +
          "linear-gradient(135deg, #050816 0%, #0b132b 52%, #13112a 100%)",
        color: "#ffffff",
        fontFamily: dmSansFontFamily,
        overflow: "hidden",
      }}
    >
      {/* Full-bleed topic-specific AI illustration (local staged asset only) */}
      {bgAsset ? (
        <Img
          src={staticFile(bgAsset)}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            objectPosition: "center center",
          }}
        />
      ) : null}

      {/* Editorial left-to-right readability scrim preserving right-side artwork clarity */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage:
            "linear-gradient(90deg, rgba(4, 7, 18, 0.96) 0%, rgba(5, 9, 22, 0.90) 34%, " +
            "rgba(6, 10, 24, 0.62) 54%, rgba(6, 10, 24, 0.18) 74%, rgba(6, 10, 24, 0.06) 100%)",
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage:
            "linear-gradient(180deg, rgba(4, 7, 18, 0.34) 0%, rgba(4, 7, 18, 0.0) 26%, " +
            "rgba(4, 7, 18, 0.0) 72%, rgba(4, 7, 18, 0.56) 100%)",
        }}
      />

      {/* Signature thin glowing outer frame matching video frame_color */}
      {showFrame ? (
        <>
          <div
            data-thumbnail-frame={frameKey}
            style={{
              position: "absolute",
              top: 14,
              left: 14,
              right: 14,
              bottom: 14,
              borderRadius: 24,
              border: `3px solid ${palette.border}`,
              boxShadow: `0 0 28px ${palette.glow}, inset 0 0 22px ${palette.innerGlow}`,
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
              border: "1px solid rgba(255, 255, 255, 0.14)",
            }}
          />
        </>
      ) : null}

      {/* Left editorial typography column */}
      <div
        style={{
          position: "relative",
          zIndex: 5,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          width: "66%",
          maxWidth: 820,
          height: "100%",
          padding: "56px 64px",
          boxSizing: "border-box",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 24 }}>
          <div
            style={{
              width: 112,
              height: 10,
              borderRadius: 999,
              backgroundImage: palette.barGradient,
              boxShadow: `0 0 20px ${palette.glow}`,
            }}
          />
          {badgeText ? (
            <div
              style={{
                padding: "6px 14px",
                borderRadius: 999,
                backgroundColor: "rgba(9, 14, 32, 0.84)",
                border: `1px solid ${palette.border}`,
                fontSize: 18,
                fontWeight: 700,
                letterSpacing: "0.08em",
                textTransform: "uppercase",
                color: palette.accent,
              }}
            >
              {badgeText}
            </div>
          ) : (
            <div
              style={{
                width: 12,
                height: 12,
                borderRadius: 999,
                backgroundColor: palette.accentSoft,
                boxShadow: `0 0 14px ${palette.accentSoft}`,
              }}
            />
          )}
        </div>

        <div
          style={{
            fontSize: headingSize,
            lineHeight: headingLineHeight,
            fontWeight: 800,
            letterSpacing: -2.2,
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
                  color: isAccentLine ? palette.accent : "#ffffff",
                  textShadow: isAccentLine
                    ? `0 0 32px ${palette.glow}, 0 8px 28px rgba(0, 0, 0, 0.94)`
                    : "0 8px 28px rgba(0, 0, 0, 0.94)",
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
              marginTop: 26,
              padding: "14px 22px",
              borderRadius: 14,
              maxWidth: 680,
              backgroundColor: "rgba(9, 14, 30, 0.84)",
              border: "1px solid rgba(148, 163, 184, 0.30)",
              borderLeft: `5px solid ${palette.accentSoft}`,
              boxShadow: "0 16px 36px rgba(0, 0, 0, 0.65)",
              fontSize: 30,
              lineHeight: "40px",
              fontWeight: 600,
              color: "#f1f5f9",
            }}
          >
            {detail.map((line, index) => (
              <div key={index}>{line}</div>
            ))}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
