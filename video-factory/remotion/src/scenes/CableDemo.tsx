import React from "react";

export type CableTimes = {loose: number; connect: number; green: number};

// Reserve the same space throughout the scene so the graph stays still.
export const CableDemo: React.FC<{times: CableTimes; now: number; portrait?: boolean}> = ({
  times, now, portrait = false,
}) => {
  const phase = Math.max(0, Math.min(1, (now - times.connect + 1) / 14));
  const travel = 112 * phase * phase * (3 - 2 * phase);
  const state = now < times.loose ? "hidden" : now < times.connect ? "loose" : now < times.green ? "connect" : "green";
  const led = state === "green" ? "#87fca8" : state === "connect" ? "#ffe094" : "#ff9875";
  const width = portrait ? 530 : 442;
  return <svg viewBox="0 0 460 112" width={width} height={width * 112 / 460}
    data-cable-state={state} aria-hidden="true" style={{alignSelf: "center", flexShrink: 0,
      opacity: state === "hidden" ? 0 : Math.min(1, (now - times.loose + 2) / 7)}}>
    <rect x="300" y="8" width="154" height="96" rx="22" stroke="#6b899c" strokeWidth="2" fill="#172e41"/>
    <rect x="293" y="22" width="77" height="68" rx="7" stroke="#99b5be" strokeWidth="3" fill="#05101b"/>
    {[0, 1, 2, 3, 4, 5].map(i => <path key={i} d={`M${306+i*10} 25v12`} stroke="#ebbe76" strokeWidth="5"/>)}
    <path d="M421 28h15m-15 9h15m-15 9h15" stroke="#7891a2" strokeWidth="3" strokeLinecap="round"/>
    <circle cx="403" cy="62" r="27" fill={led} opacity=".12"/>
    <circle cx="403" cy="62" r="15" fill={led} style={{filter: `drop-shadow(0 0 8px ${led})`}}/>
    {state === "green" && <path d="m395 62 6 6 11-13" fill="none" stroke="#083a29" strokeLinecap="round" strokeWidth="4"/>}
    <path d="M238 56h46m-13-13 13 13-13 13" stroke="#ffc479" strokeDasharray="6 5" strokeWidth="4" fill="none" opacity={1-phase}/>
    <path d={`M8 95C52 95 43 56 ${104+travel} 56`} fill="none" stroke="#32b6b6" strokeLinecap="round" strokeWidth="21"/>
    <g transform={`translate(${travel} 0)`}>
      <path d="M158 37 137 15h29l30 22" fill="#9fcedf" stroke="#dcf8ff" strokeWidth="3"/>
      <rect x="141" y="33" width="91" height="46" rx="6" fill="#5d899b" stroke="#defaff" strokeWidth="3"/>
      {[0, 1, 2, 3].map(i => <path key={i} d={`M186 ${41+i*10}h40`} stroke="#ffd887" strokeWidth="5"/>)}
      <path d="M97 40 131 28h33v56h-33L97 72Z" fill="#25b5b4" stroke="#76f9eb" strokeWidth="3"/>
      <path d="M117 41v30m11-34v38m11-41v44" stroke="#117475" strokeWidth="5"/>
    </g>
  </svg>;
};
