#!/usr/bin/env node
/**
 * Fast Node SSR contract & focus-reactivity verifier for Remotion scenes.
 * Bundles AgentSkillsVideo.tsx once per source-hash in /tmp and SSR-renders
 * representative beats per section to catch text-density errors, invalid focus
 * bounds, runtime exceptions, and non-reactive focus props (code_defect).
 */
import crypto from "node:crypto";
import fs from "node:fs";
import Module from "node:module";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const remotionDir = path.resolve(__dirname, "..");
const require = createRequire(path.join(remotionDir, "package.json"));

function collectSourceDigest() {
  const hash = crypto.createHash("sha256");
  hash.update(fs.readFileSync(__filename));
  hash.update(fs.readFileSync(path.join(remotionDir, "package-lock.json")));
  const srcRoot = path.join(remotionDir, "src");
  const files = [];
  const walk = (dirPath) => {
    if (!fs.existsSync(dirPath)) return;
    for (const entry of fs.readdirSync(dirPath, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
      if (entry.name.startsWith(".") || entry.name === "node_modules") continue;
      const fullPath = path.join(dirPath, entry.name);
      if (entry.isDirectory()) {
        walk(fullPath);
      } else if (entry.isFile() && (entry.name.endsWith(".ts") || entry.name.endsWith(".tsx"))) {
        files.push({ rel: path.relative(srcRoot, fullPath).split(path.sep).join("/"), fullPath });
      }
    }
  };
  walk(srcRoot);
  files.sort((a, b) => a.rel.localeCompare(b.rel));
  for (const { rel, fullPath } of files) {
    hash.update(rel);
    hash.update(fs.readFileSync(fullPath));
  }
  return hash.digest("hex").slice(0, 16);
}

function loadBundle(isShort = false) {
  const esbuild = require("esbuild");
  const sourceHash = collectSourceDigest();
  const prefix = isShort ? "vf-ssr-shorts-cache" : "vf-ssr-cache";
  const entryFile = isShort ? "ShortsVideo.tsx" : "AgentSkillsVideo.tsx";
  const bundlePath = path.join("/tmp", `${prefix}-${sourceHash}.cjs`);
  if (!fs.existsSync(bundlePath)) {
    const tmpOut = `${bundlePath}.${process.pid}.tmp`;
    esbuild.buildSync({
      entryPoints: [path.join(remotionDir, "src", "compositions", entryFile)],
      outfile: tmpOut,
      bundle: true,
      platform: "node",
      format: "cjs",
      loader: { ".woff2": "dataurl" },
      external: [
        "react",
        "react/jsx-runtime",
        "react-dom",
        "remotion",
        "@remotion/three",
        "three",
        "lucide-react",
      ],
    });
    fs.renameSync(tmpOut, bundlePath);
  }
  return bundlePath;
}

function parseProps() {
  const args = process.argv.slice(2);
  let propsPath = "";
  for (let i = 0; i < args.length; i++) {
    if (args[i] === "--props" && i + 1 < args.length) {
      propsPath = args[i + 1];
      i++;
    }
  }
  const raw = propsPath ? fs.readFileSync(propsPath, "utf-8") : fs.readFileSync(0, "utf-8");
  return JSON.parse(raw);
}

function extractAttrValues(html, attrName) {
  const re = new RegExp(`${attrName}="([^"]*)"`, "g");
  const out = [];
  let match;
  while ((match = re.exec(html)) !== null) {
    out.push(match[1]);
  }
  return out;
}

// Check the element the composition actually focused. Retained objects may
// occupy a different DOM slot. Uninstrumented panels are reported separately.
function cueVisible(html, cue, section) {
  if (/data-scene="(kinetic-stat|quote-card)"/.test(html)) return false;
  const stage = extractAttrValues(html, "data-active-stage")[0];
  if (stage && cue.field === "key_point_index" && !section.diagram_nodes?.length) {
    return stage === `point_${cue.index + 1}`;
  }
  const rows = html.match(/<[^>]+data-focused="(?:true|false)"[^>]*>/g) ?? [];
  if (!rows.length) return null;
  if (cue.field === "node_index" && !html.includes("data-node-id=")) return null;
  const target = rows.find((row, position) => {
    if (cue.field === "node_index") {
      return extractAttrValues(row, "data-node-id")[0] === section.diagram_nodes?.[cue.index]?.id;
    }
    return Number(extractAttrValues(row, "data-point-index")[0] ?? position) === cue.index;
  });
  if (!target) return null; // A compact panel can omit trailing items.
  return target.includes('data-focused="true"') && !target.includes('data-revealed="false"');
}

// Rows wait for their spoken cue. Until one shows, a data panel is an empty card.
// These scenes draw their own picture around the rows.
const SELF_ILLUSTRATED = /data-scene="(?:narrated-concept|document-highlight-split|scoreboard-tracker|kinetic-stat-contrast|chapter-stinger|quote-card|kinetic-stat|evidence-shot)"|data-device-demo|data-cable-state/;
function isBlank(html) {
  const rows = html.match(/<[^>]+data-revealed="(?:true|false)"[^>]*>/g) ?? [];
  return rows.length > 0 && !SELF_ILLUSTRATED.test(html)
    && rows.every((row) => row.includes("visibility:hidden") || Number(/[;"]opacity:([\d.]+)/.exec(row)?.[1] ?? 1) < 0.3);
}

function main() {
  const props = parseProps();
  const isShort = String(props.aspect_ratio || "").trim() === "9:16";
  const canvasWidth = isShort ? 1080 : 1920;
  const canvasHeight = isShort ? 1920 : 1080;
  const bundlePath = loadBundle(isShort);

  let currentFrame = 0;
  let totalDurationFrames = Number(props.total_duration_frames || props.render_timing?.total_duration_frames || 300);

  const origLoad = Module._load;
  const React = require("react");
  const { renderToStaticMarkup } = require("react-dom/server");
  const preloadedLibs = new Map([
    ["react", React],
    ["remotion/no-react", require("remotion/no-react")],
    ["react/jsx-runtime", require("react/jsx-runtime")],
    ["react-dom", require("react-dom")],
    ["lucide-react", require("lucide-react")],
    ["@remotion/three", require("@remotion/three")],
    ["three", require("three")],
  ]);
  const interp = (v, inp, out) => {
    const t = Math.max(0, Math.min(1, (v - inp[0]) / Math.max(1e-6, inp[1] - inp[0])));
    return out[0] + t * (out[1] - out[0]);
  };
  const remotionMock = {
    AbsoluteFill: ({ children, style }) => React.createElement("div", { style }, children),
    Audio: () => null,
    Sequence: ({ children }) => React.createElement("div", null, children),
    Img: () => null,
    Easing: {
      bezier: () => (t) => t,
      inOut: (f) => f,
      in: (f) => f,
      out: (f) => f,
      ease: (t) => t,
      linear: (t) => t,
    },
    interpolate: interp,
    spring: () => 1,
    useCurrentFrame: () => currentFrame,
    useVideoConfig: () => ({ fps: 30, width: canvasWidth, height: canvasHeight, durationInFrames: totalDurationFrames }),
    staticFile: (p) => p,
    continueRender: () => {},
    delayRender: () => 0,
  };

  Module._load = function (request, parent, isMain) {
    if (request === "remotion") {
      return remotionMock;
    }
    if (preloadedLibs.has(request)) {
      return preloadedLibs.get(request);
    }
    return origLoad.apply(this, arguments);
  };

  const bundleMod = require(bundlePath);
  const { SectionVisual, ShortsSectionVisual, getTheme, narratedFocus, conceptContinuity } = bundleMod;
  const sections = Array.isArray(props.sections) ? props.sections : [];
  const continuity = conceptContinuity(sections);
  const timingSections = Array.isArray(props.render_timing?.sections) ? props.render_timing.sections : [];
  const evidence = Array.isArray(props.visual_evidence) ? props.visual_evidence : [];
  const receipts = Array.isArray(props.evidence_shots) ? props.evidence_shots : [];
  const paletteKey = String(props.theme_palette || "").trim().toLowerCase();
  const designSystem = String(props.design_system || "").trim().toLowerCase() || undefined;
  const theme = typeof getTheme === "function"
    ? getTheme(String(props.title || "Video"), paletteKey)
    : { bg1: "#070b14", bg2: "#0f172a", accent: "#38bdf8" };
  const editorialStyle =
    paletteKey === "editorial-obsidian" ||
    paletteKey === "editorial-contrast" ||
    paletteKey === "studio-cobalt";

  const anomalies = [];
  const blankVisuals = [];
  let beatsChecked = 0;
  let cuesChecked = 0;
  let demonstrationChecks = 0;
  let cuesUnmeasured = 0;

  sections.forEach((section, secIdx) => {
    const tSec = timingSections[secIdx] || { start_frame: 0, end_frame: Math.max(30, Math.round((section.duration_seconds || 6) * 30)) };
    const secStart = Number(tSec.start_frame || 0);
    const secDur = Math.max(1, Number(tSec.end_frame || secStart + 30) - secStart);
    const original = Array.isArray(section.beats) && section.beats.length > 0
      ? section.beats
      : [{ anchor_id: "default", start_frame: secStart, end_frame: secStart + secDur }];

    // Use the same speech-driven focus changes as the player. A single
    // camera beat may now contain several separate reveals.
    let beats;
    try {
      beats = narratedFocus(original, section.narration_cues, section.diagram_nodes);
    } catch {
      anomalies.push({code: "ssr_invalid_narration_cues", owner: "code_defect", severity: "error",
        section_index: secIdx, section_id: section.id, message: "Invalid narration cues"});
      return;
    }
    // Sample up to 6 distinct beats evenly so SSR stays fast on long videos.
    const step = beats.length > 6 ? (beats.length - 1) / 5 : 1;
    const sampledIndices = [];
    for (let i = 0; i < (beats.length > 6 ? 6 : beats.length); i++) {
      sampledIndices.push(Math.min(beats.length - 1, Math.round(i * step)));
    }
    const probes = new Map();
    for (const i of sampledIndices) {
      probes.set(Math.floor((beats[i].start_frame + beats[i].end_frame) / 2), i);
    }
    const cueFrames = new Map();
    for (const cue of section.narration_cues ?? []) {
      const i = beats.findIndex(b => b.start_frame <= cue.frame && cue.frame < b.end_frame);
      if (i < 0) continue;
      probes.set(cue.frame, i);
      cueFrames.set(cue.frame, cue);
    }

    const demoFrames = new Map();
    for (const [state, frame] of Object.entries(section.cable_demo ?? {})) {
      const i = beats.findIndex(b => b.start_frame <= frame && frame < b.end_frame);
      if (i < 0) {
        anomalies.push({code: "demonstration_not_visible", owner: "plan_fixable", severity: "error",
          section_index: secIdx, section_id: section.id, message: "Demonstration outside the section"});
        continue;
      }
      probes.set(frame, i);
      demoFrames.set(frame, state);
    }
    const render = (globalFrame) => {
      currentFrame = Math.max(0, globalFrame - secStart);
      return renderToStaticMarkup(
        isShort
          ? React.createElement(ShortsSectionVisual, {
              section,
              continuity: continuity[secIdx],
              theme,
              sectionStartFrame: secStart,
              sectionIndex: secIdx,
              totalSections: sections.length,
              presenter: String(props.presenter || "Video Factory"),
            })
          : React.createElement(SectionVisual, {
              section,
              continuity: continuity[secIdx],
              theme,
              topic: String(props.title || "Video"),
              sectionStartFrame: secStart,
              sectionDurationFrames: secDur,
              sectionIndex: secIdx,
              totalSections: sections.length,
              evidence,
              receipts,
              editorialStyle,
              designSystem,
            }),
      );
    };
    const renderedByBeat = [];
    for (const [globalFrame, bIdx] of [...probes].sort(([a], [b]) => a - b)) {
      const beat = beats[bIdx];
      beatsChecked += 1;
      try {
        const html = render(globalFrame);
        renderedByBeat.push({ beat, html });
        if (demoFrames.has(globalFrame)) {
          const state = demoFrames.get(globalFrame);
          demonstrationChecks++;
          if (!html.includes('data-cable-state="' + state + '"')) {
            anomalies.push({code: "demonstration_not_visible", owner: "plan_fixable", severity: "error",
              section_index: secIdx, section_id: section.id, message: "Missing cable state at frame " + globalFrame});
          }
        }
        const evidenceBeat = ["quote-card", "kinetic-stat", "evidence-shot"].includes(beat?.scene ?? beat?.beat_type);
        if (section.device_demo && !evidenceBeat) {
          demonstrationChecks++;
          if (!html.includes('data-device-demo="' + section.device_demo.icon + '"')) {
            anomalies.push({code: "demonstration_not_visible", owner: "plan_fixable", severity: "error",
              section_index: secIdx, section_id: section.id, message: "Missing opening object at frame " + globalFrame});
          }
        }
        const cue = cueFrames.get(globalFrame);
        if (cue) {
          const visible = cueVisible(html, cue, section);
          if (visible === null) cuesUnmeasured++;
          else cuesChecked++;
          if (visible === false) anomalies.push({
            code: "cue_not_visible", owner: "plan_fixable", severity: "error",
            section_index: secIdx, section_id: section.id, beat_index: bIdx,
            message: `Missing focused ${cue.field} ${cue.index} at frame ${globalFrame}`,
          });
        }
      } catch (err) {
        const msg = String(err && err.message ? err.message : err);
        let code = "ssr_render_exception";
        let owner = "code_defect";
        if (/density|overflow|line/i.test(msg)) {
          code = "text_density_overflow";
          owner = "content_fixable";
        } else if (/Invalid .* focus|Source-line focus/i.test(msg)) {
          code = "ssr_invalid_focus_index";
          owner = "plan_fixable";
        } else if (/Stat value is not present|Quote is not an exact evidence excerpt/i.test(msg)) {
          code = "ssr_invalid_evidence_target";
          owner = "plan_fixable";
        }
        anomalies.push({
          code,
          owner,
          severity: "error",
          section_index: secIdx,
          section_id: String(section.id || `section_${secIdx}`),
          beat_index: bIdx,
          message: msg.slice(0, 240),
        });
      }
    }

    // Nothing else can leave a panel empty, so skip sections without spoken cues.
    if (section.narration_cues?.length) {
      let blankFrom = null;
      for (let frame = secStart; frame <= secStart + secDur; frame += 15) {
        let blank = false;
        try {
          blank = frame < secStart + secDur && isBlank(render(frame));
        } catch { /* The beat checks above report render errors. */ }
        if (blank) blankFrom ??= frame;
        else if (blankFrom !== null) {
          if (frame - blankFrom > 60) blankVisuals.push({section_id: String(section.id || `section_${secIdx}`),
            start_frame: blankFrom, end_frame: frame});
          blankFrom = null;
        }
      }
    }

    // Focus reactivity check: if a section emits multiple distinct focus_index values
    // (or distinct key_point_index values on an InsightList), the rendered DOM must react.
    const focusRenders = renderedByBeat.filter((r) => r.beat?.focal_target?.focus_index !== undefined && r.beat?.focal_target?.focus_index !== null);
    const distinctFocus = new Set(focusRenders.map((r) => r.beat.focal_target.focus_index));
    if (distinctFocus.size >= 2) {
      const distinctHtml = new Set(focusRenders.map((r) => r.html));
      if (distinctHtml.size < 2) {
        anomalies.push({
          code: "ui_focus_not_reactive",
          owner: "code_defect",
          severity: "error",
          section_index: secIdx,
          section_id: String(section.id || `section_${secIdx}`),
          message: "Changing beat focal_target.focus_index produced identical SSR DOM output",
        });
      }
    }

    const insightRenders = renderedByBeat.filter(
      (r) => r.html.includes('data-insight-list="true"') && r.beat?.focal_target?.key_point_index !== undefined && r.beat?.focal_target?.key_point_index !== null,
    );
    const kpVisibleCap = Math.min(3, Array.isArray(section.key_points) ? section.key_points.length : 0);
    const boundedKp = new Set(
      insightRenders
        .map((r) => Number(r.beat.focal_target.key_point_index))
        .filter((idx) => Number.isInteger(idx) && idx >= 0 && idx < kpVisibleCap),
    );
    if (kpVisibleCap >= 2 && boundedKp.size >= 2) {
      const activeAttrs = new Set(insightRenders.flatMap((r) => extractAttrValues(r.html, "data-active-insight")));
      if (activeAttrs.size < 2) {
        anomalies.push({
          code: "ui_focus_not_reactive",
          owner: "code_defect",
          severity: "error",
          section_index: secIdx,
          section_id: String(section.id || `section_${secIdx}`),
          message: "InsightList data-active-insight did not change across distinct key_point_index beats",
        });
      }
    }

    // CameraFrame bounds hygiene: neither outer nor inner CameraFrame may exceed the composition canvas width.
    const camOverflow = renderedByBeat.some((r) => {
      const outerMatch = r.html.match(/data-camera-frame(?:="[^"]*")?[^>]*style="[^"]*width:(\d+(?:\.\d+)?)px/);
      const innerMatch = r.html.match(/data-camera-frame(?:="[^"]*")?[^>]*><div style="[^"]*width:(\d+(?:\.\d+)?)px/);
      const outerW = outerMatch ? Number(outerMatch[1]) : 0;
      const innerW = innerMatch ? Number(innerMatch[1]) : 0;
      return outerW > canvasWidth || innerW > canvasWidth;
    });
    if (camOverflow) {
      anomalies.push({
        code: "camera_frame_overflow",
        owner: "code_defect",
        severity: "error",
        section_index: secIdx,
        section_id: String(section.id || `section_${secIdx}`),
        message: `CameraFrame width exceeds ${canvasWidth}px canvas width`,
      });
    }

    // Visual-hint badge hygiene: non-illustrative sections must never render raw data-visual-hint labels.
    if (String(section.content_kind || "").trim().toLowerCase() !== "illustrative") {
      if (renderedByBeat.some((r) => r.html.includes("data-visual-hint"))) {
        anomalies.push({
          code: "leaked_visual_hint_badge",
          owner: "code_defect",
          severity: "error",
          section_index: secIdx,
          section_id: String(section.id || `section_${secIdx}`),
          message: "Non-illustrative section rendered internal data-visual-hint label",
        });
      }
    }

    // Progressive reveal monotonicity: revealed count across beats of the primary panel must never decrease.
    // Full-screen evidence overlay beats (kinetic-stat, quote-card, evidence-shot) temporarily replace the
    // panel with a non-progressive evidence card and are excluded from primary-panel reveal counting.
    const EVIDENCE_OVERLAY_SCENES = new Set(["kinetic-stat", "quote-card", "evidence-shot"]);
    // Motion panels do not track revealed items, so following an opening card they are not a regression.
    const progressiveRenders = renderedByBeat.filter(
      (r) => !EVIDENCE_OVERLAY_SCENES.has(String(r.beat?.scene || r.beat?.beat_type || "")) && r.html.includes('data-revealed="'),
    );
    if (progressiveRenders.length >= 2) {
      const counts = progressiveRenders.map((r) => (r.html.match(/data-revealed="true"/g) || []).length);
      if (counts.some((c, i) => i > 0 && c < counts[i - 1])) {
        anomalies.push({
          code: "ui_progressive_reveal_regression",
          owner: "code_defect",
          severity: "error",
          section_index: secIdx,
          section_id: String(section.id || `section_${secIdx}`),
          message: `Progressive revealed item count decreased across beats: ${JSON.stringify(counts)}`,
        });
      }
    }
  });

  const ok = anomalies.length === 0;
  process.stdout.write(
    JSON.stringify({
      ok,
      ssr_status: ok ? "pass" : "fail",
      sections_checked: sections.length,
      beats_checked: beatsChecked,
      cues_checked: cuesChecked,
      demonstration_checks: demonstrationChecks,
      cues_unmeasured: cuesUnmeasured,
      blank_visuals: blankVisuals,
      anomalies,
    }) + "\n",
  );
}

main();
