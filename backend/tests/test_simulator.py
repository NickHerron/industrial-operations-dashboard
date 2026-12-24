"""Seeded generator reproducibility and event integrity."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.db import drop_schema, get_session_factory, init_schema, reset_engine
from app.domain import MACHINE_STATUSES
from app.models import Defect, Machine, MachineStateInterval, ProductionCycle, QueueSample
from app.simulator.seed import seed_history
from app.timeutil import planned_minutes, shift_at, shift_window


@pytest.fixture()
def db(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'sim.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    reset_engine()
    init_schema()
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
        drop_schema()
        reset_engine()


def test_shift_window_night_crosses_midnight():
    start, end = shift_window(datetime(2026, 12, 20).date(), "C")
    assert (end - start) == timedelta(hours=8)
    local_end_hour = end.astimezone(timezone.utc)
    assert local_end_hour > start


def test_shift_at_night_uses_start_date():
    # 03:00 America/Chicago on 21 Dec is still shift C that started 20 Dec.
    moment = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)  # 03:00 CST
    shift_date, code = shift_at(moment)
    assert code == "C"
    assert str(shift_date) == "2026-12-20"


def test_planned_minutes_excludes_break():
    start, end = shift_window(datetime(2026, 12, 20).date(), "A")
    minutes = planned_minutes(start, end)
    assert minutes == 8 * 60 - 20


def _seed(session, seed: int):
    end = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)
    return seed_history(session, seed=seed, end=end, days=1, step_seconds=30.0)


def test_same_seed_same_cycle_count(tmp_path, monkeypatch):
    counts = []
    for name in ("a", "b"):
        url = f"sqlite:///{tmp_path / f'{name}.db'}"
        monkeypatch.setenv("DATABASE_URL", url)
        reset_engine()
        init_schema()
        session = get_session_factory()()
        result = _seed(session, 20261223)
        counts.append((result["cycles"], result["defects"], session.query(ProductionCycle).count()))
        session.close()
        drop_schema()
        reset_engine()
    assert counts[0] == counts[1]
    assert counts[0][0] > 0


def test_history_integrity(db):
    result = _seed(db, 99)
    assert result["cycles"] == db.query(ProductionCycle).count()
    assert db.query(Defect).count() == result["defects"]
    assert db.query(QueueSample).count() > 0
    statuses = {row.current_status for row in db.query(Machine).all()}
    assert statuses.issubset(set(MACHINE_STATUSES))

    for machine in db.query(Machine).all():
        intervals = (
            db.query(MachineStateInterval)
            .filter(MachineStateInterval.machine_id == machine.id)
            .order_by(MachineStateInterval.started_at)
            .all()
        )
        assert intervals
        for prev, current in zip(intervals, intervals[1:]):
            assert prev.ended_at is not None
            assert prev.ended_at <= current.started_at
        assert intervals[-1].ended_at is None
