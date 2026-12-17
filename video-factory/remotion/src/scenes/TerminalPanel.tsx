import React from "react";
import { stripEditorialMarkup } from "../components/EditorialHeadline";
import { InsightList } from "../components/InsightList";
import { ProgressiveFocus } from "../components/ProgressiveFocus";
import { validatePrecomputedTerminalRecording, type PrecomputedTerminalRecording } from "../terminalRecording";
import { FONT_SIZE_BODY, FONT_SIZE_SECONDARY, requireTextDensity } from "../theme/tokens";
import type { VideoTheme } from "../theme/videoThemes";
import type { VisualBeat } from "../visualBeats";

export const TerminalPanel: React.FC<{
  commands: string[];
  theme: VideoTheme;
  title: string;
  toolLabel: string;
  keyPoints: string[];
  beat?: VisualBeat;
  beats?: VisualBeat[];
  sectionStartFrame?: number;
  recording?: PrecomputedTerminalRecording;
  sansFontFamily?: string;
  monoFontFamily?: string;
}> = ({
  commands,
  theme,
  title,
  toolLabel,
  keyPoints,
  beat,
  beats,
  sectionStartFrame = 0,
  recording,
  sansFontFamily = "DM Sans, sans-serif",
  monoFontFamily = "JetBrains Mono, monospace",
}) => {
  const validatedRecording = recording ? validatePrecomputedTerminalRecording(recording) : undefined;
  const displayCommands = validatedRecording ? validatedRecording.steps.map((s) => s.command) : commands;
  const activeIndex = beat?.focal_target?.recording_step_index ?? beat?.focal_target?.command_index ?? 0;
  if (beat?.focal_target?.command_index !== undefined && beat.focal_target.command_index >= displayCommands.length) {
    throw new Error("Invalid command focus");
  }
  displayCommands.forEach((command) => requireTextDensity(command, 1480, FONT_SIZE_BODY, 2));
  if (validatedRecording) {
    validatedRecording.steps.forEach((step) =>
      step.output_lines.forEach((line) => requireTextDensity(line, 1480, FONT_SIZE_SECONDARY, 2)),
    );
  }
  const activeStep = validatedRecording ? validatedRecording.steps[Math.min(activeIndex, validatedRecording.steps.length - 1)] : undefined;

  return (
    <div
      data-terminal-mode={validatedRecording ? "approved-recording" : "static-unexecuted"}
      style={{
        width: "100%",
        maxWidth: 1600,
        borderRadius: 24,
        overflow: "hidden",
        border: `1px solid ${theme.accent}55`,
        boxShadow: `0 28px 70px rgba(0,0,0,0.6), 0 0 50px ${theme.accent}22`,
        background: "rgba(2, 6, 23, 0.88)",
      }}
    >
      <div
        style={{
          height: 64,
          borderBottom: "1px solid rgba(255,255,255,0.12)",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0 20px",
          fontSize: FONT_SIZE_SECONDARY,
          color: "#93c5fd",
          fontFamily: sansFontFamily,
          letterSpacing: 1,
          textTransform: "uppercase",
        }}
      >
        <span>{stripEditorialMarkup(title)}</span>
        <span style={{ color: validatedRecording ? "#34d399" : "#22d3ee" }}>
          {validatedRecording ? "Approved sandboxed fixture" : toolLabel}
        </span>
      </div>

      <div style={{ padding: "22px 26px 10px" }}>
        {displayCommands.map((command, i) => {
          const stepInfo = validatedRecording?.steps[i];
          const isActive = i === activeIndex;
          const isOutputErrorLine = /^(?:[A-Z][A-Za-z0-9_]*Error\b|Error\s*:|Exception\s*:|Traceback\b|Process\s+terminated|Exit\s+code\b|Fatal\s*:|\[(?:ERROR|FATAL)\])/i.test(command.trim());
          const isOutputInfoLine = !isOutputErrorLine && /^(?:Warning\s*:|\[(?:WARN|INFO|DEBUG)\]|HTTP\/\d|Status\s*[:=]|Output\s*:)/i.test(command.trim());
          const isOutputLine = isOutputErrorLine || isOutputInfoLine;
          return (
            <ProgressiveFocus key={`${command}-${i}`} active={isActive} accent={theme.accent}>
              <div
                data-terminal-command-index={i}
                data-terminal-line-kind={isOutputLine ? "output" : "command"}
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 14,
                  minHeight: 34,
                  marginBottom: 8,
                  fontFamily: monoFontFamily,
                  fontSize: FONT_SIZE_BODY,
                  lineHeight: 1.35,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
                  {isOutputLine ? (
                    <span style={{ color: isOutputErrorLine ? "#f87171" : "#fbbf24", fontWeight: 700 }}>
                      {isOutputErrorLine ? "!" : ">"}
                    </span>
                  ) : !command.startsWith("$") ? (
                    <span style={{ color: "#22c55e" }}>$</span>
                  ) : null}
                  <span
                    style={{
                      color: isOutputErrorLine ? "#fca5a5" : isOutputInfoLine ? "#fde68a" : "#e2e8f0",
                      whiteSpace: "pre-wrap",
                      overflowWrap: "anywhere",
                    }}
                  >
                    {command}
                  </span>
                </div>
                {stepInfo ? (
                  <span style={{ fontSize: FONT_SIZE_SECONDARY, color: "#94a3b8", flexShrink: 0 }}>
                    {stepInfo.start_seconds.toFixed(1)}s–{stepInfo.end_seconds.toFixed(1)}s
                  </span>
                ) : null}
              </div>
              {isActive && stepInfo ? (
                <div
                  data-terminal-output-step={stepInfo.step_index}
                  style={{
                    margin: "6px 0 12px 28px",
                    padding: "10px 16px",
                    borderRadius: 12,
                    background: "rgba(15, 23, 42, 0.9)",
                    borderLeft: `3px solid ${theme.accent}`,
                    fontFamily: monoFontFamily,
                    fontSize: FONT_SIZE_SECONDARY,
                    color: "#cbd5e1",
                    lineHeight: 1.4,
                  }}
                >
                  {stepInfo.output_lines.map((outLine, outIdx) => (
                    <div key={`${stepInfo.step_index}-${outIdx}`}>{outLine}</div>
                  ))}
                </div>
              ) : null}
            </ProgressiveFocus>
          );
        })}
      </div>
      <div
        data-terminal-disclosure
        style={{ padding: "4px 26px 8px", fontSize: FONT_SIZE_SECONDARY, color: "#cbd5e1" }}
      >
        {validatedRecording
          ? `${validatedRecording.disclosure}${activeStep ? ` · exit=${activeStep.exit_code}` : ""}`
          : "Static command snippet · not executed"}
      </div>
      <div style={{ padding: "8px 26px 24px" }}>
        <InsightList points={keyPoints} theme={theme} compact activeIndex={beat?.focal_target?.key_point_index} beats={beats} sectionStartFrame={sectionStartFrame} />
      </div>
    </div>
  );
};
