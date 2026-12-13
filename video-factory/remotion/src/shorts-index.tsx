import React from "react";
import { Composition, registerRoot, type CalculateMetadataFunction } from "remotion";
import {
  ShortsVideo,
  getShortsDurationInFrames,
  type ShortsVideoProps,
} from "./compositions/ShortsVideo";

const calculateShortsMetadata: CalculateMetadataFunction<ShortsVideoProps> = ({ props }) => ({
  width: 1080,
  height: 1920,
  durationInFrames: getShortsDurationInFrames(
    props.sections ?? [],
    props.claim_catalog ?? [],
    props.claim_schema_version,
    props.render_timing,
  ),
});

export const ShortsRoot: React.FC = () => (
  <Composition
    id="ShortsVideo"
    component={ShortsVideo}
    fps={30}
    width={1080}
    height={1920}
    durationInFrames={1800}
    calculateMetadata={calculateShortsMetadata}
    defaultProps={{
      title: "AI Short",
      presenter: "Video Factory",
      callToAction: "Follow for more",
      sections: [],
      aspect_ratio: "9:16",
      captions_enabled: true,
    }}
  />
);

registerRoot(ShortsRoot);
