from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.brand import APP_QEL_CONNECT_NAME

NotificationDomain = Literal[
    "support",
    "feedback",
    "query",
    "provider",
    "storage",
    "plan",
    "system",
    "documents",
    "deepspace",
    "collection_moderation",
    "collections",
]


class NotificationCategoryResponse(BaseModel):
    code: NotificationDomain
    label: str
    channels: list[Literal["in_app", "email"]]

    model_config = ConfigDict(extra="forbid")


NOTIFICATION_CATEGORY_CATALOG = (
    NotificationCategoryResponse(code="support", label="Support", channels=["in_app", "email"]),
    NotificationCategoryResponse(code="feedback", label="Feedback", channels=["in_app", "email"]),
    NotificationCategoryResponse(code="query", label="Query", channels=["in_app", "email"]),
    NotificationCategoryResponse(code="provider", label="Provider", channels=["in_app", "email"]),
    NotificationCategoryResponse(code="storage", label="Storage", channels=["in_app", "email"]),
    NotificationCategoryResponse(code="plan", label="Plan", channels=["in_app", "email"]),
    NotificationCategoryResponse(code="system", label="System", channels=["in_app", "email"]),
    NotificationCategoryResponse(code="documents", label="Documents", channels=["in_app", "email"]),
    NotificationCategoryResponse(code="deepspace", label="DeepSpace", channels=["in_app", "email"]),
    NotificationCategoryResponse(
        code="collection_moderation",
        label=f"{APP_QEL_CONNECT_NAME} moderation",
        channels=["in_app", "email"],
    ),
    NotificationCategoryResponse(
        code="collections", label=APP_QEL_CONNECT_NAME, channels=["in_app"]
    ),
)


class QuietHoursStatusResponse(BaseModel):
    active: bool
    timezone: str
    local_time: str
    ends_at: datetime | None = None
    next_change_at: datetime | None = None
    duration_hours: int

    model_config = ConfigDict(extra="forbid")


class NotificationPreferenceResponse(BaseModel):
    email_enabled: bool
    email_delivery_available: bool = False
    digest_frequency: Literal["none", "daily", "weekly"]
    timezone: str = "UTC"
    preferences_configured: bool = False
    quiet_hours_enabled: bool = True
    quiet_hours_start: int = Field(default=22, ge=0, le=23)
    quiet_hours_end: int = Field(default=8, ge=0, le=23)
    quiet_hours_urgent_breakthrough: bool = True
    quiet_hours_status: QuietHoursStatusResponse | None = None
    muted_domains: list[NotificationDomain]
    categories: list[NotificationCategoryResponse]

    model_config = ConfigDict(extra="forbid")


class NotificationPreferenceUpdate(BaseModel):
    email_enabled: bool | None = None
    digest_frequency: Literal["none", "daily", "weekly"] | None = None
    timezone: str | None = None
    quiet_hours_enabled: bool | None = None
    quiet_hours_start: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_end: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_urgent_breakthrough: bool | None = None
    muted_domains: list[NotificationDomain] | None = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("timezone must be a valid IANA time zone") from exc
        return value

    @model_validator(mode="after")
    def reject_null_updates(self) -> NotificationPreferenceUpdate:
        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        if (
            self.quiet_hours_start is not None
            and self.quiet_hours_end is not None
            and self.quiet_hours_start == self.quiet_hours_end
        ):
            raise ValueError("quiet_hours_start and quiet_hours_end must be different hours")
        return self

    model_config = ConfigDict(extra="forbid")


class UserNotificationResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    recipient_user_id: uuid.UUID
    event_domain: str
    event_type: str
    title: str
    message: str
    href: str
    resource_id: str | None
    created_at: datetime
    read_at: datetime | None
    dismissed_at: datetime | None
    source: Literal["application"] = "application"

    model_config = ConfigDict(from_attributes=True)
