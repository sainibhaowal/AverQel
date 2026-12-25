"""FastAPI router for global automations (time + event triggers)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.automations.models.automation import Automation
from app.automations.schemas import (
    AutomationConfirm,
    AutomationCreate,
    AutomationDraftRequest,
    AutomationDraftResponse,
    AutomationRead,
    AutomationRunCreate,
    AutomationRunRead,
    AutomationUpdate,
    ConnectedAccountRead,
    TriggerInstanceRead,
    TriggerTypeRead,
    WebhookSubscriptionRead,
    WebhookSubscriptionSecretRead,
)
from app.automations.services.drafter import draft_automation_with_optional_llm
from app.automations.services.service import AutomationService
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.infra.database.session import (
    get_db,
    get_session_factory,
    set_db_tenant_context,
    set_db_user_context,
)

router = APIRouter(prefix="/automations", tags=["automations"])


def get_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AutomationService:
    return AutomationService(db, settings)


# ---------------------------------------------------------------------------
# Automation CRUD
# ---------------------------------------------------------------------------


class AutomationListResponse(BaseModel):
    items: list[AutomationRead]


@router.get("", response_model=AutomationListResponse)
def list_automations(
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationListResponse:
    items = svc.list_automations(auth=auth)
    return AutomationListResponse(items=[AutomationRead.from_orm_model(i) for i in items])


@router.post("/draft", response_model=AutomationDraftResponse)
def draft_automation(
    payload: AutomationDraftRequest,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationDraftResponse:
    """Draft a time or event automation from plain English without saving it."""
    catalog_items: list[dict[str, object]] = []
    account_items: list[dict[str, object]] = []
    try:
        catalog_result = svc.composio.list_trigger_types(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            limit=100,
        )
        catalog_items = list(catalog_result.get("items") or [])
    except Exception:  # noqa: BLE001 - draft still works offline without Composio
        catalog_items = []
    try:
        accounts_result = svc.composio.list_connected_accounts(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            limit=100,
        )
        account_items = list(accounts_result.get("items") or [])
    except Exception:  # noqa: BLE001 - draft still works offline without Composio
        account_items = []

    try:
        result = draft_automation_with_optional_llm(
            payload.prompt,
            timezone=payload.timezone or "UTC",
            trigger_catalog=catalog_items,
            connected_accounts=account_items,
            db=svc.db,
            settings=svc.settings,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
        )
    except ValueError as exc:
        raise ApiError(
            code="AUTOMATION_DRAFT_INVALID",
            message=str(exc),
            status_code=400,
        ) from exc
    return AutomationDraftResponse.model_validate(result)


@router.post("", response_model=AutomationRead, status_code=status.HTTP_201_CREATED)
def create_automation(
    payload: AutomationCreate,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationRead:
    automation = svc.create_automation(auth=auth, payload=payload)
    return AutomationRead.from_orm_model(automation)


@router.get("/{automation_id}", response_model=AutomationRead)
def get_automation(
    automation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationRead:
    automation = svc.get_automation(auth=auth, automation_id=automation_id)
    return AutomationRead.from_orm_model(automation)


@router.patch("/{automation_id}", response_model=AutomationRead)
def update_automation(
    automation_id: uuid.UUID,
    payload: AutomationUpdate,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationRead:
    automation = svc.update_automation(auth=auth, automation_id=automation_id, payload=payload)
    return AutomationRead.from_orm_model(automation)


@router.post("/{automation_id}/confirm", response_model=AutomationRead)
def confirm_automation(
    automation_id: uuid.UUID,
    _payload: AutomationConfirm = Depends(),
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationRead:
    """Confirm a pending event automation: register its Composio trigger and activate it."""
    automation = svc.confirm_automation(auth=auth, automation_id=automation_id)
    return AutomationRead.from_orm_model(automation)


@router.post("/{automation_id}/pause", response_model=AutomationRead)
def pause_automation(
    automation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationRead:
    automation = svc.pause_resume_automation(
        auth=auth, automation_id=automation_id, status="paused"
    )
    return AutomationRead.from_orm_model(automation)


@router.post("/{automation_id}/resume", response_model=AutomationRead)
def resume_automation(
    automation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationRead:
    automation = svc.pause_resume_automation(
        auth=auth, automation_id=automation_id, status="active"
    )
    return AutomationRead.from_orm_model(automation)


@router.delete("/{automation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_automation(
    automation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> Response:
    svc.delete_automation(auth=auth, automation_id=automation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


class AutomationRunListResponse(BaseModel):
    items: list[AutomationRunRead]


@router.get("/{automation_id}/runs", response_model=AutomationRunListResponse)
def list_automation_runs(
    automation_id: uuid.UUID,
    limit: int = 100,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationRunListResponse:
    svc.get_automation(auth=auth, automation_id=automation_id)
    runs = svc.list_runs(auth=auth, automation_id=automation_id, limit=limit)
    return AutomationRunListResponse(
        items=[AutomationRunRead.model_validate(run.serialize()) for run in runs]
    )


@router.get("/runs/{run_id}", response_model=AutomationRunRead)
def get_automation_run(
    run_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationRunRead:
    run = svc.get_run(auth=auth, run_id=run_id)
    return AutomationRunRead.model_validate(run.serialize())


@router.post(
    "/{automation_id}/run",
    response_model=AutomationRunRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def run_automation_now(
    automation_id: uuid.UUID,
    payload: AutomationRunCreate | None = None,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> AutomationRunRead:
    """Manually trigger an automation run (queues a worker task)."""
    automation = svc.get_automation(auth=auth, automation_id=automation_id)
    if automation.trigger_kind == "event" and automation.confirmation_state != "confirmed":
        raise ApiError(
            code="AUTOMATION_NOT_CONFIRMED",
            message="This automation is not confirmed and cannot be run.",
            status_code=409,
        )
    trigger_source = (payload.trigger_source if payload else "manual") or "manual"
    run = svc.create_run(automation=automation, trigger_source=trigger_source)
    try:
        from app.automations.workers.tasks import run_automation_task

        run_automation_task.delay(
            run_id=str(run.id),
            tenant_id=str(auth.tenant_id),
        )
    except Exception as exc:  # noqa: BLE001
        run.status = "failed"
        run.error = f"Unable to queue automation run: {exc}"[:2000]
        svc.db.commit()
        raise ApiError(
            code="AUTOMATION_QUEUE_FAILED",
            message="The automation run could not be queued.",
            status_code=503,
        ) from exc
    return AutomationRunRead.model_validate(run.serialize())


# ---------------------------------------------------------------------------
# Composio trigger catalog
# ---------------------------------------------------------------------------


class TriggerCatalogResponse(BaseModel):
    items: list[TriggerTypeRead]
    next_cursor: str | None = None
    current_page: int = 1
    total_items: int = 0
    total_pages: int = 1


@router.get("/triggers/catalog", response_model=TriggerCatalogResponse)
def list_trigger_catalog(
    toolkit_slugs: str | None = None,
    toolkit_versions: str | None = None,
    cursor: str | None = None,
    limit: int = 100,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> TriggerCatalogResponse:
    parsed_toolkit_slugs = (
        [s.strip() for s in toolkit_slugs.split(",") if s.strip()] if toolkit_slugs else None
    )
    result = svc.composio.list_trigger_types(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        toolkit_slugs=parsed_toolkit_slugs,
        toolkit_versions=toolkit_versions or "latest",
        cursor=cursor,
        limit=limit,
    )
    return TriggerCatalogResponse(
        items=[TriggerTypeRead.model_validate(item) for item in result["items"]],
        next_cursor=result.get("next_cursor"),
        current_page=int(result.get("current_page", 1) or 1),
        total_items=int(result.get("total_items", 0) or 0),
        total_pages=int(result.get("total_pages", 1) or 1),
    )


@router.get("/triggers/{slug}", response_model=TriggerTypeRead)
def get_trigger_type(
    slug: str,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> TriggerTypeRead:
    result = svc.composio.get_trigger_type(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        slug=slug,
    )
    return TriggerTypeRead.model_validate(result)


@router.get("/connected-accounts", response_model=list[ConnectedAccountRead])
def list_connected_accounts(
    toolkit_slugs: str | None = None,
    statuses: str | None = None,
    cursor: str | None = None,
    limit: int = 100,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> list[ConnectedAccountRead]:
    parsed_toolkit_slugs = (
        [s.strip() for s in toolkit_slugs.split(",") if s.strip()] if toolkit_slugs else None
    )
    parsed_statuses = [s.strip() for s in statuses.split(",") if s.strip()] if statuses else None
    result = svc.composio.list_connected_accounts(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        toolkit_slugs=parsed_toolkit_slugs,
        statuses=parsed_statuses,
        cursor=cursor,
        limit=limit,
    )
    return [ConnectedAccountRead.model_validate(item) for item in result["items"]]


@router.get("/active-triggers", response_model=list[TriggerInstanceRead])
def list_active_triggers(
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> list[TriggerInstanceRead]:
    result = svc.composio.list_active_triggers(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    return [TriggerInstanceRead.model_validate(item) for item in result["items"]]


# ---------------------------------------------------------------------------
# Webhook subscription
# ---------------------------------------------------------------------------


@router.get("/webhook-subscription", response_model=WebhookSubscriptionSecretRead)
def get_webhook_subscription(
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> WebhookSubscriptionSecretRead:
    subscription = svc.composio.get_webhook_subscription(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    if subscription is None:
        raise ApiError(
            code="AUTOMATION_SUBSCRIPTION_NOT_FOUND",
            message="No Composio webhook subscription is configured.",
            status_code=404,
        )
    return WebhookSubscriptionSecretRead.model_validate(subscription)


class WebhookSubscriptionSet(BaseModel):
    webhook_url: str
    enabled_events: list[str] | None = None


@router.post("/webhook-subscription", response_model=WebhookSubscriptionRead)
def set_webhook_subscription(
    payload: WebhookSubscriptionSet,
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> WebhookSubscriptionRead:
    result = svc.composio.set_webhook_subscription(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        webhook_url=payload.webhook_url,
        enabled_events=payload.enabled_events,
    )
    return WebhookSubscriptionRead.model_validate(result)


@router.delete("/webhook-subscription", status_code=status.HTTP_204_NO_CONTENT)
def delete_webhook_subscription(
    auth: AuthContext = Depends(get_auth_context),
    svc: AutomationService = Depends(get_service),
) -> Response:
    svc.composio.delete_webhook_subscription(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Public Composio webhook (HMAC-authenticated, no session auth)
# ---------------------------------------------------------------------------


@router.post("/webhooks/composio", include_in_schema=False)
async def composio_webhook(
    request: Request,
    webhook_id: str | None = Header(default=None, alias="webhook-id"),
    webhook_timestamp: str | None = Header(default=None, alias="webhook-timestamp"),
    webhook_signature: str | None = Header(default=None, alias="webhook-signature"),
) -> Response:
    """Public endpoint for Composio trigger webhook delivery.

    Authenticated via Composio HMAC signature (webhook-id / webhook-timestamp /
    webhook-signature). No session auth is required. Verified events are
    matched against the owner's active event automations; each match creates
    a durable queued run and enqueues the automation worker in the background.
    """
    body = await request.body()
    try:
        raw_payload = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ApiError(
            code="AUTOMATION_WEBHOOK_INVALID",
            message="Webhook payload must be valid UTF-8.",
            status_code=400,
        ) from exc

    # Use a fresh session on the default connection role: the request-scoped
    # session runs as aks_app under owner-only RLS with no tenant bound yet,
    # so it cannot locate the webhook subscription that must authenticate
    # this delivery. All owner-scoped work below re-binds tenant+user context
    # and only ever touches the verified owner's rows.
    db = get_session_factory()()
    svc = AutomationService(db, get_settings())
    try:
        verified = svc.verify_and_record_webhook_event(
            raw_payload=raw_payload,
            webhook_id=webhook_id or "",
            webhook_timestamp=webhook_timestamp or "",
            webhook_signature=webhook_signature or "",
        )
        tenant_id = verified["tenant_id"]
        user_id = verified["user_id"]
        normalized = verified["payload"]
        raw_payload_obj = verified.get("raw_payload") or {}

        # The envelope/message id is unique per delivery. Never fall back to
        # trigger_id: it is the same for every event from that trigger.
        metadata = normalized.get("metadata") or {}
        external_event_id = str(raw_payload_obj.get("id") or metadata.get("log_id") or "")
        trigger_slug = str(normalized.get("trigger_slug") or metadata.get("trigger_slug") or "")
        event_payload = normalized.get("payload") or {}

        if not external_event_id or not trigger_slug:
            return Response(status_code=204)

        set_db_tenant_context(db, tenant_id)
        set_db_user_context(db, user_id)

        automations = (
            db.execute(
                select(Automation).where(
                    Automation.tenant_id == tenant_id,
                    Automation.user_id == user_id,
                    Automation.trigger_kind == "event",
                    Automation.status == "active",
                    Automation.confirmation_state == "confirmed",
                )
            )
            .scalars()
            .all()
        )

        for automation in automations:
            meta = dict(automation.metadata_json or {})
            if str(meta.get("trigger_slug") or "") != trigger_slug:
                continue
            if svc.event_already_recorded(
                automation_id=automation.id,
                external_event_id=external_event_id,
                tenant_id=tenant_id,
                user_id=user_id,
            ):
                continue
            raw_filter = meta.get("event_filter")
            matched = svc.match_event_filter(
                event_filter=raw_filter if isinstance(raw_filter, dict) else {},
                payload=event_payload,
            )
            run_id = None
            if matched:
                run = svc.create_run(automation=automation, trigger_source="webhook")
                run_id = run.id
                try:
                    from app.automations.workers.tasks import run_automation_task

                    run_automation_task.delay(
                        run_id=str(run.id),
                        tenant_id=str(tenant_id),
                    )
                except Exception as exc:  # noqa: BLE001
                    # Remove the queued run and fail the delivery so Composio
                    # retries instead of the event being lost.
                    db.delete(run)
                    db.commit()
                    raise ApiError(
                        code="AUTOMATION_QUEUE_FAILED",
                        message="The automation run could not be queued.",
                        status_code=503,
                    ) from exc
            svc.record_webhook_event(
                automation=automation if matched else None,
                tenant_id=tenant_id,
                user_id=user_id,
                external_event_id=external_event_id,
                trigger_slug=trigger_slug,
                payload=event_payload,
                matched=matched,
                run_id=run_id,
            )

        db.commit()
        return Response(status_code=204)
    finally:
        db.close()
