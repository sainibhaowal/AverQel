# Workspace — Data Model and Migrations

## Tables

The workspace module owns **four** dedicated tables (the fourth,
`workspace_briefing_snapshots`, was added after the original three). Memory
persistence reuses the DeepSpace `agent_memory` and `agent_memory_preferences`
tables (see `app/deepspace/models/memory/agent_memory.py`). Briefing schedules are
not a workspace table: they are `deepspace_schedules` rows with
`kind="daily_briefing"` (see §Migration).

### `workspace_todos`

Defined in `backend/app/workspace/models.py` (`WorkspaceTodo`).

| Column | Type | Nullable | Default | Index | Notes |
|---|---|---|---|---|---|
| `id` | `String` (UUID) | NO | `_new_id()` (UUID7) | PK | Primary key |
| `tenant_id` | `String` | NO | — | YES | Tenant scope |
| `user_id` | `String` | NO | — | YES | User scope |
| `title` | `String(300)` | NO | — | — | Task title |
| `description` | `Text` | YES | — | — | Optional details |
| `status` | `String(32)` | NO | `"pending"` | YES | `pending` \| `in_progress` \| `completed` \| `archived` |
| `priority` | `String(16)` | NO | `"medium"` | — | `low` \| `medium` \| `high` \| `urgent` |
| `due_at` | `DateTime(timezone=True)` | YES | — | YES | Due timestamp (UTC) |
| `project` | `String(120)` | YES | — | YES | Project tag |
| `tags_json` | `JSON` | NO | `[]` | — | List of tag strings |
| `subtasks_json` | `JSON` | NO | `[]` | — | List of `{id, title, completed}` dicts |
| `source` | `String(32)` | NO | `"manual"` | — | `manual` \| `deepspace` \| `aevora` \| `mail` \| `briefing` |
| `source_ref` | `String(255)` | YES | — | — | External reference (e.g., email message ID) |
| `completed_at` | `DateTime(timezone=True)` | YES | — | — | Set when `status` becomes `completed` |
| `created_at` | `DateTime(timezone=True)` | NO | `datetime.now(UTC)` | — | Creation timestamp |
| `updated_at` | `DateTime(timezone=True)` | NO | `datetime.now(UTC)` | — | Auto-updated on write |

**Indexes:**

- `ix_workspace_todos_tenant_id` — single-column on `tenant_id`
- `ix_workspace_todos_user_id` — single-column on `user_id`
- `ix_workspace_todos_status` — single-column on `status`
- `ix_workspace_todos_project` — single-column on `project`
- `ix_workspace_todos_due_at` — single-column on `due_at`
- `ix_workspace_todos_tenant_user_status` — composite `(tenant_id, user_id, status)` — the hot path for list queries

### `workspace_personas`

Defined in `backend/app/workspace/models.py` (`WorkspacePersona`).

| Column | Type | Nullable | Default | Index | Notes |
|---|---|---|---|---|---|
| `id` | `String` (UUID) | NO | `_new_id()` | PK | Primary key |
| `tenant_id` | `String` | NO | — | YES | Tenant scope |
| `user_id` | `String` | NO | — | YES | User scope |
| `kind` | `String(24)` | NO | `"persona"` | YES | `persona` \| `playbook` |
| `name` | `String(120)` | NO | — | — | Display name |
| `description` | `String(500)` | YES | — | — | Short summary |
| `system_instructions` | `Text` | NO | — | — | Injected into agent prompts |
| `steps_json` | `JSON` | NO | `[]` | — | Playbook step list (strings) |
| `default_mode` | `String(24)` | NO | `"both"` | — | `deepspace` \| `aevora` \| `both` |
| `is_active` | `Boolean` | NO | `false` | — | Only one active `persona` per user |
| `created_at` | `DateTime(timezone=True)` | NO | `datetime.now(UTC)` | — | Creation timestamp |
| `updated_at` | `DateTime(timezone=True)` | NO | `datetime.now(UTC)` | — | Auto-updated on write |

**Indexes:**

- `ix_workspace_personas_tenant_id` — single-column on `tenant_id`
- `ix_workspace_personas_user_id` — single-column on `user_id`
- `ix_workspace_personas_kind` — single-column on `kind`
- `ix_workspace_personas_tenant_user_kind` — composite `(tenant_id, user_id, kind)`

**Single-active-persona invariant:** When a persona is created or activated with `is_active=True` and `kind="persona"`, `WorkspaceService._deactivate_all_personas()` sets `is_active=False` on all other active personas for the same `(tenant_id, user_id)`. Playbooks (`kind="playbook"`) can be active independently.

### `workspace_pins`

Defined in `backend/app/workspace/models.py` (`WorkspacePin`).

| Column | Type | Nullable | Default | Index | Notes |
|---|---|---|---|---|---|
| `id` | `String` (UUID) | NO | `_new_id()` | PK | Primary key |
| `tenant_id` | `String` | NO | — | YES | Tenant scope |
| `user_id` | `String` | NO | — | YES | User scope |
| `source_surface` | `String(32)` | NO | `"deepspace"` | — | `deepspace` \| `query` \| `aevora` |
| `conversation_id` | `String(120)` | YES | — | YES | Source conversation reference |
| `message_id` | `String(120)` | YES | — | YES | Source message reference |
| `title` | `String(240)` | NO | — | — | Pin title |
| `excerpt` | `Text` | NO | — | — | Pinned content (up to 12000 chars via schema) |
| `tags_json` | `JSON` | NO | `[]` | — | List of tag strings |
| `metadata_json` | `JSON` | NO | `{}` | — | Arbitrary metadata dict |
| `created_at` | `DateTime(timezone=True)` | NO | `datetime.now(UTC)` | YES | Creation timestamp (sort key) |

**Indexes:**

- `ix_workspace_pins_tenant_id` — single-column on `tenant_id`
- `ix_workspace_pins_user_id` — single-column on `user_id`
- `ix_workspace_pins_conversation_id` — single-column on `conversation_id`
- `ix_workspace_pins_message_id` — single-column on `message_id`
- `ix_workspace_pins_tenant_user_created` — composite `(tenant_id, user_id, created_at)` — the hot path for list queries (ordered by `created_at DESC`)

### `workspace_briefing_snapshots`

Defined in `backend/app/workspace/models.py` (`WorkspaceBriefingSnapshot`),
registered in `model_registry.py`. Stores the latest generated Daily Briefing
OpenUI page per user. Full contract/lifecycle:
[`../capabilities/16-daily-briefing-openui.md`](../capabilities/16-daily-briefing-openui.md) §6.

| Column | Type | Nullable | Default | Index | Notes |
|---|---|---|---|---|---|
| `id` | `String` (UUID7-with-fallback) | NO | `_new_id()` | PK | Primary key |
| `tenant_id` | `String` | NO | — | YES | **String, not a UUID FK** (unlike `DeepSpaceSchedule.tenant_id`); scope by equality |
| `user_id` | `String` | NO | — | YES | String, no FK — **no cascade on tenant/user deletion** (orphans possible; no retention/deletion job exists) |
| `openui_code` | `Text` | NO | — | — | Full merged OpenUI Lang program |
| `provider` | `String(64)` | YES | — | — | Provider type that generated the snapshot |
| `model` | `String(160)` | YES | — | — | Model name that generated the snapshot |
| `lanes_json` | `JSON` | NO | `[]` (server default) | — | `[{id, label, status}]` incl. skipped lanes |
| `snapshot_json` | `JSON` | NO | `{}` (server default) | — | Enriched compact snapshot (emails/memories/weather/news included — privacy note in capability 16 §3.2/§11) |
| `generated_at` | `DateTime(timezone=True)` | NO | set on upsert | — | Generation time |
| `updated_at` | `DateTime(timezone=True)` | NO | set on upsert | — | Same instant as `generated_at` per upsert |

**Constraints/indexes:** unique `(tenant_id, user_id)`
(`uq_workspace_briefing_snapshots_tenant_user`), composite index
`ix_workspace_briefing_snapshots_tenant_user`, single-column tenant/user
indexes. **Semantics:** one row per `(tenant_id, user_id)`, overwritten in
place on every successful generation; no version column, no history, no TTL.
Failed generation returns before upsert, so the previous snapshot survives.

**Lane JSON shape** (`lanes_json` entries and the in-memory `BriefingLane`):
`{id, label, prefix, score, components[], data, guidance}` in code;
persisted as `[{id, label, status}]` with `status ∈ ready|empty|error|skipped`.
The 14 lane ids, prefixes, score formulas, and skip reasons are specified in
capability 16 §3.

## Migration

**File:** `backend/alembic/versions/20261208_0001_workspace_productivity_tables.py`

- **Revision ID:** `20261208_0001`
- **Down revision:** `20261206_0001`
- **Creates:** `workspace_todos`, `workspace_personas`, `workspace_pins` (in that order)
- **Downgrade:** Drops all three tables in reverse order

The migration creates all columns, primary keys, and indexes listed above. JSON columns (`tags_json`, `subtasks_json`, `steps_json`, `metadata_json`) use SQLAlchemy `sa.JSON()` with no server default — the application layer always provides a value.

**Subsequent briefing migrations** (source graph; current head `20261222_0001`):

| Revision | Down revision | Change |
| --- | --- | --- |
| `20261220_0001` | `20261219_0002_automation_tables` | Adds `deepspace_schedules.kind` (`String(32)` NOT NULL, server default `"deepspace"`) + index |
| `20261220_0002` | `20261220_0001` | Alters `deepspace_schedules.conversation_id` to nullable (briefing schedules are user-level jobs, `conversation_id=NULL`) |
| `20261221_0001` | `20261220_0002` | Browser agent tables (capability 15 §4.6) |
| `20261222_0001` | `20261221_0001` | Creates `workspace_briefing_snapshots` (above table) |

No kind-based DB constraint prevents a `kind="deepspace"` row with NULL
`conversation_id`; the regular dispatcher filters by kind. Apply migrations
only via the isolated-test procedure first
(`../security/isolated-test-runs.md`); the source graph is not evidence any
target has applied them (see `../release/05-post-v1-8-0-change-index.md` §3).

## JSON payload shapes

### `workspace_todos.tags_json`

```json
["urgent", "client", "q4"]
```

### `workspace_todos.subtasks_json`

```json
[
  { "id": "abc123", "title": "Draft outline", "completed": false },
  { "id": "def456", "title": "Review with team", "completed": true }
]
```

Each subtask has `id` (string, 1–64 chars), `title` (string, 1–300 chars), `completed` (boolean).

### `workspace_personas.steps_json`

```json
[
  "Fetch daily briefing and pending high-priority todos",
  "Check connected inbox & calendar for urgent items today",
  "Produce a prioritized top-3 plan"
]
```

Playbook steps are plain strings (max 25, each stripped of whitespace on write).

### `workspace_pins.metadata_json`

```json
{
  "model": "gemini-2.5-pro",
  "token_count": 1234,
  "source_url": "https://example.com"
}
```

Arbitrary key-value pairs set by the client or agent tool. No schema enforcement beyond JSON serializability.

## Memory tables (reused from DeepSpace)

Workspace memory endpoints use `app.deepspace.memory.service.MemoryService`, which reads/writes:

- `agent_memory` — individual memory items (key, value, scope, tags, importance_score, source, etc.)
- `agent_memory_preferences` — per-user preferences (`automatic_capture_enabled`, `review_inferred_memories`, `memory_retrieval_enabled`)

These tables are owned by the DeepSpace module and migrated by DeepSpace migrations. The workspace module does not create or alter them.
