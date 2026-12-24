"""Downtime clipping, union, and bucket conservation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.downtime import Interval, clip_interval, merge_intervals, split_across_buckets, union_seconds


def ts(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 20, hour, minute, tzinfo=timezone.utc)


def test_clip_interval_to_window():
    clipped = clip_interval(ts(13, 50), ts(14, 20), ts(6), ts(14))
    assert clipped == (ts(13, 50), ts(14))


def test_open_interval_clips_to_now():
    clipped = clip_interval(ts(13, 0), None, ts(12), ts(15), now=ts(13, 30))
    assert clipped == (ts(13, 0), ts(13, 30))


def test_union_prevents_double_count():
    intervals = [
        Interval(ts(10), ts(11), machine_id=1),
        Interval(ts(10, 30), ts(11, 30), machine_id=1),
    ]
    assert union_seconds(intervals) == 90 * 60
    merged = merge_intervals(intervals)
    assert len(merged) == 1


def test_spanning_downtime_split_across_hours_sums_to_total():
    interval = Interval(ts(13, 50), ts(15, 10))
    buckets = [ts(13), ts(14), ts(15)]
    parts = split_across_buckets(interval, buckets, timedelta(hours=1))
    seconds = [item[1] for item in parts]
    assert seconds == [10 * 60, 60 * 60, 10 * 60]
    assert sum(seconds) == interval.seconds
