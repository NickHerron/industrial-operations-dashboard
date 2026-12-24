"""UTC storage helpers and plant-local shift windows."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.domain import PLANT_TIMEZONE, SHIFT_BREAK_MINUTES, SHIFTS

UTC = timezone.utc


def plant_tz(name: str = PLANT_TIMEZONE) -> ZoneInfo:
    return ZoneInfo(name)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def to_plant(value: datetime, tz_name: str = PLANT_TIMEZONE) -> datetime:
    return ensure_utc(value).astimezone(plant_tz(tz_name))


def parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def shift_window(shift_date: date, shift_code: str, tz_name: str = PLANT_TIMEZONE) -> tuple[datetime, datetime]:
    """Return UTC [start, end) for a named shift on the date the shift started."""
    spec = next(item for item in SHIFTS if item["code"] == shift_code)
    tz = plant_tz(tz_name)
    start_local = datetime.combine(shift_date, parse_hhmm(spec["start"]), tzinfo=tz)
    end_local = datetime.combine(shift_date, parse_hhmm(spec["end"]), tzinfo=tz)
    if end_local <= start_local:
        end_local += timedelta(days=1)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def shift_at(moment: datetime, tz_name: str = PLANT_TIMEZONE) -> tuple[date, str]:
    local = to_plant(moment, tz_name)
    clock = local.timetz().replace(tzinfo=None)
    if time(6, 0) <= clock < time(14, 0):
        return local.date(), "A"
    if time(14, 0) <= clock < time(22, 0):
        return local.date(), "B"
    if clock >= time(22, 0):
        return local.date(), "C"
    return local.date() - timedelta(days=1), "C"


def break_window(shift_date: date, shift_code: str, tz_name: str = PLANT_TIMEZONE) -> tuple[datetime, datetime]:
    start, end = shift_window(shift_date, shift_code, tz_name)
    mid = start + (end - start) / 2
    half = timedelta(minutes=SHIFT_BREAK_MINUTES / 2)
    return mid - half, mid + half


def planned_minutes(start: datetime, end: datetime, tz_name: str = PLANT_TIMEZONE) -> float:
    """Scheduled production minutes in [start, end), excluding documented shift breaks.

    Time outside the three shifts still counts as planned in this demo because
    the plant runs a continuous 3-shift calendar. Breaks are the only planned
    exclusion.
    """
    start = ensure_utc(start)
    end = ensure_utc(end)
    if end <= start:
        return 0.0
    total = (end - start).total_seconds() / 60.0
    # Walk each local date that the window touches, including the previous
    # night shift that may still be open after midnight.
    local_start = to_plant(start, tz_name).date() - timedelta(days=1)
    local_end = to_plant(end, tz_name).date() + timedelta(days=1)
    day = local_start
    excluded = 0.0
    while day <= local_end:
        for spec in SHIFTS:
            b0, b1 = break_window(day, spec["code"], tz_name)
            overlap_start = max(start, b0)
            overlap_end = min(end, b1)
            if overlap_end > overlap_start:
                excluded += (overlap_end - overlap_start).total_seconds() / 60.0
        day += timedelta(days=1)
    return max(0.0, total - excluded)


def iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    return ensure_utc(value).isoformat().replace("+00:00", "Z")
