import { Link } from "react-router-dom";
import { useScans } from "../api/queries.ts";
import type { Scan } from "../api/types.ts";
import { Panel } from "../components/Panel.tsx";
import { formatDuration, formatTimestamp } from "../lib/format.ts";
import { groupScansByDay } from "../lib/ops.ts";

function statusBadge(scan: Scan): string {
  if (scan.status === "FAILURE") return "bg-rose-500/15 text-rose-300 border-rose-500/30";
  if (scan.coverage === "PARTIAL") return "bg-amber-400/15 text-amber-200 border-amber-400/30";
  return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
}

function timeOf(iso: string): string {
  return formatTimestamp(iso).split(" ")[1] ?? "";
}

export function Scans() {
  const scans = useScans();

  if (scans.isLoading) return <Panel title="Scans">Loading…</Panel>;
  if (scans.error) return <Panel title="Scans">Error: {scans.error.message}</Panel>;

  const groups = groupScansByDay(scans.data ?? []);

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs uppercase tracking-[0.2em] text-amber-400/80">Scans</p>
        <h1 className="mt-1 text-2xl font-semibold text-slate-100">Sweep board</h1>
        <p className="mt-1 text-xs text-slate-400">
          One tile per subscription read, grouped by sweep day.
        </p>
      </header>

      {groups.length === 0 && <p className="text-sm text-slate-400">No scans yet.</p>}

      {groups.map((group) => {
        const hits = group.scans.reduce((total, scan) => total + scan.hit_count, 0);
        const failures = group.scans.filter((scan) => scan.status === "FAILURE").length;
        const partials = group.scans.filter((scan) => scan.coverage === "PARTIAL").length;
        const maxDuration = Math.max(...group.scans.map((scan) => scan.duration_ms ?? 0), 1);

        return (
          <section key={group.day} className="rounded-xl border border-slate-800 bg-slate-900 p-4">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-sm font-medium text-slate-100">Sweep · {group.day}</h2>
              <p className="text-xs text-slate-500">
                {group.scans.length} scans · <span className="text-amber-200">{hits} hits</span>
                {failures > 0 && <span className="text-rose-300"> · {failures} failed</span>}
                {partials > 0 && <span className="text-amber-300"> · {partials} partial</span>}
              </p>
            </div>
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {group.scans.map((scan) => {
                const width = Math.max(
                  3,
                  Math.round(((scan.duration_ms ?? 0) / maxDuration) * 100),
                );
                return (
                  <article
                    key={scan.id}
                    className="space-y-1.5 rounded-lg border border-slate-800 bg-slate-950/50 p-3"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-sm text-slate-100">
                          <Link to={`/watches/${scan.watch_id}`} className="hover:text-amber-200">
                            {scan.watch_name}
                          </Link>
                        </p>
                        <p className="text-xs text-slate-500">
                          {scan.source_slug} · {timeOf(scan.started_at)}
                        </p>
                      </div>
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] uppercase tracking-wide ${statusBadge(scan)}`}
                      >
                        {scan.status === "FAILURE" ? "failure" : (scan.coverage ?? scan.status)}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-slate-400">
                        {scan.hit_count > 0 ? (
                          <span className="font-medium text-amber-200">
                            {scan.hit_count} {scan.hit_count === 1 ? "hit" : "hits"}
                          </span>
                        ) : (
                          <span className="text-slate-600">no hits</span>
                        )}
                      </span>
                      <span className="text-slate-500">{formatDuration(scan.duration_ms)}</span>
                    </div>
                    <div className="h-1 overflow-hidden rounded bg-slate-800">
                      <div
                        className={
                          scan.status === "FAILURE"
                            ? "h-full bg-rose-500"
                            : scan.coverage === "PARTIAL"
                              ? "h-full bg-amber-400"
                              : "h-full bg-emerald-500"
                        }
                        style={{ width: `${width}%` }}
                      />
                    </div>
                    {scan.error_message !== null && (
                      <p className="text-[11px] text-rose-300">{scan.error_message}</p>
                    )}
                  </article>
                );
              })}
            </div>
          </section>
        );
      })}
    </div>
  );
}
