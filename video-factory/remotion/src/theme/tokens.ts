// 1920x1080 design pixels. Export scale does not change these reading floors.
export const CANVAS = { width: 1920, height: 1080 } as const;
export const FONT_SIZE_BODY = 36;
export const FONT_SIZE_SECONDARY = 28;
export const FONT_SIZE_HEADING = 52;
export const FONT_SIZE_STAT = 96;
export const SAFE_FRAME = { width: 1728, height: 800 } as const;
export const PRIMARY_VISUAL = { width: 1600, height: 720 } as const;
export const LINE_BUDGETS = { heading: 2, body: 8, code: 10, quote: 6, attribution: 2 } as const;

export const validateTextDensity = (text: string, width: number, fontSize: number, maxLines: number) => {
  if (![width, fontSize, maxLines].every(Number.isFinite) || width <= 0 || fontSize < FONT_SIZE_SECONDARY || maxLines < 1) {
    throw new Error("Invalid text density budget");
  }
  // Conservative planning estimate, not browser measurement/OCR certification.
  const columns = Math.max(1, Math.floor(width / (fontSize * .64)));
  const estimatedLines = text.split("\n").reduce((sum, line) => sum + Math.max(1, Math.ceil(
    Array.from(line).reduce((n, char) => n + (char === "\t" ? 4 : char.codePointAt(0)! > 0x2fff ? 1.6 : 1), 0) / columns,
  )), 0);
  return { status: estimatedLines <= maxLines ? "pass" : "fail", estimatedLines, maxLines, columns } as const;
};

export const requireTextDensity = (text: string, width: number, fontSize: number, maxLines: number) => {
  if (validateTextDensity(text, width, fontSize, maxLines).status === "fail") {
    throw new Error("Text exceeds the phone-reading density budget; refit content, do not shrink type");
  }
};

// Exact source lines remain unchanged. A page/focus window is explicit, not an ellipsis cutoff.
export const lineWindow = (text: string, focusLine: number, rows = 8) => {
  const lines = text.split("\n");
  const focus = Math.max(0, Math.min(lines.length - 1, Math.trunc(focusLine)));
  const cost = (line: string) => validateTextDensity(line, 1430, FONT_SIZE_BODY, LINE_BUDGETS.code).estimatedLines;
  let start = Math.max(0, Math.min(Math.max(0, lines.length - rows), focus - 2));
  while (start < focus && lines.slice(start, focus + 1).reduce((sum, line) => sum + cost(line), 0) > LINE_BUDGETS.code) start++;
  let end = start, used = 0;
  while (end < lines.length && end - start < rows && used + cost(lines[end]) <= LINE_BUDGETS.code) used += cost(lines[end++]);
  end = Math.max(start + 1, end);
  return { start, end, total: lines.length, lines: lines.slice(start, end) };
};
