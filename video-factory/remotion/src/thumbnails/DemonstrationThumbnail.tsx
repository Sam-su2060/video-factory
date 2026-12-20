import React from "react";
import { Camera, CodeXml, Database, FileText, FolderOpen, LockKeyhole, Mic, Server, Terminal, Wifi } from "lucide-react";
import { AbsoluteFill } from "remotion";
import { resolveDataHeroTheme } from "./themes";
import type { ThumbnailLayoutProps } from "./types";

const subjects = {
  document: FileText, files: FolderOpen, database: Database, server: Server, terminal: Terminal,
  code: CodeXml, lock: LockKeyhole, audio: Mic, camera: Camera,
};

const Router: React.FC = () => (
  <svg viewBox="0 0 480 410" width="100%" style={{filter: "drop-shadow(0 26px 16px #020914aa)"}}>
    <defs>
      <linearGradient id="case" x2="0.3" y2="1">
        <stop stopColor="#99bdce"/><stop offset=".16" stopColor="#4e697d"/><stop offset="1" stopColor="#203344"/>
      </linearGradient>
      <linearGradient id="antenna">
        <stop stopColor="#061628"/><stop offset=".65" stopColor="#476176"/><stop offset="1" stopColor="#c8edf2"/>
      </linearGradient>
    </defs>
    {[78, 402].map(x => <g key={x} transform={`rotate(${x < 240 ? -8 : 8} ${x} 230)`}>
      <rect x={x-12} y={42} width="24" height="204" rx="12" fill="url(#antenna)" stroke="#94bacb" strokeWidth="2"/>
      <rect x={x-17} y={195} width="34" height="44" rx="7" fill="url(#antenna)"/>
    </g>)}
    <path d="M23 291H457V354Q457 375 434 375H46Q23 375 23 354Z" fill="#07111c" stroke="#678b9e" strokeWidth="3"/>
    <path d="M26 284L68 223Q74 215 88 215H392Q406 215 412 223L454 284Q465 308 437 308H43Q15 308 26 284Z"
      fill="url(#case)" stroke="#c2e1ec" strokeWidth="3"/>
    {Array.from({length: 22}, (_,i) =>
      <path key={i} d={`M${93+i*14} 244l${(i-10.5)*1.1} 35`} stroke="#071b2c" strokeWidth="6" strokeLinecap="round"/>)}
    {[66, 226, 265, 304, 343, 382].map(x =>
      <circle key={x} cx={x} cy="341" r="7" fill="currentColor" style={{filter: "drop-shadow(0 0 6px currentColor)"}}/>)}
    <Wifi x="132" y="0" width="216" height="216" strokeWidth={3} style={{filter: "drop-shadow(0 0 14px currentColor)"}}/>
  </svg>
);

// Keep whole words together and use the validated three-line title as a fallback.
const headlineLines = (heading: string[]) => {
  const words = heading.join(" ").split(" ");
  if (words.length === 1) return heading;
  const options = words.slice(1).map((_, i) => [words.slice(0, i+1).join(" "), words.slice(i+1).join(" ")]);
  const width = (lines: string[]) => Math.max(...lines.map(line => line.length));
  const best = options.sort((a,b) => width(a) - width(b))[0];
  return width(best) <= 12 ? best : heading;
};

export const DemonstrationThumbnail: React.FC<ThumbnailLayoutProps & {closeUp?: boolean}> = ({
  closeUp = false, heading, badgeText, bannerText, theme_palette, request_category, hero_data, fonts,
}) => {
  const demo = hero_data!.demonstration!;
  const theme = resolveDataHeroTheme(theme_palette, request_category, hero_data?.tone);
  const accent = theme.heroValueColor;
  const camera = demo.context === "camera";
  const Subject = demo.subject === "router" ? Router : subjects[demo.subject] ?? Camera;
  const lines = headlineLines(heading);
  return (
    <AbsoluteFill data-thumbnail-layout={closeUp ? "demo_detail" : "demonstration"} data-subject={demo.subject}
      style={{background: theme.bgGradient, fontFamily: fonts.dmSansFontFamily, color: "#fff", overflow: "hidden"}}>
      <div style={{position: "absolute", inset: 0, background: `radial-gradient(circle at ${closeUp ? 22 : 77}% 46%, ${accent}99, transparent 41%)`}}/>
      <div style={{position: "absolute", left: closeUp ? 595 : 68, width: 642, insetBlock: 54, display: "flex",
        flexDirection: "column", justifyContent: "center", alignItems: "flex-start", gap: 35}}>
        {badgeText && <div style={{fontSize: 32, fontWeight: 800, letterSpacing: 1, borderLeft: `7px solid ${accent}`, paddingLeft: 16}}>
          {badgeText}
        </div>}
        <div style={{fontWeight: 900, letterSpacing: "-0.055em", lineHeight: .94}}>
          {lines.map((line,i) => {
            const em = Array.from(line).reduce((n,c) => n + (/[MW@%]/.test(c) ? .94 : /[ I']/i.test(c) ? .34 : .69), 0);
            return <div key={i} style={{whiteSpace: "nowrap", color: i === lines.length-1 ? accent : "white",
              fontSize: Math.min(lines.length > 2 ? 115 : 162, 635/em)}}>{line}</div>;
          })}
        </div>
        {bannerText && <div style={{background: "#ffd37a", color: "#13131f", padding: "8px 22px", borderRadius: 10,
          fontSize: Math.min(51, 800/bannerText.length), fontWeight: 900, letterSpacing: "-.025em"}}>{bannerText}</div>}
      </div>
      {closeUp ? (
        <div style={{position: "absolute", left: 48, top: 101, height: 518, width: 500,
          color: accent, display: "grid", placeItems: "center"}}>
          <div style={{position: "absolute", inset: "50px 8px", borderRadius: 45, transform: "rotate(-7deg)",
            background: theme.bgBase, boxShadow: "0 25px 52px #02081399", border: "3px solid " + accent + "77"}}/>
          <div style={{position: "relative", display: "grid", placeItems: "center", width: "91%"}}>
            <Subject size={310} strokeWidth={1.6}/>
          </div>
          {camera && <div style={{position: "absolute", top: 39, left: 12, padding: 14, borderRadius: 22,
            backgroundColor: accent, color: theme.bgBase, display: "flex"}}><Camera size={52} strokeWidth={2.5}/></div>}
        </div>
      ) : !camera ? (
        <div style={{position: "absolute", right: 48, top: 100, width: 520, height: 520, color: accent,
          borderRadius: "50%", border: `2px solid ${accent}77`, boxShadow: `0 0 0 38px ${accent}16, 0 0 0 80px ${accent}0d`,
          display: "grid", placeItems: "center", background: theme.bgBase}}>
          <Subject size={284} strokeWidth={1.6}/>
        </div>
      ) : <div style={{position: "absolute", right: 69, top: 35, width: 475, height: 650, transform: "rotate(7deg)",
        padding: 6, borderRadius: 71, boxShadow: "14px 22px 0 #06101c, 28px 45px 58px #01091599",
        background: "linear-gradient(130deg,#f2ffff,#5f728d 30%,#b7e2eb 60%,#284254 90%)"}}>
        <div style={{height: "100%", border: "13px solid #060d17", boxSizing: "border-box", borderRadius: 66,
          background: `radial-gradient(ellipse at 50% 46%, ${accent}55, transparent 69%), #0b1b2b`,
          color: accent, display: "flex", alignItems: "center", justifyContent: "center"}}>
          <div style={{position: "absolute", top: 35, width: 106, height: 24, borderRadius: 24, background: "#02070f"}}/>
          <div style={{position: "absolute", top: 52, right: 59, borderRadius: "50%", width: 21, height: 21, background: "#ff564a"}}/>
          {[0,1,2,3].map(i => <div key={i} style={{position: "absolute", top: i < 2 ? 106 : 500, left: i%2 ? 379 : 46,
            width: 44, height: 44, borderTop: "6px solid white", borderLeft: "6px solid white", borderTopLeftRadius: 14,
            transform: `scale(${i%2 ? -1 : 1},${i<2 ? 1 : -1})`}}/>)}
          <Subject size={246} strokeWidth={1.6}/>
          <div style={{position: "absolute", bottom: 42, width: 130, height: 7, borderRadius: 7, background: "#c7dee7"}}/>
        </div>
      </div>}
    </AbsoluteFill>
  );
};
