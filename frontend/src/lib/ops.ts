import type { Scan, Subscription, Watch } from "../api/types.ts";
import { formatDay } from "./format.ts";

export type ScanTone = "failure" | "partial" | "ok";

export function scanTone(scan: Scan): ScanTone {
  if (scan.status === "FAILURE") return "failure";
  if (scan.coverage === "PARTIAL") return "partial";
  return "ok";
}

export interface ScanTotals {
  count: number;
  hits: number;
  failures: number;
  partials: number;
  watches: number;
}

export function summarizeScans(scans: Scan[]): ScanTotals {
  return {
    count: scans.length,
    hits: scans.reduce((total, scan) => total + scan.hit_count, 0),
    failures: scans.filter((scan) => scan.status === "FAILURE").length,
    partials: scans.filter((scan) => scan.coverage === "PARTIAL").length,
    watches: new Set(scans.map((scan) => scan.watch_id)).size,
  };
}

export interface SubscriptionTotals {
  active: number;
  paused: number;
  retired: number;
}

export function summarizeSubscriptions(subscriptions: Subscription[]): SubscriptionTotals {
  return {
    active: subscriptions.filter((subscription) => subscription.state === "active").length,
    paused: subscriptions.filter((subscription) => subscription.state === "paused").length,
    retired: subscriptions.filter((subscription) => subscription.state === "retired").length,
  };
}

function instantValue(iso: string): number {
  const time = Date.parse(iso);
  return Number.isNaN(time) ? 0 : time;
}

export function latestScanPerSource(watchId: number, scans: Scan[]): Scan[] {
  const latest = new Map<string, Scan>();
  for (const scan of scans) {
    if (scan.watch_id !== watchId) continue;
    const current = latest.get(scan.source_slug);
    if (current === undefined || instantValue(scan.started_at) > instantValue(current.started_at)) {
      latest.set(scan.source_slug, scan);
    }
  }
  return [...latest.values()].sort(
    (left, right) => instantValue(right.started_at) - instantValue(left.started_at),
  );
}

export function latestSweepScans(scans: Scan[]): Scan[] {
  const newest = scans.reduce<Scan | null>(
    (latest, scan) =>
      latest === null || instantValue(scan.started_at) > instantValue(latest.started_at)
        ? scan
        : latest,
    null,
  );
  if (newest === null) return [];
  const day = formatDay(newest.started_at);
  return scans.filter((scan) => formatDay(scan.started_at) === day);
}

export interface SourceStatus {
  sourceSlug: string;
  scan: Scan | null;
}

export function watchSourceStatuses(
  watch: Watch,
  subscriptions: Subscription[],
  scans: Scan[],
): SourceStatus[] {
  const latest = new Map(
    latestScanPerSource(watch.id, scans).map((scan) => [scan.source_slug, scan]),
  );
  return subscriptions
    .filter(
      (subscription) => subscription.watch_id === watch.id && subscription.retired_at === null,
    )
    .map((subscription) => subscription.source_slug)
    .sort((left, right) => left.localeCompare(right))
    .map((sourceSlug) => ({
      sourceSlug,
      scan: latest.get(sourceSlug) ?? null,
    }));
}

export function latestScansForWatch(
  watch: Watch,
  subscriptions: Subscription[],
  scans: Scan[],
): Scan[] {
  const currentSources = new Set(
    subscriptions
      .filter(
        (subscription) => subscription.watch_id === watch.id && subscription.retired_at === null,
      )
      .map((subscription) => subscription.source_slug),
  );
  return latestScanPerSource(watch.id, scans).filter((scan) =>
    currentSources.has(scan.source_slug),
  );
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
  const latest = latestScansForWatch(watch, subscriptions, scans);
  const scansSummary = summarizeScans(latest);
  return {
    activeSources: watchSubscriptions.filter((subscription) => subscription.state === "active")
      .length,
    pausedSources: watchSubscriptions.filter((subscription) => subscription.state === "paused")
      .length,
    scannedSources: latest.length,
    hits: scansSummary.hits,
    failures: scansSummary.failures,
    partials: scansSummary.partials,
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
    const day = formatDay(scan.started_at);
    const existing = groups.find((group) => group.day === day);
    if (existing === undefined) {
      groups.push({ day, scans: [scan] });
    } else {
      existing.scans.push(scan);
    }
  }
  return groups;
}
