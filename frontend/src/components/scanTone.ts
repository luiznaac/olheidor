import type { ScanTone } from "../lib/ops.ts";

export const SCAN_TONE_TEXT: Record<ScanTone, string> = {
  failure: "text-rose-400",
  partial: "text-amber-300",
  ok: "text-emerald-400",
};

export const SCAN_TONE_BADGE: Record<ScanTone, string> = {
  failure: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  partial: "bg-amber-400/15 text-amber-200 border-amber-400/30",
  ok: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
};

export const SCAN_TONE_BAR: Record<ScanTone, string> = {
  failure: "h-full bg-rose-500",
  partial: "h-full bg-amber-400",
  ok: "h-full bg-emerald-500",
};
