# AverQel Rich Markdown, Interactive Cards, and QelConnect UI

## DeepSpace native visual scenes

DeepSpace, Query, and Aevora accept the app-owned `visual` JSON fence. A scene combines positioned
charts, metric and text panels, native shapes, custom vector paths, and connectors on one responsive
canvas. The renderer is implemented with AverQel's React and SVG components and its own visual
styles and motion; model output does not need to name or target an external visualization library.

Scenes use `format: "deepspace.visual.v1"` and inline data. The renderer accepts up to 240 scene
elements and up to 100 data points per chart, with a 500 KB specification ceiling. Canvas width is
240–2,400 px and height is 160–2,400 px. It supports bar, isometric
bar, line, area, scatter, donut, pie, radar, and gauge chart elements, along with text, metrics,
rounded panels, orbs, cubes, paths, and curved connectors. DeepSpace validates the scene size and
shape, blocks external resources, persists edits through the authenticated revision-checked visual
block endpoint, and can save scenes as Library artifacts. Users can export the app-rendered scene
as SVG or PNG. This is a composable native visual language rather than arbitrary code execution;
unsupported element types are rejected, and browser capacity still sets practical limits for very
large or complex scenes. Motion honors the operating system's reduced-motion preference.

AverQel natively renders interactive cards, charts, gauges, workflows, checklists, and hover previews inside **DeepSpace**, **Grounded Query**, and **Aevora** responses, alongside dedicated user-to-user messaging, attachment preview, and notification components in **QelConnect**.

## End-to-End Architecture

All three assistant surfaces share one canonical prompt contract (`SHARED_RICH_MARKDOWN_PROMPT` in [`backend/app/core/rich_markdown_prompt.py`](../../app/core/rich_markdown_prompt.py)) and a unified set of frontend Markdown renderers and UI primitives.

```mermaid
flowchart LR
    P["SHARED_RICH_MARKDOWN_PROMPT\n(backend/app/core/rich_markdown_prompt.py)"]
    P --> DS_BE["DeepSpace\n(chat_service.py)"]
    P --> GQ_BE["Grounded Query\n(prompt_templates.py)"]
    P --> AE_BE["Aevora\n(constants.py)"]

    DS_BE --> DS_FE["VisualMarkdownRenderer.tsx"]
    GQ_BE --> GQ_FE["MarkdownRenderer.tsx"]
    AE_BE --> AE_FE["Aevora Markdown.tsx"]

    DS_FE --> SHARED["Shared Rich Blocks & UI Primitives\n(frontend/components/markdown/* & ui/*)"]
    GQ_FE --> SHARED
    AE_FE --> SHARED
```

### Prompt Parity Enforcement

`SHARED_RICH_MARKDOWN_PROMPT` includes an **Automatic Selection Matrix** so **DeepSpace**, **Grounded Query**, and **Aevora** proactively select the best native visual block for the user's intent without requiring explicit formatting instructions. Alignment across all three assistant system prompts is enforced by [`backend/tests/unit/test_rich_markdown_prompt_parity.py`](../../tests/unit/test_rich_markdown_prompt_parity.py).

The shared prompt also tells each assistant to use a listed native visual format when the request fits, rather than claiming that the surface lacks that supported capability. It requires a specific limitation and a closest supported alternative when a request falls outside the renderer contract. Prompt instructions guide model behavior; they cannot guarantee that every provider will comply on every response.

### Visual-first default and fence contract corrections

`SHARED_RICH_MARKDOWN_PROMPT` (`backend/app/core/rich_markdown_prompt.py`, shared by DeepSpace, Query, and Aevora) now instructs a **visual-first default**: compose proactively with native visual blocks without being asked, mix blocks freely, and stay concise for greetings. Query's former inline visual/table/Mermaid instruction blocks in `backend/app/query/services/generation/prompt_templates.py` were removed; Query delegates to the shared prompt plus a one-line table-formatting rule, so Query no longer receives Query-specific chart/table/Mermaid hardening beyond the shared contract.

Fence-kind corrections in the shared prompt (chat surfaces only):

- `radar`, `gauge`, and `stats` **are** valid extended fence kinds. They are no longer listed as forbidden chart-style names; the remaining forbidden layout-as-fence names are `steps`, `timeline`, `comparison`, and `feature_grid`.
- New **`gallery`** fence: `{title, items[{src, alt, caption?}]}`. `src` must be a real http(s) or `/api/` URL from context — never invented.
- `card` payload requirements tightened: the evaluation layout requires a numeric `score{value, max > 0, tone}` plus at least one `metrics[]` entry; the referral layout requires `primary_metric` plus at least one `details[]` entry, with `code` allowed only when provided in context.

**Briefing OpenUI is a different format.** The Daily Briefing page
([16-daily-briefing-openui.md](16-daily-briefing-openui.md)) uses OpenUI Lang
(`@openuidev/react-lang`, `frontend/features/openui/`) — a positional-argument
program rendered by a separate library. It is not a rich-Markdown fence, must
not appear in chat prompts (parity tests assert its absence), and its
component names overlapping the table below does not imply a shared contract.

For diagrams, the shared prompt documents the supported Mermaid families and the editable `graph` JSON canvas. The graph renderer accepts up to 200 nodes and 500 edges, and each edge must reference existing node IDs. Use the `visual` JSON scene for custom compositions built from supported native shapes and connectors.

## Supported Interactive Markdown Blocks (DeepSpace, Grounded Query, Aevora)

Every interactive fenced block below supports **Preview / Code** switching and **Copy** controls inside the conversation stream.

| Fence Language(s) | UI Component | Purpose |
| --- | --- | --- |
| `calendar` | `CalendarEventCard` / `CalendarBlock` | Event cards with color bars, dotted draft style, opacity states, and `idle` → `loading` → `completed` action buttons. |
| `component-preview`, `preview-tooltip` | `ComponentPreviewTooltip` / `ComponentPreviewBlock` | Hover/focus portal preview tooltips with built-in previews and `"Preview not found"` fallback. |
| `email`, `email-compose`, `mail` | `EmailComposeCard` / `EmailComposeBlock` | Interactive email/message compose cards with validated recipient chip modal, inline subject/body editing, and `RaisedButton` Send CTA. |
| `files`, `file-preview`, `attachments` | `FilePreview` / `FilePreviewBlock` | Attachment cards with 20+ smart file-type icons/badges, image thumbnails, upload progress spinner, and remove controls. |
| `menu`, `nested-menu` | `NestedMenu` / `NestedMenuBlock` | Sectioned drill-down action menus with hover submenus and live selection feedback. |
| `notification`, `notifications` | `NotificationCard` / `NotificationBlock` | System and QelConnect alert cards with unread indicators, **Mark as read**, typed action buttons, and relative timestamps. |
| `radar`, `radar-chart` | `RadarChart` / `RadarChartBlock` | Multi-series polar SVG radar charts with axis value + dimension labels, hover inspection, and automatic legend. |
| `cta`, `actions`, `buttons` | `RaisedButton` / `ActionButtonsBlock` | 3D tactile CTA buttons with automatic luminance-based text contrast (`colorUtils.ts`). |
| `kpi`, `stat-row`, `stats` | `StatRow` / `StatRowBlock` | Compact KPI tiles with optional units and `up` / `down` / `neutral` trend indicators. |
| `tweet`, `twitter`, `x-post`, `social` | `TwitterCard` + `AuthorTooltip` / `TwitterCardBlock` | Social post cards with verified badge, quoted posts, media, interactive Like/Retweet counts, and author profile hover popover. |
| `weather`, `forecast` | `WeatherCard` / `WeatherBlock` | Condition-themed weather cards with °C/°F unit switcher, collapsible 5-day forecast, and metrics grid. |
| `workflow`, `automation` | `WorkflowCard` / `WorkflowCardBlock` | Workflow automation cards with rotated category icons, execution counts (`1.2K runs`), trigger labels, and Run/Create actions. |
| `goal`, `okr` | `GoalCard` / `GoalCardBlock` | Goal and OKR progress cards with color-coded progress bar, status badges (`On Track`, `At Risk`, `Completed`, `Paused`), and expandable milestones. |
| `todo`, `checklist`, `tasks` | `TodoItem` / `TodoBlock` | Interactive chat checklists with completion counter (`2 / 5 done`), priority badges, due dates, and subtasks. Separate from DeepSpace's agentic `todo_write` planner. |
| `gauge`, `meter` | `GaugeChart` / `GaugeChartBlock` | Semi-circle SVG radial gauge meters with animated arc fill, score/max display, and green/amber/red thresholds. |

### External Link Previews, Normalization, Card Alignment, & Inline Spinners

- **Shared Markdown & Infographic Normalization (`markdown.ts`, `infographic.ts`, `CardBlock.tsx`):** `normalizeMarkdown()` splits single-line pipe tables and aligns separator column counts; `isInfographicJsonPayload()` supports `layout` + `items` payloads (`comparison`, etc.); and `CardBlock` headers use `!m-0` on `<h3>` with `items-center` vertical alignment when no subtitle is present.
- **External Link Previews (`LinkPreview`):** All `http://` and `https://` Markdown links in **DeepSpace**, **Grounded Query**, **Aevora**, and **QelConnect** render interactive `LinkPreview` hover/focus cards with `IntersectionObserver` lazy metadata fetching and caching, while `#citation-*` (`InlineCitation`), `#` anchors, and `mailto:` links retain their standard behavior.
- **Inline & Tool-Calling Spinners (`WaveSpinner`):** Full-page loading (`AverQelLoading`) remains unchanged. Distinct `WaveSpinner` configurations are used for inline busy states:
  - **DeepSpace** (`ThinkingPanel.tsx`): `square3x3` + `spiral` (`cyan`, `rounded`) for running tool and timeline steps.
  - **Grounded Query** (`Composer.tsx`): `diamond` + `ripple` (`primary`, `circle`) for active attachment processing.
  - **Aevora** (`PipelinePicker.tsx`): `square2x2` + `horizontal` (`emerald`, `rounded`) for model catalog refresh.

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
