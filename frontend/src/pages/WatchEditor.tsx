import { type FormEvent, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  useAttributes,
  useCreateWatch,
  useSources,
  useUpdateWatch,
  useWatch,
  useWatchRevisions,
} from "../api/queries.ts";
import type {
  Attribute,
  CriterionOperator,
  Source,
  TriggerType,
  Watch,
  WatchPayload,
  WatchRevision,
} from "../api/types.ts";
import { Panel } from "../components/Panel.tsx";
import { WatchDefinition } from "../components/WatchDefinition.tsx";
import { formatTimestamp } from "../lib/format.ts";
import {
  blankWatchForm,
  buildWatchPayload,
  type CriterionRow,
  NUMERIC_TYPES,
  newCriterionRow,
  newTriggerRow,
  OPERATORS,
  TRIGGER_TYPES,
  type TriggerRow,
  validateWatchForm,
  type WatchFormState,
  watchFormFromWatch,
} from "../lib/watchForm.ts";

interface EditableCriterionRow extends CriterionRow {
  key: number;
}

interface EditableTriggerRow extends TriggerRow {
  key: number;
}

interface EditableForm {
  name: string;
  concern: string;
  criteria: EditableCriterionRow[];
  triggers: EditableTriggerRow[];
  sources: string[];
}

function toEditable(initial: WatchFormState): EditableForm {
  let nextKey = 0;
  return {
    name: initial.name,
    concern: initial.concern,
    sources: [...initial.sources],
    criteria: initial.criteria.map((row) => ({ ...row, key: ++nextKey })),
    triggers: initial.triggers.map((row) => ({ ...row, key: ++nextKey })),
  };
}

function nextRowKey(form: EditableForm): number {
  const keys = [...form.criteria.map((row) => row.key), ...form.triggers.map((row) => row.key)];
  return keys.length === 0 ? 1 : Math.max(...keys) + 1;
}

const inputClass =
  "rounded border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-100 focus:border-amber-400 focus:outline-none";

function attributeLabel(attributes: Attribute[], code: string): string {
  if (code === "") return "…";
  return attributes.find((attribute) => attribute.code === code)?.label ?? code;
}

function triggerSummary(attributes: Attribute[], trigger: TriggerRow): string {
  if (trigger.type === "new") return "new";
  const label = attributeLabel(attributes, trigger.attribute);
  if (trigger.type === "drop") {
    const unit = trigger.thresholdKind === "percent" ? "%" : "";
    return `drop ${label} ${trigger.threshold || "…"}${unit}`;
  }
  return `below ${label} ${trigger.threshold || "…"}`;
}

function RevisionHistory({
  revisions,
  currentRevisionId,
}: {
  revisions: WatchRevision[];
  currentRevisionId: number | null;
}) {
  if (revisions.length === 0) {
    return <p className="text-xs text-slate-500">No revisions recorded.</p>;
  }
  const newestFirst = revisions.slice().sort((left, right) => right.revision - left.revision);
  return (
    <ol className="space-y-2">
      {newestFirst.map((revision) => (
        <li key={revision.id}>
          <details
            open={revision.id === currentRevisionId}
            className="rounded border border-slate-800 bg-slate-950/40 p-2 text-xs"
          >
            <summary className="cursor-pointer">
              <span className="inline-flex w-[calc(100%-1.25rem)] items-start justify-between gap-2 align-top">
                <span>
                  <span className="block text-slate-200">
                    v{revision.revision} · {revision.name}
                  </span>
                  <span className="block text-slate-500">
                    {revision.criteria.length} criteria · {revision.triggers.length} triggers
                  </span>
                </span>
                <span className="text-right text-slate-500">
                  <span className="block">{formatTimestamp(revision.created_at)}</span>
                  {revision.id === currentRevisionId && (
                    <span className="block text-amber-300">current</span>
                  )}
                </span>
              </span>
            </summary>
            <div className="mt-2 border-t border-slate-800 pt-2">
              <WatchDefinition revision={revision} />
            </div>
          </details>
        </li>
      ))}
    </ol>
  );
}

interface WatchFormBaseProps {
  initial: WatchFormState;
  sources: Source[];
  attributes: Attribute[];
  submitLabel: string;
  busy: boolean;
  serverError: string | null;
  onSubmit: (payload: WatchPayload) => void;
}

type WatchFormProps =
  | ({ mode: "new" } & WatchFormBaseProps)
  | ({ mode: "edit"; revisions: WatchRevision[]; currentRevisionId: number } & WatchFormBaseProps);

function WatchForm(props: WatchFormProps) {
  const { mode, initial, sources, attributes, submitLabel, busy, serverError, onSubmit } = props;
  const [form, setForm] = useState<EditableForm>(() => toEditable(initial));
  const [fieldErrors, setFieldErrors] = useState<string[]>([]);
  const numericAttributes = attributes.filter((attribute) =>
    NUMERIC_TYPES.has(attribute.value_type),
  );
  const selectedSources = sources.filter((source) => form.sources.includes(source.slug));
  const liveCriteria =
    form.criteria.length === 0
      ? "everything"
      : form.criteria
          .map(
            (row) =>
              `${attributeLabel(attributes, row.attribute)} ${row.operator} ${row.value || "…"}`,
          )
          .join(" · ");
  const liveTriggers =
    form.triggers.length === 0
      ? "never"
      : form.triggers.map((row) => triggerSummary(attributes, row)).join(" · ");
  const livePayload = buildWatchPayload(form, attributes);

  function updateCriterion(key: number, patch: Partial<CriterionRow>) {
    setForm((previous) => ({
      ...previous,
      criteria: previous.criteria.map((row) => (row.key === key ? { ...row, ...patch } : row)),
    }));
  }

  function addCriterion() {
    setForm((previous) => ({
      ...previous,
      criteria: [...previous.criteria, { ...newCriterionRow(), key: nextRowKey(previous) }],
    }));
  }

  function removeCriterion(key: number) {
    setForm((previous) => ({
      ...previous,
      criteria: previous.criteria.filter((row) => row.key !== key),
    }));
  }

  function updateTrigger(key: number, patch: Partial<TriggerRow>) {
    setForm((previous) => ({
      ...previous,
      triggers: previous.triggers.map((row) => (row.key === key ? { ...row, ...patch } : row)),
    }));
  }

  function changeTriggerType(key: number, type: TriggerType) {
    setForm((previous) => ({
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
    setForm((previous) => ({
      ...previous,
      triggers: [...previous.triggers, { ...newTriggerRow(), key: nextRowKey(previous) }],
    }));
  }

  function removeTrigger(key: number) {
    setForm((previous) => ({
      ...previous,
      triggers: previous.triggers.filter((row) => row.key !== key),
    }));
  }

  function toggleSource(slug: string) {
    setForm((previous) => ({
      ...previous,
      sources: previous.sources.includes(slug)
        ? previous.sources.filter((item) => item !== slug)
        : [...previous.sources, slug],
    }));
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors = validateWatchForm(form, attributes);
    if (errors.length > 0) {
      setFieldErrors(errors);
      return;
    }
    setFieldErrors([]);
    onSubmit(buildWatchPayload(form, attributes));
  }

  return (
    <form onSubmit={handleSubmit} className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="space-y-4">
        <header>
          <p className="text-xs uppercase tracking-[0.2em] text-amber-400/80">
            Watch editor · {mode === "new" ? "new watch" : "edit watch"}
          </p>
          <h1 className="mt-1 text-xl font-semibold text-slate-100">
            {mode === "new" ? "Build a watch" : `Editing ${form.name.trim() || "watch"}`}
          </h1>
        </header>

        <section className="space-y-6 rounded-xl border border-slate-800 bg-slate-900 p-5">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1 text-xs text-slate-400">
              Name
              <input
                value={form.name}
                onChange={(event) =>
                  setForm((previous) => ({ ...previous, name: event.target.value }))
                }
                className={inputClass}
                placeholder="Coffee beans under R$ 120"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-slate-400">
              Concern
              <input
                value={form.concern}
                onChange={(event) =>
                  setForm((previous) => ({ ...previous, concern: event.target.value }))
                }
                className={inputClass}
                placeholder="Specialty coffee"
              />
            </label>
          </div>

          <div className="space-y-2">
            <div className="flex items-baseline justify-between">
              <h2 className="text-sm font-medium text-slate-200">Criteria</h2>
              <span className="text-xs text-slate-500">ALL must match (AND)</span>
            </div>
            {form.criteria.map((row, index) => (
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
                  {attributes.map((attribute) => (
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
                      operator: event.target.value as CriterionOperator,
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
              <span className="text-xs text-slate-500">ANY may fire (OR)</span>
            </div>
            {form.triggers.map((row, index) => (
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
                  <span className="text-xs text-slate-500">trigger {index + 1}</span>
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
                      {numericAttributes.map((attribute) => (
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
                            thresholdKind: event.target.value as TriggerRow["thresholdKind"],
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
              <span className="text-xs text-slate-500">
                {form.sources.length} of {sources.length} selected
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {sources.map((source) => {
                const selected = form.sources.includes(source.slug);
                return (
                  <button
                    key={source.id}
                    type="button"
                    aria-pressed={selected}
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
            {form.name.trim() || "Untitled watch"}
          </p>
          <p className="text-xs text-slate-400">{form.concern.trim() || "No concern yet"}</p>
          <div className="mt-3 space-y-2 text-xs text-slate-300">
            <div>
              <span className="text-slate-500">Where: </span>
              {selectedSources.length === 0
                ? "no sources"
                : selectedSources.map((source) => source.name).join(", ")}
            </div>
            <div>
              <span className="text-slate-500">Keep: </span>
              {liveCriteria}
            </div>
            <div>
              <span className="text-slate-500">Brief: </span>
              {liveTriggers}
            </div>
          </div>

          {fieldErrors.length > 0 && (
            <ul className="mt-3 list-inside list-disc space-y-0.5 text-xs text-rose-300">
              {fieldErrors.map((error) => (
                <li key={error}>{error}</li>
              ))}
            </ul>
          )}
          {serverError !== null && (
            <p className="mt-3 rounded border border-rose-900 bg-rose-950/40 p-2 text-xs text-rose-300">
              {serverError}
            </p>
          )}

          <button
            type="submit"
            disabled={busy}
            className="mt-4 w-full rounded bg-amber-400 px-3 py-1.5 text-sm font-medium text-slate-950 hover:bg-amber-300 disabled:opacity-50"
          >
            {busy ? "Saving…" : submitLabel}
          </button>
          <Link
            to="/watches"
            className="mt-2 block text-center text-xs text-slate-400 hover:text-slate-200"
          >
            Back to watches
          </Link>
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-xs font-medium uppercase tracking-wide text-slate-500">
            Draft payload (live)
          </h2>
          <pre className="mt-2 max-h-56 overflow-auto rounded bg-slate-950 p-2 text-[11px] leading-relaxed text-slate-400">
            {JSON.stringify(livePayload, null, 2)}
          </pre>
        </section>

        {props.mode === "edit" && (
          <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
            <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">
              Revisions
            </h2>
            <RevisionHistory
              revisions={props.revisions}
              currentRevisionId={props.currentRevisionId}
            />
          </section>
        )}
      </aside>
    </form>
  );
}

export function NewWatchPage() {
  const sources = useSources();
  const attributes = useAttributes();
  const createWatch = useCreateWatch();
  const navigate = useNavigate();

  if (sources.isLoading || attributes.isLoading) {
    return <Panel title="New watch">Loading…</Panel>;
  }
  if (sources.error || attributes.error) {
    const error = sources.error ?? attributes.error;
    return <Panel title="New watch">Error: {error?.message}</Panel>;
  }

  return (
    <WatchForm
      key="new"
      mode="new"
      initial={blankWatchForm()}
      sources={sources.data ?? []}
      attributes={attributes.data ?? []}
      submitLabel="Create watch"
      busy={createWatch.isPending}
      serverError={createWatch.error?.message ?? null}
      onSubmit={(payload) =>
        createWatch.mutate(payload, {
          onSuccess: (watch) => navigate(`/watches/${watch.id}`),
        })
      }
    />
  );
}

function LoadedWatchEditor({
  watch,
  revisions,
  sources,
  attributes,
}: {
  watch: Watch;
  revisions: WatchRevision[];
  sources: Source[];
  attributes: Attribute[];
}) {
  const updateWatch = useUpdateWatch(watch.id);

  return (
    <WatchForm
      key={`${watch.id}-${watch.revision.id}`}
      mode="edit"
      initial={watchFormFromWatch(watch)}
      sources={sources}
      attributes={attributes}
      submitLabel="Save revision"
      busy={updateWatch.isPending}
      serverError={updateWatch.error?.message ?? null}
      onSubmit={(payload) => updateWatch.mutate(payload)}
      revisions={revisions}
      currentRevisionId={watch.revision.id}
    />
  );
}

export function EditWatchPage() {
  const { watchId: rawWatchId } = useParams();
  const watchId = Number(rawWatchId);
  const watch = useWatch(watchId);
  const revisions = useWatchRevisions(watchId);
  const sources = useSources();
  const attributes = useAttributes();

  if (watch.isLoading || revisions.isLoading || sources.isLoading || attributes.isLoading) {
    return <Panel title="Watch">Loading…</Panel>;
  }
  if (watch.error) return <Panel title="Watch">Error: {watch.error.message}</Panel>;
  if (revisions.error) return <Panel title="Watch">Error: {revisions.error.message}</Panel>;
  if (sources.error || attributes.error) {
    const error = sources.error ?? attributes.error;
    return <Panel title="Watch">Error: {error?.message}</Panel>;
  }
  if (watch.data === undefined) return <Panel title="Watch">Watch not found</Panel>;

  return (
    <LoadedWatchEditor
      watch={watch.data}
      revisions={revisions.data ?? []}
      sources={sources.data ?? []}
      attributes={attributes.data ?? []}
    />
  );
}
