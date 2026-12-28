// PROTOTYPE ONLY — hosts the scans variants; live API data falls back to fixtures.
import { useSearchParams } from "react-router-dom";
import { useScans } from "../api/queries.ts";
import { PrototypeSwitcher } from "../components/PrototypeSwitcher.tsx";
import { PROTOTYPE_SCANS } from "./prototype/fixtures.ts";
import { SCANS_VARIANTS, ScansVariant, type ScansVariantKey } from "./prototype/ScansVariants.tsx";

export function Scans() {
  const [params] = useSearchParams();
  const requested = params.get("variant");
  const variant: ScansVariantKey =
    SCANS_VARIANTS.find((option) => option.key === requested)?.key ?? "A";
  const scans = useScans();

  return (
    <>
      <ScansVariant variant={variant} scans={scans.data?.length ? scans.data : PROTOTYPE_SCANS} />
      <PrototypeSwitcher variants={SCANS_VARIANTS} />
    </>
  );
}
