import type { Trigger, WatchRevision } from "../api/types.ts";

function triggerLabel(trigger: Trigger): string {
  if (trigger.type === "new") return "new";
  if (trigger.type === "drop") {
    const threshold = trigger.percent !== null ? `${trigger.percent}%` : String(trigger.value);
    return `drop ${trigger.attribute ?? ""} ≥ ${threshold}`;
  }
  return `below ${trigger.attribute ?? ""} < ${trigger.value}`;
}

export function WatchDefinition({ revision }: { revision: WatchRevision }) {
  return (
    <div className="space-y-1 text-sm text-slate-300">
      <div>
        <span className="text-slate-500">Criteria: </span>
        {revision.criteria.length === 0
          ? "none"
          : revision.criteria.map((criterion) => (
              <span
                key={`${criterion.attribute}-${criterion.operator}-${String(criterion.value)}`}
                className="mr-2 inline-block rounded bg-slate-800 px-2 py-0.5"
              >
                {criterion.attribute} {criterion.operator} {String(criterion.value)}
              </span>
            ))}
      </div>
      <div>
        <span className="text-slate-500">Triggers: </span>
        {revision.triggers.length === 0
          ? "none"
          : revision.triggers.map((trigger) => (
              <span
                key={`${trigger.type}-${trigger.attribute ?? ""}-${trigger.percent ?? ""}-${String(trigger.value ?? "")}`}
                className="mr-2 inline-block rounded bg-slate-800 px-2 py-0.5"
              >
                {triggerLabel(trigger)}
              </span>
            ))}
      </div>
    </div>
  );
}
