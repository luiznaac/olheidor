import { Link } from "react-router-dom";
import { usePauseWatch, useResumeWatch, useWatches } from "../api/queries.ts";
import { Panel } from "../components/Panel.tsx";
import { WatchDefinition } from "../components/WatchDefinition.tsx";

export function Watches() {
  const watches = useWatches();
  const pauseWatch = usePauseWatch();
  const resumeWatch = useResumeWatch();

  if (watches.isLoading) return <Panel title="Watches">Loading…</Panel>;
  if (watches.error) return <Panel title="Watches">Error: {watches.error.message}</Panel>;

  return (
    <Panel title="Watches">
      <div className="mb-4">
        <Link
          to="/watches/new"
          className="rounded bg-slate-700 px-3 py-1 text-sm text-slate-100 hover:bg-slate-600"
        >
          New watch
        </Link>
      </div>
      {watches.data?.length === 0 && <p className="text-sm text-slate-400">No watches yet.</p>}
      <div className="space-y-4">
        {watches.data?.map((watch) => {
          const activeSources = watch.subscriptions.filter(
            (subscription) => subscription.retired_at === null,
          );
          return (
            <article key={watch.id} className="rounded border border-slate-800 p-3">
              <div className="mb-2 flex items-start justify-between gap-4">
                <div>
                  <Link
                    to={`/watches/${watch.id}`}
                    className="font-medium text-slate-100 hover:underline"
                  >
                    {watch.revision.name}
                  </Link>
                  <span className="ml-2 text-sm text-slate-500">{watch.revision.concern}</span>
                  {watch.paused && (
                    <span className="ml-2 rounded bg-amber-900 px-2 py-0.5 text-xs text-amber-200">
                      paused
                    </span>
                  )}
                </div>
                <div className="flex gap-2 text-sm">
                  <Link
                    to={`/watches/${watch.id}`}
                    className="rounded border border-slate-700 px-2 py-1 text-slate-300 hover:bg-slate-800"
                  >
                    Edit
                  </Link>
                  <button
                    type="button"
                    className="rounded border border-slate-700 px-2 py-1 text-slate-300 hover:bg-slate-800"
                    onClick={() =>
                      watch.paused ? resumeWatch.mutate(watch.id) : pauseWatch.mutate(watch.id)
                    }
                  >
                    {watch.paused ? "Resume" : "Pause"}
                  </button>
                </div>
              </div>
              <WatchDefinition revision={watch.revision} />
              <p className="mt-2 text-sm text-slate-400">
                Sources:{" "}
                {activeSources.length === 0
                  ? "none"
                  : activeSources.map((subscription) => subscription.source_name).join(", ")}
              </p>
            </article>
          );
        })}
      </div>
    </Panel>
  );
}
