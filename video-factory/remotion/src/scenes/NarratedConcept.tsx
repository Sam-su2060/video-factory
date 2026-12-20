import React from "react";
import { icons, type LucideIcon } from "lucide-react";
import { useCurrentFrame } from "remotion";
import type { AgentVideoSection } from "../compositions/AgentSkillsVideo";
import { toPascalCase } from "../sectionHelpers";
import { DeviceDemo } from "./DeviceDemo";
import { LeadIn, leadIn } from "./LeadIn";
import type { DeviceDemoData } from "../demoSubjects";
import { distinctSymbols, narrationColors, narrationSymbol } from "../narrationSymbols";
import { FONT_SIZE_BODY, requireTextDensity } from "../theme/tokens";
import { computeProgressiveReveal, type VisualBeat } from "../visualBeats";

type Continuity = { slots: string[]; retained: string[]; variant?: AgentVideoSection["layout_variant"]; held: number;
  iconsBySlot: string[] };
const normalize = (s: string) => s.trim().replace(/\s+/g, " ").toLowerCase();

// Keep objects in their original slots even when the explanation revisits them
// in a different order. Do not carry an unseen point out of a different scene.
export function conceptContinuity(sections: AgentVideoSection[]): (Continuity | undefined)[] {
  const result: (Continuity | undefined)[] = [];
  let slots: string[] = [];
  let iconsBySlot: string[] = [];
  let variant: Continuity["variant"];
  let last = "";
  sections.forEach((s, i) => {
    const labels = s.key_points?.slice(0, 4).map(normalize) ?? [];
    const plain = s.visual_hint === "concept" && !s.code && !s.config_snippet && !s.command_list?.length &&
      !s.diagram_nodes?.length && !s.diagram_asset_path && !s.motion_scene && !s.stinger_data && !s.stat_contrast &&
      !s.scoreboard && !s.quote_wall?.length && !s.metaphor && !s.editorial_clipping && !s.benchmark_chart &&
      !s.leaderboard_items?.length && !s.metric_cards?.length && !s.comparison_items?.length && !s.table_rows?.length &&
      !s.logo_row?.length && !s.beats?.some(b => !["concept-focus", "cold-open-hook"].includes(b.scene ?? b.beat_type ?? ""));
    if (!plain || labels.length < 2 || labels.includes("") || new Set(labels).size !== labels.length) {
      slots = [];
      result.push(undefined);
      return;
    }
    const retained = labels.filter(label => slots.includes(label));
    const reset = s.layout_variant && !s.layout_automatic && s.layout_variant !== variant;
    if (retained.length && !reset) {
      slots = slots.map(label => retained.includes(label) ? label : "");
      for (const label of labels) {
        if (retained.includes(label)) continue;
        const free = slots.indexOf("");
        slots[free < 0 ? slots.length : free] = label;
      }
      iconsBySlot = slots.map((label, slot) => retained.includes(label) ? iconsBySlot[slot] : s.visual_icon);
      result.push({slots, retained, variant, held: labels.indexOf(last), iconsBySlot});
    } else {
      result.push(undefined);
      slots = labels;
      iconsBySlot = labels.map(() => s.visual_icon);
      variant = s.layout_variant ?? (["split-signals", "spotlight-grid", "step-timeline"] as const)[i % 3];
    }
    const cue = s.narration_cues?.[s.narration_cues.length - 1];
    last = labels[cue?.field === "key_point_index" ? cue.index : s.beats?.[s.beats.length - 1]?.focal_target?.key_point_index ?? 0];
  });
  return result;
}

export { narrationColors };

export const METER_SHAPES = ["dial", "hexagon", "gauge", "viewfinder", "diamond"] as const;
export type MeterShape = typeof METER_SHAPES[number];

// A video shows several concept scenes. Each new one gets a different frame; a scene
// that continues the previous one keeps it.
export function conceptShapes(sections: AgentVideoSection[]): MeterShape[] {
  const continuity = conceptContinuity(sections);
  let count = -1;
  return sections.map((s, i) => {
    if (!continuity[i] && ["concept", "motion", "list"].includes(s.visual_hint ?? "concept")) count++;
    return METER_SHAPES[Math.max(0, count) % METER_SHAPES.length];
  });
}

const hexagon = (r: number) => Array.from({length: 6}, (_, k) =>
  `${200 + r * Math.cos(Math.PI / 3 * k - Math.PI / 2)},${200 + r * Math.sin(Math.PI / 3 * k - Math.PI / 2)}`).join(" ");

// The frame around the main picture, with a marker that moves to the active point's slot.
const Meter: React.FC<{shape: MeterShape; slot: number; pop: number}> = ({shape, slot, pop}) => {
  if (shape === "hexagon") return <>
    <polygon points={hexagon(180)} strokeWidth="3" opacity=".5" strokeLinejoin="round"/>
    <polygon points={hexagon(160)} strokeDasharray="2 7" opacity=".45"/>
    <polygon points={hexagon(140)} strokeWidth="1.6" opacity=".72" strokeLinejoin="round"/>
    <g transform={`rotate(${slot * 60 + 20 * (pop - 1)} 200 200)`}>
      <path d="M 200 20 L 356 110" strokeWidth="7" strokeLinecap="round"/>
      <circle cx="200" cy="20" r="9" fill="currentColor"/>
    </g>
  </>;
  if (shape === "gauge") {
    const angle = -120 + 80 * Math.min(3, slot) + 24 * (pop - 1);
    return <>
      <path d="M 60 285 A 160 160 0 1 1 340 285" strokeWidth="14" strokeLinecap="round" opacity=".18"/>
      <path d="M 60 285 A 160 160 0 1 1 340 285" strokeWidth="3" strokeDasharray="2 10" opacity=".6"/>
      {[0, 1, 2, 3].map(k => <path key={k} transform={`rotate(${-120 + 80 * k} 200 200)`} d="M 200 14 V 30"
        strokeWidth="3" strokeLinecap="round" opacity=".55"/>)}
      <g transform={`rotate(${angle} 200 200)`}>
        <path d="M 200 30 L 200 62" strokeWidth="8" strokeLinecap="round"/>
        <path d="M 190 66 H 210 L 200 80 Z" fill="currentColor"/>
      </g>
    </>;
  }
  if (shape === "viewfinder") {
    const corner = ["M 40 110 V 40 H 110", "M 290 40 H 360 V 110", "M 360 290 V 360 H 290", "M 110 360 H 40 V 290"];
    return <>
      <rect x="62" y="62" width="276" height="276" rx="38" strokeWidth="1.6" opacity=".55"/>
      <rect x="82" y="82" width="236" height="236" rx="28" strokeDasharray="2 7" opacity=".4"/>
      {corner.map((d, k) => <path key={k} d={d} strokeWidth={k === slot % 4 ? 9 : 4} strokeLinecap="round"
        strokeLinejoin="round" opacity={k === slot % 4 ? .5 + .5 * pop : .55}/>)}
    </>;
  }
  if (shape === "diamond") return <>
    <rect x="80" y="80" width="240" height="240" rx="26" transform="rotate(45 200 200)" strokeWidth="2.5" opacity=".6"/>
    <rect x="98" y="98" width="204" height="204" rx="20" transform="rotate(45 200 200)" strokeDasharray="2 8" opacity=".45"/>
    {[[200, 20], [380, 200], [200, 380], [20, 200]].map(([x, y], k) =>
      <circle key={k} cx={x} cy={y} r={k === slot % 4 ? 13 * (.7 + .3 * pop) : 6}
        fill={k === slot % 4 ? "currentColor" : "none"} strokeWidth="2.5" opacity={k === slot % 4 ? 1 : .6}/>)}
  </>;
  return <>
    <circle cx="200" cy="200" r="185" strokeWidth="9" strokeDasharray="1.5 8.187" opacity=".38"/>
    <circle cx="200" cy="200" r="171" opacity=".24"/>
    <circle cx="200" cy="200" r="164" strokeDasharray="2 6" opacity=".42"/>
    <circle cx="200" cy="200" r="144" opacity=".72" strokeWidth="1.6"/>
    <g transform={`rotate(${slot * 90 + 24 * (pop - 1)} 200 200)`}>
      <path d="M 115 52 A 171 171 0 0 1 285 52" strokeWidth="3" strokeLinecap="round"/>
      <path d="M 193 7 H 207 L 200 18 Z" fill="currentColor"/>
    </g>
    {[0, 90, 180, 270].map(r => <path key={r} transform={`rotate(${r} 200 200)`} d="M200 21V37" strokeWidth="2"/>)}
  </>;
};
const ease = (age: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, age / 10)), 3);

// The noun brings the object into focus. A separate, frame-seekable gesture
// starts on its verb even when a camera beat intervenes.
const Gesture: React.FC<{action: VisualBeat["action"]; now: number}> = ({action, now}) => {
  if (!action || now < action.frame || now >= action.frame + 18) return null;
  const p = (now - action.frame) / 18;
  const {kind} = action;
  if (!["inspect", "send", "request", "store", "revisit"].includes(kind)) return null;
  return <g data-gesture={kind} opacity={Math.min(1, (1 - p) * 4)} strokeWidth="4" strokeLinecap="round">
    {kind === "inspect" ? <path d={`M 112 ${133 + p * 134} h 176`} strokeWidth="6"/> :
      kind === "revisit" ? <circle cx="200" cy="200" r={90 + p * 48} opacity={1 - p}/> :
      kind === "store" ? <g transform={`translate(200 ${74 + ease(p * 12) * 46})`}>
        <path d="M-9 0 V-12 H5 L10 -7 V8 H-9 Z M5 -12 V-7 H10" fill="#071421"/>
        <path d="M-18 11 V18 H18 V11"/></g> :
      <g transform={`translate(${277 + 51 * p} 200)`}>
        <path d="M-14 0 H8 M0 -8 L8 0 L0 8"/>
        {kind === "request" ? <circle cx="-20" r="4"/> : <rect x="-29" y="-6" width="12" height="12" fill="currentColor"/>}
      </g>}
  </g>;
};

export const NarratedConcept: React.FC<{
  points: string[]; iconName: string; mono: string; accent: string; compact?: boolean;
  beat?: VisualBeat; beats?: VisualBeat[]; sectionStartFrame: number;
  variant?: Continuity["variant"]; continuity?: Continuity; narration?: string;
  demo?: DeviceDemoData; spokenBeats?: VisualBeat[]; shape?: MeterShape;
}> = ({points, iconName, mono, accent, compact = false, beat, beats, sectionStartFrame, variant, continuity, narration, demo, spokenBeats, shape = "dial"}) => {
  const frame = useCurrentFrame();
  const labels = points.slice(0, 4);
  const layout = continuity?.variant ?? variant ?? "split-signals";
  const reveal = computeProgressiveReveal(beats, sectionStartFrame, "key_point_index", labels.length, true);
  const focus = beat?.focal_target?.key_point_index ?? continuity?.held ?? (reveal.progressive ? -1 : 0);
  const fallback = (icons as Record<string, LucideIcon>)[toPascalCase(iconName)] ?? icons.Layers;
  // Objects held over from an earlier shot must keep the picture they had there.
  const matched = continuity ? labels.map(narrationSymbol) : distinctSymbols(labels);
  const objects = labels.map((label, i) => {
    requireTextDensity(label, 560, FONT_SIZE_BODY, 2);
    const slot = continuity?.slots.indexOf(normalize(label)) ?? i;
    const retained = !!continuity?.retained.includes(normalize(label));
    const start = reveal.firstFrameByIndex.get(i) ?? 0;
    return {
      label, i, slot, start, color: narrationColors[slot],
      Icon: matched[i] ??
        (icons as Record<string, LucideIcon>)[toPascalCase(continuity?.iconsBySlot[slot] || iconName)] ?? fallback,
      retained, shown: retained || frame >= start,
    };
  }).sort((a, b) => a.slot - b.slot);
  const active = objects.find(o => o.i === focus && o.shown);
  // Use the speaker's own opening question during a long lead-in, without
  // revealing any of the upcoming answers or disturbing retained objects.
  const question = narration?.trim().match(/^[^.!?\n]{8,88}\?/)?.[0];
  const showQuestion = question && !continuity && beat?.spoken_focus && reveal.minFirstFrame >= 60 &&
    frame < reveal.minFirstFrame && !labels.some(label => normalize(question).includes(normalize(label)));
  const lead = demo || continuity || compact || !reveal.progressive || frame >= reveal.minFirstFrame || !narration ? undefined :
    leadIn(narration, spokenBeats, sectionStartFrame, reveal.minFirstFrame);
  if (lead) return <LeadIn lead={lead} until={reveal.minFirstFrame} shape={shape}/>;
  const hue = active?.color ?? accent;
  const Icon = active?.Icon ?? fallback;
  const age = active && (!continuity || beat?.focal_target?.key_point_index !== undefined) ? frame - active.start : 20;
  const pop = ease(age);
  const diameter = compact ? 380 : 540;
  const timeline = layout === "step-timeline";
  return (
    <div data-scene="narrated-concept" data-concept-layout={layout} data-card-surface="dark"
      data-continuity={continuity ? "held" : "new"}
      style={{display: "flex", width: "100%", alignItems: "center", justifyContent: "center",
        flexDirection: compact ? "column" : layout === "spotlight-grid" ? "row-reverse" : "row", gap: compact ? 32 : 116}}>
      {demo ? <DeviceDemo demo={demo} now={sectionStartFrame + frame} accent={accent} compact={compact}/> :
      <div style={{position: "relative", width: diameter, height: diameter, flexShrink: 0, color: hue,
        display: "grid", placeItems: "center", background: `radial-gradient(circle, ${hue}23, ${hue}08 53%, transparent 70%)`}}>
        <svg data-meter-shape={shape} viewBox="0 0 400 400" width="100%" height="100%" style={{position: "absolute", inset: 0}} fill="none" stroke="currentColor">
          <Meter shape={shape} slot={active?.slot ?? 0} pop={pop}/>
        </svg>
        <Icon size={diameter * .35} strokeWidth={1.3} style={{filter: `drop-shadow(0 0 18px ${hue}70)`,
          transform: `scale(${.86 + .14 * pop})`, opacity: .66 + .34 * pop}}/>
        {active && <svg viewBox="0 0 400 400" width="100%" height="100%" style={{position: "absolute", inset: 0}}
          fill="none" stroke="currentColor"><Gesture action={beat?.action} now={sectionStartFrame + frame}/></svg>}
      </div>}
      <div style={{display: "grid", gridTemplateRows: compact ? "repeat(4, 122px)" : "repeat(4, 132px)",
        width: compact ? 804 : 800, alignItems: "center"}}>
        {showQuestion ? <div data-opening-question style={{gridRow: "1 / -1", fontSize: 56, fontWeight: 700,
          lineHeight: 1.16, overflowWrap: "anywhere", letterSpacing: -1.5, color: "#eef6ff",
          opacity: ease(frame) * ease(reveal.minFirstFrame - frame)}}>{question}</div>
        : objects.map(({i, slot, label, shown, start, retained, Icon: Symbol, color}) => {
          const selected = active?.i === i;
          const progress = retained ? 1 : ease(frame - start + 1);
          return <div key={slot} data-point-index={i} data-focused={selected ? "true" : "false"} data-revealed={shown ? "true" : "false"} data-slot={slot}
            style={{display: "flex", gridRow: slot + 1, alignItems: "center", gap: 24, minHeight: compact ? 98 : 112,
              borderBottom: `1px solid ${selected ? color + "80" : "#ffffff1f"}`, padding: "8px 20px", boxSizing: "border-box",
              background: selected ? `linear-gradient(90deg, ${color}1e, transparent)` : undefined}}>
            <div style={{width: 74, height: 74, flexShrink: 0, borderRadius: timeline ? "50%" : 18,
              display: "grid", placeItems: "center", color, background: shown ? `${color}10` : "transparent",
              border: `2px ${shown ? "solid " + color + "80" : "dashed #ffffff25"}`}}>
              {shown && (timeline ? <span style={{fontFamily: mono, fontSize: 32}}>0{slot + 1}</span> : <Symbol size={42} strokeWidth={1.65}/>)}
            </div>
            <div style={{flex: 1, fontWeight: 800, fontSize: label.length <= 20 ? 48 : FONT_SIZE_BODY, lineHeight: 1.12,
              overflowWrap: "anywhere", letterSpacing: -1, opacity: progress, transform: `translateX(${12 * (1 - progress)}px)`,
              color: selected ? color : "#d6dee9"}}>{shown ? label : null}</div>
            {selected && <div style={{width: 12, height: 12, borderRadius: 12, background: color, boxShadow: `0 0 20px ${color}`}}/>}
          </div>;
        })}
      </div>
    </div>
  );
};
