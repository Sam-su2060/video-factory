#!/usr/bin/env node
/**
 * Precompute Shiki syntax tokens once per job before Remotion bundles/renders.
 * Never fetches grammars over network; resolves local node_modules/shiki only.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import { createHighlighter } from "shiki";

const THEME = "github-dark-default";
const ALLOWED_LANGS = new Set([
  "hcl",
  "terraform",
  "yaml",
  "bash",
  "python",
  "typescript",
  "json",
  "sql",
  "toml",
  "dockerfile",
  "go",
  "rust",
  "text",
]);
const BUNDLED_LANGS = [
  "hcl",
  "yaml",
  "bash",
  "python",
  "typescript",
  "json",
  "sql",
  "toml",
  "dockerfile",
  "go",
  "rust",
];
const HEX_RE = /^#[0-9a-fA-F]{6}$/;

function detectLanguage(code, explicitLang) {
  const hint = typeof explicitLang === "string" ? explicitLang.trim().toLowerCase() : "";
  if (hint === "terraform" || hint === "tf") return "hcl";
  if (hint && hint !== "auto" && ALLOWED_LANGS.has(hint)) return hint;
  const lower = String(code || "").toLowerCase();
  if (
    lower.includes("apiversion:") ||
    lower.includes("kind:") ||
    lower.includes("metadata:") ||
    lower.includes("spec:")
  ) {
    return "yaml";
  }
  if (/\b(?:resource|provider|variable|terraform|locals|module|output|data)\s+["{]/.test(lower)) {
    return "hcl";
  }
  if (lower.includes('{"') || (lower.includes("{") && lower.includes('":') && lower.includes("}"))) {
    return "json";
  }
  if (lower.includes("select ") || lower.includes("create table") || lower.includes("insert into")) {
    return "sql";
  }
  if (/^\s*\[[^\]]+\]\s*$/m.test(code) && lower.includes("=")) return "toml";
  if (/\bfrom\s+\S+/i.test(lower) && /\brun\b|\bcopy\b/i.test(lower)) return "dockerfile";
  if (lower.includes("def ") || (lower.includes("import ") && lower.includes("from "))) return "python";
  if (lower.includes("function") || lower.includes("const ") || lower.includes("=>")) return "typescript";
  if (lower.includes("func ") && lower.includes("package ")) return "go";
  if (lower.includes("fn ") && lower.includes("let ")) return "rust";
  if (lower.includes("echo ") || lower.includes("npm ") || code.trimStart().startsWith("#!/")) return "bash";
  if (/^\s*[a-zA-Z0-9_-]+:\s*(?:#.*)?$/m.test(code) && !code.includes(";") && !code.trimStart().startsWith("{")) return "yaml";
  return "text";
}

function normalizeColor(color) {
  if (typeof color !== "string") return "#E6EDF3";
  const trimmed = color.trim();
  if (/^#[0-9a-fA-F]{8}$/.test(trimmed)) return trimmed.slice(0, 7).toUpperCase();
  if (HEX_RE.test(trimmed)) return trimmed.toUpperCase();
  return "#E6EDF3";
}

async function main() {
  const rawInput = fs.readFileSync(0, "utf8");
  if (Buffer.byteLength(rawInput, "utf8") > 512 * 1024) {
    throw new Error("shiki_input_too_large");
  }
  const payload = JSON.parse(rawInput);
  const items = Array.isArray(payload?.items) ? payload.items : [];
  if (items.length === 0) {
    process.stdout.write(JSON.stringify({ schema_version: 1, engine: "shiki", theme: THEME, results: [] }));
    return;
  }

  const highlighter = await createHighlighter({
    themes: [THEME],
    langs: BUNDLED_LANGS,
  });

  const results = items.map((item) => {
    const code = typeof item?.code === "string" ? item.code : "";
    const lang = detectLanguage(code, item?.language);
    const sourceLines = code.split("\n");
    const tokenized = highlighter.codeToTokens(code, { lang, theme: THEME });
    const lines = tokenized.tokens.map((lineTokens) =>
      lineTokens.map((tok) => ({
        c: String(tok.content ?? ""),
        color: normalizeColor(tok.color),
        fs: Number.isInteger(tok.fontStyle) && tok.fontStyle >= 0 && tok.fontStyle <= 7 ? tok.fontStyle : 0,
      }))
    );
    const reconstructed = lines.map((row) => row.map((t) => t.c).join("")).join("\n");
    if (lines.length !== sourceLines.length || reconstructed !== code) {
      throw new Error(`shiki_reconstruction_mismatch:${item?.id || "unknown"}`);
    }
    return {
      id: item?.id ?? "",
      field: item?.field ?? "code",
      schema_version: 1,
      engine: "shiki",
      theme: THEME,
      language: lang === "hcl" ? "hcl" : lang,
      source_sha256: crypto.createHash("sha256").update(code, "utf8").digest("hex"),
      lines,
    };
  });

  highlighter.dispose();
  process.stdout.write(JSON.stringify({ schema_version: 1, engine: "shiki", theme: THEME, results }));
}

main().catch((err) => {
  process.stderr.write(String(err?.message || err || "shiki_precompute_failed") + "\n");
  process.exit(1);
});
