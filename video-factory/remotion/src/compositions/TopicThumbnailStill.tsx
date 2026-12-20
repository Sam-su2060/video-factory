import React from "react";
import { dmSansFontFamily, editorialSerifFontFamily, jetBrainsFontFamily } from "../fonts";
import { thumbnailLines } from "./ThumbnailStill";
import { AiHybridThumbnail } from "../thumbnails/AiHybridThumbnail";
import { BlueprintSchematicThumbnail } from "../thumbnails/BlueprintSchematicThumbnail";
import { BoldBannerThumbnail } from "../thumbnails/BoldBannerThumbnail";
import { DataHeroThumbnail } from "../thumbnails/DataHeroThumbnail";
import { DemonstrationThumbnail } from "../thumbnails/DemonstrationThumbnail";
import { EditorialPosterThumbnail } from "../thumbnails/EditorialPosterThumbnail";
import { MetricContrastThumbnail } from "../thumbnails/MetricContrastThumbnail";
import { PictureThumbnail } from "../thumbnails/PictureThumbnail";
import { SplitVsThumbnail } from "../thumbnails/SplitVsThumbnail";
import { FRAME_PRESETS, safeAsciiChip, safeEyebrow, safeStaticImage } from "../thumbnails/themes";
import type {
  TopicThumbnailLayout,
  ThumbnailHeroItem,
  ThumbnailHeroData,
  TopicThumbnailStillProps,
  ThumbnailLayoutProps,
} from "../thumbnails/types";

export type {
  TopicThumbnailLayout,
  ThumbnailHeroItem,
  ThumbnailHeroData,
  TopicThumbnailStillProps,
};

export const TopicThumbnailStill: React.FC<TopicThumbnailStillProps> = ({
  title,
  subtitle,
  background_image,
  art_style,
  frame_color,
  theme_palette,
  request_category,
  eyebrow,
  layout,
  banner_text,
  badge_callout,
  left_label,
  right_label,
  hero_data,
}) => {
  const heading = thumbnailLines(title, 16, 3, true);
  const detail = thumbnailLines(subtitle, 32, 2);
  const headingSize = heading.length === 1 ? 86 : heading.length === 2 ? 74 : 64;
  const headingLineHeight = heading.length === 1 ? "94px" : heading.length === 2 ? "82px" : "72px";

  const rawFrame = String(frame_color || "").trim().toLowerCase();
  const showFrame = rawFrame !== "none";
  const frameKey = FRAME_PRESETS[rawFrame] ? rawFrame : "purple";
  const palette = FRAME_PRESETS[frameKey];
  const bgAsset = safeStaticImage(background_image);
  const badgeText = safeEyebrow(eyebrow);
  const vsLeft = safeAsciiChip(left_label || hero_data?.left_label, 18).toUpperCase();
  const vsRight = safeAsciiChip(right_label || hero_data?.right_label, 18).toUpperCase();
  // Without its own labels a layout would show stock words. Use the title instead.
  const incomplete = (layout === "split_vs" && !(vsLeft && vsRight)) ||
    (layout === "metric_contrast" && !(hero_data?.before_value && hero_data?.after_value));
  const effectiveLayout: TopicThumbnailLayout = incomplete ? "bold_banner" :
    ((layout === "demonstration" || layout === "demo_detail") && !!hero_data?.demonstration) ||
    layout === "data_hero" ||
    layout === "metric_contrast" ||
    layout === "blueprint_schematic" ||
    layout === "editorial_poster" ||
    layout === "bold_banner" ||
    layout === "split_vs"
      ? layout
      : "ai_hybrid";
  const bannerText = safeAsciiChip(banner_text || hero_data?.auto_banner, 24).toUpperCase();
  const calloutText = safeAsciiChip(badge_callout, 20).toUpperCase();

  const layoutProps: ThumbnailLayoutProps = {
    heading,
    detail,
    headingSize,
    headingLineHeight,
    showFrame,
    frameKey,
    palette,
    bgAsset,
    badgeText,
    bannerText,
    calloutText,
    vsLeft,
    vsRight,
    theme_palette,
    request_category,
    hero_data,
    fonts: {
      dmSansFontFamily,
      editorialSerifFontFamily,
      jetBrainsFontFamily,
    },
  };

  if (bgAsset && art_style && ["ai_hybrid", "bold_banner", "split_vs"].includes(effectiveLayout)) {
    return <PictureThumbnail {...layoutProps} title={heading.join(" ")} layout={effectiveLayout} artStyle={art_style}
      frame={FRAME_PRESETS[rawFrame] ? rawFrame : ""} />;
  }
  if (effectiveLayout === "demonstration" || effectiveLayout === "demo_detail") {
    return <DemonstrationThumbnail {...layoutProps} closeUp={effectiveLayout === "demo_detail"} />;
  }
  if (effectiveLayout === "data_hero") {
    return <DataHeroThumbnail {...layoutProps} />;
  }
  if (effectiveLayout === "metric_contrast") {
    return <MetricContrastThumbnail {...layoutProps} />;
  }
  if (effectiveLayout === "blueprint_schematic") {
    return <BlueprintSchematicThumbnail {...layoutProps} />;
  }
  if (effectiveLayout === "editorial_poster") {
    return <EditorialPosterThumbnail {...layoutProps} />;
  }
  if (effectiveLayout === "bold_banner") {
    return <BoldBannerThumbnail {...layoutProps} />;
  }
  if (effectiveLayout === "split_vs") {
    const kickerLines = thumbnailLines(title, 26, 2, true);
    return <SplitVsThumbnail {...layoutProps} kickerLines={kickerLines} />;
  }
  return <AiHybridThumbnail {...layoutProps} />;
};
