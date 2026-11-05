# Remotion YouTube Studio Project

A Remotion-based video production project for YouTube content creation.

## Project Structure

```
video-factory/remotion/
├── README.md           # This file
├── package.json        # Project configuration and scripts
├── remotion.config.ts  # Remotion configuration
├── tsconfig.json       # TypeScript configuration
├── src/
│   ├── index.ts        # Entry point
│   ├── Root.tsx        # Root component
│   └── compositions/
│       └── MainVideo.tsx  # Main video composition
└── scripts/
    └── render.sh       # Render scripts
```

## Getting Started

### Prerequisites

- Node.js version from `.node-version` (24.22.2)
- npm; use the committed lockfile

### Installation

```bash
npm ci
```

### Development

```bash
npm run studio
```

### Render Video

```bash
npm run render        # AgentSkillsVideo — the composition production renders
npm run render:main   # MainVideo — legacy bundled-timeline composition
```

Production renders are driven by `video_factory.server` inside the container, which invokes `remotion render AgentSkillsVideo` with per-job props and a bounded frame range; these npm scripts are local development conveniences only. This is the single canonical source tree. Repo service units mount the complete `src/` directory from an immutable release without hiding `node_modules` or `public` assets.

## Notes

Fonts and OFL licenses are under `src/fonts/`. The pinned browser is acquired during image build, not rendering. See `../../docs/operations/video-factory-b1-b2-rollout.md` before changing dependencies or deploying.
