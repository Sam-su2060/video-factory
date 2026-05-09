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
npm run render
# or
pnpm render
```

## TODO

- [ ] Add your video compositions in `src/compositions/`
- [ ] Customize `MainVideo.tsx` with your content
- [ ] Update `remotion.config.ts` with project-specific settings
- [ ] Add additional assets to appropriate directories

## Notes

This project was scaffolded in safe mode. Dependencies need to be installed separately.
