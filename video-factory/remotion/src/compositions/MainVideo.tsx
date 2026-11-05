import React from "react";
import {
  AbsoluteFill,
  Audio,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import timeline from "../data/narration_timeline.json";
import captionsTimeline from "../data/captions_timeline.json";

export interface MainVideoProps {
  title?: string;
  subtitle?: string;
  presenter?: string;
  callToAction?: string;
  voiceoverFile?: string;
}

type Section = {
  id: string;
  title: string;
  subtitle: string;
  bullets: string[];
  text?: string;
  startSecond: number;
  durationSeconds: number;
};

type Caption = {
  startSecond: number;
  endSecond: number;
  text: string;
  sectionId?: string;
};

type CaptionsPayload = {
  source?: string;
  captions?: Caption[];
};

const FPS = Number(timeline.fps ?? 30);
const sections: Section[] = Array.isArray(timeline.sections)
  ? (timeline.sections as Section[])
  : [];

const parsedCaptions = captionsTimeline as CaptionsPayload;
const captions: Caption[] = Array.isArray(parsedCaptions.captions) ? parsedCaptions.captions : [];

const frameFromSecond = (seconds: number) => Math.max(0, Math.round(seconds * FPS));

const pageStyle: React.CSSProperties = {
  fontFamily: "Inter, Avenir Next, Segoe UI, sans-serif",
  color: "#f8fafc",
  overflow: "hidden",
};

const cardStyle: React.CSSProperties = {
  width: 1560,
  minHeight: 760,
  borderRadius: 28,
  padding: "74px 84px",
  background: "rgba(8, 13, 24, 0.72)",
  border: "1px solid rgba(255,255,255,0.15)",
  boxShadow: "0 20px 80px rgba(0,0,0,0.38)",
  backdropFilter: "blur(8px)",
  display: "flex",
  flexDirection: "column",
  justifyContent: "space-between",
};

const AnimatedBackground: React.FC<{ frame: number }> = ({ frame }) => {
  const driftA = Math.sin(frame / 70) * 120;
  const driftB = Math.cos(frame / 95) * 140;

  return (
    <AbsoluteFill
      style={{
        background:
          "radial-gradient(circle at 14% 18%, #12315e 0%, transparent 38%), radial-gradient(circle at 82% 16%, #2a1f4a 0%, transparent 42%), linear-gradient(140deg, #05070d 0%, #0a1022 48%, #09080f 100%)",
      }}
    >
      <div
        style={{
          position: "absolute",
          width: 560,
          height: 560,
          borderRadius: 999,
          left: 140 + driftA,
          top: 250 + driftB,
          background: "rgba(79, 173, 255, 0.12)",
          filter: "blur(22px)",
        }}
      />
      <div
        style={{
          position: "absolute",
          width: 620,
          height: 620,
          borderRadius: 999,
          right: 100 - driftB,
          top: 160 - driftA,
          background: "rgba(183, 122, 255, 0.10)",
          filter: "blur(28px)",
        }}
      />
    </AbsoluteFill>
  );
};

const HeaderBar: React.FC<{
  frame: number;
  durationInFrames: number;
  title: string;
  presenter: string;
}> = ({ frame, durationInFrames, title, presenter }) => {
  const progress = interpolate(frame, [0, durationInFrames], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const activeSection =
    sections.find((section) => {
      const start = frameFromSecond(section.startSecond);
      const end = start + frameFromSecond(section.durationSeconds);
      return frame >= start && frame < end;
    }) ?? sections[sections.length - 1];

  return (
    <div
      style={{
        position: "absolute",
        top: 0,
        left: 0,
        right: 0,
        padding: "28px 54px 20px",
        display: "flex",
        flexDirection: "column",
        gap: 12,
      }}
    >
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          fontSize: 26,
          letterSpacing: 0.3,
        }}
      >
        <span style={{ fontWeight: 700 }}>{title}</span>
        <span style={{ opacity: 0.84 }}>{presenter}</span>
      </div>
      <div style={{ height: 8, background: "rgba(255,255,255,0.12)", borderRadius: 999 }}>
        <div
          style={{
            width: `${Math.round(progress * 100)}%`,
            height: "100%",
            borderRadius: 999,
            background: "#3ecf8e",
            transition: "width 180ms linear",
          }}
        />
      </div>
      <div style={{ fontSize: 20, opacity: 0.86 }}>
        Current section: {activeSection?.title ?? "Starting"}
      </div>
    </div>
  );
};

const SectionCard: React.FC<{ section: Section; presenter: string }> = ({ section, presenter }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: { damping: 22, stiffness: 110, mass: 0.7 },
  });

  const opacity = interpolate(frame, [0, 16, 26], [0, 0.55, 1], {
    extrapolateRight: "clamp",
  });

  const settleY = interpolate(enter, [0, 1], [54, 0]);

  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", ...pageStyle }}>
      <div style={{ ...cardStyle, opacity, transform: `translateY(${settleY}px)` }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
          <div style={{ color: "#6df2b3", fontWeight: 700, fontSize: 20, letterSpacing: 1.2 }}>
            {section.id.toUpperCase()}
          </div>
          <h1
            style={{
              margin: 0,
              fontSize: 84,
              lineHeight: 1.04,
              letterSpacing: -1.4,
              maxWidth: 1320,
            }}
          >
            {section.title}
          </h1>
          <p
            style={{
              margin: 0,
              fontSize: 34,
              lineHeight: 1.26,
              color: "#d0dcf5",
              maxWidth: 1320,
            }}
          >
            {section.subtitle}
          </p>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 20, marginTop: 34 }}>
          {section.bullets.map((bullet, index) => {
            const showAt = 24 + index * 18;
            const bulletOpacity = interpolate(frame, [showAt, showAt + 12], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            });
            const bulletX = interpolate(frame, [showAt, showAt + 12], [16, 0], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            });

            return (
              <div
                key={`${section.id}-${index}`}
                style={{
                  opacity: bulletOpacity,
                  transform: `translateX(${bulletX}px)`,
                  padding: "14px 18px",
                  borderRadius: 14,
                  border: "1px solid rgba(109, 242, 179, 0.45)",
                  background: "rgba(255,255,255,0.04)",
                  fontSize: 28,
                  lineHeight: 1.35,
                }}
              >
                {bullet}
              </div>
            );
          })}
        </div>

        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            marginTop: 36,
            fontSize: 20,
            opacity: 0.82,
          }}
        >
          <span>Skills-first production workflow</span>
          <span>{presenter}</span>
        </div>
      </div>
    </AbsoluteFill>
  );
};

const CaptionOverlay: React.FC<{ caption: string | null }> = ({ caption }) => {
  if (!caption) {
    return null;
  }
  return (
    <div
      style={{
        position: "absolute",
        left: "50%",
        bottom: 42,
        transform: "translateX(-50%)",
        width: 1500,
        padding: "16px 24px",
        borderRadius: 14,
        background: "rgba(0,0,0,0.58)",
        border: "1px solid rgba(255,255,255,0.18)",
        textAlign: "center",
        fontSize: 34,
        lineHeight: 1.3,
        letterSpacing: 0.1,
        color: "#f6fbff",
        textShadow: "0 2px 8px rgba(0,0,0,0.45)",
      }}
    >
      {caption}
    </div>
  );
};

const OutroOverlay: React.FC<{ callToAction: string }> = ({ callToAction }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const pop = spring({
    frame,
    fps,
    config: { damping: 17, stiffness: 140, mass: 0.8 },
  });

  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", ...pageStyle }}>
      <div
        style={{
          width: 1320,
          borderRadius: 30,
          padding: "56px 70px",
          textAlign: "center",
          transform: `scale(${interpolate(pop, [0, 1], [0.9, 1])})`,
          background: "rgba(10, 15, 28, 0.86)",
          border: "1px solid rgba(62, 207, 142, 0.55)",
          boxShadow: "0 20px 80px rgba(18, 53, 36, 0.55)",
        }}
      >
        <div style={{ fontSize: 34, fontWeight: 700, color: "#6df2b3", marginBottom: 18 }}>
          Build repeatable creative systems
        </div>
        <h2 style={{ margin: 0, fontSize: 66, lineHeight: 1.08, letterSpacing: -1 }}>{callToAction}</h2>
        <p style={{ margin: "18px 0 0", fontSize: 30, color: "#d7e2fb" }}>
          Script, voice, and visuals aligned by timeline metadata
        </p>
      </div>
    </AbsoluteFill>
  );
};

export const MainVideo: React.FC<MainVideoProps> = ({
  title = "Skills Usage with AI",
  subtitle = "Aligned script, voice, and visuals",
  presenter = "Your Channel Name",
  callToAction = "Subscribe for weekly AI production systems",
  voiceoverFile = "skills-usage-with-ai-voiceover-3m.mp3",
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const nowSec = frame / FPS;

  const activeCaption =
    captions.find((cap) => nowSec >= cap.startSecond && nowSec < cap.endSecond)?.text ?? null;

  const effectiveSections = sections.length
    ? sections
    : [
        {
          id: "fallback",
          title,
          subtitle,
          bullets: ["Timeline metadata missing", "Regenerate voiceover", "Rebuild and render"],
          startSecond: 0,
          durationSeconds: durationInFrames / FPS,
        },
      ];

  return (
    <AbsoluteFill style={pageStyle}>
      <Audio src={staticFile(`audio/${voiceoverFile}`)} />
      <AnimatedBackground frame={frame} />
      <HeaderBar frame={frame} durationInFrames={durationInFrames} title={title} presenter={presenter} />

      {effectiveSections.map((section) => (
        <Sequence
          key={section.id}
          from={frameFromSecond(section.startSecond)}
          durationInFrames={Math.max(1, frameFromSecond(section.durationSeconds))}
        >
          <SectionCard section={section} presenter={presenter} />
        </Sequence>
      ))}

      <CaptionOverlay caption={activeCaption} />

      <Sequence from={Math.max(0, durationInFrames - frameFromSecond(12))} durationInFrames={frameFromSecond(12)}>
        <OutroOverlay callToAction={callToAction} />
      </Sequence>
    </AbsoluteFill>
  );
};
