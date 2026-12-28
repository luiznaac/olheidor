// PROTOTYPE ONLY — hosts the dashboard variants; live API data falls back to fixtures.
import { useSearchParams } from "react-router-dom";
import { useHealth, useScans, useSubscriptions, useWatches } from "../api/queries.ts";
import { PrototypeSwitcher } from "../components/PrototypeSwitcher.tsx";
import {
  DASHBOARD_VARIANTS,
  DashboardVariant,
  type DashboardVariantKey,
} from "./prototype/DashboardVariants.tsx";
import {
  PROTOTYPE_HEALTH,
  PROTOTYPE_SCANS,
  PROTOTYPE_SUBSCRIPTIONS,
  PROTOTYPE_WATCHES,
} from "./prototype/fixtures.ts";

export function Dashboard() {
  const [params] = useSearchParams();
  const requested = params.get("variant");
  const variant: DashboardVariantKey =
    DASHBOARD_VARIANTS.find((option) => option.key === requested)?.key ?? "A";
  const health = useHealth();
  const watches = useWatches();
  const subscriptions = useSubscriptions();
  const scans = useScans();

  return (
    <>
      <DashboardVariant
        variant={variant}
        health={health.data ?? PROTOTYPE_HEALTH}
        watches={watches.data?.length ? watches.data : PROTOTYPE_WATCHES}
        subscriptions={subscriptions.data?.length ? subscriptions.data : PROTOTYPE_SUBSCRIPTIONS}
        scans={scans.data?.length ? scans.data : PROTOTYPE_SCANS}
      />
      <PrototypeSwitcher variants={DASHBOARD_VARIANTS} />
    </>
  );
}
