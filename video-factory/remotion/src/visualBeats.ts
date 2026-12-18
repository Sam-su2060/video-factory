export const MOTION_SCENES = [
  "motion-request-flow",
  "motion-worker-scale",
  "motion-failure-recovery",
  "motion-three-architecture",
] as const;
export type MotionSceneName = (typeof MOTION_SCENES)[number];

export type CameraMotion = {
  mode?: string; start_scale?: number; end_scale?: number;
  focus_box?: { x: number; y: number; width: number; height: number };
};
export type VisualBeat = {
  anchor_id: string; section_id: string; start_frame: number; end_frame: number;
  scene?: string; beat_type?: string; claim_ids?: string[];
  word_start_index?: number; word_end_index?: number;
  focal_target?: { source_field?: "code" | "config_snippet"; start_line?: number; end_line?: number; command_index?: number; focus_index?: number;
    active_node_id?: string; revealed_node_ids?: string[]; key_point_index?: number;
    recording_step_index?: number; step_start_seconds?: number; step_end_seconds?: number;
    motion_variant?: MotionSceneName; three_pilot_enabled?: boolean; headline?: string;
    claim_id?: string; source_id?: string; evidence_id?: string; quote_text?: string; stat_value?: string };
  camera_motion?: CameraMotion;
  spoken_focus?: boolean;
  action?: NarrationCue["action"];
};
export type FrameInterval = { start_frame: number; end_frame: number };
export type RenderTiming = {
  version: "timeline-v1"; fps: 30; total_duration_frames: number;
  intro: FrameInterval; outro: FrameInterval; stinger?: FrameInterval | null;
  sections: Array<FrameInterval & { id: string; audio_start_frame: number; audio_end_frame: number }>;
};
export type VisualEvidence = {
  claim_id: string; source_id: string; source_title: string; source_url: string;
  content_sha256: string; excerpt: string; stat_values: string[]; rights_status: "review_required";
};
export type LogoBadge = { name: string; asset_kind: "text_badge"; trademark_notice: string; attribution: string };
export type EvidenceShotReceipt = {
  evidence_id: string; claim_id: string; source_id: string; source_title: string; source_url: string;
  content_sha256: string; excerpt: string; image_path: string;
  image: { width: number; height: number; sha256: string; size_bytes: number };
  rects_pixels: Array<{ x: number; y: number; width: number; height: number }>;
  validation: "offline-receipt-v1"; receipt_digest: string; network_policy: "offline-deny-all-v1";
  preview_only: true; live_site_verified: false; byte_dom_status: "pass";
  capture_mode: "offline_fixture" | "offline_snapshot"; ocr_status: "not_run"; rights_review: "not_run";
};

// Props are not a production qualification. File hashes/decoding are checked
// by the Python loader; the renderer independently refuses unsafe/unlinked paths.
export const findPreviewReceipt = (shots: EvidenceShotReceipt[] | undefined, target: VisualBeat["focal_target"], evidence: VisualEvidence | undefined) => {
  if (!Array.isArray(shots) || !evidence || !target?.evidence_id) return undefined;
  return shots.find(item => {
    if (!item || item.evidence_id !== target.evidence_id || !/^ev_[0-9a-f]{24}$/.test(item.evidence_id) ||
        item.validation !== "offline-receipt-v1" || item.network_policy !== "offline-deny-all-v1" ||
        item.preview_only !== true || item.live_site_verified !== false || item.byte_dom_status !== "pass" ||
        item.ocr_status !== "not_run" || item.rights_review !== "not_run" || !["offline_fixture", "offline_snapshot"].includes(item.capture_mode) ||
        !/^[0-9a-f]{64}$/.test(item.receipt_digest) || item.claim_id !== evidence.claim_id || item.source_id !== evidence.source_id ||
        item.content_sha256 !== evidence.content_sha256 || item.excerpt !== evidence.excerpt ||
        item.source_title !== evidence.source_title || item.source_url !== evidence.source_url ||
        item.source_url !== "https://docs.python.org/3.11/library/asyncio-task.html" ||
        typeof item.image_path !== "string" || !new RegExp(`^generated/job_[A-Za-z0-9_-]+/evidence/${item.evidence_id}\\.png$`).test(item.image_path)) return false;
    const image = item.image;
    if (!image || !Number.isSafeInteger(image.width) || image.width < 1 || image.width > 2560 ||
        !Number.isSafeInteger(image.height) || image.height < 1 || image.height > 1920 ||
        !Number.isSafeInteger(image.size_bytes) || image.size_bytes < 57 || image.size_bytes > 8 * 1024 * 1024 ||
        !/^[0-9a-f]{64}$/.test(image.sha256) || !Array.isArray(item.rects_pixels) || !item.rects_pixels.length || item.rects_pixels.length > 64) return false;
    return item.rects_pixels.every(rect => rect && [rect.x, rect.y, rect.width, rect.height].every(Number.isFinite) &&
      rect.x >= 0 && rect.y >= 0 && rect.width > 0 && rect.height > 0 &&
      rect.x + rect.width <= image.width + 1 && rect.y + rect.height <= image.height + 1);
  });
};

const integer = (n: unknown): n is number => typeof n === "number" && Number.isSafeInteger(n) && n >= 0;
export const resolveRenderTiming = (
  sections: Array<{ id: string; duration_seconds: number }>, explicit?: RenderTiming,
): RenderTiming => {
  const content = sections.length ? sections : [{ id: "fallback", duration_seconds: 6 }];
  if (!explicit) {
    let cursor = 90;
    const entries = content.map(section => {
      const start = cursor;
      cursor += Math.max(1, Math.round(section.duration_seconds * 30)) + 17;
      return { id: section.id, start_frame: start, end_frame: cursor, audio_start_frame: start + 7, audio_end_frame: cursor - 10 };
    });
    return { version: "timeline-v1", fps: 30, total_duration_frames: cursor + 150,
      intro: { start_frame: 0, end_frame: 90 }, outro: { start_frame: cursor, end_frame: cursor + 150 }, sections: entries };
  }
  if (explicit.version !== "timeline-v1" || explicit.fps !== 30 || !integer(explicit.total_duration_frames) ||
      explicit.sections.length !== content.length) throw new Error("Invalid render timeline");
  const intervals: FrameInterval[] = [explicit.intro, ...explicit.sections, explicit.outro];
  if (explicit.stinger) intervals.push(explicit.stinger);
  if (intervals.some(i => !i || !integer(i.start_frame) || !integer(i.end_frame) || i.end_frame < i.start_frame)) {
    throw new Error("Invalid timeline interval");
  }
  if (explicit.outro.end_frame <= explicit.outro.start_frame ||
      (explicit.stinger && explicit.stinger.end_frame - explicit.stinger.start_frame > 30)) throw new Error("Invalid outro/stinger duration");
  let cursor = 0;
  for (const interval of intervals.filter(i => i.end_frame > i.start_frame).sort((a, b) => a.start_frame - b.start_frame)) {
    if (interval.start_frame !== cursor) throw new Error("Timeline has gaps or overlaps");
    cursor = interval.end_frame;
  }
  explicit.sections.forEach((section, index) => {
    if (section.id !== content[index].id || section.end_frame <= section.start_frame ||
        !integer(section.audio_start_frame) || !integer(section.audio_end_frame) ||
        section.audio_start_frame < section.start_frame || section.audio_end_frame < section.audio_start_frame ||
        section.audio_end_frame > section.end_frame) throw new Error("Invalid timeline section/audio placement");
  });
  if (explicit.intro.start_frame !== 0 || explicit.outro.end_frame !== cursor || cursor !== explicit.total_duration_frames) {
    throw new Error("Timeline total does not match its intervals");
  }
  return explicit;
};

export const validateVisualBeats = (beats: VisualBeat[] | undefined, section: { id: string; claim_ids?: string[] }, range: FrameInterval) => {
  if (beats === undefined) return;
  if (!Array.isArray(beats) || !beats.length) throw new Error("Empty visual beat sheet");
  let cursor = range.start_frame;
  const ids = new Set<string>();
  for (const beat of beats) {
    if (!beat || typeof beat.anchor_id !== "string" || ids.has(beat.anchor_id) || beat.section_id !== section.id ||
        !integer(beat.start_frame) || !integer(beat.end_frame) || beat.start_frame !== cursor ||
        beat.end_frame <= cursor || beat.end_frame > range.end_frame) throw new Error("Invalid visual beat coverage");
    ids.add(beat.anchor_id); cursor = beat.end_frame;
    if (!Array.isArray(beat.claim_ids) || new Set(beat.claim_ids).size !== beat.claim_ids.length ||
        beat.claim_ids.some(id => !section.claim_ids?.includes(id))) throw new Error("Dangling visual claim");
    const target = beat.focal_target;
    if (target?.claim_id && !beat.claim_ids.includes(target.claim_id)) throw new Error("Unlinked visual evidence target");
    for (const value of [target?.start_line, target?.end_line, target?.command_index, target?.focus_index, target?.key_point_index]) {
      if (value !== undefined && !integer(value)) throw new Error("Invalid visual focus index");
    }
    if (target?.start_line !== undefined && (target.start_line < 1 || (target.end_line !== undefined && target.end_line < target.start_line))) {
      throw new Error("Invalid source-line focus range");
    }
    if (target?.source_field !== undefined && !["code", "config_snippet"].includes(target.source_field)) throw new Error("Invalid source-line field");
    if (target?.motion_variant !== undefined && !(MOTION_SCENES as readonly string[]).includes(target.motion_variant)) {
      throw new Error("Invalid motion scene variant");
    }
    if ((beat.word_start_index !== undefined || beat.word_end_index !== undefined) && (!integer(beat.word_start_index) || !integer(beat.word_end_index) ||
        beat.word_end_index < beat.word_start_index)) throw new Error("Invalid beat word range");
  }
  if (cursor !== range.end_frame) throw new Error("Incomplete visual beat coverage");
};

export const activeVisualBeat = (beats: VisualBeat[] | undefined, frame: number) =>
  beats?.find(beat => frame >= beat.start_frame && frame < beat.end_frame);

export type ProgressiveRevealState = {
  progressive: boolean;
  firstFrameByIndex: Map<number, number>;
  minFirstFrame: number;
};

export const computeProgressiveReveal = (
  beats: VisualBeat[] | undefined,
  sectionStartFrame: number,
  field: "focus_index" | "key_point_index",
  itemCount: number,
  clampToItemCount = false,
): ProgressiveRevealState => {
  const firstFrameByIndex = new Map<number, number>();
  if (!Array.isArray(beats) || beats.length < 2 || itemCount < 2) {
    return { progressive: false, firstFrameByIndex, minFirstFrame: 0 };
  }
  let lastBeatLocalStart = 0;
  for (const beat of beats) {
    const localStart = Math.max(0, Number(beat.start_frame || 0) - sectionStartFrame);
    if (localStart > lastBeatLocalStart) {
      lastBeatLocalStart = localStart;
    }
    const rawIdx = beat?.focal_target?.[field];
    if (typeof rawIdx === "number" && Number.isInteger(rawIdx) && rawIdx >= 0) {
      const idx = clampToItemCount ? Math.min(itemCount - 1, rawIdx) : rawIdx;
      if (idx < itemCount && !firstFrameByIndex.has(idx)) {
        firstFrameByIndex.set(idx, localStart);
      }
    }
  }
  if (firstFrameByIndex.size < 2) {
    return { progressive: false, firstFrameByIndex: new Map(), minFirstFrame: 0 };
  }
  let minFirstFrame = Infinity;
  for (const frameOffset of firstFrameByIndex.values()) {
    if (frameOffset < minFirstFrame) minFirstFrame = frameOffset;
  }
  for (let i = 0; i < itemCount; i++) {
    if (!firstFrameByIndex.has(i)) {
      firstFrameByIndex.set(i, lastBeatLocalStart);
    }
  }
  return {
    progressive: true,
    firstFrameByIndex,
    minFirstFrame: Number.isFinite(minFirstFrame) ? minFirstFrame : 0,
  };
};

export const validateVisualEvidence = (evidence: VisualEvidence[], claims: Array<{ claim_id: string }>) => {
  if (!Array.isArray(evidence) || evidence.length > 64) throw new Error("Invalid visual evidence catalog");
  for (const item of evidence) {
    if (!item || !claims.some(c => c.claim_id === item.claim_id) || !/^src_[0-9a-f]{24}$/.test(item.source_id) ||
        !/^[0-9a-f]{64}$/.test(item.content_sha256) || typeof item.excerpt !== "string" || !item.excerpt.trim() || item.excerpt.length > 2400 ||
        typeof item.source_title !== "string" || !item.source_title.trim() || item.source_title.length > 300 || !Array.isArray(item.stat_values) ||
        item.stat_values.some(v => typeof v !== "string" || !v || v.length > 80) || item.rights_status !== "review_required") {
      throw new Error("Invalid or dangling visual evidence");
    }
    const url = new URL(item.source_url);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) throw new Error("Invalid visual source URL");
  }
};

export type NarrationCue = {
  action?: {
    kind: "focus" | "introduce" | "revisit" | "send" | "request" | "store" | "inspect" | "transfer" | "reduce";
    frame: number; word_index: number; from_id?: string;
  };
  field: "key_point_index" | "focus_index" | "node_index";
  index: number;
  frame: number;
  word_index: number;
};

// A sentence can name several things in a single camera beat. Split only the
// focus track, keeping the original scene, evidence and camera on their clock.
export function narratedFocus(
  beats: VisualBeat[] | undefined, cues: NarrationCue[] | undefined, nodes?: {id: string}[],
) {
  if (!beats?.length || !cues?.length) return beats;
  const field = cues[0]?.field;
  if (field === "node_index" && (nodes?.length !== cues.length || !nodes.every(n => n.id))) return beats;
  if (!["key_point_index", "focus_index", "node_index"].includes(field) || cues.length < 2 || cues.length > 6 ||
      cues.some((cue, i) => !cue || cue.field !== field || cue.index !== i ||
        !integer(cue.frame) || !integer(cue.word_index) ||
        cue.frame < beats[0].start_frame || cue.frame >= beats[beats.length - 1].end_frame ||
        (i > 0 && (cue.frame <= cues[i - 1].frame || cue.word_index <= cues[i - 1].word_index)))) {
    throw new Error("Invalid narration cues");
  }
  return beats.flatMap(beat => {
    const starts = [beat.start_frame, ...cues.filter(c => c.frame > beat.start_frame && c.frame < beat.end_frame).map(c => c.frame)];
    return starts.map((start, i) => {
      const current = cues.filter(c => c.frame <= start).pop();
      return {
        ...beat, start_frame: start, end_frame: starts[i + 1] ?? beat.end_frame,
        spoken_focus: true,
        action: current?.action,
        focal_target: field === "node_index" ? {
          ...beat.focal_target,
          active_node_id: current && nodes?.[current.index]?.id,
          revealed_node_ids: nodes?.slice(0, current ? current.index + 1 : 0).map(n => n.id),
        } : { ...beat.focal_target, [field]: current?.index },
      };
    });
  });
}
