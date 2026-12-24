# Industrial Operations Dashboard

A manufacturing operations monitor for the fictional **Redcedar Valve Works** plant.

A supervisor can see current output, machine state, downtime, quality, OEE-style efficiency, and the current bottleneck, then drill from a line KPI to the station and events that moved it. All plant data is simulated.

## Why this exists

Discrete manufacturing numbers are easy to fake with random cards. This project keeps the accounting in backend code:

- Output is counted from completed cycles, by line, station, and time window.
- Downtime is clipped to the selected window and unioned so a stop that spans hours is not counted twice.
- Availability, performance, quality, and the OEE-style composite show their formulas and denominators.
- Bottlenecks are ranked from throughput, queue, and blockage signals.

## What it is not

- Not connected to a real factory, PLC, or MES.
- Not a certified OEE or ISO 22400 report.
- Not a multi-user secured system. The local demo has no login.

## Stack

- Frontend: TypeScript, React, Vite, Apache ECharts
- Backend: Python, FastAPI, Server-Sent Events
- Database: PostgreSQL locally. SQLite is the documented fallback.
- No paid services

## Install

Requirements: Python 3.12+, Node.js 22+, and either PostgreSQL or SQLite.

```bash
# Backend
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Frontend
cd ../web
npm install
```

Copy `.env.example` to `.env` if you want to override defaults. No secrets are required.

### PostgreSQL (preferred)

```bash
# Example local role matching .env.example
createdb industrial_ops
export DATABASE_URL=postgresql+psycopg://iod:iod_local_dev@127.0.0.1:5432/industrial_ops
```

Docker Compose can start only the database:

```bash
docker compose up -d db
```

### SQLite fallback

If PostgreSQL is unavailable:

```bash
export DATABASE_URL=sqlite:///./data/industrial_ops.db
```

The API creates the schema on startup. SQLite is enough for this single-user demo. PostgreSQL is the preferred store for concurrent live writes and time-range queries.

## Run

Terminal 1, from `backend` with the virtualenv active:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The first start seeds 7 days of history from seed `20261223`. That seed can take several minutes.

Terminal 2, from `web`:

```bash
npm run dev
```

Open `http://127.0.0.1:5173`.

The board is labeled as simulated. Live ticks continue from the seeded history and write new cycles, stops, defects, and andon events.

## Use

- **Floor:** line status, station lamps, queues, open order, andon, and line KPIs for the last 8 hours.
- **Formula drawer:** click Availability, Performance, Quality, or OEE to see the numerator and denominator.
- **Drill-down:** click a station or a station KPI row to see intervals and defects.
- **History:** choose a range and line scope. Charts show pieces per hour.
- **Shifts:** compare A, B, and C for a plant-local date.
- **Quality:** defect counts, rates, codes, and quality holds.
- **Report:** print the page or export CSV.

Plant time is displayed in `America/Chicago`. Query timestamps are UTC.

## Tests

```bash
cd backend
source .venv/bin/activate
pytest -q

cd ../web
npm test
```

Backend tests cover schema constraints, seed reproducibility, downtime clipping and union, OEE fixtures, bottleneck weights, API validation, and a seeded KPI integration check.

## Architecture

See `docs/architecture.md`, `docs/schema.md`, `docs/simulator.md`, and `docs/formulas.md`.

## Screenshots

Taken from the running application:

- `docs/screenshots/floor.png`
- `docs/screenshots/formula-drawer.png`
- `docs/screenshots/history.png`
- `docs/screenshots/shifts.png`
- `docs/screenshots/quality.png`
- `docs/screenshots/report.png`

## Limitations

- The plant, rates, and reason codes are a teaching fixture.
- History generation uses 30-second steps, so cycle timing is approximate.
- Performance can fall when a station is marked running but waiting on a 30-second live tick.
- The bottleneck score is a ranking aid, not a proof that only one constraint exists.
- Shift C on the current date stays empty until 22:00 plant time.
- The first seed is CPU-bound and writes on the order of 100,000 cycle rows for 7 days.
- No authentication, authorization, or multi-plant support.

## License

MIT. See `LICENSE`.
