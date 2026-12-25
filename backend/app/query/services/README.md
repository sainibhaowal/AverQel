# query/services - Grounded query service sub-domains

Index for all 13 service modules under `backend/app/query/services/`, grouped along the query
pipeline (`orchestration/` → `retrieval/` → `generation/`):

| Subfolder | Modules | Responsibility |
| --- | --- | --- |
| `orchestration/` | `classifier.py`, `service/` (split package; see `orchestration/service/README.md`), `trace_service.py` | Query routing/classification, orchestration, and execution tracing |
| `retrieval/` | `chunk_cache.py`, `dataset_indexing.py`, `reranker_service.py`, `retrieval_service.py`, `snippet_service.py` | Hybrid retrieval, reranking, snippet extraction, chunk caching, and dataset indexing |
| `generation/` | `answer_service.py`, `followup_service.py`, `prompt_templates.py`, `synthesis_service.py`, `visual_blocks.py` | Answer synthesis, prompt templates, follow-up suggestions, and rich visual blocks |

See [query/README.md](../README.md) for API routes, data models, workers, dependencies, security,
and tests.
