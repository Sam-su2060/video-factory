import { loadFont as loadDMSans } from "@remotion/google-fonts/DMSans";
import { loadFont as loadJetBrainsMono } from "@remotion/google-fonts/JetBrainsMono";
import { noise2D } from "@remotion/noise";
import { evolvePath, warpPath } from "@remotion/paths";
import { Circle, Polygon, Star, Triangle } from "@remotion/shapes";
import { TransitionSeries } from "@remotion/transitions";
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

const { fontFamily: dmSansFontFamily } = loadDMSans("normal", { weights: ["400", "500", "700"], subsets: ["latin"] });
const { fontFamily: jetBrainsFontFamily } = loadJetBrainsMono("normal", { weights: ["400", "700"], subsets: ["latin"] });

export type AgentVideoSection = {
  id: string;
  text: string;
  audio_path: string;
  duration_seconds: number;
  start_time?: number;
  code?: string;
  config_snippet?: string;
  command_list?: string[];
  key_points?: string[];
  diagram_nodes?: Array<{ id: string; label: string; tone?: "control" | "infra" | "workload" }>;
  diagram_edges?: Array<{ from: string; to: string; label?: string }>;
  diagram_asset_path?: string;
  table_headers?: string[];
  table_rows?: string[][];
  comparison_items?: Array<{ label: string; value: string; detail?: string }>;
  section_title: string;
  visual_hint: string;
  visual_icon: string;
};

export interface AgentSkillsVideoProps {
  title?: string;
  subtitle?: string;
  presenter?: string;
  callToAction?: string;
  voiceoverFile?: string;
  sections?: AgentVideoSection[];
  total_duration_seconds?: number;
}

const FPS = 30;
const SECTION_AUDIO_LEAD_IN_FRAMES = 10;
// Increased tail frames to 40 so fast-paced TTS finishes comfortably before the next scene starts
const SECTION_VISUAL_TAIL_FRAMES = 40;
const OUTRO_SECONDS = 7;
// Section content dissolves in during the silent lead-in and out during the silent
// tail, so transitions are smooth but never overlap narration. Sections do not
// cross-fade against each other (each scene briefly dips to the page background),
// which keeps audio sample-accurate and avoids muddy full-screen crossfades.
const SECTION_FADE_IN_FRAMES = SECTION_AUDIO_LEAD_IN_FRAMES;
const SECTION_FADE_OUT_FRAMES = 15;

type VideoTheme = {
  bg1: string;
  bg2: string;
  accent: string;
};

type ShapeType = typeof Circle | typeof Star | typeof Triangle | typeof Polygon;

type DiagramNode = {
  id: string;
  label: string;
  x: number;
  y: number;
  width: number;
  height: number;
  tone: "control" | "infra" | "workload";
};

type DiagramEdge = {
  id: string;
  from: string;
  to: string;
  label: string;
  bend?: number;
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

const normalizeSections = (sections: AgentVideoSection[]): AgentVideoSection[] => {
  const cleaned = sections
    .filter((s) => s && typeof s.text === "string" && s.text.trim().length > 0)
    .map((s, index) => ({
      id: s.id || `section_${index + 1}`,
      text: s.text.trim(),
      audio_path: s.audio_path,
      duration_seconds: Number.isFinite(s.duration_seconds)
        ? Math.max(3, Number(s.duration_seconds))
        : 8,
      start_time: Number.isFinite(s.start_time) ? Number(s.start_time) : undefined,
      code: s.code,
      config_snippet: s.config_snippet,
      command_list: Array.isArray(s.command_list)
        ? s.command_list.map((line) => String(line))
        : undefined,
      key_points: Array.isArray(s.key_points)
        ? s.key_points.map((point) => String(point)).filter((point) => point.trim().length > 0).slice(0, 4)
        : undefined,
      diagram_nodes: Array.isArray(s.diagram_nodes)
        ? s.diagram_nodes
            .map((node) => ({
              id: String((node as { id?: string }).id || ""),
              label: String((node as { label?: string }).label || ""),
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

function getTheme(topic: string): VideoTheme {
  const palettes: VideoTheme[] = [
    { bg1: "#0a0f1a", bg2: "#141e30", accent: "#60a5fa" },
    { bg1: "#111827", bg2: "#1f2937", accent: "#22d3ee" },
    { bg1: "#1a1025", bg2: "#2b1d3f", accent: "#a78bfa" },
    { bg1: "#0f172a", bg2: "#1e293b", accent: "#38bdf8" },
    { bg1: "#10261f", bg2: "#1c3a32", accent: "#34d399" },
    { bg1: "#24140f", bg2: "#3a231d", accent: "#f59e0b" },
    { bg1: "#1a1018", bg2: "#2c1a28", accent: "#f472b6" },
  ];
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

const toPascalCase = (str: string) => {
  if (!str) return "Zap";
  return str
    .split("-")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
    .join("");
};

const AnimatedBackground: React.FC<{ theme: VideoTheme }> = ({ theme }) => {
  const frame = useCurrentFrame();

  const nx1 = noise2D("x1", frame * 0.002, 0);
  const ny1 = noise2D("y1", frame * 0.002, 0);
  const nx2 = noise2D("x2", frame * 0.002, 0);
  const ny2 = noise2D("y2", frame * 0.002, 0);

  const x1 = interpolate(nx1, [-1, 1], [20, 80]);
  const y1 = interpolate(ny1, [-1, 1], [20, 80]);
  const x2 = interpolate(nx2, [-1, 1], [20, 80]);
  const y2 = interpolate(ny2, [-1, 1], [20, 80]);

  return (
    <AbsoluteFill style={{ backgroundColor: theme.bg1 }}>
      <div
        style={{
          position: "absolute",
          width: "100%",
          height: "100%",
          background: `radial-gradient(circle at ${x1}% ${y1}%, ${theme.bg2} 0%, transparent 60%), radial-gradient(circle at ${x2}% ${y2}%, ${theme.accent}22 0%, transparent 50%)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: 0,
          opacity: 0.04,
          backgroundImage: `url("data:image/svg+xml,%3Csvg viewBox='0 0 200 200' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='noiseFilter'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.8' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23noiseFilter)'/%3E%3C/svg%3E")`,
        }}
      />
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

  const floatY = Math.sin(frame * 0.05) * 10;
  const rotate = Math.cos(frame * 0.03) * 5;
  const iconMap = icons as Record<string, LucideIcon>;
  const pascalName = toPascalCase(iconName);
  const IconComponent = iconMap[pascalName] ?? icons.Zap;

  return (
    <div
      style={{
        transform: `scale(${enter}) translateY(${floatY}px) rotate(${rotate}deg)`,
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
        width: 160,
        height: 160,
        borderRadius: 40,
        background: `linear-gradient(135deg, ${theme.bg2}, ${theme.bg1})`,
        boxShadow: `0 20px 40px rgba(0,0,0,0.4), inset 0 1px 0 rgba(255,255,255,0.1), 0 0 40px ${theme.accent}33`,
        border: `1px solid ${theme.accent}66`,
      }}
    >
      <IconComponent size={80} color={theme.accent} strokeWidth={1.5} />
    </div>
  );
};

const renderShape = (shape: ShapeType, size: number, theme: VideoTheme) => {
  if (shape === Circle) {
    return <Circle radius={size} fill="transparent" stroke={theme.accent} strokeWidth={3} />;
  }
  if (shape === Star) {
    return (
      <Star
        innerRadius={size * 0.5}
        outerRadius={size}
        points={5}
        fill="transparent"
        stroke={theme.accent}
        strokeWidth={3}
      />
    );
  }
  if (shape === Triangle) {
    return (
      <Triangle
        length={size * 2}
        direction="right"
        fill="transparent"
        stroke={theme.accent}
        strokeWidth={3}
      />
    );
  }
  return (
    <Polygon
      radius={size}
      points={6}
      fill="transparent"
      stroke={theme.accent}
      strokeWidth={3}
    />
  );
};

const FloatingShapes: React.FC<{ visualHint: string; theme: VideoTheme }> = ({ visualHint, theme }) => {
  const frame = useCurrentFrame();

  const getShapes = (): ShapeType[] => {
    switch (visualHint) {
      case "code":
        return [Polygon, Triangle, Circle];
      case "diagram":
      case "architecture":
        return [Circle, Polygon, Polygon, Circle];
      case "terminal":
        return [Triangle, Triangle, Circle];
      default:
        return [Circle, Star, Triangle];
    }
  };

  const shapeComponents = getShapes();

  return (
    <AbsoluteFill>
      {shapeComponents.map((shape, i) => {
        const nx = noise2D(`shape-x-${i}`, frame * 0.001, 0);
        const ny = noise2D(`shape-y-${i}`, frame * 0.001, 0);
        const x = interpolate(nx, [-1, 1], [10, 90]);
        const y = interpolate(ny, [-1, 1], [10, 90]);
        const rotation = frame * (0.2 + i * 0.1);
        const baseSize = 60 + i * 30;

        return (
          <div
            key={`${visualHint}-${i}`}
            style={{
              position: "absolute",
              left: `${x}%`,
              top: `${y}%`,
              transform: `translate(-50%, -50%) rotate(${rotation}deg)`,
              opacity: 0.12,
            }}
          >
            {renderShape(shape, baseSize, theme)}
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

const slugifyTitle = (value: string): string => {
  return (
    value
      .toLowerCase()
      .replace(/[^a-z0-9-]+/g, "-")
      .replace(/^-+|-+$/g, "") || "section"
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

const toTone = (value?: string): "control" | "infra" | "workload" => {
  if (value === "control" || value === "infra" || value === "workload") {
    return value;
  }
  return "workload";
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

  return [section.section_title, "Key detail", "Practical outcome"];
};

const getDiagramSlots = (count: number): Array<{ x: number; y: number; width: number; height: number }> => {
  switch (Math.max(2, Math.min(5, count))) {
    case 2:
      return [
        { x: 130, y: 210, width: 260, height: 92 },
        { x: 630, y: 210, width: 260, height: 92 },
      ];
    case 3:
      return [
        { x: 380, y: 88, width: 260, height: 88 },
        { x: 120, y: 295, width: 260, height: 92 },
        { x: 640, y: 295, width: 260, height: 92 },
      ];
    case 4:
      return [
        { x: 100, y: 110, width: 250, height: 88 },
        { x: 620, y: 110, width: 250, height: 88 },
        { x: 100, y: 320, width: 250, height: 92 },
        { x: 620, y: 320, width: 250, height: 92 },
      ];
    default:
      return [
        { x: 370, y: 60, width: 260, height: 84 },
        { x: 80, y: 190, width: 220, height: 88 },
        { x: 700, y: 190, width: 220, height: 88 },
        { x: 180, y: 380, width: 220, height: 88 },
        { x: 600, y: 380, width: 220, height: 88 },
      ];
  }
};

const buildDiagramPlan = (section: AgentVideoSection): { nodes: DiagramNode[]; edges: DiagramEdge[] } => {
  const explicitNodes = (section.diagram_nodes || [])
    .filter((node) => node && typeof node.label === "string" && node.label.trim().length > 0)
    .slice(0, 5);

  const slots = getDiagramSlots(explicitNodes.length > 1 ? explicitNodes.length : Math.max(3, Math.min(5, pickKeywords(`${section.section_title} ${section.text}`, 5).length)));

  const nodes: DiagramNode[] =
    explicitNodes.length >= 2
      ? explicitNodes.map((node, i) => ({
          id: (node.id || `node_${i + 1}`).trim(),
          label: node.label.trim().slice(0, 30),
          x: slots[i].x,
          y: slots[i].y,
          width: slots[i].width,
          height: slots[i].height,
          tone: toTone(node.tone),
        }))
      : (() => {
          const words = pickKeywords(`${section.section_title} ${section.text}`, slots.length);
          const labels = words.length >= 2 ? words.map(prettifyKeyword) : [section.section_title, "Controls", "Observability"];
          return labels.slice(0, slots.length).map((label, i) => ({
            id: `node_${i + 1}`,
            label,
            x: slots[i].x,
            y: slots[i].y,
            width: slots[i].width,
            height: slots[i].height,
            tone: i === 0 ? "control" : i % 2 === 0 ? "workload" : "infra",
          }));
        })();

  const nodeIdSet = new Set(nodes.map((node) => node.id));
  const explicitEdges = (section.diagram_edges || [])
    .filter((edge) => edge && nodeIdSet.has(edge.from) && nodeIdSet.has(edge.to))
    .slice(0, 14)
    .map((edge, i) => ({
      id: `edge_${i + 1}`,
      from: edge.from,
      to: edge.to,
      label: (edge.label || "links to").slice(0, 24),
      bend: i % 2 === 0 ? 18 : -14,
    }));

  const edges: DiagramEdge[] =
    explicitEdges.length > 0
      ? explicitEdges
      : nodes.length <= 3
      ? nodes.slice(0, -1).map((node, i) => ({
          id: `edge_auto_${i + 1}`,
          from: node.id,
          to: nodes[i + 1].id,
          label: i % 2 === 0 ? "flows" : "validated by",
          bend: i % 2 === 0 ? 16 : -16,
        }))
      : nodes.slice(1).map((node, i) => ({
          id: `edge_auto_${i + 1}`,
          from: nodes[0].id,
          to: node.id,
          label: i % 2 === 0 ? "connects" : "checks",
          bend: i % 2 === 0 ? 18 : -18,
        }));

  return { nodes, edges };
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

const buildDefaultConfigSnippet = (section: AgentVideoSection): string => {
  if (section.config_snippet && section.config_snippet.trim().length > 0) {
    return section.config_snippet;
  }
  if (section.code && section.code.trim().length > 0) {
    return section.code;
  }

  const slug = slugifyTitle(section.section_title);
  const keywords = pickKeywords(`${section.section_title} ${section.text}`, 3);
  const focus = keywords.length > 0 ? keywords.join(", ") : "core controls";

  return [
    "config:",
    `  section: ${slug}`,
    `  focus: ${focus}`,
    "  mode: production",
    "controls:",
    "  enabled: true",
    "  review_required: true",
    "  audit_trail: true",
  ].join("\n");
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

const InsightList: React.FC<{ points: string[]; theme: VideoTheme; compact?: boolean }> = ({
  points,
  theme,
  compact = false,
}) => {
  const visible = points.slice(0, compact ? 3 : 4);
  return (
    <div
      style={{
        display: "flex",
        flexDirection: compact ? "row" : "column",
        flexWrap: compact ? "wrap" : "nowrap",
        gap: 12,
        width: "100%",
      }}
    >
      {visible.map((point, index) => (
        <div
          key={`${point}-${index}`}
          style={{
            padding: compact ? "10px 14px" : "14px 16px",
            borderRadius: 18,
            border: `1px solid ${theme.accent}33`,
            background: compact ? "rgba(15, 23, 42, 0.72)" : "rgba(15, 23, 42, 0.62)",
            boxShadow: "0 12px 24px rgba(0,0,0,0.18)",
            minWidth: compact ? "unset" : 0,
          }}
        >
          <div
            style={{
              fontSize: compact ? 14 : 16,
              lineHeight: 1.35,
              color: "#dbeafe",
              fontWeight: 600,
              letterSpacing: 0.2,
            }}
          >
            {point}
          </div>
        </div>
      ))}
    </div>
  );
};

const ConceptPanel: React.FC<{ points: string[]; theme: VideoTheme; iconName: string }> = ({ points, theme, iconName }) => {
  const iconMap = icons as Record<string, LucideIcon>;
  const IconComponent = iconMap[toPascalCase(iconName)] ?? icons.Zap;
  return (
    <div
      style={{
        width: "100%",
        maxWidth: 980,
        minHeight: 560,
        borderRadius: 28,
        overflow: "hidden",
        border: `1px solid ${theme.accent}40`,
        background: "linear-gradient(180deg, rgba(10,15,28,0.78), rgba(6,10,18,0.94))",
        boxShadow: `0 28px 70px rgba(0,0,0,0.6), 0 0 50px ${theme.accent}18`,
        display: "grid",
        gridTemplateColumns: "320px 1fr",
      }}
    >
      <div
        style={{
          padding: "34px 28px",
          borderRight: "1px solid rgba(255,255,255,0.08)",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          background: `radial-gradient(circle at top left, ${theme.accent}22, transparent 55%)`,
        }}
      >
        <div
          style={{
            width: 150,
            height: 150,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            borderRadius: 36,
            border: `1px solid ${theme.accent}55`,
            background: "rgba(15,23,42,0.85)",
            boxShadow: `0 12px 30px rgba(0,0,0,0.35), 0 0 40px ${theme.accent}1a`,
          }}
        >
          <IconComponent size={74} color={theme.accent} strokeWidth={1.6} />
        </div>
        <div style={{ fontSize: 14, lineHeight: 1.6, color: "rgba(226,232,240,0.78)", fontWeight: 700, letterSpacing: 1.8, textTransform: "uppercase" }}>
          Key Signals
        </div>
      </div>
      <div style={{ padding: "34px 32px", display: "grid", gridTemplateColumns: "1fr 1fr", gap: 18 }}>
        {points.slice(0, 4).map((point, index) => (
          <div
            key={`${point}-${index}`}
            style={{
              minHeight: 132,
              borderRadius: 22,
              padding: "20px 22px",
              background: "rgba(15,23,42,0.82)",
              border: `1px solid ${theme.accent}22`,
              boxShadow: "0 18px 32px rgba(0,0,0,0.28)",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
            }}
          >
            <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: 1.4, textTransform: "uppercase", color: theme.accent }}>
              Focus {index + 1}
            </div>
            <div style={{ fontSize: 28, lineHeight: 1.12, fontWeight: 700, color: "#f8fafc" }}>{point}</div>
          </div>
        ))}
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
        width: 1520,
        height: 820,
        maxWidth: "100%",
        borderRadius: 24,
        position: "relative",
        background: "linear-gradient(180deg, rgba(10, 15, 28, 0.72), rgba(6, 10, 18, 0.9))",
        border: `1px solid ${theme.accent}2e`,
        boxShadow: `0 24px 56px rgba(0,0,0,0.5), 0 0 36px ${theme.accent}1a`,
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          padding: "10px 12px",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transform: `scale(${scale})`,
        }}
      >
        <Img
          src={toAudioSrc(assetPath)}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "contain",
            objectPosition: "center",
            imageRendering: "crisp-edges",
            filter: "drop-shadow(0 18px 28px rgba(0,0,0,0.35))",
          }}
        />
      </div>
    </div>
  );
};

const DiagramBoard: React.FC<{ nodes: DiagramNode[]; edges: DiagramEdge[]; theme: VideoTheme }> = ({
  nodes,
  edges,
  theme,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const drawProgress = spring({
    frame,
    fps,
    config: { damping: 30, stiffness: 90, mass: 0.9 },
    durationInFrames: 100,
  });

  const nodeMap = Object.fromEntries(nodes.map((node) => [node.id, node])) as Record<string, DiagramNode>;
  const boardFrame = "M 10 10 L 1030 10 L 1030 590 L 10 590 Z";
  const boardPath = warpPath(boardFrame, ({ x, y }) => ({
    x: x + noise2D("board-x", x / 150, y / 150) * 2,
    y: y + noise2D("board-y", y / 150, x / 150) * 2,
  }));
  const boardDash = evolvePath(Math.min(1, drawProgress + 0.15), boardPath);

  return (
    <div
      style={{
        width: 1040,
        height: 600,
        maxWidth: "100%",
        borderRadius: 28,
        position: "relative",
        background: "linear-gradient(180deg, rgba(10, 15, 28, 0.82), rgba(6, 10, 18, 0.92))",
        border: `1px solid ${theme.accent}40`,
        boxShadow: `0 30px 80px rgba(0,0,0,0.55), 0 0 60px ${theme.accent}1f`,
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage:
            "linear-gradient(to right, rgba(255,255,255,0.035) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.035) 1px, transparent 1px)",
          backgroundSize: "30px 30px",
          opacity: 0.4,
        }}
      />

      <svg width="1040" height="600" viewBox="0 0 1040 600" style={{ position: "absolute", inset: 0 }}>
        <title>Diagram board</title>
        <path
          d={boardPath}
          fill="none"
          stroke={`${theme.accent}aa`}
          strokeWidth={2.2}
          strokeDasharray={boardDash.strokeDasharray}
          strokeDashoffset={boardDash.strokeDashoffset}
          strokeLinecap="round"
        />

        {edges.map((edge, index) => {
          const from = nodeMap[edge.from];
          const to = nodeMap[edge.to];
          if (!from || !to) {
            return null;
          }

          const startX = from.x + from.width;
          const startY = from.y + from.height / 2;
          const endX = to.x;
          const endY = to.y + to.height / 2;
          const horizontal = endX - startX;
          const c1X = startX + Math.max(40, horizontal * 0.38);
          const c2X = endX - Math.max(40, horizontal * 0.38);
          const bend = edge.bend ?? 0;
          const basePath = `M ${startX} ${startY} C ${c1X} ${startY - bend}, ${c2X} ${endY - bend}, ${endX} ${endY}`;
          const sketchPath = warpPath(basePath, ({ x, y }) => ({
            x: x + noise2D(`${edge.id}-x`, x / 130, y / 120) * 1.8,
            y: y + noise2D(`${edge.id}-y`, y / 120, x / 130) * 1.8,
          }));
          const edgeProgress = interpolate(
            drawProgress,
            [index / edges.length, (index + 0.92) / edges.length],
            [0, 1],
            { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
          );
          const dash = evolvePath(edgeProgress, sketchPath);
          const midX = (startX + endX) / 2;
          const midY = (startY + endY) / 2 - (edge.bend ?? 0) * 0.45;

          return (
            <g key={edge.id}>
              <path
                d={sketchPath}
                fill="none"
                stroke={`${theme.accent}cc`}
                strokeWidth={2.8}
                strokeDasharray={dash.strokeDasharray}
                strokeDashoffset={dash.strokeDashoffset}
                strokeLinecap="round"
              />
              <text
                x={midX}
                y={midY}
                fill="#dbeafe"
                fontSize={15}
                fontFamily={dmSansFontFamily}
                textAnchor="middle"
                style={{ letterSpacing: 0.3, opacity: edgeProgress > 0.72 ? 0.95 : 0 }}
              >
                {edge.label}
              </text>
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

        const toneColor =
          node.tone === "control"
            ? `${theme.accent}66`
            : node.tone === "workload"
            ? "#34d39966"
            : "#93c5fd66";

        return (
          <div
            key={node.id}
            style={{
              position: "absolute",
              left: node.x,
              top: node.y + 8,
              width: node.width,
              height: node.height,
              borderRadius: 20,
              border: `1px solid ${toneColor}`,
              background: "rgba(15, 23, 42, 0.92)",
              boxShadow: `0 12px 28px rgba(0,0,0,0.4), inset 0 1px 0 rgba(255,255,255,0.06)`,
              display: "flex",
              alignItems: "flex-start",
              justifyContent: "space-between",
              flexDirection: "column",
              color: "#f8fafc",
              fontSize: 20,
              fontWeight: 700,
              fontFamily: dmSansFontFamily,
              letterSpacing: 0.2,
              padding: "16px 18px",
              transform: `translateY(${interpolate(nodeProgress, [0, 1], [20, 0])}px) scale(${interpolate(
                nodeProgress,
                [0, 1],
                [0.94, 1]
              )})`,
              opacity: nodeProgress,
            }}
          >
            <div
              style={{
                fontSize: 12,
                fontWeight: 700,
                textTransform: "uppercase",
                letterSpacing: 1.1,
                color: node.tone === "control" ? theme.accent : node.tone === "workload" ? "#86efac" : "#93c5fd",
              }}
            >
              {node.tone}
            </div>
            <div style={{ lineHeight: 1.1 }}>{node.label}</div>
          </div>
        );
      })}

    </div>
  );
};

const ComparisonPanel: React.FC<{
  items: Array<{ label: string; value: string; detail?: string }>;
  theme: VideoTheme;
  keyPoints: string[];
}> = ({ items, theme, keyPoints }) => {
  const frame = useCurrentFrame();
  const columns = Math.max(2, Math.min(4, items.length));

  return (
    <div
      style={{
        width: "100%",
        maxWidth: 1020,
        borderRadius: 28,
        padding: 28,
        background: "linear-gradient(180deg, rgba(10,15,28,0.84), rgba(6,10,18,0.94))",
        border: `1px solid ${theme.accent}44`,
        boxShadow: `0 28px 70px rgba(0,0,0,0.58), 0 0 50px ${theme.accent}18`,
      }}
    >
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${columns}, 1fr)`, gap: 18 }}>
        {items.map((item, index) => {
          const reveal = interpolate(frame, [10 + index * 12, 28 + index * 12], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
          return (
            <div
              key={`${item.label}-${index}`}
              style={{
                minHeight: 230,
                borderRadius: 24,
                padding: 24,
                background: "rgba(15,23,42,0.86)",
                border: `1px solid ${index === items.length - 1 ? theme.accent : "rgba(255,255,255,0.12)"}`,
                opacity: reveal,
                transform: `translateY(${interpolate(reveal, [0, 1], [18, 0])}px)`,
              }}
            >
              <div style={{ fontSize: 13, fontWeight: 800, letterSpacing: 1.5, textTransform: "uppercase", color: theme.accent }}>
                {item.label}
              </div>
              <div style={{ marginTop: 22, fontSize: 38, lineHeight: 1.04, fontWeight: 800, color: "#f8fafc" }}>
                {item.value}
              </div>
              {item.detail ? <div style={{ marginTop: 18, fontSize: 18, lineHeight: 1.35, color: "#cbd5e1" }}>{item.detail}</div> : null}
            </div>
          );
        })}
      </div>
      <div style={{ marginTop: 22 }}>
        <InsightList points={keyPoints} theme={theme} compact />
      </div>
    </div>
  );
};

const TablePanel: React.FC<{ headers: string[]; rows: string[][]; theme: VideoTheme; keyPoints: string[] }> = ({
  headers,
  rows,
  theme,
  keyPoints,
}) => {
  const frame = useCurrentFrame();
  const columnCount = Math.max(1, headers.length);

  return (
    <div
      style={{
        width: "100%",
        maxWidth: 1040,
        borderRadius: 28,
        overflow: "hidden",
        background: "rgba(8,13,26,0.92)",
        border: `1px solid ${theme.accent}44`,
        boxShadow: `0 28px 70px rgba(0,0,0,0.58), 0 0 50px ${theme.accent}18`,
      }}
    >
      <div style={{ padding: "20px 26px", borderBottom: `1px solid ${theme.accent}33`, color: theme.accent, fontSize: 13, fontWeight: 800, letterSpacing: 1.6, textTransform: "uppercase" }}>
        Operational Snapshot
      </div>
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${columnCount}, 1fr)`, background: `${theme.accent}18` }}>
        {headers.map((header) => (
          <div key={header} style={{ padding: "16px 20px", fontSize: 16, fontWeight: 800, color: "#f8fafc", borderRight: "1px solid rgba(255,255,255,0.08)" }}>
            {header}
          </div>
        ))}
      </div>
      {rows.map((row, rowIndex) => {
        const reveal = interpolate(frame, [12 + rowIndex * 10, 28 + rowIndex * 10], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
        return (
          <div
            key={`row-${rowIndex}`}
            style={{
              display: "grid",
              gridTemplateColumns: `repeat(${columnCount}, 1fr)`,
              background: rowIndex % 2 === 0 ? "rgba(15,23,42,0.78)" : "rgba(30,41,59,0.58)",
              opacity: reveal,
            }}
          >
            {headers.map((_, colIndex) => (
              <div key={`${rowIndex}-${colIndex}`} style={{ padding: "18px 20px", fontSize: 18, lineHeight: 1.25, color: colIndex === 0 ? "#f8fafc" : "#cbd5e1", fontWeight: colIndex === 0 ? 800 : 500, borderRight: "1px solid rgba(255,255,255,0.06)", borderTop: "1px solid rgba(255,255,255,0.06)" }}>
                {row[colIndex] || ""}
              </div>
            ))}
          </div>
        );
      })}
      <div style={{ padding: "20px 26px 24px" }}>
        <InsightList points={keyPoints} theme={theme} compact />
      </div>
    </div>
  );
};

const TerminalPanel: React.FC<{ commands: string[]; theme: VideoTheme; title: string; toolLabel: string; keyPoints: string[] }> = ({
  commands,
  theme,
  title,
  toolLabel,
  keyPoints,
}) => {
  const frame = useCurrentFrame();

  return (
    <div
      style={{
        width: "100%",
        maxWidth: 980,
        borderRadius: 24,
        overflow: "hidden",
        border: `1px solid ${theme.accent}55`,
        boxShadow: `0 28px 70px rgba(0,0,0,0.6), 0 0 50px ${theme.accent}22`,
        background: "rgba(2, 6, 23, 0.88)",
      }}
    >
      <div
        style={{
          height: 44,
          borderBottom: "1px solid rgba(255,255,255,0.12)",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0 20px",
          fontSize: 13,
          color: "#93c5fd",
          fontFamily: dmSansFontFamily,
          letterSpacing: 1,
          textTransform: "uppercase",
        }}
      >
        <span>{title}</span>
        <span style={{ color: "#22d3ee" }}>{toolLabel}</span>
      </div>

      <div style={{ padding: "22px 26px 10px" }}>
        {commands.map((command, i) => {
          const commandProgress = interpolate(frame, [14 + i * 16, 32 + i * 16], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
          if (commandProgress <= 0) {
            return null;
          }
          const visibleChars = Math.max(1, Math.floor(command.length * commandProgress));
          return (
            <div
              key={`${command}-${i}`}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 10,
                minHeight: 34,
                marginBottom: 8,
                fontFamily: jetBrainsFontFamily,
                fontSize: 21,
              }}
            >
              <span style={{ color: "#22c55e" }}>$</span>
              <span style={{ color: "#e2e8f0" }}>{command.slice(0, visibleChars)}</span>
              {commandProgress < 1 ? (
                <span style={{ width: 10, height: 20, background: theme.accent, opacity: 0.9 }} />
              ) : null}
            </div>
          );
        })}
      </div>
      <div style={{ padding: "8px 26px 24px" }}>
        <InsightList points={keyPoints} theme={theme} compact />
      </div>
    </div>
  );
};

const renderHighlightedCode = (line: string, lang: string): React.ReactNode => {
  const tokenPattern = /(\b(?:const|let|function|return|if|else|import|from|def|class|for|while|apiVersion|kind|metadata|spec|policy|true|false|null)\b|#[^\n]*|\/\/[^\n]*|"[^"]*"|'[^']*'|\b\d+(?:\.\d+)?\b)/g;
  const parts = line.split(tokenPattern).filter((part) => part.length > 0);
  return parts.map((part, index) => {
    let color = "#c9d1d9";
    if (/^#[^\n]*$|^\/\//.test(part)) color = "#8b949e";
    else if (/^"[^"]*"$|^'[^']*'$/.test(part)) color = "#a5d6ff";
    else if (/^\d/.test(part)) color = "#79c0ff";
    else if (/\b(?:const|let|function|return|if|else|import|from|def|class|for|while)\b/.test(part)) color = "#ff7b72";
    else if (/\b(?:apiVersion|kind|metadata|spec|policy|true|false|null)\b/.test(part)) color = "#d2a8ff";
    return <span key={`${lang}-${index}-${part}`} style={{ color }}>{part}</span>;
  });
};

const CodeBlock: React.FC<{ code: string; theme: VideoTheme; keyPoints: string[] }> = ({ code, theme, keyPoints }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: { damping: 24, stiffness: 110, mass: 0.7 },
  });

  const allLines = code.split("\n");
  const lines = allLines.slice(0, 12);
  const hiddenLineCount = Math.max(0, allLines.length - lines.length);

  let lang = "CODE";
  const lowerCode = code.toLowerCase();
  if (isYamlLikeCode(code)) lang = "YAML";
  else if (lowerCode.includes("{\"") || (lowerCode.includes("{") && lowerCode.includes("\":") && lowerCode.includes("}"))) lang = "JSON";
  else if (lowerCode.includes("select ") || lowerCode.includes("create table") || lowerCode.includes("insert into")) lang = "SQL";
  else if (lowerCode.includes("[") && lowerCode.includes("]") && lowerCode.includes("=")) lang = "TOML";
  else if (lowerCode.includes("from ") && lowerCode.includes(" as ")) lang = "DOCKERFILE";
  else if (lowerCode.includes("def ") || (lowerCode.includes("import ") && lowerCode.includes("from "))) lang = "PYTHON";
  else if (lowerCode.includes("function") || lowerCode.includes("const ") || lowerCode.includes("=>")) lang = "TYPESCRIPT";
  else if (lowerCode.includes("echo ") || lowerCode.includes("bash") || lowerCode.includes("npm ")) lang = "BASH";
  else if (lowerCode.includes("fn ") || lowerCode.includes("let mut ")) lang = "RUST";

  return (
    <div
      style={{
        background: "rgba(13, 17, 23, 0.85)",
        backdropFilter: "blur(12px)",
        borderRadius: 24,
        padding: "40px 0",
        boxShadow: `0 0 0 1px rgba(255,255,255,0.1), 0 24px 48px rgba(0,0,0,0.6), 0 0 80px ${theme.accent}11`,
        fontFamily: jetBrainsFontFamily,
        fontSize: 22,
        lineHeight: 1.6,
        color: "#e6edf3",
        position: "relative",
        overflow: "hidden",
        transform: `scale(${interpolate(enter, [0, 1], [0.95, 1])}) translateY(${interpolate(enter, [0, 1], [40, 0])}px)`,
        opacity: enter,
        width: "100%",
        maxWidth: 1000,
        border: `1px solid rgba(255,255,255,0.05)`,
      }}
    >
      <div
        style={{
          position: "absolute",
          top: 0,
          right: 40,
          background: `${theme.accent}22`,
          padding: "8px 20px",
          borderBottomLeftRadius: 16,
          borderBottomRightRadius: 16,
          fontSize: 14,
          fontWeight: 700,
          letterSpacing: 2,
          color: theme.accent,
          border: `1px solid ${theme.accent}44`,
          borderTop: "none",
        }}
      >
        {lang}
      </div>
      {lines.map((line, i) => {
        const lineStart = 16 + i * 3;
        const lineProgress = interpolate(frame, [lineStart, lineStart + 10], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });

        if (lineProgress === 0) return null;

        const charsToShow = Math.floor(lineProgress * line.length);
        const visibleText = line.substring(0, charsToShow);

        return (
          <div key={i} style={{ display: "flex", padding: "0 40px", opacity: lineProgress > 0 ? 1 : 0 }}>
            <div
              style={{
                width: 50,
                textAlign: "right",
                paddingRight: 24,
                color: "#484f58",
                userSelect: "none",
              }}
            >
              {i + 1}
            </div>
            <div style={{ color: "#7ee787", whiteSpace: "pre-wrap", wordBreak: "break-word", flex: 1 }}>
              {visibleText ? renderHighlightedCode(visibleText, lang) : " "}
              {lineProgress > 0 && lineProgress < 1 && (
                <span style={{ display: "inline-block", width: 10, height: 20, background: theme.accent, verticalAlign: "middle", marginLeft: 4 }} />
              )}
            </div>
          </div>
        );
      })}
      {hiddenLineCount > 0 ? (
        <div style={{ padding: "8px 40px 0 114px", color: "#8b949e", fontSize: 18 }}>
          ... {hiddenLineCount} more lines
        </div>
      ) : null}
      <div style={{ padding: "18px 34px 0" }}>
        <InsightList points={keyPoints} theme={theme} compact />
      </div>
    </div>
  );
};

const SectionVisual: React.FC<{ section: AgentVideoSection; theme: VideoTheme; topic: string }> = ({
  section,
  theme,
  topic,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: { damping: 24, stiffness: 110, mass: 0.7 },
  });

  const context = `${topic} ${section.section_title} ${section.text} ${section.visual_hint}`.toLowerCase();
  const hasCode = Boolean(section.code);
  const visualHint = section.visual_hint.toLowerCase();
  const commandList = extractTerminalCommands(section);
  const hasDiagramAsset = Boolean(section.diagram_asset_path && section.diagram_asset_path.trim().length > 0);
  const hasDiagramData = Boolean(section.diagram_nodes && section.diagram_nodes.length >= 2);
  const diagramMode = hasDiagramAsset || hasDiagramData;
  const terminalMode =
    commandList.length > 0 &&
    (visualHint === "terminal" ||
      Boolean(section.command_list && section.command_list.length > 0) ||
      hasTerminalSyntax(`${section.code || ""}\n${section.text}`) ||
      (visualHint === "workflow" && /command|cli|shell|script|automation/.test(context)));
  const configMode =
    isYamlLikeCode(section.code || "") ||
    Boolean(section.config_snippet && section.config_snippet.trim().length > 0) ||
    visualHint === "config" ||
    /manifest|config|settings|schema|yaml|json|toml|dockerfile|compose|policy|query/.test(context);
  const configCode = buildDefaultConfigSnippet(section);
  const toolLabel = detectToolLabel(commandList);
  const diagramPlan = buildDiagramPlan(section);
  const keyPoints = buildKeyPoints(section);
  const tableMode = visualHint === "table" && Boolean(section.table_headers?.length && section.table_rows?.length);
  const comparisonMode = visualHint === "comparison" && Boolean(section.comparison_items?.length);
  const conceptMode = !diagramMode && !terminalMode && !configMode && !hasCode && !tableMode && !comparisonMode;
  const iconMap = icons as Record<string, LucideIcon>;
  const SectionIcon = iconMap[toPascalCase(section.visual_icon)] ?? icons.Zap;

  if (diagramMode) {
    return (
      <AbsoluteFill style={{ padding: "108px 52px 54px", display: "flex", flexDirection: "column", gap: 18 }}>
        <FloatingShapes visualHint={section.visual_hint} theme={theme} />

        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 20,
            zIndex: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "flex-start", gap: 14, maxWidth: 1160 }}>
            <div
              style={{
                width: 58,
                height: 58,
                borderRadius: 16,
                border: `1px solid ${theme.accent}4f`,
                background: "rgba(15, 23, 42, 0.74)",
                boxShadow: `0 10px 22px rgba(0,0,0,0.28), 0 0 20px ${theme.accent}1a`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                flexShrink: 0,
              }}
            >
              <SectionIcon size={26} color={theme.accent} strokeWidth={1.8} />
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <h1
                style={{
                  margin: 0,
                  fontSize: 48,
                  lineHeight: 1.06,
                  letterSpacing: -0.8,
                  fontWeight: 700,
                  color: "#ffffff",
                  fontFamily: dmSansFontFamily,
                  transform: `translateY(${interpolate(enter, [0, 1], [22, 0])}px)`,
                  opacity: enter,
                  textShadow: "0 12px 28px rgba(0,0,0,0.45)",
                }}
              >
                {section.section_title}
              </h1>
              <div
                style={{
                  fontSize: 12,
                  fontWeight: 700,
                  letterSpacing: 1.8,
                  textTransform: "uppercase",
                  color: theme.accent,
                }}
              >
                {section.visual_hint}
              </div>
            </div>
          </div>
          <div style={{ width: 320, maxWidth: "30%" }}>
            <InsightList points={keyPoints.slice(0, 2)} theme={theme} compact />
          </div>
        </div>

        <div style={{ flex: 1, minHeight: 0, display: "flex", justifyContent: "center", alignItems: "center", zIndex: 10 }}>
          <div
            style={{
              width: "100%",
              display: "flex",
              justifyContent: "center",
              alignItems: "center",
              transform: hasDiagramAsset ? "none" : "scale(1.07)",
              transformOrigin: "center center",
            }}
          >
            {hasDiagramAsset ? (
              <DrawioDiagramPanel assetPath={section.diagram_asset_path || ""} theme={theme} />
            ) : (
              <DiagramBoard nodes={diagramPlan.nodes} edges={diagramPlan.edges} theme={theme} />
            )}
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  return (
    <AbsoluteFill style={{ padding: "132px 88px 88px", display: "flex", flexDirection: "row", alignItems: "center", gap: 56 }}>
      <FloatingShapes visualHint={section.visual_hint} theme={theme} />

      <div
        style={{
          flex: 0.34,
          display: "flex",
          flexDirection: "column",
          gap: 28,
          zIndex: 10,
          alignItems: "flex-start",
          textAlign: "left",
        }}
      >
        <TopicIcon iconName={section.visual_icon} theme={theme} />
        <h1
          style={{
            margin: 0,
            fontSize: 60,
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
          {section.section_title}
        </h1>
        <div
          style={{
            fontSize: 14,
            fontWeight: 700,
            letterSpacing: 1.8,
            textTransform: "uppercase",
            color: theme.accent,
          }}
        >
          {section.visual_hint}
        </div>
        <InsightList points={keyPoints} theme={theme} />
      </div>

      <div style={{ flex: 0.66, display: "flex", justifyContent: "center", zIndex: 10 }}>
        {tableMode ? <TablePanel headers={section.table_headers || []} rows={section.table_rows || []} theme={theme} keyPoints={keyPoints} /> : null}
        {!tableMode && comparisonMode ? <ComparisonPanel items={section.comparison_items || []} theme={theme} keyPoints={keyPoints} /> : null}
        {!tableMode && !comparisonMode && !diagramMode && terminalMode ? (
          <TerminalPanel
            commands={commandList}
            theme={theme}
            title={`${section.section_title} Workflow`}
            toolLabel={toolLabel}
            keyPoints={keyPoints}
          />
        ) : null}
        {!tableMode && !comparisonMode && !diagramMode && !terminalMode && configMode ? <CodeBlock code={configCode} theme={theme} keyPoints={keyPoints} /> : null}
        {!tableMode && !comparisonMode && !diagramMode && !terminalMode && !configMode && hasCode ? (
          <CodeBlock code={section.code || ""} theme={theme} keyPoints={keyPoints} />
        ) : null}
        {conceptMode ? <ConceptPanel points={keyPoints} theme={theme} iconName={section.visual_icon} /> : null}
      </div>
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
          fontSize: 20,
          letterSpacing: 2,
          fontWeight: 600,
          textTransform: "uppercase",
          color: "rgba(255,255,255,0.7)",
          fontFamily: dmSansFontFamily,
        }}
      >
        <span>{title}</span>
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

const INTRO_SECONDS = 4;

const IntroSequence: React.FC<{ title: string; subtitle?: string; theme: VideoTheme }> = ({ title, subtitle, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const titleEnter = spring({ frame: Math.max(0, frame - 15), fps, config: { damping: 20, stiffness: 80, mass: 0.9 } });
  const subtitleEnter = spring({ frame: Math.max(0, frame - 35), fps, config: { damping: 22, stiffness: 90 } });
  const accentBar = spring({ frame: Math.max(0, frame - 5), fps, config: { damping: 30, stiffness: 120 } });
  const fadeOut = frame > frameFromSecond(4) - 20 ? interpolate(frame, [frameFromSecond(4) - 20, frameFromSecond(4)], [1, 0], { extrapolateRight: "clamp" }) : 1;
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", opacity: fadeOut }}>
      <AnimatedBackground theme={theme} />
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 28, zIndex: 10 }}>
        <div style={{ width: interpolate(accentBar, [0, 1], [0, 120]), height: 5, background: `linear-gradient(90deg, transparent, ${theme.accent})`, borderRadius: 3, boxShadow: `0 0 20px ${theme.accent}` }} />
        <h1 style={{ margin: 0, fontSize: 76, lineHeight: 1.08, letterSpacing: -1.5, fontWeight: 700, color: "#ffffff", fontFamily: dmSansFontFamily, transform: `translateY(${interpolate(titleEnter, [0, 1], [50, 0])}px)`, opacity: titleEnter, textShadow: "0 12px 40px rgba(0,0,0,0.6)", textAlign: "center", maxWidth: 1400 }}>
          {title}
        </h1>
        {subtitle ? <div style={{ fontSize: 28, fontWeight: 500, color: "rgba(219,234,254,0.85)", letterSpacing: 1.2, fontFamily: dmSansFontFamily, transform: `translateY(${interpolate(subtitleEnter, [0, 1], [30, 0])}px)`, opacity: subtitleEnter, textAlign: "center", maxWidth: 1000 }}>{subtitle}</div> : null}
        <div style={{ width: interpolate(accentBar, [0, 1], [0, 80]), height: 3, background: theme.accent, borderRadius: 2, opacity: 0.6, boxShadow: `0 0 12px ${theme.accent}` }} />
      </div>
    </AbsoluteFill>
  );
};

const ChapterOverlay: React.FC<{ sectionTitle: string; sectionIndex: number; totalSections: number; theme: VideoTheme }> = ({ sectionTitle, sectionIndex, totalSections, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const fadeIn = spring({ frame, fps, config: { damping: 28, stiffness: 100 } });
  const fadeOut = frame > 45 ? interpolate(frame, [45, 60], [1, 0], { extrapolateRight: "clamp" }) : 1;
  const opacity = fadeIn * fadeOut;
  return (
    <div style={{ position: "absolute", bottom: 80, left: 64, zIndex: 200, display: "flex", alignItems: "center", gap: 16, opacity, transform: `translateY(${interpolate(fadeIn, [0, 1], [20, 0])}px)` }}>
      <div style={{ width: 48, height: 48, borderRadius: 14, background: `linear-gradient(135deg, ${theme.accent}cc, ${theme.accent}88)`, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 20, fontWeight: 800, color: "#fff", fontFamily: dmSansFontFamily, boxShadow: `0 4px 16px ${theme.accent}44` }}>{sectionIndex + 1}</div>
      <div style={{ padding: "10px 24px", borderRadius: 16, background: "rgba(10, 15, 28, 0.88)", backdropFilter: "blur(12px)", border: `1px solid ${theme.accent}44`, boxShadow: "0 8px 24px rgba(0,0,0,0.4)" }}>
        <div style={{ fontSize: 22, fontWeight: 700, color: "#f8fafc", fontFamily: dmSansFontFamily, letterSpacing: 0.3 }}>{sectionTitle}</div>
        <div style={{ fontSize: 12, fontWeight: 600, color: theme.accent, letterSpacing: 1.2, textTransform: "uppercase", marginTop: 2 }}>{sectionIndex + 1} of {totalSections}</div>
      </div>
    </div>
  );
};

const EndScreenWithSubscribe: React.FC<{ callToAction: string; theme: VideoTheme }> = ({ callToAction, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const titlePop = spring({ frame: Math.max(0, frame - 5), fps, config: { damping: 18, stiffness: 100, mass: 0.8 } });
  const btnPop = spring({ frame: Math.max(0, frame - 25), fps, config: { damping: 20, stiffness: 120 } });
  const ctaPop = spring({ frame: Math.max(0, frame - 40), fps, config: { damping: 22, stiffness: 90 } });
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
      <AnimatedBackground theme={theme} />
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 32, zIndex: 10, transform: `scale(${interpolate(titlePop, [0, 1], [0.85, 1])})`, opacity: titlePop }}>
        <h2 style={{ margin: 0, fontSize: 68, lineHeight: 1.1, letterSpacing: -1, fontWeight: 700, color: "#ffffff", fontFamily: dmSansFontFamily, textShadow: "0 10px 30px rgba(0,0,0,0.5)", textAlign: "center" }}>{callToAction}</h2>
        <div style={{ display: "flex", gap: 24, alignItems: "center", transform: `scale(${interpolate(btnPop, [0, 1], [0.7, 1])})`, opacity: btnPop }}>
          <div style={{ padding: "16px 48px", borderRadius: 40, background: `linear-gradient(135deg, ${theme.accent}, ${theme.accent}cc)`, fontSize: 24, fontWeight: 700, color: "#fff", fontFamily: dmSansFontFamily, letterSpacing: 0.8, boxShadow: `0 8px 32px ${theme.accent}66` }}>SUBSCRIBE</div>
          <div style={{ width: 56, height: 56, borderRadius: 28, background: "rgba(255,255,255,0.15)", border: "2px solid rgba(255,255,255,0.3)", display: "flex", alignItems: "center", justifyContent: "center" }}>
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="white" strokeWidth="2.5"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.73 21a2 2 0 0 1-3.46 0" /></svg>
          </div>
        </div>
        <div style={{ fontSize: 20, color: "rgba(219,234,254,0.7)", fontFamily: dmSansFontFamily, transform: `translateY(${interpolate(ctaPop, [0, 1], [20, 0])}px)`, opacity: ctaPop, textAlign: "center" }}>Click the bell to get notified about new videos</div>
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

export const AgentSkillsVideo: React.FC<AgentSkillsVideoProps> = ({
  title = "Generated Video",
  subtitle,
  callToAction = "Thanks for watching",
  sections = [],
  total_duration_seconds,
}) => {
  const { durationInFrames } = useVideoConfig();
  const frame = useCurrentFrame();

  const normalized = normalizeSections(sections);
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

  const expectedTotal = effective.reduce(
    (mx, s) => Math.max(mx, (s.start_time ?? 0) + s.duration_seconds),
    0
  );
  const totalSeconds = Math.max(
    8,
    total_duration_seconds ? Number(total_duration_seconds) : expectedTotal
  );
  const effectiveDurationFrames = Math.min(durationInFrames, frameFromSecond(totalSeconds));

  const theme = getTheme(title);
  const introDur = frameFromSecond(4);

  return (
    <AbsoluteFill style={pageStyle}>
      <TransitionSeries>
        {/* Intro */}
        <TransitionSeries.Sequence durationInFrames={introDur}>
          <IntroSequence title={title} subtitle={subtitle} theme={theme} />
        </TransitionSeries.Sequence>

        {/* Sections dissolve in/out within their own padding; no full-screen crossfade */}
        {effective.map((section, index) => {
          const dur = Math.max(1, frameFromSecond(section.duration_seconds) + SECTION_AUDIO_LEAD_IN_FRAMES + SECTION_VISUAL_TAIL_FRAMES);
          return (
            <TransitionSeries.Sequence key={`${section.id}-${index}`} durationInFrames={dur}>
              {section.audio_path ? (
                <Sequence from={SECTION_AUDIO_LEAD_IN_FRAMES}>
                  <Audio src={toAudioSrc(section.audio_path)} volume={1.2} />
                </Sequence>
              ) : null}
              <SectionDissolve durationInFrames={dur}>
                <SectionVisual section={section} theme={theme} topic={title} />
                <ChapterOverlay sectionTitle={section.section_title} sectionIndex={index} totalSections={effective.length} theme={theme} />
              </SectionDissolve>
            </TransitionSeries.Sequence>
          );
        })}

        {/* End screen with subscribe CTA */}
        <TransitionSeries.Sequence durationInFrames={frameFromSecond(OUTRO_SECONDS)}>
          <EndScreenWithSubscribe callToAction={callToAction} theme={theme} />
        </TransitionSeries.Sequence>
      </TransitionSeries>
    </AbsoluteFill>
  );
};
