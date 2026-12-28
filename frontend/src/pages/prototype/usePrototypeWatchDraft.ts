// PROTOTYPE ONLY — shared stateful draft logic for the watch-editor UI variants.
import { useState } from "react";
import type { Attribute, CriterionOperator, TriggerType } from "../../api/types.ts";
import {
  buildWatchPayload,
  type CriterionRow,
  NUMERIC_TYPES,
  newCriterionRow,
  newTriggerRow,
  type TriggerRow,
  validateWatchForm,
  type WatchFormState,
} from "../../lib/watchForm.ts";

export interface EditableCriterionRow extends CriterionRow {
  key: number;
}

export interface EditableTriggerRow extends TriggerRow {
  key: number;
}

export interface EditableWatchDraft {
  name: string;
  concern: string;
  criteria: EditableCriterionRow[];
  triggers: EditableTriggerRow[];
  sources: string[];
}

function toEditable(initial: WatchFormState): EditableWatchDraft {
  let nextKey = 0;
  return {
    name: initial.name,
    concern: initial.concern,
    sources: [...initial.sources],
    criteria: initial.criteria.map((row) => ({ ...row, key: ++nextKey })),
    triggers: initial.triggers.map((row) => ({ ...row, key: ++nextKey })),
  };
}

function nextRowKey(draft: EditableWatchDraft): number {
  const keys = [...draft.criteria.map((row) => row.key), ...draft.triggers.map((row) => row.key)];
  return keys.length === 0 ? 1 : Math.max(...keys) + 1;
}

export function usePrototypeWatchDraft(initial: WatchFormState) {
  const [draft, setDraft] = useState<EditableWatchDraft>(() => toEditable(initial));

  function setName(name: string) {
    setDraft((previous) => ({ ...previous, name }));
  }

  function setConcern(concern: string) {
    setDraft((previous) => ({ ...previous, concern }));
  }

  function updateCriterion(key: number, patch: Partial<CriterionRow>) {
    setDraft((previous) => ({
      ...previous,
      criteria: previous.criteria.map((row) => (row.key === key ? { ...row, ...patch } : row)),
    }));
  }

  function addCriterion() {
    setDraft((previous) => ({
      ...previous,
      criteria: [...previous.criteria, { ...newCriterionRow(), key: nextRowKey(previous) }],
    }));
  }

  function removeCriterion(key: number) {
    setDraft((previous) => ({
      ...previous,
      criteria: previous.criteria.filter((row) => row.key !== key),
    }));
  }

  function updateTrigger(key: number, patch: Partial<TriggerRow>) {
    setDraft((previous) => ({
      ...previous,
      triggers: previous.triggers.map((row) => (row.key === key ? { ...row, ...patch } : row)),
    }));
  }

  function changeTriggerType(key: number, type: TriggerType) {
    setDraft((previous) => ({
      ...previous,
      triggers: previous.triggers.map((row) =>
        row.key === key
          ? {
              ...row,
              type,
              attribute: type === "new" ? "" : row.attribute,
              thresholdKind: type === "below" ? "value" : row.thresholdKind,
              threshold: type === "new" ? "" : row.threshold,
            }
          : row,
      ),
    }));
  }

  function addTrigger() {
    setDraft((previous) => ({
      ...previous,
      triggers: [...previous.triggers, { ...newTriggerRow(), key: nextRowKey(previous) }],
    }));
  }

  function removeTrigger(key: number) {
    setDraft((previous) => ({
      ...previous,
      triggers: previous.triggers.filter((row) => row.key !== key),
    }));
  }

  function toggleSource(slug: string) {
    setDraft((previous) => ({
      ...previous,
      sources: previous.sources.includes(slug)
        ? previous.sources.filter((item) => item !== slug)
        : [...previous.sources, slug],
    }));
  }

  function numericAttributes(attributes: Attribute[]): Attribute[] {
    return attributes.filter((attribute) => NUMERIC_TYPES.has(attribute.value_type));
  }

  return {
    draft,
    setName,
    setConcern,
    updateCriterion,
    addCriterion,
    removeCriterion,
    updateTrigger,
    changeTriggerType,
    addTrigger,
    removeTrigger,
    toggleSource,
    numericAttributes,
  };
}

export function attributeLabel(attributes: Attribute[], code: string): string {
  return attributes.find((attribute) => attribute.code === code)?.label ?? code;
}

export function criterionSentence(
  attributes: Attribute[],
  attribute: string,
  operator: CriterionOperator,
  value: string | number,
): string {
  const label = attributeLabel(attributes, attribute || "…");
  const valueLabel = String(value) === "" ? "…" : String(value);
  return `${label} ${operator} ${valueLabel}`;
}

export function triggerSentence(attributes: Attribute[], trigger: TriggerRow): string {
  if (trigger.type === "new") return "anything new appears";
  if (trigger.type === "drop") {
    const unit = trigger.thresholdKind === "percent" ? "%" : "";
    return `${attributeLabel(attributes, trigger.attribute || "…")} drops by ${trigger.threshold || "…"}${unit}`;
  }
  return `${attributeLabel(attributes, trigger.attribute || "…")} falls below ${trigger.threshold || "…"}`;
}

export function draftPayload(draft: EditableWatchDraft, attributes: Attribute[]) {
  const form: WatchFormState = {
    name: draft.name,
    concern: draft.concern,
    criteria: draft.criteria.map((row) => ({
      attribute: row.attribute,
      operator: row.operator,
      value: row.value,
    })),
    triggers: draft.triggers.map((row) => ({
      type: row.type,
      attribute: row.attribute,
      thresholdKind: row.thresholdKind,
      threshold: row.threshold,
    })),
    sources: draft.sources,
  };
  return {
    errors: validateWatchForm(form, attributes),
    payload: buildWatchPayload(form, attributes),
  };
}
