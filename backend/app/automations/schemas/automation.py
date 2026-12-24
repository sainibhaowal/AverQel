"""Pydantic schemas for global automations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.automations.models.automation import Automation


class AutomationBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    trigger_kind: str = Field(default="time", pattern="^(time|event)$")
    cadence: str | None = Field(default=None, pattern="^(interval|hourly|daily|weekly)$")
    interval_seconds: int | None = Field(default=None, ge=60, le=2_678_400)
    timezone: str | None = Field(default=None, max_length=64)
    run_time: str | None = Field(default=None, max_length=8)
    weekday: int | None = Field(default=None, ge=0, le=6)
    target_product: str = Field(default="query", pattern="^(query|deepspace|aevora)$")
    target_prompt: str | None = Field(default=None, max_length=20_000)
    target_conversation_id: uuid.UUID | None = None
    status: str | None = Field(
        default=None, pattern="^(active|paused|pending_confirmation|deleted)$"
    )
    trigger_config: dict[str, Any] | None = Field(default=None)
    connected_account_id: str | None = Field(default=None, max_length=256)
    trigger_slug: str | None = Field(default=None, max_length=256)
    event_filter: dict[str, Any] | None = None

    @field_validator("run_time")
    @classmethod
    def _validate_run_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        import re

        if not re.fullmatch(r"^(?:[01]\d|2[0-3]):[0-5]\d$", value):
            raise ValueError("Run time must use HH:MM format.")
        return value

    @field_validator("trigger_config", "event_filter")
    @classmethod
    def _validate_json_object(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, dict):
            raise ValueError("Must be a JSON object.")
        return value


class AutomationCreate(AutomationBase):
    pass


class AutomationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    cadence: str | None = Field(default=None, pattern="^(interval|hourly|daily|weekly)$")
    interval_seconds: int | None = Field(default=None, ge=60, le=2_678_400)
    timezone: str | None = Field(default=None, max_length=64)
    run_time: str | None = Field(default=None, max_length=8)
    weekday: int | None = Field(default=None, ge=0, le=6)
    target_product: str | None = Field(default=None, pattern="^(query|deepspace|aevora)$")
    target_prompt: str | None = Field(default=None, max_length=20_000)
    target_conversation_id: uuid.UUID | None = None
    status: str | None = Field(
        default=None, pattern="^(active|paused|pending_confirmation|deleted)$"
    )
    trigger_config: dict[str, Any] | None = None
    connected_account_id: str | None = Field(default=None, max_length=256)
    trigger_slug: str | None = Field(default=None, max_length=256)
    event_filter: dict[str, Any] | None = None

    @field_validator("run_time")
    @classmethod
    def _validate_run_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        import re

        if not re.fullmatch(r"^(?:[01]\d|2[0-3]):[0-5]\d$", value):
            raise ValueError("Run time must use HH:MM format.")
        return value


class AutomationRead(AutomationBase):
    id: uuid.UUID
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    confirmation_state: str
    confirmed_at: datetime | None = None
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_model(cls, automation: Automation) -> AutomationRead:
        return cls.model_validate(automation.serialize())


class AutomationRunRead(BaseModel):
    id: uuid.UUID
    automation_id: uuid.UUID
    trigger_source: str
    request_id: str
    status: str
    error: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AutomationRunCreate(BaseModel):
    trigger_source: str = Field(pattern="^(beat|manual|webhook)$")


class TriggerTypeRead(BaseModel):
    slug: str
    name: str
    description: str
    instructions: str
    type: str
    version: str
    requires_webhook_endpoint_setup: bool
    config: dict[str, Any]
    payload: dict[str, Any]
    toolkit: dict[str, Any]

    model_config = ConfigDict(from_attributes=True)


class ConnectedAccountRead(BaseModel):
    connected_account_id: str
    toolkit_slug: str
    toolkit_name: str
    status: str
    account_id: str
    auth_config_id: str
    auth_scheme: str
    created_at: str | None = None
    updated_at: str | None = None

    model_config = ConfigDict(from_attributes=True)


class TriggerInstanceRead(BaseModel):
    trigger_id: str
    slug: str
    toolkit_slug: str
    connected_account_id: str
    user_id: str
    status: str
    trigger_config: dict[str, Any]
    created_at: str | None = None
    updated_at: str | None = None
    deprecated: bool = False

    model_config = ConfigDict(from_attributes=True)


class WebhookSubscriptionRead(BaseModel):
    external_subscription_id: str
    webhook_url: str
    enabled_events: list[str]
    created_at: str | None = None
    updated_at: str | None = None

    model_config = ConfigDict(from_attributes=True)


class WebhookSubscriptionSecretRead(WebhookSubscriptionRead):
    secret: str

    model_config = ConfigDict(from_attributes=True)


class AutomationEventFilterRule(BaseModel):
    field: str = Field(min_length=1, max_length=256)
    operator: str = Field(pattern="^(equals|not_equals|contains|not_contains|exists|not_exists)$")
    value: Any = None


class AutomationEventFilter(BaseModel):
    match: str = Field(default="all", pattern="^(all|any)$")
    rules: list[AutomationEventFilterRule] = Field(default_factory=list)

    @field_validator("rules")
    @classmethod
    def _validate_rules(
        cls, rules: list[AutomationEventFilterRule]
    ) -> list[AutomationEventFilterRule]:
        if len(rules) > 50:
            raise ValueError("Event filter cannot have more than 50 rules.")
        return rules


class AutomationConfirm(BaseModel):
    pass


class AutomationDraftRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    timezone: str = Field(default="UTC", max_length=64)


class AutomationDraftResponse(BaseModel):
    draft: dict[str, Any]
    source: str
    needs_confirmation: bool
    explanation: str
    warnings: list[str] = Field(default_factory=list)
    matched_trigger: dict[str, Any] | None = None
    matched_account: dict[str, Any] | None = None
