import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import type { ThumbnailLayoutProps } from "./types";

const HEX = /^#[0-9a-f]{6}$/i;
const SHADOW = "0 3px 4px rgba(0,0,0,.55), 0 10px 34px rgba(0,0,0,.55)";

// Break the headline where it can be set largest. Width is estimated from bold
// capitals, so a line may end slightly early but never runs past its column.
export const fitHeadline = (text: string, width: number, height: number, maxSize: number, maxLines = 3) => {
  const words = text.split(" ").filter(Boolean);
  let best = { lines: [text], size: 0 };
  const visit = (start: number, lines: string[]) => {
    if (start === words.length) {
      const longest = Math.max(...lines.map(line => line.length));
      const size = Math.floor(Math.min(maxSize, width / (longest * 0.6), height / (lines.length * 1.02)));
      if (size > best.size) best = { lines, size };
      return;
    }
    if (lines.length === maxLines) return;
    for (let end = start + 1; end <= words.length; end++) visit(end, [...lines, words.slice(start, end).join(" ")]);
  };
  visit(0, []);
  return best;
};

const Headline: React.FC<{ text: string; width: number; height: number; maxSize: number; accent: string; maxLines?: number; center?: boolean }> =
  ({ text, width, height, maxSize, accent, maxLines, center }) => {
    const { lines, size } = fitHeadline(text.toUpperCase(), width, height, maxSize, maxLines);
    return <div data-headline-size={size} style={{ fontSize: size, lineHeight: 1.02, fontWeight: 900, letterSpacing: "-0.035em",
      textShadow: SHADOW, textAlign: center ? "center" : "left", whiteSpace: "nowrap" }}>
      {lines.map((line, i) => <div key={i} style={{ color: i === lines.length - 1 ? accent : "#fff" }}>{line}</div>)}
    </div>;
  };

// Full-bleed picture with a few very large words. Anything smaller than about
// 40 px disappears in a YouTube list, so the subtitle is left to the video title.
export const PictureThumbnail: React.FC<ThumbnailLayoutProps & {
  title: string; layout: string; artStyle: { name?: string; scrim?: string; accent?: string }; frame: string;
}> = ({ title, layout, artStyle, frame, bgAsset, bannerText, badgeText, vsLeft, vsRight, palette, fonts }) => {
  const scrim = HEX.test(artStyle.scrim ?? "") ? artStyle.scrim! : "#05070d";
  const accent = HEX.test(artStyle.accent ?? "") ? artStyle.accent! : "#ffd23f";
  const versus = layout === "split_vs";
  const low = layout === "bold_banner";
  const banner = bannerText ? <div style={{ display: "inline-block", padding: "8px 22px", borderRadius: 10, background: accent,
    color: "#0b0d12", fontSize: 44, lineHeight: "54px", fontWeight: 900, letterSpacing: "-0.01em",
    boxShadow: "0 10px 26px rgba(0,0,0,.45)" }}>{bannerText}</div> : null;
  const shade = versus
    ? "linear-gradient(180deg, rgba(0,0,0,.62) 0%, rgba(0,0,0,.28) 24%, transparent 40%, transparent 62%, rgba(0,0,0,.6) 100%)"
    : low ? `linear-gradient(0deg, ${scrim} 0%, ${scrim}e6 26%, ${scrim}80 46%, ${scrim}00 66%)`
      : `linear-gradient(90deg, ${scrim}f2 0%, ${scrim}d9 34%, ${scrim}73 50%, ${scrim}00 66%)`;
  return <AbsoluteFill data-topic-thumbnail="picture-v1" data-thumbnail-layout={layout} data-art-style={artStyle.name}
    style={{ backgroundColor: scrim, color: "#fff", fontFamily: fonts.dmSansFontFamily, overflow: "hidden" }}>
    <Img src={staticFile(bgAsset)} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover" }}/>
    <div style={{ position: "absolute", inset: 0, background: shade }}/>
    {versus ? <>
      <div style={{ position: "absolute", top: 36, left: 40, right: 40, display: "flex", justifyContent: "center" }}>
        <Headline text={title} width={1180} height={130} maxSize={118} maxLines={1} accent="#fff" center/>
      </div>
      {[vsLeft, vsRight].map((label, i) => <div key={i} style={{ position: "absolute", bottom: 40, width: 600, height: 150,
        left: i * 640 + 20, display: "flex", alignItems: "flex-end", justifyContent: "center" }}>
        <Headline text={label} width={560} height={150} maxSize={108} maxLines={2} accent="#fff" center/>
      </div>)}
      <div style={{ position: "absolute", top: 180, bottom: 0, left: 636, width: 8, background: "#fff" }}/>
      <div style={{ position: "absolute", top: 310, left: 560, width: 160, height: 160, borderRadius: "50%", background: "#fff",
        color: "#0b0d12", display: "grid", placeItems: "center", fontSize: 78, fontWeight: 900, letterSpacing: "-0.04em",
        boxShadow: "0 12px 34px rgba(0,0,0,.5)" }}>VS</div>
    </> : low ? <div data-thumbnail-zone="lower-copy" style={{ position: "absolute", left: 52, right: 52, bottom: 46 }}>
      {banner ? <div style={{ marginBottom: 18 }}>{banner}</div> : null}
      {/* YouTube prints the running time over the bottom right corner. */}
      <Headline text={title} width={1060} height={270} maxSize={156} maxLines={2} accent={accent}/>
    </div> : <div data-thumbnail-zone="left-copy" style={{ position: "absolute", left: 52, top: 40, bottom: 40, width: 680,
      display: "flex", flexDirection: "column", justifyContent: "center", alignItems: "flex-start", gap: 26 }}>
      <Headline text={title} width={660} height={460} maxSize={176} accent={accent}/>
      {banner}
    </div>}
    {badgeText && !versus ? <div style={{ position: "absolute", top: 30, right: 36, fontSize: 24, fontWeight: 800,
      textShadow: SHADOW, opacity: .92 }}>{badgeText}</div> : null}
    {frame ? <div data-thumbnail-frame={frame} style={{ position: "absolute", inset: 12, borderRadius: 22,
      border: `4px solid ${palette.border}` }}/> : null}
  </AbsoluteFill>;
};
