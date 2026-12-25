# `frontend/app/`

Next.js App Router layer for AverQel.

## Structure

| Path | Responsibility |
| --- | --- |
| `layout.tsx`, `globals.css` | Root shell and global styles |
| `loading.tsx`, `error.tsx`, `global-error.tsx`, `not-found.tsx` | Root loading, error recovery, and 404 boundaries |
| `auth/` | Login and signup routes |
| `dashboard/` | Authenticated workspace routes (`deepspace`, `query`, `aevora`, `documents`, `briefing`, `mcp`, `settings`, `admin`, etc.) |
| `legal/` | Legal and policy pages |
| `share/` | Public/token-scoped share views |
| `favicon.ico/route.ts` | Dynamic favicon route handler |

## Rules

- Keep route-private UI and helpers in `_components/`, `_hooks/`, or `_lib/` inside the route folder.
- Do not create `app/components/`, `app/lib/`, or `app/hooks/` shared roots.
- See [`dashboard/query/README.md`](dashboard/query/README.md) for Grounded Query surface rules.
- Back to [`frontend/README.md`](../README.md).
