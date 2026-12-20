import type { DemoSubject } from "../demoSubjects";
export type TopicThumbnailLayout =
  | "demonstration"
  | "demo_detail"
  | "data_hero"
  | "metric_contrast"
  | "blueprint_schematic"
  | "editorial_poster"
  | "ai_hybrid"
  | "bold_banner"
  | "split_vs";

export type ThumbnailHeroItem = {
  label: string;
  display_value?: string;
  ratio?: number;
  highlight?: boolean;
};

export type ThumbnailHeroData = {
  demonstration?: {
    subject: DemoSubject;
    context: "camera" | "detail";
  };
  kind?: "bars" | "metric_contrast" | "vs" | "points";
  kicker?: string;
  items?: ThumbnailHeroItem[];
  before_label?: string;
  before_value?: string;
  after_label?: string;
  after_value?: string;
  delta_badge?: string;
  tone?: "positive" | "warning" | "neutral";
  footer_label?: string;
  footer_value?: string;
  left_label?: string;
  right_label?: string;
  left_stat?: string;
  right_stat?: string;
  auto_banner?: string;
  schematic_title?: string;
  schematic_nodes?: Array<{ label: string; kind?: string }>;
  schematic_edges?: Array<{ from_idx: number; to_idx: number; label?: string }>;
  editorial_quote?: string;
  editorial_source?: string;
  spec_pills?: string[];
};

export type TopicThumbnailStillProps = {
  title: string;
  subtitle: string;
  background_image?: string;
  art_style?: { name?: string; scrim?: string; accent?: string };
  frame_color?: string;
  theme_palette?: string;
  design_system?: string;
  request_category?: string;
  eyebrow?: string;
  layout?: TopicThumbnailLayout;
  banner_text?: string;
  badge_callout?: string;
  left_label?: string;
  right_label?: string;
  hero_data?: ThumbnailHeroData;
};

export type DataHeroThemeStyle = {
  bgBase: string;
  bgGradient: string;
  barTopGradient: string;
  serifColor: string;
  bannerGradient: string;
  bannerText: string;
  bannerShadow: string;
  kickerColor: string;
  heroFill: string;
  heroBorder: string;
  heroValueColor: string;
  barFillGradient: string;
};

export type FramePreset = {
  border: string;
  glow: string;
  innerGlow: string;
  accent: string;
  accentSoft: string;
  barGradient: string;
};

export type ThumbnailFonts = {
  dmSansFontFamily: string;
  editorialSerifFontFamily: string;
  jetBrainsFontFamily: string;
};

export type ThumbnailLayoutProps = {
  heading: string[];
  detail: string[];
  headingSize: number;
  headingLineHeight: string;
  showFrame: boolean;
  frameKey: string;
  palette: FramePreset;
  bgAsset: string;
  badgeText: string;
  bannerText: string;
  calloutText: string;
  vsLeft: string;
  vsRight: string;
  theme_palette?: string;
  request_category?: string;
  hero_data?: ThumbnailHeroData;
  fonts: ThumbnailFonts;
};
