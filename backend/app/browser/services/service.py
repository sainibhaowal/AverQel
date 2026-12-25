"""Tenant-and-user scoped browser approvals, sessions, and worker orchestration."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.browser.models import BrowserApproval, BrowserSessionRecord, BrowserSiteApproval
from app.browser.services.actions import (
    MAX_HANDOFF_MESSAGE_LENGTH,
    BrowserActionError,
    normalize_browser_action,
    public_browser_arguments,
)
from app.browser.services.client import BrowserWorkerClient, BrowserWorkerError
from app.browser.services.policy import (
    BrowserPolicyError,
    browser_available,
    sanitize_display_url,
    validate_browser_url,
    validate_site,
)
from app.infra.database.session import set_db_tenant_context, set_db_user_context

Product = Literal["deepspace", "aevora"]
BrowserDecision = Literal["approved", "denied"]

_MAX_ELEMENTS = 80
_MAX_TEXT_CHARS = 12_000
_WORKER_HARD_TTL_SECONDS = 900
_WORKER_ACTION_TOUCH_SECONDS = 30
_SAFE_SITE_PATTERN = re.compile(r"^[a-z0-9.-]{1,253}$")

_PRODUCT_NAMES: dict[str, str] = {"deepspace": "DeepSpace", "aevora": "Aevora"}


class BrowserAutomationError(RuntimeError):
    """A safe, expected browser automation error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class BrowserApprovalError(RuntimeError):
    """An approval lookup or state-transition failure for API routes."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime | None) -> str | None:
    parsed = _as_utc(value)
    return parsed.isoformat() if parsed is not None else None


def _clean_text(value: object, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _safe_blocked_site(value: object) -> str:
    raw = str(value or "").strip().rstrip(".").lower()
    if not raw or not _SAFE_SITE_PATTERN.match(raw):
        return "unapproved-site"
    return raw


class BrowserAutomationService:
    """Owner-scoped browser workflow state and isolated worker execution."""

    def __init__(
        self,
        db: Session,
        settings: Any,
        *,
        worker_client: BrowserWorkerClient | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.worker = worker_client or BrowserWorkerClient(settings)

    # ------------------------------------------------------------------
    # Ownership, expiry, and serialization helpers
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Worker session lifecycle
    # ------------------------------------------------------------------

    async def _active_session(
        self,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str,
        conversation_id: uuid.UUID | None,
    ) -> BrowserSessionRecord | None:
        self._bind(tenant_id, user_id)
        rows = list(
            self.db.execute(
                select(BrowserSessionRecord)
                .where(
                    BrowserSessionRecord.tenant_id == tenant_id,
                    BrowserSessionRecord.user_id == user_id,
                    BrowserSessionRecord.product == product,
                    BrowserSessionRecord.status == "active",
                    self._conversation_condition(
                        BrowserSessionRecord.conversation_id, conversation_id
                    ),
                )
                .order_by(BrowserSessionRecord.created_at.desc())
            )
            .scalars()
            .all()
        )
        now = _now()
        for row in rows:
            expires_at = _as_utc(row.expires_at)
            if expires_at is not None and expires_at > now:
                return row
            worker_session_id = row.worker_session_id
            self._bind(tenant_id, user_id)
            row.status = "expired"
            row.closed_at = now
            self.db.commit()
            try:
                await self.worker.close_session(worker_session_id)
            except BrowserWorkerError:
                pass
            self._bind(tenant_id, user_id)
        return None

    async def _create_session(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str,
        conversation_id: uuid.UUID | None,
        required_site: str,
    ) -> BrowserSessionRecord:
        site_rows = self._approved_sites(tenant_id, user_id)
        allowed_sites = sorted(
            {validate_site(row.site) for row in site_rows if row.site} | {required_site}
        )[:50]
        if required_site not in allowed_sites:
            raise BrowserAutomationError(
                "site_not_approved", "The site is not approved for browser access."
            )
        ttl_seconds = self._session_ttl_seconds()
        self._bind(tenant_id, user_id)
        try:
            created = await self.worker.create_session(
                allowed_sites=allowed_sites,
                ttl_seconds=ttl_seconds,
            )
        except BrowserWorkerError as exc:
            raise BrowserAutomationError(exc.code, exc.message) from exc
        worker_session_id = str(created.get("session_id") or "")
        if not worker_session_id:
            raise BrowserAutomationError(
                "invalid_worker_response", "The isolated browser returned an invalid session."
            )
        now = _now()
        expires_at: datetime | None = None
        raw_expiry = created.get("expires_at")
        if isinstance(raw_expiry, str) and raw_expiry:
            try:
                expires_at = _as_utc(datetime.fromisoformat(raw_expiry.replace("Z", "+00:00")))
            except ValueError:
                expires_at = None
        if expires_at is None or expires_at <= now:
            expires_at = now + timedelta(seconds=ttl_seconds)
        expires_at = min(expires_at, now + timedelta(seconds=_WORKER_HARD_TTL_SECONDS))
        record = BrowserSessionRecord(
            tenant_id=tenant_id,
            user_id=user_id,
            product=product,
            conversation_id=conversation_id,
            worker_session_id=worker_session_id,
            site=required_site,
            status="active",
            created_at=now,
            last_used_at=now,
            expires_at=expires_at,
        )
        self._bind(tenant_id, user_id)
        self.db.add(record)
        self.db.commit()
        self._bind(tenant_id, user_id)
        return record

    async def _ensure_session(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str,
        conversation_id: uuid.UUID | None,
        required_site: str,
    ) -> BrowserSessionRecord:
        record = await self._active_session(tenant_id, user_id, product, conversation_id)
        if record is None:
            return await self._create_session(
                tenant_id=tenant_id,
                user_id=user_id,
                product=product,
                conversation_id=conversation_id,
                required_site=required_site,
            )
        if record.site != required_site:
            try:
                await self.worker.add_site(record.worker_session_id, required_site)
            except BrowserWorkerError as exc:
                if exc.code != "session_not_found":
                    raise BrowserAutomationError(exc.code, exc.message) from exc
                now = _now()
                self._bind(tenant_id, user_id)
                record.status = "expired"
                record.closed_at = now
                self.db.commit()
                return await self._create_session(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    product=product,
                    conversation_id=conversation_id,
                    required_site=required_site,
                )
            self._bind(tenant_id, user_id)
            record.site = required_site
            record.last_used_at = _now()
            self.db.commit()
            self._bind(tenant_id, user_id)
        return record

    @staticmethod
    def _touch_session(record: BrowserSessionRecord, site: str | None = None) -> None:
        now = _now()
        current_expiry = _as_utc(record.expires_at) or now
        base = max(current_expiry, now)
        created_at = _as_utc(record.created_at) or now
        record.expires_at = min(
            base + timedelta(seconds=_WORKER_ACTION_TOUCH_SECONDS),
            created_at + timedelta(seconds=_WORKER_HARD_TTL_SECONDS),
        )
        record.last_used_at = now
        if site:
            record.site = site

    async def _expire_session_record(
        self,
        record: BrowserSessionRecord,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        now = _now()
        worker_session_id = record.worker_session_id
        self._bind(tenant_id, user_id)
        record.status = "expired"
        record.closed_at = now
        self.db.commit()
        try:
            await self.worker.close_session(worker_session_id)
        except BrowserWorkerError:
            pass
        self._bind(tenant_id, user_id)

    async def _perform_action(
        self,
        record: BrowserSessionRecord,
        action: dict[str, Any],
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> dict[str, Any]:
        try:
            return await self.worker.act(record.worker_session_id, action)
        except BrowserWorkerError as exc:
            if exc.code == "session_not_found":
                await self._expire_session_record(record, tenant_id=tenant_id, user_id=user_id)
                raise BrowserAutomationError(
                    "session_not_found",
                    "The browser session expired. Open the page again to continue.",
                ) from exc
            raise BrowserAutomationError(exc.code, exc.message) from exc

    # ------------------------------------------------------------------
    # Approvals
    # ------------------------------------------------------------------

    async def _request_site_approval(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str,
        conversation_id: uuid.UUID | None,
        target_url: str,
        site: str,
    ) -> BrowserApproval:
        self._expire_and_commit(
            tenant_id,
            user_id,
            product=product,
            conversation_id=conversation_id,
        )
        self._bind(tenant_id, user_id)
        now = _now()
        existing = (
            self.db.execute(
                select(BrowserApproval)
                .where(
                    BrowserApproval.tenant_id == tenant_id,
                    BrowserApproval.user_id == user_id,
                    BrowserApproval.product == product,
                    self._conversation_condition(BrowserApproval.conversation_id, conversation_id),
                    BrowserApproval.kind == "browser_site",
                    BrowserApproval.site == site,
                    BrowserApproval.status == "pending",
                )
                .order_by(BrowserApproval.requested_at.desc())
            )
            .scalars()
            .first()
        )
        if existing is not None:
            expiry = _as_utc(existing.expires_at)
            if expiry is None or expiry > now:
                return existing
        product_name = _PRODUCT_NAMES.get(product, "The assistant")
        display_url = sanitize_display_url(target_url)
        if not display_url:
            raise BrowserAutomationError(
                "invalid_arguments", "A valid public HTTPS URL is required."
            )
        row = BrowserApproval(
            tenant_id=tenant_id,
            user_id=user_id,
            product=product,
            conversation_id=conversation_id,
            kind="browser_site",
            site=site,
            worker_session_id=None,
            status="pending",
            tool_input={"action": "open", "url": display_url},
            message=(
                f"{product_name} wants to open and interact with {site} in the isolated "
                "browser. Only this site will be allowed in the browser session."
            ),
            requested_at=now,
            expires_at=now + timedelta(seconds=self._site_ttl_seconds()),
        )
        self._bind(tenant_id, user_id)
        self.db.add(row)
        self.db.commit()
        self._bind(tenant_id, user_id)
        return row

    async def _request_handoff(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str,
        conversation_id: uuid.UUID | None,
        message: str,
    ) -> BrowserApproval:
        record = await self._active_session(tenant_id, user_id, product, conversation_id)
        if record is None:
            raise BrowserAutomationError(
                "no_active_session",
                "There is no active browser session to hand off. Open a page first.",
            )
        worker_session_id = record.worker_session_id
        site = record.site or None
        self._expire_and_commit(
            tenant_id,
            user_id,
            product=product,
            conversation_id=conversation_id,
        )
        self._bind(tenant_id, user_id)
        now = _now()
        existing = (
            self.db.execute(
                select(BrowserApproval)
                .where(
                    BrowserApproval.tenant_id == tenant_id,
                    BrowserApproval.user_id == user_id,
                    BrowserApproval.product == product,
                    self._conversation_condition(BrowserApproval.conversation_id, conversation_id),
                    BrowserApproval.kind == "browser_handoff",
                    BrowserApproval.worker_session_id == worker_session_id,
                    BrowserApproval.status == "pending",
                )
                .order_by(BrowserApproval.requested_at.desc())
            )
            .scalars()
            .first()
        )
        if existing is not None:
            expiry = _as_utc(existing.expires_at)
            if expiry is None or expiry > now:
                return existing
        row = BrowserApproval(
            tenant_id=tenant_id,
            user_id=user_id,
            product=product,
            conversation_id=conversation_id,
            kind="browser_handoff",
            site=site,
            worker_session_id=worker_session_id,
            status="pending",
            tool_input={"action": "handoff", "message": message[:MAX_HANDOFF_MESSAGE_LENGTH]},
            message=message[:MAX_HANDOFF_MESSAGE_LENGTH],
            requested_at=now,
            expires_at=now + timedelta(seconds=self._handoff_ttl_seconds()),
        )
        self._bind(tenant_id, user_id)
        self.db.add(row)
        self.db.commit()
        self._bind(tenant_id, user_id)
        return row

    async def resolve_approval(
        self,
        approval_id: str | uuid.UUID,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        decision: str,
        note: str | None = None,
        product: str | None = None,
        conversation_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        normalized_decision = str(decision or "").strip().lower()
        if normalized_decision not in {"approved", "denied"}:
            raise BrowserApprovalError(
                "INVALID_DECISION", "Decision must be 'approved' or 'denied'.", 400
            )
        try:
            approval_uuid = uuid.UUID(str(approval_id))
        except (ValueError, AttributeError, TypeError) as exc:
            raise BrowserApprovalError(
                "APPROVAL_NOT_FOUND", "Approval request not found.", 404
            ) from exc
        normalized_note = str(note or "").strip()[:1000] or None
        self._bind(tenant_id, user_id)
        statement = select(BrowserApproval).where(
            BrowserApproval.id == approval_uuid,
            BrowserApproval.tenant_id == tenant_id,
            BrowserApproval.user_id == user_id,
        )
        if product is not None:
            statement = statement.where(BrowserApproval.product == product)
        row = self.db.execute(statement.with_for_update()).scalar_one_or_none()
        if row is None:
            raise BrowserApprovalError("APPROVAL_NOT_FOUND", "Approval request not found.", 404)
        if (
            conversation_id is not None
            and row.conversation_id is not None
            and row.conversation_id != conversation_id
        ):
            raise BrowserApprovalError("APPROVAL_NOT_FOUND", "Approval request not found.", 404)
        now = _now()
        if row.status == "pending":
            expires_at = _as_utc(row.expires_at)
            if expires_at is not None and expires_at <= now:
                row.status = "expired"
                row.resolved_at = now
                row.updated_at = now
                self.db.commit()
                self._bind(tenant_id, user_id)
                raise BrowserApprovalError("APPROVAL_EXPIRED", "Approval request has expired.", 410)
        elif row.status != "pending":
            raise BrowserApprovalError(
                "APPROVAL_ALREADY_RESOLVED", "Approval request was already resolved.", 409
            )

        row.status = normalized_decision
        row.resolved_at = now
        row.resolution_note = normalized_note
        row.updated_at = now
        closed_worker_session_ids: list[str] = []
        handled_site: str | None = None

        if row.kind == "browser_site":
            if not row.site:
                raise BrowserApprovalError(
                    "APPROVAL_INVALID", "Browser approval is missing its site.", 400
                )
            try:
                site = validate_site(row.site)
            except BrowserPolicyError as exc:
                raise BrowserApprovalError("APPROVAL_INVALID", str(exc), 400) from exc
            handled_site = site
            row.site = site
            existing_site = self.db.execute(
                select(BrowserSiteApproval).where(
                    BrowserSiteApproval.tenant_id == tenant_id,
                    BrowserSiteApproval.user_id == user_id,
                    BrowserSiteApproval.site == site,
                )
            ).scalar_one_or_none()
            if existing_site is None:
                existing_site = BrowserSiteApproval(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    site=site,
                    decision=normalized_decision,
                    approved_at=now if normalized_decision == "approved" else None,
                    revoked_at=None if normalized_decision == "approved" else now,
                    created_at=now,
                    updated_at=now,
                )
                self.db.add(existing_site)
            else:
                existing_site.decision = normalized_decision
                existing_site.approved_at = now if normalized_decision == "approved" else None
                existing_site.revoked_at = None if normalized_decision == "approved" else now
                existing_site.updated_at = now
            if normalized_decision == "denied":
                stale_sessions = list(
                    self.db.execute(
                        select(BrowserSessionRecord).where(
                            BrowserSessionRecord.tenant_id == tenant_id,
                            BrowserSessionRecord.user_id == user_id,
                            BrowserSessionRecord.product == row.product,
                            BrowserSessionRecord.status == "active",
                            BrowserSessionRecord.site == site,
                            self._conversation_condition(
                                BrowserSessionRecord.conversation_id, row.conversation_id
                            ),
                        )
                    )
                    .scalars()
                    .all()
                )
                for stale_session in stale_sessions:
                    stale_session.status = "closed"
                    stale_session.closed_at = now
                    closed_worker_session_ids.append(stale_session.worker_session_id)
        elif row.kind == "browser_handoff":
            if normalized_decision == "denied" and row.worker_session_id:
                closed_worker_session_ids.append(row.worker_session_id)
        else:  # pragma: no cover - database constraint guards this
            raise BrowserApprovalError("APPROVAL_INVALID", "Unknown approval kind.", 400)

        self.db.commit()
        self._bind(tenant_id, user_id)

        if closed_worker_session_ids:
            for closed_worker_session_id in closed_worker_session_ids:
                try:
                    await self.worker.close_session(closed_worker_session_id)
                except BrowserWorkerError:
                    pass
            self._bind(tenant_id, user_id)
            session_rows = list(
                self.db.execute(
                    select(BrowserSessionRecord).where(
                        BrowserSessionRecord.tenant_id == tenant_id,
                        BrowserSessionRecord.user_id == user_id,
                        BrowserSessionRecord.worker_session_id.in_(closed_worker_session_ids),
                    )
                )
                .scalars()
                .all()
            )
            for session_row in session_rows:
                if session_row.status == "active":
                    session_row.status = "closed"
                    session_row.closed_at = now
            self.db.commit()
            self._bind(tenant_id, user_id)

        site = handled_site or row.site or "the requested site"
        note_suffix = f" Note from the human: {normalized_note}" if normalized_note else ""
        if row.kind == "browser_site":
            if normalized_decision == "approved":
                resume_prompt = (
                    f"Browser access to {site} was approved. Continue the browser task "
                    "from where it paused."
                )
            else:
                resume_prompt = (
                    f"Browser access to {site} was denied. Do not access that site; explain "
                    "the restriction and ask for an alternative."
                )
        elif normalized_decision == "approved":
            resume_prompt = (
                "The human completed or authorized the browser handoff step."
                f"{note_suffix} Continue the browser task; observe the page before your next action."
            )
        else:
            resume_prompt = (
                "The human cancelled the browser handoff."
                f"{note_suffix} Stop the browser workflow and ask how to proceed."
            )
        return {
            "approval_id": str(row.id),
            "kind": row.kind,
            "approval_kind": row.kind,
            "product": row.product,
            "conversation_id": str(row.conversation_id) if row.conversation_id else None,
            "decision": normalized_decision,
            "status": normalized_decision,
            "site": site,
            "note": normalized_note,
            "resume_prompt": resume_prompt,
        }

    async def continue_after_approval(
        self,
        approval_id: str | uuid.UUID,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str,
        conversation_id: uuid.UUID | None = None,
        original_arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            self._require_available()
        except BrowserAutomationError as exc:
            return self._error_payload(exc.code, exc.message)
        try:
            approval_uuid = uuid.UUID(str(approval_id))
        except (ValueError, AttributeError, TypeError):
            return self._error_payload("approval_not_found", "Approval request not found.")
        self._bind(tenant_id, user_id)
        row = self.db.execute(
            select(BrowserApproval).where(
                BrowserApproval.id == approval_uuid,
                BrowserApproval.tenant_id == tenant_id,
                BrowserApproval.user_id == user_id,
                BrowserApproval.product == product,
            )
        ).scalar_one_or_none()
        if row is None:
            return self._error_payload("approval_not_found", "Approval request not found.")
        if (
            conversation_id is not None
            and row.conversation_id is not None
            and row.conversation_id != conversation_id
        ):
            return self._error_payload("approval_not_found", "Approval request not found.")
        now = _now()
        if row.status == "pending":
            expires_at = _as_utc(row.expires_at)
            if expires_at is not None and expires_at <= now:
                self._bind(tenant_id, user_id)
                row.status = "expired"
                row.resolved_at = now
                row.updated_at = now
                self.db.commit()
                self._bind(tenant_id, user_id)
                return {
                    "status": "expired",
                    "approval_id": str(row.id),
                    "approval_kind": row.kind,
                    "site": row.site,
                    "message": "This browser approval expired. Request it again to continue.",
                }
            return self._pending_payload(row)
        if row.status == "expired":
            return {
                "status": "expired",
                "approval_id": str(row.id),
                "approval_kind": row.kind,
                "site": row.site,
                "message": "This browser approval expired. Request it again to continue.",
            }
        if row.status in {"denied", "cancelled"}:
            is_handoff = row.kind == "browser_handoff"
            status = "handoff_cancelled" if is_handoff else row.status
            message = (
                f"Browser access to {row.site} was denied by the user."
                if not is_handoff
                else "The browser handoff was cancelled by the user."
            )
            return {
                "status": status,
                "approval_id": str(row.id),
                "approval_kind": row.kind,
                "site": row.site,
                "decision": row.status,
                "note": row.resolution_note,
                "message": message,
                "approval": {
                    "approval_id": str(row.id),
                    "kind": row.kind,
                    "decision": row.status,
                    "site": row.site,
                },
            }
        if row.status != "approved":
            return self._error_payload(
                "approval_invalid", "Browser approval state is not resumable."
            )

        if row.kind == "browser_handoff":
            message = (
                "The human completed or authorized the browser handoff step. "
                "Observe the page before the next action."
            )
            if row.resolution_note:
                message = f"{message} Human note: {row.resolution_note}"
            return {
                "status": "handoff_resolved",
                "approval_id": str(row.id),
                "approval_kind": "browser_handoff",
                "site": row.site,
                "decision": "approved",
                "note": row.resolution_note,
                "message": message,
                "approval": {
                    "approval_id": str(row.id),
                    "kind": "browser_handoff",
                    "decision": "approved",
                    "site": row.site,
                },
            }

        if row.kind != "browser_site":
            return self._error_payload("approval_invalid", "Unknown browser approval kind.")
        original_open = (
            original_arguments
            if isinstance(original_arguments, dict)
            and original_arguments.get("action") == "open"
            and original_arguments.get("url")
            else None
        )
        stored_input = row.tool_input if isinstance(row.tool_input, dict) else {}
        if original_open is not None:
            raw_arguments = original_open
        elif stored_input.get("action") == "open" and stored_input.get("url"):
            raw_arguments = stored_input
        else:
            raw_arguments = {}
        try:
            normalized = normalize_browser_action({**raw_arguments, "action": "open"})
            target = validate_browser_url(normalized["url"])
        except (BrowserActionError, BrowserPolicyError) as exc:
            return self._error_payload("invalid_url", str(exc))
        if row.site and target.site != row.site:
            return self._error_payload(
                "approval_mismatch", "The approved site does not match the browser target."
            )
        if not self._site_is_approved(tenant_id, user_id, target.site):
            return {
                "status": "denied",
                "approval_id": str(row.id),
                "approval_kind": row.kind,
                "site": target.site,
                "decision": "denied",
                "message": (
                    f"Browser access to {target.site} is no longer approved. Request access "
                    "again before opening the page."
                ),
            }
        try:
            record = await self._ensure_session(
                tenant_id=tenant_id,
                user_id=user_id,
                product=product,
                conversation_id=conversation_id,
                required_site=target.site,
            )
            raw = await self._perform_action(
                record,
                normalized,
                tenant_id=tenant_id,
                user_id=user_id,
            )
        except (BrowserAutomationError, BrowserWorkerError) as exc:
            return self._error_payload(
                getattr(exc, "code", "browser_error"),
                getattr(exc, "message", str(exc)),
            )
        result = self._sanitize_worker_result(raw, action="open", site_hint=target.site)
        self._bind(tenant_id, user_id)
        self._touch_session(record, result.get("site") or target.site)
        self.db.commit()
        self._bind(tenant_id, user_id)
        result["approval"] = {
            "approval_id": str(row.id),
            "kind": "browser_site",
            "decision": "approved",
            "site": row.site,
        }
        return result

    # ------------------------------------------------------------------
    # Tool execution
    # ------------------------------------------------------------------

    @staticmethod
    def _scrub_value(value: Any, secret: str) -> Any:
        if not secret:
            return value
        if isinstance(value, str):
            return value.replace(secret, "[redacted]")
        if isinstance(value, list):
            return [BrowserAutomationService._scrub_value(item, secret) for item in value]
        if isinstance(value, dict):
            return {
                key: BrowserAutomationService._scrub_value(item, secret)
                for key, item in value.items()
            }
        return value

    @classmethod
    def _sanitize_worker_result(
        cls,
        raw: Any,
        *,
        action: str,
        site_hint: str = "",
        scrub_value: str | None = None,
    ) -> dict[str, Any]:
        if scrub_value:
            raw = cls._scrub_value(raw, scrub_value)
        data = raw if isinstance(raw, dict) else {}
        safe_site = site_hint
        raw_site = data.get("site")
        if isinstance(raw_site, str) and raw_site.strip():
            try:
                safe_site = validate_site(raw_site)
            except BrowserPolicyError:
                pass
        elements: list[dict[str, Any]] = []
        raw_elements = data.get("elements")
        if isinstance(raw_elements, list):
            for item in raw_elements[:_MAX_ELEMENTS]:
                if not isinstance(item, dict):
                    continue
                ref = str(item.get("ref") or "")
                if not re.match(r"^e[1-9]\d{0,2}$", ref):
                    continue
                element: dict[str, Any] = {"ref": ref}
                for key, limit in (
                    ("tag", 20),
                    ("role", 40),
                    ("label", 200),
                    ("input_type", 30),
                ):
                    raw_value = item.get(key)
                    if isinstance(raw_value, str) and raw_value.strip():
                        element[key] = _clean_text(raw_value, limit)
                href = sanitize_display_url(item.get("href"))
                if href:
                    element["href"] = href
                if isinstance(item.get("checked"), bool):
                    element["checked"] = item["checked"]
                if item.get("required") is True:
                    element["required"] = True
                raw_options = item.get("options")
                if isinstance(raw_options, list):
                    options: list[dict[str, str]] = []
                    for option in raw_options[:12]:
                        if not isinstance(option, dict):
                            continue
                        options.append(
                            {
                                "value": _clean_text(option.get("value"), 80),
                                "label": _clean_text(option.get("label"), 80),
                            }
                        )
                    if options:
                        element["options"] = options
                elements.append(element)
        blocked_site = None
        if data.get("blocked_site"):
            blocked_site = _safe_blocked_site(data.get("blocked_site"))
        remaining_raw = data.get("remaining_actions")
        try:
            remaining = max(0, min(int(str(remaining_raw)), 1_000))
        except (TypeError, ValueError):
            remaining = 0
        result: dict[str, Any] = {
            "status": "blocked_site" if blocked_site else "ok",
            "action": action,
            "site": safe_site,
            "url": sanitize_display_url(data.get("url")),
            "title": _clean_text(data.get("title"), 300),
            "text": _clean_text(data.get("text"), _MAX_TEXT_CHARS),
            "elements": elements,
            "remaining_actions": remaining,
        }
        if blocked_site:
            result["blocked_site"] = blocked_site
        dialog = _clean_text(data.get("dialog"), 300)
        if dialog:
            result["dialog"] = dialog
        return result

    async def preflight(
        self,
        arguments: dict[str, Any],
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str,
        conversation_id: uuid.UUID | None = None,
    ) -> dict[str, Any] | None:
        """Create a pending approval before execution when a human gate is needed.

        Returns a pending/error payload when the call must stop before running,
        or ``None`` when the action can execute immediately.
        """

        try:
            self._require_available()
            normalized = normalize_browser_action(arguments)
        except BrowserAutomationError as exc:
            return self._error_payload(exc.code, exc.message)
        except (BrowserActionError, BrowserPolicyError) as exc:
            return self._error_payload("invalid_arguments", str(exc))
        action = str(normalized["action"])
        try:
            if action == "open":
                target = validate_browser_url(normalized["url"])
                if not self._site_is_approved(tenant_id, user_id, target.site):
                    row = await self._request_site_approval(
                        tenant_id=tenant_id,
                        user_id=user_id,
                        product=product,
                        conversation_id=conversation_id,
                        target_url=target.url,
                        site=target.site,
                    )
                    return self._pending_payload(row)
                return None
            if action == "handoff":
                record = await self._active_session(tenant_id, user_id, product, conversation_id)
                if record is None:
                    return self._error_payload(
                        "no_active_session",
                        "There is no active browser session to hand off. Open a page first.",
                    )
                row = await self._request_handoff(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    product=product,
                    conversation_id=conversation_id,
                    message=str(normalized["message"]),
                )
                return self._pending_payload(row)
            return None
        except (BrowserAutomationError, BrowserWorkerError) as exc:
            return self._error_payload(
                getattr(exc, "code", "browser_error"),
                getattr(exc, "message", str(exc)),
            )
        except (BrowserPolicyError, BrowserActionError) as exc:
            return self._error_payload("invalid_arguments", str(exc))

    async def execute(
        self,
        arguments: dict[str, Any],
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str,
        conversation_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        try:
            self._require_available()
            normalized = normalize_browser_action(arguments)
        except BrowserAutomationError as exc:
            return self._error_payload(exc.code, exc.message)
        except (BrowserActionError, BrowserPolicyError) as exc:
            return self._error_payload("invalid_arguments", str(exc))

        action = str(normalized["action"])
        try:
            if action == "handoff":
                row = await self._request_handoff(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    product=product,
                    conversation_id=conversation_id,
                    message=str(normalized["message"]),
                )
                return self._pending_payload(row)

            if action == "close":
                return await self._close_sessions(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    product=product,
                    conversation_id=conversation_id,
                )

            if action == "open":
                target = validate_browser_url(normalized["url"])
                if not self._site_is_approved(tenant_id, user_id, target.site):
                    row = await self._request_site_approval(
                        tenant_id=tenant_id,
                        user_id=user_id,
                        product=product,
                        conversation_id=conversation_id,
                        target_url=target.url,
                        site=target.site,
                    )
                    return self._pending_payload(row)
                record = await self._ensure_session(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    product=product,
                    conversation_id=conversation_id,
                    required_site=target.site,
                )
                raw = await self._perform_action(
                    record,
                    normalized,
                    tenant_id=tenant_id,
                    user_id=user_id,
                )
                result = self._sanitize_worker_result(raw, action="open", site_hint=target.site)
                self._bind(tenant_id, user_id)
                self._touch_session(record, result.get("site") or target.site)
                self.db.commit()
                return result

            active_record = await self._active_session(tenant_id, user_id, product, conversation_id)
            if active_record is None:
                return self._error_payload(
                    "no_active_session",
                    "No active browser session. Use action=open with an approved public "
                    "HTTPS URL first.",
                )
            raw = await self._perform_action(
                active_record,
                normalized,
                tenant_id=tenant_id,
                user_id=user_id,
            )
            result = self._sanitize_worker_result(
                raw,
                action=action,
                site_hint=active_record.site,
                scrub_value=normalized.get("value") if action == "fill" else None,
            )
            self._bind(tenant_id, user_id)
            self._touch_session(active_record, result.get("site") or active_record.site)
            self.db.commit()
            return result
        except (BrowserAutomationError, BrowserWorkerError) as exc:
            return self._error_payload(
                getattr(exc, "code", "browser_error"),
                getattr(exc, "message", str(exc)),
            )
        except (BrowserPolicyError, BrowserActionError) as exc:
            return self._error_payload("invalid_arguments", str(exc))

    async def _close_sessions(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str,
        conversation_id: uuid.UUID | None,
    ) -> dict[str, Any]:
        self._bind(tenant_id, user_id)
        rows = list(
            self.db.execute(
                select(BrowserSessionRecord).where(
                    BrowserSessionRecord.tenant_id == tenant_id,
                    BrowserSessionRecord.user_id == user_id,
                    BrowserSessionRecord.product == product,
                    BrowserSessionRecord.status == "active",
                    self._conversation_condition(
                        BrowserSessionRecord.conversation_id, conversation_id
                    ),
                )
            )
            .scalars()
            .all()
        )
        now = _now()
        worker_session_ids = [row.worker_session_id for row in rows]
        for row in rows:
            row.status = "closed"
            row.closed_at = now
        statement = update(BrowserApproval).where(
            BrowserApproval.tenant_id == tenant_id,
            BrowserApproval.user_id == user_id,
            BrowserApproval.product == product,
            self._conversation_condition(BrowserApproval.conversation_id, conversation_id),
            BrowserApproval.status == "pending",
        )
        self.db.execute(statement.values(status="cancelled", resolved_at=now, updated_at=now))
        self.db.commit()
        self._bind(tenant_id, user_id)
        for worker_session_id in worker_session_ids:
            try:
                await self.worker.close_session(worker_session_id)
            except BrowserWorkerError:
                pass
        return {
            "status": "closed",
            "action": "close",
            "closed_sessions": len(worker_session_ids),
            "message": (
                "Browser session closed." if worker_session_ids else "No active browser session."
            ),
        }

    # ------------------------------------------------------------------
    # Site approval management
    # ------------------------------------------------------------------

    def list_pending_approvals(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str | None = None,
        conversation_id: uuid.UUID | None = None,
    ) -> list[dict[str, Any]]:
        """List unexpired pending browser approvals owned by the user."""
        self._expire_and_commit(
            tenant_id,
            user_id,
            product=product,
            conversation_id=conversation_id,
        )
        self._bind(tenant_id, user_id)
        statement = select(BrowserApproval).where(
            BrowserApproval.tenant_id == tenant_id,
            BrowserApproval.user_id == user_id,
            BrowserApproval.status == "pending",
        )
        if product is not None:
            statement = statement.where(BrowserApproval.product == product)
        if conversation_id is not None:
            statement = statement.where(BrowserApproval.conversation_id == conversation_id)
        rows = (
            self.db.execute(statement.order_by(BrowserApproval.requested_at.desc())).scalars().all()
        )
        return [self._serialize_approval(row) for row in rows]

    def list_sites(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID) -> list[dict[str, Any]]:
        self._expire_and_commit(tenant_id, user_id)
        rows = self._approved_sites(tenant_id, user_id)
        return [
            {
                "site": row.site,
                "approved_at": _iso(row.approved_at),
                "created_at": _iso(row.created_at),
            }
            for row in rows
        ]

    async def revoke_site(
        self,
        site: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> dict[str, Any]:
        normalized = validate_site(site)
        self._bind(tenant_id, user_id)
        now = _now()
        row = self.db.execute(
            select(BrowserSiteApproval).where(
                BrowserSiteApproval.tenant_id == tenant_id,
                BrowserSiteApproval.user_id == user_id,
                BrowserSiteApproval.site == normalized,
            )
        ).scalar_one_or_none()
        was_active = bool(row is not None and row.decision == "approved" and row.revoked_at is None)
        if row is not None and was_active:
            row.decision = "denied"
            row.revoked_at = now
            row.updated_at = now
        cancelled_result = self.db.execute(
            update(BrowserApproval)
            .where(
                BrowserApproval.tenant_id == tenant_id,
                BrowserApproval.user_id == user_id,
                BrowserApproval.kind == "browser_site",
                BrowserApproval.site == normalized,
                BrowserApproval.status == "pending",
            )
            .values(status="cancelled", resolved_at=now, updated_at=now)
        )
        pending_cancelled = bool(getattr(cancelled_result, "rowcount", 0))
        sessions: list[BrowserSessionRecord] = []
        if was_active:
            sessions = list(
                self.db.execute(
                    select(BrowserSessionRecord).where(
                        BrowserSessionRecord.tenant_id == tenant_id,
                        BrowserSessionRecord.user_id == user_id,
                        BrowserSessionRecord.site == normalized,
                        BrowserSessionRecord.status == "active",
                    )
                )
                .scalars()
                .all()
            )
        worker_session_ids = [item.worker_session_id for item in sessions]
        for session in sessions:
            session.status = "closed"
            session.closed_at = now
        if was_active or pending_cancelled:
            self.db.commit()
        else:
            self.db.rollback()
        self._bind(tenant_id, user_id)
        for worker_session_id in worker_session_ids:
            try:
                await self.worker.close_session(worker_session_id)
            except BrowserWorkerError:
                pass
        return {
            "revoked": was_active,
            "site": normalized,
            "closed_sessions": len(worker_session_ids),
        }

    # ------------------------------------------------------------------
    # Live interactive Sandbox Browser panel (shares exact worker session)
    # ------------------------------------------------------------------

    async def get_session_state(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str = "deepspace",
        conversation_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        record = await self._active_session(tenant_id, user_id, product, conversation_id)
        sites = self.list_sites(tenant_id=tenant_id, user_id=user_id)
        if record is None:
            return {
                "active": False,
                "session_id": None,
                "site": None,
                "url": None,
                "expires_at": None,
                "approved_sites": [row["site"] for row in sites],
            }
        return {
            "active": True,
            "session_id": str(record.id),
            "site": record.site,
            "url": f"https://{record.site}/" if record.site else None,
            "expires_at": _iso(record.expires_at),
            "approved_sites": [row["site"] for row in sites],
        }

    async def panel_open_url(
        self,
        raw_url: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str = "deepspace",
        conversation_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        """Explicit user navigation from the Sandbox Browser panel.

        Approves the validated public HTTPS site for the owner, then opens it
        in the exact same worker session that ``browser_task`` uses so login
        state and cookies are seamlessly shared with DeepSpace.
        """
        self._require_available()
        target = validate_browser_url(raw_url)
        self._bind(tenant_id, user_id)
        existing_site = self.db.execute(
            select(BrowserSiteApproval).where(
                BrowserSiteApproval.tenant_id == tenant_id,
                BrowserSiteApproval.user_id == user_id,
                BrowserSiteApproval.site == target.site,
            )
        ).scalar_one_or_none()
        now = _now()
        if existing_site is None:
            self.db.add(
                BrowserSiteApproval(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    site=target.site,
                    decision="approved",
                    approved_at=now,
                    revoked_at=None,
                )
            )
            self.db.commit()
        elif existing_site.decision != "approved" or existing_site.revoked_at is not None:
            existing_site.decision = "approved"
            existing_site.approved_at = now
            existing_site.revoked_at = None
            self.db.commit()
        record = await self._ensure_session(
            tenant_id=tenant_id,
            user_id=user_id,
            product=product,
            conversation_id=conversation_id,
            required_site=target.site,
        )
        result = await self._perform_action(
            record,
            {"action": "open", "url": target.url},
            tenant_id=tenant_id,
            user_id=user_id,
        )
        self._bind(tenant_id, user_id)
        self._touch_session(record, site=target.site)
        self.db.commit()
        return {
            "active": True,
            "session_id": str(record.id),
            "site": target.site,
            "url": str(result.get("url") or target.url),
            "title": str(result.get("title") or ""),
            "expires_at": _iso(record.expires_at),
        }

    async def panel_frame(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str = "deepspace",
        conversation_id: uuid.UUID | None = None,
        width: int | None = None,
        height: int | None = None,
    ) -> tuple[bytes, str, str]:
        self._require_available()
        record = await self._active_session(tenant_id, user_id, product, conversation_id)
        if record is None:
            raise BrowserAutomationError("session_not_found", "No active browser session.")
        try:
            return await self.worker.screenshot(
                record.worker_session_id,
                width=width,
                height=height,
            )
        except BrowserWorkerError as exc:
            if exc.code == "session_not_found":
                await self._expire_session_record(record, tenant_id=tenant_id, user_id=user_id)
            raise BrowserAutomationError(exc.code, exc.message) from exc

    async def panel_input(
        self,
        payload: dict[str, Any],
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str = "deepspace",
        conversation_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        self._require_available()
        record = await self._active_session(tenant_id, user_id, product, conversation_id)
        if record is None:
            raise BrowserAutomationError("session_not_found", "No active browser session.")
        try:
            res = await self.worker.user_input(record.worker_session_id, payload)
        except BrowserWorkerError as exc:
            if exc.code == "session_not_found":
                await self._expire_session_record(record, tenant_id=tenant_id, user_id=user_id)
            raise BrowserAutomationError(exc.code, exc.message) from exc
        self._bind(tenant_id, user_id)
        self._touch_session(record)
        self.db.commit()
        return res

    async def panel_close(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        product: str = "deepspace",
        conversation_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        closed = await self._close_sessions(
            tenant_id=tenant_id,
            user_id=user_id,
            product=product,
            conversation_id=conversation_id,
        )
        return {"closed": True, "closed_sessions": closed}


def clean_message(value: object) -> str:
    return " ".join(str(value or "").split())[:500]
