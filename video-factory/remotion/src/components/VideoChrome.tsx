import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { FONT_SIZE_SECONDARY } from "../theme/tokens";
import { VIDEO_FRAME_COLORS, type DesignSystemName, type VideoTheme } from "../theme/videoThemes";

export const renderDesignHeaderAccessory = (
  designSystem: DesignSystemName | undefined,
  sectionIndex: number,
  totalSections: number,
  accent: string,
  monoFontFamily = "JetBrains Mono, monospace",
): React.ReactNode => {
  if (!designSystem) return null;
  const stepLabel = `${String(sectionIndex + 1).padStart(2, "0")}/${String(Math.max(1, totalSections)).padStart(2, "0")}`;
  if (designSystem === "systems_blueprint") {
    return (
      <div
        data-design-chrome="systems_blueprint"
        style={{
          fontFamily: monoFontFamily,
          fontSize: FONT_SIZE_SECONDARY,
          fontWeight: 700,
          letterSpacing: "0.08em",
          padding: "6px 14px",
          borderRadius: 10,
          border: `1px solid ${accent}66`,
          background: "rgba(15, 23, 42, 0.72)",
          color: accent,
          flexShrink: 0,
        }}
      >
        SYS {stepLabel}
      </div>
    );
  }
  if (designSystem === "benchmark_lab") {
    return (
      <div
        data-design-chrome="benchmark_lab"
        style={{
          fontFamily: monoFontFamily,
          fontSize: FONT_SIZE_SECONDARY,
          fontWeight: 800,
          padding: "6px 16px",
          borderRadius: 999,
          border: "1px solid rgba(148, 163, 184, 0.28)",
          background: "rgba(255, 255, 255, 0.06)",
          color: "#e2e8f0",
          flexShrink: 0,
        }}
      >
        {stepLabel}
      </div>
    );
  }
  if (designSystem === "incident_dossier") {
    return (
      <div
        data-design-chrome="incident_dossier"
        style={{
          fontFamily: monoFontFamily,
          fontSize: FONT_SIZE_SECONDARY,
          fontWeight: 800,
          letterSpacing: "0.08em",
          padding: "6px 14px",
          borderLeft: `4px solid ${accent}`,
          background: "rgba(239, 68, 68, 0.10)",
          color: accent,
          flexShrink: 0,
        }}
      >
        STEP {stepLabel}
      </div>
    );
  }
  if (designSystem === "editorial_magazine") {
    return (
      <div
        data-design-chrome="editorial_magazine"
        style={{
          fontFamily: monoFontFamily,
          fontSize: FONT_SIZE_SECONDARY,
          fontWeight: 600,
          color: "#94a3b8",
          letterSpacing: "0.06em",
          flexShrink: 0,
        }}
      >
        {stepLabel}
      </div>
    );
  }
  return null;
};

export const BottomProgressBar: React.FC<{ totalFrames: number; accent: string }> = ({ totalFrames, accent }) => {
  const frame = useCurrentFrame();
  const progress = interpolate(frame, [0, Math.max(1, totalFrames)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <div
      data-progress-bar
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom: 0,
        height: 4,
        background: "rgba(255, 255, 255, 0.08)",
        zIndex: 120,
      }}
    >
      <div
        style={{
          width: `${progress * 100}%`,
          height: "100%",
          background: `linear-gradient(90deg, #38bdf8, ${accent})`,
          boxShadow: `0 0 14px ${accent}`,
        }}
      />
    </div>
  );
};

export const VideoFrameOverlay: React.FC<{
  frameColor?: string;
  themeAccent: string;
  surfaceMode?: VideoTheme["surfaceMode"];
  designSystem?: DesignSystemName;
}> = ({ frameColor, themeAccent, surfaceMode, designSystem }) => {
  const raw = (frameColor || "").trim().toLowerCase();
  if (raw === "none") {
    return null;
  }
  if (raw === "theme" && (surfaceMode === "light_cards" || surfaceMode === "cobalt_studio" || designSystem === "editorial_magazine" || designSystem === "clean_keynote")) {
    return null;
  }
  const resolvedName = !raw || raw === "default" || raw === "auto" ? "purple" : raw;
  const preset =
    resolvedName === "theme"
      ? {
          border: themeAccent,
          glow: `${themeAccent}88`,
          innerGlow: `${themeAccent}33`,
          hairline: "rgba(255, 255, 255, 0.22)",
        }
      : VIDEO_FRAME_COLORS[resolvedName] || VIDEO_FRAME_COLORS.purple;
  const tag = resolvedName === "theme" || VIDEO_FRAME_COLORS[resolvedName] ? resolvedName : "purple";
  const automatic = !raw || raw === "default" || raw === "auto";
  const isHairlineBlueprint = automatic || (resolvedName === "theme" && designSystem === "systems_blueprint");

  return (
    <div
      data-video-frame={tag}
      style={{
        position: "absolute",
        inset: 0,
        pointerEvents: "none",
        zIndex: 115,
        opacity: automatic ? 0.16 : 1,
      }}
    >
      <div
        style={{
          position: "absolute",
          top: 10,
          left: 10,
          right: 10,
          bottom: 12,
          borderRadius: isHairlineBlueprint ? 12 : 18,
          border: `${isHairlineBlueprint ? 1.5 : 3}px solid ${preset.border}`,
          boxShadow: isHairlineBlueprint ? "none" : `0 0 20px ${preset.glow}, inset 0 0 16px ${preset.innerGlow}`,
        }}
      />
      <div
        style={{
          position: "absolute",
          top: 15,
          left: 15,
          right: 15,
          bottom: 17,
          borderRadius: isHairlineBlueprint ? 8 : 14,
          border: `1px solid ${preset.hairline}`,
        }}
      />
    </div>
  );
};
