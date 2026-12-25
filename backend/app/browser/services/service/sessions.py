"""BrowserAutomationService session lifecycle and live panel (12 methods)."""

from __future__ import annotations

from app.browser.services.service._base import BrowserServiceMixinBase
from app.browser.services.service.constants import (
    _MAX_ELEMENTS,
    _MAX_TEXT_CHARS,
    _PRODUCT_NAMES,
    _WORKER_ACTION_TOUCH_SECONDS,
    _WORKER_HARD_TTL_SECONDS,
    MAX_HANDOFF_MESSAGE_LENGTH,
    Any,
    BrowserActionError,
    BrowserApproval,
    BrowserApprovalError,
    BrowserAutomationError,
    BrowserPolicyError,
    BrowserSessionRecord,
    BrowserSiteApproval,
    BrowserWorkerError,
    _as_utc,
    _clean_text,
    _now,
    _safe_blocked_site,
    datetime,
    normalize_browser_action,
    re,
    sanitize_display_url,
    select,
    timedelta,
    uuid,
    validate_browser_url,
    validate_site,
)


class SessionsMixin(BrowserServiceMixinBase):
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
            return dict(await self.worker.act(record.worker_session_id, action))
        except BrowserWorkerError as exc:
            if exc.code == "session_not_found":
                await self._expire_session_record(record, tenant_id=tenant_id, user_id=user_id)
                raise BrowserAutomationError(
                    "session_not_found",
                    "The browser session expired. Open the page again to continue.",
                ) from exc
            raise BrowserAutomationError(exc.code, exc.message) from exc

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

    @staticmethod
    def _scrub_value(value: Any, secret: str) -> Any:
        if not secret:
            return value
        if isinstance(value, str):
            return value.replace(secret, "[redacted]")
        if isinstance(value, list):
            return [SessionsMixin._scrub_value(item, secret) for item in value]
        if isinstance(value, dict):
            return {key: SessionsMixin._scrub_value(item, secret) for key, item in value.items()}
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
