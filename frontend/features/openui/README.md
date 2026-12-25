# `frontend/features/openui/`

Daily Briefing OpenUI Lang renderer, component library, store, and SSE stream client.

| Path | Responsibility |
| --- | --- |
| `library.tsx` | Library registry (`briefingOpenUILibrary`) and prompt generator (`getBriefingOpenUIPrompt`) |
| `library/shared.tsx` | Shared context, `StreamReveal`, tone badge mapping, and action types |
| `library/layout-blocks.tsx` | `BriefingPage`, `HeroBanner`, `KpiRow`/`KpiCard`, `SectionGrid`, `CardSection`, `CalloutBanner`, `TabsPanel`/`TabItem` |
| `library/workspace-blocks.tsx` | `TodoListBlock`, `EmailListBlock`, `CalendarListBlock`, `NotificationListBlock`, `ScheduleListBlock`, `PinListBlock` |
| `library/chart-blocks.tsx` | 14 chart and sparkline blocks backed by `@openuidev/react-ui` |
| `library/content-blocks.tsx` | `TagRowBlock`, `ProgressListBlock`, `AccordionBlock`, `DataTableBlock`, `MarkdownNote` |
| `library/weather-widget.tsx` | Interactive weather widget artwork and city switcher |
| `library/feed-and-links.tsx` | `NewsFeedBlock`, `DiscoverCardsBlock`, and `ActionLinks` |
| `BriefingOpenUIRenderer.tsx` | Scoped OpenUI `<Renderer>` wrapper |
| `briefing-store.ts` | Client snapshot/stream state store |
| `stream.ts` | SSE streaming client for briefing lanes |
| `openui-theme.css` | Scoped `.openui-briefing-scope` theme CSS |
| `index.ts` | Public feature barrel export |

Full architecture map: [`../../docs/openui-integration-map.md`](../../docs/openui-integration-map.md).
