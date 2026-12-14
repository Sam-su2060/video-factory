import { dmSansFontFamily, jetBrainsFontFamily, editorialSerifFontFamily } from "../fonts";
import { EditorialHeadline, stripEditorialMarkup } from "../components/EditorialHeadline";
import { validatePrecomputedCodeTokens, type PrecomputedCodeTokens } from "../codeTokens";
import { validatePrecomputedElkLayout, type PrecomputedElkLayout } from "../elkLayout";
import { validatePrecomputedTerminalRecording, type PrecomputedTerminalRecording } from "../terminalRecording";
import { validateClaimReferences, type ClaimCatalogEntry, type ContentKind } from "../claimReferences";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, FONT_SIZE_HEADING, SAFE_FRAME, requireTextDensity, validateTextDensity, lineWindow } from "../theme/tokens";
import { MOTION_SCENES, activeVisualBeat, computeProgressiveReveal, resolveRenderTiming, validateVisualBeats, validateVisualEvidence, findPreviewReceipt,
  type MotionSceneName, type VisualBeat, type RenderTiming, type VisualEvidence, type LogoBadge, type EvidenceShotReceipt } from "../visualBeats";
import { CameraFrame } from "../components/CameraFrame";
import { CaptionBar, type CaptionCue } from "../components/CaptionBar";
import { ProgressiveFocus } from "../components/ProgressiveFocus";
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


export type AgentVideoSection = {
  id: string;
  text: string;
  claim_ids?: string[];
  content_kind?: ContentKind;
  beats?: VisualBeat[];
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
  layout_variant?: "split-signals" | "step-timeline" | "spotlight-grid";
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

export type DesignSystemName =
  | "editorial_magazine"
  | "systems_blueprint"
  | "benchmark_lab"
  | "incident_dossier"
  | "clean_keynote";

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
// cross-fade against each other (each scene briefly dips to the page background),
// which keeps audio sample-accurate and avoids muddy full-screen crossfades.
const SECTION_FADE_IN_FRAMES = SECTION_AUDIO_LEAD_IN_FRAMES;
const SECTION_FADE_OUT_FRAMES = 10;

const serifFontFamilyFallback = editorialSerifFontFamily || "Instrument Serif, Georgia, serif";

export type VideoTheme = {
  bg1: string;
  bg2: string;
  accent: string;
  surfaceMode?: "dark" | "light_cards" | "cobalt_studio";
  cardBg?: string;
  cardText?: string;
  cardMuted?: string;
  cardBorder?: string;
  secondaryAccent?: string;
  headlineItalicColor?: string;
  creamBg?: string;
};

type DiagramNode = {
  id: string;
  label: string;
  x: number;
  y: number;
  width: number;
  height: number;
  kind?: string;
  tone: "control" | "infra" | "workload";
};

type DiagramEdge = {
  id: string;
  from: string;
  to: string;
  label: string;
  bend?: number;
  points?: Array<{ x: number; y: number }>;
  label_pos?: { x: number; y: number; width: number; height: number };
};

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
      layout_variant: s.layout_variant,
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

const CLASSIC_HASH_PALETTE_KEYS = [
  "midnight-cyan",
  "teal-frost",
  "indigo-violet",
  "emerald-ops",
  "purple-neon",
  "amber-incident",
  "rose-pulse",
  "editorial-obsidian",
] as const;

export const THEME_PALETTES: Record<string, VideoTheme> = {
  "midnight-cyan": { bg1: "#050a18", bg2: "#0f1e3a", accent: "#38bdf8" },
  "teal-frost": { bg1: "#060b19", bg2: "#102542", accent: "#22d3ee" },
  "indigo-violet": { bg1: "#070b1a", bg2: "#171d42", accent: "#818cf8" },
  "emerald-ops": { bg1: "#050d1a", bg2: "#0d2636", accent: "#34d399" },
  "purple-neon": { bg1: "#070c1b", bg2: "#1d1b3f", accent: "#a78bfa" },
  "amber-incident": { bg1: "#070c19", bg2: "#1e2038", accent: "#f59e0b" },
  "rose-pulse": { bg1: "#080b19", bg2: "#211638", accent: "#f472b6" },
  "editorial-obsidian": {
    bg1: "#0a0e17",
    bg2: "#111827",
    accent: "#34d399",
    secondaryAccent: "#fbbf24",
    headlineItalicColor: "#fde68a",
    cardBg: "#131b2a",
    cardText: "#eef2f6",
    cardMuted: "#94a3b8",
    cardBorder: "rgba(148, 163, 184, 0.16)",
  },
  "editorial-contrast": {
    bg1: "#0d0d0f",
    bg2: "#16181f",
    accent: "#2563eb",
    surfaceMode: "light_cards",
    cardBg: "#ffffff",
    cardText: "#0f172a",
    cardMuted: "#475569",
    cardBorder: "rgba(15, 23, 42, 0.12)",
    secondaryAccent: "#f59e0b",
    headlineItalicColor: "#fbbf24",
    creamBg: "#f5f2ea",
  },
  "studio-cobalt": {
    bg1: "#1b4fd6",
    bg2: "#2563eb",
    accent: "#10b981",
    surfaceMode: "cobalt_studio",
    cardBg: "#ffffff",
    cardText: "#0f172a",
    cardMuted: "#475569",
    cardBorder: "rgba(15, 23, 42, 0.10)",
    secondaryAccent: "#e05a47",
    headlineItalicColor: "#fde68a",
    creamBg: "#f5f2ea",
  },
};

export function isLightCardTheme(theme: VideoTheme): boolean {
  return theme.surfaceMode === "light_cards" || theme.surfaceMode === "cobalt_studio";
}

export function getTheme(topic: string, themePalette?: string): VideoTheme {
  const override = (themePalette || "").trim().toLowerCase();
  if (override && override !== "auto" && THEME_PALETTES[override]) {
    return THEME_PALETTES[override];
  }
  const palettes = CLASSIC_HASH_PALETTE_KEYS.map((k) => THEME_PALETTES[k]);
  const t = (topic || "").trim().toLowerCase();
  if (!t) {
    return palettes[0];
  }
  let hash = 0;
  for (let i = 0; i < t.length; i++) {
    hash = (hash * 31 + t.charCodeAt(i)) >>> 0;
  }
  return palettes[hash % palettes.length];
}

const DIAGRAM_TONE_STYLES = {
  control: {
    border: "#38bdf8",
    glow: "rgba(56, 189, 248, 0.34)",
    bg: "linear-gradient(180deg, rgba(12, 36, 66, 0.94), rgba(7, 17, 36, 0.98))",
    pillBg: "rgba(56, 189, 248, 0.16)",
    pillText: "#7dd3fc",
    role: "Control",
    marker: "diag-arrow-control",
  },
  infra: {
    border: "#818cf8",
    glow: "rgba(129, 140, 248, 0.34)",
    bg: "linear-gradient(180deg, rgba(22, 26, 66, 0.94), rgba(10, 14, 36, 0.98))",
    pillBg: "rgba(129, 140, 248, 0.16)",
    pillText: "#c7d2fe",
    role: "Engine",
    marker: "diag-arrow-infra",
  },
  workload: {
    border: "#34d399",
    glow: "rgba(52, 211, 153, 0.34)",
    bg: "linear-gradient(180deg, rgba(10, 42, 42, 0.94), rgba(6, 20, 26, 0.98))",
    pillBg: "rgba(52, 211, 153, 0.16)",
    pillText: "#6ee7b7",
    role: "Data",
    marker: "diag-arrow-workload",
  },
  amber: {
    border: "#f59e0b",
    glow: "rgba(245, 158, 11, 0.32)",
    bg: "linear-gradient(180deg, rgba(46, 28, 10, 0.94), rgba(22, 14, 7, 0.98))",
    pillBg: "rgba(245, 158, 11, 0.16)",
    pillText: "#fcd34d",
    role: "External",
    marker: "diag-arrow-amber",
  },
} as const;

const DIAGRAM_KIND_STYLES: Record<string, { palette: keyof typeof DIAGRAM_TONE_STYLES; roleLabel: string }> = {
  database: { palette: "workload", roleLabel: "DATABASE" },
  storage: { palette: "workload", roleLabel: "STORAGE" },
  cache: { palette: "workload", roleLabel: "CACHE" },
  model: { palette: "workload", roleLabel: "MODEL" },
  service: { palette: "infra", roleLabel: "SERVICE" },
  api: { palette: "infra", roleLabel: "API" },
  app: { palette: "infra", roleLabel: "APP" },
  queue: { palette: "infra", roleLabel: "QUEUE" },
  broker: { palette: "infra", roleLabel: "BROKER" },
  stream: { palette: "infra", roleLabel: "STREAM" },
  scheduler: { palette: "infra", roleLabel: "SCHEDULER" },
  gateway: { palette: "control", roleLabel: "GATEWAY" },
  decision: { palette: "control", roleLabel: "DECISION" },
  control: { palette: "control", roleLabel: "CONTROL" },
  monitor: { palette: "control", roleLabel: "MONITOR" },
  security: { palette: "control", roleLabel: "SECURITY" },
  client: { palette: "amber", roleLabel: "CLIENT" },
  user: { palette: "amber", roleLabel: "USER" },
  actor: { palette: "amber", roleLabel: "ACTOR" },
  team: { palette: "amber", roleLabel: "TEAM" },
  cloud: { palette: "amber", roleLabel: "CLOUD" },
  external: { palette: "amber", roleLabel: "EXTERNAL" },
  saas: { palette: "amber", roleLabel: "SAAS" },
  internet: { palette: "amber", roleLabel: "INTERNET" },
};

const LIGHT_DIAGRAM_TONE_STYLES = {
  control: {
    border: "#2563eb",
    glow: "rgba(37, 99, 235, 0.18)",
    bg: "#eff6ff",
    pillBg: "#dbeafe",
    pillText: "#1d4ed8",
    role: "Control",
    marker: "diag-arrow-control",
  },
  infra: {
    border: "#4f46e5",
    glow: "rgba(79, 70, 229, 0.18)",
    bg: "#eef2ff",
    pillBg: "#e0e7ff",
    pillText: "#4338ca",
    role: "Engine",
    marker: "diag-arrow-infra",
  },
  workload: {
    border: "#059669",
    glow: "rgba(5, 150, 105, 0.18)",
    bg: "#ecfdf5",
    pillBg: "#d1fae5",
    pillText: "#047857",
    role: "Data",
    marker: "diag-arrow-workload",
  },
  amber: {
    border: "#d97706",
    glow: "rgba(217, 119, 6, 0.18)",
    bg: "#fffbeb",
    pillBg: "#fef3c7",
    pillText: "#b45309",
    role: "External",
    marker: "diag-arrow-amber",
  },
} as const;

const resolveDiagramNodeStyle = (node: { kind?: string; tone?: string }, index: number, lightCard = false) => {
  const paletteMap = lightCard ? LIGHT_DIAGRAM_TONE_STYLES : DIAGRAM_TONE_STYLES;
  const kind = (node.kind || "").trim().toLowerCase();
  if (kind && DIAGRAM_KIND_STYLES[kind]) {
    const spec = DIAGRAM_KIND_STYLES[kind];
    return { ...paletteMap[spec.palette], roleLabel: spec.roleLabel };
  }
  const tone = node.tone;
  if (tone === "control" || tone === "infra" || tone === "workload") {
    const base = paletteMap[tone];
    return { ...base, roleLabel: base.role.toUpperCase() };
  }
  const cycle = ["control", "infra", "workload", "amber"] as const;
  const fallback = paletteMap[cycle[index % cycle.length]];
  return { ...fallback, roleLabel: fallback.role.toUpperCase() };
};

const SEMANTIC_CARD_PALETTE = [
  { border: "#f59e0b", text: "#fbbf24", glow: "rgba(245, 158, 11, 0.24)", bg: "rgba(245, 158, 11, 0.08)" },
  { border: "#38bdf8", text: "#7dd3fc", glow: "rgba(56, 189, 248, 0.24)", bg: "rgba(56, 189, 248, 0.08)" },
  { border: "#818cf8", text: "#c7d2fe", glow: "rgba(129, 140, 248, 0.24)", bg: "rgba(129, 140, 248, 0.08)" },
  { border: "#34d399", text: "#6ee7b7", glow: "rgba(52, 211, 153, 0.24)", bg: "rgba(52, 211, 153, 0.08)" },
] as const;

const LIGHT_CONCEPT_PALETTE = [
  { border: "#059669", text: "#047857", bg: "#ecfdf5" },
  { border: "#2563eb", text: "#1d4ed8", bg: "#eff6ff" },
  { border: "#d97706", text: "#b45309", bg: "#fffbeb" },
  { border: "#dc2626", text: "#b91c1c", bg: "#fef2f2" },
] as const;

const toPascalCase = (str: string) => {
  if (!str) return "Zap";
  return str
    .split("-")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
    .join("");
};

const AnimatedBackground: React.FC<{ theme: VideoTheme; editorial?: boolean; designSystem?: DesignSystemName }> = ({ theme, editorial = false, designSystem }) => {
  const surfaceMode = theme.surfaceMode || "dark";
  const backdrop =
    surfaceMode === "cobalt_studio"
      ? "radial-gradient(circle at 75% 20%, rgba(147, 197, 253, 0.28) 0%, transparent 52%), linear-gradient(135deg, #1640b8 0%, #2563eb 52%, #1d4ed8 100%)"
      : surfaceMode === "light_cards"
        ? `radial-gradient(circle at 50% 18%, ${theme.bg2} 0%, transparent 64%)`
        : designSystem === "clean_keynote"
          ? `linear-gradient(180deg, ${theme.bg1} 0%, ${theme.bg2} 100%)`
          : designSystem === "benchmark_lab"
            ? `radial-gradient(circle at 22% 18%, ${theme.accent}24 0%, transparent 48%), radial-gradient(circle at 82% 24%, rgba(56, 189, 248, 0.16) 0%, transparent 50%), linear-gradient(135deg, ${theme.bg1} 0%, ${theme.bg2} 100%)`
            : editorial
              ? `radial-gradient(circle at 50% 18%, ${theme.bg2} 0%, transparent 64%)`
              : `radial-gradient(circle at 28% 24%, ${theme.bg2} 0%, transparent 60%), radial-gradient(circle at 74% 68%, ${theme.accent}1f 0%, transparent 52%)`;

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
            opacity: surfaceMode === "dark" ? 0.04 : 0.025,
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

const STOP_WORDS = new Set([
  "the",
  "and",
  "that",
  "with",
  "this",
  "from",
  "into",
  "about",
  "your",
  "their",
  "there",
  "when",
  "where",
  "which",
  "while",
  "through",
  "using",
  "used",
  "will",
  "could",
  "should",
  "have",
  "has",
  "been",
  "more",
  "than",
  "also",
  "just",
  "over",
  "under",
  "then",
  "they",
  "them",
  "what",
  "how",
]);

const toTone = (value?: string, kind?: string, index = 0): "control" | "infra" | "workload" => {
  if (value === "control" || value === "infra" || value === "workload") {
    return value;
  }
  const palette = kind ? DIAGRAM_KIND_STYLES[kind.trim().toLowerCase()]?.palette : undefined;
  if (palette === "workload") return "workload";
  if (palette === "infra") return "infra";
  if (palette === "control" || palette === "amber") return "control";
  return (["control", "infra", "workload"] as const)[index % 3];
};

const pickKeywords = (text: string, maxCount: number): string[] => {
  const words = text
    .toLowerCase()
    .replace(/[^a-z0-9\s-]+/g, " ")
    .split(/\s+/)
    .filter((word) => word.length >= 4 && !STOP_WORDS.has(word));

  const unique: string[] = [];
  for (const word of words) {
    if (!unique.includes(word)) {
      unique.push(word);
    }
    if (unique.length >= maxCount) {
      break;
    }
  }
  return unique;
};

const prettifyKeyword = (value: string): string => {
  return value
    .split("-")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
};

const buildKeyPoints = (section: AgentVideoSection): string[] => {
  if (Array.isArray(section.key_points) && section.key_points.length > 0) {
    return section.key_points.slice(0, 4);
  }

  const keywords = pickKeywords(`${section.section_title} ${section.text}`, 4).map(prettifyKeyword);
  if (keywords.length > 0) {
    return keywords;
  }

  return [section.section_title];
};

const detectFallbackChainOrder = (
  explicitNodes: Array<{ id: string }>,
  explicitEdges: Array<{ from: string; to: string }>,
): number[] | null => {
  const n = explicitNodes.length;
  if (n !== 4 && n !== 5) return null;
  if (explicitEdges.length !== n - 1 && explicitEdges.length !== n) return null;

  const indexById = new Map(explicitNodes.map((node, idx) => [node.id.trim(), idx]));
  const outMap: number[][] = Array.from({ length: n }, () => []);
  const inDeg = new Array<number>(n).fill(0);
  const edgeKeys = new Set<string>();

  for (const edge of explicitEdges) {
    const u = indexById.get(edge.from);
    const v = indexById.get(edge.to);
    if (u === undefined || v === undefined || u === v) return null;
    const key = `${u}->${v}`;
    if (edgeKeys.has(key)) return null;
    edgeKeys.add(key);
    outMap[u].push(v);
    inDeg[v] += 1;
  }
  if (outMap.some((outs) => outs.length > 1) || inDeg.some((deg) => deg > 1)) {
    return null;
  }
  const roots = inDeg.map((deg, idx) => (deg === 0 ? idx : -1)).filter((idx) => idx >= 0);
  if (explicitEdges.length === n - 1 && roots.length !== 1) return null;
  if (explicitEdges.length === n && roots.length !== 0) return null;

  const order: number[] = [];
  const visited = new Set<number>();
  let cur: number | undefined = roots.length === 1 ? roots[0] : 0;
  while (cur !== undefined && !visited.has(cur)) {
    visited.add(cur);
    order.push(cur);
    cur = outMap[cur][0];
  }
  if (order.length !== n) return null;
  if (explicitEdges.length === n && outMap[order[n - 1]][0] !== order[0]) return null;
  return order;
};

const minCardWidthForLabel = (label: string, floorWidth: number): number => {
  const trimmed = label.trim();
  const floor = Math.max(224, floorWidth);
  if (!trimmed) return floor;
  for (let w = floor; w <= 460; w += 8) {
    if (validateTextDensity(trimmed, w - 40, FONT_SIZE_BODY, 2).status === "pass") {
      return w;
    }
  }
  return 460;
};

const computeLayeredSlots = (
  explicitNodes: Array<{ id: string; label?: string }>,
  explicitEdges: Array<{ from: string; to: string }>,
): Array<{ x: number; y: number; width: number; height: number }> => {
  const serpentineOrder = detectFallbackChainOrder(explicitNodes, explicitEdges);
  if (serpentineOrder) {
    const slots: Array<{ x: number; y: number; width: number; height: number }> = new Array(explicitNodes.length);
    if (serpentineOrder.length === 4) {
      const coords = [
        { x: 110, y: 64, width: 420, height: 172 },
        { x: 1070, y: 64, width: 420, height: 172 },
        { x: 1070, y: 432, width: 420, height: 172 },
        { x: 110, y: 432, width: 420, height: 172 },
      ];
      serpentineOrder.forEach((nodeIdx, pos) => {
        slots[nodeIdx] = coords[pos];
      });
      return slots;
    }
    const coords5 = [
      { x: 52, y: 64, width: 328, height: 172 },
      { x: 636, y: 64, width: 328, height: 172 },
      { x: 1220, y: 64, width: 328, height: 172 },
      { x: 1220, y: 432, width: 328, height: 172 },
      { x: 52, y: 432, width: 328, height: 172 },
    ];
    serpentineOrder.forEach((nodeIdx, pos) => {
      slots[nodeIdx] = coords5[pos];
    });
    return slots;
  }

  const indexById = new Map(explicitNodes.map((n, i) => [n.id.trim(), i]));
  const count = explicitNodes.length;
  const colOf = new Array<number>(count).fill(0);
  // Longest-path layering on acyclic steps avoids left-pointing zigzags.
  for (let pass = 0; pass < count - 1; pass++) {
    let changed = false;
    for (const edge of explicitEdges) {
      const u = indexById.get(edge.from);
      const v = indexById.get(edge.to);
      if (u !== undefined && v !== undefined && u !== v && colOf[v] <= colOf[u] && colOf[u] + 1 < count) {
        colOf[v] = colOf[u] + 1;
        changed = true;
      }
    }
    if (!changed) break;
  }
  const maxCol = Math.max(0, ...colOf);
  const numCols = maxCol + 1;
  const cols: number[][] = Array.from({ length: numCols }, () => []);
  colOf.forEach((c, idx) => cols[c].push(idx));

  const boardW = 1600;
  const boardH = 700;
  const marginX = 32;
  const marginY = 36;
  const baseFloor = numCols <= 3 ? 296 : 232;
  const colMinW = cols.map((nodeIndices) =>
    Math.max(baseFloor, ...nodeIndices.map((idx) => minCardWidthForLabel(String(explicitNodes[idx]?.label || ""), baseFloor))),
  );
  const minGapX = numCols <= 2 ? 260 : numCols === 3 ? 180 : 168;
  const minSingleRowW = colMinW.reduce((sum, w) => sum + w, 0) + (numCols - 1) * minGapX;

  if (numCols >= 4 && minSingleRowW > boardW - 2 * marginX) {
    // Fold dense 4+ column DAGs into 2 vertical bands so inter-column gaps stay wide enough for edge pills.
    const topCount = Math.ceil(numCols / 2);
    const botCount = numCols - topCount;
    const bandCols = Math.max(topCount, botCount);
    const gapX = bandCols <= 2 ? 360 : 220;
    const nodeW = Math.min(440, Math.max(280, Math.floor((boardW - 2 * marginX - gapX * (bandCols - 1)) / bandCols)));
    const slots: Array<{ x: number; y: number; width: number; height: number }> = new Array(count);

    const placeBand = (bandIndices: number[], yStart: number, bandHeight: number, reverseX: boolean) => {
      const len = bandIndices.length;
      const totalW = len * nodeW + Math.max(0, len - 1) * gapX;
      const startX = Math.round((boardW - totalW) / 2);
      bandIndices.forEach((colIdx, pos) => {
        const visualPos = reverseX ? len - 1 - pos : pos;
        const nodeIndices = cols[colIdx];
        const rows = nodeIndices.length;
        const nodeH = rows >= 2 ? 132 : 168;
        const gapY = 16;
        const colH = rows * nodeH + Math.max(0, rows - 1) * gapY;
        const baseY = yStart + Math.max(0, Math.round((bandHeight - colH) / 2));
        nodeIndices.forEach((nIdx, rIdx) => {
          slots[nIdx] = {
            x: startX + visualPos * (nodeW + gapX),
            y: baseY + rIdx * (nodeH + gapY),
            width: Math.max(nodeW, colMinW[colIdx]),
            height: nodeH,
          };
        });
      });
    };

    const topIndices = Array.from({ length: topCount }, (_, i) => i);
    const botIndices = Array.from({ length: botCount }, (_, i) => topCount + i);
    placeBand(topIndices, 28, 280, false);
    placeBand(botIndices, 392, 280, true);
    return slots;
  }

  const slack = Math.max(0, boardW - 2 * marginX - minSingleRowW);
  const gapX = numCols > 1 ? minGapX + Math.floor((slack * 0.55) / (numCols - 1)) : 0;
  const extraWPerCol = Math.floor((slack * 0.45) / numCols);
  const colWidths = colMinW.map((w) => Math.min(460, w + extraWPerCol));
  const totalUsedW = colWidths.reduce((sum, w) => sum + w, 0) + Math.max(0, numCols - 1) * gapX;
  const startX = Math.round((boardW - totalUsedW) / 2);

  const slots: Array<{ x: number; y: number; width: number; height: number }> = new Array(count);
  let curX = startX;
  cols.forEach((nodeIndices, cIdx) => {
    const nodeW = colWidths[cIdx];
    const rows = nodeIndices.length;
    const nodeH = rows >= 3 ? 144 : 172;
    const gapY = rows >= 3 ? 48 : 72;
    const totalColH = rows * nodeH + (rows - 1) * gapY;
    const startY = Math.max(marginY, Math.round((boardH - totalColH) / 2));
    nodeIndices.forEach((nIdx, rIdx) => {
      slots[nIdx] = {
        x: curX,
        y: startY + rIdx * (nodeH + gapY),
        width: nodeW,
        height: nodeH,
      };
    });
    curX += nodeW + gapX;
  });
  return slots;
};

export const buildDiagramPlan = (section: AgentVideoSection): { nodes: DiagramNode[]; edges: DiagramEdge[] } => {
  if ((section.diagram_nodes?.length ?? 0) > 5) return { nodes: [], edges: [] };
  const explicitNodes = (section.diagram_nodes || [])
    .filter((node) => node && typeof node.label === "string" && node.label.trim().length > 0)
    .slice(0, 5);

  const placeholder = /^(?:(?:node|service|component|box|step|item|system|module|layer|stage|element|entity)\s*(?:[a-z]|\d+)|placeholder|tbd|todo|unknown|n\/a|monitoring\s+hub|hub|generic\s+\w+|key detail|practical outcome)$/i;
  if (explicitNodes.length < 2 || explicitNodes.some(n => typeof n.id !== "string" || !n.id || n.id !== n.id.trim() || placeholder.test(n.label.trim())) ||
      new Set(explicitNodes.map(n => n.id)).size !== explicitNodes.length ||
      /learning path|study guide|career roadmap|curriculum/i.test(`${section.section_title} ${section.text}`)) return { nodes: [], edges: [] };

  const nodeIdSet = new Set(explicitNodes.map((n) => n.id.trim()));
  const explicitEdges = (section.diagram_edges || [])
    .filter((edge) => edge && nodeIdSet.has(edge.from) && nodeIdSet.has(edge.to))
    .slice(0, 14)
    .map((edge, i) => ({
      id: `edge_${i + 1}`,
      from: edge.from,
      to: edge.to,
      label: edge.label || "",
      bend: i % 2 === 0 ? 18 : -14,
    }));

  if (!explicitEdges.length || explicitEdges.length !== (section.diagram_edges || []).length) return { nodes: [], edges: [] };
  const elkValid = validatePrecomputedElkLayout(section.diagram_layout, explicitNodes, explicitEdges);
  if (elkValid) {
    const kindById = new Map(explicitNodes.map((n) => [n.id.trim(), n.kind]));
    return {
      nodes: elkValid.nodes.map((n, i) => {
        const kind = n.kind ?? kindById.get(n.id);
        return {
          id: n.id,
          label: n.label,
          x: n.x,
          y: n.y,
          width: n.width,
          height: n.height,
          ...(kind ? { kind } : {}),
          tone: toTone(n.tone, kind, i),
        };
      }),
      edges: elkValid.edges.map((e, i) => ({
        id: e.id || `edge_${i + 1}`,
        from: e.from,
        to: e.to,
        label: e.label || "",
        points: e.points,
        label_pos: e.label_pos,
      })),
    };
  }
  const slots = computeLayeredSlots(explicitNodes, explicitEdges);
  const nodes: DiagramNode[] = explicitNodes.map((node, i) => ({
    id: node.id.trim(),
    label: node.label.trim(),
    x: slots[i].x,
    y: slots[i].y,
    width: slots[i].width,
    height: slots[i].height,
    ...(node.kind ? { kind: node.kind } : {}),
    tone: toTone(node.tone, node.kind, i),
  }));
  nodes.forEach(node => requireTextDensity(node.label, node.width - 40, FONT_SIZE_BODY, 2));
  return { nodes, edges: explicitEdges };
};

const isYamlLikeCode = (code: string): boolean => {
  if (!code) {
    return false;
  }
  const lowered = code.toLowerCase();
  return (
    lowered.includes("apiversion:") ||
    lowered.includes("kind:") ||
    lowered.includes("metadata:") ||
    lowered.includes("spec:")
  );
};

const looksLikeTerminalCommand = (line: string): boolean => {
  return /^(\$\s*)?(kubectl|docker|podman|git|npm|pnpm|yarn|python|pip|pip3|psql|mysql|sqlite3|curl|terraform|ansible|aws|gcloud|az|make|go|cargo|mvn|gradle|node|deno|helm)\b/i.test(
    line.trim()
  );
};

const hasTerminalSyntax = (text: string): boolean => {
  return text
    .split("\n")
    .map((line) => line.trim())
    .some((line) => looksLikeTerminalCommand(line));
};

const extractInlineCommands = (text: string): string[] => {
  const tools = new Set([
    "kubectl",
    "docker",
    "podman",
    "git",
    "npm",
    "pnpm",
    "yarn",
    "python",
    "pip",
    "pip3",
    "psql",
    "mysql",
    "sqlite3",
    "curl",
    "terraform",
    "ansible",
    "aws",
    "gcloud",
    "az",
    "make",
    "go",
    "cargo",
    "mvn",
    "gradle",
    "node",
    "deno",
    "helm",
  ]);
  const stopWords = new Set([
    "to",
    "and",
    "or",
    "with",
    "for",
    "from",
    "into",
    "on",
    "in",
    "the",
    "a",
    "an",
    "then",
    "while",
  ]);
  const normalizeCandidate = (candidate: string): string => {
    const parts = candidate.trim().split(/\s+/);
    if (parts.length < 2) {
      return "";
    }
    const out: string[] = [parts[0]];
    for (const raw of parts.slice(1)) {
      const token = raw.replace(/[.,;:!?]+$/, "");
      const lowered = token.toLowerCase();
      if (!token) {
        continue;
      }
      if (stopWords.has(lowered)) {
        break;
      }
      if (tools.has(lowered) && out.length > 1) {
        break;
      }
      out.push(token);
      if (out.length >= 6) {
        break;
      }
    }
    return out.length >= 2 ? out.join(" ") : "";
  };

  const normalized = text.replace(/["'“”‘’]/g, " ");
  const regex = /\b(kubectl|docker|podman|git|npm|pnpm|yarn|python|pip|pip3|psql|mysql|sqlite3|curl|terraform|ansible|aws|gcloud|az|make|go|cargo|mvn|gradle|node|deno|helm)\b(?:\s+[a-z0-9_./:=@%+-]+){1,7}/gi;
  const seen = new Set<string>();
  const out: string[] = [];

  let m: RegExpExecArray | null = regex.exec(normalized);
  while (m) {
    const cmd = normalizeCandidate(m[0]);
    if (cmd && !seen.has(cmd)) {
      seen.add(cmd);
      out.push(cmd);
    }
    if (out.length >= 6) {
      break;
    }
    m = regex.exec(normalized);
  }

  return out;
};

const extractTerminalCommands = (section: AgentVideoSection): string[] => {
  const fromPlan = (section.command_list || [])
    .map((line) => String(line).trim())
    .filter((line) => line.length > 0)
    .slice(0, 6);
  if (fromPlan.length > 0) {
    return fromPlan;
  }

  const text = `${section.code || ""}\n${section.text}`;
  const fromText = text
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => looksLikeTerminalCommand(line))
    .map((line) => line.replace(/^\$\s*/, ""));

  if (fromText.length > 0) {
    return fromText.slice(0, 6);
  }

  const inlineCommands = extractInlineCommands(text);
  if (inlineCommands.length > 0) {
    return inlineCommands;
  }

  return [];
};

const detectToolLabel = (commands: string[]): string => {
  if (commands.length === 0) {
    return "cli";
  }
  const first = commands[0].replace(/^\$\s*/, "").split(/\s+/)[0].trim().toLowerCase();
  return first || "cli";
};

const InsightList: React.FC<{
  points: string[];
  theme: VideoTheme;
  compact?: boolean;
  activeIndex?: number | null;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
}> = ({
  points,
  theme,
  compact = false,
  activeIndex,
  beats,
  sectionStartFrame = 0,
}) => {
  const frame = useCurrentFrame();
  const visible = points.slice(0, compact ? 3 : 4);
  const lightCard = isLightCardTheme(theme);
  const hasFocus =
    activeIndex !== undefined &&
    activeIndex !== null &&
    Number.isInteger(activeIndex) &&
    activeIndex >= 0 &&
    visible.length > 0;
  const clampedActive = hasFocus ? Math.min(visible.length - 1, activeIndex!) : -1;
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "key_point_index", visible.length, true);
  return (
    <div
      data-insight-list="true"
      data-active-insight={hasFocus ? String(clampedActive) : "overview"}
      style={{
        display: "flex",
        flexDirection: compact ? "row" : "column",
        flexWrap: compact ? "wrap" : "nowrap",
        gap: 12,
        width: "100%",
      }}
    >
      {visible.map((point, index) => {
        const pal = SEMANTIC_CARD_PALETTE[index % SEMANTIC_CARD_PALETTE.length];
        const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
        const isRevealed = !revealState.progressive || frame >= firstFrame;
        const itemReveal = revealState.progressive
          ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
          : 1;
        const isFocused = isRevealed && hasFocus && index === clampedActive;
        const isDimmed = isRevealed && hasFocus && index !== clampedActive;
        const cardBg = lightCard
          ? (isFocused ? "#eff6ff" : "#f8fafc")
          : isFocused
            ? `linear-gradient(180deg, ${pal.bg}, rgba(10, 18, 36, 0.96))`
            : compact
              ? "linear-gradient(180deg, rgba(10, 18, 36, 0.92), rgba(6, 11, 24, 0.96))"
              : "linear-gradient(180deg, rgba(11, 20, 40, 0.88), rgba(6, 11, 24, 0.95))";
        const cardBorder = lightCard
          ? `1.5px solid ${isFocused ? theme.accent : "#cbd5e1"}`
          : `1.5px solid ${isFocused ? pal.border : isDimmed ? `${pal.border}40` : `${pal.border}66`}`;
        const textColor = lightCard
          ? (isFocused ? "#0f172a" : isDimmed ? "#475569" : "#1e293b")
          : (isFocused ? "#ffffff" : isDimmed ? "#cbd5e1" : "#e2e8f0");
        return (
          <div
            key={`${point}-${index}`}
            data-insight-index={index}
            data-focused={isFocused ? "true" : "false"}
            data-revealed={isRevealed ? "true" : "false"}
            style={{
              padding: compact ? "10px 16px" : "14px 18px",
              borderRadius: 14,
              border: cardBorder,
              background: cardBg,
              boxShadow: lightCard
                ? (isFocused ? "0 8px 20px rgba(37, 99, 235, 0.14)" : "0 4px 12px rgba(15, 23, 42, 0.06)")
                : isFocused
                  ? `0 0 24px ${pal.glow}, inset 0 1px 0 ${pal.border}66`
                  : `0 10px 24px rgba(0,0,0,0.28), inset 0 1px 0 ${theme.accent}1a`,
              opacity: isRevealed ? itemReveal * (isDimmed ? 0.58 : 1) : 0,
              transform: isFocused
                ? "translateY(-2px)"
                : revealState.progressive
                  ? `translateY(${interpolate(itemReveal, [0, 1], [12, 0])}px)`
                  : "none",
              minWidth: compact ? "unset" : 0,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <span
                style={{
                  width: 8,
                  height: 8,
                  borderRadius: 999,
                  flexShrink: 0,
                  background: isFocused ? (lightCard ? theme.accent : pal.border) : (lightCard ? "#94a3b8" : `${pal.border}66`),
                  boxShadow: isFocused && !lightCard ? `0 0 10px ${pal.border}` : "none",
                }}
              />
              <div
                style={{
                  fontSize: FONT_SIZE_SECONDARY,
                  lineHeight: 1.35,
                  color: textColor,
                  fontWeight: isFocused ? 700 : 600,
                  letterSpacing: 0.2,
                }}
              >
                {point}
              </div>
            </div>
          </div>
        );
      })}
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
  const cardReveal = (idx: number): { isRevealed: boolean; opacityScale: number; slideY: number } => {
    if (!revealState.progressive) return { isRevealed: true, opacityScale: 1, slideY: 0 };
    const firstFrame = revealState.firstFrameByIndex.get(idx) ?? 0;
    if (frame < firstFrame) return { isRevealed: false, opacityScale: 0, slideY: 16 };
    const prog = interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    return { isRevealed: true, opacityScale: prog, slideY: interpolate(prog, [0, 1], [16, 0]) };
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
                opacity: rev.isRevealed ? rev.opacityScale * (isDimmed ? 0.65 : 1) : 0.22,
                transform: `translateY(${rev.isRevealed ? rev.slideY : 4}px)`,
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
              <div style={{ fontSize: FONT_SIZE_BODY, lineHeight: 1.25, fontWeight: 700, color: lightCard ? "#0f172a" : "#f8fafc", flex: 1 }}>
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
            opacity: leadRev.isRevealed ? leadRev.opacityScale * (leadDimmed ? 0.65 : 1) : 0.22,
            transform: `translateY(${leadRev.isRevealed ? leadRev.slideY : 4}px)`,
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
            <div style={{ fontSize: FONT_SIZE_BODY, lineHeight: 1.25, fontWeight: 800, color: lightCard ? "#0f172a" : "#f8fafc" }}>{lead || "Overview"}</div>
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
                    opacity: supRev.isRevealed ? supRev.opacityScale * (isDimmed ? 0.65 : 1) : 0.22,
                    transform: `translateY(${supRev.isRevealed ? supRev.slideY : 4}px)`,
                    display: "flex",
                    flexDirection: "column",
                    justifyContent: "space-between",
                  }}
                >
                  <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, color: lightCard ? (isFocused ? "#047857" : lpal.text) : pal.text }}>
                    Takeaway {index + 2}
                  </div>
                  <div style={{ fontSize: FONT_SIZE_BODY, lineHeight: 1.25, fontWeight: 700, color: lightCard ? "#0f172a" : "#f8fafc" }}>{point}</div>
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
                opacity: rev.isRevealed ? rev.opacityScale * (isDimmed ? 0.65 : 1) : 0.22,
                transform: `translateY(${rev.isRevealed ? rev.slideY : 4}px)`,
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
              }}
            >
              <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 700, letterSpacing: 1.4, textTransform: "uppercase", color: lightCard ? lpal.text : pal.text }}>
                Point {index + 1}
              </div>
              <div style={{ fontSize: FONT_SIZE_BODY, lineHeight: 1.25, fontWeight: 700, color: lightCard ? "#0f172a" : "#f8fafc" }}>{point}</div>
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

const DIAGRAM_CORNER_TICKS = [
  "M 18 38 L 18 18 L 38 18",
  "M 1562 18 L 1582 18 L 1582 38",
  "M 18 662 L 18 682 L 38 682",
  "M 1562 682 L 1582 682 L 1582 662",
] as const;

const estimatePillTextWidthPx = (text: string): number => {
  let width = 0;
  for (const ch of text) {
    let factor = 0.62;
    if ("ilI.,:;|!'` ".includes(ch)) factor = 0.38;
    else if ("mwMW@%".includes(ch)) factor = 0.9;
    else if (ch >= "A" && ch <= "Z") factor = 0.72;
    else if ((ch.codePointAt(0) ?? 0) > 0x2fff) factor = 1.05;
    width += factor * FONT_SIZE_SECONDARY;
  }
  return width;
};

const diagramBoxesOverlap = (
  a: { x: number; y: number; width: number; height: number },
  b: { x: number; y: number; width: number; height: number },
  pad = 0,
): boolean => (
  a.x < b.x + b.width + pad &&
  a.x + a.width + pad > b.x &&
  a.y < b.y + b.height + pad &&
  a.y + a.height + pad > b.y
);

const resolveNonOverlappingPillRect = (
  anchors: Array<{ x: number; y: number }>,
  width: number,
  height: number,
  nodes: DiagramNode[],
  placed: Array<{ x: number; y: number; width: number; height: number }>,
): { x: number; y: number; width: number; height: number } => {
  const clampRect = (cx: number, cy: number) => ({
    x: Math.max(12, Math.min(1600 - 12 - width, Math.round(cx - width / 2))),
    y: Math.max(12, Math.min(700 - 12 - height, Math.round(cy - height / 2))),
    width,
    height,
  });
  const offsets: Array<[number, number]> = [
    [0, 0],
    [0, -34],
    [0, 34],
    [0, -66],
    [0, 66],
    [0, -98],
    [0, 98],
    [-32, 0],
    [32, 0],
    [-32, -48],
    [32, -48],
    [-32, 48],
    [32, 48],
    [0, -132],
    [0, 132],
  ];
  let bestRect = clampRect(anchors[0].x, anchors[0].y);
  let bestPenalty = Infinity;
  for (const anchor of anchors) {
    for (const [dx, dy] of offsets) {
      const cand = clampRect(anchor.x + dx, anchor.y + dy);
      const nodeHit = nodes.some((n) => diagramBoxesOverlap(cand, n, 6));
      const labelHit = placed.some((p) => diagramBoxesOverlap(cand, p, 6));
      if (!nodeHit && !labelHit) {
        return cand;
      }
      const penalty =
        nodes.reduce((acc, n) => acc + (diagramBoxesOverlap(cand, n, 6) ? 10 : 0), 0) +
        placed.reduce((acc, p) => acc + (diagramBoxesOverlap(cand, p, 6) ? 5 : 0), 0);
      if (penalty < bestPenalty) {
        bestPenalty = penalty;
        bestRect = cand;
      }
    }
  }
  return bestRect;
};

const splitEdgePillLines = (label: string, maxWidthPx: number, forceTwoLines: boolean): string[] => {
  const trimmed = label.trim().replace(/\s+/g, " ");
  if (!trimmed) return [];
  const words = trimmed.split(/\s+/).filter(Boolean);
  if (words.length >= 2 && (forceTwoLines || estimatePillTextWidthPx(trimmed) + 32 > maxWidthPx)) {
    let bestSplit = 1;
    let bestScore = Infinity;
    for (let i = 1; i < words.length; i++) {
      const l1 = words.slice(0, i).join(" ");
      const l2 = words.slice(i).join(" ");
      const score = Math.max(estimatePillTextWidthPx(l1), estimatePillTextWidthPx(l2));
      if (score < bestScore) {
        bestScore = score;
        bestSplit = i;
      }
    }
    return [words.slice(0, bestSplit).join(" "), words.slice(bestSplit).join(" ")];
  }
  return [trimmed];
};

const trimPathEnd = (pts: Array<{ x: number; y: number }>, trimPx = 4): Array<{ x: number; y: number }> => {
  if (pts.length < 2) return pts;
  const prev = pts[pts.length - 2];
  const last = pts[pts.length - 1];
  const dx = last.x - prev.x;
  const dy = last.y - prev.y;
  const dist = Math.hypot(dx, dy);
  if (dist <= trimPx + 4) return pts;
  return [
    ...pts.slice(0, -1),
    { x: last.x - (dx / dist) * trimPx, y: last.y - (dy / dist) * trimPx },
  ];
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
      const rowBackward = sameRow && to.x + to.width <= from.x;
      const backward = !sameCol && !sameRow && to.x + to.width <= from.x;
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
    if (edgeProgress > 0.85 && edgeRevealed) {
      try {
        const totalLen = getLength(basePath);
        if (Number.isFinite(totalLen) && totalLen > 4) {
          const pulseT = (frame * 0.022 + index * 0.27) % 1;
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
          ? (isRevealed ? interpolate(frame, [revealStart, revealStart + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
          : (nodeProgress * (isRevealed ? 1 : 0.44));
        const progressiveTranslate = hasProgressiveNodes
          ? (isRevealed ? interpolate(progressiveOpacity, [0, 1], [16, 0]) : 16)
          : interpolate(nodeProgress, [0, 1], [18, 0]);
        const progressiveScale = hasProgressiveNodes
          ? (isRevealed ? interpolate(progressiveOpacity, [0, 1], [0.96, 1]) : 0.96)
          : interpolate(nodeProgress, [0, 1], [0.95, 1]);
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
                y={twoLines ? cy - 8 : cy + 9}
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

const ComparisonPanel: React.FC<{
  items: Array<{ label: string; value: string; detail?: string }>;
  theme: VideoTheme;
  keyPoints: string[];
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
}> = ({ items, theme, keyPoints, beat, beats, sectionStartFrame = 0 }) => {
  const frame = useCurrentFrame();
  const columns = Math.max(2, Math.min(4, items.length));
  if (beat?.focal_target?.focus_index !== undefined && beat.focal_target.focus_index >= items.length) throw new Error("Invalid comparison focus");
  items.forEach(item => {
    requireTextDensity(item.value, (1500 / columns) - 56, 48, 3);
    if (item.detail) requireTextDensity(item.detail, (1500 / columns) - 56, FONT_SIZE_BODY, 4);
  });
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", items.length);
  const lightCard = isLightCardTheme(theme);

  return (
    <div
      data-scene="comparison-panel"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth: 1600,
        borderRadius: 24,
        padding: 28,
        background: lightCard ? "#ffffff" : (theme.cardBg || "rgba(19, 27, 42, 0.94)"),
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : `1px solid ${theme.cardBorder || "rgba(148, 163, 184, 0.16)"}`,
        boxShadow: lightCard
          ? "0 24px 60px rgba(0, 0, 0, 0.24)"
          : "0 24px 60px rgba(0, 0, 0, 0.45)",
      }}
    >
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${columns}, 1fr)`, gap: 18 }}>
        {items.map((item, index) => {
          const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(index) ?? 0) : 0;
          const isRevealed = !revealState.progressive || frame >= firstFrame;
          const reveal = revealState.progressive
            ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
            : interpolate(frame, [10 + index * 12, 28 + index * 12], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
          const pal = SEMANTIC_CARD_PALETTE[index % SEMANTIC_CARD_PALETTE.length];
          const isFocused = isRevealed && beat?.focal_target?.focus_index === index;
          const lightAccents = ["#047857", "#b45309", "#1d4ed8", "#b91c1c"];
          const lightLabelColor = lightAccents[index % lightAccents.length];
          return (
            <div
              key={`${item.label}-${index}`}
              data-comparison-index={index}
              data-focused={isFocused ? "true" : "false"}
              data-revealed={isRevealed ? "true" : "false"}
              style={{
                minHeight: 320,
                borderRadius: 20,
                padding: 24,
                background: lightCard
                  ? (isFocused ? "#f0f9ff" : "#f8fafc")
                  : isFocused
                    ? `linear-gradient(180deg, ${pal.bg}, rgba(11,20,40,0.95))`
                    : "linear-gradient(180deg, rgba(11,20,40,0.92), rgba(7,13,28,0.96))",
                border: lightCard
                  ? `2px solid ${isFocused ? theme.accent : "#e2e8f0"}`
                  : `1.5px solid ${isFocused ? pal.border : `${pal.border}66`}`,
                boxShadow: lightCard
                  ? (isFocused ? "0 14px 28px rgba(37, 99, 235, 0.14)" : "0 8px 18px rgba(15, 23, 42, 0.06)")
                  : isFocused ? `0 0 30px ${pal.glow}` : "0 14px 28px rgba(0,0,0,0.35)",
                opacity: isRevealed ? reveal * (beat?.focal_target?.focus_index === undefined || isFocused ? 1 : .66) : 0.22,
                transform: `translateY(${isRevealed ? interpolate(reveal, [0, 1], [18, 0]) : 4}px)`,
                display: "flex",
                flexDirection: "column",
              }}
            >
              <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, letterSpacing: 1.5, textTransform: "uppercase", color: lightCard ? lightLabelColor : pal.text }}>
                {item.label}
              </div>
              <div style={{ marginTop: 14, width: "100%", height: 6, borderRadius: 999, background: lightCard ? "#e2e8f0" : "rgba(255,255,255,0.06)", overflow: "hidden" }}>
                <div
                  style={{
                    width: `${Math.round(reveal * 100)}%`,
                    height: "100%",
                    borderRadius: 999,
                    background: lightCard ? lightLabelColor : `linear-gradient(90deg, ${pal.border}, ${pal.text})`,
                  }}
                />
              </div>
              <div style={{ marginTop: 20, fontSize: 48, lineHeight: 1.15, fontWeight: 800, color: lightCard ? "#0f172a" : "#f8fafc" }}>
                {item.value}
              </div>
              {item.detail ? <div style={{ marginTop: 18, fontSize: FONT_SIZE_BODY, lineHeight: 1.3, color: lightCard ? "#334155" : "#cbd5e1" }}>{item.detail}</div> : null}
            </div>
          );
        })}
      </div>
      <div style={{ marginTop: 22 }}>
        <InsightList points={keyPoints} theme={theme} compact activeIndex={beat?.focal_target?.key_point_index} beats={beats} sectionStartFrame={sectionStartFrame} />
      </div>
    </div>
  );
};

const TablePanel: React.FC<{
  headers: string[];
  rows: string[][];
  theme: VideoTheme;
  keyPoints: string[];
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
}> = ({
  headers,
  rows,
  theme,
  keyPoints,
  beat,
  beats,
  sectionStartFrame = 0,
}) => {
  const frame = useCurrentFrame();
  const columnCount = Math.max(1, headers.length);
  if (beat?.focal_target?.focus_index !== undefined && beat.focal_target.focus_index >= rows.length) throw new Error("Invalid table focus");
  rows.forEach(row => row.forEach(cell => requireTextDensity(cell, 1560 / columnCount - 40, FONT_SIZE_BODY, 2)));
  const revealState = computeProgressiveReveal(beats, sectionStartFrame, "focus_index", rows.length);
  const earliestRowFrame = revealState.progressive && revealState.firstFrameByIndex.size > 0
    ? Math.min(...Array.from(revealState.firstFrameByIndex.values()))
    : 0;
  const isTableOverview = revealState.progressive && beat?.focal_target?.focus_index === undefined && frame < earliestRowFrame;
  const lightCard = isLightCardTheme(theme);

  return (
    <div
      data-scene="table-panel"
      data-card-surface={lightCard ? "light" : "dark"}
      style={{
        width: "100%",
        maxWidth: 1600,
        borderRadius: 24,
        overflow: "hidden",
        background: lightCard ? "#ffffff" : (theme.cardBg || "rgba(19, 27, 42, 0.94)"),
        border: lightCard ? "1px solid rgba(15, 23, 42, 0.10)" : `1px solid ${theme.cardBorder || "rgba(148, 163, 184, 0.16)"}`,
        boxShadow: lightCard
          ? "0 24px 60px rgba(0, 0, 0, 0.24)"
          : "0 24px 60px rgba(0, 0, 0, 0.45)",
      }}
    >
      <div style={{ padding: "20px 26px", borderBottom: lightCard ? "1px solid #e2e8f0" : `1px solid ${theme.accent}33`, color: lightCard ? "#047857" : theme.accent, fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, letterSpacing: 1.6, textTransform: "uppercase" }}>
        Summary Comparison
      </div>
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${columnCount}, 1fr)`, background: lightCard ? "#f1f5f9" : `${theme.accent}1a` }}>
        {headers.map((header) => (
          <div key={header} style={{ padding: "16px 20px", fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, color: lightCard ? "#0f172a" : "#f8fafc", borderRight: lightCard ? "1px solid #e2e8f0" : "1px solid rgba(255,255,255,0.08)" }}>
            {header}
          </div>
        ))}
      </div>
      {rows.map((row, rowIndex) => {
        const firstFrame = revealState.progressive ? (revealState.firstFrameByIndex.get(rowIndex) ?? 0) : 0;
        const isRevealed = !revealState.progressive || frame >= firstFrame;
        const reveal = revealState.progressive
          ? (isRevealed ? interpolate(frame, [firstFrame, firstFrame + 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 0)
          : interpolate(frame, [12 + rowIndex * 10, 28 + rowIndex * 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
        const pal = SEMANTIC_CARD_PALETTE[rowIndex % SEMANTIC_CARD_PALETTE.length];
        const isFocused = isRevealed && beat?.focal_target?.focus_index === rowIndex;
        return (
          <div
            key={`row-${rowIndex}`}
            data-table-row-index={rowIndex}
            data-focused={isFocused ? "true" : "false"}
            data-revealed={isRevealed ? "true" : "false"}
            style={{
              display: "grid",
              gridTemplateColumns: `repeat(${columnCount}, 1fr)`,
              background: lightCard
                ? (isFocused ? "#eff6ff" : rowIndex % 2 === 0 ? "#ffffff" : "#f8fafc")
                : isFocused
                  ? `linear-gradient(90deg, ${pal.bg}, rgba(15,23,42,0.88))`
                  : rowIndex % 2 === 0
                    ? "rgba(11,20,40,0.86)"
                    : "rgba(15,23,42,0.68)",
              borderLeft: `4px solid ${lightCard ? (isFocused ? theme.accent : "#cbd5e1") : (isFocused ? pal.border : `${pal.border}88`)}`,
              boxShadow: isFocused && !lightCard ? `inset 0 0 24px ${pal.glow}` : undefined,
              opacity: isRevealed ? reveal * (beat?.focal_target?.focus_index === undefined || isFocused ? 1 : .66) : isTableOverview ? 0.58 : 0,
              transform: revealState.progressive ? `translateY(${interpolate(reveal, [0, 1], [12, 0])}px)` : undefined,
            }}
          >
            {headers.map((_, colIndex) => (
              <div key={`${rowIndex}-${colIndex}`} style={{ padding: "18px 20px", fontSize: FONT_SIZE_BODY, lineHeight: 1.25, color: lightCard ? (colIndex === 0 ? "#0f172a" : "#334155") : (colIndex === 0 ? "#f8fafc" : "#cbd5e1"), fontWeight: colIndex === 0 ? 800 : 500, borderRight: lightCard ? "1px solid #e2e8f0" : "1px solid rgba(255,255,255,0.06)", borderTop: lightCard ? "1px solid #e2e8f0" : "1px solid rgba(255,255,255,0.06)" }}>
                {row[colIndex] || ""}
              </div>
            ))}
          </div>
        );
      })}
      <div style={{ padding: "20px 26px 24px" }}>
        <InsightList points={keyPoints} theme={theme} compact activeIndex={beat?.focal_target?.key_point_index} beats={beats} sectionStartFrame={sectionStartFrame} />
      </div>
    </div>
  );
};

const TerminalPanel: React.FC<{
  commands: string[];
  theme: VideoTheme;
  title: string;
  toolLabel: string;
  keyPoints: string[];
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
  recording?: PrecomputedTerminalRecording;
}> = ({
  commands,
  theme,
  title,
  toolLabel,
  keyPoints,
  beat,
  beats,
  sectionStartFrame = 0,
  recording,
}) => {
  const validatedRecording = recording ? validatePrecomputedTerminalRecording(recording) : undefined;
  const displayCommands = validatedRecording ? validatedRecording.steps.map((s) => s.command) : commands;
  const activeIndex = beat?.focal_target?.recording_step_index ?? beat?.focal_target?.command_index ?? 0;
  if (beat?.focal_target?.command_index !== undefined && beat.focal_target.command_index >= displayCommands.length) {
    throw new Error("Invalid command focus");
  }
  displayCommands.forEach((command) => requireTextDensity(command, 1480, FONT_SIZE_BODY, 2));
  if (validatedRecording) {
    validatedRecording.steps.forEach((step) =>
      step.output_lines.forEach((line) => requireTextDensity(line, 1480, FONT_SIZE_SECONDARY, 2)),
    );
  }
  const activeStep = validatedRecording ? validatedRecording.steps[Math.min(activeIndex, validatedRecording.steps.length - 1)] : undefined;

  return (
    <div
      data-terminal-mode={validatedRecording ? "approved-recording" : "static-unexecuted"}
      style={{
        width: "100%",
        maxWidth: 1600,
        borderRadius: 24,
        overflow: "hidden",
        border: `1px solid ${theme.accent}55`,
        boxShadow: `0 28px 70px rgba(0,0,0,0.6), 0 0 50px ${theme.accent}22`,
        background: "rgba(2, 6, 23, 0.88)",
      }}
    >
      <div
        style={{
          height: 64,
          borderBottom: "1px solid rgba(255,255,255,0.12)",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0 20px",
          fontSize: FONT_SIZE_SECONDARY,
          color: "#93c5fd",
          fontFamily: dmSansFontFamily,
          letterSpacing: 1,
          textTransform: "uppercase",
        }}
      >
        <span>{stripEditorialMarkup(title)}</span>
        <span style={{ color: validatedRecording ? "#34d399" : "#22d3ee" }}>
          {validatedRecording ? "Approved sandboxed fixture" : toolLabel}
        </span>
      </div>

      <div style={{ padding: "22px 26px 10px" }}>
        {displayCommands.map((command, i) => {
          const stepInfo = validatedRecording?.steps[i];
          const isActive = i === activeIndex;
          const isOutputErrorLine = /^(?:[A-Z][A-Za-z0-9_]*Error\b|Error\s*:|Exception\s*:|Traceback\b|Process\s+terminated|Exit\s+code\b|Fatal\s*:|\[(?:ERROR|FATAL)\])/i.test(command.trim());
          const isOutputInfoLine = !isOutputErrorLine && /^(?:Warning\s*:|\[(?:WARN|INFO|DEBUG)\]|HTTP\/\d|Status\s*[:=]|Output\s*:)/i.test(command.trim());
          const isOutputLine = isOutputErrorLine || isOutputInfoLine;
          return (
            <ProgressiveFocus key={`${command}-${i}`} active={isActive} accent={theme.accent}>
              <div
                data-terminal-command-index={i}
                data-terminal-line-kind={isOutputLine ? "output" : "command"}
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 14,
                  minHeight: 34,
                  marginBottom: 8,
                  fontFamily: jetBrainsFontFamily,
                  fontSize: FONT_SIZE_BODY,
                  lineHeight: 1.35,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
                  {isOutputLine ? (
                    <span style={{ color: isOutputErrorLine ? "#f87171" : "#fbbf24", fontWeight: 700 }}>
                      {isOutputErrorLine ? "!" : ">"}
                    </span>
                  ) : !command.startsWith("$") ? (
                    <span style={{ color: "#22c55e" }}>$</span>
                  ) : null}
                  <span
                    style={{
                      color: isOutputErrorLine ? "#fca5a5" : isOutputInfoLine ? "#fde68a" : "#e2e8f0",
                      whiteSpace: "pre-wrap",
                      overflowWrap: "anywhere",
                    }}
                  >
                    {command}
                  </span>
                </div>
                {stepInfo ? (
                  <span style={{ fontSize: FONT_SIZE_SECONDARY, color: "#94a3b8", flexShrink: 0 }}>
                    {stepInfo.start_seconds.toFixed(1)}s–{stepInfo.end_seconds.toFixed(1)}s
                  </span>
                ) : null}
              </div>
              {isActive && stepInfo ? (
                <div
                  data-terminal-output-step={stepInfo.step_index}
                  style={{
                    margin: "6px 0 12px 28px",
                    padding: "10px 16px",
                    borderRadius: 12,
                    background: "rgba(15, 23, 42, 0.9)",
                    borderLeft: `3px solid ${theme.accent}`,
                    fontFamily: jetBrainsFontFamily,
                    fontSize: FONT_SIZE_SECONDARY,
                    color: "#cbd5e1",
                    lineHeight: 1.4,
                  }}
                >
                  {stepInfo.output_lines.map((outLine, outIdx) => (
                    <div key={`${stepInfo.step_index}-${outIdx}`}>{outLine}</div>
                  ))}
                </div>
              ) : null}
            </ProgressiveFocus>
          );
        })}
      </div>
      <div
        data-terminal-disclosure
        style={{ padding: "4px 26px 8px", fontSize: FONT_SIZE_SECONDARY, color: "#cbd5e1" }}
      >
        {validatedRecording
          ? `${validatedRecording.disclosure}${activeStep ? ` · exit=${activeStep.exit_code}` : ""}`
          : "Static command snippet · not executed"}
      </div>
      <div style={{ padding: "8px 26px 24px" }}>
        <InsightList points={keyPoints} theme={theme} compact activeIndex={beat?.focal_target?.key_point_index} beats={beats} sectionStartFrame={sectionStartFrame} />
      </div>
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

const renderDesignHeaderAccessory = (
  designSystem: DesignSystemName | undefined,
  sectionIndex: number,
  totalSections: number,
  accent: string,
): React.ReactNode => {
  if (!designSystem) return null;
  const stepLabel = `${String(sectionIndex + 1).padStart(2, "0")}/${String(Math.max(1, totalSections)).padStart(2, "0")}`;
  if (designSystem === "systems_blueprint") {
    return (
      <div
        data-design-chrome="systems_blueprint"
        style={{
          fontFamily: jetBrainsFontFamily,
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
          fontFamily: jetBrainsFontFamily,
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
          fontFamily: jetBrainsFontFamily,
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
          fontFamily: jetBrainsFontFamily,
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

export const SectionVisual: React.FC<{
  section: AgentVideoSection;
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
  const beat = activeVisualBeat(section.beats, sectionStartFrame + frame);
  const beatIndex = beat && section.beats ? section.beats.indexOf(beat) : -1;
  const prevBeat = beatIndex > 0 && section.beats ? section.beats[beatIndex - 1] : undefined;
  const beatStart = beat ? beat.start_frame - sectionStartFrame : 0;
  const beatDuration = beat ? beat.end_frame - beat.start_frame : 1;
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
  const activeMotionScene: MotionSceneName | undefined =
    (scene && (MOTION_SCENES as readonly string[]).includes(scene) ? (scene as MotionSceneName) : undefined) ??
    (!beat && conceptMode && section.motion_scene && (MOTION_SCENES as readonly string[]).includes(section.motion_scene)
      ? section.motion_scene
      : undefined);

  if (scene === "quote-card" || scene === "kinetic-stat" || scene === "evidence-shot") {
    const target = beat?.focal_target;
    const item = evidence.find(e => e.claim_id === target?.claim_id && (!target.source_id || e.source_id === target.source_id));
    const receipt = findPreviewReceipt(receipts, target, item);
    return <AbsoluteFill style={{ padding: "48px 96px 24px", display: "flex", flexDirection: "column", gap: 12 }}>
      <h1 style={{ margin: 0, fontSize: FONT_SIZE_HEADING }}>
        <EditorialHeadline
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
                text={section.section_title}
                sansFontFamily={dmSansFontFamily}
                serifFontFamily={serifFontFamilyFallback}
                accentColor={headlineAccent}
              />
            </h1>
          </div>
          {renderDesignHeaderAccessory(designSystem, sectionIndex, totalSections, theme.accent)}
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
              <DiagramBoard nodes={diagramPlan.nodes} edges={diagramPlan.edges} theme={theme} beat={beat} beats={section.beats} sectionStartFrame={sectionStartFrame} />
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
            fontSize: FONT_SIZE_HEADING,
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
            text={section.section_title}
            sansFontFamily={dmSansFontFamily}
            serifFontFamily={serifFontFamilyFallback}
            accentColor={headlineAccent}
          />
        </h1>
        {renderDesignHeaderAccessory(designSystem, sectionIndex, totalSections, theme.accent)}
        {section.content_kind === "illustrative" ? (
          <div data-visual-hint style={{ ...(editorialStyle ? { ...visualHintPillStyle("#94a3b8"), background: "rgba(148, 163, 184, 0.08)", border: "1px solid rgba(148, 163, 184, 0.25)" } : visualHintPillStyle(theme.accent)), alignSelf: "center" }}>
            Illustrative example
          </div>
        ) : null}
      </div>

      <CameraFrame motion={beat?.camera_motion} prevMotion={prevBeat?.camera_motion} beatStart={beatStart} duration={beatDuration}>
        {activeMotionScene ? (() => {
          const stages = normalizeMotionStages(section.diagram_nodes, keyPoints, section.section_title, activeMotionScene);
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
              sectionDurationFrames={sectionDurationFrames}
              lightCard={lightCard}
            />
          );
        })() : null}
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
        {!activeMotionScene && !stingerMode && statContrastMode && section.stat_contrast ? (
          <KineticStatContrast
            data={section.stat_contrast}
            accent={theme.accent}
            secondaryAccent={theme.secondaryAccent}
            beat={beat}
            beats={section.beats}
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
            beats={section.beats}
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
            beats={section.beats}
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
            beats={section.beats}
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
            beats={section.beats}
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
          <BenchmarkChart chart={section.benchmark_chart} accent={theme.accent} beat={beat} beats={section.beats} sectionStartFrame={sectionStartFrame} monoFontFamily={jetBrainsFontFamily} lightCard={lightCard} />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && leaderboardMode && section.leaderboard_items ? (
          <LeaderboardPanel items={section.leaderboard_items} title={stripEditorialMarkup(section.section_title)} accent={theme.accent} beat={beat} beats={section.beats} sectionStartFrame={sectionStartFrame} monoFontFamily={jetBrainsFontFamily} lightCard={lightCard} />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && scorecardMode && section.metric_cards ? (
          <MetricScorecard items={section.metric_cards} accent={theme.accent} beat={beat} beats={section.beats} sectionStartFrame={sectionStartFrame} monoFontFamily={jetBrainsFontFamily} lightCard={lightCard} />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && !scorecardMode && tableMode ? <TablePanel headers={section.table_headers || []} rows={section.table_rows || []} theme={theme} keyPoints={keyPoints} beat={beat} beats={section.beats} sectionStartFrame={sectionStartFrame} /> : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && !scorecardMode && !tableMode && comparisonMode ? <ComparisonPanel items={section.comparison_items || []} theme={theme} keyPoints={keyPoints} beat={beat} beats={section.beats} sectionStartFrame={sectionStartFrame} /> : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && !scorecardMode && !tableMode && !comparisonMode && !diagramMode && terminalMode ? (
          <TerminalPanel
            commands={commandList}
            theme={theme}
            title={`${stripEditorialMarkup(section.section_title)} Workflow`}
            toolLabel={toolLabel}
            keyPoints={keyPoints}
            beat={beat}
            beats={section.beats}
            sectionStartFrame={sectionStartFrame}
            recording={section.terminal_recording}
          />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && !scorecardMode && !tableMode && !comparisonMode && !diagramMode && !terminalMode && configMode ? (
          <CodeBlock
            code={configCode}
            theme={theme}
            keyPoints={keyPoints}
            beat={beat}
            beats={section.beats}
            sectionStartFrame={sectionStartFrame}
            precomputedTokens={beat?.focal_target?.source_field === "code" ? section.code_tokens : (section.config_tokens || section.code_tokens)}
            callouts={section.code_callouts}
          />
        ) : null}
        {!activeMotionScene && !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode && !editorialSplitMode && !benchmarkMode && !leaderboardMode && !scorecardMode && !tableMode && !comparisonMode && !diagramMode && !terminalMode && !configMode && hasCode ? (
          <CodeBlock code={section.code || ""} theme={theme} keyPoints={keyPoints} beat={beat} beats={section.beats} sectionStartFrame={sectionStartFrame} precomputedTokens={section.code_tokens} callouts={section.code_callouts} />
        ) : null}
        {!activeMotionScene && conceptMode ? <div style={{ width: "100%" }}>
          {["diagram", "architecture", "workflow"].includes(visualHint) && !hasDiagramAsset ? <div style={{ fontSize: FONT_SIZE_SECONDARY, marginBottom: 16 }}>No vetted topology · concept preview</div> : null}
          <ConceptPanel points={keyPoints} theme={theme} iconName={section.visual_icon} variant={conceptVariant} beat={beat} beats={section.beats} sectionStartFrame={sectionStartFrame} />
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

const ProgressHeader: React.FC<{
  frame: number;
  durationInFrames: number;
  title: string;
  theme: VideoTheme;
}> = ({ frame, durationInFrames, title, theme }) => {
  const progress = interpolate(frame, [0, durationInFrames], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <div
      style={{
        position: "absolute",
        top: 0,
        left: 0,
        right: 0,
        padding: "32px 64px",
        display: "flex",
        flexDirection: "column",
        gap: 16,
        zIndex: 100,
      }}
    >
      <div
        style={{
          display: "flex",
          justifyContent: "flex-start",
          alignItems: "center",
          fontSize: FONT_SIZE_SECONDARY,
          letterSpacing: 2,
          fontWeight: 600,
          textTransform: "uppercase",
          color: "rgba(255,255,255,0.7)",
          fontFamily: dmSansFontFamily,
        }}
      >
        <span>{stripEditorialMarkup(title)}</span>
      </div>
      <div style={{ height: 4, background: "rgba(255,255,255,0.1)", borderRadius: 999, overflow: "hidden" }}>
        <div
          style={{
            width: `${progress * 100}%`,
            height: "100%",
            background: `linear-gradient(90deg, ${theme.bg2}, ${theme.accent})`,
            boxShadow: `0 0 20px ${theme.accent}`,
          }}
        />
      </div>
    </div>
  );
};

const OutroOverlay: React.FC<{ callToAction: string; theme: VideoTheme }> = ({ callToAction, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const pop = spring({
    frame,
    fps,
    config: { damping: 20, stiffness: 120, mass: 0.8 },
  });

  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
      <div
        style={{
          borderRadius: 40,
          padding: "80px 120px",
          textAlign: "center",
          transform: `scale(${interpolate(pop, [0, 1], [0.8, 1])})`,
          background: `linear-gradient(135deg, rgba(10, 15, 28, 0.9), rgba(20, 25, 40, 0.9))`,
          border: `2px solid ${theme.accent}66`,
          boxShadow: `0 40px 100px rgba(0,0,0,0.8), 0 0 80px ${theme.accent}33`,
          backdropFilter: "blur(20px)",
          opacity: pop,
        }}
      >
        <h2
          style={{
            margin: 0,
            fontSize: 72,
            lineHeight: 1.1,
            letterSpacing: -1,
            fontWeight: 700,
            color: "#ffffff",
            fontFamily: dmSansFontFamily,
            textShadow: `0 10px 30px rgba(0,0,0,0.5)`,
          }}
        >
          {callToAction}
        </h2>
        <div
          style={{
            marginTop: 30,
            width: 80,
            height: 6,
            background: theme.accent,
            borderRadius: 3,
            margin: "30px auto 0",
            boxShadow: `0 0 20px ${theme.accent}`,
          }}
        />
      </div>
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
      <AnimatedBackground theme={theme} editorial={editorial} designSystem={designSystem} />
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
const SectionDissolve: React.FC<{ durationInFrames: number; children: React.ReactNode }> = ({
  durationInFrames,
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
  return <AbsoluteFill style={{ opacity: Math.min(fadeIn, fadeOut) }}>{children}</AbsoluteFill>;
};

const BottomProgressBar: React.FC<{ totalFrames: number; accent: string }> = ({ totalFrames, accent }) => {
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

const VIDEO_FRAME_COLORS: Record<string, { border: string; glow: string; innerGlow: string; hairline: string }> = {
  purple: {
    border: "rgba(192, 132, 252, 0.92)",
    glow: "rgba(168, 85, 247, 0.55)",
    innerGlow: "rgba(168, 85, 247, 0.20)",
    hairline: "rgba(233, 213, 255, 0.26)",
  },
  cyan: {
    border: "rgba(103, 232, 249, 0.90)",
    glow: "rgba(34, 211, 238, 0.52)",
    innerGlow: "rgba(34, 211, 238, 0.18)",
    hairline: "rgba(207, 250, 254, 0.24)",
  },
  emerald: {
    border: "rgba(110, 231, 183, 0.90)",
    glow: "rgba(16, 185, 129, 0.52)",
    innerGlow: "rgba(16, 185, 129, 0.18)",
    hairline: "rgba(209, 250, 229, 0.24)",
  },
  blue: {
    border: "rgba(147, 197, 253, 0.90)",
    glow: "rgba(59, 130, 246, 0.52)",
    innerGlow: "rgba(59, 130, 246, 0.18)",
    hairline: "rgba(219, 234, 254, 0.24)",
  },
  amber: {
    border: "rgba(252, 211, 77, 0.90)",
    glow: "rgba(245, 158, 11, 0.52)",
    innerGlow: "rgba(245, 158, 11, 0.18)",
    hairline: "rgba(254, 243, 199, 0.24)",
  },
  rose: {
    border: "rgba(253, 164, 175, 0.90)",
    glow: "rgba(244, 63, 94, 0.52)",
    innerGlow: "rgba(244, 63, 94, 0.18)",
    hairline: "rgba(255, 228, 230, 0.24)",
  },
};

const VideoFrameOverlay: React.FC<{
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
  const isHairlineBlueprint = resolvedName === "theme" && designSystem === "systems_blueprint";

  return (
    <div
      data-video-frame={tag}
      style={{
        position: "absolute",
        inset: 0,
        pointerEvents: "none",
        zIndex: 115,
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

const VALID_DESIGN_SYSTEM_SET = new Set<DesignSystemName>([
  "editorial_magazine",
  "systems_blueprint",
  "benchmark_lab",
  "incident_dossier",
  "clean_keynote",
]);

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
      <AnimatedBackground theme={theme} editorial={editorialStyle} designSystem={effectiveDesignSystem} />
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
              <SectionDissolve durationInFrames={dur}>
                <SectionVisual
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
          <EndScreenWithSubscribe callToAction={callToAction} theme={theme} editorial={editorialStyle} paletteKey={paletteKey} designSystem={effectiveDesignSystem} />
        </Sequence>
        <VideoFrameOverlay frameColor={frame_color} themeAccent={theme.accent} surfaceMode={theme.surfaceMode} designSystem={effectiveDesignSystem} />
        <CaptionBar enabled={captions_enabled} cues={caption_cues} timingMode={caption_timing_mode} fontFamily={dmSansFontFamily} />
        <BottomProgressBar totalFrames={timing.total_duration_frames} accent={theme.accent} />
    </AbsoluteFill>
  );
};
