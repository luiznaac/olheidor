import { Link } from "react-router-dom";
import { useResumeSubscription, useRetireSubscription, useSubscriptions } from "../api/queries.ts";
import type { SubscriptionState } from "../api/types.ts";
import { Panel } from "../components/Panel.tsx";
import { formatTimestamp } from "../lib/format.ts";

const STATE_CLASSES: Record<SubscriptionState, string> = {
  active: "bg-emerald-900 text-emerald-200",
  paused: "bg-amber-900 text-amber-200",
  retired: "bg-slate-800 text-slate-400",
};

export function Subscriptions() {
  const subscriptions = useSubscriptions();
  const retire = useRetireSubscription();
  const resume = useResumeSubscription();

  if (subscriptions.isLoading) return <Panel title="Subscriptions">Loading…</Panel>;
  if (subscriptions.error) {
    return <Panel title="Subscriptions">Error: {subscriptions.error.message}</Panel>;
  }

  return (
    <Panel title="Subscriptions">
      {subscriptions.data?.length === 0 && (
        <p className="text-sm text-slate-400">No subscriptions yet.</p>
      )}
      <div className="space-y-2 text-sm">
        {subscriptions.data?.map((subscription) => (
          <article
            key={subscription.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded border border-slate-800 p-3"
          >
            <div>
              <Link
                to={`/watches/${subscription.watch_id}`}
                className="font-medium text-slate-100 hover:underline"
              >
                {subscription.watch_name}
              </Link>
              <span className="ml-2 text-slate-400">{subscription.source_name}</span>
              <span
                className={`ml-2 rounded px-2 py-0.5 text-xs ${STATE_CLASSES[subscription.state]}`}
              >
                {subscription.state}
              </span>
              <div className="mt-1 text-slate-500">
                next scan: {formatTimestamp(subscription.next_scan_at)}
                {subscription.retired_at !== null &&
                  ` · retired ${formatTimestamp(subscription.retired_at)}`}
              </div>
            </div>
            <div>
              {subscription.state === "retired" ? (
                <button
                  type="button"
                  onClick={() => resume.mutate(subscription.id)}
                  className="rounded border border-slate-700 px-2 py-1 text-slate-300 hover:bg-slate-800"
                >
                  Resume
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => retire.mutate(subscription.id)}
                  className="rounded border border-slate-700 px-2 py-1 text-slate-300 hover:bg-slate-800"
                >
                  Retire
                </button>
              )}
            </div>
          </article>
        ))}
      </div>
    </Panel>
  );
}
