"""Live continuation of the seeded generator.

History stays frozen. Each live tick advances plant time from the last written
history end, or from now if the process has already caught up. KPI values are
never written by this loop; the API recomputes them from stored events.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Line, Machine, ProductionOrder, SchemaMeta, Station
from app.simulator.engine import SimulatorState, build_runtime, step
from app.timeutil import ensure_utc


class LiveSimulator:
    def __init__(self) -> None:
        self.state: SimulatorState | None = None
        self.plant_time: datetime | None = None
        self.tick_index = 0

    def ensure_state(self, session: Session) -> None:
        if self.state is not None:
            return
        settings = get_settings()
        self.state = build_runtime(session, settings.simulator_seed + 10_000)
        self._remember_ids()
        meta = session.get(SchemaMeta, "history_end")
        if meta:
            self.plant_time = ensure_utc(datetime.fromisoformat(meta.value))
        else:
            self.plant_time = datetime.now(timezone.utc).replace(microsecond=0)

    def _remember_ids(self) -> None:
        assert self.state is not None
        for line_rt in self.state.lines:
            line_rt.line_id = line_rt.line.id
            line_rt.order_id = line_rt.order.id if line_rt.order is not None else None
            for station_rt in line_rt.stations:
                station_rt.station_id = station_rt.station.id
                station_rt.machine_id = station_rt.machine.id

    def _rebind(self, session: Session) -> None:
        """Reload ORM objects into the current session. Runtime counters stay in memory."""
        assert self.state is not None
        for line_rt in self.state.lines:
            line_rt.line = session.get(Line, line_rt.line_id)
            line_rt.order = session.get(ProductionOrder, line_rt.order_id) if line_rt.order_id else None
            # Follow-on orders replace the in-memory order; pick up the current open order.
            open_order = (
                session.query(ProductionOrder)
                .filter(
                    ProductionOrder.line_id == line_rt.line_id,
                    ProductionOrder.status.in_(("released", "in_process")),
                )
                .order_by(ProductionOrder.planned_start.desc())
                .first()
            )
            if open_order is not None:
                line_rt.order = open_order
                line_rt.order_id = open_order.id
            for station_rt in line_rt.stations:
                station_rt.station = session.get(Station, station_rt.station_id)
                station_rt.machine = session.get(Machine, station_rt.machine_id)

    def tick(self, session: Session, dt_seconds: float = 30.0) -> datetime:
        self.ensure_state(session)
        assert self.state is not None
        assert self.plant_time is not None
        self._rebind(session)
        now = datetime.now(timezone.utc).replace(microsecond=0)
        # Keep event timestamps on the wall clock so KPI windows that end at
        # now still include live production. Do not run the plant clock ahead.
        if self.plant_time is None or self.plant_time < now - timedelta(minutes=2) or self.plant_time > now:
            elapsed = dt_seconds
            self.plant_time = now
        else:
            elapsed = max(1.0, (now - self.plant_time).total_seconds())
            self.plant_time = now
        step(session, self.state, self.plant_time, elapsed, stop_hazard_scale=10.0)
        self._remember_ids()
        self.tick_index += 1
        session.commit()
        return self.plant_time
