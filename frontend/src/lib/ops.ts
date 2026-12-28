import type { Scan, Subscription, Watch } from "../api/types.ts";
import { formatTimestamp } from "./format.ts";

export function latestScanPerSource(watchId: number, scans: Scan[]): Scan[] {
  const latest = new Map<string, Scan>();
  for (const scan of scans) {
    if (scan.watch_id !== watchId) continue;
    const current = latest.get(scan.source_slug);
    if (current === undefined || scan.started_at > current.started_at) {
      latest.set(scan.source_slug, scan);
    }
  }
  return [...latest.values()].sort((left, right) =>
    right.started_at.localeCompare(left.started_at),
  );
}

export function latestSweepScans(scans: Scan[]): Scan[] {
  const newest = scans.reduce<string | null>(
    (latest, scan) => (latest === null || scan.started_at > latest ? scan.started_at : latest),
    null,
  );
  if (newest === null) return [];
  const day = newest.slice(0, 10);
  return scans.filter((scan) => scan.started_at.slice(0, 10) === day);
}

export interface WatchSummary {
  activeSources: number;
  pausedSources: number;
  scannedSources: number;
  hits: number;
  failures: number;
  partials: number;
  lastScanAt: string | null;
}

export function summarizeWatch(
  watch: Watch,
  subscriptions: Subscription[],
  scans: Scan[],
): WatchSummary {
  const watchSubscriptions = subscriptions.filter(
    (subscription) => subscription.watch_id === watch.id && subscription.retired_at === null,
  );
  const latest = latestScanPerSource(watch.id, scans);
  return {
    activeSources: watchSubscriptions.filter((subscription) => subscription.state === "active")
      .length,
    pausedSources: watchSubscriptions.filter((subscription) => subscription.state === "paused")
      .length,
    scannedSources: latest.length,
    hits: latest.reduce((total, scan) => total + scan.hit_count, 0),
    failures: latest.filter((scan) => scan.status === "FAILURE").length,
    partials: latest.filter((scan) => scan.coverage === "PARTIAL").length,
    lastScanAt: latest[0]?.started_at ?? null,
  };
}

export function nextSweepAt(subscriptions: Subscription[]): string | null {
  const clocks = subscriptions
    .filter((subscription) => subscription.state === "active" && subscription.retired_at === null)
    .map((subscription) => subscription.next_scan_at)
    .sort();
  return clocks[0] ?? null;
}

export interface ScanDayGroup {
  day: string;
  scans: Scan[];
}

export function groupScansByDay(scans: Scan[]): ScanDayGroup[] {
  const groups: ScanDayGroup[] = [];
  for (const scan of scans) {
    const day = formatTimestamp(scan.started_at).split(" ")[0] ?? "";
    const existing = groups.find((group) => group.day === day);
    if (existing === undefined) {
      groups.push({ day, scans: [scan] });
    } else {
      existing.scans.push(scan);
    }
  }
  return groups;
}
