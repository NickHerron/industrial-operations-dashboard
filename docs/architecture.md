# Architecture

```text
Seeded simulator  ->  ingest  ->  PostgreSQL (SQLite fallback)
                                      |
Browser UI  <--- REST + SSE ----------+
     |
KPI and bottleneck engines live in the backend
and are covered by unit tests independent of the charts.
```

## Modules

| Module | Responsibility |
| --- | --- |
| `backend/app/models.py` | Lines, stations, machines, orders, intervals, cycles, defects, queues, andon. |
| `backend/app/simulator/` | Seeded history generator and live continuation. |
| `backend/app/ingest.py` | Writes status intervals and events. |
| `backend/app/downtime.py` | Clip and union downtime so spanning stops are not double-counted. |
| `backend/app/kpi.py` | Availability, performance, quality, OEE-style composite. |
| `backend/app/bottleneck.py` | Rank stations from utilization, queue, throughput, and blockage. |
| `backend/app/queries.py` | Current state, history, downtime, quality, andon, station drill-down. |
| `backend/app/main.py` | FastAPI routes and Server-Sent Events. |
| `web/` | React operations board. Charts render API results; they do not compute KPIs. |

## Runtime

- Timestamps are stored in UTC and displayed in `America/Chicago`.
- The live loop writes events. The API recomputes KPIs from those events.
- SSE sends a snapshot about every 2 seconds, with a heartbeat if the queue is idle.
- No authentication. This is a local single-user demo.

## Data stores

Preferred: PostgreSQL via `DATABASE_URL`.

Fallback: SQLite, documented in the README. The same SQLAlchemy models run on both.
