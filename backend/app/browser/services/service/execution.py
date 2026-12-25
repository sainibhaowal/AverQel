"""BrowserAutomationService action execution and result sanitization (11 methods)."""

from __future__ import annotations

from app.browser.services.service._base import BrowserServiceMixinBase
from app.browser.services.service.constants import (
    Any,
    BrowserActionError,
    BrowserApproval,
    BrowserAutomationError,
    BrowserPolicyError,
    BrowserSessionRecord,
    BrowserSiteApproval,
    BrowserWorkerError,
    _iso,
    _now,
    normalize_browser_action,
    select,
    update,
    uuid,
    validate_browser_url,
    validate_site,
)


class ExecutionMixin(BrowserServiceMixinBase):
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
            raw_shot: tuple[bytes, str, str] = await self.worker.screenshot(
                record.worker_session_id,
                width=width,
                height=height,
            )
            return raw_shot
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
        return dict(res)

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
