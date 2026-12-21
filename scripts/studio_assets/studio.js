const STUDIO_HEADERS = { "Content-Type": "application/json", "X-Video-Factory-Studio": "1" };
let defaultsData = {};
let optionsData = {};
let selectedJobId = "";
let selectedJobData = null;
let uploadFormDirty = false;
let activeVariant = "std";
let pollTimer = null;
let defaultsFormTouched = false;
let planRevision = 0;
let activeTopicFilter = "candidate";
let visiblePage = "create";
let recentJobs = [];
let jobRequest = 0;
let createAudiencePreset = "default";
const topicAudienceChoices = {};
const FALLBACK_AUDIENCE_PRESETS = [
  { id: "default", label: "Default", description: "Use your saved Studio default audience", audience: "" },
  { id: "general_public", label: "General Public", description: "Everyday users — plain English, relatable real-world impact, no code or unexplained jargon", audience: "General public and everyday users — plain English, relatable real-world impact, everyday analogies, avoid code and unexplained jargon" },
  { id: "tech_curious", label: "Tech Curious", description: "Curious general viewers — clear big-picture concepts and practical takeaways", audience: "Tech-curious general viewers and creators — clear big-picture concepts, practical takeaways, explain technical terms simply" },
  { id: "builders", label: "Builders", description: "Developers and AI builders — practical workflows, real trade-offs, and concrete examples", audience: "Software developers and AI builders — practical workflows, real-world trade-offs, and concrete examples" },
  { id: "deep_tech", label: "Deep Tech", description: "Senior engineers — deep architecture, benchmarks, and production trade-offs", audience: "Senior engineers and technical specialists — deep architecture, benchmarks, system internals, and production trade-offs" }
];

function getAudiencePresets() {
  const list = optionsData.audience_presets;
  return (Array.isArray(list) && list.length) ? list : FALLBACK_AUDIENCE_PRESETS;
}

function getAudiencePresetById(id) {
  const presets = getAudiencePresets();
  return presets.find(p => p.id === id) || presets[0];
}

function audienceLabelForValue(raw) {
  const txt = String(raw || "").trim();
  if (!txt) return "";
  const match = getAudiencePresets().find(p => p.audience && p.audience === txt);
  return match ? match.label : (txt.length > 36 ? txt.slice(0, 35) + "…" : txt);
}

function buildAudienceBar(selectedId, onSelect) {
  const bar = el("div", { className: "aud-bar" });
  bar.appendChild(el("span", { className: "aud-label" }, "Audience"));
  for (const preset of getAudiencePresets()) {
    const btn = el("button", {
      type: "button",
      className: "aud-btn" + (preset.id === selectedId ? " active" : ""),
      title: preset.description || preset.label
    }, preset.label);
    btn.dataset.audiencePreset = preset.id;
    btn.setAttribute("aria-pressed", String(preset.id === selectedId));
    btn.onclick = () => {
      for (const sibling of btn.parentElement.querySelectorAll(".aud-btn")) {
        sibling.setAttribute("aria-pressed", String(sibling === btn));
        sibling.classList.toggle("active", sibling.dataset.audiencePreset === preset.id);
      }
      onSelect(preset);
    };
    bar.appendChild(btn);
  }
  return bar;
}

function renderCreateAudienceBar() {
  const host = document.getElementById("create-audience-bar");
  if (!host) return;
  host.replaceChildren();
  const bar = buildAudienceBar(createAudiencePreset, (preset) => {
    createAudiencePreset = preset.id;
    invalidatePlan();
    const defInput = document.getElementById("def_audience");
    if (defInput) {
      defInput.value = preset.id === "default" ? String(defaultsData.audience || "") : preset.audience;
      defaultsFormTouched = true;
    }
    renderSettingsSummary();
  });
  host.append(...bar.childNodes);
}

function safeHttpUrl(raw) {
  try {
    const parsed = new URL(String(raw || ""));
    if (parsed.protocol === "https:" || parsed.protocol === "http:") return parsed.href;
  } catch (_err) {}
  return "";
}

function el(tag, props, text) {
  const node = document.createElement(tag);
  if (props) Object.assign(node, props);
  if (text !== undefined) node.textContent = text;
  return node;
}

function parseJobIdFromPath() {
  const m = window.location.pathname.match(/^\/jobs\/(job_[0-9a-f]{8})\/?$/);
  return m ? m[1] : "";
}

function showPage(page, path, push = true) {
  visiblePage = page;
  if (push && location.pathname + location.hash !== path) history.pushState(null, "", path);
  for (const section of document.querySelectorAll("[data-page]")) section.hidden = section.dataset.page !== page;
  for (const link of document.querySelectorAll(".nav a")) {
    if (link.dataset.route === page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (page !== "videos") document.getElementById("video-player").pause();
  document.getElementById("studio-tools").open = false;
  document.title = document.querySelector("[data-page]:not([hidden]) h1").textContent + " · Video Factory Studio";
  if (push) {
    document.getElementById("main").focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

function openWorkspace(page, push = true) {
  const jobId = page === "videos" && (push ? selectedJobId : parseJobIdFromPath());
  const path = jobId ? "/jobs/" + jobId : page === "create" ? "/" : "/#" + page;
  showPage(page, path, push);
  if (page === "videos") {
    if (jobId && selectedJobData?.job_id !== jobId) selectJob(jobId, false);
    else if (!selectedJobId && recentJobs.length) selectJob(recentJobs[0].job_id, false);
    refreshJobs().catch(() => { document.getElementById("preview-subtitle").textContent = "Could not refresh recent jobs."; });
  }
}

function followLocation() {
  const hash = location.hash.slice(1);
  openWorkspace(parseJobIdFromPath() ? "videos" : (["topics", "videos", "style-playbook"].includes(hash) ? hash : "create"), false);
}

for (const link of document.querySelectorAll("a[data-route]")) {
  link.addEventListener("click", event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
    event.preventDefault();
    openWorkspace(link.dataset.route);
  });
}
window.addEventListener("popstate", followLocation);
document.querySelector(".skip").onclick = event => {
  event.preventDefault();
  document.getElementById("main").focus();
};
const toolsMenu = document.getElementById("studio-tools");
document.addEventListener("click", event => { if (!toolsMenu.contains(event.target)) toolsMenu.open = false; });
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && toolsMenu.open) {
    toolsMenu.open = false;
    toolsMenu.querySelector("summary").focus();
  }
});

function buildFieldControl(spec, value) {
  const wrap = el("div");
  const lbl = el("label", { htmlFor: "def_" + spec.key }, spec.label);
  let ctrl;
  if (spec.type === "bool") {
    ctrl = el("select", { id: "def_" + spec.key });
    ctrl.append(el("option", { value: "true" }, "On"), el("option", { value: "false" }, "Off"));
    ctrl.value = value ? "true" : "false";
  } else if (spec.type === "model_select") {
    ctrl = el("select", { id: "def_" + spec.key });
    const known = new Set();
    for (const opt of spec.options) {
      known.add(String(opt.value));
      ctrl.append(el("option", { value: String(opt.value) }, opt.label));
    }
    ctrl.append(el("option", { value: "__custom__" }, "Custom OpenRouter ID..."));
    const strVal = String(value ?? "");
    const customInput = el("input", {
      type: "text",
      id: "def_" + spec.key + "_custom",
      placeholder: "provider/model-slug (e.g. google/gemini-3.8-flash)",
      style: "margin-top:6px;",
    });
    if (known.has(strVal)) {
      ctrl.value = strVal;
      customInput.classList.add("hidden");
    } else {
      ctrl.value = "__custom__";
      customInput.value = strVal;
    }
    ctrl.onchange = () => {
      if (ctrl.value === "__custom__") customInput.classList.remove("hidden");
      else customInput.classList.add("hidden");
    };
    wrap.append(lbl, ctrl, customInput);
    return wrap;
  } else if (spec.type === "select") {
    ctrl = el("select", { id: "def_" + spec.key });
    for (const opt of spec.options) {
      ctrl.append(el("option", { value: String(opt.value) }, opt.label));
    }
    ctrl.value = String(value ?? "");
    if (ctrl.value !== String(value ?? "") && String(value ?? "")) {
      ctrl.append(el("option", { value: String(value) }, String(value)));
      ctrl.value = String(value);
    }
  } else if (spec.type === "textarea") {
    ctrl = el("textarea", { id: "def_" + spec.key, style: "min-height:56px;" });
    ctrl.value = String(value ?? "");
  } else {
    ctrl = el("input", { type: "text", id: "def_" + spec.key });
    ctrl.value = String(value ?? "");
  }
  wrap.append(lbl, ctrl);
  return wrap;
}

function fieldSpecs() {
  const voices = (optionsData.voices || []).map(v => ({
    value: v, label: v.replace(/^[ab][fm]_/, "").replace(/^./, c => c.toUpperCase())
  }));
  const frameColors = optionsData.frame_colors || ["purple", "cyan", "emerald", "blue", "amber", "rose", "theme", "none"];
  const efforts = optionsData.reasoning_efforts || ["", "minimal", "low", "medium", "high", "none", "xhigh"];
  return [
    { key: "aspect_ratio", label: "Aspect Ratio", type: "select", options: [
      { value: "16:9", label: "16:9 (Landscape YouTube)" }, { value: "9:16", label: "9:16 (Vertical YouTube Short)" }
    ]},
    { key: "target_duration_seconds", label: "Duration", type: "select", num: true, options: [
      { value: 0, label: "Auto · by topic" }, { value: 45, label: "45s (Short)" }, { value: 60, label: "60s (1 min / Short)" }, { value: 90, label: "90s (1.5 min)" },
      { value: 120, label: "120s (2 min)" }, { value: 180, label: "180s (3 min)" }, { value: 240, label: "240s (4 min)" },
      { value: 300, label: "300s (5 min)" }, { value: 420, label: "420s (7 min)" }, { value: 600, label: "600s (10 min)" }
    ]},
    { key: "tts_voice", label: "Kokoro voice", type: "select", options: [{ value: "", label: "Server default" }, ...voices] },
    { key: "tts_speed", label: "Narration speed", type: "select", floatNum: true, options: [
      { value: 0, label: "Server default" }, { value: 0.85, label: "0.85x (Slow)" }, { value: 0.95, label: "0.95x (Relaxed)" },
      { value: 1.0, label: "1.0x (Natural)" }, { value: 1.1, label: "1.1x (Crisp)" }, { value: 1.2, label: "1.2x (Energetic)" },
      { value: 1.3, label: "1.3x (Fast)" }
    ]},
    { key: "tts_provider", label: "Voice provider", type: "select", options: [
      { value: "", label: "auto (Kokoro)" }, { value: "kokoro", label: "kokoro" },
      { value: "openai", label: "openai" }, { value: "edge-tts", label: "edge-tts" }
    ]},
    { key: "spine_template", label: "Story structure", type: "select", options: (optionsData.spine_templates || []).map(v => ({ value: v, label: v ? v.replaceAll("_", " ") : "Auto" })) },
    { key: "visual_focus", label: "Visual Focus", type: "select", options: (optionsData.visual_focus || []).map(v => ({ value: v, label: v ? v.replaceAll("_", " ") : "Auto" })) },
    { key: "theme_palette", label: "Theme Palette", type: "select", options: (optionsData.theme_palettes || []).map(v => ({ value: v, label: v ? v.replaceAll("_", " ") : "Auto" })) },
    { key: "frame_color", label: "Video Frame Color", type: "select", options: frameColors.map(v => ({ value: v, label: v === "theme" ? "Match theme" : v })) },
    { key: "script_model", label: "Writing model", type: "model_select", options: (optionsData.script_models || []).map(v => ({ value: v, label: v || "Server default" })) },
    { key: "reasoning_effort", label: "Reasoning Effort", type: "select", options: efforts.map(v => ({ value: v, label: v || "auto (low)" })) },
    { key: "research_mode", label: "Web Research", type: "select", options: (optionsData.research_modes || []).map(v => ({ value: v, label: v === "auto" ? "Auto · by topic" : v })) },
    { key: "motion_mode", label: "Motion Graphics", type: "select", options: (optionsData.motion_modes || ["auto", "on", "off"]).map(v => ({ value: v, label: v === "auto" ? "Auto · by topic" : v })) },
    { key: "three_d_mode", label: "3D Architecture Scenes", type: "select", options: (optionsData.three_d_modes || ["auto", "on", "off"]).map(v => ({ value: v, label: v === "auto" ? "Auto · when supported" : v })) },
    { key: "diagram_engine", label: "Diagram Engine", type: "select", options: (optionsData.diagram_engines || ["auto", "remotion_elk", "drawio", "off"]).map(v => ({ value: v, label: v === "auto" ? "Auto · by topic" : v })) },
    { key: "thumbnail_mode", label: "Thumbnail Style", type: "select", options: (optionsData.thumbnail_modes || ["remotion_data", "metric_contrast", "blueprint_schematic", "editorial_poster", "ai_hybrid", "bold_banner", "split_vs", "remotion_template", "auto"]).map(v => ({
      value: v,
      label: ({
        auto: "Auto · by topic", remotion_data: "Auto · data layouts",
        metric_contrast: "Before and after", blueprint_schematic: "Architecture diagram",
        editorial_poster: "Editorial poster", ai_hybrid: "AI artwork with text",
        bold_banner: "Bold headline", split_vs: "Side-by-side comparison", remotion_template: "Studio vector card"
      })[v] || v
    })) },
    { key: "captions_enabled", label: "Burned-in captions", type: "bool" },
    { key: "background_music", label: "Background Music", type: "bool" },
    { key: "draft", label: "Fast Draft Mode", type: "bool" },
    { key: "youtube_category_id", label: "YouTube Category ID", type: "select", options: [
      { value: "28", label: "28 (Science & Tech)" }, { value: "27", label: "27 (Education)" },
      { value: "26", label: "26 (Howto & Style)" }, { value: "25", label: "25 (News & Politics)" }, { value: "22", label: "22 (People & Blogs)" }
    ]},
    { key: "caption_language", label: "Subtitle Language", type: "text" },
    { key: "caption_name", label: "Subtitle Label", type: "text" },
    { key: "upload_thumbnail", label: "Upload Thumbnail", type: "bool" },
    { key: "upload_captions", label: "Upload YouTube CC (.srt)", type: "bool" },
    { key: "audience", label: "Custom audience", type: "text" },
    { key: "tone", label: "Brand Tone", type: "text" },
    { key: "presenter", label: "Presenter / Channel", type: "text" },
    { key: "call_to_action", label: "Outro CTA", type: "text" },
    { key: "description_footer", label: "Description Footer", type: "textarea" }
  ];
}

function collectDefaultsForm() {
  const out = {};
  for (const spec of fieldSpecs()) {
    const input = document.getElementById("def_" + spec.key);
    if (!input) continue;
    if (spec.type === "bool") out[spec.key] = input.value === "true";
    else if (spec.type === "model_select") {
      if (input.value === "__custom__") {
        const customEl = document.getElementById("def_" + spec.key + "_custom");
        out[spec.key] = customEl ? customEl.value.trim() : "";
      } else {
        out[spec.key] = input.value;
      }
    }
    else if (spec.num) out[spec.key] = Number(input.value);
    else if (spec.floatNum) out[spec.key] = Number(input.value);
    else out[spec.key] = input.value;
  }
  return out;
}

function collectChangedOverrides() {
  if (!defaultsFormTouched) return {};
  const form = collectDefaultsForm();
  const changed = {};
  for (const [key, val] of Object.entries(form)) {
    if (defaultsData[key] !== val) changed[key] = val;
  }
  return changed;
}

const quickSettings = ["target_duration_seconds", "captions_enabled", "tts_voice", "tts_speed"];
const settingGroups = [
  ["Story & visuals", ["spine_template", "visual_focus", "theme_palette", "frame_color", "motion_mode", "three_d_mode", "diagram_engine", "thumbnail_mode"]],
  ["Writing & research", ["audience", "tone", "script_model", "reasoning_effort", "research_mode"]],
  ["Audio & branding", ["tts_provider", "background_music", "presenter", "call_to_action", "description_footer"]],
  ["Export & upload defaults", ["draft", "youtube_category_id", "caption_language", "caption_name", "upload_thumbnail", "upload_captions"]]
];

function renderSettingsSummary() {
  const changes = collectChangedOverrides();
  const settings = { ...defaultsData, ...changes };
  const short = settings.aspect_ratio === "9:16";
  for (const button of document.querySelectorAll("[data-format]")) {
    button.setAttribute("aria-pressed", String(button.dataset.format === settings.aspect_ratio));
  }
  document.getElementById("duration-hint").textContent = settings.target_duration_seconds
    ? "Fixed target. Actual length depends on the narration."
    : short ? "Auto chooses 45–90 seconds for a Short." : "Auto chooses 1–10 minutes based on the topic.";
  const preset = getAudiencePresetById(createAudiencePreset);
  document.getElementById("audience-hint").textContent = createAudiencePreset === "default"
    ? (settings.audience || "Studio uses your saved audience when available.")
    : preset.description;
  const labels = { spine_template: "Story", visual_focus: "Focus", theme_palette: "Theme", research_mode: "Research",
    motion_mode: "Motion", three_d_mode: "3D", diagram_engine: "Diagrams" };
  const fixed = Object.entries(labels).filter(([key]) => settings[key] && settings[key] !== "auto");
  document.getElementById("defaults-summary").textContent = fixed.length
    ? "Fixed · " + fixed.map(([, name]) => name).join(", ")
    : "Story, visuals and research on Auto";
  const shared = fieldSpecs().filter(spec => spec.key in changes && !["audience", "aspect_ratio"].includes(spec.key));
  document.getElementById("topic-settings").textContent = shared.length
    ? "Direct generation also uses your edits in Create for " + shared.map(spec => spec.label).join(", ") + "."
    : "";
  const count = Object.keys(changes).length;
  document.getElementById("edit-state").textContent = count
    ? `${count} change${count === 1 ? "" : "s"} · ${document.getElementById("chk-save-on-run").checked ? "Will save for future videos" : "This video only"}`
    : "Using Studio defaults";
}

document.getElementById("chk-save-on-run").onchange = renderSettingsSummary;
for (const button of document.querySelectorAll("[data-format]")) {
  button.onclick = () => {
    const select = document.getElementById("def_aspect_ratio");
    select.value = button.dataset.format;
    select.dispatchEvent(new Event("change", { bubbles: true }));
  };
}

function syncDurationOptions() {
  const short = document.getElementById("def_aspect_ratio").value === "9:16";
  const duration = document.getElementById("def_target_duration_seconds");
  for (const opt of duration.options) {
    const sec = Number(opt.value);
    opt.hidden = opt.disabled = sec > 0 && (short ? sec < 45 || sec > 90 : sec < 60);
    if (opt.disabled && opt.selected) duration.value = "0";
  }
}

function renderDefaults() {
  invalidatePlan();
  const host = document.getElementById("create-options");
  const quick = document.getElementById("quick-fields");
  const advanced = document.getElementById("defaults-fields");
  const specs = new Map(fieldSpecs().map(spec => [spec.key, spec]));
  const field = key => buildFieldControl(specs.get(key), defaultsData[key]);
  const format = field("aspect_ratio");
  format.hidden = true;
  quick.replaceChildren(format, ...quickSettings.map(field));
  advanced.replaceChildren();
  for (const [name, keys] of settingGroups) {
    const group = el("fieldset");
    group.appendChild(el("legend", null, name));
    const controls = el("div", { className: "grid-2" });
    controls.append(...keys.map(field));
    group.appendChild(controls);
    advanced.appendChild(group);
  }
  defaultsFormTouched = false;
  createAudiencePreset = "default";
  renderCreateAudienceBar();
  syncDurationOptions();
  renderSettingsSummary();
  if (!host.dataset.dirtyBound) {
    host.dataset.dirtyBound = "1";
    const update = event => {
      if (!event.target.id.startsWith("def_")) return;
      defaultsFormTouched = true;
      if (event.target.id === "def_aspect_ratio") syncDurationOptions();
      if (event.target.id === "def_audience") {
        createAudiencePreset = "default";
        renderCreateAudienceBar();
      }
      invalidatePlan();
      renderSettingsSummary();
    };
    host.addEventListener("input", update);
    host.addEventListener("change", update);
  }
}

async function loadDefaults() {
  const resp = await fetch("/api/defaults");
  const data = await resp.json();
  defaultsData = data.defaults || {};
  optionsData = data.options || {};
  document.getElementById("defaults-badge").textContent = data.updated_at ? "Defaults: saved" : "Defaults: built-in";
  const tg = document.getElementById("tg-badge");
  tg.textContent = data.telegram_configured ? "Telegram: ready" : "Telegram: not configured";
  tg.className = "badge " + (data.telegram_configured ? "ok" : "warn");
  const kLink = document.getElementById("kokoro-link");
  kLink.href = data.kokoro_gallery_url || "#";
  renderDefaults();
}

function jobState(job) {
  if (job.status === "failed") return ["err", "failed"];
  if (job.status !== "completed") return ["warn", job.status];
  const review = job.delivery_review?.state;
  return review === "needs_review" ? ["warn", "needs review"] : review === "ready" ? ["ok", "ready"] : ["ok", "completed"];
}

function filterRecentJobs(jobs, query) {
  const term = query.trim().toLowerCase();
  return jobs.filter(job => [job.topic, job.job_id, job.status, jobState(job)[1]].some(value =>
    String(value || "").toLowerCase().includes(term)));
}

function renderJobList() {
  const host = document.getElementById("job-list");
  const query = document.getElementById("job-search").value;
  const jobs = filterRecentJobs(recentJobs, query);
  const focusedId = host.contains(document.activeElement) && document.activeElement.dataset.job;
  host.replaceChildren();
  if (!jobs.length) {
    host.appendChild(el("div", { className: "subtitle" }, query ? "No matching videos." : "No videos yet. Create your first video to see it here."));
    return;
  }
  for (const job of jobs) {
    const row = el("button", { type: "button", className: "job-item" });
    row.dataset.job = job.job_id;
    if (job.job_id === selectedJobId) row.setAttribute("aria-current", "true");
    const [state, stateLabel] = jobState(job);
    const info = el("span", { className: "row" });
    info.append(el("span", { className: "badge " + state }, stateLabel),
                el("span", { className: "subtitle" }, job.aspect_ratio === "9:16" ? "9:16 Short" : "16:9"));
    row.append(el("strong", null, job.topic || "(Untitled)"), info, el("span", { className: "job-id" }, job.job_id));
    row.onclick = () => selectJob(job.job_id);
    host.appendChild(row);
    if (focusedId === job.job_id) row.focus({ preventScroll: true });
  }
}

document.getElementById("job-search").addEventListener("input", renderJobList);

async function refreshJobs() {
  const resp = await fetch("/api/jobs");
  if (!resp.ok) throw new Error("Could not load videos");
  const data = await resp.json();
  recentJobs = data.jobs || [];
  renderJobList();
  if (visiblePage === "videos" && !selectedJobId && recentJobs.length) {
    await selectJob(recentJobs[0].job_id, false);
  }
}

async function selectJob(jobId, updateUrl = true) {
  const request = ++jobRequest;
  const prevJobId = selectedJobData?.job_id;
  const panel = document.getElementById("preview-panel");
  const subtitle = document.getElementById("preview-subtitle");
  if (updateUrl) {
    showPage("videos", "/jobs/" + jobId);
    panel.focus({ preventScroll: true });
    if (window.matchMedia("(max-width: 800px)").matches) panel.scrollIntoView({ block: "start" });
  }
  selectedJobId = jobId;
  if (prevJobId !== jobId) {
    selectedJobData = null;
    uploadFormDirty = false;
    activeVariant = "std";
    document.getElementById("video-player").pause();
    document.getElementById("preview-body").classList.add("hidden");
    document.getElementById("preview-title").textContent = "Loading video…";
    subtitle.textContent = "";
    document.getElementById("preview-badges").replaceChildren();
    document.getElementById("upload-status").textContent = "";
    document.getElementById("thumb-status").textContent = "";
    document.getElementById("thumb-edit-drawer").classList.add("hidden");
    for (const section of panel.querySelectorAll("details")) section.open = false;
    renderJobList();
  }
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
  let job;
  try {
    const resp = await fetch("/api/jobs/" + encodeURIComponent(jobId));
    if (request !== jobRequest) return;
    if (resp.status === 404) {
      selectedJobData = null;
      document.getElementById("video-player").pause();
      document.getElementById("preview-badges").replaceChildren();
      document.getElementById("preview-title").textContent = "Video not found";
      subtitle.textContent = "";
      document.getElementById("preview-body").classList.add("hidden");
      return;
    }
    if (!resp.ok) throw new Error("Could not load video");
    job = (await resp.json()).job;
  } catch (_error) {
    if (request !== jobRequest) return;
    if (!selectedJobData) document.getElementById("preview-title").textContent = "Video unavailable";
    subtitle.textContent = "Could not refresh this video. Select it again to retry.";
    return;
  }
  if (request !== jobRequest) return;
  document.getElementById("preview-title").textContent = job.topic || job.job_id;
  subtitle.textContent = [
    job.job_id, job.stage && job.stage !== job.status && job.stage.replaceAll("_", " "),
    job.measured_duration_seconds && `${job.measured_duration_seconds}s recorded`,
    job.requested_duration_seconds && `${job.requested_duration_seconds}s target`
  ].filter(Boolean).join(" · ");
  document.getElementById("quality-summary").textContent =
    job.av_review_status ? "AV review · " + job.av_review_status : "";

  const badges = document.getElementById("preview-badges");
  const [state, stateLabel] = jobState(job);
  badges.replaceChildren(el("span", { className: "badge " + state }, stateLabel));
  const reasons = job.delivery_review?.state === "needs_review" ? job.delivery_review.reasons : [];
  document.getElementById("delivery-banner").classList.toggle("hidden", !reasons.length);
  document.getElementById("delivery-reasons").replaceChildren(...reasons.map(reason => el("li", null, reason.message)));
  if (job.aspect_ratio === "9:16") {
    badges.appendChild(el("span", { className: "badge short" }, "9:16 Short"));
  }
  const deliveryLink = safeHttpUrl(job.delivery?.youtube?.url);
  if (deliveryLink && job.delivery.youtube.video_id) {
    badges.appendChild(el("a", {
      className: "badge ok",
      href: deliveryLink,
      target: "_blank",
      rel: "noopener"
    }, "YouTube: " + job.delivery.youtube.video_id));
  }

  document.getElementById("preview-body").classList.remove("hidden");
  document.getElementById("thumbnail-tools").hidden = job.status !== "completed";
  document.getElementById("upload-tools").hidden = job.status !== "completed";
  const qcPills = document.getElementById("qc-pills");
  qcPills.replaceChildren(
    el("span", { className: "pill" }, "Visuals · " + job.qc.quality_diagnostic_status),
    el("span", { className: "pill" }, "Audio mix · " + job.qc.mix_diagnostic_status),
    el("span", { className: "pill" }, "Text · " + job.qc.final_text_check_status),
    el("span", { className: "pill" }, "Upload checks · " + job.qc.upload_qc_status),
    el("span", { className: "pill" }, "Burned-in captions · " + (job.captions_enabled ? "on" : "off")),
    el("span", { className: "pill" }, "Subtitles · " + (job.artifacts.subtitles_ready ? "ready" : "none")),
    el("span", { className: "pill" }, "Frame · " + (job.frame_color || "purple")),
    el("span", { className: "pill" }, "3D · " + (job.three_scene_rendered ? "rendered" : (job.three_pilot_enabled ? "requested (skipped)" : "off")))
  );
  if (job.visual_focus) {
    qcPills.appendChild(el("span", { className: "pill" }, "Focus · " + job.visual_focus));
  }
  if (job.audience) {
    qcPills.appendChild(el("span", { className: "pill" }, "Audience · " + audienceLabelForValue(job.audience)));
  }
  renderPlan(document.getElementById("job-plan"), job.decision_plan, false);
  if (job.local_alignment) {
    const a = job.local_alignment;
    qcPills.appendChild(el("span", { className: "pill" }, `WhisperX · ${a.aligned}/${a.total} sections`));
  }
  if (job.av_review_status) qcPills.appendChild(el("span", { className: "pill" }, "AV review · " + job.av_review_status));
  const speech = {review: "Check spoken values", unmeasured: "Speech unverified",
    no_discrepancy: "No speech mismatch detected", not_applicable: "No speech targets"};
  if (speech[job.speech_check_status]) qcPills.appendChild(el("span", {className: "pill"}, speech[job.speech_check_status]));
  if (job.variety) {
    const labels = {opening_layout: "Opening layout", opening_action: "Opening line", thumbnail: "Thumbnail",
      palette: "Palette", design: "Design"};
    for (const [key, label] of Object.entries(labels)) {
      const choice = job.variety[key];
      if (choice) qcPills.appendChild(el("span", {className: "pill"}, label + " · " + choice.replaceAll("_", " ")));
    }
    const similarity = job.variety.sequence_similarity;
    if (similarity != null) qcPills.appendChild(el("span", {className: "pill"},
      "Closest scene order · " + Math.round(similarity * 100) + "%"));
  }
  const take = job.narration;
  if (take?.words_per_minute) qcPills.appendChild(el("span", {className: "pill"}, take.words_per_minute + " words/min"));
  if (take?.fast_sections) qcPills.appendChild(el("span", {className: "pill"}, "Fast sections · " + take.fast_sections));
  if (take?.trailing_silence_seconds != null) qcPills.appendChild(el("span", {className: "pill"}, take.trailing_silence_seconds + "s silent ending"));
  if (job.script_model) {
    qcPills.appendChild(el("span", { className: "pill" }, "Model · " + job.script_model + (job.reasoning_effort ? " (" + job.reasoning_effort + ")" : "")));
  }
  if (job.verification && job.verification.status) {
    const v = job.verification;
    qcPills.appendChild(el("span", { className: "pill" }, "Verification · " + v.status + " (" + v.remaining_errors + " err, " + v.attempts + " tries)"));
  }

  selectedJobData = job;
  const seo = job.seo || {};
  document.getElementById("seo-pinned").textContent = seo.pinned_comment || "(none)";

  const populateUploadForm = (forceReset = false) => {
    if (uploadFormDirty && !forceReset) return;
    const titleInput = document.getElementById("yt-edit-title");
    const descInput = document.getElementById("yt-edit-desc");
    const tagsInput = document.getElementById("yt-edit-tags");
    const catSelect = document.getElementById("yt-edit-category");
    const capLangInput = document.getElementById("yt-edit-cap-lang");
    const capNameInput = document.getElementById("yt-edit-cap-name");
    const chkThumb = document.getElementById("yt-chk-thumb");
    const chkCaps = document.getElementById("yt-chk-captions");
    const chkKids = document.getElementById("yt-chk-kids");
    titleInput.value = (seo.youtube_title || job.topic || "").slice(0, 100);
    descInput.value = (seo.youtube_description || "").slice(0, 5000);
    tagsInput.value = (seo.youtube_tags || []).join(", ").slice(0, 500);
    const catVal = String(defaultsData.youtube_category_id || "28");
    if ([...catSelect.options].some(o => o.value === catVal)) catSelect.value = catVal;
    capLangInput.value = defaultsData.caption_language || "en";
    capNameInput.value = defaultsData.caption_name || "English";
    chkThumb.checked = Boolean(defaultsData.upload_thumbnail !== false && job.artifacts.thumbnail_ready);
    chkThumb.disabled = !job.artifacts.thumbnail_ready;
    chkCaps.checked = Boolean(defaultsData.upload_captions !== false && job.artifacts.subtitles_ready);
    chkCaps.disabled = !job.artifacts.subtitles_ready;
    chkKids.checked = false;
    document.getElementById("yt-title-count").textContent = `${titleInput.value.length} / 100`;
    document.getElementById("yt-desc-count").textContent = `${descInput.value.length} / 5000`;
    uploadFormDirty = false;
  };
  populateUploadForm(prevJobId !== jobId);

  const tm = job.thumbnail_meta || {};
  const thumbMetaEl = document.getElementById("thumb-meta-text");
  if (tm.mode) {
    const kb = tm.size_bytes ? `${Math.round(tm.size_bytes / 1024)} KB` : "";
    const parts = [tm.layout && tm.layout !== tm.mode ? `${tm.mode} (${tm.layout})` : tm.mode];
    if (tm.model) parts.push(tm.model);
    if (kb) parts.push(kb);
    if (tm.fallback_used) parts.push("fallback");
    thumbMetaEl.textContent = parts.join(" · ");
  } else {
    thumbMetaEl.textContent = "Hybrid AI topic artwork + crisp typography (1280x720, <2 MiB PNG)";
  }
  if (prevJobId !== jobId) {
    document.getElementById("thumb-edit-title").value = tm.title || seo.thumbnail_text || "";
    document.getElementById("thumb-edit-subtitle").value = tm.subtitle || "";
    document.getElementById("thumb-edit-prompt").value = seo.thumbnail_visual_prompt || "";
    document.getElementById("thumb-edit-banner").value = tm.banner_text || seo.thumbnail_banner || "";
    document.getElementById("thumb-edit-callout").value = tm.badge_callout || "";
    document.getElementById("thumb-edit-left").value = tm.left_label || "";
    document.getElementById("thumb-edit-right").value = tm.right_label || "";
    const modeSel = document.getElementById("thumb-edit-mode");
    const desiredMode = tm.mode === "remotion_data" && [...modeSel.options].some(o => o.value === "remotion_data")
      ? "remotion_data"
      : tm.layout && [...modeSel.options].some(o => o.value === tm.layout)
        ? tm.layout
        : (tm.mode && [...modeSel.options].some(o => o.value === tm.mode) ? tm.mode : "remotion_data");
    modeSel.value = desiredMode;
    const fc = tm.frame_color || job.frame_color || defaultsData.frame_color || "purple";
    const frameSel = document.getElementById("thumb-edit-frame");
    frameSel.value = [...frameSel.options].some(o => o.value === fc) ? fc : "purple";
    document.getElementById("chk-thumb-reuse-bg").checked = false;
  }

  const retryBtn = document.getElementById("btn-retry-job");
  const regenBtn = document.getElementById("btn-regenerate-job");
  const errBanner = document.getElementById("job-error-banner");
  const errTitle = document.getElementById("job-error-title");
  const errMsg = document.getElementById("job-error-msg");
  const retryStatusEl = document.getElementById("retry-job-status");
  if (prevJobId !== jobId) {
    retryStatusEl.textContent = "";
    retryStatusEl.classList.add("hidden");
  }
  const isFailed = job.status === "failed";
  const canRegenerate = isFailed || job.status === "completed";
  retryBtn.classList.toggle("hidden", !isFailed);
  regenBtn.classList.toggle("hidden", !canRegenerate);
  retryBtn.disabled = !isFailed;
  regenBtn.disabled = !canRegenerate;
  if (isFailed) {
    errTitle.textContent = job.stage ? "Stopped during " + job.stage.replaceAll("_", " ") : "Generation stopped";
    errMsg.textContent = job.error || "Check the execution log for details.";
    errBanner.classList.remove("hidden");
  } else {
    errBanner.classList.add("hidden");
  }
  renderJobEvents(job.job_id, job.events || [], isFailed && prevJobId !== jobId);

  const player = document.getElementById("video-player");
  player.hidden = !(job.status === "completed" && job.artifacts.video_ready);
  for (const variant of ["std", "yt"]) {
    const btn = document.getElementById("btn-variant-" + variant);
    btn.hidden = player.hidden || !job.artifacts.youtube_video_ready;
    btn.setAttribute("aria-pressed", String(variant === activeVariant));
  }
  player.classList.toggle("shorts-player", job.aspect_ratio === "9:16");
  const createShortBtn = document.getElementById("btn-create-short");
  const shortStatusEl = document.getElementById("short-create-status");
  const companionRow = document.getElementById("companion-jobs-row");
  if (prevJobId !== jobId) {
    shortStatusEl.textContent = "";
    shortStatusEl.classList.add("hidden");
  }
  const canCreateShort = job.status === "completed" && job.aspect_ratio !== "9:16";
  createShortBtn.classList.toggle("hidden", !canCreateShort);
  createShortBtn.disabled = !canCreateShort;
  companionRow.replaceChildren();
  if (Array.isArray(job.companion_jobs) && job.companion_jobs.length) {
    companionRow.appendChild(el("span", { className: "aud-label" }, "Companion:"));
    for (const comp of job.companion_jobs) {
      const label = comp.relation === "parent"
        ? `Open Parent 16:9 (${comp.job_id})`
        : `Open Short ${comp.job_id} (${comp.status})`;
      const btn = el("button", { type: "button", className: "btn secondary sm" }, label);
      btn.onclick = () => selectJob(comp.job_id);
      companionRow.appendChild(btn);
    }
    companionRow.classList.remove("hidden");
  } else {
    companionRow.classList.add("hidden");
  }
  const thumb = document.getElementById("thumb-img");
  const dlMp4 = document.getElementById("link-dl-mp4");
  const dlThumb = document.getElementById("link-dl-thumb");
  const dlSrt = document.getElementById("link-dl-srt");

  if (job.status === "completed" && job.artifacts.video_ready) {
    const suffix = activeVariant === "yt" && job.artifacts.youtube_video_ready ? "?variant=youtube" : "";
    const srcUrl = `/media/${job.job_id}/video.mp4${suffix}`;
    if (!player.dataset.loaded || player.dataset.loaded !== srcUrl) {
      player.replaceChildren();
      player.src = srcUrl;
      if (job.artifacts.subtitles_ready) {
        const track = el("track", {
          kind: "subtitles",
          srclang: defaultsData.caption_language || "en",
          label: defaultsData.caption_name || "Subtitles",
          src: `/media/${job.job_id}/subtitles.vtt`,
          default: false
        });
        player.appendChild(track);
        const disableTracks = () => {
          for (const t of Array.from(player.textTracks || [])) {
            t.mode = "disabled";
          }
        };
        disableTracks();
        player.addEventListener("loadedmetadata", disableTracks, { once: true });
      }
      player.dataset.loaded = srcUrl;
    }
    dlMp4.href = srcUrl;
    dlMp4.classList.remove("hidden");
  } else {
    player.removeAttribute("src");
    player.dataset.loaded = "";
    dlMp4.classList.add("hidden");
  }

  if (job.status === "completed" && job.artifacts.thumbnail_ready) {
    const thumbBust = (tm.sha256 || job.artifacts.thumbnail_sha256 || Date.now()).toString().slice(0, 12);
    thumb.src = `/media/${job.job_id}/thumbnail.png?v=${encodeURIComponent(thumbBust)}`;
    thumb.classList.remove("hidden");
    dlThumb.href = `/media/${job.job_id}/thumbnail.png`;
    dlThumb.classList.remove("hidden");
  } else {
    thumb.classList.add("hidden");
    dlThumb.classList.add("hidden");
  }

  if (job.status === "completed" && job.artifacts.subtitles_ready) {
    dlSrt.href = `/media/${job.job_id}/subtitles.srt`;
    dlSrt.classList.remove("hidden");
  } else {
    dlSrt.classList.add("hidden");
  }

  document.getElementById("btn-variant-yt").disabled = !(job.status === "completed" && job.artifacts.youtube_video_ready);
  document.getElementById("btn-upload-yt").disabled = job.status !== "completed";
  document.getElementById("btn-regen-thumb").disabled = job.status !== "completed";
  document.getElementById("btn-regen-thumb-custom").disabled = job.status !== "completed";

  if (["queued", "processing", "running"].includes(job.status)) {
    pollTimer = setTimeout(() => { selectJob(jobId, false).catch(() => {}); refreshJobs().catch(() => {}); }, 5000);
  }
}

document.getElementById("btn-toggle-defaults").onclick = () => {
  const closed = document.getElementById("defaults-drawer").classList.toggle("hidden");
  document.getElementById("btn-toggle-defaults").setAttribute("aria-expanded", String(!closed));
};
document.getElementById("btn-save-defaults").onclick = async () => {
  const statusEl = document.getElementById("defaults-status");
  statusEl.textContent = "Saving...";
  const resp = await fetch("/api/defaults", { method: "PUT", headers: STUDIO_HEADERS, body: JSON.stringify(collectDefaultsForm()) });
  const data = await resp.json();
  if (!resp.ok) { statusEl.textContent = "Error: " + (data.error || resp.status); return; }
  defaultsData = data.defaults || {};
  renderDefaults();
  document.getElementById("defaults-badge").textContent = "Defaults: saved";
  statusEl.textContent = "Saved!";
};
document.getElementById("btn-reset-defaults").onclick = async () => {
  if (!window.confirm("Replace your saved Studio settings with the built-in defaults?")) return;
  const statusEl = document.getElementById("defaults-status");
  const resp = await fetch("/api/defaults/reset", { method: "POST", headers: STUDIO_HEADERS, body: "{}" });
  const data = await resp.json();
  if (!resp.ok) { statusEl.textContent = "Error: " + (data.error || resp.status); return; }
  defaultsData = data.defaults || {};
  renderDefaults();
  document.getElementById("defaults-badge").textContent = "Defaults: built-in";
  statusEl.textContent = "Reset to built-in defaults";
};
function createBrief() {
  const payload = {
    topic: document.getElementById("topic-input").value.trim(),
    key_points: document.getElementById("keypoints-input").value,
    overrides: collectChangedOverrides()
  };
  if (createAudiencePreset !== "default") payload.audience_preset = createAudiencePreset;
  return payload;
}

function invalidatePlan() {
  planRevision++;
  document.getElementById("plan-preview").classList.add("hidden");
}

function renderPlan(host, plan, preview) {
  host.replaceChildren();
  host.classList.toggle("hidden", !plan);
  if (!plan) return;
  const readable = text => String(text || "").replaceAll("_", " ");
  const onOff = value => value ? "On" : "Off";
  const fallback = { provider_failed: "AI call failed", truncated: "AI plan hit its token limit", invalid_response: "invalid AI response",
    timeout: "AI request timed out", rate_limited: "AI rate limit reached", disabled: "AI director disabled", unavailable: "AI director unavailable" };
  const origin = plan.source === "llm_validated" ? (plan.reused ? "Saved AI plan" : "AI plan") : "Rules-based plan" + (fallback[plan.triage_status] ? " · " + fallback[plan.triage_status] : "");
  host.appendChild(el("strong", null, `${preview ? "Local estimate" : origin} · ${readable(plan.request_category)}`));
  if (preview) host.appendChild(el("div", { className: "subtitle" }, "No job or AI call. Generation can refine Auto choices using AI, recent videos and available services."));
  if (plan.visual_demonstration) host.appendChild(el("p", null, plan.visual_demonstration));
  const grid = el("div", { className: "plan-grid" });
  const fixed = plan.overridden_by_user || {};
  const durationSource = { ai: "AI", brief: "brief", requested: "fixed", architect: "storyboard", default: "default" };
  for (const [key, label, value] of [
    ["target_duration_seconds", "Target", plan.effective_duration_seconds && plan.effective_duration_seconds + "s"],
    ["spine_template", "Story", plan.effective_spine],
    ["visual_focus", "Focus", plan.effective_visual_focus || "Balanced"],
    ["research_enabled", "Research", onOff(plan.effective_research_enabled)],
    ["motion_mode", "Motion", onOff(plan.effective_motion_enabled)],
    ["three_d_mode", "3D", onOff(plan.effective_three_pilot_enabled)],
    ["diagram_engine", "Diagrams", plan.effective_diagram_engine],
    ["theme_palette", "Palette", plan.effective_theme_palette],
    ["design_system", "Design", plan.effective_design_system],
  ]) {
    if (!value) continue;
    const cell = el("div");
    const source = key === "target_duration_seconds" && durationSource[plan.duration_source];
    cell.append(el("small", { className: fixed[key] ? "fixed" : "" }, label + " · " + (source || (fixed[key] ? "fixed" : "auto"))),
                el("span", null, readable(value)));
    grid.appendChild(cell);
  }
  host.appendChild(grid);
  const scopes = plan.matched_style_scopes || [];
  if (scopes.length) host.appendChild(el("p", { className: "subtitle" }, "Matching YouTube guidance · " + scopes.map(readable).join(", ")));
  const reasons = Object.entries(plan.rationale || {}).filter(([, reason]) => reason);
  if (reasons.length) {
    const details = el("details");
    details.appendChild(el("summary", null, "Why these choices?"));
    const labels = { duration: "Target", motion: "Motion", three_d: "3D", diagram_engine: "Diagrams", research: "Research", visual_focus: "Focus" };
    for (const [key, reason] of reasons) details.appendChild(el("p", null, (labels[key] || key) + " · " + reason));
    host.appendChild(details);
  }
}

async function previewPlan(scrollToPlan = true) {
  const host = document.getElementById("plan-preview");
  const revision = ++planRevision;
  const payload = createBrief();
  host.classList.remove("hidden");
  if (!payload.topic) { host.textContent = "Enter a video topic first."; return; }
  host.textContent = "Checking the brief…";
  try {
    const resp = await fetch("/api/jobs/plan", { method: "POST", headers: STUDIO_HEADERS, body: JSON.stringify(payload) });
    const data = await resp.json();
    if (revision !== planRevision) return;
    if (!resp.ok) { host.textContent = "Check your settings · " + (data.error || resp.status); return; }
    renderPlan(host, data.decision_plan, true);
    if (scrollToPlan && visiblePage === "create") {
      const actions = document.querySelector(".create-actions");
      if (actions.getBoundingClientRect().bottom > window.innerHeight) host.scrollIntoView({ block: "start" });
    }
  } catch (_err) {
    if (revision === planRevision) host.textContent = "Plan unavailable. Try again when Studio reconnects.";
  }
}

for (const id of ["topic-input", "keypoints-input"]) {
  document.getElementById(id).addEventListener("input", invalidatePlan);
}
document.getElementById("btn-preview-plan").onclick = () => previewPlan();
document.getElementById("btn-generate").onclick = async () => {
  const statusEl = document.getElementById("create-status");
  const payload = createBrief();
  if (!payload.topic) { statusEl.textContent = "Enter a video topic first."; return; }
  statusEl.textContent = "Starting job via n8n...";
  payload.save_as_defaults = document.getElementById("chk-save-on-run").checked;
  const button = document.getElementById("btn-generate");
  button.disabled = true;
  try {
    const resp = await fetch("/api/jobs/start", { method: "POST", headers: STUDIO_HEADERS, body: JSON.stringify(payload) });
    const data = await resp.json();
    if (!resp.ok) { statusEl.textContent = "Start failed · " + (data.error || resp.status); return; }
    statusEl.textContent = `Started ${data.job_id || "job"}.`;
    if (data.saved_defaults) await loadDefaults();
    if (data.job_id) await selectJob(data.job_id);
    await refreshJobs();
  } catch (_error) {
    statusEl.textContent = "Could not confirm the current status. Check Videos before trying again.";
  } finally {
    button.disabled = false;
  }
};
for (const id of ["yt-edit-title", "yt-edit-desc", "yt-edit-tags", "yt-edit-category", "yt-edit-cap-lang", "yt-edit-cap-name", "yt-chk-thumb", "yt-chk-captions", "yt-chk-kids"]) {
  const node = document.getElementById(id);
  if (!node) continue;
  node.addEventListener("input", () => {
    uploadFormDirty = true;
    if (id === "yt-edit-title") document.getElementById("yt-title-count").textContent = `${node.value.length} / 100`;
    if (id === "yt-edit-desc") document.getElementById("yt-desc-count").textContent = `${node.value.length} / 5000`;
  });
  node.addEventListener("change", () => { uploadFormDirty = true; });
}
document.getElementById("btn-reset-seo").onclick = () => {
  if (!selectedJobData) return;
  uploadFormDirty = false;
  const seo = selectedJobData.seo || {};
  document.getElementById("yt-edit-title").value = (seo.youtube_title || selectedJobData.topic || "").slice(0, 100);
  document.getElementById("yt-edit-desc").value = (seo.youtube_description || "").slice(0, 5000);
  document.getElementById("yt-edit-tags").value = (seo.youtube_tags || []).join(", ").slice(0, 500);
  document.getElementById("yt-title-count").textContent = `${document.getElementById("yt-edit-title").value.length} / 100`;
  document.getElementById("yt-desc-count").textContent = `${document.getElementById("yt-edit-desc").value.length} / 5000`;
  document.getElementById("yt-chk-kids").checked = false;
  document.getElementById("upload-status").textContent = "Restored generated SEO values.";
};
document.getElementById("btn-toggle-thumb-edit").onclick = () => {
  document.getElementById("thumb-edit-drawer").classList.toggle("hidden");
};
async function runThumbnailRegenerate(payload) {
  const jobId = selectedJobId;
  if (!jobId) return;
  const statusEl = document.getElementById("thumb-status");
  const btnQuick = document.getElementById("btn-regen-thumb");
  const btnCustom = document.getElementById("btn-regen-thumb-custom");
  btnQuick.disabled = true;
  btnCustom.disabled = true;
  statusEl.textContent = "Generating topic thumbnail...";
  try {
    const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/thumbnail/regenerate`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify(payload)
    });
    const data = await resp.json();
    if (selectedJobId !== jobId) return;
    if (!resp.ok) {
      statusEl.textContent = `Thumbnail error (${resp.status}): ${data.error || data.detail || "unknown"}`;
      return;
    }
    const meta = data.thumbnail_meta || {};
    const kb = data.thumbnail_size_bytes ? `${Math.round(data.thumbnail_size_bytes / 1024)} KB` : "";
    statusEl.textContent = meta.fallback_used
      ? `Thumbnail updated via fallback template (${kb}).`
      : `Thumbnail regenerated (${meta.mode || "remotion_data"}${kb ? ", " + kb : ""})!`;
    await selectJob(selectedJobId, false);
  } catch (_err) {
    if (selectedJobId !== jobId) return;
    statusEl.textContent = "Thumbnail regeneration request failed.";
  } finally {
    if (selectedJobData?.job_id === jobId && selectedJobData.status === "completed") {
      btnQuick.disabled = false;
      btnCustom.disabled = false;
    }
  }
}
document.getElementById("btn-regen-thumb").onclick = () => {
  runThumbnailRegenerate({ mode: (defaultsData && defaultsData.thumbnail_mode) || "remotion_data", reuse_background: false });
};
document.getElementById("btn-regen-thumb-custom").onclick = () => {
  const payload = {
    mode: document.getElementById("thumb-edit-mode").value,
    frame_color: document.getElementById("thumb-edit-frame").value,
    reuse_background: document.getElementById("chk-thumb-reuse-bg").checked
  };
  const titleVal = document.getElementById("thumb-edit-title").value.trim();
  const subVal = document.getElementById("thumb-edit-subtitle").value.trim();
  const promptVal = document.getElementById("thumb-edit-prompt").value.trim();
  const bannerVal = document.getElementById("thumb-edit-banner").value.trim();
  const calloutVal = document.getElementById("thumb-edit-callout").value.trim();
  const leftVal = document.getElementById("thumb-edit-left").value.trim();
  const rightVal = document.getElementById("thumb-edit-right").value.trim();
  if (titleVal) payload.title = titleVal;
  payload.subtitle = subVal;
  payload.banner_text = bannerVal;
  payload.badge_callout = calloutVal;
  payload.left_label = leftVal;
  payload.right_label = rightVal;
  if (promptVal) payload.custom_prompt = promptVal;
  runThumbnailRegenerate(payload);
};
document.getElementById("btn-upload-yt").onclick = async () => {
  const jobId = selectedJobId;
  if (!jobId) return;
  const title = document.getElementById("yt-edit-title").value.trim();
  if (!title) {
    document.getElementById("upload-status").textContent = "Enter a YouTube title before uploading.";
    return;
  }
  const dryRun = document.getElementById("chk-dry-run").checked;
  const uploadThumb = document.getElementById("yt-chk-thumb").checked && !document.getElementById("yt-chk-thumb").disabled;
  const uploadCaps = document.getElementById("yt-chk-captions").checked && !document.getElementById("yt-chk-captions").disabled;
  const summaryLines = [
    `Job: ${selectedJobId}`,
    `Title: ${title}`,
    `Privacy: PRIVATE`,
    `Thumbnail: ${uploadThumb ? "yes" : "no"} · Captions: ${uploadCaps ? "yes" : "no"}`,
    dryRun ? "Mode: DRY RUN (no YouTube API call)" : "Mode: LIVE PRIVATE UPLOAD"
  ];
  if (!window.confirm(`Confirm YouTube Private Upload?\n\n${summaryLines.join("\n")}`)) return;
  const statusEl = document.getElementById("upload-status");
  const btn = document.getElementById("btn-upload-yt");
  btn.disabled = true;
  statusEl.textContent = dryRun ? "Running dry-run upload validation via n8n..." : "Uploading video as PRIVATE via n8n...";
  try {
    const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/upload`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({
        confirm: true,
        privacy_status: "private",
        title,
        description: document.getElementById("yt-edit-desc").value,
        tags: document.getElementById("yt-edit-tags").value,
        category_id: document.getElementById("yt-edit-category").value,
        caption_language: document.getElementById("yt-edit-cap-lang").value.trim() || "en",
        caption_name: document.getElementById("yt-edit-cap-name").value.trim() || "English",
        upload_thumbnail: uploadThumb,
        upload_captions: uploadCaps,
        made_for_kids: document.getElementById("yt-chk-kids").checked,
        dry_run: dryRun
      })
    });
    const data = await resp.json();
    if (selectedJobId !== jobId) return;
    if (!resp.ok) {
      if (data.video_id) {
        const att = data.attachments || {};
        const attParts = [];
        if (att.thumbnail) attParts.push(`thumb=${att.thumbnail.status}`);
        if (att.captions) attParts.push(`cc=${att.captions.status}`);
        const attSuffix = attParts.length ? ` (${attParts.join(", ")})` : "";
        const videoUrl = data.url || `https://www.youtube.com/watch?v=${data.video_id}`;
        statusEl.textContent = `Uploaded Private: ${videoUrl}${attSuffix} — attachment error (${resp.status}): ${data.error || data.detail || "unknown"}`;
        await selectJob(selectedJobId, false);
      } else {
        statusEl.textContent = `Upload failed (${resp.status}): ${data.error || data.detail || "unknown"}`;
      }
      return;
    }
    if (data.status === "dry_run") {
      const mb = data.bytes ? `${(data.bytes / (1024 * 1024)).toFixed(1)} MB` : "?";
      statusEl.textContent = `Dry Run OK (${mb}) · operator_ready=${data.operator_upload_ready ? "yes" : "no"} · title="${(data.metadata && data.metadata.snippet && data.metadata.snippet.title) || title}"`;
      return;
    }
    const att = data.attachments || {};
    const attParts = [];
    if (att.thumbnail) attParts.push(`thumb=${att.thumbnail.status}`);
    if (att.captions) attParts.push(`cc=${att.captions.status}`);
    const attSuffix = attParts.length ? ` (${attParts.join(", ")})` : "";
    statusEl.textContent = data.video_id ? `Uploaded Private: ${data.url}${attSuffix}` : "Upload request completed.";
    await selectJob(selectedJobId, false);
  } catch (_err) {
    if (selectedJobId !== jobId) return;
    statusEl.textContent = "Upload request failed (network/timeout).";
  } finally {
    if (selectedJobData?.job_id === jobId && selectedJobData.status === "completed") btn.disabled = false;
  }
};
document.getElementById("btn-tg-test").onclick = async () => {
  const statusEl = document.getElementById("tg-badge");
  try {
    const resp = await fetch("/api/telegram/test", { method: "POST", headers: STUDIO_HEADERS, body: "{}" });
    const data = await resp.json();
    statusEl.textContent = resp.ok && data.sent ? "Test message sent" : `Telegram · ${data.error || data.reason || resp.status}`;
    statusEl.className = "badge " + (resp.ok && data.sent ? "ok" : "warn");
  } catch (_error) {
    statusEl.textContent = "Telegram test failed";
    statusEl.className = "badge err";
  }
};
document.getElementById("btn-variant-std").onclick = () => { activeVariant = "std"; if (selectedJobId) selectJob(selectedJobId, false); };
document.getElementById("btn-variant-yt").onclick = () => { activeVariant = "yt"; if (selectedJobId) selectJob(selectedJobId, false); };
document.getElementById("btn-refresh-jobs").onclick = async () => {
  try {
    await refreshJobs();
    if (selectedJobId) await selectJob(selectedJobId, false);
  } catch (_err) {
    document.getElementById("preview-subtitle").textContent = "Could not refresh recent jobs.";
  }
};

function renderJobEvents(jobId, events, autoOpen = false) {
  const detailsEl = document.getElementById("job-log-details");
  const summaryEl = document.getElementById("job-log-summary");
  const hintEl = document.getElementById("job-log-hint");
  const linesEl = document.getElementById("job-log-lines");
  const list = Array.isArray(events) ? events : [];
  summaryEl.textContent = `Execution log · ${list.length} event${list.length === 1 ? "" : "s"}`;
  hintEl.textContent = `journalctl -u video-factory -u n8n-bridge -u video-factory-studio | grep ${jobId}`;
  linesEl.replaceChildren();
  if (!list.length) {
    linesEl.appendChild(el("div", { className: "log-line" }, "No structured events recorded yet for this job."));
  } else {
    for (const ev of list) {
      const ts = String(ev.ts || "").replace("T", " ").slice(0, 19);
      const lvl = String(ev.level || "INFO").toUpperCase();
      const stg = ev.stage ? ` stage=${ev.stage}` : "";
      const txt = `[${ts}] [${lvl}]${stg} ${ev.event || ""}${ev.message ? " — " + ev.message : ""}`;
      linesEl.appendChild(el("div", { className: "log-line " + lvl }, txt));
    }
  }
  if (autoOpen) detailsEl.open = true;
}

async function retryJob(jobId, mode = "resume") {
  if (!jobId) return;
  const statusEl = document.getElementById("retry-job-status");
  const btns = [
    document.getElementById("btn-retry-job"),
    document.getElementById("btn-regenerate-job"),
  ].filter((b) => b && !b.classList.contains("hidden"));
  btns.forEach((b) => { b.disabled = true; });
  statusEl.textContent = mode === "regenerate"
    ? `Starting fresh regeneration from ${jobId}...`
    : `Retrying failed job ${jobId} (resuming from saved stages)...`;
  statusEl.classList.remove("hidden");
  try {
    const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/retry`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({ mode })
    });
    const data = await resp.json();
    if (selectedJobId !== jobId) return;
    if (!resp.ok) {
      statusEl.textContent = `Retry failed: ${data.error || data.detail || resp.status}`;
      btns.forEach((b) => { b.disabled = false; });
      return;
    }
    const targetId = data.job_id || jobId;
    statusEl.textContent = mode === "regenerate"
      ? `Queued fresh job ${targetId}!`
      : `Requeued ${targetId} — worker resumed.`;
    await refreshJobs();
    if (selectedJobId === jobId && visiblePage === "videos") await selectJob(targetId);
  } catch (_err) {
    if (selectedJobId !== jobId) return;
    statusEl.textContent = "Retry request failed (network error).";
    btns.forEach((b) => { b.disabled = false; });
  }
}

document.getElementById("btn-retry-job").onclick = () => retryJob(selectedJobId, "resume");
document.getElementById("btn-regenerate-job").onclick = () => retryJob(selectedJobId, "regenerate");
document.getElementById("btn-refresh-log").onclick = async (ev) => {
  ev.preventDefault();
  ev.stopPropagation();
  if (!selectedJobId) return;
  const jobId = selectedJobId;
  const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/logs`);
  if (!resp.ok) return;
  const data = await resp.json();
  if (selectedJobId === jobId) renderJobEvents(jobId, data.events || [], true);
};
document.getElementById("btn-create-short").onclick = async () => {
  const jobId = selectedJobId;
  if (!jobId) return;
  const btn = document.getElementById("btn-create-short");
  const statusEl = document.getElementById("short-create-status");
  btn.disabled = true;
  statusEl.textContent = `Queuing 9:16 Short from ${selectedJobId}...`;
  statusEl.classList.remove("hidden");
  try {
    const resp = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/short`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({})
    });
    const data = await resp.json();
    if (selectedJobId !== jobId) return;
    if (!resp.ok) {
      statusEl.textContent = "Create Short failed: " + (data.error || data.detail || resp.status);
      btn.disabled = false;
      return;
    }
    statusEl.textContent = `Queued Short ${data.job_id || "job"} (9:16)!`;
    await refreshJobs();
    if (data.job_id && selectedJobId === jobId && visiblePage === "videos") await selectJob(data.job_id);
  } catch (_err) {
    if (selectedJobId !== jobId) return;
    statusEl.textContent = "Create Short request failed.";
    btn.disabled = false;
  }
};

function renderTopicList(topics, counts, lastRun) {
  const badge = document.getElementById("topics-count-badge");
  const pending = (counts && typeof counts.candidate === "number") ? counts.candidate : 0;
  const count = document.getElementById("nav-topics-count");
  count.textContent = String(pending);
  count.hidden = pending === 0;
  badge.textContent = `${pending} pending`;
  badge.className = "badge " + (pending > 0 ? "ok" : "");

  const metaEl = document.getElementById("topics-run-meta");
  if (lastRun && lastRun.created_at) {
    const time = String(lastRun.created_at).replace("T", " ").replace("Z", " UTC");
    metaEl.textContent = `Last scout · ${time} · ${lastRun.fetched_count} scanned · ${lastRun.saved_count} saved`;
  } else {
    metaEl.textContent = "Select Scout Now to find your first topics.";
  }

  const host = document.getElementById("topic-list");
  host.replaceChildren();
  if (!topics.length) {
    host.appendChild(el("div", { className: "subtitle" }, "No topics in this view."));
    return;
  }

  const topicFramingForPreset = (topicObj, presetId) => {
    const pid = String(presetId || "default").trim().toLowerCase();
    const wantsPublic = pid === "general_public" || pid === "tech_curious" ||
      (pid === "default" && /general public|tech.curious|everyday|non-technical|mainstream|beginners/i.test(defaultsData.audience || ""));
    const hasPublic = Boolean(
      (topicObj.public_title && String(topicObj.public_title).trim())
      || (topicObj.public_suggested_topic && String(topicObj.public_suggested_topic).trim())
      || (Array.isArray(topicObj.public_key_points) && topicObj.public_key_points.length)
    );
    if (wantsPublic && hasPublic) {
      return {
        isPublic: true,
        title: topicObj.public_title || topicObj.title || topicObj.suggested_topic || "(Untitled)",
        suggestedTopic: topicObj.public_suggested_topic || topicObj.suggested_topic || topicObj.title || "",
        keyPoints: (Array.isArray(topicObj.public_key_points) && topicObj.public_key_points.length)
          ? topicObj.public_key_points
          : (Array.isArray(topicObj.key_points) ? topicObj.key_points : []),
      };
    }
    return {
      isPublic: false,
      title: topicObj.title || topicObj.suggested_topic || "(Untitled)",
      suggestedTopic: topicObj.suggested_topic || topicObj.title || "",
      keyPoints: Array.isArray(topicObj.key_points) ? topicObj.key_points : [],
    };
  };

  for (const t of topics) {
    const card = el("div", {
      className: "topic-item" + (t.status === "rendered" || t.status === "queued" ? " covered" : ""),
    });
    const initialAud = topicAudienceChoices[t.topic_id] || "default";
    const topRow = el("div", { className: "row", style: "justify-content:space-between;align-items:flex-start;" });
    const titleWrap = el("div", { style: "flex:1;min-width:200px;" });
    const titleEl = el("h2");
    titleWrap.append(
      titleEl,
      el("div", { className: "job-id" }, [t.request_category, t.status].filter(Boolean).join(" · ").replaceAll("_", " "))
    );
    const pillRow = el("div", { className: "row" });
    const publicPill = el("span", { className: "pill hidden", style: "background:rgba(16,185,129,0.18);border-color:rgba(16,185,129,0.45);color:#6ee7b7;" }, "Public angle");
    pillRow.appendChild(publicPill);
    if (typeof t.video_fit_score === "number" && t.video_fit_score > 0) {
      pillRow.appendChild(el("span", { className: "pill" }, `Fit ${t.video_fit_score}/100`));
    }
    if (typeof t.source_count === "number" && t.source_count > 0) {
      pillRow.appendChild(el("span", { className: "pill" }, t.source_count === 1 ? "1 source · verify" : `${t.source_count} sources`));
    }
    topRow.append(titleWrap, pillRow);
    card.appendChild(topRow);

    if (t.why_trending && !(t.key_points || []).includes(t.why_trending)) {
      card.appendChild(el("div", { className: "subtitle", style: "margin-top:0;" }, t.why_trending));
    }
    const kpListEl = el("ul", { className: "topic-kps" });
    card.appendChild(kpListEl);
    const applyCardFraming = (presetId) => {
      const framing = topicFramingForPreset(t, presetId);
      titleEl.textContent = framing.title;
      publicPill.classList.toggle("hidden", !framing.isPublic);
      kpListEl.replaceChildren();
      if (framing.keyPoints.length) {
        for (const kp of framing.keyPoints.slice(0, 4)) {
          kpListEl.appendChild(el("li", null, kp));
        }
        kpListEl.classList.remove("hidden");
      } else {
        kpListEl.classList.add("hidden");
      }
    };
    applyCardFraming(initialAud);
    if (Array.isArray(t.source_urls) && t.source_urls.length) {
      const linksRow = el("div", { className: "topic-sources" });
      for (const src of t.source_urls.slice(0, 4)) {
        const href = safeHttpUrl(src && src.url);
        if (!href) continue;
        const sourceName = { hn_ai: "Hacker News", github_trending: "GitHub", arxiv: "arXiv" }[src.source];
        const label = sourceName || String(src.source || "Source").replaceAll("_", " ");
        linksRow.appendChild(el("a", {
          className: "topic-source-link", title: src.title || href,
          href,
          target: "_blank",
          rel: "noopener noreferrer",
        }, label));
      }
      if (linksRow.childNodes.length) card.appendChild(linksRow);
    }

    const btnRow = el("div", { className: "row" });
    const isLongFailed = t.status === "failed" || t.live_job_status === "failed";
    const isLongActive = !isLongFailed && (
      t.live_job_status === "queued"
      || t.live_job_status === "running"
      || t.live_job_status === "processing"
      || (t.status === "queued" && t.live_job_status !== "completed")
    );
    const isLongRendered = !isLongFailed && !isLongActive && (t.status === "rendered" || t.live_job_status === "completed");
    const canGenerate = t.status === "candidate" || isLongFailed;
    const shortFailed = Boolean(t.short_job_id && t.live_short_job_status === "failed");
    const shortCompleted = Boolean(t.short_job_id && t.live_short_job_status === "completed");
    const canGenerateShort = (canGenerate || isLongActive || isLongRendered) && (!t.short_job_id || shortFailed);
    const canRegenerateShort = (canGenerate || isLongActive || isLongRendered) && shortCompleted;

    if (canGenerate || isLongRendered || isLongActive) {
      card.appendChild(buildAudienceBar(initialAud, (preset) => {
        topicAudienceChoices[t.topic_id] = preset.id;
        applyCardFraming(preset.id);
      }));
    }

    const loadBtn = el("button", {
      type: "button",
      className: "btn primary sm",
      title: "Copy topic, key points, and audience preset into the Create Video form to edit before generating",
    }, "Load in Form");
    loadBtn.onclick = () => {
      const chosenId = topicAudienceChoices[t.topic_id] || "default";
      const framing = topicFramingForPreset(t, chosenId);
      document.getElementById("topic-input").value = framing.suggestedTopic;
      document.getElementById("keypoints-input").value = framing.keyPoints.join("\n");
      const preset = getAudiencePresetById(chosenId);
      createAudiencePreset = preset.id;
      const defInput = document.getElementById("def_audience");
      if (defInput) {
        defInput.value = preset.id === "default" ? String(defaultsData.audience || "") : preset.audience;
        if (preset.id !== "default") defaultsFormTouched = true;
      }
      renderCreateAudienceBar();
      renderSettingsSummary();
      openWorkspace("create");
      previewPlan(false);
      const createStatus = document.getElementById("create-status");
      if (createStatus) {
        createStatus.textContent = "Topic loaded. You can edit the brief and preview the plan again.";
      }
      document.getElementById("topic-input").focus();

    };

    const appendShortBtn = () => {
      if (canGenerateShort) {
        const shortBtn = el("button", { type: "button", className: "btn short sm" }, shortFailed ? "Retry Short (9:16)" : "Generate Short (9:16)");
        shortBtn.onclick = () => generateFromTopic(t.topic_id, shortBtn, topicAudienceChoices[t.topic_id] || "default", "9:16", false);
        btnRow.appendChild(shortBtn);
      } else if (canRegenerateShort) {
        const regenShortBtn = el("button", {
          type: "button",
          className: "btn short sm",
          title: "Start a brand-new 9:16 Short for this topic using current defaults",
        }, "Regenerate Short (9:16)");
        regenShortBtn.onclick = () => generateFromTopic(t.topic_id, regenShortBtn, topicAudienceChoices[t.topic_id] || "default", "9:16", true);
        btnRow.appendChild(regenShortBtn);
      }
    };

    if (canGenerate) {
      const genBtn = el("button", { type: "button", className: "btn secondary sm" }, isLongFailed ? "Retry Video" : "Generate Video");
      genBtn.onclick = () => generateFromTopic(t.topic_id, genBtn, topicAudienceChoices[t.topic_id] || "default", "16:9", false);
      const snoozeBtn = el("button", { type: "button", className: "btn secondary sm" }, "Snooze 14d");
      snoozeBtn.onclick = () => topicAction(t.topic_id, "snooze", 14);
      const dismissBtn = el("button", { type: "button", className: "btn secondary sm" }, "Dismiss");
      dismissBtn.onclick = () => topicAction(t.topic_id, "dismiss");
      btnRow.append(loadBtn, genBtn);
      appendShortBtn();
      btnRow.append(snoozeBtn, dismissBtn);
    } else if (isLongRendered) {
      const regenBtn = el("button", {
        type: "button",
        className: "btn primary sm",
        title: "Start a brand-new 16:9 video job for this topic using current form defaults/overrides",
      }, "Regenerate Fresh");
      regenBtn.onclick = () => generateFromTopic(t.topic_id, regenBtn, topicAudienceChoices[t.topic_id] || "default", "16:9", true);
      btnRow.append(regenBtn);
      appendShortBtn();
      btnRow.append(loadBtn);
    } else if (t.status === "dismissed" || t.status === "snoozed") {
      const restoreBtn = el("button", { type: "button", className: "btn secondary sm" }, "Restore to Queue");
      restoreBtn.onclick = () => topicAction(t.topic_id, "restore");
      btnRow.append(restoreBtn, loadBtn);
    } else {
      appendShortBtn();
      btnRow.append(loadBtn);
    }
    if (t.job_id) {
      const openJobBtn = el("button", { type: "button", className: "btn secondary sm" }, `Open ${t.job_id}`);
      openJobBtn.onclick = () => selectJob(t.job_id);
      btnRow.appendChild(openJobBtn);
    }
    if (t.short_job_id) {
      const openShortBtn = el("button", { type: "button", className: "btn short sm" }, `Open Short ${t.short_job_id}`);
      openShortBtn.onclick = () => selectJob(t.short_job_id);
      btnRow.appendChild(openShortBtn);
    }
    if (btnRow.childNodes.length) card.appendChild(btnRow);
    host.appendChild(card);
  }
}

async function refreshTopics() {
  const statusEl = document.getElementById("topics-status");
  try {
    const resp = await fetch("/api/topics?status=" + encodeURIComponent(activeTopicFilter));
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Topics unavailable: " + (data.error || resp.status);
      return;
    }
    renderTopicList(data.topics || [], data.counts || {}, data.last_run || null);
  } catch (_err) {
    statusEl.textContent = "Failed to load topics.";
  }
}

async function runTopicScout() {
  const statusEl = document.getElementById("topics-status");
  const btn = document.getElementById("btn-scout-topics");
  btn.disabled = true;
  statusEl.textContent = "Scouting trending AI sources (HN, HF Papers, RSS, Tavily)...";
  try {
    const resp = await fetch("/api/topics/scout", {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({ max_candidates: 5, use_tavily: true, use_llm: true })
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Scout failed: " + (data.error || data.detail || resp.status);
      return;
    }
    statusEl.textContent = `Scout complete: scanned ${data.fetched_count || 0}, novel ${data.deduped_count || 0}, saved ${data.saved_count || 0}.`;
    activeTopicFilter = "candidate";
    document.getElementById("topic-filter").value = "candidate";
    await refreshTopics();
  } catch (_err) {
    statusEl.textContent = "Topic scout request failed.";
  } finally {
    btn.disabled = false;
  }
}

async function generateFromTopic(topicId, btnEl, audiencePresetId = "default", aspectRatio = "16:9", regenerate = false) {
  const statusEl = document.getElementById("topics-status");
  if (btnEl) btnEl.disabled = true;
  const preset = getAudiencePresetById(audiencePresetId || "default");
  const audSuffix = (preset && preset.id !== "default") ? ` (${preset.label})` : "";
  const isShort = aspectRatio === "9:16";
  const targetLabel = isShort ? "Short (9:16)" : "video";
  statusEl.textContent = regenerate
    ? `Starting fresh ${targetLabel} regeneration for ${topicId}${audSuffix}...`
    : `Starting ${targetLabel} generation for ${topicId}${audSuffix}...`;
  try {
    const overrides = collectChangedOverrides();
    // The card has its own audience and format. Do not inherit those from an unrelated draft.
    delete overrides.audience;
    delete overrides.aspect_ratio;
    if ((isShort && overrides.target_duration_seconds > 90) || (!isShort && overrides.target_duration_seconds < 60)) {
      overrides.target_duration_seconds = 0;
    }
    const reqBody = { overrides, aspect_ratio: aspectRatio };
    if (regenerate) reqBody.regenerate = true;
    if (isShort) {
      reqBody.overrides.aspect_ratio = "9:16";
      reqBody.overrides.captions_enabled = true;
    }
    if (preset && preset.id !== "default" && preset.audience) {
      overrides.audience = preset.audience;
      reqBody.audience_preset = preset.id;
    }
    const resp = await fetch(`/api/topics/${encodeURIComponent(topicId)}/generate`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify(reqBody)
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = (regenerate ? "Regenerate failed: " : "Generate failed: ") + (data.detail || data.error || resp.status);
      if (btnEl) btnEl.disabled = false;
      return;
    }
    const prefix = data.regenerated ? "Queued fresh " : "Queued ";
    statusEl.textContent = `${prefix}${isShort ? "Short " : ""}${data.job_id || "job"} from topic ${topicId}${audSuffix}!`;
    await Promise.all([refreshTopics(), refreshJobs()]);
    if (data.job_id) await selectJob(data.job_id);
  } catch (_err) {
    statusEl.textContent = regenerate ? "Failed to start fresh regeneration from topic." : "Failed to start job from topic.";
    if (btnEl) btnEl.disabled = false;
  }
}

async function topicAction(topicId, action, days) {
  const statusEl = document.getElementById("topics-status");
  const payload = { action };
  if (typeof days === "number") payload.days = days;
  try {
    const resp = await fetch(`/api/topics/${encodeURIComponent(topicId)}/action`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify(payload)
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Topic action failed: " + (data.error || resp.status);
      return;
    }
    statusEl.textContent = `Updated ${topicId} (${action}).`;
    await refreshTopics();
  } catch (_err) {
    statusEl.textContent = "Topic action request failed.";
  }
}

document.getElementById("topic-filter").onchange = (ev) => {
  activeTopicFilter = ev.target.value || "candidate";
  refreshTopics().catch(() => {});
};
document.getElementById("btn-scout-topics").onclick = () => runTopicScout();
document.getElementById("btn-refresh-topics").onclick = () => refreshTopics().catch(() => {});

let activeStyleFilter = "all";

function renderStylePlaybook(data) {
  const listEl = document.getElementById("style-pattern-list");
  const badgeEl = document.getElementById("style-count-badge");
  const metaEl = document.getElementById("style-run-meta");
  const counts = (data && data.counts) || {};
  const activeCount = Number(counts.active || 0) + Number(counts.pinned || 0);
  const candCount = Number(counts.candidate || 0);
  badgeEl.textContent = `${activeCount} approved · ${candCount} pending`;

  const settings = (data && data.settings) || {};
  const guidance = document.getElementById("chk-style-guidance");
  if (typeof settings.guidance_enabled === "boolean") {
    guidance.checked = settings.guidance_enabled;
    guidance.disabled = false;
  }
  document.getElementById("approval-summary").textContent = settings.auto_activate_enabled ? "Automatic" : "Manual review";
  document.getElementById("chk-style-auto-activate").checked = Boolean(settings.auto_activate_enabled);
  if (settings.auto_activate_threshold) {
    document.getElementById("inp-style-threshold").value = String(settings.auto_activate_threshold);
  }
  if (settings.auto_activate_min_samples) {
    document.getElementById("inp-style-min-samples").value = String(settings.auto_activate_min_samples);
  }

  const lastRun = data && data.last_run;
  const freshObs = Number((data && data.fresh_observations_count) || 0);
  const apiReady = data && data.youtube_api_configured !== false;
  if (lastRun) {
    const runTs = String(lastRun.created_at || "").replace("T", " ").replace("Z", " UTC");
    metaEl.textContent =
      `Last scout · ${runTs} · ${lastRun.channels_checked || 0} channels · ${lastRun.videos_analyzed || 0} videos · ` +
      `${lastRun.outliers_found || 0} outliers · ${lastRun.quota_units_used || 0} quota units · ${freshObs} recent observations`;
  } else {
    metaEl.textContent = apiReady
      ? `No style scout runs yet · ${Number((data && data.watchlist_count) || 0)} reference channels.`
      : "Scouting needs a configured YouTube API key. Saved patterns are still available.";
  }

  const patterns = (data && Array.isArray(data.patterns)) ? data.patterns : [];
  listEl.innerHTML = "";
  if (!patterns.length) {
    const empty = document.createElement("div");
    empty.className = "subtitle";
    empty.textContent = "No style patterns in this filter yet.";
    listEl.appendChild(empty);
    renderStyleObservations((data && data.observations) || []);
    return;
  }
  for (const pat of patterns) {
    const card = document.createElement("div");
    card.className = "topic-item";

    const top = document.createElement("div");
    top.className = "row";
    top.style.justifyContent = "space-between";
    const metaBadges = document.createElement("div");
    metaBadges.className = "badges";
    for (const [label, cls] of [
      [pat.status || "candidate", pat.status === "pinned" || pat.status === "active" ? "ok" : (pat.status === "disabled" ? "err" : "warn")],
      [pat.scope || "style", ""],
      [!pat.request_category || pat.request_category === "*" ? "All topics" : pat.request_category.replaceAll("_", " "), ""],
      [`${pat.confidence || 0}% confidence`, ""],
      [`${pat.sample_size || 0} sample${pat.sample_size === 1 ? "" : "s"}`, ""],
    ]) {
      const b = document.createElement("span");
      b.className = "badge" + (cls ? " " + cls : "");
      b.textContent = label;
      metaBadges.appendChild(b);
    }
    top.appendChild(metaBadges);
    card.appendChild(top);

    const ruleEl = document.createElement("div");
    ruleEl.style.fontSize = "13px";
    ruleEl.style.marginTop = "6px";
    ruleEl.textContent = pat.rule_text || "";
    card.appendChild(ruleEl);

    const bias = pat.structured_bias || {};
    const biasChips = [];
    if (Array.isArray(bias.preferred_thumbnail_layouts) && bias.preferred_thumbnail_layouts.length) {
      biasChips.push("thumb layouts: " + bias.preferred_thumbnail_layouts.join(", "));
    }
    if (Array.isArray(bias.preferred_design_systems) && bias.preferred_design_systems.length) {
      biasChips.push("design: " + bias.preferred_design_systems.join(", "));
    }
    if (Array.isArray(bias.preferred_palettes) && bias.preferred_palettes.length) {
      biasChips.push("palette: " + bias.preferred_palettes.join(", "));
    }
    if (bias.preferred_canvas_mode) biasChips.push("canvas: " + bias.preferred_canvas_mode);
    if (bias.max_thumbnail_words) biasChips.push("thumb <= " + bias.max_thumbnail_words + "w");
    if (bias.target_hook_seconds) biasChips.push("hook <= " + bias.target_hook_seconds + "s");
    if (bias.target_section_seconds) biasChips.push("section ~" + bias.target_section_seconds + "s");
    if (biasChips.length) {
      const biasRow = document.createElement("div");
      biasRow.className = "badges";
      biasRow.style.marginTop = "6px";
      for (const chip of biasChips) {
        const cb = document.createElement("span");
        cb.className = "pill";
        cb.textContent = chip;
        biasRow.appendChild(cb);
      }
      card.appendChild(biasRow);
    }

    const actions = document.createElement("div");
    actions.className = "row";
    actions.style.marginTop = "8px";
    actions.style.gap = "6px";
    for (const [act, lbl, btnCls] of [
      ["approve", pat.status === "pinned" ? "Unpin" : "Approve", pat.status === "candidate" ? "btn primary sm" : "btn secondary sm"],
      ["pin", "Pin", "btn secondary sm"],
      ["disable", "Disable", "btn secondary sm"],
    ]) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = btnCls;
      b.textContent = lbl;
      if ((act === "approve" && pat.status === "active") || (act === "pin" && pat.status === "pinned") || (act === "disable" && pat.status === "disabled")) {
        b.disabled = true;
      }
      b.onclick = () => stylePatternAction(pat.pattern_id, act);
      actions.appendChild(b);
    }
    card.appendChild(actions);
    listEl.appendChild(card);
  }
  renderStyleObservations((data && data.observations) || []);
}

function renderStyleObservations(observations) {
  const listEl = document.getElementById("style-obs-list");
  const countEl = document.getElementById("style-obs-count");
  if (!listEl || !countEl) return;
  const rows = Array.isArray(observations) ? observations : [];
  countEl.textContent = String(rows.length);
  listEl.innerHTML = "";
  if (!rows.length) {
    const empty = document.createElement("div");
    empty.className = "subtitle";
    empty.textContent = "No fresh outlier observations yet. Click Scout Styles to scan your watchlist.";
    listEl.appendChild(empty);
    return;
  }
  for (const obs of rows) {
    const vid = String(obs.video_id || "").trim();
    const validVid = /^[A-Za-z0-9_-]{11}$/.test(vid);
    const card = document.createElement("div");
    card.className = "row";
    card.style.justifyContent = "space-between";
    card.style.alignItems = "flex-start";
    card.style.gap = "8px";
    card.style.padding = "8px 10px";
    card.style.borderRadius = "8px";
    card.style.background = "rgba(15,23,42,0.45)";

    const left = document.createElement("div");
    left.style.flex = "1";
    left.style.minWidth = "180px";
    const titleDiv = document.createElement("div");
    titleDiv.style.fontSize = "12.5px";
    titleDiv.style.fontWeight = "600";
    const chLabel = obs.channel_name || obs.channel_handle || "YouTube";
    titleDiv.textContent = obs.video_title ? `${obs.video_title}` : `${chLabel} · Video ${vid}`;
    left.appendChild(titleDiv);

    const subDiv = document.createElement("div");
    subDiv.className = "subtitle";
    subDiv.style.fontSize = "11.5px";
    const durSec = Number(obs.duration_seconds || 0);
    const durLbl = durSec >= 60 ? `${Math.floor(durSec / 60)}m ${String(durSec % 60).padStart(2, "0")}s` : `${durSec}s`;
    const viewsLbl = Number(obs.view_count || 0).toLocaleString();
    subDiv.textContent = `${chLabel} · ${viewsLbl} views · ${obs.outlier_ratio || 0}x median · ${durLbl} · ${obs.format_cohort || "16:9"}`;
    left.appendChild(subDiv);

    const chips = document.createElement("div");
    chips.className = "badges";
    chips.style.marginTop = "4px";
    const chipItems = [
      `appeal ${obs.appeal_score || 0}/100`,
      obs.inferred_layout ? `layout: ${obs.inferred_layout}` : "",
      obs.canvas_mode ? `canvas: ${obs.canvas_mode}` : "",
      obs.thumb_word_count ? `thumb ${obs.thumb_word_count}w` : "",
      obs.chapter_count ? `${obs.chapter_count} ch` + (obs.avg_chapter_seconds ? ` (~${obs.avg_chapter_seconds}s)` : "") : "",
    ].filter(Boolean);
    for (const cText of chipItems) {
      const sp = document.createElement("span");
      sp.className = "pill";
      sp.textContent = cText;
      chips.appendChild(sp);
    }
    left.appendChild(chips);
    card.appendChild(left);

    if (validVid) {
      const link = document.createElement("a");
      link.className = "btn secondary sm";
      link.href = `https://www.youtube.com/watch?v=${vid}`;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "Watch on YouTube";
      card.appendChild(link);
    }
    listEl.appendChild(card);
  }
}

function renderStyleWatchlist(channels) {
  const listEl = document.getElementById("style-watchlist-list");
  const countEl = document.getElementById("style-watchlist-count");
  const rows = Array.isArray(channels) ? channels : [];
  countEl.textContent = String(rows.length);
  listEl.innerHTML = "";
  if (!rows.length) {
    const empty = document.createElement("div");
    empty.className = "subtitle";
    empty.textContent = "Watchlist is empty. Add a @handle / UC... ID or click Reset Defaults.";
    listEl.appendChild(empty);
    return;
  }
  for (const ch of rows) {
    const row = document.createElement("div");
    row.className = "row";
    row.style.justifyContent = "space-between";
    row.style.padding = "6px 8px";
    row.style.borderRadius = "8px";
    row.style.background = "rgba(15,23,42,0.45)";

    const left = document.createElement("div");
    left.style.fontSize = "12px";
    const idLabel = ch.handle || ch.channel_id || ch.channel_key;
    left.textContent = `${ch.name || idLabel} (${idLabel})` + (ch.median_views ? ` · med ${ch.median_views.toLocaleString()} views` : "");
    row.appendChild(left);

    const right = document.createElement("div");
    right.className = "row";
    right.style.gap = "6px";
    const toggleBtn = document.createElement("button");
    toggleBtn.type = "button";
    toggleBtn.className = "btn secondary sm";
    toggleBtn.textContent = ch.enabled ? "Pause" : "Enable";
    toggleBtn.onclick = () => watchlistAction("toggle", ch.channel_key);
    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn secondary sm";
    delBtn.textContent = "Remove";
    delBtn.onclick = () => watchlistAction("remove", ch.channel_key);
    right.appendChild(toggleBtn);
    right.appendChild(delBtn);
    row.appendChild(right);
    listEl.appendChild(row);
  }
}

async function refreshStylePlaybook() {
  const statusEl = document.getElementById("style-status");
  try {
    const [pbResp, wlResp] = await Promise.all([
      fetch("/api/style/playbook?status=" + encodeURIComponent(activeStyleFilter)),
      fetch("/api/style/watchlist"),
    ]);
    const pbData = await pbResp.json();
    if (pbResp.ok) {
      renderStylePlaybook(pbData);
      if (statusEl.textContent.startsWith("Failed to load") || statusEl.textContent.startsWith("Style playbook unavailable")) {
        statusEl.textContent = "";
      }
    } else {
      statusEl.textContent = "Style playbook unavailable: " + (pbData.error || pbResp.status);
    }
    if (wlResp.ok) {
      const wlData = await wlResp.json();
      renderStyleWatchlist(wlData.channels || []);
    }
  } catch (_err) {
    statusEl.textContent = "Failed to load style playbook.";
  }
}

async function runStyleScout() {
  const statusEl = document.getElementById("style-status");
  const btn = document.getElementById("btn-scout-style");
  btn.disabled = true;
  statusEl.textContent = "Looking for standout videos on your reference channels…";
  try {
    const resp = await fetch("/api/style/scout", {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({ max_quota_units: 300, allow_search: false, use_llm: true })
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Style scout failed: " + (data.error || data.detail || resp.status);
      return;
    }
    statusEl.textContent = `Style scout complete: ${data.outliers_found || 0} outliers, ${data.patterns_proposed || 0} patterns (${data.quota_units_used || 0} quota units).`;
    await refreshStylePlaybook();
  } catch (_err) {
    statusEl.textContent = "Style scout request failed.";
  } finally {
    btn.disabled = false;
  }
}

async function stylePatternAction(patternId, action) {
  const statusEl = document.getElementById("style-status");
  try {
    const resp = await fetch(`/api/style/patterns/${encodeURIComponent(patternId)}/action`, {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({ action })
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Pattern update failed: " + (data.error || resp.status);
      return;
    }
    invalidatePlan();
    statusEl.textContent = `Pattern ${patternId} updated (${action}).`;
    await refreshStylePlaybook();
  } catch (_err) {
    statusEl.textContent = "Pattern action request failed.";
  }
}

document.getElementById("chk-style-guidance").onchange = async event => {
  const toggle = event.target;
  const enabled = toggle.checked;
  const status = document.getElementById("guidance-status");
  toggle.disabled = true;
  status.textContent = "Saving…";
  try {
    const response = await fetch("/api/style/settings", {
      method: "POST", headers: STUDIO_HEADERS, body: JSON.stringify({ guidance_enabled: enabled })
    });
    const result = await response.json();
    if (!response.ok || result.settings?.guidance_enabled !== enabled) throw new Error();
    status.textContent = enabled ? "Guidance enabled." : "Guidance turned off.";
    invalidatePlan();
  } catch (_error) {
    toggle.checked = !enabled;
    status.textContent = "Could not confirm this change. Refresh to check the saved setting.";
  } finally {
    toggle.disabled = false;
  }
};

async function saveStyleSettings() {
  const statusEl = document.getElementById("style-status");
  const enabled = document.getElementById("chk-style-auto-activate").checked;
  const threshold = parseInt(document.getElementById("inp-style-threshold").value, 10);
  const minSamples = parseInt(document.getElementById("inp-style-min-samples").value, 10);
  try {
    const resp = await fetch("/api/style/settings", {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify({
        auto_activate_enabled: enabled,
        auto_activate_threshold: threshold,
        auto_activate_min_samples: minSamples,
      })
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Failed to save style policy: " + (data.error || resp.status);
      return;
    }
    statusEl.textContent = enabled
      ? `Automatic approval requires ${data.settings.auto_activate_threshold}% confidence and at least ${data.settings.auto_activate_min_samples} samples.`
      : "New patterns now need your approval.";
    await refreshStylePlaybook();
  } catch (_err) {
    statusEl.textContent = "Failed to save style policy.";
  }
}

async function watchlistAction(action, identifier = "") {
  const statusEl = document.getElementById("style-status");
  const payload = { action };
  if (action === "add") {
    payload.identifier = document.getElementById("inp-watchlist-id").value.trim();
    payload.name = document.getElementById("inp-watchlist-name").value.trim();
    if (!payload.identifier) {
      statusEl.textContent = "Enter a @handle or UC... channel ID first.";
      return;
    }
  } else if (identifier) {
    payload.identifier = identifier;
  }
  try {
    const resp = await fetch("/api/style/watchlist", {
      method: "POST",
      headers: STUDIO_HEADERS,
      body: JSON.stringify(payload)
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusEl.textContent = "Watchlist update failed: " + (data.error || resp.status);
      return;
    }
    if (action === "add") {
      document.getElementById("inp-watchlist-id").value = "";
      document.getElementById("inp-watchlist-name").value = "";
    }
    statusEl.textContent = `Watchlist updated (${action}).`;
    await refreshStylePlaybook();
  } catch (_err) {
    statusEl.textContent = "Watchlist request failed.";
  }
}

document.getElementById("style-filter").onchange = (ev) => {
  activeStyleFilter = ev.target.value || "all";
  refreshStylePlaybook().catch(() => {});
};
document.getElementById("btn-scout-style").onclick = () => runStyleScout();
document.getElementById("btn-refresh-style").onclick = () => refreshStylePlaybook().catch(() => {});
document.getElementById("btn-save-style-settings").onclick = () => saveStyleSettings();
document.getElementById("btn-watchlist-add").onclick = () => watchlistAction("add");
document.getElementById("btn-watchlist-reset").onclick = () => watchlistAction("reset_defaults");

(async function boot() {
  await loadDefaults();
  followLocation();
  await Promise.all([refreshTopics(), refreshStylePlaybook()]);
})().catch(() => { document.getElementById("studio-meta").textContent = "Failed to load Studio API"; });
