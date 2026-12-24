# Formulas

All KPI values are computed in `backend/app/kpi.py` and `backend/app/bottleneck.py`.
The interface displays those results. It does not invent percentages.

## Time basis

- Timestamps are stored in UTC and displayed in `America/Chicago`.
- A query window is half-open: `[start, end)`.
- Planned production time is the window duration minus overlapping 20-minute
  shift breaks.

## Downtime

Downtime statuses: `down`, `changeover`.

1. Clip each interval to the query window.
2. Treat an open interval as ending at `min(now, end)`.
3. Union overlapping downtime on the same machine.
4. Convert seconds to minutes for reports.

A stop from 13:50 to 14:20 contributes 10 minutes to a window that ends at
14:00 and 20 minutes to the next window. The two windows sum to 30 minutes.

`blocked` and `idle` are reported for bottleneck analysis. They are not added
to downtime minutes.

## Efficiency

| Measure | Formula | Denominator |
| --- | --- | --- |
| Availability | run time / planned production time | planned production time |
| Performance | (ideal cycle time × total count) / run time | run time |
| Quality | good count / total count | total count |
| OEE-style composite | availability × performance × quality | — |

Run time = `max(0, planned production time - downtime)`.

If a denominator is zero, the ratio is `null`. Performance is not capped at 1.

### Station vs line

- Station counts are pieces completed at that station.
- Line output is pieces completed at the **last** station only.
- Line downtime is the union of downtime across the line's machines.
- Station ideal cycle comes from the station. Line ideal cycle comes from the line.

## Bottleneck score

For each station on a line:

```
score = 0.35 * utilization
      + 0.25 * queue_pressure
      + 0.20 * throughput_gap
      + 0.20 * upstream_blocked
```

- `utilization` = running minutes / planned minutes, capped at 1 for the score
- `queue_pressure` = average inbound queue / buffer capacity, capped at 1
- `throughput_gap` = max(0, 1 - actual pieces per hour / takt pieces per hour)
- `upstream_blocked` = blocked minutes of the previous station / planned minutes

The highest score on the line is the reported bottleneck. The component values
are returned with the rank so a supervisor can see why the station won.

## Shift comparison

Shift windows in plant local time:

- A Day: 06:00–14:00
- B Afternoon: 14:00–22:00
- C Night: 22:00–06:00, dated by the evening the shift started

Each shift uses the same formulas on its own clipped window.
