import React from "react";
import { registerRoot, Still } from "remotion";
import { TopicThumbnailStill } from "./compositions/TopicThumbnailStill";

export const TopicThumbnailRoot: React.FC = () => (
  <Still
    id="TopicThumbnailStill"
    component={TopicThumbnailStill}
    width={1280}
    height={720}
    defaultProps={{
      title: "Topic Thumbnail",
      subtitle: "Hybrid AI visual",
      background_image: "",
      frame_color: "purple",
      theme_palette: "",
      design_system: "",
      request_category: "",
      eyebrow: "",
      layout: "data_hero",
      banner_text: "",
      badge_callout: "",
      left_label: "",
      right_label: "",
      hero_data: undefined,
    }}
  />
);

registerRoot(TopicThumbnailRoot);
