import { useEffect, useMemo, useRef, useState } from "react";
import {
  fetchAndon,
  fetchBottlenecks,
  fetchDowntime,
  fetchFormulas,
  fetchKpis,
  fetchOutput,
  fetchQuality,
  fetchShiftCompare,
  fetchStationEvents,
  fetchState,
} from "./api";
import type { EChartsOption } from "echarts";
import { Chart } from "./Chart";
import { isoHoursAgo, num, pct, plantTime, statusLabel } from "./format";
import type {
  AndonEvent,
  DowntimeReport,
  LineBottleneck,
  LineKpi,
  LiveState,
  OutputHistory,
  QualityReport,
  ViewId,
} from "./types";

const VIEWS: Array<{ id: ViewId; label: string }> = [
  { id: "floor", label: "Floor" },
  { id: "history", label: "History" },
  { id: "shifts", label: "Shifts" },
  { id: "quality", label: "Quality" },
  { id: "report", label: "Report" },
];

function defaultRange() {
  const end = new Date();
  return { start: isoHoursAgo(8, end), end: end.toISOString() };
}

export default function App() {
  const [view, setView] = useState<ViewId>("floor");
  const [state, setState] = useState<LiveState | null>(null);
  const [live, setLive] = useState<"connecting" | "live" | "offline">("connecting");
  const [error, setError] = useState<string | null>(null);
  const [lineId, setLineId] = useState<number | null>(null);
  const [stationId, setStationId] = useState<number | null>(null);
  const [range, setRange] = useState(defaultRange);
  const [formulaOpen, setFormulaOpen] = useState(false);
  const lineInitialized = useRef(false);

  useEffect(() => {
    let source: EventSource | null = null;
    let cancelled = false;

    fetchState()
      .then((payload) => {
        if (cancelled) return;
        setState(payload);
        if (!lineInitialized.current) {
          lineInitialized.current = true;
          setLineId(payload.lines[0]?.id ?? null);
        }
      })
      .catch((err: Error) => setError(err.message));

    source = new EventSource("/api/stream");
    source.addEventListener("snapshot", (event) => {
      const payload = JSON.parse((event as MessageEvent).data) as LiveState;
      setState(payload);
      setLive("live");
      setError(null);
      if (!lineInitialized.current) {
        lineInitialized.current = true;
        setLineId(payload.lines[0]?.id ?? null);
      }
    });
    source.onerror = () => setLive("offline");
    source.onopen = () => setLive("live");

    return () => {
      cancelled = true;
      source?.close();
    };
  }, []);

  const selectedLine = state?.lines.find((line) => line.id === lineId) ?? state?.lines[0];
  const lineKpi = state?.kpis?.lines.find((line) => line.line_id === selectedLine?.id);
  const lineBottleneck = state?.bottlenecks?.lines.find((line) => line.line_id === selectedLine?.id);

  return (
    <div className="app">
      <div className="banner">Simulated plant data · Redcedar Valve Works is a teaching fixture, not a live factory</div>
      <header className="topbar">
        <div className="brand">
          <h1>Redcedar Valve Works</h1>
          <p>Operations board · output, downtime, quality, OEE-style efficiency, bottleneck</p>
        </div>
        <div className="clock">
          <div>{state ? plantTime(state.as_of, state.plant.timezone) : "—"} CT</div>
          <div>Shift {state?.shift.code ?? "—"} · {state?.shift.date ?? ""}</div>
          <div className={live === "live" ? "live-ok" : "live-bad"}>
            {live === "live" ? "Live stream connected" : live === "connecting" ? "Connecting live stream" : "Live stream offline"}
          </div>
        </div>
      </header>
      <nav className="nav">
        {VIEWS.map((item) => (
          <button key={item.id} className={view === item.id ? "active" : ""} onClick={() => setView(item.id)}>
            {item.label}
          </button>
        ))}
      </nav>
      {error && <div className="error">Could not load plant state: {error}</div>}
      {!state && !error && <div className="loading">Loading plant state…</div>}
      {state && view === "floor" && selectedLine && (
        <FloorView
          state={state}
          line={selectedLine}
          lineId={selectedLine.id}
          lineKpi={lineKpi}
          bottleneck={lineBottleneck}
          stationId={stationId}
          onSelectLine={setLineId}
          onSelectStation={setStationId}
          formulaOpen={formulaOpen}
          onToggleFormulas={() => setFormulaOpen((value) => !value)}
        />
      )}
      {state && view !== "floor" && (
        <main className="main">
          {view !== "shifts" && <RangeControls range={range} onChange={setRange} />}
          {view !== "shifts" && (
            <LineFilter
              lines={state.lines}
              lineId={lineId}
              onChange={setLineId}
            />
          )}
          {view === "history" && <HistoryView range={range} lineId={lineId} stationId={stationId} />}
          {view === "shifts" && <ShiftView defaultDate={state.shift.date} />}
          {view === "quality" && <QualityView range={range} lineId={lineId} />}
          {view === "report" && <ReportView range={range} lineId={lineId} state={state} />}
        </main>
      )}
    </div>
  );
}

function LineFilter({
  lines,
  lineId,
  onChange,
}: {
  lines: LiveState["lines"];
  lineId: number | null;
  onChange: (id: number | null) => void;
}) {
  return (
    <div className="controls">
      <label>
        Line scope
        <select
          value={lineId ?? ""}
          onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}
        >
          <option value="">All lines</option>
          {lines.map((line) => (
            <option key={line.id} value={line.id}>
              {line.code} · {line.name}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

function RangeControls({
  range,
  onChange,
}: {
  range: { start: string; end: string };
  onChange: (range: { start: string; end: string }) => void;
}) {
  return (
    <div className="controls">
      <label>
        Start (UTC)
        <input
          type="datetime-local"
          value={range.start.slice(0, 16)}
          onChange={(event) => onChange({ ...range, start: new Date(event.target.value + "Z").toISOString() })}
        />
      </label>
      <label>
        End (UTC)
        <input
          type="datetime-local"
          value={range.end.slice(0, 16)}
          onChange={(event) => onChange({ ...range, end: new Date(event.target.value + "Z").toISOString() })}
        />
      </label>
      <button onClick={() => onChange(defaultRange())}>Last 8 hours</button>
      <button
        onClick={() => {
          const end = new Date();
          onChange({ start: isoHoursAgo(24, end), end: end.toISOString() });
        }}
      >
        Last 24 hours
      </button>
      <button
        onClick={() => {
          const end = new Date();
          onChange({ start: isoHoursAgo(24 * 7, end), end: end.toISOString() });
        }}
      >
        Last 7 days
      </button>
    </div>
  );
}

function FloorView({
  state,
  line,
  lineId,
  lineKpi,
  bottleneck,
  stationId,
  onSelectLine,
  onSelectStation,
  formulaOpen,
  onToggleFormulas,
}: {
  state: LiveState;
  line: LiveState["lines"][number];
  lineId: number;
  lineKpi?: LineKpi;
  bottleneck?: LineBottleneck;
  stationId: number | null;
  onSelectLine: (id: number) => void;
  onSelectStation: (id: number | null) => void;
  formulaOpen: boolean;
  onToggleFormulas: () => void;
}) {
  const order = state.orders.find((item) => item.line_id === lineId);
  const selectedStation = line.stations.find((station) => station.id === stationId) ?? null;

  return (
    <div className="workspace">
      <aside className="rail">
        <h2>Lines</h2>
        {state.lines.map((item) => {
          const kpi = state.kpis?.lines.find((row) => row.line_id === item.id);
          return (
            <button
              key={item.id}
              className={`line-btn ${item.id === lineId ? "active" : ""}`}
              onClick={() => {
                onSelectLine(item.id);
                onSelectStation(null);
              }}
            >
              <strong>{item.code}</strong>
              <span>{item.name}</span>
              <span>OEE {pct(kpi?.oee ?? null)}</span>
            </button>
          );
        })}
        {order && (
          <div className="panel">
            <h3>Open order</h3>
            <div>{order.order_number}</div>
            <div className="meta">{order.sku}</div>
            <div className="meta">
              Completed {order.quantity_completed} of {order.quantity_planned} planned pcs
            </div>
          </div>
        )}
      </aside>
      <section className="main">
        <div className="kpi-strip">
          <KpiTile label="Output" value={`${num(lineKpi?.total_count)} pcs`} hint={`Last station ${lineKpi?.output_station_code ?? ""}`} onClick={() => onSelectStation(line.stations.at(-1)?.id ?? null)} />
          <KpiTile label="Availability" value={pct(lineKpi?.availability)} hint="Run / planned" onClick={onToggleFormulas} />
          <KpiTile label="Performance" value={pct(lineKpi?.performance)} hint="Ideal × count / run" onClick={onToggleFormulas} />
          <KpiTile label="Quality" value={pct(lineKpi?.quality)} hint="Good / total" onClick={onToggleFormulas} />
          <KpiTile label="OEE-style" value={pct(lineKpi?.oee)} hint="A × P × Q" onClick={onToggleFormulas} />
        </div>
        {formulaOpen && lineKpi && (
          <div className="panel">
            <h2>Formula drawer</h2>
            <button onClick={onToggleFormulas}>Close formulas</button>
            <div className="formula">
              Availability = {lineKpi.formulas.availability} = {num(lineKpi.run_minutes, 1)} / {num(lineKpi.planned_minutes, 1)} min
              <br />
              Performance = {lineKpi.formulas.performance} = ({lineKpi.ideal_cycle_seconds}s × {lineKpi.total_count}) / {num(lineKpi.run_minutes, 1)} min
              <br />
              Quality = {lineKpi.formulas.quality} = {lineKpi.good_count} / {lineKpi.total_count}
              <br />
              OEE = {lineKpi.formulas.oee}
              <br />
              Downtime {num(lineKpi.downtime_minutes, 1)} min after clip and union. Blocked and idle are excluded.
            </div>
          </div>
        )}
        <div className="panel">
          <h2>
            {line.code} · {line.name}
          </h2>
          <p className="meta">
            Bottleneck {bottleneck?.bottleneck?.station_code ?? "—"} · score {num(bottleneck?.bottleneck?.score, 3)} · {bottleneck?.rule}
          </p>
          <div className="flow">
            {line.stations.map((station) => {
              const machine = station.machines[0];
              const isBottleneck = bottleneck?.bottleneck?.station_id === station.id;
              return (
                <button
                  key={station.id}
                  className={`station ${stationId === station.id ? "selected" : ""} ${isBottleneck ? "bottleneck" : ""}`}
                  onClick={() => onSelectStation(station.id)}
                >
                  <div>
                    <span className={`lamp ${machine?.status ?? "idle"}`} />
                    <span className="meta">{station.code}</span>
                  </div>
                  <h3>{station.name}</h3>
                  <div className="meta">{statusLabel(machine?.status ?? "idle")}</div>
                  <div className="meta">Queue {station.queue_length ?? 0} / {station.buffer_capacity}</div>
                  {machine?.reason && <div className="meta">{machine.reason}</div>}
                  {isBottleneck && <div className="meta">Current bottleneck</div>}
                </button>
              );
            })}
          </div>
        </div>
        {selectedStation && <StationDrilldown stationId={selectedStation.id} />}
        {lineKpi && <StationKpiTable line={lineKpi} onSelect={onSelectStation} />}
      </section>
      <aside className="andon">
        <h2>Andon</h2>
        {state.open_andon.length === 0 && <div className="empty">No open stops or holds</div>}
        {state.open_andon.map((event) => (
          <AndonRow key={event.id} event={event} />
        ))}
      </aside>
    </div>
  );
}

function KpiTile({
  label,
  value,
  hint,
  onClick,
}: {
  label: string;
  value: string;
  hint: string;
  onClick: () => void;
}) {
  return (
    <div className="kpi">
      <button onClick={onClick}>
        <div className="label">{label}</div>
        <div className="value">{value}</div>
        <div className="hint">{hint}</div>
      </button>
    </div>
  );
}

function AndonRow({ event }: { event: AndonEvent }) {
  return (
    <div className="andon-item">
      <div className={`sev-${event.severity}`}>{event.severity.toUpperCase()} · {event.kind}</div>
      <div>{event.message}</div>
      <div className="meta">{plantTime(event.raised_at)}</div>
    </div>
  );
}

function StationKpiTable({ line, onSelect }: { line: LineKpi; onSelect: (id: number) => void }) {
  return (
    <div className="panel">
      <h2>Station KPIs · click a row to drill down</h2>
      <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>Station</th>
            <th>Count</th>
            <th>A</th>
            <th>P</th>
            <th>Q</th>
            <th>OEE</th>
            <th>DT min</th>
          </tr>
        </thead>
        <tbody>
          {line.stations.map((station) => (
            <tr key={station.station_id} onClick={() => onSelect(station.station_id)}>
              <td>{station.station_code}</td>
              <td>{station.total_count}</td>
              <td>{pct(station.availability)}</td>
              <td>{pct(station.performance)}</td>
              <td>{pct(station.quality)}</td>
              <td>{pct(station.oee)}</td>
              <td>{num(station.downtime_minutes, 1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </div>
  );
}

function StationDrilldown({ stationId }: { stationId: number }) {
  const [payload, setPayload] = useState<Awaited<ReturnType<typeof fetchStationEvents>> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const range = useMemo(() => defaultRange(), [stationId]);

  useEffect(() => {
    fetchStationEvents(stationId, range.start, range.end)
      .then(setPayload)
      .catch((err: Error) => setError(err.message));
  }, [stationId, range.start, range.end]);

  if (error) return <div className="error">{error}</div>;
  if (!payload) return <div className="loading">Loading station events…</div>;
  return (
    <div className="panel">
      <h2>
        Drill-down · {payload.station.code} {payload.station.name}
      </h2>
      <p className="meta">{payload.cycle_count} cycles in the last 8 hours</p>
      <table className="table">
        <thead>
          <tr>
            <th>Status</th>
            <th>Reason</th>
            <th>Start</th>
            <th>End</th>
          </tr>
        </thead>
        <tbody>
          {payload.intervals.slice(0, 12).map((row, index) => (
            <tr key={`${row.started_at}-${index}`}>
              <td>{row.status}</td>
              <td>{row.reason_code ?? "—"}</td>
              <td>{plantTime(row.started_at)}</td>
              <td>{row.ended_at ? plantTime(row.ended_at) : "open"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {payload.defects.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th>Defect</th>
              <th>Disposition</th>
              <th>Detected</th>
            </tr>
          </thead>
          <tbody>
            {payload.defects.slice(0, 8).map((row, index) => (
              <tr key={`${row.detected_at}-${index}`}>
                <td>{row.name}</td>
                <td>{row.disposition}</td>
                <td>{plantTime(row.detected_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function HistoryView({
  range,
  lineId,
  stationId,
}: {
  range: { start: string; end: string };
  lineId: number | null;
  stationId: number | null;
}) {
  const [output, setOutput] = useState<OutputHistory | null>(null);
  const [kpis, setKpis] = useState<LineKpi[] | null>(null);
  const [bottlenecks, setBottlenecks] = useState<LineBottleneck[] | null>(null);
  const [downtime, setDowntime] = useState<DowntimeReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
    Promise.all([
      fetchOutput(range.start, range.end, lineId ?? undefined, stationId ?? undefined, 60),
      fetchKpis(range.start, range.end, lineId ?? undefined),
      fetchBottlenecks(range.start, range.end, lineId ?? undefined),
      fetchDowntime(range.start, range.end, lineId ?? undefined),
    ])
      .then(([nextOutput, nextKpis, nextBottlenecks, nextDowntime]) => {
        setOutput(nextOutput);
        setKpis(nextKpis.lines);
        setBottlenecks(nextBottlenecks.lines);
        setDowntime(nextDowntime);
      })
      .catch((err: Error) => setError(err.message));
  }, [range.start, range.end, lineId, stationId]);

  const option = useMemo<EChartsOption>(() => {
    if (!output) return {};
    return {
      backgroundColor: "transparent",
      textStyle: { color: "#efe8d8" },
      tooltip: { trigger: "axis" },
      legend: { data: ["Total", "Good"], textStyle: { color: "#b3a894" } },
      xAxis: { type: "category", data: output.series.map((row) => plantTime(row.bucket_start)), axisLabel: { color: "#b3a894" } },
      yAxis: { type: "value", name: "pieces", axisLabel: { color: "#b3a894" } },
      series: [
        { name: "Total", type: "bar", data: output.series.map((row) => row.total), itemStyle: { color: "#c4844a" } },
        { name: "Good", type: "line", data: output.series.map((row) => row.good), itemStyle: { color: "#3f9a62" } },
      ],
    };
  }, [output]);

  if (error) return <div className="error">{error}</div>;
  if (!output || !kpis || !downtime) return <div className="loading">Loading history…</div>;
  if (output.total === 0) return <div className="empty">No production cycles in this range.</div>;

  return (
    <>
      <div className="panel">
        <h2>Output by hour</h2>
        <Chart option={option} height={280} />
      </div>
      <div className="panel">
        <h2>Range KPIs</h2>
        <table className="table">
          <thead>
            <tr>
              <th>Line</th>
              <th>Output</th>
              <th>A</th>
              <th>P</th>
              <th>Q</th>
              <th>OEE</th>
              <th>Bottleneck</th>
            </tr>
          </thead>
          <tbody>
            {kpis.map((line) => (
              <tr key={line.line_id}>
                <td>{line.line_code}</td>
                <td>{line.total_count}</td>
                <td>{pct(line.availability)}</td>
                <td>{pct(line.performance)}</td>
                <td>{pct(line.quality)}</td>
                <td>{pct(line.oee)}</td>
                <td>{bottlenecks?.find((row) => row.line_id === line.line_id)?.bottleneck?.station_code ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="panel">
        <h2>Downtime by reason · {num(downtime.total_downtime_minutes, 1)} min</h2>
        <p className="meta">Clipped to the range and unioned per machine. A stop that spans hours is split, not double-counted.</p>
        <table className="table">
          <thead>
            <tr>
              <th>Reason</th>
              <th>Minutes</th>
            </tr>
          </thead>
          <tbody>
            {downtime.by_reason.map((row) => (
              <tr key={row.reason_code}>
                <td>{row.reason}</td>
                <td>{num(row.minutes, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function ShiftView({ defaultDate }: { defaultDate: string }) {
  const [date, setDate] = useState(defaultDate);
  const [payload, setPayload] = useState<Awaited<ReturnType<typeof fetchShiftCompare>> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchShiftCompare(date)
      .then(setPayload)
      .catch((err: Error) => setError(err.message));
  }, [date]);

  if (error) return <div className="error">{error}</div>;
  if (!payload) return <div className="loading">Loading shift comparison…</div>;

  return (
    <>
      <div className="controls">
        <label>
          Shift date (plant local)
          <input type="date" value={date} onChange={(event) => setDate(event.target.value)} />
        </label>
      </div>
      <div className="panel">
        <h2>Shift comparison · {payload.timezone}</h2>
        <table className="table">
          <thead>
            <tr>
              <th>Shift</th>
              <th>Line</th>
              <th>Output</th>
              <th>A</th>
              <th>P</th>
              <th>Q</th>
              <th>OEE</th>
              <th>Bottleneck</th>
            </tr>
          </thead>
          <tbody>
            {payload.shifts.flatMap((shift) =>
              shift.kpis.lines.map((line) => (
                <tr key={`${shift.shift}-${line.line_id}`}>
                  <td>{shift.shift}</td>
                  <td>{line.line_code}</td>
                  <td>{line.total_count}</td>
                  <td>{pct(line.availability)}</td>
                  <td>{pct(line.performance)}</td>
                  <td>{pct(line.quality)}</td>
                  <td>{pct(line.oee)}</td>
                  <td>{shift.bottlenecks.lines.find((row) => row.line_id === line.line_id)?.bottleneck?.station_code ?? "—"}</td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}

function QualityView({ range, lineId }: { range: { start: string; end: string }; lineId: number | null }) {
  const [quality, setQuality] = useState<QualityReport | null>(null);
  const [andon, setAndon] = useState<AndonEvent[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([fetchQuality(range.start, range.end, lineId ?? undefined), fetchAndon(range.start, range.end, lineId ?? undefined)])
      .then(([nextQuality, nextAndon]) => {
        setQuality(nextQuality);
        setAndon(nextAndon.events.filter((event) => event.kind === "quality_hold"));
      })
      .catch((err: Error) => setError(err.message));
  }, [range.start, range.end, lineId]);

  const option = useMemo<EChartsOption>(() => {
    if (!quality) return {};
    return {
      backgroundColor: "transparent",
      textStyle: { color: "#efe8d8" },
      tooltip: { trigger: "item" },
      series: [
        {
          type: "bar",
          data: quality.by_code.map((row) => row.count),
          itemStyle: { color: "#b85c8a" },
        },
      ],
      xAxis: { type: "category", data: quality.by_code.map((row) => row.defect_code), axisLabel: { color: "#b3a894" } },
      yAxis: { type: "value", name: "defects", axisLabel: { color: "#b3a894" } },
    };
  }, [quality]);

  if (error) return <div className="error">{error}</div>;
  if (!quality) return <div className="loading">Loading quality…</div>;
  if (quality.empty) return <div className="empty">No inspections or defects in this range.</div>;

  return (
    <>
      <div className="kpi-strip">
        <div className="kpi"><div className="label">Inspected</div><div className="value">{quality.inspected}</div></div>
        <div className="kpi"><div className="label">Defects</div><div className="value">{quality.defect_count}</div></div>
        <div className="kpi"><div className="label">Defect rate</div><div className="value">{pct(quality.defect_rate)}</div></div>
        <div className="kpi"><div className="label">Yield</div><div className="value">{pct(quality.yield)}</div></div>
      </div>
      <div className="panel">
        <h2>Defects by code</h2>
        <Chart option={option} />
      </div>
      <div className="panel">
        <h2>Quality holds</h2>
        {andon.length === 0 && <div className="empty">No quality holds in this range.</div>}
        {andon.map((event) => (
          <AndonRow key={event.id} event={event} />
        ))}
      </div>
    </>
  );
}

function ReportView({
  range,
  lineId,
  state,
}: {
  range: { start: string; end: string };
  lineId: number | null;
  state: LiveState;
}) {
  const [kpis, setKpis] = useState<LineKpi[] | null>(null);
  const [quality, setQuality] = useState<QualityReport | null>(null);
  const [downtime, setDowntime] = useState<DowntimeReport | null>(null);
  const [formulas, setFormulas] = useState<Awaited<ReturnType<typeof fetchFormulas>> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      fetchKpis(range.start, range.end, lineId ?? undefined),
      fetchQuality(range.start, range.end, lineId ?? undefined),
      fetchDowntime(range.start, range.end, lineId ?? undefined),
      fetchFormulas(),
    ])
      .then(([nextKpis, nextQuality, nextDowntime, nextFormulas]) => {
        setKpis(nextKpis.lines);
        setQuality(nextQuality);
        setDowntime(nextDowntime);
        setFormulas(nextFormulas);
      })
      .catch((err: Error) => setError(err.message));
  }, [range.start, range.end, lineId]);

  function exportCsv() {
    if (!kpis) return;
    const rows = [
      ["line", "output", "availability", "performance", "quality", "oee", "downtime_min"],
      ...kpis.map((line) => [
        line.line_code,
        String(line.total_count),
        String(line.availability ?? ""),
        String(line.performance ?? ""),
        String(line.quality ?? ""),
        String(line.oee ?? ""),
        String(line.downtime_minutes),
      ]),
    ];
    const blob = new Blob([rows.map((row) => row.join(",")).join("\n")], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "operations-report.csv";
    link.click();
    URL.revokeObjectURL(url);
  }

  if (error) return <div className="error">{error}</div>;
  if (!kpis || !quality || !downtime || !formulas) return <div className="loading">Building report…</div>;

  return (
    <div className="report">
      <div className="report-actions">
        <button onClick={() => window.print()}>Print report</button>
        <button onClick={exportCsv}>Export CSV</button>
      </div>
      <div className="panel">
        <h2>Operations report</h2>
        <p className="meta">
          {state.plant.name} · simulated · {plantTime(range.start)} to {plantTime(range.end)}
        </p>
        <table className="table">
          <thead>
            <tr>
              <th>Line</th>
              <th>Output pcs</th>
              <th>Availability</th>
              <th>Performance</th>
              <th>Quality</th>
              <th>OEE</th>
            </tr>
          </thead>
          <tbody>
            {kpis.map((line) => (
              <tr key={line.line_id}>
                <td>{line.line_code}</td>
                <td>{line.total_count}</td>
                <td>{pct(line.availability)}</td>
                <td>{pct(line.performance)}</td>
                <td>{pct(line.quality)}</td>
                <td>{pct(line.oee)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="panel">
        <h2>Denominators</h2>
        <div className="formula">
          {Object.values(formulas.formulas).map((item) => (
            <div key={item.name}>
              {item.name}: {item.formula}
              {item.denominator ? ` · denominator ${item.denominator}` : ""}
            </div>
          ))}
          <div>{formulas.bottleneck.rule}</div>
        </div>
      </div>
      <div className="panel">
        <h2>Quality and downtime</h2>
        <p>
          Defects {quality.defect_count} / inspected {quality.inspected} · rate {pct(quality.defect_rate)}
        </p>
        <p>Downtime {num(downtime.total_downtime_minutes, 1)} min after clip and union.</p>
      </div>
    </div>
  );
}
