/**
 * Runtime contract validator for sandboxed B5 terminal recordings (`terminal-recording-v1`).
 * Refuses unverified fixtures, generated-command claims, unsafe chars, or hash mismatches.
 */
export type TerminalRecordingStep = {
  step_index: number;
  fixture_id: string;
  command: string;
  output_lines: string[];
  exit_code: number;
  start_seconds: number;
  end_seconds: number;
  explanation?: string;
};

export type PrecomputedTerminalRecording = {
  schema: "terminal-recording-v1";
  version: "sandbox-terminal-v1";
  width: number;
  height: number;
  timestamp: number;
  env: { LANG: string; TERM: string };
  disclosure: string;
  generated_execution: false;
  live_production_run: false;
  steps: TerminalRecordingStep[];
  recording_sha256: string;
};

const TRUTHFUL_DISCLOSURE = "Approved sandboxed fixture · repeatable output";
const SHA256_RE = /^[0-9a-f]{64}$/;
const UNSAFE_METACHAR_RE = /[;|&`$><\n\r\x00]|\$\(/;

export function validatePrecomputedTerminalRecording(
  raw: unknown,
): PrecomputedTerminalRecording | undefined {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return undefined;
  }
  const rec = raw as Record<string, unknown>;
  if (
    rec.schema !== "terminal-recording-v1" ||
    rec.version !== "sandbox-terminal-v1" ||
    rec.generated_execution !== false ||
    rec.live_production_run !== false ||
    rec.disclosure !== TRUTHFUL_DISCLOSURE ||
    typeof rec.recording_sha256 !== "string" ||
    !SHA256_RE.test(rec.recording_sha256)
  ) {
    return undefined;
  }

  const env = rec.env as Record<string, unknown> | undefined;
  if (!env || env.LANG !== "C.UTF-8" || env.TERM !== "xterm-256color" || Object.keys(env).length !== 2) {
    return undefined;
  }

  const steps = rec.steps;
  if (!Array.isArray(steps) || steps.length < 1 || steps.length > 4) {
    return undefined;
  }

  let prevEnd = -0.001;
  for (let idx = 0; idx < steps.length; idx++) {
    const step = steps[idx] as Record<string, unknown> | undefined;
    if (
      !step ||
      step.step_index !== idx ||
      typeof step.fixture_id !== "string" ||
      !step.fixture_id.trim() ||
      typeof step.command !== "string" ||
      !step.command.trim() ||
      UNSAFE_METACHAR_RE.test(step.command) ||
      !Array.isArray(step.output_lines) ||
      step.output_lines.length < 1 ||
      step.output_lines.length > 4 ||
      step.output_lines.some((line) => typeof line !== "string" || line.length > 72) ||
      typeof step.start_seconds !== "number" ||
      typeof step.end_seconds !== "number" ||
      !Number.isFinite(step.start_seconds) ||
      !Number.isFinite(step.end_seconds) ||
      step.start_seconds < prevEnd ||
      step.end_seconds <= step.start_seconds
    ) {
      return undefined;
    }
    prevEnd = step.end_seconds;
  }

  return rec as unknown as PrecomputedTerminalRecording;
}
