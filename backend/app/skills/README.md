# skills - AverQel Agent Skills (`SKILL.md`) Registry & Installer

## Purpose
Reusable `SKILL.md` instruction packages following the open Agent Skills format.
Bundles 8 built-in AverQel skills and lets each user create custom skills, install
skills from GitHub (`github.com` / `raw.githubusercontent.com`), toggle any skill
on or off, and automatically surface enabled skills to DeepSpace and Aevora.

## Layout
```text
skills/
├── __init__.py                  Public exports
├── parser.py                    Safe YAML-frontmatter + Markdown parser (128 KiB limit)
├── api/
│   ├── __init__.py
│   └── router.py                FastAPI router (prefix /skills)
├── builtin/
│   ├── __init__.py              Loads bundled SKILL.md recipes
│   └── packages/                8 built-in skills (pdf, docx, pptx, spreadsheet, inbox, planning, PR review, research)
├── models/
│   ├── __init__.py
│   └── skill.py                 AgentSkill ORM model (agent_skills table)
├── schemas/
│   ├── __init__.py
│   └── skills.py                Pydantic v2 request/response schemas
└── services/
    ├── __init__.py
    ├── github_installer.py      SSRF-safe HTTPS GitHub SKILL.md fetcher
    ├── prompt_injection.py      Dynamic full-body injection for DeepSpace, Query & Aevora
    ├── registry.py              Tenant/user-scoped CRUD and built-in enable/disable overrides
    ├── retriever.py             Stage 1: fast in-memory weighted lexical + alias matcher
    ├── semantic.py              Stage 2: cosine similarity + RRF hybrid rank fusion
    └── tool.py                  Stage 3: JIT on-demand load_skill(slug) tool & search index
```

## API surface (`/api/v1/skills`)

| Method & Path | Purpose |
| --- | --- |
| `GET /skills` | List built-in and user-installed skills with enabled counts. |
| `GET /skills/{slug}` | Fetch full `SKILL.md` metadata and instruction body. |
| `POST /skills` | Create a custom skill from raw `SKILL.md` or structured fields. |
| `POST /skills/install-github` | Fetch and install a validated `SKILL.md` from GitHub. |
| `PATCH /skills/{slug}` | Toggle `enabled` (works for built-ins) or edit custom `content_md`. |
| `DELETE /skills/{slug}` | Delete a custom or GitHub-installed skill (built-ins are protected). |

## Security & tenancy notes
- All routes authenticate via `get_auth_context` and bind tenant/user DB context.
- `parser.py` uses a minimal safe frontmatter parser (no arbitrary YAML object loading) with strict slug and size validation (`128 KiB`, `32,000` body chars).
- `github_installer.py` allows only HTTPS URLs on `github.com` / `raw.githubusercontent.com`, rejects credentials/custom ports/`..` traversal, and disables redirects.

## Tests
- `backend/tests/unit/test_skills.py`
