// Pure watch-editor form logic — no React imports here (see AGENTS.md). The page owns rendering
// and mutation calls; these functions convert between the wire shape and editable rows.
import type {
  Attribute,
  Criterion,
  CriterionOperator,
  TriggerInput,
  TriggerType,
  Watch,
  WatchPayload,
} from "../api/types.ts";

export type ThresholdKind = "percent" | "value";

export interface CriterionRow {
  attribute: string;
  operator: CriterionOperator;
  value: string;
}

export interface TriggerRow {
  type: TriggerType;
  attribute: string;
  thresholdKind: ThresholdKind;
  threshold: string;
}

export interface WatchFormState {
  name: string;
  concern: string;
  criteria: CriterionRow[];
  triggers: TriggerRow[];
  sources: string[];
}

export const OPERATORS: CriterionOperator[] = ["eq", "ne", "lt", "lte", "gt", "gte"];
export const TRIGGER_TYPES: TriggerType[] = ["new", "drop", "below"];
export const NUMERIC_TYPES: ReadonlySet<string> = new Set(["money", "area", "integer"]);
const INTEGER_TYPES = new Set(["integer"]);

function emptyCriterionRow(): CriterionRow {
  return { attribute: "", operator: "lte", value: "" };
}

function emptyTriggerRow(): TriggerRow {
  return { type: "new", attribute: "", thresholdKind: "value", threshold: "" };
}

export function blankWatchForm(): WatchFormState {
  return {
    name: "",
    concern: "",
    criteria: [emptyCriterionRow()],
    triggers: [emptyTriggerRow()],
    sources: [],
  };
}

export function newCriterionRow(): CriterionRow {
  return emptyCriterionRow();
}

export function newTriggerRow(): TriggerRow {
  return emptyTriggerRow();
}

export function watchFormFromWatch(watch: Watch): WatchFormState {
  const revision = watch.revision;
  return {
    name: revision.name,
    concern: revision.concern,
    sources: watch.subscriptions
      .filter((subscription) => subscription.retired_at === null)
      .map((subscription) => subscription.source_slug),
    criteria: revision.criteria.map((criterion) => ({
      attribute: criterion.attribute,
      operator: criterion.operator,
      value: String(criterion.value),
    })),
    triggers: revision.triggers.map((trigger) =>
      triggerRowFromWire(trigger.type, trigger.attribute, trigger.percent, trigger.value),
    ),
  };
}

function triggerRowFromWire(
  type: TriggerType,
  attribute: string | null,
  percent: number | null,
  value: number | string | null,
): TriggerRow {
  if (type === "new") {
    return { type, attribute: "", thresholdKind: "value", threshold: "" };
  }
  if (type === "drop" && percent !== null) {
    return {
      type,
      attribute: attribute ?? "",
      thresholdKind: "percent",
      threshold: String(percent),
    };
  }
  return {
    type,
    attribute: attribute ?? "",
    thresholdKind: "value",
    threshold: value === null ? "" : String(value),
  };
}

function isNumericType(attribute: Attribute | undefined): boolean {
  return attribute !== undefined && NUMERIC_TYPES.has(attribute.value_type);
}

function parseValue(raw: string, attribute: Attribute | undefined): number | string {
  const trimmed = raw.trim();
  if (attribute !== undefined && NUMERIC_TYPES.has(attribute.value_type)) {
    return Number(trimmed);
  }
  return trimmed;
}

function validateValue(
  raw: string,
  attribute: Attribute | undefined,
  label: string,
  errors: string[],
): void {
  const trimmed = raw.trim();
  if (trimmed === "") {
    errors.push(`${label}: enter a value`);
    return;
  }
  if (attribute === undefined) return;
  if (!NUMERIC_TYPES.has(attribute.value_type)) return;
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed)) {
    errors.push(`${label}: enter a numeric value`);
    return;
  }
  if (INTEGER_TYPES.has(attribute.value_type) && !Number.isInteger(parsed)) {
    errors.push(`${label}: enter an integer value`);
  }
}

export function validateWatchForm(form: WatchFormState, attributes: Attribute[]): string[] {
  const errors: string[] = [];
  const byCode = new Map(attributes.map((attribute) => [attribute.code, attribute]));
  if (form.name.trim() === "") errors.push("name is required");
  if (form.concern.trim() === "") errors.push("concern is required");

  form.criteria.forEach((row, index) => {
    const label = `Criterion ${index + 1}`;
    const attribute = byCode.get(row.attribute);
    if (attribute === undefined) {
      errors.push(`${label}: choose an attribute`);
      return;
    }
    if (!OPERATORS.includes(row.operator)) {
      errors.push(`${label}: choose an operator`);
    }
    if (
      isNumericType(attribute) === false &&
      (row.operator === "lt" ||
        row.operator === "lte" ||
        row.operator === "gt" ||
        row.operator === "gte")
    ) {
      errors.push(`${label}: ordering needs a numeric attribute`);
    }
    validateValue(row.value, attribute, label, errors);
  });

  form.triggers.forEach((row, index) => {
    const label = `Trigger ${index + 1}`;
    if (row.type === "new") return;
    const attribute = byCode.get(row.attribute);
    if (attribute === undefined) {
      errors.push(`${label}: choose an attribute`);
      return;
    }
    if (!isNumericType(attribute)) {
      errors.push(`${label}: choose a numeric attribute`);
      return;
    }
    if (row.threshold.trim() === "") {
      errors.push(`${label}: enter a threshold`);
      return;
    }
    if (row.type === "drop" && row.thresholdKind === "percent") {
      const parsed = Number(row.threshold.trim());
      if (!Number.isFinite(parsed) || parsed <= 0) {
        errors.push(`${label}: enter a positive percent threshold`);
      }
      return;
    }
    validateValue(row.threshold, attribute, label, errors);
    if (row.type === "drop") {
      const parsed = Number(row.threshold.trim());
      if (Number.isFinite(parsed) && parsed <= 0) {
        errors.push(`${label}: enter a positive threshold`);
      }
    }
  });

  return errors;
}

export function buildWatchPayload(form: WatchFormState, attributes: Attribute[]): WatchPayload {
  const byCode = new Map(attributes.map((attribute) => [attribute.code, attribute]));
  const criteria: Criterion[] = form.criteria.map((row) => ({
    attribute: row.attribute,
    operator: row.operator,
    value: parseValue(row.value, byCode.get(row.attribute)),
  }));
  const triggers: TriggerInput[] = form.triggers.map((row) => {
    if (row.type === "new") return { type: "new" };
    const attribute = byCode.get(row.attribute);
    if (row.type === "drop" && row.thresholdKind === "percent") {
      return { type: "drop", attribute: row.attribute, percent: Number(row.threshold.trim()) };
    }
    return {
      type: row.type,
      attribute: row.attribute,
      value: parseValue(row.threshold, attribute),
    };
  });
  return {
    name: form.name.trim(),
    concern: form.concern.trim(),
    criteria,
    triggers,
    sources: [...form.sources],
  };
}
