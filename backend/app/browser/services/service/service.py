"""Core BrowserAutomationService class composing split mixins."""

from __future__ import annotations

from app.browser.services.service.approvals import ApprovalsMixin
from app.browser.services.service.constants import (
    Any,
    BrowserWorkerClient,
    Session,
)
from app.browser.services.service.execution import ExecutionMixin
from app.browser.services.service.sessions import SessionsMixin


class BrowserAutomationService(
    ApprovalsMixin,
    SessionsMixin,
    ExecutionMixin,
):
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
