---
name: disclosing-tool-and-skill-use
description: Use when using tools, invoking Superpowers skills, running verification, deploying changes, or summarizing non-trivial work for the user.
---

# Disclosing Tool And Skill Use

## Overview

Be explicit about process without leaking sensitive output. Users should be able to tell which major tools and Superpowers skills shaped the work.

## Core Rule

- Before applying a Superpowers skill, say in commentary: `Using <skill> to <purpose>`.
- When running meaningful tools, mention the category of work in progress updates, for example tests, deployment, logs, service health, or file inspection.
- For non-trivial final summaries, include one concise line: `Tools/Skills Used: <main tools>; <skills>`.
- Do not disclose secrets, raw tokens, credentials, or sensitive command output.

## What Counts

Mention:
- Superpowers skills invoked, such as `systematic-debugging` or `test-driven-development`.
- Major tool categories, such as `read`, `grep`, `bash`, `apply_patch`, `task`, `todowrite`.
- Verification commands that support completion claims.

Do not over-list:
- Tiny repeated reads.
- Internal-only bookkeeping unless it affects the result.
- Sensitive or noisy logs; summarize safely.

## Final Summary Pattern

```text
Tools/Skills Used: read/grep/bash/apply_patch/todowrite; systematic-debugging, test-driven-development, verification-before-completion.
```

## Baseline Failure This Prevents

An agent may correctly use skills and tools during debugging, then omit them from the final answer. That makes the process hard to audit. This skill requires explicit disclosure in progress and final summaries.
