"""OEE-style efficiency calculations.

Every ratio documents its numerator and denominator. Empty denominators return
null rather than a fabricated zero or one.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.downtime import downtime_seconds_by_machine
from app.models import Line, Machine, MachineStateInterval, ProductionCycle, Station
from app.timeutil import ensure_utc, iso_utc, planned_minutes


FORMULAS = {
    "planned_production_time": {
        "name": "Planned production time",
        "formula": "window duration minus overlapping documented shift breaks",
        "unit": "minutes",
        "notes": "The demo plant runs three shifts. The 20-minute break in each shift is the only planned exclusion.",
    },
    "downtime": {
        "name": "Downtime",
        "formula": "union of down and changeover intervals after clipping to the window",
        "unit": "minutes",
        "notes": "Blocked and idle time are excluded so availability loss is not mixed with starvation or blockage.",
    },
    "run_time": {
        "name": "Run time",
        "formula": "max(0, planned production time - downtime)",
        "unit": "minutes",
    },
    "availability": {
        "name": "Availability",
        "formula": "run time / planned production time",
        "numerator": "run time",
        "denominator": "planned production time",
    },
    "performance": {
        "name": "Performance",
        "formula": "(ideal cycle time × total count) / run time",
        "numerator": "ideal cycle seconds × total pieces",
        "denominator": "run time seconds",
        "notes": "A value above 1 means the observed count beat the ideal cycle. It is not capped.",
    },
    "quality": {
        "name": "Quality",
        "formula": "good count / total count",
        "numerator": "good pieces",
        "denominator": "total pieces",
    },
    "oee": {
        "name": "OEE-style composite",
        "formula": "availability × performance × quality",
        "notes": "This is an OEE-style teaching composite, not a certified ISO 22400 report.",
    },
    "line_output": {
        "name": "Line output",
        "formula": "pieces completed at the last station on the line",
        "notes": "Station counts are not summed into line output. That would count the same valve once per station.",
    },
    "line_downtime": {
        "name": "Line downtime",
        "formula": "union of downtime intervals across the line's machines",
        "notes": "The line is unavailable when any station is down or in changeover.",
    },
}


@dataclass
class Efficiency:
    planned_minutes: float
    downtime_minutes: float
    run_minutes: float
    total_count: int
    good_count: int
    ideal_cycle_seconds: float
    availability: float | None
    performance: float | None
    quality: float | None
    oee: float | None

    def as_dict(self) -> dict:
        payload = asdict(self)
        payload["formulas"] = {
            "availability": FORMULAS["availability"]["formula"],
            "performance": FORMULAS["performance"]["formula"],
            "quality": FORMULAS["quality"]["formula"],
            "oee": FORMULAS["oee"]["formula"],
        }
        payload["denominators"] = {
            "availability": "planned production time",
            "performance": "run time",
            "quality": "total count",
        }
        return payload


def safe_ratio(numerator: float, denominator: float) -> float | None:
    if denominator <= 0:
        return None
    return numerator / denominator


def compute_efficiency(
    *,
    planned_minutes_value: float,
    downtime_minutes_value: float,
    total_count: int,
    good_count: int,
    ideal_cycle_seconds: float,
) -> Efficiency:
    run_minutes = max(0.0, planned_minutes_value - downtime_minutes_value)
    availability = safe_ratio(run_minutes, planned_minutes_value)
    performance = safe_ratio(ideal_cycle_seconds * total_count, run_minutes * 60.0)
    quality = safe_ratio(good_count, total_count)
    if availability is None or performance is None or quality is None:
        oee = None
    else:
        oee = availability * performance * quality
    return Efficiency(
        planned_minutes=round(planned_minutes_value, 4),
        downtime_minutes=round(downtime_minutes_value, 4),
        run_minutes=round(run_minutes, 4),
        total_count=total_count,
        good_count=good_count,
        ideal_cycle_seconds=ideal_cycle_seconds,
        availability=None if availability is None else round(availability, 6),
        performance=None if performance is None else round(performance, 6),
        quality=None if quality is None else round(quality, 6),
        oee=None if oee is None else round(oee, 6),
    )


def _machine_rows(session: Session, machine_ids: list[int], start: datetime, end: datetime) -> list[MachineStateInterval]:
    if not machine_ids:
        return []
    return (
        session.query(MachineStateInterval)
        .filter(
            MachineStateInterval.machine_id.in_(machine_ids),
            MachineStateInterval.started_at < end,
            (MachineStateInterval.ended_at.is_(None)) | (MachineStateInterval.ended_at > start),
        )
        .all()
    )


def station_kpis(session: Session, station: Station, start: datetime, end: datetime) -> dict:
    start = ensure_utc(start)
    end = ensure_utc(end)
    machines = session.query(Machine).filter(Machine.station_id == station.id).all()
    machine_ids = [machine.id for machine in machines]
    rows = _machine_rows(session, machine_ids, start, end)
    downtime_seconds = sum(downtime_seconds_by_machine(rows, start, end, now=end).values())
    cycles = (
        session.query(ProductionCycle)
        .filter(
            ProductionCycle.station_id == station.id,
            ProductionCycle.completed_at >= start,
            ProductionCycle.completed_at < end,
        )
        .all()
    )
    total = len(cycles)
    good = sum(1 for cycle in cycles if cycle.is_good)
    efficiency = compute_efficiency(
        planned_minutes_value=planned_minutes(start, end),
        downtime_minutes_value=downtime_seconds / 60.0,
        total_count=total,
        good_count=good,
        ideal_cycle_seconds=station.ideal_cycle_seconds,
    )
    return {
        "station_id": station.id,
        "station_code": station.code,
        "station_name": station.name,
        "line_id": station.line_id,
        "start": iso_utc(start),
        "end": iso_utc(end),
        **efficiency.as_dict(),
    }


def line_kpis(session: Session, line: Line, start: datetime, end: datetime) -> dict:
    start = ensure_utc(start)
    end = ensure_utc(end)
    stations = session.query(Station).filter(Station.line_id == line.id).order_by(Station.sequence).all()
    last = stations[-1]
    machines = (
        session.query(Machine)
        .join(Station)
        .filter(Station.line_id == line.id)
        .all()
    )
    rows = _machine_rows(session, [machine.id for machine in machines], start, end)
    # Union downtime across machines: treat the line as one resource.
    from app.downtime import clip_downtime_rows, union_seconds

    clipped = clip_downtime_rows(rows, start, end, now=end)
    downtime_seconds = union_seconds(clipped)
    cycles = (
        session.query(ProductionCycle)
        .filter(
            ProductionCycle.station_id == last.id,
            ProductionCycle.completed_at >= start,
            ProductionCycle.completed_at < end,
        )
        .all()
    )
    total = len(cycles)
    good = sum(1 for cycle in cycles if cycle.is_good)
    efficiency = compute_efficiency(
        planned_minutes_value=planned_minutes(start, end),
        downtime_minutes_value=downtime_seconds / 60.0,
        total_count=total,
        good_count=good,
        ideal_cycle_seconds=line.ideal_cycle_seconds,
    )
    station_payload = [station_kpis(session, station, start, end) for station in stations]
    return {
        "line_id": line.id,
        "line_code": line.code,
        "line_name": line.name,
        "output_station_code": last.code,
        "start": iso_utc(start),
        "end": iso_utc(end),
        **efficiency.as_dict(),
        "stations": station_payload,
    }


def plant_kpis(session: Session, start: datetime, end: datetime, line_id: int | None = None) -> dict:
    query = session.query(Line).order_by(Line.sequence)
    if line_id is not None:
        line = session.get(Line, line_id)
        if line is None:
            raise KeyError(f"line {line_id} not found")
        query = query.filter(Line.id == line_id)
    lines = [line_kpis(session, line, start, end) for line in query.all()]
    return {
        "start": iso_utc(start),
        "end": iso_utc(end),
        "simulated": True,
        "lines": lines,
        "formulas": FORMULAS,
    }
