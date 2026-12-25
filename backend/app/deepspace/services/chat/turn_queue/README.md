# turn_queue - DeepSpace turn queue store package

Split from monolithic `turn_queue.py` while preserving `from app.deepspace.services.chat.turn_queue import DeepSpaceTurnQueueStore`.

| File | Methods | Responsibility |
| --- | ---: | --- |
| `__init__.py` | — | Public re-exports (`DeepSpaceTurnQueueStore` + all module symbols) |
| `_base.py` | — | `TurnQueueMixinBase` typed attribute stubs |
| `constants.py` | — | Shared imports, exceptions, dataclasses, constants |
| `service.py` | 1 | `DeepSpaceTurnQueueStore` composing all mixins |
| `enqueue_and_claim.py` | 14 | enqueue, claim, and dispatch operations |
| `editing_and_state.py` | 13 | queue editing, reorder, cancel, and state |
