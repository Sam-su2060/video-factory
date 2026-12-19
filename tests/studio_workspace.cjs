// Run the shipped script without a browser, network access or provider calls.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const fields = new Map();
function field(id) {
  if (!fields.has(id)) fields.set(id, { addEventListener() {} });
  return fields.get(id);
}
const context = vm.createContext({
  window: { addEventListener() {} },
  document: {
    getElementById: field, querySelector: field,
    querySelectorAll: () => [], addEventListener() {}
  },
  // Keep boot suspended before the initial defaults request resolves.
  fetch: () => new Promise(() => {})
});
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), context);
const specs = context.fieldSpecs().map(spec => spec.key);
const grouped = vm.runInContext('["aspect_ratio", ...quickSettings, ...settingGroups.flatMap(([, keys]) => keys)]', context);
assert.equal(new Set(grouped).size, grouped.length);
assert.deepEqual([...grouped].sort(), [...specs].sort());
assert.equal(grouped.length, 29);

const ratio = field("def_aspect_ratio");
const duration = field("def_target_duration_seconds");
duration.options = [0, 45, 60, 90, 240].map(value => ({ value: String(value), selected: value === 240 }));
ratio.value = "9:16";
duration.value = "240";
context.syncDurationOptions();
assert.equal(duration.value, "0");
assert.deepEqual(duration.options.map(o => o.disabled), [false, false, false, false, true]);
ratio.value = "16:9";
context.syncDurationOptions();
assert.deepEqual(duration.options.map(o => o.disabled), [false, true, false, false, false]);

const jobs = [{ job_id: "job_11111111", topic: "Browser cache", status: "completed" },
              { job_id: "job_22222222", topic: "Queues", status: "failed" }];
for (const query of ["  QUEUE", "2222", "FAILED"]) {
  assert.deepEqual(context.filterRecentJobs(jobs, query), [jobs[1]]);
}
assert.deepEqual(context.filterRecentJobs(jobs, "missing"), []);

async function checkTopicCard() {
  const requests = [];
  context.fetch = async (_url, opts) => {
    requests.push(JSON.parse(opts.body));
    return { ok: false, status: 503, json: async () => ({}) };
  };
  context.collectChangedOverrides = () => ({
    audience: "Other draft", aspect_ratio: "9:16", motion_mode: "on", target_duration_seconds: 240
  });
  await context.generateFromTopic("topic_example", null, "default", "16:9");
  await context.generateFromTopic("topic_example", null, "builders", "9:16");
  assert.deepEqual(requests[0], {
    aspect_ratio: "16:9", overrides: { motion_mode: "on", target_duration_seconds: 240 }
  });
  assert.equal(requests[1].overrides.target_duration_seconds, 0);
  assert.equal(requests[1].overrides.captions_enabled, true);
  assert.equal(requests[1].overrides.audience, context.getAudiencePresetById("builders").audience);
  assert.equal(requests[1].audience_preset, "builders");
}
checkTopicCard().catch(error => { console.error(error); process.exitCode = 1; });
