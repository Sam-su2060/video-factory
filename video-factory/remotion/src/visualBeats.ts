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
    claim_id?: string; source_id?: string; quote_text?: string; stat_value?: string };
  camera_motion?: CameraMotion;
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
    if ((beat.word_start_index !== undefined || beat.word_end_index !== undefined) && (!integer(beat.word_start_index) || !integer(beat.word_end_index) ||
        beat.word_end_index < beat.word_start_index)) throw new Error("Invalid beat word range");
  }
  if (cursor !== range.end_frame) throw new Error("Incomplete visual beat coverage");
};

export const activeVisualBeat = (beats: VisualBeat[] | undefined, frame: number) =>
  beats?.find(beat => frame >= beat.start_frame && frame < beat.end_frame);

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
