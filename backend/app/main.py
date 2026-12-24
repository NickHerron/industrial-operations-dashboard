"""FastAPI application for the industrial operations monitor."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db, init_schema
from app.bottleneck import WEIGHTS, plant_bottlenecks
from app.kpi import FORMULAS, plant_kpis
from app.queries import (
    andon_list,
    current_state,
    downtime_report,
    output_history,
    plant_tree,
    quality_report,
    station_events,
)
from app.timeutil import shift_window
from app.simulator.live import LiveSimulator
from app.simulator.seed import seed_history

settings = get_settings()
live_simulator = LiveSimulator()
stream_subscribers: list[asyncio.Queue] = []
live_task: asyncio.Task | None = None


def _live_snapshot() -> dict:
    session = next(get_db())
    try:
        now = datetime.now(timezone.utc)
        state = current_state(session, now)
        window_start = now - timedelta(hours=8)
        state["kpis"] = plant_kpis(session, window_start, now)
        state["bottlenecks"] = plant_bottlenecks(session, window_start, now)
        return state
    finally:
        session.close()


def _run_live_tick() -> dict:
    session = next(get_db())
    try:
        live_simulator.tick(session, dt_seconds=30.0)
    finally:
        session.close()
    return _live_snapshot()


async def _live_loop() -> None:
    while True:
        try:
            snapshot = await asyncio.to_thread(_run_live_tick)
            stale: list[asyncio.Queue] = []
            for queue in list(stream_subscribers):
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    queue.put_nowait(snapshot)
                except asyncio.QueueFull:
                    stale.append(queue)
            for queue in stale:
                if queue in stream_subscribers:
                    stream_subscribers.remove(queue)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Keep the loop alive; the next tick retries from stored state.
            print(f"live simulator tick failed: {exc!r}", flush=True)
        await asyncio.sleep(get_settings().simulator_tick_seconds)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global live_task
    init_schema()
    session = next(get_db())
    try:
        seed_history(session)
    finally:
        session.close()
    if get_settings().simulator_enabled:
        print("live simulator enabled", flush=True)
        live_task = asyncio.create_task(_live_loop())
    else:
        print("live simulator disabled", flush=True)
    yield
    if live_task is not None:
        live_task.cancel()
        try:
            await live_task
        except asyncio.CancelledError:
            pass
        live_task = None


app = FastAPI(
    title="Redcedar Valve Works Operations API",
    description="Simulated manufacturing operations monitor. KPI formulas live in the backend.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _parse_dt(value: Optional[str], field: str) -> Optional[datetime]:
    if value is None or value == "":
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid {field} timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _range(start: Optional[str], end: Optional[str]) -> tuple[Optional[datetime], Optional[datetime]]:
    start_dt = _parse_dt(start, "start")
    end_dt = _parse_dt(end, "end")
    if start_dt and end_dt and start_dt >= end_dt:
        raise HTTPException(status_code=422, detail="start must be before end")
    return start_dt, end_dt


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "simulated": True}


@app.get("/api/plant")
def plant(session: Session = Depends(get_db)) -> dict:
    tree = plant_tree(session)
    if tree["plant"] is None:
        raise HTTPException(status_code=503, detail="Plant is not seeded")
    return tree


@app.get("/api/state")
def state(session: Session = Depends(get_db)) -> dict:
    now = datetime.now(timezone.utc)
    payload = current_state(session, now)
    window_start = now - timedelta(hours=8)
    payload["kpis"] = plant_kpis(session, window_start, now)
    payload["bottlenecks"] = plant_bottlenecks(session, window_start, now)
    return payload


@app.get("/api/history/output")
def history_output(
    start: Optional[str] = None,
    end: Optional[str] = None,
    line_id: Optional[int] = Query(default=None, ge=1),
    station_id: Optional[int] = Query(default=None, ge=1),
    bucket_minutes: int = Query(default=60, ge=5, le=1440),
    session: Session = Depends(get_db),
) -> dict:
    start_dt, end_dt = _range(start, end)
    try:
        return output_history(
            session,
            start_dt,
            end_dt,
            line_id=line_id,
            station_id=station_id,
            bucket_minutes=bucket_minutes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/downtime")
def downtime(
    start: Optional[str] = None,
    end: Optional[str] = None,
    line_id: Optional[int] = Query(default=None, ge=1),
    station_id: Optional[int] = Query(default=None, ge=1),
    session: Session = Depends(get_db),
) -> dict:
    start_dt, end_dt = _range(start, end)
    try:
        return downtime_report(session, start_dt, end_dt, line_id=line_id, station_id=station_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/quality")
def quality(
    start: Optional[str] = None,
    end: Optional[str] = None,
    line_id: Optional[int] = Query(default=None, ge=1),
    station_id: Optional[int] = Query(default=None, ge=1),
    session: Session = Depends(get_db),
) -> dict:
    start_dt, end_dt = _range(start, end)
    try:
        return quality_report(session, start_dt, end_dt, line_id=line_id, station_id=station_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/andon")
def andon(
    start: Optional[str] = None,
    end: Optional[str] = None,
    line_id: Optional[int] = Query(default=None, ge=1),
    open_only: bool = False,
    session: Session = Depends(get_db),
) -> dict:
    start_dt, end_dt = _range(start, end)
    try:
        return andon_list(session, start_dt, end_dt, line_id=line_id, open_only=open_only)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/kpis")
def kpis(
    start: Optional[str] = None,
    end: Optional[str] = None,
    line_id: Optional[int] = Query(default=None, ge=1),
    session: Session = Depends(get_db),
) -> dict:
    start_dt, end_dt = _range(start, end)
    from app.queries import parse_range

    try:
        window_start, window_end = parse_range(start_dt, end_dt)
        return plant_kpis(session, window_start, window_end, line_id=line_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/bottlenecks")
def bottlenecks(
    start: Optional[str] = None,
    end: Optional[str] = None,
    line_id: Optional[int] = Query(default=None, ge=1),
    session: Session = Depends(get_db),
) -> dict:
    start_dt, end_dt = _range(start, end)
    from app.queries import parse_range

    try:
        window_start, window_end = parse_range(start_dt, end_dt)
        return plant_bottlenecks(session, window_start, window_end, line_id=line_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/shifts/compare")
def compare_shifts(
    date: str,
    line_id: Optional[int] = Query(default=None, ge=1),
    session: Session = Depends(get_db),
) -> dict:
    try:
        shift_date = datetime.fromisoformat(date).date()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid date") from exc
    shifts = []
    try:
        for code in ("A", "B", "C"):
            start, end = shift_window(shift_date, code)
            shifts.append(
                {
                    "shift": code,
                    "start": start.isoformat().replace("+00:00", "Z"),
                    "end": end.isoformat().replace("+00:00", "Z"),
                    "kpis": plant_kpis(session, start, end, line_id=line_id),
                    "bottlenecks": plant_bottlenecks(session, start, end, line_id=line_id),
                }
            )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"date": date, "timezone": get_settings().plant_timezone, "shifts": shifts}


@app.get("/api/stream")
async def stream(request: Request) -> StreamingResponse:
    queue: asyncio.Queue = asyncio.Queue(maxsize=2)
    stream_subscribers.append(queue)

    async def events():
        try:
            snapshot = await asyncio.to_thread(_live_snapshot)
            yield f"event: snapshot\ndata: {json.dumps(snapshot)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: snapshot\ndata: {json.dumps(payload)}\n\n"
                except asyncio.TimeoutError:
                    yield "event: ping\ndata: {}\n\n"
        finally:
            if queue in stream_subscribers:
                stream_subscribers.remove(queue)

    return StreamingResponse(events(), media_type="text/event-stream")


@app.get("/api/formulas")
def formulas() -> dict:
    return {
        "formulas": FORMULAS,
        "bottleneck": {
            "weights": WEIGHTS,
            "rule": (
                "score = 0.35*utilization + 0.25*queue_pressure + 0.20*throughput_gap "
                "+ 0.20*upstream_blocked"
            ),
        },
    }


@app.get("/api/stations/{station_id}/events")
def events_for_station(
    station_id: int,
    start: Optional[str] = None,
    end: Optional[str] = None,
    session: Session = Depends(get_db),
) -> dict:
    start_dt, end_dt = _range(start, end)
    try:
        return station_events(session, station_id, start_dt, end_dt)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
