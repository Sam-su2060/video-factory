import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { EditorialHeadline, stripEditorialMarkup } from "../components/EditorialHeadline";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import type { VisualBeat } from "../visualBeats";

export type ChapterStingerData = {
  chapter_number?: string;
  chapter_title: string;
  kicker?: string;
  surface?: "cream" | "accent" | "dark";
};

export const ChapterStinger: React.FC<{
  stinger: ChapterStingerData;
  accent: string;
  creamBg?: string;
  sectionIndex?: number;
  totalSections?: number;
  beat?: VisualBeat;
  compact?: boolean;
  sansFontFamily?: string;
  serifFontFamily?: string;
  monoFontFamily?: string;
}> = ({
  stinger,
  accent,
  creamBg = "#f5f2ea",
  sectionIndex = 0,
  totalSections = 5,
  beat,
  compact = false,
  sansFontFamily = "DM Sans, sans-serif",
  serifFontFamily = "Instrument Serif, Georgia, serif",
  monoFontFamily = "monospace",
}) => {
  const frame = useCurrentFrame();
  const enter = interpolate(frame, [0, 12], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

  requireTextDensity(stripEditorialMarkup(stinger.chapter_title), compact ? 800 : 1380, compact ? 52 : 68, compact ? 3 : 2);
  if (stinger.kicker) {
    requireTextDensity(stinger.kicker, compact ? 780 : 1320, compact ? FONT_SIZE_SECONDARY : 30, compact ? 3 : 2);
  }

  const surface = stinger.surface || "cream";
  const bg =
    surface === "cream"
      ? creamBg
      : surface === "accent"
        ? accent
        : "linear-gradient(135deg, #090d16 0%, #141b2d 100%)";
  const ink = surface === "cream" ? "#0f172a" : "#ffffff";
  const mutedInk = surface === "cream" ? "#475569" : "rgba(255, 255, 255, 0.80)";
  const badgeColor = surface === "accent" ? "#ffffff" : accent;
  const chapterTag = (stinger.chapter_number || `0${sectionIndex + 1}`).trim();
  const dotsCount = Math.max(1, Math.min(10, totalSections));
  const focusIdx = beat?.focal_target?.focus_index;

  return (
    <div
      data-scene="chapter-stinger"
      data-stinger-surface={surface}
      data-focused={focusIdx !== undefined ? String(focusIdx) : "0"}
      data-revealed="true"
      style={{
        width: "100%",
        maxWidth: compact ? 880 : 1560,
        minHeight: compact ? 360 : 460,
        borderRadius: 28,
        padding: compact ? "38px 30px" : "56px 64px",
        background: bg,
        border: surface === "cream" ? "1px solid rgba(15, 23, 42, 0.10)" : "1px solid rgba(255, 255, 255, 0.16)",
        boxShadow: "0 28px 70px rgba(0, 0, 0, 0.34)",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        gap: 24,
        opacity: enter,
        transform: `translateY(${interpolate(enter, [0, 1], [18, 0])}px)`,
        boxSizing: "border-box",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div
          style={{
            padding: "8px 18px",
            borderRadius: 999,
            background: surface === "cream" ? "rgba(15, 23, 42, 0.08)" : "rgba(255, 255, 255, 0.14)",
            color: badgeColor,
            fontSize: FONT_SIZE_SECONDARY,
            fontWeight: 900,
            fontFamily: monoFontFamily,
            letterSpacing: "0.08em",
          }}
        >
          CHAPTER {chapterTag}
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          {Array.from({ length: dotsCount }).map((_, idx) => (
            <div
              key={idx}
              style={{
                width: idx === sectionIndex ? 26 : 10,
                height: 10,
                borderRadius: 999,
                background: idx === sectionIndex ? badgeColor : surface === "cream" ? "#cbd5e1" : "rgba(255, 255, 255, 0.25)",
              }}
            />
          ))}
        </div>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div
          style={{
            fontSize: compact ? 52 : 76,
            lineHeight: 1.06,
            letterSpacing: -1.8,
            fontWeight: 800,
            color: ink,
          }}
        >
          <EditorialHeadline
            text={stinger.chapter_title}
            sansFontFamily={sansFontFamily}
            serifFontFamily={serifFontFamily}
            accentColor={badgeColor}
          />
        </div>
        {stinger.kicker ? (
          <div style={{ fontSize: compact ? FONT_SIZE_SECONDARY : 30, fontWeight: 500, color: mutedInk, lineHeight: 1.3 }}>
            {stinger.kicker}
          </div>
        ) : null}
      </div>

      <div style={{ height: 4, width: 120, borderRadius: 999, background: badgeColor }} />
    </div>
  );
};
