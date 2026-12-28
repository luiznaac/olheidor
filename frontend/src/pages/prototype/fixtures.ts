// PROTOTYPE ONLY — realistic demo data so the UI variants can be judged without booting MySQL
// and the backend. Live API data wins whenever the queries return it.
import type {
  Attribute,
  HealthCheckResult,
  Scan,
  Source,
  Subscription,
  Watch,
  WatchRevision,
} from "../../api/types.ts";

export const PROTOTYPE_SOURCES: Source[] = [
  { id: 1, slug: "sydra", name: "Sydra", platform: "nuvemshop" },
  { id: 2, slug: "veraz", name: "Veraz", platform: "nuvemshop" },
  { id: 3, slug: "kafe", name: "Kafé", platform: "nuvemshop" },
  { id: 4, slug: "bixo", name: "Bixo", platform: "nuvemshop" },
  { id: 5, slug: "cafezices", name: "Cafezices", platform: "nuvemshop" },
  { id: 6, slug: "elizabete", name: "Elizabete", platform: "nuvemshop" },
  { id: 7, slug: "noname", name: "No Name", platform: "nuvemshop" },
  { id: 8, slug: "royalty", name: "Royalty", platform: "nuvemshop" },
  { id: 9, slug: "astral", name: "Astral", platform: "nuvemshop" },
  { id: 10, slug: "ayo", name: "Ayó", platform: "nuvemshop" },
  { id: 11, slug: "muffato", name: "Muffato", platform: "vtex" },
  { id: 12, slug: "festval", name: "Festval", platform: "vtex" },
  { id: 13, slug: "una", name: "UNA", platform: "pipeimob" },
  { id: 14, slug: "chavesnamao", name: "Chaves na Mão", platform: "chavesnamao" },
];

export const PROTOTYPE_ATTRIBUTES: Attribute[] = [
  { id: 1, code: "price", label: "Price", value_type: "money", unit: "BRL" },
  { id: 2, code: "list_price", label: "List price", value_type: "money", unit: "BRL" },
  { id: 3, code: "area", label: "Private area", value_type: "area", unit: "m2" },
  { id: 4, code: "rooms", label: "Rooms", value_type: "integer", unit: null },
  { id: 5, code: "neighbourhood", label: "Neighbourhood", value_type: "enum", unit: null },
  { id: 6, code: "category", label: "Category", value_type: "enum", unit: null },
];

const COFFEE_SLUGS = PROTOTYPE_SOURCES.filter((source) => source.platform === "nuvemshop").map(
  (source) => source.slug,
);

const coffeeRevision3: WatchRevision = {
  id: 101,
  watch_id: 1,
  revision: 3,
  name: "Coffee beans under R$ 120",
  concern: "Specialty coffee",
  criteria: [
    { attribute: "price", operator: "lte", value: 120 },
    { attribute: "category", operator: "ne", value: "kits" },
  ],
  triggers: [
    { type: "new", attribute: null, percent: null, value: null },
    { type: "drop", attribute: "price", percent: 10, value: null },
    { type: "below", attribute: "price", percent: null, value: 120 },
  ],
  created_at: "2026-12-22T15:45:00Z",
};

const coffeeRevision2: WatchRevision = {
  id: 100,
  watch_id: 1,
  revision: 2,
  name: "Coffee under R$ 130",
  concern: "Specialty coffee",
  criteria: [
    { attribute: "price", operator: "lte", value: 130 },
    { attribute: "category", operator: "ne", value: "kits" },
  ],
  triggers: [
    { type: "new", attribute: null, percent: null, value: null },
    { type: "drop", attribute: "price", percent: 10, value: null },
  ],
  created_at: "2026-12-10T09:30:00Z",
};

const coffeeRevision1: WatchRevision = {
  id: 99,
  watch_id: 1,
  revision: 1,
  name: "Coffee under R$ 120",
  concern: "Specialty coffee",
  criteria: [{ attribute: "price", operator: "lte", value: 120 }],
  triggers: [
    { type: "new", attribute: null, percent: null, value: null },
    { type: "below", attribute: "price", percent: null, value: 120 },
  ],
  created_at: "2026-11-02T10:12:00Z",
};

export const PROTOTYPE_REVISIONS: WatchRevision[] = [
  coffeeRevision1,
  coffeeRevision2,
  coffeeRevision3,
];

const staplesRevision: WatchRevision = {
  id: 102,
  watch_id: 2,
  revision: 2,
  name: "Supermarket staples",
  concern: "Pantry restock",
  criteria: [{ attribute: "category", operator: "eq", value: "Mercearia" }],
  triggers: [
    { type: "new", attribute: null, percent: null, value: null },
    { type: "drop", attribute: "price", percent: 15, value: null },
  ],
  created_at: "2026-12-18T11:20:00Z",
};

const apartmentRevision: WatchRevision = {
  id: 103,
  watch_id: 3,
  revision: 1,
  name: "Two-bedroom in Água Verde",
  concern: "Apartment hunt",
  criteria: [
    { attribute: "neighbourhood", operator: "eq", value: "Água Verde" },
    { attribute: "price", operator: "lte", value: 650000 },
    { attribute: "area", operator: "gte", value: 70 },
    { attribute: "rooms", operator: "gte", value: 2 },
  ],
  triggers: [{ type: "new", attribute: null, percent: null, value: null }],
  created_at: "2026-12-01T18:05:00Z",
};

const NEXT_SCAN = "2026-12-29T06:00:00Z";

function makeSubscription(
  id: number,
  watchId: number,
  watchName: string,
  watchPaused: boolean,
  source: Source,
  state: Subscription["state"],
): Subscription {
  return {
    id,
    watch_id: watchId,
    watch_name: watchName,
    watch_paused: watchPaused,
    source_id: source.id,
    source_slug: source.slug,
    source_name: source.name,
    state,
    next_scan_at: NEXT_SCAN,
    retired_at: state === "retired" ? "2026-12-20T06:00:00Z" : null,
    created_at: "2026-11-02T10:12:00Z",
  };
}

const coffeeSubscriptions = COFFEE_SLUGS.map((slug, index) => {
  const source = PROTOTYPE_SOURCES.find((item) => item.slug === slug);
  if (source === undefined) throw new Error(`missing fixture source ${slug}`);
  return makeSubscription(
    1 + index,
    1,
    coffeeRevision3.name,
    false,
    source,
    slug === "ayo" ? "paused" : "active",
  );
});

const staplesSubscriptions = ["muffato", "festval"].map((slug, index) => {
  const source = PROTOTYPE_SOURCES.find((item) => item.slug === slug);
  if (source === undefined) throw new Error(`missing fixture source ${slug}`);
  return makeSubscription(11 + index, 2, staplesRevision.name, true, source, "paused");
});

const apartmentSubscriptions = ["una", "chavesnamao"].map((slug, index) => {
  const source = PROTOTYPE_SOURCES.find((item) => item.slug === slug);
  if (source === undefined) throw new Error(`missing fixture source ${slug}`);
  return makeSubscription(13 + index, 3, apartmentRevision.name, false, source, "active");
});

export const PROTOTYPE_SUBSCRIPTIONS: Subscription[] = [
  ...coffeeSubscriptions,
  ...staplesSubscriptions,
  ...apartmentSubscriptions,
];

export const PROTOTYPE_WATCH: Watch = {
  id: 1,
  paused: false,
  created_at: "2026-11-02T10:12:00Z",
  updated_at: coffeeRevision3.created_at,
  revision: coffeeRevision3,
  subscriptions: coffeeSubscriptions,
};

export const PROTOTYPE_WATCHES: Watch[] = [
  PROTOTYPE_WATCH,
  {
    id: 2,
    paused: true,
    created_at: "2026-11-02T10:12:00Z",
    updated_at: staplesRevision.created_at,
    revision: staplesRevision,
    subscriptions: staplesSubscriptions,
  },
  {
    id: 3,
    paused: false,
    created_at: "2026-12-01T18:05:00Z",
    updated_at: apartmentRevision.created_at,
    revision: apartmentRevision,
    subscriptions: apartmentSubscriptions,
  },
];

export const PROTOTYPE_HEALTH: HealthCheckResult[] = [{ name: "mysql", is_healthy: true }];

function scan(
  id: number,
  subscription: Subscription,
  startedAt: string,
  durationSeconds: number,
  status: Scan["status"],
  coverage: Scan["coverage"],
  hitCount: number,
  errorMessage: string | null = null,
): Scan {
  const start = new Date(startedAt);
  return {
    id,
    subscription_id: subscription.id,
    watch_id: subscription.watch_id,
    watch_name: subscription.watch_name,
    source_slug: subscription.source_slug,
    started_at: startedAt,
    finished_at: new Date(start.getTime() + durationSeconds * 1000).toISOString(),
    duration_ms: durationSeconds * 1000,
    status,
    coverage,
    hit_count: hitCount,
    error_message: errorMessage,
  };
}

const bySlug = (slug: string): Subscription => {
  const found = PROTOTYPE_SUBSCRIPTIONS.find((item) => item.source_slug === slug);
  if (found === undefined) throw new Error(`missing fixture subscription ${slug}`);
  return found;
};

export const PROTOTYPE_SCANS: Scan[] = [
  scan(29, bySlug("sydra"), "2026-12-28T06:00:00Z", 41.2, "SUCCESS", "COMPLETE", 2),
  scan(28, bySlug("veraz"), "2026-12-28T06:00:45Z", 52.3, "SUCCESS", "COMPLETE", 1),
  scan(27, bySlug("kafe"), "2026-12-28T06:01:41Z", 38.7, "SUCCESS", "COMPLETE", 0),
  scan(26, bySlug("bixo"), "2026-12-28T06:02:22Z", 61.1, "SUCCESS", "COMPLETE", 3),
  scan(25, bySlug("cafezices"), "2026-12-28T06:03:26Z", 44.8, "SUCCESS", "COMPLETE", 1),
  scan(24, bySlug("elizabete"), "2026-12-28T06:04:14Z", 39.2, "SUCCESS", "COMPLETE", 0),
  scan(23, bySlug("noname"), "2026-12-28T06:04:56Z", 41.5, "SUCCESS", "COMPLETE", 0),
  scan(
    22,
    bySlug("royalty"),
    "2026-12-28T06:05:40Z",
    180,
    "FAILURE",
    "PARTIAL",
    0,
    "scan deadline exceeded after 180 s",
  ),
  scan(21, bySlug("astral"), "2026-12-28T06:08:44Z", 47.6, "SUCCESS", "COMPLETE", 2),
  scan(20, bySlug("ayo"), "2026-12-28T06:09:34Z", 50.3, "SUCCESS", "COMPLETE", 0),
  scan(19, bySlug("una"), "2026-12-28T06:10:30Z", 62.3, "SUCCESS", "COMPLETE", 4),
  scan(18, bySlug("chavesnamao"), "2026-12-28T06:11:36Z", 74.8, "SUCCESS", "PARTIAL", 2),
  scan(17, bySlug("muffato"), "2026-12-27T06:00:00Z", 55.1, "SUCCESS", "COMPLETE", 2),
  scan(16, bySlug("festval"), "2026-12-27T06:01:00Z", 48.2, "SUCCESS", "COMPLETE", 0),
  scan(15, bySlug("royalty"), "2026-12-27T06:02:00Z", 41.8, "SUCCESS", "COMPLETE", 1),
  scan(
    14,
    bySlug("una"),
    "2026-12-27T06:03:00Z",
    180,
    "FAILURE",
    "PARTIAL",
    0,
    "HTTP 503 from portal",
  ),
  scan(13, bySlug("chavesnamao"), "2026-12-27T06:06:05Z", 70.2, "SUCCESS", "COMPLETE", 3),
];
