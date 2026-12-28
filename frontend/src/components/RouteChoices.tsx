import { duration, km } from "../lib/format";
import type { Route } from "../types";

export default function RouteChoices({ routes, index, onIndex }: { routes: Route[]; index: number; onIndex: (i: number) => void }) {
  if (routes.length < 2) return null;
  return (
    <div role="radiogroup" aria-label="Route alternatives" className="flex gap-1.5 overflow-x-auto">
      {routes.map((r, i) => (
        <button
          key={r.id}
          type="button"
          role="radio"
          aria-checked={i === index}
          onClick={() => onIndex(i)}
          className={`shrink-0 rounded-xl px-3 py-1.5 text-left text-xs ring-1 transition ${i === index ? "bg-ice text-primary ring-primary/40" : "bg-white text-slate-600 ring-slate-200 hover:bg-canvas"}`}
        >
          <span className="font-semibold">Route {i + 1}</span> · {km(r.osrmDistanceM)} · {duration(r.osrmDurationS)}
        </button>
      ))}
    </div>
  );
}
