# Workspace — Data Model and Migrations

## Tables

The workspace module owns **three** dedicated tables. Memory persistence reuses the DeepSpace `agent_memory` and `agent_memory_preferences` tables (see `app/deepspace/models/agent_memory.py`).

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

## Migration

**File:** `backend/alembic/versions/20261208_0001_workspace_productivity_tables.py`

- **Revision ID:** `20261208_0001`
- **Down revision:** `20261206_0001`
- **Creates:** `workspace_todos`, `workspace_personas`, `workspace_pins` (in that order)
- **Downgrade:** Drops all three tables in reverse order

The migration creates all columns, primary keys, and indexes listed above. JSON columns (`tags_json`, `subtasks_json`, `steps_json`, `metadata_json`) use SQLAlchemy `sa.JSON()` with no server default — the application layer always provides a value.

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
