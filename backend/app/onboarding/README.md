# First-Steps Onboarding (`backend/app/onboarding/`)

Zero-migration interactive onboarding checklist that computes live completion
state from existing tenant- and user-scoped tables.

## Endpoint

- `GET /api/v1/onboarding/checklist` — returns `completed_count`,
  `total_count`, `progress_percent`, `all_completed`, and the ordered `steps`
  list with deep links into Settings, MCP, Skills, Todos, and Automations.
