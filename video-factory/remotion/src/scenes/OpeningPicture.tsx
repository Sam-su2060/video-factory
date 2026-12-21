import React from "react";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame } from "remotion";

// The picture is an attention grab, not a scene: it flashes for about a second so
// it does not sit over the first narration (operator decision 2026-12-21).
const LONGEST = 36;
const SHORTEST = 24;
const FADE = 8;

/** Frames the picture stays: until just before the first on-screen entry is named, 0.8 to 1.2 seconds at 30 fps. */
export const openingFrames = (firstCueFrame?: number) =>
  Math.max(SHORTEST, Math.min(LONGEST, (firstCueFrame ?? LONGEST + 6) - 6));

// The thumbnail's own picture opens the video with a slow push-in, then dissolves into the first scene.
// A portrait frame shows a tall crop around the subject over a blurred copy of the whole picture.
export const OpeningPicture: React.FC<{ src: string; frames: number; portrait?: boolean; focus?: string }> = ({ src, frames, portrait = false, focus }) => {
  const frame = useCurrentFrame();
  if (frame >= frames) return null;
  const opacity = interpolate(frame, [frames - FADE, frames], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const scale = 1.02 + 0.06 * frame / frames;
  const image = staticFile(src);
  return (
    <AbsoluteFill data-opening-picture="true" style={{ opacity, zIndex: 60, background: "#05070c" }}>
      {portrait ? (
        <>
          <Img src={image} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover",
            filter: "blur(36px) brightness(.55)", transform: "scale(1.15)" }} />
          <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
            <Img src={image} style={{ width: "100%", height: 1180, objectFit: "cover",
              objectPosition: focus === "center" ? "50% 50%" : "72% 50%",
              transform: `scale(${scale})`, boxShadow: "0 30px 80px rgba(0,0,0,.55)" }} />
          </AbsoluteFill>
        </>
      ) : (
        <Img src={image} style={{ width: "100%", height: "100%", objectFit: "cover", transform: `scale(${scale})` }} />
      )}
    </AbsoluteFill>
  );
};
