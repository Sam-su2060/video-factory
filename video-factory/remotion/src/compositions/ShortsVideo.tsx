import { ExplainerBackdrop } from "../components/ExplainerBackdrop";
import { conceptContinuity, conceptShapes, NarratedConcept, type MeterShape } from "../scenes/NarratedConcept";
import { LeadIn, leadIn } from "../scenes/LeadIn";
import { OpeningPicture, openingFrames } from "../scenes/OpeningPicture";
import { narrationColors, thingSymbol } from "../narrationSymbols";
import { CableDemo } from "../scenes/CableDemo";
import { dmSansFontFamily, jetBrainsFontFamily, editorialSerifFontFamily } from "../fonts";
import { EditorialHeadline, stripEditorialMarkup } from "../components/EditorialHeadline";
import { activeCaptionCue, type CaptionCue } from "../components/CaptionBar";
import { CameraFrame } from "../components/CameraFrame";
import { PortraitFlow, PortraitNetwork, portraitFlow } from "../scenes/PortraitFlow";
import { BenchmarkChart } from "../scenes/BenchmarkChart";
import { LeaderboardPanel } from "../scenes/LeaderboardPanel";
import { MetricScorecard } from "../scenes/MetricScorecard";
import { KineticStatContrast } from "../scenes/KineticStatContrast";
import { QuoteReactionWall } from "../scenes/QuoteReactionWall";
import { ScoreboardTracker } from "../scenes/ScoreboardTracker";
import { VisualMetaphorCard } from "../scenes/VisualMetaphorCard";
import { ChapterStinger } from "../scenes/ChapterStinger";
import {
  FONT_SIZE_BODY,
  FONT_SIZE_SECONDARY,
  requireTextDensity,
} from "../theme/tokens";
import {
  activeVisualBeat, narratedFocus, computeProgressiveReveal,
  resolveRenderTiming,
  validateVisualBeats,
  validateVisualEvidence,
} from "../visualBeats";
import { onCue, rowOpacity } from "../waitingRow";
import {
  getAgentSkillsDurationInFrames,
  getTheme,
  isLightCardTheme,
  normalizeSections,
  type AgentSkillsVideoProps,
  type AgentVideoSection,
  type VideoTheme,
} from "./AgentSkillsVideo";
import React from "react";
import {
  AbsoluteFill,
  Audio,
  interpolate,
  Sequence,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export { getTheme, conceptContinuity, narratedFocus };

export type ShortsVideoProps = AgentSkillsVideoProps & {
  aspect_ratio?: "9:16";
};

const SHORTS_CANVAS_WIDTH = 1080;
const SHORTS_SAFE_LEFT = 56;
const SHORTS_SAFE_RIGHT = 136;
const SHORTS_SAFE_TOP = 112;
const SHORTS_SAFE_BOTTOM = 350;
export const SHORTS_SAFE_FRAME = {
  width: SHORTS_CANVAS_WIDTH - SHORTS_SAFE_LEFT - SHORTS_SAFE_RIGHT,
  height: 960,
} as const;
// Sized so even at max CameraFrame scale (1.04x), 852 * 1.04 = 886.1 <= 888 and 920 * 1.04 = 956.8 <= 960.
export const SHORTS_PRIMARY_VISUAL = {
  width: 852,
  height: 920,
} as const;

const serifFontFamilyFallback = editorialSerifFontFamily || "Instrument Serif, Georgia, serif";

const toAudioSrc = (audioPath: string): string => {
  if (!audioPath) {
    return "";
  }
  if (audioPath.startsWith("http://") || audioPath.startsWith("https://")) {
    return audioPath;
  }
  return staticFile(audioPath.replace(/^\/+/, ""));
};

export const getShortsDurationInFrames = (
  sections: AgentVideoSection[] = [],
  claimCatalog: ShortsVideoProps["claim_catalog"] = [],
  claimSchemaVersion?: 1,
  timing?: ShortsVideoProps["render_timing"],
): number => getAgentSkillsDurationInFrames(sections, claimCatalog, claimSchemaVersion, timing);

const ShortsBackground: React.FC<{ theme: VideoTheme }> = ({ theme }) => {
  if (!isLightCardTheme(theme)) return <ExplainerBackdrop theme={theme} />;
  const mode = theme.surfaceMode || "dark";
  const background =
    mode === "cobalt_studio"
      ? `linear-gradient(160deg, ${theme.bg1} 0%, ${theme.bg2} 100%)`
      : `radial-gradient(circle at 22% 14%, ${theme.accent}24 0%, transparent 48%), linear-gradient(180deg, ${theme.bg1} 0%, ${theme.bg2} 100%)`;
  return (
    <AbsoluteFill
      data-palette-surface={mode}
      style={{ background }}
    />
  );
};

const ShortsKaraokeCaptions: React.FC<{
  enabled?: boolean;
  cues?: CaptionCue[];
  timingMode?: string;
  accent: string;
  sectionText?: string;
  sectionStartSeconds?: number;
  sectionDurationSeconds?: number;
}> = ({
  enabled = true,
  cues,
  timingMode = "estimated",
  accent,
  sectionText = "",
  sectionStartSeconds = 0,
  sectionDurationSeconds = 10,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (!enabled) {
    return null;
  }

  const currentSeconds = frame / Math.max(1, fps);
  const hasExplicitCues = Array.isArray(cues) && cues.length > 0;
  const activeCue = activeCaptionCue(cues, currentSeconds);

  let phraseText = activeCue?.text?.trim() || "";
  let cueStart = activeCue?.start_seconds ?? 0;
  let cueEnd = activeCue?.end_seconds ?? Math.max(1, sectionDurationSeconds);
  let resolvedMode = (activeCue?.timing || timingMode || "estimated").trim().toLowerCase();

  if (!phraseText && !hasExplicitCues && sectionText.trim()) {
    const words = sectionText.trim().split(/\s+/).filter(Boolean);
    const chunkSize = 5;
    const chunks: string[] = [];
    for (let i = 0; i < words.length; i += chunkSize) {
      chunks.push(words.slice(i, i + chunkSize).join(" "));
    }
    const totalSec = Math.max(1, sectionDurationSeconds);
    const localSec = Math.max(0, currentSeconds - sectionStartSeconds);
    const chunkIdx = Math.min(
      chunks.length - 1,
      Math.max(0, Math.floor((localSec / totalSec) * chunks.length)),
    );
    phraseText = chunks[chunkIdx] || "";
    cueStart = sectionStartSeconds + (chunkIdx / Math.max(1, chunks.length)) * totalSec;
    cueEnd = sectionStartSeconds + ((chunkIdx + 1) / Math.max(1, chunks.length)) * totalSec;
    resolvedMode = "estimated";
  }

  if (!phraseText) {
    return null;
  }

  const cueWords = phraseText.split(/\s+/).filter(Boolean);
  const span = Math.max(0.1, cueEnd - cueStart);
  const progress = Math.max(0, Math.min(0.9999, (currentSeconds - cueStart) / span));
  const onsets = activeCue?.word_starts;
  const activeWordIdx = onsets && onsets.length === cueWords.length
    ? Math.max(0, onsets.filter(t => t <= currentSeconds).length - 1)
    : Math.min(cueWords.length - 1, Math.floor(progress * cueWords.length));

  return (
    <div
      data-shorts-captions="true"
      data-caption-timing-mode={resolvedMode}
      style={{
        position: "absolute",
        left: SHORTS_SAFE_LEFT,
        right: SHORTS_SAFE_RIGHT,
        bottom: SHORTS_SAFE_BOTTOM,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 10,
        zIndex: 120,
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          padding: "16px 24px",
          borderRadius: 20,
          background: "rgba(9, 13, 22, 0.90)",
          border: `1.5px solid ${accent}66`,
          boxShadow: "0 16px 40px rgba(0, 0, 0, 0.55)",
          textAlign: "center",
          fontFamily: dmSansFontFamily,
          fontSize: 40,
          fontWeight: 800,
          lineHeight: 1.25,
          letterSpacing: -0.5,
          color: "#f8fafc",
        }}
      >
        {cueWords.map((word, idx) => {
          const isActive = idx === activeWordIdx;
          return (
            <React.Fragment key={`${word}-${idx}`}>
              {idx > 0 ? " " : ""}
              <span
                data-caption-active-word={isActive ? "true" : "false"}
                style={
                  isActive
                    ? {
                        color: accent === "#2563eb" ? "#fde047" : accent,
                        textShadow: `0 0 20px ${accent}55`,
                      }
                    : undefined
                }
              >
                {word}
              </span>
            </React.Fragment>
          );
        })}
      </div>
      {resolvedMode === "word_aligned" ? null : <div
        data-caption-disclosure="true"
        style={{
          padding: "3px 12px",
          borderRadius: 999,
          background: "rgba(9, 13, 22, 0.78)",
          fontFamily: dmSansFontFamily,
          fontSize: 18,
          fontWeight: 600,
          color: "#cbd5e1",
        }}
      >
        Estimated captions
      </div>}
    </div>
  );
};

export const ShortsSectionVisual: React.FC<{
  section: AgentVideoSection;
  continuity?: ReturnType<typeof conceptContinuity>[number];
  shape?: MeterShape;
  theme: VideoTheme;
  sectionStartFrame: number;
  sectionIndex?: number;
  totalSections?: number;
  presenter?: string;
}> = ({
  section,
  continuity,
  shape,
  theme,
  sectionStartFrame,
  sectionIndex = 0,
  totalSections = 5,
  presenter = "Video Factory",
}) => {
  const frame = useCurrentFrame();
  const cameraBeat = activeVisualBeat(section.beats, sectionStartFrame + frame);
  const beatIndex = cameraBeat && section.beats ? section.beats.indexOf(cameraBeat) : -1;
  const prevBeat = beatIndex > 0 && section.beats ? section.beats[beatIndex - 1] : undefined;
  const beatStart = cameraBeat ? cameraBeat.start_frame - sectionStartFrame : 0;
  const beatDuration = cameraBeat ? cameraBeat.end_frame - cameraBeat.start_frame : 1;
  const focusBeats = narratedFocus(section.beats, section.narration_cues, section.diagram_nodes);
  const focused = activeVisualBeat(focusBeats, sectionStartFrame + frame);
  // A long-form payload can contain more labels than a portrait panel holds.
  // Once speech reaches an off-panel item, stop highlighting the previous one.
  const limit = section.quote_wall?.length ? 2 : section.leaderboard_items?.length ? 5
    : section.scoreboard || section.benchmark_chart ? 4 : Infinity;
  const beat = focused?.spoken_focus && (focused.focal_target?.focus_index ?? -1) >= limit
    ? {...focused, focal_target: {...focused.focal_target, focus_index: undefined}} : focused;

  requireTextDensity(stripEditorialMarkup(section.section_title), 840, 54, 2);

  const enter = interpolate(frame, [0, 10], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const lightCard = isLightCardTheme(theme);
  const cardBg = lightCard ? "#ffffff" : "rgba(10, 14, 24, 0.94)";
  const ink = lightCard ? "#0f172a" : "#f8fafc";
  const mutedInk = lightCard ? "#475569" : "#94a3b8";

  const stingerMode = Boolean(section.stinger_data?.chapter_title?.trim());
  const statContrastMode = Boolean(section.stat_contrast?.before_value?.trim() && section.stat_contrast?.after_value?.trim());
  const quoteWallMode = Boolean(section.quote_wall && section.quote_wall.length >= 1);
  const scoreboardMode = Boolean(section.scoreboard?.rounds && section.scoreboard.rounds.length >= 1);
  const metaphorMode = Boolean(section.metaphor?.headline?.trim());
  const benchmarkMode = Boolean(section.benchmark_chart?.items && section.benchmark_chart.items.length >= 2);
  const leaderboardMode = Boolean(section.leaderboard_items && section.leaderboard_items.length >= 2);
  const scorecardMode = Boolean(section.metric_cards && section.metric_cards.length >= 2);
  const comparisonMode = Boolean(section.comparison_items && section.comparison_items.length >= 1);
  const tableMode = Boolean(section.table_headers?.length && section.table_rows?.length);
  const flow = !stingerMode && !statContrastMode && !quoteWallMode && !scoreboardMode && !metaphorMode &&
    !benchmarkMode && !leaderboardMode && !scorecardMode && !comparisonMode && !tableMode &&
    section.diagram_mode !== "static_asset" && section.diagram_edges?.length ? portraitFlow(section) : undefined;
  const count = comparisonMode ? section.comparison_items!.length : tableMode ? section.table_rows!.length : section.key_points?.length ?? 0;
  const reveal = computeProgressiveReveal(focusBeats, sectionStartFrame,
    comparisonMode || tableMode ? "focus_index" : "key_point_index", count);
  // Two or three items can use the size a phone needs; four must share the height.
  const roomy = count <= 3;
  const pictures = comparisonMode ? section.comparison_items!.map(item => thingSymbol(`${item.value} ${item.label}`)) : [];
  const pictured = roomy && pictures.every(Boolean);
  const visible = (i: number) => frame >= (reveal.firstFrameByIndex.get(i) ?? 0);
  // Until the first entry is spoken, show the things being named instead of an empty panel.
  const ownReveal = stingerMode || quoteWallMode || scoreboardMode || metaphorMode || benchmarkMode || leaderboardMode ||
    scorecardMode || Boolean(flow) || Boolean(section.device_demo) || Boolean(section.cable_demo) || Boolean(continuity);
  const opening = statContrastMode ? computeProgressiveReveal(focusBeats, sectionStartFrame, "focus_index", 2) : reveal;
  const lead = !ownReveal && opening.progressive && frame < opening.minFirstFrame
    ? leadIn(section.text, section.beats, sectionStartFrame, opening.minFirstFrame) : undefined;

  return (
    <AbsoluteFill
      style={{
        paddingTop: SHORTS_SAFE_TOP,
        paddingLeft: SHORTS_SAFE_LEFT,
        paddingRight: SHORTS_SAFE_RIGHT,
        paddingBottom: SHORTS_SAFE_BOTTOM + 140,
        display: "flex",
        flexDirection: "column",
        gap: 28,
        boxSizing: "border-box",
      }}
    >
      {/* Top Shorts header */}
      <div
        data-shorts-header="true"
        style={{
          minHeight: lightCard ? undefined : 246,
          display: "flex",
          flexDirection: "column",
          gap: 12,
          opacity: enter,
          transform: `translateY(${interpolate(enter, [0, 1], [16, 0])}px)`,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div
            style={{
              color: lightCard ? "#ffffff" : theme.accent,
              fontFamily: jetBrainsFontFamily,
              fontSize: 28,
              fontWeight: 800,
              letterSpacing: 1.4,
              textTransform: "uppercase",
            }}
          >
            {presenter || "AI Brief"}
          </div>
          <div style={{flex: 1, height: 2, background: `linear-gradient(90deg, ${theme.accent}88, #ffffff14)`}} />
          {section.content_kind === "illustrative" ? (
            <div
              data-visual-hint="true"
              style={{
                padding: "5px 12px",
                borderRadius: 999,
                background: "rgba(245, 158, 11, 0.16)",
                border: "1px solid rgba(245, 158, 11, 0.55)",
                color: "#fde68a",
                fontSize: 18,
                fontWeight: 700,
              }}
            >
              Illustrative example
            </div>
          ) : null}
        </div>
        <h1
          style={{
            margin: 0,
            overflowWrap: "anywhere",
            fontSize: !lightCard && stripEditorialMarkup(section.section_title).length <= 28 ? 86 : 56,
            textWrap: "balance",
            lineHeight: 1.08,
            letterSpacing: -1.2,
            fontWeight: 800,
            color: "#ffffff",
            fontFamily: dmSansFontFamily,
            textShadow: "0 10px 28px rgba(0,0,0,0.42)",
          }}
        >
          <EditorialHeadline
            motionAccent={isLightCardTheme(theme) ? undefined : theme.accent}
            text={section.section_title}
            sansFontFamily={dmSansFontFamily}
            serifFontFamily={serifFontFamilyFallback}
            accentColor={theme.headlineItalicColor || theme.secondaryAccent || theme.accent}
          />
        </h1>
        {section.cable_demo && <CableDemo portrait times={section.cable_demo} now={sectionStartFrame + frame} />}
      </div>

      {/* Center vertical visual stage */}
      <div
        data-shorts-stage="true"
        style={{
          flex: 1,
          minHeight: 0,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <CameraFrame
          motion={beat?.camera_motion}
          prevMotion={prevBeat?.camera_motion}
          beatStart={beatStart}
          duration={beatDuration}
          safeFrame={SHORTS_SAFE_FRAME}
          visualFrame={SHORTS_PRIMARY_VISUAL}
        >
          {lead ? <LeadIn compact lead={lead} until={opening.minFirstFrame} /> : stingerMode && section.stinger_data ? (
            <ChapterStinger
              stinger={section.stinger_data}
              accent={theme.accent}
              creamBg={theme.creamBg}
              sectionIndex={sectionIndex}
              totalSections={totalSections}
              beat={beat}
              compact
              sansFontFamily={dmSansFontFamily}
              serifFontFamily={serifFontFamilyFallback}
              monoFontFamily={jetBrainsFontFamily}
            />
          ) : statContrastMode && section.stat_contrast ? (
            <KineticStatContrast
              data={section.stat_contrast}
              accent={theme.accent}
              secondaryAccent={theme.secondaryAccent}
              beat={beat}
              beats={focusBeats}
              sectionStartFrame={sectionStartFrame}
              compact
              monoFontFamily={jetBrainsFontFamily}
              serifFontFamily={serifFontFamilyFallback}
              lightCard={lightCard}
            />
          ) : metaphorMode && section.metaphor ? (
            <VisualMetaphorCard
              metaphor={section.metaphor}
              accent={theme.accent}
              secondaryAccent={theme.secondaryAccent}
              beat={beat}
              beats={focusBeats}
              sectionStartFrame={sectionStartFrame}
              compact
              monoFontFamily={jetBrainsFontFamily}
              serifFontFamily={serifFontFamilyFallback}
              lightCard={lightCard}
            />
          ) : scoreboardMode && section.scoreboard ? (
            <ScoreboardTracker
              board={section.scoreboard}
              accent={theme.accent}
              secondaryAccent={theme.secondaryAccent}
              beat={beat}
              beats={focusBeats}
              sectionStartFrame={sectionStartFrame}
              compact
              monoFontFamily={jetBrainsFontFamily}
              lightCard={lightCard}
            />
          ) : quoteWallMode && section.quote_wall ? (
            <QuoteReactionWall
              quotes={section.quote_wall}
              accent={theme.accent}
              beat={beat}
              beats={focusBeats}
              sectionStartFrame={sectionStartFrame}
              compact
              serifFontFamily={serifFontFamilyFallback}
              lightCard={lightCard}
            />
          ) : benchmarkMode && section.benchmark_chart ? (
            <BenchmarkChart
              chart={section.benchmark_chart}
              accent={theme.accent}
              beat={beat}
              beats={focusBeats}
              sectionStartFrame={sectionStartFrame}
              compact
              monoFontFamily={jetBrainsFontFamily}
              lightCard={lightCard}
            />
          ) : leaderboardMode && section.leaderboard_items ? (
            <LeaderboardPanel
              items={section.leaderboard_items}
              title={stripEditorialMarkup(section.section_title)}
              accent={theme.accent}
              beat={beat}
              beats={focusBeats}
              sectionStartFrame={sectionStartFrame}
              compact
              monoFontFamily={jetBrainsFontFamily}
              lightCard={lightCard}
            />
          ) : scorecardMode && section.metric_cards ? (
            <MetricScorecard
              items={section.metric_cards}
              accent={theme.accent}
              beat={beat}
              beats={focusBeats}
              sectionStartFrame={sectionStartFrame}
              layout="stacked"
              monoFontFamily={jetBrainsFontFamily}
              lightCard={lightCard}
            />
          ) : comparisonMode && section.comparison_items ? (
            <div
              data-scene="shorts-stacked-comparison"
              data-card-surface={lightCard ? "light" : "dark"}
              style={{ width: "100%", display: "flex", flexDirection: "column", gap: roomy ? 28 : 14, boxSizing: "border-box" }}
            >
              {section.comparison_items.slice(0, 4).map((item, idx) => {
                const isFocused = beat?.focal_target?.focus_index === idx;
                return (
                  <div
                    key={`${item.label}-${idx}`}
                    data-focused={isFocused ? "true" : "false"}
                    data-revealed={visible(idx) ? "true" : "false"}
                    style={{
                      opacity: rowOpacity(reveal, visible(idx), 1),
                      borderRadius: 20,
                      padding: roomy ? "32px 34px" : "20px 24px",
                      background: cardBg,
                      border: `2px solid ${isFocused ? theme.accent : (lightCard ? "#cbd5e1" : "rgba(148,163,184,0.22)")}`,
                      boxShadow: "0 18px 40px rgba(0, 0, 0, 0.25)",
                      boxSizing: "border-box",
                      overflowWrap: "break-word",
                      display: "flex",
                      alignItems: "center",
                      gap: 32,
                    }}
                  >
                    {pictured ? <div data-comparison-picture style={{ ...onCue(visible(idx)), flexShrink: 0, color: narrationColors[idx] }}>
                      {React.createElement(pictures[idx]!, { size: 150, strokeWidth: 1.4 })}
                    </div> : null}
                    <div style={{ minWidth: 0, flex: 1 }}>
                    <div style={{ fontSize: FONT_SIZE_SECONDARY, fontWeight: 800, color: theme.accent, textTransform: "uppercase" }}>
                      {item.label}
                    </div>
                    <div style={{ ...onCue(visible(idx)), fontSize: roomy ? 56 : 38, lineHeight: 1.12, fontWeight: 900, color: ink, marginTop: roomy ? 12 : 4 }}>
                      {item.value}
                    </div>
                    {item.detail ? (
                      <div style={{ ...onCue(visible(idx)), fontSize: roomy ? 36 : FONT_SIZE_SECONDARY, lineHeight: 1.25, color: mutedInk, marginTop: roomy ? 14 : 4 }}>
                        {item.detail}
                      </div>
                    ) : null}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : tableMode && section.table_rows ? (
            <div
              data-scene="shorts-stacked-table"
              data-card-surface={lightCard ? "light" : "dark"}
              style={{
                width: "100%",
                borderRadius: 22,
                padding: "20px 22px",
                background: cardBg,
                border: lightCard ? "1px solid #cbd5e1" : `1.5px solid ${theme.accent}44`,
                display: "flex",
                flexDirection: "column",
                gap: 12,
                boxSizing: "border-box",
              }}
            >
              {section.table_rows.slice(0, 5).map((row, rIdx) => {
                const isFocused = beat?.focal_target?.focus_index === rIdx;
                return (
                  <div
                    key={rIdx}
                    data-focused={isFocused ? "true" : "false"}
                    data-revealed={visible(rIdx) ? "true" : "false"}
                    style={{
                      opacity: rowOpacity(reveal, visible(rIdx), 1),
                      borderRadius: 14,
                      padding: roomy ? "30px 26px" : "20px 18px",
                      background: lightCard ? "#f8fafc" : "rgba(15, 23, 42, 0.72)",
                      border: `1.5px solid ${isFocused ? theme.accent : "transparent"}`,
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 12,
                      boxSizing: "border-box",
                    }}
                  >
                    <span style={{ fontSize: roomy ? 42 : 34, fontWeight: 800, color: ink, minWidth: 0, overflowWrap: "break-word" }}>{row[0] || ""}</span>
                    <span style={{ ...onCue(visible(rIdx)), fontSize: roomy ? 42 : 34, fontWeight: 700, color: theme.accent, minWidth: 0, textAlign: "right", overflowWrap: "break-word" }}>{row.slice(1).join(" · ")}</span>
                  </div>
                );
              })}
            </div>
          ) : flow ? (
            <PortraitFlow steps={flow} beat={beat} beats={focusBeats} sectionStartFrame={sectionStartFrame}
              accent={lightCard ? "#6de8df" : theme.accent} mono={jetBrainsFontFamily} />
          ) : beat?.spoken_focus && focusBeats && section.narration_cues?.[0]?.field === "node_index" &&
              section.diagram_mode !== "static_asset" && section.diagram_nodes?.length && section.diagram_edges?.length ? (
            <PortraitNetwork section={section} beat={beat} beats={focusBeats} sectionStartFrame={sectionStartFrame}
              accent={lightCard ? "#6de8df" : theme.accent} />
          ) : !lightCard || section.device_demo ? (
            <NarratedConcept compact demo={section.device_demo} narration={section.text} points={section.key_points?.length ? section.key_points : [stripEditorialMarkup(section.section_title)]}
              iconName={section.visual_icon} variant={section.layout_variant} beat={beat} beats={focusBeats}
              sectionStartFrame={sectionStartFrame} accent={theme.accent} mono={jetBrainsFontFamily} continuity={continuity} shape={shape} />
          ) : (
            <div
              data-scene="shorts-concept-cards"
              data-card-surface={lightCard ? "light" : "dark"}
              style={{ width: "100%", display: "flex", flexDirection: "column", gap: 14, boxSizing: "border-box" }}
            >
              {(section.key_points?.length ? section.key_points.slice(0, 4) : [stripEditorialMarkup(section.section_title)]).map((point, idx) => {
                const isFocused = beat?.focal_target?.key_point_index === idx || beat?.focal_target?.focus_index === idx;
                return (
                  <div
                    key={`${point}-${idx}`}
                    data-focused={isFocused ? "true" : "false"}
                    data-revealed={visible(idx) ? "true" : "false"}
                    style={{
                      opacity: rowOpacity(reveal, visible(idx), 1),
                      borderRadius: 20,
                      padding: "20px 24px",
                      background: cardBg,
                      border: `2px solid ${isFocused ? theme.accent : (lightCard ? "#cbd5e1" : "rgba(148,163,184,0.22)")}`,
                      boxShadow: "0 18px 40px rgba(0, 0, 0, 0.25)",
                      display: "flex",
                      alignItems: "center",
                      gap: 16,
                      boxSizing: "border-box",
                    }}
                  >
                    <div
                      style={{
                        width: 40,
                        height: 40,
                        borderRadius: 999,
                        background: theme.accent,
                        color: "#ffffff",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        fontFamily: jetBrainsFontFamily,
                        fontSize: 20,
                        fontWeight: 900,
                        flexShrink: 0,
                      }}
                    >
                      0{idx + 1}
                    </div>
                    <div style={{ ...onCue(visible(idx)), fontSize: FONT_SIZE_BODY, fontWeight: 700, color: ink, lineHeight: 1.25, minWidth: 0, overflowWrap: "break-word" }}>
                      {point}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </CameraFrame>
      </div>
    </AbsoluteFill>
  );
};

export const ShortsVideo: React.FC<ShortsVideoProps> = ({
  title = "AI Short",
  presenter = "Video Factory",
  callToAction = "Follow for more AI breakdowns",
  theme_palette,
  sections = [],
  claim_catalog = [],
  claim_schema_version,
  render_timing,
  visual_evidence = [],
  captions_enabled = true,
  caption_cues = [],
  caption_timing_mode = "estimated",
  opening_image,
  opening_image_focus,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const normalized = normalizeSections(sections, claim_catalog, claim_schema_version);
  validateVisualEvidence(visual_evidence, claim_catalog);
  const effective =
    normalized.length > 0
      ? normalized
      : [
          {
            id: "fallback",
            text: "Quick AI breakdown.",
            audio_path: "",
            duration_seconds: 6,
            start_time: 0,
            section_title: title,
            visual_hint: "concept",
            visual_icon: "zap",
          } as AgentVideoSection,
        ];

  const timing = resolveRenderTiming(effective, render_timing);
  const continuity = conceptContinuity(effective);
  const shapes = conceptShapes(effective);
  effective.forEach((section, index) => validateVisualBeats(section.beats, section, timing.sections[index]));
  const theme = getTheme(title, theme_palette || "editorial-obsidian");

  const activeSecIdx = timing.sections.findIndex((r) => frame >= r.start_frame && frame < r.end_frame);
  const currentSec = activeSecIdx >= 0 ? effective[activeSecIdx] : undefined;
  const currentSecRange = activeSecIdx >= 0 ? timing.sections[activeSecIdx] : undefined;
  const progress = interpolate(frame, [0, Math.max(1, timing.total_duration_frames)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      data-aspect-ratio="9:16"
      data-shorts-safe-bottom={String(SHORTS_SAFE_BOTTOM)}
      data-shorts-safe-right={String(SHORTS_SAFE_RIGHT)}
      style={{
        fontFamily: dmSansFontFamily,
        color: "#f8fafc",
        overflow: "hidden",
      }}
    >
      <ShortsBackground theme={theme} />

      {timing.intro.end_frame > timing.intro.start_frame ? (
        <Sequence from={timing.intro.start_frame} durationInFrames={timing.intro.end_frame - timing.intro.start_frame}>
          <AbsoluteFill
            style={{
              padding: `140px ${SHORTS_SAFE_RIGHT}px ${SHORTS_SAFE_BOTTOM}px ${SHORTS_SAFE_LEFT}px`,
              justifyContent: "center",
              alignItems: "flex-start",
              gap: 20,
            }}
          >
            <div
              style={{
                padding: "8px 18px",
                borderRadius: 999,
                background: theme.accent,
                color: "#ffffff",
                fontSize: 22,
                fontWeight: 800,
                letterSpacing: 1.5,
                textTransform: "uppercase",
              }}
            >
              {presenter || "Video Factory"}
            </div>
            <h1 style={{ margin: 0, fontSize: 72, lineHeight: 1.05, fontWeight: 900, color: "#ffffff" }}>
              <EditorialHeadline
                motionAccent={isLightCardTheme(theme) ? undefined : theme.accent}
                text={title}
                sansFontFamily={dmSansFontFamily}
                serifFontFamily={serifFontFamilyFallback}
                accentColor={theme.headlineItalicColor || theme.secondaryAccent || theme.accent}
              />
            </h1>
          </AbsoluteFill>
        </Sequence>
      ) : null}

      {effective.map((section, index) => {
        const range = timing.sections[index];
        const dur = range.end_frame - range.start_frame;
        return (
          <Sequence key={`${section.id}-${index}`} from={range.start_frame} durationInFrames={dur}>
            {section.audio_path ? (
              <Sequence
                from={range.audio_start_frame - range.start_frame}
                durationInFrames={Math.max(1, range.audio_end_frame - range.audio_start_frame)}
              >
                <Audio src={toAudioSrc(section.audio_path)} volume={1.0} />
              </Sequence>
            ) : null}
            <ShortsSectionVisual
              continuity={continuity[index]}
                  shape={shapes[index]}
              section={section}
              theme={theme}
              sectionStartFrame={range.start_frame}
              sectionIndex={index}
              totalSections={effective.length}
              presenter={presenter}
            />
          </Sequence>
        );
      })}

      <Sequence from={timing.outro.start_frame} durationInFrames={timing.outro.end_frame - timing.outro.start_frame}>
        <AbsoluteFill
          data-outro-style="shorts"
          style={{
            padding: `120px ${SHORTS_SAFE_RIGHT}px ${SHORTS_SAFE_BOTTOM}px ${SHORTS_SAFE_LEFT}px`,
            justifyContent: "center",
            alignItems: "center",
            textAlign: "center",
            gap: 24,
          }}
        >
          <div style={{ fontSize: 54, fontWeight: 900, color: "#ffffff", lineHeight: 1.1 }}>
            {callToAction}
          </div>
          <div
            style={{
              padding: "16px 38px",
              borderRadius: 999,
              background: "#ffffff",
              color: "#0f172a",
              fontSize: 28,
              fontWeight: 900,
            }}
          >
            Subscribe
          </div>
        </AbsoluteFill>
      </Sequence>

      {opening_image ? <OpeningPicture portrait src={opening_image} focus={opening_image_focus} frames={openingFrames(effective[0]?.narration_cues?.[0]?.frame)} /> : null}

      <ShortsKaraokeCaptions
        enabled={captions_enabled}
        cues={caption_cues}
        timingMode={caption_timing_mode}
        accent={theme.accent}
        sectionText={currentSec?.text || ""}
        sectionStartSeconds={currentSecRange ? currentSecRange.start_frame / Math.max(1, fps) : 0}
        sectionDurationSeconds={currentSec?.duration_seconds || 10}
      />

      {/* Top thin progress strip */}
      <div
        data-progress-bar="true"
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          right: 0,
          height: 6,
          background: "rgba(255, 255, 255, 0.16)",
          zIndex: 130,
        }}
      >
        <div
          style={{
            width: `${progress * 100}%`,
            height: "100%",
            background: theme.accent,
          }}
        />
      </div>
    </AbsoluteFill>
  );
};
