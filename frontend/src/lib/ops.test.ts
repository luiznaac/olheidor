import { describe, expect, it } from "vitest";
import type { Scan, Subscription, Watch } from "../api/types.ts";
import {
  groupScansByDay,
  latestScanPerSource,
  latestSweepScans,
  nextSweepAt,
  summarizeWatch,
} from "./ops.ts";

function scan(id: number, patch: Partial<Scan>): Scan {
  return {
    id,
    subscription_id: id,
    watch_id: 1,
    watch_name: "Coffee",
    source_slug: "shop-a",
    started_at: "2026-12-28T06:00:00",
    finished_at: "2026-12-28T06:00:41",
    duration_ms: 41200,
    status: "SUCCESS",
    coverage: "COMPLETE",
    hit_count: 0,
    error_message: null,
    ...patch,
  };
}

function subscription(id: number, patch: Partial<Subscription>): Subscription {
  return {
    id,
    watch_id: 1,
    watch_name: "Coffee",
    watch_paused: false,
    source_id: id,
    source_slug: "shop-a",
    source_name: "Shop A",
    state: "active",
    next_scan_at: "2026-12-29T06:00:00",
    retired_at: null,
    created_at: "2026-12-27T05:00:00",
    ...patch,
  };
}

const WATCH: Watch = {
  id: 1,
  paused: false,
  created_at: "2026-12-27T05:00:00",
  updated_at: "2026-12-27T05:00:00",
  revision: {
    id: 1,
    watch_id: 1,
    revision: 1,
    name: "Coffee",
    concern: "coffee",
    criteria: [],
    triggers: [],
    created_at: "2026-12-27T05:00:00",
  },
  subscriptions: [],
};

describe("latestScanPerSource", () => {
  it("keeps the newest scan per source for the requested watch", () => {
    const scans = [
      scan(1, { source_slug: "shop-a", started_at: "2026-12-27T06:00:00" }),
      scan(2, { source_slug: "shop-a", started_at: "2026-12-28T06:00:00" }),
      scan(3, { source_slug: "shop-b", started_at: "2026-12-28T06:01:00" }),
      scan(4, { watch_id: 2, source_slug: "shop-c", started_at: "2026-12-28T06:02:00" }),
    ];

    expect(latestScanPerSource(1, scans).map((item) => item.id)).toEqual([3, 2]);
  });
});

describe("latestSweepScans", () => {
  it("returns only scans from the newest sweep day", () => {
    const scans = [
      scan(1, { started_at: "2026-12-27T06:00:00" }),
      scan(2, { started_at: "2026-12-28T06:00:00" }),
      scan(3, { started_at: "2026-12-28T06:05:00" }),
    ];

    expect(latestSweepScans(scans).map((item) => item.id)).toEqual([2, 3]);
  });

  it("returns an empty list when there are no scans", () => {
    expect(latestSweepScans([])).toEqual([]);
  });
});

describe("summarizeWatch", () => {
  it("counts the latest source scans and subscription states", () => {
    const subscriptions = [
      subscription(1, { state: "active" }),
      subscription(2, { source_slug: "shop-b", state: "paused" }),
      subscription(3, {
        source_slug: "shop-c",
        state: "retired",
        retired_at: "2026-12-20T06:00:00",
      }),
    ];
    const scans = [
      scan(1, { source_slug: "shop-a", hit_count: 2 }),
      scan(2, {
        source_slug: "shop-b",
        started_at: "2026-12-28T06:01:00",
        status: "FAILURE",
        coverage: "PARTIAL",
      }),
    ];

    expect(summarizeWatch(WATCH, subscriptions, scans)).toEqual({
      activeSources: 1,
      pausedSources: 1,
      scannedSources: 2,
      hits: 2,
      failures: 1,
      partials: 1,
      lastScanAt: "2026-12-28T06:01:00",
    });
  });
});

describe("nextSweepAt", () => {
  it("returns the earliest active, unretired clock", () => {
    const subscriptions = [
      subscription(1, { next_scan_at: "2026-12-30T06:00:00" }),
      subscription(2, {
        source_slug: "shop-b",
        state: "paused",
        next_scan_at: "2026-12-29T06:00:00",
      }),
      subscription(3, {
        source_slug: "shop-c",
        retired_at: "2026-12-20T06:00:00",
        next_scan_at: "2026-12-28T06:00:00",
      }),
    ];

    expect(nextSweepAt(subscriptions)).toBe("2026-12-30T06:00:00");
  });

  it("returns null when nothing is scheduled", () => {
    expect(nextSweepAt([])).toBeNull();
  });
});

describe("groupScansByDay", () => {
  it("groups scans under the day they started", () => {
    const groups = groupScansByDay([
      scan(1, { started_at: "2026-12-28T06:00:00" }),
      scan(2, { started_at: "2026-12-27T06:00:00" }),
      scan(3, { started_at: "2026-12-28T06:05:00" }),
    ]);

    expect(groups.map((group) => group.day)).toEqual(["28/12/2026", "27/12/2026"]);
    expect(groups[0].scans.map((item) => item.id)).toEqual([1, 3]);
  });
});
