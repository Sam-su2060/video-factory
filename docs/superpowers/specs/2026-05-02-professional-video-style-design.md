# Professional Video Style Design

## Goal

Upgrade the n8n video factory so generated technical videos look like carefully produced professional tech YouTube explainers, not repetitive generic slide shows.

## Target Style

Use a hybrid default style:

- Engineer Cinema: cinematic architecture visuals, crisp SVG diagrams, animated system flow.
- Hands-On Lab: realistic terminal commands, config snippets, and code panels when the topic is technical.
- Executive Data Story: metric cards, comparison panels, and table scenes when the topic asks for benefits, ROI, cost, metrics, or business impact.

## Current Problems From Execution 49

- The generated script used `diagram` for every section.
- Diagram data was usually only two generic nodes, producing sparse scenes.
- No code, terminal, config, comparison, or table scenes appeared.
- Existing code panels are readable but visually basic.
- Existing prompt asks for variety but does not enforce it.

## Architecture

The upgrade keeps the existing pipeline shape:

`n8n workflow -> n8n bridge -> video-factory server.py -> props.json -> Remotion AgentSkillsVideo.tsx`

The server remains responsible for script schema, normalization, fallback validation, and asset generation. Remotion remains responsible for deterministic rendering of each section based on `visual_hint` and section fields.

## Server Changes

Update `video-factory/overrides/server.py` and keep `video-factory/build/server.py` in sync.

- Add `table` to `VALID_VISUAL_HINTS`.
- Extend `build_prompt()` schema with `table_headers`, `table_rows`, and `comparison_items`.
- Require at least three different visual hints across generated sections.
- Require no more than 40 percent of sections to use the same hint.
- Require technical topics to include at least two concrete sections using `terminal`, `config`, or `code` when relevant.
- Require diagram-like sections to use three to five concrete nodes, not generic two-node diagrams.
- Add sanitizers for table and comparison fields.
- Add post-normalization visual rebalancing so repetitive all-diagram outputs are corrected before audio/render.

## Remotion Changes

Update `video-factory/overrides/remotion/src/compositions/AgentSkillsVideo.tsx` and keep `video-factory/build/remotion/src/compositions/AgentSkillsVideo.tsx` in sync.

- Extend `AgentVideoSection` with table and comparison fields.
- Add `TablePanel` for spreadsheet-like scenes.
- Add `ComparisonPanel` for side-by-side options, before/after, or ROI comparisons.
- Improve `CodeBlock` with lightweight syntax highlighting, a stronger header bar, and a maximum visible line count.
- Route `visual_hint === "table"` to `TablePanel`.
- Route `visual_hint === "comparison"` to `ComparisonPanel` when structured comparison data exists.

## Testing

Use Python `unittest` for server prompt/normalization behavior and TypeScript typecheck for Remotion.

- Test that the prompt documents the new style contract and schema fields.
- Test that repetitive two-node diagram outputs are rebalanced.
- Test that table fields are sanitized and preserved.
- Test that comparison fields are sanitized and preserved.
- Run `npm run typecheck` in `video-factory/build/remotion`.

## Deployment

The live service mounts override files from `/var/lib/video-factory/overrides`. After source changes, deploy updated override files to the live mount paths and restart `video-factory.service`.

No database migration is required. Old job artifacts remain unchanged. New runs will use the new schema and panels.

## Success Criteria

- A generated technical video uses multiple visual formats instead of all sections being diagrams.
- Diagram sections have enough concrete structure to look intentional.
- Business-impact prompts can display table/comparison scenes.
- The pipeline remains compatible with existing generated sections that do not include new fields.
- Tests and TypeScript typecheck pass.
