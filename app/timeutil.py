"""Timezone helpers: store UTC, display Europe/Berlin."""

from datetime import date, datetime, time, timezone
from datetime import timedelta
from zoneinfo import ZoneInfo

DISPLAY_TZ = ZoneInfo("Europe/Berlin")


def to_local(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(DISPLAY_TZ)


def local_date(value: datetime | None) -> str:
    local = to_local(value)
    return local.strftime("%d.%m.%Y") if local else ""


def local_time(value: datetime | None) -> str:
    local = to_local(value)
    return local.strftime("%H:%M") if local else ""


def local_datetime(value: datetime | None) -> str:
    local = to_local(value)
    return local.strftime("%d.%m.%Y %H:%M") if local else ""


def today_local() -> date:
    return datetime.now(DISPLAY_TZ).date()


def local_day_start_utc(day: date) -> datetime:
    """UTC instant at which ``day`` starts in Berlin (DST-safe)."""
    return datetime.combine(day, time.min, tzinfo=DISPLAY_TZ).astimezone(timezone.utc)


def local_day_end_utc(day: date) -> datetime:
    """UTC instant at which ``day`` ends (= next day starts) in Berlin."""
    return local_day_start_utc(day + timedelta(days=1))
