import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import { dmSansFontFamily, editorialSerifFontFamily, jetBrainsFontFamily } from "../fonts";
import { thumbnailLines } from "./ThumbnailStill";

export type TopicThumbnailLayout =
  | "data_hero"
  | "metric_contrast"
  | "blueprint_schematic"
  | "editorial_poster"
  | "ai_hybrid"
  | "bold_banner"
  | "split_vs";

export type ThumbnailHeroItem = {
  label: string;
  display_value?: string;
  ratio?: number;
  highlight?: boolean;
};

export type ThumbnailHeroData = {
  kind?: "bars" | "metric_contrast" | "vs" | "points";
  kicker?: string;
  items?: ThumbnailHeroItem[];
  before_label?: string;
  before_value?: string;
  after_label?: string;
  after_value?: string;
  delta_badge?: string;
  tone?: "positive" | "warning" | "neutral";
  footer_label?: string;
  footer_value?: string;
  left_label?: string;
  right_label?: string;
  left_stat?: string;
  right_stat?: string;
  auto_banner?: string;
  schematic_nodes?: Array<{ label: string; kind?: string }>;
  schematic_edges?: Array<{ from_idx: number; to_idx: number; label?: string }>;
  editorial_quote?: string;
  editorial_source?: string;
  spec_pills?: string[];
};

export type TopicThumbnailStillProps = {
  title: string;
  subtitle: string;
  background_image?: string;
  frame_color?: string;
  theme_palette?: string;
  design_system?: string;
  request_category?: string;
  eyebrow?: string;
  layout?: TopicThumbnailLayout;
  banner_text?: string;
  badge_callout?: string;
  left_label?: string;
  right_label?: string;
  hero_data?: ThumbnailHeroData;
};

type DataHeroThemeStyle = {
  bgBase: string;
  bgGradient: string;
  barTopGradient: string;
  serifColor: string;
  bannerGradient: string;
  bannerText: string;
  bannerShadow: string;
  kickerColor: string;
  heroFill: string;
  heroBorder: string;
  heroValueColor: string;
  barFillGradient: string;
};

const DATA_HERO_THEMES: Record<string, DataHeroThemeStyle> = {
  "editorial-obsidian": {
    bgBase: "#070b14",
    bgGradient:
      "radial-gradient(circle at 82% 24%, rgba(16, 185, 129, 0.22) 0%, transparent 48%), " +
      "radial-gradient(circle at 18% 86%, rgba(56, 189, 248, 0.16) 0%, transparent 45%), " +
      "linear-gradient(135deg, #070b14 0%, #0d1424 55%, #09131d 100%)",
    barTopGradient: "linear-gradient(90deg, #34d399, #38bdf8)",
    serifColor: "#fde68a",
    bannerGradient: "linear-gradient(90deg, #059669, #10b981)",
    bannerText: "#022c22",
    bannerShadow: "0 12px 28px rgba(16, 185, 129, 0.35)",
    kickerColor: "#38bdf8",
    heroFill: "rgba(16, 185, 129, 0.12)",
    heroBorder: "rgba(52, 211, 153, 0.42)",
    heroValueColor: "#34d399",
    barFillGradient: "linear-gradient(90deg, #10b981, #38bdf8)",
  },
  "amber-incident": {
    bgBase: "#0b0908",
    bgGradient:
      "radial-gradient(circle at 82% 24%, rgba(245, 158, 11, 0.24) 0%, transparent 48%), " +
      "radial-gradient(circle at 18% 86%, rgba(239, 68, 68, 0.18) 0%, transparent 46%), " +
      "linear-gradient(135deg, #0c0908 0%, #191311 55%, #1c1012 100%)",
    barTopGradient: "linear-gradient(90deg, #f59e0b, #ef4444)",
    serifColor: "#fcd34d",
    bannerGradient: "linear-gradient(90deg, #d97706, #ef4444)",
    bannerText: "#ffffff",
    bannerShadow: "0 12px 28px rgba(239, 68, 68, 0.38)",
    kickerColor: "#fbbf24",
    heroFill: "rgba(239, 68, 68, 0.14)",
    heroBorder: "rgba(248, 113, 113, 0.48)",
    heroValueColor: "#f87171",
    barFillGradient: "linear-gradient(90deg, #f59e0b, #ef4444)",
  },
  "rose-pulse": {
    bgBase: "#0c070c",
    bgGradient:
      "radial-gradient(circle at 82% 24%, rgba(244, 63, 94, 0.24) 0%, transparent 48%), " +
      "radial-gradient(circle at 18% 86%, rgba(168, 85, 247, 0.16) 0%, transparent 46%), " +
      "linear-gradient(135deg, #0c070d 0%, #1a0f1d 55%, #1d0c16 100%)",
    barTopGradient: "linear-gradient(90deg, #f43f5e, #fb7185)",
    serifColor: "#fda4af",
    bannerGradient: "linear-gradient(90deg, #e11d48, #f43f5e)",
    bannerText: "#ffffff",
    bannerShadow: "0 12px 28px rgba(244, 63, 94, 0.38)",
    kickerColor: "#fb7185",
    heroFill: "rgba(244, 63, 94, 0.14)",
    heroBorder: "rgba(251, 113, 133, 0.48)",
    heroValueColor: "#fda4af",
    barFillGradient: "linear-gradient(90deg, #f43f5e, #c084fc)",
  },
  "indigo-violet": {
    bgBase: "#070916",
    bgGradient:
      "radial-gradient(circle at 82% 24%, rgba(129, 140, 248, 0.24) 0%, transparent 48%), " +
      "radial-gradient(circle at 18% 86%, rgba(168, 85, 247, 0.16) 0%, transparent 45%), " +
      "linear-gradient(135deg, #070916 0%, #111530 55%, #15102b 100%)",
    barTopGradient: "linear-gradient(90deg, #818cf8, #c084fc)",
    serifColor: "#e9d5ff",
    bannerGradient: "linear-gradient(90deg, #6366f1, #8b5cf6)",
    bannerText: "#ffffff",
    bannerShadow: "0 12px 28px rgba(99, 102, 241, 0.38)",
    kickerColor: "#a5b4fc",
    heroFill: "rgba(129, 140, 248, 0.14)",
    heroBorder: "rgba(165, 180, 252, 0.45)",
    heroValueColor: "#c4b5fd",
    barFillGradient: "linear-gradient(90deg, #6366f1, #a855f7)",
  },
  "midnight-cyan": {
    bgBase: "#050a16",
    bgGradient:
      "radial-gradient(circle at 82% 24%, rgba(56, 189, 248, 0.22) 0%, transparent 48%), " +
      "radial-gradient(circle at 18% 86%, rgba(59, 130, 246, 0.18) 0%, transparent 45%), " +
      "linear-gradient(135deg, #050a16 0%, #0b1830 55%, #071326 100%)",
    barTopGradient: "linear-gradient(90deg, #38bdf8, #60a5fa)",
    serifColor: "#bae6fd",
    bannerGradient: "linear-gradient(90deg, #0284c7, #38bdf8)",
    bannerText: "#041624",
    bannerShadow: "0 12px 28px rgba(56, 189, 248, 0.36)",
    kickerColor: "#38bdf8",
    heroFill: "rgba(56, 189, 248, 0.13)",
    heroBorder: "rgba(125, 211, 252, 0.44)",
    heroValueColor: "#7dd3fc",
    barFillGradient: "linear-gradient(90deg, #0284c7, #38bdf8)",
  },
  "teal-frost": {
    bgBase: "#060d15",
    bgGradient:
      "radial-gradient(circle at 82% 24%, rgba(34, 211, 238, 0.22) 0%, transparent 48%), " +
      "radial-gradient(circle at 18% 86%, rgba(20, 184, 166, 0.16) 0%, transparent 45%), " +
      "linear-gradient(135deg, #060d15 0%, #0c1f2e 55%, #071822 100%)",
    barTopGradient: "linear-gradient(90deg, #2dd4bf, #22d3ee)",
    serifColor: "#99f6e4",
    bannerGradient: "linear-gradient(90deg, #0d9488, #06b6d4)",
    bannerText: "#031d1f",
    bannerShadow: "0 12px 28px rgba(20, 184, 166, 0.36)",
    kickerColor: "#2dd4bf",
    heroFill: "rgba(45, 212, 191, 0.13)",
    heroBorder: "rgba(94, 234, 212, 0.42)",
    heroValueColor: "#5eead4",
    barFillGradient: "linear-gradient(90deg, #14b8a6, #22d3ee)",
  },
  "emerald-ops": {
    bgBase: "#050d14",
    bgGradient:
      "radial-gradient(circle at 82% 24%, rgba(16, 185, 129, 0.22) 0%, transparent 48%), " +
      "radial-gradient(circle at 18% 86%, rgba(45, 212, 191, 0.14) 0%, transparent 45%), " +
      "linear-gradient(135deg, #050d14 0%, #0a1f28 55%, #06181c 100%)",
    barTopGradient: "linear-gradient(90deg, #10b981, #2dd4bf)",
    serifColor: "#a7f3d0",
    bannerGradient: "linear-gradient(90deg, #059669, #10b981)",
    bannerText: "#022c22",
    bannerShadow: "0 12px 28px rgba(16, 185, 129, 0.36)",
    kickerColor: "#34d399",
    heroFill: "rgba(16, 185, 129, 0.13)",
    heroBorder: "rgba(52, 211, 153, 0.44)",
    heroValueColor: "#34d399",
    barFillGradient: "linear-gradient(90deg, #059669, #34d399)",
  },
  "purple-neon": {
    bgBase: "#080716",
    bgGradient:
      "radial-gradient(circle at 82% 24%, rgba(168, 85, 247, 0.24) 0%, transparent 48%), " +
      "radial-gradient(circle at 18% 86%, rgba(236, 72, 153, 0.14) 0%, transparent 45%), " +
      "linear-gradient(135deg, #080716 0%, #16112e 55%, #120b24 100%)",
    barTopGradient: "linear-gradient(90deg, #a855f7, #ec4899)",
    serifColor: "#f5d0fe",
    bannerGradient: "linear-gradient(90deg, #9333ea, #c084fc)",
    bannerText: "#ffffff",
    bannerShadow: "0 12px 28px rgba(168, 85, 247, 0.38)",
    kickerColor: "#c084fc",
    heroFill: "rgba(168, 85, 247, 0.14)",
    heroBorder: "rgba(192, 132, 252, 0.45)",
    heroValueColor: "#d8b4fe",
    barFillGradient: "linear-gradient(90deg, #9333ea, #22d3ee)",
  },
  "editorial-contrast": {
    bgBase: "#0d0d10",
    bgGradient:
      "radial-gradient(circle at 82% 24%, rgba(37, 99, 235, 0.24) 0%, transparent 48%), " +
      "radial-gradient(circle at 18% 86%, rgba(245, 158, 11, 0.18) 0%, transparent 45%), " +
      "linear-gradient(135deg, #0d0d10 0%, #161822 55%, #111520 100%)",
    barTopGradient: "linear-gradient(90deg, #3b82f6, #fbbf24)",
    serifColor: "#fbbf24",
    bannerGradient: "linear-gradient(90deg, #2563eb, #3b82f6)",
    bannerText: "#ffffff",
    bannerShadow: "0 12px 28px rgba(37, 99, 235, 0.38)",
    kickerColor: "#60a5fa",
    heroFill: "rgba(37, 99, 235, 0.14)",
    heroBorder: "rgba(96, 165, 250, 0.45)",
    heroValueColor: "#93c5fd",
    barFillGradient: "linear-gradient(90deg, #2563eb, #fbbf24)",
  },
  "studio-cobalt": {
    bgBase: "#14379e",
    bgGradient:
      "radial-gradient(circle at 80% 24%, rgba(147, 197, 253, 0.30) 0%, transparent 50%), " +
      "radial-gradient(circle at 18% 84%, rgba(16, 185, 129, 0.20) 0%, transparent 46%), " +
      "linear-gradient(135deg, #123396 0%, #1e4ed8 55%, #1b44be 100%)",
    barTopGradient: "linear-gradient(90deg, #34d399, #fde68a)",
    serifColor: "#fde68a",
    bannerGradient: "linear-gradient(90deg, #059669, #10b981)",
    bannerText: "#022c22",
    bannerShadow: "0 12px 28px rgba(16, 185, 129, 0.35)",
    kickerColor: "#93c5fd",
    heroFill: "rgba(16, 185, 129, 0.16)",
    heroBorder: "rgba(110, 231, 183, 0.50)",
    heroValueColor: "#6ee7b7",
    barFillGradient: "linear-gradient(90deg, #10b981, #93c5fd)",
  },
};

function resolveDataHeroTheme(
  themePalette?: string,
  requestCategory?: string,
  heroTone?: string,
): DataHeroThemeStyle {
  const pal = String(themePalette || "").trim().toLowerCase();
  const cat = String(requestCategory || "").trim().toLowerCase();
  const tone = String(heroTone || "").trim().toLowerCase();
  if (pal && DATA_HERO_THEMES[pal]) {
    if (tone === "warning" && pal !== "amber-incident" && pal !== "rose-pulse") {
      return {
        ...DATA_HERO_THEMES[pal],
        bannerGradient: DATA_HERO_THEMES["amber-incident"].bannerGradient,
        bannerText: "#ffffff",
        bannerShadow: DATA_HERO_THEMES["amber-incident"].bannerShadow,
        heroFill: DATA_HERO_THEMES["amber-incident"].heroFill,
        heroBorder: DATA_HERO_THEMES["amber-incident"].heroBorder,
        heroValueColor: DATA_HERO_THEMES["amber-incident"].heroValueColor,
      };
    }
    return DATA_HERO_THEMES[pal];
  }
  if (cat === "incident_analysis" || tone === "warning") {
    return DATA_HERO_THEMES["amber-incident"];
  }
  return DATA_HERO_THEMES["editorial-obsidian"];
}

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
  theme_palette,
  request_category,
  eyebrow,
  layout,
  banner_text,
  badge_callout,
  left_label,
  right_label,
  hero_data,
}) => {
  const heading = thumbnailLines(title, 16, 3, true);
  const detail = thumbnailLines(subtitle, 32, 2);
  const headingSize = heading.length === 1 ? 86 : heading.length === 2 ? 74 : 64;
  const headingLineHeight = heading.length === 1 ? "94px" : heading.length === 2 ? "82px" : "72px";

  const rawFrame = String(frame_color || "").trim().toLowerCase();
  const showFrame = rawFrame !== "none";
  const frameKey = FRAME_PRESETS[rawFrame] ? rawFrame : "purple";
  const palette = FRAME_PRESETS[frameKey];
  const bgAsset = safeStaticImage(background_image);
  const badgeText = safeEyebrow(eyebrow);
  const effectiveLayout: TopicThumbnailLayout =
    layout === "data_hero" ||
    layout === "metric_contrast" ||
    layout === "blueprint_schematic" ||
    layout === "editorial_poster" ||
    layout === "bold_banner" ||
    layout === "split_vs"
      ? layout
      : "ai_hybrid";
  const bannerText = safeAsciiChip(banner_text || hero_data?.auto_banner, 24).toUpperCase();
  const calloutText = safeAsciiChip(badge_callout, 20).toUpperCase();
  const vsLeft = safeAsciiChip(left_label || hero_data?.left_label, 18).toUpperCase() || "CONTENDER A";
  const vsRight = safeAsciiChip(right_label || hero_data?.right_label, 18).toUpperCase() || "CONTENDER B";

  if (effectiveLayout === "data_hero") {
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
  }

  if (effectiveLayout === "metric_contrast") {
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
  }

  if (effectiveLayout === "blueprint_schematic") {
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
                {safeAsciiChip(hero_data?.kicker || "SYSTEM PIPELINE", 28)}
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
  }

  if (effectiveLayout === "editorial_poster") {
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
  }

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
