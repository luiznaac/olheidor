// PROTOTYPE ONLY — hosts the watch-editor variants on /watches/new and /watches/:watchId.
import { useSearchParams } from "react-router-dom";
import { useAttributes, useSources, useWatch, useWatchRevisions } from "../api/queries.ts";
import { PrototypeSwitcher } from "../components/PrototypeSwitcher.tsx";
import { blankWatchForm, watchFormFromWatch } from "../lib/watchForm.ts";
import {
  PROTOTYPE_ATTRIBUTES,
  PROTOTYPE_REVISIONS,
  PROTOTYPE_SOURCES,
  PROTOTYPE_WATCH,
} from "./prototype/fixtures.ts";
import {
  WATCH_EDITOR_VARIANTS,
  WatchEditorVariant,
  type WatchEditorVariantKey,
} from "./prototype/WatchEditorVariants.tsx";

function editorVariantKey(requested: string | null): WatchEditorVariantKey {
  return WATCH_EDITOR_VARIANTS.find((option) => option.key === requested)?.key ?? "A";
}

export function NewWatchPage() {
  const [params] = useSearchParams();
  const variant = editorVariantKey(params.get("variant"));
  const sources = useSources();
  const attributes = useAttributes();

  return (
    <>
      <WatchEditorVariant
        variant={variant}
        mode="new"
        initial={blankWatchForm()}
        sources={sources.data?.length ? sources.data : PROTOTYPE_SOURCES}
        attributes={attributes.data?.length ? attributes.data : PROTOTYPE_ATTRIBUTES}
        revisions={[]}
      />
      <PrototypeSwitcher variants={WATCH_EDITOR_VARIANTS} />
    </>
  );
}

export function EditWatchPage() {
  const [params] = useSearchParams();
  const variant = editorVariantKey(params.get("variant"));
  const watchId = Number(params.get("watchId"));
  const watch = useWatch(watchId);
  const revisions = useWatchRevisions(watchId);
  const sources = useSources();
  const attributes = useAttributes();
  const watchData = watch.data ?? PROTOTYPE_WATCH;

  return (
    <>
      <WatchEditorVariant
        variant={variant}
        mode="edit"
        initial={watchFormFromWatch(watchData)}
        sources={sources.data?.length ? sources.data : PROTOTYPE_SOURCES}
        attributes={attributes.data?.length ? attributes.data : PROTOTYPE_ATTRIBUTES}
        revisions={revisions.data?.length ? revisions.data : PROTOTYPE_REVISIONS}
      />
      <PrototypeSwitcher variants={WATCH_EDITOR_VARIANTS} />
    </>
  );
}
