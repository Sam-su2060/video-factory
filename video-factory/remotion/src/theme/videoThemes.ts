export type DesignSystemName =
  | "editorial_magazine"
  | "systems_blueprint"
  | "benchmark_lab"
  | "incident_dossier"
  | "clean_keynote";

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

export const CLASSIC_HASH_PALETTE_KEYS = [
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

export const DIAGRAM_TONE_STYLES = {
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

export const DIAGRAM_KIND_STYLES: Record<string, { palette: keyof typeof DIAGRAM_TONE_STYLES; roleLabel: string }> = {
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

export const LIGHT_DIAGRAM_TONE_STYLES = {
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

export const resolveDiagramNodeStyle = (node: { kind?: string; tone?: string }, index: number, lightCard = false) => {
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

export const SEMANTIC_CARD_PALETTE = [
  { border: "#f59e0b", text: "#fbbf24", glow: "rgba(245, 158, 11, 0.24)", bg: "rgba(245, 158, 11, 0.08)" },
  { border: "#38bdf8", text: "#7dd3fc", glow: "rgba(56, 189, 248, 0.24)", bg: "rgba(56, 189, 248, 0.08)" },
  { border: "#818cf8", text: "#c7d2fe", glow: "rgba(129, 140, 248, 0.24)", bg: "rgba(129, 140, 248, 0.08)" },
  { border: "#34d399", text: "#6ee7b7", glow: "rgba(52, 211, 153, 0.24)", bg: "rgba(52, 211, 153, 0.08)" },
] as const;

export const LIGHT_CONCEPT_PALETTE = [
  { border: "#059669", text: "#047857", bg: "#ecfdf5" },
  { border: "#2563eb", text: "#1d4ed8", bg: "#eff6ff" },
  { border: "#d97706", text: "#b45309", bg: "#fffbeb" },
  { border: "#dc2626", text: "#b91c1c", bg: "#fef2f2" },
] as const;

export const VIDEO_FRAME_COLORS: Record<string, { border: string; glow: string; innerGlow: string; hairline: string }> = {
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

export const VALID_DESIGN_SYSTEM_SET = new Set<DesignSystemName>([
  "editorial_magazine",
  "systems_blueprint",
  "benchmark_lab",
  "incident_dossier",
  "clean_keynote",
]);
