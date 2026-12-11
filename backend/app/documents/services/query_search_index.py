from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.engine import Connection

_BACKFILL_BATCH = text("""
    WITH batch AS (
        SELECT id
        FROM document_chunks
        WHERE search_vector_simple IS NULL
          AND (CAST(:after_id AS uuid) IS NULL OR id > CAST(:after_id AS uuid))
        ORDER BY id
        LIMIT :batch_size
        FOR UPDATE
    )
    UPDATE document_chunks AS chunks
    SET search_vector_simple = to_tsvector('simple', coalesce(chunks.content, ''))
    FROM batch
    WHERE chunks.id = batch.id
    RETURNING chunks.id
    """)


def backfill_query_search_vectors_batch(
    connection: Connection,
    *,
    after_id: uuid.UUID | None,
    batch_size: int,
) -> tuple[uuid.UUID | None, int]:
    """Populate at most one locked batch; caller commits each batch separately."""
    if not 1 <= batch_size <= 5000:
        raise ValueError("batch_size must be between 1 and 5000")

    updated_ids: list[uuid.UUID] = list(
        connection.execute(
            _BACKFILL_BATCH,
            {"after_id": after_id, "batch_size": batch_size},
        )
        .scalars()
        .all()
    )
    # UPDATE ... RETURNING order is unspecified; choose the maximum key so the
    # keyset cursor never skips rows when resuming the next transaction.
    return (max(updated_ids) if updated_ids else after_id), len(updated_ids)
