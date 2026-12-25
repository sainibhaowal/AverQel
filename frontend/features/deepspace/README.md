# `frontend/features/deepspace/`

Feature module for DeepSpace extracted helpers, types, and public exports.

| Path | Responsibility |
| --- | --- |
| `thread/` | Mission, timeline, and agent-step helpers extracted from `thread.ts` ([`thread/README.md`](thread/README.md)) |
| `chat/` | Chat client helpers, parsers, and queue types ([`chat/README.md`](chat/README.md)) |
| `page/` | Workspace bounds, note HTML, and visual revision helpers ([`page/README.md`](page/README.md)) |
| `thread-ui/` | Thread virtualization, layout, and motion helpers ([`thread-ui/README.md`](thread-ui/README.md)) |
| `library/` | Library drawer types, limits, and error helpers ([`library/README.md`](library/README.md)) |
| `composer/` | Composer attachment/runtime types, resize, and icon helpers ([`composer/README.md`](composer/README.md)) |
| `index.ts` | Public re-export surface for core DeepSpace thread state and reducer |

Route entries and stateful UI remain under [`../../app/dashboard/deepspace/`](../../app/dashboard/deepspace/page.tsx).
