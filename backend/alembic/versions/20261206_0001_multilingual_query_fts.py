"""Add language-neutral full-text search for document chunks.

Revision ID: 20261206_0001
Revises: 20261012_0007
"""

from __future__ import annotations

from sqlalchemy import text

from alembic import op

revision = "20261206_0001"
down_revision = "20261012_0007"
branch_labels = None
depends_on = None


def _index_action(index_name: str, column_name: str) -> tuple[bool, bool]:
    row = (
        op.get_bind()
        .execute(
            text(
                "SELECT i.indisvalid, pg_get_indexdef(i.indexrelid) AS definition "
                "FROM pg_index AS i WHERE i.indexrelid = to_regclass(:index_name)"
            ),
            {"index_name": index_name},
        )
        .mappings()
        .one_or_none()
    )
    expected = f"using gin ({column_name})"
    if row is None:
        return False, True
    valid_definition = (
        bool(row["indisvalid"]) and expected in str(row["definition"]).lower()
    )
    return not valid_definition, not valid_definition


def upgrade() -> None:
    # Keep DDL retryable: concurrent index creation runs outside Alembic's
    # transaction and may fail after the column/function have committed.
    op.execute(
        "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS "
        "search_vector_simple tsvector"
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION document_chunks_fts_trigger() RETURNS trigger AS $$
        BEGIN
          NEW.search_vector := to_tsvector('english', coalesce(NEW.content, ''));
          NEW.search_vector_simple := to_tsvector('simple', coalesce(NEW.content, ''));
          RETURN NEW;
        END
        $$ LANGUAGE plpgsql;
        """)

    indexes = (
        ("ix_document_chunks_fts", "search_vector"),
        ("ix_document_chunks_fts_simple", "search_vector_simple"),
    )
    actions = [(name, column, *_index_action(name, column)) for name, column in indexes]

    # A regular GIN build blocks writes for the duration of the table scan.
    # Concurrent creation is slower but allows normal document ingestion. A
    # failed concurrent build can leave an invalid index; remove it before
    # retrying. This also repairs a missing legacy English index on old targets.
    with op.get_context().autocommit_block():
        for index_name, column_name, needs_drop, needs_create in actions:
            if needs_drop:
                op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {index_name}")
            if needs_create:
                op.execute(
                    f"CREATE INDEX CONCURRENTLY {index_name} "
                    f"ON document_chunks USING GIN ({column_name})"
                )


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION document_chunks_fts_trigger() RETURNS trigger AS $$
        BEGIN
          NEW.search_vector := to_tsvector('english', coalesce(NEW.content, ''));
          RETURN NEW;
        END
        $$ LANGUAGE plpgsql;
        """)
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_document_chunks_fts_simple")
    op.execute("ALTER TABLE document_chunks DROP COLUMN IF EXISTS search_vector_simple")
