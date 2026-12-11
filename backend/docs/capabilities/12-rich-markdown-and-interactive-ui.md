# AverQel Rich Markdown, Interactive Cards, and QelConnect UI

AverQel natively renders interactive cards, charts, gauges, workflows, checklists, and hover previews inside **DeepSpace**, **Grounded Query**, and **Aevora** responses, alongside dedicated user-to-user messaging, attachment preview, and notification components in **QelConnect**.

## End-to-End Architecture

All three assistant surfaces share one canonical prompt contract (`SHARED_RICH_MARKDOWN_PROMPT` in [`backend/app/core/rich_markdown_prompt.py`](../../app/core/rich_markdown_prompt.py)) and a unified set of frontend Markdown renderers and UI primitives.

```mermaid
flowchart LR
    P["SHARED_RICH_MARKDOWN_PROMPT\n(backend/app/core/rich_markdown_prompt.py)"]
    P --> DS_BE["DeepSpace\n(chat_service.py)"]
    P --> GQ_BE["Grounded Query\n(prompt_templates.py)"]
    P --> AE_BE["Aevora\n(constants.py)"]

    DS_BE --> DS_FE["DeepSpaceMarkdownRenderer.tsx"]
    GQ_BE --> GQ_FE["MarkdownRenderer.tsx"]
    AE_BE --> AE_FE["Aevora Markdown.tsx"]

    DS_FE --> SHARED["Shared Rich Blocks & UI Primitives\n(frontend/components/markdown/* & ui/*)"]
    GQ_FE --> SHARED
    AE_FE --> SHARED
```

### Prompt Parity Enforcement

`SHARED_RICH_MARKDOWN_PROMPT` includes an **Automatic Selection Matrix** so **DeepSpace**, **Grounded Query**, and **Aevora** proactively select the best native visual block for the user's intent without requiring explicit formatting instructions. Alignment across all three assistant system prompts is enforced by [`backend/tests/unit/test_rich_markdown_prompt_parity.py`](../../tests/unit/test_rich_markdown_prompt_parity.py).

## Supported Interactive Markdown Blocks (DeepSpace, Grounded Query, Aevora)

Every interactive fenced block below supports **Preview / Code** switching and **Copy** controls inside the conversation stream.

| Fence Language(s) | UI Component | Purpose |
| --- | --- | --- |
| `calendar` | `CalendarEventCard` / `SharedCalendarBlock` | Event cards with color bars, dotted draft style, opacity states, and `idle` → `loading` → `completed` action buttons. |
| `component-preview`, `preview-tooltip` | `ComponentPreviewTooltip` / `SharedComponentPreviewBlock` | Hover/focus portal preview tooltips with built-in previews and `"Preview not found"` fallback. |
| `email`, `email-compose`, `mail` | `EmailComposeCard` / `SharedEmailComposeBlock` | Interactive email/message compose cards with validated recipient chip modal, inline subject/body editing, and `RaisedButton` Send CTA. |
| `files`, `file-preview`, `attachments` | `FilePreview` / `SharedFilePreviewBlock` | Attachment cards with 20+ smart file-type icons/badges, image thumbnails, upload progress spinner, and remove controls. |
| `menu`, `nested-menu` | `NestedMenu` / `SharedNestedMenuBlock` | Sectioned drill-down action menus with hover submenus and live selection feedback. |
| `notification`, `notifications` | `NotificationCard` / `SharedNotificationBlock` | System and QelConnect alert cards with unread indicators, **Mark as read**, typed action buttons, and relative timestamps. |
| `radar`, `radar-chart` | `RadarChart` / `SharedRadarChartBlock` | Multi-series polar SVG radar charts with axis value + dimension labels, hover inspection, and automatic legend. |
| `cta`, `actions`, `buttons` | `RaisedButton` / `SharedActionButtonsBlock` | 3D tactile CTA buttons with automatic luminance-based text contrast (`colorUtils.ts`). |
| `kpi`, `stat-row`, `stats` | `StatRow` / `SharedStatRowBlock` | Compact KPI tiles with optional units and `up` / `down` / `neutral` trend indicators. |
| `tweet`, `twitter`, `x-post`, `social` | `TwitterCard` + `AuthorTooltip` / `SharedTwitterCardBlock` | Social post cards with verified badge, quoted posts, media, interactive Like/Retweet counts, and author profile hover popover. |
| `weather`, `forecast` | `WeatherCard` / `SharedWeatherBlock` | Condition-themed weather cards with °C/°F unit switcher, collapsible 5-day forecast, and metrics grid. |
| `workflow`, `automation` | `WorkflowCard` / `SharedWorkflowCardBlock` | Workflow automation cards with rotated category icons, execution counts (`1.2K runs`), trigger labels, and Run/Create actions. |
| `goal`, `okr` | `GoalCard` / `SharedGoalCardBlock` | Goal and OKR progress cards with color-coded progress bar, status badges (`On Track`, `At Risk`, `Completed`, `Paused`), and expandable milestones. |
| `todo`, `checklist`, `tasks` | `TodoItem` / `SharedTodoBlock` | Interactive chat checklists with completion counter (`2 / 5 done`), priority badges, due dates, and subtasks. Separate from DeepSpace's agentic `todo_write` planner. |
| `gauge`, `meter` | `GaugeChart` / `SharedGaugeChartBlock` | Semi-circle SVG radial gauge meters with animated arc fill, score/max display, and green/amber/red thresholds. |

### External Link Previews, Normalization, Card Alignment, & Inline Spinners

- **Shared Markdown & Infographic Normalization (`markdown.ts`, `infographicUtils.ts`, `CardBlock.tsx`):** `normalizeMarkdown()` splits single-line pipe tables and aligns separator column counts; `isInfographicJsonPayload()` supports `layout` + `items` payloads (`comparison`, etc.); and `CardBlock` headers use `!m-0` on `<h3>` with `items-center` vertical alignment when no subtitle is present.
- **External Link Previews (`LinkPreview`):** All `http://` and `https://` Markdown links in **DeepSpace**, **Grounded Query**, **Aevora**, and **QelConnect** render interactive `LinkPreview` hover/focus cards with `IntersectionObserver` lazy metadata fetching and caching, while `#citation-*` (`InlineCitation`), `#` anchors, and `mailto:` links retain their standard behavior.
- **Inline & Tool-Calling Spinners (`WaveSpinner`):** Full-page loading (`AverQelLoading`) remains unchanged. Distinct `WaveSpinner` configurations are used for inline busy states:
  - **DeepSpace** (`DeepSpaceThinkingPanel.tsx`): `square3x3` + `spiral` (`cyan`, `rounded`) for running tool and timeline steps.
  - **Grounded Query** (`QueryComposer.tsx`): `diamond` + `ripple` (`primary`, `circle`) for active attachment processing.
  - **Aevora** (`AevoraPipelinePicker.tsx`): `square2x2` + `horizontal` (`emerald`, `rounded`) for model catalog refresh.

## QelConnect Messaging, Attachments, and Notifications

**QelConnect** (`frontend/app/dashboard/admin/collections/[collectionId]/CollectionDetailClient.tsx`) and the global **NotificationCenter** (`frontend/components/layout/NotificationCenter.tsx`) use dedicated native components while preserving end-to-end encryption, reactions, read receipts, search, and moderation controls.

```mermaid
flowchart TD
    QC["QelConnect Room\n(CollectionDetailClient.tsx)"]
    QC --> MB["MessageBubble\n(Grouped sent/received bubbles)"]
    QC --> FP["FilePreview\n(Staged encrypted attachments)"]
    QC --> LP["LinkPreview\n(URL previews in chat messages)"]
    QC --> RT["Toasts\n(Action & status feedback)"]

    NC["NotificationCenter.tsx"]
    NC -->|"QelConnect & Workspace feeds"| NCard["NotificationCard\n(Mark read, Resolve/View, Clear)"]
```

- **Grouped Chat Bubbles (`MessageBubble`):** Applied exclusively inside QelConnect user-to-user conversations (`sent` and `received` variants with automatic `first` / `middle` / `last` / `none` consecutive grouping).
- **Staged Attachments (`FilePreview`):** Displays file type icons/badges, image thumbnails, upload progress overlay during encrypted send, and remove buttons.
- **Notifications (`NotificationCard`):** Renders `/collections/notifications` (QelConnect updates) and `/notifications` (workspace updates) inside `NotificationCenter`.

## Verification

- **Frontend ESLint & Vitest:**
  - `frontend/tests/unit/shared/markdown/rich-markdown-feature-parity.test.tsx` (cross-surface parity across **DeepSpace**, **Grounded Query**, and **Aevora**)
  - `frontend/tests/unit/shared/wave-spinner.test.tsx`
  - `frontend/tests/unit/features/collections/qelconnect-message-bubble.test.tsx`
  - `frontend/tests/unit/features/notifications/notification-preferences-page.test.tsx`
- **Backend Ruff & Pytest:**
  - `backend/tests/unit/test_rich_markdown_prompt_parity.py`
