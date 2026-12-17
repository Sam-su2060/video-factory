import type { DataHeroThemeStyle, FramePreset } from "./types";

export const DATA_HERO_THEMES: Record<string, DataHeroThemeStyle> = {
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

export function resolveDataHeroTheme(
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

export const FRAME_PRESETS: Record<string, FramePreset> = {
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

export const safeStaticImage = (raw?: string): string => {
  const cleaned = String(raw || "").trim().replace(/^\/+/, "");
  if (!cleaned || cleaned.includes("..") || /^[a-z]+:/i.test(cleaned)) {
    return "";
  }
  return cleaned;
};

export const safeEyebrow = (raw?: string): string => {
  const cleaned = String(raw || "")
    .replace(/[^\x20-\x7e]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned.slice(0, 32);
};

export const safeAsciiChip = (raw?: string, maxLen = 24): string => {
  const cleaned = String(raw || "")
    .replace(/[^\x20-\x7e]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned.slice(0, maxLen);
};
