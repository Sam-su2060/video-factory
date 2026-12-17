export const toPascalCase = (str: string): string => {
  if (!str) return "Zap";
  return str
    .split("-")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
    .join("");
};

const STOP_WORDS = new Set([
  "the",
  "and",
  "that",
  "with",
  "this",
  "from",
  "into",
  "about",
  "your",
  "their",
  "there",
  "when",
  "where",
  "which",
  "while",
  "through",
  "using",
  "used",
  "will",
  "could",
  "should",
  "have",
  "has",
  "been",
  "more",
  "than",
  "also",
  "just",
  "over",
  "under",
  "then",
  "they",
  "them",
  "what",
  "how",
]);

const pickKeywords = (text: string, maxCount: number): string[] => {
  const words = text
    .toLowerCase()
    .replace(/[^a-z0-9\s-]+/g, " ")
    .split(/\s+/)
    .filter((word) => word.length >= 4 && !STOP_WORDS.has(word));

  const unique: string[] = [];
  for (const word of words) {
    if (!unique.includes(word)) {
      unique.push(word);
    }
    if (unique.length >= maxCount) {
      break;
    }
  }
  return unique;
};

const prettifyKeyword = (value: string): string => {
  return value
    .split("-")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
};

export const buildKeyPoints = (section: { section_title: string; text: string; key_points?: string[] }): string[] => {
  if (Array.isArray(section.key_points) && section.key_points.length > 0) {
    return section.key_points.slice(0, 4);
  }

  const keywords = pickKeywords(`${section.section_title} ${section.text}`, 4).map(prettifyKeyword);
  if (keywords.length > 0) {
    return keywords;
  }

  return [section.section_title];
};

export const isYamlLikeCode = (code: string): boolean => {
  if (!code) {
    return false;
  }
  const lowered = code.toLowerCase();
  return (
    lowered.includes("apiversion:") ||
    lowered.includes("kind:") ||
    lowered.includes("metadata:") ||
    lowered.includes("spec:")
  );
};

const looksLikeTerminalCommand = (line: string): boolean => {
  return /^(\$\s*)?(kubectl|docker|podman|git|npm|pnpm|yarn|python|pip|pip3|psql|mysql|sqlite3|curl|terraform|ansible|aws|gcloud|az|make|go|cargo|mvn|gradle|node|deno|helm)\b/i.test(
    line.trim()
  );
};

export const hasTerminalSyntax = (text: string): boolean => {
  return text
    .split("\n")
    .map((line) => line.trim())
    .some((line) => looksLikeTerminalCommand(line));
};

const extractInlineCommands = (text: string): string[] => {
  const tools = new Set([
    "kubectl",
    "docker",
    "podman",
    "git",
    "npm",
    "pnpm",
    "yarn",
    "python",
    "pip",
    "pip3",
    "psql",
    "mysql",
    "sqlite3",
    "curl",
    "terraform",
    "ansible",
    "aws",
    "gcloud",
    "az",
    "make",
    "go",
    "cargo",
    "mvn",
    "gradle",
    "node",
    "deno",
    "helm",
  ]);
  const stopWords = new Set([
    "to",
    "and",
    "or",
    "with",
    "for",
    "from",
    "into",
    "on",
    "in",
    "the",
    "a",
    "an",
    "then",
    "while",
  ]);
  const normalizeCandidate = (candidate: string): string => {
    const parts = candidate.trim().split(/\s+/);
    if (parts.length < 2) {
      return "";
    }
    const out: string[] = [parts[0]];
    for (const raw of parts.slice(1)) {
      const token = raw.replace(/[.,;:!?]+$/, "");
      const lowered = token.toLowerCase();
      if (!token) {
        continue;
      }
      if (stopWords.has(lowered)) {
        break;
      }
      if (tools.has(lowered) && out.length > 1) {
        break;
      }
      out.push(token);
      if (out.length >= 6) {
        break;
      }
    }
    return out.length >= 2 ? out.join(" ") : "";
  };

  const normalized = text.replace(/["'“”‘’]/g, " ");
  const regex = /\b(kubectl|docker|podman|git|npm|pnpm|yarn|python|pip|pip3|psql|mysql|sqlite3|curl|terraform|ansible|aws|gcloud|az|make|go|cargo|mvn|gradle|node|deno|helm)\b(?:\s+[a-z0-9_./:=@%+-]+){1,7}/gi;
  const seen = new Set<string>();
  const out: string[] = [];

  let m: RegExpExecArray | null = regex.exec(normalized);
  while (m) {
    const cmd = normalizeCandidate(m[0]);
    if (cmd && !seen.has(cmd)) {
      seen.add(cmd);
      out.push(cmd);
    }
    if (out.length >= 6) {
      break;
    }
    m = regex.exec(normalized);
  }

  return out;
};

export const extractTerminalCommands = (section: { command_list?: string[]; code?: string; text: string }): string[] => {
  const fromPlan = (section.command_list || [])
    .map((line) => String(line).trim())
    .filter((line) => line.length > 0)
    .slice(0, 6);
  if (fromPlan.length > 0) {
    return fromPlan;
  }

  const text = `${section.code || ""}\n${section.text}`;
  const fromText = text
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => looksLikeTerminalCommand(line))
    .map((line) => line.replace(/^\$\s*/, ""));

  if (fromText.length > 0) {
    return fromText.slice(0, 6);
  }

  const inlineCommands = extractInlineCommands(text);
  if (inlineCommands.length > 0) {
    return inlineCommands;
  }

  return [];
};

export const detectToolLabel = (commands: string[]): string => {
  if (commands.length === 0) {
    return "cli";
  }
  const first = commands[0].replace(/^\$\s*/, "").split(/\s+/)[0].trim().toLowerCase();
  return first || "cli";
};
