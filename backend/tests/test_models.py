"""Domain model constraints and schema bootstrap."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.db import drop_schema, get_engine, get_session_factory, init_schema, reset_engine
from app.domain import MachineStatus
from app.models import (
    AndonEvent,
    Defect,
    Line,
    Machine,
    MachineStateInterval,
    Plant,
    ProductionCycle,
    ProductionOrder,
    QueueSample,
    Station,
)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'model.db'}"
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


def _plant_graph(session):
    plant = Plant(code="RCVW", name="Redcedar Valve Works", timezone="America/Chicago", simulated=True)
    session.add(plant)
    session.flush()
    line = Line(
        plant_id=plant.id,
        code="MC-1",
        name="Body machining",
        process="Machining",
        takt_seconds=48.0,
        ideal_cycle_seconds=42.0,
        sequence=1,
    )
    session.add(line)
    session.flush()
    station = Station(
        line_id=line.id,
        code="MC-1-TRN",
        name="Turning",
        sequence=1,
        ideal_cycle_seconds=42.0,
        buffer_capacity=8,
    )
    session.add(station)
    session.flush()
    machine = Machine(station_id=station.id, code="MC-1-TRN-M1", name="Turning lathe", current_status="idle")
    session.add(machine)
    session.flush()
    return plant, line, station, machine


def test_schema_creates_all_tables(db):
    names = set(inspect(get_engine()).get_table_names())
    expected = {
        "plants",
        "lines",
        "stations",
        "machines",
        "production_orders",
        "machine_state_intervals",
        "production_cycles",
        "defects",
        "queue_samples",
        "andon_events",
        "schema_meta",
    }
    assert expected.issubset(names)


def test_machine_status_vocabulary(db):
    _, _, _, machine = _plant_graph(db)
    for status in MachineStatus:
        machine.current_status = status.value
        db.flush()
    machine.current_status = "exploded"
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_interval_must_end_after_start(db):
    _, _, _, machine = _plant_graph(db)
    start = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    db.add(
        MachineStateInterval(
            machine_id=machine.id,
            status="down",
            reason_code="BRK-MECH",
            started_at=start,
            ended_at=start,
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_order_cycle_defect_queue_andon_round_trip(db):
    plant, line, station, machine = _plant_graph(db)
    start = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    order = ProductionOrder(
        line_id=line.id,
        order_number="WO-1001",
        sku="BV-200-CS",
        product_name="2 in carbon steel ball valve",
        quantity_planned=120,
        quantity_completed=0,
        status="in_process",
        planned_start=start,
        planned_end=start + timedelta(hours=8),
        actual_start=start,
    )
    db.add(order)
    db.flush()
    cycle = ProductionCycle(
        line_id=line.id,
        station_id=station.id,
        machine_id=machine.id,
        order_id=order.id,
        completed_at=start + timedelta(minutes=3),
        cycle_seconds=41.5,
        is_good=False,
    )
    db.add(cycle)
    db.flush()
    db.add(
        Defect(
            line_id=line.id,
            station_id=station.id,
            machine_id=machine.id,
            cycle_id=cycle.id,
            order_id=order.id,
            defect_code="DIM-OD",
            detected_at=cycle.completed_at,
            quantity=1,
            disposition="scrap",
        )
    )
    db.add(QueueSample(station_id=station.id, sampled_at=start, queue_length=3))
    db.add(
        AndonEvent(
            line_id=line.id,
            station_id=station.id,
            machine_id=machine.id,
            kind="quality_hold",
            severity="quality",
            reason_code="QUAL-HOLD",
            message="OD reject at turning",
            raised_at=cycle.completed_at,
        )
    )
    db.commit()
    assert db.query(ProductionOrder).count() == 1
    assert db.query(Defect).count() == 1
    assert db.query(QueueSample).one().queue_length == 3
    assert db.query(AndonEvent).one().kind == "quality_hold"
    assert plant.simulated is True
