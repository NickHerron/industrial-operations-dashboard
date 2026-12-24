"""Seed the demo plant. Safe to re-run: history is written once."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import get_session_factory, init_schema
from app.simulator.seed import seed_history


def main() -> None:
    init_schema()
    session = get_session_factory()()
    try:
        result = seed_history(session)
        print(json.dumps(result, indent=2))
    finally:
        session.close()


if __name__ == "__main__":
    main()
