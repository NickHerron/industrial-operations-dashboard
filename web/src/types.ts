export type MachineStatus = "running" | "idle" | "blocked" | "down" | "changeover";

export interface Machine {
  id: number;
  code: string;
  name: string;
  status: MachineStatus;
  reason_code: string | null;
  reason: string | null;
  status_changed_at: string | null;
}

export interface Station {
  id: number;
  code: string;
  name: string;
  sequence: number;
  ideal_cycle_seconds: number;
  buffer_capacity: number;
  queue_length?: number;
  machines: Machine[];
}

export interface Line {
  id: number;
  code: string;
  name: string;
  process: string;
  takt_seconds: number;
  ideal_cycle_seconds: number;
  stations: Station[];
}

export interface AndonEvent {
  id: number;
  line_id: number;
  station_id: number | null;
  machine_id: number | null;
  kind: string;
  severity: string;
  reason_code: string | null;
  reason: string | null;
  message: string;
  raised_at: string;
  cleared_at: string | null;
}

export interface Efficiency {
  planned_minutes: number;
  downtime_minutes: number;
  run_minutes: number;
  total_count: number;
  good_count: number;
  ideal_cycle_seconds: number;
  availability: number | null;
  performance: number | null;
  quality: number | null;
  oee: number | null;
  formulas: Record<string, string>;
  denominators: Record<string, string>;
}

export interface StationKpi extends Efficiency {
  station_id: number;
  station_code: string;
  station_name: string;
  line_id: number;
}

export interface LineKpi extends Efficiency {
  line_id: number;
  line_code: string;
  line_name: string;
  output_station_code: string;
  stations: StationKpi[];
}

export interface BottleneckStation {
  station_id: number;
  station_code: string;
  station_name: string;
  score: number;
  utilization: number;
  avg_queue: number;
  queue_pressure: number;
  throughput_per_hour: number;
  takt_per_hour: number;
  throughput_gap: number;
  blocked_minutes: number;
  idle_minutes: number;
  upstream_blocked: number;
  downstream_starved: number;
  total_count: number;
}

export interface LineBottleneck {
  line_id: number;
  line_code: string;
  rule: string;
  bottleneck: BottleneckStation | null;
  stations: BottleneckStation[];
}

export interface LiveState {
  as_of: string;
  plant_local: string;
  shift: { date: string; code: string };
  simulated: boolean;
  plant: { id: number; code: string; name: string; timezone: string; simulated: boolean };
  lines: Line[];
  open_andon: AndonEvent[];
  orders: Array<{
    id: number;
    line_id: number;
    order_number: string;
    sku: string;
    product_name: string;
    quantity_planned: number;
    quantity_completed: number;
    status: string;
  }>;
  kpis?: { lines: LineKpi[]; formulas: Record<string, { formula: string; denominator?: string }> };
  bottlenecks?: { lines: LineBottleneck[] };
}

export interface OutputHistory {
  start: string;
  end: string;
  bucket_minutes: number;
  total: number;
  good: number;
  series: Array<{ bucket_start: string; total: number; good: number; scrap: number }>;
  by_line: Array<{ line_id: number; line_code: string; total: number; good: number }>;
  by_station: Array<{ station_id: number; station_code: string; line_id: number; total: number; good: number }>;
}

export interface DowntimeReport {
  total_downtime_minutes: number;
  by_reason: Array<{ reason_code: string; reason: string; minutes: number }>;
  by_machine: Array<{ machine_code: string; station_code: string; minutes: number }>;
  accounting: Record<string, string | string[]>;
}

export interface QualityReport {
  inspected: number;
  good: number;
  defect_count: number;
  defect_rate: number | null;
  yield: number | null;
  by_code: Array<{ defect_code: string; name: string; count: number }>;
  by_station: Array<{ station_id: number; station_code: string; count: number }>;
  empty: boolean;
}

export type ViewId = "floor" | "history" | "shifts" | "quality" | "report";
