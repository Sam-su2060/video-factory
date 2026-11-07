# Codex CLI coordination: installed-version exploration

Observed on 2026-11-07, using **codex-cli 0.98.0**. This is not a new agent
framework, a model-quality benchmark or production QA qualification.

## Authorization and observed capabilities

The user confirmed authentication and approved querying/exploring capabilities
and models plus one bounded read-only static review of `858f53c`. That scope is
not standing permission for more provider calls, edits, upgrades, persistent
configuration changes or native agent spawning. No such changes were made.

- Local help confirms non-interactive `exec`, `exec resume`, commit/working-tree/
  base-branch `review`, model selection, JSON events, output JSON Schema and
  `read-only` / `workspace-write` / `danger-full-access` sandbox choices.
- The installed app-server generated **168 JSON schemas**. Actual `initialize`,
  `model/list` and sanitized `config/read` queries succeeded without a model turn.
  Credentials/config bodies were not exposed or committed.
- Installed thread/turn schemas support model overrides, turn reasoning effort,
  structured output, ephemeral threads and read-only approval/sandbox settings.
  Review schemas support commit targets and inline/detached delivery. Schema
  support is not an executed test of every capability.
- Native multi-agent `collab` is **experimental and disabled**. Enabled
  `collaboration_modes` offers `plan`/`default` presets; this does not mean agent
  delegation is active. Current upstream docs have newer agent-role settings
  that must not be assumed compatible with this older client.

## Catalog advertised by the installed client

| Model | Advertised reasoning efforts | Role to evaluate, not benchmarked |
|---|---|---|
| `gpt-5.2-codex` (default) | low, medium, high, xhigh | Focused code review/implementation |
| `gpt-5.2` | low, medium, high, xhigh | Design and requirements cross-check |
| `gpt-5.1-codex-max` | low, medium, high, xhigh | Alternative deeper code review |
| `gpt-5.1-codex-mini` | medium, high | Small triage/test-case tasks |

All advertise text/image input. This is **not** a full account entitlement
inventory, inference test for every model, price/quality comparison, or proof that
newer/stronger models are unavailable. An older client/cache can underreport
choices. No model override or upgrade was tried in this exploration.

## Recommended conservative coordination

1. Keep the main agent responsible for scope, source edits, deterministic tests
   and coherent authorized commits.
2. Use a fresh, bounded read-only reviewer on a sanitized immutable checkpoint.
   Require concrete findings, paths, narrow line ranges, reachable scenarios and
   regression suggestions in structured JSON, not a generic approval score.
3. Disable unnecessary shell/MCP/web/image/collaboration tools for a static
   review; never use a sandbox bypass. Do not send runtime credentials, operator
   asset data or auth/config contents as model context.
4. Reproduce/triage findings locally. Model opinions are not executed tests,
   independent human approval, legal clearance, a `td approve` action or
   production qualification. An empty review is not a correctness certificate.
5. Additional reviewers/roles need explicit provider scope/budget. If editing is
   later approved, use separate worktrees/disjoint ownership rather than racing
   on the same worktree. Do not recursively spawn agents, retry providers,
   upgrade clients or change roles/models outside the approved scope.

## Bounded trial: unresolved, not a successful review

The trial requested a single static `codex exec` review of supplied code, not an
execution of native `review --commit`. The sanitized packet was **140036 bytes**,
hash-bound to `858f53c2627f22ca9b249f2141986268f2ea1ae9`, in a private directory
outside the repository. It requested the default model (no override), high
reasoning effort, read-only sandbox, no shell/MCP/web/image/native-collab tools,
structured output with tests/production approval constrained false, and a
240-second internal budget.

The outer tool timed out at **260 seconds before a review report was produced**.
No completed structured response/findings or usage were captured; actual model
inference/access and cost remain **unconfirmed/unknown**, not zero or a pass.
Repository HEAD/status matched the pre-trial snapshot. No uniquely tagged trial
process remained at scoped cleanup. No second Codex/model run was made.

The first local wrapper wrote the large stdin packet before draining output or
entering its deadline loop. This can deadlock on pipes; it is a **possible transport
issue, not a proven diagnosis of this Codex run**. A dummy local child that emits
300000 stderr bytes before reading stdin passed using concurrent
`Popen.communicate(input=..., timeout=...)`; no model/provider call was involved.
Any approved retry must use concurrent input/output handling, an enforced outer
process-group deadline and private partial-log capture. A new scoped provider
approval is required; do not simply raise the timeout and auto-retry.

Private evidence is under `/tmp/opencode/codex-capabilities-qdd_nkhz/`:
`catalog.json`, `capability-summary.json`, installed `schema/`,
`review/packet-manifest.json`, `review/review-report.json`, and
`transport-check.json`. Scratch artifacts are ephemeral; these paths are not a
durable archive. No credentials or raw config bodies are part of this document.
