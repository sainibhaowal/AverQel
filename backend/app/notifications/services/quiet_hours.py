"""User-local quiet hours evaluation and proactive notification gating.

By default, AverQel holds routine proactive notifications between 22:00 and
08:00 in the user's configured IANA timezone while letting ``urgent`` items
break through when ``urgent_breakthrough`` is enabled.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.notifications.models.user_notification_preference import UserNotificationPreference

logger = logging.getLogger(__name__)

DEFAULT_QUIET_HOURS_ENABLED = True
DEFAULT_QUIET_HOURS_START = 22
DEFAULT_QUIET_HOURS_END = 8
DEFAULT_QUIET_HOURS_URGENT_BREAKTHROUGH = True
DEFAULT_QUIET_HOURS_TIMEZONE = "UTC"

ProactiveUrgency = Literal["routine", "urgent"]


@dataclass(frozen=True)
class QuietHoursConfig:
    """Resolved quiet hours window for a user."""

    enabled: bool = DEFAULT_QUIET_HOURS_ENABLED
    start_hour: int = DEFAULT_QUIET_HOURS_START
    end_hour: int = DEFAULT_QUIET_HOURS_END
    urgent_breakthrough: bool = DEFAULT_QUIET_HOURS_URGENT_BREAKTHROUGH
    timezone: str = DEFAULT_QUIET_HOURS_TIMEZONE

    def __post_init__(self) -> None:
        if not (0 <= self.start_hour <= 23 and 0 <= self.end_hour <= 23):
            raise ValueError("Quiet hours start and end must be between 0 and 23.")
        if self.start_hour == self.end_hour:
            raise ValueError("Quiet hours start and end must be different hours.")


@dataclass(frozen=True)
class QuietHoursStatus:
    """Computed live quiet-hours status for display in the UI."""

    active: bool
    timezone: str
    local_time: str
    ends_at: datetime | None
    next_change_at: datetime | None
    duration_hours: int


DEFAULT_QUIET_HOURS = QuietHoursConfig()


def _resolve_zone(timezone_name: str | None) -> tuple[str, ZoneInfo]:
    candidate = (
        timezone_name or DEFAULT_QUIET_HOURS_TIMEZONE
    ).strip() or DEFAULT_QUIET_HOURS_TIMEZONE
    try:
        return candidate, ZoneInfo(candidate)
    except (ZoneInfoNotFoundError, ValueError):
        return DEFAULT_QUIET_HOURS_TIMEZONE, ZoneInfo(DEFAULT_QUIET_HOURS_TIMEZONE)


def _to_utc(moment: datetime | None) -> datetime:
    current = moment or datetime.now(UTC)
    if current.tzinfo is None:
        return current.replace(tzinfo=UTC)
    return current.astimezone(UTC)


def is_in_quiet_hours(config: QuietHoursConfig, now: datetime | None = None) -> bool:
    """Return True when ``now`` falls inside ``config`` on the user's local clock."""
    if not config.enabled:
        return False
    _, zone = _resolve_zone(config.timezone)
    local_hour = _to_utc(now).astimezone(zone).hour
    if config.start_hour < config.end_hour:
        return config.start_hour <= local_hour < config.end_hour
    # Window crosses midnight (e.g. 22:00 -> 08:00).
    return local_hour >= config.start_hour or local_hour < config.end_hour


def quiet_hours_end_after(
    config: QuietHoursConfig,
    now: datetime | None = None,
) -> datetime | None:
    """Return the UTC timestamp when the active quiet window ends, or None if inactive."""
    if not is_in_quiet_hours(config, now):
        return None
    _, zone = _resolve_zone(config.timezone)
    local_now = _to_utc(now).astimezone(zone)
    crosses_midnight = config.start_hour > config.end_hour
    day = local_now.date()
    if crosses_midnight and local_now.hour >= config.start_hour:
        day += timedelta(days=1)
    return datetime.combine(day, time(hour=config.end_hour), tzinfo=zone).astimezone(UTC)


def next_quiet_hours_start(
    config: QuietHoursConfig,
    now: datetime | None = None,
) -> datetime | None:
    """Return the next UTC timestamp when quiet hours begin (when enabled & inactive)."""
    if not config.enabled:
        return None
    _, zone = _resolve_zone(config.timezone)
    local_now = _to_utc(now).astimezone(zone)
    candidate = datetime.combine(local_now.date(), time(hour=config.start_hour), tzinfo=zone)
    if candidate <= local_now:
        candidate += timedelta(days=1)
    return candidate.astimezone(UTC)


def quiet_hours_duration(start_hour: int, end_hour: int) -> int:
    """Return the length of the quiet window in whole hours."""
    return (end_hour - start_hour + 24) % 24


def build_quiet_hours_status(
    config: QuietHoursConfig,
    now: datetime | None = None,
) -> QuietHoursStatus:
    """Compute a complete UI-friendly status snapshot for the given config."""
    tz_name, zone = _resolve_zone(config.timezone)
    utc_now = _to_utc(now)
    local_now = utc_now.astimezone(zone)
    active = is_in_quiet_hours(config, utc_now)
    ends_at = quiet_hours_end_after(config, utc_now) if active else None
    next_change_at = (
        ends_at if active else (next_quiet_hours_start(config, utc_now) if config.enabled else None)
    )
    return QuietHoursStatus(
        active=active,
        timezone=tz_name,
        local_time=local_now.strftime("%H:%M"),
        ends_at=ends_at,
        next_change_at=next_change_at,
        duration_hours=quiet_hours_duration(config.start_hour, config.end_hour),
    )


def config_from_preference(row: UserNotificationPreference | None) -> QuietHoursConfig:
    """Build a validated QuietHoursConfig from a DB preference row (or defaults)."""
    if row is None:
        return DEFAULT_QUIET_HOURS
    start_hour = getattr(row, "quiet_hours_start", DEFAULT_QUIET_HOURS_START)
    end_hour = getattr(row, "quiet_hours_end", DEFAULT_QUIET_HOURS_END)
    if start_hour == end_hour or not (0 <= start_hour <= 23 and 0 <= end_hour <= 23):
        start_hour = DEFAULT_QUIET_HOURS_START
        end_hour = DEFAULT_QUIET_HOURS_END
    return QuietHoursConfig(
        enabled=bool(getattr(row, "quiet_hours_enabled", DEFAULT_QUIET_HOURS_ENABLED)),
        start_hour=int(start_hour),
        end_hour=int(end_hour),
        urgent_breakthrough=bool(
            getattr(
                row,
                "quiet_hours_urgent_breakthrough",
                DEFAULT_QUIET_HOURS_URGENT_BREAKTHROUGH,
            )
        ),
        timezone=str(getattr(row, "timezone", DEFAULT_QUIET_HOURS_TIMEZONE) or "UTC"),
    )


def get_user_quiet_hours(
    db: Session | None,
    *,
    tenant_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
) -> QuietHoursConfig:
    """Fetch a user's quiet hours config, falling back safely to defaults."""
    if db is None or tenant_id is None or user_id is None:
        return DEFAULT_QUIET_HOURS
    try:
        row = db.execute(
            select(UserNotificationPreference).where(
                UserNotificationPreference.tenant_id == tenant_id,
                UserNotificationPreference.user_id == user_id,
            )
        ).scalar_one_or_none()
        return config_from_preference(row)
    except Exception:  # noqa: BLE001 - worker gate must never break automation runs
        logger.debug("Quiet hours lookup fell back to defaults", exc_info=True)
        return DEFAULT_QUIET_HOURS


def should_suppress_for_quiet_hours(
    config: QuietHoursConfig,
    *,
    urgency: ProactiveUrgency = "routine",
    now: datetime | None = None,
) -> bool:
    """Return True if a proactive notification should be held during quiet hours."""
    if not is_in_quiet_hours(config, now):
        return False
    if urgency == "urgent" and config.urgent_breakthrough:
        return False
    return True
