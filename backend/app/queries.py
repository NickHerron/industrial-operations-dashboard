"""Read models for current state, history, downtime, and quality."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.domain import DEFECT_CODES, REASON_CODES
from app.downtime import clip_downtime_rows, downtime_seconds_by_machine, union_seconds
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
from app.timeutil import ensure_utc, iso_utc, shift_at, to_plant


def parse_range(start: datetime | None, end: datetime | None, default_hours: int = 8) -> tuple[datetime, datetime]:
    end_utc = ensure_utc(end) if end else datetime.now(timezone.utc)
    start_utc = ensure_utc(start) if start else end_utc - timedelta(hours=default_hours)
    if start_utc >= end_utc:
        raise ValueError("start must be before end")
    return start_utc, end_utc


def get_plant(session: Session) -> Plant | None:
    return session.query(Plant).order_by(Plant.id).first()


def plant_tree(session: Session) -> dict:
    plant = get_plant(session)
    if plant is None:
        return {"plant": None, "lines": []}
    lines = session.query(Line).filter(Line.plant_id == plant.id).order_by(Line.sequence).all()
    payload_lines = []
    for line in lines:
        stations = session.query(Station).filter(Station.line_id == line.id).order_by(Station.sequence).all()
        station_payload = []
        for station in stations:
            machines = session.query(Machine).filter(Machine.station_id == station.id).all()
            station_payload.append(
                {
                    "id": station.id,
                    "code": station.code,
                    "name": station.name,
                    "sequence": station.sequence,
                    "ideal_cycle_seconds": station.ideal_cycle_seconds,
                    "buffer_capacity": station.buffer_capacity,
                    "machines": [
                        {
                            "id": machine.id,
                            "code": machine.code,
                            "name": machine.name,
                            "status": machine.current_status,
                            "reason_code": machine.current_reason_code,
                            "reason": REASON_CODES.get(machine.current_reason_code or "", None),
                            "status_changed_at": iso_utc(machine.status_changed_at),
                        }
                        for machine in machines
                    ],
                }
            )
        payload_lines.append(
            {
                "id": line.id,
                "code": line.code,
                "name": line.name,
                "process": line.process,
                "takt_seconds": line.takt_seconds,
                "ideal_cycle_seconds": line.ideal_cycle_seconds,
                "stations": station_payload,
            }
        )
    return {
        "plant": {
            "id": plant.id,
            "code": plant.code,
            "name": plant.name,
            "timezone": plant.timezone,
            "simulated": plant.simulated,
        },
        "lines": payload_lines,
    }


def current_state(session: Session, now: datetime) -> dict:
    now = ensure_utc(now)
    tree = plant_tree(session)
    shift_date, shift_code = shift_at(now)
    open_andon = (
        session.query(AndonEvent)
        .filter(AndonEvent.cleared_at.is_(None))
        .order_by(AndonEvent.raised_at.desc())
        .all()
    )
    orders = (
        session.query(ProductionOrder)
        .filter(ProductionOrder.status.in_(("released", "in_process", "held")))
        .all()
    )
    latest_queues = {}
    for station in session.query(Station).all():
        sample = (
            session.query(QueueSample)
            .filter(QueueSample.station_id == station.id)
            .order_by(QueueSample.sampled_at.desc())
            .first()
        )
        latest_queues[station.id] = sample.queue_length if sample else 0

    for line in tree["lines"]:
        for station in line["stations"]:
            station["queue_length"] = latest_queues.get(station["id"], 0)

    return {
        "as_of": iso_utc(now),
        "plant_local": to_plant(now).isoformat(),
        "shift": {"date": str(shift_date), "code": shift_code},
        "simulated": True,
        **tree,
        "open_andon": [_andon_payload(row) for row in open_andon],
        "orders": [
            {
                "id": order.id,
                "line_id": order.line_id,
                "order_number": order.order_number,
                "sku": order.sku,
                "product_name": order.product_name,
                "quantity_planned": order.quantity_planned,
                "quantity_completed": order.quantity_completed,
                "status": order.status,
            }
            for order in orders
        ],
    }


def _andon_payload(row: AndonEvent) -> dict:
    return {
        "id": row.id,
        "line_id": row.line_id,
        "station_id": row.station_id,
        "machine_id": row.machine_id,
        "kind": row.kind,
        "severity": row.severity,
        "reason_code": row.reason_code,
        "reason": REASON_CODES.get(row.reason_code or "", None),
        "message": row.message,
        "raised_at": iso_utc(row.raised_at),
        "cleared_at": iso_utc(row.cleared_at),
    }


def require_line(session: Session, line_id: int) -> Line:
    line = session.get(Line, line_id)
    if line is None:
        raise KeyError(f"line {line_id} not found")
    return line


def require_station(session: Session, station_id: int) -> Station:
    station = session.get(Station, station_id)
    if station is None:
        raise KeyError(f"station {station_id} not found")
    return station


def output_history(
    session: Session,
    start: datetime,
    end: datetime,
    *,
    line_id: int | None = None,
    station_id: int | None = None,
    bucket_minutes: int = 60,
) -> dict:
    start, end = parse_range(start, end)
    if bucket_minutes < 5 or bucket_minutes > 24 * 60:
        raise ValueError("bucket_minutes must be between 5 and 1440")
    if line_id is not None:
        require_line(session, line_id)
    if station_id is not None:
        require_station(session, station_id)

    query = session.query(ProductionCycle).filter(
        ProductionCycle.completed_at >= start,
        ProductionCycle.completed_at < end,
    )
    if line_id is not None:
        query = query.filter(ProductionCycle.line_id == line_id)
    if station_id is not None:
        query = query.filter(ProductionCycle.station_id == station_id)
    cycles = query.all()

    bucket = timedelta(minutes=bucket_minutes)
    buckets: dict[datetime, dict[str, int]] = {}
    cursor = start
    while cursor < end:
        buckets[cursor] = {"total": 0, "good": 0, "scrap": 0}
        cursor += bucket

    by_station: dict[int, dict[str, int]] = {}
    by_line: dict[int, dict[str, int]] = {}
    for cycle in cycles:
        offset = int((ensure_utc(cycle.completed_at) - start).total_seconds() // bucket.total_seconds())
        bucket_start = start + offset * bucket
        if bucket_start not in buckets:
            buckets[bucket_start] = {"total": 0, "good": 0, "scrap": 0}
        buckets[bucket_start]["total"] += 1
        if cycle.is_good:
            buckets[bucket_start]["good"] += 1
        else:
            buckets[bucket_start]["scrap"] += 1
        station_counts = by_station.setdefault(cycle.station_id, {"total": 0, "good": 0})
        station_counts["total"] += 1
        station_counts["good"] += 1 if cycle.is_good else 0
        line_counts = by_line.setdefault(cycle.line_id, {"total": 0, "good": 0})
        line_counts["total"] += 1
        line_counts["good"] += 1 if cycle.is_good else 0

    stations = {row.id: row for row in session.query(Station).all()}
    lines = {row.id: row for row in session.query(Line).all()}
    return {
        "start": iso_utc(start),
        "end": iso_utc(end),
        "bucket_minutes": bucket_minutes,
        "units": "pieces",
        "total": len(cycles),
        "good": sum(1 for cycle in cycles if cycle.is_good),
        "series": [
            {
                "bucket_start": iso_utc(bucket_start),
                "total": counts["total"],
                "good": counts["good"],
                "scrap": counts["scrap"],
            }
            for bucket_start, counts in sorted(buckets.items())
        ],
        "by_line": [
            {
                "line_id": line_id_,
                "line_code": lines[line_id_].code,
                "total": counts["total"],
                "good": counts["good"],
            }
            for line_id_, counts in sorted(by_line.items())
        ],
        "by_station": [
            {
                "station_id": station_id_,
                "station_code": stations[station_id_].code,
                "line_id": stations[station_id_].line_id,
                "total": counts["total"],
                "good": counts["good"],
            }
            for station_id_, counts in sorted(by_station.items())
        ],
    }


def downtime_report(
    session: Session,
    start: datetime,
    end: datetime,
    *,
    line_id: int | None = None,
    station_id: int | None = None,
    now: datetime | None = None,
) -> dict:
    start, end = parse_range(start, end)
    now = ensure_utc(now or end)
    machines_query = session.query(Machine).join(Station)
    if station_id is not None:
        require_station(session, station_id)
        machines_query = machines_query.filter(Machine.station_id == station_id)
    if line_id is not None:
        require_line(session, line_id)
        machines_query = machines_query.filter(Station.line_id == line_id)
    machines = machines_query.all()
    machine_ids = [machine.id for machine in machines]
    if not machine_ids:
        return {
            "start": iso_utc(start),
            "end": iso_utc(end),
            "total_downtime_minutes": 0.0,
            "by_reason": [],
            "by_machine": [],
            "intervals": [],
            "note": "Downtime minutes are clipped to the window and unioned per machine.",
        }

    rows = (
        session.query(MachineStateInterval)
        .filter(
            MachineStateInterval.machine_id.in_(machine_ids),
            MachineStateInterval.started_at < end,
            (MachineStateInterval.ended_at.is_(None)) | (MachineStateInterval.ended_at > start),
        )
        .all()
    )
    seconds_by_machine = downtime_seconds_by_machine(rows, start, end, now=now)
    clipped = clip_downtime_rows(rows, start, end, now=now)

    reason_seconds: dict[str, float] = {}
    # Reason totals use clipped pieces, then we scale to the unioned machine
    # total only for the headline. Reason mix is reported from clipped pieces
    # after per-machine union would hide reason identity, so overlapping rows
    # of the same reason on one machine are unioned first.
    by_machine_reason: dict[tuple[int, str], list] = {}
    for item in clipped:
        key = (item.machine_id or 0, item.reason_code or "UNSPEC")
        by_machine_reason.setdefault(key, []).append(item)
    for (_machine_id, reason), items in by_machine_reason.items():
        reason_seconds[reason] = reason_seconds.get(reason, 0.0) + union_seconds(items)

    stations = {station.id: station for station in session.query(Station).all()}
    machine_map = {machine.id: machine for machine in machines}
    total_seconds = sum(seconds_by_machine.values())
    return {
        "start": iso_utc(start),
        "end": iso_utc(end),
        "units": "minutes",
        "total_downtime_minutes": round(total_seconds / 60.0, 3),
        "accounting": {
            "clip": "Each interval is clipped to [start, end).",
            "union": "Overlapping downtime on the same machine is merged before summing.",
            "open_intervals": "An open interval ends at min(now, window end).",
            "statuses": ["down", "changeover"],
            "excluded": ["blocked", "idle", "running"],
        },
        "by_reason": [
            {
                "reason_code": code,
                "reason": REASON_CODES.get(code, code),
                "minutes": round(seconds / 60.0, 3),
            }
            for code, seconds in sorted(reason_seconds.items(), key=lambda item: item[1], reverse=True)
        ],
        "by_machine": [
            {
                "machine_id": machine.id,
                "machine_code": machine.code,
                "station_id": machine.station_id,
                "station_code": stations[machine.station_id].code,
                "line_id": stations[machine.station_id].line_id,
                "minutes": round(seconds_by_machine.get(machine.id, 0.0) / 60.0, 3),
            }
            for machine in machines
        ],
        "intervals": [
            {
                "machine_id": item.machine_id,
                "machine_code": machine_map[item.machine_id].code if item.machine_id in machine_map else None,
                "status": item.status,
                "reason_code": item.reason_code,
                "reason": REASON_CODES.get(item.reason_code or "", None),
                "started_at": iso_utc(item.start),
                "ended_at": iso_utc(item.end),
                "minutes": round(item.seconds / 60.0, 3),
            }
            for item in clipped
        ],
    }


def quality_report(
    session: Session,
    start: datetime,
    end: datetime,
    *,
    line_id: int | None = None,
    station_id: int | None = None,
) -> dict:
    start, end = parse_range(start, end)
    if line_id is not None:
        require_line(session, line_id)
    if station_id is not None:
        require_station(session, station_id)

    cycle_query = session.query(ProductionCycle).filter(
        ProductionCycle.completed_at >= start,
        ProductionCycle.completed_at < end,
    )
    defect_query = session.query(Defect).filter(Defect.detected_at >= start, Defect.detected_at < end)
    if line_id is not None:
        cycle_query = cycle_query.filter(ProductionCycle.line_id == line_id)
        defect_query = defect_query.filter(Defect.line_id == line_id)
    if station_id is not None:
        cycle_query = cycle_query.filter(ProductionCycle.station_id == station_id)
        defect_query = defect_query.filter(Defect.station_id == station_id)

    total = cycle_query.count()
    good = cycle_query.filter(ProductionCycle.is_good.is_(True)).count()
    defects = defect_query.all()
    defect_qty = sum(item.quantity for item in defects)
    by_code: dict[str, int] = {}
    by_station: dict[int, int] = {}
    for item in defects:
        by_code[item.defect_code] = by_code.get(item.defect_code, 0) + item.quantity
        by_station[item.station_id] = by_station.get(item.station_id, 0) + item.quantity
    stations = {row.id: row for row in session.query(Station).all()}
    rate = (defect_qty / total) if total else None
    return {
        "start": iso_utc(start),
        "end": iso_utc(end),
        "units": {"counts": "pieces", "rate": "defects per piece"},
        "inspected": total,
        "good": good,
        "defect_count": defect_qty,
        "defect_rate": None if rate is None else round(rate, 6),
        "yield": None if total == 0 else round(good / total, 6),
        "by_code": [
            {
                "defect_code": code,
                "name": DEFECT_CODES.get(code, code),
                "count": count,
            }
            for code, count in sorted(by_code.items(), key=lambda item: item[1], reverse=True)
        ],
        "by_station": [
            {
                "station_id": station_id_,
                "station_code": stations[station_id_].code,
                "count": count,
            }
            for station_id_, count in sorted(by_station.items())
        ],
        "empty": total == 0 and defect_qty == 0,
    }


def andon_list(
    session: Session,
    start: datetime,
    end: datetime,
    *,
    line_id: int | None = None,
    open_only: bool = False,
) -> dict:
    start, end = parse_range(start, end)
    query = session.query(AndonEvent).filter(AndonEvent.raised_at >= start, AndonEvent.raised_at < end)
    if line_id is not None:
        require_line(session, line_id)
        query = query.filter(AndonEvent.line_id == line_id)
    if open_only:
        query = query.filter(AndonEvent.cleared_at.is_(None))
    rows = query.order_by(AndonEvent.raised_at.desc()).limit(200).all()
    return {"start": iso_utc(start), "end": iso_utc(end), "events": [_andon_payload(row) for row in rows]}


def station_events(
    session: Session,
    station_id: int,
    start: datetime,
    end: datetime,
) -> dict:
    station = require_station(session, station_id)
    start, end = parse_range(start, end)
    machine_ids = [machine.id for machine in session.query(Machine).filter(Machine.station_id == station_id)]
    intervals = (
        session.query(MachineStateInterval)
        .filter(
            MachineStateInterval.machine_id.in_(machine_ids),
            MachineStateInterval.started_at < end,
            (MachineStateInterval.ended_at.is_(None)) | (MachineStateInterval.ended_at > start),
        )
        .order_by(MachineStateInterval.started_at.desc())
        .all()
        if machine_ids
        else []
    )
    defects = (
        session.query(Defect)
        .filter(Defect.station_id == station_id, Defect.detected_at >= start, Defect.detected_at < end)
        .order_by(Defect.detected_at.desc())
        .limit(100)
        .all()
    )
    cycles = (
        session.query(func.count(ProductionCycle.id), func.sum(ProductionCycle.cycle_seconds))
        .filter(
            ProductionCycle.station_id == station_id,
            ProductionCycle.completed_at >= start,
            ProductionCycle.completed_at < end,
        )
        .one()
    )
    return {
        "station": {"id": station.id, "code": station.code, "name": station.name, "line_id": station.line_id},
        "start": iso_utc(start),
        "end": iso_utc(end),
        "cycle_count": int(cycles[0] or 0),
        "intervals": [
            {
                "machine_id": row.machine_id,
                "status": row.status,
                "reason_code": row.reason_code,
                "started_at": iso_utc(row.started_at),
                "ended_at": iso_utc(row.ended_at),
            }
            for row in intervals
        ],
        "defects": [
            {
                "id": row.id,
                "defect_code": row.defect_code,
                "name": DEFECT_CODES.get(row.defect_code, row.defect_code),
                "detected_at": iso_utc(row.detected_at),
                "disposition": row.disposition,
            }
            for row in defects
        ],
    }
