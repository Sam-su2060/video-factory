import React from "react";
import { Composition } from "remotion";
import timeline from "./data/narration_timeline.json";
import agentSkillsTimeline from "./data/agent_skills_timeline.json";
import { MainVideo, type MainVideoProps } from "./compositions/MainVideo";
import { AgentSkillsVideo, type AgentSkillsVideoProps } from "./compositions/AgentSkillsVideo";

const FPS = 30;

// MainVideo duration from existing timeline
const MAIN_DURATION_SECONDS = Math.max(60, Math.ceil(Number(timeline.totalDurationSeconds ?? 180)));
const MAIN_DURATION_FRAMES = FPS * MAIN_DURATION_SECONDS;

// AgentSkillsVideo duration from new timeline
const AGENT_SKILLS_DURATION_SECONDS = Math.ceil(Number(agentSkillsTimeline.total_duration ?? 300));
const AGENT_SKILLS_DURATION_FRAMES = FPS * AGENT_SKILLS_DURATION_SECONDS;

export const Root: React.FC = () => {
  const mainDefaultProps: MainVideoProps = {
    title: String(timeline.title ?? "Skills Usage with AI"),
    subtitle: String(timeline.subtitle ?? "Aligned script, voice, and visuals"),
    presenter: String(timeline.presenter ?? "Your Channel Name"),
    callToAction: String(timeline.callToAction ?? "Subscribe for weekly AI production systems"),
    voiceoverFile: String(timeline.audioFile ?? "skills-usage-with-ai-voiceover-3m.mp3"),
  };

  const agentSkillsDefaultProps: AgentSkillsVideoProps = {
    title: String(agentSkillsTimeline.metadata?.title ?? "The Power of Agent Skills"),
    subtitle: String(agentSkillsTimeline.metadata?.subtitle ?? "From Tools to Packaged Expertise"),
    presenter: String(agentSkillsTimeline.metadata?.presenter ?? "AI Systems Academy"),
    callToAction: String(agentSkillsTimeline.metadata?.callToAction ?? "Subscribe for more AI agent content"),
    voiceoverFile: "agent-skills-explained-voiceover.mp3",
  };

  return (
    <>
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
        durationInFrames={AGENT_SKILLS_DURATION_FRAMES}
        fps={FPS}
        width={1920}
        height={1080}
        defaultProps={agentSkillsDefaultProps}
      />
    </>
  );
};
