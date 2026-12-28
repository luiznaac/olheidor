// PROTOTYPE ONLY — three radical layouts for the watch editor. Switch with ?variant=A|B|C.
import { useState } from "react";
import type {
  Attribute,
  Source,
  TriggerType,
  WatchPayload,
  WatchRevision,
} from "../../api/types.ts";
import { formatTimestamp } from "../../lib/format.ts";
import { OPERATORS, TRIGGER_TYPES, type WatchFormState } from "../../lib/watchForm.ts";
import {
  attributeLabel,
  draftPayload,
  type EditableWatchDraft,
  usePrototypeWatchDraft,
} from "./usePrototypeWatchDraft.ts";

export interface WatchEditorVariantProps {
  mode: "new" | "edit";
  initial: WatchFormState;
  sources: Source[];
  attributes: Attribute[];
  revisions: WatchRevision[];
}

export type WatchEditorVariantKey = "A" | "B" | "C";

export const WATCH_EDITOR_VARIANTS: { key: WatchEditorVariantKey; name: string }[] = [
  { key: "A", name: "Workbench" },
  { key: "B", name: "Sentence composer" },
  { key: "C", name: "Step wizard" },
];

const inputClass =
  "rounded border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-100 focus:border-amber-400 focus:outline-none";
const subtleClass = "text-xs text-slate-500";

function useStubSave(draft: EditableWatchDraft, attributes: Attribute[]) {
  const [outcome, setOutcome] = useState<{ errors: string[]; saved: WatchPayload | null } | null>(
    null,
  );

  function save() {
    const { errors, payload } = draftPayload(draft, attributes);
    setOutcome(errors.length > 0 ? { errors, saved: null } : { errors: [], saved: payload });
  }

  return { outcome, save };
}

function OutcomeNote({
  outcome,
}: {
  outcome: { errors: string[]; saved: WatchPayload | null } | null;
}) {
  if (outcome === null) {
    return <p className={subtleClass}>Prototype stub — saving only updates local state.</p>;
  }
  if (outcome.errors.length > 0) {
    return (
      <ul className="list-inside list-disc space-y-0.5 text-xs text-rose-300">
        {outcome.errors.map((error) => (
          <li key={error}>{error}</li>
        ))}
      </ul>
    );
  }
  return (
    <p className="text-xs text-emerald-300">
      Saved to local state only (prototype) — payload has {outcome.saved?.criteria.length ?? 0}{" "}
      criteria, {outcome.saved?.triggers.length ?? 0} triggers and{" "}
      {outcome.saved?.sources.length ?? 0} sources.
    </p>
  );
}

function RevisionRows({
  revisions,
  currentRevisionId,
}: {
  revisions: WatchRevision[];
  currentRevisionId: number | null;
}) {
  const newestFirst = revisions.slice().sort((left, right) => right.revision - left.revision);
  return (
    <ol className="space-y-2">
      {newestFirst.map((revision) => (
        <li key={revision.id} className="flex items-start justify-between gap-2 text-xs">
          <div>
            <p className="text-slate-200">
              v{revision.revision} · {revision.name}
            </p>
            <p className="text-slate-500">
              {revision.criteria.length} criteria · {revision.triggers.length} triggers
            </p>
          </div>
          <div className="text-right text-slate-500">
            <p>{formatTimestamp(revision.created_at)}</p>
            {revision.id === currentRevisionId && <p className="text-amber-300">current</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}

// ---------------------------------------------------------------------------------------------
// Variant A — workbench: builder on the left, sticky live preview + revision rail on the right.
// ---------------------------------------------------------------------------------------------

export function WatchEditorVariantA(props: WatchEditorVariantProps) {
  const {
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
  } = usePrototypeWatchDraft(props.initial);
  const { outcome, save } = useStubSave(draft, props.attributes);
  const numeric = numericAttributes(props.attributes);
  const live = draftPayload(draft, props.attributes);
  const selectedSources = props.sources.filter((source) => draft.sources.includes(source.slug));
  const currentRevisionId = props.mode === "edit" ? (props.revisions.at(-1)?.id ?? null) : null;

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="space-y-4">
        <header>
          <p className="text-xs uppercase tracking-[0.2em] text-amber-400/80">
            Watch editor · {props.mode === "new" ? "new watch" : "edit watch"}
          </p>
          <h1 className="mt-1 text-xl font-semibold text-slate-100">
            {props.mode === "new" ? "Build a watch" : `Editing ${props.initial.name}`}
          </h1>
        </header>

        <section className="space-y-6 rounded-xl border border-slate-800 bg-slate-900 p-5">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1 text-xs text-slate-400">
              Name
              <input
                value={draft.name}
                onChange={(event) => setName(event.target.value)}
                className={inputClass}
                placeholder="Coffee beans under R$ 120"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-slate-400">
              Concern
              <input
                value={draft.concern}
                onChange={(event) => setConcern(event.target.value)}
                className={inputClass}
                placeholder="Specialty coffee"
              />
            </label>
          </div>

          <div className="space-y-2">
            <div className="flex items-baseline justify-between">
              <h2 className="text-sm font-medium text-slate-200">Criteria</h2>
              <span className={subtleClass}>ALL must match (AND)</span>
            </div>
            {draft.criteria.map((row, index) => (
              <div
                key={row.key}
                className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-2"
              >
                <span className="w-5 text-xs text-slate-600">{index + 1}</span>
                <select
                  aria-label={`Criterion ${index + 1} attribute`}
                  value={row.attribute}
                  onChange={(event) => updateCriterion(row.key, { attribute: event.target.value })}
                  className={inputClass}
                >
                  <option value="">Attribute…</option>
                  {props.attributes.map((attribute) => (
                    <option key={attribute.id} value={attribute.code}>
                      {attribute.label}
                    </option>
                  ))}
                </select>
                <select
                  aria-label={`Criterion ${index + 1} operator`}
                  value={row.operator}
                  onChange={(event) =>
                    updateCriterion(row.key, {
                      operator: event.target.value as (typeof OPERATORS)[number],
                    })
                  }
                  className={inputClass}
                >
                  {OPERATORS.map((operator) => (
                    <option key={operator} value={operator}>
                      {operator}
                    </option>
                  ))}
                </select>
                <input
                  aria-label={`Criterion ${index + 1} value`}
                  value={row.value}
                  onChange={(event) => updateCriterion(row.key, { value: event.target.value })}
                  placeholder="value"
                  className={`${inputClass} w-28`}
                />
                <button
                  type="button"
                  onClick={() => removeCriterion(row.key)}
                  className="ml-auto text-xs text-slate-500 hover:text-rose-400"
                >
                  Remove
                </button>
              </div>
            ))}
            <button
              type="button"
              onClick={addCriterion}
              className="text-sm text-amber-300 hover:text-amber-200"
            >
              + Add criterion
            </button>
          </div>

          <div className="space-y-2">
            <div className="flex items-baseline justify-between">
              <h2 className="text-sm font-medium text-slate-200">Triggers</h2>
              <span className={subtleClass}>ANY may fire (OR)</span>
            </div>
            {draft.triggers.map((row, index) => (
              <div
                key={row.key}
                className="space-y-2 rounded-lg border border-slate-800 bg-slate-950/60 p-2"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <div className="flex overflow-hidden rounded border border-slate-700">
                    {TRIGGER_TYPES.map((type) => (
                      <button
                        key={type}
                        type="button"
                        onClick={() => changeTriggerType(row.key, type)}
                        className={
                          row.type === type
                            ? "bg-amber-400 px-2 py-1 text-xs font-medium text-slate-950"
                            : "px-2 py-1 text-xs text-slate-400 hover:bg-slate-800"
                        }
                      >
                        {type}
                      </button>
                    ))}
                  </div>
                  <span className={subtleClass}>trigger {index + 1}</span>
                  <button
                    type="button"
                    onClick={() => removeTrigger(row.key)}
                    className="ml-auto text-xs text-slate-500 hover:text-rose-400"
                  >
                    Remove
                  </button>
                </div>
                {row.type !== "new" && (
                  <div className="flex flex-wrap items-center gap-2 pl-1">
                    <select
                      aria-label={`Trigger ${index + 1} attribute`}
                      value={row.attribute}
                      onChange={(event) =>
                        updateTrigger(row.key, { attribute: event.target.value })
                      }
                      className={inputClass}
                    >
                      <option value="">Attribute…</option>
                      {numeric.map((attribute) => (
                        <option key={attribute.id} value={attribute.code}>
                          {attribute.label}
                        </option>
                      ))}
                    </select>
                    {row.type === "drop" && (
                      <select
                        aria-label={`Trigger ${index + 1} threshold kind`}
                        value={row.thresholdKind}
                        onChange={(event) =>
                          updateTrigger(row.key, {
                            thresholdKind: event.target.value as "percent" | "value",
                          })
                        }
                        className={inputClass}
                      >
                        <option value="percent">percent</option>
                        <option value="value">value</option>
                      </select>
                    )}
                    <input
                      aria-label={`Trigger ${index + 1} threshold`}
                      value={row.threshold}
                      onChange={(event) =>
                        updateTrigger(row.key, { threshold: event.target.value })
                      }
                      placeholder={row.type === "below" ? "ceiling" : "amount"}
                      className={`${inputClass} w-28`}
                    />
                  </div>
                )}
              </div>
            ))}
            <button
              type="button"
              onClick={addTrigger}
              className="text-sm text-amber-300 hover:text-amber-200"
            >
              + Add trigger
            </button>
          </div>

          <div className="space-y-2">
            <div className="flex items-baseline justify-between">
              <h2 className="text-sm font-medium text-slate-200">Sources</h2>
              <span className={subtleClass}>
                {draft.sources.length} of {props.sources.length} selected
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {props.sources.map((source) => {
                const selected = draft.sources.includes(source.slug);
                return (
                  <button
                    key={source.id}
                    type="button"
                    onClick={() => toggleSource(source.slug)}
                    className={
                      selected
                        ? "rounded-full border border-amber-400/60 bg-amber-400/15 px-2.5 py-1 text-xs text-amber-100"
                        : "rounded-full border border-slate-700 px-2.5 py-1 text-xs text-slate-400 hover:border-slate-500 hover:text-slate-200"
                    }
                  >
                    {source.name}
                    <span className="ml-1 text-[10px] opacity-60">{source.platform}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </section>
      </div>

      <aside className="space-y-4 self-start lg:sticky lg:top-6">
        <section className="rounded-xl border border-amber-400/25 bg-slate-900 p-4">
          <h2 className="text-xs font-medium uppercase tracking-wide text-amber-300">
            Live definition
          </h2>
          <p className="mt-2 text-lg font-medium text-slate-100">
            {draft.name.trim() || "Untitled watch"}
          </p>
          <p className="text-xs text-slate-400">{draft.concern.trim() || "No concern yet"}</p>
          <div className="mt-3 space-y-2 text-xs text-slate-300">
            <div>
              <span className="text-slate-500">Where: </span>
              {selectedSources.length === 0
                ? "no sources"
                : selectedSources.map((source) => source.name).join(", ")}
            </div>
            <div>
              <span className="text-slate-500">Keep: </span>
              {draft.criteria.length === 0
                ? "everything"
                : draft.criteria
                    .map(
                      (row) =>
                        `${attributeLabel(props.attributes, row.attribute || "…")} ${row.operator} ${row.value || "…"}`,
                    )
                    .join(" · ")}
            </div>
            <div>
              <span className="text-slate-500">Brief: </span>
              {draft.triggers.length === 0
                ? "never"
                : draft.triggers
                    .map((row) =>
                      row.type === "new"
                        ? "new"
                        : `${row.type} ${attributeLabel(props.attributes, row.attribute || "…")} ${row.threshold || "…"}${row.type === "drop" && row.thresholdKind === "percent" ? "%" : ""}`,
                    )
                    .join(" · ")}
            </div>
          </div>
          <button
            type="button"
            onClick={save}
            className="mt-4 w-full rounded bg-amber-400 px-3 py-1.5 text-sm font-medium text-slate-950 hover:bg-amber-300"
          >
            {props.mode === "new" ? "Create watch (stub)" : "Save revision (stub)"}
          </button>
          <div className="mt-2">
            <OutcomeNote outcome={outcome} />
          </div>
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-xs font-medium uppercase tracking-wide text-slate-500">
            Draft payload (live)
          </h2>
          <pre className="mt-2 max-h-56 overflow-auto rounded bg-slate-950 p-2 text-[11px] leading-relaxed text-slate-400">
            {JSON.stringify(live.payload, null, 2)}
          </pre>
        </section>

        {props.mode === "edit" && (
          <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
            <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">
              Revisions
            </h2>
            <RevisionRows revisions={props.revisions} currentRevisionId={currentRevisionId} />
          </section>
        )}
      </aside>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Variant B — sentence composer: the watch reads like a paragraph, editable inline.
// ---------------------------------------------------------------------------------------------

const inlineSelect =
  "rounded-none border-b border-slate-700 bg-transparent px-1 py-0.5 text-base text-slate-100 focus:border-amber-400 focus:outline-none";
const inlineInput =
  "w-24 rounded-none border-b border-slate-700 bg-transparent px-1 py-0.5 text-base text-slate-100 focus:border-amber-400 focus:outline-none";

export function WatchEditorVariantB(props: WatchEditorVariantProps) {
  const {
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
  } = usePrototypeWatchDraft(props.initial);
  const { outcome, save } = useStubSave(draft, props.attributes);
  const numeric = numericAttributes(props.attributes);
  const live = draftPayload(draft, props.attributes);
  const selectedSources = props.sources.filter((source) => draft.sources.includes(source.slug));
  const unselectedSources = props.sources.filter((source) => !draft.sources.includes(source.slug));
  const currentRevisionId = props.mode === "edit" ? (props.revisions.at(-1)?.id ?? null) : null;

  return (
    <div className="mx-auto max-w-3xl space-y-8 pb-8">
      <header>
        <p className="text-xs uppercase tracking-[0.25em] text-amber-400/80">
          {props.mode === "new" ? "New watch" : "Edit watch"}
        </p>
        <input
          value={draft.name}
          onChange={(event) => setName(event.target.value)}
          placeholder="Name this watch…"
          className="mt-2 w-full border-b border-transparent bg-transparent text-3xl font-semibold text-slate-100 placeholder:text-slate-600 focus:border-slate-600 focus:outline-none"
        />
        <input
          value={draft.concern}
          onChange={(event) => setConcern(event.target.value)}
          placeholder="What concern does it serve?"
          className="mt-1 w-full border-b border-transparent bg-transparent text-base text-slate-400 placeholder:text-slate-600 focus:border-slate-600 focus:outline-none"
        />
      </header>

      <div className="space-y-6 text-lg leading-relaxed text-slate-300">
        <p>
          Read{" "}
          {selectedSources.length === 0 ? (
            <span className="text-slate-500">no sources yet</span>
          ) : (
            selectedSources.map((source) => (
              <button
                key={source.id}
                type="button"
                onClick={() => toggleSource(source.slug)}
                title="Remove source"
                className="mx-0.5 inline-flex items-center gap-1 rounded bg-amber-400/15 px-1.5 text-base text-amber-200 hover:bg-rose-400/15 hover:text-rose-200"
              >
                {source.name} <span className="text-xs opacity-60">×</span>
              </button>
            ))
          )}
          .
        </p>

        {unselectedSources.length > 0 && (
          <p className="text-sm text-slate-500">
            Add a source:{" "}
            {unselectedSources.map((source) => (
              <button
                key={source.id}
                type="button"
                onClick={() => toggleSource(source.slug)}
                className="mr-2 text-slate-400 underline decoration-slate-700 underline-offset-4 hover:text-amber-200"
              >
                {source.name}
              </button>
            ))}
          </p>
        )}

        <div>
          <p className="text-base text-slate-400">Only keep listings where</p>
          <div className="mt-1 space-y-1">
            {draft.criteria.length === 0 && (
              <p className="text-base text-slate-500">nothing is filtered out.</p>
            )}
            {draft.criteria.map((row, index) => (
              <div key={row.key} className="flex flex-wrap items-center gap-1.5 text-base">
                <span className="text-slate-500">{index === 0 ? "•" : "and"}</span>
                <select
                  aria-label={`Criterion ${index + 1} attribute`}
                  value={row.attribute}
                  onChange={(event) => updateCriterion(row.key, { attribute: event.target.value })}
                  className={inlineSelect}
                >
                  <option value="">attribute…</option>
                  {props.attributes.map((attribute) => (
                    <option key={attribute.id} value={attribute.code}>
                      {attribute.label}
                    </option>
                  ))}
                </select>
                <select
                  aria-label={`Criterion ${index + 1} operator`}
                  value={row.operator}
                  onChange={(event) =>
                    updateCriterion(row.key, {
                      operator: event.target.value as (typeof OPERATORS)[number],
                    })
                  }
                  className={inlineSelect}
                >
                  {OPERATORS.map((operator) => (
                    <option key={operator} value={operator}>
                      {operator}
                    </option>
                  ))}
                </select>
                <input
                  aria-label={`Criterion ${index + 1} value`}
                  value={row.value}
                  onChange={(event) => updateCriterion(row.key, { value: event.target.value })}
                  placeholder="value"
                  className={inlineInput}
                />
                <button
                  type="button"
                  onClick={() => removeCriterion(row.key)}
                  className="text-xs text-slate-600 hover:text-rose-400"
                >
                  remove
                </button>
              </div>
            ))}
            <button
              type="button"
              onClick={addCriterion}
              className="text-sm text-amber-300 hover:text-amber-200"
            >
              + and another condition
            </button>
          </div>
        </div>

        <div>
          <p className="text-base text-slate-400">Brief me when</p>
          <div className="mt-1 space-y-1">
            {draft.triggers.length === 0 && (
              <p className="text-base text-slate-500">no trigger fires.</p>
            )}
            {draft.triggers.map((row, index) => (
              <div key={row.key} className="flex flex-wrap items-center gap-1.5 text-base">
                <span className="text-slate-500">{index === 0 ? "•" : "or"}</span>
                <select
                  aria-label={`Trigger ${index + 1} type`}
                  value={row.type}
                  onChange={(event) =>
                    changeTriggerType(row.key, event.target.value as TriggerType)
                  }
                  className={inlineSelect}
                >
                  {TRIGGER_TYPES.map((type) => (
                    <option key={type} value={type}>
                      {type}
                    </option>
                  ))}
                </select>
                {row.type !== "new" && (
                  <>
                    <select
                      aria-label={`Trigger ${index + 1} attribute`}
                      value={row.attribute}
                      onChange={(event) =>
                        updateTrigger(row.key, { attribute: event.target.value })
                      }
                      className={inlineSelect}
                    >
                      <option value="">attribute…</option>
                      {numeric.map((attribute) => (
                        <option key={attribute.id} value={attribute.code}>
                          {attribute.label}
                        </option>
                      ))}
                    </select>
                    {row.type === "drop" && (
                      <select
                        aria-label={`Trigger ${index + 1} threshold kind`}
                        value={row.thresholdKind}
                        onChange={(event) =>
                          updateTrigger(row.key, {
                            thresholdKind: event.target.value as "percent" | "value",
                          })
                        }
                        className={inlineSelect}
                      >
                        <option value="percent">percent</option>
                        <option value="value">value</option>
                      </select>
                    )}
                    <input
                      aria-label={`Trigger ${index + 1} threshold`}
                      value={row.threshold}
                      onChange={(event) =>
                        updateTrigger(row.key, { threshold: event.target.value })
                      }
                      placeholder={row.type === "below" ? "ceiling" : "amount"}
                      className={inlineInput}
                    />
                  </>
                )}
                <button
                  type="button"
                  onClick={() => removeTrigger(row.key)}
                  className="text-xs text-slate-600 hover:text-rose-400"
                >
                  remove
                </button>
              </div>
            ))}
            <button
              type="button"
              onClick={addTrigger}
              className="text-sm text-amber-300 hover:text-amber-200"
            >
              + or another trigger
            </button>
          </div>
        </div>
      </div>

      <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs uppercase tracking-wide text-slate-500">Draft state</h2>
          <button
            type="button"
            onClick={save}
            className="rounded bg-amber-400 px-3 py-1 text-sm font-medium text-slate-950 hover:bg-amber-300"
          >
            {props.mode === "new" ? "Create watch (stub)" : "Save revision (stub)"}
          </button>
        </div>
        <div className="mt-2">
          <OutcomeNote outcome={outcome} />
        </div>
        <pre className="mt-3 max-h-48 overflow-auto rounded bg-slate-950 p-2 text-[11px] leading-relaxed text-slate-400">
          {JSON.stringify(live.payload, null, 2)}
        </pre>
      </section>

      {props.mode === "edit" && (
        <section>
          <h2 className="text-xs uppercase tracking-wide text-slate-500">Earlier versions</h2>
          <div className="mt-3 border-l border-slate-800 pl-4">
            <RevisionRows revisions={props.revisions} currentRevisionId={currentRevisionId} />
          </div>
        </section>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Variant C — step wizard: Basics → Filters → Triggers & review, with a progress header.
// ---------------------------------------------------------------------------------------------

const STEPS = [
  { number: 1, label: "Basics" },
  { number: 2, label: "Filters" },
  { number: 3, label: "Triggers & review" },
] as const;

export function WatchEditorVariantC(props: WatchEditorVariantProps) {
  const {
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
  } = usePrototypeWatchDraft(props.initial);
  const { outcome, save } = useStubSave(draft, props.attributes);
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const numeric = numericAttributes(props.attributes);
  const live = draftPayload(draft, props.attributes);
  const selectedSources = props.sources.filter((source) => draft.sources.includes(source.slug));
  const currentRevisionId = props.mode === "edit" ? (props.revisions.at(-1)?.id ?? null) : null;

  return (
    <div className="mx-auto max-w-2xl space-y-5 pb-8">
      <header>
        <p className="text-xs uppercase tracking-[0.2em] text-amber-400/80">
          {props.mode === "new" ? "New watch" : `Edit watch · revision ${props.revisions.length}`}
        </p>
        <h1 className="mt-1 text-xl font-semibold text-slate-100">
          {draft.name.trim() || "Untitled watch"}
        </h1>
      </header>

      <ol className="grid grid-cols-3 gap-2">
        {STEPS.map((item) => {
          const active = item.number === step;
          const done = item.number < step;
          return (
            <li key={item.number}>
              <button
                type="button"
                onClick={() => setStep(item.number)}
                className="w-full text-left"
              >
                <div
                  className={`h-1 rounded ${active || done ? "bg-amber-400" : "bg-slate-800"}`}
                />
                <span
                  className={`mt-1 block text-xs ${active ? "text-amber-200" : done ? "text-slate-300" : "text-slate-500"}`}
                >
                  {item.number}. {item.label}
                </span>
              </button>
            </li>
          );
        })}
      </ol>

      <section className="min-h-[27rem] rounded-xl border border-slate-800 bg-slate-900 p-6">
        {step === 1 && (
          <div className="space-y-5">
            <h2 className="text-sm font-medium text-slate-200">Basics & sources</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="flex flex-col gap-1 text-xs text-slate-400">
                Name
                <input
                  value={draft.name}
                  onChange={(event) => setName(event.target.value)}
                  className={inputClass}
                  placeholder="Coffee beans under R$ 120"
                />
              </label>
              <label className="flex flex-col gap-1 text-xs text-slate-400">
                Concern
                <input
                  value={draft.concern}
                  onChange={(event) => setConcern(event.target.value)}
                  className={inputClass}
                  placeholder="Specialty coffee"
                />
              </label>
            </div>
            <div>
              <div className="mb-2 flex items-baseline justify-between">
                <h3 className="text-xs text-slate-400">Sources</h3>
                <span className={subtleClass}>
                  {draft.sources.length} of {props.sources.length} selected
                </span>
              </div>
              <div className="grid max-h-80 grid-cols-2 gap-1.5 overflow-auto pr-1">
                {props.sources.map((source) => {
                  const selected = draft.sources.includes(source.slug);
                  return (
                    <button
                      key={source.id}
                      type="button"
                      onClick={() => toggleSource(source.slug)}
                      className={`flex items-center justify-between rounded-lg border px-2.5 py-1.5 text-left text-sm ${
                        selected
                          ? "border-amber-400/60 bg-amber-400/10 text-amber-100"
                          : "border-slate-800 bg-slate-950/50 text-slate-400 hover:border-slate-600"
                      }`}
                    >
                      <span>{source.name}</span>
                      <span className="text-[10px] uppercase tracking-wide opacity-60">
                        {source.platform}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-4">
            <div>
              <h2 className="text-sm font-medium text-slate-200">Filters</h2>
              <p className="text-xs text-slate-500">
                Every condition must match; triggers are evaluated only on listings that pass them.
              </p>
            </div>
            <div className="overflow-hidden rounded-lg border border-slate-800">
              <div className="grid grid-cols-[1fr_5rem_7rem_4rem] gap-2 bg-slate-950/70 px-3 py-2 text-[10px] uppercase tracking-wide text-slate-500">
                <span>Attribute</span>
                <span>Op</span>
                <span>Value</span>
                <span />
              </div>
              {draft.criteria.map((row, index) => (
                <div
                  key={row.key}
                  className="grid grid-cols-[1fr_5rem_7rem_4rem] items-center gap-2 border-t border-slate-800 px-3 py-2"
                >
                  <select
                    aria-label={`Criterion ${index + 1} attribute`}
                    value={row.attribute}
                    onChange={(event) =>
                      updateCriterion(row.key, { attribute: event.target.value })
                    }
                    className={inputClass}
                  >
                    <option value="">Attribute…</option>
                    {props.attributes.map((attribute) => (
                      <option key={attribute.id} value={attribute.code}>
                        {attribute.label}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label={`Criterion ${index + 1} operator`}
                    value={row.operator}
                    onChange={(event) =>
                      updateCriterion(row.key, {
                        operator: event.target.value as (typeof OPERATORS)[number],
                      })
                    }
                    className={inputClass}
                  >
                    {OPERATORS.map((operator) => (
                      <option key={operator} value={operator}>
                        {operator}
                      </option>
                    ))}
                  </select>
                  <input
                    aria-label={`Criterion ${index + 1} value`}
                    value={row.value}
                    onChange={(event) => updateCriterion(row.key, { value: event.target.value })}
                    placeholder="value"
                    className={inputClass}
                  />
                  <button
                    type="button"
                    onClick={() => removeCriterion(row.key)}
                    className="text-xs text-slate-500 hover:text-rose-400"
                  >
                    Remove
                  </button>
                </div>
              ))}
              {draft.criteria.length === 0 && (
                <p className="border-t border-slate-800 px-3 py-3 text-sm text-slate-500">
                  No filters — every listing passes.
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={addCriterion}
              className="text-sm text-amber-300 hover:text-amber-200"
            >
              + Add filter
            </button>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-5">
            <div>
              <h2 className="text-sm font-medium text-slate-200">Triggers & review</h2>
              <p className="text-xs text-slate-500">Any trigger may fire; they combine with OR.</p>
            </div>
            <div className="space-y-2">
              {draft.triggers.map((row, index) => (
                <div
                  key={row.key}
                  className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-2"
                >
                  <span className="w-5 text-xs text-slate-600">{index + 1}</span>
                  <select
                    aria-label={`Trigger ${index + 1} type`}
                    value={row.type}
                    onChange={(event) =>
                      changeTriggerType(row.key, event.target.value as TriggerType)
                    }
                    className={inputClass}
                  >
                    {TRIGGER_TYPES.map((type) => (
                      <option key={type} value={type}>
                        {type}
                      </option>
                    ))}
                  </select>
                  {row.type !== "new" && (
                    <>
                      <select
                        aria-label={`Trigger ${index + 1} attribute`}
                        value={row.attribute}
                        onChange={(event) =>
                          updateTrigger(row.key, { attribute: event.target.value })
                        }
                        className={inputClass}
                      >
                        <option value="">Attribute…</option>
                        {numeric.map((attribute) => (
                          <option key={attribute.id} value={attribute.code}>
                            {attribute.label}
                          </option>
                        ))}
                      </select>
                      {row.type === "drop" && (
                        <select
                          aria-label={`Trigger ${index + 1} threshold kind`}
                          value={row.thresholdKind}
                          onChange={(event) =>
                            updateTrigger(row.key, {
                              thresholdKind: event.target.value as "percent" | "value",
                            })
                          }
                          className={inputClass}
                        >
                          <option value="percent">percent</option>
                          <option value="value">value</option>
                        </select>
                      )}
                      <input
                        aria-label={`Trigger ${index + 1} threshold`}
                        value={row.threshold}
                        onChange={(event) =>
                          updateTrigger(row.key, { threshold: event.target.value })
                        }
                        placeholder={row.type === "below" ? "ceiling" : "amount"}
                        className={`${inputClass} w-24`}
                      />
                    </>
                  )}
                  <button
                    type="button"
                    onClick={() => removeTrigger(row.key)}
                    className="ml-auto text-xs text-slate-500 hover:text-rose-400"
                  >
                    Remove
                  </button>
                </div>
              ))}
              <button
                type="button"
                onClick={addTrigger}
                className="text-sm text-amber-300 hover:text-amber-200"
              >
                + Add trigger
              </button>
            </div>

            <div className="rounded-lg border border-amber-400/25 bg-amber-400/5 p-3 text-sm">
              <h3 className="text-xs uppercase tracking-wide text-amber-300">Review</h3>
              <p className="mt-1 text-slate-200">
                {draft.name.trim() || "Untitled watch"} —{" "}
                <span className="text-slate-400">{draft.concern.trim() || "no concern"}</span>
              </p>
              <p className="mt-1 text-xs text-slate-400">
                {selectedSources.length} sources · {draft.criteria.length} filters ·{" "}
                {draft.triggers.length} triggers
              </p>
              <div className="mt-2">
                <OutcomeNote outcome={outcome} />
              </div>
            </div>
          </div>
        )}
      </section>

      <div className="flex items-center justify-between">
        <button
          type="button"
          disabled={step === 1}
          onClick={() => setStep((current) => (current === 1 ? 1 : ((current - 1) as 1 | 2)))}
          className="rounded border border-slate-700 px-3 py-1 text-sm text-slate-300 hover:bg-slate-800 disabled:opacity-40"
        >
          Back
        </button>
        {step < 3 ? (
          <button
            type="button"
            onClick={() => setStep((current) => (current + 1) as 1 | 2 | 3)}
            className="rounded bg-amber-400 px-4 py-1 text-sm font-medium text-slate-950 hover:bg-amber-300"
          >
            Next
          </button>
        ) : (
          <button
            type="button"
            onClick={save}
            className="rounded bg-amber-400 px-4 py-1 text-sm font-medium text-slate-950 hover:bg-amber-300"
          >
            {props.mode === "new" ? "Create watch (stub)" : "Save revision (stub)"}
          </button>
        )}
      </div>

      <details className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
        <summary className="cursor-pointer text-xs uppercase tracking-wide text-slate-500">
          Draft state (live)
        </summary>
        <pre className="mt-2 max-h-48 overflow-auto rounded bg-slate-950 p-2 text-[11px] leading-relaxed text-slate-400">
          {JSON.stringify(live.payload, null, 2)}
        </pre>
      </details>

      {props.mode === "edit" && (
        <section className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <h2 className="mb-2 text-xs uppercase tracking-wide text-slate-500">Revision history</h2>
          <RevisionRows revisions={props.revisions} currentRevisionId={currentRevisionId} />
        </section>
      )}
    </div>
  );
}

export function WatchEditorVariant({
  variant,
  ...props
}: WatchEditorVariantProps & { variant: WatchEditorVariantKey }) {
  if (variant === "B") return <WatchEditorVariantB {...props} />;
  if (variant === "C") return <WatchEditorVariantC {...props} />;
  return <WatchEditorVariantA {...props} />;
}
