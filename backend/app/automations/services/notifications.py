"""Completion notifications and proactive Aevora announcements.

Persisting a notification puts the result in the user's Notification Centre
(and its polling popup). Publishing a realtime event lets an open tab react
immediately — in particular, Aevora speaks a natural, dynamically generated
update aloud when voice mode is on. Notification persistence and realtime
publication are advisory around durable records: failures here never fail an
automation run or scheduled briefing.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.automations.models.automation import Automation
from app.automations.models.automation_run import AutomationRun
from app.core.config import Settings
from app.infra.database.session import set_db_tenant_context, set_db_user_context
from app.notifications.services.quiet_hours import (
    ProactiveUrgency,
    get_user_quiet_hours,
    should_suppress_for_quiet_hours,
)
from app.notifications.services.user_notifications import add_user_notification
from app.realtime.services.event_bus import publish_event_sync
from app.system.services.cache_service import get_redis_client

logger = logging.getLogger(__name__)

PRODUCT_LABELS = {
    "query": "Query",
    "deepspace": "DeepSpace",
    "aevora": "Aevora",
}


def generate_proactive_speech(
    *,
    db: Session | None = None,
    settings: Settings | None = None,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    event_kind: str,
    title: str,
    context_details: str,
    destination: str | None = None,
) -> str:
    """Generate a natural 1-2 sentence spoken update for Aevora.

    Uses the user's active configured LLM provider when available so updates
    sound natural and context-aware instead of repeating a canned script.
    Falls back cleanly to a concise context-built sentence when no LLM
    provider is configured or generation fails.
    """
    if db is not None and settings is not None and tenant_id is not None and user_id is not None:
        try:
            generated = _generate_speech_with_llm(
                db=db,
                settings=settings,
                tenant_id=tenant_id,
                user_id=user_id,
                event_kind=event_kind,
                title=title,
                context_details=context_details,
                destination=destination,
            )
            if generated:
                return generated
        except Exception:  # noqa: BLE001 - speech generation must never break workers
            logger.debug("Dynamic proactive speech generation skipped", exc_info=True)

    # Context-built fallback (no hardcoded boilerplate across unrelated events).
    clean_title = title.strip() or "an update"
    clean_details = context_details.strip().rstrip(".")
    dest_clause = f" You can check it in {destination}." if destination else ""
    if clean_details:
        return f"Heads up: {clean_title}. {clean_details}.{dest_clause}"
    return f"Heads up: {clean_title}.{dest_clause}"


def _generate_speech_with_llm(
    *,
    db: Session,
    settings: Settings,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    event_kind: str,
    title: str,
    context_details: str,
    destination: str | None,
) -> str | None:
    from app.voice.api import aevora as aevora_api

    provider = aevora_api._select_voice_provider(
        db,
        tenant_id=tenant_id,
        user_id=user_id,
        provider_id=None,
    )
    api_key = aevora_api.ProviderSecretService(db).get_secret_value(
        tenant_id=tenant_id,
        provider_config_id=provider.id,
        secret_type="api_key",
    )
    auth = AuthContext(
        user_id=user_id,
        tenant_id=tenant_id,
        roles=frozenset({"user"}),
        permissions=frozenset({"user"}),
        token_id="proactive-speech",
        auth_type="worker",
    )
    system_instruction = (
        "You are Aevora, a warm, concise personal assistant speaking aloud. "
        "Write exactly 1 to 2 natural spoken sentences (max 35 words) alerting the user. "
        "No markdown, no bullet points, no quotes, no emojis."
    )
    dest_hint = f"Where to check: {destination}." if destination else ""
    user_text = (
        f"Event type: {event_kind}\n"
        f"Title: {title}\n"
        f"Details: {context_details}\n"
        f"{dest_hint}\n"
        "Speak this naturally to the user right now."
    )
    collected: list[str] = []

    async def _run() -> None:
        async for sentence in aevora_api._stream_pipeline_reply_sentences(
            settings=settings,
            provider=provider,
            api_key=api_key,
            llm_model=None,
            system_instruction=system_instruction,
            history=[],
            user_text=user_text,
            auth=auth,
            session_id=None,
        ):
            if sentence:
                collected.append(sentence)

    asyncio.run(asyncio.wait_for(_run(), timeout=8.0))
    text = " ".join(part.strip() for part in collected if part.strip()).strip()
    return text[:320] if text else None


def build_speech_text(
    *,
    automation: Automation,
    run: AutomationRun,
    status: str,
    db: Session | None = None,
    settings: Settings | None = None,
) -> str:
    """Build a natural spoken announcement for a finished automation run."""
    product = PRODUCT_LABELS.get(automation.target_product, "AverQel")
    name = automation.name or "automation"
    tenant_id = getattr(automation, "tenant_id", None)
    user_id = getattr(automation, "user_id", None)
    if status == "completed":
        source_detail = (
            "triggered by a new external event"
            if run.trigger_source == "webhook"
            else (
                "ran on its schedule" if run.trigger_source == "beat" else "ran from your request"
            )
        )
        return generate_proactive_speech(
            db=db,
            settings=settings,
            tenant_id=tenant_id,
            user_id=user_id,
            event_kind="automation_completed",
            title=name,
            context_details=f"It {source_detail} and finished successfully",
            destination=product,
        )
    error_hint = (getattr(run, "error", None) or "it encountered an error").strip()[:120]
    return generate_proactive_speech(
        db=db,
        settings=settings,
        tenant_id=tenant_id,
        user_id=user_id,
        event_kind="automation_failed",
        title=name,
        context_details=f"It ran into a problem: {error_hint}",
        destination="Automations",
    )


def persist_run_notification(
    db: Session,
    *,
    automation: Automation,
    run: AutomationRun,
    status: str,
) -> None:
    """Add the Notification Centre entry for a terminal run (idempotent)."""
    set_db_tenant_context(db, automation.tenant_id)
    set_db_user_context(db, automation.user_id)
    succeeded = status == "completed"
    product = PRODUCT_LABELS.get(automation.target_product, "AverQel")
    href = (
        f"/dashboard/deepspace?conversation={automation.target_conversation_id}"
        if automation.target_product == "deepspace" and automation.target_conversation_id
        else "/dashboard/automations"
    )
    add_user_notification(
        db,
        tenant_id=automation.tenant_id,
        recipient_user_id=automation.user_id,
        event_domain="automations",
        event_type="automation_completed" if succeeded else "automation_failed",
        title=(
            f"Automation finished: {automation.name}"
            if succeeded
            else f"Automation needs attention: {automation.name}"
        ),
        message=(
            f"'{automation.name}' completed in {product}. Open {product} to review the result."
            if succeeded
            else f"'{automation.name}' failed in {product}. Open Automations to see the error."
        ),
        href=href,
        resource_id=run.id,
        idempotency_key=f"automation:{run.id}:{status}",
    )
    db.flush()


def publish_proactive_alert(
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    event_type: str,
    title: str,
    context_details: str,
    destination: str | None = None,
    href: str | None = None,
    conversation_id: uuid.UUID | None = None,
    extra_data: dict[str, Any] | None = None,
    db: Session | None = None,
    settings: Settings | None = None,
    urgency: ProactiveUrgency = "routine",
) -> bool:
    """Publish a proactive Jarvis-style realtime alert for open tabs / Aevora.

    Returns True if published, or False if held by quiet hours or skipped.
    """
    try:
        if db is not None:
            quiet_hours = get_user_quiet_hours(db, tenant_id=tenant_id, user_id=user_id)
            if should_suppress_for_quiet_hours(quiet_hours, urgency=urgency):
                logger.debug(
                    "Held proactive alert %s during quiet hours (urgency=%s, user=%s)",
                    event_type,
                    urgency,
                    user_id,
                )
                return False
        speech_text = generate_proactive_speech(
            db=db,
            settings=settings,
            tenant_id=tenant_id,
            user_id=user_id,
            event_kind=event_type,
            title=title,
            context_details=context_details,
            destination=destination,
        )
        data: dict[str, Any] = {
            "title": title,
            "href": href,
            "conversation_id": str(conversation_id) if conversation_id else None,
            "speech_text": speech_text,
            "urgency": urgency,
        }
        if extra_data:
            data.update(extra_data)
        publish_event_sync(
            get_redis_client(),
            tenant_id=tenant_id,
            user_id=user_id,
            event_type=event_type,
            resource="automations",
            data=data,
        )
        return True
    except Exception:  # noqa: BLE001 - realtime is advisory; DB notification remains
        logger.debug("Proactive realtime announcement failed", exc_info=True)
        return False


def publish_run_event(
    *,
    settings: Settings,
    automation: Automation,
    run: AutomationRun,
    status: str,
    db: Session | None = None,
    urgency: ProactiveUrgency | None = None,
) -> bool:
    """Publish the realtime announcement consumed by open tabs / Aevora.

    Failed automation runs default to ``urgent`` so real breakage can break
    through quiet hours when the user permits urgent break-through.
    """
    href = (
        f"/dashboard/deepspace?conversation={automation.target_conversation_id}"
        if automation.target_product == "deepspace" and automation.target_conversation_id
        else "/dashboard/automations"
    )
    resolved_urgency: ProactiveUrgency = (
        urgency if urgency is not None else ("urgent" if status == "failed" else "routine")
    )
    try:
        if db is not None:
            quiet_hours = get_user_quiet_hours(
                db,
                tenant_id=automation.tenant_id,
                user_id=automation.user_id,
            )
            if should_suppress_for_quiet_hours(quiet_hours, urgency=resolved_urgency):
                logger.debug(
                    "Held automation run event %s during quiet hours (urgency=%s, user=%s)",
                    run.id,
                    resolved_urgency,
                    automation.user_id,
                )
                return False
        speech_text = build_speech_text(
            automation=automation,
            run=run,
            status=status,
            db=db,
            settings=settings,
        )
        publish_event_sync(
            get_redis_client(),
            tenant_id=automation.tenant_id,
            user_id=automation.user_id,
            event_type=f"automation_{status}",
            resource="automations",
            data={
                "automation_id": str(automation.id),
                "automation_name": automation.name,
                "run_id": str(run.id),
                "trigger_source": run.trigger_source,
                "status": status,
                "urgency": resolved_urgency,
                "target_product": automation.target_product,
                "conversation_id": (
                    str(automation.target_conversation_id)
                    if automation.target_conversation_id
                    else None
                ),
                "href": href,
                "speech_text": speech_text,
            },
        )
        return True
    except Exception:  # noqa: BLE001 - realtime is advisory; DB notification remains
        logger.debug("Automation realtime announcement failed", exc_info=True)
        return False
