async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `${response.status} ${path}`);
  }
  return response.json() as Promise<T>;
}

export function fetchState() {
  return getJson<import("./types").LiveState>("/api/state");
}

export function fetchKpis(start: string, end: string, lineId?: number) {
  const params = new URLSearchParams({ start, end });
  if (lineId) params.set("line_id", String(lineId));
  return getJson<{ lines: import("./types").LineKpi[]; formulas: Record<string, { formula: string }> }>(
    `/api/kpis?${params}`,
  );
}

export function fetchBottlenecks(start: string, end: string, lineId?: number) {
  const params = new URLSearchParams({ start, end });
  if (lineId) params.set("line_id", String(lineId));
  return getJson<{ lines: import("./types").LineBottleneck[] }>(`/api/bottlenecks?${params}`);
}

export function fetchOutput(start: string, end: string, lineId?: number, stationId?: number, bucket = 60) {
  const params = new URLSearchParams({ start, end, bucket_minutes: String(bucket) });
  if (lineId) params.set("line_id", String(lineId));
  if (stationId) params.set("station_id", String(stationId));
  return getJson<import("./types").OutputHistory>(`/api/history/output?${params}`);
}

export function fetchDowntime(start: string, end: string, lineId?: number) {
  const params = new URLSearchParams({ start, end });
  if (lineId) params.set("line_id", String(lineId));
  return getJson<import("./types").DowntimeReport>(`/api/downtime?${params}`);
}

export function fetchQuality(start: string, end: string, lineId?: number) {
  const params = new URLSearchParams({ start, end });
  if (lineId) params.set("line_id", String(lineId));
  return getJson<import("./types").QualityReport>(`/api/quality?${params}`);
}

export function fetchAndon(start: string, end: string, lineId?: number) {
  const params = new URLSearchParams({ start, end });
  if (lineId) params.set("line_id", String(lineId));
  return getJson<{ events: import("./types").AndonEvent[] }>(`/api/andon?${params}`);
}

export function fetchStationEvents(stationId: number, start: string, end: string) {
  const params = new URLSearchParams({ start, end });
  return getJson<{
    station: { id: number; code: string; name: string };
    cycle_count: number;
    intervals: Array<{ status: string; reason_code: string | null; started_at: string; ended_at: string | null }>;
    defects: Array<{ defect_code: string; name: string; detected_at: string; disposition: string }>;
  }>(`/api/stations/${stationId}/events?${params}`);
}

export function fetchShiftCompare(date: string) {
  return getJson<{
    date: string;
    timezone: string;
    shifts: Array<{
      shift: string;
      start: string;
      end: string;
      kpis: { lines: import("./types").LineKpi[] };
      bottlenecks: { lines: import("./types").LineBottleneck[] };
    }>;
  }>(`/api/shifts/compare?date=${date}`);
}

export function fetchFormulas() {
  return getJson<{
    formulas: Record<string, { name: string; formula: string; denominator?: string; notes?: string }>;
    bottleneck: { rule: string };
  }>("/api/formulas");
}
