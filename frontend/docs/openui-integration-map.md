# OpenUI integration map (implemented state)

> **Status correction (2026-12-23):** earlier revisions of this document
> described a shared chat OpenUI system — `openui-lang` fences in
> DeepSpace/Query/Aevora chat, an 84-component `openuiChatLibrary` rooted at
> `Card`, `frontend/components/openui/averqelLibrary.tsx`, a generated prompt
> constant (`backend/app/core/openui_prompt_generated.py`), `openui_state`
> persistence routes, dashboard/intelligent-ui libraries, and an
> `OPENUI_TELEMETRY_DISABLED` build flag. **None of that exists in this tree**
> (verified: no `frontend/components/openui/`, no such `.py` source, no
> `openui-state`/`openui_state` routes or fields in app code,
> `test_rich_markdown_prompt_parity.py` asserts chat prompts contain no
> `openui-lang`). Those sections are removed. This file now maps only the
> implemented system. The historical design must not be used as a client
> contract without a new reviewed design.

## 1. What exists: Daily Briefing OpenUI (only)

| Piece | Location |
| --- | --- |
| Packages | `@openuidev/react-lang ^1.4.1`, `@openuidev/react-ui ^0.20.8`, `zod ^4.6.7` (`frontend/package.json`). `zustand` is installed but the briefing store does not use it |
| Library | `frontend/features/openui/library.tsx` — `briefingOpenUILibrary = createLibrary({root: "BriefingPage", components: [...38]})` |
| Renderer | `frontend/features/openui/BriefingOpenUIRenderer.tsx` — `<Renderer library root="BriefingPage" isStreaming>`, hardcoded light `ThemeProvider`, theme CSS in `openui-theme.css` scoped under `.openui-briefing-scope` |
| Store | `frontend/features/openui/briefing-store.ts` — hand-rolled module-singleton external store (no zustand, no localStorage; `BRIEFING_CACHE_KEY` exported but unused, `hydrateBriefingStore` is a no-op shim) |
| Stream client | `frontend/features/openui/stream.ts` — `fetchWithAuth` POST + `response.body` reader, splits SSE frames on blank lines, 180 s timeout |
| Page | `frontend/app/dashboard/briefing/page.tsx` — DB-first load, lane chips, schedule bar, card interactions |
| Backend | `backend/app/workspace/briefing_openui/` + routes in `backend/app/workspace/api/router.py` (contract: `backend/docs/capabilities/16-daily-briefing-openui.md`) |

### Component library (38)

- **Layout:** `BriefingPage`, `HeroBanner`, `KpiRow`, `KpiCard`, `SectionGrid`,
  `CardSection`, `CalloutBanner`, `TabsPanel`, `TabItem`, `AccordionBlock`.
- **Workspace data:** `TodoListBlock`, `EmailListBlock`, `CalendarListBlock`,
  `NotificationListBlock`, `ScheduleListBlock`, `PinListBlock`,
  `WeatherWidgetBlock`, `NewsFeedBlock`, `DiscoverCardsBlock`, `TagRowBlock`.
- **Charts/infographics:** `BarChartBlock`, `HorizontalBarChartBlock`,
  `LineChartBlock`, `AreaChartBlock`, `PieChartBlock`, `RadialChartBlock`,
  `RadarChartBlock`, `FunnelChartBlock`, `SegmentedBarBlock`,
  `SingleStackedBarBlock`, `ScatterChartBlock`, `HeatmapChartBlock`,
  `CalendarHeatmapBlock`, `MiniSparklineBlock`, `ProgressListBlock`,
  `DataTableBlock`, `MarkdownNote`, `ActionLinks`.
  Chart primitives come from `@openuidev/react-ui`; the rest are AverQel
  `defineComponent`s with Zod v4 schemas. `MarkdownNote` renders plain React
  text, not Markdown.

### Format and transport

- **Format:** OpenUI Lang positional program (`var = Component(args…)`,
  object literals, arrays, `root` variable). No Markdown fences, no prose.
  This is **not** the chat rich-Markdown fence format (capability 12 in
  `backend/docs`), and chat prompts must not contain `openui-lang`.
- **Transport:** custom SSE over POST
  (`POST /api/v1/workspace/briefing/openui/stream`): `meta` → per-lane `lane`
  (merged-so-far code; lanes are buffered fully server-side and emitted on
  completion, never token-by-token) → `done`, or terminal `error`
  (`no_chat_provider`, `stream_failed`). The store replaces `code` wholesale
  per event. The parser also tolerates a legacy `chunk {delta}` event the
  backend never emits.
- **Persistence:** `GET /api/v1/workspace/briefing/openui/latest` returns the
  single persisted snapshot (`workspace_briefing_snapshots`, overwritten in
  place, no history/retention). Page load is DB-first; manual Refresh clears
  in-memory code and regenerates. No realtime subscription on this page.
- **Navigation loading:** dashboard links to CSS-heavy workspace routes,
  including Briefing, opt out of speculative Next.js prefetch; Automation
  links to dedicated DeepSpace sessions do the same. Their normal navigation
  still loads the route when clicked.
- **Prompt:** `getBriefingOpenUIPrompt()` generates the library prompt
  client-side and the frontend sends it as `library_prompt`; the backend
  **discards it** (lane prompts in `lanes.py` are hand-maintained and are the
  live contract — drift risk documented in capability 16 §4).

### Validation and safety (as implemented)

- Prompt layer: per-lane component allowlists (instruction-only).
- Backend: fence stripping, named-argument stripping, `CardSection` arity
  fix, variable namespacing. **No component allowlist check, no OpenUI parse,
  no retry, no length cap.**
- Frontend: `@openuidev/react-lang` renderer + per-component Zod schemas.
  Invalid-props/unknown-component behavior is package-internal and unverified;
  the page does not pass `onError`, so renderer errors are not surfaced by
  app code.
- XSS: no `dangerouslySetInnerHTML` in the library/renderer; model strings
  render as React text; news/discover URLs pass `safeHttpUrl` (external links
  `noopener noreferrer`); `ActionLinks` allows only `/dashboard/…` hrefs;
  thumbnails/favicons use `loading="lazy"` + `referrerPolicy="no-referrer"`
  (one fallback favicon omits the referrer policy).

### Card interactions

- `EmailListBlock` "+ Todo" → `POST /workspace/inbox/to-todo` (rejection not caught by the page handler).
- `NewsFeedBlock` cards are whole-card external links.
- `DiscoverCardsBlock` "Ask DeepSpace" → `/dashboard/deepspace?prompt=…`; "Pin" → `createPin` (no catch).
- `WeatherWidgetBlock` °C/°F toggle (local) and city switcher →
  `GET /workspace/briefing/weather?city=…` replacing **local widget state only**
  (not persisted; briefing not regenerated).

## 2. What does not exist (do not document as features)

- Shared chat OpenUI for DeepSpace/Query/Aevora (fences, libraries, actions
  wiring `Renderer.onAction`, `@ToAssistant`/`@OpenUrl` handling).
- `openui_state` / `PATCH …/openui-state` persistence on Query, DeepSpace, or
  Aevora messages/transcripts.
- `backend/app/core/openui_prompt_generated.py` and any `openui:prompt`
  generation script.
- `@openuidev/react-ui` dashboard/intelligent component libraries (only the
  chart primitives listed above are used).
- `OPENUI_TELEMETRY_DISABLED` in any package script or build config. (If a
  future change adds it, document the exact script/env here with evidence.)

## 3. Tests

- `frontend/tests/unit/features/openui/briefing-openui.test.tsx` — library
  root and a required component subset (omits several real components);
  generated prompt contents.
- `frontend/e2e/briefing-schedule.spec.ts` — route-mocked schedule lifecycle;
  does not render OpenUI content or exercise latest/stream.
- Backend: `backend/tests/unit/test_briefing_openui.py`,
  `test_briefing_openui_lanes.py`, `test_briefing_worker.py`,
  `test_workspace_briefing_schedule.py` (coverage map and gaps:
  `backend/docs/capabilities/16-daily-briefing-openui.md` §13).

## 4. Related documentation

- `backend/docs/capabilities/16-daily-briefing-openui.md` — full technical contract
- `backend/docs/capabilities/12-rich-markdown-and-interactive-ui.md` — the separate chat format
- `backend/docs/workspace/05-frontend-surfaces.md` — briefing page behavior
