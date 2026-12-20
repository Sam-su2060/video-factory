import React from "react";
import { demoSubjects, type DeviceDemoData } from "../demoSubjects";
import { FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";

const ease = (age: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, age / 10)), 3);

// The object fills the viewfinder from the first frame. Its name and the voice
// signal wait for their spoken words. `now` is the absolute frame.
// Portrait video has little height to spare, so the device lies on its side.
export const DeviceDemo: React.FC<{demo: DeviceDemoData; now: number; accent: string; compact?: boolean}> = ({
  demo, now, accent, compact = false,
}) => {
  const Subject = demoSubjects[demo.icon];
  if (!Subject || !demo.subject.trim()) throw new Error("Incomplete demonstration");
  const phone = demo.surface === "phone";
  const upright = phone && !compact;
  const [width, height] = upright ? [350, 640] : compact ? [740, 376] : [640, 400];
  const labelWidth = upright ? width - 56 : width / 2 - 56;
  requireTextDensity(demo.subject, labelWidth, FONT_SIZE_SECONDARY, 3);
  const named = ease(now - (demo.subject_frame ?? 0) + 1);
  const voice = demo.voice_frame === undefined ? 0 : ease(now - demo.voice_frame + 1);
  const sweep = (1 - Math.cos(now * .05)) / 2;
  const view = upright ? 252 : compact ? 262 : 232;
  return <div data-device-demo={demo.icon} data-demo-named={named > 0 ? "true" : "false"} data-demo-voice={voice > 0 ? "true" : "false"}
    style={{width, height, flexShrink: 0, boxSizing: "border-box", padding: 12, borderRadius: phone ? 58 : 26,
      background: "linear-gradient(140deg, #dceaf2, #51677b 32%, #9fb9c8 62%, #263a4a)",
      boxShadow: `0 34px 70px #02081499, 0 0 110px ${accent}2c`}}>
    <div style={{position: "relative", height: "100%", boxSizing: "border-box", overflow: "hidden", borderRadius: phone ? 47 : 15, color: accent,
      display: "flex", flexDirection: upright ? "column" : "row", alignItems: "center", justifyContent: "center", gap: upright ? 42 : 34,
      background: `radial-gradient(ellipse at ${upright ? "50% 40%" : "30% 50%"}, ${accent}3d, transparent 66%), #0a1622`}}>
      {phone ? <div style={{position: "absolute", width: upright ? 88 : 20, height: upright ? 20 : 88, borderRadius: 20, background: "#02070d",
          ...(upright ? {top: 16, left: "50%", marginLeft: -44} : {left: 14, top: "50%", marginTop: -44})}}/>
        : <div style={{position: "absolute", top: 18, left: 20, display: "flex", gap: 10}}>
          {["#ff7a6b", "#ffd37a", "#7fe3a0"].map(c => <div key={c} style={{width: 14, height: 14, borderRadius: 14, background: c}}/>)}
        </div>}
      {phone && <div style={{position: "absolute", top: 20, right: 32, width: 14, height: 14, borderRadius: 14, background: "#ff564a",
        opacity: .55 + .45 * Math.cos(now * .21)}}/>}
      <div style={{position: "relative", width: view, height: view, flexShrink: 0, display: "grid", placeItems: "center"}}>
        <Subject size={view * .74} strokeWidth={1.35} style={{filter: `drop-shadow(0 0 20px ${accent}80)`}}/>
        {phone && <svg viewBox="0 0 260 260" width={view} height={view} style={{position: "absolute"}} fill="none" stroke="#f2fbff">
          <path d="M6 54V22Q6 6 22 6H54M206 6H238Q254 6 254 22V54M254 206V238Q254 254 238 254H206M54 254H22Q6 254 6 238V206"
            strokeWidth="7" strokeLinecap="round"/>
          <path d={`M20 ${34 + 192 * sweep}H240`} stroke={accent} strokeWidth="3" opacity=".75"/>
        </svg>}
      </div>
      <div style={{width: labelWidth, display: "flex", flexDirection: "column", alignItems: "center", gap: 22}}>
        <div style={{textAlign: "center", color: "#f2f8ff", fontSize: FONT_SIZE_SECONDARY, fontWeight: 750, lineHeight: 1.12,
          minHeight: FONT_SIZE_SECONDARY * 2.24, opacity: named, transform: `translateY(${10 * (1 - named)}px)`}}>
          {demo.subject}
        </div>
        <svg viewBox="0 0 204 60" width={204} height={60} style={{opacity: demo.voice_frame === undefined ? 0 : .22 + .78 * voice}}>
          {Array.from({length: 17}, (_, i) => {
            const size = 6 + voice * Math.sin(Math.PI * i / 16) * (26 + 22 * Math.sin(now * .19 + i * .85));
            return <rect key={i} x={2 + 12 * i} y={30 - size / 2} width="7" height={size} rx="3.5" fill="currentColor"/>;
          })}
        </svg>
      </div>
    </div>
  </div>;
};
