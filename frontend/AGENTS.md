# AverQel Frontend Agent Instructions

This file provides frontend-specific engineering guidance for coding agents.
Always follow the repository-root [`AGENTS.md`](../AGENTS.md) and
[`AGENT_ENGINEERING_STANDARD.md`](../AGENT_ENGINEERING_STANDARD.md) first.

## Architecture & Placement Rules

- `app/` owns Next.js App Router routes, layouts, `error.tsx`, `global-error.tsx`, `loading.tsx`, and `not-found.tsx`. Do not create parallel `app/components/`, `app/lib/`, `app/hooks/`, or `app/context/` roots.
- `providers/` owns application-wide React context providers (`AuthContext`, `ThemeContext`, `VoiceAssistantContext`) imported via `@/providers/...`.
- `features/` owns self-contained product modules with explicit public exports (currently `features/openui/`).
- `components/` owns reusable cross-feature UI imported via `@/components/...`, including `components/brand/` for logos/marks. Keep filenames case-unique across macOS/Windows (`compact-select.tsx` vs `RoundedSelect.tsx`).
- `hooks/` owns shared React hooks imported via `@/hooks/...`. Place new `use*` hooks here instead of `lib/`.
- `lib/` owns shared API clients (`lib/api/`), crypto (`lib/crypto/`), exports (`lib/export/`), streaming (`lib/streaming/`), and utilities imported via `@/lib/...`.
- `types/` owns ambient TypeScript declarations (`.d.ts`) only.

## Verification Commands

Run from the repository root (or omit `--dir frontend` inside `frontend/`):

```bash
pnpm --dir frontend lint
pnpm --dir frontend typecheck
pnpm --dir frontend test
pnpm --dir frontend format:check
pnpm --dir frontend e2e:smoke
```

- Never run `pnpm --dir frontend format` across the whole repo as a shortcut; format only the files you changed.
- Never point Playwright E2E tests at active development, staging, or production environments. See [`e2e/README.md`](e2e/README.md).
- Update the relevant folder `README.md` or `docs/` guide when changing structure, commands, configuration, or contracts.
