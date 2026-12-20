import React from "react";
import { useCurrentFrame } from "remotion";
import { buildDiagramPlan, type DiagramPlanInput, type DiagramNode, type DiagramEdge } from "../diagramPlan";
import type { VisualBeat } from "../visualBeats";
import { rowOpacity } from "../waitingRow";
import { requireTextDensity } from "../theme/tokens";

type Step = { node: DiagramNode; incoming?: DiagramEdge };

// A vertical sequence only represents a single directed path. Branches, cycles,
// unknown endpoints and incomplete graphs must never be redrawn as a chain.
export function portraitFlow(section: DiagramPlanInput): Step[] | undefined {
  const {nodes, edges} = buildDiagramPlan(section);
  if (nodes.length < 2 || edges.length !== nodes.length - 1) return;
  const steps: Step[] = [];
  let node = nodes.find(n => !edges.some(e => e.to === n.id));
  let incoming: DiagramEdge | undefined;
  while (node && !steps.some(step => step.node.id === node?.id)) {
    steps.push({node, incoming});
    const outgoing = edges.filter(e => e.from === node?.id);
    if (outgoing.length !== 1) break;
    incoming = outgoing[0];
    node = nodes.find(n => n.id === incoming?.to);
  }
  return steps.length === nodes.length ? steps : undefined;
}

export const PortraitFlow: React.FC<{
  steps: Step[]; beat?: VisualBeat; beats?: VisualBeat[]; sectionStartFrame: number; accent: string; mono: string;
}> = ({steps, beat, beats, sectionStartFrame, accent, mono}) => {
  const frame = useCurrentFrame();
  const target = beat?.focal_target;
  const shown = (id: string) => !target?.revealed_node_ids || target.revealed_node_ids.includes(id);
  const height = steps.length >= 4 ? 110 : 148;
  return <div data-scene="portrait-flow" style={{width: 784}}>
    {steps.map(({node, incoming}, i) => {
      requireTextDensity(node.label, 610, 36, 2);
      if (incoming) requireTextDensity(incoming.label, 542, 28, 2);
      const visible = shown(node.id);
      const active = target?.active_node_id === node.id;
      const first = beats?.find(b => b.focal_target?.revealed_node_ids?.includes(node.id));
      const age = frame - (first ? first.start_frame - sectionStartFrame : 0);
      const phase = Math.min(1, Math.max(0, (age + 1) / 10));
      return <React.Fragment key={node.id}>
        {incoming && <div style={{display: "flex", alignItems: "center", height: steps.length >= 4 ? 80 : 100, gap: 28,
          visibility: visible && shown(incoming.from) ? "visible" : "hidden"}}>
          <svg width="120" height="100%" viewBox="0 0 120 80" fill="none" stroke={accent} strokeWidth="3">
            <path d="M60 0V74 M48 61L60 75L72 61" strokeLinecap="round" strokeLinejoin="round" />
            {(!beat?.action || (active && beat.action.kind === "transfer" && beat.action.from_id === incoming.from)) &&
              <circle cx="60" cy={4 + phase * 65} r="6" fill={accent} opacity={1 - phase}/>}
          </svg>
          <span style={{fontFamily: mono, fontSize: 28, color: "#d1e6f6", overflowWrap: "anywhere"}}>{incoming.label}</span>
        </div>}
        <div data-node-id={node.id} data-focused={active ? "true" : "false"} data-revealed={visible ? "true" : "false"}
          style={{height, display: "flex", alignItems: "center", borderRadius: 20, boxSizing: "border-box",
            border: `2px solid ${active ? accent : "#475569"}`, background: "#0b121c",
            boxShadow: active ? `0 0 40px ${accent}35` : undefined, opacity: rowOpacity({progressive: true}, visible, phase)}}>
          <span style={{width: 120, textAlign: "center", flexShrink: 0, fontFamily: mono, fontSize: 30, color: accent}}>0{i + 1}</span>
          <span style={{fontSize: 36, fontWeight: 800, lineHeight: 1.08, width: 610, overflowWrap: "anywhere",
            color: active ? accent : "#eef6ff"}}>{node.label}</span>
        </div>
      </React.Fragment>;
    })}
  </div>;
};

// Keep every real edge in a branch or cycle. Independent lanes separate the
// outward and return paths without imposing a new sequence on the nodes.
export const PortraitNetwork: React.FC<{
  section: DiagramPlanInput; beat: VisualBeat; beats: VisualBeat[]; sectionStartFrame: number; accent: string;
}> = ({section, beat, beats, sectionStartFrame, accent}) => {
  const frame = useCurrentFrame();
  const nodes = section.diagram_nodes ?? [];
  const target = beat.focal_target;
  const shown = (id: string) => target?.revealed_node_ids?.includes(id);
  const index = (id: string) => nodes.findIndex(n => n.id === id);
  const height = Math.min(166, Math.floor(690/nodes.length));
  const edges = (section.diagram_edges ?? []).map((e,i) => ({...e,i})).filter(e =>
    e.from !== e.to && index(e.from) >= 0 && index(e.to) >= 0 && shown(e.from) && shown(e.to));
  const links = edges.filter(e => e.from === target?.active_node_id || e.to === target?.active_node_id);
  const first = beats.find(b => b.focal_target?.active_node_id === target?.active_node_id);
  const age = Math.max(0, frame + sectionStartFrame - (first?.start_frame ?? beat.start_frame));
  const focus = links.find(e => e.from === beat.action?.from_id && e.to === target?.active_node_id)
    ?? (links.length ? links[Math.floor(age/60) % links.length] : undefined);

  return <div data-scene="portrait-network" style={{width: 812, position: "relative", color: "#eef6ff"}}>
    <svg width="192" height={height * nodes.length} style={{position: "absolute", left: 0, top: 0}}>
      {edges.map(e => {
        const source = height*(index(e.from)+.5)+20;
        const dest = height*(index(e.to)+.5)-20;
        const lane = 16 + e.i*18;
        const active = e === focus;
        const color = active ? accent : "#72849d";
        const path = `M192 ${source}H${lane}V${dest}H178`;
        return <g key={e.i} data-link-from={e.from} data-link-to={e.to}>
          <path d={path} fill="none" stroke={color} strokeWidth={active ? 5 : 3} strokeLinejoin="round"/>
          {active && <path d={path} pathLength={100} fill="none" stroke="#fff" strokeWidth={5}
            strokeDasharray="5 95" strokeDashoffset={-age*2}/>}
          <path d={`M176 ${dest-10}l16 10-16 10z`} fill={color}/>
        </g>;
      })}
    </svg>
    {nodes.map(node => {
      const active = target?.active_node_id === node.id;
      const visible = !!shown(node.id);
      requireTextDensity(node.label, 570, 36, 2);
      return <div key={node.id} style={{height, marginLeft: 192, display: "flex", alignItems: "center"}}>
        <div data-node-id={node.id} data-focused={active ? "true" : "false"} data-revealed={visible ? "true" : "false"}
          style={{width: "100%", boxSizing: "border-box", padding: "16px 22px", minHeight: 94, borderRadius: 18,
            display: "flex", alignItems: "center", color: active ? accent : "#eef6ff", fontSize: 36, fontWeight: 800,
            overflowWrap: "anywhere", lineHeight: 1.12, background: "#0b121c", opacity: rowOpacity({progressive: true}, visible, 1),
            border: `3px solid ${active ? accent : "#475569"}`}}>{node.label}</div>
      </div>;
    })}
    <div style={{height: 170, marginTop: 18, textAlign: "center", fontSize: 30, lineHeight: 1.14, fontWeight: 700}}>
      {focus && <>
        <div style={{color: accent}}>{nodes[index(focus.from)].label} → {nodes[index(focus.to)].label}</div>
        {focus.label && <div style={{marginTop: 10}}>{focus.label}</div>}
      </>}
    </div>
  </div>;
};
