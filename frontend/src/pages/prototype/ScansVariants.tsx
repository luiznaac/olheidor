// PROTOTYPE ONLY — three radical layouts for the scans page. Switch with ?variant=A|B|C.
import { useState } from "react";
import { Link } from "react-router-dom";
import type { Scan } from "../../api/types.ts";
import { formatTimestamp } from "../../lib/format.ts";
import { formatDuration } from "./ops.ts";

export interface ScansVariantProps {
  scans: Scan[];
}

export type ScansVariantKey = "A" | "B" | "C";

export const SCANS_VARIANTS: { key: ScansVariantKey; name: string }[] = [
  { key: "A", name: "Sweep board" },
  { key: "B", name: "Timeline" },
  { key: "C", name: "Triage table" },
];

function dayAndTime(iso: string): { day: string; time: string } {
  const formatted = formatTimestamp(iso);
  const [day = formatted, time = ""] = formatted.split(" ");
  return { day, time };
}

function groupByDay(scans: Scan[]): { day: string; scans: Scan[] }[] {
  const groups: { day: string; scans: Scan[] }[] = [];
  for (const scan of scans) {
    const { day } = dayAndTime(scan.started_at);
    const existing = groups.find((group) => group.day === day);
    if (existing === undefined) {
      groups.push({ day, scans: [scan] });
    } else {
      existing.scans.push(scan);
    }
  }
  return groups;
}

function statusBadge(scan: Scan): string {
  if (scan.status === "FAILURE") return "bg-rose-500/15 text-rose-300 border-rose-500/30";
  if (scan.coverage === "PARTIAL") return "bg-amber-400/15 text-amber-200 border-amber-400/30";
  return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
}

function groupTotals(scans: Scan[]) {
  return {
    hits: scans.reduce((total, scan) => total + scan.hit_count, 0),
    failures: scans.filter((scan) => scan.status === "FAILURE").length,
    partials: scans.filter((scan) => scan.coverage === "PARTIAL").length,
  };
}

// ---------------------------------------------------------------------------------------------
// Variant A — sweep board: one section per day, scan tiles with duration bars.
// ---------------------------------------------------------------------------------------------

export function ScansVariantA(props: ScansVariantProps) {
  const groups = groupByDay(props.scans);
  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs uppercase tracking-[0.2em] text-amber-400/80">Scans</p>
        <h1 className="mt-1 text-2xl font-semibold text-slate-100">Sweep board</h1>
        <p className="mt-1 text-xs text-slate-400">
          One tile per subscription read, grouped by sweep day.
        </p>
      </header>
      {groups.map((group) => {
        const totals = groupTotals(group.scans);
        const maxDuration = Math.max(...group.scans.map((scan) => scan.duration_ms ?? 0), 1);
        return (
          <section key={group.day} className="rounded-xl border border-slate-800 bg-slate-900 p-4">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-sm font-medium text-slate-100">Sweep · {group.day}</h2>
              <p className="text-xs text-slate-500">
                {group.scans.length} scans ·{" "}
                <span className="text-amber-200">{totals.hits} hits</span>
                {totals.failures > 0 && (
                  <span className="text-rose-300"> · {totals.failures} failed</span>
                )}
                {totals.partials > 0 && (
                  <span className="text-amber-300"> · {totals.partials} partial</span>
                )}
              </p>
            </div>
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {group.scans.map((scan) => {
                const { time } = dayAndTime(scan.started_at);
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
                          {scan.source_slug} · {time}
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
      {groups.length === 0 && <p className="text-sm text-slate-500">No scans yet.</p>}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Variant B — timeline: time gutter, vertical rule, cardless event stream.
// ---------------------------------------------------------------------------------------------

export function ScansVariantB(props: ScansVariantProps) {
  const groups = groupByDay(props.scans);
  return (
    <div className="mx-auto max-w-3xl space-y-8">
      <header>
        <p className="text-xs uppercase tracking-[0.25em] text-amber-400/80">Scans</p>
        <h1 className="mt-1 text-2xl font-semibold text-slate-100">Scan timeline</h1>
        <p className="mt-1 text-xs text-slate-400">
          Newest first, in the order the sweep walked each subscription.
        </p>
      </header>
      {groups.map((group) => {
        const totals = groupTotals(group.scans);
        return (
          <section key={group.day}>
            <div className="mb-3 flex items-baseline gap-3">
              <h2 className="text-sm font-medium text-slate-200">{group.day}</h2>
              <span className="text-xs text-slate-500">
                {group.scans.length} scans · {totals.hits} hits
                {totals.failures > 0 && ` · ${totals.failures} failed`}
              </span>
            </div>
            <ol className="relative ml-2 border-l border-slate-800">
              {group.scans.map((scan) => {
                const { time } = dayAndTime(scan.started_at);
                const dot =
                  scan.status === "FAILURE"
                    ? "bg-rose-400"
                    : scan.coverage === "PARTIAL"
                      ? "bg-amber-400"
                      : scan.hit_count > 0
                        ? "bg-amber-300"
                        : "bg-emerald-500";
                return (
                  <li key={scan.id} className="relative flex gap-4 py-2 pl-5">
                    <span className={`absolute -left-[4.5px] top-4 h-2 w-2 rounded-full ${dot}`} />
                    <span className="w-10 shrink-0 font-mono text-xs text-slate-500">{time}</span>
                    <div className="min-w-0 flex-1">
                      <p className="text-sm text-slate-200">
                        <Link to={`/watches/${scan.watch_id}`} className="hover:text-amber-200">
                          {scan.watch_name}
                        </Link>
                        <span className="text-slate-500"> / </span>
                        <span className="text-slate-400">{scan.source_slug}</span>
                        {scan.hit_count > 0 && (
                          <span className="ml-2 rounded bg-amber-400/15 px-1.5 py-0.5 text-[10px] text-amber-200">
                            {scan.hit_count} {scan.hit_count === 1 ? "hit" : "hits"}
                          </span>
                        )}
                      </p>
                      <p className="mt-0.5 text-xs text-slate-500">
                        {scan.status === "FAILURE" ? "failed" : "succeeded"} · coverage{" "}
                        {scan.coverage ?? "—"} · {formatDuration(scan.duration_ms)}
                      </p>
                      {scan.error_message !== null && (
                        <p className="mt-0.5 text-xs text-rose-300">{scan.error_message}</p>
                      )}
                    </div>
                  </li>
                );
              })}
            </ol>
          </section>
        );
      })}
      {groups.length === 0 && <p className="text-sm text-slate-500">No scans yet.</p>}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Variant C — triage table: filter tabs, sort switcher, dense grid with error column.
// ---------------------------------------------------------------------------------------------

type ScanFilter = "all" | "failures" | "partial" | "hits";
type ScanSort = "recent" | "longest" | "hits";

export function ScansVariantC(props: ScansVariantProps) {
  const [filter, setFilter] = useState<ScanFilter>("all");
  const [sort, setSort] = useState<ScanSort>("recent");

  const filtered = props.scans.filter((scan) => {
    if (filter === "failures") return scan.status === "FAILURE";
    if (filter === "partial") return scan.coverage === "PARTIAL";
    if (filter === "hits") return scan.hit_count > 0;
    return true;
  });
  const sorted = filtered.slice().sort((left, right) => {
    if (sort === "longest") return (right.duration_ms ?? 0) - (left.duration_ms ?? 0);
    if (sort === "hits") return right.hit_count - left.hit_count;
    return right.started_at.localeCompare(left.started_at);
  });

  const counts = {
    all: props.scans.length,
    failures: props.scans.filter((scan) => scan.status === "FAILURE").length,
    partial: props.scans.filter((scan) => scan.coverage === "PARTIAL").length,
    hits: props.scans.filter((scan) => scan.hit_count > 0).length,
  };

  return (
    <div className="space-y-4 font-mono text-xs">
      <header className="flex flex-wrap items-end justify-between gap-2 border-b border-slate-700 pb-2">
        <div>
          <h1 className="text-sm font-semibold tracking-[0.2em] text-amber-300">SCAN TRIAGE</h1>
          <p className="mt-1 text-slate-500">
            {props.scans.length} scans · {counts.failures} failures · {counts.partial} partial
          </p>
        </div>
        <label className="flex items-center gap-2 text-slate-500">
          sort
          <select
            value={sort}
            onChange={(event) => setSort(event.target.value as ScanSort)}
            className="border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-xs text-slate-200"
          >
            <option value="recent">recent</option>
            <option value="longest">longest</option>
            <option value="hits">most hits</option>
          </select>
        </label>
      </header>

      <div className="flex flex-wrap gap-2">
        {(["all", "failures", "partial", "hits"] as const).map((option) => (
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
            {option} <span className="opacity-60">({counts[option]})</span>
          </button>
        ))}
      </div>

      <div className="overflow-x-auto border border-slate-800">
        <table className="w-full text-left">
          <thead className="bg-slate-900 text-[10px] uppercase tracking-widest text-slate-500">
            <tr>
              <th className="px-2 py-1.5 font-normal">started</th>
              <th className="px-2 py-1.5 font-normal">watch</th>
              <th className="px-2 py-1.5 font-normal">source</th>
              <th className="px-2 py-1.5 font-normal">status</th>
              <th className="px-2 py-1.5 font-normal">cov</th>
              <th className="px-2 py-1.5 text-right font-normal">hits</th>
              <th className="px-2 py-1.5 text-right font-normal">dur</th>
              <th className="px-2 py-1.5 font-normal">error</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((scan) => (
              <tr
                key={scan.id}
                className="border-t border-slate-800/60 text-slate-300 hover:bg-slate-900/50"
              >
                <td className="whitespace-nowrap px-2 py-1.5 text-slate-500">
                  {formatTimestamp(scan.started_at)}
                </td>
                <td className="whitespace-nowrap px-2 py-1.5">
                  <Link to={`/watches/${scan.watch_id}`} className="hover:text-amber-200">
                    {scan.watch_name}
                  </Link>
                </td>
                <td className="px-2 py-1.5 text-slate-400">{scan.source_slug}</td>
                <td
                  className={`px-2 py-1.5 ${
                    scan.status === "FAILURE" ? "text-rose-400" : "text-emerald-400"
                  }`}
                >
                  {scan.status}
                </td>
                <td
                  className={`px-2 py-1.5 ${scan.coverage === "PARTIAL" ? "text-amber-300" : "text-slate-500"}`}
                >
                  {scan.coverage ?? "—"}
                </td>
                <td className="px-2 py-1.5 text-right">
                  {scan.hit_count > 0 ? (
                    <span className="font-semibold text-amber-200">{scan.hit_count}</span>
                  ) : (
                    <span className="text-slate-700">0</span>
                  )}
                </td>
                <td className="px-2 py-1.5 text-right text-slate-500">
                  {formatDuration(scan.duration_ms)}
                </td>
                <td className="max-w-64 truncate px-2 py-1.5 text-rose-300">
                  {scan.error_message ?? ""}
                </td>
              </tr>
            ))}
            {sorted.length === 0 && (
              <tr>
                <td colSpan={8} className="px-2 py-4 text-center text-slate-600">
                  nothing matches this filter
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function ScansVariant({
  variant,
  ...props
}: ScansVariantProps & { variant: ScansVariantKey }) {
  if (variant === "B") return <ScansVariantB {...props} />;
  if (variant === "C") return <ScansVariantC {...props} />;
  return <ScansVariantA {...props} />;
}
