// Isolated CLI entry. The service never imports or registers this composition.
import React from "react";
import {Composition, OffthreadVideo, registerRoot, staticFile, getInputProps} from "remotion";
import {AgentSkillsVideo, type AgentSkillsVideoProps} from "../../src/compositions/AgentSkillsVideo";
import {ShortsVideo} from "../../src/compositions/ShortsVideo";
import {CountInsert} from "../../src/scenes/CountContrast";

type Props = AgentSkillsVideoProps & {aspect_ratio?: string};
const Pilot: React.FC<Props> = (props) => {
  const clip = <OffthreadVideo muted src={staticFile("pages-pilot.mp4")}
    style={{width:672, height:448, flexShrink:0, borderRadius:26}}/>;
  return <CountInsert.Provider value={clip}>
    {props.aspect_ratio === "9:16" ? <ShortsVideo {...props} aspect_ratio="9:16"/> : <AgentSkillsVideo {...props}/>}
  </CountInsert.Provider>;
};

const Root = () => {
  const input = getInputProps<Props>();
  const portrait = input.aspect_ratio === "9:16";
  return <Composition id="CountPilot" fps={30} width={portrait ? 1080 : 1920}
    height={portrait ? 1920 : 1080} component={Pilot} defaultProps={input}
    durationInFrames={input.render_timing!.total_duration_frames}/>;
};

registerRoot(Root);
