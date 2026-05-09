# Agent Memory Contract

## Behavioral Guidelines

When implementing changes, read [`CODING_GUIDELINES.md`](./CODING_GUIDELINES.md) for coding behavior standards.

When using tools or Superpowers skills, disclose them clearly:
- In commentary/progress, say which skill is being used and why before applying it.
- In final summaries for non-trivial work, include a short `Tools/Skills Used` line listing the main tools and skills invoked.
- Do not expose secrets, raw tokens, or sensitive command output while doing this.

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
