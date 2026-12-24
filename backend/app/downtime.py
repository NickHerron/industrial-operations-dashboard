"""Downtime clipping and union.

A stop that spans two report windows must contribute only the overlap to each
window. Overlapping downtime rows on the same machine are unioned so the same
minutes are never counted twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.domain import DOWNTIME_STATUSES
from app.timeutil import ensure_utc


@dataclass(frozen=True)
class Interval:
    start: datetime
    end: datetime
    status: str | None = None
    reason_code: str | None = None
    machine_id: int | None = None

    @property
    def seconds(self) -> float:
        return max(0.0, (self.end - self.start).total_seconds())


def clip_interval(
    start: datetime,
    end: datetime | None,
    window_start: datetime,
    window_end: datetime,
    *,
    now: datetime | None = None,
) -> tuple[datetime, datetime] | None:
    start = ensure_utc(start)
    window_start = ensure_utc(window_start)
    window_end = ensure_utc(window_end)
    effective_end = ensure_utc(end) if end is not None else ensure_utc(now or window_end)
    clipped_start = max(start, window_start)
    clipped_end = min(effective_end, window_end)
    if clipped_end <= clipped_start:
        return None
    return clipped_start, clipped_end


def merge_intervals(intervals: list[Interval]) -> list[Interval]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda item: (item.start, item.end))
    merged: list[Interval] = [ordered[0]]
    for current in ordered[1:]:
        last = merged[-1]
        if current.start <= last.end:
            merged[-1] = Interval(
                start=last.start,
                end=max(last.end, current.end),
                status=last.status,
                reason_code=last.reason_code,
                machine_id=last.machine_id,
            )
        else:
            merged.append(current)
    return merged


def union_seconds(intervals: list[Interval]) -> float:
    return sum(item.seconds for item in merge_intervals(intervals))


def clip_downtime_rows(
    rows: list,
    window_start: datetime,
    window_end: datetime,
    *,
    now: datetime | None = None,
    statuses: frozenset[str] | None = None,
) -> list[Interval]:
    allowed = statuses or frozenset(status.value for status in DOWNTIME_STATUSES)
    clipped: list[Interval] = []
    for row in rows:
        status = row.status if hasattr(row, "status") else row["status"]
        if status not in allowed:
            continue
        started = row.started_at if hasattr(row, "started_at") else row["started_at"]
        ended = row.ended_at if hasattr(row, "ended_at") else row["ended_at"]
        window = clip_interval(started, ended, window_start, window_end, now=now)
        if window is None:
            continue
        clipped.append(
            Interval(
                start=window[0],
                end=window[1],
                status=status,
                reason_code=row.reason_code if hasattr(row, "reason_code") else row.get("reason_code"),
                machine_id=row.machine_id if hasattr(row, "machine_id") else row.get("machine_id"),
            )
        )
    return clipped


def downtime_seconds_by_machine(
    rows: list,
    window_start: datetime,
    window_end: datetime,
    *,
    now: datetime | None = None,
) -> dict[int, float]:
    grouped: dict[int, list[Interval]] = {}
    for item in clip_downtime_rows(rows, window_start, window_end, now=now):
        if item.machine_id is None:
            continue
        grouped.setdefault(item.machine_id, []).append(item)
    return {machine_id: union_seconds(items) for machine_id, items in grouped.items()}


def split_across_buckets(
    interval: Interval,
    bucket_starts: list[datetime],
    bucket_size: timedelta,
) -> list[tuple[datetime, float]]:
    """Return clipped seconds of one interval in each bucket. Sum equals interval seconds."""
    parts: list[tuple[datetime, float]] = []
    for bucket_start in bucket_starts:
        bucket_end = bucket_start + bucket_size
        window = clip_interval(interval.start, interval.end, bucket_start, bucket_end)
        seconds = 0.0 if window is None else (window[1] - window[0]).total_seconds()
        parts.append((bucket_start, seconds))
    return parts
