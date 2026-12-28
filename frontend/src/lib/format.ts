// Pure formatting helpers — no React imports here (see AGENTS.md). This is what gets unit-tested
// in src/lib/**, since these repos don't have component-render tests yet.
import { isIsoDay } from "./dates.ts";

export function formatHealthStatus(isHealthy: boolean): string {
  return isHealthy ? "healthy" : "unhealthy";
}

export function formatDuration(durationMs: number | null): string {
  if (durationMs === null) return "—";
  return `${(durationMs / 1000).toFixed(1)} s`;
}

// Split the ISO day ourselves: `new Date("2026-11-30")` parses as UTC midnight and can render the
// previous day in a negative-offset browser. A non-ISO value echoes back untouched.
export function formatIsoDate(iso: string): string {
  if (!isIsoDay(iso)) return iso;
  const [year, month, day] = iso.split("-");
  return `${day}/${month}/${year}`;
}

// Render an instant in the browser's local time as dd/MM/yyyy HH:mm; an unparseable value passes
// through untouched so a missing timestamp never hides the problem.
export function formatTimestamp(iso: string): string {
  if (iso === "") return iso;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const pad = (value: number) => String(value).padStart(2, "0");
  const day = `${pad(date.getDate())}/${pad(date.getMonth() + 1)}/${date.getFullYear()}`;
  return `${day} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
