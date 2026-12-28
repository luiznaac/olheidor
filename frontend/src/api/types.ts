// Hand-maintained mirror of the backend's edge DTOs — see AGENTS.md and salgadinhos'
// `api-contract` skill. Any DTO change on the backend must update this file in the same commit.

export interface HealthCheckResult {
  service_name: string;
  is_healthy: boolean;
  timestamp: string;
}

export type ValueType = "money" | "area" | "integer" | "text" | "enum";
export type CriterionOperator = "eq" | "ne" | "lt" | "lte" | "gt" | "gte";
export type TriggerType = "new" | "drop" | "below";
export type SubscriptionState = "active" | "paused" | "retired";

export interface Source {
  id: number;
  slug: string;
  name: string;
  platform: string;
}

export interface Attribute {
  id: number;
  code: string;
  label: string;
  value_type: ValueType;
  unit: string | null;
}

export interface Criterion {
  attribute: string;
  operator: CriterionOperator;
  value: number | string;
}

export interface Trigger {
  type: TriggerType;
  attribute: string | null;
  percent: number | null;
  value: number | string | null;
}

export interface TriggerInput {
  type: TriggerType;
  attribute?: string;
  percent?: number;
  value?: number | string;
}

export interface WatchPayload {
  name: string;
  concern: string;
  criteria: Criterion[];
  triggers: TriggerInput[];
  sources: string[];
}

export interface WatchRevision {
  id: number;
  watch_id: number;
  revision: number;
  name: string;
  concern: string;
  criteria: Criterion[];
  triggers: Trigger[];
  created_at: string;
}

export interface Subscription {
  id: number;
  watch_id: number;
  watch_name: string;
  watch_paused: boolean;
  source_id: number;
  source_slug: string;
  source_name: string;
  state: SubscriptionState;
  next_scan_at: string;
  retired_at: string | null;
  created_at: string;
}

export interface Watch {
  id: number;
  paused: boolean;
  created_at: string;
  updated_at: string;
  revision: WatchRevision;
  subscriptions: Subscription[];
}

export interface Scan {
  id: number;
  subscription_id: number;
  watch_id: number;
  watch_name: string;
  source_slug: string;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  status: string;
  coverage: string | null;
  hit_count: number;
  error_message: string | null;
}
