# providers/services - Provider service sub-domains

Index for all 38 service modules under `backend/app/providers/services/`, grouped into 6
sub-domain folders. `__init__.py` re-exports core provider protocols, types, registry, and services.

| Subfolder | Modules | Responsibility |
| --- | ---: | --- |
| `adapters/` | 19 | Concrete provider implementations (`anthropic`, `cohere`, `google`, `lmstudio`, `local_desktop`, `local_deterministic`, `manus_agent`, `ollama`, `openai_codex` + config, `openai_compatible` + config, `opencode_zen`, `openrouter`, `searxng`, `sentence_transformers`, `tavily`, `voice_api`, `builtin_local_models`) |
| `catalog/` | 4 | `models_catalog.py`, `models_service.py`, `reasoning_capabilities.py`, `reasoning_capability_discovery.py` |
| `core/` | 4 | `base.py`, `registry.py`, `tool_definitions.py`, `types.py` |
| `management/` | 3 | `health_service.py`, `management_service.py`, `selection_service.py` |
| `security/` | 3 | `oauth_service.py`, `secret_crypto.py`, `secret_service.py` |
| `utils/` | 5 | `context_window.py`, `image_inputs.py`, `model_retry.py`, `url_resolution.py`, `usage_normalizer.py` |

See [providers/README.md](../README.md) for API routes, data models, `data/` catalog shards,
dependencies, security notes, and tests.
