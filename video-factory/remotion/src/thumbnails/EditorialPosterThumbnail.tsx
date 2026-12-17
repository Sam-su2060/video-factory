import React from "react";
import { AbsoluteFill } from "remotion";
import { resolveDataHeroTheme, safeAsciiChip } from "./themes";
import type { ThumbnailLayoutProps } from "./types";

export const EditorialPosterThumbnail: React.FC<ThumbnailLayoutProps> = ({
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
  const pal = String(theme_palette || "").trim().toLowerCase();
  const isLightPaper = pal === "editorial-contrast" || pal === "studio-cobalt" || pal === "teal-frost" || pal === "midnight-cyan";
  const edTheme = resolveDataHeroTheme(theme_palette, request_category, hero_data?.tone);
  const paperBg = isLightPaper ? "#f5f2ea" : edTheme.bgBase;
  const paperInk = isLightPaper ? "#0f172a" : "#f8fafc";
  const paperMuted = isLightPaper ? "#475569" : "#cbd5e1";
  const paperRule = isLightPaper ? "rgba(15, 23, 42, 0.16)" : "rgba(148, 163, 184, 0.22)";
  const accentColor = isLightPaper ? (pal === "teal-frost" ? "#0f766e" : "#1d4ed8") : edTheme.serifColor;
  const quoteText = safeAsciiChip(hero_data?.editorial_quote || "", 120);
  const quoteSource = safeAsciiChip(hero_data?.editorial_source || badgeText || "FIELD REPORT", 36);
  const pills = (hero_data?.spec_pills?.length ? hero_data.spec_pills : hero_data?.items?.map((i) => i.label) || detail)
    .slice(0, 3)
    .map((s) => safeAsciiChip(s, 30))
    .filter(Boolean);
  const epHeadingSize = heading.length === 1 ? 104 : heading.length === 2 ? 90 : 76;
  const epHeadingLineHeight = heading.length === 1 ? "106px" : heading.length === 2 ? "92px" : "80px";

  return (
    <AbsoluteFill
      data-topic-thumbnail="hybrid-v1"
      data-thumbnail-layout="editorial_poster"
      data-thumbnail-theme={pal || "editorial-contrast"}
      data-poster-paper={isLightPaper ? "light" : "dark"}
      data-thumbnail-banner={bannerText || undefined}
      style={{
        backgroundColor: paperBg,
        backgroundImage: isLightPaper
          ? "radial-gradient(circle at 86% 14%, rgba(37, 99, 235, 0.08) 0%, transparent 44%)"
          : edTheme.bgGradient,
        color: paperInk,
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
          padding: "46px 68px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
        }}
      >
        {/* Broadsheet Masthead */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            borderBottom: `2px solid ${paperRule}`,
            paddingBottom: 14,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div style={{ width: 40, height: 6, borderRadius: 999, backgroundColor: accentColor }} />
            <span style={{ fontFamily: jetBrainsFontFamily, fontSize: 18, fontWeight: 800, letterSpacing: "0.14em", textTransform: "uppercase", color: paperMuted }}>
              {badgeText || "SPECIAL REPORT"}
            </span>
          </div>
          <span style={{ fontFamily: jetBrainsFontFamily, fontSize: 17, fontWeight: 800, letterSpacing: "0.1em", textTransform: "uppercase", color: accentColor }}>
            {safeAsciiChip(hero_data?.kicker || "ANALYSIS", 28)}
          </span>
        </div>

        {/* Center Typographic Headline & Banner */}
        <div data-thumbnail-zone="left-copy" style={{ display: "flex", flexDirection: "column", gap: 18, maxWidth: 1120 }}>
          <div
            style={{
              fontSize: epHeadingSize,
              lineHeight: epHeadingLineHeight,
              fontWeight: 900,
              letterSpacing: -2.6,
              display: "flex",
              flexDirection: "column",
              gap: 4,
            }}
          >
            {heading.map((line, index) => {
              const isSerif = heading.length > 1 && index === heading.length - 1;
              return (
                <div
                  key={index}
                  style={{
                    fontFamily: isSerif ? editorialSerifFontFamily : dmSansFontFamily,
                    fontStyle: isSerif ? "italic" : "normal",
                    fontWeight: isSerif ? 400 : 900,
                    letterSpacing: isSerif ? -1.0 : -2.6,
                    color: isSerif ? accentColor : paperInk,
                  }}
                >
                  {line}
                </div>
              );
            })}
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 20, flexWrap: "wrap" }}>
            {bannerText ? (
              <div
                style={{
                  padding: "11px 24px",
                  borderRadius: 10,
                  backgroundImage: edTheme.bannerGradient,
                  color: edTheme.bannerText,
                  fontSize: 30,
                  fontWeight: 900,
                  letterSpacing: "0.03em",
                  textTransform: "uppercase",
                  boxShadow: edTheme.bannerShadow,
                }}
              >
                {bannerText}
              </div>
            ) : null}
            {detail.length > 0 ? (
              <div style={{ fontSize: 27, lineHeight: "34px", fontWeight: 600, color: paperMuted }}>
                {detail.join(" ")}
              </div>
            ) : null}
          </div>
        </div>

        {/* Bottom Editorial Excerpt / 3-Column Spec Dock */}
        <div
          data-thumbnail-zone="right-hero"
          style={{
            borderTop: `2px solid ${paperRule}`,
            paddingTop: 18,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 24,
          }}
        >
          {quoteText ? (
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 24, width: "100%" }}>
              <div style={{ fontFamily: editorialSerifFontFamily, fontStyle: "italic", fontSize: 30, lineHeight: "36px", color: paperInk, flex: 1 }}>
                "{quoteText}"
              </div>
              <div style={{ fontFamily: jetBrainsFontFamily, fontSize: 16, fontWeight: 800, color: accentColor, textTransform: "uppercase", whiteSpace: "nowrap" }}>
                — {quoteSource}
              </div>
            </div>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: `repeat(${Math.max(1, pills.length)}, 1fr)`, gap: 18, width: "100%" }}>
              {pills.map((pill, idx) => (
                <div
                  key={`${pill}-${idx}`}
                  style={{
                    padding: "12px 18px",
                    borderRadius: 12,
                    backgroundColor: isLightPaper ? "rgba(15, 23, 42, 0.05)" : "rgba(255, 255, 255, 0.05)",
                    borderLeft: `4px solid ${accentColor}`,
                    fontSize: 22,
                    fontWeight: 700,
                    color: paperInk,
                  }}
                >
                  {pill}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </AbsoluteFill>
  );
};
