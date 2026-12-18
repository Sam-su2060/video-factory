import React from "react";
import { AbsoluteFill } from "remotion";
import type { VideoTheme } from "../theme/videoThemes";

// Static texture stays locked to the canvas while the camera follows the subject.
export const ExplainerBackdrop: React.FC<{theme: VideoTheme; design?: string}> = ({theme, design}) => (
  <AbsoluteFill data-palette-surface="dark" data-bg-design={design} style={{
    background: `radial-gradient(ellipse at 19% 38%, ${theme.accent}18, transparent 54%),
      radial-gradient(ellipse at 92% 78%, #9973ff12, transparent 48%),
      linear-gradient(112deg, #06090c, #090b10 65%, #08090d)`,
  }}>
    <AbsoluteFill style={{
      backgroundImage: "linear-gradient(#b2d8e009 1px, transparent 1px),linear-gradient(90deg,#b2d8e009 1px,transparent 1px)",
      backgroundSize: design === "systems_blueprint" ? "64px 64px" : "88px 88px",
      maskImage: "radial-gradient(ellipse at center, black, transparent 78%)",
      opacity: design === "clean_keynote" ? 0.32 : 0.82,
    }}/>
  </AbsoluteFill>
);
