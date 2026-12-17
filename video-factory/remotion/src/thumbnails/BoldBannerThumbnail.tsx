import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import type { ThumbnailLayoutProps } from "./types";

export const BoldBannerThumbnail: React.FC<ThumbnailLayoutProps> = ({
  heading,
  detail,
  showFrame,
  frameKey,
  palette,
  bgAsset,
  badgeText,
  bannerText,
  calloutText,
  fonts,
}) => {
  const { dmSansFontFamily } = fonts;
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
};
