"""PostgreSQL persistence helpers for OpenUI Lang Daily Briefings."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.workspace.models import WorkspaceBriefingSnapshot


def get_latest_briefing_snapshot(
    db: Session,
    *,
    tenant_id: uuid.UUID | str,
    user_id: uuid.UUID | str,
) -> dict[str, Any] | None:
    """Return the latest persisted OpenUI briefing for a tenant/user, or None."""
    row = db.execute(
        select(WorkspaceBriefingSnapshot).where(
            WorkspaceBriefingSnapshot.tenant_id == str(tenant_id),
            WorkspaceBriefingSnapshot.user_id == str(user_id),
        )
    ).scalar_one_or_none()
    if row is None or not (row.openui_code or "").strip():
        return None
    return {
        "code": row.openui_code,
        "provider": row.provider,
        "model": row.model,
        "lanes": list(row.lanes_json or []),
        "snapshot": dict(row.snapshot_json or {}),
        "generated_at": row.generated_at.isoformat() if row.generated_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def upsert_briefing_snapshot(
    db: Session,
    *,
    tenant_id: uuid.UUID | str,
    user_id: uuid.UUID | str,
    openui_code: str,
    provider: str | None,
    model: str | None,
    lanes: list[dict[str, Any]],
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Insert or update the tenant/user's latest persisted OpenUI briefing in Postgres."""
    now = datetime.now(UTC)
    t_str = str(tenant_id)
    u_str = str(user_id)
    row = db.execute(
        select(WorkspaceBriefingSnapshot).where(
            WorkspaceBriefingSnapshot.tenant_id == t_str,
            WorkspaceBriefingSnapshot.user_id == u_str,
        )
    ).scalar_one_or_none()

    if row is None:
        row = WorkspaceBriefingSnapshot(
            tenant_id=t_str,
            user_id=u_str,
            openui_code=openui_code,
            provider=provider,
            model=model,
            lanes_json=lanes,
            snapshot_json=snapshot,
            generated_at=now,
            updated_at=now,
        )
        db.add(row)
    else:
        row.openui_code = openui_code
        row.provider = provider
        row.model = model
        row.lanes_json = lanes
        row.snapshot_json = snapshot
        row.generated_at = now
        row.updated_at = now

    db.commit()
    db.refresh(row)
    return {
        "code": row.openui_code,
        "provider": row.provider,
        "model": row.model,
        "lanes": list(row.lanes_json or []),
        "snapshot": dict(row.snapshot_json or {}),
        "generated_at": row.generated_at.isoformat() if row.generated_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
