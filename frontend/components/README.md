# `frontend/components/`

Shared, reusable UI components imported via `@/components/...`.

## Structure

| Folder | Responsibility |
| --- | --- |
| `auth/` | Auth video background, disabled overlays, MFA gates |
| `brand/` | AverQel, DeepSpace, and QelConnect logos/marks ([`brand/README.md`](brand/README.md)) |
| `dashboard/` | Shared dashboard widgets, sidebar, upload/inspector modals |
| `layout/` | App shell pieces (`AuthGuard`, `TitleBar`, `NotificationCenter`, `ToastProvider`) |
| `legal/` | Shared policy layout and section components |
| `markdown/` | Rich Markdown block renderers, callouts, infographics, and previews |
| `onboarding/` | Welcome and quick provider setup flows |
| `profile/` | Avatar, account menu, and identity editor |
| `providers/` | Provider configuration forms, badges, OAuth/login panels, pickers |
| `query/` | Grounded Query citation, confidence, banner, and trace UI |
| `ui/` | Low-level primitives, tooltips, dialogs, and cards (`compact-select.tsx` for inline dot selects; `RoundedSelect.tsx` for full portal comboboxes) |

Back to [`frontend/README.md`](../README.md).
