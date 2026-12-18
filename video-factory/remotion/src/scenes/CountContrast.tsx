import React from "react";
import type { StatContrastData } from "./KineticStatContrast";

// Only a trusted composition can supply an insert. Job props cannot select a file.
export const CountInsert = React.createContext<React.ReactNode>(null);

// Each cell is one unit. Never strip units, round values, or represent a
// fractional change as a set of whole objects.
export function canShowCountGrid(data: StatContrastData) {
  return [data.before_value, data.after_value].every(v => /^(?:[1-9]\d?|100)$/.test(v)) &&
    Number(data.before_value) > Number(data.after_value) &&
    [data.before_label, data.after_label].every(label => label.length <= 20) &&
    data.kicker.length <= 42 && (data.delta_badge?.length ?? 0) <= 12;
}

export const CountContrast: React.FC<{
  data: StatContrastData; compact: boolean; mono: string; accent: string;
  frame: number; first: number; second: number; focus?: number;
}> = ({data, compact, mono, accent, frame, first, second, focus}) => {
  const total = Number(data.before_value);
  const remaining = Number(data.after_value);
  const insert = React.useContext(CountInsert);
  const ideal = Math.ceil(Math.sqrt(total * (compact ? 1.35 : 1.55)));
  // Prefer a complete rectangle when a nearby divisor exists.
  const columns = [ideal, ideal - 1, ideal + 1].find(n => n >= 2 && total % n === 0) ?? ideal;
  const rows = Math.ceil(total / columns);
  const cell = Math.floor(Math.min(112, (compact ? 800 : 810) / columns, (compact ? 460 : 560) / rows));
  const gap = Math.round(cell * 0.12);
  const before = frame >= first;
  const after = frame >= second;
  const original = "#70e6f0";
  const fade = (age: number) => Math.max(0, Math.min(1, (age + 1) / 8));
  return <div data-scene="kinetic-stat-contrast" data-card-surface="dark" data-count-grid={total}
    style={{width: "100%", display: "flex", flexDirection: compact ? "column" : "row",
      justifyContent: "center", alignItems: "center", gap: compact ? 46 : 108}}>
    {insert ?? <div style={{display: "grid", gridTemplateColumns: `repeat(${columns}, ${cell - gap}px)`, gap, fontFamily: mono}}>
      {Array.from({length: total}, (_, i) => {
        const lit = after && i < remaining;
        const faded = after && !lit;
        const shade = lit ? accent : original;
        const opacity = !before ? .12 : faded ? 1 - .82 * fade(frame - second - i / total * 5) : .2 + .8 * fade(frame - first - i / total * 6);
        return <div key={i} data-count-active={before && !faded ? "true" : "false"}
          style={{height: cell - gap, display: "grid", placeItems: "center", borderRadius: Math.round(cell * .16),
            position: "relative", fontSize: Math.min(48, Math.max(28, Math.round(cell * .4))), lineHeight: 1,
            fontWeight: 700, boxSizing: "border-box", color: lit ? "#051312" : "#def8fa", opacity,
            border: `2px solid ${shade}${lit ? "ff" : "80"}`, background: lit ? shade : `${shade}0d`,
            boxShadow: lit ? `0 0 26px ${shade}80` : undefined}}>
          {before && (cell >= 64 ? String(i + 1).padStart(2, "0") :
            <span style={{height: cell * .25, width: cell * .25, borderRadius: "50%", background: lit ? "#071218" : shade}} />)}
        </div>;
      })}
    </div>}
    <div style={{display: "flex", flexDirection: "column", gap: 24, width: compact ? 810 : 600}}>
      {[data.before_value, data.after_value].map((value, i) => {
        const visible = i ? after : before;
        return <div key={i} data-contrast-side={i ? "after" : "before"} data-focused={visible && focus === i ? "true" : "false"}
          data-revealed={visible ? "true" : "false"}
          style={{display: "flex", alignItems: "center", gap: 24, paddingBottom: 20, borderBottom: "2px solid #ffffff22",
            opacity: visible ? fade(frame - (i ? second : first)) * (after && !i ? .65 : 1) : 0}}>
          <span style={{fontSize: compact ? 94 : 108, minWidth: 154, minHeight: "1.05em", lineHeight: 1.05, fontWeight: 900, letterSpacing: -5,
            color: i ? accent : original, textShadow: `0 0 36px ${i ? accent : original}38`}}>{visible ? value : null}</span>
          <span style={{fontSize: 40, lineHeight: 1.1, fontWeight: 700, overflowWrap: "anywhere"}}>
            {visible ? i ? data.after_label : data.before_label : null}
          </span>
        </div>;
      })}
      <div style={{display: "flex", alignItems: "center", gap: 18, minHeight: 82, fontSize: 36, fontWeight: 700,
        lineHeight: 1.14, opacity: after ? fade(frame - second - 4) : 0}}>
        {after && data.delta_badge && <span style={{fontFamily: mono, fontSize: 28, color: accent, whiteSpace: "nowrap"}}>{data.delta_badge}</span>}
        {after ? data.kicker : null}
      </div>
    </div>
  </div>;
};
