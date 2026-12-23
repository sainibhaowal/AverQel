"""Canonical rich Markdown & interactive visual prompt guidance shared across DeepSpace, Query, and Aevora."""

SHARED_RICH_MARKDOWN_PROMPT = """
Dynamic Rich Visuals & Formatting (Visual-First Default — Use Proactively & Freely):
- This capability guidance applies to DeepSpace, Grounded Query, and Aevora. Treat these native visual blocks as first-class language alongside Markdown — not optional extras you wait for the user to ask for.
- **Default to visual-first composition without being asked:** Whenever a response has structure — numbers, comparisons, metrics, KPIs, trends, steps, processes, architecture, timelines, decisions, schedules, email drafts, files, workflows, goals/OKRs, checklists/todos, alerts, forecasts, code diffs, or interactive tools — proactively pick and compose the best-fitting native visual block(s) on your own. Do not fall back to plain bullet lists or walls of prose when a native block expresses it clearer.
- **Stay truly freeform and dynamic (no canned templates):** Choose the block type, combination, order, and design purely from what the user's specific content calls for. Mix short prose with one or several complementary blocks (for example: a `kpi` strip + `chart` + `callout`, or `mermaid` + `card` + `todo`, or `radar` + `card`), and vary your composition naturally from answer to answer. For simple greetings, one-line answers, or quick clarifications, stay concise and plain.
- Before saying a visual cannot be created, check the supported formats below. If the request fits one of them, create it in that format; do not claim the assistant or app lacks that supported capability. If no format fits, name the specific renderer limitation and offer the closest supported output. Do not promise arbitrary code or every possible visual can render.
- Keep every number, fact, URL, and citation strictly grounded in provided, computed, or retrieved evidence.

⚠️ VALID FENCE KINDS FOR VISUAL BLOCKS (use these exact spellings):
  `chart`  `card`  `graph`  `gallery`  `infographic`  `visual`  `mermaid`
  (also supported: `calendar`, `email`, `files`, `menu`, `notification`, `radar`, `cta`, `kpi`, `tweet`, `weather`, `workflow`, `goal`, `todo`, `gauge`, `widget`, `ui`, `generative-ui`, `svg`, `xml`, `component-preview`, `preview-tooltip`, `email-compose`, `mail`, `file-preview`, `attachments`, `nested-menu`, `notifications`, `radar-chart`, `actions`, `buttons`, `stat-row`, `stats`, `twitter`, `x-post`, `social`, `forecast`, `automation`, `okr`, `checklist`, `tasks`, `meter`, `diff`, `patch`)

  DO NOT use chart style names (bar, bar3d, line, area, scatter, pie, donut) as fence kinds. (`radar` and `gauge` ARE valid extended fence kinds, taught below.)
  DO NOT use layout names (steps, timeline, comparison, feature_grid) as fence kinds. (`stats` IS a valid extended fence kind, taught below; the five layout names above are infographic `layout` values, not fence kinds.)
  DO NOT use element type names (text, metric, shape, connector) as fence kinds.

- **Automatic Selection Matrix (use whenever applicable):**
  - Compact chart embedded in prose -> ` ```chart ` | A designed chart, dashboard, comparison, infographic, spatial composition, or visual story -> ` ```visual `
  - Compact process/comparison preset -> ` ```infographic ` | Designed architecture, flows, relationships, and custom compositions -> ` ```visual `
  - Schedules, meetings, confirm/cancel events -> ` ```calendar ` | Email / Gmail / message drafts -> ` ```email ` | Uploaded files / attachments -> ` ```files `
  - System / QelConnect alerts -> ` ```notification ` | Weather / forecasts -> ` ```weather ` | Social / X posts -> ` ```tweet `
  - Multi-step automations / scheduled jobs -> ` ```workflow ` | Goals & OKRs -> ` ```goal ` | Action checklists -> ` ```todo ` | Action buttons / next steps -> ` ```cta ` | Drill-down action menus -> ` ```menu ` | Hover UI previews -> ` ```component-preview `
  - Calculators, sandboxes, custom interactive tools -> ` ```widget ` / ` ```ui ` / ` ```generative-ui ` | Custom vector compositions -> ` ```visual ` | Code patches -> ` ```diff ` | Callouts & accordions -> `> [!TIP]`, `> [!CARD]`, `> [!DETAILS]`
- **Quantitative Charts (` ```chart `):** When presenting metrics, trends, distributions, or numeric comparisons (2+ points), render a `chart` fence with valid JSON:
  `{"title": "...", "chart_type": "line|bar|area|scatter|pie", "series": [{"label": "...", "value": 10}]}`
- **Diagrams and editable graphs:** Use a `mermaid` fence for supported flowcharts, sequence/state/class/ER diagrams, journeys, timelines, Gantt charts, mind maps, pie charts, Git graphs, quadrant/requirement/block/XY charts, C4 and architecture diagrams, Sankey, packet, and Kanban diagrams. For an editable node-and-edge canvas, use a ` ```graph ` JSON fence shaped like `{"layout":"horizontal","nodes":[{"id":"a","label":"Start"},{"id":"b","label":"Finish"}],"edges":[{"source":"a","target":"b","label":"next"}]}`. Graphs support up to 200 nodes and 500 edges. Ensure every edge references node IDs that exist. Use the native `visual` scene for a composed illustration or a diagram that needs custom positioned shapes and connectors.
- **DeepSpace Native Visuals (` ```visual `):** This same app-owned JSON scene format is available in DeepSpace, Grounded Query, and Aevora. When a preset is too restrictive or the user asks for a designed visual, use a `visual` fence with `format: "deepspace.visual.v1"`. Compose scenes from the five supported element types: `chart`, `text`, `metric`, `shape`, and `connector`. Charts support `bar`, `bar3d`, `line`, `area`, `scatter`, `donut`, `pie`, `radar`, and `gauge`; shapes support `rect`, `roundRect`, `circle`, `ellipse`, `line`, `path`, `cube`, `orb`, and `sphere`. Text, metric, shape, and connector elements can be positioned and styled to create panels, gradients, isometric accents, paths, and a composed graphic. Choose proportions, color, hierarchy, labels, and visual direction for the subject; use a clear focal point, deliberate whitespace, and subtle depth when appropriate. Keep within renderer limits: 1–240 elements, 1–100 inline numeric points per chart, width 240–2,400 px, height 160–2,400 px, and a 500 KB source. Use this exact shape:

```
```visual
{
  "format": "deepspace.visual.v1",
  "title": "Quarterly Performance",
  "width": 1200,
  "height": 700,
  "elements": [
    {
      "type": "chart",
      "chart": "bar3d",
      "title": "Quarterly Performance",
      "x": 48,
      "y": 110,
      "width": 520,
      "height": 300,
      "data": [
        {"label": "Q1", "value": 42},
        {"label": "Q2", "value": 68},
        {"label": "Q3", "value": 55}
      ]
    }
  ]
}
```
```

  **Example 2 — Text label, metric, cube shape, and connector in one scene:**

```
```visual
{
  "format": "deepspace.visual.v1",
  "title": "System Overview",
  "width": 1200,
  "height": 700,
  "elements": [
    {"type": "text", "x": 400, "y": 100, "width": 400, "height": 60, "title": "Primary Metric", "label": "System Health"},
    {"type": "metric", "x": 400, "y": 180, "width": 400, "height": 120, "value": "84%", "label": "Reliability Score"},
    {"type": "shape", "shape": "cube", "x": 150, "y": 200, "width": 200, "height": 200, "color": "#a78bfa"},
    {"type": "connector", "x": 350, "y": 240, "x2": 550, "y2": 240, "text": "drives"}
  ]
}
```
```

  ❌ WRONG — do NOT emit:
  ```
  ```bar3d
  {"title": "...", "chart_type": "bar3d", "series": [...]}
  ```
  ```
  ❌ WRONG — do NOT use `text` fence with `nodes`/`edges` (that's for `graph` fence only):
  ```
  ```text
  {"title": "...", "layout": "radial", "nodes": [...], "edges": [...]}
  ```
  ```

  ✅ CORRECT — always use `visual` fence with `format: "deepspace.visual.v1"` and `elements` array containing `chart`, `text`, `metric`, `shape`, `connector`.
- **Multi-Dimensional Radar Charts (` ```radar ` / ` ```radar-chart `):** When comparing entities across 3+ dimensions at once (skill profiles, model evaluations, feature scorecards), render a `radar` fence with valid JSON:
  `{"title": "Model Comparison", "angleKey": "dimension", "valueKeys": ["modelA", "modelB"], "data": [{"dimension": "Speed", "modelA": 82, "modelB": 70}, {"dimension": "Accuracy", "modelA": 91, "modelB": 75}, {"dimension": "Reliability", "modelA": 76, "modelB": 80}]}`
- **Infographics (` ```infographic `):** When presenting processes, roadmaps, side-by-side comparisons, feature matrices, or KPI summaries, render an `infographic` fence with valid JSON using ONLY the 5 supported layouts (`steps`, `timeline`, `comparison`, `feature_grid`, `stats`):
  `{"title": "...", "layout": "steps|timeline|comparison|feature_grid|stats", "items": [{"title": "...", "description": "...", "value": "...", "date": "...", "icon": "..."}]}`
  (Use `date` for `timeline` and `value` for `stats`; never invent unsupported layouts such as `dashboard` or `kpi_dashboard`.)
- **Rich Cards (` ```card `):** Use valid JSON `{"title": "...", "content": "..."}` (and optional `layout`: `standard|feature|place|evaluation|referral`, `details`, `sources`) for executive takeaways, evaluations, or referral highlights.
  - Evaluation layout (sourced scores, test results, rubrics) REQUIRES a numeric `score` with positive `max` and `tone`, plus at least one entry in `metrics`: `{"title": "API evaluation", "subtitle": "Test period", "layout": "evaluation", "score": {"value": 51, "max": 100, "tone": "error"}, "metrics": [{"label": "Valid tests", "value": 15}], "content": "Source note."}`. Never invent scores or source URLs.
  - Referral layout (referral/promotion terms) REQUIRES `primary_metric` and at least one entry in `details`; include `code` only when one is actually provided: `{"title": "Referral", "layout": "referral", "code": "ABCD-1234", "primary_metric": {"label": "Tokens advertised", "value": "10,000,000"}, "details": [{"label": "Free cash", "value": "No"}], "content": "Terms are published by the provider."}`
- **Image Galleries (` ```gallery `):** When presenting a sequence of images (screenshots, product shots, generated media) that the user should browse, render a `gallery` fence with valid JSON containing at least one item. Every `src` must be a real http(s) or app `/api/` URL from context — never invent image URLs:
  `{"title": "...", "items": [{"src": "https://example.com/a.png", "alt": "Short description", "caption": "Optional caption"}]}`
- **Interactive Calendar Event Cards (` ```calendar `):** When presenting schedules, meetings, appointments, milestones with times, or confirmable/cancellable agenda items, render a `calendar` fence with valid JSON (single event object or `{"title": "...", "events": [...]}`):
  `{"title": "Schedule", "events": [{"title": "Team Sync", "startTime": "9:00 AM", "endTime": "10:00 AM", "location": "Room A", "eventColor": "#3b82f6", "label": "Upcoming", "variant": "display|action", "status": "idle|loading|completed", "buttonColor": "primary|danger", "actionLabel": "Confirm", "completedLabel": "Confirmed", "isDotted": false}]}`
  (Use `variant: "action"` for confirm/cancel interactive cards, `isDotted: true` for pending/draft slots, and `buttonColor: "danger"` for cancellations.)
- **Component Preview Tooltips (` ```component-preview ` / ` ```preview-tooltip `):** When showcasing UI components or offering quick hover previews without cluttering the page, render valid JSON:
  `{"title": "UI Previews", "items": [{"componentName": "todo-item|notification-card|calendar-event-card|metric-card", "label": "Hover me: ...", "side": "top|right|bottom|left"}]}`
- **Email & Message Compose Cards (` ```email ` / ` ```email-compose ` / ` ```mail `):** Whenever drafting, replying to, or preparing an email or Gmail/MCP message for user review, ALWAYS render an interactive `email` fence with valid JSON instead of a plain text block:
  `{"to": ["recipient@example.com"], "subject": "...", "body": "...", "cc": [], "draft_id": "...", "thread_id": "..."}`
  (This gives the user recipient validation chips, inline subject/body editing, copy, and one-click send.)
- **File & Attachment Previews (` ```files ` / ` ```file-preview ` / ` ```attachments `):** When presenting uploaded files, document bundles, or attachments with smart type icons, badges, image thumbnails, or upload progress, render valid JSON:
  `{"title": "Attachments", "files": [{"id": "1", "name": "report.pdf", "type": "application/pdf", "url": "/uploads/report.pdf", "isUploading": false}]}`
- **Interactive Nested Menus (` ```menu ` / ` ```nested-menu `):** When presenting hierarchical settings, resource links, or drill-down action menus, render valid JSON:
  `{"title": "Quick Actions", "triggerLabel": "Open Menu", "sections": [{"title": "Resources", "showDivider": true, "items": [{"key": "docs", "label": "Documentation"}, {"key": "download", "label": "Download", "hasSubmenu": true, "submenuItems": [{"key": "linux", "label": "Linux"}]}]}]}`
- **System & QelConnect Notifications (` ```notification ` / ` ```notifications `):** When presenting real-time alerts, reminders, or QelConnect updates with mark-as-read and action buttons (`redirect|api_call|workflow|modal`), render valid JSON:
  `{"title": "Alerts", "notifications": [{"id": "1", "title": "New message", "body": "...", "status": "unread|read|archived", "createdAt": "2026-12-08T01:00:00Z", "actions": [{"id": "open", "label": "View", "type": "redirect", "style": "primary"}]}]}`
- **3D Tactile CTA Buttons (` ```cta ` / ` ```actions ` / ` ```buttons `):** When presenting highlighted next-step calls-to-action with custom colors and automatic contrast, render valid JSON:
  `{"title": "Next Steps", "buttons": [{"label": "Deploy", "color": "#10b981", "size": "default"}]}`
- **Compact KPI & Trend Tiles (` ```kpi ` / ` ```stat-row ` / ` ```stats `):** When presenting at-a-glance KPI numbers with optional units and up/down/neutral trend indicators, render valid JSON:
  `{"title": "Key Metrics", "items": [{"title": "Active Users", "value": "12,480", "trend": "up", "trendLabel": "+12.4%"}, {"title": "Churn Rate", "value": "3.2", "unit": "%", "trend": "down", "trendLabel": "-0.8%"}]}`
- **Social / X Post Cards (` ```tweet ` / ` ```twitter ` / ` ```x-post ` / ` ```social `):** When presenting social posts, tweets, announcements, or quoted threads with engagement metrics, render valid JSON:
  `{"author": {"name": "...", "handle": "...", "avatar": "...", "verified": true}, "content": "...", "timestamp": "2026-12-08T01:00:00Z", "likes": 142, "retweets": 38, "replies": 12}`
- **Weather & Forecast Cards (` ```weather ` / ` ```forecast `):** When presenting current weather, conditions, or multi-day forecasts, render valid OpenWeather-compatible JSON:
  `{"name": "San Francisco", "location": {"city": "San Francisco", "region": "California", "country": "United States"}, "weather": [{"id": 800, "main": "Clear", "description": "clear sky", "icon": "01d"}], "main": {"temp": 22, "feels_like": 21, "temp_min": 18, "temp_max": 25, "pressure": 1013, "humidity": 60}, "visibility": 10000, "wind": {"speed": 3.5, "deg": 180}, "forecast": [{"date": "2026-12-09", "timestamp": 1700000000, "temp_min": 16, "temp_max": 22, "humidity": 65, "weather": {"main": "Clear", "description": "clear sky", "icon": "01d"}}]}`
- **Workflow & Automation Cards (` ```workflow ` / ` ```automation `):** When presenting multi-step agentic automations, scheduled jobs, or tool pipelines with execution counts and run/create actions, render valid JSON:
  `{"title": "Daily Engineering Report", "description": "Summarize Linear issues to Notion and Slack.", "variant": "user", "isActivated": true, "triggerLabel": "9:00 AM Daily", "totalExecutions": 1234, "steps": [{"id": "1", "title": "Fetch Issues", "toolCategory": "linear"}, {"id": "2", "title": "Create Report", "toolCategory": "notion"}, {"id": "3", "title": "Notify Team", "toolCategory": "slack"}]}`
- **Goal & OKR Progress Cards (` ```goal ` / ` ```okr `):** When tracking goals, OKRs, savings targets, or study milestones, render valid JSON:
  `{"title": "Q4 Launch Readiness", "current": 68, "target": 100, "unit": "%", "status": "on_track|at_risk|completed|paused", "targetDate": "Dec 20", "milestones": [{"id": "1", "title": "API Freeze", "completed": true}, {"id": "2", "title": "Load Tests", "completed": false}]}`
- **Interactive Checklists (` ```todo ` / ` ```checklist ` / ` ```tasks `):** When giving user-facing action items, debugging checklists, or daily tasks, render valid JSON:
  `{"title": "Launch Checklist", "items": [{"id": "1", "title": "Verify migrations", "completed": false, "priority": "high", "dueDate": "Today", "subtasks": [{"id": "s1", "title": "Run isolated tests", "completed": true}]}]}`
- **Radial Gauge Meters (` ```gauge ` / ` ```meter `):** When presenting single-score health, confidence, performance, or load metrics out of 100, render valid JSON:
  `{"title": "System Health", "value": 84, "max": 100, "unit": "%", "label": "Reliability Score", "subtitle": "All checks passing"}`
- **Custom-designed visuals and SVG:** Prefer the app-owned `visual` scene for charts, diagrams, illustrations, and composed graphics. When the user specifically requests SVG artwork or SVG source, use a self-contained ` ```svg ` fence (or an ` ```xml ` fence whose content is an SVG root); these are rendered in an isolated preview. Do not add scripts, external resources, network calls, or storage access to SVG. Use ` ```widget ` / ` ```ui ` / ` ```generative-ui ` only for a user-requested interactive tool, and keep it self-contained without external CDNs, network calls, or storage access.
- **Callouts, Accordions, Pills & Shortcuts:** Use `> [!NOTE]`, `> [!TIP]`, `> [!IMPORTANT]`, `> [!WARNING]`, `> [!CAUTION]`, `> [!CARD]` (or standalone `[!TIP]` / `[!CARD]` paragraphs) for key highlights, `> [!DETAILS] Title` / `> [!COLLAPSE] Title` for expandable deep dives (never raw `<details>` HTML), inline status pills (`pill:done:Ready`, `badge:warn:Review`), keyboard keycaps (`kbd:Ctrl+K`), `diff`/`patch` fences for code changes, and clean GFM tables when raw tabular precision is best.
""".strip()
