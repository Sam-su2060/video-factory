import { ExplainerBackdrop } from "../components/ExplainerBackdrop";
import { conceptContinuity, conceptShapes, NarratedConcept, type MeterShape } from "../scenes/NarratedConcept";
import { CableDemo, type CableTimes } from "../scenes/CableDemo";
import { SpokenWalkthrough } from "../scenes/SpokenWalkthrough";
import type { DeviceDemoData } from "../demoSubjects";
import { dmSansFontFamily, jetBrainsFontFamily, editorialSerifFontFamily } from "../fonts";
import { EditorialHeadline, stripEditorialMarkup } from "../components/EditorialHeadline";
import { validatePrecomputedCodeTokens, type PrecomputedCodeTokens } from "../codeTokens";
import { type PrecomputedElkLayout } from "../elkLayout";
import { type PrecomputedTerminalRecording } from "../terminalRecording";
import { validateClaimReferences, type ClaimCatalogEntry, type ContentKind } from "../claimReferences";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, FONT_SIZE_HEADING, SAFE_FRAME, requireTextDensity, lineWindow } from "../theme/tokens";
import { LeadIn, leadIn } from "../scenes/LeadIn";
import { MOTION_SCENES, activeVisualBeat, narratedFocus, computeProgressiveReveal, resolveRenderTiming, validateVisualBeats, validateVisualEvidence, findPreviewReceipt,
  type MotionSceneName, type NarrationCue, type VisualBeat, type RenderTiming, type VisualEvidence, type LogoBadge, type EvidenceShotReceipt } from "../visualBeats";
import { onCue, rowOpacity } from "../waitingRow";
import { CameraFrame } from "../components/CameraFrame";
import { CaptionBar, type CaptionCue } from "../components/CaptionBar";
import { InsightList } from "../components/InsightList";
import { ProgressiveFocus } from "../components/ProgressiveFocus";
import { BottomProgressBar, VideoFrameOverlay } from "../components/VideoChrome";
import { OpeningPicture, openingFrames } from "../scenes/OpeningPicture";
import { ComparisonPanel } from "../scenes/ComparisonPanel";
import { TablePanel } from "../scenes/TablePanel";
import { TerminalPanel } from "../scenes/TerminalPanel";
import {
  THEME_PALETTES,
  DIAGRAM_TONE_STYLES,
  LIGHT_DIAGRAM_TONE_STYLES,
  SEMANTIC_CARD_PALETTE,
  LIGHT_CONCEPT_PALETTE,
  VALID_DESIGN_SYSTEM_SET,
  isLightCardTheme,
  getTheme,
  resolveDiagramNodeStyle,
  type DesignSystemName,
  type VideoTheme,
} from "../theme/videoThemes";
import {
  buildDiagramPlan,
  DIAGRAM_CORNER_TICKS,
  estimatePillTextWidthPx,
  diagramBoxesOverlap,
  resolveNonOverlappingPillRect,
  splitEdgePillLines,
  trimPathEnd,
  type DiagramNode,
  type DiagramEdge,
} from "../diagramPlan";
import {
  toPascalCase,
  buildKeyPoints,
  isYamlLikeCode,
  hasTerminalSyntax,
  extractTerminalCommands,
  detectToolLabel,
} from "../sectionHelpers";
import { QuoteCard } from "../scenes/QuoteCard";
import { EvidenceShot, evidenceShotLayout } from "../scenes/EvidenceShot";
import { KineticStat } from "../scenes/KineticStat";
import { LogoRow } from "../scenes/LogoRow";
import { BenchmarkChart, type BenchmarkChartData } from "../scenes/BenchmarkChart";
import { LeaderboardPanel, type LeaderboardItem } from "../scenes/LeaderboardPanel";
import { MetricScorecard, type MetricCardItem } from "../scenes/MetricScorecard";
import { DocumentHighlightSplit, type EditorialClipping } from "../scenes/DocumentHighlightSplit";
import { KineticStatContrast, type StatContrastData } from "../scenes/KineticStatContrast";
import { QuoteReactionWall, type QuoteReactionItem } from "../scenes/QuoteReactionWall";
import { ScoreboardTracker, type ScoreboardData } from "../scenes/ScoreboardTracker";
import { VisualMetaphorCard, type VisualMetaphorData } from "../scenes/VisualMetaphorCard";
import { ChapterStinger, type ChapterStingerData } from "../scenes/ChapterStinger";
import { MotionArchitectureScene, normalizeMotionStages, type Motion2DVariant } from "../scenes/MotionArchitectureScene";
import { ThreeArchitecturePilot } from "../scenes/ThreeArchitecturePilot";
import { evolvePath, getLength, getPointAtLength } from "@remotion/paths";
import { icons, type LucideIcon } from "lucide-react";
import React from "react";
import {
  AbsoluteFill,
  Audio,
  Easing,
  Img,
  interpolate,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export {
  conceptContinuity,
  narratedFocus,
  THEME_PALETTES,
  isLightCardTheme,
  getTheme,
  buildDiagramPlan,
  type DesignSystemName,
  type VideoTheme,
};


export type AgentVideoSection = {
  id: string;
  text: string;
  claim_ids?: string[];
  content_kind?: ContentKind;
  beats?: VisualBeat[];
  narration_cues?: NarrationCue[];
  logo_row?: LogoBadge[];
  audio_path: string;
  duration_seconds: number;
  audio_duration_seconds?: number;
  start_time?: number;
  code?: string;
  config_snippet?: string;
  code_tokens?: PrecomputedCodeTokens;
  config_tokens?: PrecomputedCodeTokens;
  command_list?: string[];
  terminal_recording?: PrecomputedTerminalRecording;
  key_points?: string[];
  diagram_nodes?: Array<{ id: string; label: string; kind?: string; tone?: "control" | "infra" | "workload" }>;
  diagram_edges?: Array<{ from: string; to: string; label?: string }>;
  diagram_asset_path?: string;
  diagram_mode?: "animated_graph" | "static_asset";
  diagram_layout?: PrecomputedElkLayout;
  cable_demo?: CableTimes;
  device_demo?: DeviceDemoData;
  layout_variant?: "split-signals" | "step-timeline" | "spotlight-grid";
  layout_automatic?: boolean;
  motion_scene?: MotionSceneName;
  three_pilot_enabled?: boolean;
  table_headers?: string[];
  table_rows?: string[][];
  comparison_items?: Array<{ label: string; value: string; detail?: string }>;
  benchmark_chart?: BenchmarkChartData;
  leaderboard_items?: LeaderboardItem[];
  metric_cards?: MetricCardItem[];
  editorial_clipping?: EditorialClipping;
  stat_contrast?: StatContrastData;
  quote_wall?: QuoteReactionItem[];
  scoreboard?: ScoreboardData;
  metaphor?: VisualMetaphorData;
  stinger_data?: ChapterStingerData;
  code_callouts?: Array<{ line: number; label: string; tone?: "risk" | "accent" | "info" }>;
  source_citation?: string;
  section_title: string;
  visual_hint: string;
  visual_icon: string;
};

export type AgentSkillsVideoProps = {
  title?: string;
  subtitle?: string;
  presenter?: string;
  callToAction?: string;
  theme_palette?: string;
  design_system?: DesignSystemName;
  frame_color?: string;
  voiceoverFile?: string;
  sections?: AgentVideoSection[];
  total_duration_seconds?: number;
  total_duration_frames?: number;
  claim_catalog?: ClaimCatalogEntry[];
  claim_schema_version?: 1;
  render_timing?: RenderTiming;
  visual_evidence?: VisualEvidence[];
  evidence_shots?: EvidenceShotReceipt[];
  captions_enabled?: boolean;
  caption_cues?: CaptionCue[];
  caption_timing_mode?: string;
  /** The thumbnail picture, shown as the opening shot. */
  opening_image?: string;
  /** Where the subject sits in the picture: "right" for a headline layout, "center" for two products. */
  opening_image_focus?: string;
};

const FPS = 30;
// Keep lead/tail aligned with the server's SECTION_AUDIO_LEAD_IN_SECONDS /
// SECTION_VISUAL_TAIL_SECONDS budget — a larger tail here silently stretches
// every section gap and steals frames from the outro.
const SECTION_AUDIO_LEAD_IN_FRAMES = 7;
const SECTION_VISUAL_TAIL_FRAMES = 10;
const OUTRO_SECONDS = 5;
// Section content dissolves in during the silent lead-in and out during the silent
// tail, so transitions are smooth but never overlap narration. Sections do not
// cross-fade against each other. Adjacent views of the same objects hold
// the stage across the cut while the new heading enters.
const SECTION_FADE_IN_FRAMES = SECTION_AUDIO_LEAD_IN_FRAMES;
const SECTION_FADE_OUT_FRAMES = 10;

const serifFontFamilyFallback = editorialSerifFontFamily || "Instrument Serif, Georgia, serif";

const pageStyle: React.CSSProperties = {
  fontFamily: dmSansFontFamily,
  color: "#f8fafc",
  overflow: "hidden",
};

const frameFromSecond = (seconds: number): number => Math.max(1, Math.round(seconds * FPS));

const toAudioSrc = (audioPath: string): string => {
  if (!audioPath) {
    return "";
  }
  if (audioPath.startsWith("http://") || audioPath.startsWith("https://")) {
    return audioPath;
  }
  const normalized = audioPath.replace(/^\/+/, "");
  return staticFile(normalized);
};

export const normalizeSections = (sections: AgentVideoSection[], claimCatalog: ClaimCatalogEntry[] = [], claimSchemaVersion?: 1): AgentVideoSection[] => {
  validateClaimReferences(sections, claimCatalog, claimSchemaVersion);
  const cleaned = sections
    .filter((s) => s && typeof s.text === "string" && s.text.trim().length > 0)
    .map((s, index) => ({
      id: s.id || `section_${index + 1}`,
      text: s.text.trim(),
      claim_ids: s.claim_ids === undefined ? undefined : [...s.claim_ids],
      content_kind: s.content_kind ?? "unknown",
      beats: s.beats,
      narration_cues: s.narration_cues,
      logo_row: s.logo_row,
      audio_path: s.audio_path,
      duration_seconds: Number.isFinite(s.duration_seconds)
        ? Math.max(3, Number(s.duration_seconds))
        : 8,
      start_time: Number.isFinite(s.start_time) ? Number(s.start_time) : undefined,
      code: s.code,
      config_snippet: s.config_snippet,
      code_tokens: s.code_tokens,
      config_tokens: s.config_tokens,
      command_list: Array.isArray(s.command_list)
        ? s.command_list.map((line) => String(line))
        : undefined,
      terminal_recording: s.terminal_recording,
      key_points: Array.isArray(s.key_points)
        ? s.key_points.map((point) => String(point)).filter((point) => point.trim().length > 0).slice(0, 4)
        : undefined,
      diagram_nodes: Array.isArray(s.diagram_nodes)
        ? s.diagram_nodes
            .map((node) => ({
              id: String((node as { id?: string }).id || ""),
              label: String((node as { label?: string }).label || ""),
              kind: (node as { kind?: string }).kind ? String((node as { kind?: string }).kind).trim().toLowerCase() : undefined,
              tone: (node as { tone?: "control" | "infra" | "workload" }).tone,
            }))
            .filter((node) => node.label.trim().length > 0)
        : undefined,
      diagram_edges: Array.isArray(s.diagram_edges)
        ? s.diagram_edges
            .map((edge) => ({
              from: String((edge as { from?: string }).from || ""),
              to: String((edge as { to?: string }).to || ""),
              label: String((edge as { label?: string }).label || ""),
            }))
            .filter((edge) => edge.from.length > 0 && edge.to.length > 0)
        : undefined,
      diagram_asset_path: s.diagram_asset_path,
      diagram_mode: s.diagram_mode,
      diagram_layout: s.diagram_layout,
      cable_demo: s.cable_demo,
      device_demo: s.device_demo,
      layout_variant: s.layout_variant,
      layout_automatic: s.layout_automatic,
      motion_scene: s.motion_scene,
      three_pilot_enabled: Boolean(s.three_pilot_enabled),
      table_headers: Array.isArray(s.table_headers)
        ? s.table_headers.map((header) => String(header)).filter((header) => header.trim().length > 0).slice(0, 4)
        : undefined,
      table_rows: Array.isArray(s.table_rows)
        ? s.table_rows
            .filter((row) => Array.isArray(row))
            .map((row) => row.map((cell) => String(cell)).slice(0, 4))
            .filter((row) => row.some((cell) => cell.trim().length > 0))
            .slice(0, 5)
        : undefined,
      comparison_items: Array.isArray(s.comparison_items)
        ? s.comparison_items
            .map((item) => ({
              label: String((item as { label?: string }).label || ""),
              value: String((item as { value?: string }).value || ""),
              detail: String((item as { detail?: string }).detail || ""),
            }))
            .filter((item) => item.label.trim().length > 0 && (item.value.trim().length > 0 || item.detail.trim().length > 0))
            .slice(0, 4)
        : undefined,
      benchmark_chart: s.benchmark_chart,
      leaderboard_items: Array.isArray(s.leaderboard_items) ? s.leaderboard_items.slice(0, 6) : undefined,
      metric_cards: Array.isArray(s.metric_cards) ? s.metric_cards.slice(0, 4) : undefined,
      editorial_clipping: s.editorial_clipping,
      stat_contrast: s.stat_contrast,
      quote_wall: Array.isArray(s.quote_wall) ? s.quote_wall.slice(0, 3) : undefined,
      scoreboard: s.scoreboard,
      metaphor: s.metaphor,
      stinger_data: s.stinger_data,
      code_callouts: Array.isArray(s.code_callouts) ? s.code_callouts.slice(0, 4) : undefined,
      source_citation: typeof s.source_citation === "string" && s.source_citation.trim() ? s.source_citation.trim() : undefined,
      section_title: s.section_title || `Section ${index + 1}`,
      visual_hint: s.visual_hint || "concept",
      visual_icon: s.visual_icon || "zap",
    }));

  let cursor = 0;
  return cleaned.map((s) => {
    const start = typeof s.start_time === "number" ? Math.max(0, s.start_time) : cursor;
    cursor = start + s.duration_seconds;
    return { ...s, start_time: start };
  });
};

export const getAgentSkillsDurationInFrames = (sections: AgentVideoSection[] = [], claimCatalog: ClaimCatalogEntry[] = [], claimSchemaVersion?: 1, timing?: RenderTiming): number => {
  const normalized = normalizeSections(sections, claimCatalog, claimSchemaVersion);
  const resolved = resolveRenderTiming(normalized, timing);
  normalized.forEach((section, index) => validateVisualBeats(section.beats, section, resolved.sections[index]));
  return resolved.total_duration_frames;
};

const AnimatedBackground: React.FC<{ theme: VideoTheme; designSystem?: DesignSystemName }> = ({ theme, designSystem }) => {
  const surfaceMode = theme.surfaceMode || "dark";
  if (!isLightCardTheme(theme)) return <ExplainerBackdrop theme={theme} design={designSystem} />;
  const backdrop =
    surfaceMode === "cobalt_studio"
      ? "radial-gradient(circle at 75% 20%, rgba(147, 197, 253, 0.28) 0%, transparent 52%), linear-gradient(135deg, #1640b8 0%, #2563eb 52%, #1d4ed8 100%)"
      : `radial-gradient(circle at 50% 18%, ${theme.bg2} 0%, transparent 64%)`;

  return (
    <AbsoluteFill data-palette-surface={surfaceMode} data-bg-design={designSystem || undefined} style={{ backgroundColor: theme.bg1 }}>
      <div
        style={{
          position: "absolute",
          width: "100%",
          height: "100%",
          background: backdrop,
        }}
      />
      {designSystem === "systems_blueprint" ? (
        <div
          style={{
            position: "absolute",
            inset: 0,
            backgroundImage:
              "linear-gradient(rgba(148, 163, 184, 0.06) 1px, transparent 1px), " +
              "linear-gradient(90deg, rgba(148, 163, 184, 0.06) 1px, transparent 1px)",
            backgroundSize: "36px 36px",
          }}
        />
      ) : null}
      {designSystem === "incident_dossier" ? (
        <div
          style={{
            position: "absolute",
            top: 0,
            left: 0,
            right: 0,
            height: 4,
            background: `linear-gradient(90deg, ${theme.accent}, ${theme.secondaryAccent || theme.accent})`,
          }}
        />
      ) : null}
      {(designSystem === "editorial_magazine" || designSystem === "benchmark_lab") ? (
        <div
          style={{
            position: "absolute",
            top: 0,
            left: 0,
            right: 0,
            height: 1,
            background: "rgba(255, 255, 255, 0.10)",
          }}
        />
      ) : null}
      {designSystem !== "clean_keynote" ? (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: 0.025,
            backgroundImage: `url("data:image/svg+xml,%3Csvg viewBox='0 0 200 200' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='noiseFilter'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.8' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23noiseFilter)'/%3E%3C/svg%3E")`,
          }}
        />
      ) : null}
    </AbsoluteFill>
  );
};

const TopicIcon: React.FC<{ iconName: string; theme: VideoTheme }> = ({ iconName, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: { damping: 24, stiffness: 110, mass: 0.7 },
  });

  const iconMap = icons as Record<string, LucideIcon>;
  const pascalName = toPascalCase(iconName);
  const IconComponent = iconMap[pascalName] ?? icons.Zap;

  return (
    <div
      style={{
        transform: `scale(${enter})`,
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
        width: 64,
        height: 64,
        borderRadius: 16,
        background: `linear-gradient(135deg, ${theme.bg2}, ${theme.bg1})`,
        boxShadow: `0 20px 40px rgba(0,0,0,0.4), inset 0 1px 0 rgba(255,255,255,0.1), 0 0 40px ${theme.accent}33`,
        border: `1px solid ${theme.accent}66`,
      }}
    >
      <IconComponent size={40} color={theme.accent} strokeWidth={1.5} />
    </div>
  );
};

export type ConceptLayoutVariant = "split-signals" | "step-timeline" | "spotlight-grid";

const ConceptPanel: React.FC<{
  points: string[];
  theme: VideoTheme;
  iconName: string;
  variant?: ConceptLayoutVariant;
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
}> = ({ points, theme, iconName, variant = "split-signals", beat, beats, sectionStartFrame = 0 }) => {
  const frame = useCurrentFrame();
  const visible = points.slice(0, 4);
  visible.forEach(point => requireTextDensity(point, 560, FONT_SIZE_BODY, 2));
  const iconMap = icons as Record<string, LucideIcon>;
  const IconComponent = iconMap[toPascalCase(iconName)] ?? icons.Zap;
  const lightCard = isLightCardTheme(theme);
  const hasFocus = beat?.focal_target?.key_point_index !== undefined && beat?.focal_target?.key_point_index !== null;
  const activePoint = hasFocus
    ? Math.min(Math.max(0, visible.length - 1), beat!.focal_target!.key_point_index!)
    : -1;
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "key_point_index", visible.length, true);
  const cardReveal = (idx: number): { isRevealed: boolean; opacityScale: number } => {
    if (!revealState.progressive) return { isRevealed: true, opacityScale: 1 };
    const firstFrame = revealState.firstFrameByIndex.get(idx) ?? 0;
    if (frame < firstFrame) return { isRevealed: false, opacityScale: 0 };
    const prog = interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    return { isRevealed: true, opacityScale: prog };
  };

  if (variant === "step-timeline") {
    return (
      <div
        data-concept-layout="step-timeline"
        data-card-surface={lightCard ? "light" : "dark"}
        style={{
          width: "100%",
          maxWidth: 1600,
          minHeight: 460,
          borderRadius: 24,
          padding: "30px 36px",
          border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : `1px solid ${theme.cardBorder || "rgba(148, 163, 184, 0.16)"}`,
          background: lightCard ? "#ffffff" : (theme.cardBg || "rgba(19, 27, 42, 0.94)"),
          boxShadow: lightCard ? "0 24px 60px rgba(0, 0, 0, 0.24)" : "0 24px 60px rgba(0, 0, 0, 0.45)",
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          gap: 18,
        }}
      >
        {visible.map((point, index) => {
          const rev = cardReveal(index);
          const isFocused = rev.isRevealed && hasFocus && index === activePoint;
          const isDimmed = rev.isRevealed && hasFocus && index !== activePoint;
          const pal = SEMANTIC_CARD_PALETTE[index % SEMANTIC_CARD_PALETTE.length];
          const lpal = LIGHT_CONCEPT_PALETTE[index % LIGHT_CONCEPT_PALETTE.length];
          return (
            <div
              key={`${point}-${index}`}
              data-focused={isFocused ? "true" : "false"}
              data-revealed={rev.isRevealed ? "true" : "false"}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 24,
                padding: "18px 24px",
                borderRadius: 18,
                background: lightCard
                  ? (isFocused ? lpal.bg : "#f8fafc")
                  : (isFocused ? `linear-gradient(90deg, ${pal.bg}, rgba(11, 20, 40, 0.94))` : "rgba(11, 20, 40, 0.84)"),
                border: lightCard
                  ? `2px solid ${isFocused ? lpal.border : "#e2e8f0"}`
                  : `1.5px solid ${isFocused ? pal.border : `${pal.border}55`}`,
                boxShadow: lightCard
                  ? (isFocused ? "0 12px 24px rgba(37, 99, 235, 0.12)" : "0 4px 12px rgba(15, 23, 42, 0.05)")
                  : (isFocused ? `0 0 26px ${pal.glow}` : "0 10px 24px rgba(0,0,0,0.28)"),
                opacity: rowOpacity(revealState, rev.isRevealed, rev.opacityScale, isDimmed ? 0.65 : 1),
              }}
            >
              <div
                style={{
                  width: 58,
                  height: 58,
                  borderRadius: 16,
                  flexShrink: 0,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  background: lightCard ? (isFocused ? lpal.border : "#e2e8f0") : (isFocused ? pal.border : pal.bg),
                  border: lightCard ? "none" : `1px solid ${pal.border}88`,
                  color: lightCard ? (isFocused ? "#ffffff" : "#334155") : (isFocused ? "#050a18" : pal.text),
                  fontSize: FONT_SIZE_SECONDARY,
                  fontWeight: 800,
                }}
              >
                0{index + 1}
              </div>
              <div style={{ ...onCue(rev.isRevealed), fontSize: FONT_SIZE_BODY, lineHeight: 1.25, fontWeight: 700, color: lightCard ? "#0f172a" : "#f8fafc", flex: 1 }}>
                {point}
              </div>
              <IconComponent size={32} color={isFocused ? (lightCard ? lpal.text : pal.text) : (lightCard ? "#64748b" : "#94a3b8")} strokeWidth={1.8} />
            </div>
          );
        })}
      </div>
    );
  }

  if (variant === "spotlight-grid") {
    const [lead, ...supporting] = visible;
    const leadPal = SEMANTIC_CARD_PALETTE[1];
    const leadLight = LIGHT_CONCEPT_PALETTE[1];
    const leadRev = cardReveal(0);
    const leadFocused = leadRev.isRevealed && hasFocus && activePoint === 0;
    const leadDimmed = leadRev.isRevealed && hasFocus && activePoint !== 0;
    return (
      <div
        data-concept-layout="spotlight-grid"
        data-card-surface={lightCard ? "light" : "dark"}
        style={{
          width: "100%",
          maxWidth: 1600,
          minHeight: 460,
          borderRadius: 24,
          padding: "30px 34px",
          border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : `1px solid ${theme.cardBorder || "rgba(148, 163, 184, 0.16)"}`,
          background: lightCard ? "#ffffff" : (theme.cardBg || "rgba(19, 27, 42, 0.94)"),
          boxShadow: lightCard ? "0 24px 60px rgba(0, 0, 0, 0.24)" : "0 24px 60px rgba(0, 0, 0, 0.45)",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          gap: 20,
        }}
      >
        <div
          data-focused={leadFocused ? "true" : "false"}
          data-revealed={leadRev.isRevealed ? "true" : "false"}
          style={{
            display: "flex",
            alignItems: "center",
            gap: 28,
            padding: "26px 30px",
            borderRadius: 20,
            background: lightCard
              ? (leadFocused ? leadLight.bg : "#f8fafc")
              : `linear-gradient(135deg, ${leadPal.bg}, rgba(11,20,40,0.95))`,
            border: lightCard
              ? `2px solid ${leadFocused || !hasFocus ? theme.accent : "#e2e8f0"}`
              : `1.5px solid ${leadFocused || !hasFocus ? `${leadPal.border}99` : `${leadPal.border}44`}`,
            boxShadow: lightCard
              ? (leadFocused ? "0 12px 24px rgba(37, 99, 235, 0.12)" : "0 6px 16px rgba(15, 23, 42, 0.05)")
              : (leadFocused || !hasFocus ? `0 0 28px ${leadPal.glow}` : "0 10px 24px rgba(0,0,0,0.28)"),
            opacity: rowOpacity(revealState, leadRev.isRevealed, leadRev.opacityScale, leadDimmed ? 0.65 : 1),
          }}
        >
          <div
            style={{
              width: 96,
              height: 96,
              borderRadius: 22,
              flexShrink: 0,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              background: lightCard ? "#ffffff" : "rgba(7,13,28,0.92)",
              border: lightCard ? `1.5px solid ${theme.accent}` : `1.5px solid ${leadPal.border}88`,
            }}
          >
            <IconComponent size={48} color={lightCard ? theme.accent : leadPal.text} strokeWidth={1.8} />
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, letterSpacing: 1.4, textTransform: "uppercase", color: lightCard ? leadLight.text : leadPal.text }}>
              Key Takeaway
            </div>
            <div style={{ ...onCue(leadRev.isRevealed), fontSize: FONT_SIZE_BODY, lineHeight: 1.25, fontWeight: 800, color: lightCard ? "#0f172a" : "#f8fafc" }}>{lead || "Overview"}</div>
          </div>
        </div>
        {supporting.length > 0 ? (
          <div style={{ display: "grid", gridTemplateColumns: `repeat(${supporting.length}, 1fr)`, gap: 18 }}>
            {supporting.map((point, index) => {
              const supRev = cardReveal(index + 1);
              const isFocused = supRev.isRevealed && hasFocus && index + 1 === activePoint;
              const isDimmed = supRev.isRevealed && hasFocus && index + 1 !== activePoint;
              const pal = SEMANTIC_CARD_PALETTE[(index + 2) % SEMANTIC_CARD_PALETTE.length];
              const lpal = LIGHT_CONCEPT_PALETTE[(index + 2) % LIGHT_CONCEPT_PALETTE.length];
              return (
                <div
                  key={`${point}-${index}`}
                  data-focused={isFocused ? "true" : "false"}
                  data-revealed={supRev.isRevealed ? "true" : "false"}
                  style={{
                    minHeight: 150,
                    borderRadius: 18,
                    padding: "20px 22px",
                    background: lightCard
                      ? (isFocused ? lpal.bg : "#f8fafc")
                      : (isFocused ? `linear-gradient(180deg, ${pal.bg}, rgba(11,20,40,0.94))` : "rgba(11,20,40,0.88)"),
                    border: lightCard
                      ? `2px solid ${isFocused ? theme.accent : "#e2e8f0"}`
                      : `1.5px solid ${isFocused ? pal.border : `${pal.border}55`}`,
                    boxShadow: lightCard
                      ? (isFocused ? "0 12px 24px rgba(37, 99, 235, 0.12)" : "0 6px 16px rgba(15, 23, 42, 0.05)")
                      : (isFocused ? `0 0 24px ${pal.glow}` : "0 12px 24px rgba(0,0,0,0.3)"),
                    opacity: rowOpacity(revealState, supRev.isRevealed, supRev.opacityScale, isDimmed ? 0.65 : 1),
                    display: "flex",
                    flexDirection: "column",
                    justifyContent: "space-between",
                  }}
                >
                  <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: lightCard ? (isFocused ? "#047857" : lpal.text) : pal.text }}>
                    Takeaway {index + 2}
                  </div>
                  <div style={{ ...onCue(supRev.isRevealed), fontSize: FONT_SIZE_BODY, lineHeight: 1.25, fontWeight: 700, color: lightCard ? "#0f172a" : "#f8fafc" }}>{point}</div>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
    );
  }

  return (
    <div
      data-concept-layout="split-signals"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth: 1600,
        minHeight: 460,
        borderRadius: 24,
        overflow: "hidden",
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : `1px solid ${theme.cardBorder || "rgba(148, 163, 184, 0.16)"}`,
        background: lightCard ? "#ffffff" : (theme.cardBg || "rgba(19, 27, 42, 0.94)"),
        boxShadow: lightCard ? "0 24px 60px rgba(0, 0, 0, 0.24)" : "0 24px 60px rgba(0, 0, 0, 0.45)",
        display: "grid",
        gridTemplateColumns: "220px 1fr",
      }}
    >
      <div
        style={{
          padding: "34px 28px",
          borderRight: lightCard ? "1px solid #e2e8f0" : "1px solid rgba(255,255,255,0.08)",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          background: lightCard ? "#f8fafc" : `radial-gradient(circle at top left, ${theme.accent}24, transparent 58%)`,
        }}
      >
        <div
          style={{
            width: 150,
            height: 150,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            borderRadius: 32,
            border: lightCard ? `1.5px solid ${theme.accent}` : `1.5px solid ${theme.accent}66`,
            background: lightCard ? "#ffffff" : "rgba(11,20,40,0.9)",
            boxShadow: lightCard ? "0 10px 24px rgba(15, 23, 42, 0.08)" : `0 12px 30px rgba(0,0,0,0.35), 0 0 40px ${theme.accent}1a`,
          }}
        >
          <IconComponent size={74} color={theme.accent} strokeWidth={1.6} />
        </div>
        <div style={{ fontSize: FONT_SIZE_SECONDARY, lineHeight: 1.6, color: lightCard ? "#334155" : "rgba(226,232,240,0.88)", fontWeight: 700, letterSpacing: 1.8, textTransform: "uppercase" }}>
          Key Takeaways
        </div>
      </div>
      <div style={{ padding: "34px 32px", display: "grid", gridTemplateColumns: "1fr 1fr", gap: 18 }}>
        {visible.map((point, index) => {
          const rev = cardReveal(index);
          const isFocused = rev.isRevealed && hasFocus && index === activePoint;
          const isDimmed = rev.isRevealed && hasFocus && index !== activePoint;
          const pal = SEMANTIC_CARD_PALETTE[index % SEMANTIC_CARD_PALETTE.length];
          const lpal = LIGHT_CONCEPT_PALETTE[index % LIGHT_CONCEPT_PALETTE.length];
          return (
            <div
              key={`${point}-${index}`}
              data-focused={isFocused ? "true" : "false"}
              data-revealed={rev.isRevealed ? "true" : "false"}
              style={{
                minHeight: 132,
                borderRadius: 18,
                padding: "20px 22px",
                background: lightCard
                  ? (isFocused ? lpal.bg : "#f8fafc")
                  : (isFocused ? `linear-gradient(180deg, ${pal.bg}, rgba(11,20,40,0.94))` : "rgba(11,20,40,0.86)"),
                border: lightCard
                  ? `2px solid ${isFocused ? theme.accent : "#e2e8f0"}`
                  : `1.5px solid ${isFocused ? pal.border : `${pal.border}55`}`,
                boxShadow: lightCard
                  ? (isFocused ? "0 12px 24px rgba(37, 99, 235, 0.12)" : "0 6px 16px rgba(15, 23, 42, 0.05)")
                  : (isFocused ? `0 0 26px ${pal.glow}` : "0 16px 30px rgba(0,0,0,0.28)"),
                opacity: rowOpacity(revealState, rev.isRevealed, rev.opacityScale, isDimmed ? 0.65 : 1),
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
              }}
            >
              <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, letterSpacing: 1.4, textTransform: "uppercase", color: lightCard ? lpal.text : pal.text }}>
                Point {index + 1}
              </div>
              <div style={{ ...onCue(rev.isRevealed), fontSize: FONT_SIZE_BODY, lineHeight: 1.25, fontWeight: 700, color: lightCard ? "#0f172a" : "#f8fafc" }}>{point}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

const DrawioDiagramPanel: React.FC<{ assetPath: string; theme: VideoTheme }> = ({ assetPath, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const scale = spring({
    frame,
    fps,
    config: { damping: 20, stiffness: 100 },
    durationInFrames: 15,
    from: 0.95,
    to: 1,
  });

  return (
    <div
      style={{
        maxWidth: 1600,
        maxHeight: 720,
        borderRadius: 24,
        position: "relative",
        background: "linear-gradient(180deg, rgba(10, 15, 28, 0.72), rgba(6, 10, 18, 0.9))",
        border: `1px solid ${theme.accent}2e`,
        boxShadow: `0 24px 56px rgba(0,0,0,0.5), 0 0 36px ${theme.accent}1a`,
        overflow: "hidden",
        padding: "26px 34px",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        transform: `scale(${scale})`,
      }}
    >
      <Img
        src={toAudioSrc(assetPath)}
        style={{
          width: 1532,
          height: "auto",
          maxHeight: 640,
          objectFit: "contain",
          objectPosition: "center",
          imageRendering: "crisp-edges",
          filter: "drop-shadow(0 18px 28px rgba(0,0,0,0.35))",
        }}
      />
    </div>
  );
};

const DiagramBoard: React.FC<{
  nodes: DiagramNode[];
  edges: DiagramEdge[];
  theme: VideoTheme;
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
}> = ({
  nodes,
  edges,
  theme,
  beat,
  beats,
  sectionStartFrame = 0,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const lightCard = isLightCardTheme(theme);
  const drawProgress = spring({
    frame,
    fps,
    config: { damping: 30, stiffness: 90, mass: 0.9 },
    durationInFrames: 100,
  });

  const hasProgressiveNodes =
    Array.isArray(beats) &&
    beats.some((b) => Array.isArray(b.focal_target?.revealed_node_ids) && b.focal_target!.revealed_node_ids!.length < nodes.length);
  const firstFrameByNode = new Map<string, number>();
  if (hasProgressiveNodes && beats) {
    let lastLocalStart = 0;
    for (const b of beats) {
      const localStart = Math.max(0, Number(b.start_frame || 0) - sectionStartFrame);
      if (localStart > lastLocalStart) lastLocalStart = localStart;
      for (const nid of b.focal_target?.revealed_node_ids || []) {
        if (!firstFrameByNode.has(nid)) {
          firstFrameByNode.set(nid, localStart);
        }
      }
    }
    for (const n of nodes) {
      if (!firstFrameByNode.has(n.id)) firstFrameByNode.set(n.id, lastLocalStart);
    }
  }

  const nodeMap = Object.fromEntries(nodes.map((node) => [node.id, node])) as Record<string, DiagramNode>;
  const nodeIndexMap = Object.fromEntries(nodes.map((node, i) => [node.id, i])) as Record<string, number>;
  const hasElkRoutes = edges.length > 0 && edges.every((e) => Array.isArray(e.points) && e.points.length >= 2);
  const polylineToPath = (pts: Array<{ x: number; y: number }>): string => {
    if (pts.length <= 2) return `M ${pts[0].x} ${pts[0].y} L ${pts[pts.length - 1].x} ${pts[pts.length - 1].y}`;
    const segments = [`M ${pts[0].x} ${pts[0].y}`];
    for (let k = 1; k < pts.length - 1; k++) {
      const p0 = pts[k - 1];
      const p1 = pts[k];
      const p2 = pts[k + 1];
      const d1 = Math.hypot(p1.x - p0.x, p1.y - p0.y);
      const d2 = Math.hypot(p2.x - p1.x, p2.y - p1.y);
      const r = Math.min(14, d1 * 0.35, d2 * 0.35);
      if (r < 2) {
        segments.push(`L ${p1.x} ${p1.y}`);
      } else {
        const ax = p1.x - ((p1.x - p0.x) / d1) * r;
        const ay = p1.y - ((p1.y - p0.y) / d1) * r;
        const bx = p1.x + ((p2.x - p1.x) / d2) * r;
        const by = p1.y + ((p2.y - p1.y) / d2) * r;
        segments.push(`L ${ax} ${ay} Q ${p1.x} ${p1.y} ${bx} ${by}`);
      }
    }
    const last = pts[pts.length - 1];
    segments.push(`L ${last.x} ${last.y}`);
    return segments.join(" ");
  };

  const placedLabelRects: Array<{ x: number; y: number; width: number; height: number }> = [];
  const renderedEdges = edges.map((edge, index) => {
    const from = nodeMap[edge.from];
    const to = nodeMap[edge.to];
    if (!from || !to) {
      return null;
    }

    let basePath: string;
    let midX: number;
    let midY: number;
    let fallbackAnchors: Array<{ x: number; y: number }> | null = null;
    let fallbackMaxW = 260;
    if (edge.points && edge.points.length >= 2) {
      basePath = polylineToPath(trimPathEnd(edge.points, 4));
      if (edge.label_pos) {
        midX = edge.label_pos.x + edge.label_pos.width / 2;
        midY = edge.label_pos.y + edge.label_pos.height / 2;
      } else {
        const midIdx = Math.floor(edge.points.length / 2);
        const pa = edge.points[midIdx - 1] ?? edge.points[0];
        const pb = edge.points[midIdx] ?? edge.points[edge.points.length - 1];
        midX = (pa.x + pb.x) / 2;
        midY = (pa.y + pb.y) / 2;
        fallbackAnchors = [{ x: midX, y: midY }];
      }
    } else {
      const sameRow = to.y + to.height > from.y && to.y < from.y + from.height;
      const sameCol = to.x + to.width > from.x && to.x < from.x + from.width;
      const leftward = !sameCol && to.x + to.width <= from.x;
      // A return arrow past another card goes underneath, so it never looks joined to that card.
      const cardBetween = nodes.some((n) => n.x >= to.x + to.width && n.x + n.width <= from.x &&
        n.y < from.y + from.height / 2 && n.y + n.height > from.y + from.height / 2);
      const rowBackward = sameRow && leftward && !cardBetween;
      const backward = leftward && !rowBackward;
      if (rowBackward) {
        const startX = from.x;
        const startY = from.y + from.height / 2;
        const endX = to.x + to.width + 4;
        const endY = to.y + to.height / 2;
        basePath = `M ${startX} ${startY} L ${endX} ${endY}`;
        midX = (startX + endX) / 2;
        midY = (startY + endY) / 2;
        fallbackAnchors = [{ x: midX, y: midY }, { x: startX + (endX - startX) * 0.35, y: midY }, { x: startX + (endX - startX) * 0.65, y: midY }];
        fallbackMaxW = Math.max(120, Math.min(260, from.x - (to.x + to.width) - 24));
      } else if (sameCol) {
        const down = to.y >= from.y;
        const alignedCenters = Math.abs(from.x + from.width / 2 - (to.x + to.width / 2)) <= 16;
        const cx = (Math.max(from.x, to.x) + Math.min(from.x + from.width, to.x + to.width)) / 2;
        if (alignedCenters) {
          const startY = down ? from.y + from.height : from.y;
          const endY = down ? to.y - 4 : to.y + to.height + 4;
          basePath = `M ${cx} ${startY} L ${cx} ${endY}`;
          midX = cx;
          midY = (startY + endY) / 2;
          fallbackAnchors = [{ x: midX, y: midY }, { x: midX, y: startY + (endY - startY) * 0.35 }, { x: midX, y: startY + (endY - startY) * 0.65 }];
        } else {
          const startX = from.x + from.width / 2;
          const startY = down ? from.y + from.height : from.y;
          const endX = to.x + to.width / 2;
          const endY = down ? to.y - 4 : to.y + to.height + 4;
          const curveX = Math.min(1536, Math.max(from.x + from.width, to.x + to.width) + 44);
          basePath = `M ${startX} ${startY} C ${curveX} ${startY + (endY - startY) * 0.35}, ${curveX} ${startY + (endY - startY) * 0.65}, ${endX} ${endY}`;
          midX = Math.min(1440, curveX + 14);
          midY = (startY + endY) / 2;
          fallbackAnchors = [{ x: midX, y: midY }, { x: midX, y: startY + (endY - startY) * 0.35 }, { x: midX, y: startY + (endY - startY) * 0.65 }];
        }
      } else if (backward) {
        const startX = from.x + from.width / 2;
        const startY = from.y + from.height;
        const endX = to.x + to.width / 2;
        const endY = to.y + to.height + 4;
        const detourY = Math.min(672, Math.max(from.y + from.height, to.y + to.height) + 64);
        basePath = `M ${startX} ${startY} C ${startX} ${detourY}, ${endX} ${detourY}, ${endX} ${endY}`;
        midX = (startX + endX) / 2;
        midY = detourY - 10;
        fallbackAnchors = [{ x: midX, y: midY }, { x: startX + (endX - startX) * 0.35, y: midY }, { x: startX + (endX - startX) * 0.65, y: midY }];
      } else {
        const startX = from.x + from.width;
        const startY = from.y + from.height / 2;
        const endX = to.x - 4;
        const endY = to.y + to.height / 2;
        const horizontal = Math.max(40, (endX - startX) * 0.42);
        const bend = sameRow ? 0 : edge.bend ?? 0;
        basePath = `M ${startX} ${startY} C ${startX + horizontal} ${startY - bend * 0.4}, ${endX - horizontal} ${endY - bend * 0.4}, ${endX} ${endY}`;
        midX = (startX + endX) / 2;
        midY = (startY + endY) / 2 - bend * 0.35;
        fallbackAnchors = [{ x: midX, y: midY }, { x: startX + (endX - startX) * 0.35, y: midY }, { x: startX + (endX - startX) * 0.65, y: midY }];
        fallbackMaxW = Math.max(120, Math.min(260, to.x - (from.x + from.width) - 24));
      }
    }

    const edgeProgress = interpolate(
      drawProgress,
      [index / edges.length, (index + 0.92) / edges.length],
      [0, 1],
      { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
    );
    const dash = evolvePath(edgeProgress, basePath);
    const activeId = beat?.focal_target?.active_node_id;
    const revealedIds = beat?.focal_target?.revealed_node_ids;
    const edgeRevealed = !revealedIds || (revealedIds.includes(edge.from) && revealedIds.includes(edge.to));
    const edgeIncident = Boolean(activeId && (edge.from === activeId || edge.to === activeId));
    const fromStyle = resolveDiagramNodeStyle(from, nodeIndexMap[from.id] ?? index, lightCard);
    const edgeColor = edgeIncident ? (lightCard ? "#2563eb" : "#38bdf8") : fromStyle.border;
    const markerId = edgeIncident ? "diag-arrow-active" : fromStyle.marker;

    let pulsePoint: { x: number; y: number } | null = null;
    const action = beat?.action;
    const travel = action ? (frame + sectionStartFrame - action.frame) / 10 : 0;
    if (edgeRevealed && (action ? action.kind === "transfer" && action.from_id === edge.from &&
        activeId === edge.to && travel >= 0 && travel <= 1 : edgeProgress > 0.85)) {
      try {
        const totalLen = getLength(basePath);
        if (Number.isFinite(totalLen) && totalLen > 4) {
          const pulseT = action ? travel : (frame * 0.022 + index * 0.27) % 1;
          const pt = getPointAtLength(basePath, pulseT * totalLen);
          if (pt && Number.isFinite(pt.x) && Number.isFinite(pt.y)) {
            pulsePoint = { x: pt.x, y: pt.y };
          }
        }
      } catch {
        pulsePoint = null;
      }
    }

    const pillLines = edge.label
      ? splitEdgePillLines(
          edge.label,
          edge.label_pos ? Infinity : Math.max(88, Math.min(260, fallbackMaxW)),
          Boolean(edge.label_pos && edge.label_pos.height >= 64),
        )
      : [];
    const pillRect = (() => {
      if (edge.label_pos) {
        const cleanElRect =
          !nodes.some((n) => diagramBoxesOverlap(edge.label_pos!, n, 4)) &&
          !placedLabelRects.some((p) => diagramBoxesOverlap(edge.label_pos!, p, 4));
        if (cleanElRect) {
          placedLabelRects.push(edge.label_pos);
          return edge.label_pos;
        }
      }
      if (!edge.label || pillLines.length === 0) {
        return { x: Math.round(midX - 44), y: Math.round(midY - 23), width: 88, height: 46 };
      }
      const maxLinePx = Math.max(40, ...pillLines.map((l) => estimatePillTextWidthPx(l)));
      const w = Math.max(88, Math.ceil(maxLinePx + 32));
      const h = pillLines.length > 1 ? 74 : 46;
      const chosen = resolveNonOverlappingPillRect(
        fallbackAnchors || [{ x: midX, y: midY }],
        w,
        h,
        nodes,
        placedLabelRects,
      );
      placedLabelRects.push(chosen);
      return chosen;
    })();

    return {
      edge,
      basePath,
      dash,
      edgeProgress,
      edgeRevealed,
      edgeIncident,
      edgeColor,
      markerId,
      pulsePoint,
      pillLines,
      pillRect,
    };
  });

  const activeTonePalette = lightCard ? LIGHT_DIAGRAM_TONE_STYLES : DIAGRAM_TONE_STYLES;

  return (
    <div
      data-diagram-engine={hasElkRoutes ? "elkjs" : "layered-fallback"}
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: 1600,
        height: 700,
        maxWidth: "100%",
        borderRadius: 24,
        position: "relative",
        background: lightCard ? "#ffffff" : (theme.cardBg || "rgba(19, 27, 42, 0.94)"),
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : `1px solid ${theme.cardBorder || "rgba(148, 163, 184, 0.16)"}`,
        boxShadow: lightCard
          ? "0 24px 60px rgba(0, 0, 0, 0.24)"
          : "0 24px 60px rgba(0, 0, 0, 0.45)",
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage: `radial-gradient(${lightCard ? "rgba(15, 23, 42, 0.10)" : "rgba(148, 163, 184, 0.16)"} 1px, transparent 1px)`,
          backgroundSize: "28px 28px",
        }}
      />

      <svg width="1600" height="700" viewBox="0 0 1600 700" style={{ position: "absolute", inset: 0, zIndex: 1 }}>
        <title>Diagram board</title>
        <defs>
          {(
            [
              ["diag-arrow-active", lightCard ? "#2563eb" : "#38bdf8"],
              ["diag-arrow-control", activeTonePalette.control.border],
              ["diag-arrow-infra", activeTonePalette.infra.border],
              ["diag-arrow-workload", activeTonePalette.workload.border],
              ["diag-arrow-amber", activeTonePalette.amber.border],
            ] as const
          ).map(([markerId, fillColor]) => (
            <marker
              key={markerId}
              id={markerId}
              viewBox="0 0 10 10"
              refX="8.5"
              refY="5"
              markerWidth="8"
              markerHeight="8"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill={fillColor} />
            </marker>
          ))}
        </defs>

        {DIAGRAM_CORNER_TICKS.map((d, idx) => (
          <path
            key={idx}
            d={d}
            fill="none"
            stroke={lightCard ? "rgba(37, 99, 235, 0.35)" : "rgba(56, 189, 248, 0.45)"}
            strokeWidth={2}
            strokeLinecap="square"
          />
        ))}

        {renderedEdges.map((item) => {
          if (!item) return null;
          const { edge, basePath, dash, edgeProgress, edgeRevealed, edgeIncident, edgeColor, markerId, pulsePoint } = item;
          return (
            <g key={edge.id} style={{ opacity: edgeRevealed ? 1 : (hasProgressiveNodes ? 0 : 0.36) }}>
              <path
                d={basePath}
                fill="none"
                stroke={edgeColor}
                strokeWidth={edgeIncident ? 10 : 6}
                opacity={edgeIncident ? 0.22 : 0.08}
                strokeDasharray={dash.strokeDasharray}
                strokeDashoffset={dash.strokeDashoffset}
                strokeLinecap="round"
              />
              <path
                d={basePath}
                fill="none"
                stroke={edgeColor}
                strokeWidth={edgeIncident ? 3.5 : 2.5}
                strokeDasharray={dash.strokeDasharray}
                strokeDashoffset={dash.strokeDashoffset}
                strokeLinecap="round"
                markerEnd={edgeProgress > 0.85 ? `url(#${markerId})` : undefined}
              />
              {pulsePoint ? (
                <g>
                  <circle cx={pulsePoint.x} cy={pulsePoint.y} r={9} fill={edgeColor} opacity={0.28} />
                  <circle cx={pulsePoint.x} cy={pulsePoint.y} r={4.5} fill="#f8fafc" stroke={edgeColor} strokeWidth={2} />
                </g>
              ) : null}
            </g>
          );
        })}
      </svg>

      {nodes.map((node, index) => {
        const nodeProgress = interpolate(
          drawProgress,
          [index / nodes.length, (index + 0.8) / nodes.length],
          [0, 1],
          { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
        );
        const toneStyle = resolveDiagramNodeStyle(node, index, lightCard);
        const isActive = beat?.focal_target?.active_node_id === node.id;
        const isRevealed = !beat?.focal_target?.revealed_node_ids || beat.focal_target.revealed_node_ids.includes(node.id);
        const revealStart = firstFrameByNode.get(node.id) ?? 0;
        const progressiveOpacity = hasProgressiveNodes
          ? rowOpacity({ progressive: true }, isRevealed, interpolate(frame, [revealStart, revealStart + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }))
          : (nodeProgress * (isRevealed ? 1 : 0.44));
        const progressiveTranslate = hasProgressiveNodes ? 0 : interpolate(nodeProgress, [0, 1], [18, 0]);
        const progressiveScale = hasProgressiveNodes ? 1 : interpolate(nodeProgress, [0, 1], [0.95, 1]);
        const stepTag = String(index + 1).padStart(2, "0");

        return (
          <div
            key={node.id}
            data-node-id={node.id}
            data-focused={isActive ? "true" : "false"}
            data-revealed={isRevealed ? "true" : "false"}
            style={{
              position: "absolute",
              left: node.x,
              top: node.y,
              width: node.width,
              height: node.height,
              zIndex: 2,
              boxSizing: "border-box",
              borderRadius: 18,
              overflow: "hidden",
              border: isActive
                ? `2.5px solid ${toneStyle.border}`
                : isRevealed
                  ? `1.5px solid ${toneStyle.border}88`
                  : `1.5px solid ${toneStyle.border}44`,
              background: toneStyle.bg,
              boxShadow: lightCard
                ? (isActive
                    ? `0 14px 28px ${toneStyle.glow}`
                    : "0 6px 16px rgba(15, 23, 42, 0.08)")
                : (isActive
                    ? `0 0 32px ${toneStyle.glow}, 0 18px 36px rgba(0,0,0,0.55), inset 0 1px 0 rgba(255,255,255,0.18)`
                    : "0 14px 28px rgba(0,0,0,0.45), inset 0 1px 0 rgba(255,255,255,0.08)"),
              display: "flex",
              alignItems: "stretch",
              justifyContent: "space-between",
              flexDirection: "column",
              color: lightCard ? "#0f172a" : "#f8fafc",
              fontSize: FONT_SIZE_BODY,
              fontWeight: 700,
              fontFamily: dmSansFontFamily,
              letterSpacing: 0.2,
              padding: "16px 20px",
              transform: `translateY(${progressiveTranslate}px) scale(${progressiveScale})`,
              opacity: progressiveOpacity,
            }}
          >
            <div
              style={{
                position: "absolute",
                top: 0,
                left: 0,
                right: 0,
                height: 3,
                background: toneStyle.border,
                opacity: isActive ? 1 : 0.72,
              }}
            />
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "2px 12px",
                  borderRadius: 999,
                  border: `1px solid ${toneStyle.border}88`,
                  background: toneStyle.pillBg,
                  fontSize: 22,
                  fontWeight: 700,
                  textTransform: "uppercase",
                  letterSpacing: 1.0,
                  whiteSpace: "nowrap",
                  color: toneStyle.pillText,
                }}
              >
                {isActive ? (
                  <span
                    style={{
                      width: 8,
                      height: 8,
                      borderRadius: 999,
                      background: toneStyle.border,
                      boxShadow: lightCard ? "none" : `0 0 10px ${toneStyle.border}`,
                    }}
                  />
                ) : null}
                <span>{isActive ? "Focus" : toneStyle.roleLabel}</span>
              </div>
              <span
                style={{
                  fontFamily: jetBrainsFontFamily,
                  fontSize: 22,
                  fontWeight: 700,
                  flexShrink: 0,
                  color: lightCard ? "#64748b" : "rgba(226, 232, 240, 0.56)",
                }}
              >
                {stepTag}
              </span>
            </div>
            <div style={{ lineHeight: 1.12 }}>{node.label}</div>
          </div>
        );
      })}

      <svg
        width="1600"
        height="700"
        viewBox="0 0 1600 700"
        data-diagram-labels-overlay="true"
        style={{ position: "absolute", inset: 0, zIndex: 4, pointerEvents: "none" }}
      >
        {renderedEdges.map((item) => {
          if (!item || !item.edge.label || item.pillLines.length === 0) return null;
          const { edge, edgeProgress, edgeRevealed, edgeIncident, edgeColor, pillLines, pillRect } = item;
          const cx = pillRect.x + pillRect.width / 2;
          const cy = pillRect.y + pillRect.height / 2;
          const twoLines = pillLines.length > 1;
          return (
            <g key={`${edge.id}-label`} style={{ opacity: edgeRevealed && edgeProgress > 0.72 ? 1 : 0 }}>
              <rect
                x={pillRect.x}
                y={pillRect.y}
                width={pillRect.width}
                height={pillRect.height}
                rx={14}
                fill={lightCard ? "#ffffff" : "#071022"}
                fillOpacity={lightCard ? 0.98 : 0.96}
                stroke={edgeIncident ? edgeColor : `${edgeColor}aa`}
                strokeWidth={1.6}
              />
              <text
                x={cx}
                y={twoLines ? cy - 3 : cy + 9}
                fill={lightCard ? "#0f172a" : "#f8fafc"}
                fontSize={FONT_SIZE_SECONDARY}
                fontWeight={700}
                fontFamily={dmSansFontFamily}
                textAnchor="middle"
                style={{ letterSpacing: 0.25 }}
              >
                {twoLines ? (
                  <>
                    <tspan x={cx} dy="-0.15em">{pillLines[0]}</tspan>
                    <tspan x={cx} dy="1.15em">{pillLines[1]}</tspan>
                  </>
                ) : (
                  pillLines[0]
                )}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
};

const renderHighlightedCode = (line: string, lang: string): React.ReactNode => {
  const tokenPattern = /(\b(?:const|let|function|return|if|else|import|from|def|class|for|while|resource|provider|variable|locals|terraform|output|module|export|set|apiVersion|kind|metadata|spec|policy|true|false|null)\b|#[^\n]*|\/\/[^\n]*|"[^"]*"|'[^']*'|\b\d+(?:\.\d+)?\b)/g;
  const parts = line.split(tokenPattern).filter((part) => part.length > 0);
  return parts.map((part, index) => {
    let color = "#f1f5f9";
    if (/^#[^\n]*$|^\/\//.test(part)) color = "#a5b4fc";
    else if (/^"[^"]*"$|^'[^']*'$/.test(part)) color = "#7dd3fc";
    else if (/^\d/.test(part)) color = "#93c5fd";
    else if (/\b(?:const|let|function|return|if|else|import|from|def|class|for|while|export|set)\b/.test(part)) color = "#fb7185";
    else if (/\b(?:resource|provider|variable|locals|terraform|output|module)\b/.test(part)) color = "#fde68a";
    else if (/\b(?:apiVersion|kind|metadata|spec|policy|true|false|null)\b/.test(part)) color = "#c4b5fd";
    return <span key={`${lang}-${index}-${part}`} style={{ color }}>{part}</span>;
  });
};

const CodeBlock: React.FC<{
  code: string;
  theme: VideoTheme;
  keyPoints: string[];
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
  precomputedTokens?: PrecomputedCodeTokens;
  callouts?: Array<{ line: number; label: string; tone?: "risk" | "accent" | "info" }>;
}> = ({ code, theme, keyPoints, beat, beats, sectionStartFrame = 0, precomputedTokens, callouts = [] }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: { damping: 24, stiffness: 110, mass: 0.7 },
  });

  const focus = Math.max(0, (beat?.focal_target?.start_line ?? (Math.floor(frame / 150) * 6 + 1)) - 1);
  if (beat?.focal_target?.end_line !== undefined && beat.focal_target.end_line > code.split("\n").length) throw new Error("Source-line focus exceeds source");
  const window = lineWindow(code, focus);
  const lines = window.lines;
  requireTextDensity(lines.join("\n"), 1430, FONT_SIZE_BODY, 10);
  const validatedShiki = validatePrecomputedCodeTokens(precomputedTokens, code);

  let lang = validatedShiki?.language ?? "CODE";
  if (!validatedShiki) {
    const trimmedCode = code.trim();
    const lowerCode = code.toLowerCase();
    if (isYamlLikeCode(code)) lang = "YAML";
    else if (/\b(resource|provider|variable|terraform|locals)\s+["{]/.test(lowerCode)) lang = "HCL";
    else if (/^\s*from\s+\S+/i.test(code) && /\b(run|cmd|copy|entrypoint)\b|\bas\b/i.test(lowerCode)) lang = "DOCKERFILE";
    else if (/\b(def |import |async\s+def\b|class\s+\w+\s*[:(])/.test(lowerCode) || /\bfrom\s+[a-z0-9_.]+\s+import\b/i.test(code)) lang = "PYTHON";
    else if (/\b(function\s+\w+|const\s+\w+\s*=|let\s+\w+\s*=|interface\s+\w+|export\s+)/.test(lowerCode) || lowerCode.includes("=>")) lang = "TYPESCRIPT";
    else if (/\b(func\s+\w+|package\s+\w+)\b/.test(lowerCode)) lang = "GO";
    else if (/\b(fn\s+\w+|let\s+mut\b|impl\s+\w+)/.test(lowerCode)) lang = "RUST";
    else if (/\b(select\s+.+\s+from\b|create\s+table\b|insert\s+into\b)/i.test(code)) lang = "SQL";
    else if (/^#!\/|\b(echo\s+|npm\s+|curl\s+|kubectl\s+|docker\s+|podman\s+)/m.test(lowerCode)) lang = "BASH";
    else if (/^\[[a-z0-9_.-]+\]/m.test(lowerCode) && code.includes("=")) lang = "TOML";
    else if (/^\s*[\{\[]/.test(trimmedCode) && (code.includes('":') || code.includes("':"))) lang = "JSON";
  }

  return (
    <div
      data-highlight-engine={validatedShiki ? "shiki" : "fallback"}
      style={{
        background: "rgba(13, 17, 23, 0.94)",
        backdropFilter: "blur(12px)",
        borderRadius: 24,
        padding: "36px 0 28px",
        boxShadow: `inset 0 1px 0 rgba(255,255,255,0.12), 0 24px 48px rgba(0,0,0,0.65), 0 0 0 1px ${theme.accent}33`,
        fontFamily: jetBrainsFontFamily,
        fontSize: FONT_SIZE_BODY,
        lineHeight: 1.25,
        color: "#f1f5f9",
        position: "relative",
        overflow: "hidden",
        transform: `translateY(${interpolate(enter, [0, 1], [20, 0])}px)`,
        opacity: enter,
        width: "100%",
        maxWidth: 1600,
        minHeight: 590,
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        border: `1px solid rgba(255,255,255,0.08)`,
      }}
    >
      <div
        style={{
          position: "absolute",
          top: 0,
          right: 40,
          background: `${theme.accent}28`,
          padding: "8px 20px",
          borderBottomLeftRadius: 16,
          borderBottomRightRadius: 16,
          fontSize: FONT_SIZE_SECONDARY,
          fontWeight: 700,
          letterSpacing: 2,
          color: theme.accent,
          border: `1px solid ${theme.accent}55`,
          borderTop: "none",
        }}
      >
        {lang}
      </div>
      <div style={{ minHeight: 376, display: "flex", flexDirection: "column", justifyContent: "flex-start" }}>
      {lines.map((line, i) => {
        const sourceIndex = window.start + i;
        const active = sourceIndex >= focus && sourceIndex < (beat?.focal_target?.end_line ?? focus + 1);
        const callout = callouts.find((c) => c.line === sourceIndex + 1);
        const calloutTone =
          callout?.tone === "risk"
            ? { bg: "rgba(239, 68, 68, 0.20)", border: "#ef4444", text: "#fca5a5" }
            : callout?.tone === "accent"
              ? { bg: `${theme.accent}26`, border: theme.accent, text: "#dbeafe" }
              : { bg: "rgba(59, 130, 246, 0.20)", border: "#3b82f6", text: "#bfdbfe" };
        return (
          <ProgressiveFocus key={sourceIndex} active={active} accent={theme.accent}>
          <div data-source-line={sourceIndex + 1} style={{ display: "flex", alignItems: "center", gap: 16, padding: "0 40px" }}>
            <div
              style={{
                width: 56,
                textAlign: "right",
                paddingRight: 24,
                color: active ? theme.accent : "#cbd5e1",
                fontWeight: active ? 700 : 500,
                fontSize: FONT_SIZE_SECONDARY,
                flexShrink: 0,
                userSelect: "none",
              }}
            >
              {sourceIndex + 1}
            </div>
            <div style={{ color: "#f1f5f9", whiteSpace: "pre-wrap", overflowWrap: "anywhere", tabSize: 2, flex: 1, minWidth: 0 }}>
              {validatedShiki
                ? (validatedShiki.lines[sourceIndex].length > 0
                    ? validatedShiki.lines[sourceIndex].map((tok, ti) => (
                        <span
                          key={`${sourceIndex}-${ti}`}
                          style={{
                            color: tok.color,
                            fontWeight: tok.bold ? 700 : undefined,
                            fontStyle: tok.italic ? "italic" : undefined,
                          }}
                        >
                          {tok.c}
                        </span>
                      ))
                    : " ")
                : (line ? renderHighlightedCode(line, lang) : " ")}
            </div>
            {callout ? (
              <div
                data-code-callout-line={sourceIndex + 1}
                style={{
                  padding: "4px 14px",
                  borderRadius: 999,
                  background: calloutTone.bg,
                  border: `1px solid ${calloutTone.border}88`,
                  color: calloutTone.text,
                  fontSize: FONT_SIZE_SECONDARY,
                  fontWeight: 700,
                  fontFamily: dmSansFontFamily,
                  flexShrink: 0,
                }}
              >
                {callout.label}
              </div>
            ) : null}
          </div>
          </ProgressiveFocus>
        );
      })}
      </div>
      <div>
        <div style={{ padding: "12px 40px 0", color: "#cbd5e1", fontSize: FONT_SIZE_SECONDARY }}>
          Lines {window.start + 1}–{window.end} / {window.total} · exact source, focus window
        </div>
        <div style={{ padding: "14px 34px 0" }}>
          <InsightList points={keyPoints} theme={theme} compact activeIndex={beat?.focal_target?.key_point_index} beats={beats} sectionStartFrame={sectionStartFrame} />
        </div>
      </div>
    </div>
  );
};

const visualHintPillStyle = (accent: string): React.CSSProperties => ({
  display: "inline-flex",
  alignItems: "center",
  alignSelf: "flex-start",
  padding: "6px 18px",
  borderRadius: 999,
  border: `1.5px solid ${accent}77`,
  background: `${accent}18`,
  fontSize: FONT_SIZE_SECONDARY,
  fontWeight: 700,
  letterSpacing: 1.6,
  textTransform: "uppercase",
  color: accent,
});

export const SectionVisual: React.FC<{
  section: AgentVideoSection;
  continuity?: ReturnType<typeof conceptContinuity>[number];
  shape?: MeterShape;
  theme: VideoTheme;
  topic: string;
  sectionStartFrame: number;
  sectionDurationFrames?: number;
  sectionIndex?: number;
  totalSections?: number;
  evidence: VisualEvidence[];
  receipts?: EvidenceShotReceipt[];
  editorialStyle?: boolean;
  designSystem?: DesignSystemName;
}> = ({
  section,
  continuity,
  shape,
  theme,
  topic,
  sectionStartFrame,
  sectionDurationFrames,
  sectionIndex = 0,
  totalSections = 5,
  evidence,
  receipts,
  editorialStyle = false,
  designSystem,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const cameraBeat = activeVisualBeat(section.beats, sectionStartFrame + frame);
  const beatIndex = cameraBeat && section.beats ? section.beats.indexOf(cameraBeat) : -1;
  const prevBeat = beatIndex > 0 && section.beats ? section.beats[beatIndex - 1] : undefined;
  const beatStart = cameraBeat ? cameraBeat.start_frame - sectionStartFrame : 0;
  const beatDuration = cameraBeat ? cameraBeat.end_frame - cameraBeat.start_frame : 1;
  const focusBeats = narratedFocus(section.beats, section.narration_cues, section.diagram_nodes);
  const beat = activeVisualBeat(focusBeats, sectionStartFrame + frame);
  requireTextDensity(stripEditorialMarkup(section.section_title), 1280, FONT_SIZE_HEADING, 2);

  const enter = spring({
    frame,
    fps,
    config: { damping: 24, stiffness: 110, mass: 0.7 },
  });

  const context = `${topic} ${section.section_title} ${section.text} ${section.visual_hint}`.toLowerCase();
  const hasCode = Boolean(section.code);
  const visualHint = section.visual_hint.toLowerCase();
  const commandList = extractTerminalCommands(section);
  const diagramPlan = buildDiagramPlan(section);
  const diagramMode = diagramPlan.nodes.length >= 2 && diagramPlan.edges.length > 0;
  const hasBeatAnimatedGraph = diagramMode && Boolean(section.beats?.some((b) => (b.scene ?? b.beat_type) === "diagram-reveal-node"));
  const hasDiagramAsset = Boolean(section.diagram_asset_path?.trim()) && (
    section.diagram_mode === "static_asset" ||
    (!hasBeatAnimatedGraph && section.diagram_mode !== "animated_graph" && !diagramMode)
  );
  const terminalMode =
    commandList.length > 0 &&
    (visualHint === "terminal" ||
      Boolean(section.command_list && section.command_list.length > 0) ||
      hasTerminalSyntax(`${section.code || ""}\n${section.text}`) ||
      (visualHint === "workflow" && /command|cli|shell|script|automation/.test(context)));
  const configMode =
    isYamlLikeCode(section.code || "") ||
    Boolean(section.config_snippet && section.config_snippet.trim().length > 0);
  const configCode = beat?.focal_target?.source_field === "code" ? (section.code || "") : (section.config_snippet || section.code || "");
  const toolLabel = detectToolLabel(commandList);
  const keyPoints = buildKeyPoints(section);
  const stingerMode = Boolean(section.stinger_data?.chapter_title?.trim());
  const statContrastMode = Boolean(section.stat_contrast?.before_value?.trim() && section.stat_contrast?.after_value?.trim());
  const quoteWallMode = Boolean(section.quote_wall && section.quote_wall.length >= 1);
  const scoreboardMode = Boolean(section.scoreboard?.rounds && section.scoreboard.rounds.length >= 1);
  const metaphorMode = Boolean(section.metaphor?.headline?.trim());
  const editorialSplitMode = Boolean(section.editorial_clipping?.excerpt?.trim());
  const benchmarkMode = Boolean(section.benchmark_chart?.items && section.benchmark_chart.items.length >= 2);
  const leaderboardMode = Boolean(section.leaderboard_items && section.leaderboard_items.length >= 2);
  const scorecardMode = Boolean(section.metric_cards && section.metric_cards.length >= 2);
  const tableMode = visualHint === "table" && Boolean(section.table_headers?.length && section.table_rows?.length);
  const comparisonMode = visualHint === "comparison" && Boolean(section.comparison_items?.length);
  // Until the voice reaches a panel's first entry the panel would be an empty frame.
  const panelEntries = statContrastMode ? 2 : tableMode ? section.table_rows!.length : comparisonMode ? section.comparison_items!.length : 0;
  const panelReveal = computeProgressiveReveal(focusBeats, sectionStartFrame, "focus_index", panelEntries);
  const lead = panelReveal.progressive && frame < panelReveal.minFirstFrame
    ? leadIn(section.text, section.beats, sectionStartFrame, panelReveal.minFirstFrame) : undefined;
  const conceptMode =
    !diagramMode &&
    !hasDiagramAsset &&
    !stingerMode &&
    !statContrastMode &&
    !quoteWallMode &&
    !scoreboardMode &&
    !metaphorMode &&
    !editorialSplitMode &&
    !benchmarkMode &&
    !leaderboardMode &&
    !scorecardMode &&
    !terminalMode &&
    !configMode &&
    !hasCode &&
    !tableMode &&
    !comparisonMode;
  const conceptVariants: ConceptLayoutVariant[] = ["split-signals", "spotlight-grid", "step-timeline"];
  const conceptVariant: ConceptLayoutVariant = section.layout_variant ?? conceptVariants[sectionIndex % conceptVariants.length];
  const lightCard = isLightCardTheme(theme);
  const headlineAccent = theme.headlineItalicColor || theme.secondaryAccent || theme.accent;
  const citationColor = theme.surfaceMode === "cobalt_studio" ? "rgba(241, 245, 249, 0.88)" : "#94a3b8";
  const scene = beat?.scene ?? beat?.beat_type;
  // The opening object stays in view. A generic flow must not replace it.
  const activeMotionScene: MotionSceneName | undefined = section.device_demo ? undefined :
    (scene && (MOTION_SCENES as readonly string[]).includes(scene) ? (scene as MotionSceneName) : undefined) ??
    (!beat && conceptMode && section.motion_scene && (MOTION_SCENES as readonly string[]).includes(section.motion_scene)
      ? section.motion_scene
      : undefined);

  if (scene === "quote-card" || scene === "kinetic-stat" || scene === "evidence-shot") {
    const target = beat?.focal_target;
    const linked = evidence.filter(e => e.claim_id === target?.claim_id && (!target.source_id || e.source_id === target.source_id));
    // Prefer the exact excerpt. If no excerpt matches, let the card reject the
    // invalid target so the render check can send it back for repair.
    const item = linked.find(e => (!target?.stat_value || e.stat_values.includes(target.stat_value)) &&
      (!target?.quote_text || e.excerpt.includes(target.quote_text))) ?? linked[0];
    const receipt = findPreviewReceipt(receipts, target, item);
    return <AbsoluteFill style={{ padding: "48px 96px 24px", display: "flex", flexDirection: "column", gap: 12 }}>
      <h1 style={{ margin: 0, fontSize: FONT_SIZE_HEADING }}>
        <EditorialHeadline
          motionAccent={isLightCardTheme(theme) ? undefined : theme.accent}
          text={section.section_title}
          sansFontFamily={dmSansFontFamily}
          serifFontFamily={serifFontFamilyFallback}
          accentColor={headlineAccent}
        />
      </h1>
      {section.content_kind === "illustrative" ? (
        <div data-visual-hint style={visualHintPillStyle(theme.accent)}>
          Illustrative example
        </div>
      ) : null}
      <CameraFrame motion={beat?.camera_motion} prevMotion={prevBeat?.camera_motion} beatStart={beatStart} duration={beatDuration}>
        {!item ? <div data-evidence-missing style={{ fontSize: FONT_SIZE_BODY }}>Evidence unavailable · preview only</div> :
          scene === "evidence-shot" && receipt && evidenceShotLayout(receipt) ? <EvidenceShot receipt={receipt} accent={theme.accent} beatStart={beatStart} /> :
          scene === "quote-card" || scene === "evidence-shot" ? <QuoteCard evidence={item} quote={target?.quote_text || item.excerpt} accent={theme.accent} lightCard={lightCard} /> : (() => {
            const rawVal = target?.stat_value || "";
            const formattedVal = /^\d{5,}$/.test(rawVal.trim()) ? rawVal.trim().replace(/\B(?=(\d{3})+(?!\d))/g, ",") : rawVal.trim();
            const matchedPoint = rawVal
              ? keyPoints.find((kp) => kp.includes(rawVal.trim()) || (formattedVal && kp.includes(formattedVal)))
              : undefined;
            const statLabel = matchedPoint || stripEditorialMarkup(section.section_title);
            return <KineticStat evidence={item} value={rawVal} label={statLabel} accent={theme.accent} lightCard={lightCard} />;
          })()}
      </CameraFrame>
    </AbsoluteFill>;
  }

  if (!activeMotionScene && (diagramMode || hasDiagramAsset)) {
    return (
      <AbsoluteFill style={{ padding: "36px 96px 84px", display: "flex", flexDirection: "column", alignItems: "center", gap: 12 }}>
        <div
          style={{
            flex: "0 0 auto",
            display: "flex",
            flexDirection: "row",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 28,
            width: SAFE_FRAME.width,
            zIndex: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 20, flex: 1, minWidth: 0 }}>
            {designSystem === "clean_keynote" ? (
              <div data-design-chrome="clean_keynote" style={{ width: 6, height: 48, borderRadius: 999, background: theme.accent, flexShrink: 0 }} />
            ) : (
              <TopicIcon iconName={section.visual_icon} theme={theme} />
            )}
            <h1
              style={{
                margin: 0,
                fontSize: FONT_SIZE_HEADING,
                lineHeight: 1.06,
                letterSpacing: -0.8,
                fontWeight: 700,
                color: "#ffffff",
                fontFamily: dmSansFontFamily,
                transform: `translateY(${interpolate(enter, [0, 1], [22, 0])}px)`,
                opacity: enter,
                textShadow: "0 12px 28px rgba(0,0,0,0.45)",
                flex: 1,
                minWidth: 0,
              }}
            >
              <EditorialHeadline
                motionAccent={isLightCardTheme(theme) ? undefined : theme.accent}
                text={section.section_title}
                sansFontFamily={dmSansFontFamily}
                serifFontFamily={serifFontFamilyFallback}
                accentColor={headlineAccent}
              />
            </h1>
          </div>
          {section.cable_demo && <CableDemo times={section.cable_demo} now={sectionStartFrame + frame} />}
          {section.content_kind === "illustrative" ? (
            <div data-visual-hint style={{ ...visualHintPillStyle(theme.accent), alignSelf: "center", flexShrink: 0 }}>
              Illustrative example
            </div>
          ) : null}
        </div>

        <div style={{ flex: 1, minHeight: 0, display: "flex", justifyContent: "center", alignItems: "center", zIndex: 10 }}>
          <CameraFrame motion={beat?.camera_motion} prevMotion={prevBeat?.camera_motion} beatStart={beatStart} duration={beatDuration}>
            {hasDiagramAsset ? (
              <DrawioDiagramPanel assetPath={section.diagram_asset_path || ""} theme={theme} />
            ) : (
              <DiagramBoard nodes={diagramPlan.nodes} edges={diagramPlan.edges} theme={theme} beat={beat} beats={focusBeats} sectionStartFrame={sectionStartFrame} />
            )}
          </CameraFrame>
        </div>
        {section.source_citation ? (
          <div
            data-source-citation
            style={{
              width: SAFE_FRAME.width,
              textAlign: "left",
              fontSize: FONT_SIZE_SECONDARY,
              color: citationColor,
              fontFamily: dmSansFontFamily,
              paddingTop: 4,
              zIndex: 10,
            }}
          >
            • {section.source_citation}
          </div>
        ) : null}
      </AbsoluteFill>
    );
  }

  return (
    <AbsoluteFill style={{ padding: "48px 96px 24px", display: "flex", flexDirection: "column", alignItems: "center", gap: 12 }}>
        <div
          style={{
            flex: "0 0 auto",
            display: "flex",
            flexDirection: "row",
            gap: 28,
            zIndex: 10,
            alignItems: "center",
            width: SAFE_FRAME.width,
            textAlign: "left",
            paddingBottom: designSystem === "editorial_magazine" ? 10 : 0,
            borderBottom: designSystem === "editorial_magazine" ? "1px solid rgba(148, 163, 184, 0.22)" : undefined,
          }}
        >
        {designSystem === "clean_keynote" ? (
          <div data-design-chrome="clean_keynote" style={{ width: 6, height: 48, borderRadius: 999, background: theme.accent, flexShrink: 0 }} />
        ) : (
          <TopicIcon iconName={section.visual_icon} theme={theme} />
        )}
        <h1
          style={{
            margin: 0,
            fontSize: !lightCard && stripEditorialMarkup(section.section_title).length <= 32 ? 76 : FONT_SIZE_HEADING,
            flex: 1,
            lineHeight: 1.1,
            letterSpacing: -1,
            fontWeight: 700,
            color: "#ffffff",
            fontFamily: dmSansFontFamily,
            transform: `translateY(${interpolate(enter, [0, 1], [40, 0])}px)`,
            opacity: enter,
            textShadow: `0 10px 30px rgba(0,0,0,0.5)`,
          }}
        >
          <EditorialHeadline
            motionAccent={isLightCardTheme(theme) ? undefined : theme.accent}
            text={section.section_title}
            sansFontFamily={dmSansFontFamily}
            serifFontFamily={serifFontFamilyFallback}
            accentColor={headlineAccent}
          />
        </h1>
        {section.content_kind === "illustrative" ? (
          <div data-visual-hint style={{ ...(editorialStyle ? { ...visualHintPillStyle("#94a3b8"), background: "rgba(148, 163, 184, 0.08)", border: "1px solid rgba(148, 163, 184, 0.25)" } : visualHintPillStyle(theme.accent)), alignSelf: "center" }}>
            Illustrative example
          </div>
        ) : null}
      </div>

      <CameraFrame motion={beat?.camera_motion} prevMotion={prevBeat?.camera_motion} beatStart={beatStart} duration={beatDuration}>
        {activeMotionScene ? (() => {
          const stages = normalizeMotionStages(section.diagram_nodes, keyPoints, section.section_title, activeMotionScene);
          if (activeMotionScene === "motion-request-flow" && beat?.spoken_focus &&
              section.narration_cues?.length === stages.length && stages.every(s => s.id.startsWith("point_"))) {
            return <SpokenWalkthrough stages={stages} cues={section.narration_cues}
              now={frame + sectionStartFrame} narration={section.text} accent={theme.accent}
              beats={section.beats} sectionStartFrame={sectionStartFrame} />;
          }
          const linkedEvidence = evidence.find((e) => section.claim_ids?.includes(e.claim_id) && e.stat_values.length > 0);
          const formattedStat = linkedEvidence
            ? (/^\d{5,}$/.test(linkedEvidence.stat_values[0].trim())
                ? linkedEvidence.stat_values[0].trim().replace(/\B(?=(\d{3})+(?!\d))/g, ",")
                : linkedEvidence.stat_values[0])
            : "";
          const claimStatBadge = linkedEvidence
            ? (section.content_kind === "illustrative" ? `${formattedStat} · Claim-linked` : formattedStat)
            : undefined;
          const disclosureLabel =
            section.content_kind === "illustrative" ? "Illustrative architecture flow" : "Step-by-step walkthrough";
          const threeEnabled = Boolean(section.three_pilot_enabled || beat?.focal_target?.three_pilot_enabled);
          return activeMotionScene === "motion-three-architecture" ? (
            <ThreeArchitecturePilot
              stages={stages}
              accent={theme.accent}
              disclosureLabel={disclosureLabel}
              claimStatBadge={claimStatBadge}
              threePilotEnabled={threeEnabled}
              beatStart={beatStart}
              beatDuration={beatDuration}
              focusedStageIndex={beat?.focal_target?.key_point_index}
              sectionDurationFrames={sectionDurationFrames}
            />
          ) : (
            <MotionArchitectureScene
              variant={activeMotionScene as Motion2DVariant}
              stages={stages}
              accent={theme.accent}
              disclosureLabel={disclosureLabel}
              claimStatBadge={claimStatBadge}
              beatStart={beatStart}
              beatDuration={beatDuration}
              focusedStageIndex={beat?.focal_target?.key_point_index}
              spokenFocus={beat?.spoken_focus && stages.every(s => s.id.startsWith("point_"))}
              sectionDurationFrames={sectionDurationFrames}
              lightCard={lightCard}
            />
          );
        })() : null}
        {lead && !activeMotionScene && !stingerMode ? <LeadIn lead={lead} until={panelReveal.minFirstFrame} shape={shape} /> : null}
        {!activeMotionScene && stingerMode && section.stinger_data ? (
          <ChapterStinger
            stinger={section.stinger_data}
            accent={theme.accent}
            creamBg={theme.creamBg}
            sectionIndex={sectionIndex}
            totalSections={totalSections}
            beat={beat}
            sansFontFamily={dmSansFontFamily}
            serifFontFamily={serifFontFamilyFallback}
            monoFontFamily={jetBrainsFontFamily}
          />
        ) : null}
        {!activeMotionScene && !stingerMode && !lead && statContrastMode && section.stat_contrast ? (
          <KineticStatContrast
            data={section.stat_contrast}
            accent={theme.accent}
            secondaryAccent={theme.secondaryAccent}
            beat={beat}
            beats={focusBeats}
            sectionStartFrame={sectionStartFrame}
            monoFontFamily={jetBrainsFontFamily}
            serifFontFamily={serifFontFamilyFallback}
            lightCard={lightCard}
          />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && quoteWallMode && section.quote_wall ? (
          <QuoteReactionWall
            quotes={section.quote_wall}
            accent={theme.accent}
            beat={beat}
            beats={focusBeats}
            sectionStartFrame={sectionStartFrame}
            serifFontFamily={serifFontFamilyFallback}
            lightCard={lightCard}
          />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && scoreboardMode && section.scoreboard ? (
          <ScoreboardTracker
            board={section.scoreboard}
            accent={theme.accent}
            secondaryAccent={theme.secondaryAccent}
            beat={beat}
            beats={focusBeats}
            sectionStartFrame={sectionStartFrame}
            monoFontFamily={jetBrainsFontFamily}
            lightCard={lightCard}
          />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && metaphorMode && section.metaphor ? (
          <VisualMetaphorCard
            metaphor={section.metaphor}
            accent={theme.accent}
            secondaryAccent={theme.secondaryAccent}
            beat={beat}
            beats={focusBeats}
            sectionStartFrame={sectionStartFrame}
            monoFontFamily={jetBrainsFontFamily}
            serifFontFamily={serifFontFamilyFallback}
            lightCard={lightCard}
          />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && editorialSplitMode && section.editorial_clipping ? (
          <DocumentHighlightSplit
            clipping={section.editorial_clipping}
            accent={theme.accent}
            beat={beat}
            beats={focusBeats}
            sectionStartFrame={sectionStartFrame}
            beatStart={beatStart}
            keyPoints={keyPoints}
            benchmarkChart={section.benchmark_chart}
            leaderboardItems={section.leaderboard_items}
            metricCards={section.metric_cards}
            monoFontFamily={jetBrainsFontFamily}
            lightCard={lightCard}
            sourceColor={citationColor}
          />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && benchmarkMode && section.benchmark_chart ? (
          <BenchmarkChart chart={section.benchmark_chart} accent={theme.accent} beat={beat} beats={focusBeats} sectionStartFrame={sectionStartFrame} monoFontFamily={jetBrainsFontFamily} lightCard={lightCard} />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && leaderboardMode && section.leaderboard_items ? (
          <LeaderboardPanel items={section.leaderboard_items} title={stripEditorialMarkup(section.section_title)} accent={theme.accent} beat={beat} beats={focusBeats} sectionStartFrame={sectionStartFrame} monoFontFamily={jetBrainsFontFamily} lightCard={lightCard} />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && scorecardMode && section.metric_cards ? (
          <MetricScorecard items={section.metric_cards} accent={theme.accent} beat={beat} beats={focusBeats} sectionStartFrame={sectionStartFrame} monoFontFamily={jetBrainsFontFamily} lightCard={lightCard} />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && !scorecardMode && !lead && tableMode ? <TablePanel headers={section.table_headers || []} rows={section.table_rows || []} theme={theme} keyPoints={keyPoints} beat={beat} beats={focusBeats} sectionStartFrame={sectionStartFrame} /> : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && !scorecardMode && !tableMode && !lead && comparisonMode ? <ComparisonPanel items={section.comparison_items || []} theme={theme} keyPoints={keyPoints} beat={beat} beats={focusBeats} sectionStartFrame={sectionStartFrame} /> : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && !scorecardMode && !tableMode && !comparisonMode && !diagramMode && terminalMode ? (
          <TerminalPanel
            commands={commandList}
            theme={theme}
            title={`${stripEditorialMarkup(section.section_title)} Workflow`}
            toolLabel={toolLabel}
            keyPoints={keyPoints}
            beat={beat}
            beats={focusBeats}
            sectionStartFrame={sectionStartFrame}
            recording={section.terminal_recording}
            sansFontFamily={dmSansFontFamily}
            monoFontFamily={jetBrainsFontFamily}
          />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && !scorecardMode && !tableMode && !comparisonMode && !diagramMode && !terminalMode && configMode ? (
          <CodeBlock
            code={configCode}
            theme={theme}
            keyPoints={keyPoints}
            beat={beat}
            beats={focusBeats}
            sectionStartFrame={sectionStartFrame}
            precomputedTokens={beat?.focal_target?.source_field === "code" ? section.code_tokens : (section.config_tokens || section.code_tokens)}
            callouts={section.code_callouts}
          />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && !scorecardMode && !tableMode && !comparisonMode && !diagramMode && !terminalMode && !configMode && hasCode ? (
          <CodeBlock code={section.code || ""} theme={theme} keyPoints={keyPoints} beat={beat} beats={focusBeats} sectionStartFrame={sectionStartFrame} precomputedTokens={section.code_tokens} callouts={section.code_callouts} />
        ) : null}
        {!activeMotionScene && conceptMode ? <div style={{ width: "100%" }}>
          {["diagram", "architecture", "workflow"].includes(visualHint) && !hasDiagramAsset ? <div style={{ fontSize: FONT_SIZE_SECONDARY, marginBottom: 16 }}>No vetted topology · concept preview</div> : null}
          {lightCard && !section.device_demo ? (
            <ConceptPanel points={keyPoints} theme={theme} iconName={section.visual_icon} variant={conceptVariant} beat={beat} beats={focusBeats} sectionStartFrame={sectionStartFrame} />
          ) : (
            <NarratedConcept narration={section.text} points={keyPoints} iconName={section.visual_icon} variant={conceptVariant} beat={beat}
              beats={focusBeats} sectionStartFrame={sectionStartFrame} accent={theme.accent} mono={jetBrainsFontFamily} continuity={continuity} shape={shape} demo={section.device_demo} spokenBeats={section.beats} />
          )}
          {section.logo_row?.length ? <LogoRow items={section.logo_row} accent={theme.accent} /> : null}</div> : null}
      </CameraFrame>
      {section.source_citation ? (
        <div
          data-source-citation
          style={{
            width: SAFE_FRAME.width,
            textAlign: "left",
            fontSize: FONT_SIZE_SECONDARY,
            color: citationColor,
            fontFamily: dmSansFontFamily,
            paddingTop: 4,
            zIndex: 10,
          }}
        >
          • {section.source_citation}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

const INTRO_SECONDS = 0.5;

const IntroSequence: React.FC<{ title: string; subtitle?: string; presenter?: string; theme: VideoTheme; duration?: number; designSystem?: DesignSystemName }> = ({ title, subtitle, presenter, theme, duration = frameFromSecond(INTRO_SECONDS), designSystem }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const shortIntro = duration <= 30;
  const accentBar = shortIntro
    ? interpolate(frame, [0, Math.max(2, Math.round(duration * 0.35))], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
    : spring({ frame: Math.max(0, frame - 5), fps, config: { damping: 30, stiffness: 120 } });
  const titleEnter = shortIntro
    ? interpolate(frame, [0, Math.max(3, Math.round(duration * 0.4))], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
    : spring({ frame: Math.max(0, frame - 15), fps, config: { damping: 20, stiffness: 80, mass: 0.9 } });
  const subtitleEnter = shortIntro
    ? interpolate(frame, [Math.min(2, duration), Math.max(4, Math.round(duration * 0.55))], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
    : spring({ frame: Math.max(0, frame - 35), fps, config: { damping: 22, stiffness: 90 } });
  const fadeWindow = shortIntro ? Math.max(2, Math.min(5, Math.round(duration * 0.28))) : 20;
  const fadeOut = frame > duration - fadeWindow
    ? interpolate(frame, [Math.max(0, duration - fadeWindow), duration], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
    : 1;
  const titleTravel = shortIntro ? 16 : 50;
  const subtitleTravel = shortIntro ? 10 : 30;
  const cleanPresenter = (presenter || "").trim();
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", opacity: fadeOut }}>
      <AnimatedBackground theme={theme} designSystem={designSystem} />
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 28, zIndex: 10 }}>
        {cleanPresenter ? (
          <div style={{
            padding: "8px 20px",
            borderRadius: 999,
            border: `1px solid ${theme.accent}55`,
            background: "rgba(15, 23, 42, 0.72)",
            color: theme.accent,
            fontSize: 18,
            fontWeight: 700,
            letterSpacing: 2.2,
            textTransform: "uppercase",
            fontFamily: dmSansFontFamily,
            opacity: accentBar,
          }}>{cleanPresenter}</div>
        ) : null}
        <div style={{ width: interpolate(accentBar, [0, 1], [0, 120]), height: 5, background: `linear-gradient(90deg, transparent, ${theme.accent})`, borderRadius: 3, boxShadow: `0 0 20px ${theme.accent}` }} />
        <h1 style={{ margin: 0, fontSize: 76, lineHeight: 1.08, letterSpacing: -1.5, fontWeight: 700, color: "#ffffff", fontFamily: dmSansFontFamily, transform: `translateY(${interpolate(titleEnter, [0, 1], [titleTravel, 0])}px)`, opacity: titleEnter, textShadow: "0 12px 40px rgba(0,0,0,0.6)", textAlign: "center", maxWidth: 1400 }}>
          <EditorialHeadline
            motionAccent={isLightCardTheme(theme) ? undefined : theme.accent}
            text={title}
            sansFontFamily={dmSansFontFamily}
            serifFontFamily={serifFontFamilyFallback}
            accentColor={theme.headlineItalicColor || theme.secondaryAccent || theme.accent}
          />
        </h1>
        {subtitle ? <div style={{ fontSize: 28, fontWeight: 500, color: "rgba(219,234,254,0.85)", letterSpacing: 1.2, fontFamily: dmSansFontFamily, transform: `translateY(${interpolate(subtitleEnter, [0, 1], [subtitleTravel, 0])}px)`, opacity: subtitleEnter, textAlign: "center", maxWidth: 1000 }}>{subtitle}</div> : null}
        <div style={{ width: interpolate(accentBar, [0, 1], [0, 80]), height: 3, background: theme.accent, borderRadius: 2, opacity: 0.6, boxShadow: `0 0 12px ${theme.accent}` }} />
      </div>
    </AbsoluteFill>
  );
};

const EndScreenWithSubscribe: React.FC<{ callToAction: string; theme: VideoTheme; editorial?: boolean; paletteKey?: string; designSystem?: DesignSystemName }> = ({ callToAction, theme, editorial = false, paletteKey, designSystem }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const titlePop = spring({ frame: Math.max(0, frame - 5), fps, config: { damping: 18, stiffness: 100, mass: 0.8 } });
  const btnPop = spring({ frame: Math.max(0, frame - 25), fps, config: { damping: 20, stiffness: 120 } });
  const ctaPop = spring({ frame: Math.max(0, frame - 40), fps, config: { damping: 22, stiffness: 90 } });
  const outroStyle = editorial
    ? (paletteKey === "editorial-contrast" || paletteKey === "studio-cobalt" ? paletteKey : "editorial-obsidian")
    : "studio";
  return (
    <AbsoluteFill data-outro-style={outroStyle} style={{ justifyContent: "center", alignItems: "center" }}>
      <AnimatedBackground theme={theme} designSystem={designSystem} />
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 32, zIndex: 10, transform: `scale(${interpolate(titlePop, [0, 1], [0.85, 1])})`, opacity: titlePop }}>
        {!editorial ? (
          <h2 style={{ margin: 0, fontSize: 68, lineHeight: 1.1, letterSpacing: -1, fontWeight: 700, color: "#ffffff", fontFamily: dmSansFontFamily, textShadow: "0 10px 30px rgba(0,0,0,0.5)", textAlign: "center" }}>{callToAction}</h2>
        ) : null}
        <div style={{ display: "flex", gap: 24, alignItems: "center", transform: `scale(${interpolate(btnPop, [0, 1], [0.7, 1])})`, opacity: btnPop }}>
          <div style={{ padding: "16px 48px", borderRadius: 40, background: editorial ? "#ffffff" : `linear-gradient(135deg, ${theme.accent}, ${theme.accent}cc)`, fontSize: FONT_SIZE_BODY, fontWeight: 700, color: editorial ? "#090d16" : "#fff", fontFamily: dmSansFontFamily, letterSpacing: 0.8, boxShadow: editorial ? "0 12px 32px rgba(0,0,0,0.45)" : `0 8px 32px ${theme.accent}66` }}>{editorial ? "Subscribe" : "SUBSCRIBE"}</div>
          <div style={{ width: 56, height: 56, borderRadius: 28, background: "rgba(255,255,255,0.15)", border: "2px solid rgba(255,255,255,0.3)", display: "flex", alignItems: "center", justifyContent: "center" }}>
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="white" strokeWidth="2.5"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.73 21a2 2 0 0 1-3.46 0" /></svg>
          </div>
        </div>
        <div style={{ fontSize: FONT_SIZE_SECONDARY, color: "rgba(219,234,254,0.7)", fontFamily: dmSansFontFamily, transform: `translateY(${interpolate(ctaPop, [0, 1], [20, 0])}px)`, opacity: ctaPop, textAlign: "center" }}>
          {editorial ? callToAction : "Click the bell to get notified about new videos"}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// Fades a section's content in during its silent lead-in and out during its silent
// tail. Because sequences are laid out back-to-back with no overlapping transition,
// only one section is ever on screen, so narration stays sample-accurate.
const SectionDissolve: React.FC<{ holdIn?: boolean; holdOut?: boolean; durationInFrames: number; children: React.ReactNode }> = ({
  durationInFrames,
  holdIn, holdOut,
  children,
}) => {
  const frame = useCurrentFrame();
  const fadeIn = interpolate(frame, [0, SECTION_FADE_IN_FRAMES], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const fadeOut = interpolate(
    frame,
    [Math.max(0, durationInFrames - SECTION_FADE_OUT_FRAMES), durationInFrames],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );
  return <AbsoluteFill style={{ opacity: Math.min(holdIn ? 1 : fadeIn, holdOut ? 1 : fadeOut) }}>{children}</AbsoluteFill>;
};

export const AgentSkillsVideo: React.FC<AgentSkillsVideoProps> = ({
  title = "Generated Video",
  subtitle,
  presenter = "Video Factory",
  callToAction = "Thanks for watching",
  theme_palette,
  design_system,
  frame_color,
  sections = [],
  total_duration_seconds,
  claim_catalog = [],
  claim_schema_version,
  render_timing,
  visual_evidence = [],
  evidence_shots = [],
  captions_enabled = false,
  caption_cues = [],
  caption_timing_mode = "estimated",
  opening_image,
}) => {
  const normalized = normalizeSections(sections, claim_catalog, claim_schema_version);
  validateVisualEvidence(visual_evidence, claim_catalog);
  const effective =
    normalized.length > 0
      ? normalized
      : [
          {
            id: "fallback",
            text: "No script sections were provided.",
            audio_path: "",
            duration_seconds: 6,
            start_time: 0,
            section_title: "No Content",
            visual_hint: "concept",
            visual_icon: "alert-circle",
          } as AgentVideoSection,
        ];

  const timing = resolveRenderTiming(effective, render_timing);
  const continuity = conceptContinuity(effective);
  const shapes = conceptShapes(effective);
  effective.forEach((section, index) => validateVisualBeats(section.beats, section, timing.sections[index]));
  const theme = getTheme(title, theme_palette);
  const paletteKey = (theme_palette || "").trim().toLowerCase();
  const rawDesignSystem = String(design_system || "").trim().toLowerCase() as DesignSystemName;
  const effectiveDesignSystem: DesignSystemName | undefined = VALID_DESIGN_SYSTEM_SET.has(rawDesignSystem)
    ? rawDesignSystem
    : undefined;
  const editorialStyle =
    paletteKey === "editorial-obsidian" ||
    paletteKey === "editorial-contrast" ||
    paletteKey === "studio-cobalt";

  return (
    <AbsoluteFill data-design-system={effectiveDesignSystem || undefined} style={pageStyle}>
      <AnimatedBackground theme={theme} designSystem={effectiveDesignSystem} />
        {timing.intro.end_frame > timing.intro.start_frame ? <Sequence from={timing.intro.start_frame} durationInFrames={timing.intro.end_frame - timing.intro.start_frame}>
          <IntroSequence title={title} subtitle={subtitle} presenter={presenter} theme={theme} duration={timing.intro.end_frame - timing.intro.start_frame} designSystem={effectiveDesignSystem} />
        </Sequence> : null}
        {timing.stinger && timing.stinger.end_frame > timing.stinger.start_frame ?
          <Sequence from={timing.stinger.start_frame} durationInFrames={timing.stinger.end_frame - timing.stinger.start_frame}>
            <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", fontSize: FONT_SIZE_HEADING }}>{presenter}</AbsoluteFill>
          </Sequence> : null}

        {/* Sections dissolve in/out within their own padding; no full-screen crossfade */}
        {effective.map((section, index) => {
          const range = timing.sections[index];
          const dur = range.end_frame - range.start_frame;
          return (
            <Sequence key={`${section.id}-${index}`} from={range.start_frame} durationInFrames={dur}>
              {section.audio_path ? (
                <Sequence from={range.audio_start_frame - range.start_frame} durationInFrames={Math.max(1, range.audio_end_frame - range.audio_start_frame)}>
                  <Audio src={toAudioSrc(section.audio_path)} volume={1.0} />
                </Sequence>
              ) : null}
              <SectionDissolve durationInFrames={dur} holdIn={!isLightCardTheme(theme) && !!continuity[index]}
                holdOut={!isLightCardTheme(theme) && !!continuity[index + 1]}>
                <SectionVisual
                  continuity={continuity[index]}
                  shape={shapes[index]}
                  section={section}
                  theme={theme}
                   topic={title}
                   sectionStartFrame={range.start_frame}
                   sectionDurationFrames={dur}
                   sectionIndex={index}
                   totalSections={effective.length}
                    evidence={visual_evidence}
                    receipts={evidence_shots}
                    editorialStyle={editorialStyle}
                    designSystem={effectiveDesignSystem}
                />
              </SectionDissolve>
            </Sequence>
          );
        })}

        {/* End screen with subscribe CTA */}
        <Sequence from={timing.outro.start_frame} durationInFrames={timing.outro.end_frame - timing.outro.start_frame}>
          {timing.outro.end_frame - timing.outro.start_frame <= timing.fps ? (
            <AbsoluteFill data-outro-style="compact" style={{justifyContent: "center", alignItems: "center"}}>
              <AnimatedBackground theme={theme} designSystem={effectiveDesignSystem} />
              <div style={{zIndex: 1, color: "white", fontFamily: dmSansFontFamily, fontWeight: 700, fontSize: 64}}>
                {callToAction}
              </div>
            </AbsoluteFill>
          ) : (
            <EndScreenWithSubscribe callToAction={callToAction} theme={theme} editorial={editorialStyle} paletteKey={paletteKey} designSystem={effectiveDesignSystem} />
          )}
        </Sequence>
        {opening_image ? <OpeningPicture src={opening_image} frames={openingFrames(effective[0]?.narration_cues?.[0]?.frame)} /> : null}
        <VideoFrameOverlay frameColor={frame_color} themeAccent={theme.accent} surfaceMode={theme.surfaceMode} designSystem={effectiveDesignSystem} />
        <CaptionBar enabled={captions_enabled} cues={caption_cues} timingMode={caption_timing_mode} fontFamily={dmSansFontFamily} />
        <BottomProgressBar totalFrames={timing.total_duration_frames} accent={theme.accent} />
    </AbsoluteFill>
  );
};
