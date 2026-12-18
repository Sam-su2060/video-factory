import React from "react";

export type EditorialTextSegment = {
  text: string;
  italic: boolean;
};

/**
 * Parse `==emphasis==` and single-asterisk `*emphasis*` spans into safe plain-text segments
 * without HTML injection. Unbalanced or empty markers remain literal characters.
 */
export function parseEditorialSegments(raw: string): EditorialTextSegment[] {
  const input = String(raw || "");
  if (!input.includes("==") && !input.includes("*")) {
    return input ? [{ text: input, italic: false }] : [];
  }
  const segments: EditorialTextSegment[] = [];
  const pattern = /==([^\n=]{1,80})==|\*([^\n*]{1,80})\*/g;
  let cursor = 0;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(input)) !== null) {
    const start = match.index;
    const inner = match[1] ?? match[2] ?? "";
    if (!inner.trim()) {
      continue;
    }
    if (start > cursor) {
      segments.push({ text: input.slice(cursor, start), italic: false });
    }
    segments.push({ text: inner, italic: true });
    cursor = start + match[0].length;
  }
  if (cursor < input.length) {
    segments.push({ text: input.slice(cursor), italic: false });
  }
  return segments;
}

/**
 * Strip balanced `==emphasis==` and `*emphasis*` markers to plain text while leaving
 * unbalanced or empty markers literal.
 */
export function stripEditorialMarkup(raw: string): string {
  return parseEditorialSegments(raw)
    .map((seg) => seg.text)
    .join("");
}

export type EditorialHeadlineProps = {
  text: string;
  sansFontFamily?: string;
  serifFontFamily?: string;
  accentColor?: string;
  italicColor?: string;
  motionAccent?: string;
  italicWeight?: number;
  style?: React.CSSProperties;
};

/**
 * Mixed modern sans + editorial italic serif display headline.
 * Does not import `../fonts` directly so isolated SSR contract harnesses can inject font families cleanly.
 */
export const EditorialHeadline: React.FC<EditorialHeadlineProps> = ({
  text,
  sansFontFamily = "DM Sans, sans-serif",
  serifFontFamily = "Instrument Serif, Georgia, serif",
  accentColor,
  italicColor,
  italicWeight = 400,
  motionAccent,
  style,
}) => {
  const segments = parseEditorialSegments(text);
  if (motionAccent) {
    // Preserve explicit emphasis. For plain titles, pick a short trailing phrase.
    if (segments.length === 1 && !segments[0].italic) {
      const end = text.trimEnd().match(/(?:^|\s)(\S+)$/)?.[1];
      if (end) {
        const split = text.lastIndexOf(end);
        segments.splice(0, 1, {text: text.slice(0, split), italic: false}, {text: text.slice(split), italic: true});
      }
    }
    const start = ["#f472b6", "#f59e0b"].includes(motionAccent) ? "#ffd784" : "#a2ffac";
    return <span data-editorial-headline="true" style={{fontFamily: sansFontFamily, fontWeight: 900, letterSpacing: "-0.045em", ...style}}>
      {segments.map((seg, i) => seg.italic ? (
        <span key={i} data-editorial-emphasis="true" style={{
          background: `linear-gradient(104deg, ${start}, ${motionAccent})`, backgroundClip: "text",
          WebkitBackgroundClip: "text", color: "transparent", textShadow: "none",
        }}>{seg.text}</span>
      ) : <React.Fragment key={i}>{seg.text}</React.Fragment>)}
    </span>;
  }
  const resolvedItalicColor = italicColor || accentColor || style?.color || "inherit";

  return (
    <span
      data-editorial-headline="true"
      style={{
        fontFamily: sansFontFamily,
        ...style,
      }}
    >
      {segments.map((seg, idx) =>
        seg.italic ? (
          <span
            key={idx}
            data-editorial-emphasis="true"
            style={{
              fontFamily: serifFontFamily,
              fontStyle: "italic",
              fontWeight: italicWeight,
              letterSpacing: "0em",
              color: resolvedItalicColor,
            }}
          >
            {seg.text}
          </span>
        ) : (
          <React.Fragment key={idx}>{seg.text}</React.Fragment>
        ),
      )}
    </span>
  );
};
