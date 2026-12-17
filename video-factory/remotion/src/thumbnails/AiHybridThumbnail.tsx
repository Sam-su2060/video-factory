import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import type { ThumbnailLayoutProps } from "./types";

export const AiHybridThumbnail: React.FC<ThumbnailLayoutProps> = ({
  heading,
  detail,
  headingSize,
  headingLineHeight,
  showFrame,
  frameKey,
  palette,
  bgAsset,
  badgeText,
  bannerText,
  fonts,
}) => {
  const { dmSansFontFamily } = fonts;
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

      {/* Left editorial typography column (bounded to 52% to never collide with right-side AI artwork) */}
      <div
        data-thumbnail-zone="left-copy"
        style={{
          position: "relative",
          zIndex: 5,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          width: "52%",
          maxWidth: 640,
          height: "100%",
          padding: "56px 56px",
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

        {bannerText ? (
          <div style={{ marginTop: 18, display: "flex", alignItems: "center" }}>
            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                padding: "10px 22px",
                borderRadius: 12,
                backgroundImage: "linear-gradient(90deg, #dc2626 0%, #f97316 100%)",
                color: "#ffffff",
                fontSize: 30,
                lineHeight: "34px",
                fontWeight: 900,
                letterSpacing: "0.03em",
                textTransform: "uppercase",
                boxShadow: "0 12px 28px rgba(0, 0, 0, 0.65)",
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
              marginTop: 22,
              padding: "12px 18px",
              borderRadius: 12,
              maxWidth: 560,
              backgroundColor: "rgba(9, 14, 30, 0.84)",
              border: "1px solid rgba(148, 163, 184, 0.30)",
              borderLeft: `5px solid ${palette.accentSoft}`,
              boxShadow: "0 16px 36px rgba(0, 0, 0, 0.65)",
              fontSize: 26,
              lineHeight: "34px",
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
