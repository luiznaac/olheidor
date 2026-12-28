// PROTOTYPE ONLY — three radical layouts for the operations dashboard. Switch with ?variant=A|B|C.
import { useState } from "react";
import { Link } from "react-router-dom";
import type { HealthCheckResult, Scan, Subscription, Watch } from "../../api/types.ts";
import { formatTimestamp } from "../../lib/format.ts";
import {
  formatDuration,
  latestScanPerSource,
  latestSweepScans,
  nextSweepAt,
  summarizeWatch,
} from "./ops.ts";

export interface OpsVariantProps {
  health: HealthCheckResult[];
  watches: Watch[];
  subscriptions: Subscription[];
  scans: Scan[];
}

export type DashboardVariantKey = "A" | "B" | "C";

export const DASHBOARD_VARIANTS: { key: DashboardVariantKey; name: string }[] = [
  { key: "A", name: "Ops console" },
  { key: "B", name: "Briefing digest" },
  { key: "C", name: "Status ledger" },
];

function statusColor(scan: Scan | undefined): string {
  if (scan === undefined) return "text-slate-600";
  if (scan.status === "FAILURE") return "text-rose-400";
  if (scan.coverage === "PARTIAL") return "text-amber-300";
  return "text-emerald-400";
}

function sourceNameLookup(subscriptions: Subscription[]): Map<string, string> {
  return new Map(
    subscriptions.map((subscription) => [subscription.source_slug, subscription.source_name]),
  );
}

// ---------------------------------------------------------------------------------------------
// Variant A — ops console: dense card grid, fleet metrics, watch health cards, recent scans.
// ---------------------------------------------------------------------------------------------

export function DashboardVariantA(props: OpsVariantProps) {
  const nextSweep = nextSweepAt(props.subscriptions);
  const summaries = props.watches.map((watch) => ({
    watch,
    summary: summarizeWatch(watch, props.subscriptions, props.scans),
    latest: latestScanPerSource(watch.id, props.scans),
  }));
  const sweepScans = latestSweepScans(props.scans);
  const sweepHits = sweepScans.reduce((total, scan) => total + scan.hit_count, 0);
  const sweepWatches = new Set(sweepScans.map((scan) => scan.watch_id)).size;
  const sweepFailures = sweepScans.filter((scan) => scan.status === "FAILURE").length;
  const sweepPartials = sweepScans.filter((scan) => scan.coverage === "PARTIAL").length;
  const unhealthy = props.health.filter((check) => !check.is_healthy);
  const recent = props.scans.slice(0, 8);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-[0.2em] text-amber-400/80">Operations</p>
          <h1 className="mt-1 text-2xl font-semibold text-slate-100">Sweep console</h1>
        </div>
        <p className="text-xs text-slate-400">
          Next sweep {nextSweep === null ? "unscheduled" : formatTimestamp(nextSweep)} ·{" "}
          {props.watches.length} watches · {props.subscriptions.length} subscriptions
        </p>
      </header>

      <div className="grid gap-3 sm:grid-cols-3">
        <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-xs uppercase tracking-wide text-slate-500">Health</h2>
          <ul className="mt-2 space-y-1 text-sm">
            {props.health.map((check) => (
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
            <p className="mt-2 text-xs text-slate-500">All components reporting.</p>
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
            {props.subscriptions.filter((s) => s.state === "active").length}
          </p>
          <p className="text-xs text-slate-400">
            active · {props.subscriptions.filter((s) => s.state === "paused").length} paused ·{" "}
            {props.subscriptions.filter((s) => s.state === "retired").length} retired
          </p>
        </section>
      </div>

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
      </section>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Variant B — briefing digest: editorial single column, one sentence, source-grouped hits.
// ---------------------------------------------------------------------------------------------

export function DashboardVariantB(props: OpsVariantProps) {
  const summaries = props.watches.map((watch) => ({
    watch,
    summary: summarizeWatch(watch, props.subscriptions, props.scans),
    latest: latestScanPerSource(watch.id, props.scans),
  }));
  const sweepScans = latestSweepScans(props.scans);
  const sweepHits = sweepScans.reduce((total, scan) => total + scan.hit_count, 0);
  const sweepWatches = new Set(sweepScans.map((scan) => scan.watch_id)).size;
  const sweepSources = new Set(sweepScans.map((scan) => scan.source_slug)).size;
  const sweepFailures = sweepScans.filter((scan) => scan.status === "FAILURE").length;
  const sweepPartials = sweepScans.filter((scan) => scan.coverage === "PARTIAL").length;
  const nextSweep = nextSweepAt(props.subscriptions);
  const names = sourceNameLookup(props.subscriptions);
  const lastSweepAt = props.scans[0]?.started_at ?? null;
  const failedSources = summaries.flatMap(({ latest }) =>
    latest
      .filter((scan) => scan.status === "FAILURE")
      .map((scan) => ({
        watch: scan.watch_name,
        source: names.get(scan.source_slug) ?? scan.source_slug,
        error: scan.error_message,
      })),
  );

  return (
    <div className="mx-auto max-w-2xl space-y-10 pb-10">
      <header>
        <p className="text-xs uppercase tracking-[0.25em] text-amber-400/80">
          Sweep · {lastSweepAt === null ? "no scans yet" : formatTimestamp(lastSweepAt)}
        </p>
        <h1 className="mt-2 text-3xl font-semibold text-slate-100">What olheidor saw</h1>
        <p className="mt-2 text-base leading-relaxed text-slate-300">
          {sweepWatches} watches scanned <span className="text-amber-200">{sweepHits} hits</span>{" "}
          across {sweepSources} sources
          {sweepFailures > 0 && (
            <>
              ; <span className="text-rose-300">{sweepFailures} source failed</span>
            </>
          )}
          {sweepPartials > 0 && (
            <>
              {" "}
              and <span className="text-amber-300">{sweepPartials} closed partial</span>
            </>
          )}
          . Next sweep {nextSweep === null ? "unscheduled" : formatTimestamp(nextSweep)}.
        </p>
      </header>

      <div className="space-y-8">
        {summaries.map(({ watch, latest }) => {
          const withHits = latest
            .filter((scan) => scan.hit_count > 0)
            .sort((left, right) => right.hit_count - left.hit_count);
          const quiet = latest.length - withHits.length;
          return (
            <article key={watch.id} className="border-t border-slate-800 pt-5">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-lg font-medium text-slate-100">
                  <Link to={`/watches/${watch.id}`} className="hover:text-amber-200">
                    {watch.revision.name}
                  </Link>
                  <span className="ml-2 text-sm font-normal text-slate-500">
                    {watch.revision.concern}
                  </span>
                </h2>
                <span className="text-xs text-slate-500">
                  {watch.paused ? "paused" : `${latest.length} sources scanned`}
                </span>
              </div>
              {withHits.length === 0 ? (
                <p className="mt-2 text-sm text-slate-500">No hits this sweep.</p>
              ) : (
                <ul className="mt-3 space-y-1">
                  {withHits.map((scan) => (
                    <li key={scan.source_slug} className="flex items-baseline gap-3 text-sm">
                      <span className="w-32 shrink-0 text-slate-500">· {scan.source_slug}</span>
                      <span className="flex-1 text-slate-200">
                        {scan.hit_count} {scan.hit_count === 1 ? "hit" : "hits"}
                        {scan.coverage === "PARTIAL" && (
                          <span className="ml-2 text-xs text-amber-300">partial coverage</span>
                        )}
                      </span>
                      <span className="text-xs text-slate-600">
                        {formatDuration(scan.duration_ms)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="mt-3 text-xs text-slate-500">
                {quiet > 0
                  ? `${quiet} covered ${quiet === 1 ? "source" : "sources"} had nothing to report.`
                  : "Every scanned source had a hit."}
                {!watch.paused && latest.length > 0 && (
                  <>
                    {" "}
                    · longest read{" "}
                    {formatDuration(Math.max(...latest.map((scan) => scan.duration_ms ?? 0)))}
                  </>
                )}
              </p>
            </article>
          );
        })}
      </div>

      <footer className="space-y-3 border-t border-slate-800 pt-5 text-sm">
        <h2 className="text-xs uppercase tracking-wide text-slate-500">Health footer</h2>
        {failedSources.length === 0 ? (
          <p className="text-slate-400">No source failed this sweep.</p>
        ) : (
          <ul className="space-y-1">
            {failedSources.map((failure) => (
              <li key={`${failure.watch}-${failure.source}`} className="text-rose-300">
                {failure.source} failed on {failure.watch}
                {failure.error !== null && (
                  <span className="text-slate-500"> — {failure.error}</span>
                )}
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs text-slate-500">
          Database {props.health.every((check) => check.is_healthy) ? "healthy" : "unhealthy"} ·{" "}
          {props.health.map((check) => check.name).join(", ")}
        </p>
      </footer>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Variant C — status ledger: monospace table, filter chips, flat thin rules, no cards.
// ---------------------------------------------------------------------------------------------

type LedgerFilter = "all" | "problems" | "hits";

export function DashboardVariantC(props: OpsVariantProps) {
  const [filter, setFilter] = useState<LedgerFilter>("all");
  const rows = props.subscriptions.flatMap((subscription) => {
    const latest = latestScanPerSource(subscription.watch_id, props.scans).find(
      (scan) => scan.source_slug === subscription.source_slug,
    );
    return [{ subscription, latest }];
  });
  const visible = rows.filter(({ subscription, latest }) => {
    if (filter === "problems") {
      return (
        subscription.state === "paused" ||
        latest === undefined ||
        latest.status === "FAILURE" ||
        latest.coverage === "PARTIAL"
      );
    }
    if (filter === "hits") return latest !== undefined && latest.hit_count > 0;
    return true;
  });
  const failed = props.scans.filter((scan) => scan.status === "FAILURE").length;

  return (
    <div className="space-y-4 font-mono text-xs">
      <header className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-700 pb-2">
        <div>
          <h1 className="text-sm font-semibold tracking-[0.2em] text-amber-300">
            {"OLHEIDOR // STATUS"}
          </h1>
          <p className="mt-1 text-slate-500">
            {props.watches.length} watches · {props.subscriptions.length} subscriptions ·{" "}
            {props.scans.length} scans recorded
          </p>
        </div>
        <div className="flex items-center gap-4 text-slate-400">
          {props.health.map((check) => (
            <span
              key={check.name}
              className={check.is_healthy ? "text-emerald-400" : "text-rose-400"}
            >
              [{check.is_healthy ? "ok" : "fail"}] {check.name}
            </span>
          ))}
          <span className={failed > 0 ? "text-rose-400" : "text-emerald-400"}>
            [{failed} failures]
          </span>
        </div>
      </header>

      <div className="flex items-center gap-2">
        {(["all", "problems", "hits"] as const).map((option) => (
          <button
            key={option}
            type="button"
            onClick={() => setFilter(option)}
            className={
              filter === option
                ? "border border-amber-400/60 bg-amber-400/15 px-2 py-0.5 text-amber-200"
                : "border border-slate-800 px-2 py-0.5 text-slate-500 hover:text-slate-300"
            }
          >
            {option}
          </button>
        ))}
        <span className="ml-auto text-slate-600">
          showing {visible.length} of {rows.length}
        </span>
      </div>

      <div className="overflow-x-auto border border-slate-800">
        <table className="w-full text-left">
          <thead className="bg-slate-900 text-[10px] uppercase tracking-widest text-slate-500">
            <tr>
              <th className="px-2 py-1.5 font-normal">watch</th>
              <th className="px-2 py-1.5 font-normal">source</th>
              <th className="px-2 py-1.5 font-normal">state</th>
              <th className="px-2 py-1.5 font-normal">last scan</th>
              <th className="px-2 py-1.5 font-normal">status</th>
              <th className="px-2 py-1.5 font-normal">cov</th>
              <th className="px-2 py-1.5 text-right font-normal">hits</th>
              <th className="px-2 py-1.5 text-right font-normal">dur</th>
              <th className="px-2 py-1.5 font-normal">error</th>
            </tr>
          </thead>
          <tbody>
            {visible.map(({ subscription, latest }) => (
              <tr
                key={subscription.id}
                className="border-t border-slate-800/60 text-slate-300 hover:bg-slate-900/50"
              >
                <td className="whitespace-nowrap px-2 py-1.5">
                  <Link to={`/watches/${subscription.watch_id}`} className="hover:text-amber-200">
                    {subscription.watch_name}
                  </Link>
                </td>
                <td className="px-2 py-1.5 text-slate-400">{subscription.source_slug}</td>
                <td
                  className={`px-2 py-1.5 ${
                    subscription.state === "active"
                      ? "text-emerald-400"
                      : subscription.state === "paused"
                        ? "text-amber-300"
                        : "text-slate-600"
                  }`}
                >
                  {subscription.state}
                </td>
                <td className="whitespace-nowrap px-2 py-1.5 text-slate-500">
                  {latest === undefined ? "—" : formatTimestamp(latest.started_at)}
                </td>
                <td
                  className={`px-2 py-1.5 ${
                    latest === undefined
                      ? "text-slate-600"
                      : latest.status === "FAILURE"
                        ? "text-rose-400"
                        : "text-emerald-400"
                  }`}
                >
                  {latest === undefined ? "never" : latest.status}
                </td>
                <td
                  className={`px-2 py-1.5 ${
                    latest?.coverage === "PARTIAL" ? "text-amber-300" : "text-slate-500"
                  }`}
                >
                  {latest?.coverage ?? "—"}
                </td>
                <td className="px-2 py-1.5 text-right">
                  {latest !== undefined && latest.hit_count > 0 ? (
                    <span className="font-semibold text-amber-200">{latest.hit_count}</span>
                  ) : (
                    <span className="text-slate-700">0</span>
                  )}
                </td>
                <td className="px-2 py-1.5 text-right text-slate-500">
                  {latest === undefined ? "—" : formatDuration(latest.duration_ms)}
                </td>
                <td className="max-w-64 truncate px-2 py-1.5 text-rose-300">
                  {latest?.error_message ?? ""}
                </td>
              </tr>
            ))}
            {visible.length === 0 && (
              <tr>
                <td colSpan={9} className="px-2 py-4 text-center text-slate-600">
                  nothing matches this filter
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap gap-4 text-slate-600">
        <span>
          next sweep{" "}
          {nextSweepAt(props.subscriptions) === null
            ? "unscheduled"
            : formatTimestamp(nextSweepAt(props.subscriptions) ?? "")}
        </span>
        <span>·</span>
        <span>clock: subscription.next_scan_at</span>
        <Link to="/scans" className="ml-auto text-amber-300 hover:text-amber-200">
          open scan ledger →
        </Link>
      </div>
    </div>
  );
}

export function DashboardVariant({
  variant,
  ...props
}: OpsVariantProps & { variant: DashboardVariantKey }) {
  if (variant === "B") return <DashboardVariantB {...props} />;
  if (variant === "C") return <DashboardVariantC {...props} />;
  return <DashboardVariantA {...props} />;
}
