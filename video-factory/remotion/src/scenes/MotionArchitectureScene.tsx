import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import type { MotionSceneName } from "../visualBeats";
import {
  FONT_SIZE_BODY,
  FONT_SIZE_SECONDARY,
  requireTextDensity,
} from "../theme/tokens";

export type MotionStage = {
  id: string;
  label: string;
  role: string;
  tone?: "control" | "infra" | "workload";
};

export type Motion2DVariant = Exclude<MotionSceneName, "motion-three-architecture">;

type VariantSpec = {
  badge: string;
  accentSecondary: string;
  perspective: string;
  defaultRoles: readonly string[];
  phaseLabels: readonly [string, string, string];
};

const VARIANT_SPECS: Record<Motion2DVariant, VariantSpec> = {
  "motion-request-flow": {
    badge: "Request Flow",
    accentSecondary: "#38bdf8",
    perspective: "perspective(1400px) rotateX(3deg)",
    defaultRoles: ["Ingress", "Validate", "Execute", "Commit"],
    phaseLabels: ["Dispatch", "Validate", "Deliver"],
  },
  "motion-worker-scale": {
    badge: "Worker Pool Scale",
    accentSecondary: "#a78bfa",
    perspective: "perspective(1400px) rotateX(2deg)",
    defaultRoles: ["Lane 1", "Lane 2", "Lane 3", "Lane 4"],
    phaseLabels: ["Queue", "Fan-out", "Balance"],
  },
  "motion-failure-recovery": {
    badge: "Failure & Recovery",
    accentSecondary: "#10b981",
    perspective: "perspective(1400px) rotateX(3deg)",
    defaultRoles: ["Primary", "Gate", "Standby", "Recover"],
    phaseLabels: ["Healthy Primary", "Isolate Fault", "Standby Active"],
  },
};

const clamp = (value: number, min: number, max: number): number =>
  Math.min(max, Math.max(min, value));

/**
 * Derive up to 4 reviewed stage cards purely from verified props (diagram nodes,
 * key points, or section title). Never invents unverified benchmark metrics.
 */
export function normalizeMotionStages(
  rawNodes: Array<{ id?: string; label?: string; tone?: "control" | "infra" | "workload" }> | undefined,
  keyPoints: string[] | undefined,
  fallbackTitle: string,
  variant: MotionSceneName,
): MotionStage[] {
  const spec = VARIANT_SPECS[variant === "motion-three-architecture" ? "motion-request-flow" : variant];
  const fromNodes = (rawNodes ?? [])
    .filter((n) => typeof n?.label === "string" && n.label.trim().length > 0)
    .slice(0, 4)
    .map((n, index) => ({
      id: n.id?.trim() || `stage_${index + 1}`,
      label: n.label!.trim(),
      role: spec.defaultRoles[index % spec.defaultRoles.length],
      tone: n.tone,
    }));

  if (fromNodes.length >= 2) {
    return fromNodes;
  }

  const roleLabels =
    variant === "motion-worker-scale"
      ? ["Stage 01", "Stage 02", "Stage 03", "Stage 04"]
      : variant === "motion-failure-recovery"
        ? spec.defaultRoles
        : ["Step 01", "Step 02", "Step 03", "Step 04"];

  const fromPoints = (keyPoints ?? [])
    .map((p) => p.trim())
    .filter((p) => p.length > 0)
    .slice(0, 4)
    .map((p, index) => ({
      id: `point_${index + 1}`,
      label: p.length > 52 ? `${p.slice(0, 49).trimEnd()}...` : p,
      role: roleLabels[index % roleLabels.length],
      tone: (index === 0 ? "control" : index === 1 ? "infra" : "workload") as MotionStage["tone"],
    }));

  if (fromPoints.length >= 2) {
    return fromPoints;
  }

  const primary = fallbackTitle.trim() || "Primary Stage";
  return [
    { id: "stage_1", label: primary.length > 48 ? `${primary.slice(0, 45).trimEnd()}...` : primary, role: spec.defaultRoles[0], tone: "control" },
    { id: "stage_2", label: spec.defaultRoles[1], role: spec.defaultRoles[1], tone: "infra" },
    { id: "stage_3", label: spec.defaultRoles[2], role: spec.defaultRoles[2], tone: "workload" },
  ];
}

export const MotionArchitectureScene: React.FC<{
  variant: Motion2DVariant;
  stages: MotionStage[];
  accent: string;
  disclosureLabel: string;
  claimStatBadge?: string;
  beatStart?: number;
  beatDuration?: number;
  focusedStageIndex?: number;
  spokenFocus?: boolean;
  sectionDurationFrames?: number;
  lightCard?: boolean;
}> = ({
  variant,
  stages,
  accent,
  disclosureLabel,
  claimStatBadge,
  beatStart = 0,
  beatDuration = 120,
  focusedStageIndex,
  spokenFocus = false,
  sectionDurationFrames,
  lightCard = false,
}) => {
  const frame = useCurrentFrame();
  const localFrame = Math.max(0, frame - beatStart);
  const progress = clamp(localFrame / Math.max(1, beatDuration - 1), 0, 1);
  const sectionProgress =
    sectionDurationFrames !== undefined && sectionDurationFrames > 1
      ? clamp(frame / (sectionDurationFrames - 1), 0, 1)
      : progress;
  const spec = VARIANT_SPECS[variant] ?? VARIANT_SPECS["motion-request-flow"];
  const items = stages.slice(0, 4);
  const stageCount = Math.max(1, items.length);
  const hasLockedFocus =
    focusedStageIndex !== undefined && focusedStageIndex !== null && focusedStageIndex >= 0;
  const activeIndex = hasLockedFocus
    ? Math.min(stageCount - 1, focusedStageIndex!)
    : spokenFocus ? -1 : Math.min(stageCount - 1, Math.floor(progress * stageCount));
  const phaseProgress =
    (hasLockedFocus || spokenFocus) && sectionDurationFrames && sectionDurationFrames > 1
      ? sectionProgress
      : progress;
  const phaseIndex = phaseProgress < 0.38 ? 0 : phaseProgress < 0.72 ? 1 : 2;
  const isKeyPointDerivedFlow =
    variant === "motion-request-flow" &&
    items.length > 0 &&
    items.every((s) => s.id.startsWith("point_"));
  const badgeText = isKeyPointDerivedFlow ? "Step-by-Step Flow" : spec.badge;
  const phaseLabel = activeIndex < 0 ? "Overview" : isKeyPointDerivedFlow
    ? (hasLockedFocus ? `Stage ${activeIndex + 1}` : (["Stage 1", "Stage 2", "Stage 3"] as const)[phaseIndex])
    : spec.phaseLabels[phaseIndex];

  requireTextDensity(disclosureLabel, 900, FONT_SIZE_SECONDARY, 2);
  items.forEach((item) => {
    requireTextDensity(item.label, 680, FONT_SIZE_BODY, 2);
    requireTextDensity(item.role, 680, FONT_SIZE_SECONDARY, 1);
  });

  // 2x2 grid keeps every box >= 700px wide for crisp 36px phone readability.
  const isFourStageGrid = variant !== "motion-worker-scale" && items.length >= 4;
  const packetPercent = interpolate(phaseProgress, [0, 1], [6, 94]);

  return (
    <div
      data-scene={variant}
      data-card-surface={lightCard ? "light" : "dark"}
      data-motion-phase={phaseLabel}
      data-active-stage={items[activeIndex]?.id ?? "none"}
      data-disclosure={disclosureLabel}
      data-frame-progress={progress.toFixed(4)}
      style={{
        width: "100%",
        maxWidth: 1580,
        minHeight: 590,
        boxSizing: "border-box",
        padding: "28px 34px 30px",
        borderRadius: 28,
        background: lightCard
          ? "#ffffff"
          : "rgba(19, 27, 42, 0.94)",
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : "1px solid rgba(148, 163, 184, 0.16)",
        boxShadow: lightCard
          ? "0 24px 60px rgba(0, 0, 0, 0.24)"
          : "0 24px 60px rgba(0, 0, 0, 0.45)",
        transform: spec.perspective,
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        gap: 20,
        position: "relative",
        overflow: "hidden",
      }}
    >
      {/* Top Bar: Variant badge, phase indicator, and optional claim-linked badge */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 16 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <div
            style={{
              padding: "8px 18px",
              borderRadius: 999,
              background: lightCard ? "#eff6ff" : `${accent}24`,
              border: lightCard ? "1px solid #bfdbfe" : `1px solid ${accent}77`,
              fontSize: FONT_SIZE_SECONDARY,
              fontWeight: 700,
              color: lightCard ? "#1e3a8a" : "#f8fafc",
            }}
          >
            {badgeText}
          </div>
          <div
            data-phase-pill
            style={{
              padding: "8px 18px",
              borderRadius: 999,
              background:
                variant === "motion-failure-recovery" && phaseIndex === 1
                  ? (lightCard ? "#fef3c7" : "rgba(245, 158, 11, 0.22)")
                  : variant === "motion-failure-recovery" && phaseIndex === 2
                    ? (lightCard ? "#dcfce7" : "rgba(16, 185, 129, 0.22)")
                    : (lightCard ? "#ecfdf5" : "rgba(56, 189, 248, 0.16)"),
              border:
                variant === "motion-failure-recovery" && phaseIndex === 1
                  ? "1px solid #d97706"
                  : variant === "motion-failure-recovery" && phaseIndex === 2
                    ? "1px solid #059669"
                    : `1px solid ${lightCard ? `${accent}66` : `${spec.accentSecondary}66`}`,
              fontSize: FONT_SIZE_SECONDARY,
              fontWeight: 700,
              color:
                variant === "motion-failure-recovery" && phaseIndex === 1
                  ? (lightCard ? "#b45309" : "#fbbf24")
                  : variant === "motion-failure-recovery" && phaseIndex === 2
                    ? (lightCard ? "#047857" : "#34d399")
                    : (lightCard ? "#047857" : spec.accentSecondary),
            }}
          >
            {phaseLabel}
          </div>
        </div>
        <div style={{ fontSize: FONT_SIZE_SECONDARY, color: lightCard ? "#475569" : "#cbd5e1", fontWeight: 600 }}>
          {claimStatBadge ? claimStatBadge : disclosureLabel}
        </div>
      </div>

      {/* Mode-specific kinetic track visualization */}
      <div style={{ position: "relative", width: "100%", height: 58, display: "flex", alignItems: "center" }}>
        <svg viewBox="0 0 1500 58" style={{ width: "100%", height: 58, overflow: "visible" }}>
          <defs>
            <linearGradient
              id={`track-grad-${variant}-${lightCard ? "light" : "dark"}`}
              gradientUnits="userSpaceOnUse"
              x1="40"
              y1="29"
              x2="1460"
              y2="29"
            >
              <stop offset="0%" stopColor={lightCard ? "#2563eb" : accent} stopOpacity={lightCard ? "0.45" : "0.35"} />
              <stop offset="50%" stopColor={lightCard ? "#059669" : spec.accentSecondary} stopOpacity="0.95" />
              <stop offset="100%" stopColor={lightCard ? "#2563eb" : accent} stopOpacity={lightCard ? "0.5" : "0.45"} />
            </linearGradient>
          </defs>
          {variant === "motion-failure-recovery" ? (
            <>
              <path
                d="M 40 16 L 680 16 C 740 16, 760 44, 820 44 L 1460 44"
                fill="none"
                stroke={phaseIndex === 2 ? "#10b981" : "#f59e0b"}
                strokeWidth="5"
                strokeDasharray="16 10"
                strokeDashoffset={-frame * 2.5}
              />
              <path
                d="M 40 16 L 1460 16"
                fill="none"
                stroke={phaseIndex === 0 ? (lightCard ? "#2563eb" : spec.accentSecondary) : (lightCard ? "rgba(148,163,184,0.45)" : "rgba(148,163,184,0.3)")}
                strokeWidth="4"
              />
            </>
          ) : (
            <path
              d="M 40 29 L 1460 29"
              fill="none"
              stroke={`url(#track-grad-${variant}-${lightCard ? "light" : "dark"})`}
              strokeWidth="6"
              strokeLinecap="round"
              strokeDasharray="22 14"
              strokeDashoffset={-frame * 2.5}
            />
          )}
          <circle
            cx={40 + (1420 * packetPercent) / 100}
            cy={variant === "motion-failure-recovery" && phaseIndex >= 1 ? (phaseIndex === 1 ? 26 : 44) : variant === "motion-failure-recovery" ? 16 : 29}
            r="12"
            fill={variant === "motion-failure-recovery" && phaseIndex === 2 ? "#10b981" : accent}
          />
          <circle
            cx={40 + (1420 * packetPercent) / 100}
            cy={variant === "motion-failure-recovery" && phaseIndex >= 1 ? (phaseIndex === 1 ? 26 : 44) : variant === "motion-failure-recovery" ? 16 : 29}
            r="22"
            fill={variant === "motion-failure-recovery" && phaseIndex === 2 ? "rgba(16,185,129,0.28)" : `${accent}40`}
          />
        </svg>
      </div>

      {/* Stage cards / Parallel capacity lanes */}
      {variant === "motion-worker-scale" ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {items.map((stage, idx) => {
            const active = idx === activeIndex;
            const easedBeat = interpolate(progress, [0, 1], [0.22, 1.0], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            });
            const barRatio = idx < activeIndex ? 1.0 : idx === activeIndex ? easedBeat : 0.14;
            return (
              <div
                key={stage.id}
                data-motion-stage={stage.id}
                style={{
                  visibility: spokenFocus && idx > activeIndex ? "hidden" : "visible",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 24,
                  padding: "16px 24px",
                  borderRadius: 18,
                  background: lightCard ? (active ? "#eff6ff" : "#f8fafc") : (active ? "rgba(30, 41, 59, 0.95)" : "rgba(15, 23, 42, 0.72)"),
                  border: lightCard
                    ? (active ? `2px solid ${accent}` : "1.5px solid #e2e8f0")
                    : (active ? `2px solid ${accent}` : "1px solid rgba(148,163,184,0.25)"),
                  transform: active ? "translateX(8px)" : "translateX(0px)",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 18, minWidth: 0, flex: 1 }}>
                  <div
                    style={{
                      padding: "6px 14px",
                      borderRadius: 12,
                      background: lightCard ? (active ? "#dbeafe" : "#e2e8f0") : (active ? `${accent}33` : "rgba(51, 65, 85, 0.65)"),
                      color: lightCard ? (active ? "#1e3a8a" : "#334155") : (active ? "#ffffff" : "#cbd5e1"),
                      fontSize: FONT_SIZE_SECONDARY,
                      fontWeight: 700,
                      flexShrink: 0,
                    }}
                  >
                    {stage.role}
                  </div>
                  <div style={{ fontSize: FONT_SIZE_BODY, fontWeight: 700, color: lightCard ? "#0f172a" : "#f8fafc" }}>{stage.label}</div>
                </div>
                <div style={{ width: 280, height: 22, borderRadius: 999, background: lightCard ? "#e2e8f0" : "rgba(30,41,59,0.95)", overflow: "hidden", flexShrink: 0 }}>
                  <div
                    style={{
                      width: `${Math.round(barRatio * 100)}%`,
                      height: "100%",
                      borderRadius: 999,
                      background: active ? `linear-gradient(90deg, ${accent}, ${lightCard ? "#2563eb" : spec.accentSecondary})` : (lightCard ? "#94a3b8" : "#64748b"),
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: isFourStageGrid ? "repeat(2, minmax(0, 1fr))" : `repeat(${items.length}, minmax(0, 1fr))`,
            gap: 22,
          }}
        >
          {items.map((stage, idx) => {
            const active = idx === activeIndex;
            const faulted = variant === "motion-failure-recovery" && idx === 0 && phaseIndex >= 1;
            const recovered = variant === "motion-failure-recovery" && idx === items.length - 1 && phaseIndex === 2;
            const borderColor = faulted
              ? "#d97706"
              : recovered
                ? "#059669"
                : active
                  ? accent
                  : lightCard
                    ? "#e2e8f0"
                    : "rgba(148,163,184,0.28)";
            const rightCornerTag = faulted
              ? "Isolated"
              : recovered
                ? "Active"
                : (/\d/.test(stage.role) ? "" : `0${idx + 1}`);
            return (
              <div
                key={stage.id}
                data-motion-stage={stage.id}
                style={{
                  visibility: spokenFocus && idx > activeIndex ? "hidden" : "visible",
                  padding: "22px 26px",
                  borderRadius: 20,
                  background: lightCard ? (active ? "#eff6ff" : "#f8fafc") : (active ? "rgba(30, 41, 59, 0.96)" : "rgba(15, 23, 42, 0.78)"),
                  border: active || faulted || recovered
                    ? `2px solid ${borderColor}`
                    : `${lightCard ? "1.5px" : "1px"} solid ${borderColor}`,
                  boxShadow: lightCard
                    ? (active ? "0 14px 28px rgba(37, 99, 235, 0.14)" : "0 6px 16px rgba(15, 23, 42, 0.06)")
                    : (active ? `0 16px 32px rgba(0,0,0,0.42), 0 0 24px ${borderColor}30` : "none"),
                  transform: active ? "translateY(-6px)" : "translateY(0px)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 10,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
                  <span
                    style={{
                      fontSize: FONT_SIZE_SECONDARY,
                      fontWeight: 700,
                      color: lightCard
                        ? (faulted ? "#b45309" : recovered ? "#047857" : active ? "#047857" : "#475569")
                        : (faulted ? "#fbbf24" : recovered ? "#34d399" : active ? accent : "#94a3b8"),
                      letterSpacing: 1,
                      textTransform: "uppercase",
                    }}
                  >
                    {stage.role}
                  </span>
                  {rightCornerTag ? (
                    <span style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: lightCard ? "#64748b" : "#cbd5e1" }}>
                      {rightCornerTag}
                    </span>
                  ) : null}
                </div>
                <div style={{ fontSize: FONT_SIZE_BODY, fontWeight: 700, lineHeight: 1.22, color: lightCard ? "#0f172a" : "#f8fafc" }}>
                  {stage.label}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
