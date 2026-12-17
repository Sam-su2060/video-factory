import React from "react";
import { AbsoluteFill } from "remotion";
import { resolveDataHeroTheme, safeAsciiChip } from "./themes";
import type { ThumbnailLayoutProps } from "./types";

export const DataHeroThumbnail: React.FC<ThumbnailLayoutProps> = ({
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
  const heroItems = Array.isArray(hero_data?.items) ? hero_data!.items!.slice(0, 3) : [];
  const hasBars = hero_data?.kind === "bars" && heroItems.length >= 2;
  const cardKicker = safeAsciiChip(hero_data?.kicker || "KEY BENCHMARKS", 34).toUpperCase();
  const footerLabel = safeAsciiChip(hero_data?.footer_label, 24);
  const footerValue = safeAsciiChip(hero_data?.footer_value, 24);
  const dataHeadingSize = heading.length === 1 ? 92 : heading.length === 2 ? 80 : 68;
  const dataHeadingLineHeight = heading.length === 1 ? "92px" : heading.length === 2 ? "80px" : "68px";
  const dhTheme = resolveDataHeroTheme(theme_palette, request_category, hero_data?.tone);

  return (
    <AbsoluteFill
      data-topic-thumbnail="hybrid-v1"
      data-thumbnail-layout="data_hero"
      data-thumbnail-theme={String(theme_palette || (hero_data?.tone === "warning" ? "amber-incident" : "editorial-obsidian"))}
      data-thumbnail-banner={bannerText || undefined}
      style={{
        backgroundColor: dhTheme.bgBase,
        backgroundImage: dhTheme.bgGradient,
        color: "#eef2f6",
        fontFamily: dmSansFontFamily,
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage: "radial-gradient(rgba(148, 163, 184, 0.14) 1px, transparent 1px)",
          backgroundSize: "24px 24px",
          opacity: 0.5,
        }}
      />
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
        {/* Left editorial headline zone (strictly 52% max width, never overlaps right card) */}
        <div
          data-thumbnail-zone="left-copy"
          style={{
            width: "52%",
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            gap: 20,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div
              style={{
                width: 58,
                height: 8,
                borderRadius: 999,
                backgroundImage: dhTheme.barTopGradient,
              }}
            />
            {badgeText ? (
              <div
                style={{
                  fontSize: 20,
                  fontWeight: 800,
                  letterSpacing: "0.12em",
                  textTransform: "uppercase",
                  color: "#94a3b8",
                }}
              >
                {badgeText}
              </div>
            ) : null}
          </div>

          <div
            style={{
              fontSize: dataHeadingSize,
              lineHeight: dataHeadingLineHeight,
              fontWeight: 900,
              letterSpacing: -2.4,
              display: "flex",
              flexDirection: "column",
              gap: 6,
            }}
          >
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
                    color: isSerifAccent ? dhTheme.serifColor : "#f8fafc",
                  }}
                >
                  {line}
                </div>
              );
            })}
          </div>

          {bannerText ? (
            <div style={{ display: "flex", alignItems: "center" }}>
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  padding: "12px 26px",
                  borderRadius: 12,
                  backgroundImage: dhTheme.bannerGradient,
                  color: dhTheme.bannerText,
                  fontSize: 32,
                  lineHeight: "36px",
                  fontWeight: 900,
                  letterSpacing: "0.02em",
                  textTransform: "uppercase",
                  boxShadow: dhTheme.bannerShadow,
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
                fontSize: 26,
                lineHeight: "34px",
                fontWeight: 600,
                color: "#cbd5e1",
              }}
            >
              {detail.map((line, index) => (
                <div key={index}>{line}</div>
              ))}
            </div>
          ) : null}
        </div>

        {/* Right vector data hero card (strictly 44% width) */}
        <div
          data-thumbnail-zone="right-hero"
          style={{
            width: "44%",
            borderRadius: 22,
            padding: "28px 30px",
            boxSizing: "border-box",
            backgroundColor: "rgba(15, 23, 42, 0.90)",
            border: "1px solid rgba(148, 163, 184, 0.22)",
            boxShadow: "0 24px 60px rgba(0, 0, 0, 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.08)",
            transform: "perspective(900px) rotateY(-4deg)",
            display: "flex",
            flexDirection: "column",
            gap: 18,
          }}
        >
          <div
            style={{
              fontSize: 18,
              fontWeight: 800,
              letterSpacing: "0.08em",
              textTransform: "uppercase",
              color: dhTheme.kickerColor,
            }}
          >
            {cardKicker}
          </div>

          {hasBars ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              {heroItems.map((item, idx) => {
                const isHero = Boolean(item.highlight || idx === 0);
                const pct = Math.max(20, Math.min(98, Math.round(Number(item.ratio || 0.7) * 100)));
                return (
                  <div key={`${item.label}-${idx}`} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 12 }}>
                      <span
                        style={{
                          fontSize: isHero ? 24 : 21,
                          fontWeight: isHero ? 800 : 700,
                          color: isHero ? "#ffffff" : "#cbd5e1",
                        }}
                      >
                        {safeAsciiChip(item.label, 24)}
                      </span>
                      {item.display_value ? (
                        <span
                          style={{
                            fontFamily: jetBrainsFontFamily,
                            fontSize: isHero ? 23 : 20,
                            fontWeight: 800,
                            color: isHero ? dhTheme.heroValueColor : "#94a3b8",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {safeAsciiChip(item.display_value, 20)}
                        </span>
                      ) : null}
                    </div>
                    <div
                      style={{
                        width: "100%",
                        height: 16,
                        borderRadius: 999,
                        backgroundColor: "rgba(148, 163, 184, 0.16)",
                        overflow: "hidden",
                      }}
                    >
                      <div
                        style={{
                          width: `${pct}%`,
                          height: "100%",
                          borderRadius: 999,
                          backgroundImage: isHero ? dhTheme.barFillGradient : undefined,
                          backgroundColor: isHero ? undefined : idx === 1 ? "#475569" : "#334155",
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              {(heroItems.length > 0
                ? heroItems
                : detail.map((line, i) => ({ label: line, display_value: "", highlight: i === 0 }))
              )
                .slice(0, 3)
                .map((item, idx) => {
                  const isHero = Boolean(item.highlight || idx === 0);
                  return (
                    <div
                      key={`${item.label}-${idx}`}
                      style={{
                        padding: "14px 16px",
                        borderRadius: 14,
                        backgroundColor: isHero ? dhTheme.heroFill : "rgba(255, 255, 255, 0.04)",
                        border: isHero ? `1px solid ${dhTheme.heroBorder}` : "1px solid rgba(148, 163, 184, 0.16)",
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: 12,
                      }}
                    >
                      <span style={{ fontSize: 22, fontWeight: 700, color: isHero ? "#ffffff" : "#cbd5e1" }}>
                        {safeAsciiChip(item.label, 38)}
                      </span>
                      {item.display_value ? (
                        <span
                          style={{
                            fontFamily: jetBrainsFontFamily,
                            fontSize: 20,
                            fontWeight: 800,
                            color: isHero ? dhTheme.heroValueColor : "#94a3b8",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {safeAsciiChip(item.display_value, 18)}
                        </span>
                      ) : null}
                    </div>
                  );
                })}
            </div>
          )}

          {footerValue ? (
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 14,
                paddingTop: 14,
                borderTop: "1px solid rgba(148, 163, 184, 0.18)",
                fontSize: 18,
                color: "#94a3b8",
              }}
            >
              <span style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                {footerLabel || "Scoreboard"}
              </span>
              <strong style={{ color: dhTheme.heroValueColor, fontFamily: jetBrainsFontFamily, fontSize: 20, whiteSpace: "nowrap", flexShrink: 0 }}>
                {footerValue}
              </strong>
            </div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
