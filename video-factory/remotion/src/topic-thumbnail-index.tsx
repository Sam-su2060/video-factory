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
      eyebrow: "",
      layout: "ai_hybrid",
      banner_text: "",
      badge_callout: "",
      left_label: "",
      right_label: "",
    }}
  />
);

registerRoot(TopicThumbnailRoot);
