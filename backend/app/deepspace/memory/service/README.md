# service - DeepSpace memory and todo service package

Split from monolithic `service.py` while preserving `from app.deepspace.memory.service import MemoryService`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`MemoryService` + all module symbols) |
| `_base.py` | — | `MemoryServiceMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, helpers, types, constants |
| `service.py` | 1 | `MemoryService` composing all mixins |
| `todo_service.py` | — | `TodoService` |
| `queries.py` | 13 | memory listing, search, and retrieval |
| `mutations.py` | 12 | memory creation, updates, and deletion |
| `preferences.py` | 12 | preferences and extraction helpers |
| `maintenance.py` | 12 | dedup, pruning, and summary helpers |
