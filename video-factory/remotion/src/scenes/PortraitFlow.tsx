import React from "react";
import { useCurrentFrame } from "remotion";
import { buildDiagramPlan, type DiagramPlanInput, type DiagramNode, type DiagramEdge } from "../diagramPlan";
import type { VisualBeat } from "../visualBeats";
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
            boxShadow: active ? `0 0 40px ${accent}35` : undefined, opacity: visible ? .35 + .65 * phase : .18}}>
          <span style={{width: 120, textAlign: "center", flexShrink: 0, fontFamily: mono, fontSize: 30, color: accent}}>0{i + 1}</span>
          <span style={{fontSize: 36, fontWeight: 800, lineHeight: 1.08, width: 610, overflowWrap: "anywhere",
            color: active ? accent : "#eef6ff"}}>{visible ? node.label : null}</span>
        </div>
      </React.Fragment>;
    })}
  </div>;
};
