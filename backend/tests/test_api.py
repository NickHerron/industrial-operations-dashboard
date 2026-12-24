"""API filters, empty ranges, and invalid IDs."""

from __future__ import annotations


START = "2026-12-22T10:00:00Z"
END = "2026-12-22T18:00:00Z"


def test_health(seeded_client):
    response = seeded_client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["simulated"] is True


def test_state_has_three_lines(seeded_client):
    payload = seeded_client.get("/api/state").json()
    assert payload["simulated"] is True
    assert len(payload["lines"]) == 3
    assert payload["lines"][0]["stations"]


def test_history_filters_by_line(seeded_client):
    plant = seeded_client.get("/api/plant").json()
    line_id = plant["lines"][0]["id"]
    all_output = seeded_client.get("/api/history/output", params={"start": START, "end": END}).json()
    line_output = seeded_client.get(
        "/api/history/output",
        params={"start": START, "end": END, "line_id": line_id},
    ).json()
    assert line_output["total"] <= all_output["total"]
    assert all(row["line_id"] == line_id for row in line_output["by_line"])


def test_empty_range_returns_zeros(seeded_client):
    payload = seeded_client.get(
        "/api/history/output",
        params={"start": "2026-12-01T00:00:00Z", "end": "2026-12-01T01:00:00Z"},
    ).json()
    assert payload["total"] == 0
    quality = seeded_client.get(
        "/api/quality",
        params={"start": "2026-12-01T00:00:00Z", "end": "2026-12-01T01:00:00Z"},
    ).json()
    assert quality["empty"] is True
    assert quality["defect_rate"] is None


def test_invalid_ids_and_ranges(seeded_client):
    missing = seeded_client.get("/api/history/output", params={"start": START, "end": END, "line_id": 9999})
    assert missing.status_code == 404
    bad_station = seeded_client.get("/api/stations/9999/events", params={"start": START, "end": END})
    assert bad_station.status_code == 404
    inverted = seeded_client.get("/api/downtime", params={"start": END, "end": START})
    assert inverted.status_code == 422
    bad_ts = seeded_client.get("/api/quality", params={"start": "not-a-time", "end": END})
    assert bad_ts.status_code == 422


def test_downtime_and_quality_payloads(seeded_client):
    downtime = seeded_client.get("/api/downtime", params={"start": START, "end": END}).json()
    assert "total_downtime_minutes" in downtime
    assert downtime["accounting"]["union"]
    quality = seeded_client.get("/api/quality", params={"start": START, "end": END}).json()
    assert quality["inspected"] >= quality["good"]
    andon = seeded_client.get("/api/andon", params={"start": START, "end": END}).json()
    assert "events" in andon
