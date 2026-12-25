"""Pydantic schemas for automations."""

from app.automations.schemas.automation import (
    AutomationBase,
    AutomationConfirm,
    AutomationCreate,
    AutomationDraftRequest,
    AutomationDraftResponse,
    AutomationEventFilter,
    AutomationEventFilterRule,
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

__all__ = [
    "AutomationBase",
    "AutomationCreate",
    "AutomationUpdate",
    "AutomationRead",
    "AutomationRunRead",
    "AutomationRunCreate",
    "TriggerTypeRead",
    "ConnectedAccountRead",
    "TriggerInstanceRead",
    "WebhookSubscriptionRead",
    "WebhookSubscriptionSecretRead",
    "AutomationEventFilterRule",
    "AutomationEventFilter",
    "AutomationConfirm",
    "AutomationDraftRequest",
    "AutomationDraftResponse",
]
