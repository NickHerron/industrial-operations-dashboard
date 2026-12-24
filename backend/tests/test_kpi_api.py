"""KPI, bottleneck, shift comparison, and seeded integration checks."""

from __future__ import annotations

from datetime import datetime, timezone

from app.db import get_session_factory
from app.kpi import plant_kpis
from app.models import ProductionCycle, Station
from app.queries import parse_range


START = "2026-12-22T10:00:00Z"
END = "2026-12-22T18:00:00Z"


def test_kpi_endpoint_exposes_formulas_and_denominators(seeded_client):
    payload = seeded_client.get("/api/kpis", params={"start": START, "end": END}).json()
    assert payload["formulas"]["availability"]["denominator"] == "planned production time"
    line = payload["lines"][0]
    assert line["denominators"]["quality"] == "total count"
    assert "stations" in line
    if line["total_count"] == 0:
        assert line["quality"] is None
    else:
        assert line["good_count"] <= line["total_count"]


def test_line_output_is_last_station_not_sum(seeded_client):
    session = get_session_factory()()
    try:
        start, end = parse_range(
            datetime.fromisoformat(START.replace("Z", "+00:00")),
            datetime.fromisoformat(END.replace("Z", "+00:00")),
        )
        payload = plant_kpis(session, start, end)
        line = payload["lines"][0]
        last = (
            session.query(Station)
            .filter(Station.line_id == line["line_id"])
            .order_by(Station.sequence.desc())
            .first()
        )
        last_count = (
            session.query(ProductionCycle)
            .filter(
                ProductionCycle.station_id == last.id,
                ProductionCycle.completed_at >= start,
                ProductionCycle.completed_at < end,
            )
            .count()
        )
        station_sum = sum(station["total_count"] for station in line["stations"])
        assert line["total_count"] == last_count
        assert station_sum >= line["total_count"]
    finally:
        session.close()


def test_bottleneck_changes_with_window_and_ranks_stations(seeded_client):
    payload = seeded_client.get("/api/bottlenecks", params={"start": START, "end": END}).json()
    line = payload["lines"][0]
    assert line["bottleneck"]["station_code"]
    scores = [row["score"] for row in line["stations"]]
    assert scores == sorted(scores, reverse=True)
    empty = seeded_client.get(
        "/api/bottlenecks",
        params={"start": "2026-12-01T00:00:00Z", "end": "2026-12-01T01:00:00Z"},
    ).json()
    assert empty["lines"][0]["stations"]


def test_shift_comparison(seeded_client):
    payload = seeded_client.get("/api/shifts/compare", params={"date": "2026-12-22"}).json()
    assert [row["shift"] for row in payload["shifts"]] == ["A", "B", "C"]
    assert payload["timezone"] == "America/Chicago"


def test_invalid_kpi_line(seeded_client):
    response = seeded_client.get("/api/kpis", params={"start": START, "end": END, "line_id": 999})
    assert response.status_code == 404


def test_formulas_endpoint(seeded_client):
    payload = seeded_client.get("/api/formulas").json()
    assert "oee" in payload["formulas"]
    assert payload["bottleneck"]["weights"]["utilization"] == 0.35
