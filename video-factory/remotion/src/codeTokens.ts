export type ShikiToken = {
  c: string;
  color?: string;
  fs?: number;
};

export type PrecomputedCodeTokens = {
  schema_version: number;
  engine: string;
  theme?: string;
  language?: string;
  source_sha256?: string;
  lines: ShikiToken[][];
};

const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/;

/**
 * Validate precomputed Shiki tokens against exact source lines and safe styles.
 * Returns normalized rows if and only if reconstruction matches source verbatim;
 * otherwise returns null so the caller falls back cleanly to plain rendering.
 */
export function validatePrecomputedCodeTokens(
  artifact: PrecomputedCodeTokens | undefined,
  expectedCode: string,
): { language: string; lines: Array<Array<{ c: string; color: string; bold: boolean; italic: boolean }>> } | null {
  if (!artifact || typeof artifact !== "object") return null;
  if (artifact.schema_version !== 1 || artifact.engine !== "shiki" || !Array.isArray(artifact.lines)) {
    return null;
  }
  const sourceLines = expectedCode.split("\n");
  if (artifact.lines.length !== sourceLines.length) {
    return null;
  }
  const outLines: Array<Array<{ c: string; color: string; bold: boolean; italic: boolean }>> = [];
  for (let i = 0; i < sourceLines.length; i++) {
    const rawRow = artifact.lines[i];
    if (!Array.isArray(rawRow)) return null;
    let reconstructedLine = "";
    const rowOut: Array<{ c: string; color: string; bold: boolean; italic: boolean }> = [];
    for (const tok of rawRow) {
      if (!tok || typeof tok.c !== "string") return null;
      const color = typeof tok.color === "string" && HEX_COLOR_RE.test(tok.color) ? tok.color : "#E6EDF3";
      const fs = typeof tok.fs === "number" && Number.isInteger(tok.fs) && tok.fs >= 0 && tok.fs <= 7 ? tok.fs : 0;
      reconstructedLine += tok.c;
      rowOut.push({
        c: tok.c,
        color,
        bold: Boolean(fs & 2),
        italic: Boolean(fs & 1),
      });
    }
    if (reconstructedLine !== sourceLines[i]) {
      return null;
    }
    outLines.push(rowOut);
  }
  const lang = typeof artifact.language === "string" && artifact.language.trim() ? artifact.language.trim().toUpperCase() : "CODE";
  return { language: lang, lines: outLines };
}
