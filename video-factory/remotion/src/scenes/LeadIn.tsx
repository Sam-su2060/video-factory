import React from "react";
import { useCurrentFrame } from "remotion";
import { narrationColors, spokenObjects } from "../narrationSymbols";
import type { VisualBeat } from "../visualBeats";

const ease = (age: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, age / 12)), 3);

/** Local frame at which a word is spoken, measured from the beats' own word ranges. */
export const wordFrame = (index: number, beats: VisualBeat[] | undefined, sectionStartFrame: number) => {
  const beat = beats?.find(b => index >= (b.word_start_index ?? Infinity) && index <= (b.word_end_index ?? -1));
  if (!beat) return 0;
  const first = beat.word_start_index!;
  return Math.round(beat.start_frame - sectionStartFrame +
    (beat.end_frame - beat.start_frame) * (index - first) / (beat.word_end_index! - first + 1));
};

/** What the narrator talks about before a panel has anything to show, or undefined when nothing fits. */
export const leadIn = (narration: string, beats: VisualBeat[] | undefined, sectionStartFrame: number, until: number) => {
  if (until < 60) return undefined;
  const words = narration.trim().split(/\s+/);
  const said = words.filter((_, i) => wordFrame(i, beats, sectionStartFrame) < until - 20);
  const objects = spokenObjects(said).slice(0, 3)
    .map((o, i) => ({ ...o, frame: i ? wordFrame(o.index, beats, sectionStartFrame) : 0 }));
  const sentence = said.join(" ").match(/^[^.!?]{8,96}[.!?]/)?.[0].replace(/(\w)-(?=\w)/g, "$1\u2011") ?? "";
  return objects.length ? { objects, sentence } : undefined;
};

// Large pictures of the things being named, arriving as they are named.
// The portrait frame already carries a headline and captions, so it shows the pictures alone.
export const LeadIn: React.FC<{ lead: NonNullable<ReturnType<typeof leadIn>>; until: number; compact?: boolean; shape?: string }> = ({ lead, until, compact = false, shape = "dial" }) => {
  const frame = useCurrentFrame();
  const shown = lead.objects.filter(o => frame >= o.frame);
  const size = (compact ? [0, 520, 390, 360] : [0, 420, 370, 330])[lead.objects.length];
  return <div data-scene="spoken-lead-in" data-revealed="true" style={{ width: compact ? "100%" : 1600, display: "flex", flexDirection: "column",
    alignItems: "center", gap: 64, opacity: Math.min(1, (until - frame) / 8) }}>
    <div style={{ display: "flex", justifyContent: "center", flexWrap: compact ? "wrap" : "nowrap", gap: compact ? 48 : 90, minHeight: size }}>
      {shown.map(({ Icon, word, frame: at }, i) => {
        const p = at ? ease(frame - at) : 1;
        const color = narrationColors[i];
        return <div key={word} data-spoken-object={word} style={{ width: size, height: size, borderRadius: ["viewfinder", "diamond"].includes(shape) ? "24%" : "50%", display: "grid",
          placeItems: "center", color, border: `4px solid ${color}b0`, boxSizing: "border-box", opacity: p,
          transform: `scale(${(.82 + .18 * p) * (1 + .012 * Math.sin(frame * .07 + i))})`,
          background: `radial-gradient(circle, ${color}33, ${color}0a)`, boxShadow: `0 0 90px ${color}2e` }}>
          <Icon size={size * .52} strokeWidth={1.35}/>
        </div>;
      })}
    </div>
    {lead.sentence && !compact ? <div style={{ fontSize: 58, lineHeight: 1.18, fontWeight: 750, letterSpacing: -1.2, color: "#f1f5f9",
      textAlign: "center", maxWidth: 1440, textWrap: "balance" }}>{lead.sentence}</div> : null}
  </div>;
};
