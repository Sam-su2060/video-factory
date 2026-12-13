import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import { dmSansFontFamily } from "../fonts";
import { thumbnailLines } from "./ThumbnailStill";

export type TopicThumbnailLayout = "ai_hybrid" | "bold_banner" | "split_vs";

export type TopicThumbnailStillProps = {
  title: string;
  subtitle: string;
  background_image?: string;
  frame_color?: string;
  eyebrow?: string;
  layout?: TopicThumbnailLayout;
  banner_text?: string;
  badge_callout?: string;
  left_label?: string;
  right_label?: string;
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

const safeAsciiChip = (raw?: string, maxLen = 24): string => {
  const cleaned = String(raw || "")
    .replace(/[^\x20-\x7e]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned.slice(0, maxLen);
};

export const TopicThumbnailStill: React.FC<TopicThumbnailStillProps> = ({
  title,
  subtitle,
  background_image,
  frame_color,
  eyebrow,
  layout,
  banner_text,
  badge_callout,
  left_label,
  right_label,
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
  const effectiveLayout: TopicThumbnailLayout =
    layout === "bold_banner" || layout === "split_vs" ? layout : "ai_hybrid";
  const bannerText = safeAsciiChip(banner_text, 24).toUpperCase();
  const calloutText = safeAsciiChip(badge_callout, 20).toUpperCase();
  const vsLeft = safeAsciiChip(left_label, 18).toUpperCase() || "CONTENDER A";
  const vsRight = safeAsciiChip(right_label, 18).toUpperCase() || "CONTENDER B";

  if (effectiveLayout === "bold_banner") {
    const bannerHeadingSize = heading.length === 1 ? 114 : heading.length === 2 ? 96 : 82;
    const bannerHeadingLineHeight = heading.length === 1 ? "118px" : heading.length === 2 ? "102px" : "88px";
    const bannerGradient =
      frameKey === "amber"
        ? "linear-gradient(90deg, #d97706 0%, #f59e0b 55%, #fbbf24 100%)"
        : "linear-gradient(90deg, #dc2626 0%, #ef4444 60%, #f97316 100%)";

    return (
      <AbsoluteFill
        data-topic-thumbnail="hybrid-v1"
        data-thumbnail-layout="bold_banner"
        data-thumbnail-banner={bannerText || undefined}
        style={{
          backgroundColor: "#08090e",
          backgroundImage:
            "radial-gradient(circle at 78% 28%, rgba(239, 68, 68, 0.28) 0%, rgba(239, 68, 68, 0) 48%), " +
            "radial-gradient(circle at 22% 84%, rgba(56, 189, 248, 0.16) 0%, rgba(56, 189, 248, 0) 45%), " +
            "linear-gradient(135deg, #07090f 0%, #111420 55%, #190d14 100%)",
          color: "#ffffff",
          fontFamily: dmSansFontFamily,
          overflow: "hidden",
        }}
      >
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

        {/* Editorial diagonal dark scrim preserving upper-right artwork while making lower-left typography punchy */}
        <div
          style={{
            position: "absolute",
            inset: 0,
            backgroundImage:
              "linear-gradient(95deg, rgba(6, 7, 12, 0.94) 0%, rgba(8, 10, 16, 0.86) 44%, " +
              "rgba(10, 12, 20, 0.45) 70%, rgba(10, 12, 20, 0.18) 100%)",
          }}
        />
        <div
          style={{
            position: "absolute",
            inset: 0,
            backgroundImage:
              "linear-gradient(180deg, rgba(6, 7, 12, 0.42) 0%, rgba(6, 7, 12, 0.08) 32%, " +
              "rgba(6, 7, 12, 0.72) 100%)",
          }}
        />

        {showFrame ? (
          <div
            data-thumbnail-frame={frameKey}
            style={{
              position: "absolute",
              top: 14,
              left: 14,
              right: 14,
              bottom: 14,
              borderRadius: 20,
              border: `3px solid ${palette.border}`,
              boxShadow: `0 0 24px ${palette.glow}`,
            }}
          />
        ) : null}

        {calloutText ? (
          <div
            style={{
              position: "absolute",
              top: 38,
              right: 44,
              zIndex: 8,
              padding: "10px 22px",
              borderRadius: 12,
              backgroundColor: "#f8fafc",
              color: "#090d16",
              fontSize: 24,
              fontWeight: 900,
              letterSpacing: "0.06em",
              textTransform: "uppercase",
              transform: "rotate(3deg)",
              boxShadow: "0 14px 32px rgba(0, 0, 0, 0.68)",
            }}
          >
            {calloutText}
          </div>
        ) : null}

        <div
          style={{
            position: "relative",
            zIndex: 6,
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            width: "76%",
            maxWidth: 960,
            height: "100%",
            padding: "56px 68px",
            boxSizing: "border-box",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 22 }}>
            <div
              style={{
                width: 84,
                height: 10,
                borderRadius: 999,
                backgroundImage: bannerGradient,
              }}
            />
            {badgeText ? (
              <div
                style={{
                  padding: "7px 16px",
                  borderRadius: 10,
                  backgroundColor: "rgba(15, 23, 42, 0.90)",
                  border: "1px solid rgba(255, 255, 255, 0.24)",
                  fontSize: 20,
                  fontWeight: 800,
                  letterSpacing: "0.08em",
                  textTransform: "uppercase",
                  color: "#f8fafc",
                }}
              >
                {badgeText}
              </div>
            ) : null}
          </div>

          <div
            style={{
              fontSize: bannerHeadingSize,
              lineHeight: bannerHeadingLineHeight,
              fontWeight: 900,
              letterSpacing: -2.6,
              color: "#ffffff",
              display: "flex",
              flexDirection: "column",
              gap: 4,
              textShadow: "0 10px 30px rgba(0, 0, 0, 0.96)",
            }}
          >
            {heading.map((line, index) => (
              <div key={index}>{line}</div>
            ))}
          </div>

          {bannerText ? (
            <div style={{ marginTop: 26, display: "flex", alignItems: "center" }}>
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  padding: "14px 30px",
                  borderRadius: 14,
                  backgroundImage: bannerGradient,
                  color: "#ffffff",
                  fontSize: 52,
                  lineHeight: "56px",
                  fontWeight: 900,
                  letterSpacing: "0.02em",
                  textTransform: "uppercase",
                  boxShadow: "0 16px 38px rgba(0, 0, 0, 0.72), 0 0 32px rgba(239, 68, 68, 0.42)",
                  transform: "skewX(-6deg)",
                }}
              >
                <span style={{ transform: "skewX(6deg)" }}>{bannerText}</span>
              </div>
            </div>
          ) : null}

          {detail.length > 0 ? (
            <div
              style={{
                marginTop: bannerText ? 20 : 26,
                maxWidth: 740,
                fontSize: bannerText ? 28 : 32,
                lineHeight: bannerText ? "36px" : "42px",
                fontWeight: 700,
                color: "#e2e8f0",
                textShadow: "0 4px 16px rgba(0, 0, 0, 0.92)",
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
  }

  if (effectiveLayout === "split_vs") {
    const kickerLines = thumbnailLines(title, 26, 2, true);
    const leftInitials = vsLeft.split(/\s+/).slice(0, 2).map((w) => w[0] || "").join("").slice(0, 3) || "A";
    const rightInitials = vsRight.split(/\s+/).slice(0, 2).map((w) => w[0] || "").join("").slice(0, 3) || "B";

    return (
      <AbsoluteFill
        data-topic-thumbnail="hybrid-v1"
        data-thumbnail-layout="split_vs"
        data-vs-left={vsLeft}
        data-vs-right={vsRight}
        style={{
          backgroundColor: "#060b18",
          color: "#ffffff",
          fontFamily: dmSansFontFamily,
          overflow: "hidden",
        }}
      >
        {bgAsset ? (
          <Img
            src={staticFile(bgAsset)}
            style={{
              position: "absolute",
              inset: 0,
              width: "100%",
              height: "100%",
              objectFit: "cover",
              opacity: 0.34,
            }}
          />
        ) : null}

        {/* Crisp 50/50 split backdrop */}
        <div style={{ position: "absolute", inset: 0, display: "flex" }}>
          <div
            style={{
              flex: 1,
              position: "relative",
              backgroundImage:
                "radial-gradient(circle at 30% 42%, rgba(56, 189, 248, 0.36) 0%, rgba(15, 23, 42, 0) 62%), " +
                "linear-gradient(150deg, rgba(14, 58, 138, 0.92) 0%, rgba(29, 78, 216, 0.86) 48%, rgba(11, 18, 36, 0.96) 100%)",
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "flex-start",
              padding: "64px 44px 160px",
              boxSizing: "border-box",
            }}
          >
            <div
              style={{
                padding: "16px 32px",
                borderRadius: 18,
                backgroundColor: "#84cc16",
                color: "#052e16",
                fontSize: vsLeft.length > 12 ? 36 : 46,
                lineHeight: "48px",
                fontWeight: 900,
                letterSpacing: "-0.02em",
                textAlign: "center",
                boxShadow: "0 16px 36px rgba(0, 0, 0, 0.55)",
              }}
            >
              {vsLeft}
            </div>
            <div
              style={{
                marginTop: 34,
                width: 240,
                height: 240,
                borderRadius: 40,
                backgroundColor: "rgba(255, 255, 255, 0.10)",
                border: "2px solid rgba(163, 230, 53, 0.45)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontSize: 108,
                fontWeight: 900,
                letterSpacing: -4,
                color: "rgba(255, 255, 255, 0.88)",
                boxShadow: "0 20px 50px rgba(0, 0, 0, 0.42)",
              }}
            >
              {leftInitials}
            </div>
          </div>

          <div
            style={{
              flex: 1,
              position: "relative",
              backgroundImage:
                "radial-gradient(circle at 70% 42%, rgba(251, 113, 133, 0.36) 0%, rgba(15, 23, 42, 0) 62%), " +
                "linear-gradient(210deg, rgba(67, 20, 72, 0.92) 0%, rgba(153, 27, 27, 0.86) 48%, rgba(15, 23, 42, 0.96) 100%)",
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "flex-start",
              padding: "64px 44px 160px",
              boxSizing: "border-box",
            }}
          >
            <div
              style={{
                padding: "16px 32px",
                borderRadius: 18,
                backgroundColor: "#fef3c7",
                color: "#1c1917",
                fontSize: vsRight.length > 12 ? 36 : 46,
                lineHeight: "48px",
                fontWeight: 900,
                letterSpacing: "-0.02em",
                textAlign: "center",
                boxShadow: "0 16px 36px rgba(0, 0, 0, 0.55)",
              }}
            >
              {vsRight}
            </div>
            <div
              style={{
                marginTop: 34,
                width: 240,
                height: 240,
                borderRadius: 40,
                backgroundColor: "rgba(255, 255, 255, 0.10)",
                border: "2px solid rgba(254, 243, 199, 0.45)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontSize: 108,
                fontWeight: 900,
                letterSpacing: -4,
                color: "rgba(255, 255, 255, 0.88)",
                boxShadow: "0 20px 50px rgba(0, 0, 0, 0.42)",
              }}
            >
              {rightInitials}
            </div>
          </div>
        </div>

        {/* Glowing lime vertical center divider */}
        <div
          style={{
            position: "absolute",
            top: 0,
            bottom: 0,
            left: "calc(50% - 3px)",
            width: 6,
            backgroundColor: "#a3e635",
            boxShadow: "0 0 26px rgba(163, 230, 53, 0.85)",
            zIndex: 5,
          }}
        />

        {/* Center VS medallion */}
        <div
          style={{
            position: "absolute",
            top: "44%",
            left: "50%",
            transform: "translate(-50%, -50%)",
            width: 146,
            height: 146,
            borderRadius: 999,
            backgroundColor: "#090d16",
            border: "6px solid #a3e635",
            boxShadow: "0 0 40px rgba(163, 230, 53, 0.72), 0 16px 40px rgba(0, 0, 0, 0.85)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontSize: 60,
            fontWeight: 900,
            letterSpacing: -1,
            color: "#ffffff",
            zIndex: 7,
          }}
        >
          VS
        </div>

        {/* Bottom centered kicker bar holding the main hook / optional banner */}
        <div
          style={{
            position: "absolute",
            left: 56,
            right: 56,
            bottom: 34,
            zIndex: 8,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 18,
            padding: "16px 28px",
            borderRadius: 18,
            backgroundColor: "rgba(7, 10, 20, 0.90)",
            border: "2px solid rgba(255, 255, 255, 0.22)",
            boxShadow: "0 18px 44px rgba(0, 0, 0, 0.78)",
          }}
        >
          <div
            style={{
              fontSize: kickerLines.length > 1 ? 36 : 44,
              lineHeight: kickerLines.length > 1 ? "42px" : "48px",
              fontWeight: 900,
              letterSpacing: -1,
              color: "#ffffff",
              textAlign: "center",
            }}
          >
            {kickerLines.join(" ")}
          </div>
          {bannerText ? (
            <div
              style={{
                padding: "8px 18px",
                borderRadius: 10,
                backgroundColor: "#dc2626",
                color: "#ffffff",
                fontSize: 26,
                fontWeight: 900,
                letterSpacing: "0.04em",
                textTransform: "uppercase",
                whiteSpace: "nowrap",
              }}
            >
              {bannerText}
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  return (
    <AbsoluteFill
      data-topic-thumbnail="hybrid-v1"
      data-thumbnail-layout="ai_hybrid"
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
