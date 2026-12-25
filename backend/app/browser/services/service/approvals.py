"""BrowserAutomationService site/action approvals and preflight (12 methods)."""

from __future__ import annotations

from app.browser.services.service._base import BrowserServiceMixinBase
from app.browser.services.service.constants import (
    Any,
    BrowserApproval,
    BrowserAutomationError,
    BrowserSiteApproval,
    _iso,
    _now,
    browser_available,
    clean_message,
    public_browser_arguments,
    select,
    set_db_tenant_context,
    set_db_user_context,
    update,
    uuid,
)


class ApprovalsMixin(BrowserServiceMixinBase):
    def _bind(self, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
        set_db_tenant_context(self.db, tenant_id)
        set_db_user_context(self.db, user_id)

    def _require_available(self) -> None:
        if not browser_available(self.settings):
            raise BrowserAutomationError(
                "browser_unavailable",
                "The isolated browser is not enabled on this deployment.",
            )

    @staticmethod
    def _conversation_condition(column: Any, conversation_id: uuid.UUID | None) -> Any:
        if conversation_id is None:
            return column.is_(None)
        return column == conversation_id

    def _site_ttl_seconds(self) -> int:
        raw = int(getattr(self.settings, "browser_worker_approval_ttl_seconds", 1800) or 1800)
        return max(300, min(raw, 86_400))

    def _handoff_ttl_seconds(self) -> int:
        raw = int(getattr(self.settings, "browser_worker_handoff_ttl_seconds", 900) or 900)
        return max(60, min(raw, 3_600))

    def _session_ttl_seconds(self) -> int:
        raw = int(getattr(self.settings, "browser_worker_session_ttl_seconds", 300) or 300)
        return max(60, min(raw, 600))

    @staticmethod
    def _error_payload(code: str, message: str) -> dict[str, Any]:
        return {
            "status": "error",
            "error": clean_message(message),
            "error_code": code,
        }

    def _expire_and_commit(
        self,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        product: str | None = None,
        conversation_id: uuid.UUID | None = None,
    ) -> int:
        self._bind(tenant_id, user_id)
        now = _now()
        statement = update(BrowserApproval).where(
            BrowserApproval.tenant_id == tenant_id,
            BrowserApproval.user_id == user_id,
            BrowserApproval.status == "pending",
            BrowserApproval.expires_at.is_not(None),
            BrowserApproval.expires_at <= now,
        )
        if product is not None:
            statement = statement.where(BrowserApproval.product == product)
        if conversation_id is not None:
            statement = statement.where(BrowserApproval.conversation_id == conversation_id)
        result = self.db.execute(
            statement.values(status="expired", resolved_at=now, updated_at=now)
        )
        expired = int(getattr(result, "rowcount", 0) or 0)
        if expired:
            self.db.commit()
            self._bind(tenant_id, user_id)
        return expired

    def _approved_sites(
        self, tenant_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[BrowserSiteApproval]:
        self._bind(tenant_id, user_id)
        return list(
            self.db.execute(
                select(BrowserSiteApproval)
                .where(
                    BrowserSiteApproval.tenant_id == tenant_id,
                    BrowserSiteApproval.user_id == user_id,
                    BrowserSiteApproval.decision == "approved",
                    BrowserSiteApproval.revoked_at.is_(None),
                )
                .order_by(BrowserSiteApproval.approved_at.desc())
            )
            .scalars()
            .all()
        )

    def _site_is_approved(self, tenant_id: uuid.UUID, user_id: uuid.UUID, site: str) -> bool:
        self._bind(tenant_id, user_id)
        row = self.db.execute(
            select(BrowserSiteApproval).where(
                BrowserSiteApproval.tenant_id == tenant_id,
                BrowserSiteApproval.user_id == user_id,
                BrowserSiteApproval.site == site,
            )
        ).scalar_one_or_none()
        return bool(row is not None and row.decision == "approved" and row.revoked_at is None)

    @staticmethod
    def _serialize_approval(row: BrowserApproval) -> dict[str, Any]:
        return {
            "approval_id": str(row.id),
            "product": row.product,
            "conversation_id": str(row.conversation_id) if row.conversation_id else None,
            "kind": row.kind,
            "approval_kind": row.kind,
            "action": "handoff" if row.kind == "browser_handoff" else "open",
            "site": row.site,
            "status": row.status,
            "tool_input": public_browser_arguments(row.tool_input or {}),
            "message": row.message,
            "resolution_note": row.resolution_note,
            "requested_at": _iso(row.requested_at),
            "resolved_at": _iso(row.resolved_at),
            "expires_at": _iso(row.expires_at),
        }

    @classmethod
    def _pending_payload(cls, row: BrowserApproval) -> dict[str, Any]:
        return {
            "status": "pending_approval",
            "approval_id": str(row.id),
            "approval_kind": row.kind,
            "site": row.site,
            "action": "handoff" if row.kind == "browser_handoff" else "open",
            "message": row.message,
            "expires_at": _iso(row.expires_at),
            "tool_input": public_browser_arguments(row.tool_input or {}),
        }
