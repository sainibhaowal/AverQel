# Frontend test layout

Frontend tests are grouped by test runner and by the feature they cover. Keep
Vitest tests under `unit/`, Playwright browser tests under the sibling `../e2e/`
directory, and do not mix generated reports with source tests.

```text
frontend/
├── e2e/                         # Playwright browser workflows
└── tests/
    ├── README.md
    ├── setup/
    │   └── vitest.setup.ts      # Shared jsdom/test-library setup
    └── unit/
        ├── features/            # Tests grouped by product feature
        │   ├── admin/
        │   ├── aevora/
        │   ├── auth/
        │   ├── automations/
        │   ├── collections/
        │   ├── dashboard/
        │   ├── deepspace/
        │   ├── documents/
        │   ├── feedback/
        │   ├── marketing/
        │   ├── mcp/
        │   ├── notifications/
        │   ├── onboarding/
        │   ├── openui/
        │   ├── profile/
        │   ├── providers/
        │   ├── query/
        │   ├── settings/
        │   ├── support/
        │   ├── voice/
        │   └── workspace/
        ├── fixtures/            # Shared test-only data and helpers
        ├── lib/                 # Tests for frontend/lib/ modules
        └── shared/              # Cross-feature APIs, UI, and utilities
            ├── api/
            ├── components/
            ├── desktop/
            ├── editor/
            ├── markdown/
            ├── platform/
            ├── telemetry/
            ├── visualization/
            ├── realtime-singleton.test.tsx
            └── wave-spinner.test.tsx
```

## Placement rules

- Put a test under `unit/features/<feature>/` when it primarily covers one
  product area. Keep its existing descriptive filename.
- Put cross-feature behavior under `unit/shared/<concern>/`; use `fixtures/`
  for reusable test data, not for assertions or standalone tests.
- Put Vitest bootstrap and environment configuration under `setup/`.
- Keep browser workflows in `frontend/e2e/`. Vitest and Playwright have
  different environments, fixtures, and isolation requirements.
- Import application code through the configured `@/` alias so moving a test
  between feature folders does not change application import paths. Use the
  `@/tests/unit/fixtures/` alias for shared Vitest fixtures.
- Vitest discovers `unit/**/*.test.ts` and `unit/**/*.test.tsx` recursively.
  Run the suite with `pnpm --dir frontend test`; run a focused test with, for
  example, `pnpm --dir frontend exec vitest run tests/unit/features/aevora/aevora-pipeline-picker.test.tsx`.

Test evidence belongs in the ignored `frontend/test-results/` and
`frontend/playwright-report/` output directories, not beside test source.
