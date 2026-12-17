import React from "react";
import { useCurrentFrame } from "remotion";
import { PRIMARY_VISUAL, SAFE_FRAME } from "../theme/tokens";
import type { CameraMotion } from "../visualBeats";

type CameraPose = { scale: number; x: number; y: number };
export type FrameBounds = { width: number; height: number };

const clamp = (n: number, low: number, high: number) => Math.min(high, Math.max(low, n));
const finite = (n: unknown, fallback: number) => typeof n === "number" && Number.isFinite(n) ? n : fallback;
const clampPan = (offset: number, scale: number, safeDim: number, visualDim: number) => {
  const maxPan = Math.max(0, (safeDim - visualDim * scale) / 2);
  return clamp(offset, -maxPan, maxPan);
};

// Keep the complete panel inside the safe frame. No 1.2x crop of tiny text.
export const cameraEndPose = (
  motion: CameraMotion | undefined,
  safeFrame: FrameBounds = SAFE_FRAME,
  visualFrame: FrameBounds = PRIMARY_VISUAL,
): CameraPose => {
  const steady = motion?.mode === "steady";
  const rawEnd = steady ? finite(motion?.end_scale, finite(motion?.start_scale, 1)) : finite(motion?.end_scale, 1);
  const scale = clamp(rawEnd, 1, 1.04);
  const box = motion?.focus_box;
  const centerX = box ? finite(box.x + box.width / 2, .5) : .5;
  const centerY = box ? finite(box.y + box.height / 2, .5) : .5;
  return {
    scale,
    x: clampPan((.5 - centerX) * 48, scale, safeFrame.width, visualFrame.width),
    y: clampPan((.5 - centerY) * 48, scale, safeFrame.height, visualFrame.height),
  };
};

export const cameraAtFrame = (
  motion: CameraMotion | undefined,
  frame: number,
  duration: number,
  prevMotion?: CameraMotion,
  safeFrame: FrameBounds = SAFE_FRAME,
  visualFrame: FrameBounds = PRIMARY_VISUAL,
): CameraPose => {
  const p = clamp(frame / Math.max(1, duration - 1), 0, 1);
  const eased = p * p * (3 - 2 * p);
  const from = prevMotion
    ? cameraEndPose(prevMotion, safeFrame, visualFrame)
    : {
        scale: motion?.mode === "steady" ? 1 : clamp(finite(motion?.start_scale, 1), 1, 1.04),
        x: 0,
        y: 0,
      };
  const to = cameraEndPose(motion, safeFrame, visualFrame);
  const scale = from.scale + (to.scale - from.scale) * eased;
  return {
    scale,
    x: clampPan(from.x + (to.x - from.x) * eased, scale, safeFrame.width, visualFrame.width),
    y: clampPan(from.y + (to.y - from.y) * eased, scale, safeFrame.height, visualFrame.height),
  };
};

export const CameraFrame: React.FC<{
  children: React.ReactNode;
  motion?: CameraMotion;
  prevMotion?: CameraMotion;
  beatStart?: number;
  duration?: number;
  safeFrame?: FrameBounds;
  visualFrame?: FrameBounds;
}> = ({
  children,
  motion,
  prevMotion,
  beatStart = 0,
  duration = 1,
  safeFrame = SAFE_FRAME,
  visualFrame = PRIMARY_VISUAL,
}) => {
  const frame = useCurrentFrame();
  const camera = cameraAtFrame(motion, frame - beatStart, duration, prevMotion, safeFrame, visualFrame);
  return <div data-camera-frame style={{ width: safeFrame.width, height: safeFrame.height, display: "flex", alignItems: "center", justifyContent: "center" }}>
    <div style={{ width: visualFrame.width, height: visualFrame.height, display: "flex", alignItems: "center", justifyContent: "center",
      transform: `translate(${camera.x}px, ${camera.y}px) scale(${camera.scale})`, transformOrigin: "center" }}>{children}</div>
  </div>;
};
