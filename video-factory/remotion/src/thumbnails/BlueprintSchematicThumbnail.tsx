import React from "react";
import { AbsoluteFill } from "remotion";
import { resolveDataHeroTheme, safeAsciiChip } from "./themes";
import type { ThumbnailLayoutProps } from "./types";

export const BlueprintSchematicThumbnail: React.FC<ThumbnailLayoutProps> = ({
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
  const bpTheme = resolveDataHeroTheme(theme_palette, request_category, hero_data?.tone);
  const rawNodes = Array.isArray(hero_data?.schematic_nodes) ? hero_data!.schematic_nodes!.slice(0, 4) : [];
  const fallbackNodes = (hero_data?.spec_pills || detail)
    .slice(0, 3)
    .map((lbl, idx) => ({ label: safeAsciiChip(lbl, 22), kind: idx === 0 ? "ingest" : "stage" }));
  const nodes = (rawNodes.length >= 2 ? rawNodes : fallbackNodes).slice(0, 4);
  const edges = Array.isArray(hero_data?.schematic_edges) ? hero_data!.schematic_edges! : [];
  const bpHeadingSize = heading.length === 1 ? 88 : heading.length === 2 ? 76 : 64;
  const bpHeadingLineHeight = heading.length === 1 ? "90px" : heading.length === 2 ? "78px" : "68px";

  return (
    <AbsoluteFill
      data-topic-thumbnail="hybrid-v1"
      data-thumbnail-layout="blueprint_schematic"
      data-thumbnail-theme={String(theme_palette || "midnight-cyan")}
      data-thumbnail-banner={bannerText || undefined}
      style={{
        backgroundColor: bpTheme.bgBase,
        backgroundImage: bpTheme.bgGradient,
        color: "#f8fafc",
        fontFamily: dmSansFontFamily,
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage:
            "linear-gradient(rgba(148, 163, 184, 0.08) 1px, transparent 1px), " +
            "linear-gradient(90deg, rgba(148, 163, 184, 0.08) 1px, transparent 1px)",
          backgroundSize: "36px 36px",
        }}
      />
      <div
        style={{
          position: "relative",
          zIndex: 4,
          width: "100%",
          height: "100%",
          padding: "52px 60px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 40,
        }}
      >
        <div data-thumbnail-zone="left-copy" style={{ width: "48%", display: "flex", flexDirection: "column", gap: 18 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div
              style={{
                padding: "6px 12px",
                borderRadius: 8,
                border: `1px solid ${bpTheme.heroBorder}`,
                backgroundColor: bpTheme.heroFill,
                fontFamily: jetBrainsFontFamily,
                fontSize: 16,
                fontWeight: 800,
                letterSpacing: "0.08em",
                color: bpTheme.kickerColor,
                textTransform: "uppercase",
              }}
            >
              ARCHITECTURE SPEC
            </div>
            {badgeText ? (
              <span style={{ fontSize: 18, fontWeight: 700, letterSpacing: "0.1em", textTransform: "uppercase", color: "#94a3b8" }}>
                {badgeText}
              </span>
            ) : null}
          </div>

          <div
            style={{
              fontSize: bpHeadingSize,
              lineHeight: bpHeadingLineHeight,
              fontWeight: 900,
              letterSpacing: -2.2,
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
                    letterSpacing: isSerif ? -0.8 : -2.2,
                    color: isSerif ? bpTheme.serifColor : "#f8fafc",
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
                  padding: "10px 22px",
                  borderRadius: 10,
                  backgroundImage: bpTheme.bannerGradient,
                  color: bpTheme.bannerText,
                  fontSize: 28,
                  fontWeight: 900,
                  textTransform: "uppercase",
                  boxShadow: bpTheme.bannerShadow,
                }}
              >
                {bannerText}
              </div>
            </div>
          ) : null}

          {detail.length > 0 ? (
            <div style={{ fontSize: 24, lineHeight: "32px", fontWeight: 600, color: "#cbd5e1" }}>
              {detail.map((line, idx) => (
                <div key={idx}>{line}</div>
              ))}
            </div>
          ) : null}
        </div>

        <div
          data-thumbnail-zone="right-hero"
          style={{
            width: "48%",
            borderRadius: 22,
            padding: "26px 28px",
            boxSizing: "border-box",
            backgroundColor: "rgba(9, 14, 28, 0.90)",
            border: `1.5px solid ${bpTheme.heroBorder}`,
            boxShadow: "0 24px 60px rgba(0, 0, 0, 0.55)",
            display: "flex",
            flexDirection: "column",
            gap: 12,
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", borderBottom: "1px solid rgba(148, 163, 184, 0.18)", paddingBottom: 10 }}>
            <span style={{ fontFamily: jetBrainsFontFamily, fontSize: 16, fontWeight: 800, color: bpTheme.kickerColor, letterSpacing: "0.08em", textTransform: "uppercase" }}>
              {safeAsciiChip(hero_data?.schematic_title || "SYSTEM PIPELINE", 28)}
            </span>
            <span style={{ fontFamily: jetBrainsFontFamily, fontSize: 14, color: "#94a3b8" }}>
              {nodes.length} STAGES
            </span>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {nodes.map((node, idx) => {
              const isLast = idx === nodes.length - 1;
              const matchedEdge = edges.find((e) => Number(e.from_idx) === idx);
              return (
                <React.Fragment key={`${node.label}-${idx}`}>
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 12,
                      padding: "13px 16px",
                      borderRadius: 14,
                      backgroundColor: idx === 1 || isLast ? bpTheme.heroFill : "rgba(255, 255, 255, 0.04)",
                      border: idx === 1 || isLast ? `1.5px solid ${bpTheme.heroBorder}` : "1px solid rgba(148, 163, 184, 0.20)",
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                      <span
                        style={{
                          fontFamily: jetBrainsFontFamily,
                          fontSize: 16,
                          fontWeight: 800,
                          padding: "4px 9px",
                          borderRadius: 8,
                          backgroundColor: bpTheme.bgBase,
                          color: bpTheme.heroValueColor,
                          border: `1px solid ${bpTheme.heroBorder}`,
                        }}
                      >
                        0{idx + 1}
                      </span>
                      <span style={{ fontSize: 22, fontWeight: 700, color: "#f8fafc" }}>
                        {safeAsciiChip(node.label, 24)}
                      </span>
                    </div>
                    {node.kind ? (
                      <span style={{ fontFamily: jetBrainsFontFamily, fontSize: 14, fontWeight: 700, textTransform: "uppercase", color: "#94a3b8" }}>
                        {safeAsciiChip(node.kind, 12)}
                      </span>
                    ) : null}
                  </div>
                  {!isLast ? (
                    <div style={{ display: "flex", alignItems: "center", gap: 10, paddingLeft: 24 }}>
                      <span style={{ fontSize: 18, fontWeight: 900, color: bpTheme.kickerColor }}>↓</span>
                      {matchedEdge?.label ? (
                        <span style={{ fontFamily: jetBrainsFontFamily, fontSize: 14, color: "#94a3b8" }}>
                          {safeAsciiChip(matchedEdge.label, 22)}
                        </span>
                      ) : null}
                    </div>
                  ) : null}
                </React.Fragment>
              );
            })}
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
