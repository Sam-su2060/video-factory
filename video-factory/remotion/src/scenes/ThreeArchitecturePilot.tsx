import React, { useLayoutEffect, useState } from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import type { ThreeElements } from "@react-three/fiber";
import {
  FONT_SIZE_BODY,
  FONT_SIZE_SECONDARY,
  requireTextDensity,
} from "../theme/tokens";
import {
  MotionArchitectureScene,
  type MotionStage,
} from "./MotionArchitectureScene";

// Augment JSX intrinsics with @react-three/fiber elements under React 19 strict TS.
declare module "react" {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace JSX {
    interface IntrinsicElements extends ThreeElements {}
  }
}

export type ThreePilotPose = {
  progress: number;
  activeIndex: number;
  cameraPos: [number, number, number];
  lookAtX: number;
  packetPos: [number, number, number];
};

const clamp = (value: number, min: number, max: number): number =>
  Math.min(max, Math.max(min, value));

function detectBrowserWebGL(): boolean {
  if (typeof document === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      canvas.getContext("webgl2", { failIfMajorPerformanceCaveat: false }) ||
        canvas.getContext("webgl", { failIfMajorPerformanceCaveat: false }) ||
        canvas.getContext("experimental-webgl", { failIfMajorPerformanceCaveat: false }),
    );
  } catch {
    return false;
  }
}

class ThreeErrorBoundary extends React.Component<
  { fallback: React.ReactNode; onError?: () => void; children: React.ReactNode },
  { hasError: boolean }
> {
  constructor(props: { fallback: React.ReactNode; onError?: () => void; children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }
  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }
  componentDidCatch(): void {
    this.props.onError?.();
  }
  render(): React.ReactNode {
    return this.state.hasError ? this.props.fallback : this.props.children;
  }
}

export function computeThreePilotPose(
  frame: number,
  beatStart: number,
  beatDuration: number,
  stageCount: number,
  focusedStageIndex?: number,
  sectionDurationFrames?: number,
): ThreePilotPose {
  const localFrame = Math.max(0, frame - beatStart);
  const beatProgress = clamp(localFrame / Math.max(1, beatDuration - 1), 0, 1);
  const hasLockedFocus =
    focusedStageIndex !== undefined && focusedStageIndex !== null && focusedStageIndex >= 0;
  const sectionProgress =
    sectionDurationFrames !== undefined && sectionDurationFrames > 1
      ? clamp(frame / (sectionDurationFrames - 1), 0, 1)
      : beatProgress;
  const motionProgress = hasLockedFocus && sectionDurationFrames && sectionDurationFrames > 1 ? sectionProgress : beatProgress;
  const count = Math.max(2, Math.min(4, stageCount));
  const span = (count - 1) * 2.5;
  const startX = -span / 2;
  const endX = span / 2;

  const cameraX = interpolate(motionProgress, [0, 1], [-1.45, 1.45]);
  const cameraY = 2.65 + Math.sin(motionProgress * Math.PI) * 0.42;
  const cameraZ = 7.35 - Math.sin(motionProgress * Math.PI) * 0.72;
  const packetX = interpolate(motionProgress, [0, 1], [startX, endX]);
  const packetY = 0.92 + Math.sin(motionProgress * Math.PI * 2) * 0.08;

  return {
    progress: beatProgress,
    activeIndex: hasLockedFocus
      ? Math.min(count - 1, focusedStageIndex!)
      : Math.min(count - 1, Math.floor(beatProgress * count)),
    cameraPos: [cameraX, cameraY, cameraZ],
    lookAtX: cameraX * 0.25,
    packetPos: [packetX, packetY + 0.16, 0.72],
  };
}

const ThreeCameraRig: React.FC<{
  cameraPos: [number, number, number];
  lookAtX: number;
}> = ({ cameraPos, lookAtX }) => {
  const { camera } = useThree();
  useLayoutEffect(() => {
    camera.position.set(cameraPos[0], cameraPos[1], cameraPos[2]);
    camera.lookAt(lookAtX, 0.18, 0);
  }, [camera, cameraPos, lookAtX]);
  return null;
};

const ThreeStageMeshScene: React.FC<{
  items: MotionStage[];
  accent: string;
  pose: ThreePilotPose;
}> = ({ items, accent, pose }) => {
  const count = Math.max(2, items.length);
  const spacing = 2.5;
  const startX = -((count - 1) * spacing) / 2;
  const railLength = (count - 1) * spacing + 0.6;
  const activeX = startX + pose.activeIndex * spacing;

  return (
    <>
      <ThreeCameraRig cameraPos={pose.cameraPos} lookAtX={pose.lookAtX} />
      <ambientLight intensity={1.05} />
      <directionalLight position={[4, 8, 5]} intensity={1.45} color="#f8fafc" />
      <directionalLight position={[-3, 3, 6]} intensity={0.95} color="#cbd5e1" />
      <pointLight position={[activeX, 2.2, 2.2]} intensity={2.6} color={accent} />

      {/* Ground plinth & backbone rail connecting reviewed topology stages */}
      <mesh position={[0, -0.58, 0]}>
        <boxGeometry args={[railLength + 1.8, 0.14, 2.8]} />
        <meshStandardMaterial color="#1e293b" roughness={0.48} metalness={0.28} />
      </mesh>
      <mesh position={[0, 0.02, -0.25]}>
        <boxGeometry args={[railLength, 0.12, 0.18]} />
        <meshStandardMaterial color="#475569" roughness={0.32} metalness={0.55} />
      </mesh>

      {items.map((stage, idx) => {
        const x = startX + idx * spacing;
        const active = idx === pose.activeIndex;
        const lift = active ? 0.28 : 0.08 + Math.sin(pose.progress * Math.PI * 2 + idx) * 0.06;
        const toneColor =
          stage.tone === "control" ? "#38bdf8" : stage.tone === "infra" ? "#a78bfa" : "#10b981";
        return (
          <group key={stage.id} position={[x, lift, 0]} scale={active ? 1.12 : 1.0}>
            <mesh position={[0, 0, 0]}>
              <boxGeometry args={[1.45, 0.88, 1.1]} />
              <meshStandardMaterial
                color={active ? "#334155" : "#1e293b"}
                roughness={0.3}
                metalness={0.42}
              />
            </mesh>
            <mesh position={[0, 0.48, 0]}>
              <boxGeometry args={[1.48, 0.09, 1.13]} />
              <meshStandardMaterial
                color={active ? accent : toneColor}
                emissive={active ? accent : "#000000"}
                emissiveIntensity={active ? 0.55 : 0}
              />
            </mesh>
          </group>
        );
      })}

      {/* Traveling signal sphere synchronized with Remotion frame */}
      <mesh position={pose.packetPos}>
        <sphereGeometry args={[0.2, 24, 24]} />
        <meshStandardMaterial
          color={accent}
          emissive={accent}
          emissiveIntensity={0.8}
          roughness={0.2}
        />
      </mesh>
    </>
  );
};

export const ThreeArchitecturePilot: React.FC<{
  stages: MotionStage[];
  accent: string;
  disclosureLabel: string;
  claimStatBadge?: string;
  threePilotEnabled?: boolean;
  beatStart?: number;
  beatDuration?: number;
  focusedStageIndex?: number;
  sectionDurationFrames?: number;
}> = ({
  stages,
  accent,
  disclosureLabel,
  claimStatBadge,
  threePilotEnabled = false,
  beatStart = 0,
  beatDuration = 120,
  focusedStageIndex,
  sectionDurationFrames,
}) => {
  const frame = useCurrentFrame();
  const [webglFailed, setWebglFailed] = useState(false);
  const items = stages.slice(0, 4);
  const isBrowser = typeof document !== "undefined";
  const hasWebGL = isBrowser ? detectBrowserWebGL() && !webglFailed : true;

  // Keep 3D strictly opt-in and degrade safely to 2D if WebGL is unavailable.
  if (!threePilotEnabled || (isBrowser && !hasWebGL)) {
    return (
      <MotionArchitectureScene
        variant="motion-request-flow"
        stages={stages}
        accent={accent}
        disclosureLabel={
          !threePilotEnabled ? disclosureLabel : `${disclosureLabel} · 2D fallback (WebGL unavailable)`
        }
        claimStatBadge={claimStatBadge}
        beatStart={beatStart}
        beatDuration={beatDuration}
        focusedStageIndex={focusedStageIndex}
        sectionDurationFrames={sectionDurationFrames}
      />
    );
  }

  const pose = computeThreePilotPose(
    frame,
    beatStart,
    beatDuration,
    items.length,
    focusedStageIndex,
    sectionDurationFrames,
  );
  const activeStage = items[pose.activeIndex] ?? items[0];

  requireTextDensity(disclosureLabel, 900, FONT_SIZE_SECONDARY, 2);
  items.forEach((item) => {
    requireTextDensity(item.label, 680, FONT_SIZE_BODY, 2);
    requireTextDensity(item.role, 680, FONT_SIZE_SECONDARY, 1);
  });

  const canMountCanvas = isBrowser && hasWebGL;
  const fallback2D = (
    <MotionArchitectureScene
      variant="motion-request-flow"
      stages={stages}
      accent={accent}
      disclosureLabel={`${disclosureLabel} · 2D fallback`}
      claimStatBadge={claimStatBadge}
      beatStart={beatStart}
      beatDuration={beatDuration}
      focusedStageIndex={focusedStageIndex}
      sectionDurationFrames={sectionDurationFrames}
    />
  );

  return (
    <div
      data-scene="motion-three-architecture"
      data-three-pilot="true"
      data-three-engine={canMountCanvas ? "remotion-three" : "remotion-three-ssr"}
      data-active-stage={activeStage?.id ?? "none"}
      data-camera-pose={pose.cameraPos.map((v) => v.toFixed(3)).join(",")}
      data-disclosure={disclosureLabel}
      style={{
        width: "100%",
        maxWidth: 1580,
        minHeight: 590,
        boxSizing: "border-box",
        padding: "24px 32px 26px",
        borderRadius: 28,
        background: "linear-gradient(155deg, rgba(15, 23, 42, 0.95) 0%, rgba(7, 11, 24, 0.98) 100%)",
        border: `1.5px solid ${accent}55`,
        boxShadow: `inset 0 1px 0 rgba(255,255,255,0.12), 0 28px 56px rgba(0,0,0,0.6), 0 0 36px ${accent}22`,
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        gap: 16,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 16 }}>
        <div
          style={{
            padding: "8px 18px",
            borderRadius: 999,
            background: `${accent}26`,
            border: `1px solid ${accent}80`,
            fontSize: FONT_SIZE_SECONDARY,
            fontWeight: 700,
            color: "#f8fafc",
          }}
        >
          3D Architecture Pilot
        </div>
        <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "#cbd5e1", fontWeight: 600 }}>
          {claimStatBadge ? claimStatBadge : `${disclosureLabel} · opt-in 3D`}
        </div>
      </div>

      {/* Deterministic 3D WebGL viewport in browser; crisp state placeholder in Node SSR */}
      <div
        style={{
          width: "100%",
          height: 310,
          borderRadius: 20,
          overflow: "hidden",
          background: "radial-gradient(circle at 50% 45%, rgba(30,41,59,0.75) 0%, rgba(2,6,23,0.95) 85%)",
          border: "1px solid rgba(148,163,184,0.22)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        {canMountCanvas ? (
          <ThreeErrorBoundary fallback={fallback2D} onError={() => setWebglFailed(true)}>
            <ThreeCanvas
              width={1512}
              height={310}
              camera={{ position: pose.cameraPos, fov: 36 }}
              gl={{ antialias: true, powerPreference: "high-performance" }}
            >
              <ThreeStageMeshScene items={items} accent={accent} pose={pose} />
            </ThreeCanvas>
          </ThreeErrorBoundary>
        ) : (
          <div
            data-three-ssr-viewport
            style={{
              fontSize: FONT_SIZE_BODY,
              fontWeight: 700,
              color: "#e2e8f0",
              textAlign: "center",
              padding: "0 32px",
            }}
          >
            {activeStage?.role}: {activeStage?.label}
          </div>
        )}
      </div>

      {/* Vector crisp HUD strip >=28px/36px synced with active 3D pedestal */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: `repeat(${Math.min(2, items.length)}, minmax(0, 1fr))`,
          gap: 16,
        }}
      >
        {items.map((stage, idx) => {
          const active = idx === pose.activeIndex;
          return (
            <div
              key={stage.id}
              data-three-stage={stage.id}
              style={{
                padding: "14px 20px",
                borderRadius: 16,
                background: active ? "rgba(30, 41, 59, 0.95)" : "rgba(15, 23, 42, 0.72)",
                border: active ? `2px solid ${accent}` : "1px solid rgba(148,163,184,0.25)",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 14,
              }}
            >
              <span style={{ fontSize: FONT_SIZE_BODY, fontWeight: 700, color: "#f8fafc" }}>
                {stage.label}
              </span>
              <span style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: active ? accent : "#94a3b8" }}>
                {stage.role}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
