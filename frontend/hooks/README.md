# `frontend/hooks/`

Shared React hooks imported via `@/hooks/...`.

## Current hooks

| Hook | Purpose |
| --- | --- |
| `use-browser-approval-expiry.ts` | Countdown/expiry tracking for browser approval prompts |
| `useHotkeys.ts` | Keyboard shortcut listener hook |
| `useVisibilityAwareInterval.ts` | Polling interval that pauses when the document tab is hidden |

## Rules

- Place reusable `use*` hooks here instead of `lib/`.
- Back to [`frontend/README.md`](../README.md).
