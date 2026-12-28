import { Link } from "react-router-dom";
import { useHealth, useScans, useSubscriptions, useWatches } from "../api/queries.ts";
import type { Scan } from "../api/types.ts";
import { Panel } from "../components/Panel.tsx";
import { formatDuration, formatTimestamp } from "../lib/format.ts";
import { latestScanPerSource, latestSweepScans, nextSweepAt, summarizeWatch } from "../lib/ops.ts";

function statusColor(scan: Scan | undefined): string {
  if (scan === undefined) return "text-slate-600";
  if (scan.status === "FAILURE") return "text-rose-400";
  if (scan.coverage === "PARTIAL") return "text-amber-300";
  return "text-emerald-400";
}

export function Dashboard() {
  const health = useHealth();
  const watches = useWatches();
  const subscriptions = useSubscriptions();
  const scans = useScans();

  if (health.isLoading || watches.isLoading || subscriptions.isLoading || scans.isLoading) {
    return <Panel title="Dashboard">Loading…</Panel>;
  }
  if (health.error || watches.error || subscriptions.error || scans.error) {
    const error = health.error ?? watches.error ?? subscriptions.error ?? scans.error;
    return <Panel title="Dashboard">Error: {error?.message}</Panel>;
  }

  const healthChecks = health.data ?? [];
  const allWatches = watches.data ?? [];
  const allSubscriptions = subscriptions.data ?? [];
  const allScans = scans.data ?? [];
  const nextSweep = nextSweepAt(allSubscriptions);
  const unhealthy = healthChecks.filter((check) => !check.is_healthy);
  const recent = allScans.slice(0, 8);

  const sweepScans = latestSweepScans(allScans);
  const sweepHits = sweepScans.reduce((total, scan) => total + scan.hit_count, 0);
  const sweepWatches = new Set(sweepScans.map((scan) => scan.watch_id)).size;
  const sweepFailures = sweepScans.filter((scan) => scan.status === "FAILURE").length;
  const sweepPartials = sweepScans.filter((scan) => scan.coverage === "PARTIAL").length;

  const summaries = allWatches.map((watch) => ({
    watch,
    summary: summarizeWatch(watch, allSubscriptions, allScans),
    latest: latestScanPerSource(watch.id, allScans),
  }));

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-[0.2em] text-amber-400/80">Operations</p>
          <h1 className="mt-1 text-2xl font-semibold text-slate-100">Sweep console</h1>
        </div>
        <p className="text-xs text-slate-400">
          Next sweep {nextSweep === null ? "unscheduled" : formatTimestamp(nextSweep)} ·{" "}
          {allWatches.length} watches · {allSubscriptions.length} subscriptions
        </p>
      </header>

      <div className="grid gap-3 sm:grid-cols-3">
        <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-xs uppercase tracking-wide text-slate-500">Health</h2>
          <ul className="mt-2 space-y-1 text-sm">
            {healthChecks.map((check) => (
              <li key={check.name} className="flex items-center justify-between gap-2">
                <span className="text-slate-300">{check.name}</span>
                <span
                  className={
                    check.is_healthy
                      ? "flex items-center gap-1.5 text-emerald-400"
                      : "flex items-center gap-1.5 text-rose-400"
                  }
                >
                  <span
                    className={
                      check.is_healthy
                        ? "inline-block h-1.5 w-1.5 rounded-full bg-emerald-400"
                        : "inline-block h-1.5 w-1.5 rounded-full bg-rose-400"
                    }
                  />
                  {check.is_healthy ? "healthy" : "unhealthy"}
                </span>
              </li>
            ))}
          </ul>
          {unhealthy.length === 0 && (
            <p className="mt-2 text-xs text-slate-500">
              {healthChecks.length === 0 ? "No components reporting." : "All components reporting."}
            </p>
          )}
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-xs uppercase tracking-wide text-slate-500">Latest sweep</h2>
          <p className="mt-2 text-3xl font-semibold text-slate-100">{sweepHits}</p>
          <p className="text-xs text-slate-400">hits across {sweepWatches} watches</p>
          <p className="mt-2 text-xs text-slate-500">
            {sweepFailures} failed · {sweepPartials} partial coverage
          </p>
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-xs uppercase tracking-wide text-slate-500">Subscriptions</h2>
          <p className="mt-2 text-3xl font-semibold text-slate-100">
            {allSubscriptions.filter((subscription) => subscription.state === "active").length}
          </p>
          <p className="text-xs text-slate-400">
            active ·{" "}
            {allSubscriptions.filter((subscription) => subscription.state === "paused").length}{" "}
            paused ·{" "}
            {allSubscriptions.filter((subscription) => subscription.state === "retired").length}{" "}
            retired
          </p>
        </section>
      </div>

      {allWatches.length === 0 && (
        <p className="text-sm text-slate-400">
          No watches yet.{" "}
          <Link to="/watches/new" className="text-amber-300 hover:text-amber-200">
            Define a watch →
          </Link>
        </p>
      )}

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {summaries.map(({ watch, summary, latest }) => (
          <article
            key={watch.id}
            className="flex flex-col gap-3 rounded-xl border border-slate-800 bg-slate-900 p-4"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="font-medium text-slate-100">{watch.revision.name}</h3>
                <p className="text-xs text-slate-500">{watch.revision.concern}</p>
              </div>
              <span
                className={
                  watch.paused
                    ? "rounded bg-amber-900/60 px-2 py-0.5 text-[10px] uppercase tracking-wide text-amber-200"
                    : "rounded bg-emerald-900/60 px-2 py-0.5 text-[10px] uppercase tracking-wide text-emerald-200"
                }
              >
                {watch.paused ? "paused" : "active"}
              </span>
            </div>
            <p className="text-xs text-slate-400">
              {summary.activeSources} active sources ·{" "}
              <span className="text-amber-200">{summary.hits} hits</span>
              {summary.failures > 0 && (
                <span className="text-rose-300"> · {summary.failures} failed</span>
              )}
              {summary.partials > 0 && (
                <span className="text-amber-300"> · {summary.partials} partial</span>
              )}
            </p>
            <div className="flex flex-wrap gap-1">
              {latest.map((scan) => (
                <span
                  key={scan.source_slug}
                  title={`${scan.source_slug}: ${scan.status} · ${scan.coverage ?? "—"} · ${scan.hit_count} hits`}
                  className={`rounded border border-slate-800 px-1.5 py-0.5 text-[10px] ${statusColor(scan)}`}
                >
                  {scan.source_slug}
                  {scan.hit_count > 0 && (
                    <span className="ml-1 font-semibold">+{scan.hit_count}</span>
                  )}
                </span>
              ))}
              {latest.length === 0 && (
                <span className="text-xs text-slate-600">no scans recorded</span>
              )}
            </div>
            <div className="mt-auto flex items-center justify-between text-xs text-slate-500">
              <span>
                {summary.lastScanAt === null
                  ? "never scanned"
                  : `last ${formatTimestamp(summary.lastScanAt)}`}
              </span>
              <Link to={`/watches/${watch.id}`} className="text-amber-300 hover:text-amber-200">
                Edit watch →
              </Link>
            </div>
          </article>
        ))}
      </div>

      <section className="rounded-xl border border-slate-800 bg-slate-900">
        <div className="flex items-center justify-between px-4 py-3">
          <h2 className="text-xs uppercase tracking-wide text-slate-500">Recent scans</h2>
          <Link to="/scans" className="text-xs text-amber-300 hover:text-amber-200">
            All scans →
          </Link>
        </div>
        {recent.length === 0 ? (
          <p className="border-t border-slate-800 px-4 py-3 text-xs text-slate-500">
            No scans recorded yet.
          </p>
        ) : (
          <div className="overflow-x-auto border-t border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="text-[10px] uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-2 font-medium">Started</th>
                  <th className="px-2 py-2 font-medium">Watch</th>
                  <th className="px-2 py-2 font-medium">Source</th>
                  <th className="px-2 py-2 font-medium">Status</th>
                  <th className="px-2 py-2 font-medium">Coverage</th>
                  <th className="px-2 py-2 text-right font-medium">Hits</th>
                  <th className="px-4 py-2 text-right font-medium">Duration</th>
                </tr>
              </thead>
              <tbody>
                {recent.map((scan) => (
                  <tr key={scan.id} className="border-t border-slate-800/70 text-slate-300">
                    <td className="whitespace-nowrap px-4 py-1.5 text-slate-500">
                      {formatTimestamp(scan.started_at)}
                    </td>
                    <td className="px-2 py-1.5">{scan.watch_name}</td>
                    <td className="px-2 py-1.5 text-slate-400">{scan.source_slug}</td>
                    <td
                      className={`px-2 py-1.5 ${scan.status === "FAILURE" ? "text-rose-400" : "text-emerald-400"}`}
                    >
                      {scan.status}
                    </td>
                    <td
                      className={`px-2 py-1.5 ${scan.coverage === "PARTIAL" ? "text-amber-300" : "text-slate-400"}`}
                    >
                      {scan.coverage ?? "—"}
                    </td>
                    <td className="px-2 py-1.5 text-right">
                      {scan.hit_count > 0 ? (
                        <span className="font-semibold text-amber-200">{scan.hit_count}</span>
                      ) : (
                        <span className="text-slate-600">0</span>
                      )}
                    </td>
                    <td className="px-4 py-1.5 text-right text-slate-500">
                      {formatDuration(scan.duration_ms)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
