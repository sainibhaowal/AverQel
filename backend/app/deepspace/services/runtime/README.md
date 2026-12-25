# DeepSpace Runtime (`deepspace/services/runtime`)

Core execution policies, task ledger, replay traces, and per-run tool-loop guardrails.

## Key modules

| File | Responsibility |
| --- | --- |
| `runtime_policy.py` | Tool allowlist (`read` / `write` / `interactive`), `before_tool` / `after_tool` hooks, `is_read_only()`. |
| `loop_guard.py` | Per-run `ToolLoopGuard` & LRU `ToolLoopGuardRegistry`: tracks identical failures, same-tool failure streaks, repeated non-read calls, and caches repeated read-only results. |
| `task_loop.py` | Conversation-scoped durable task ledger and workspace file helpers. |
| `replay_trace.py` | Replayable runtime trace helpers. |
| `execution_batches.py` | Tool execution batching helpers. |
| `permission_rules.py` | Permission evaluation rules. |
| `runtime_transitions.py` | Run state transition validators. |
| `runtime_store.py` | Persistence layer for runs, steps, and events. |

## Tool-loop guardrail defaults (`loop_guard.py`)

| Guardrail | Warn threshold | Block threshold | Behavior |
| --- | --- | --- | --- |
| Identical failing call | 2 failures | 3 failures | Returns synthetic error stopping repeated failing calls. |
| Same-tool failure streak | 3 consecutive | 5 consecutive | Stops runaway tool retries; resets on success. |
| Repeated read-only call | — | — | Served from this run's bounded LRU cache (`max_cached_results=64`). |
| Repeated non-read call | 2 calls | 3 calls | Warns, then blocks duplicate side-effecting calls. |

## Tests

- `backend/tests/unit/test_deepspace_loop_guard.py`
- `backend/tests/unit/test_deepspace_runtime.py`
- `backend/tests/unit/test_deepspace_runtime_transitions.py`
