# Database Migrations (`backend/alembic/`)

Alembic migration environment and versioned schema revisions for AverQel PostgreSQL databases.

## Layout

| Path | Purpose |
| --- | --- |
| `env.py` | Alembic runtime environment; loads SQLAlchemy metadata via `app.infra.database.model_registry` |
| `script.py.mako` | Template used by `alembic revision` |
| `versions/` | Ordered migration revision scripts (155 revisions) |

## Notes

- Configuration lives in [`backend/alembic.ini`](../alembic.ini).
- All models must be registered in `app.infra.database.model_registry` so autogenerate discovers them.
- Never run migrations against active development, staging, or production databases unless explicitly requested.
- Test migrations only against disposable databases via `./backend/scripts/test-isolated.sh`.

## Related docs

- [backend/app/infra/README.md](../app/infra/README.md)
- [backend/docs/architecture/app-layout.md](../docs/architecture/app-layout.md)
