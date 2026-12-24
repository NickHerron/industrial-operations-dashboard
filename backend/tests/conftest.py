"""Shared API fixtures. History is short so the suite stays usable."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import drop_schema, get_session_factory, init_schema, reset_engine
from app.simulator.seed import seed_history


@pytest.fixture()
def seeded_client(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'api.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("SIMULATOR_ENABLED", "false")
    reset_engine()
    init_schema()
    session = get_session_factory()()
    seed_history(
        session,
        seed=20261223,
        end=datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc),
        days=1,
        step_seconds=30.0,
    )
    session.close()

    from app.main import app

    with TestClient(app) as client:
        yield client

    drop_schema()
    reset_engine()
