from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from app.documents.models.document import Document
from app.documents.models.document_chunk import DocumentChunk
from app.documents.repositories.chunks import ChunksRepository
from app.documents.services.query_search_index import (
    backfill_query_search_vectors_batch,
)
from app.platform.database.session import get_session_factory, set_db_tenant_context

pytestmark = pytest.mark.db


@pytest.fixture
def db_session():
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def test_german_keyword_search_uses_language_neutral_chunk_vector(
    db_session, seed_user
) -> None:
    seeded = seed_user(
        "German Search Tenant", "german-search@example.com", "pass", ("reader",)
    )
    document_id = uuid.uuid4()
    db_session.add(
        Document(
            id=document_id,
            tenant_id=seeded.tenant_id,
            uploaded_by_user_id=seeded.user_id,
            filename="deutsche-regelung.pdf",
            content_type="application/pdf",
            size_bytes=512,
            sha256_hash="d" * 64,
            storage_bucket="test-bucket",
            storage_object_key="deutsche-regelung.pdf",
            status="indexed",
            extraction_coverage_score=1.0,
        )
    )
    db_session.flush()
    db_session.add(
        DocumentChunk(
            id=uuid.uuid4(),
            tenant_id=seeded.tenant_id,
            document_id=document_id,
            chunk_index=0,
            content=(
                "Die Kündigungsfrist beträgt dreißig Tage. Änderungen für Gebäude gelten ab Juli. "
                "The renewal deadline is thirty days."
            ),
            char_start=0,
            char_end=82,
            chunk_metadata={"mode": "text"},
        )
    )
    db_session.commit()

    results = ChunksRepository(db_session).search_bm25(
        tenant_id=seeded.tenant_id,
        query="Kündigungsfrist Gebäude",
        top_k=5,
        document_ids=[document_id],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
    )

    assert len(results) == 1
    assert results[0].document_id == document_id
    assert "Kündigungsfrist" in results[0].content

    # Simulate a pre-backfill row in the isolated test database. During a real
    # rollout, the trigger maintains new writes while this batch job fills old
    # rows. The legacy English vector remains searchable until completion.
    set_db_tenant_context(db_session, "bypass")
    db_session.execute(
        text("ALTER TABLE document_chunks DISABLE TRIGGER tsvectorupdate")
    )
    try:
        db_session.execute(
            text(
                "UPDATE document_chunks SET search_vector_simple = NULL WHERE document_id = :id"
            ),
            {"id": document_id},
        )
        db_session.flush()
        legacy_results = ChunksRepository(db_session).search_bm25(
            tenant_id=seeded.tenant_id,
            query="renewal deadlines",
            top_k=5,
            document_ids=[document_id],
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
        )
        assert len(legacy_results) == 1

        cursor_id, updated = backfill_query_search_vectors_batch(
            db_session.connection(), after_id=None, batch_size=1
        )
        assert cursor_id is not None
        assert updated == 1
        db_session.flush()
        backfilled = db_session.execute(
            text(
                "SELECT search_vector_simple IS NOT NULL FROM document_chunks "
                "WHERE document_id = :id"
            ),
            {"id": document_id},
        ).scalar_one()
        assert backfilled is True
    finally:
        db_session.execute(
            text("ALTER TABLE document_chunks ENABLE TRIGGER tsvectorupdate")
        )
        db_session.commit()
