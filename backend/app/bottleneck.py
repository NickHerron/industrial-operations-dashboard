"""Bottleneck ranking from throughput, queue, blockage, and utilization.

A station ranks higher when it is busy, has work waiting in front of it, is
slower than takt, and is blocking the station upstream. The score is a ranking
aid, not a claim that the named station is the only constraint.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.downtime import clip_downtime_rows, union_seconds
from app.models import Line, Machine, MachineStateInterval, ProductionCycle, QueueSample, Station
from app.timeutil import ensure_utc, iso_utc, planned_minutes

WEIGHTS = {
    "utilization": 0.35,
    "queue_pressure": 0.25,
    "throughput_gap": 0.20,
    "upstream_blocked": 0.20,
}


def _status_minutes(
    rows: list[MachineStateInterval],
    status: str,
    start: datetime,
    end: datetime,
) -> float:
    clipped = clip_downtime_rows(rows, start, end, now=end, statuses=frozenset({status}))
    return union_seconds(clipped) / 60.0


def rank_line(session: Session, line: Line, start: datetime, end: datetime) -> dict:
    start = ensure_utc(start)
    end = ensure_utc(end)
    planned = planned_minutes(start, end)
    stations = session.query(Station).filter(Station.line_id == line.id).order_by(Station.sequence).all()
    hours = max(planned / 60.0, 1e-9)
    takt_rate = 3600.0 / line.takt_seconds
    ranked = []

    station_rows: dict[int, list[MachineStateInterval]] = {}
    for station in stations:
        machines = session.query(Machine).filter(Machine.station_id == station.id).all()
        machine_ids = [machine.id for machine in machines]
        rows = (
            session.query(MachineStateInterval)
            .filter(
                MachineStateInterval.machine_id.in_(machine_ids),
                MachineStateInterval.started_at < end,
                (MachineStateInterval.ended_at.is_(None)) | (MachineStateInterval.ended_at > start),
            )
            .all()
            if machine_ids
            else []
        )
        station_rows[station.id] = rows

    for index, station in enumerate(stations):
        rows = station_rows[station.id]
        running = _status_minutes(rows, "running", start, end)
        blocked = _status_minutes(rows, "blocked", start, end)
        idle = _status_minutes(rows, "idle", start, end)
        utilization = 0.0 if planned <= 0 else min(1.0, running / planned)
        samples = (
            session.query(QueueSample)
            .filter(
                QueueSample.station_id == station.id,
                QueueSample.sampled_at >= start,
                QueueSample.sampled_at < end,
            )
            .all()
        )
        avg_queue = (sum(sample.queue_length for sample in samples) / len(samples)) if samples else 0.0
        queue_pressure = min(1.0, avg_queue / max(station.buffer_capacity, 1))
        total = (
            session.query(ProductionCycle)
            .filter(
                ProductionCycle.station_id == station.id,
                ProductionCycle.completed_at >= start,
                ProductionCycle.completed_at < end,
            )
            .count()
        )
        actual_rate = total / hours
        throughput_gap = max(0.0, 1.0 - (actual_rate / takt_rate if takt_rate else 0.0))
        upstream_blocked = 0.0
        if index > 0:
            upstream = stations[index - 1]
            upstream_blocked_minutes = _status_minutes(station_rows[upstream.id], "blocked", start, end)
            upstream_blocked = 0.0 if planned <= 0 else min(1.0, upstream_blocked_minutes / planned)
        downstream_starved = 0.0
        if index + 1 < len(stations):
            downstream = stations[index + 1]
            downstream_idle = _status_minutes(station_rows[downstream.id], "idle", start, end)
            downstream_starved = 0.0 if planned <= 0 else min(1.0, downstream_idle / planned)

        score = (
            WEIGHTS["utilization"] * utilization
            + WEIGHTS["queue_pressure"] * queue_pressure
            + WEIGHTS["throughput_gap"] * throughput_gap
            + WEIGHTS["upstream_blocked"] * upstream_blocked
        )
        ranked.append(
            {
                "station_id": station.id,
                "station_code": station.code,
                "station_name": station.name,
                "score": round(score, 6),
                "utilization": round(utilization, 6),
                "avg_queue": round(avg_queue, 3),
                "queue_pressure": round(queue_pressure, 6),
                "throughput_per_hour": round(actual_rate, 3),
                "takt_per_hour": round(takt_rate, 3),
                "throughput_gap": round(throughput_gap, 6),
                "blocked_minutes": round(blocked, 3),
                "idle_minutes": round(idle, 3),
                "upstream_blocked": round(upstream_blocked, 6),
                "downstream_starved": round(downstream_starved, 6),
                "total_count": total,
            }
        )

    ranked.sort(key=lambda item: item["score"], reverse=True)
    winner = ranked[0] if ranked else None
    return {
        "line_id": line.id,
        "line_code": line.code,
        "start": iso_utc(start),
        "end": iso_utc(end),
        "weights": WEIGHTS,
        "rule": (
            "score = 0.35*utilization + 0.25*queue_pressure + 0.20*throughput_gap "
            "+ 0.20*upstream_blocked"
        ),
        "bottleneck": winner,
        "stations": ranked,
    }


def plant_bottlenecks(session: Session, start: datetime, end: datetime, line_id: int | None = None) -> dict:
    query = session.query(Line).order_by(Line.sequence)
    if line_id is not None:
        line = session.get(Line, line_id)
        if line is None:
            raise KeyError(f"line {line_id} not found")
        query = query.filter(Line.id == line_id)
    return {
        "start": iso_utc(start),
        "end": iso_utc(end),
        "lines": [rank_line(session, line, start, end) for line in query.all()],
    }
