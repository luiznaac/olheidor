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

function parseInstant(iso: string): Date | null {
  if (iso === "") return null;
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? null : date;
}

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

function renderDay(date: Date): string {
  return `${pad(date.getDate())}/${pad(date.getMonth() + 1)}/${date.getFullYear()}`;
}

function renderTime(date: Date): string {
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

// Render an instant in the browser's local time as dd/MM/yyyy HH:mm; an unparseable value passes
// through untouched so a missing timestamp never hides the problem.
export function formatTimestamp(iso: string): string {
  const date = parseInstant(iso);
  return date === null ? iso : `${renderDay(date)} ${renderTime(date)}`;
}

export function formatDay(iso: string): string {
  const date = parseInstant(iso);
  return date === null ? iso : renderDay(date);
}

export function formatTime(iso: string): string {
  const date = parseInstant(iso);
  return date === null ? iso : renderTime(date);
}
