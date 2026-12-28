import { describe, expect, it } from "vitest";
import {
  formatDay,
  formatDuration,
  formatHealthStatus,
  formatIsoDate,
  formatTime,
  formatTimestamp,
} from "./format.ts";

describe("formatHealthStatus", () => {
  it("formats a healthy result", () => {
    expect(formatHealthStatus(true)).toBe("healthy");
  });

  it("formats an unhealthy result", () => {
    expect(formatHealthStatus(false)).toBe("unhealthy");
  });
});

describe("formatDuration", () => {
  it("renders milliseconds as seconds with one decimal", () => {
    expect(formatDuration(41200)).toBe("41.2 s");
  });

  it("renders a missing duration as a dash", () => {
    expect(formatDuration(null)).toBe("—");
  });
});

describe("formatIsoDate", () => {
  it("renders an ISO day in the Brazilian day-first order", () => {
    expect(formatIsoDate("2026-01-09")).toBe("09/01/2026");
  });

  it("passes a value that is not an ISO day through untouched", () => {
    expect(formatIsoDate("n/a")).toBe("n/a");
  });

  it("renders an empty value as empty", () => {
    expect(formatIsoDate("")).toBe("");
  });
});

describe("formatTimestamp", () => {
  it("renders a timestamp day-first with hours and minutes", () => {
    expect(formatTimestamp("2026-12-27T06:05:00")).toBe("27/12/2026 06:05");
  });

  it("passes an unparseable timestamp through untouched", () => {
    expect(formatTimestamp("not-a-date")).toBe("not-a-date");
  });

  it("renders an empty timestamp as empty", () => {
    expect(formatTimestamp("")).toBe("");
  });
});

describe("formatDay", () => {
  it("renders the local day of a timestamp in day-first order", () => {
    expect(formatDay("2026-12-27T06:05:00")).toBe("27/12/2026");
  });

  it("passes an unparseable timestamp through untouched", () => {
    expect(formatDay("not-a-date")).toBe("not-a-date");
  });
});

describe("formatTime", () => {
  it("renders the local hours and minutes of a timestamp", () => {
    expect(formatTime("2026-12-27T06:05:00")).toBe("06:05");
  });

  it("passes an unparseable timestamp through untouched", () => {
    expect(formatTime("not-a-date")).toBe("not-a-date");
  });
});
