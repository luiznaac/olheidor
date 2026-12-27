import { describe, expect, it } from "vitest";
import type { Attribute, Watch } from "../api/types.ts";
import {
  blankWatchForm,
  buildWatchPayload,
  validateWatchForm,
  watchFormFromWatch,
} from "./watchForm.ts";

const ATTRIBUTES: Attribute[] = [
  { id: 1, code: "price", label: "Price", value_type: "money", unit: "BRL" },
  { id: 2, code: "rooms", label: "Rooms", value_type: "integer", unit: null },
  { id: 3, code: "neighbourhood", label: "Neighbourhood", value_type: "enum", unit: null },
];

const WATCH: Watch = {
  id: 7,
  paused: false,
  created_at: "2026-12-27T05:00:00+00:00",
  updated_at: "2026-12-27T05:00:00+00:00",
  revision: {
    id: 9,
    watch_id: 7,
    revision: 2,
    name: "Coffee beans",
    concern: "coffee",
    criteria: [
      { attribute: "price", operator: "lte", value: 80 },
      { attribute: "rooms", operator: "gte", value: 2 },
    ],
    triggers: [
      { type: "new", attribute: null, percent: null, value: null },
      { type: "drop", attribute: "price", percent: 10, value: null },
      { type: "below", attribute: "price", percent: null, value: 50 },
    ],
    created_at: "2026-12-27T05:00:00+00:00",
  },
  subscriptions: [
    {
      id: 1,
      watch_id: 7,
      watch_name: "Coffee beans",
      watch_paused: false,
      source_id: 1,
      source_slug: "shop-a",
      source_name: "Shop A",
      state: "active",
      next_scan_at: "2026-12-28T06:00:00+00:00",
      retired_at: null,
      created_at: "2026-12-27T05:00:00+00:00",
    },
    {
      id: 2,
      watch_id: 7,
      watch_name: "Coffee beans",
      watch_paused: false,
      source_id: 2,
      source_slug: "shop-b",
      source_name: "Shop B",
      state: "retired",
      next_scan_at: "2026-12-28T06:00:00+00:00",
      retired_at: "2026-12-27T06:00:00+00:00",
      created_at: "2026-12-27T05:00:00+00:00",
    },
  ],
};

describe("blankWatchForm", () => {
  it("starts with one empty criterion and one new trigger", () => {
    const form = blankWatchForm();

    expect(form.name).toBe("");
    expect(form.concern).toBe("");
    expect(form.sources).toEqual([]);
    expect(form.criteria).toEqual([{ attribute: "", operator: "lte", value: "" }]);
    expect(form.triggers).toEqual([
      { type: "new", attribute: "", thresholdKind: "value", threshold: "" },
    ]);
  });
});

describe("watchFormFromWatch", () => {
  it("hydrates the current revision and active sources into editable rows", () => {
    const form = watchFormFromWatch(WATCH);

    expect(form.name).toBe("Coffee beans");
    expect(form.concern).toBe("coffee");
    expect(form.sources).toEqual(["shop-a"]);
    expect(form.criteria).toEqual([
      { attribute: "price", operator: "lte", value: "80" },
      { attribute: "rooms", operator: "gte", value: "2" },
    ]);
    expect(form.triggers).toEqual([
      { type: "new", attribute: "", thresholdKind: "value", threshold: "" },
      { type: "drop", attribute: "price", thresholdKind: "percent", threshold: "10" },
      { type: "below", attribute: "price", thresholdKind: "value", threshold: "50" },
    ]);
  });
});

describe("validateWatchForm", () => {
  it("accepts a complete watch definition", () => {
    expect(validateWatchForm(watchFormFromWatch(WATCH), ATTRIBUTES)).toEqual([]);
  });

  it("reports incomplete rows and wrong value shapes", () => {
    const form = {
      name: " ",
      concern: "",
      sources: ["shop-a"],
      criteria: [{ attribute: "price", operator: "lte" as const, value: "cheap" }],
      triggers: [
        { type: "below" as const, attribute: "", thresholdKind: "value" as const, threshold: "" },
        {
          type: "drop" as const,
          attribute: "price",
          thresholdKind: "percent" as const,
          threshold: "",
        },
      ],
    };

    const errors = validateWatchForm(form, ATTRIBUTES);

    expect(errors.some((error) => error.includes("name"))).toBe(true);
    expect(errors.some((error) => error.includes("concern"))).toBe(true);
    expect(errors.some((error) => error.includes("numeric"))).toBe(true);
    expect(errors.some((error) => error.includes("attribute"))).toBe(true);
    expect(errors.some((error) => error.includes("threshold"))).toBe(true);
  });

  it("rejects a non-positive drop value threshold", () => {
    const form = {
      name: "Coffee beans",
      concern: "coffee",
      sources: ["shop-a"],
      criteria: [],
      triggers: [
        {
          type: "drop" as const,
          attribute: "price",
          thresholdKind: "value" as const,
          threshold: "0",
        },
      ],
    };

    expect(validateWatchForm(form, ATTRIBUTES).some((error) => error.includes("positive"))).toBe(
      true,
    );
  });
});

describe("buildWatchPayload", () => {
  it("converts rows to the backend wire shape", () => {
    const form = {
      name: "  Coffee beans ",
      concern: " coffee ",
      sources: ["shop-a", "shop-b"],
      criteria: [
        { attribute: "price", operator: "lte" as const, value: "80.5" },
        { attribute: "neighbourhood", operator: "eq" as const, value: "Centro" },
      ],
      triggers: [
        {
          type: "new" as const,
          attribute: "price",
          thresholdKind: "value" as const,
          threshold: "9",
        },
        {
          type: "drop" as const,
          attribute: "price",
          thresholdKind: "percent" as const,
          threshold: "10",
        },
        {
          type: "drop" as const,
          attribute: "rooms",
          thresholdKind: "value" as const,
          threshold: "1",
        },
        {
          type: "below" as const,
          attribute: "price",
          thresholdKind: "value" as const,
          threshold: "50",
        },
      ],
    };

    expect(buildWatchPayload(form, ATTRIBUTES)).toEqual({
      name: "Coffee beans",
      concern: "coffee",
      sources: ["shop-a", "shop-b"],
      criteria: [
        { attribute: "price", operator: "lte", value: 80.5 },
        { attribute: "neighbourhood", operator: "eq", value: "Centro" },
      ],
      triggers: [
        { type: "new" },
        { type: "drop", attribute: "price", percent: 10 },
        { type: "drop", attribute: "rooms", value: 1 },
        { type: "below", attribute: "price", value: 50 },
      ],
    });
  });
});
