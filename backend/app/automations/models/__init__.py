"""Global automation model registration."""

from app.automations.models.automation import Automation
from app.automations.models.automation_run import AutomationRun
from app.automations.models.automation_webhook_event import AutomationWebhookEvent
from app.automations.models.composio_webhook_subscription import ComposioWebhookSubscription

__all__ = [
    "Automation",
    "AutomationRun",
    "AutomationWebhookEvent",
    "ComposioWebhookSubscription",
]
