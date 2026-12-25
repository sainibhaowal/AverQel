# deepspace/services - DeepSpace service sub-domains

Index for all 33 service modules under `backend/app/deepspace/services/`, grouped into 7
sub-domain folders. `__init__.py` re-exports `DeepSpaceChatService`.

| Subfolder | Modules | Responsibility |
| --- | ---: | --- |
| `chat/` | 6 | `chat_service/` (split package; see `chat/chat_service/README.md`), `conversation_retrieval.py`, `provider_circuit.py`, `reasoning_privacy.py`, `run_events.py`, `turn_queue.py` |
| `context/` | 3 | `context_budget.py`, `context_cache.py`, `context_epoch.py` |
| `library/` | 5 | `dataset_derivatives.py`, `library_storage.py`, `library_uploads.py`, `media_artifacts.py`, `temporary_assets.py` |
| `research/` | 3 | `browser_reader.py`, `sandbox_executor.py`, `url_reader.py` |
| `runtime/` | 8 | `execution_batches.py`, `instruction_discovery.py`, `permission_rules.py`, `replay_trace.py`, `runtime_policy.py`, `runtime_store.py`, `runtime_transitions.py`, `task_loop.py` |
| `tools/` | 6 | `mcp_bridge.py`, `mcp_result_store.py`, `mcp_tool_broker.py`, `native_tool_broker.py`, `tool_registry.py`, `tool_result_store.py` |
| `voice/` | 2 | `stt_service.py`, `tts_service.py` |

See [deepspace/README.md](../README.md) for API routes, data models, workers, dependencies,
security notes, and tests.
