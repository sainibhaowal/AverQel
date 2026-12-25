# `frontend/features/`

Self-contained product feature modules with explicit public exports (`index.ts`).

## Current modules

| Module | Purpose | Docs |
| --- | --- | --- |
| `admin/` | Admin collection detail media, helpers, and types | [`admin/README.md`](admin/README.md) |
| `aevora/` | Aevora workspace controls, constants, and browser sites panel | [`aevora/README.md`](aevora/README.md) |
| `automations/` | Automations announcer and shared feature UI | [`automations/README.md`](automations/README.md) |
| `deepspace/` | DeepSpace feature entry and public thread state surface | [`deepspace/README.md`](deepspace/README.md) |
| `documents/` | Documents Hub upload activity, status polling, and detail types/helpers | [`documents/README.md`](documents/README.md) |
| `mcp/` | MCP Marketplace, Composio panel, policies, and inspector components | [`mcp/README.md`](mcp/README.md) |
| `openui/` | Daily Briefing OpenUI Lang renderer, 38-component library, store, and SSE stream client | [`openui/README.md`](openui/README.md) |
| `query/` | Grounded Query code-block syntax, shell, and Mermaid utilities | [`query/README.md`](query/README.md) |

## Rules

- Expose each feature's public API through its `index.ts`.
- Keep feature-specific components, hooks, stores, schemas, and stream clients inside the feature folder.
- Back to [`frontend/README.md`](../README.md).
