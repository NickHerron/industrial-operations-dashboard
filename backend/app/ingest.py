"""Write simulated plant events into the operational store."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import (
    AndonEvent,
    Defect,
    Machine,
    MachineStateInterval,
    ProductionCycle,
    QueueSample,
)
from app.timeutil import ensure_utc


def close_open_interval(session: Session, machine: Machine, ended_at: datetime) -> None:
    ended_at = ensure_utc(ended_at)
    open_rows = (
        session.query(MachineStateInterval)
        .filter(
            MachineStateInterval.machine_id == machine.id,
            MachineStateInterval.ended_at.is_(None),
        )
        .all()
    )
    for open_row in open_rows:
        started_at = ensure_utc(open_row.started_at)
        close_at = ended_at
        if close_at <= started_at:
            # Keep a minimum positive duration so the check constraint holds.
            close_at = started_at + timedelta(milliseconds=1)
        open_row.ended_at = close_at


def set_machine_status(
    session: Session,
    machine: Machine,
    status: str,
    at: datetime,
    reason_code: str | None = None,
    order_id: int | None = None,
) -> MachineStateInterval | None:
    at = ensure_utc(at)
    if machine.current_status == status and machine.current_reason_code == reason_code:
        return None
    close_open_interval(session, machine, at)
    machine.current_status = status
    machine.current_reason_code = reason_code
    machine.status_changed_at = at
    interval = MachineStateInterval(
        machine_id=machine.id,
        status=status,
        reason_code=reason_code,
        started_at=at,
        ended_at=None,
        order_id=order_id,
    )
    session.add(interval)
    return interval


def record_cycle(
    session: Session,
    *,
    line_id: int,
    station_id: int,
    machine_id: int,
    order_id: int | None,
    completed_at: datetime,
    cycle_seconds: float,
    is_good: bool,
) -> ProductionCycle:
    cycle = ProductionCycle(
        line_id=line_id,
        station_id=station_id,
        machine_id=machine_id,
        order_id=order_id,
        completed_at=ensure_utc(completed_at),
        cycle_seconds=cycle_seconds,
        is_good=is_good,
    )
    session.add(cycle)
    return cycle


def record_defect(
    session: Session,
    *,
    line_id: int,
    station_id: int,
    machine_id: int,
    cycle_id: int | None,
    order_id: int | None,
    defect_code: str,
    detected_at: datetime,
    disposition: str = "scrap",
) -> Defect:
    defect = Defect(
        line_id=line_id,
        station_id=station_id,
        machine_id=machine_id,
        cycle_id=cycle_id,
        order_id=order_id,
        defect_code=defect_code,
        detected_at=ensure_utc(detected_at),
        quantity=1,
        disposition=disposition,
    )
    session.add(defect)
    return defect


def record_queue(session: Session, station_id: int, sampled_at: datetime, queue_length: int) -> QueueSample:
    sample = QueueSample(
        station_id=station_id,
        sampled_at=ensure_utc(sampled_at),
        queue_length=max(0, queue_length),
    )
    session.add(sample)
    return sample


def raise_andon(
    session: Session,
    *,
    line_id: int,
    station_id: int | None,
    machine_id: int | None,
    kind: str,
    severity: str,
    reason_code: str | None,
    message: str,
    raised_at: datetime,
) -> AndonEvent:
    event = AndonEvent(
        line_id=line_id,
        station_id=station_id,
        machine_id=machine_id,
        kind=kind,
        severity=severity,
        reason_code=reason_code,
        message=message,
        raised_at=ensure_utc(raised_at),
        cleared_at=None,
    )
    session.add(event)
    return event


def clear_open_andon(
    session: Session,
    machine_id: int,
    cleared_at: datetime,
    kinds: tuple[str, ...] | None = None,
) -> None:
    query = session.query(AndonEvent).filter(
        AndonEvent.machine_id == machine_id,
        AndonEvent.cleared_at.is_(None),
    )
    if kinds:
        query = query.filter(AndonEvent.kind.in_(kinds))
    for row in query.all():
        row.cleared_at = ensure_utc(cleared_at)


def clear_expired_quality_holds(session: Session, now: datetime, max_age_minutes: int = 15) -> None:
    cutoff = ensure_utc(now) - timedelta(minutes=max_age_minutes)
    rows = (
        session.query(AndonEvent)
        .filter(
            AndonEvent.kind == "quality_hold",
            AndonEvent.cleared_at.is_(None),
            AndonEvent.raised_at <= cutoff,
        )
        .all()
    )
    for row in rows:
        row.cleared_at = ensure_utc(now)
