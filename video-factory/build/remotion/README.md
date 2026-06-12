# Remotion YouTube Studio Project

A Remotion-based video production project for YouTube content creation.

## Project Structure

```
08_remotion_project/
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

- Node.js 18+
- npm or pnpm

### Installation

```bash
npm install
# or
pnpm install
```

### Development

```bash
npm run studio
# or
pnpm studio
```

### Render Video

```bash
npm run render        # AgentSkillsVideo — the composition production renders
npm run render:main   # MainVideo — legacy bundled-timeline composition
```

Production renders are driven by `server.py` inside the container, which invokes `remotion render AgentSkillsVideo` with per-job props and a bounded frame range; these npm scripts are local development conveniences only. `Root.tsx` and `compositions/AgentSkillsVideo.tsx` are mounted from `video-factory/overrides/` at runtime and must stay byte-identical to the copies here.

## Notes

This project was scaffolded in safe mode. Dependencies need to be installed separately.
