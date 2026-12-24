"""Create the demo plant and a seeded historical dataset."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Line, Machine, Plant, ProductionOrder, SchemaMeta, Station
from app.plant import LINES, PLANT, SKUS
from app.simulator.engine import build_runtime, run_range
from app.timeutil import ensure_utc

SEED_META_KEY = "history_seed"


def plant_is_seeded(session: Session) -> bool:
    return session.query(Plant).count() > 0


def history_is_seeded(session: Session) -> bool:
    row = session.get(SchemaMeta, SEED_META_KEY)
    return row is not None


def create_topology(session: Session) -> Plant:
    plant = Plant(
        code=PLANT["code"],
        name=PLANT["name"],
        timezone=PLANT["timezone"],
        simulated=True,
    )
    session.add(plant)
    session.flush()
    for line_def in LINES:
        line = Line(
            plant_id=plant.id,
            code=line_def["code"],
            name=line_def["name"],
            process=line_def["process"],
            takt_seconds=line_def["takt_seconds"],
            ideal_cycle_seconds=line_def["ideal_cycle_seconds"],
            sequence=line_def["sequence"],
        )
        session.add(line)
        session.flush()
        for station_def in line_def["stations"]:
            station = Station(
                line_id=line.id,
                code=station_def["code"],
                name=station_def["name"],
                sequence=station_def["sequence"],
                ideal_cycle_seconds=station_def["ideal_cycle_seconds"],
                buffer_capacity=station_def["buffer_capacity"],
            )
            session.add(station)
            session.flush()
            session.add(
                Machine(
                    station_id=station.id,
                    code=f"{station.code}-M1",
                    name=f"{station.name} machine",
                    current_status="idle",
                )
            )
    session.flush()
    return plant


def create_orders(session: Session, start: datetime, end: datetime, seed: int) -> None:
    import random

    rng = random.Random(seed + 17)
    lines = session.query(Line).order_by(Line.sequence).all()
    cursor_start = ensure_utc(start)
    order_index = 1000
    while cursor_start < end:
        cursor_end = min(end, cursor_start + timedelta(hours=8))
        for line in lines:
            sku = SKUS[rng.randrange(len(SKUS))]
            order_index += 1
            session.add(
                ProductionOrder(
                    line_id=line.id,
                    order_number=f"WO-{order_index}",
                    sku=sku["sku"],
                    product_name=sku["name"],
                    quantity_planned=rng.randint(180, 320),
                    quantity_completed=0,
                    status="in_process" if cursor_end >= end else "complete",
                    planned_start=cursor_start,
                    planned_end=cursor_end,
                    actual_start=cursor_start,
                    actual_end=None if cursor_end >= end else cursor_end,
                )
            )
        cursor_start = cursor_end
    session.flush()
    # Leave the latest order on each line in process.
    for line in lines:
        latest = (
            session.query(ProductionOrder)
            .filter(ProductionOrder.line_id == line.id)
            .order_by(ProductionOrder.planned_start.desc())
            .first()
        )
        if latest:
            latest.status = "in_process"
            latest.actual_end = None
    session.flush()


def seed_history(
    session: Session,
    *,
    seed: int | None = None,
    end: datetime | None = None,
    days: int | None = None,
    step_seconds: float = 30.0,
) -> dict:
    settings = get_settings()
    seed = settings.simulator_seed if seed is None else seed
    days = settings.history_days if days is None else days
    end = ensure_utc(end or datetime.now(timezone.utc)).replace(microsecond=0)
    start = end - timedelta(days=days)

    if not plant_is_seeded(session):
        create_topology(session)
    if history_is_seeded(session):
        meta = session.get(SchemaMeta, SEED_META_KEY)
        return {"already_seeded": True, "meta": meta.value if meta else None}

    create_orders(session, start, end, seed)
    state = build_runtime(session, seed)
    run_range(session, state, start, end, step_seconds=step_seconds)
    session.add(
        SchemaMeta(
            key=SEED_META_KEY,
            value=f"seed={seed};start={start.isoformat()};end={end.isoformat()};step={step_seconds}",
        )
    )
    session.add(SchemaMeta(key="history_end", value=end.isoformat()))
    session.commit()
    return {
        "already_seeded": False,
        "seed": seed,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "cycles": state.cycles_written,
        "defects": state.defects_written,
    }
