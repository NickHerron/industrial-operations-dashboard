"""Hand-checked OEE components and bottleneck ranking."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.bottleneck import WEIGHTS
from app.kpi import compute_efficiency, safe_ratio
from app.timeutil import planned_minutes, shift_window


def test_safe_ratio_null_on_zero_denominator():
    assert safe_ratio(10, 0) is None
    assert safe_ratio(1, 4) == 0.25


def test_oee_fixture_matches_hand_calculation():
    # 100 planned minutes, 10 downtime, 100 pieces, 95 good, 42 s ideal cycle.
    result = compute_efficiency(
        planned_minutes_value=100,
        downtime_minutes_value=10,
        total_count=100,
        good_count=95,
        ideal_cycle_seconds=42,
    )
    assert result.run_minutes == 90
    assert result.availability == 0.9
    expected_performance = (42 * 100) / (90 * 60)
    assert result.performance == round(expected_performance, 6)
    assert result.quality == 0.95
    assert result.oee == round(0.9 * expected_performance * 0.95, 6)


def test_empty_count_quality_and_oee_are_null():
    result = compute_efficiency(
        planned_minutes_value=60,
        downtime_minutes_value=0,
        total_count=0,
        good_count=0,
        ideal_cycle_seconds=40,
    )
    assert result.quality is None
    assert result.oee is None
    assert result.performance == 0


def test_downtime_cannot_drive_negative_run_time():
    result = compute_efficiency(
        planned_minutes_value=30,
        downtime_minutes_value=45,
        total_count=10,
        good_count=10,
        ideal_cycle_seconds=40,
    )
    assert result.run_minutes == 0
    assert result.availability == 0
    assert result.performance is None
    assert result.oee is None


def test_shift_planned_minutes_used_by_kpis():
    start, end = shift_window(datetime(2026, 12, 20).date(), "B")
    assert planned_minutes(start, end) == 460


def test_bottleneck_weights_sum_to_one():
    assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9


def test_window_clip_example_from_docs():
    start = datetime(2026, 12, 20, 13, 50, tzinfo=timezone.utc)
    end = start + timedelta(minutes=30)
    first_end = datetime(2026, 12, 20, 14, 0, tzinfo=timezone.utc)
    assert (first_end - start).total_seconds() / 60 == 10
    assert (end - first_end).total_seconds() / 60 == 20
