# deepspace/models - DeepSpace ORM model sub-domains

Index for all 25 SQLAlchemy model modules under `backend/app/deepspace/models/`, grouped into 8
sub-domain folders mirroring `deepspace/services/`. All table names and Alembic migrations are
unchanged; `__init__.py` re-exports core models and `app/infra/database/model_registry.py` imports
every table for discovery.

| Subfolder | Modules | Files |
| --- | ---: | --- |
| `chat/` | 8 | `conversation.py`, `conversation_context_summary.py`, `conversation_retrieval_chunk.py`, `message.py`, `message_version.py`, `queue_control.py`, `queued_turn.py`, `request_metric.py` |
| `context/` | 1 | `context_epoch.py` |
| `library/` | 6 | `artifact_job.py`, `library_upload.py`, `media_artifact.py`, `workspace_file.py`, `workspace_file_version.py`, `workspace_folder.py` |
| `memory/` | 2 | `agent_memory.py`, `agent_memory_preferences.py` |
| `research/` | 1 | `research.py` |
| `runtime/` | 4 | `agent_activity.py`, `agent_runtime.py`, `agent_todo.py`, `mission_snapshot.py` |
| `schedules/` | 2 | `schedule.py`, `schedule_run.py` |
| `voice/` | 1 | `voice_settings.py` |

See [deepspace/README.md](../README.md) for API routes, services, workers, dependencies, and tests.
