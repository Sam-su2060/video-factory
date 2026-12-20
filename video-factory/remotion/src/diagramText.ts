import cardGlyphWidths from "./fonts/dm-sans-bold-widths.json";
import { FONT_SIZE_BODY } from "./theme/tokens";

// Keep these in step with scripts/precompute-elk-layout.mjs, which sizes the cards.
// A different estimate here silently discards a good layout.
const CARD_PADDING_X = 44; // Real padding is 40. The rest absorbs browser rounding.
const CARD_CHROME_Y = 72; // Vertical padding plus the role row above the name.
const CARD_LINE_HEIGHT = 1.12;

// Measured em widths of DM Sans 700, including the cards' letter spacing.
const cardWordWidth = (word: string): number => Array.from(word).reduce(
  (width, ch) => width + ((cardGlyphWidths as Record<string, number>)[ch] ?? 1.05) * FONT_SIZE_BODY, 0);

/** Lines after wrapping as the browser does. Infinity when one word is wider than the card. */
export const wrappedCardLines = (label: string, cardWidth: number): number => {
  const inner = cardWidth - CARD_PADDING_X;
  const space = cardWordWidth(" ");
  let lines = 1;
  let used = 0;
  for (const word of label.trim().split(/\s+/)) {
    // The browser may also break after a hyphen.
    word.split(/(?<=-)/).forEach((part, index) => {
      const gap = used && index === 0 ? space : 0;
      const width = cardWordWidth(part);
      if (width > inner) lines = Infinity;
      if (used && used + gap + width > inner) {
        lines += 1;
        used = width;
      } else {
        used += gap + width;
      }
    });
  }
  return lines;
};

export const diagramCardFits = (label: string, width: number, height: number): boolean =>
  CARD_CHROME_Y + wrappedCardLines(label, width) * FONT_SIZE_BODY * CARD_LINE_HEIGHT <= height;
