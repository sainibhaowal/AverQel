# 17. Agent Skills (3-Stage Hybrid + JIT `SKILL.md` Engine)

## Purpose

AverQel Agent Skills provide reusable, open-format `SKILL.md` instruction packages
that extend DeepSpace, Grounded Query, and Aevora with repeatable tool recipes.
Users can browse 8 built-in skills, toggle any skill on or off, author custom
`SKILL.md` skills, or install community skills directly from GitHub.

## 3-Stage Hybrid + JIT Architecture

```mermaid
flowchart TD
    Q["User Request"] --> S1["Stage 1: Fast Lexical + Intent-Alias Scorer\n(< 1 ms, 0 LLM cost)"]
    S1 --> E{"Embeddings Supplied?"}
    E -- "No (default)" --> Top["Top-K Skills (max 3, score >= 3.0)\n<= 6,000 chars (~1,500 tokens)"]
    E -- "Yes (pgvector / ONNX)" --> S2["Stage 2: Semantic Cosine Similarity\n+ Reciprocal Rank Fusion (RRF, k=60)"]
    S2 --> Top
    Top --> Inj["Inject full SKILL.md body\ninto DeepSpace / Query"]
    Inj --> S3["Stage 3: JIT On-Demand Tool\nload_skill(slug) (read-only, cacheable)"]
    S3 --> Agent["DeepSpace / Aevora executes\nwith exact recipe & zero bloat"]
```

| Stage | Latency | Token Cost | Responsibility |
| --- | --- | --- | --- |
| **Stage 1 (`retriever.py`)** | `< 1 ms` | `0` | Scores all enabled skills (100–500+) via exact phrase, tags, intent aliases, category, description, and capped body hits. |
| **Stage 2 (`semantic.py`)** | `< 5 ms` (in-memory) | `0` | Computes cosine similarity when embeddings are supplied and fuses Stage 1 + Stage 2 rankings via RRF (`k=60`). |
| **Stage 3 (`tool.py`)** | On demand | Only 1 skill body | Exposes `load_skill(slug)` (read-only, cached by `ToolLoopGuard`) and `GET /api/v1/skills/search` for JIT discovery. |

Unrelated requests (no skill scoring `>= 3.0`) inject **0 skill tokens**.

## Built-in Skills

| Slug | Category | Purpose |
| --- | --- | --- |
| `create-pdf` | documents | Structured, print-ready PDF reports. |
| `create-docx` | documents | Well-formatted Word documents with clear headings and tables. |
| `create-pptx` | documents | Executive slide decks with insight headlines and speaker notes. |
| `create-spreadsheet` | data | Multi-sheet spreadsheets with formulas, schemas, and summaries. |
| `inbox-cleanup` | productivity | Safe email triage and draft reply suggestions (never sends/deletes). |
| `plan-my-day` | productivity | Time-blocked daily plan from calendar commitments and todos. |
| `github-pr-review` | engineering | Structured PR summaries and severity-grouped code review findings. |
| `research-brief` | research | Multi-source cited synthesis with comparison tables and open questions. |

## API Contract (`/api/v1/skills`)

| Method & Path | Purpose |
| --- | --- |
| `GET /skills` | List built-in and user-installed skills with enabled counts. |
| `GET /skills/search?q=...&limit=5` | Fast JIT ranked lookup returning compact matches (no full bodies). |
| `GET /skills/{slug}` | Retrieve full metadata, parsed body, and raw `SKILL.md`. |
| `POST /skills` | Create a custom skill from raw `SKILL.md` or structured fields. |
| `POST /skills/install-github` | Fetch and install a validated `SKILL.md` from GitHub. |
| `PATCH /skills/{slug}` | Toggle `enabled` (works for built-ins) or update custom `content_md`. |
| `DELETE /skills/{slug}` | Delete a custom or GitHub-installed skill (built-ins are protected). |

## Data Model & Integration

- **Migration:** `backend/alembic/versions/20261225_0002_agent_skills.py` (`agent_skills` table).
- **DeepSpace:** `format_enabled_skills_prompt(..., user_query=prompt)` dynamically selects top matching skills across *all* enabled skills (even 100+) and injects their full `SKILL.md` recipe body into `workspace_enabled_skills` in `stream_turn.py`.
- **DeepSpace Tool Policy:** `load_skill` is registered as `read` in `runtime_policy.py` so `ToolLoopGuard` caches repeated reads within a run.
- **Query:** `execution.py` dynamically injects matching `SKILL.md` recipes into `previous_messages` (non-persisted, never alters citations) right before `answer.synthesize(...)`.
- **Aevora:** compact catalog injected at session bootstrap in `aevora_voice_routes.py`.
- **Web UI:** `/dashboard/skills` (linked in the dashboard sidebar beside **Personas**, with Framer Motion sliding toggles).
- **Mobile UI:** **Skills** tab in `applications/mobile/app/(tabs)/skills.tsx`.

## Security Boundaries

- All routes authenticate via `get_auth_context` and bind tenant/user DB context.
- `parser.py` uses a minimal safe YAML-frontmatter parser (no arbitrary object loading) with a `128 KiB` file cap and `32,000` body-character cap.
- `github_installer.py` allows only HTTPS URLs on `github.com` / `raw.githubusercontent.com`, rejects credentials, custom ports, and `..` path traversal, and disables HTTP redirects.
- `execute_load_skill` rejects disabled and unknown skills cleanly.

## Related Documentation

- [`backend/app/skills/README.md`](../../app/skills/README.md)
- [`frontend/components/skills/README.md`](../../../frontend/components/skills/README.md)
- Tests: `backend/tests/unit/test_skills.py`, `backend/tests/integration/test_new_capabilities_e2e.py`, `frontend/tests/unit/features/skills/skills-workspace.test.tsx`, `frontend/e2e/agent-skills.spec.ts`
