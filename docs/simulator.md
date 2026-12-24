# Simulator

The plant is fictional. The generator writes the same kind of records a
supervisor would later query: status intervals, completed cycles, defects,
queue samples, and andon events.

## Seed

Default seed: `20261223` (`SIMULATOR_SEED`).

The same seed, start, end, and step produce the same event stream. Live ticks
continue from the seeded end using a generator derived from that seed plus the
tick index, so a restart of the live loop does not reshuffle history.

## Step

Historical generation walks plant time in 30-second steps. Each step:

1. Holds machines idle during the documented 20-minute shift break.
2. May start a down or changeover interval, with a reason code.
3. Marks a station idle when its inbound queue is empty.
4. Marks a station blocked when the next buffer is full.
5. Otherwise runs the cycle clock and may complete a piece.

Turning (`MC-1-TRN`) and assembly (`AS-2-ASM`) run slower than their neighbors
so a bottleneck can form from throughput, queue, and blockage, not from a
hard-coded label.

## What the generator does not do

- It does not invent OEE percentages. KPI values are computed later from the
  stored events.
- It does not talk to PLCs, historians, or a real MES.
- It does not claim that the defect rates are measured plant rates.

## Reason codes

See `backend/app/domain.py` for `REASON_CODES` and `DEFECT_CODES`.
