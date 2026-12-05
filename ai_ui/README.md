# ai_ui — the assistant-ui panel

The AI workspace's replacement frontend. It is a normal Vite + React + TypeScript app that builds into
`backend/static/ai2/`, which Flask serves at `/ai2`. **Node exists only at build time**; a source
checkout runs the committed bundle with no toolchain.

```bash
npm ci
npm run build        # tsc --noEmit && vite build -> ../backend/static/ai2/
```

## What is ours and what came from the registry

- `src/components/assistant-ui/elements/`, `src/components/ui/`, `src/hooks/` are **source we own**,
  installed from the assistant-ui / shadcn registries. They are edited here: their strings come from
  the product catalogue (`src/i18n.ts`), their colours/radii from OMM-ZEN tokens (`src/styles.css`).
  Re-running the installer with `--force` overwrites those edits.
- `scripts/registry.mjs` installs registry items without `npx shadcn`, because this workspace's npm
  refuses the `--allow-scripts` flag the CLI passes to its dependency install. It writes the same
  files the CLI would; dependencies are printed for a normal `npm install`.
- `src/App.tsx`, `src/useAiSession.ts`, `src/model.ts`, `src/api.ts`, `src/attachments.ts` are the
  product's own glue: the event reducer, the external-store runtime, the SSE door and the product
  tool cards. That is the code to read when the panel behaves differently from the classic one.

## Look

Tailwind is imported **without preflight** and with `important`: the classic page's reset is
unlayered and would otherwise erase every utility. The shadcn variables in `src/styles.css` are
aliases of `--paper/--ink/--line/--radius/--font`, so the panel reads as OMM-ZEN, not as the
library's default theme. Do not add a second palette or a default stylesheet.

## Freshness

`npm run build` writes `build.json` with a hash of `src/` plus `package*.json`.
`tests/unit/frontend/test_ai2_build.py` fails when the committed bundle no longer matches its
sources; rebuild instead of editing `backend/static/ai2/` by hand.
