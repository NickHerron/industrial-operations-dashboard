# Schema

Redcedar Valve Works is a fictional discrete-manufacturing plant. All rows are
produced by the seeded generator. Time is stored in UTC.

## Entities

| Table | Role |
| --- | --- |
| `plants` | One simulated plant, with display timezone. |
| `lines` | Machining, assembly, and pack-out. Holds takt and ideal cycle. |
| `stations` | Ordered stations on a line, each with a buffer capacity. |
| `machines` | One machine per station in this demo. Holds current status. |
| `production_orders` | Released work with planned quantity and SKU. |
| `machine_state_intervals` | Half-open status intervals `[started_at, ended_at)`. |
| `production_cycles` | One completed piece at a station. |
| `defects` | Quality rejects linked to a station and optional cycle. |
| `queue_samples` | WIP waiting ahead of a station. |
| `andon_events` | Stops, changeovers, quality holds, and resumes. |
| `schema_meta` | Seed bookkeeping so history is not generated twice. |

## Machine status

Allowed values: `running`, `idle`, `blocked`, `down`, `changeover`.

## Downtime intervals

A downtime interval is a state interval whose status is `down` or `changeover`.
`blocked` and `idle` are stored and reported, but they are not added into
downtime minutes. That keeps availability loss separate from starvation and
blockage, which the bottleneck rules use.

Open intervals (`ended_at` is null) are clipped to the query end, or to now.

## Units

- Output: pieces
- Cycle time and takt: seconds
- Downtime and planned time: minutes in reports, seconds in storage arithmetic
- Queue: pieces waiting
- Rates: dimensionless ratios in `[0, 1]`, also shown as percent

## Bootstrap

The API calls `init_schema()` on startup, which creates tables from the
SQLAlchemy models if they are missing. There is no separate migration tool in
this local demo. Drop and recreate the database to rebuild from scratch.
