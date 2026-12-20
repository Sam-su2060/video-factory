import React from "react";
import { icons, type LucideIcon } from "lucide-react";
import type { NarrationCue, VisualBeat } from "../visualBeats";
import { distinctSymbols, narrationSymbol } from "../narrationSymbols";
import { FONT_SIZE_BODY, requireTextDensity } from "../theme/tokens";
import { LeadIn, leadIn } from "./LeadIn";
import type { MotionStage } from "./MotionArchitectureScene";
import { narrationColors } from "./NarratedConcept";

const Signal: React.FC<{icon?: LucideIcon; age: number; subject?: LucideIcon; step: number}> = ({icon: Icon, age, subject, step}) => {
  if (!Icon) return <span data-signal="step" style={{fontSize: 150, fontWeight: 800, lineHeight: 1}}>{step}</span>;
  if (Icon === icons.AudioLines) {
    return <svg width="204" height="172" viewBox="0 0 204 172" data-signal="audio">
      {Array.from({length: 17}, (_,i) => {
        const height = 12 + Math.sin(Math.PI * i / 16) * (76 + 60 * Math.sin(age * .17 + i * .85));
        return <rect key={i} x={2 + 12*i} y={86-height/2} width="8" height={height} rx="4" fill="currentColor"/>;
      })}
    </svg>;
  }
  if (Icon === icons.Video) {
    const Focus = subject ?? icons.Video;
    return <div data-signal="camera" style={{position: "relative", width: 222, height: 174, display: "grid", placeItems: "center"}}>
      <Focus size={124} strokeWidth={1.6}/>
      <svg viewBox="0 0 222 174" style={{position: "absolute", inset: 0}} fill="none" stroke="currentColor">
        <path d="M4 48V14Q4 4 14 4H48M174 4H208Q218 4 218 14V48M218 126V160Q218 170 208 170H174M48 170H14Q4 170 4 160V126"
          strokeWidth="7" strokeLinecap="round"/>
        <path d={`M12 ${87+68*Math.sin(age*.075)}h198`} strokeWidth="3" opacity=".7"/>
      </svg>
    </div>;
  }
  return <Icon size={196} strokeWidth={1.4}/>;
};

// Position the objects from the absolute cue times. Camera cuts must never
// restart an earlier step or allow a later label to appear in advance.
export const SpokenWalkthrough: React.FC<{
  stages: MotionStage[]; cues: NarrationCue[]; now: number; narration: string; accent: string;
  beats?: VisualBeat[]; sectionStartFrame: number;
}> = ({stages, cues, now, narration, accent, beats, sectionStartFrame}) => {
  const count = cues.filter(c => c.frame <= now).length;
  const active = count - 1;
  const age = active >= 0 ? now - cues[active].frame : 0;
  const slide = 1 - Math.pow(Math.max(0, 1-age/14), 3);
  const spacing = Math.min(610, 1600/Math.max(1, count));
  const x = (i: number) => 800 + (i-active/2) * spacing + (i === active ? 20 : -16)*(1-slide);
  const lead = narration.trim().split(/\s+/).slice(0,cues[0].word_index).join(" ");
  const subject = narrationSymbol(lead);
  const opening = count ? undefined : leadIn(narration, beats, sectionStartFrame, cues[0].frame - sectionStartFrame);
  const Lead = subject ?? icons.Workflow;
  const symbols = distinctSymbols(stages.map(stage => stage.label));
  // Fill the stage: three steps get the full size, a fourth shrinks them all slightly.
  const disc = Math.min(370, spacing - 70);
  const mid = 380;
  const labelSize = stages.every(stage => stage.label.length <= 24) ? 50 : FONT_SIZE_BODY;
  return <div data-scene="motion-request-flow" data-walkthrough="spoken" data-active-stage={stages[active]?.id ?? "none"}
    style={{width: 1600, height: 800, position: "relative", color: accent}}>
    {opening && <div style={{position: "absolute", inset: 0, display: "grid", placeItems: "center"}}>
      <LeadIn lead={opening} until={cues[0].frame - sectionStartFrame}/>
    </div>}
    {!count && !opening && <div style={{position: "absolute", inset: 0, display: "grid", placeItems: "center",
      background: `radial-gradient(circle, ${accent}22, transparent 40%)`}}>
      <Lead size={190} strokeWidth={1.5}/>
    </div>}
    <svg viewBox="0 0 1600 800" style={{position: "absolute", inset: 0}}>
      {stages.slice(1,count).map((stage,i) => {
        const left = x(i)+disc/2+12;
        const right = x(i+1)-disc/2-12;
        const t = ((now-cues[i+1].frame) % 55) / 55;
        return <g key={stage.id} fill={narrationColors[i+1]}>
          <path d={`M${left} ${mid}H${right}`} stroke={narrationColors[i+1]} strokeWidth={4} opacity={.46}/>
          <path d={`M${right-18} ${mid-11}l19 11-19 11z`}/>
          <circle cx={left+(right-left)*t} cy={mid} r={8}/>
        </g>;
      })}
    </svg>
    {stages.slice(0,count).map((stage,i) => {
      const current = i === active;
      const color = narrationColors[i];
      const width = Math.min(560, spacing - 42);
      requireTextDensity(stage.label, width, FONT_SIZE_BODY, 4);
      return <div key={stage.id} data-motion-stage={stage.id} style={{position: "absolute", top: mid-disc/2, left: x(i)-width/2,
        width, textAlign: "center", color, opacity: current ? 1 : .73}}>
        <div style={{width: disc, height: disc, margin: "auto", display: "grid", placeItems: "center",
          background: `radial-gradient(circle, ${color}22, ${color}08)`, borderRadius: "50%",
          boxSizing: "border-box", border: `3px solid ${color}${current ? "c0" : "50"}`,
          boxShadow: current ? `0 0 74px ${color}26` : "none", transform: `scale(${current ? 1 + .08*(1-slide) : .9})`}}>
          <Signal icon={symbols[i]} age={now-cues[i].frame} subject={i===0 ? subject : undefined} step={i+1}/>
        </div>
        <div style={{fontSize: labelSize, fontWeight: 750, marginTop: 38, lineHeight: 1.15, textWrap: "balance",
          color: current ? color : "#e2e8f0", overflowWrap: "anywhere"}}>{stage.label}</div>
      </div>;
    })}
  </div>;
};
