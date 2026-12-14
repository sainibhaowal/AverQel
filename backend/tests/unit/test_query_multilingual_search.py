from __future__ import annotations

import uuid
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from app.documents.repositories import chunks as chunks_module
from app.documents.repositories.chunks import ChunksRepository
from app.documents.services.query_search_index import (
    backfill_query_search_vectors_batch,
)
from app.system.repositories import base as base_repository_module


class _FakeDb:
    def __init__(self) -> None:
        self.statements = []

    def execute(self, statement):  # type: ignore[no-untyped-def]
        self.statements.append(statement)
        return SimpleNamespace(all=lambda: [])


class _FakeBackfillConnection:
    def __init__(self, ids: list[uuid.UUID]) -> None:
        self.ids = ids
        self.statement = None
        self.params = None

    def execute(self, statement, params):  # type: ignore[no-untyped-def]
        self.statement = statement
        self.params = params
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: self.ids))


def test_query_keyword_search_uses_language_neutral_index(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(chunks_module, "set_db_tenant_context", lambda *_: None)
    monkeypatch.setattr(
        base_repository_module, "set_db_tenant_context", lambda *_: None
    )
    monkeypatch.setattr(chunks_module, "observe_db_query", lambda *_: _NullContext())
    db = _FakeDb()
    repository = ChunksRepository(db)  # type: ignore[arg-type]
    common = {
        "query": "Änderungen für Gebäude",
        "top_k": 5,
        "document_ids": None,
        "created_at_from": None,
        "created_at_to": None,
        "source_types": None,
        "min_extraction_coverage": None,
        "max_extraction_coverage": None,
    }

    repository.search_bm25(tenant_id=__import__("uuid").uuid4(), **common)
    repository.search_bm25_global(**common)

    assert len(db.statements) == 2
    for statement in db.statements:
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        assert "search_vector_simple" in sql
        assert "websearch_to_tsquery(" in sql
        assert any(value == "simple" for value in compiled.params.values())
        assert "search_vector" in sql
        assert any(value == "english" for value in compiled.params.values())


def test_multilingual_fts_migration_preserves_english_and_creates_online_index() -> (
    None
):
    migration = (
        Path(__file__).resolve().parents[2]
        / "alembic"
        / "versions"
        / "20261206_0001_multilingual_query_fts.py"
    ).read_text(encoding="utf-8")

    assert "search_vector_simple" in migration
    assert "to_tsvector('english'" in migration
    assert "to_tsvector('simple'" in migration
    assert "ix_document_chunks_fts_simple" in migration
    assert '"ix_document_chunks_fts", "search_vector"' in migration
    assert "CREATE INDEX CONCURRENTLY" in migration
    assert "DROP INDEX CONCURRENTLY" in migration
    assert "autocommit_block" in migration
    assert "UPDATE document_chunks SET search_vector_simple" not in migration


def test_backfill_batch_uses_maximum_returned_id_for_resumable_keyset() -> None:
    low, high = uuid.uuid4(), uuid.uuid4()
    connection = _FakeBackfillConnection([high, low])

    cursor_id, updated = backfill_query_search_vectors_batch(
        connection, after_id=None, batch_size=25  # type: ignore[arg-type]
    )

    assert cursor_id == max(low, high)
    assert updated == 2
    assert connection.params == {"after_id": None, "batch_size": 25}


def test_backfill_batch_rejects_unsafe_batch_size_before_database_io() -> None:
    connection = _FakeBackfillConnection([])

    try:
        backfill_query_search_vectors_batch(
            connection, after_id=None, batch_size=5001  # type: ignore[arg-type]
        )
    except ValueError as exc:
        assert "between 1 and 5000" in str(exc)
    else:
        raise AssertionError("oversized batches must be rejected")

    assert connection.statement is None


class _NullContext:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *_: object) -> None:
        return None
