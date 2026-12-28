// PROTOTYPE ONLY — floating variant switcher, hidden from production builds.
import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";

export interface PrototypeVariantOption {
  key: string;
  name: string;
}

export function PrototypeSwitcher({ variants }: { variants: PrototypeVariantOption[] }) {
  const [params, setParams] = useSearchParams();
  const requested = params.get("variant");
  const current = variants.find((variant) => variant.key === requested) ?? variants[0];
  const index = variants.indexOf(current);

  function select(key: string) {
    setParams(
      (previous) => {
        const next = new URLSearchParams(previous);
        next.set("variant", key);
        return next;
      },
      { replace: true },
    );
  }

  function step(direction: 1 | -1) {
    const nextIndex = (index + direction + variants.length) % variants.length;
    select(variants[nextIndex].key);
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      const target = event.target as HTMLElement | null;
      if (
        target !== null &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      event.preventDefault();
      setParams(
        (previous) => {
          const activeKey = previous.get("variant") ?? variants[0].key;
          const activeIndex = Math.max(
            0,
            variants.findIndex((variant) => variant.key === activeKey),
          );
          const nextIndex =
            (activeIndex + (event.key === "ArrowRight" ? 1 : -1) + variants.length) %
            variants.length;
          const next = new URLSearchParams(previous);
          next.set("variant", variants[nextIndex].key);
          return next;
        },
        { replace: true },
      );
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [setParams, variants]);

  if (!import.meta.env.DEV) return null;

  return (
    <div className="fixed bottom-4 left-1/2 z-50 flex -translate-x-1/2 items-center gap-2 rounded-full border border-amber-400/50 bg-slate-950/95 px-2 py-1.5 text-xs text-amber-100 shadow-2xl shadow-black/60">
      <button
        type="button"
        aria-label="Previous variant"
        onClick={() => step(-1)}
        className="rounded-full px-2 py-1 text-base leading-none hover:bg-slate-800"
      >
        ←
      </button>
      <span className="min-w-48 text-center font-medium">
        {current.key} ({current.name})
      </span>
      <button
        type="button"
        aria-label="Next variant"
        onClick={() => step(1)}
        className="rounded-full px-2 py-1 text-base leading-none hover:bg-slate-800"
      >
        →
      </button>
    </div>
  );
}
