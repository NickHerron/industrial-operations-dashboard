"""Discrete-step production generator.

The generator is deterministic for a given seed, start, and end. It is a
teaching model of a three-line valve plant, not a connection to equipment.

Assumptions, also written in docs/simulator.md:

- Each station has one machine and an inbound queue.
- The first station on a line is never starved unless a material-shortage stop
  is active.
- A station is blocked when the next station's inbound queue is at capacity.
- Break windows put machines in idle. Break time is excluded from planned
  production time by the KPI engine.
- Unplanned stops use the documented reason codes.
- Defects are drawn per completed cycle from station-specific rates.
- One live tick advances plant time; it does not invent KPI values.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.domain import DEFECT_CODES, REASON_CODES
from app.ingest import (
    raise_andon,
    record_cycle,
    record_defect,
    record_queue,
    set_machine_status,
)
from app.models import Line, Machine, ProductionOrder, QueueSample, Station
from app.timeutil import break_window, ensure_utc, shift_at

UNPLANNED_REASONS = ("BRK-MECH", "BRK-ELEC", "BRK-HYD", "TOOL-FAIL", "NO-OPER", "UTIL")
STATION_DEFECTS: dict[str, tuple[str, ...]] = {
    "CUT": ("DIM-OD", "SURF-FIN"),
    "TRN": ("DIM-OD", "SURF-FIN"),
    "MIL": ("DIM-OD", "SURF-FIN"),
    "INS": ("DIM-OD", "DIM-THD"),
    "KIT": ("ASSY-MISS",),
    "ASM": ("ASSY-MISS", "TORQUE"),
    "TRQ": ("TORQUE",),
    "HYD": ("LEAK",),
    "WSH": ("SURF-FIN",),
    "COT": ("COAT",),
    "MRK": ("MARK",),
    "PCK": ("MARK",),
}


@dataclass
class StationRuntime:
    station: Station
    machine: Machine
    queue: int = 0
    cycle_remaining: float = 0.0
    stop_remaining: float = 0.0
    stop_status: str | None = None
    stop_reason: str | None = None
    produced_since_sample: int = 0


@dataclass
class LineRuntime:
    line: Line
    stations: list[StationRuntime]
    order: ProductionOrder | None = None
    last_sku: str | None = None


@dataclass
class SimulatorState:
    rng: random.Random
    lines: list[LineRuntime]
    last_queue_sample: datetime | None = None
    cycles_written: int = 0
    defects_written: int = 0
    extras: dict = field(default_factory=dict)


def _station_family(code: str) -> str:
    return code.rsplit("-", 1)[-1]


def _defect_rate(station_code: str) -> float:
    family = _station_family(station_code)
    if family in {"INS", "HYD"}:
        return 0.028
    if family in {"ASM", "TRQ", "COT"}:
        return 0.018
    return 0.012


def _in_break(moment: datetime) -> bool:
    shift_date, code = shift_at(moment)
    start, end = break_window(shift_date, code)
    return start <= ensure_utc(moment) < end


def build_runtime(session: Session, seed: int) -> SimulatorState:
    lines = session.query(Line).order_by(Line.sequence).all()
    runtimes: list[LineRuntime] = []
    for line in lines:
        stations = (
            session.query(Station)
            .filter(Station.line_id == line.id)
            .order_by(Station.sequence)
            .all()
        )
        station_runtimes = []
        for station in stations:
            machine = session.query(Machine).filter(Machine.station_id == station.id).one()
            sample = (
                session.query(QueueSample)
                .filter(QueueSample.station_id == station.id)
                .order_by(QueueSample.sampled_at.desc())
                .first()
            )
            station_runtimes.append(
                StationRuntime(station=station, machine=machine, queue=sample.queue_length if sample else 2)
            )
        order = (
            session.query(ProductionOrder)
            .filter(
                ProductionOrder.line_id == line.id,
                ProductionOrder.status.in_(("released", "in_process")),
            )
            .order_by(ProductionOrder.planned_start.desc())
            .first()
        )
        runtimes.append(LineRuntime(line=line, stations=station_runtimes, order=order, last_sku=order.sku if order else None))
    return SimulatorState(rng=random.Random(seed), lines=runtimes)


def _choose_stop(rng: random.Random) -> tuple[str, str, float]:
    roll = rng.random()
    if roll < 0.18:
        duration = rng.uniform(8 * 60, 22 * 60)
        return "changeover", "CHG-OVER", duration
    if roll < 0.28:
        duration = rng.uniform(6 * 60, 18 * 60)
        return "down", "MAT-SHORT", duration
    reason = rng.choice(UNPLANNED_REASONS)
    duration = rng.uniform(4 * 60, 35 * 60)
    return "down", reason, duration


def step(
    session: Session,
    state: SimulatorState,
    moment: datetime,
    dt_seconds: float,
    stop_hazard_scale: float = 1.0,
) -> None:
    moment = ensure_utc(moment)
    on_break = _in_break(moment)

    for line_rt in state.lines:
        stations = line_rt.stations
        for index, st in enumerate(stations):
            machine = st.machine
            next_st = stations[index + 1] if index + 1 < len(stations) else None

            if st.stop_remaining > 0:
                st.stop_remaining -= dt_seconds
                status = st.stop_status or "down"
                set_machine_status(
                    session,
                    machine,
                    status,
                    moment,
                    st.stop_reason,
                    line_rt.order.id if line_rt.order else None,
                )
                if st.stop_remaining <= 0:
                    st.stop_remaining = 0
                    st.stop_status = None
                    st.stop_reason = None
                continue

            if on_break:
                set_machine_status(session, machine, "idle", moment, None, line_rt.order.id if line_rt.order else None)
                continue

            # Rare stop starts. Probability is per step, scaled by step length.
            hazard = 0.00055 * (dt_seconds / 15.0) * stop_hazard_scale
            if state.rng.random() < hazard:
                status, reason, duration = _choose_stop(state.rng)
                st.stop_remaining = duration
                st.stop_status = status
                st.stop_reason = reason
                set_machine_status(
                    session,
                    machine,
                    status,
                    moment,
                    reason,
                    line_rt.order.id if line_rt.order else None,
                )
                kind = "changeover" if status == "changeover" else (
                    "material_short" if reason == "MAT-SHORT" else "machine_down"
                )
                severity = "watch" if status == "changeover" else "stop"
                raise_andon(
                    session,
                    line_id=line_rt.line.id,
                    station_id=st.station.id,
                    machine_id=machine.id,
                    kind=kind,
                    severity=severity,
                    reason_code=reason,
                    message=f"{st.station.code} {REASON_CODES.get(reason, reason)}",
                    raised_at=moment,
                )
                continue

            starved = index > 0 and st.queue <= 0
            blocked = next_st is not None and next_st.queue >= next_st.station.buffer_capacity
            if starved:
                set_machine_status(session, machine, "idle", moment, None, line_rt.order.id if line_rt.order else None)
                continue
            if blocked:
                set_machine_status(session, machine, "blocked", moment, None, line_rt.order.id if line_rt.order else None)
                continue

            set_machine_status(session, machine, "running", moment, None, line_rt.order.id if line_rt.order else None)
            if st.cycle_remaining <= 0:
                jitter = state.rng.uniform(0.92, 1.18)
                # Turning and assembly are intentionally slower so a bottleneck can form.
                bias = 1.12 if _station_family(st.station.code) in {"TRN", "ASM"} else 1.0
                st.cycle_remaining = st.station.ideal_cycle_seconds * jitter * bias

            st.cycle_remaining -= dt_seconds
            if st.cycle_remaining > 0:
                continue

            if index > 0:
                st.queue = max(0, st.queue - 1)
            cycle_seconds = st.station.ideal_cycle_seconds * state.rng.uniform(0.94, 1.16)
            is_good = state.rng.random() >= _defect_rate(st.station.code)
            cycle = record_cycle(
                session,
                line_id=line_rt.line.id,
                station_id=st.station.id,
                machine_id=machine.id,
                order_id=line_rt.order.id if line_rt.order else None,
                completed_at=moment,
                cycle_seconds=cycle_seconds,
                is_good=is_good,
            )
            state.cycles_written += 1
            st.produced_since_sample += 1
            if not is_good:
                family = _station_family(st.station.code)
                code = state.rng.choice(STATION_DEFECTS.get(family, tuple(DEFECT_CODES)))
                record_defect(
                    session,
                    line_id=line_rt.line.id,
                    station_id=st.station.id,
                    machine_id=machine.id,
                    cycle_id=None,
                    order_id=line_rt.order.id if line_rt.order else None,
                    defect_code=code,
                    detected_at=moment,
                    disposition="scrap" if family != "INS" else "hold",
                )
                state.defects_written += 1
                if family in {"INS", "HYD"}:
                    raise_andon(
                        session,
                        line_id=line_rt.line.id,
                        station_id=st.station.id,
                        machine_id=machine.id,
                        kind="quality_hold",
                        severity="quality",
                        reason_code="QUAL-HOLD",
                        message=f"{st.station.code} quality hold ({code})",
                        raised_at=moment,
                    )
            if next_st is not None:
                next_st.queue += 1
            if line_rt.order is not None and index == len(stations) - 1 and is_good:
                line_rt.order.quantity_completed += 1
                if line_rt.order.quantity_completed >= line_rt.order.quantity_planned:
                    line_rt.order.status = "complete"
                    line_rt.order.actual_end = moment
                    line_rt.order = _open_follow_on_order(session, line_rt, moment)
            st.cycle_remaining = 0.0

        # Clear stop andon when a machine is running again. Quality holds stay
        # open until they expire so the andon board is not blank after a reject.
        from app.ingest import clear_open_andon

        for st in stations:
            if st.machine.current_status == "running" and st.machine.status_changed_at == moment:
                clear_open_andon(
                    session,
                    st.machine.id,
                    moment,
                    kinds=("machine_down", "changeover", "material_short", "blocked"),
                )

    from app.ingest import clear_expired_quality_holds

    clear_expired_quality_holds(session, moment)

    if state.last_queue_sample is None or (moment - state.last_queue_sample) >= timedelta(minutes=10):
        for line_rt in state.lines:
            for st in line_rt.stations:
                record_queue(session, st.station.id, moment, st.queue)
        state.last_queue_sample = moment


def _open_follow_on_order(session: Session, line_rt: LineRuntime, moment: datetime) -> ProductionOrder:
    previous = line_rt.order
    next_number = 2000 + (previous.id if previous else 0) + int(moment.timestamp()) % 1000
    order = ProductionOrder(
        line_id=line_rt.line.id,
        order_number=f"WO-{next_number}-{line_rt.line.code}",
        sku=previous.sku if previous else "BV-200-CS",
        product_name=previous.product_name if previous else "2 in carbon steel ball valve",
        quantity_planned=previous.quantity_planned if previous else 240,
        quantity_completed=0,
        status="in_process",
        planned_start=moment,
        planned_end=moment + timedelta(hours=8),
        actual_start=moment,
    )
    session.add(order)
    session.flush()
    return order


def run_range(
    session: Session,
    state: SimulatorState,
    start: datetime,
    end: datetime,
    step_seconds: float = 15.0,
) -> SimulatorState:
    moment = ensure_utc(start)
    end = ensure_utc(end)
    # Prime machine intervals at the start of the range.
    for line_rt in state.lines:
        for st in line_rt.stations:
            set_machine_status(session, st.machine, "idle", moment, None, None)
    while moment < end:
        step(session, state, moment, step_seconds)
        moment += timedelta(seconds=step_seconds)
        if state.cycles_written and state.cycles_written % 2000 == 0:
            session.flush()
    session.flush()
    return state
