# Agent Memory Contract

## Behavioral Guidelines

When implementing changes, read [`CODING_GUIDELINES.md`](./CODING_GUIDELINES.md) for coding behavior standards.

When using tools or Superpowers skills, disclose them clearly:
- In commentary/progress, say which skill is being used and why before applying it.
- In final summaries for non-trivial work, include a short `Tools/Skills Used` line listing the main tools and skills invoked.
- Do not expose secrets, raw tokens, or sensitive command output while doing this.

## Git Checkpoints

- When a coherent, non-trivial diff exists, proactively propose a local commit after a verified task/phase, before starting another phase or substantial refactor/runtime migration, and before handing off unfinished work. Do not silently accumulate several completed phases in the worktree.
- State the intended scope, proposed commit message, verification results and remaining blockers. Deployment, provider or deletion approvals are not prerequisites for proposing a code checkpoint.
- Require explicit user authorization before committing, either for one checkpoint or as recorded, scoped standing authorization. Without standing authorization, propose and await approval. In all cases, stage explicit paths and inspect the staged diff, including new files, for secrets, generated/runtime artifacts and unrelated user changes.
- Honor explicit standing authorization for its recorded scope: automatically commit each completed, verified coherent task/checkpoint without asking again. Announce scope, message and checks before committing; consult `HANDOFF.md` and the active plan for the authorization boundary. Do not extend it to unrelated or unverified work; ask if the scope is unclear or changes cannot be safely separated.
- Keep commits coherent and buildable. Split independent work; if source moves and behavior changes are already intertwined, explain a single verified checkpoint rather than inventing broken intermediate commits. Preserve unrelated work and do not rewrite existing history without permission.
- Record checkpoint hashes, verification, outstanding gates and any uncommitted scope in `HANDOFF.md` (and the video handoff when relevant). At handoff/final, explicitly report non-trivial uncommitted work and recommend its next checkpoint.
- Permission to commit locally does not authorize pushing, deploying, publishing, activating timers or deleting artifacts. These remain separate approval gates.

## Startup Routine
- Run `td usage --new-session` at conversation start, or after `/clear`.
- Use `td usage -q` for subsequent reads in the same conversation.
- Read this file first, then read `CLAUDE.md`, `PROJECT_MEMORY.md`, and `HANDOFF.md` before making changes.
- For any video-factory, rendering, TTS, n8n preview, or job-quality task, also read `VIDEO_FACTORY_HANDOFF.md` after `HANDOFF.md`.
- If your agent runtime does not auto-load `AGENTS.md`, manually read `AGENTS.md`, `CLAUDE.md`, `PROJECT_MEMORY.md`, and `HANDOFF.md` in that order before making changes.

## Required Memory Files
- `PROJECT_MEMORY.md` is evergreen project memory. It stores stable facts, operating constraints, and long-lived conventions.
- `HANDOFF.md` is rolling execution memory. It stores current state, open tasks, blockers, and next actions.
- `VIDEO_FACTORY_HANDOFF.md` is rolling video-factory execution memory. Read it for render-quality, TTS, preview, and generated-job context.
- If either file is missing, note it in your output and continue safely using repository facts.

## Update Rules
- Update `PROJECT_MEMORY.md` only when you confirm durable facts that should remain true across sessions.
- Update `HANDOFF.md` when work status changes, a blocker appears, or follow-up actions are identified.
- Keep entries short, factual, and easy to scan.
- Do not copy transient logs, one-off command output, or historical narrative into memory files.

## Secret and Redaction Policy
- Do not store secrets, tokens, passwords, private keys, cookies, or full credentials in any memory file.
- Redact sensitive values by keeping only minimal context, for example `sk-***` or `token:[redacted]`.
- If sensitive data is required for runtime work, keep it in approved secret storage and reference only the variable or source name.

## File Index
- `AGENTS.md`: startup and memory protocol contract.
- `CLAUDE.md`: Claude-specific repo guidance and architecture summary.
- `PROJECT_MEMORY.md`: canonical evergreen memory.
- `HANDOFF.md`: rolling handoff and execution state.
- `VIDEO_FACTORY_HANDOFF.md`: video-factory optimization and render-job handoff.
- `.sisyphus/*` and `.todos/*`: support artifacts, not canonical memory.
