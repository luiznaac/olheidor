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

interface WatchFormProps {
  initial: WatchFormState;
  sources: Source[];
  attributes: Attribute[];
  submitLabel: string;
  busy: boolean;
  serverError: string | null;
  onSubmit: (payload: WatchPayload) => void;
}

function WatchForm({
  initial,
  sources,
  attributes,
  submitLabel,
  busy,
  serverError,
  onSubmit,
}: WatchFormProps) {
  const [form, setForm] = useState<EditableForm>(() => toEditable(initial));
  const [fieldErrors, setFieldErrors] = useState<string[]>([]);
  const numericAttributes = attributes.filter((attribute) =>
    NUMERIC_TYPES.has(attribute.value_type),
  );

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
    <form onSubmit={handleSubmit} className="space-y-4 text-sm">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1">
          <span className="text-slate-400">Name</span>
          <input
            value={form.name}
            onChange={(event) => setForm((previous) => ({ ...previous, name: event.target.value }))}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-slate-400">Concern</span>
          <input
            value={form.concern}
            onChange={(event) =>
              setForm((previous) => ({ ...previous, concern: event.target.value }))
            }
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1"
          />
        </label>
      </div>

      <fieldset className="space-y-2">
        <legend className="text-slate-400">Criteria (all must match)</legend>
        {form.criteria.map((row, index) => (
          <div key={row.key} className="flex flex-wrap items-center gap-2">
            <select
              aria-label={`Criterion ${index + 1} attribute`}
              value={row.attribute}
              onChange={(event) => updateCriterion(row.key, { attribute: event.target.value })}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1"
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
                updateCriterion(row.key, { operator: event.target.value as CriterionOperator })
              }
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1"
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
              className="w-28 rounded border border-slate-700 bg-slate-950 px-2 py-1"
            />
            <button
              type="button"
              onClick={() => removeCriterion(row.key)}
              className="text-slate-500 hover:text-rose-400"
            >
              Remove criterion
            </button>
          </div>
        ))}
        <button
          type="button"
          onClick={addCriterion}
          className="rounded border border-slate-700 px-2 py-1 text-slate-300 hover:bg-slate-800"
        >
          Add criterion
        </button>
      </fieldset>

      <fieldset className="space-y-2">
        <legend className="text-slate-400">Triggers (any may fire)</legend>
        {form.triggers.map((row, index) => (
          <div key={row.key} className="flex flex-wrap items-center gap-2">
            <select
              aria-label={`Trigger ${index + 1} type`}
              value={row.type}
              onChange={(event) => changeTriggerType(row.key, event.target.value as TriggerType)}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1"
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
                  onChange={(event) => updateTrigger(row.key, { attribute: event.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1"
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
                    className="rounded border border-slate-700 bg-slate-950 px-2 py-1"
                  >
                    <option value="percent">percent</option>
                    <option value="value">value</option>
                  </select>
                )}
                <input
                  aria-label={`Trigger ${index + 1} threshold`}
                  value={row.threshold}
                  onChange={(event) => updateTrigger(row.key, { threshold: event.target.value })}
                  placeholder="threshold"
                  className="w-28 rounded border border-slate-700 bg-slate-950 px-2 py-1"
                />
              </>
            )}
            <button
              type="button"
              onClick={() => removeTrigger(row.key)}
              className="text-slate-500 hover:text-rose-400"
            >
              Remove trigger
            </button>
          </div>
        ))}
        <button
          type="button"
          onClick={addTrigger}
          className="rounded border border-slate-700 px-2 py-1 text-slate-300 hover:bg-slate-800"
        >
          Add trigger
        </button>
      </fieldset>

      <fieldset className="space-y-2">
        <legend className="text-slate-400">Sources</legend>
        <div className="flex flex-wrap gap-3">
          {sources.map((source) => (
            <label key={source.id} className="inline-flex items-center gap-1">
              <input
                type="checkbox"
                checked={form.sources.includes(source.slug)}
                onChange={() => toggleSource(source.slug)}
              />
              <span>{source.name}</span>
            </label>
          ))}
        </div>
      </fieldset>

      {fieldErrors.length > 0 && (
        <ul className="list-inside list-disc rounded border border-rose-900 bg-rose-950/40 p-2 text-rose-300">
          {fieldErrors.map((error) => (
            <li key={error}>{error}</li>
          ))}
        </ul>
      )}
      {serverError !== null && (
        <p className="rounded border border-rose-900 bg-rose-950/40 p-2 text-rose-300">
          {serverError}
        </p>
      )}

      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={busy}
          className="rounded bg-slate-700 px-3 py-1 text-slate-100 hover:bg-slate-600 disabled:opacity-50"
        >
          {busy ? "Saving…" : submitLabel}
        </button>
        <Link to="/watches" className="text-slate-400 hover:text-slate-200">
          Back to watches
        </Link>
      </div>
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
    <Panel title="New watch">
      <WatchForm
        key="new"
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
    </Panel>
  );
}

function RevisionHistory({ revisions }: { revisions: WatchRevision[] }) {
  return (
    <div className="space-y-3 text-sm">
      {revisions
        .slice()
        .reverse()
        .map((revision) => (
          <article key={revision.id} className="rounded border border-slate-800 p-3">
            <div className="mb-1 flex items-center justify-between">
              <span className="font-medium">
                Revision {revision.revision} — {revision.name} · {revision.concern}
              </span>
              <span className="text-slate-500">{formatTimestamp(revision.created_at)}</span>
            </div>
            <WatchDefinition revision={revision} />
          </article>
        ))}
    </div>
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
    <div className="space-y-6">
      <Panel title={`Edit watch — ${watch.revision.name}`}>
        <WatchForm
          key={`${watch.id}-${watch.revision.id}`}
          initial={watchFormFromWatch(watch)}
          sources={sources}
          attributes={attributes}
          submitLabel="Save revision"
          busy={updateWatch.isPending}
          serverError={updateWatch.error?.message ?? null}
          onSubmit={(payload) => updateWatch.mutate(payload)}
        />
      </Panel>
      <Panel title="Revisions">
        <RevisionHistory revisions={revisions} />
      </Panel>
    </div>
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
