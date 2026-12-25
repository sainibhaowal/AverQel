# Agent Eval Harness (`backend/app/skills/evals/`)

Deterministic zero-cost offline regression suite verifying:

- Golden skill retrieval accuracy (7 cases including unrelated-query rejection)
- `ToolLoopGuard` stall blocking after 3 identical failures
- `CostBudgetPolicy` soft-warning (80%) and hard-stop (100%) thresholds
- Per-phase timing summary via `TurnTimer`

## Run

```bash
cd backend && ./.venv/bin/python -c "from app.skills.evals import run_all_evals; r = run_all_evals(); print(f'{r.passed_count}/{r.total_count} passed in {r.total_ms}ms')"
```
