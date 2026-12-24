export function pct(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${(value * 100).toFixed(1)}%`;
}

export function num(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined) return "—";
  return value.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function plantTime(iso: string | null | undefined, timeZone = "America/Chicago"): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-US", {
    timeZone,
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

export function isoHoursAgo(hours: number, from = new Date()): string {
  return new Date(from.getTime() - hours * 3600_000).toISOString();
}

export function statusLabel(status: string): string {
  return status.replace("_", " ");
}
