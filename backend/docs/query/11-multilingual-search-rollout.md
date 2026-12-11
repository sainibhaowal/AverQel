# Multilingual keyword search rollout

This is the operator guide for migration
`20261206_0001_multilingual_query_fts`. The change adds a PostgreSQL
language-neutral `simple` tsvector beside the existing English vector. It
preserves the current English retrieval path, then backfills older rows in
short transactions.

## Design and tradeoffs

```mermaid
flowchart TD
  Old[Legacy English tsvector and GIN] --> Query[Query searches both vectors]
  Add[Add nullable simple tsvector] --> Trigger[Chunk trigger maintains both vectors]
  Trigger --> NewWrites[New or edited chunks are searchable immediately]
  Add --> Concurrent[Build GIN index concurrently]
  Concurrent --> Backfill[Run small committed batches]
  Backfill --> Complete{Missing vector rows?}
  Complete -->|Yes| Resume[Re-run backfill; filled rows are skipped]
  Resume --> Backfill
  Complete -->|No| Ready[Rollout complete; keep English compatibility]
```

PostgreSQL's `simple` configuration preserves language tokens without English
stemming or English stop-word removal. This is safer for mixed-language text
than applying the English dictionary to every document, but it does not
normalize inflections across languages. Multilingual embeddings and the
configured reranker continue to provide semantic and lexical normalization
where available. The feature is multilingual keyword recall, not a claim of
perfect language morphology or answer accuracy.

GIN is PostgreSQL's preferred index type for full-text search. The migration
uses `CREATE INDEX CONCURRENTLY` for both the English compatibility vector and
the new simple vector. It also repairs a missing legacy English GIN index found
on the selected staging database. Writes can continue during index creation;
this takes longer and cannot run inside a transaction. If an interrupted
concurrent build leaves an invalid index, retrying the migration drops that
index concurrently before recreating it. See PostgreSQL's
[text-search table/index guidance](https://www.postgresql.org/docs/current/textsearch-tables.html)
and [`CREATE INDEX` concurrency rules](https://www.postgresql.org/docs/current/sql-createindex.html).

## Target and preflight

Choose exactly one intended database environment: development, staging, or
production. The backfill command requires `--target` to match `AKS_ENV`; it
prints only the configured database host/name, never the connection password.
Do not pass a database URL on the command line.

Before a migration or backfill:

1. Confirm the deployment's Compose/workflow target and `AKS_ENV`; container
   names alone are not proof of environment.
2. Confirm a tested backup/restore point and available disk for the new GIN
   index. The old English vector/index is retained.
3. Check current Alembic heads and ensure the release includes all expected
   migration branches. Application startup currently runs `alembic upgrade
   heads`.
4. Confirm API and database health and that no maintenance operation is
   already building an index or backfilling chunks.
5. Apply the code/schema release to the selected environment. The API can keep
   serving the old English path until it restarts; the new version searches
   both vectors while backfill proceeds.

The API startup script applies Alembic migrations before serving requests. On
this release, migration application adds the column, updates the trigger and
builds the concurrent index; existing chunk vectors are filled by the separate
command below. The source change is additive, but restarting the API still
causes a short service interruption in a single-container deployment.

## Check and apply the backfill

Run the check first. Without `--apply`, the script reports missing rows but
does not update them:

```bash
docker compose -f backend/docker-compose.yml exec -T api \
  python scripts/backfill_query_search_vectors.py --target development
```

For staging or production, use the deployment's documented Compose file and
set the matching explicit target; do not copy the development command blindly.
After reviewing the reported host/database and row count, run:

```bash
docker compose -f backend/docker-compose.yml exec -T api \
  python scripts/backfill_query_search_vectors.py \
  --target development --batch-size 250 --apply
```

Each batch is limited to 1–5000 rows (250 by default), locks only rows in the
batch, sets the tenant RLS context to the maintenance `bypass` policy, and
commits before moving to the next batch. A process interruption is safe: rerun
the command; already populated rows are skipped. The script exits nonzero if
any rows remain. It does not read document text into the application process
or log content; PostgreSQL computes each vector from the chunk content.

## Verification gates

Require all of the following before recording the target as complete:

| Gate | Expected evidence |
| --- | --- |
| Schema | Column `search_vector_simple` exists and the migration revision is applied on the selected database |
| Index | `ix_document_chunks_fts_simple` exists, is valid, and uses GIN |
| Trigger | `document_chunks_fts_trigger()` writes both legacy and simple vectors for insert/update |
| Backfill | Command reports `rows still missing: 0`; rerun the read-only check to confirm |
| Query behavior | Isolated integration verifies German lexical retrieval and English legacy fallback |
| Isolation | Existing retrieval tenant-isolation suite passes; scope SQL is unchanged |
| Service | API health check is healthy after the selected deployment operation |

The isolated regression command is:

```bash
./backend/scripts/test-isolated.sh -q \
  tests/unit/test_query_multilingual_search.py \
  tests/integration/test_multilingual_search.py \
  tests/integration/test_queries_endpoint.py \
  tests/security/test_retrieval_tenant_isolation.py
```

The script's SQL update count is operational evidence for the configured DB
only. Test-database success does not prove that a separate staging or
production target has the schema or a complete backfill.

## Failure handling and rollback

- **Migration fails during concurrent index build:** keep the running old API
  if it was not replaced. Inspect `pg_index.indisvalid` for the named index,
  then rerun the Alembic upgrade; the migration removes a prior invalid index
  concurrently before retrying.
- **Backfill is interrupted or statement times out:** do not downgrade. Reduce
  `--batch-size`, rerun the check, then resume with `--apply`. The English
  vector remains searchable and the simple-vector trigger continues handling
  new writes.
- **New Query code must be rolled back:** restore the previous API image/code
  first. The additive column, trigger, and GIN index can remain; old application
  code ignores them. Do not drop the column while any running API version
  references it.
- **Schema downgrade is intentionally required:** first stop/roll back all
  code that references `search_vector_simple`, then use the reviewed Alembic
  downgrade in the selected environment. The downgrade removes only the added
  vector/index and restores the trigger's legacy English behavior; it does not
  remove chunks or original documents.

## Source map

- `backend/alembic/versions/20261206_0001_multilingual_query_fts.py`
- `backend/app/documents/models/document_chunk.py`
- `backend/app/documents/repositories/chunks.py`
- `backend/app/documents/services/query_search_index.py`
- `backend/scripts/backfill_query_search_vectors.py`
- `backend/tests/unit/test_query_multilingual_search.py`
- `backend/tests/integration/test_multilingual_search.py`
- [Testing and isolation requirements](../platform/03-testing.md)
- [Safe local test runs](../security/isolated-test-runs.md)
