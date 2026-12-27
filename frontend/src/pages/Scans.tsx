import { useScans } from "../api/queries.ts";
import { Panel } from "../components/Panel.tsx";
import { formatTimestamp } from "../lib/format.ts";

function formatDuration(durationMs: number | null): string {
  if (durationMs === null) return "—";
  return `${(durationMs / 1000).toFixed(1)} s`;
}

export function Scans() {
  const scans = useScans();

  if (scans.isLoading) return <Panel title="Scans">Loading…</Panel>;
  if (scans.error) return <Panel title="Scans">Error: {scans.error.message}</Panel>;

  return (
    <Panel title="Scans">
      {scans.data?.length === 0 && <p className="text-sm text-slate-400">No scans yet.</p>}
      <div className="space-y-2 text-sm">
        {scans.data?.map((scan) => (
          <article key={scan.id} className="rounded border border-slate-800 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium text-slate-100">{scan.watch_name}</span>
              <span className="text-slate-500">{formatTimestamp(scan.started_at)}</span>
            </div>
            <div className="mt-1 flex flex-wrap gap-3 text-slate-400">
              <span>{scan.source_slug}</span>
              <span>status: {scan.status}</span>
              <span>coverage: {scan.coverage ?? "—"}</span>
              <span>hits: {scan.hit_count}</span>
              <span>duration: {formatDuration(scan.duration_ms)}</span>
            </div>
            {scan.error_message !== null && (
              <p className="mt-1 text-rose-400">{scan.error_message}</p>
            )}
          </article>
        ))}
      </div>
    </Panel>
  );
}
