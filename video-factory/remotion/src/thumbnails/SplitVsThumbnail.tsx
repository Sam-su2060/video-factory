import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import { safeAsciiChip } from "./themes";
import type { ThumbnailLayoutProps } from "./types";

export const SplitVsThumbnail: React.FC<ThumbnailLayoutProps & { kickerLines: string[] }> = ({
  bgAsset,
  bannerText,
  vsLeft,
  vsRight,
  hero_data,
  kickerLines,
  fonts,
}) => {
  const { dmSansFontFamily, jetBrainsFontFamily } = fonts;
  const leftInitials = vsLeft.split(/\s+/).slice(0, 2).map((w) => w[0] || "").join("").slice(0, 3) || "A";
  const rightInitials = vsRight.split(/\s+/).slice(0, 2).map((w) => w[0] || "").join("").slice(0, 3) || "B";
  const leftMetric = safeAsciiChip(hero_data?.left_stat, 14) || leftInitials;
  const rightMetric = safeAsciiChip(hero_data?.right_stat, 14) || rightInitials;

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

      {/* Crisp 50/50 calm obsidian-navy vs slate-crimson split backdrop */}
      <div style={{ position: "absolute", inset: 0, display: "flex" }}>
        <div
          style={{
            flex: 1,
            position: "relative",
            backgroundImage:
              "radial-gradient(circle at 30% 42%, rgba(56, 189, 248, 0.24) 0%, rgba(15, 23, 42, 0) 62%), " +
              "linear-gradient(150deg, rgba(13, 38, 92, 0.94) 0%, rgba(15, 23, 42, 0.98) 100%)",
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
              backgroundColor: "#10b981",
              color: "#022c22",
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
              minWidth: 240,
              padding: "0 28px",
              height: 220,
              borderRadius: 36,
              backgroundColor: "rgba(255, 255, 255, 0.08)",
              border: "2px solid rgba(52, 211, 153, 0.45)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: leftMetric.length > 5 ? 54 : 96,
              fontWeight: 900,
              fontFamily: jetBrainsFontFamily,
              letterSpacing: -2,
              color: "#eef2f6",
              boxShadow: "0 20px 50px rgba(0, 0, 0, 0.42)",
            }}
          >
            {leftMetric}
          </div>
        </div>

        <div
          style={{
            flex: 1,
            position: "relative",
            backgroundImage:
              "radial-gradient(circle at 70% 42%, rgba(251, 113, 133, 0.22) 0%, rgba(15, 23, 42, 0) 62%), " +
              "linear-gradient(210deg, rgba(63, 16, 39, 0.94) 0%, rgba(15, 23, 42, 0.98) 100%)",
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
              backgroundColor: "#fde68a",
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
              minWidth: 240,
              padding: "0 28px",
              height: 220,
              borderRadius: 36,
              backgroundColor: "rgba(255, 255, 255, 0.08)",
              border: "2px solid rgba(253, 230, 138, 0.45)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: rightMetric.length > 5 ? 54 : 96,
              fontWeight: 900,
              fontFamily: jetBrainsFontFamily,
              letterSpacing: -2,
              color: "#eef2f6",
              boxShadow: "0 20px 50px rgba(0, 0, 0, 0.42)",
            }}
          >
            {rightMetric}
          </div>
        </div>
      </div>

      {/* Center divider */}
      <div
        style={{
          position: "absolute",
          top: 0,
          bottom: 0,
          left: "calc(50% - 2px)",
          width: 4,
          backgroundColor: "rgba(52, 211, 153, 0.72)",
          boxShadow: "0 0 22px rgba(52, 211, 153, 0.45)",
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
          width: 140,
          height: 140,
          borderRadius: 999,
          backgroundColor: "#090d16",
          border: "5px solid #34d399",
          boxShadow: "0 0 32px rgba(16, 185, 129, 0.48), 0 16px 40px rgba(0, 0, 0, 0.85)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          fontSize: 56,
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
};
