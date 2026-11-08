import React from "react";
import { Composition, Still, type CalculateMetadataFunction } from "remotion";
import timeline from "./data/narration_timeline.json";
import { MainVideo, type MainVideoProps } from "./compositions/MainVideo";
import { AgentSkillsVideo, getAgentSkillsDurationInFrames, type AgentSkillsVideoProps } from "./compositions/AgentSkillsVideo";
import { ThumbnailStill } from "./compositions/ThumbnailStill";

const FPS = 30;

const MAIN_DURATION_SECONDS = Math.max(60, Math.ceil(Number(timeline.totalDurationSeconds ?? 180)));
const MAIN_DURATION_FRAMES = FPS * MAIN_DURATION_SECONDS;

const calculateAgentSkillsMetadata: CalculateMetadataFunction<AgentSkillsVideoProps> = ({ props }) => ({
  durationInFrames: getAgentSkillsDurationInFrames(props.sections, props.claim_catalog, props.claim_schema_version, props.render_timing),
});

export const Root: React.FC = () => {
  const mainDefaultProps: MainVideoProps = {
    title: String(timeline.title ?? "Skills Usage with AI"),
    subtitle: String(timeline.subtitle ?? "Aligned script, voice, and visuals"),
    presenter: String(timeline.presenter ?? "Your Channel Name"),
    callToAction: String(timeline.callToAction ?? "Subscribe for weekly AI production systems"),
    voiceoverFile: String(timeline.audioFile ?? "skills-usage-with-ai-voiceover-3m.mp3"),
  };

  const agentSkillsDefaultProps: AgentSkillsVideoProps = {
    title: "Generated Video",
    subtitle: "Auto-generated from your topic",
    presenter: "Video Factory",
    callToAction: "Thanks for watching",
    sections: [],
    total_duration_seconds: 60,
  };

  return (
    <>
      <Still id="ThumbnailStill" component={ThumbnailStill} width={1280} height={720}
        defaultProps={{ title: "Offline thumbnail", subtitle: "Preparation only" }} />
      <Composition
        id="MainVideo"
        component={MainVideo}
        durationInFrames={MAIN_DURATION_FRAMES}
        fps={FPS}
        width={1920}
        height={1080}
        defaultProps={mainDefaultProps}
      />
      <Composition
        id="AgentSkillsVideo"
        component={AgentSkillsVideo}
        durationInFrames={getAgentSkillsDurationInFrames(agentSkillsDefaultProps.sections, agentSkillsDefaultProps.claim_catalog, agentSkillsDefaultProps.claim_schema_version)}
        calculateMetadata={calculateAgentSkillsMetadata}
        fps={FPS}
        width={1920}
        height={1080}
        defaultProps={agentSkillsDefaultProps}
      />
    </>
  );
};
