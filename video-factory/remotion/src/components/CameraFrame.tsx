import React from "react";
import { useCurrentFrame } from "remotion";
import { PRIMARY_VISUAL, SAFE_FRAME } from "../theme/tokens";
import type { CameraMotion } from "../visualBeats";

const clamp = (n: number, low: number, high: number) => Math.min(high, Math.max(low, n));
export const cameraAtFrame = (motion: CameraMotion | undefined, frame: number, duration: number) => {
  const p = clamp(frame / Math.max(1, duration - 1), 0, 1);
  const eased = p * p * (3 - 2 * p);
  const finite = (n: unknown, fallback: number) => typeof n === "number" && Number.isFinite(n) ? n : fallback;
  // Keep the complete panel inside the safe frame. No 1.2x crop of tiny text.
  const start = clamp(finite(motion?.start_scale, 1), 1, 1.04);
  const end = clamp(finite(motion?.end_scale, 1), 1, 1.04);
  const scale = motion?.mode === "steady" ? 1 : start + (end - start) * eased;
  const box = motion?.focus_box;
  const centerX = box ? finite(box.x + box.width / 2, .5) : .5;
  const centerY = box ? finite(box.y + box.height / 2, .5) : .5;
  const panX = Math.max(0, (SAFE_FRAME.width - PRIMARY_VISUAL.width * scale) / 2);
  const panY = Math.max(0, (SAFE_FRAME.height - PRIMARY_VISUAL.height * scale) / 2);
  return { scale, x: clamp((.5 - centerX) * 48 * eased, -panX, panX), y: clamp((.5 - centerY) * 48 * eased, -panY, panY) };
};

export const CameraFrame: React.FC<{ children: React.ReactNode; motion?: CameraMotion; beatStart?: number; duration?: number }> =
({ children, motion, beatStart = 0, duration = 1 }) => {
  const frame = useCurrentFrame();
  const camera = cameraAtFrame(motion, frame - beatStart, duration);
  return <div data-camera-frame style={{ width: SAFE_FRAME.width, height: SAFE_FRAME.height, display: "flex", alignItems: "center", justifyContent: "center" }}>
    <div style={{ width: PRIMARY_VISUAL.width, height: PRIMARY_VISUAL.height, display: "flex", alignItems: "center", justifyContent: "center",
      transform: `translate(${camera.x}px, ${camera.y}px) scale(${camera.scale})`, transformOrigin: "center" }}>{children}</div>
  </div>;
};
