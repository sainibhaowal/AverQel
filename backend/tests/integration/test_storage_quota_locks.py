from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.platform.database.session import get_session_factory
from app.system.services.audit_service import AuditService
from app.system.services.storage_quota import PLANS, StorageQuotaService


@pytest.mark.db
@pytest.mark.db_commit
def test_quota_lock_allows_pending_audit_and_serializes_quota_writers(seed_user) -> None:
    seeded = seed_user("quota-lock", "quota-lock@example.com", "password123", ("user",))
    factory = get_session_factory()
    with factory() as audit_db, factory() as quota_db, factory() as competing_db:
        AuditService(audit_db).write_event(
            tenant_id=seeded.tenant_id,
            actor_user_id=seeded.user_id,
            action="test.lock",
            resource_type="test",
        )
        quota_db.execute(text("SET LOCAL lock_timeout = '2s'"))
        StorageQuotaService(quota_db).ensure_capacity(
            tenant_id=seeded.tenant_id,
            user_id=seeded.user_id,
            additional_bytes=1,
        )

        assert quota_db.execute(text("SELECT pg_backend_pid()")).scalar_one() != (
            competing_db.execute(text("SELECT pg_backend_pid()")).scalar_one()
        )

        competing_db.execute(text("SET LOCAL lock_timeout = '200ms'"))
        with pytest.raises(OperationalError) as error:
            StorageQuotaService(competing_db).ensure_allocation(
                tenant_id=seeded.tenant_id, requested_plan=PLANS["free"]
            )
        assert getattr(error.value.orig, "sqlstate", None) == "55P03"
        competing_db.rollback()
        quota_db.rollback()
        audit_db.rollback()
