import React from "react";
import { AbsoluteFill } from "remotion";
import { resolveDataHeroTheme, safeAsciiChip } from "./themes";
import type { ThumbnailLayoutProps } from "./types";

export const MetricContrastThumbnail: React.FC<ThumbnailLayoutProps> = ({
  heading,
  detail,
  badgeText,
  bannerText,
  theme_palette,
  request_category,
  hero_data,
  fonts,
}) => {
  const { dmSansFontFamily, editorialSerifFontFamily, jetBrainsFontFamily } = fonts;
  const isWarning = hero_data?.tone === "warning";
  const mcTheme = resolveDataHeroTheme(theme_palette, request_category, hero_data?.tone);
  const heroColor = isWarning ? "#f87171" : mcTheme.heroValueColor;
  const heroBorder = isWarning ? "rgba(248, 113, 113, 0.48)" : mcTheme.heroBorder;
  const beforeVal = safeAsciiChip(hero_data?.before_value || "BEFORE", 16);
  const afterVal = safeAsciiChip(hero_data?.after_value || "AFTER", 16);
  const deltaVal = safeAsciiChip(hero_data?.delta_badge || bannerText, 20);
  const rightCap = safeAsciiChip(hero_data?.after_label || hero_data?.kicker || "KEY METRIC", 28).toUpperCase();
  const mcHeadingSize = heading.length === 1 ? 94 : heading.length === 2 ? 82 : 70;
  const mcHeadingLineHeight = heading.length === 1 ? "94px" : heading.length === 2 ? "82px" : "70px";

  return (
    <AbsoluteFill
      data-topic-thumbnail="hybrid-v1"
      data-thumbnail-layout="metric_contrast"
      data-thumbnail-theme={String(theme_palette || (isWarning ? "amber-incident" : "editorial-obsidian"))}
      data-thumbnail-banner={bannerText || undefined}
      style={{
        backgroundColor: mcTheme.bgBase,
        backgroundImage: mcTheme.bgGradient,
        color: "#ffffff",
        fontFamily: dmSansFontFamily,
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "relative",
          zIndex: 4,
          width: "100%",
          height: "100%",
          padding: "56px 64px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 44,
        }}
      >
        <div data-thumbnail-zone="left-copy" style={{ width: "52%", display: "flex", flexDirection: "column", gap: 20 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div style={{ width: 58, height: 8, borderRadius: 999, backgroundImage: mcTheme.barTopGradient }} />
            {badgeText ? (
              <div style={{ fontSize: 20, fontWeight: 800, letterSpacing: "0.12em", textTransform: "uppercase", color: "#cbd5e1" }}>
                {badgeText}
              </div>
            ) : null}
          </div>

          <div style={{ fontSize: mcHeadingSize, lineHeight: mcHeadingLineHeight, fontWeight: 900, letterSpacing: -2.4, display: "flex", flexDirection: "column", gap: 4 }}>
            {heading.map((line, index) => {
              const isSerifAccent = heading.length > 1 && index === heading.length - 1;
              return (
                <div
                  key={index}
                  style={{
                    fontFamily: isSerifAccent ? editorialSerifFontFamily : dmSansFontFamily,
                    fontStyle: isSerifAccent ? "italic" : "normal",
                    fontWeight: isSerifAccent ? 400 : 900,
                    letterSpacing: isSerifAccent ? -1.0 : -2.4,
                    color: isSerifAccent ? mcTheme.serifColor : "#ffffff",
                  }}
                >
                  {line}
                </div>
              );
            })}
          </div>

          {bannerText ? (
            <div style={{ display: "flex" }}>
              <div
                style={{
                  padding: "12px 24px",
                  borderRadius: 12,
                  backgroundImage: isWarning ? "linear-gradient(90deg, #dc2626, #f97316)" : mcTheme.bannerGradient,
                  color: isWarning ? "#ffffff" : mcTheme.bannerText,
                  fontSize: 28,
                  fontWeight: 900,
                  letterSpacing: "0.04em",
                  textTransform: "uppercase",
                  boxShadow: mcTheme.bannerShadow,
                }}
              >
                {bannerText}
              </div>
            </div>
          ) : null}

          {detail.length > 0 ? (
            <div style={{ fontSize: 26, lineHeight: "34px", fontWeight: 600, color: "#cbd5e1" }}>
              {detail.map((line, idx) => (
                <div key={idx}>{line}</div>
              ))}
            </div>
          ) : null}
        </div>

        <div
          data-thumbnail-zone="right-hero"
          style={{
            width: "44%",
            backgroundColor: "rgba(15, 23, 42, 0.92)",
            border: `2px solid ${heroBorder}`,
            borderRadius: 24,
            padding: "38px 32px",
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            gap: 18,
            boxShadow: "0 24px 56px rgba(0, 0, 0, 0.62)",
            transform: "rotate(2deg)",
          }}
        >
          <div style={{ fontSize: 19, color: mcTheme.kickerColor, textTransform: "uppercase", letterSpacing: "0.08em", fontWeight: 800, textAlign: "center" }}>
            {rightCap}
          </div>
          <div
            style={{
              fontFamily: jetBrainsFontFamily,
              fontSize: 44,
              fontWeight: 800,
              color: "#94a3b8",
              textDecoration: "line-through",
              textDecorationColor: "#ef4444",
              textDecorationThickness: 4,
            }}
          >
            {beforeVal}
          </div>
          <div
            style={{
              fontFamily: jetBrainsFontFamily,
              fontSize: afterVal.length > 8 ? 64 : 84,
              lineHeight: 1,
              fontWeight: 900,
              color: heroColor,
              letterSpacing: "-0.03em",
              whiteSpace: "nowrap",
            }}
          >
            {afterVal}
          </div>
          {deltaVal ? (
            <div
              style={{
                backgroundColor: isWarning ? "rgba(239, 68, 68, 0.16)" : mcTheme.heroFill,
                color: isWarning ? "#fca5a5" : mcTheme.heroValueColor,
                border: `1px solid ${heroBorder}`,
                padding: "8px 22px",
                borderRadius: 999,
                fontSize: 24,
                fontWeight: 800,
                textTransform: "uppercase",
              }}
            >
              {deltaVal}
            </div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
